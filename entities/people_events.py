"""Ancient people and ancient events (broadly: named events, and named periods and eras), recognised the
same way as places: candidates from the language model's spans, Wikidata exact-name lookups as the
gazetteer, a classifier trained on hand annotations, and linking to Wikidata.

Only ancient-world entities count (the editor's rule): people who lived, or are told of, before about
AD 800 (rulers, authors, saints, named individuals in documents; legendary and mythological humans such
as Menelaus or Enmerkar), not modern scholars and not gods; events and periods of the ancient world
(the Third Syrian War, the Battle of Actium, Late Antiquity, the Ptolemaic period, the Iron Age), not
centuries or dates, and not modern events (a workshop, a conference)."""
import math
import re
from collections import Counter, defaultdict

from wordfreq import zipf_frequency

from .candidates import in_web_address, is_publication_place, modern_context
from .text import TOKEN, cap, fold

PERSON_LABELS = ("ancient person", "modern scholar", "deity")
EVENT_LABELS = ("historical period", "event")
ANCIENT_BEFORE = 1000          # Wikidata items dated (born, died, began, ended) before this year count as ancient
ROMAN = r"(?:[IVX]{1,5})"

# ---------- candidates

TITLE_WORDS = {"King", "Queen", "Emperor", "Pharaoh", "Pope", "Saint", "St", "Abbot", "Bishop", "Prince", "General",
               "Consul", "Tsar", "Lord", "Lady", "Dr", "Professor", "Mr", "Mrs", "Sir"}


def trim_person(text, s, e):
    """To the name: drop lowercase words and titles at the edges ("the witch", "King Nectanebo" -> "Nectanebo"),
    keep regnal numbers ("Ptolemy III") and epithets ("Alexander the Great")."""
    words = [(m.start() + s, m.end() + s, m.group()) for m in TOKEN.finditer(text[s:e])]
    while words and (not cap(words[0][2]) or words[0][2] in TITLE_WORDS):
        words = words[1:]
    while words and not (cap(words[-1][2]) or re.fullmatch(ROMAN, words[-1][2])):
        words = words[:-1]
    if not words:
        return None
    return words[0][0], words[-1][1]


EVENT_HEAD = re.compile(r"\b(War|Wars|Battle|Siege|Sack|Revolt|Rebellion|Uprising|Council|Synod|Treaty|Peace|Fall|Eruption|"
                        r"Crisis|Conquest|Persecution|Schism|Reform|Exodus|Captivity|Games|Olympics|Olympiad|"
                        r"Period|period|Age|age|Antiquity|antiquity|Dynasty|dynasty|Era|era|Principate|Dominate|Tetrarchy|"
                        r"Republic|Empire|Kingdom|Intermediate|Hellenistic|Archaic|Classical)\b")
NOT_EVENT = re.compile(r"^(?:\d|[IVX]+$)|\b(century|centuries|millennium|BCE?|CE|AD|A\.D|B\.C|January|February|March|April|"
                       r"May|June|July|August|September|October|November|December|Year|year|today|present|modern|Renaissance|"
                       r"Middle Ages|Medieval|Enlightenment|Victorian|Romantic|Cold War|World War|Common Era|Progressive Era|Ming|Qing)\b")
EVENT_KEEP_LOWER = {"late", "early", "high", "middle", "later", "earlier", "the"}


def trim_event(text, s, e):
    """To the name: keep "late antiquity", "the Ptolemaic period", "Third Syrian War"; drop other lowercase edges."""
    words = [(m.start() + s, m.end() + s, m.group()) for m in TOKEN.finditer(text[s:e])]
    while words and not cap(words[0][2]) and words[0][2].lower() not in ("late", "early", "high", "middle"):
        words = words[1:]
    while words and not (cap(words[-1][2]) or EVENT_HEAD.fullmatch(words[-1][2])):
        words = words[:-1]
    if not words:
        return None
    return words[0][0], words[-1][1]


# The name of a modern project, catalogue or institution: "Perseus Catalog", "Homer Multitext".
NAME_OF_MODERN = re.compile(r"^\s+(Catalog\w*|Multitext|Digital|Database|Project|Library|Museum|Institute|Society|Foundation|"
                            r"Center|Centre|Prize|Award|Lecture|Fund|Papyri\b|Collection)")


def _merge(cand, s, e, label, score):
    hit = next((c for (cs, ce), c in cand.items() if cs < e and s < ce), None)
    if hit is None:
        cand[(s, e)] = {"s": s, "e": e, "ner": {label: score}}
    else:
        hit["ner"][label] = max(score, hit["ner"].get(label, 0))
        if e - s > hit["e"] - hit["s"] and s <= hit["s"] and e >= hit["e"]:
            hit["s"], hit["e"] = s, e


# Named periods and events the model may miss: "Ptolemaic times", "Shang dynasty", "Roman Republic", "late antiquity".
EVENT_PATTERN = re.compile(r"\b(?:(?:[Ll]ate|[Ee]arly|[Hh]igh|[Mm]iddle)\s+)?(?:[A-Z][\w’'-]+\s+){1,3}"
                           r"(?:[Pp]eriods?|times|[Dd]ynasty|War|Wars|Age|Republic|Empire|Kingdom|Revolt|Principate|Tetrarchy)\b"
                           r"|\b(?:[Ll]ate|[Ee]arly)\s+[Aa]ntiquity\b")


def candidates(kind, text, ner):
    """kind "person" or "event" -> [{s, e, text, ner: {label: score}}]. All the model's labels on the span are
    kept as evidence (a name the model also calls a place or a god is less likely a person)."""
    labels = PERSON_LABELS if kind == "person" else EVENT_LABELS
    trim = trim_person if kind == "person" else trim_event
    cand = {}
    for s, e, label, score in ner:
        if label not in labels:
            continue
        for m in re.finditer(r"[^(),;/\[\]]+", text[s:e]):
            t = trim(text, s + m.start(), s + m.end())
            if t:
                _merge(cand, t[0], t[1], label, score)
    if kind == "event":
        for m in EVENT_PATTERN.finditer(text):
            s0, e0 = m.start(), m.end()
            if text[s0:e0].split()[0] in ("The", "A", "An", "In", "On", "At", "By", "This", "That"):
                s0 = s0 + len(text[s0:e0].split()[0]) + 1
            inside = [k for k in cand if k[0] < e0 and s0 < k[1]]
            if not inside:
                cand[(s0, e0)] = {"s": s0, "e": e0, "ner": {}, "pattern": True}
            elif all(s0 <= cs and ce <= e0 for cs, ce in inside):     # "Ptolemaic" inside "Ptolemaic times"
                merged = {"s": s0, "e": e0, "ner": {}, "pattern": True}
                for k in inside:
                    for lab, sc in cand.pop(k)["ner"].items():
                        merged["ner"][lab] = max(sc, merged["ner"].get(lab, 0))
                cand[(s0, e0)] = merged
    for c in cand.values():                       # other labels on the same span, as evidence
        for s, e, label, score in ner:
            if label not in labels and s < c["e"] and c["s"] < e:
                c["ner"][label] = max(score, c["ner"].get(label, 0))
    out = []
    for c in sorted(cand.values(), key=lambda c: c["s"]):
        c["text"] = text[c["s"]:c["e"]]
        k = fold(c["text"])
        if len(k) < 3 or (len(c["text"]) >= 4 and c["text"].isupper()):
            continue
        if (is_publication_place(text, c["s"], c["e"]) or NAME_OF_MODERN.match(text[c["e"]:c["e"] + 40])
                or in_web_address(text, c["s"], c["e"])):
            continue
        if kind == "event" and (NOT_EVENT.search(c["text"])
                                or (not any(ch.isupper() for ch in c["text"]) and not EVENT_HEAD.search(c["text"]))
                                or (len(c["text"].split()) == 1 and not EVENT_HEAD.fullmatch(c["text"]))):
            continue                               # dates, centuries; lone adjectives ("Ptolemaic", "Demotic")
        out.append(c)
    return out


# ---------- features

SCHOLAR_CTX = re.compile(r"^\s*(?:et al\.?\s*)?[,(]?\s*\(?\s*(?:\d{4}[a-z]?|\[\d+\]|n\.d\.|forthcoming)")
CITE_BEFORE = re.compile(r"(\bsee|\bcf\.|\bpace|\bfollowing|\bafter|\bby|\bin|\bed\.|\beds\.|\btrans\.)\s*$", re.I)
ANCIENT_CUE = re.compile(r"\b(king|queen|emperor|pharaoh|reign|ruled|son of|daughter of|wife of|father of|born|died|"
                         r"general|consul|bishop|abbot|saint|wrote|letter|poet|historian|philosopher|astronomer|"
                         r"dynasty|regnal|coins? of|portrait|BCE?|B\.C|AD|A\.D|CE)\b", re.I)


def article_stats(cands_by_uid, key):
    count, mx = Counter(), defaultdict(float)
    for cs in cands_by_uid.values():
        for c in cs:
            k = fold(c["text"])
            count[k] += 1
            mx[k] = max(mx[k], c["ner"].get(key, 0))
    return count, mx


def features(kind, c, text, passage_kind, art, wd):
    s, e, surf = c["s"], c["e"], c["text"]
    ner = c["ner"]
    before, after = text[max(0, s - 40):s], text[e:e + 40]
    win = text[max(0, s - 80):s] + " " + text[e:e + 80]
    hits = wd.get(surf, {})
    anc, modern, deity = hits.get("ancient", []), hits.get("modern_sl", 0), hits.get("deity_sl", 0)
    if kind == "event" and modern and not anc:
        modern = modern * 2                       # an era of later history (Ming dynasty, Progressive Era)
    best = max((h["sl"] for h in anc), default=0)
    words = surf.split()
    count, mx = art
    k = fold(surf)
    main = "ancient person" if kind == "person" else max(EVENT_LABELS, key=lambda l: ner.get(l, 0))
    f = {
        "ner_main": ner.get(main, 0.0),
        "ner_any_main": 1.0 if ner.get(main) else 0.0,
        "ner_scholar": ner.get("modern scholar", 0.0),
        "ner_deity": ner.get("deity", 0.0),
        "ner_place": max(ner.get("ancient place", 0.0), ner.get("modern place", 0.0)),
        "ner_period": ner.get("historical period", 0.0),
        "ner_event": ner.get("event", 0.0),
        "ner_ethnic": ner.get("ethnic group", 0.0),
        "wd_ancient": math.log1p(best) / 6,
        "wd_n": math.log1p(len(anc)) / 3,
        "wd_any": 1.0 if anc else 0.0,
        "wd_modern": math.log1p(modern) / 6,
        "wd_deity": math.log1p(deity) / 6,
        "wd_anc_x_ner": (1.0 if anc else 0.0) * ner.get(main, 0.0),
        "cap": 1.0 if surf[:1].isupper() else 0.0,
        "allcaps": 1.0 if surf.isupper() else 0.0,
        "nwords": min(len(words), 5) / 5,
        "numeral": 1.0 if re.search(r"\b" + ROMAN + r"$", surf) else 0.0,
        "zipf": zipf_frequency(surf.lower(), "en") / 7,
        "short": 1.0 if len(k) <= 4 else 0.0,
        "scholar_ctx": 1.0 if SCHOLAR_CTX.match(after) else 0.0,
        "cite_before": 1.0 if CITE_BEFORE.search(before) else 0.0,
        "possessive": 1.0 if re.match(r"^[’']s\b", after) else 0.0,
        "ancient_cue": 1.0 if ANCIENT_CUE.search(win) else 0.0,
        "modern_ctx": 1.0 if modern_context(text, s, e) else 0.0,
        "kind_note": 1.0 if passage_kind == "note" else 0.0,
        "kind_table": 1.0 if passage_kind == "table" else 0.0,
        "kind_caption": 1.0 if passage_kind == "caption" else 0.0,
        "art_count": math.log1p(count.get(k, 0)) / 3,
        "art_ner_max": mx.get(k, 0.0),
        "event_head": 1.0 if EVENT_HEAD.search(surf) else 0.0,
        "lower_start": 0.0 if surf[:1].isupper() else 1.0,
        "propagated": 1.0 if c.get("propagated") else 0.0,
        "pattern": 1.0 if c.get("pattern") else 0.0,
    }
    return f


# ---------- linking to Wikidata

def _words(s):
    return {w for w in re.findall(r"[a-zà-ÿ]{4,}", fold(s))}


_DF, _N = Counter(), 1


def set_corpus(article_texts):
    """Document frequencies of words across articles, so that only distinctive description words
    ("astronomer", "Pergamum") count when matching a Wikidata description to an article."""
    global _N
    _DF.clear()
    for t in article_texts:
        _DF.update(_words(t))
    _N = max(1, len(article_texts))


def _overlap(desc, art_words):
    return sum(math.log(_N / _DF[w]) for w in _words(desc) & art_words if _DF[w] and _DF[w] / _N < 0.3)


def link_article(kind, mentions, wd, article_text):
    """Each mention -> a Wikidata item (or None). Candidates are the ancient items with that exact name;
    scored by prominence, an exact regnal number, and how many words of the item's description occur in
    the article ("astronomer" for Claudius Ptolemy in an article on the Almagest). A name with several
    candidates and no clear winner stays unlinked. One sense per name per article."""
    art_words = _words(article_text)
    for m in mentions:
        anc = wd.get(m["text"], {}).get("ancient", [])
        anc = [h for h in anc if h["sl"] > 0] or anc[:1] if len(anc) == 1 else [h for h in anc if h["sl"] > 0]
        m["link"] = None
        if not anc:
            continue
        scored = sorted(((math.log1p(h["sl"]) * 0.5 + 0.5 * _overlap(h.get("desc") or "", art_words), h["q"]) for h in anc),
                        reverse=True)
        if len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.75:
            m["link"] = scored[0][1]
    votes = defaultdict(Counter)
    for m in mentions:
        if m["link"]:
            votes[fold(m["text"])][m["link"]] += 1
    for m in mentions:
        v = votes.get(fold(m["text"]))
        if v:
            m["link"] = v.most_common(1)[0][0]
    return mentions
