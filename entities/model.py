"""Candidates for the whole journal, the classifier that decides which are places, and its evaluation
against the reference annotations (entities/reference/*.tsv) by article-grouped cross-validation."""
import math
import re
from collections import defaultdict

import numpy as np
from sklearn.linear_model import LogisticRegression

from . import candidates as cand_mod
from .features import article_stats, corpus_stats, features
from .linking import link_article

KINDS = {"abstract", "body", "note", "caption", "table"}   # bibliography entries are left out (places of publication)
C = 1.0
MIN_PRECISION = 0.92       # places: cross-validated precision the threshold must reach (0.90 let in mostly modern
                           # references near the threshold, which the reference set has few of)
MIN_PRECISION_PE = 0.85    # … for people and events (less training data; recall matters more for browsing)
FOLDS = 10
REPEATS = 5              # cross-validation repeated over random fold assignments (see evaluate)


def passages(data):
    """{uid: (text, kind, article id)} for the passages read, plus each article's title as "<id>.title"."""
    out = {}
    for a in data["articles"]:
        for i, (kind, _anchor, _section, text) in enumerate(a["units"]):
            if kind in KINDS:
                out[f"{a['id']}.{i}"] = (text, kind, a["id"])
        out[f"{a['id']}.title"] = (a["title"], "title", a["id"])
    return out


def build_rows(texts, ner, places, index, wd_names, wd_persons):
    by_art = defaultdict(dict)
    for uid, (text, kind, aid) in texts.items():
        by_art[aid][uid] = cand_mod.candidates(text, index, ner.get(uid, []))
    corpus = corpus_stats(by_art)
    rows = []
    for aid, by_uid in by_art.items():
        art = article_stats(by_uid)
        for uid, cs in by_uid.items():
            text, kind, _ = texts[uid]
            for c in cs:
                c.update(uid=uid, aid=aid, f=features(c, text, kind, art, corpus, places, index, wd_names, wd_persons))
                rows.append(c)
    return rows


def load_reference(path):
    """uid -> [(surface, link)]; link: Pleiades id(s) "a|b", "?" (not judged), "x" (no right Pleiades entry)."""
    ref = {}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        p = line.rstrip("\n").split("\t")
        ref.setdefault(p[0], [])
        if p[1] != "-":
            ref[p[0]].append((p[1], p[2]))
    return ref


def gold_spans(text, surfaces):
    """Every occurrence of each annotated name, as whole words."""
    return [(m.start(), m.end(), s, link) for s, link in surfaces
            for m in re.finditer(r"(?<![\w])" + re.escape(s) + r"(?![\w])", text)]


def overlaps(r, spans):
    return any(r["s"] < e and s < r["e"] for s, e, *_ in spans)


class Placer:
    def __init__(self, rows, feats=None):
        self.feats = feats or sorted(rows[0]["f"])

    def X(self, rows):
        return np.array([[r["f"][k] for k in self.feats] for r in rows])

    def fit(self, rows, y):
        self.clf = LogisticRegression(C=C, max_iter=3000).fit(self.X(rows), y)
        return self

    def predict(self, rows):
        if rows:
            for r, p in zip(rows, self.clf.predict_proba(self.X(rows))[:, 1]):
                r["p"] = float(p)


def evaluate(rows, texts, refs, link_fn, link_ok, min_precision=MIN_PRECISION, se_tolerance=False):
    """Cross-validated scores: each reference article's candidates are scored by a model trained without
    that article. link_fn(mentions, article id) sets m["link"]; link_ok(link, gold) judges it (gold is never
    "?"). Returns (threshold, report, labelled rows, labels)."""
    ref = {u: g for r in refs.values() for u, g in r.items()}
    gold = {u: gold_spans(texts[u][0], g) for u, g in ref.items()}
    lab = [r for r in rows if r["uid"] in ref]
    y = np.array([int(overlaps(r, gold[r["uid"]])) for r in lab])
    grp = np.array([r["aid"] for r in lab])
    placer = Placer(rows)
    by_aid = defaultdict(list)
    for r in rows:
        by_aid[r["aid"]].append(r)
    full = Placer(rows, placer.feats).fit(lab, y)       # for reference articles with no labelled candidate
    for aid in {texts[u][2] for u in ref}:
        full.predict(by_aid[aid])
    # Repeated cross-validation: each reference article's candidates are scored by models trained without it,
    # over REPEATS random assignments of articles to folds, and the scores averaged. One assignment alone makes
    # the threshold jump a step when a few candidates change.
    groups = sorted(set(grp))
    k = min(FOLDS, len(groups))
    held = defaultdict(list)
    for rep in range(REPEATS):
        order = np.random.RandomState(rep).permutation(len(groups))
        fold_of = {groups[g]: i % k for i, g in enumerate(order)}
        for f in range(k):
            tr = [i for i, a in enumerate(grp) if fold_of[a] != f]
            m = Placer(rows, placer.feats).fit([lab[i] for i in tr], y[tr])
            for aid in [a for a in groups if fold_of[a] == f]:
                m.predict(by_aid[aid])
                for r in by_aid[aid]:
                    held[id(r)].append(r["p"])
    for aid in groups:
        for r in by_aid[aid]:
            r["p"] = float(np.mean(held[id(r)]))

    def mention_scores(thr, which=None):
        tp = fp = fn = 0
        for u, gs in gold.items():
            if which and u not in refs[which]:
                continue
            preds = [r for r in by_aid[texts[u][2]] if r["uid"] == u and r["p"] >= thr]
            tp += sum(overlaps(r, gs) for r in preds)
            fp += sum(not overlaps(r, gs) for r in preds)
            fn += sum(not any(r["s"] < e and s < r["e"] for r in preds) for s, e, *_ in gs)
        return tp, fp, fn

    thr, best_r = 0.6, -1
    for t in np.arange(0.30, 0.91, 0.025):
        tp, fp, fn = mention_scores(t)
        p = tp / max(tp + fp, 1)
        # with few reference names precision is known only to about ±1 standard error; within that of the
        # target counts as reaching it (else the threshold jumps along a flat stretch of the curve)
        slack = math.sqrt(p * (1 - p) / max(tp + fp, 1)) if se_tolerance else 0.0
        if p + slack >= min_precision and tp / max(tp + fn, 1) > best_r:
            thr, best_r = round(float(t), 3), tp / max(tp + fn, 1)
    report = {"threshold": thr, "folds": FOLDS, "repeats": REPEATS, "target_precision": min_precision,
              "within_one_se": se_tolerance}
    for which in [None, *refs]:
        tp, fp, fn = mention_scores(thr, which)
        report[which or "all"] = {"passages": len(refs[which]) if which else len(ref), "names": tp + fn,
                                  "precision": round(tp / max(tp + fp, 1), 3), "recall": round(tp / max(tp + fn, 1), 3)}
    ok = n = 0
    for aid in sorted({texts[u][2] for u in ref}):
        ms = [r for r in by_aid[aid] if r["p"] >= thr]
        link_fn(ms, aid)
        for r in ms:
            if r["uid"] not in ref:
                continue
            for s, e, _surf, lk in gold[r["uid"]]:
                if r["s"] < e and s < r["e"]:
                    if lk != "?":
                        n += 1
                        ok += link_ok(r["link"], lk)
                    break
    report["linking"] = {"judged": n, "accuracy": round(ok / max(n, 1), 3)}
    return thr, report, lab, y


def place_link_ok(link, lk):
    return (link is None or link.startswith("wd:")) if lk == "x" else link in lk.split("|")


def build_rows_pe(kind, texts, ner, wd):
    """Candidates and features for people ("person") or events and periods ("event")."""
    from . import people_events as pe
    by_art = defaultdict(dict)
    for uid, (text, _kind, aid) in texts.items():
        by_art[aid][uid] = pe.candidates(kind, text, ner.get(uid, []))
    key = "ancient person" if kind == "person" else "historical period"
    # one name, one reading per article: a name the model marks somewhere in the article is a candidate
    # wherever else it occurs there ("Hipparchus" marked in one passage and not in the next)
    for aid, by_uid in by_art.items():
        names = {c["text"] for cs in by_uid.values() for c in cs if max(c["ner"].values(), default=0) >= 0.5}
        if not names:
            continue
        pat = re.compile(r"(?<![\w])(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?![\w])")
        for uid, cs in by_uid.items():
            text = texts[uid][0]
            for m in pat.finditer(text):
                if not any(c["s"] < m.end() and m.start() < c["e"] for c in cs):
                    cs.append({"s": m.start(), "e": m.end(), "text": m.group(), "ner": {}, "propagated": True})
            cs.sort(key=lambda c: c["s"])
    rows = []
    for aid, by_uid in by_art.items():
        art = pe.article_stats(by_uid, key)
        for uid, cs in by_uid.items():
            text, pkind, _ = texts[uid]
            for c in cs:
                h = wd.get(c["text"], {})
                if kind == "event" and h.get("modern_sl") and not h.get("ancient"):
                    continue                       # a period or event of later history only
                c.update(uid=uid, aid=aid, f=pe.features(kind, c, text, pkind, art, wd))
                rows.append(c)
    return rows
