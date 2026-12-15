"""Fictitious merchant data with dates relative to today, plus demo API keys.

`cliente1988` is the merchant of the challenge examples: a Get Smart offline
since yesterday, a sale declined yesterday with a real Getnet error code, and
receivables from yesterday's sales. `cliente2000` exists to prove isolation;
`cliente3000` has no sales.
"""

import hashlib
import os
from datetime import date, datetime, time, timedelta

from app import clock
from app.data.db import connect, init_db

# Printed in the README so evaluators can call the API. Demo only.
DEMO_KEYS = {
    "cliente1988": "demo-key-cliente1988",
    "cliente2000": "demo-key-cliente2000",
    "cliente3000": "demo-key-cliente3000",
    "operator": "demo-key-operator",  # shared key, kept for compatibility
    "operator-ana": "demo-key-operator-ana",
    "operator-bruno": "demo-key-operator-bruno",
}

CARD_FEE = {"debit": 0.0137, "credit": 0.0315, "pix": 0.0}


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _role(principal: str) -> str:
    return "operator" if principal.startswith("operator") else "merchant"


def add_business_days(day: date, n: int) -> date:
    while n:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def _at(day: date, hh: int, mm: int) -> str:
    return datetime.combine(day, time(hh, mm)).isoformat(timespec="minutes")


def seed(db_path: str, today: date | None = None) -> None:
    today = today or clock.today()
    yesterday = today - timedelta(days=1)
    init_db(db_path)
    with connect(db_path) as conn:
        if os.getenv("SEED_DEMO_KEYS", "true").strip().lower() not in ("0", "false", "no"):
            conn.executemany(  # additive: a database seeded before a key existed gets it too
                "INSERT OR IGNORE INTO api_keys VALUES (?, ?, ?)",
                [(hash_key(k), principal, _role(principal)) for principal, k in DEMO_KEYS.items()],
            )
        if conn.execute("SELECT 1 FROM merchants LIMIT 1").fetchone():
            return  # already seeded
        conn.executemany(
            "INSERT INTO merchants VALUES (?, ?, ?)",
            [
                ("cliente1988", "Mercadinho Bom Preço", "card sales paid in 2 business days"),
                ("cliente2000", "Loja Dois", "card sales paid in 1 business day"),
                ("cliente3000", "Ateliê Três", "card sales paid in 2 business days"),
            ],
        )
        conn.executemany(
            "INSERT INTO terminals VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    "T-1988-A",
                    "cliente1988",
                    "Get Smart",
                    "wifi",
                    "offline",
                    _at(yesterday, 18, 40),
                    "ADQ 1-84",
                ),
                ("T-1988-B", "cliente1988", "Get Clássica", "4G", "online", _at(today, 8, 5), None),
                ("T-2000-A", "cliente2000", "Get Clássica", "4G", "online", _at(today, 9, 0), None),
                ("T-3000-A", "cliente3000", "Get Smart", "wifi", "online", _at(today, 7, 50), None),
            ],
        )
        sales = [
            # merchant, terminal, day, hh, mm, amount, method, installments, status, code, reason
            (
                "cliente1988",
                "T-1988-A",
                yesterday,
                9,
                14,
                45.50,
                "debit",
                1,
                "approved",
                None,
                None,
            ),
            (
                "cliente1988",
                "T-1988-A",
                yesterday,
                11,
                2,
                120.00,
                "credit",
                1,
                "approved",
                None,
                None,
            ),
            ("cliente1988", "T-1988-A", yesterday, 13, 47, 32.90, "pix", 1, "approved", None, None),
            (
                "cliente1988",
                "T-1988-A",
                yesterday,
                15,
                12,
                89.90,
                "credit",
                1,
                "declined",
                "ADQ 1-50",
                "card read error",
            ),
            (
                "cliente1988",
                "T-1988-B",
                yesterday,
                17,
                30,
                310.00,
                "credit",
                3,
                "approved",
                None,
                None,
            ),
            ("cliente1988", "T-1988-B", today, 8, 20, 18.00, "debit", 1, "approved", None, None),
            (
                "cliente2000",
                "T-2000-A",
                yesterday,
                10,
                0,
                999.00,
                "credit",
                1,
                "approved",
                None,
                None,
            ),
            (
                "cliente2000",
                "T-2000-A",
                yesterday,
                16,
                45,
                77.70,
                "debit",
                1,
                "declined",
                "ADQ 4-23",
                "insufficient funds",
            ),
        ]
        for i, (mid, tid, day, hh, mm, amount, method, inst, status, code, reason) in enumerate(
            sales, start=1
        ):
            txn_id = f"TX{i:04d}"
            conn.execute(
                "INSERT INTO transactions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (txn_id, mid, tid, _at(day, hh, mm), amount, method, inst, status, code, reason),
            )
            if status != "approved":
                continue
            fee = round(amount * CARD_FEE[method], 2)
            days = 0 if method == "pix" else (1 if mid == "cliente2000" else 2)
            expected = add_business_days(day, days) if days else day
            conn.execute(
                "INSERT INTO receivables VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f"R{i:04d}",
                    mid,
                    txn_id,
                    day.isoformat(),
                    amount,
                    fee,
                    round(amount - fee, 2),
                    expected.isoformat(),
                    "paid" if expected <= today else "scheduled",
                ),
            )
