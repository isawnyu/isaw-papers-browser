#!/usr/bin/env python3
"""Validate the generated files: data.js (format, order, links, published articles only)
and related.js (matches data.js; cf. links well-formed and cross-article).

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
    if problems:
        print(f"{len(problems)} problem(s):")
        print("\n".join("  " + x for x in problems[:100]))
        return 1
    n = sum(len(a["units"]) for a in data["articles"])
    links = sum(len(v) for v in rel["related"].values())
    print(f"data.js OK: {len(data['articles'])} articles, {n} units, version {data['version']}\n"
          f"related.js OK: {len(rel['related'])} passages with cf., {links} links")
    return 0


if __name__ == "__main__":
    sys.exit(main())
