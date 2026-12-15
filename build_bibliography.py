"""Build bibliography.js (window.ISAW_BIBLIOGRAPHY): the works cited in ISAW Papers and their authors.

Inputs, all in this folder (no source files needed):
  data.js                  the bibliography passages (units of kind "bibliography")
  bibliography/parsed.tsv  each distinct entry split into fields, by Claude Opus 5.5, keyed by sha1(text)[:12]
  bibliography/links.json  the outside links of each entry (DOI, WorldCat, …), by passage uid (build.py)

Entries are grouped into works:
  - same title and same author (or editor) surnames → one work, across articles and years
    (reprints and new editions; edition statements such as "2nd ed." are ignored);
  - unless one article lists two such entries as separate items (different year or volume):
    then that title is split by year and volume everywhere (Hephaestion vol. 1 and 2, UNESCO 1992 and 2001);
  - titles of fewer than three words ("The Coins", "Preface") must also share the container;
  - a shared DOI or WorldCat number joins entries only when their titles also mostly agree
    (some articles link a journal article to the journal's WorldCat record);
  - a title that is the word-for-word beginning of another (five words or more: a subtitle left off) or the
    same title with nearly the same names ("Weinberg, G. et al.", a co-author's name spelt differently) joins,
    if no article cites both; but not "…, Part III" or "(Vol. I)" with the whole set.
  Measured 2026-12-15 on this data: 184 merged pairs, all checked by hand, all the same work; about 13 pairs of
  the same work left apart (misspelt names or titles, a changed preposition), so roughly 93% found.
Lines that are not bibliography entries (kind x in parsed.tsv) are left out.

    python3 build_bibliography.py            # writes bibliography.js if it changed
    python3 build_bibliography.py --pairs N  # print N random merged pairs and N near misses, for checking
"""
import argparse
import collections
import csv
import hashlib
import json
import random
import re
import sys
import unicodedata

import jsdata

PARSED = jsdata.ROOT / "bibliography" / "parsed.tsv"
LINKS = jsdata.ROOT / "bibliography" / "links.json"
OUT = jsdata.BIBLIOGRAPHY
VAR = jsdata.BIBLIOGRAPHY_VAR
SOURCE = "Claude Opus 5.5"
# How the fields and the grouping were made, and how well, as measured by hand (see the docstring and README).
METHOD = {
    "split": {"by": SOURCE, "how": "each entry read and split into fields in a working session, without an API; "
                                    "titles and names copied as written",
              "checked": 200, "right": 199,
              "note": "200 entries drawn at random and compared field by field with the entry as written; "
                      "in one, a series name had been separated from a title using outside knowledge (corrected)"},
    "group": {"by": "rules in build_bibliography.py", "pairs": 184, "pairs_right": 184, "missed": 13,
              "note": "every merged pair checked by hand; pairs of the same work left apart estimated from "
                      "near misses (titles sharing most words and an author)"},
}
FIELDS = ["kind", "type", "authors", "editors", "year", "title", "container", "volume", "series",
          "place", "publisher", "pages"]


def entry_key(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def fold(s):
    s = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in s if not unicodedata.combining(c))


EDITION = re.compile(r"[.,;:]?\s*\(?\b(\d+(st|nd|rd|th|e)|second|third|fourth|fifth|revised|rev\.|new|augmented|updated)"
                     r"\b[^.]*?\b(ed\.?|edn|edition)\)?\.?\s*$", re.I)
VOLS = re.compile(r"[.,;:]?\s*\(?\b\d+\s+vols?\.?\)?\.?\s*$", re.I)
PART = {"part", "pars", "vol", "vols", "volume", "volumen", "band", "bd", "teil", "tome", "fasc", "fascicule", "book", "libro"}
ARTICLES = {"the", "a", "an", "le", "la", "les", "l", "der", "die", "das", "il", "lo", "gli", "el", "los", "las"}
PARTICLE = re.compile(r"^(van der|van den|van|von|de la|de|den|der|du|ter|le|la|di|da)\s+")


def title_norm(t):
    t = EDITION.sub("", VOLS.sub("", EDITION.sub("", t)))
    return " ".join(w for w in re.sub(r"[^\w]+", " ", fold(t)).split() if w not in ARTICLES)


def surnames(row):
    out = set()
    for n in (row["authors"] or row["editors"]).split("; "):
        n = PARTICLE.sub("", fold(n.replace(" et al.", "").split(",")[0]).strip())
        n = re.sub(r"[^\w]+", "", n)
        if n:
            out.add(n)
    return tuple(sorted(out))


def year_norm(y):
    m = re.search(r"\d{4}", y)
    return m.group(0) if m else fold(y).strip()


def ids_of(links):
    out = set()
    for h in links:
        m = re.search(r"(?:doi\.org/|doi:)(10\.\S+)", h, re.I)
        if m:
            out.add("doi:" + fold(m.group(1)).rstrip("."))
        m = re.search(r"worldcat\.org/(?:title/[^/]+/)?oclc/(\d+)", h)
        if m:
            out.add("oclc:" + m.group(1))
    return out


def jaccard(a, b):
    a, b = set(a.split()), set(b.split())
    return len(a & b) / max(1, len(a | b))


def person_key(name):
    """"Surname, I." → surname and first initial, folded: one author across spellings of the given names."""
    sur, _, rest = name.partition(",")
    ini = re.sub(r"[^\w]", "", fold(rest))[:1]
    return re.sub(r"[^\w]", "", fold(PARTICLE.sub("", sur.strip().casefold()))) + ("|" + ini if ini else "")


def load():
    data = jsdata.read(jsdata.DATA, jsdata.DATA_VAR)
    if data is None:
        sys.exit("data.js missing or malformed: run build.py first")
    parsed = {r["entry"]: r for r in csv.DictReader(PARSED.open(encoding="utf-8"), delimiter="\t")}
    links = json.loads(LINKS.read_text(encoding="utf-8"))
    if links.get("data_version") != data["version"]:
        sys.exit("bibliography/links.json is from another data.js: run build.py first")
    return data, parsed, links["links"]


def group(data, parsed, links):
    """entries: key → {row, cites: [(uid, article id)], ids}; returns entries and a list of works (lists of keys)."""
    entries = collections.OrderedDict()
    missing = []
    for a in data["articles"]:
        for i, u in enumerate(a["units"]):
            if u[0] != "bibliography":
                continue
            k = entry_key(u[3])
            if k not in parsed:
                missing.append(jsdata.uid(a["id"], i))
                continue
            e = entries.setdefault(k, {"row": parsed[k], "cites": [], "ids": set()})
            uid = jsdata.uid(a["id"], i)
            e["cites"].append((uid, a["id"]))
            e["ids"] |= ids_of(links.get(uid, []))
    if missing:
        print(f"warning: {len(missing)} bibliography passages have no entry in parsed.tsv, e.g. {missing[:5]}")
    keys = [k for k, e in entries.items() if e["row"]["kind"] != "x"]

    parent = {k: k for k in keys}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(a, b):
        parent[find(b)] = find(a)

    # 1. same title and names
    buckets = collections.defaultdict(list)
    for k in keys:
        r = entries[k]["row"]
        t = title_norm(r["title"])
        if len(t) < 4:
            continue
        b = (t, surnames(r))
        if len(t.split()) < 3:
            b += (title_norm(r["container"]),)
        buckets[b].append(k)
    for ks in buckets.values():
        sub = lambda k: year_norm(entries[k]["row"]["year"])
        by_article = collections.defaultdict(set)
        for k in ks:
            for _, art in entries[k]["cites"]:
                by_article[art].add(sub(k))
        split = any(len(s) > 1 for s in by_article.values())
        first = {}
        for k in ks:
            s = sub(k) if split else None
            if s in first:
                union(first[s], k)
            else:
                first[s] = k
    # 2. shared DOI / WorldCat number with agreeing titles
    by_id = collections.defaultdict(list)
    for k in keys:
        for i in entries[k]["ids"]:
            by_id[i].append(k)
    for ks in by_id.values():
        for k in ks[1:]:
            ta, tb = title_norm(entries[ks[0]]["row"]["title"]), title_norm(entries[k]["row"]["title"])
            if jaccard(ta, tb) >= 0.6 and not (set(ta.split()) ^ set(tb.split())) & PART:
                union(ks[0], k)
    # 3. one title a word-for-word beginning of the other (at least five words: a subtitle left off; not when the
    #    longer one goes on with a part or volume number), or the
    #    same title with one list of names inside the other ("Weinberg, G. et al.", an ancient author added),
    #    provided no article cites both
    def members():
        g = collections.defaultdict(list)
        for k in keys:
            g[find(k)].append(k)
        return g
    g = members()
    arts = {r: {a for k in ks for _, a in entries[k]["cites"]} for r, ks in g.items()}
    by_name = collections.defaultdict(set)
    for k in keys:
        for n in surnames(entries[k]["row"]):
            by_name[n].add(k)
    for ks in by_name.values():
        ks = sorted(ks)
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                ra, rb = find(a), find(b)
                if ra == rb or arts[ra] & arts[rb]:
                    continue
                ta, tb = title_norm(entries[a]["row"]["title"]).split(), title_norm(entries[b]["row"]["title"]).split()
                na, nb = set(surnames(entries[a]["row"])), set(surnames(entries[b]["row"]))
                short, long_ = sorted((ta, tb), key=len)
                close = na <= nb or nb <= na or (min(len(na), len(nb)) >= 3 and len(na & nb) / len(na | nb) >= 0.75)
                same = ta == tb and len(ta) >= 3 and close
                prefix = (len(short) >= 5 and long_[:len(short)] == short and na == nb
                          and long_[len(short)] not in PART)     # "…, Part III", "(Vol. I)": one volume of a set
                if same or prefix:
                    parent[rb] = ra
                    arts[ra] |= arts.pop(rb)
    return entries, list(members().values())


def completeness(row):
    return sum(1 for f in FIELDS if row[f])


def build(data, parsed, links):
    entries, works = group(data, parsed, links)
    titles = {a["id"]: a["title"] for a in data["articles"]}
    out_works = []
    for ks in works:
        ks = sorted(ks, key=lambda k: (-len(entries[k]["cites"]), -completeness(entries[k]["row"]), k))
        w = {"entries": []}       # the work's fields are those of its first entry (most cited, then most complete)
        for k in ks:
            r = entries[k]["row"]
            w["entries"].append({"key": k, "fields": {f: r[f] for f in FIELDS if r[f]},
                                 "cite_key": r["cite_key"], "uids": [u for u, _ in entries[k]["cites"]],
                                 "links": sorted({h for u, _ in entries[k]["cites"] for h in links.get(u, [])})})
        w["articles"] = sorted({a for k in ks for _, a in entries[k]["cites"]},
                               key=lambda a: [int(x) for x in re.findall(r"\d+", a)])
        out_works.append(w)
    main = lambda w: w["entries"][0]["fields"]
    out_works.sort(key=lambda w: (fold(main(w).get("authors") or main(w).get("editors") or "~"), main(w).get("year", ""),
                                  fold(main(w)["title"])))
    for i, w in enumerate(out_works):
        w["id"] = f"w{i + 1}"
    # people: authors and editors of the cited works
    people = collections.OrderedDict()
    for w in out_works:
        for role in ("authors", "editors"):
            for e in w["entries"]:
                for n in e["fields"].get(role, "").split("; "):
                    n = n.replace(" et al.", "").strip()
                    if not n:
                        continue
                    p = people.setdefault(person_key(n), {"names": collections.Counter(), "works": {}})
                    p["names"][n] += 1
                    p["works"].setdefault(w["id"], set()).add(role[:-1])
    out_people = []
    for key, p in people.items():
        out_people.append({"key": key, "name": p["names"].most_common(1)[0][0],
                           "variants": sorted(n for n in p["names"] if n != p["names"].most_common(1)[0][0]),
                           "works": [[wid, sorted(r)] for wid, r in p["works"].items()]})
    out_people.sort(key=lambda p: fold(p["name"]))
    return {"data_version": data["version"], "source": SOURCE, "method": METHOD,
            "articles": titles, "works": out_works, "people": out_people}


def show_pairs(data, parsed, links, n):
    entries, works = group(data, parsed, links)
    rnd = random.Random(20261215)
    merged = [(a, b) for ks in works for i, a in enumerate(ks) for b in ks[i + 1:]]
    print(f"{len(merged)} merged pairs; sample of {min(n, len(merged))}:")
    for a, b in rnd.sample(merged, min(n, len(merged))):
        for k in (a, b):
            r = entries[k]["row"]
            print(f"  {r['year']:>10} | {(r['authors'] or r['editors'])[:40]:40} | {r['title'][:80]}")
        print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pairs", type=int, help="print a sample of merged pairs instead of building")
    args = ap.parse_args()
    data, parsed, links = load()
    if args.pairs:
        return show_pairs(data, parsed, links, args.pairs)
    obj = build(data, parsed, links)
    old = jsdata.read(OUT, VAR)
    n_entries = sum(len(w["entries"]) for w in obj["works"])
    print(f"bibliography.js: {n_entries} entries, {len(obj['works'])} works, {len(obj['people'])} people")
    if old is not None and {k: v for k, v in old.items() if k != "built"} == obj:
        print("unchanged")
        return
    obj = {"built": jsdata.now(), **obj}
    jsdata.write(OUT, VAR, obj)


if __name__ == "__main__":
    main()
