#!/usr/bin/env python3
"""Build entities.js: the places, people, and events and periods of the ancient world named in ISAW Papers,
recognised automatically.

Reads data.js only (not the journal's source files) and writes entities.js.

  python3 build_entities.py [--refresh] [--report]

How a place is recognised (details in CLAUDE.md, "entities.js"):
 1. Candidates come from two independent sources: a gazetteer of ~45,000 places (Pleiades, with names
    from Wikidata, plus modern countries, cities and regions from Wikidata), matched against capitalised
    words; and a multilingual language model (GLiNER) that marks place names in context.
 2. A classifier (logistic regression over ~45 features: the evidence from both sources, the name, its
    context, Wikidata name lookups, how the name behaves elsewhere in the article and journal) gives each
    candidate a probability of being a place. It is trained on hand-annotated passages in
    entities/reference/ and its threshold is set, by article-grouped cross-validation, to the most
    recall at 90% precision. The cross-validated scores are stored in entities.js and shown on the page.
 3. Each place is linked to one entry: Pleiades where the place is known in antiquity, otherwise
    Wikidata, otherwise left unlinked. See entities/linking.py.
 4. entities/overrides.tsv corrects what the method gets wrong, by name, for the whole journal or some articles.
People and events go through the same steps with their own candidates, features, Wikidata lookups and
reference annotations (entities/people_events.py); see CLAUDE.md, "Building entities.js".

Requires numpy, scikit-learn, wordfreq and gliner (pip install -r requirements.txt); the language model
(~1.2 GB) downloads on first use. Downloads (Pleiades, Wikidata) and the model's output are cached in
.cache/entities/; the first run reads every passage (about 50 minutes on 2 CPU cores), later runs only
passages that changed.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import jsdata

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache" / "entities"
REF = HERE / "entities" / "reference"
ALIASES = HERE / "entities" / "aliases.tsv"
OVERRIDES = HERE / "entities" / "overrides.tsv"
KEEP_UNLINKED = 0.7      # an unlinked name is kept only if some mention reaches this probability
DESC_CHARS = 240


def read_overrides(kind):
    """For one kind: name (folded) -> [(verb, id or None, set of article ids or None for all)], rules limited to
    some articles first. Verbs: "not-a-place", "place", "link" (id: an entry, or "-" for none). The verbs keep their
    place-era names for every kind: "not-a-place" means "not one of these"."""
    from entities.text import fold
    out = defaultdict(list)
    if OVERRIDES.exists():
        for line in OVERRIDES.read_text(encoding="utf-8").splitlines():
            if line.startswith("#") or not line.strip():
                continue
            p = line.rstrip("\n").split("\t")
            if p[0] != kind:
                continue
            ident, arts = (p[3] if len(p) > 3 else None, p[4] if len(p) > 4 else None) if p[1] == "link" \
                else (None, p[3] if len(p) > 3 else None)
            out[fold(p[2])].append((p[1], ident, set(arts.split(",")) if arts else None))
    for rules in out.values():
        rules.sort(key=lambda r: r[2] is None)
    return out


def rule(overrides, name, aid, uid=None):
    """The correction for this name in this article (or this passage, "article.position"), or None."""
    from entities.text import fold
    return next((r for r in overrides.get(fold(name), []) if r[2] is None or aid in r[2] or uid in r[2]), None)


def apply_overrides(rows, kind, thr):
    """-> {article id: [mentions at or above the threshold]}, after the corrections for this kind."""
    overrides = read_overrides(kind)
    by_aid = defaultdict(list)
    for r in rows:
        o = rule(overrides, r["text"], r["aid"], r["uid"])
        if o and o[0] == "not-a-place":
            r["p"] = 0.0
        elif o and o[0] in ("place", "link"):
            r["p"] = max(r["p"], 0.99)
        if r["p"] >= thr:
            by_aid[r["aid"]].append(r)
    return by_aid, overrides


def build(data, refresh=False):
    from entities import gazetteer, linking, model, ner, sources
    from entities import people_events as pe
    from entities.candidates import candidates
    from entities.text import fold
    if refresh and CACHE.exists():
        keep = CACHE / "ner.json"
        for f in CACHE.iterdir():
            if f != keep:
                f.unlink()
    CACHE.mkdir(parents=True, exist_ok=True)
    print("gazetteer", flush=True)
    sources.pleiades(CACHE)
    sources.wikidata_places(CACHE)
    places, index = gazetteer.load(CACHE, ALIASES)
    texts = model.passages(data)
    article_text = defaultdict(str)
    for u, (t, _k, a) in texts.items():
        article_text[a] += " " + t
    print("language model", flush=True)
    spans = ner.spans({u: t for u, (t, _k, _a) in texts.items()}, CACHE / "ner.json")
    out = {"data_version": data["version"], "method": {"model": f"{ner.MODEL}@{ner.REVISION[:10]}"}}
    pe.set_corpus(list(article_text.values()))

    # ---- places
    print("places", flush=True)
    names = sorted({c["text"] for u, (t, _k, _a) in texts.items() for c in candidates(t, index, spans.get(u, []))})
    wd_names, wd_persons = sources.by_name(CACHE, names)
    rows = model.build_rows(texts, spans, places, index, wd_names, wd_persons)
    extra = gazetteer.extend_with_wikidata_names(places, wd_names)
    refs = {p.stem: model.load_reference(p) for p in sorted((REF / "places").glob("*.tsv"))}
    ptext = {u: t for u, (t, _k, _a) in texts.items()}
    thr, report, lab, y = model.evaluate(rows, texts, refs, lambda ms, aid: linking.link_article(ms, places, index, extra, ptext),
                                         model.place_link_ok)
    print(json.dumps(report))
    model.Placer(rows).fit(lab, y).predict(rows)
    by_aid, overrides = apply_overrides(rows, "places", thr)
    mentions = []
    for aid, ms in by_aid.items():
        linking.link_article(ms, places, index, extra, ptext)
        for r in ms:
            o = rule(overrides, r["text"], aid, r["uid"])
            if o and o[0] == "link" and o[1]:
                r["link"] = o[1] if o[1] in places else None      # "-": a place, but no entry fits
            mentions.append(r)
    out["method"]["places"] = {"gazetteers": ["Pleiades (pleiades.stoa.org, CC BY)", "Wikidata (wikidata.org, CC0)"],
                               "threshold": thr, "evaluation": report}
    out["places"], out_m = assemble_places(mentions, places)
    mentions_all = {"places": out_m}

    # ---- people, events
    from entities import periodo
    periods = periodo.load(CACHE)
    for kind, plural in (("person", "people"), ("event", "events")):
        print(plural, flush=True)
        cand = {u: pe.candidates(kind, t, spans.get(u, [])) for u, (t, _k, _a) in texts.items()}
        wanted = sorted({c["text"] for cs in cand.values() for c in cs})
        wd_people, wd_events = sources.people_and_events(CACHE, wanted if kind == "person" else [],
                                                         wanted if kind == "event" else [])
        wd = wd_people if kind == "person" else wd_events
        rows = model.build_rows_pe(kind, texts, spans, wd)
        refs = {p.stem: model.load_reference(p) for p in sorted((REF / plural).glob("*.tsv"))}

        def link(ms, aid, kind=kind, wd=wd):
            pe.link_article(kind, ms, wd, article_text[aid])
        thr, report, lab, y = model.evaluate(rows, texts, refs, link, lambda link_, lk: link_ in lk.split("|"),
                                             model.MIN_PRECISION_PE, se_tolerance=True)
        print(json.dumps(report))
        model.Placer(rows).fit(lab, y).predict(rows)
        by_aid, overrides = apply_overrides(rows, plural, thr)
        mentions = []
        for aid, ms in by_aid.items():
            link(ms, aid)
            for r in ms:
                o = rule(overrides, r["text"], aid, r["uid"])
                if o and o[0] == "link" and o[1]:
                    r["link"] = None if o[1] == "-" else o[1]
                mentions.append(r)
        # a name left unlinked in one article gets the link it has elsewhere, if Wikidata has only one ancient
        # entry of that name (never for "Ptolemy", "Alexander" and the like)
        targets = defaultdict(set)
        for r in mentions:
            if r["link"]:
                targets[fold(r["text"])].add(r["link"])
        for r in mentions:
            t = targets.get(fold(r["text"]))
            known = [h for h in wd.get(r["text"], {}).get("ancient", []) if h["sl"] > 0]
            if r["link"] is None and t and len(t) == 1 and len(known) == 1:
                r["link"] = next(iter(t))
        out["method"][plural] = {"gazetteers": ["Wikidata (wikidata.org, CC0)"] + (["PeriodO (perio.do, CC0), for dates"] if kind == "event" else []),
                                 "threshold": thr, "evaluation": report}
        out[plural], mentions_all[plural] = assemble_pe(kind, mentions, wd, periods if kind == "event" else None)
    out["mentions"] = mentions_all
    return out


def _group(mentions, prefix_key):
    from entities.text import fold
    groups = defaultdict(list)
    for r in mentions:
        groups[r["link"] or "name:" + fold(r["text"])].append(r)
    order = [eid for eid in sorted(groups, key=lambda k: (-len({r["aid"] for r in groups[k]}), k))
             if not (eid.startswith("name:") and max(r["p"] for r in groups[eid]) < KEEP_UNLINKED)]
    return groups, order


def _mentions(groups, order):
    index_of = {eid: i for i, eid in enumerate(order)}
    by_uid = defaultdict(list)
    for eid in order:
        for r in groups[eid]:
            by_uid[r["uid"]].append([index_of[eid], r["s"], r["e"], round(r["p"] * 100)])
    return {u: sorted(v, key=lambda m: m[1]) for u, v in sorted(by_uid.items())}


def assemble_places(mentions, places):
    groups, order = _group(mentions, "places")
    entities = []
    for eid in order:
        ms = groups[eid]
        e = {"id": eid, "label": Counter(r["text"] for r in ms).most_common(1)[0][0]}
        if not eid.startswith("name:"):
            p = places[eid]
            if eid.startswith("wd:"):
                e["uri"] = f"https://www.wikidata.org/wiki/{eid[3:]}"
                e["title"] = p.get("en") or p["title"]
            else:
                e["uri"] = f"https://pleiades.stoa.org/places/{eid}"
                e["title"] = p["title"]
                if p["desc"]:
                    e["desc"] = p["desc"][:DESC_CHARS] + ("…" if len(p["desc"]) > DESC_CHARS else "")
                if p.get("wd"):
                    e["wikidata"] = p["wd"]
            if p["lat"] is not None:
                e["lat"], e["lon"] = round(p["lat"], 4), round(p["lon"], 4)
        entities.append(e)
    return entities, _mentions(groups, order)


def model_dates():
    """entities/claude_dates.tsv: {key: (start, end, source)}, for events and periods no gazetteer dates."""
    from entities import periodo
    out = {}
    for line in open(HERE / "entities" / "claude_dates.tsv", encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        name, a, b, source = line.rstrip("\n").split("\t")[:4]
        out[periodo.key(name)] = (int(a), int(b), source)
    return out


def fuller_label(forms):
    """The most frequent form of a name, or, if the text also uses a fuller form containing it
    ("Vettius Valens" for "Valens", "Alexander the Great" for "Alexander"), the most frequent fuller form."""
    base = forms.most_common(1)[0][0]
    fuller = [(n, len(f), f) for f, n in forms.items() if f != base and (f.startswith(base + " ") or f.endswith(" " + base))]
    return max(fuller)[2] if fuller else base


def wikidata_extra():
    """entities/wikidata_extra.tsv: Wikidata id -> description, for entries the overrides link to by hand."""
    f = HERE / "entities" / "wikidata_extra.tsv"
    out = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                p = line.split("\t")
                out[p[0]] = p[1] if len(p) > 1 else ""
    return out


def assemble_pe(kind, mentions, wd, periods=None):
    """periods: the PeriodO index, which dates events and periods that Wikidata does not."""
    from entities import periodo
    items = {h["q"]: h for v in wd.values() for h in v.get("ancient", [])}
    for q, desc in wikidata_extra().items():      # entries named in overrides.tsv but not found by name
        items.setdefault(q, {"q": q, "desc": desc})
    groups, order = _group(mentions, kind)
    entities = []
    for eid in order:
        ms = groups[eid]
        e = {"id": eid, "label": fuller_label(Counter(r["text"] for r in ms))}
        h = items.get(eid)
        if h:
            e["uri"] = f"https://www.wikidata.org/wiki/{eid}"
            if h.get("desc"):
                e["desc"] = h["desc"][:DESC_CHARS]
            a, b = (h.get("born"), h.get("died")) if kind == "person" else (h.get("start"), h.get("end"))
            if (a is not None or b is not None) and not (a is not None and b is not None and a > b):
                e["dates"] = [a, b]                  # (start after end is an error in Wikidata: no dates then)
        if "dates" not in e and periods is not None:
            d = periodo.dates(periods, e["label"])
            if d:
                e["dates"], e["dates_from"] = [d[0], d[1]], f"PeriodO ({d[2]} definition{'s' if d[2] > 1 else ''})"
        if "dates" not in e and kind == "event":       # last pass: dates supplied from a model's own knowledge
            d = model_dates().get(periodo.key(e["label"]))
            if d:
                e["dates"], e["dates_from"] = [d[0], d[1]], f"{d[2]} (from the model's own knowledge)"
        entities.append(e)
    return entities, _mentions(groups, order)


def main():
    ap = argparse.ArgumentParser(description="Build entities.js (places named in the passages) from data.js.")
    ap.add_argument("--refresh", action="store_true", help="download Pleiades and Wikidata again (keeps the model's cached output)")
    args = ap.parse_args()
    data = jsdata.read(jsdata.DATA, jsdata.DATA_VAR)
    if not data or "version" not in data:
        sys.exit("data.js missing or without a version: run build.py first")
    try:
        import gliner  # noqa: F401
        import numpy  # noqa: F401
        import sklearn  # noqa: F401
        import wordfreq  # noqa: F401
    except ImportError:
        sys.exit("build_entities.py needs: pip install numpy scikit-learn wordfreq gliner")
    result = build(data, args.refresh)
    old = jsdata.read(jsdata.ENTITIES, jsdata.ENTITIES_VAR)
    if old and {k: v for k, v in old.items() if k != "built"} == result:
        print("entities.js unchanged")
        return 0
    jsdata.write(jsdata.ENTITIES, jsdata.ENTITIES_VAR, {"built": jsdata.now(), **result})
    counts = ", ".join(f"{len(result[k])} {k} ({sum(len(v) for v in result['mentions'][k].values())} mentions)"
                       for k in ("places", "people", "events"))
    print(f"entities.js written: {counts} (data version {data['version']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
