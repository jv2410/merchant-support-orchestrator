"""Versioned prompts: one Markdown file per agent with a `version:` front-matter header."""

from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent


@cache
def load_prompt(name: str) -> tuple[str, str]:
    """Returns (version, text) for app/prompts/<name>.md."""
    raw = (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    _, header, body = raw.split("---", 2)
    version = next(
        line.split(":", 1)[1].strip() for line in header.splitlines() if line.startswith("version")
    )
    return version, body.strip()
