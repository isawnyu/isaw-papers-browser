"""Dates for named periods from PeriodO (perio.do, CC0), a gazetteer of scholarly period definitions.

Used for events and periods that Wikidata does not date (most periods are not linked to Wikidata at all:
"Ptolemaic period", "Ur III period"). A name is matched to every PeriodO definition with that English
label (case, accents and a trailing "period"/"times"/"era"/"age" ignored; Graeco/Greco, Seleukid/Seleucid,
Latène/La Tène, "Twenty-sixth" ~ "26th", dates after a comma in the label dropped), and dated by the median start and the median end of those
definitions, since authorities disagree. "Early", "middle" and "late X" without a definition of their own
take the first, middle or last third of X. The dates are approximate and are shown as such."""
import json
import re
import statistics
import unicodedata

from .sources import UA

URL = "https://data.perio.do/d.json"
GENERIC = re.compile(r"\s+(period|periods|times|era|epoch|age)$")
THIRDS = {"early": (0, 1 / 3), "middle": (1 / 3, 2 / 3), "mid": (1 / 3, 2 / 3), "high": (1 / 3, 2 / 3), "late": (2 / 3, 1)}
ORDINALS = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
                                       "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth".split(), 1)}
TENS = {"twenty": 20, "thirty": 30}
TENS_ORD = {"twentieth": 20, "thirtieth": 30}
SPELL = [(r"\bgraeco\b", "greco"), (r"\bseleukid\b", "seleucid"), (r"\blatene\b", "la tene"), (r"\bptolemaic times\b", "ptolemaic")]


def _ordinal(m):
    w = m.group(0)
    if w in ORDINALS:
        n = ORDINALS[w]
    elif w in TENS_ORD:
        n = TENS_ORD[w]
    else:
        t, u = w.split(" ")
        n = TENS[t] + ORDINALS[u]
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def key(label):
    k = "".join(c for c in unicodedata.normalize("NFKD", label.lower()) if not unicodedata.combining(c))
    k = re.sub(r"[-–]", " ", k)
    k = re.sub(r"\s+", " ", k).strip()
    k = re.sub(r"^the ", "", k)
    k = re.sub(r",\s*(ca\.?\s*)?\d.*$", "", k)          # "Twentieth Dynasty, 1200-ca. 1070 B.C."
    for a, b in SPELL:
        k = re.sub(a, b, k)
    k = re.sub(r"\b(twenty|thirty) (" + "|".join(ORDINALS) + r")\b|\b(" + "|".join(list(ORDINALS) + list(TENS_ORD)) + r")\b",
               _ordinal, k)
    return GENERIC.sub("", k)


def _year(t):
    for k in ("in", "latest", "earliest"):
        v = (t or {}).get(k)
        if isinstance(v, dict):
            for kk in ("year", "latestYear", "earliestYear"):
                if v.get(kk) not in (None, ""):
                    return int(v[kk])
    return None


def load(cache):
    """-> {key: [(start, end), ...]} over all PeriodO definitions with an English label and both ends."""
    path = cache / "periodo.json"
    if not path.exists():
        print("  downloading PeriodO", flush=True)
        import urllib.request
        import zstandard                      # the server sends the dataset zstd-compressed, asked or not
        with urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=600) as r:
            body = r.read()
        if r.headers.get("Content-Encoding") == "zstd" or body[:4] == b"\x28\xb5\x2f\xfd":
            body = zstandard.ZstdDecompressor().stream_reader(body).read()
        path.write_bytes(body)
    index = {}
    for auth in json.loads(path.read_text())["authorities"].values():
        for p in auth["periods"].values():
            labels = {p.get("label", "")}
            for lang, ls in p.get("localizedLabels", {}).items():
                if lang.startswith("en"):
                    labels.update(ls)
            s, e = _year(p.get("start")), _year(p.get("stop"))
            if s is None or e is None or s > e:
                continue
            for lab in labels:
                if lab:
                    index.setdefault(key(lab), []).append((s, e))
    return index


def dates(index, label):
    """-> (start, end, number of definitions) or None. Years as integers, BCE negative."""
    k = key(label)
    part = (0, 1)
    if k not in index:
        m = re.match(r"(early|middle|mid|high|late) (.*)", k)
        if not m or key(m.group(2)) not in index:
            return None
        part, k = THIRDS[m.group(1)], key(m.group(2))
    ds = index[k]
    s, e = statistics.median(a for a, _ in ds), statistics.median(b for _, b in ds)
    return round(s + (e - s) * part[0]), round(s + (e - s) * part[1]), len(ds)
