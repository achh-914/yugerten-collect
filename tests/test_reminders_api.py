import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agent.llm import FakeLLM
from app.agent.orchestrator import handle_message
from app.api import auth_routes
from app.api.main import app
from app.auth.password import hash_password
from app.core.config import settings
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from datetime import date

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "k" * 48)
    monkeypatch.setattr(settings, "cookie_secure", False)
    auth_routes._FAILS.clear()


def logged_in(admin_engine, tenant, email):
    with admin_engine.begin() as c:
        c.execute(
            text("""INSERT INTO users (id, tenant_id, email, password_hash, role, active)
                    VALUES (:i, :t, :e, :h, 'accountant', true)"""),
            {"i": uuid.uuid4(), "t": tenant["tenant_id"], "e": email, "h": hash_password(PASSWORD)},
        )
    c = TestClient(app)
    assert c.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    return c


def _create(c, tenant, **kw):
    payload = {"invoice_id": str(tenant["invoice_id"]), "channel": "email", "language": "fr", **kw}
    return c.post("/reminder-drafts", json=payload)


def test_every_route_needs_a_human_session():
    c = TestClient(app)
    d = uuid.uuid4()
    assert c.get("/reminder-drafts").status_code == 401
    assert c.post("/reminder-drafts", json={}).status_code == 401
    assert c.get(f"/reminder-drafts/{d}").status_code == 401
    assert c.patch(f"/reminder-drafts/{d}", json={}).status_code == 401
    assert c.post(f"/reminder-drafts/{d}/approve", json={}).status_code == 401
    assert c.get(f"/reminder-drafts/{d}/events").status_code == 401
    # un token API n'est PAS une session humaine
    assert c.get("/reminder-drafts", headers={"Authorization": "Bearer yc_whatever"}).status_code == 401


def test_full_flow_create_edit_approve_records_the_human(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    r = _create(c, tenant_a)
    assert r.status_code == 201
    d = r.json()
    assert d["status"] == "draft" and d["version"] == 1 and d["issues"] == []
    assert d["created_by"] == "user:ana@a.ma"

    r = c.patch(f"/reminder-drafts/{d['id']}", json={"expected_version": 1, "body": "Rappel F-A-001, merci."})
    assert r.status_code == 200 and r.json()["version"] == 2

    r = c.post(f"/reminder-drafts/{d['id']}/approve", json={"expected_version": 2})
    assert r.status_code == 200
    a = r.json()
    assert a["status"] == "approved" and a["approved_version"] == 2
    assert a["approved_by"] == "user:ana@a.ma"

    ev = c.get(f"/reminder-drafts/{d['id']}/events").json()
    assert [e["event"] for e in ev] == ["created", "edited", "approved"]


def test_stale_version_is_409(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    d = _create(c, tenant_a).json()
    c.patch(f"/reminder-drafts/{d['id']}", json={"expected_version": 1, "body": "Nouveau F-A-001"})
    assert c.patch(f"/reminder-drafts/{d['id']}", json={"expected_version": 1, "body": "x F-A-001"}).status_code == 409
    assert c.post(f"/reminder-drafts/{d['id']}/approve", json={"expected_version": 1}).status_code == 409


def test_lint_failure_is_422_with_issues_visible_beforehand(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    d = _create(c, tenant_a, subject="Rappel F-A-001", body="F-A-001: notre huissier va intervenir").json()
    assert "legal_threat" in d["issues"]  # affiché avant même de cliquer sur approuver
    r = c.post(f"/reminder-drafts/{d['id']}/approve", json={"expected_version": 1})
    assert r.status_code == 422 and "legal_threat" in r.json()["detail"]["issues"]


def test_dispute_blocks_with_409(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    d = _create(c, tenant_a).json()
    with tenant_scope(tenant_a["tenant_id"]), tenant_session() as s:
        handle_message(s, FakeLLM(), tenant_a["invoice_id"], "Je conteste", date(2026, 12, 5))
    assert c.post(f"/reminder-drafts/{d['id']}/approve", json={"expected_version": 1}).status_code == 409
    assert _create(c, tenant_a).status_code == 409


def test_validation_errors_are_422(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    assert _create(c, tenant_a, channel="whatsapp").status_code == 422
    assert _create(c, tenant_a, language="darija").status_code == 422  # pas de modèle sans texte humain


def test_other_tenant_cannot_see_or_touch(admin_engine, tenant_a, tenant_b):
    ca = logged_in(admin_engine, tenant_a, "ana@a.ma")
    cb = logged_in(admin_engine, tenant_b, "bob@b.ma")
    d = _create(ca, tenant_a).json()
    assert cb.get("/reminder-drafts").json() == []
    assert cb.get(f"/reminder-drafts/{d['id']}").status_code == 404
    assert cb.post(f"/reminder-drafts/{d['id']}/approve", json={"expected_version": 1}).status_code == 404
    assert cb.get(f"/reminder-drafts/{d['id']}/events").status_code == 404
    assert _create(cb, tenant_a).status_code == 404  # sa facture n'existe pas pour lui


def test_list_filters(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    d1 = _create(c, tenant_a).json()
    _create(c, tenant_a, channel="sms")
    c.post(f"/reminder-drafts/{d1['id']}/approve", json={"expected_version": 1})
    assert len(c.get("/reminder-drafts").json()) == 2
    assert [x["id"] for x in c.get("/reminder-drafts?status=approved").json()] == [d1["id"]]
