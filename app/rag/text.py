"""Text normalization shared by indexing and retrieval (must stay identical in both)."""

import re
import unicodedata

# Short Portuguese/English stopword list: enough for BM25 on short merchant questions.
STOPWORDS = set(
    """a o as os um uma uns umas de do da dos das em no na nos nas por para pra com sem
    e ou que se sua seu suas seus como mais muito ja nao sim ao aos the an of to in on
    for with and or is are be can i my your it this that do does how what when""".split()
)


def strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )


def tokenize(text: str) -> list[str]:
    text = strip_accents(text.lower())
    return [t for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text) if t not in STOPWORDS]
