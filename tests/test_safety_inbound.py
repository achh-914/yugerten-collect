"""Les messages de sécurité (contestation, arrêt du contact) sont TOUJOURS
traités, même si le kill switch est coupé ou si la facture est déjà en pause.
Le kill switch coupe l'ENVOI, pas l'écoute."""
from datetime import date

import pytest
from sqlalchemy import text

from app.agent.llm import FakeLLM
from app.agent.orchestrator import can_contact, handle_message
from app.agent.queue import pending_actions
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope

TODAY = date(2026, 12, 5)


def _count(s, table):
    return s.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_dispute_is_recorded_even_when_kill_switch_off(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        assert out.status == "processed" and out.hold_kind == "dispute"
        assert _count(s, "invoice_holds") == 1
        assert _count(s, "agent_actions") == 1


def test_stop_contact_is_recorded_even_when_kill_switch_off(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "stop", TODAY)
        assert out.status == "processed" and out.decision == "block"
        assert _count(s, "customer_holds") == 1


def test_neutral_message_still_halted_when_kill_switch_off(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "bonjour", TODAY)
        assert out.status == "halted"
        assert _count(s, "agent_actions") == 1  # tracé pour un humain, jamais perdu
        assert [r.action_group for r in pending_actions(s)] == [out.action_group]


def test_stop_contact_processed_while_invoice_is_in_dispute(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Arrêtez de me contacter", TODAY)
        assert out.status == "processed" and out.hold_kind == "stop_contact"
        assert _count(s, "customer_holds") == 1


def test_neutral_message_halted_while_invoice_in_dispute(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        out = handle_message(s, FakeLLM(), tenant_a["invoice_id"], "bonjour", TODAY)
        assert out.status == "halted"


def test_repeated_dispute_does_not_duplicate_hold(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste encore", TODAY)
        assert _count(s, "invoice_holds") == 1
        assert _count(s, "agent_actions") == 2  # l'audit garde les deux messages


def test_stop_contact_covers_all_invoices_of_the_customer(tenant_a, second_invoice, enable_outbound):
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        assert can_contact(s, second_invoice, "email").allowed
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "stop", TODAY)
        assert not can_contact(s, second_invoice, "email").allowed
        out = handle_message(s, FakeLLM(), second_invoice, "bonjour", TODAY)
        assert out.status == "halted"


def test_stop_contact_is_channel_scoped(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "stop", TODAY, channel="email")
        assert not can_contact(s, tenant_a["invoice_id"], "email").allowed
        assert can_contact(s, tenant_a["invoice_id"], "sms").allowed


def test_can_contact_is_the_single_gate(tenant_a, enable_outbound):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = can_contact(s, tenant_a["invoice_id"], "email")
        assert not d.allowed and "kill switch" in d.reason
    enable_outbound(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        assert can_contact(s, tenant_a["invoice_id"], "email").allowed
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        d = can_contact(s, tenant_a["invoice_id"], "email")
        assert not d.allowed and "dispute" in d.reason


def test_customer_holds_are_append_only_and_isolated(tenant_a, tenant_b):
    from sqlalchemy.exc import DBAPIError
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "stop", TODAY)
    for stmt in ("UPDATE customer_holds SET event = 'released'", "DELETE FROM customer_holds"):
        with pytest.raises(DBAPIError):
            with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
                s.execute(text(stmt))
    with tenant_scope(tenant_b["tenant_id"]), tenant_session() as s:
        assert _count(s, "customer_holds") == 0
