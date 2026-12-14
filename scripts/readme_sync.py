"""Keeps generated facts in sync: the README's test count and the timeline in docs/sdd-timeline.md.

Usage: uv run python scripts/readme_sync.py
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
TIMELINE = ROOT / "docs/sdd-timeline.md"


def main() -> None:
    collected = subprocess.run(["uv", "run", "pytest", "--co"], capture_output=True, text=True)
    n = re.search(r"^(\d+) tests? collected", collected.stdout, re.M).group(1)
    timeline = subprocess.run(
        ["python3", "scripts/sdd_timeline.py"], capture_output=True, text=True, check=True
    ).stdout.strip()
    text = README.read_text(encoding="utf-8")
    text = re.sub(r"\b\d{2,3} tests, offline, in CI", f"{n} tests, offline, in CI", text)
    text = re.sub(r"`uv run pytest` runs \d{2,3} tests", f"`uv run pytest` runs {n} tests", text)
    README.write_text(text, encoding="utf-8")
    text = TIMELINE.read_text(encoding="utf-8")
    start = text.index("| # | Time | +min | Phase | Commit |")
    end = text.index("\n\nThis commit and later ones follow the table")
    TIMELINE.write_text(text[:start] + timeline + text[end:], encoding="utf-8")
    print(f"README synced: {n} tests, {timeline.count(chr(10)) - 1} commits in the timeline")


if __name__ == "__main__":
    main()
