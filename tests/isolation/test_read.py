from sqlalchemy import text

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope


def test_a_sees_only_own_invoices(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        rows = s.execute(text("SELECT tenant_id FROM invoices")).all()
    assert len(rows) == 1
    assert rows[0][0] == tenant_a["tenant_id"]


def test_a_cannot_read_b_invoice_by_id(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        rows = s.execute(
            text("SELECT id FROM invoices WHERE id = :i"),
            {"i": tenant_b["invoice_id"]},
        ).all()
    assert rows == []


def test_a_cannot_read_b_customers(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        rows = s.execute(text("SELECT tenant_id FROM customers")).all()
    assert {r[0] for r in rows} == {tenant_a["tenant_id"]}
