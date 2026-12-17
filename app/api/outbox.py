"""Emails sortants: un humain connecté (cookie de session) approuve, puis l'envoi part."""
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.auth_routes import require_session_user
from app.auth.users import SessionUser
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.messaging import outbound
from app.messaging.email_sender import EmailNotConfigured, build_sender

router = APIRouter(prefix="/outbox", tags=["outbox"])


class DraftIn(BaseModel):
    invoice_id: UUID


@router.get("")
def list_pending(user: SessionUser = Depends(require_session_user)):
    with tenant_scope(user.tenant_id), tenant_session() as s:
        rows = outbound.pending_messages(s)
    return [
        {"id": str(r.id), "invoice_id": str(r.invoice_id), "language": r.language,
         "to": r.to_address, "subject": r.subject, "body": r.body,
         "created_at": r.created_at.isoformat()}
        for r in rows
    ]


@router.post("/draft")
def draft(body: DraftIn, user: SessionUser = Depends(require_session_user)):
    try:
        with tenant_scope(user.tenant_id), tenant_session() as s:
            mid = outbound.draft_reminder(s, body.invoice_id, date.today())
    except LookupError:
        raise HTTPException(status_code=404, detail="facture introuvable")
    except outbound.DraftRefused as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"id": str(mid), "status": "pending"}


@router.post("/{message_id}/approve")
def approve(message_id: UUID, user: SessionUser = Depends(require_session_user)):
    try:
        sender = build_sender()
    except EmailNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))
    actor = f"user:{user.email}"
    try:
        with tenant_scope(user.tenant_id), tenant_session() as s:
            outbound.decide(s, message_id, "approved", actor)
            result = outbound.send_approved(s, message_id, sender)
    except LookupError:
        raise HTTPException(status_code=404, detail="message introuvable")
    except outbound.InvalidTransition as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"id": str(message_id), "result": result}


@router.post("/{message_id}/reject")
def reject(message_id: UUID, user: SessionUser = Depends(require_session_user)):
    try:
        with tenant_scope(user.tenant_id), tenant_session() as s:
            outbound.decide(s, message_id, "rejected", f"user:{user.email}")
    except LookupError:
        raise HTTPException(status_code=404, detail="message introuvable")
    except outbound.InvalidTransition as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"id": str(message_id), "status": "rejected"}
