# ISAW Papers Browser

Full-text search of [ISAW Papers](https://isaw.nyu.edu/publications/isaw-papers), the born-digital journal of NYU's Institute for the Study of the Ancient World, with links from each passage to similar passages in other articles. Every result links to its place in the published article in NYU's [Ancient World Digital Library (AWDL)](https://awdl.dlib.nyu.edu/), through the article's permanent handle (`https://hdl.handle.net/2333.1/…`) where it has one.

**Live:** https://isawnyu.github.io/isaw-papers-browser/ · network view: https://isawnyu.github.io/isaw-papers-browser/network.html · places, people, events: https://isawnyu.github.io/isaw-papers-browser/entities.html

Everything runs in the browser. To use it locally, open `index.html`, `network.html` or `entities.html` (no server needed).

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

## Files

| File | Purpose |
|---|---|
| `index.html`, `style.css`, `app.js` | The search page: plain HTML, CSS and JavaScript, no build step |
| `network.html`, `network.css`, `network.js` | The network page |
| `shared.js` | Data handling used by both pages |
| `entities.html`, `entities.css`, `entities-page.js` | The places, people and events page |
| `vendor/` | [D3](https://d3js.org) 7.9.0 and Natural Earth land outlines, kept in the repo so everything works offline |
| `data.js` | The search index (generated, committed) |
| `related.js` | The cf. index (generated from `data.js`, committed) |
| `entities.js` | The places, people and events index (generated from `data.js`, committed) |
| `build.py` | Rebuilds `data.js` from a local directory of the journal's source files |
| `build_related.py` | Rebuilds `related.js` from `data.js` |
| `build_entities.py`, `entities/` | Rebuilds `entities.js` from `data.js`; reference annotations, aliases and corrections |
| `jsdata.py` | Helpers shared by the builders and tests |
| `tests/` | `check_data.py` (index validation), `smoke.py` (browser test) |
| `requirements.txt` | Python packages for the builders and tests (`pip install -r requirements.txt`) |

Working on the interface needs only these files.

- `data.js`: `python3 build.py [--source PATH]` (default `../isaw-papers`; needs `lxml`). Left alone if the source isn't there or nothing has changed. Only published articles are included.
- `related.js`: `python3 build_related.py` (needs `scikit-learn` and `sentence-transformers`). Rebuild it whenever `data.js` changes; the page ignores a `related.js` built from a different `data.js`.
- `entities.js`: `python3 build_entities.py` (needs `scikit-learn`, `wordfreq` and `gliner`; downloads Pleiades and Wikidata data and the language model on first use). Rebuild it whenever `data.js` changes; the pages ignore an `entities.js` built from a different `data.js`.

## Checks

```
python3 tests/check_data.py
pip install playwright && python3 -m playwright install chromium
python3 tests/smoke.py
```
Both run on every push (GitHub Actions). See `CLAUDE.md` for conventions and data formats.

## Licence

The code (HTML, CSS, JavaScript, Python, tests and workflow) is dedicated to the public domain under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/); see `LICENSE`. Much of it was written with an AI assistant, and no copyright is asserted in it.

Not covered by CC0:

- The article text in `data.js` and `related.js`, taken from ISAW Papers, which is published under a Creative Commons Attribution (CC BY) licence; the version is given in each article. The interface credits each passage's article, title and authors and links to the published article.
- `vendor/d3.v7.9.0.min.js`: D3, under the ISC licence (see `vendor/README.md`). `vendor/land-50m.js`: Natural Earth land outlines, public domain.
- The names, descriptions, dates and coordinates in `entities.js` come from [Pleiades](https://pleiades.stoa.org) (CC BY; credited on the places page and linked from each place) and [Wikidata](https://www.wikidata.org) (CC0); dates of periods that Wikidata does not date come from [PeriodO](https://perio.do) (CC0).
