"""Build the hybrid index (BM25 + embeddings) from data/raw/pages.jsonl.

Run with `make index`. Output in data/index/: chunks.jsonl, embeddings.npy, bm25/.
"""

import json
import os
import sys
from pathlib import Path

import bm25s
import numpy as np

from app.rag.chunk import chunk_page
from app.rag.text import tokenize

EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
RAW = Path("data/raw/pages.jsonl")
INDEX_DIR = Path("data/index")


def embedder(cache_dir: str | None = None):
    """The embedding model; in the image it is baked into FASTEMBED_CACHE_PATH at build time."""
    from fastembed import TextEmbedding

    cache_dir = cache_dir or os.getenv("FASTEMBED_CACHE_PATH")
    offline = os.getenv("HF_HUB_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}
    return TextEmbedding(model_name=EMBED_MODEL, cache_dir=cache_dir, local_files_only=offline)


def embed(texts: list[str], model) -> np.ndarray:
    vectors = np.array(list(model.embed(texts)), dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def build(raw: Path = RAW, out: Path = INDEX_DIR, model=None) -> int:
    pages = [json.loads(line) for line in raw.open(encoding="utf-8")]
    chunks = [c for page in pages for c in chunk_page(page)]
    out.mkdir(parents=True, exist_ok=True)

    with (out / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    retriever = bm25s.BM25()
    retriever.index([tokenize(c["indexed_text"]) for c in chunks], show_progress=False)
    retriever.save(str(out / "bm25"))

    vectors = embed([c["indexed_text"] for c in chunks], model or embedder())
    np.save(out / "embeddings.npy", vectors)
    return len(chunks)


if __name__ == "__main__":
    n = build()
    print(f"indexed {n} chunks into {INDEX_DIR}", file=sys.stderr)
