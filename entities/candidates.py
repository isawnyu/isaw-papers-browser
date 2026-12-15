"""Candidate place mentions in a passage. Two independent sources, merged by overlap:
- the gazetteer: capitalised word sequences (up to 5 words) whose folded form is a known place name;
- the language model's spans (GLiNER) labelled as places, trimmed to the name.
Each candidate keeps its evidence: whether the gazetteer knows it, and the model's label scores."""
import re

from .text import TOKEN, cap, fold

MAXN = 5
PLACE_LABELS = {"ancient place", "modern place"}
# Ordinary English words that are also names in the gazetteer: never a gazetteer match on their own.
GAZ_STOP = {"this", "that", "these", "same", "main", "phase", "base", "area", "house", "church", "empire", "valley",
            "grand", "canon", "error", "media", "school", "state", "city", "temple", "river", "island", "mount",
            "lake", "sea", "port", "road", "bridge", "villa", "fort", "tower", "wall", "gate", "hill", "cave",
            "station", "well", "spring", "mons", "via", "insula", "forum", "agora", "museum", "library", "university",
            "north", "south", "east", "west", "central", "upper", "lower", "new", "old", "great", "little", "saint"}
ADJ = re.compile(r"(an|ian|ic|ine|ish|ese)$")
# Names of institutions, projects and objects: a place name inside one is not a mention of the place.
ORGWORD = re.compile(r"\b(Museum|Universit\w*|Institute|Library|School|College|Academy|Society|Foundation|Project|Codex|"
                     r"Papyrus|Papyri|Games|Press|Centre|Center|Collection|Database|Archives?|Trust|Program(me)?)\b")
# Places of publication in citations: "(Oxford: Clarendon", "Tripoli: Libya Antiqua", "(Philadelphia, 1997)",
# "(New York; London: Penguin", "Toronto & London: Bantam", "London, 104–119.", "… Astronomy. New York.";
# and papyrus sigla ("P.Paris 19"). Never taken as mentions of the place.
PUB = re.compile(r"^\s*(?:(?:&|and|-|/|;)\s*[A-Z][\w .-]{1,25}?)?\s*(?::\s*[A-Z\d]|,\s*(?:\d{4}|[A-Z][\w.]+\s*,\s*\d{4})\s*[)\];,.]"
                 r"|,\s*\d+\s*[–-]\s*\d+\s*[.;)]|\.\s*\d*\s*$)")
SIGLUM = re.compile(r"\b(P|O|T|SB|BGU|PSI|CPR|SEG|IG|CIL|BM|Pap|Ostr|Stud\.Pal)\.\s?$")


# Part of an institution's name: "University of Leipzig", "American School of Classical Studies at Athens".
IN_ORG_NAME = re.compile(r"\b(Universit\w*|College|Institute|Museum|School|Library|Academy|Society|Foundation|Database|"
                         r"Archives?|Trust|Project|Program(?:me)?|Initiative|Fund|Centre|Center)\b"
                         r"(\s+(of|at|in|de|di|der|for|the|[A-Z][\w-]*)){0,6}\s+$")


# Places named in a modern context are not ancient-world places (the editor's rule): the city of a museum,
# library or university ("Museum of Fine Arts, Boston", "Paris, Bibliothèque nationale"), where something is
# kept now ("now in Vienna"), a conference venue ("workshop … in New York").
INST = r"(Museum|Musée|Museo|Museu|Library|Libraries|Bibliothèque|Biblioteca|Bibliothek|Universit\w*|Institute|College|Archives?|Gallery|Galleria|Collection|Sammlung|Papyrussammlung)"
MODERN_BEFORE = re.compile(INST + r"\b[^.;:()]{0,60}(,|\()\s*$"
                           r"|\b(my|our)\s+(time|stay|visit|years?|months?)\s+(in|at)\s+$"
                           r"|\b(museums?|collections?|librar(y|ies))\s+(in|at)\s+(the\s+)?$"
                           r"|\b(now|kept|held|housed|preserved|stored|today)\s+(in|at)\s+(the\s+)?$"
                           r"|\b(conference|workshop|symposium|congress|meeting|colloquium|seminar)\b[^.;]{0,80}\b(in|at)\s+$", re.I)
MODERN_AFTER = re.compile(r"^\s+([Mm]useum|University|Library)\b|^\s*,\s*(Bibliothèque|Biblioteca|Bibliothek|Staatliche|British|National|Museum|Musée|Museo|Universit|Library|"
                          r"Ägyptisches|Egyptian Museum|Archives?|Institut|K\d)")


WEB_BEFORE = re.compile(r"(https?://|www\.)\S*$", re.I)
WEB_AFTER = re.compile(r"^[\w.-]*\.(org|com|net|edu|gov|info|io|de|fr|it|gr|uk|nl|eu)\b", re.I)


def in_web_address(text, s, e):
    """A name inside a URL or a site's name ("Kerameikos.org", "…wikipedia.org/wiki/Lugdunum",
    "bitbucket.org/Eumaeus/…"): never an ancient place, person or event."""
    return bool(WEB_BEFORE.search(text[max(0, s - 120):s]) or WEB_AFTER.match(text[e:e + 40]))


def modern_context(text, s, e):
    return bool(MODERN_BEFORE.search(text[max(0, s - 120):s]) or MODERN_AFTER.match(text[e:e + 40]))


def is_publication_place(text, s, e):
    before = text[max(0, s - 6):s]
    if SIGLUM.search(text[max(0, s - 12):s]):
        return True
    return bool(PUB.match(text[e:e + 60])) and (before.endswith(("(", ". ", ", ", "; ", "& ", "and ")) or not before.strip())


def gazetteer_spans(text, index):
    toks = [(m.start(), m.end(), m.group()) for m in TOKEN.finditer(text)]
    out, i = [], 0
    while i < len(toks):
        best = None
        if cap(toks[i][2]):
            for n in range(min(MAXN, len(toks) - i), 0, -1):         # longest match first
                s, e = toks[i][0], toks[i + n - 1][1]
                if re.search(r"[.;:,()\[\]]", text[s:e]):
                    continue
                k = fold(text[s:e])
                if len(k) >= 3 and k not in GAZ_STOP and k in index:
                    best = (s, e, n)
                    break
        if best:
            out.append(best[:2])
            i += best[2]
        else:
            i += 1
    return out


def trim(text, s, e, index):
    """Trim a model span to the name: drop leading and trailing words that are not capitalised ("modern Dime",
    "city of Delos", "Mediterranean world"), and a leading adjective ("Roman Near East") when the rest is a known name."""
    words = [(m.start() + s, m.end() + s, m.group()) for m in TOKEN.finditer(text[s:e])]
    while words and (not cap(words[0][2]) or words[0][2] == "The"):
        words = words[1:]
    while words and not cap(words[-1][2]):
        words = words[:-1]
    if not words:
        return None
    rest = fold(text[words[1][0]:words[-1][1]]) if len(words) > 1 else ""
    if rest and ADJ.search(words[0][2]) and rest in index and rest not in GAZ_STOP:
        words = words[1:]
    return words[0][0], words[-1][1]


def candidates(text, index, ner):
    """-> [{s, e, text, gaz, ner: {label: score}, inner?}] for place-like spans, in text order."""
    cand = {}
    for s, e in gazetteer_spans(text, index):
        cand[(s, e)] = {"s": s, "e": e, "gaz": True, "ner": {}}
    pieces = []
    for s, e, label, score in ner:              # split "Leptiminus (Lamta)", "Nikopolis, Greece"
        for m in re.finditer(r"[^(),;/]+", text[s:e]):
            t = trim(text, s + m.start(), s + m.end(), index)
            if t:
                pieces.append((t[0], t[1], label, score))
    for s, e, label, score in pieces:
        hit = next((c for (cs, ce), c in cand.items() if cs < e and s < ce), None)
        if hit is not None:
            hit["ner"][label] = max(score, hit["ner"].get(label, 0))
            # a longer place span from the model ("Shala Valley" around "Valley") replaces the gazetteer's,
            # unless it would swallow another candidate or is an institution's name
            others = any(c is not hit and cs < e and s < ce for (cs, ce), c in cand.items())
            if (not others and e - s > hit["e"] - hit["s"] and s <= hit["s"] and e >= hit["e"]
                    and not ORGWORD.search(text[s:e])
                    and (fold(text[s:e]) in index or (label in PLACE_LABELS and score >= 0.4))):
                hit["inner"] = text[hit["s"]:hit["e"]]
                hit["s"], hit["e"] = s, e
                hit["gaz"] = fold(text[s:e]) in index
        elif label in PLACE_LABELS and not ORGWORD.search(text[s:e]):
            cand[(s, e)] = {"s": s, "e": e, "gaz": fold(text[s:e]) in index, "ner": {label: score}}
    out = sorted((c for c in cand.values()
                  if len(fold(text[c["s"]:c["e"]])) >= 3 and fold(text[c["s"]:c["e"]]) not in GAZ_STOP
                  and not (len(text[c["s"]:c["e"]]) >= 4 and text[c["s"]:c["e"]].isupper())    # "PELLA": a cited author
                  and not is_publication_place(text, c["s"], c["e"])
                  and not IN_ORG_NAME.search(text[max(0, c["s"] - 80):c["s"]])
                  and not modern_context(text, c["s"], c["e"])
                  and not in_web_address(text, c["s"], c["e"])), key=lambda c: c["s"])
    for c in out:
        c["text"] = text[c["s"]:c["e"]]
    return out
