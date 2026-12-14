from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.agent.policy import Mandate, evaluate
from app.agent.queue import pending_actions, record_decision, transition
from app.agent.schemas import Extraction, Intent
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope

TODAY = date(2026, 12, 5)


def _vague():
    return Extraction(Intent.PROMISE, "darija", 0.9, Decimal("5000"), None, "ghadi nkhelless")


def test_pending_actions_only_returns_pending(tenant_a):
    ex = _vague()
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        keep = record_decision(s, tenant_a["invoice_id"], ex, res)
        done = record_decision(s, tenant_a["invoice_id"], ex, res)
        transition(s, done.action_group, "approved", actor="user:daf")
        stop = record_decision(
            s, tenant_a["invoice_id"],
            Extraction(Intent.STOP_CONTACT, "fr", 0.99, source_text="stop"),
            evaluate(Extraction(Intent.STOP_CONTACT, "fr", 0.99), Decimal("1"), TODAY, Mandate()),
        )
        groups = {r.action_group for r in pending_actions(s)}
    assert groups == {keep.action_group}
    assert stop.action_group not in groups


def test_mandate_version_is_recorded_and_preserved(tenant_a):
    ex = _vague()
    m = Mandate(version="2026-12-a")
    res = evaluate(ex, Decimal("6500"), TODAY, m)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        q = record_decision(s, tenant_a["invoice_id"], ex, res, mandate_version=m.version)
        transition(s, q.action_group, "approved", actor="user:daf")
        versions = s.execute(text("SELECT DISTINCT mandate_version FROM agent_actions")).all()
    assert [v[0] for v in versions] == ["2026-12-a"]  # l'approbation garde la version d'origine
