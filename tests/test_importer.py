from decimal import Decimal

from sqlalchemy import text

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.invoices.csv_parser import parse_csv
from app.invoices.importer import import_parsed

HEADER = "invoice_number,customer_name,issue_date,due_date,currency,gross_amount,open_balance\n"


def test_import_creates_invoices_and_customers(tenant_a):
    content = (
        HEADER
        + "N-1,Alpha SARL,2026-10-01,2026-11-01,MAD,100,100\n"
        + "N-2,  alpha   sarl ,2026-10-01,2026-11-05,MAD,200,150\n"
        + "N-3,Beta,2026-10-01,2026-11-10,MAD,300,300\n"
        + "N-4,Gamma,2026-10-01,2026-09-01,MAD,300,300\n"
    )
    with tenant_scope(tenant_a["tenant_id"]):
        summary = import_parsed(parse_csv(content))
    assert summary.created == 3
    assert summary.rejected == 1
    # "Alpha SARL" et "  alpha   sarl " = même client; + client existant de la fixture
    assert summary.customers_created == 2


def test_reimport_updates_instead_of_duplicating(tenant_a):
    first = HEADER + "N-1,Alpha,2026-10-01,2026-11-01,MAD,100,100\n"
    second = HEADER + "N-1,Alpha,2026-10-01,2026-11-01,MAD,100,40\n"
    with tenant_scope(tenant_a["tenant_id"]):
        import_parsed(parse_csv(first))
        summary = import_parsed(parse_csv(second))
        with tenant_session() as s:
            bal = s.execute(
                text("SELECT open_balance FROM invoices WHERE invoice_number='N-1'")
            ).scalar_one()
    assert summary.updated == 1 and summary.created == 0
    assert bal == Decimal("40.00")


def test_same_invoice_number_in_two_tenants_is_isolated(tenant_a, tenant_b):
    content = HEADER + "SAME-1,Alpha,2026-10-01,2026-11-01,MAD,100,100\n"
    with tenant_scope(tenant_a["tenant_id"]):
        sa = import_parsed(parse_csv(content))
    with tenant_scope(tenant_b["tenant_id"]):
        sb = import_parsed(parse_csv(content))
    assert sa.created == 1 and sb.created == 1  # pas de collision entre tenants
