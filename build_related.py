#!/usr/bin/env python3
"""Build related.js: for each passage, up to 5 similar passages in *other* articles ("cf.").

Reads data.js only (not the journal's source files) and writes related.js.

  python3 build_related.py [--cutoff X] [--review FILE.html]

Scoring. Each passage is embedded with a multilingual sentence model (MODEL, pinned to
a revision), so the same idea is found in different words or languages. Similarity is
the cosine of the embeddings, plus a small boost (LEX_BOOST x TF-IDF cosine) for shared
rare terms: sites, rulers, objects, technical words, "Bagnall 1985"-style citations.
The shared terms are stored as the reason shown with each cf.: the most specific ones,
weighted by how few articles use them (a word found in many articles explains nothing).
A pair with no such terms is shown as "similar idea, different words".

A pair is kept if its score reaches CUTOFF; each passage keeps its best PER_PASSAGE,
at most PER_ARTICLE of them from any one article. Passages from the same article are never
paired; near-identical passages (repeated abstracts and the like) are dropped, since
they are not discoveries. Only abstracts, body text, notes and captions of at least
MIN_CHARS take part; acknowledgements and the like are left out.

Setting the cutoff: with this model, cross-article pairs have a median cosine of about
0.78; above about 0.87 they are reliably on the same specific subject. --review writes
an HTML page of sample pairs in score bands above the cutoff, for checking it.

Requires numpy, scikit-learn and sentence-transformers
(pip install scikit-learn sentence-transformers); the model (~470 MB) downloads on
first use. Embeddings are cached in .cache/ (git-ignored) per data.js version, so
re-running with another cutoff takes seconds. Output is deterministic for a given
data.js on a given machine; embeddings can differ in the last decimals across
hardware, which may reorder near-ties.
"""
import argparse
import html
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict

import jsdata

MODEL = "intfloat/multilingual-e5-small"            # MIT licence, 384 dimensions
MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
PER_PASSAGE = 5            # cf.s shown per passage, at most
PER_ARTICLE = 2            # of which at most this many from any one article (variety)
CUTOFF = 0.87              # score a pair must reach
LEX_BOOST = 0.1            # weight of the TF-IDF cosine added to the embedding cosine
KINDS = {"abstract", "body", "note", "caption"}      # bibliography entries and table rows: not prose
MIN_CHARS = 150
MIN_WORDS = 20
SKIP_SECTION = re.compile(r"acknowledg|remerciement|danksagung|ringraziament|funding|copyright|licen[cs]e", re.I)
DUPLICATE = 0.8            # TF-IDF cosine above which two passages count as copies
GREEK = 0.3                # share of Greek letters above which a passage counts as mostly Greek; two
                           # such passages are paired only if they share specific terms, since the
                           # model alone links Greek quotations by language rather than content
REASON_MIN = 0.06          # TF-IDF cosine below which shared terms are not given as the reason
REASON_TERMS = 3
REASON_MAX_ARTICLES = 20   # a term used in more articles than this is too general to explain a link
CHUNK = 512                # rows of the similarity matrix computed at a time
POOL = 50                  # best candidates per passage considered before the per-article limit
CACHE = jsdata.ROOT / ".cache"
SEED = 1

# Function words of the corpus languages (after folding); TF-IDF's max_df removes most others.
STOP = set("""
a about above after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having
he her here hers herself him himself his how i if in into is it its itself just me more most my myself no
nor not now of off on once only or other our ours ourselves out over own same she should so some such than
that the their theirs them themselves then there these they this those through to too under until up very
was we were what when where which while who whom why will with would you your yours yourself yourselves
der die das den dem des ein eine einer eines einem einen und oder aber nicht mit von zu zum zur auf aus bei
nach vor fur uber unter durch ist sind war waren wird werden wurde wurden hat haben auch als wie dass sich
le la les un une des du de et ou mais ne pas avec pour par sur dans est sont etait ont qui que dont au aux
ce ces cette il elle ils elles nous vous leur leurs son sa ses plus
il lo gli una uno degli della delle dello dei del di da dal dalla nel nella con per tra fra che non sono
el los las y en por para con una su sus al lo como
van von ten ter dos das
και των τησ του την τον τουσ τοισ ταισ τοιν εισ δια απο επι κατα μετα περι υπο προσ παρα γαρ μεν ουν δη
αυτου αυτων αυτον αυτοισ αυτοσ αυτη αυτην αλλ αλλα ουδε ουτε μητε ουκ ουχ οτι εστι εστιν ειναι ησαν
τισ τινα τινοσ ταυτα τουτο τουτων ουτοσ ουτωσ ωσπερ οπωσ οσα οσοι ημιν υμιν αυτουσ αυτασ αυτοισ πολλα πολλοι πολλων
trans transl""".split())
# "van von …": name particles, so "Van Hoesen" pairs as "hoesen 1959". Greek lines: function words, folded
# (no accents, final sigma as σ), as tokens() sees them. Last line: "trans(l)." of cited translations.
WORD = re.compile(r"[^\W\d_]{3,}|\d{4}")


def fold(s):
    """Lowercase, strip diacritics, final sigma -> σ: the same folding as app.js."""
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if not unicodedata.category(c).startswith("M")).lower().replace("ς", "σ")


def tokens(text):
    """Unigrams (words, not stop words, not bare years) and bigrams (adjacent non-stop
    tokens, so that 'synodic month' and 'bagnall 1985' count)."""
    words = WORD.findall(fold(text))
    out = [w for w in words if w not in STOP and not w.isdigit()]
    out += [f"{a} {b}" for a, b in zip(words, words[1:]) if a not in STOP and b not in STOP and not a.isdigit()]
    return out


def greek_share(text):
    letters = [c for c in text if c.isalpha()]
    return sum(1 for c in letters if "\u0370" <= c <= "\u03ff" or "\u1f00" <= c <= "\u1fff") / max(1, len(letters))


def candidates(data):
    """Passages that take part, as (uid, article id, text)."""
    out = []
    for a in data["articles"]:
        for i, (kind, _anchor, section, text) in enumerate(a["units"]):
            if (kind in KINDS and len(text) >= MIN_CHARS and len(text.split()) >= MIN_WORDS
                    and not SKIP_SECTION.search(section or "")):
                out.append((jsdata.uid(a["id"], i), a["id"], text))
    return out


def display_forms(texts):
    """Folded word -> its most frequent spelling in the corpus, for showing shared terms."""
    seen = defaultdict(Counter)
    for t in texts:
        for w in WORD.findall(t):
            seen[fold(w)][w] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items()}


def lexical_matrix(texts):
    """L2-normalised TF-IDF rows (sparse) and the term list."""
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    vec = TfidfVectorizer(analyzer=tokens, min_df=2, max_df=0.05, sublinear_tf=True, norm="l2", dtype=np.float64)
    return vec.fit_transform(texts).tocsr(), vec.get_feature_names_out()


def term_specificity(X, arts):
    """Per term, log(articles / articles using the term); 0 for terms used in more than
    REASON_MAX_ARTICLES articles. Topical words cluster in few articles, generic ones spread."""
    import numpy as np
    n_arts = len(set(arts))
    coo = X.tocoo()
    pairs = np.unique(np.stack([coo.col, np.unique(arts, return_inverse=True)[1][coo.row]]), axis=1)
    used_in = np.bincount(pairs[0], minlength=X.shape[1])
    spec = np.log(n_arts / np.maximum(used_in, 1))
    spec[used_in > REASON_MAX_ARTICLES] = 0.0
    return spec


def embeddings(texts, version):
    """Unit-length passage embeddings, cached per data.js version and model revision."""
    import numpy as np
    path = CACHE / f"embeddings-{version}-{MODEL_REVISION[:10]}.npy"
    if path.exists():
        E = np.load(path)
        if E.shape[0] == len(texts):
            return E
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(MODEL, revision=MODEL_REVISION)
    E = model.encode(["passage: " + t for t in texts], batch_size=32, normalize_embeddings=True,
                     show_progress_bar=True, convert_to_numpy=True).astype(np.float32)
    CACHE.mkdir(exist_ok=True)
    np.save(path, E)
    return E


def shared_terms(X, vocab, forms, spec, i, j):
    """Up to REASON_TERMS shared terms, ranked by shared TF-IDF weight x specificity;
    general terms (specificity 0) are never given."""
    prod = X[i].multiply(X[j]).tocoo()
    ranked = sorted(((w * spec[col], col) for w, col in zip(prod.data, prod.col) if spec[col] > 0),
                    key=lambda t: (-t[0], t[1]))
    terms, used = [], set()
    for _, col in ranked:
        words = vocab[col].split()
        if used.isdisjoint(words):             # no repeats such as "Mechanism" + "Antikythera Mechanism"
            terms.append(" ".join(forms.get(w, w) for w in words))
            used.update(words)
            if len(terms) == REASON_TERMS:
                break
    return terms


def build(data, cutoff=CUTOFF, log=print):
    """-> (related.js content without 'built', all candidate scores for the review page)."""
    import numpy as np
    cands = candidates(data)
    uids = [c[0] for c in cands]
    arts = np.array([c[1] for c in cands])
    texts = [c[2] for c in cands]
    greek = np.array([greek_share(t) > GREEK for t in texts])
    log(f"{len(cands)} passages take part (of {sum(len(a['units']) for a in data['articles'])})")
    X, vocab = lexical_matrix(texts)
    forms = display_forms(texts)
    spec = term_specificity(X, arts)
    E = embeddings(texts, data["version"])

    related, duplicates, best = {}, 0, []
    for start in range(0, len(cands), CHUNK):
        rows = slice(start, min(len(cands), start + CHUNK))
        lex = (X[rows] @ X.T).toarray()
        score = (E[rows] @ E.T) + LEX_BOOST * lex
        for r in range(lex.shape[0]):
            i, s = start + r, score[r]
            s[arts == arts[i]] = -np.inf                 # never the same article
            dup = (lex[r] >= DUPLICATE) & np.isfinite(s)
            duplicates += int(np.count_nonzero(dup))
            s[dup] = -np.inf                             # copies are not discoveries
            if greek[i]:                                 # Greek with Greek: only with shared specific terms
                s[greek & (lex[r] < REASON_MIN)] = -np.inf
            pool = np.argpartition(-s, POOL)[:POOL]
            best.append(float(s[pool].max()))
            keep, per_art = [], Counter()
            for j in sorted((j for j in pool if s[j] >= cutoff), key=lambda j: (-s[j], uids[j])):
                if per_art[arts[j]] < PER_ARTICLE:
                    keep.append(j)
                    per_art[arts[j]] += 1
                    if len(keep) == PER_PASSAGE:
                        break
            entries = [[uids[j], round(float(s[j]), 3),
                        shared_terms(X, vocab, forms, spec, i, j) if lex[r][j] >= REASON_MIN else []] for j in keep]
            entries = [e for e, j in zip(entries, keep) if e[2] or not (greek[i] and greek[j])]
            if entries:
                related[uids[i]] = entries
    n = sum(len(v) for v in related.values())
    log(f"{len(related)} passages have a cf. ({len(related) / len(cands):.0%}), {n} links; "
        f"{duplicates // 2} near-duplicate pairs dropped")
    method = {"model": f"{MODEL}@{MODEL_REVISION[:10]}",
              "score": f"embedding cosine + {LEX_BOOST} x tf-idf cosine (folded unigrams and bigrams)",
              "cutoff": cutoff, "per_passage": PER_PASSAGE, "per_article": PER_ARTICLE, "kinds": sorted(KINDS),
              "min_chars": MIN_CHARS, "duplicate": DUPLICATE, "greek": GREEK}
    return {"data_version": data["version"], "method": method, "related": related}, np.array(best)


def review_page(data, result, best, path, cutoff, per_band=20):
    """Random pairs in three score bands above the cutoff, plus coverage at other cutoffs."""
    import numpy as np
    units = {jsdata.uid(a["id"], i): (a, u) for a in data["articles"] for i, u in enumerate(a["units"])}
    pairs = [(src, dst, sc, why) for src, lst in result["related"].items() for dst, sc, why in lst]
    rng = random.Random(SEED)
    rows = []
    for lo, hi in ((cutoff, cutoff + 0.01), (cutoff + 0.01, cutoff + 0.03), (cutoff + 0.03, 9)):
        band = [p for p in pairs if lo <= p[2] < hi]
        rows.append(f"<tr><th colspan=4>score {lo:.2f}–{min(hi, 1.1):.2f}: {len(band):,} links</th></tr>")
        for src, dst, sc, why in rng.sample(band, min(per_band, len(band))):
            cells = "".join(
                f"<td><b>{html.escape(units[u][0]['id'])}</b> {html.escape(units[u][0]['title'][:70])} · "
                f"{units[u][1][0]} {html.escape(units[u][1][1])}<p>{html.escape(units[u][1][3][:700])}</p></td>"
                for u in (src, dst))
            rows.append(f"<tr><td>{sc}</td><td>{html.escape(', '.join(why)) or '<i>different words</i>'}</td>{cells}</tr>")
    cover = " · ".join(f"{c:.3f}: {np.mean(best >= c):.0%}" for c in np.arange(cutoff - 0.02, cutoff + 0.025, 0.005))
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"""<!DOCTYPE html><meta charset="utf-8"><title>cf. review</title>
<style>body{{font:14px sans-serif;margin:20px;max-width:1400px}}td,th{{vertical-align:top;border-top:1px solid #ccc;padding:6px;text-align:left}}
th{{background:#eee}}p{{font:13px/1.45 Georgia,serif;margin:4px 0}}td:nth-child(3),td:nth-child(4){{width:44%}}</style>
<h1>cf. review (cutoff {cutoff})</h1>
<p>Share of eligible passages that would get at least one cf. at each cutoff: {cover}</p>
<p>{html.escape(str(result['method']))}</p><table>{''.join(rows)}</table>""")


def main():
    ap = argparse.ArgumentParser(description="Build related.js (cf. neighbours) from data.js.")
    ap.add_argument("--cutoff", type=float, default=CUTOFF, help=f"score a pair must reach (default {CUTOFF})")
    ap.add_argument("--review", metavar="FILE.html", help="also write a page of sample pairs for checking the cutoff")
    args = ap.parse_args()
    data = jsdata.read(jsdata.DATA, jsdata.DATA_VAR)
    if not data or "version" not in data:
        sys.exit("data.js missing or without a version: run build.py first")
    try:
        import numpy  # noqa: F401
        import sentence_transformers  # noqa: F401
        import sklearn  # noqa: F401
    except ImportError:
        sys.exit("build_related.py needs: pip install scikit-learn sentence-transformers")

    result, best = build(data, cutoff=args.cutoff)
    if args.review:
        review_page(data, result, best, args.review, args.cutoff)
        print(f"review page: {args.review}")
    old = jsdata.read(jsdata.RELATED, jsdata.RELATED_VAR)
    if old and {k: v for k, v in old.items() if k != "built"} == result:
        print("related.js unchanged")
        return 0
    jsdata.write(jsdata.RELATED, jsdata.RELATED_VAR, {"built": jsdata.now(), **result})
    print(f"related.js written (data version {data['version']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
