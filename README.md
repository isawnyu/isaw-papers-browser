# ISAW Papers Browser

Full-text search of [ISAW Papers](https://isaw.nyu.edu/publications/isaw-papers), the born-digital journal of NYU's Institute for the Study of the Ancient World, with links from each passage to similar passages in other articles. Every result links to its place in the published article in NYU's [Ancient World Digital Library (AWDL)](https://awdl.dlib.nyu.edu/), through the article's permanent handle (`https://hdl.handle.net/2333.1/…`) where it has one.

**Live:** https://isawnyu.github.io/isaw-papers-browser/ · network view: https://isawnyu.github.io/isaw-papers-browser/network.html · places, people, events: https://isawnyu.github.io/isaw-papers-browser/entities.html

Everything runs in the browser. To use it locally, open `index.html`, `network.html` or `entities.html` (no server needed). To work on it, see [Developing](#developing).

## Searching

- All terms must match; `"exact phrase"`; `-exclude`.
- Case and accents are ignored (Greek polytonic too); match at word start (default), whole word, or anywhere.
- Searches titles, authors, abstracts, body text, notes, bibliography entries, figure captions and table rows.
- The search is kept in the URL, so results can be bookmarked and shared.

## cf.: similar passages in other articles

Where a passage has a **cf.** button, it lists up to five passages in *other* articles that discuss the same thing, each with the specific terms they share or, where they put it in different words, "similar idea, different words". **Follow trail** moves to that passage and shows its own cf.s, so you can walk across the journal from one paragraph to the next; the trail is kept in the URL and can be shared.

Similarity is computed in advance (`build_related.py`): multilingual sentence embeddings ([intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)) plus a small boost for shared rare terms. Only close matches are shown.

## Network view

`network.html` shows the same cf. links as a network of passages. Choose an article, then one of its passages: it appears at the centre with the passages in other articles that it links to. Each passage is labelled with its article and place, and with what it is about (the terms it shares with the passages it links to). Click a passage to add the passages it links to, and so on, one step at a time; click a line to compare the two passages. Colours show the issue. Every passage links to its place in the full text, and the view is kept in the URL.

## Places, people, events (identified automatically)

`entities.html` lists the places, people, and events and periods of the ancient world named in the journal, in three tabs (places also on a map); each shows every passage that names it, with the name marked and a link to the full text there, and what is often named with it. Search results also list them for each passage. Places are linked to [Pleiades](https://pleiades.stoa.org) where they are known in antiquity, otherwise to [Wikidata](https://www.wikidata.org); people and events to Wikidata.

**They are found automatically, not checked one by one, and some are wrong.** `build_entities.py` combines a multilingual language model ([GLiNER](https://github.com/urchade/GLiNER), `urchade/gliner_multi-v2.1`) with gazetteers (Pleiades and Wikidata), and classifiers trained on hand-annotated passages (`entities/reference/`) decide which candidates to keep. Only ancient-world entities count: Rome the ancient city, not Rome as where a book was published; Augustus, not a modern scholar; the Third Syrian War, not a conference. Checked by cross-validation: places about 90% right and 88% found (98% of links right); people about 85% right and 80% found; events and periods about 85% right and 87% found (from fewer examples). The page states the current figures. Errors can be reported from the page; fixes go into `entities/overrides.tsv`.

## Developing

A clone is complete: the indexes (`data.js`, `related.js`, `entities.js`) are generated but committed, so you can work on the interface without the journal's source files, and without installing anything.

```
git clone https://github.com/isawnyu/isaw-papers-browser.git
cd isaw-papers-browser
open index.html                     # or double-click it (Windows: start index.html; Linux: xdg-open index.html)
```

Edit the HTML, CSS or JavaScript and reload. There is no build step, framework or package manager for the pages. They must keep working both from disk (`file://`) and over http, which is how GitHub Pages serves them; to try the latter, run `python3 -m http.server` and open http://localhost:8000/.

### How it fits together

- Each page is an HTML file, a stylesheet and one plain script: `index.html` + `style.css` + `app.js` (search), `network.html` + `network.css` + `network.js`, `entities.html` + `entities.css` + `entities-page.js`. `style.css` also holds what all pages share (colours, header, view links).
- The indexes are JavaScript files that set globals (`window.ISAW_DATA`, `window.ISAW_RELATED`, `window.ISAW_ENTITIES`), loaded with `<script>` tags. That, and classic scripts rather than ES modules, is what lets the pages run from disk, where `fetch` and modules are blocked. `shared.js` turns them into `window.IPB` (articles, passages, cf. links, entities) for the page scripts.
- `related.js` and `entities.js` record the version of the `data.js` they were built from; a page ignores one that is out of step.
- [D3](https://d3js.org) (network and map) and the map's land outlines are in `vendor/`, so everything works offline.

### Where to start

| To change | Look in |
|---|---|
| Search: matching, results, cf. lists, trails | `app.js` (one script in marked sections, listed in `CLAUDE.md`), `style.css` |
| The network view | `network.js`, `network.css` |
| The places, people and events page and its map | `entities-page.js`, `entities.css` |
| The header and view links (identical on every page) | the `<header>` of each HTML file, `style.css` |
| Which places, people and events are found, and their links | `entities/` (method), `entities/overrides.tsv` (corrections by name), then rebuild `entities.js` |
| Formats of the generated indexes | `CLAUDE.md` ("data.js format", "related.js format", "entities.js format") |

`CLAUDE.md` is the detailed guide to conventions, data formats and the methods behind cf. and the entities. It is written for an AI assistant working on the project, and serves as developer documentation.

### Files

| File | Purpose |
|---|---|
| `index.html`, `style.css`, `app.js` | The search page |
| `network.html`, `network.css`, `network.js` | The network page |
| `entities.html`, `entities.css`, `entities-page.js` | The places, people and events page |
| `shared.js` | Data handling used by all pages |
| `vendor/` | D3 7.9.0 and Natural Earth land outlines (`vendor/README.md` records versions and checksums) |
| `data.js` | The search index (generated, committed) |
| `related.js` | The cf. index (generated from `data.js`, committed) |
| `entities.js` | The places, people and events index (generated from `data.js`, committed) |
| `build.py` | Rebuilds `data.js` from a local directory of the journal's source files |
| `build_related.py` | Rebuilds `related.js` from `data.js` |
| `build_entities.py`, `entities/` | Rebuild `entities.js` from `data.js`: method, reference annotations, aliases and corrections |
| `jsdata.py` | Helpers shared by the builders and tests |
| `tests/` | `check_data.py` (index validation), `smoke.py` (browser test) |
| `requirements.txt` | Python packages for the builders and tests |

### What needs what

| Task | Needs |
|---|---|
| Interface work | A browser |
| Tests | Python 3 and Playwright (below) |
| Rebuild `related.js` or `entities.js` | Python 3 and `requirements.txt`, but not the source files: both read only the committed `data.js` |
| Rebuild `data.js` | The journal's source files in `../isaw-papers/` (or `--source PATH`); without them `build.py` says so and changes nothing |

Python setup, in a virtual environment (`.venv/` is git-ignored):

```
python3 -m venv .venv
source .venv/bin/activate                        # Windows: .venv\Scripts\activate
pip install playwright                           # enough for the tests
python3 -m playwright install chromium
pip install -r requirements.txt                  # everything, including the builders
```

The builders are heavy: `requirements.txt` pulls in PyTorch, and the first run downloads language models (about 470 MB for `build_related.py`, 1.2 GB for `build_entities.py`) and gazetteer data (Pleiades, Wikidata, PeriodO) into `.cache/`. Results can differ slightly between machines, so commit a rebuilt `related.js` or `entities.js` only when that is the point of the change, and check what changed.

- `python3 build.py [--source PATH]` rebuilds `data.js` (needs `lxml`). Only published articles are included. It leaves `data.js` alone if the source isn't there or nothing has changed.
- `python3 build_related.py` rebuilds `related.js`; do it whenever `data.js` changes.
- `python3 build_entities.py` rebuilds `entities.js`; do it whenever `data.js`, `entities/` or the corrections change. It prints its cross-validated scores; compare them with the previous ones before committing.

### Checks

```
python3 tests/check_data.py                      # the indexes: well-formed, in step, published articles only (standard library only)
python3 tests/smoke.py                           # the pages in a real browser, from disk and over http
```

Both run on every push and pull request (GitHub Actions, `.github/workflows/check.yml`). Add a check to `tests/smoke.py` for new behaviour or a fixed bug.

### Contributing

Report errors (including wrongly identified places, people or events, which the entities page links to) as [issues](https://github.com/isawnyu/isaw-papers-browser/issues). Pull requests are welcome; keep the pages working from disk, with no build step, and the checks passing.

## Licence

The code (HTML, CSS, JavaScript, Python, tests and workflow) is dedicated to the public domain under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/); see `LICENSE`. Much of it was written with an AI assistant, and no copyright is asserted in it.

Not covered by CC0:

- The article text in `data.js` and `related.js`, taken from ISAW Papers, which is published under a Creative Commons Attribution (CC BY) licence; the version is given in each article. The interface credits each passage's article, title and authors and links to the published article.
- `vendor/d3.v7.9.0.min.js`: D3, under the ISC licence (see `vendor/README.md`). `vendor/land-50m.js`: Natural Earth land outlines, public domain.
- The names, descriptions, dates and coordinates in `entities.js` come from [Pleiades](https://pleiades.stoa.org) (CC BY; credited on the places page and linked from each place) and [Wikidata](https://www.wikidata.org) (CC0); dates of periods that Wikidata does not date come from [PeriodO](https://perio.do) (CC0), and for a few that neither dates from an AI model (Claude Opus 5.5), named as the source on the page (`entities/claude_dates.tsv`).
