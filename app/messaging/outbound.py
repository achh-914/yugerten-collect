"""Rappels par email: brouillon (agent) -> approbation (humain) -> envoi.

Garanties:
- La porte unique can_contact() est vérifiée au brouillon ET juste avant l'envoi
  (kill switch coupé / stop client entre-temps => rien ne part).
- L'agent ne peut jamais approuver. Tout est append-only (audit complet).
"""
import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent.orchestrator import can_contact
from app.core.tenant_context import get_current_tenant
from app.messaging.email_sender import EmailSender
from app.messaging.templates import render_reminder

OPEN_STATES = ("pending", "approved")


class DraftRefused(Exception):
    """Brouillon impossible (raison lisible dans le message)."""


class InvalidTransition(Exception):
    pass


def _tenant():
    t = get_current_tenant()
    if t is None:
        raise RuntimeError("No tenant in context")
    return t


def _event(s: Session, tenant_id, message_id, event: str, actor: str, detail: str = "") -> None:
    s.execute(
        text("""INSERT INTO outbound_events (id, tenant_id, message_id, event, actor, detail)
                VALUES (:i, :t, :m, :e, :a, :d)"""),
        {"i": uuid.uuid4(), "t": tenant_id, "m": message_id, "e": event,
         "a": actor[:100], "d": detail[:500]},
    )


def last_status(s: Session, message_id: uuid.UUID) -> str | None:
    row = s.execute(
        text("""SELECT event FROM outbound_events WHERE message_id = :m
                ORDER BY created_at DESC, id DESC LIMIT 1"""),
        {"m": message_id},
    ).first()
    return row.event if row else None


def draft_reminder(
    s: Session, invoice_id: uuid.UUID, today: date, sender_name: str = "Yugerten Collect"
) -> uuid.UUID:
    tenant_id = _tenant()
    row = s.execute(
        text("""SELECT i.invoice_number, i.open_balance, i.currency, i.due_date,
                       c.id AS customer_id, c.legal_name, c.preferred_language, c.email
                FROM invoices i
                JOIN customers c ON c.id = i.customer_id AND c.tenant_id = i.tenant_id
                WHERE i.id = :i"""),
        {"i": invoice_id},
    ).first()
    if row is None:
        raise LookupError("facture introuvable")
    if not row.email:
        raise DraftRefused("le client n'a pas d'adresse email")
    if row.open_balance <= 0:
        raise DraftRefused("facture déjà soldée")
    if row.due_date >= today:
        raise DraftRefused("facture non échue")

    gate = can_contact(s, invoice_id, "email")
    if not gate.allowed:
        raise DraftRefused(gate.reason)

    # Pas de doublon: un seul message ouvert (en attente/approuvé) par facture
    open_msgs = s.execute(
        text("""SELECT m.id FROM outbound_messages m WHERE m.invoice_id = :i"""),
        {"i": invoice_id},
    ).all()
    if any(last_status(s, r.id) in OPEN_STATES for r in open_msgs):
        raise DraftRefused("un message est déjà en attente pour cette facture")

    lang, subject, body = render_reminder(
        row.preferred_language, row.legal_name, row.invoice_number,
        row.open_balance, row.currency, row.due_date, sender_name,
    )
    message_id = uuid.uuid4()
    s.execute(
        text("""INSERT INTO outbound_messages
                (id, tenant_id, invoice_id, customer_id, channel, language,
                 to_address, subject, body)
                VALUES (:id, :t, :inv, :c, 'email', :l, :to, :s, :b)"""),
        {"id": message_id, "t": tenant_id, "inv": invoice_id, "c": row.customer_id,
         "l": lang, "to": row.email, "s": subject, "b": body},
    )
    _event(s, tenant_id, message_id, "pending", "agent")
    return message_id


def pending_messages(s: Session):
    return s.execute(
        text("""SELECT * FROM (
                    SELECT DISTINCT ON (m.id) m.id, m.invoice_id, m.language, m.to_address,
                           m.subject, m.body, e.event, m.created_at
                    FROM outbound_messages m JOIN outbound_events e ON e.message_id = m.id
                    ORDER BY m.id, e.created_at DESC, e.id DESC
                ) x WHERE event = 'pending' ORDER BY created_at""")
    ).all()


def decide(s: Session, message_id: uuid.UUID, new_status: str, actor: str) -> str:
    """Seul un humain approuve/rejette, et seulement depuis 'pending'."""
    if new_status not in ("approved", "rejected"):
        raise InvalidTransition("statut invalide")
    if actor == "agent" or not actor:
        raise InvalidTransition("l'agent ne peut pas s'auto-approuver")
    current = last_status(s, message_id)
    if current is None:
        raise LookupError("message introuvable")
    if current != "pending":
        raise InvalidTransition(f"{current} -> {new_status} interdit")
    _event(s, _tenant(), message_id, new_status, actor)
    return new_status


def send_approved(s: Session, message_id: uuid.UUID, sender: EmailSender) -> str:
    """Envoie un message APPROUVÉ. Retourne 'sent' | 'blocked' | 'failed'."""
    tenant_id = _tenant()
    if last_status(s, message_id) != "approved":
        raise InvalidTransition("le message doit être approuvé avant l'envoi")
    msg = s.execute(
        text("""SELECT invoice_id, to_address, subject, body
                FROM outbound_messages WHERE id = :m"""),
        {"m": message_id},
    ).first()
    # Re-vérification juste avant l'envoi (kill switch, stop client, contestation)
    gate = can_contact(s, msg.invoice_id, "email")
    if not gate.allowed:
        _event(s, tenant_id, message_id, "failed", "system", f"bloqué: {gate.reason}")
        return "blocked"
    try:
        sender.send(msg.to_address, msg.subject, msg.body)
    except Exception as exc:  # noqa: BLE001
        _event(s, tenant_id, message_id, "failed", "system", f"envoi échoué: {type(exc).__name__}")
        return "failed"
    _event(s, tenant_id, message_id, "sent", "system")
    return "sent"
