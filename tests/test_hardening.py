import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope


def test_app_user_cannot_flip_kill_switch(tenant_a):
    for stmt in (
        "INSERT INTO tenant_controls (tenant_id, outbound_enabled) VALUES (:t, true)",
        "UPDATE tenant_controls SET outbound_enabled = true",
    ):
        with pytest.raises(DBAPIError):
            with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
                s.execute(text(stmt), {"t": tenant_a["tenant_id"]})


def test_tenant_only_sees_its_own_tenant_row(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        ids = [r.id for r in s.execute(text("SELECT id FROM tenants")).all()]
    assert ids == [tenant_a["tenant_id"]]
