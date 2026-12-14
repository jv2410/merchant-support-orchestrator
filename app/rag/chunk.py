"""Split pages into overlapping chunks, each prefixed with its page context."""

import re

# ~4 characters per token for Portuguese prose.
CHUNK_CHARS = 1600  # ~400 tokens
OVERLAP_CHARS = 240  # ~60 tokens


def chunk_page(page: dict) -> list[dict]:
    """Pack paragraphs into chunks of ~CHUNK_CHARS with overlap.

    The `title > section` prefix goes into the indexed text so a chunk that
    never repeats the product name is still found by it (contextual retrieval).
    """
    prefix = f"{page['title']} > {page['section']}"
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\n", page["text"]) if p.strip()]
    chunks, current = [], ""
    for para in paragraphs:
        if current and len(current) + len(para) + 1 > CHUNK_CHARS:
            chunks.append(current)
            current = current[-OVERLAP_CHARS:]
        while len(para) > CHUNK_CHARS:  # very long paragraph: hard split
            chunks.append((current + " " + para[:CHUNK_CHARS]).strip())
            current, para = "", para[CHUNK_CHARS - OVERLAP_CHARS :]
        current = (current + "\n" + para).strip()
    if current:
        chunks.append(current)
    return [
        {
            "id": f"{page['url']}#{i}",
            "url": page["url"],
            "title": page["title"],
            "section": page["section"],
            "locale": page["locale"],
            "fetched_at": page["fetched_at"],
            "text": body,
            "indexed_text": f"{prefix}\n{body}",
        }
        for i, body in enumerate(chunks)
    ]
