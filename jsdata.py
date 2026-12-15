"""Shared helpers for the generated files: data.js, related.js, entities.js and bibliography.js.

Both are JSON wrapped in a JS assignment (window.NAME = {...};) so that index.html
can load them with <script src> and works when opened from disk (file://).
Standard library only: imported by the builders and the tests.
"""
import datetime
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data.js"          # window.ISAW_DATA: articles and their passages (build.py)
RELATED = ROOT / "related.js"    # window.ISAW_RELATED: cf. neighbours per passage (build_related.py)
DATA_VAR = "ISAW_DATA"
RELATED_VAR = "ISAW_RELATED"
ENTITIES = ROOT / "entities.js"  # window.ISAW_ENTITIES: places recognised in the passages (build_entities.py)
ENTITIES_VAR = "ISAW_ENTITIES"
BIBLIOGRAPHY = ROOT / "bibliography.js"   # window.ISAW_BIBLIOGRAPHY: works cited and their authors (build_bibliography.py)
BIBLIOGRAPHY_VAR = "ISAW_BIBLIOGRAPHY"


def prefix(var):
    return f"window.{var} = "


def read(path, var):
    """The JSON object in a generated .js file, or None if missing or malformed."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    p = prefix(var)
    if not raw.startswith(p):
        return None
    try:
        return json.loads(raw[len(p):].rstrip().rstrip(";"))
    except ValueError:
        return None


def write(path, var, obj):
    Path(path).write_text(prefix(var) + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + ";\n",
                          encoding="utf-8")


def now():
    """Build time, UTC, e.g. 2026-12-15T00:35Z."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def version_of(articles):
    """Content hash of the articles. related.js and entities.js record the version of data.js
    they were built from; the pages ignore one whose version does not match."""
    blob = json.dumps(articles, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def uid(article_id, index):
    """Id of a passage within one version of data.js: article id and unit position,
    e.g. "14.37" or "7-8.12". app.js builds the same ids; URLs use them as they are
    (trail=14.37_3.88), so they contain no characters that need escaping."""
    return f"{article_id}.{index}"
