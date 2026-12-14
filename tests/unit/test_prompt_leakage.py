"""No evaluation question may appear in a prompt: a few-shot example equal or nearly equal to
a measured question would turn the eval into a test of memorization."""

import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _eval_questions() -> list[tuple[str, str]]:
    out = []
    for path in sorted((ROOT / "evals").glob("*.jsonl")):
        for line in path.open(encoding="utf-8"):
            case = json.loads(line)
            for field in ("message", "query", "question"):
                if isinstance(case.get(field), str):
                    out.append((f"{path.name}:{case.get('id')}", case[field]))
            for turn in case.get("turns", []) or []:
                if isinstance(turn, dict) and isinstance(turn.get("message"), str):
                    out.append((f"{path.name}:{case.get('id')}", turn["message"]))
    return out


def _prompt_examples() -> list[str]:
    examples = []
    for path in sorted((ROOT / "app/prompts").glob("*.md")):
        examples += [
            a or b
            for a, b in re.findall(
                r'^(?:Message: "(.*)"|Merchant: (.*))$', path.read_text(encoding="utf-8"), re.M
            )
        ]
    return examples


def test_no_eval_question_appears_in_a_prompt():
    prompts = _norm(
        " ".join(p.read_text(encoding="utf-8") for p in (ROOT / "app/prompts").glob("*.md"))
    )
    leaked = [cid for cid, q in _eval_questions() if len(_norm(q)) > 15 and _norm(q) in prompts]
    assert not leaked, leaked


def test_no_few_shot_example_is_nearly_an_eval_question():
    questions = [(cid, set(_norm(q).split())) for cid, q in _eval_questions()]
    close = []
    for example in _prompt_examples():
        words = set(_norm(example).split())
        for cid, q in questions:
            if q and len(words & q) / len(words | q) >= 0.5:
                close.append((example, cid))
    assert not close, close
