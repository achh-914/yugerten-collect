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

CHANNELS = ("all", "email", "sms", "voice", "portal")

# Ces intentions sont TOUJOURS enregistrées: ce sont des droits du débiteur,
# pas des actions de l'agent. Le kill switch coupe l'envoi, pas l'écoute.
SAFETY_INTENTS = frozenset({Intent.DISPUTE, Intent.STOP_CONTACT})


@dataclass(frozen=True)
class Outcome:
    status: str                 # processed | halted
    decision: str | None = None
    action_group: uuid.UUID | None = None
    promise_id: uuid.UUID | None = None
    hold_kind: str | None = None
    reason: str = ""


@dataclass(frozen=True)
class ContactDecision:
    allowed: bool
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


def active_customer_blocks(s: Session, customer_id: uuid.UUID) -> set[str]:
    """Canaux sur lesquels le client a demandé l'arrêt du contact."""
    rows = s.execute(
        text("""SELECT DISTINCT ON (channel) channel, event
                FROM customer_holds WHERE customer_id = :c
                ORDER BY channel, created_at DESC, id DESC"""),
        {"c": customer_id},
    ).all()
    return {r.channel for r in rows if r.event == "placed"}


def _invoice(s: Session, invoice_id: uuid.UUID):
    row = s.execute(
        text("SELECT open_balance, customer_id FROM invoices WHERE id = :i"),
        {"i": invoice_id},
    ).first()
    if row is None:
        raise LookupError("facture introuvable")
    return row


def contact_blockers(s: Session, invoice_id: uuid.UUID, channel: str = "all") -> list[str]:
    """Raisons pour lesquelles on ne doit PAS contacter ce débiteur (holds + opposition).

    Ne regarde PAS le kill switch: préparer un brouillon n'est pas envoyer.
    """
    if channel not in CHANNELS:
        raise ValueError(f"canal inconnu: {channel}")
    inv = _invoice(s, invoice_id)
    reasons = []
    holds = active_holds(s, invoice_id)
    if holds:
        reasons.append(f"facture en pause: {', '.join(holds)}")
    blocked = active_customer_blocks(s, inv.customer_id)
    if "all" in blocked or channel in blocked or (channel == "all" and blocked):
        reasons.append(f"contact interdit par le client ({', '.join(sorted(blocked))})")
    return reasons


def can_contact(s: Session, invoice_id: uuid.UUID, channel: str = "all") -> ContactDecision:
    """LA porte unique avant tout ENVOI ou traitement automatique.

    Tout futur adaptateur de canal (email, SMS, voix) DOIT passer ici.
    """
    if channel not in CHANNELS:
        raise ValueError(f"canal inconnu: {channel}")
    if not outbound_enabled(s):
        return ContactDecision(False, "kill switch: traitement désactivé pour ce tenant")
    reasons = contact_blockers(s, invoice_id, channel)
    if reasons:
        return ContactDecision(False, "; ".join(reasons))
    return ContactDecision(True)


def _place_invoice_hold(s: Session, tenant_id, invoice_id, kind: str, reason: str) -> None:
    s.execute(
        text("""INSERT INTO invoice_holds
                (id, tenant_id, invoice_id, kind, event, reason, actor)
                VALUES (:i, :t, :inv, :k, 'placed', :r, 'agent')"""),
        {"i": uuid.uuid4(), "t": tenant_id, "inv": invoice_id, "k": kind, "r": reason},
    )


def _place_customer_hold(s: Session, tenant_id, customer_id, channel: str, reason: str) -> None:
    s.execute(
        text("""INSERT INTO customer_holds
                (id, tenant_id, customer_id, channel, kind, event, reason, actor)
                VALUES (:i, :t, :c, :ch, 'stop_contact', 'placed', :r, 'agent')"""),
        {"i": uuid.uuid4(), "t": tenant_id, "c": customer_id, "ch": channel, "r": reason},
    )


def handle_message(
    s: Session,
    llm: LLM,
    invoice_id: uuid.UUID,
    message: str,
    today: date,
    mandate: Mandate | None = None,
    channel: str = "all",
) -> Outcome:
    """Traite un message entrant. N'ENVOIE RIEN: retourne ce qui doit être fait.

    `channel` = canal concerné par une éventuelle demande d'arrêt du contact
    ("all" par défaut: le plus protecteur pour le débiteur).
    """
    tenant_id = get_current_tenant()
    if tenant_id is None:
        raise RuntimeError("No tenant in context")
    if channel not in CHANNELS:
        raise ValueError(f"canal inconnu: {channel}")
    mandate = mandate or Mandate()

    inv = _invoice(s, invoice_id)  # LookupError si absente ou d'un autre tenant (RLS)

    # 1. Comprendre d'abord (le LLM ne décide rien, n'envoie rien)
    ex = llm.extract(message, today)

    # 2. Les droits du débiteur passent TOUJOURS; le reste est soumis à la porte unique
    if ex.intent not in SAFETY_INTENTS:
        gate = can_contact(s, invoice_id, channel)
        if not gate.allowed:
            # Aucune automatisation, mais le message n'est jamais perdu: un humain le verra
            queued = record_decision(
                s, invoice_id, ex, PolicyResult(Decision.ESCALATE, (gate.reason,)),
                mandate_version=mandate.version,
            )
            return Outcome("halted", action_group=queued.action_group, reason=gate.reason)

    # 3. La policy décide, l'audit enregistre
    result = evaluate(ex, inv.open_balance, today, mandate)
    queued = record_decision(s, invoice_id, ex, result, mandate_version=mandate.version)

    # 4. Effets déterministes (sans doublon de hold)
    hold_kind = None
    reason = "; ".join(result.reasons)
    if ex.intent == Intent.DISPUTE:
        hold_kind = "dispute"
        if "dispute" not in active_holds(s, invoice_id):
            _place_invoice_hold(s, tenant_id, invoice_id, "dispute", reason)
    elif ex.intent == Intent.STOP_CONTACT:
        hold_kind = "stop_contact"
        blocked = active_customer_blocks(s, inv.customer_id)
        if "all" not in blocked and channel not in blocked:
            _place_customer_hold(s, tenant_id, inv.customer_id, channel, reason)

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
        reason=reason,
    )
