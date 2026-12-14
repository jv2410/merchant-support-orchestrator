"""Versioned prompts: one Markdown file per agent with a `version:` front-matter header."""

from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent


# Agents whose text reaches the merchant share one voice (the "Personality" step of the
# challenge diagram): personality.md is prepended to their prompts.
WITH_PERSONALITY = {"knowledge", "support", "synthesizer"}


def _read(name: str) -> tuple[str, str]:
    raw = (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    _, header, body = raw.split("---", 2)
    version = next(
        line.split(":", 1)[1].strip() for line in header.splitlines() if line.startswith("version")
    )
    return version, body.strip()


@cache
def load_prompt(name: str) -> tuple[str, str]:
    """Returns (version, text) for app/prompts/<name>.md, with the shared voice first for the
    agents that write to the merchant."""
    version, body = _read(name)
    if name in WITH_PERSONALITY:
        voice_version, voice = _read("personality")
        return f"{version}+{voice_version}", f"{voice}\n\n{body}"
    return version, body
