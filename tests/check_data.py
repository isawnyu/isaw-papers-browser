#!/usr/bin/env python3
"""Validate the generated files: data.js (format, order, links, published articles only),
related.js (matches data.js; cf. links well-formed and cross-article) and entities.js
(matches data.js; places well-formed; every mention a span of its passage).

  python3 tests/check_data.py

Standard library only; runs in CI on every push. Exits 1 with a list of problems.
"""
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repo
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jsdata  # noqa: E402
from build import UNPUBLISHED, sortkey  # noqa: E402  (build.py imports lxml only when rebuilding)
from build_related import PER_ARTICLE, PER_PASSAGE  # noqa: E402  (heavy imports happen only when building)

ID = re.compile(r"^\d+(-\d+)?$")
HANDLE = re.compile(r"^https://hdl\.handle\.net/2333\.1/[0-9a-z]+$")
KINDS = {"abstract", "body", "note", "bibliography", "caption", "table"}  # title/author are added by app.js


def check_data(data):
    problems = []
    p = problems.append
    if not isinstance(data.get("built"), str):
        p("missing 'built' timestamp")
    arts = data.get("articles")
    if not isinstance(arts, list) or not arts:
        return problems + ["no articles"]
    if data.get("version") != jsdata.version_of(arts):
        p("'version' does not match the articles (edited by hand? rebuild with build.py)")
    ids = [a.get("id") for a in arts]
    if len(set(ids)) != len(ids):
        p("duplicate article ids")
    if all(isinstance(i, str) and ID.match(i) for i in ids) and ids != sorted(ids, key=sortkey):
        p("articles are not in id order")
    for a in arts:
        aid = a.get("id")
        where = f"article {aid}"
        if not (isinstance(aid, str) and ID.match(aid)):
            p(f"{where}: bad id")
            continue
        if a.get("published") is not True or aid in UNPUBLISHED:
            p(f"{where}: unpublished article in data.js (built with --include-unpublished?)")
        if not (isinstance(a.get("title"), str) and a["title"].strip()):
            p(f"{where}: no title")
        if not (isinstance(a.get("authors"), list) and all(isinstance(x, str) and x for x in a["authors"])):
            p(f"{where}: bad authors")
        if a.get("year") is not None and not re.fullmatch(r"\d{4}", str(a["year"])):
            p(f"{where}: bad year {a['year']!r}")
        h = a.get("handle")
        if h is not None and not HANDLE.match(h):
            p(f"{where}: bad handle {h!r}")
        if "volume_handle" in a:
            if h is not None or "-" not in aid:
                p(f"{where}: volume_handle on an article that has its own handle or is not a contribution")
            elif a["volume_handle"] is not None and not HANDLE.match(a["volume_handle"]):
                p(f"{where}: bad volume_handle")
        units = a.get("units")
        if not isinstance(units, list):
            p(f"{where}: no units list")
            continue
        for i, u in enumerate(units):
            if not (isinstance(u, list) and len(u) == 4 and all(isinstance(x, str) for x in u)):
                p(f"{where} unit {i}: not [kind, anchor, section, text]")
            elif u[0] not in KINDS:
                p(f"{where} unit {i}: unknown kind {u[0]!r}")
            elif len(u[3]) < 2:
                p(f"{where} unit {i}: empty text")
    return problems


def check_related(rel, data):
    problems = []
    p = problems.append
    if rel.get("data_version") != data.get("version"):
        return [f"related.js was built from data version {rel.get('data_version')}, data.js is "
                f"{data.get('version')}: rebuild with build_related.py"]
    if not isinstance(rel.get("method"), dict) or not isinstance(rel.get("related"), dict):
        return ["related.js lacks 'method' or 'related'"]
    uids = {jsdata.uid(a["id"], i) for a in data["articles"] for i in range(len(a["units"]))}
    art = lambda u: u.rsplit(".", 1)[0]  # noqa: E731
    for src, cfs in rel["related"].items():
        where = f"cf. of {src}"
        if src not in uids:
            p(f"{where}: no such passage")
            continue
        if not (isinstance(cfs, list) and 1 <= len(cfs) <= PER_PASSAGE):
            p(f"{where}: needs 1 to {PER_PASSAGE} entries")
            continue
        scores = []
        for c in cfs:
            if not (isinstance(c, list) and len(c) == 3 and isinstance(c[0], str) and isinstance(c[1], (int, float))
                    and isinstance(c[2], list) and all(isinstance(t, str) and t for t in c[2])):
                p(f"{where}: entry not [uid, score, [terms]]: {c!r}")
                continue
            if c[0] not in uids:
                p(f"{where}: links to missing passage {c[0]}")
            if art(c[0]) == art(src):
                p(f"{where}: links within its own article ({c[0]})")
            scores.append(c[1])
        if scores != sorted(scores, reverse=True):
            p(f"{where}: not best first")
        per = [art(c[0]) for c in cfs if isinstance(c, list) and c]
        if any(per.count(x) > PER_ARTICLE for x in set(per)):
            p(f"{where}: more than {PER_ARTICLE} from one article")
    return problems


ENTITY_ID = {"places": re.compile(r"^(\d+|wd:Q\d+|name:.+)$"), "people": re.compile(r"^(Q\d+|name:.+)$"),
             "events": re.compile(r"^(Q\d+|name:.+)$")}


def check_entities(ent, data):
    problems = []
    p = problems.append
    if ent.get("data_version") != data.get("version"):
        return ["entities.js was built from another data.js (rebuild with build_entities.py)"]
    texts = {}
    for a in data["articles"]:
        texts[f"{a['id']}.title"] = a["title"]
        for i, u in enumerate(a["units"]):
            texts[jsdata.uid(a["id"], i)] = u[3]
    for kind, idre in ENTITY_ID.items():
        ev = ent.get("method", {}).get(kind, {}).get("evaluation", {})
        if not all(k in ev.get("all", {}) for k in ("precision", "recall", "passages")) or "accuracy" not in ev.get("linking", {}):
            p(f"entities.js: method.{kind}.evaluation incomplete")
        xs = ent.get(kind)
        if not isinstance(xs, list) or not xs:
            p(f"entities.js: no {kind}")
            continue
        ids = [x.get("id") for x in xs]
        if len(set(ids)) != len(ids):
            p(f"entities.js: duplicate {kind} ids")
        for x in xs:
            if not (isinstance(x.get("id"), str) and idre.match(x["id"]) and x.get("label")):
                p(f"entities.js: bad {kind} entry {x!r:.80}")
            if ("lat" in x) != ("lon" in x) or ("lat" in x and not (-90 <= x["lat"] <= 90 and -180 <= x["lon"] <= 180)):
                p(f"entities.js: bad coordinates for {x.get('id')}")
            if kind == "places" and x.get("id", "").isdigit() and x.get("uri") != f"https://pleiades.stoa.org/places/{x['id']}":
                p(f"entities.js: {x['id']} should link to its Pleiades page")
            if kind != "places" and x.get("id", "").startswith("Q") and x.get("uri") != f"https://www.wikidata.org/wiki/{x['id']}":
                p(f"entities.js: {kind} {x['id']} should link to Wikidata")
            d = x.get("dates")
            if d is not None and not (isinstance(d, list) and len(d) == 2 and all(v is None or isinstance(v, int) for v in d)
                                      and (None in d or d[0] <= d[1])):
                p(f"entities.js: bad dates for {x.get('id')}: {d!r}")
            if "dates_from" in x and (kind != "events" or d is None):
                p(f"entities.js: dates_from without dates for {x.get('id')}")
        used = set()
        for uid, ms in ent.get("mentions", {}).get(kind, {}).items():
            t = texts.get(uid)
            if t is None:
                p(f"entities.js: {kind} mentions for unknown passage {uid}")
                continue
            last = -1
            for m in ms:
                if not (isinstance(m, list) and len(m) == 4 and 0 <= m[0] < len(xs) and 0 <= m[1] < m[2] <= len(t)
                        and 0 <= m[3] <= 100):
                    p(f"entities.js: {kind} {uid}: bad mention {m}")
                    continue
                if m[1] < last:
                    p(f"entities.js: {kind} {uid}: mentions not in text order")
                last = m[1]
                used.add(m[0])
        if len(used) != len(xs):
            p(f"entities.js: {len(xs) - len(used)} {kind} with no mention")
    return problems


PARSED_COLS = ["entry", "kind", "type", "authors", "editors", "year", "title", "container", "volume", "series",
               "place", "publisher", "pages", "cite_key", "source"]


def check_bibliography(bib, data):
    """bibliography.js against data.js, and bibliography/parsed.tsv (the fields read by Claude Opus 5.5)."""
    import csv
    import hashlib
    import re
    import unicodedata
    problems = []
    p = problems.append
    if bib.get("data_version") != data.get("version"):
        return ["bibliography.js was built from another data.js (rebuild with build_bibliography.py)"]
    rows = list(csv.reader((jsdata.ROOT / "bibliography" / "parsed.tsv").open(encoding="utf-8"), delimiter="\t"))
    if rows[0] != PARSED_COLS:
        return ["bibliography/parsed.tsv: unexpected columns"]
    parsed = {}
    for r in rows[1:]:
        if len(r) != len(PARSED_COLS):
            p(f"parsed.tsv: row with {len(r)} fields: {r[:2]}")
            continue
        d = dict(zip(PARSED_COLS, r))
        if d["kind"] not in ("m", "e", "r", "d", "x") or d["type"] not in ("a", "b", "c", "t", "w", "o"):
            p(f"parsed.tsv: {d['entry']}: bad kind or type")
        if d["source"] != "Claude Opus 5.5":
            p(f"parsed.tsv: {d['entry']}: source must name the model")
        if d["kind"] != "x" and not d["title"]:
            p(f"parsed.tsv: {d['entry']}: no title")
        parsed[d["entry"]] = d
    def norm(s):
        s = unicodedata.normalize("NFKD", s)
        s = "".join(c for c in s if not unicodedata.combining(c))
        s = re.sub(r"[“”„«»\"‘’'`´]", "", s)
        return re.sub(r"\s+", " ", re.sub(r"[–—‒‑-]", "-", s)).strip().lower()
    units, copied, checked = {}, 0, 0
    for a in data["articles"]:
        for i, u in enumerate(a["units"]):
            if u[0] != "bibliography":
                continue
            uid = jsdata.uid(a["id"], i)
            k = hashlib.sha1(u[3].encode("utf-8")).hexdigest()[:12]
            d = parsed.get(k)
            if d is None:
                p(f"parsed.tsv: no row for bibliography passage {uid}")
                continue
            units[uid] = d["kind"]
            if d["kind"] != "x":
                checked += 1
                copied += norm(d["title"]) in norm(u[3])
    # titles are copied as written: a few are built from the entry ("Review of …") or joined over two passages
    if checked and copied / checked < 0.98:
        p(f"parsed.tsv: only {copied} of {checked} titles occur in their entries")
    seen = {}
    wids = set()
    for w in bib.get("works", []):
        wids.add(w.get("id"))
        if not w.get("entries") or not w.get("articles"):
            p(f"bibliography.js: work {w.get('id')} has no entries or articles")
            continue
        arts = set()
        for e in w["entries"]:
            if not e.get("fields", {}).get("title"):
                p(f"bibliography.js: {w['id']}: entry without title")
            for uid in e.get("uids", []):
                if uid not in units:
                    p(f"bibliography.js: {w['id']}: {uid} is not a bibliography passage")
                elif units[uid] == "x":
                    p(f"bibliography.js: {w['id']}: {uid} is not an entry (kind x)")
                if uid in seen:
                    p(f"bibliography.js: {uid} in two works ({seen[uid]}, {w['id']})")
                seen[uid] = w["id"]
                arts.add(uid.rsplit(".", 1)[0])
        if arts != set(w["articles"]):
            p(f"bibliography.js: {w['id']}: articles do not match its entries")
    missing = [u for u, k in units.items() if k != "x" and u not in seen]
    if missing:
        p(f"bibliography.js: {len(missing)} entries in no work, e.g. {missing[:5]}")
    for person in bib.get("people", []):
        if any(wid not in wids for wid, _ in person.get("works", [])):
            p(f"bibliography.js: {person.get('name')}: unknown work")
    m = bib.get("method", {})
    if not all(k in m.get("split", {}) for k in ("checked", "right")) or not all(k in m.get("group", {}) for k in ("pairs", "pairs_right", "missed")):
        p("bibliography.js: method (measured quality) incomplete")
    return problems


def main():
    data = jsdata.read(jsdata.DATA, jsdata.DATA_VAR)
    if data is None:
        print("data.js missing or not window.ISAW_DATA = {...};")
        return 1
    problems = check_data(data)
    rel = jsdata.read(jsdata.RELATED, jsdata.RELATED_VAR)
    if rel is None:
        problems.append("related.js missing or not window.ISAW_RELATED = {...}; (build with build_related.py)")
    elif not problems:
        problems += check_related(rel, data)
    ent = jsdata.read(jsdata.ENTITIES, jsdata.ENTITIES_VAR)
    if ent is None:
        problems.append("entities.js missing or not window.ISAW_ENTITIES = {...}; (build with build_entities.py)")
    elif not problems:
        problems += check_entities(ent, data)
    bib = jsdata.read(jsdata.BIBLIOGRAPHY, jsdata.BIBLIOGRAPHY_VAR)
    if bib is None:
        problems.append("bibliography.js missing or not window.ISAW_BIBLIOGRAPHY = {...}; (build with build_bibliography.py)")
    elif not problems:
        problems += check_bibliography(bib, data)
    if problems:
        print(f"{len(problems)} problem(s):")
        print("\n".join("  " + x for x in problems[:100]))
        return 1
    n = sum(len(a["units"]) for a in data["articles"])
    links = sum(len(v) for v in rel["related"].values())
    print(f"data.js OK: {len(data['articles'])} articles, {n} units, version {data['version']}\n"
          f"related.js OK: {len(rel['related'])} passages with cf., {links} links\n"
          "entities.js OK: " + ", ".join(f"{len(ent[k])} {k}" for k in ENTITY_ID) + "\n"
          f"bibliography.js OK: {len(bib['works'])} works, {len(bib['people'])} people")
    return 0


if __name__ == "__main__":
    sys.exit(main())
