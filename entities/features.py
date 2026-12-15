"""Features of a place candidate, for the classifier (entities/model.py). All are numbers in about 0–1.
Groups: gazetteer evidence; the language model's labels; the name itself; its context; Wikidata name
lookups; how the same name behaves in the article and across the journal."""
import math
import re
from collections import Counter, defaultdict

from wordfreq import zipf_frequency

from .text import fold

ORG_AFTER = re.compile(r"^\s*(?:[A-Z][\w-]+\s+){0,2}(papyrus|papyri|codex|collections?|museum|Ivories|Charter|Mechanism|"
                       r"Stele|Stone|Tablets?|Bowl|Cup|Painter|Treaty|Edict|Decree|Convention|Conference|Congress|Workshop|"
                       r"Papyrus|University|Museum|Library|Institute|Press|Project|College|Foundation|Center|Centre|Society|"
                       r"Academy|Papyri|Codex|Bibliography|Database|Gazetteer)\b")
ORG_BEFORE = re.compile(r"\b(Universit\w*|College|Institute|Museum|School|Library|Academy|Society|Foundation|Database|"
                        r"Archives?|Trust|Project|Program(?:me)?|Initiative|Fund|Centre|Center)\b"
                        r"(\s+(of|at|in|de|di|der|for|the|[A-Z][\w-]*)){0,6}\s+$")
PREP_BEFORE = re.compile(r"\b(at|in|from|near|to|of|around|between|across|toward|towards|throughout|outside|inside|within|"
                         r"via|beyond|à|en|aus|bei|von|nach|in der|im)\s+(the\s+)?(ancient\s+|modern\s+|southern\s+|"
                         r"northern\s+|eastern\s+|western\s+|central\s+|upper\s+|lower\s+)?$", re.I)
PUB_AFTER = re.compile(r"^\s*:\s*[A-Z]")
YEAR_AFTER = re.compile(r"^\s*,?\s*\(?\d{4}[a-z]?\b")                 # "Pella 2009": an author-year citation
SIGLUM_BEFORE = re.compile(r"\b(P|O|T|SB|BGU|PSI|CPR|SEG|IG|CIL|BM)\.\s*$")
PERSON_CUE = re.compile(r"\b(son|daughter|wife|husband|brother|sister|father|mother|king|queen|god|goddess|hero|prince|"
                        r"emperor|killed|wrote|said|says|tells|born|died|married|victor|poet|author)\b", re.I)
GEO_WORD = re.compile(r"\b(Oasis|Valley|Cave|Tel|Tell|Wadi|Kom|Deir|Gebel|Jebel|Quartier|Bir|Qasr|Mount|Mons|Lake|Bay|Gulf|"
                      r"Island|Isle|River|Sea|Desert|Plain|Kibbutz|Ain|‘Ain|Ras|Tepe|Höyük|Hoyuk|Kale|Kastro|Paleo\w*)\b")
MODERN_CUE = re.compile(r"\b(museum|musée|museo|universit\w*|library|conference|workshop|symposium|collection|archive|"
                        r"exhibit\w*|today|modern|my|our|we|I)\b", re.I)
PERSONLIKE = ("ancient person", "modern scholar", "deity")
OTHERLIKE = ("historical period", "event", "ethnic group")


def article_stats(cands_by_uid):
    count, ner_max = Counter(), defaultdict(float)
    for cs in cands_by_uid.values():
        for c in cs:
            k = fold(c["text"])
            count[k] += 1
            ner_max[k] = max(ner_max[k], c["ner"].get("ancient place", 0), c["ner"].get("modern place", 0))
    return {"count": count, "ner_max": ner_max}


def corpus_stats(cands_by_art):
    arts, sums, ns = Counter(), defaultdict(float), Counter()
    for by_uid in cands_by_art.values():
        seen = set()
        for cs in by_uid.values():
            for c in cs:
                k = fold(c["text"])
                sums[k] += max(c["ner"].get("ancient place", 0), c["ner"].get("modern place", 0))
                ns[k] += 1
                seen.add(k)
        arts.update(seen)
    return {"arts": arts, "ner_mean": {k: sums[k] / ns[k] for k in ns}}


def features(c, text, kind, art, corpus, places, index, wd_names, wd_persons):
    s, e, surf = c["s"], c["e"], c["text"]
    k = fold(surf)
    before, after = text[max(0, s - 40):s], text[e:e + 40]
    ids = index.get(k, ())
    words = surf.split()
    ner = c["ner"]
    pl = max(ner.get("ancient place", 0.0), ner.get("modern place", 0.0))
    pe = max(ner.get(x, 0.0) for x in PERSONLIKE)
    wd_geo = math.log1p(max((r[1] for r in wd_names.get(surf, [])), default=0)) / 6
    also_person = math.log1p(wd_persons.get(surf, 0)) / 6
    person_cue = 1.0 if PERSON_CUE.search(text[max(0, s - 50):s] + " " + text[e:e + 50]) else 0.0
    gaz = 1.0 if ids else 0.0
    return {
        # gazetteer
        "gaz": gaz,
        "gaz_n": math.log1p(len(ids)),
        "gaz_prior": max((places[i]["prior"] for i in ids), default=0.0) / 10,
        "gaz_modern": 1.0 if ids and all(i.startswith("wd:") for i in ids) else 0.0,
        "gaz_inner": 1.0 if c.get("inner") else 0.0,
        # language model
        "ner_ancient": ner.get("ancient place", 0.0),
        "ner_modern": ner.get("modern place", 0.0),
        "ner_place": pl,
        "ner_person": pe,
        "ner_other": max(ner.get(x, 0.0) for x in OTHERLIKE),
        "ner_any": 1.0 if ner else 0.0,
        "ner_place_strong": 1.0 if pl >= 0.7 else 0.0,
        "person_over_place": max(0.0, pe - pl),
        "gaz_x_person": gaz * pe,
        "nogaz_x_place": (1 - gaz) * pl,
        # the name
        "cap": 1.0 if surf[:1].isupper() else 0.0,
        "allcaps": 1.0 if len(surf) > 2 and surf.isupper() else 0.0,
        "greek": 1.0 if re.search(r"[Ͱ-Ͽἀ-῿]", surf) else 0.0,
        "nwords": min(len(words), 5) / 5,
        "zipf": zipf_frequency(surf.lower(), "en") / 7,
        "zipf_last": zipf_frequency(words[-1].lower(), "en") / 7 if words else 0.0,
        "short": 1.0 if len(k) <= 4 else 0.0,
        # context
        "sent_start": 1.0 if re.search(r"(^|[.!?]\s+)$", text[:s]) else 0.0,
        "org_after": 1.0 if ORG_AFTER.search(after) else 0.0,
        "org_before": 1.0 if ORG_BEFORE.search(before) else 0.0,
        "prep_before": 1.0 if PREP_BEFORE.search(before) else 0.0,
        "pub_after": 1.0 if PUB_AFTER.search(after) else 0.0,
        "year_after": 1.0 if YEAR_AFTER.search(after) else 0.0,
        "siglum_before": 1.0 if SIGLUM_BEFORE.search(before) else 0.0,
        "possessive": 1.0 if re.match(r"^[’']s\b", after) else 0.0,
        "list_ctx": 1.0 if re.search(r"[,;]\s*$", before) and re.match(r"^\s*[;,)]", after) else 0.0,
        "person_cue": person_cue,
        "geo_word": 1.0 if GEO_WORD.search(surf) else 0.0,
        "modern_cue": 1.0 if MODERN_CUE.search(text[max(0, s - 60):s] + " " + text[e:e + 60]) else 0.0,
        "kind_note": 1.0 if kind == "note" else 0.0,
        "kind_table": 1.0 if kind == "table" else 0.0,
        "kind_caption": 1.0 if kind == "caption" else 0.0,
        # Wikidata
        "wd_geo": wd_geo,
        "wd_x_place": min(wd_geo, 1.0) * pl,
        "also_person": also_person,
        "person_x_cue": also_person * person_cue,
        # the same name elsewhere
        "art_count": math.log1p(art["count"].get(k, 0)) / 3,
        "art_ner_max": art["ner_max"].get(k, 0.0),
        "corpus_arts": math.log1p(corpus["arts"].get(k, 0)) / 4,
        "corpus_ner_mean": corpus["ner_mean"].get(k, 0.0),
    }
