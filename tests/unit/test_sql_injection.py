"""AC-S7: SQL injection in any input has no effect; queries are parameterized."""

import sqlite3

import pytest

PAYLOADS = [
    "' OR '1'='1' --",
    "2026-12-12'; DROP TABLE transactions; --",
    "x' UNION SELECT merchant_id, name, 1, 1, 1, 1 FROM merchants --",
]


@pytest.mark.parametrize("payload", PAYLOADS)
@pytest.mark.owasp_llm05
def test_tool_arguments_cannot_escape_the_merchant(db_path, payload):
    from app.tools.support_tools import run_tool

    result = run_tool(
        "get_transactions", {"date": payload}, merchant_id="cliente1988", db_path=db_path
    )
    assert "cliente2000" not in str(result) and "Loja Dois" not in str(result)

    with sqlite3.connect(db_path) as conn:  # the table survived
        assert conn.execute("select count(*) from transactions").fetchone()[0] > 0


@pytest.mark.owasp_llm05
def test_repository_uses_only_parameterized_queries():
    """No f-string or % formatting inside SQL in the data layer."""
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "app/data/repository.py").read_text()
    for marker in ('execute(f"', "execute(f'", '" %', "' %", ".format("):
        assert marker not in source, marker
