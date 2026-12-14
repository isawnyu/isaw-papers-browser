# ISAW Papers Browser

Client-side keyword browser for ISAW Papers. Open `index.html` directly (no server needed).

- `build.py` reads `../isaw-papers/isaw-papers-*/isaw-papers-*.xhtml` **read-only** and writes `data.js`.
  Re-run (`python3 build.py`) after the source changes.
- Indexed units: abstract, body paragraphs, notes, bibliography entries, figure captions, table rows,
  each with its nearest element id (so links go to `…/N/#pN`, `#note12`, etc.).
- Published articles link to `https://awdl.dlib.nyu.edu/isaw/isaw-papers/N/#id`.
- Unpublished articles (29-5, 29-6, 29-8, 30, 30-x; `UNPUBLISHED` in `build.py`) are excluded by default.
  `python3 build.py --include-unpublished` adds them for local use only; don't commit that `data.js`.
- Every passage links to its place on AWDL (¶ id in the passage header, and "read on AWDL →" at its end).
- Live: https://isawnyu.github.io/isaw-papers-browser/
