import uuid
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope


def test_a_cannot_insert_with_b_tenant_id(tenant_a, tenant_b):
    with pytest.raises(DBAPIError):
        with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
            s.execute(
                text("""INSERT INTO customers (id, tenant_id, legal_name, preferred_language)
                        VALUES (:i, :t, 'Intrus', 'fr')"""),
                {"i": uuid.uuid4(), "t": tenant_b["tenant_id"]},
            )


def test_a_cannot_update_b_invoice(tenant_a, tenant_b, admin_engine):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        result = s.execute(
            text("UPDATE invoices SET open_balance = 0 WHERE id = :i"),
            {"i": tenant_b["invoice_id"]},
        )
        assert result.rowcount == 0
    with admin_engine.connect() as conn:
        bal = conn.execute(
            text("SELECT open_balance FROM invoices WHERE id = :i"),
            {"i": tenant_b["invoice_id"]},
        ).scalar_one()
    assert bal > 0


def test_a_cannot_delete_b_invoice(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        result = s.execute(
            text("DELETE FROM invoices WHERE id = :i"),
            {"i": tenant_b["invoice_id"]},
        )
        assert result.rowcount == 0


def test_invoice_cannot_use_other_tenant_customer(tenant_a, tenant_b):
    # FK composite: facture de A avec client de B => refusé
    with pytest.raises(DBAPIError):
        with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
            s.execute(
                text("""INSERT INTO invoices (id, tenant_id, invoice_number, customer_id,
                        currency, gross_amount, open_balance, issue_date, due_date, status)
                        VALUES (:i, :t, 'F-X', :c, 'MAD', 100, 100, :d, :d, 'validated')"""),
                {"i": uuid.uuid4(), "t": tenant_a["tenant_id"],
                 "c": tenant_b["customer_id"], "d": date(2026, 12, 1)},
            )
