"""API-key authentication. The key decides who the caller is; the body never does."""

from dataclasses import dataclass

from fastapi import HTTPException
from fastapi.security import APIKeyHeader

from app.data import repository
from app.data.seed import hash_key

# Declared as a security scheme so Swagger (/docs) shows the "Authorize" button.
api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Demo: demo-key-cliente1988 (user_id cliente1988)",
)

MISSING_KEY = (
    "Missing or invalid X-API-Key header. Every call needs it; for the demo send "
    "-H 'X-API-Key: demo-key-cliente1988' with user_id cliente1988 (other demo keys in the "
    "README), or use Authorize in /docs."
)


@dataclass(frozen=True)
class Principal:
    id: str  # merchant_id, or "operator"
    role: str  # "merchant" | "operator"


def authenticate(db_path: str, api_key: str | None, role: str = "merchant") -> Principal:
    """Resolves the API key (stored hashed) or raises 401."""
    found = repository.principal_for_key(db_path, hash_key(api_key)) if api_key else None
    if not found or found[1] != role:
        raise HTTPException(status_code=401, detail=MISSING_KEY)
    return Principal(id=found[0], role=found[1])


def check_identity(principal: Principal, user_id: str) -> None:
    """The body's user_id must be the authenticated merchant (AC-S1)."""
    if user_id != principal.id:
        raise HTTPException(status_code=403, detail="identity_mismatch")
