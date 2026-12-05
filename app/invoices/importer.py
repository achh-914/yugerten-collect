import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import tenant_session
from app.core.tenant_context import get_current_tenant
from app.invoices.csv_parser import ParseResult, normalize_name


@dataclass
class ImportSummary:
    created: int = 0
    updated: int = 0
    customers_created: int = 0
    rejected: int = 0


def _load_customers(s: Session) -> dict[str, uuid.UUID]:
    rows = s.execute(text("SELECT id, legal_name FROM customers")).all()
    return {normalize_name(r.legal_name): r.id for r in rows}


def import_parsed(result: ParseResult) -> ImportSummary:
    tenant_id = get_current_tenant()
    if tenant_id is None:
        raise RuntimeError("No tenant in context")

    summary = ImportSummary(rejected=len(result.errors))

    with tenant_session() as s:
        customers = _load_customers(s)

        for row in result.rows:
            key = normalize_name(row.customer_name)
            customer_id = customers.get(key)
            if customer_id is None:
                customer_id = uuid.uuid4()
                s.execute(
                    text(
                        """INSERT INTO customers
                           (id, tenant_id, legal_name, preferred_language)
                           VALUES (:id, :t, :n, 'fr')"""
                    ),
                    {"id": customer_id, "t": tenant_id, "n": row.customer_name},
                )
                customers[key] = customer_id
                summary.customers_created += 1

            res = s.execute(
                text(
                    """INSERT INTO invoices
                       (id, tenant_id, invoice_number, customer_id, currency,
                        gross_amount, open_balance, issue_date, due_date, status)
                       VALUES (:id, :t, :num, :c, :cur, :g, :b, :i, :d, 'validated')
                       ON CONFLICT (tenant_id, invoice_number) DO UPDATE SET
                         customer_id = EXCLUDED.customer_id,
                         currency = EXCLUDED.currency,
                         gross_amount = EXCLUDED.gross_amount,
                         open_balance = EXCLUDED.open_balance,
                         issue_date = EXCLUDED.issue_date,
                         due_date = EXCLUDED.due_date
                       RETURNING (xmax = 0) AS inserted"""
                ),
                {
                    "id": uuid.uuid4(),
                    "t": tenant_id,
                    "num": row.invoice_number,
                    "c": customer_id,
                    "cur": row.currency,
                    "g": row.gross_amount,
                    "b": row.open_balance,
                    "i": row.issue_date,
                    "d": row.due_date,
                },
            )
            if res.scalar_one():
                summary.created += 1
            else:
                summary.updated += 1

    return summary
