import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope


def _place_hold(s, tenant, kind="dispute"):
    s.execute(
        text("""INSERT INTO invoice_holds
                (id, tenant_id, invoice_id, kind, event, reason, actor)
                VALUES (:i, :t, :inv, :k, 'placed', 'test', 'agent')"""),
        {"i": uuid.uuid4(), "t": tenant["tenant_id"], "inv": tenant["invoice_id"], "k": kind},
    )


def test_holds_are_append_only(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _place_hold(s, tenant_a)
    for stmt in ("UPDATE invoice_holds SET event = 'released'", "DELETE FROM invoice_holds"):
        with pytest.raises(DBAPIError):
            with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
                s.execute(text(stmt))


def test_holds_isolated_between_tenants(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _place_hold(s, tenant_a)
    with tenant_scope(tenant_b["tenant_id"]), tenant_session() as s:
        assert s.execute(text("SELECT * FROM invoice_holds")).all() == []


def test_cannot_hold_other_tenant_invoice(tenant_a, tenant_b):
    with pytest.raises(DBAPIError):
        with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
            s.execute(
                text("""INSERT INTO invoice_holds
                        (id, tenant_id, invoice_id, kind, event, reason, actor)
                        VALUES (:i, :t, :inv, 'dispute', 'placed', 'x', 'agent')"""),
                {"i": uuid.uuid4(), "t": tenant_a["tenant_id"], "inv": tenant_b["invoice_id"]},
            )


def test_tenant_controls_isolated(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        s.execute(
            text("INSERT INTO tenant_controls (tenant_id, outbound_enabled) VALUES (:t, true)"),
            {"t": tenant_a["tenant_id"]},
        )
    with tenant_scope(tenant_b["tenant_id"]), tenant_session() as s:
        assert s.execute(text("SELECT * FROM tenant_controls")).all() == []
