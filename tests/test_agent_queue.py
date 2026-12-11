
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.agent.policy import Mandate, evaluate
from app.agent.queue import (
    InvalidActionTransition,
    pending_actions,
    record_decision,
    transition,
)
from app.agent.schemas import Extraction, Intent
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope

TODAY = date(2026, 12, 5)


def _vague_promise():
    # date absente => policy exige approbation
    return Extraction(Intent.PROMISE, "darija", 0.9, Decimal("5000"), None, "ghadi nkhelless")


def test_vague_promise_goes_pending_and_is_audited(tenant_a):
    ex = _vague_promise()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        q = record_decision(s, tenant_a["invoice_id"], ex, res)
        assert q.status == "pending"
        rows = s.execute(text("SELECT source_text, reasons FROM agent_actions")).all()
    assert len(rows) == 1
    assert "date" in rows[0].reasons


def test_human_approval_appends_a_row(tenant_a):
    ex = _vague_promise()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        q = record_decision(s, tenant_a["invoice_id"], ex, res)
        transition(s, q.action_group, "approved", actor="user:daf")
        n = s.execute(text("SELECT count(*) FROM agent_actions")).scalar_one()
    assert n == 2  # historique conservé, rien n'est écrasé


def test_agent_cannot_self_approve(tenant_a):
    ex = _vague_promise()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        q = record_decision(s, tenant_a["invoice_id"], ex, res)
        with pytest.raises(InvalidActionTransition):
            transition(s, q.action_group, "approved", actor="agent")


def test_cannot_skip_approval(tenant_a):
    ex = _vague_promise()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        q = record_decision(s, tenant_a["invoice_id"], ex, res)
        with pytest.raises(InvalidActionTransition):
            transition(s, q.action_group, "executed", actor="user:daf")


def test_stop_contact_is_blocked_final(tenant_a):
    ex = Extraction(Intent.STOP_CONTACT, "fr", 0.99, source_text="arrêtez")
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        q = record_decision(s, tenant_a["invoice_id"], ex, res)
        assert q.status == "blocked"
        with pytest.raises(InvalidActionTransition):
            transition(s, q.action_group, "executed", actor="user:daf")


def test_app_user_cannot_update_or_delete_audit(tenant_a):
    ex = _vague_promise()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        record_decision(s, tenant_a["invoice_id"], ex, res)
    with pytest.raises(DBAPIError):
        with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
            s.execute(text("UPDATE agent_actions SET status = 'approved'"))
    with pytest.raises(DBAPIError):
        with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
            s.execute(text("DELETE FROM agent_actions"))


def test_audit_isolated_between_tenants(tenant_a, tenant_b):
    ex = _vague_promise()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        record_decision(s, tenant_a["invoice_id"], ex, res)
    with tenant_scope(tenant_b["tenant_id"]), tenant_session() as s:
        assert pending_actions(s) == []


def test_pending_actions_excludes_approved(tenant_a):
    ex = _vague_promise()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        done = record_decision(s, tenant_a["invoice_id"], ex, res)
        waiting = record_decision(s, tenant_a["invoice_id"], ex, res)
        transition(s, done.action_group, "approved", actor="user:daf")
        assert [r.action_group for r in pending_actions(s)] == [waiting.action_group]
