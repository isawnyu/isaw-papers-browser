#!/usr/bin/env python3
"""Build data.js, the search index of the ISAW Papers browser.

Reads isaw-papers-*/isaw-papers-*.xhtml READ-ONLY from the local directory
../isaw-papers/ (or --source PATH) and writes data.js: a JS assignment
(window.ISAW_DATA = {...};) so that index.html also works when opened from disk.

  python3 build.py [--source PATH] [--include-unpublished]

- The source files are not needed to work on the interface: data.js is committed.
  If they are not found, nothing is rebuilt and the script exits successfully.
- If the indexed content is unchanged, data.js is left as is (no timestamp-only diffs).
- If any article fails to parse, nothing is written and the script exits with an error,
  so an article can never silently drop out of the published index.
- Articles in UNPUBLISHED are left out unless --include-unpublished is given.
  data.js is committed and served on GitHub Pages: never commit a build made with
  --include-unpublished.

Requires lxml (pip install lxml). The data.js format is described in CLAUDE.md.
data.js carries a content "version"; related.js (build_related.py) must be rebuilt
whenever data.js changes.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import jsdata

DEFAULT_SOURCE = jsdata.ROOT.parent / "isaw-papers"
TARGET = jsdata.DATA

# Article ids not yet published. Remove an id when the article goes live on AWDL.
UNPUBLISHED = {"29-5", "29-6", "29-8", "30", "30-2", "30-5", "30-7", "30-9"}

FNAME = re.compile(r"^isaw-papers-(\d+(?:-\d+)?)\.xhtml$")   # skips working copies such as *.no_p_ids.xhtml
HANDLE = re.compile(r"hdl\.handle\.net/2333\.1/[0-9a-z]+$")
HEADINGS = {"h1", "h2", "h3", "h4", "h5"}
BLOCKS = {"p", "ul", "ol", "table", "div", "blockquote", "figure"}
# Section headings that mark notes / bibliography when ids and classes do not.
HEAD_KIND = [(re.compile(r"^(foot)?notes$", re.I), "note"),
             (re.compile(r"^(bibliography|works cited|titles cited|references|works cited and abbreviations)$", re.I),
              "bibliography")]


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def text(el):
    return norm("".join(el.itertext()))


def sortkey(aid):
    return tuple(int(x) for x in aid.split("-"))


def ancestors(el):
    return [a for a in el.iterancestors() if isinstance(a.tag, str)]


def kind_from_ancestors(el):
    """note / bibliography / caption from the enclosing elements' ids and classes."""
    for a in ancestors(el):
        sig = ((a.get("id") or "") + " " + (a.get("class") or "")).lower()
        if a.tag == "figure":
            return "caption"
        if "note" in sig and "editorial" not in sig and "header" not in sig:
            return "note"
        if re.search(r"bibliograph|works?[-_ ]?cited|references|reference-list", sig):
            return "bibliography"
    return None


def is_unit(el):
    """Elements indexed as one passage each."""
    tag = el.tag
    if tag in ("p", "figcaption", "tr"):
        return True
    if tag == "li":       # a list item holding <p>s etc. is indexed through those
        return not any(isinstance(c.tag, str) and c.tag in BLOCKS for c in el.iterdescendants())
    if tag == "blockquote":  # bare text in a blockquote; with <p>s, the <p>s are the units
        return el.find("p") is None
    return False


def find_handle(doc, meta, header):
    """The article's own handle: identifier meta, head link, then the header's permanent-URL /
    identifier links. Never the part_of line, which carries the volume's handle."""
    cands = [meta.get("DCTERMS.identifier.URI") or ""]
    cands += doc.xpath("//head/link[@rel='dcterms.identifier']/@href")
    if header is not None:
        cands += header.xpath(".//*[contains(@class,'permanent_url') or contains(@class,'doi')]//a/@href")
        cands += header.xpath(".//a[@rel='dcterms:identifier'][not(ancestor::*[contains(@class,'part_of')])]/@href")
    return next((c.strip().replace("http://", "https://") for c in cands if c and HANDLE.search(c.strip())), None)


def find_year(meta, header):
    for v in (header.xpath(".//*[contains(@class,'volume')] | .//h2") if header is not None else []):
        m = re.search(r"\((\d{4})\)", text(v))
        if m:
            return m.group(1)
    m = re.search(r"\d{4}", meta.get("DC.date") or "")
    return m.group(0) if m else None


def article(path, html):
    """Parse one article into the data.js article record (see CLAUDE.md)."""
    aid = FNAME.match(path.name).group(1)
    raw = path.read_bytes().decode("utf-8", errors="replace")   # some files lack an XML declaration
    raw = re.sub(r"^\s*<\?xml[^>]*\?>", "", raw)
    doc = html.fromstring(raw)
    for el in doc.xpath("//script|//style"):
        el.drop_tree()
    meta = {m.get("name"): m.get("content") for m in doc.xpath("//meta[@name]")}
    body = doc.find(".//body")
    if body is None:
        raise ValueError("no <body>")
    header = body.find(".//header")

    h1 = header.find(".//h1") if header is not None else None
    title = text(h1) if h1 is not None else norm(meta.get("DC.title") or doc.findtext(".//title") or "")
    authors = [text(s) for s in (header.xpath(".//*[@rel='dcterms:creator']") if header is not None else [])]
    if not authors:
        authors = [norm(c) for k, c in meta.items() if k == "DC.creator" and c]
    authors = [a for a in authors if a]

    units, links = [], {}

    def add(kind, anchor, section, t, el=None):
        if len(t) >= 2:
            if kind == "bibliography" and el is not None:   # outside links of a bibliography entry (DOI, WorldCat, …)
                hrefs = [h.strip() for h in el.xpath(".//a/@href") if h.strip().startswith(("http://", "https://"))]
                if hrefs:
                    links[len(units)] = list(dict.fromkeys(hrefs))
            units.append([kind, anchor or "", section, t])

    ab = doc.xpath("//*[@id='abstract' or @property='dcterms:abstract']")
    if ab:
        add("abstract", "abstract", "Abstract", text(ab[0]))

    heading, last_id = "", ""
    for el in body.iter():
        if not isinstance(el.tag, str):
            continue
        if el.get("id"):
            last_id = el.get("id")
        anc = ancestors(el)
        if header is not None and (el is header or header in anc):   # header: abstract taken above
            continue
        if el.tag == "footer" or any(a.tag == "footer" for a in anc):
            continue
        if el.tag in HEADINGS:
            heading = text(el)
            continue
        if not is_unit(el) or (el.tag != "tr" and any(a.tag == "tr" for a in anc)):  # cells go with their row
            continue
        kind = kind_from_ancestors(el) or next((k for rx, k in HEAD_KIND if rx.match(heading)), None)
        if not kind:
            kind = {"figcaption": "caption", "tr": "table"}.get(el.tag, "body")
        anchor = el.get("id") or next((a.get("id") for a in anc if a.get("id")), None) or last_id
        t = " | ".join(text(c) for c in el if isinstance(c.tag, str)) if el.tag == "tr" else text(el)
        add(kind, anchor, heading, t, el)

    article.links = links       # read by main(); kept out of the record so data.js's version is unaffected
    return {"id": aid, "title": title, "authors": authors, "year": find_year(meta, header),
            "handle": find_handle(doc, meta, header), "published": aid not in UNPUBLISHED, "units": units}


def link_volume_handles(arts):
    """A contribution whose 'own' handle is its volume's has none of its own (issue 7):
    drop it and record the volume's handle instead."""
    vols = {a["id"]: a["handle"] for a in arts if "-" not in a["id"]}
    for a in arts:
        if "-" not in a["id"]:
            continue
        vol = vols.get(a["id"].split("-")[0])
        if a["handle"] and a["handle"] == vol:
            a["handle"] = None
        if not a["handle"]:
            a["volume_handle"] = vol


def write_links(version, links, unpublished):
    """bibliography/links.json: the outside links (DOI, WorldCat, JSTOR, handles, …) of each bibliography entry,
    by passage uid, for build_bibliography.py. data.js keeps text only; this keeps the rest of what the source
    says about each entry, so the bibliography can be rebuilt without the source. Not written for builds with
    unpublished articles."""
    if unpublished:
        return
    path = jsdata.ROOT / "bibliography" / "links.json"
    new = {"data_version": version, "links": links}
    if path.exists() and json.loads(path.read_text()) == new:
        return
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(new, ensure_ascii=False, indent=0, sort_keys=True) + "\n")
    print(f"bibliography/links.json: links for {len(links)} bibliography entries")


def main():
    ap = argparse.ArgumentParser(description="Build data.js from a local directory of ISAW Papers source files.")
    ap.add_argument("--source", type=Path, default=DEFAULT_SOURCE,
                    help=f"directory of isaw-papers source files (default: {DEFAULT_SOURCE})")
    ap.add_argument("--include-unpublished", action="store_true", help="local use only; never commit the result")
    args = ap.parse_args()
    src = args.source.expanduser().resolve()

    files = sorted((p for p in src.glob("isaw-papers-*/isaw-papers-*.xhtml") if FNAME.match(p.name)),
                   key=lambda p: sortkey(FNAME.match(p.name).group(1))) if src.is_dir() else []
    if not files:
        state = (f"the committed data.js is unchanged ({TARGET.stat().st_size:,} bytes)" if TARGET.exists()
                 else "no data.js exists, so index.html will have nothing to search")
        print(f"isaw-papers source not found at {src} (no isaw-papers-*/isaw-papers-*.xhtml).\n"
              f"Nothing rebuilt; {state}. Interface work does not need the source.")
        return 0
    try:
        from lxml import html
    except ImportError:
        sys.exit("lxml is required to rebuild data.js: pip install lxml")

    arts, errors, bib_links = [], [], {}
    for p in files:
        try:
            a = article(p, html)
        except Exception as e:  # report every failure, then stop before writing
            errors.append(f"{p}: {e}")
            continue
        if a["published"] or args.include_unpublished:
            arts.append(a)
            bib_links.update({jsdata.uid(a["id"], i): h for i, h in article.links.items()})
            print(f"{a['id']:>6} {len(a['units']):5d}  {a['title'][:70]}")
    if errors:
        print("\n".join(["Failed to parse; data.js not written:"] + errors), file=sys.stderr)
        return 1
    link_volume_handles(arts)

    n = sum(len(a["units"]) for a in arts)
    version = jsdata.version_of(arts)
    write_links(version, bib_links, args.include_unpublished)
    old = jsdata.read(TARGET, jsdata.DATA_VAR)
    if old and old.get("version") == version and old.get("articles") == arts:
        print(f"{len(arts)} articles, {n} units: content unchanged, data.js left as is")
        return 0
    jsdata.write(TARGET, jsdata.DATA_VAR, {"built": jsdata.now(), "version": version, "articles": arts})
    print(f"{len(arts)} articles, {n} units -> data.js (version {version}); rebuild related.js: python3 build_related.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
