"""Text helpers shared by the entity modules."""
import re
import unicodedata


def fold(s):
    """Case- and accent-insensitive key, as the search page folds (plus ’ -> ' and collapsed spaces)."""
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower().replace("ς", "σ").replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


# Words; a possessive 's is not part of a name ("Rome’s" -> "Rome").
TOKEN = re.compile(r"\w+(?:['’-]\w+)*(?<!['’]s)(?<!['’]S)", re.U)


def cap(w):
    """A capitalised word, a particle-prefixed name ("el-Fayyum", "es-Sabil"), or a Greek word."""
    c = w[0]
    if c.isupper() or "Ͱ" <= c <= "Ͽ" or "ἀ" <= c <= "῿":
        return True
    return bool(re.match(r"^(al|el|es|ed|en|er|ash|as|at|ad|an|ar|az|d|l)[-’']\w", w)) and any(ch.isupper() for ch in w)
