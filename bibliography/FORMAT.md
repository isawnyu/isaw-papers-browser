# bibliography/

- `parsed.tsv` — every distinct bibliography entry in `data.js`, split into fields. Committed; the source of
  `bibliography.js` (with `data.js` and `links.json`). Tab-separated, UTF-8, one header row.
- `links.json` — the outside links (DOI, WorldCat, LoC, JSTOR, handles, …) of each bibliography entry, by passage
  uid. Written by `build.py` (not for builds with unpublished articles), since `data.js` keeps text only.

## How parsed.tsv was made

By Claude Opus 5.5, in a working session (2026-12-15), reading each entry and writing its fields; no API, no
parser. Every row says so in the `source` column, and the pages credit the model. Checked: every title, container,
place, publisher and year was compared automatically with the entry text (slips found that way were corrected), and
200 random entries were compared by hand field by field (199 right; the one wrong field was corrected).

New entries (a new article, a corrected entry: the key changes with the text) need new rows. `tests/check_data.py`
fails when a bibliography passage has no row. Add rows by hand or with a model, following the rules below, and name
whoever made them in `source`.

## Columns

`entry` · `kind` · `type` · `authors` · `editors` · `year` · `title` · `container` · `volume` · `series` · `place` ·
`publisher` · `pages` · `cite_key` · `source`

- `entry`: sha1 of the passage text (as in `data.js`), first 12 hex digits. One row per distinct text; an entry
  repeated in several articles has one row.
- `kind`: `m` modern scholarship · `e` edition or translation of an ancient or medieval text · `r` corpus, catalogue,
  reference work, dictionary, sylloge, encyclopedia as a whole · `d` digital resource (site, database, software,
  dataset, standard) · `x` not a bibliography entry (a heading, a note, a citation key on its own line, the second
  half of an entry split over two passages). For `x` rows the title field holds a short note, not a title.
- `type`: `a` journal article · `c` chapter or contribution in an edited volume or encyclopedia · `b` book
  (monograph, edited volume, edition, catalogue) · `t` thesis · `w` web page or resource · `o` other.
- `authors`, `editors`: "Surname, Initials" joined by "; " (corporate names as given; "et al." kept). Editors of the
  volume an item is in go in `editors`; an edited volume cited as a whole has editors only. Editions: a named ancient
  author goes in `authors` and the modern editor or translator in `editors`; a modern scholar marked "ed."/"eds." goes
  in `editors`; one not so marked goes in `authors`, as written.
- `year` as given, suffix included (1988a, 1952–1953, n.d., forthcoming).
- `title` without quotation marks or italics. `volume`: journal or series volume. `place`: place of publication; for
  theses the university goes in `publisher`. `pages` as given.
- `cite_key`: the key the article cites the entry by, if it gives one ("[12]", "Reger 1993a", "CIL").

## Rules

- Never infer or supply anything the entry does not say. Titles and names are copied as written, typos included
  ("Ptolemaër", "Phildelphia"); a truncated entry is never completed from general knowledge.
- Repeated-author marks ("———.", "___.") are resolved to the authors of the entry before.
- Cross-references to another entry ("in Duyrat and Picard (16)", "in Bausi et al. (eds) 2015") are not resolved:
  the names written go in `editors`; container and year stay empty unless written in the entry.
- An entry an article splits over two passages is completed from its continuation, which is kind `x`.
