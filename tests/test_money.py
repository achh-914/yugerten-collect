from decimal import Decimal

from sqlalchemy import text

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope


def test_amounts_are_decimal_not_float(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        amount = s.execute(text("SELECT gross_amount FROM invoices")).scalar_one()
    assert isinstance(amount, Decimal)
    assert amount == Decimal("6500.00")
