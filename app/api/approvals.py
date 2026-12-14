"""File d'approbation: un humain connecté (cookie de session) approuve ou rejette.

Le token API n'est PAS accepté ici: une décision d'approbation doit venir
d'une personne, jamais d'un script ou de l'agent."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.agent.queue import InvalidActionTransition, pending_actions, transition
from app.api.auth_routes import require_session_user
from app.auth.users import SessionUser
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("")
def list_pending(user: SessionUser = Depends(require_session_user)):
    with tenant_scope(user.tenant_id), tenant_session() as s:
        rows = pending_actions(s)
    return [
        {
            "action_group": str(r.action_group),
            "invoice_id": str(r.invoice_id),
            "intent": r.intent,
            "amount": str(r.amount) if r.amount is not None else None,
            "promised_date": r.promised_date.isoformat() if r.promised_date else None,
            "reasons": r.reasons,
            "source_text": r.source_text,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


def _decide(action_group: UUID, new_status: str, user: SessionUser) -> dict:
    actor = f"user:{user.email}"[:100]
    try:
        with tenant_scope(user.tenant_id), tenant_session() as s:
            result = transition(s, action_group, new_status, actor=actor)
    except LookupError:
        raise HTTPException(status_code=404, detail="action introuvable")
    except InvalidActionTransition as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"action_group": str(result.action_group), "status": result.status}


@router.post("/{action_group}/approve")
def approve(action_group: UUID, user: SessionUser = Depends(require_session_user)):
    return _decide(action_group, "approved", user)


@router.post("/{action_group}/reject")
def reject(action_group: UUID, user: SessionUser = Depends(require_session_user)):
    return _decide(action_group, "rejected", user)
