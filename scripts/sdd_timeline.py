"""Prints the SDD timeline (Markdown table) from git history: commit order, time, phase.

Usage: python3 scripts/sdd_timeline.py   (standard library + git only)
"""

import subprocess
from datetime import datetime

PHASES = [
    ("docs(spec)", "spec"),
    ("test", "tests"),
    ("chore(data)", "data prep"),
    ("chore", "setup"),
    ("feat", "build"),
    ("fix", "fix"),
    ("ci", "ci"),
    ("docs", "docs"),
]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def main() -> None:
    tags = {}
    refs = git("for-each-ref", "refs/tags", "--format=%(refname:short) %(*objectname)")
    for line in refs.splitlines():
        name, sha = line.split()
        tags[sha] = name
    rows = [
        line.split("\x1f")
        for line in git("log", "--reverse", "--format=%H\x1f%aI\x1f%s").splitlines()
    ]
    start = datetime.fromisoformat(rows[0][1])
    print("| # | Time | +min | Phase | Commit |")
    print("|---|---|---|---|---|")
    for i, (sha, when, subject) in enumerate(rows, start=1):
        t = datetime.fromisoformat(when)
        phase = next((p for prefix, p in PHASES if subject.startswith(prefix)), "other")
        tag = f" **[{tags[sha]}]**" if sha in tags else ""
        mins = int((t - start).total_seconds() // 60)
        print(f"| {i} | {t:%H:%M} | {mins} | {phase} | `{sha[:7]}` {subject}{tag} |")


if __name__ == "__main__":
    main()
