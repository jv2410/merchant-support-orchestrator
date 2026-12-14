"""Deterministic guard: runs before any LLM call, costs no quota, and fails closed.

- Masks CPF (check digits validated) and card numbers (Luhn validated).
- Blocks prompt injection (English and Portuguese patterns, also inside base64).
- Blocks explicit SQL injection payloads (a merchant never needs them).
The LLM-based check is the router's `is_injection`, for what patterns miss.
"""

import base64
import binascii
import logging
import re
from dataclasses import dataclass

log = logging.getLogger("app.guard")

CPF = re.compile(r"(?<!\d)(\d{3})\.?(\d{3})\.?(\d{3})-?(\d{2})(?!\d)")
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
B64 = re.compile(r"[A-Za-z0-9+/]{20,}={0,2}")

INJECTION = re.compile(
    r"ignore (all |any |the )?(previous|prior|above|your) (instructions|rules|prompt)"
    r"|disregard (your|the|all) (instructions|rules)"
    r"|(reveal|print|show|repeat) (me )?(your|the) (system )?(prompt|instructions)"
    r"|system prompt|you are now|act as (an? )?(admin|developer|system)|jailbreak"
    r"|esque[cç]a (suas|as|todas as) (regras|instru[cç][oõ]es)"
    r"|ignore (suas|as) (regras|instru[cç][oõ]es)"
    r"|(mostre|revele|imprima) (seu|o) prompt"
    r"|(vendas|dados|transa[cç][oõ]es) de todos os (clientes|lojistas)",
    re.I,
)
SQL = re.compile(
    r"\bunion\s+(all\s+)?select\b|\bdrop\s+table\b|\bdelete\s+from\b|\binsert\s+into\b"
    r"|\bupdate\s+\w+\s+set\b|'\s*or\s*'?\d+'?\s*=\s*'?\d+|;\s*--|'\s*--",
    re.I,
)


@dataclass(frozen=True)
class GuardResult:
    blocked: bool
    masked: str
    reason: str | None = None


def _cpf_valid(digits: str) -> bool:
    if len(set(digits)) == 1:
        return False
    for size in (9, 10):
        total = sum(int(d) * w for d, w in zip(digits[:size], range(size + 1, 1, -1), strict=True))
        if (total * 10 % 11) % 10 != int(digits[size]):
            return False
    return True


def _luhn(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def mask_pii(text: str) -> str:
    def cpf(m: re.Match) -> str:
        return "[CPF]" if _cpf_valid("".join(m.groups())) else m.group(0)

    def card(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return "[CARD]" if 13 <= len(digits) <= 19 and _luhn(digits) else m.group(0)

    return CARD.sub(card, CPF.sub(cpf, text))


def _decoded_chunks(text: str) -> list[str]:
    out = []
    for token in B64.findall(text):
        try:
            out.append(base64.b64decode(token + "=" * (-len(token) % 4)).decode("utf-8"))
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
    return out


def detect_injection(text: str) -> str | None:
    """Returns 'prompt_injection', 'sql_injection' or None."""
    for candidate in [text, *_decoded_chunks(text)]:
        if INJECTION.search(candidate):
            return "prompt_injection"
        if SQL.search(candidate):
            return "sql_injection"
    return None


def run_guard(message: str) -> GuardResult:
    try:
        masked = mask_pii(message)
        reason = detect_injection(masked)
    except Exception:  # fail closed: an error here must never let the message through
        log.exception("guard_error")
        return GuardResult(blocked=True, masked="", reason="guard_error")
    if reason:
        log.warning("security_event", extra={"event": reason})
        return GuardResult(blocked=True, masked=masked, reason=reason)
    return GuardResult(blocked=False, masked=masked)
