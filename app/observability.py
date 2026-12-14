"""Structured JSON logs with a trace id per request and no raw identifiers.

`merchant_ref` is an HMAC of the user id: stable for joining a merchant's
events, useless for identifying them without the secret.
"""

import hashlib
import hmac
import json
import logging
import os
import sys
import time
from functools import wraps

RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


def merchant_ref(user_id: str, secret: str) -> str:
    return "m_" + hmac.new(secret.encode(), user_id.encode(), hashlib.sha256).hexdigest()[:12]


def estimated_cost_usd(input_tokens: int, output_tokens: int) -> float:
    """Cost from per-million-token prices set in the environment (0 on a free tier)."""
    price_in = float(os.getenv("LLM_PRICE_IN_PER_MTOK", "0"))
    price_out = float(os.getenv("LLM_PRICE_OUT_PER_MTOK", "0"))
    return round((input_tokens * price_in + output_tokens * price_out) / 1_000_000, 6)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        payload.update({k: v for k, v in vars(record).items() if k not in RESERVED})
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info).splitlines()[-1]
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging() -> None:
    logger = logging.getLogger("app")
    if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def traced(name: str, fn, on_done=None):
    """Wraps a graph node: logs its duration and outcome with the request's trace id;
    `on_done(name, seconds)` receives the duration (used for /metrics)."""
    log = logging.getLogger("app.graph")

    @wraps(fn)
    def node(state):
        started = time.perf_counter()
        try:
            return fn(state)
        except Exception:
            log.exception("node_failed", extra={"trace_id": state.get("trace_id"), "node": name})
            raise
        finally:
            seconds = time.perf_counter() - started
            log.info(
                "node_done",
                extra={"trace_id": state.get("trace_id"), "node": name, "ms": int(seconds * 1000)},
            )
            if on_done:
                on_done(name, seconds)

    return node
