# ISAW Papers Browser

Full-text search of [ISAW Papers](https://isaw.nyu.edu/publications/isaw-papers), the born-digital journal of NYU's Institute for the Study of the Ancient World, with links from each passage to similar passages in other articles. Every result links to its place in the published article in NYU's [Ancient World Digital Library (AWDL)](https://awdl.dlib.nyu.edu/), through the article's permanent handle (`https://hdl.handle.net/2333.1/…`) where it has one.

**Live:** https://isawnyu.github.io/isaw-papers-browser/

Everything runs in the browser. To use it locally, open `index.html` (no server needed).

## Searching

- All terms must match; `"exact phrase"`; `-exclude`.
- Case and accents are ignored (Greek polytonic too); match at word start (default), whole word, or anywhere.
- Searches titles, authors, abstracts, body text, notes, bibliography entries, figure captions and table rows.
- The search is kept in the URL, so results can be bookmarked and shared.

## cf.: similar passages in other articles

Where a passage has a **cf.** button, it lists up to five passages in *other* articles that discuss the same thing, each with the specific terms they share or, where they put it in different words, "similar idea, different words". **Follow trail** moves to that passage and shows its own cf.s, so you can walk across the journal from one paragraph to the next; the trail is kept in the URL and can be shared.

Similarity is computed in advance (`build_related.py`): multilingual sentence embeddings ([intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)) plus a small boost for shared rare terms. Only close matches are shown.

## Files

| File | Purpose |
|---|---|
| `index.html`, `style.css`, `app.js` | The interface: plain HTML, CSS and JavaScript, no build step |
| `data.js` | The search index (generated, committed) |
| `related.js` | The cf. index (generated from `data.js`, committed) |
| `build.py` | Rebuilds `data.js` from a local directory of the journal's source files |
| `build_related.py` | Rebuilds `related.js` from `data.js` |
| `jsdata.py` | Helpers shared by the builders and tests |
| `tests/` | `check_data.py` (index validation), `smoke.py` (browser test) |

Working on the interface needs only these files.

- `data.js`: `python3 build.py [--source PATH]` (default `../isaw-papers`; needs `lxml`). Left alone if the source isn't there or nothing has changed. Only published articles are included.
- `related.js`: `python3 build_related.py` (needs `scikit-learn` and `sentence-transformers`). Rebuild it whenever `data.js` changes; the page ignores a `related.js` built from a different `data.js`.

## Checks

```
python3 tests/check_data.py
pip install playwright && python3 -m playwright install chromium
python3 tests/smoke.py
```
Both run on every push (GitHub Actions). See `CLAUDE.md` for conventions and data formats.
