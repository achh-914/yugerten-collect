"""Lectures de l'interface. Toujours appelées dans tenant_scope(): la RLS filtre."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import bindparam, text

from app.core.db import tenant_session

# Une pause = dernier évènement 'placed' non suivi d'un 'released' du même type/canal.
INVOICES_SQL = text("""
    SELECT i.id, i.invoice_number, i.customer_id, c.legal_name AS customer_name,
           i.currency, i.gross_amount, i.open_balance, i.issue_date, i.due_date,
           (
             EXISTS (
               SELECT 1 FROM invoice_holds h
                WHERE h.invoice_id = i.id AND h.event = 'placed'
                  AND NOT EXISTS (
                    SELECT 1 FROM invoice_holds r
                     WHERE r.invoice_id = h.invoice_id AND r.kind = h.kind
                       AND r.event = 'released' AND r.created_at > h.created_at))
             OR EXISTS (
               SELECT 1 FROM customer_holds h
                WHERE h.customer_id = i.customer_id AND h.event = 'placed'
                  AND h.channel IN ('all', 'email')
                  AND NOT EXISTS (
                    SELECT 1 FROM customer_holds r
                     WHERE r.customer_id = h.customer_id AND r.channel = h.channel
                       AND r.event = 'released' AND r.created_at > h.created_at))
           ) AS on_hold,
           p.status AS promise_status, p.promised_date AS promise_date
      FROM invoices i
      JOIN customers c ON c.tenant_id = i.tenant_id AND c.id = i.customer_id
      LEFT JOIN LATERAL (
            SELECT status, promised_date FROM promises
             WHERE invoice_id = i.id AND status IN ('declared', 'confirmed')
             ORDER BY created_at DESC LIMIT 1) p ON true
     ORDER BY i.due_date, i.invoice_number
""")


def load_invoices() -> list:
    with tenant_session() as s:
        return list(s.execute(INVOICES_SQL).all())


EXISTING_SQL = text(
    "SELECT invoice_number, open_balance, currency FROM invoices "
    "WHERE invoice_number IN :nums"
).bindparams(bindparam("nums", expanding=True))


def existing_balances(numbers: list[str]) -> dict[str, tuple[Decimal, str]]:
    if not numbers:
        return {}
    with tenant_session() as s:
        rows = s.execute(EXISTING_SQL, {"nums": list(numbers)}).all()
    return {r.invoice_number: (r.open_balance, r.currency) for r in rows}


def today_local() -> date:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Casablanca")).date()
    except Exception:  # tzdata absent
        return date.today()
