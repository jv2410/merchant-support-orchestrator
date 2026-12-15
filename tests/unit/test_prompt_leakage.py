"""No evaluation question or seeded fact may appear in a prompt: a few-shot example equal or
nearly equal to a measured question, or carrying the seeded answer, would turn the eval into a
test of memorization. The whole text of every prompt is checked, not only labelled lines."""

import json
import re
import sqlite3
import unicodedata
from pathlib import Path

from app.data.seed import seed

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
            for turn in case.get("history", []) or []:  # earlier turns of multi-turn cases
                if isinstance(turn, str):
                    out.append((f"{path.name}:{case.get('id')}", turn))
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
                r'^(?:Message: "(.*)"|(?:Merchant|Question|Latest message): (.*))$',
                path.read_text(encoding="utf-8"),
                re.M,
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


def _prompt_texts() -> dict[str, str]:
    return {
        p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "app/prompts").glob("*.md"))
    }


def test_no_prompt_line_is_nearly_an_eval_question():
    questions = [(cid, set(_norm(q).split())) for cid, q in _eval_questions()]
    close = []
    for name, text in _prompt_texts().items():
        for line in re.split(r"[\n.?!]", text):
            words = set(_norm(line).split())
            if len(words) < 4:
                continue
            for cid, q in questions:
                if q and len(words & q) / len(words | q) >= 0.5:
                    close.append((name, line.strip()[:80], cid))
    assert not close, close


def _seeded_values(tmp_path) -> set[str]:
    """Money values, times, error codes, terminal ids and merchant ids of the seeded data."""
    db = tmp_path / "seed.sqlite"
    seed(str(db))
    con = sqlite3.connect(db)
    values: set[str] = set()
    for (merchant,) in con.execute("SELECT merchant_id FROM merchants"):
        values.add(merchant)
    for tid, seen, error in con.execute("SELECT terminal_id, last_seen, last_error FROM terminals"):
        values |= {tid, seen[11:16]} | ({error} if error else set())
    for created, amount, code in con.execute(
        "SELECT created_at, amount, decline_code FROM transactions"
    ):
        values |= {created[11:16], f"{amount:.2f}".replace(".", ",")}
        values |= {code} if code else set()
    for gross, net in con.execute("SELECT gross, net FROM receivables"):
        values |= {f"{gross:.2f}".replace(".", ","), f"{net:.2f}".replace(".", ",")}
    con.close()
    return values


def test_no_seeded_value_appears_in_a_prompt(tmp_path):
    values = _seeded_values(tmp_path)
    assert {"cliente1988", "T-1988-A", "ADQ 1-50", "89,90", "15:12"} <= values  # the probe works
    found = [
        (name, v)
        for name, text in _prompt_texts().items()
        for v in values
        if re.search(rf"(?<![\w,.:-]){re.escape(v)}(?![\w,:-])", text)
    ]
    assert not found, found


def _corpus_product_names() -> set[str]:
    names = set()
    for line in (ROOT / "data/raw/pages.jsonl").open(encoding="utf-8"):
        page = json.loads(line)
        names |= set(re.findall(r"\bGet [A-ZÀ-Ú][\wà-ú]+", f"{page['title']} {page['text']}"))
    return names - {"Get Ajuda"}  # the help centre, not a product


def test_writer_examples_use_no_real_product_name():
    """Examples in the prompts that write to the merchant (knowledge, support, synthesizer)
    carry invented facts; with a real product name they would teach the model false facts
    about it. The router's examples only classify messages, so they may name products."""
    names = _corpus_product_names()
    assert {"Get Smart", "Get Lite", "Get Tap"} <= names  # the probe works
    found = []
    for agent in ("knowledge", "support", "synthesizer"):
        text = (ROOT / f"app/prompts/{agent}.md").read_text(encoding="utf-8")
        examples = text[text.index("## Example") :] if "## Example" in text else ""
        found += [(agent, n) for n in names if n in examples]
    assert not found, found
