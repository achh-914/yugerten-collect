
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent.llm import LLM
from app.agent.policy import Mandate, evaluate
from app.agent.queue import record_decision
from app.agent.schemas import Decision, Intent, PolicyResult
from app.core.tenant_context import get_current_tenant


@dataclass(frozen=True)
class Outcome:
    status: str                 # processed | halted
    decision: str | None = None
    action_group: uuid.UUID | None = None
    promise_id: uuid.UUID | None = None
    hold_kind: str | None = None
    reason: str = ""


def outbound_enabled(s: Session) -> bool:
    row = s.execute(text("SELECT outbound_enabled FROM tenant_controls")).first()
    return bool(row and row.outbound_enabled)


def active_holds(s: Session, invoice_id: uuid.UUID) -> list[str]:
    """Kinds dont le dernier événement est 'placed' (non relâché)."""
    rows = s.execute(
        text("""SELECT DISTINCT ON (kind) kind, event
                FROM invoice_holds WHERE invoice_id = :i
                ORDER BY kind, created_at DESC, id DESC"""),
        {"i": invoice_id},
    ).all()
    return [r.kind for r in rows if r.event == "placed"]


def _place_hold(s: Session, tenant_id, invoice_id, kind: str, reason: str) -> None:
    s.execute(
        text("""INSERT INTO invoice_holds
                (id, tenant_id, invoice_id, kind, event, reason, actor)
                VALUES (:i, :t, :inv, :k, 'placed', :r, 'agent')"""),
        {"i": uuid.uuid4(), "t": tenant_id, "inv": invoice_id, "k": kind, "r": reason},
    )


def handle_message(
    s: Session,
    llm: LLM,
    invoice_id: uuid.UUID,
    message: str,
    today: date,
    mandate: Mandate | None = None,
) -> Outcome:
    """Traite un message entrant. N'ENVOIE RIEN: retourne ce qui doit être fait."""
    tenant_id = get_current_tenant()
    if tenant_id is None:
        raise RuntimeError("No tenant in context")
    mandate = mandate or Mandate()

    inv = s.execute(
        text("SELECT open_balance FROM invoices WHERE id = :i"), {"i": invoice_id}
    ).first()
    if inv is None:
        raise LookupError("facture introuvable")

    # 1. Le LLM comprend (toujours: aucun message ne doit être perdu)
    ex = llm.extract(message, today)
    stop_rule = ex.intent in (Intent.DISPUTE, Intent.STOP_CONTACT)

    # 2. Kill switch ou pause: pas d'automatisation, mais on trace pour un humain.
    # Les règles d'arrêt (litige, stop) s'appliquent quand même.
    halt_reason = ""
    if not outbound_enabled(s):
        halt_reason = "kill switch: traitement désactivé pour ce tenant"
    else:
        holds = active_holds(s, invoice_id)
        if holds:
            halt_reason = f"facture en pause: {', '.join(holds)}"
    if halt_reason and not stop_rule:
        queued = record_decision(
            s, invoice_id, ex, PolicyResult(Decision.ESCALATE, (halt_reason,))
        )
        return Outcome("halted", action_group=queued.action_group, reason=halt_reason)

    # 3. La policy décide
    result = evaluate(ex, inv.open_balance, today, mandate)
    queued = record_decision(s, invoice_id, ex, result)

    # 4. Effets déterministes
    hold_kind = None
    if ex.intent == Intent.DISPUTE:
        hold_kind = "dispute"
    elif ex.intent == Intent.STOP_CONTACT:
        hold_kind = "stop_contact"
    if hold_kind:
        _place_hold(s, tenant_id, invoice_id, hold_kind, "; ".join(result.reasons))

    promise_id = None
    if (
        result.decision == Decision.AUTO
        and ex.intent == Intent.PROMISE
        and ex.amount is not None
        and ex.promised_date is not None
    ):
        promise_id = uuid.uuid4()
        s.execute(
            text("""INSERT INTO promises
                    (id, tenant_id, invoice_id, amount, currency, promised_date,
                     status, source_text, confidence)
                    SELECT :id, :t, i.id, :a, i.currency, :d, 'declared', :src, :c
                    FROM invoices i WHERE i.id = :inv"""),
            {
                "id": promise_id, "t": tenant_id, "inv": invoice_id, "a": ex.amount,
                "d": ex.promised_date, "src": ex.source_text,
                "c": Decimal(str(ex.confidence)).quantize(Decimal("0.01")),
            },
        )

    return Outcome(
        "processed",
        decision=result.decision.value,
        action_group=queued.action_group,
        promise_id=promise_id,
        hold_kind=hold_kind,
        reason="; ".join(result.reasons),
    )
