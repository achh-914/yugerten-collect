"""Lecture des comptes via les fonctions SECURITY DEFINER (voir migration 0008)."""
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from app.core.db import SessionLocal


@dataclass(frozen=True)
class LoginRow:
    id: UUID
    tenant_id: UUID
    password_hash: str
    role: str
    active: bool
    session_version: int


@dataclass(frozen=True)
class SessionUser:
    id: UUID
    tenant_id: UUID
    email: str
    role: str


def find_for_login(email: str) -> LoginRow | None:
    s = SessionLocal()
    try:
        r = s.execute(text("SELECT * FROM auth_user_for_email(:e)"),
                      {"e": email.strip().lower()}).first()
        return LoginRow(r.id, r.tenant_id, r.password_hash, r.role, r.active,
                        r.session_version) if r else None
    finally:
        s.close()


def current_user(user_id: UUID, tenant_id: UUID, version: int) -> SessionUser | None:
    """Valide un cookie: compte actif, même tenant, même session_version."""
    s = SessionLocal()
    try:
        r = s.execute(text("SELECT * FROM auth_user_by_id(:i)"), {"i": user_id}).first()
    finally:
        s.close()
    if not r or not r.active or r.tenant_id != tenant_id or r.session_version != version:
        return None
    return SessionUser(r.id, r.tenant_id, r.email, r.role)
