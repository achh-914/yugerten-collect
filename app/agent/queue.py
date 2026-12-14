import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent.schemas import Decision, Extraction, PolicyResult
from app.core.tenant_context import get_current_tenant

# Statut initial selon la décision de la policy
_INITIAL_STATUS = {
    Decision.AUTO: "proposed",
    Decision.APPROVAL: "pending",
    Decision.ESCALATE: "pending",
    Decision.BLOCK_CHANNEL: "blocked",
}

# Transitions autorisées (nouvelle ligne ajoutée à chaque changement)
_ALLOWED = {
    "proposed": {"executed"},
    "pending": {"approved", "rejected"},
    "approved": {"executed"},
    "rejected": set(),
    "executed": set(),
    "blocked": set(),
}


class InvalidActionTransition(Exception):
    pass


@dataclass(frozen=True)
class QueuedAction:
    action_group: uuid.UUID
    status: str


def record_decision(
    s: Session,
    invoice_id: uuid.UUID,
    ex: Extraction,
    result: PolicyResult,
    actor: str = "agent",
    mandate_version: str = "v1",
) -> QueuedAction:
    tenant_id = get_current_tenant()
    if tenant_id is None:
        raise RuntimeError("No tenant in context")
    group = uuid.uuid4()
    status = _INITIAL_STATUS[result.decision]
    _insert(s, tenant_id, invoice_id, group, status, ex, result, actor, mandate_version)
    return QueuedAction(group, status)


def transition(
    s: Session,
    action_group: uuid.UUID,
    new_status: str,
    actor: str,
) -> QueuedAction:
    """Ajoute une ligne (jamais d'UPDATE). Seul un humain approuve/rejette."""
    tenant_id = get_current_tenant()
    if tenant_id is None:
        raise RuntimeError("No tenant in context")
    last = s.execute(
        text("""SELECT invoice_id, status, decision, intent, language, confidence,
                       amount, promised_date, source_text, reasons, mandate_version
                FROM agent_actions WHERE action_group = :g
                ORDER BY created_at DESC, id DESC LIMIT 1"""),
        {"g": action_group},
    ).first()
    if last is None:
        raise LookupError("action introuvable")
    if new_status not in _ALLOWED.get(last.status, set()):
        raise InvalidActionTransition(f"{last.status} -> {new_status} interdit")
    if new_status in ("approved", "rejected") and actor == "agent":
        raise InvalidActionTransition("l'agent ne peut pas s'auto-approuver")

    s.execute(
        text("""INSERT INTO agent_actions
                (id, tenant_id, invoice_id, action_group, status, decision, intent,
                 language, confidence, amount, promised_date, source_text, reasons,
                 mandate_version, actor)
                VALUES (:id, :t, :inv, :g, :st, :dec, :intent, :lang, :conf, :amt,
                        :pd, :src, :rs, :mv, :actor)"""),
        {
            "id": uuid.uuid4(), "t": tenant_id, "inv": last.invoice_id, "g": action_group,
            "st": new_status, "dec": last.decision, "intent": last.intent,
            "lang": last.language, "conf": last.confidence, "amt": last.amount,
            "pd": last.promised_date, "src": last.source_text, "rs": last.reasons,
            "mv": last.mandate_version, "actor": actor,  # la version d'origine est conservée
        },
    )
    return QueuedAction(action_group, new_status)


def _insert(s, tenant_id, invoice_id, group, status, ex: Extraction,
            result: PolicyResult, actor: str, mandate_version: str) -> None:
    s.execute(
        text("""INSERT INTO agent_actions
                (id, tenant_id, invoice_id, action_group, status, decision, intent,
                 language, confidence, amount, promised_date, source_text, reasons,
                 mandate_version, actor)
                VALUES (:id, :t, :inv, :g, :st, :dec, :intent, :lang, :conf, :amt,
                        :pd, :src, :rs, :mv, :actor)"""),
        {
            "id": uuid.uuid4(), "t": tenant_id, "inv": invoice_id, "g": group,
            "st": status, "dec": result.decision.value, "intent": ex.intent.value,
            "lang": ex.language, "conf": Decimal(str(ex.confidence)).quantize(Decimal("0.01")),
            "amt": ex.amount, "pd": ex.promised_date, "src": ex.source_text,
            "rs": " | ".join(result.reasons), "mv": mandate_version, "actor": actor,
        },
    )


def pending_actions(s: Session):
    """File d'approbation: groupes dont le DERNIER état est 'pending'."""
    return s.execute(
        text("""SELECT * FROM (
                    SELECT DISTINCT ON (action_group) action_group, invoice_id, status,
                           intent, amount, promised_date, reasons, source_text, created_at
                    FROM agent_actions
                    ORDER BY action_group, created_at DESC, id DESC
                ) last WHERE status = 'pending' ORDER BY created_at""")
    ).all()
