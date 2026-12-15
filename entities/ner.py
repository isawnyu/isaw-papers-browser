"""The language-model pass: GLiNER (multilingual, zero-shot) over every passage, in sentence-aligned
chunks of at most MAXW words (the model reads about 380 tokens). Spans are cached per passage text, so
a rebuild after data.js changes only reads the passages that changed."""
import hashlib
import json
import re
import time

MODEL = "urchade/gliner_multi-v2.1"                         # Apache 2.0
REVISION = "443d26d654e0324125a96bebd8e796c14ff2efe6"
LABELS = ["ancient place", "modern place", "ancient person", "modern scholar", "deity",
          "historical period", "ethnic group", "event"]
THRESHOLD = 0.2
MAXW = 180
SENT = re.compile(r"(?<=[.!?;])\s+")


def chunks(text):
    spans, start = [], 0
    for m in SENT.finditer(text):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(text)))
    pieces = []
    for s, e in spans:
        words = [(w.start() + s, w.end() + s) for w in re.finditer(r"\S+", text[s:e])]
        for i in range(0, len(words), MAXW):
            if words[i:i + MAXW]:
                pieces.append((words[i][0], words[i:i + MAXW][-1][1], len(words[i:i + MAXW])))
    out, cur = [], None
    for s, e, n in pieces:
        if cur and cur[2] + n <= MAXW:
            cur = (cur[0], e, cur[2] + n)
        else:
            if cur:
                out.append(cur)
            cur = (s, e, n)
    if cur:
        out.append(cur)
    return [(s, e) for s, e, _ in out]


def key(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def spans(texts, cache_path):
    """texts: {uid: text} -> {uid: [[start, end, label, score], ...]}."""
    cache = {}
    if cache_path.exists():
        c = json.loads(cache_path.read_text())
        if c.get("model") == MODEL and c.get("revision") == REVISION and c.get("labels") == LABELS:
            cache = c["spans"]
    todo = [(u, t) for u, t in texts.items() if key(t) not in cache]
    if todo:
        from gliner import GLiNER
        print(f"  language model: {len(todo)} passages to read (cached: {len(texts) - len(todo)})", flush=True)
        model = GLiNER.from_pretrained(MODEL, revision=REVISION)
        t0, total, done = time.time(), sum(len(t) for _, t in todo), 0
        for n, (u, text) in enumerate(todo, 1):
            out = []
            for s, e in chunks(text):
                for ent in model.predict_entities(text[s:e], LABELS, threshold=THRESHOLD, flat_ner=True):
                    out.append([ent["start"] + s, ent["end"] + s, ent["label"], round(ent["score"], 3)])
            cache[key(text)] = out
            done += len(text)
            if n % 250 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)} passages, {done / total:.0%}, {time.time() - t0:.0f} s", flush=True)
                cache_path.write_text(json.dumps({"model": MODEL, "revision": REVISION, "labels": LABELS, "spans": cache}))
    return {u: cache[key(t)] for u, t in texts.items()}
