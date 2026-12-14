# ISAW Papers Browser

Client-side keyword browser for ISAW Papers. Open `index.html` directly (no server needed).

- `data.js` (the search index) is committed, so working on the interface (`index.html`) needs nothing else:
  no source files, no build step.
- `build.py` rebuilds `data.js`, read-only, from a local directory of the journal's current source files
  (the editor's working copy; the `isawnyu/isaw-papers` repo on GitHub is not kept up to date):
  `python3 build.py [--source PATH]` (default `../isaw-papers`; needs `lxml`). If the source isn't found it
  says so and leaves `data.js` alone; if the content hasn't changed it also leaves `data.js` alone.
- Indexed units: abstract, body paragraphs, notes, bibliography entries, figure captions, table rows,
  each with its nearest element id (so links go to `…/N/#pN`, `#note12`, etc.).
- Published articles link to `https://awdl.dlib.nyu.edu/isaw/isaw-papers/N/#id`.
- Unpublished articles (29-5, 29-6, 29-8, 30, 30-x; `UNPUBLISHED` in `build.py`) are excluded by default.
  `python3 build.py --include-unpublished` adds them for local use only; don't commit that `data.js`.
- Every passage links to its place on AWDL (¶ id in the passage header, and "read on AWDL →" at its end).
- Live: https://isawnyu.github.io/isaw-papers-browser/
