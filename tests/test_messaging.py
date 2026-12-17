import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.messaging import outbound
from app.messaging.email_sender import EmailSender
from app.messaging.templates import render_reminder

TODAY = date(2026, 12, 15)  # facture du fixture: échue le 28/11/2026, solde 6500 MAD


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        FakeSMTP.sent_to = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def sender(test_recipient=None, factory=FakeSMTP):
    return EmailSender("h", 587, "me@x.test", "pw", "Yugerten", test_recipient, factory)


@pytest.fixture(autouse=True)
def _reset():
    FakeSMTP.sent = []


def test_all_four_languages_render_exact_values():
    for lang in ("fr", "en", "darija", "ar"):
        _, subject, body = render_reminder(
            lang, "ACME", "F-001", Decimal("6500"), "MAD", date(2026, 11, 28), "Yugerten")
        assert "F-001" in subject and "6,500.00" in body and "28/11/2026" in body
        assert "STOP" in body and "{" not in body


def test_unknown_language_falls_back_to_french_and_header_injection_is_cleaned():
    lang, subject, _ = render_reminder(
        "es", "A\r\nBcc: x@y.z", "F\n1", Decimal("1"), "MAD", date(2026, 1, 1), "Y")
    assert lang == "fr" and "\n" not in subject and "\r" not in subject


def test_test_mode_redirects_every_email():
    s = sender(test_recipient="moi@x.test")
    s.send("client@vrai.test", "Sujet", "Corps é ع")
    m = FakeSMTP.sent[0]
    assert m["To"] == "moi@x.test" and "client@vrai.test" in m["Subject"]


def _draft(tenant):
    with tenant_scope(tenant["tenant_id"]), tenant_session() as s:
        s.execute(text("UPDATE customers SET email = 'client@x.test'"))
        return outbound.draft_reminder(s, tenant["invoice_id"], TODAY)


def test_kill_switch_off_refuses_draft(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        s.execute(text("UPDATE customers SET email = 'client@x.test'"))
        with pytest.raises(outbound.DraftRefused):
            outbound.draft_reminder(s, tenant_a["invoice_id"], TODAY)


def test_full_flow_draft_approve_send(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    mid = _draft(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        assert len(outbound.pending_messages(s)) == 1
        # rien ne part sans approbation humaine
        with pytest.raises(outbound.InvalidTransition):
            outbound.send_approved(s, mid, sender())
        with pytest.raises(outbound.InvalidTransition):
            outbound.decide(s, mid, "approved", "agent")
        outbound.decide(s, mid, "approved", "user:a@x.test")
        assert outbound.send_approved(s, mid, sender()) == "sent"
        assert outbound.last_status(s, mid) == "sent"
        with pytest.raises(outbound.InvalidTransition):  # pas de double envoi
            outbound.send_approved(s, mid, sender())
    assert len(FakeSMTP.sent) == 1


def test_no_duplicate_open_draft(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    _draft(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        with pytest.raises(outbound.DraftRefused):
            outbound.draft_reminder(s, tenant_a["invoice_id"], TODAY)


def test_kill_switch_turned_off_after_approval_blocks_sending(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    mid = _draft(tenant_a)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        outbound.decide(s, mid, "approved", "user:a@x.test")
    enable_outbound(tenant_a, False)
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        assert outbound.send_approved(s, mid, sender()) == "blocked"
    assert FakeSMTP.sent == []


def test_smtp_failure_is_recorded_not_raised(tenant_a, enable_outbound):
    enable_outbound(tenant_a)
    mid = _draft(tenant_a)

    class Boom(FakeSMTP):
        def login(self, user, password):
            raise OSError("auth")

    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        outbound.decide(s, mid, "approved", "user:a@x.test")
        assert outbound.send_approved(s, mid, sender(factory=Boom)) == "failed"
        assert outbound.last_status(s, mid) == "failed"


def test_tenant_isolation_on_outbox(tenant_a, tenant_b, enable_outbound):
    enable_outbound(tenant_a)
    _draft(tenant_a)
    with tenant_scope(tenant_b["tenant_id"]), tenant_session() as s:
        assert outbound.pending_messages(s) == []
