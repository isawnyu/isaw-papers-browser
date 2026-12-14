#!/usr/bin/env python3
"""Build data.js for the ISAW Papers browser.

Reads isaw-papers-*/isaw-papers-*.xhtml READ-ONLY from a local directory of the
journal's current source files (the editor's working copy; the isawnyu/isaw-papers
repo on GitHub is not kept up to date) and writes data.js (a JS assignment, so index.html works
when opened from disk). The source is looked for at ../isaw-papers, or at the
path given with --source.

  python3 build.py [--source PATH] [--include-unpublished]

The source files are not needed to work on the interface: data.js is committed.
If the source is not found, the script says so, leaves data.js unchanged and
exits successfully.
Unpublished articles (UNPUBLISHED) are excluded unless --include-unpublished
is given. data.js is committed and served on GitHub Pages: never commit a
build made with --include-unpublished.
"""
import argparse, json, re, sys, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "isaw-papers"
FNAME = re.compile(r"^isaw-papers-(\d+(?:-\d+)?)\.xhtml$")
UNPUBLISHED = {"29-5", "29-6", "29-8", "30", "30-2", "30-5", "30-7", "30-9"}

def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()

def text(el):
    return norm("".join(el.itertext()))

def sortkey(aid):
    return tuple(int(x) for x in aid.split("-"))

def kind_from_ancestors(el):
    for a in el.iterancestors():
        tag = a.tag if isinstance(a.tag, str) else ""
        sig = ((a.get("id") or "") + " " + (a.get("class") or "")).lower()
        if tag == "figure":
            return "caption"
        if "note" in sig and "editorial" not in sig and "header" not in sig:
            return "note"
        if re.search(r"bibliograph|works?[-_ ]?cited|references|reference-list", sig):
            return "bibliography"
    return None

HEAD_KIND = [(re.compile(r"^(foot)?notes$", re.I), "note"),
             (re.compile(r"^(bibliography|works cited|titles cited|references|works cited and abbreviations)$", re.I), "bibliography")]

def article(path):
    aid = FNAME.match(path.name).group(1)
    raw = path.read_bytes().decode("utf-8", errors="replace")
    raw = re.sub(r"^\s*<\?xml[^>]*\?>", "", raw)
    doc = html.fromstring(raw)
    for bad in doc.xpath("//script|//style"):
        bad.drop_tree()
    meta = {m.get("name"): m.get("content") for m in doc.xpath("//meta[@name]")}
    body = doc.find(".//body")
    header = body.find(".//header") if body is not None else None
    h1 = header.find(".//h1") if header is not None else None
    title = text(h1) if h1 is not None else norm(meta.get("DC.title") or (doc.findtext(".//title") or ""))
    authors = [text(s) for s in (header.xpath(".//*[@rel='dcterms:creator']") if header is not None else [])]
    if not authors:
        authors = [norm(c) for k, c in meta.items() if k == "DC.creator" and c]
    authors = [a for a in authors if a]
    year = None
    vol = header.xpath(".//*[contains(@class,'volume')] | .//h2") if header is not None else []
    for v in vol:
        m = re.search(r"\((\d{4})\)", text(v))
        if m:
            year = m.group(1); break
    if not year and meta.get("DC.date"):
        m = re.search(r"\d{4}", meta["DC.date"]); year = m.group(0) if m else None
    # Article handle: identifier meta, then head <link rel="dcterms.identifier">, then the
    # header's permanent-URL / doi line. Never the part_of line (that is the volume's handle).
    HDL = re.compile(r"hdl\.handle\.net/2333\.1/[0-9a-z]+$")
    cands = [meta.get("DCTERMS.identifier.URI") or ""]
    cands += doc.xpath("//head/link[@rel='dcterms.identifier']/@href")
    if header is not None:
        cands += header.xpath(".//*[contains(@class,'permanent_url') or contains(@class,'doi')]//a/@href")
        cands += header.xpath(".//a[@rel='dcterms:identifier'][not(ancestor::*[contains(@class,'part_of')])]/@href")
    handle = next((c.strip().replace("http://", "https://") for c in cands if c and HDL.search(c.strip())), None)
    units = []
    def add(el, kind, anchor, section, t=None):
        t = t if t is not None else text(el)
        if len(t) < 2:
            return
        units.append([kind, anchor or "", section, t])

    # abstract
    ab = doc.xpath("//*[@id='abstract' or @property='dcterms:abstract']")
    if ab:
        add(ab[0], "abstract", "abstract", "Abstract")

    if body is None:
        return None
    heading, last_id = "", ""
    BLOCK = {"p", "ul", "ol", "table", "div", "blockquote", "figure"}
    for el in body.iter():
        if not isinstance(el.tag, str):
            continue
        if el.get("id"):
            last_id = el.get("id")
        # skip header (abstract done above) and tables of contents in header
        if header is not None and (el is header or header in el.iterancestors()):
            continue
        tag = el.tag
        if tag in ("h1", "h2", "h3", "h4", "h5"):
            heading = text(el)
            continue
        if tag == "footer" or any(a.tag == "footer" for a in el.iterancestors()):
            continue
        unit = False
        if tag in ("p", "figcaption"):
            unit = True
        elif tag == "li" and not any(c.tag in BLOCK for c in el.iterdescendants() if isinstance(c.tag, str)):
            unit = True
        elif tag == "tr":
            unit = True
        elif tag == "blockquote" and el.find("p") is None:
            unit = True
        if not unit:
            continue
        # skip p inside li/td handled elsewhere? p inside li is its own unit (li with p isn't).
        if tag != "tr" and any(a.tag == "tr" for a in el.iterancestors()):
            continue
        kind = kind_from_ancestors(el)
        if not kind:
            for rx, k in HEAD_KIND:
                if rx.match(heading):
                    kind = k
        if not kind:
            kind = "caption" if tag == "figcaption" else ("table" if tag == "tr" else "body")
        anchor = el.get("id")
        if not anchor:
            anc = next((a.get("id") for a in el.iterancestors() if a.get("id")), None)
            anchor = anc or last_id
        if tag == "tr":
            t = " | ".join(text(c) for c in el if isinstance(c.tag, str))
            add(el, kind, anchor, heading, t)
        else:
            add(el, kind, anchor, heading)
    return {
        "id": aid, "title": title, "authors": authors, "year": year, "handle": handle,
        "published": aid not in UNPUBLISHED,
        "src": f"../isaw-papers/{path.parent.name}/{path.name}",
        "units": units,
    }

def main():
    global html
    ap = argparse.ArgumentParser(description="Build data.js from a local directory of ISAW Papers source files.")
    ap.add_argument("--source", type=Path, default=SRC, help=f"directory of isaw-papers source files (default: {SRC})")
    ap.add_argument("--include-unpublished", action="store_true", help="local use only; never commit the result")
    args = ap.parse_args()
    src, include_unpub = args.source.expanduser().resolve(), args.include_unpublished
    files = sorted((p for p in src.glob("isaw-papers-*/isaw-papers-*.xhtml") if FNAME.match(p.name)),
                   key=lambda p: sortkey(FNAME.match(p.name).group(1))) if src.is_dir() else []
    if not files:
        existing = HERE / "data.js"
        state = (f"the committed data.js is unchanged ({existing.stat().st_size:,} bytes)"
                 if existing.exists() else "no data.js exists, so index.html will have nothing to search")
        print(f"isaw-papers source not found at {src} (no isaw-papers-*/isaw-papers-*.xhtml).\n"
              f"Nothing rebuilt; {state}. Interface work does not need the source.")
        return 0
    try:
        from lxml import html
    except ImportError:
        sys.exit("lxml is required to rebuild data.js: pip install lxml")
    arts, n = [], 0
    for p in files:
        try:
            a = article(p)
        except Exception as e:
            print(f"!! {p}: {e}", file=sys.stderr); continue
        if a and (a["published"] or include_unpub):
            arts.append(a); n += len(a["units"])
            print(f"{a['id']:>6} {len(a['units']):5d}  {a['title'][:70]}")
    vols = {a["id"]: a["handle"] for a in arts if "-" not in a["id"]}
    for a in arts:
        if "-" in a["id"] and a["handle"] and a["handle"] == vols.get(a["id"].split("-")[0]):
            a["handle"] = None
        if "-" in a["id"] and not a["handle"]:
            a["volume_handle"] = vols.get(a["id"].split("-")[0])
    for a in arts:
        a.pop("src", None)
    target = HERE / "data.js"
    prefix = "window.ISAW_DATA = "
    if target.exists():
        try:
            old = json.loads(target.read_text(encoding="utf-8")[len(prefix):].rstrip().rstrip(";"))
            if old.get("articles") == arts:
                print(f"{len(arts)} articles, {n} units: content unchanged, data.js left as is")
                return 0
        except ValueError:
            pass
    out = {"built": datetime.datetime.now().isoformat(timespec="minutes"), "articles": arts}
    target.write_text(prefix + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"{len(arts)} articles, {n} units -> data.js")
    return 0

if __name__ == "__main__":
    sys.exit(main())
