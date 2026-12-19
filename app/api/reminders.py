"""C1 — brouillons de rappel. AUCUN envoi.

Comme /approvals: seul un humain connecté (cookie de session) peut créer, modifier
ou approuver. Le token API n'est pas accepté: ni un script ni l'agent ne s'auto-approuvent.
"""
from contextlib import contextmanager
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.auth_routes import require_session_user
from app.auth.users import SessionUser
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.reminders import service as svc
from app.reminders.lint import lint

router = APIRouter(prefix="/reminder-drafts", tags=["reminder-drafts"])


class CreateIn(BaseModel):
    invoice_id: UUID
    channel: str
    language: str
    subject: str | None = None
    body: str | None = None


class EditIn(BaseModel):
    expected_version: int
    subject: str | None = None
    body: str | None = None


class ApproveIn(BaseModel):
    expected_version: int


def _actor(user: SessionUser) -> str:
    return f"user:{user.email}"[:100]


def _out(d: dict) -> dict:
    return {
        "id": str(d["id"]),
        "invoice_id": str(d["invoice_id"]),
        "invoice_number": d["invoice_number"],
        "channel": d["channel"],
        "language": d["language"],
        "status": d["status"],
        "version": d["version"],
        "subject": d["subject"],
        "body": d["body"],
        "approved_version": d["approved_version"],
        "approved_by": d["approved_by"],
        "approved_at": d["approved_at"].isoformat() if d["approved_at"] else None,
        "created_by": d["created_by"],
        "created_at": d["created_at"].isoformat(),
        "updated_at": d["updated_at"].isoformat(),
        # informatif: ce qui bloquerait l'approbation, visible AVANT de cliquer
        "issues": lint(d["subject"], d["body"], d["channel"], d["invoice_number"]),
    }


@contextmanager
def _http_errors():
    try:
        yield
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except (svc.Conflict, svc.Blocked) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except svc.LintFailed as e:
        raise HTTPException(status_code=422, detail={"message": "brouillon non conforme", "issues": e.issues})
    except (svc.Unsupported, ValueError) as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("", status_code=201)
def create(body: CreateIn, user: SessionUser = Depends(require_session_user)):
    with _http_errors(), tenant_scope(user.tenant_id), tenant_session() as s:
        d = svc.create_draft(s, user.tenant_id, body.invoice_id, body.channel, body.language,
                             body.subject, body.body, _actor(user), date.today())
    return _out(d)


@router.get("")
def list_all(status: str | None = None, invoice_id: UUID | None = None,
             user: SessionUser = Depends(require_session_user)):
    with tenant_scope(user.tenant_id), tenant_session() as s:
        rows = svc.list_drafts(s, status=status, invoice_id=invoice_id)
    return [_out(d) for d in rows]


@router.get("/{draft_id}")
def get_one(draft_id: UUID, user: SessionUser = Depends(require_session_user)):
    with _http_errors(), tenant_scope(user.tenant_id), tenant_session() as s:
        d = svc.get_draft(s, draft_id)
    return _out(d)


@router.patch("/{draft_id}")
def edit(draft_id: UUID, body: EditIn, user: SessionUser = Depends(require_session_user)):
    with _http_errors(), tenant_scope(user.tenant_id), tenant_session() as s:
        d = svc.edit_draft(s, draft_id, body.expected_version, body.subject, body.body, _actor(user))
    return _out(d)


@router.post("/{draft_id}/approve")
def approve(draft_id: UUID, body: ApproveIn, user: SessionUser = Depends(require_session_user)):
    with _http_errors(), tenant_scope(user.tenant_id), tenant_session() as s:
        d = svc.approve_draft(s, draft_id, body.expected_version, _actor(user))
    return _out(d)


@router.get("/{draft_id}/events")
def events(draft_id: UUID, user: SessionUser = Depends(require_session_user)):
    with _http_errors(), tenant_scope(user.tenant_id), tenant_session() as s:
        rows = svc.draft_events(s, draft_id)
    return [{**r, "created_at": r["created_at"].isoformat()} for r in rows]
