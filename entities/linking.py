"""Linking recognised place mentions to one gazetteer entry: Pleiades, or Wikidata for modern places.

Per article, in two passes. First, mentions that can only mean one place (all their candidates within
60 km of each other) become the article's anchors. Then each mention's candidates are scored by
prominence (the gazetteer prior), whether the name is the entry's own title or English label, nearness
to the article's anchors, nearness to the places named close by in the same passage (LOCAL_*), and, for
Wikidata places, whether the model read the name as a modern place. Finally the same name gets the same link
throughout the article (one sense per article), each mention voting as clearly as its scores told the readings
apart."""
import math
import re
from collections import defaultdict

from .gazetteer import BIG
from .text import fold

TITLE_BONUS = 2.5
GEO_GENERIC = {"oasis", "valley", "river", "mount", "mountains", "lake", "island", "islands", "bay", "gulf", "plain",
               "desert", "sea", "delta", "region", "province", "of", "the"}
PRIOR_W = 0.8            # weight of prominence ...
NEAR_W = 3.0             # ... against nearness to the article's other places
LOCAL_W = 3.0            # nearness to places named in the same passage, regions and countries included
LOCAL_KM = 600           # ("Susa, Iraq": the Susa in Iran, not Segusio in Italy) ...
LOCAL_CHARS = 150        # ... counting the more the closer in the text ("Susa, Iraq ... La Tène"). It applies
# only when every located reading of the name is an ancient site: a region's, river's, sea's or modern place's
# one point says little about where it is, and a town would win over the region around it ("Fayyum", "Ganges")
SHARP = 3.0              # how sharply each mention votes for the reading it scores highest (one sense per article)
COARSE = re.compile(r"river|mountain|range|water|lake|sea|bay|gulf|coast|plain|valley|desert|island-group")


def km(a, b):
    (la1, lo1), (la2, lo2) = a, b
    r = math.pi / 180
    h = math.sin((la2 - la1) * r / 2) ** 2 + math.cos(la1 * r) * math.cos(la2 * r) * math.sin((lo2 - lo1) * r / 2) ** 2
    return 12742 * math.asin(min(1, math.sqrt(h)))


def skel(k):
    """Transliteration-insensitive form: Nikopolis ~ Nicopolis, Athenai ~ Athenae."""
    k = k.replace("k", "c").replace("ai", "ae").replace("oi", "oe").replace("ei", "i").replace("ou", "u").replace("y", "i")
    return re.sub(r"os\b", "us", k)


def title_match(p, k):
    parts = [fold(t) for t in (p["title"] or "").replace("(", "/").replace(")", "/").split("/")]
    if p.get("en"):
        parts.append(fold(p["en"]))
    parts += [fold(a) for a in p.get("aliases", ())]
    sk = skel(k)
    return any(t and (t == k or skel(t) == sk) for t in parts)


def is_site(p):
    return p["lat"] is not None and not p["id"].startswith("wd:") and not any(BIG.search(t) or COARSE.search(t) for t in p["types"])


def local_pull(cands, places, local):
    """{id: pull toward the places named near it in the same passage}. Readings within 50 km of each other
    get the same pull: it cannot tell them apart (Athens the city, the Agora Mint)."""
    raw = {i: LOCAL_W * max(math.exp(-km((places[i]["lat"], places[i]["lon"]), a) / LOCAL_KM - gap / LOCAL_CHARS)
                            for a, gap in local) if local and is_site(places[i]) else 0.0 for i in cands}
    return {i: max(raw[j] for j in cands if raw[j] and is_site(places[i])
                   and km((places[i]["lat"], places[i]["lon"]), (places[j]["lat"], places[j]["lon"])) < 50)
            if raw[i] else 0.0 for i in cands}


def score(p, k, anchors, ner_modern, ner_ancient, absorbed=(), pull=0.0):
    s = PRIOR_W * p["prior"] + pull
    if title_match(p, k) or p["id"] in absorbed:
        s += TITLE_BONUS
    if p["id"].startswith("wd:"):
        s += 2.0 * (ner_modern - ner_ancient)
    if anchors and p["lat"] is not None:
        s += NEAR_W * math.exp(-min(km((p["lat"], p["lon"]), a) for a in anchors) / 400) - 0.5
    elif p["lat"] is None and not title_match(p, k):
        s -= 0.7
    return s


def drop_modern_twins(ids, places, k):
    """Pleiades is the authority for any place known in antiquity: a modern Wikidata place is not offered
    when a Pleiades place of the same name is the same place (within 300 km; 1,500 km for regions and
    countries; or either has no coordinates). -> (ids kept, Pleiades ids that stand in for a dropped
    twin whose own title was the name, e.g. Londinium for London)."""
    ancient = [places[i] for i in ids if not i.startswith("wd:")]
    out, absorbed = [], set()
    for i in ids:
        w = places[i]
        if i.startswith("wd:"):
            twins = [p for p in ancient if p["lat"] is None or w["lat"] is None or km((p["lat"], p["lon"]), (w["lat"], w["lon"]))
                     < (1500 if any(BIG.search(t) for t in p["types"] + w["types"]) else 300)]
            if twins:
                if title_match(w, k) and not any(title_match(p, k) for p in ancient):
                    absorbed.update(p["id"] for p in twins)
                continue
        out.append(i)
    return out, absorbed


LIST_NEXT = re.compile(r"\s*(,|;|&|and\b|or\b|und\b|et\b)")


def peers(text, a, b):
    """True if the spans a and b (s, e) are items of one list ("Babylon, Egypt and Greece"): the one after the
    other follows a comma or "and", and the list goes on after it or began before them. Peers are not
    qualifiers of each other; "Susa, Iraq (Fig. 33" is a qualifier."""
    (s1, e1), (s2, e2) = sorted([a, b])
    between = text[e1:s2]
    if not re.fullmatch(r"\s*(,|and|&|or)\s*", between):
        return False
    return bool(LIST_NEXT.match(text[e2:e2 + 6])) or bool(re.search(r"(,|and|&)\s*$", text[max(0, s1 - 6):s1]))


def link_article(mentions, places, index, extra, texts=None):
    """mentions: dicts with text, ner, p (and inner). Sets cands, key, link (place id or None)."""
    anchors, local = [], defaultdict(list)
    for m in mentions:
        k = fold(m["text"])
        ids = sorted(index.get(k, ()))
        if not ids and m.get("inner") and set(k.split()) - set(fold(m["inner"]).split()) <= GEO_GENERIC:
            ids = sorted(index.get(fold(m["inner"]), ()))   # "Fayyum Oasis": the known name inside
            if ids:
                k = fold(m["inner"])
        if not ids:                                  # Wikidata places found by exact name: only as a fallback
            ids = sorted(extra.get(k, ()))
        ids, m["absorbed"] = drop_modern_twins(ids, places, k)
        m["cands"], m["key"] = ids, k
        # places named in the passage, for the local pull: every reading of a name that has few ("Egypt": the
        # region and the country), regions and countries included ("Susa, Iraq")
        if m["p"] >= 0.5 and len(ids) <= 3:
            local[m.get("uid")] += [(k, (places[i]["lat"], places[i]["lon"]), m["s"], m["e"])
                                    for i in ids if places[i]["lat"] is not None]
        # regions' representative points are too coarse to place an article
        located = [places[i] for i in ids if places[i]["lat"] is not None and not any(BIG.search(t) for t in places[i]["types"])]
        if located and m["p"] >= 0.7 and len(ids) <= 3:
            a0 = (located[0]["lat"], located[0]["lon"])
            if all(km(a0, (q["lat"], q["lon"])) < 60 for q in located):
                anchors.append(a0)
    for m in mentions:
        if not m["cands"]:
            m["link"] = None
            continue
        own = (places[m["cands"][0]]["lat"], places[m["cands"][0]]["lon"]) if len(m["cands"]) == 1 else None
        anc = [a for a in anchors if a != own] or anchors
        nm, na = m["ner"].get("modern place", 0.0), m["ner"].get("ancient place", 0.0)
        located = [i for i in m["cands"] if places[i]["lat"] is not None]
        text = (texts or {}).get(m.get("uid"), "")
        loc = [(a, max(0, s0 - m["e"], m["s"] - e0)) for k, a, s0, e0 in local[m.get("uid")]
               if k != m["key"] and not (text and peers(text, (m["s"], m["e"]), (s0, e0)))] \
            if len(located) > 1 and all(is_site(places[i]) for i in located) else []
        pull = local_pull(located, places, loc)
        sc = {i: score(places[i], m["key"], anc, nm, na, m["absorbed"], pull.get(i, 0.0)) for i in m["cands"]}
        m["link"] = max(m["cands"], key=lambda i: (sc[i], i))
        top = sc[m["link"]]
        z = sum(math.exp(SHARP * (v - top)) for v in sc.values())
        m["sense"] = {i: math.exp(SHARP * (v - top)) / z for i, v in sc.items()}
    # one sense per article: each mention votes for its readings as clearly as it told them apart
    votes = defaultdict(lambda: defaultdict(float))
    for m in mentions:
        if m["link"]:
            for i, w in m["sense"].items():
                votes[m["key"]][i] += m["p"] * w
    for m in mentions:
        if m["link"]:
            v = votes[m["key"]]
            m["link"] = max(v, key=lambda i: (v[i], i))
    return mentions
