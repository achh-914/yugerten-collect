
from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.agent.llm import FakeLLM
from app.agent.orchestrator import active_holds, handle_message
from app.agent.schemas import Extraction, Intent
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope

TODAY = date(2026, 12, 5)


def _enable(s, tenant):
    s.execute(
        text("INSERT INTO tenant_controls (tenant_id, outbound_enabled) VALUES (:t, true)"),
        {"t": tenant["tenant_id"]},
    )


def test_kill_switch_off_still_records_stop_request(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "stop", TODAY)
        n = s.execute(text("SELECT count(*) FROM agent_actions")).scalar_one()
    assert out.hold_kind == "stop_contact"
    assert n == 1


def test_vague_darija_promise_goes_to_queue(tenant_a):
    msg = "ghadi nkhelless 9riban"
    llm = FakeLLM({msg: Extraction(Intent.PROMISE, "darija", 0.9, Decimal("5000"), None, msg)})
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _enable(s, tenant_a)
        out = handle_message(s, llm, tenant_a["invoice_id"], msg, TODAY)
        promises = s.execute(text("SELECT count(*) FROM promises")).scalar_one()
    assert out.decision == "approval"
    assert out.promise_id is None and promises == 0


def test_clear_promise_creates_declared_not_confirmed(tenant_a):
    msg = "je paie 6500 le 10/12"
    llm = FakeLLM({msg: Extraction(
        Intent.PROMISE, "fr", 0.95, Decimal("6500"), date(2026, 12, 10), msg)})
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _enable(s, tenant_a)
        out = handle_message(s, llm, tenant_a["invoice_id"], msg, TODAY)
        status = s.execute(text("SELECT status FROM promises")).scalar_one()
    assert out.decision == "auto" and out.promise_id is not None
    assert status == "declared"


def test_dispute_places_hold_and_blocks_next_message(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _enable(s, tenant_a)
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        assert out.hold_kind == "dispute"
        assert active_holds(s, tenant_a["invoice_id"]) == ["dispute"]
        again = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "bonjour", TODAY)
    assert again.status == "halted"


def test_stop_contact_places_hold(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _enable(s, tenant_a)
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Arrêtez de me contacter", TODAY)
        assert out.decision == "block" and out.hold_kind == "stop_contact"


def test_tenant_a_cannot_process_tenant_b_invoice(tenant_a, tenant_b):
    import pytest
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _enable(s, tenant_a)
        with pytest.raises(LookupError):
            handle_message(s, FakeLLM(), tenant_b["invoice_id"], "stop", TODAY)


def test_stop_request_on_held_invoice_is_recorded(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _enable(s, tenant_a)
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "stop", TODAY)
        assert sorted(active_holds(s, tenant_a["invoice_id"])) == ["dispute", "stop_contact"]


def test_kill_switch_off_queues_other_messages_without_promise(tenant_a):
    msg = "je paie 6500 le 10/12"
    llm = FakeLLM({msg: Extraction(
        Intent.PROMISE, "fr", 0.95, Decimal("6500"), date(2026, 12, 10), msg)})
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, llm, tenant_a["invoice_id"], msg, TODAY)
        n = s.execute(text("SELECT count(*) FROM promises")).scalar_one()
    assert out.status == "halted" and out.action_group is not None
    assert n == 0
