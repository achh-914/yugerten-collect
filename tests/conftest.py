import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text

from app.core.config import settings


@pytest.fixture(scope="session")
def admin_engine():
    engine = create_engine(settings.database_admin_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_engine():
    # Role app_user: soumis à RLS (jamais l'admin pour tester l'isolation)
    engine = create_engine(settings.database_url)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_db(admin_engine):
    with admin_engine.begin() as conn:
        conn.execute(text("TRUNCATE invoices, customers, tenants CASCADE"))
    yield


def _make_tenant(admin_engine, name: str) -> dict:
    tenant_id = uuid.uuid4()
    customer_id = uuid.uuid4()
    invoice_id = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text("INSERT INTO tenants (id, name, status, plan) VALUES (:i, :n, 'active', 'starter')"),
            {"i": tenant_id, "n": name},
        )
        conn.execute(
            text("""INSERT INTO customers (id, tenant_id, legal_name, preferred_language)
                    VALUES (:c, :t, :n, 'fr')"""),
            {"c": customer_id, "t": tenant_id, "n": f"Client {name}"},
        )
        conn.execute(
            text("""INSERT INTO invoices (id, tenant_id, invoice_number, customer_id, currency,
                    gross_amount, open_balance, issue_date, due_date, status)
                    VALUES (:i, :t, :num, :c, 'MAD', :amt, :amt, :d1, :d2, 'validated')"""),
            {"i": invoice_id, "t": tenant_id, "num": f"F-{name}-001", "c": customer_id,
             "amt": Decimal("6500.00"), "d1": date(2026, 10, 1), "d2": date(2026, 11, 28)},
        )
    return {"tenant_id": tenant_id, "customer_id": customer_id, "invoice_id": invoice_id}


@pytest.fixture
def tenant_a(admin_engine):
    return _make_tenant(admin_engine, "A")


@pytest.fixture
def tenant_b(admin_engine):
    return _make_tenant(admin_engine, "B")


@pytest.fixture
def enable_outbound(admin_engine):
    """Le kill switch ne se change JAMAIS depuis app_user: seul l'admin l'active."""
    def _enable(tenant: dict, enabled: bool = True) -> None:
        with admin_engine.begin() as conn:
            conn.execute(
                text("""INSERT INTO tenant_controls (tenant_id, outbound_enabled)
                        VALUES (:t, :e)
                        ON CONFLICT (tenant_id) DO UPDATE SET outbound_enabled = :e"""),
                {"t": tenant["tenant_id"], "e": enabled},
            )
    return _enable


@pytest.fixture
def second_invoice(admin_engine, tenant_a):
    """2e facture du MEME client que tenant_a."""
    inv_id = uuid.uuid4()
    with admin_engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO invoices (id, tenant_id, invoice_number, customer_id, currency,
                    gross_amount, open_balance, issue_date, due_date, status)
                    VALUES (:i, :t, 'F-A-002', :c, 'MAD', 3000, 3000, :d1, :d2, 'validated')"""),
            {"i": inv_id, "t": tenant_a["tenant_id"], "c": tenant_a["customer_id"],
             "d1": date(2026, 10, 5), "d2": date(2026, 11, 30)},
        )
    return inv_id
