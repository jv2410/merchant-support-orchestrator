"""API-key authentication. The key decides who the caller is; the body never does."""

from dataclasses import dataclass

from fastapi import HTTPException

from app.data import repository
from app.data.seed import hash_key


@dataclass(frozen=True)
class Principal:
    id: str  # merchant_id, or "operator"
    role: str  # "merchant" | "operator"


def authenticate(db_path: str, api_key: str | None, role: str = "merchant") -> Principal:
    """Resolves the API key (stored hashed) or raises 401."""
    found = repository.principal_for_key(db_path, hash_key(api_key)) if api_key else None
    if not found or found[1] != role:
        raise HTTPException(status_code=401, detail="invalid_api_key")
    return Principal(id=found[0], role=found[1])


def check_identity(principal: Principal, user_id: str) -> None:
    """The body's user_id must be the authenticated merchant (AC-S1)."""
    if user_id != principal.id:
        raise HTTPException(status_code=403, detail="identity_mismatch")
