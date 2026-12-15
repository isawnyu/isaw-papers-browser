# ISAW Papers Browser

Client-side full-text search of ISAW Papers, the born-digital journal of NYU's Institute for the Study of the Ancient World (https://isaw.nyu.edu/publications/isaw-papers). Live at https://isawnyu.github.io/isaw-papers-browser/ (GitHub Pages, served from `main`, root). Public repo: `isawnyu/isaw-papers-browser`. Long-term aim: a keyword *and concept* browser; currently keyword search.

## Files

- `index.html` — the whole interface: markup, CSS and JS in one file. No framework, no build step.
- `data.js` — the search index, committed. Generated; never edit by hand.
- `build.py` — regenerates `data.js` from the journal's source files (see Building).
- `README.md` — short public description.

## Hard constraints

- Must work when `index.html` is opened directly from disk (`file://`). That is why the index is `data.js` (`window.ISAW_DATA = {...};`) loaded by `<script src>`, not JSON loaded by `fetch` (blocked on `file://`). Keep it that way.
- No server, no backend, no build step for the interface. WASM is acceptable later if genuinely needed.
- Only outside dependency: the `github-fork-ribbon-css` stylesheet from cdnjs. Load any new library from cdnjs.cloudflare.com or cdn.jsdelivr.net, and only with good reason.
- Only *published* articles go into the committed `data.js` (see Building).

## data.js format

```
window.ISAW_DATA = {
  "built": "YYYY-MM-DDTHH:MM",
  "articles": [ {
     "id": "7-8",              // "N" or "N-M" (volume N, contribution M)
     "title": "...", "authors": ["..."], "year": "2014",
     "handle": "https://hdl.handle.net/2333.1/..." | null,
     "volume_handle": "...",   // only on contributions without their own handle (7-1 … 7-30)
     "published": true,
     "units": [ [kind, anchor, section, text], ... ]
  } ]
};
```
- `kind`: `abstract`, `body`, `note`, `bibliography`, `caption`, `table` (one table row per unit, cells joined with ` | `).
- `anchor`: the element id to link to (`p12`, `endnote70`, `reference-9`, `figure03`, …), the nearest id on or above the element.
- `section`: text of the nearest preceding heading.
- Order of articles and units is document order; the UI relies on it.

## Links

- Article: `https://awdl.dlib.nyu.edu/isaw/isaw-papers/<id>/`; passage: same plus `#<anchor>`. Every passage links there (¶ id in its header, "read on AWDL →" at its end). Contributions use their own folder (`…/7-8/`, `…/18-3/`).
- Handles (`https://hdl.handle.net/2333.1/…`) are ISAW's persistent identifiers; never DOIs. Issue 7 contributions have no handles yet: the UI shows "no article handle yet" plus the volume handle.

## Interface (index.html)

- Titles and authors are searchable: at load, `index.html` adds a `title` unit and one `author` unit per author at the head of each article (kinds `title`, `author`; flagged `meta`, not counted as passages; they link to the article itself). They are not in `data.js`.
- Search: every term must match (AND), `"phrase"`, `-exclude`; match modes word start (default) / whole word / anywhere. Text is folded for matching (lowercase, diacritics stripped via NFD, final sigma → σ), so Greek polytonic works; `foldMap` maps folded offsets back for highlighting.
- Type-ahead: vocabulary built in the browser after load from the passage text; completions by prefix, ranked by frequency.
- Filters: passage kinds, single article (sidebar), sort by article order or hit count. Results render 250 at a time.
- State is in the URL fragment only (`#q=…&mode=…&art=…&kinds=…`). A `?q=` query string is accepted on arrival and folded into the fragment.
- Empty query: short introduction with example searches, not a list of articles.
- Corpus is small (~95 articles, ~12k passages, ~4.4 MB); a linear scan per keystroke takes well under 100 ms. Revisit (inverted index, MiniSearch/BM25, precomputed embeddings for "concept" search) only when needed.

## Building data.js

```
python3 build.py [--source PATH] [--include-unpublished]
```
- Reads `isaw-papers-*/isaw-papers-*.xhtml` from the local directory `../isaw-papers/`, if it exists (or the directory given with `--source`). Read-only: never write to it. Treat it as a plain directory of files; ignore any git history or status in it.
- Interface work does not need the source: if it is missing, `build.py` says so, leaves `data.js` unchanged and exits 0. It also leaves `data.js` alone when the indexed content is unchanged (only the timestamp would differ).
- Needs `lxml`. Files are decoded as UTF-8 explicitly (some lack an XML declaration).
- `UNPUBLISHED` in `build.py` lists articles excluded by default (currently 29-5, 29-6, 29-8, 30, 30-x). Remove an id when the article is published. `--include-unpublished` is for local use only: **never commit a data.js built with it** (unpublished text would become public on Pages).
- Leftover working files in article folders (e.g. `isaw-papers-6.no_p_ids.xhtml`) are skipped by the filename pattern. `isaw-papers-29-8-pre-AB/` holds `isaw-papers-29-8.xhtml`.

## Checking changes

- Open `index.html` from disk and also serve it over http (`python3 -m http.server`), since Pages serves over https; check both.
- Test a few queries (e.g. `amphora stamp`, `"linked open data"`, `θεός`, `Ptolemy -Almagest`), the empty state, an article filter, "[full text]" expansion, and a narrow (phone) width. With Playwright, watch for page errors.
- After `build.py`, spot-check that handles are each article's own and that no unpublished id appears in `data.js`.

## Git

- `main` is what Pages serves; a push publishes. The editor commits and pushes; don't unless asked.
- Commit only `index.html`, `data.js`, `build.py`, `README.md`, `CLAUDE.md` (and new files that belong); never `.DS_Store` or local builds with unpublished articles.
