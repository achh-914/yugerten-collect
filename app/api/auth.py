import hashlib
import secrets
from uuid import UUID

from fastapi import Header, HTTPException
from sqlalchemy import text

from app.core.db import SessionLocal
from app.core.tenant_context import set_current_tenant


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return "yc_" + secrets.token_urlsafe(32)


def lookup_tenant(token: str) -> UUID | None:
    s = SessionLocal()
    try:
        row = s.execute(
            text("SELECT tenant_id FROM api_tokens WHERE token_hash = :h AND revoked = false"),
            {"h": hash_token(token)},
        ).first()
        return row.tenant_id if row else None
    finally:
        s.close()


def require_tenant(authorization: str | None = Header(default=None)) -> UUID:
    """Le tenant vient UNIQUEMENT du token, jamais du body ni de l'URL."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing token")
    tenant_id = lookup_tenant(authorization[7:])
    if tenant_id is None:
        raise HTTPException(status_code=401, detail="invalid token")
    set_current_tenant(tenant_id)
    return tenant_id
