"""The place gazetteer: Pleiades places (with their names from Pleiades and from Wikidata items that
carry a Pleiades ID) plus modern places from Wikidata that have no Pleiades counterpart (ids "wd:Q…").
Each place gets a prior: how prominent it is (Wikidata sitelinks, number of names, connections, kind)."""
import csv
import gzip
import json
import math
import re
from collections import defaultdict

from .text import fold

KIND_WEIGHT = {"modern-country": 1.0, "modern-continent": 1.0, "modern-city": 0.8, "modern-state": 0.7,
               "modern-region": 0.8, "settlement": 1.0, "urban": 1.0, "region": 1.0, "island": 1.0, "river": 0.9,
               "mountain": 0.8, "port": 0.9, "sanctuary": 0.8, "archaeological-site": 0.9, "people": 0.6,
               "province-2": 0.7, "province": 0.6, "unlocated": 0.3, "label": 0.6, "unlabeled": 0.4}
SITELINK_W = 1.0
BIG = re.compile(r"region|province|country|continent|state|label|people|diocese|satrapy")


def _place(pid, title, types, lat, lon, desc="", conn=0):
    return dict(id=pid, title=title, types=types, lat=lat, lon=lon, desc=desc, conn=conn,
                names=set(), sitelinks=0, wd=None, en=None)


def load(cache, aliases_path):
    places = {}
    with gzip.open(cache / "pleiades-places-latest.csv.gz", "rt", encoding="utf-8") as f:
        for x in csv.DictReader(f):
            if x["title"].startswith("Withdrawn"):
                continue
            conn = [c for c in (x["connectsWith"] + "," + x["hasConnectionsWith"]).split(",") if c.strip()]
            places[x["id"]] = _place(x["id"], x["title"].strip(), [t.strip() for t in x["featureTypes"].split(",") if t.strip()],
                                     float(x["reprLat"]) if x["reprLat"] else None, float(x["reprLong"]) if x["reprLong"] else None,
                                     x["description"].strip(), len(conn))
    for p in places.values():
        for t in re.sub(r"\(.*?\)", "", p["title"]).split("/"):
            t = t.strip(" *?[]")
            if len(t) >= 3:
                p["names"].add(t)
    with gzip.open(cache / "pleiades-names-latest.csv.gz", "rt", encoding="utf-8") as f:
        for x in csv.DictReader(f):
            p = places.get(x["pid"].rsplit("/", 1)[-1])
            if not p:
                continue
            for n in [x["nameAttested"]] + x["nameTransliterated"].split(","):
                n = re.sub(r"[\[\]()?]", "", n).strip(" -")
                if len(n) >= 3 and not re.search(r"[ꜣꜥʿ]|\d", n):   # skip Egyptian transliterations and numbered labels
                    p["names"].add(n)
    labels = json.loads((cache / "wd_labels.json").read_text())
    with_pleiades = set()
    for q, pid, name, sl in json.loads((cache / "wd_pleiades.json").read_text()):
        with_pleiades.add(q)
        p = places.get(pid.rsplit("/", 1)[-1])
        if not p:
            continue
        if sl >= p["sitelinks"]:
            p["sitelinks"], p["wd"] = sl, q
        name = re.sub(r"\s*\(.*?\)\s*", " ", name).strip()
        if len(name) >= 3:
            p["names"].add(name)
    for p in places.values():
        if p["wd"] in labels:
            p["en"] = labels[p["wd"]]
    for q, name, sl, lat, lon, kind in json.loads((cache / "wd_modern.json").read_text()):
        if q in with_pleiades:
            continue
        pid = "wd:" + q
        p = places.get(pid)
        if p is None:
            p = places[pid] = _place(pid, labels.get(q, name), ["modern-" + kind], lat, lon)
            p["sitelinks"], p["wd"], p["en"] = sl, q, labels.get(q)
        name = re.sub(r"\s*\(.*?\)\s*", " ", name).strip()
        if len(name) >= 3:
            p["names"].add(name)
    for line in open(aliases_path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        name, pid = line.rstrip("\n").split("\t")[:2]
        if pid in places:
            places[pid]["names"].add(name)
            places[pid].setdefault("aliases", set()).add(name)   # curated English names count as the title
    index = defaultdict(set)
    for p in places.values():
        p["prior"] = (SITELINK_W * math.log1p(p["sitelinks"]) + 0.5 * math.log1p(len(p["names"])) + 0.3 * math.log1p(p["conn"])
                      + max([KIND_WEIGHT.get(t, 0.5) for t in p["types"]] or [0.3]))
        for n in p["names"]:
            k = fold(n)
            if len(k) >= 3:
                index[k].add(p["id"])
    return places, index


def extend_with_wikidata_names(places, wd_names, min_sitelinks=3):
    """Wikidata places found by exact name, as a fallback index (folded name -> ids) used only for names
    the gazetteer does not know. Items with a Pleiades ID map to that Pleiades place."""
    extra = defaultdict(set)
    for name, found in wd_names.items():
        for q, sl, lat, lon, pl in found:
            pid = pl.rsplit("/", 1)[-1] if pl else None
            if pid not in places:
                if sl < min_sitelinks:
                    continue
                pid = "wd:" + q
                if pid not in places:
                    places[pid] = _place(pid, name, ["modern-other"], lat, lon)
                    places[pid].update(sitelinks=sl, wd=q, en=name, prior=math.log1p(sl) + 0.6)
                    places[pid]["names"].add(name)
            extra[fold(name)].add(pid)
    return extra
