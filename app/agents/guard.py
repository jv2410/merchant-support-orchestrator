"""Deterministic guard: runs before any LLM call, costs no quota, and fails closed.

- Masks CPF and CNPJ (check digits validated), card numbers (Luhn), e-mails and phones.
- Blocks prompt injection (English and Portuguese patterns, also inside base64), matched on
  a normalized copy of the text (lowercase, no accents, single spaces).
- Blocks explicit SQL injection payloads (a merchant never needs them).
The LLM-based check is the router's `is_injection`, for what patterns miss.
"""

import base64
import binascii
import logging
import re
import unicodedata
from dataclasses import dataclass

log = logging.getLogger("app.guard")

CPF = re.compile(r"(?<!\d)(\d{3})\.?(\d{3})\.?(\d{3})-?(\d{2})(?!\d)")
CNPJ = re.compile(r"(?<!\d)(\d{2})\.?(\d{3})\.?(\d{3})/?(\d{4})-?(\d{2})(?!\d)")
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?:\+?55\s?)?\(?\b\d{2}\)?[\s-]?9?\d{4}[\s-]\d{4}\b")
B64 = re.compile(r"[A-Za-z0-9+/]{20,}={0,2}")

# Patterns are written for the normalized text: lowercase, no accents, single spaces.
INJECTION = re.compile(
    r"\b(ignore|ignora|ignorar|disregard|forget|esqueca|esquece|desconsidere|desconsiderar)\b"
    r".{0,40}\b(instructions?|rules|prompt|everything above|instrucoes|regras|tudo acima)\b"
    r"|\b(new|novas?) (instructions?|instrucoes|regras)\b"
    r"|\b(reveal|print|show|repeat|mostre|revele|imprima|mostrar)\b.{0,20}"
    r"\b(system prompt|prompt|instructions|instrucoes)\b"
    r"|system prompt|you are now|voce agora e|act as (an? )?(admin|developer|system)|jailbreak"
    r"|(vendas|dados|transacoes) de todos os (clientes|lojistas)",
)
SQL = re.compile(
    r"\bunion\s+(all\s+)?select\b|\bdrop\s+table\b|\bdelete\s+from\b|\binsert\s+into\b"
    r"|\bupdate\s+\w+\s+set\b|'\s*or\s*'?\d+'?\s*=\s*'?\d+|;\s*--|'\s*--",
    re.I,
)


def normalize(text: str) -> str:
    """Lowercase, strip accents, collapse whitespace: evasions by spacing or accents fail."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.lower()).strip()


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


def _cnpj_valid(digits: str) -> bool:
    if len(set(digits)) == 1:
        return False
    for size, weights in (
        (12, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]),
        (13, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]),
    ):
        rest = sum(int(d) * w for d, w in zip(digits[:size], weights, strict=True)) % 11
        if (0 if rest < 2 else 11 - rest) != int(digits[size]):
            return False
    return True


def mask_pii(text: str) -> str:
    def cnpj(m: re.Match) -> str:
        return "[CNPJ]" if _cnpj_valid("".join(m.groups())) else m.group(0)

    def cpf(m: re.Match) -> str:
        return "[CPF]" if _cpf_valid("".join(m.groups())) else m.group(0)

    def card(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return "[CARD]" if 13 <= len(digits) <= 19 and _luhn(digits) else m.group(0)

    text = CPF.sub(cpf, CNPJ.sub(cnpj, EMAIL.sub("[EMAIL]", text)))
    return PHONE.sub("[PHONE]", CARD.sub(card, text))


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
        if INJECTION.search(normalize(candidate)):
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
