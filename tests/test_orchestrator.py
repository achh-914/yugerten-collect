from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.agent.llm import FakeLLM
from app.agent.orchestrator import active_holds, handle_message
from app.agent.schemas import Extraction, Intent
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope

TODAY = date(2026, 12, 5)




def test_kill_switch_default_off_halts_everything(tenant_a):
    # message NEUTRE: les droits du débiteur (stop/contestation) sont couverts
    # dans test_safety_inbound.py et passent même kill switch coupé
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "bonjour", TODAY)
        n = s.execute(text("SELECT count(*) FROM agent_actions")).scalar_one()
    assert out.status == "halted"
    assert n == 1  # tracé en 'pending' pour un humain: aucun message n'est perdu


def test_vague_darija_promise_goes_to_queue(tenant_a, enable_outbound):
    msg = "ghadi nkhelless 9riban"
    llm = FakeLLM({msg: Extraction(Intent.PROMISE, "darija", 0.9, Decimal("5000"), None, msg)})
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, llm, tenant_a["invoice_id"], msg, TODAY)
        promises = s.execute(text("SELECT count(*) FROM promises")).scalar_one()
    assert out.decision == "approval"
    assert out.promise_id is None and promises == 0


def test_clear_promise_creates_declared_not_confirmed(tenant_a, enable_outbound):
    msg = "je paie 6500 le 10/12"
    llm = FakeLLM({msg: Extraction(
        Intent.PROMISE, "fr", 0.95, Decimal("6500"), date(2026, 12, 10), msg)})
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, llm, tenant_a["invoice_id"], msg, TODAY)
        status = s.execute(text("SELECT status FROM promises")).scalar_one()
    assert out.decision == "auto" and out.promise_id is not None
    assert status == "declared"


def test_dispute_places_hold_and_blocks_next_message(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        assert out.hold_kind == "dispute"
        assert active_holds(s, tenant_a["invoice_id"]) == ["dispute"]
        again = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "bonjour", TODAY)
    assert again.status == "halted"


def test_stop_contact_places_hold(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Arrêtez de me contacter", TODAY)
        assert out.decision == "block" and out.hold_kind == "stop_contact"


def test_tenant_a_cannot_process_tenant_b_invoice(tenant_a, tenant_b, enable_outbound):
    import pytest
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        with pytest.raises(LookupError):
            handle_message(s, FakeLLM(), tenant_b["invoice_id"], "stop", TODAY)
