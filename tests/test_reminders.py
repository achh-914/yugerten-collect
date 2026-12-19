"""C1 — brouillons de rappel: créer, modifier, approuver. AUCUN envoi."""
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.agent.llm import FakeLLM
from app.agent.orchestrator import handle_message
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.reminders import service as svc

TODAY = date(2026, 12, 5)


def _create(s, t, **kw):
    args = dict(channel="email", language="fr", subject=None, body=None, actor="api_token", today=TODAY)
    args.update(kw)
    return svc.create_draft(s, t["tenant_id"], t["invoice_id"], **args)


# ---------- création ----------
def test_default_draft_fr_is_complete_and_unsent(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
    assert d["status"] == "draft" and d["version"] == 1
    assert "F-A-001" in d["body"] and "6 500.00" in d["body"] and "MAD" in d["body"]
    assert d["subject"] and "F-A-001" in d["subject"]
    assert "Client A" not in d["body"]  # pas de données inutiles


def test_default_draft_en_and_unsupported_language(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a, language="en")
        assert "invoice F-A-001" in d["body"].lower() or "F-A-001" in d["body"]
        with pytest.raises(svc.Unsupported):
            _create(s, tenant_a, language="darija")  # pas de modèle sans relecture native
        d2 = _create(s, tenant_a, language="darija", subject="Tadkir F-A-001", body="Salam, tadkir facture F-A-001")
        assert d2["language"] == "darija"  # le texte écrit par un humain, lui, est accepté


def test_invalid_channel_or_language_rejected(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        with pytest.raises(ValueError):
            _create(s, tenant_a, channel="whatsapp")  # canal interdit par la politique WhatsApp
        with pytest.raises(ValueError):
            _create(s, tenant_a, language="xx")


def test_paid_invoice_gets_no_draft(tenant_a, admin_engine):
    with admin_engine.begin() as c:
        c.execute(text("UPDATE invoices SET open_balance = 0"))
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        with pytest.raises(svc.Blocked):
            _create(s, tenant_a)


# ---------- édition ----------
def test_edit_bumps_version_and_requires_expected_version(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
        e = svc.edit_draft(s, d["id"], expected_version=1, body="Bonjour, rappel facture F-A-001.", actor="u1")
        assert e["version"] == 2 and e["body"].startswith("Bonjour, rappel")
        assert e["subject"] == d["subject"]  # champ non fourni = conservé
        with pytest.raises(svc.Conflict):
            svc.edit_draft(s, d["id"], expected_version=1, body="périmé", actor="u2")
        with pytest.raises(ValueError):
            svc.edit_draft(s, d["id"], expected_version=2, actor="u1")  # rien à modifier


# ---------- approbation ----------
def test_approve_binds_to_version_and_is_idempotent(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
        a = svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
        assert a["status"] == "approved" and a["approved_version"] == 1 and a["approved_by"] == "daf"
        again = svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
        assert again["status"] == "approved"
        n = s.execute(text("SELECT count(*) FROM reminder_draft_events WHERE event='approved'")).scalar_one()
        assert n == 1


def test_stale_approval_is_refused(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
        svc.edit_draft(s, d["id"], expected_version=1, body="Nouveau texte F-A-001", actor="u1")
        with pytest.raises(svc.Conflict):
            svc.approve_draft(s, d["id"], expected_version=1, actor="daf")  # il approuvait l'ancien texte


def test_editing_after_approval_revokes_it(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
        svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
        e = svc.edit_draft(s, d["id"], expected_version=1, body="Texte modifié F-A-001", actor="u1")
        assert e["status"] == "draft" and e["approved_version"] is None and e["approved_by"] is None
        kinds = [x["event"] for x in svc.draft_events(s, d["id"])]
        assert kinds == ["created", "approved", "edited", "approval_revoked"]


@pytest.mark.parametrize("body", [
    "Bonjour F-A-001: sans règlement, notre huissier sera saisi.",
    "Dear client, invoice F-A-001 is overdue; we will take legal action.",
    "تذكير بالفاتورة F-A-001 وإلا سنتوجه إلى المحكمة",
])
def test_legal_threat_cannot_be_approved(tenant_a, body):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a, body=body, subject="Rappel F-A-001")
        with pytest.raises(svc.LintFailed) as exc:
            svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
        assert "legal_threat" in exc.value.issues


def test_missing_invoice_reference_or_empty_blocks_approval(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a, body="Bonjour, merci de payer rapidement.", subject="Rappel")
        with pytest.raises(svc.LintFailed) as exc:
            svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
        assert "missing_invoice_ref" in exc.value.issues
        e = _create(s, tenant_a, body="   ", subject="Rappel F-A-001")
        with pytest.raises(svc.LintFailed) as exc:
            svc.approve_draft(s, e["id"], expected_version=1, actor="daf")
        assert "empty_body" in exc.value.issues


def test_email_needs_subject_sms_has_length_cap(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a, body="Rappel facture F-A-001", subject="")
        with pytest.raises(svc.LintFailed) as exc:
            svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
        assert "missing_subject" in exc.value.issues
        sms = _create(s, tenant_a, channel="sms", body="Rappel F-A-001 " + "x" * 600)
        with pytest.raises(svc.LintFailed) as exc:
            svc.approve_draft(s, sms["id"], expected_version=1, actor="daf")
        assert "too_long" in exc.value.issues


# ---------- sécurité: holds, kill switch, isolation ----------
def test_drafting_works_with_kill_switch_off(tenant_a):
    # kill switch coupé par défaut: on peut préparer et approuver, rien ne part
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
        assert svc.approve_draft(s, d["id"], expected_version=1, actor="daf")["status"] == "approved"


def test_dispute_blocks_create_and_approve(tenant_a, second_invoice):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", TODAY)
        with pytest.raises(svc.Blocked):
            svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
        with pytest.raises(svc.Blocked):
            _create(s, tenant_a)
        # l'autre facture du client n'est pas contestée: reste possible
        other = svc.create_draft(s, tenant_a["tenant_id"], second_invoice, "email", "fr",
                                 None, None, "api_token", TODAY)
        assert other["status"] == "draft"


def test_stop_contact_blocks_that_channel_only(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "stop", TODAY, channel="email")
        with pytest.raises(svc.Blocked):
            _create(s, tenant_a, channel="email")
        assert _create(s, tenant_a, channel="sms", body="Rappel F-A-001")["channel"] == "sms"


def test_no_sent_status_exists_in_database(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
    with pytest.raises(DBAPIError):
        with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
            s.execute(text("UPDATE reminder_drafts SET status = 'sent' WHERE id = :i"), {"i": d["id"]})


def test_db_refuses_approved_state_with_stale_version(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
        svc.approve_draft(s, d["id"], expected_version=1, actor="daf")
    with pytest.raises(DBAPIError):  # un bug applicatif ne peut pas laisser une approbation périmée
        with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
            s.execute(text("UPDATE reminder_drafts SET current_version = 2 WHERE id = :i"), {"i": d["id"]})


def test_events_are_append_only(tenant_a):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        _create(s, tenant_a)
    for stmt in ("UPDATE reminder_draft_events SET body = 'x'", "DELETE FROM reminder_draft_events"):
        with pytest.raises(DBAPIError):
            with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
                s.execute(text(stmt))


def test_tenant_isolation(tenant_a, tenant_b):
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        d = _create(s, tenant_a)
    with tenant_scope(tenant_b["tenant_id"]), tenant_session() as s:
        assert svc.list_drafts(s) == []
        with pytest.raises(LookupError):
            svc.get_draft(s, d["id"])
        with pytest.raises(LookupError):
            svc.approve_draft(s, d["id"], expected_version=1, actor="evil")
        with pytest.raises(LookupError):  # facture d'un autre tenant
            svc.create_draft(s, tenant_b["tenant_id"], tenant_a["invoice_id"], "email", "fr",
                             None, None, "evil", TODAY)
