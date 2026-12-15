"""External data for build_entities.py, downloaded once into .cache/entities/ (git-ignored).

- Pleiades (https://pleiades.stoa.org), CC BY: the places and names CSV dumps.
- Wikidata (https://www.wikidata.org), CC0, by SPARQL:
  - English labels, names and sitelink counts of items that carry a Pleiades ID (P1584);
  - modern places: countries, continents, large cities, US states, broad geographic regions;
  - exact-name lookups for the candidate names found in the journal: geographic items (with
    coordinates) and non-place readings (people, deities, mythological figures, stars).
Delete a file in .cache/entities/ (or pass --refresh to build_entities.py) to fetch it again.
"""
import json
import re
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "isaw-papers-browser (https://github.com/isawnyu/isaw-papers-browser)"}
PLEIADES = "https://atlantides.org/downloads/pleiades/dumps/"
SPARQL = "https://query.wikidata.org/sparql"


def download(url, path):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=600) as r:
        path.write_bytes(r.read())


def sparql(query, tries=5):
    data = urllib.parse.urlencode({"query": query, "format": "json"}).encode()
    for attempt in range(tries):
        try:
            req = urllib.request.Request(SPARQL, data=data, headers=UA)
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read().decode("utf-8"), strict=False)["results"]["bindings"]
        except Exception as e:  # rate limits and timeouts: wait and retry
            if attempt == tries - 1:
                raise
            print(f"  Wikidata: {e}; retrying", flush=True)
            time.sleep(15 * (attempt + 1))


def point(b):
    c = b.get("coord", {}).get("value", "")
    try:
        lon, lat = map(float, c[6:-1].split())
        return lat, lon
    except ValueError:
        return None, None


def qid(b, key="item"):
    return b[key]["value"].rsplit("/", 1)[1]


def pleiades(cache):
    for name in ("pleiades-places-latest.csv.gz", "pleiades-names-latest.csv.gz"):
        if not (cache / name).exists():
            print("  downloading", name, flush=True)
            download(PLEIADES + name, cache / name)


NAMES = """SELECT ?item ?pl ?name ?sl WHERE {
  ?item wdt:P1584 ?pl ; wikibase:sitelinks ?sl .
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name }
  FILTER(LANG(?name) IN ("en","de","fr","it","es","el","la"))
}"""
MODERN = """SELECT ?item ?name ?sl ?coord WHERE {
  %s
  ?item wikibase:sitelinks ?sl . FILTER(?sl >= %d)
  OPTIONAL { ?item wdt:P625 ?coord }
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name }
  FILTER(LANG(?name) IN ("en","de","fr","it"))
}"""
MODERN_KINDS = [
    ("?item wdt:P31/wdt:P279* wd:Q6256 .", 40, "country"),
    ("?item wdt:P31 wd:Q5107 .", 40, "continent"),
    ("?item wdt:P31/wdt:P279* wd:Q515 ; wdt:P1082 ?pop . FILTER(?pop > 150000)", 30, "city"),
    ("?item wdt:P31 wd:Q1549591 .", 60, "city"),
    ("?item wdt:P31 wd:Q1093829 ; wdt:P1082 ?pop . FILTER(?pop > 100000)", 40, "city"),
    ("?item wdt:P31 wd:Q35657 .", 40, "state"),
    ("?item wdt:P31/wdt:P279 wd:Q82794 .", 100, "region"),
]
LABELS = """SELECT ?item ?label WHERE { VALUES ?item { %s } ?item rdfs:label ?label FILTER(LANG(?label) = "en") }"""


def wikidata_places(cache):
    """-> wd_pleiades.json [[qid, pleiades id, name, sitelinks]], wd_modern.json [[qid, name, sitelinks, lat, lon, kind]],
    wd_labels.json {qid: English label}."""
    if not (cache / "wd_pleiades.json").exists():
        print("  Wikidata: names of places with a Pleiades ID", flush=True)
        rows = [[qid(b), b["pl"]["value"], b["name"]["value"], int(b["sl"]["value"])] for b in sparql(NAMES)]
        (cache / "wd_pleiades.json").write_text(json.dumps(rows, ensure_ascii=False))
    if not (cache / "wd_modern.json").exists():
        rows = []
        for where, sl, kind in MODERN_KINDS:
            print("  Wikidata: modern places,", kind, flush=True)
            try:
                for b in sparql(MODERN % (where, sl)):
                    rows.append([qid(b), b["name"]["value"], int(b["sl"]["value"]), *point(b), kind])
            except Exception as e:  # a query that times out loses only its kind of place
                print(f"  Wikidata: {kind} query failed ({e}); continuing without it")
        (cache / "wd_modern.json").write_text(json.dumps(rows, ensure_ascii=False))
    if not (cache / "wd_labels.json").exists():
        ids = sorted({r[0] for r in json.loads((cache / "wd_pleiades.json").read_text())} |
                     {r[0] for r in json.loads((cache / "wd_modern.json").read_text())})
        labels = {}
        print(f"  Wikidata: English labels of {len(ids)} places", flush=True)
        for i in range(0, len(ids), 400):
            for b in sparql(LABELS % " ".join("wd:" + q for q in ids[i:i + 400])):
                labels[qid(b)] = b["label"]["value"]
        (cache / "wd_labels.json").write_text(json.dumps(labels, ensure_ascii=False))


GEO_BY_NAME = """SELECT ?name ?item ?sl ?coord ?pl WHERE {
  VALUES ?name { %s }
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name }
  ?item wdt:P625 ?coord ; wikibase:sitelinks ?sl .
  OPTIONAL { ?item wdt:P1584 ?pl }
}"""
OTHER_BY_NAME = """SELECT ?name (MAX(?sl) AS ?best) WHERE {
  VALUES ?name { %s }
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name }
  ?item wdt:P31 ?t . VALUES ?t { wd:Q5 wd:Q178885 wd:Q22989102 wd:Q4271324 wd:Q22988604 wd:Q8928 wd:Q523
                                 wd:Q95074 wd:Q205985 wd:Q20643955 wd:Q15632617 }
  ?item wikibase:sitelinks ?sl .
} GROUP BY ?name"""


def _lit(n):
    return '"' + n.replace("\\", "\\\\").replace('"', '\\"') + '"@en'


def by_name(cache, names, batch=150):
    """Exact English-name lookups, cached per name: wd_names.json {name: [[qid, sitelinks, lat, lon, pleiades id]]}
    (geographic items) and wd_persons.json {name: sitelinks of the best-known person, deity, figure or star}."""
    geo_p, oth_p = cache / "wd_names.json", cache / "wd_persons.json"
    geo = json.loads(geo_p.read_text()) if geo_p.exists() else {}
    oth = json.loads(oth_p.read_text()) if oth_p.exists() else {}
    names = [n for n in names if len(n) < 120]
    todo = [n for n in names if n not in geo or n not in oth]
    if todo:
        print(f"  Wikidata: looking up {len(todo)} new names", flush=True)
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        values = " ".join(_lit(n) for n in part)
        found = {n: [] for n in part}
        for b in sparql(GEO_BY_NAME % values):
            lat, lon = point(b)
            if lat is not None:
                pl = b.get("pl", {}).get("value")
                found.setdefault(b["name"]["value"], []).append([qid(b), int(b["sl"]["value"]), lat, lon, pl])
        geo.update(found)
        best = {n: 0 for n in part}
        for b in sparql(OTHER_BY_NAME % values):
            best[b["name"]["value"]] = int(b["best"]["value"])
        oth.update(best)
        geo_p.write_text(json.dumps(geo, ensure_ascii=False))
        oth_p.write_text(json.dumps(oth, ensure_ascii=False))
    return geo, oth


PEOPLE_BY_NAME = """SELECT ?name ?item ?sl ?desc (GROUP_CONCAT(DISTINCT STRAFTER(STR(?t), "entity/")) AS ?types)
       (MIN(YEAR(?b)) AS ?born) (MIN(YEAR(?d)) AS ?died) (MIN(YEAR(?fl)) AS ?floruit) WHERE {
  VALUES ?name { %s }
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name }
  ?item wdt:P31 ?t ; wikibase:sitelinks ?sl .
  FILTER(?t IN (wd:Q5, wd:Q20643955, wd:Q22988604, wd:Q4271324, wd:Q21070568, wd:Q13002315, wd:Q178885, wd:Q22989102,
                wd:Q205985, wd:Q11688446, wd:Q146083))
  OPTIONAL { ?item wdt:P569 ?b } OPTIONAL { ?item wdt:P570 ?d } OPTIONAL { ?item wdt:P1317 ?fl }
  OPTIONAL { ?item schema:description ?desc FILTER(LANG(?desc) = "en") }
} GROUP BY ?name ?item ?sl ?desc"""
DEITY = {"Q178885", "Q22989102", "Q205985", "Q11688446", "Q146083"}
LEGEND = {"Q20643955", "Q22988604", "Q4271324", "Q21070568", "Q13002315"}   # biblical, Greek mythological, mythical,
#                                                       disputed-existence and legendary figures (not modern fiction)

EVENTS_BY_NAME = """SELECT ?name ?item ?sl ?desc (MIN(?y) AS ?start) (MAX(?y) AS ?end) WHERE {
  VALUES ?name { %s }
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name }
  ?item wikibase:sitelinks ?sl . FILTER(?sl > 0)
  FILTER NOT EXISTS { ?item wdt:P31 wd:Q5 }
  OPTIONAL { ?item (wdt:P580|wdt:P582|wdt:P585|wdt:P571|wdt:P576) ?date . BIND(YEAR(?date) AS ?y) }
  OPTIONAL { ?item schema:description ?desc FILTER(LANG(?desc) = "en") }
} GROUP BY ?name ?item ?sl ?desc"""
# An undated period counts as ancient when its description says so.
ANCIENT_DESC = re.compile(r"\b(ancient|antiquity|BCE?|B\.C|Roman|Greek|Greece|Egypt\w*|Hellenistic|Ptolem\w+|Seleucid|Bronze Age|"
                          r"Iron Age|Neolithic|Babylon\w*|Assyr\w*|Sumer\w*|Akkad\w*|Persian|Achaemenid|Parthian|Sasanian|"
                          r"Byzantine|late antique|pharaoh\w*|dynasty of Egypt|Etruscan|Mycenaean|Minoan|Hittite|Shang|Zhou|Han)\b", re.I)


def _variants(n):
    """Wikidata labels are case-sensitive: "late antiquity" vs "Late Antiquity"."""
    return {n, n.lower(), n[:1].upper() + n[1:], n[:1].upper() + n[1:].lower()}


def people_and_events(cache, person_names, event_names, ancient_before=1000, batch=100):
    """Exact English-name lookups, cached per name in wd_people.json and wd_events.json:
    people: {name: {"ancient": [{q, sl, desc, born, died}], "modern_sl": n, "deity_sl": n}};
    events: {name: {"ancient": [{q, sl, desc, start, end}]}} (items dated before ancient_before)."""
    out = []
    for fname, names, query, kind in (("wd_people.json", person_names, PEOPLE_BY_NAME, "person"),
                                      ("wd_events.json", event_names, EVENTS_BY_NAME, "event")):
        path = cache / fname
        got = json.loads(path.read_text()) if path.exists() else {}
        wanted = sorted({v for n in names for v in _variants(n)}) if kind == "event" else sorted(set(names))
        todo = [n for n in wanted if n not in got and len(n) < 120]
        if todo:
            print(f"  Wikidata: looking up {len(todo)} {kind} names", flush=True)
        for i in range(0, len(todo), batch):
            part = todo[i:i + batch]
            res = {n: {"ancient": [], "modern_sl": 0, "deity_sl": 0} for n in part}
            for b in sparql(query % " ".join(_lit(n) for n in part)):
                r = res.setdefault(b["name"]["value"], {"ancient": [], "modern_sl": 0, "deity_sl": 0})
                sl, q = int(b["sl"]["value"]), qid(b)
                desc = b.get("desc", {}).get("value", "")
                yr = lambda k: int(float(b[k]["value"])) if k in b and b[k]["value"] not in ("",) else None
                if kind == "person":
                    types = set(b["types"]["value"].split())
                    born, died, fl = yr("born"), yr("died"), yr("floruit")
                    undated = born is None and died is None and fl is None
                    if types & DEITY and not types & {"Q5"}:
                        r["deity_sl"] = max(r["deity_sl"], sl)
                    elif any(y is not None and y < ancient_before for y in (born, died, fl)) \
                            or (types & LEGEND and "Q5" not in types) or (undated and ANCIENT_DESC.search(desc)):
                        r["ancient"].append({"q": q, "sl": sl, "desc": desc, "born": born, "died": died})
                    else:
                        r["modern_sl"] = max(r["modern_sl"], sl)
                else:
                    start, end = yr("start"), yr("end")
                    if (start is not None and start < ancient_before) or (start is None and ANCIENT_DESC.search(desc)):
                        r["ancient"].append({"q": q, "sl": sl, "desc": desc, "start": start, "end": end})
                    elif start is not None:
                        r["modern_sl"] = max(r["modern_sl"], sl)
            got.update(res)
            path.write_text(json.dumps(got, ensure_ascii=False))
        if kind == "event":                        # each name gets the items found under any of its case variants
            merged = {}
            for n in names:
                seen, anc = set(), []
                for v in _variants(n):
                    for h in got.get(v, {}).get("ancient", []):
                        if h["q"] not in seen:
                            seen.add(h["q"]); anc.append(h)
                merged[n] = {"ancient": anc, "modern_sl": max((got.get(v, {}).get("modern_sl", 0) for v in _variants(n)), default=0)}
            got = merged
        out.append(got)
    return out
