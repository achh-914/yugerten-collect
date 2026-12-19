"""C1 — brouillons de rappel: créer, modifier, approuver. AUCUN ENVOI.

Règles:
- Pas de statut 'sent' (ni ici, ni en base): l'envoi sera C2, avec sa propre migration
  et son passage obligatoire par can_contact().
- L'approbation est liée à UNE version. Toute modification l'annule.
- Modifier/approuver exige `expected_version` (verrou optimiste): on n'approuve
  jamais un texte qu'on n'a pas vu.
- Le kill switch n'empêche pas de préparer. Les oppositions du débiteur (litige,
  arrêt du contact) empêchent de créer ET d'approuver.
- Journal append-only: chaque version de texte et chaque décision y sont écrites.
"""
import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent.orchestrator import contact_blockers
from app.reminders.lint import lint
from app.reminders.templates import UnsupportedLanguage, render_default

CHANNELS = ("email", "sms", "portal")
LANGUAGES = ("fr", "en", "ar", "darija")


class Conflict(Exception):
    """expected_version périmée: quelqu'un a modifié le brouillon entre-temps."""


class Blocked(Exception):
    """Un blocage métier (litige, opposition du client, facture soldée)."""


class Unsupported(Exception):
    """Pas de modèle par défaut pour cette langue."""


class LintFailed(Exception):
    def __init__(self, issues: list[str]):
        super().__init__(", ".join(issues))
        self.issues = issues


_SELECT = """
    SELECT d.id, d.invoice_id, d.channel, d.language, d.status,
           d.current_version AS version, d.approved_version, d.approved_by, d.approved_at,
           d.created_by, d.created_at, d.updated_at,
           e.subject, e.body, i.invoice_number
    FROM reminder_drafts d
    JOIN reminder_draft_events e
      ON e.draft_id = d.id AND e.version = d.current_version
     AND e.event IN ('created', 'edited')
    JOIN invoices i ON i.id = d.invoice_id
"""


def _get(s: Session, draft_id: uuid.UUID, lock: bool = False) -> dict:
    row = s.execute(
        text(_SELECT + " WHERE d.id = :i" + (" FOR UPDATE OF d" if lock else "")),
        {"i": draft_id},
    ).mappings().first()
    if row is None:
        raise LookupError("brouillon introuvable")
    return dict(row)


def _event(s: Session, tenant_id, draft_id, event: str, version: int,
           actor: str, subject=None, body=None) -> None:
    s.execute(
        text("""INSERT INTO reminder_draft_events
                (id, tenant_id, draft_id, event, version, subject, body, actor)
                VALUES (:i, :t, :d, :e, :v, :s, :b, :a)"""),
        {"i": uuid.uuid4(), "t": tenant_id, "d": draft_id, "e": event,
         "v": version, "s": subject, "b": body, "a": actor},
    )


def _tenant_id(s: Session):
    return s.execute(text("SELECT id FROM tenants")).scalar_one()  # RLS: uniquement le mien


def create_draft(s: Session, tenant_id, invoice_id, channel: str, language: str,
                 subject: str | None, body: str | None, actor: str, today: date) -> dict:
    if channel not in CHANNELS:
        raise ValueError(f"canal non autorisé: {channel}")
    if language not in LANGUAGES:
        raise ValueError(f"langue inconnue: {language}")

    inv = s.execute(
        text("""SELECT i.invoice_number, i.open_balance, i.currency, i.due_date, t.name AS company
                FROM invoices i JOIN tenants t ON t.id = i.tenant_id WHERE i.id = :i"""),
        {"i": invoice_id},
    ).first()
    if inv is None:
        raise LookupError("facture introuvable")
    if inv.open_balance <= 0:
        raise Blocked("facture soldée: rien à rappeler")
    reasons = contact_blockers(s, invoice_id, channel)
    if reasons:
        raise Blocked("; ".join(reasons))

    if body is None:
        try:
            subject, body = render_default(language, channel, inv.company, inv.invoice_number,
                                           inv.open_balance, inv.currency, inv.due_date, today)
        except UnsupportedLanguage:
            raise Unsupported(f"pas de modèle par défaut en {language}: écrivez le texte vous-même")

    draft_id = uuid.uuid4()
    s.execute(
        text("""INSERT INTO reminder_drafts
                (id, tenant_id, invoice_id, channel, language, status, current_version, created_by)
                VALUES (:i, :t, :inv, :c, :l, 'draft', 1, :a)"""),
        {"i": draft_id, "t": tenant_id, "inv": invoice_id, "c": channel, "l": language, "a": actor},
    )
    _event(s, tenant_id, draft_id, "created", 1, actor, subject, body)
    return _get(s, draft_id)


def edit_draft(s: Session, draft_id: uuid.UUID, expected_version: int,
               subject: str | None = None, body: str | None = None, actor: str = "") -> dict:
    """subject/body à None = inchangé ('' = vider le champ)."""
    if subject is None and body is None:
        raise ValueError("rien à modifier")
    cur = _get(s, draft_id, lock=True)
    if expected_version != cur["version"]:
        raise Conflict(f"version courante: {cur['version']}")
    new_subject = cur["subject"] if subject is None else subject
    new_body = cur["body"] if body is None else body
    if new_subject == cur["subject"] and new_body == cur["body"]:
        raise ValueError("aucun changement")

    tenant_id = _tenant_id(s)
    version = cur["version"] + 1
    _event(s, tenant_id, draft_id, "edited", version, actor, new_subject, new_body)
    s.execute(
        text("""UPDATE reminder_drafts
                SET current_version = :v, status = 'draft', approved_version = NULL,
                    approved_by = NULL, approved_at = NULL, updated_at = now()
                WHERE id = :i"""),
        {"v": version, "i": draft_id},
    )
    if cur["status"] == "approved":
        _event(s, tenant_id, draft_id, "approval_revoked", version, actor)
    return _get(s, draft_id)


def approve_draft(s: Session, draft_id: uuid.UUID, expected_version: int, actor: str) -> dict:
    cur = _get(s, draft_id, lock=True)
    if expected_version != cur["version"]:
        raise Conflict(f"version courante: {cur['version']}")
    if cur["status"] == "approved":
        return cur  # idempotent: pas de 2e événement

    reasons = contact_blockers(s, cur["invoice_id"], cur["channel"])
    if reasons:
        raise Blocked("; ".join(reasons))
    issues = lint(cur["subject"], cur["body"], cur["channel"], cur["invoice_number"])
    if issues:
        raise LintFailed(issues)

    s.execute(
        text("""UPDATE reminder_drafts
                SET status = 'approved', approved_version = current_version,
                    approved_by = :a, approved_at = now(), updated_at = now()
                WHERE id = :i"""),
        {"a": actor, "i": draft_id},
    )
    _event(s, _tenant_id(s), draft_id, "approved", cur["version"], actor)
    return _get(s, draft_id)


def get_draft(s: Session, draft_id: uuid.UUID) -> dict:
    return _get(s, draft_id)


def list_drafts(s: Session, status: str | None = None, invoice_id: uuid.UUID | None = None) -> list[dict]:
    where, params = [], {}
    if status:
        where.append("d.status = :st"); params["st"] = status
    if invoice_id:
        where.append("d.invoice_id = :inv"); params["inv"] = invoice_id
    sql = _SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY d.updated_at DESC, d.id"
    return [dict(r) for r in s.execute(text(sql), params).mappings().all()]


def draft_events(s: Session, draft_id: uuid.UUID) -> list[dict]:
    _get(s, draft_id)  # LookupError si absent / autre tenant
    rows = s.execute(
        text("""SELECT event, version, actor, subject, body, created_at
                FROM reminder_draft_events WHERE draft_id = :i ORDER BY created_at, id"""),
        {"i": draft_id},
    ).mappings().all()
    return [dict(r) for r in rows]
