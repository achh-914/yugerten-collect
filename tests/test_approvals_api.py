import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.agent.policy import Mandate, evaluate
from app.agent.queue import record_decision
from app.agent.schemas import Extraction, Intent
from app.api import auth_routes
from app.api.main import app
from app.auth.password import hash_password
from app.core.config import settings
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope

PASSWORD = "correct-horse-battery"
TODAY = date(2026, 12, 5)


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "k" * 48)
    monkeypatch.setattr(settings, "cookie_secure", False)  # TestClient = http
    auth_routes._FAILS.clear()


def make_user(admin_engine, tenant_id, email):
    with admin_engine.begin() as c:
        c.execute(
            text("""INSERT INTO users (id, tenant_id, email, password_hash, role, active)
                    VALUES (:i, :t, :e, :h, 'accountant', true)"""),
            {"i": uuid.uuid4(), "t": tenant_id, "e": email, "h": hash_password(PASSWORD)},
        )


def logged_in(admin_engine, tenant, email):
    make_user(admin_engine, tenant["tenant_id"], email)
    c = TestClient(app)
    r = c.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    return c


def make_pending(tenant):
    ex = Extraction(Intent.PROMISE, "darija", 0.9, Decimal("5000"), None, "ghadi nkhelless")
    res = evaluate(ex, Decimal("6500"), TODAY, Mandate())
    with tenant_scope(tenant["tenant_id"]), tenant_session() as s:
        q = record_decision(s, tenant["invoice_id"], ex, res)
    assert q.status == "pending"
    return q.action_group


def test_approvals_need_a_session():
    c = TestClient(app)
    assert c.get("/approvals").status_code == 401
    assert c.post(f"/approvals/{uuid.uuid4()}/approve").status_code == 401


def test_list_shows_only_my_tenant(admin_engine, tenant_a, tenant_b):
    mine = make_pending(tenant_a)
    make_pending(tenant_b)
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    groups = [row["action_group"] for row in c.get("/approvals").json()]
    assert groups == [str(mine)]


def test_approve_records_the_human_and_leaves_the_queue(admin_engine, tenant_a):
    g = make_pending(tenant_a)
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    r = c.post(f"/approvals/{g}/approve")
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert c.get("/approvals").json() == []
    with admin_engine.connect() as conn:
        actor = conn.execute(
            text("SELECT actor FROM agent_actions WHERE action_group = :g AND status = 'approved'"),
            {"g": g},
        ).scalar_one()
    assert actor == "user:ana@a.ma"


def test_reject_works(admin_engine, tenant_a):
    g = make_pending(tenant_a)
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    assert c.post(f"/approvals/{g}/reject").json()["status"] == "rejected"


def test_deciding_twice_is_refused(admin_engine, tenant_a):
    g = make_pending(tenant_a)
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    assert c.post(f"/approvals/{g}/approve").status_code == 200
    assert c.post(f"/approvals/{g}/approve").status_code == 409
    assert c.post(f"/approvals/{g}/reject").status_code == 409


def test_cannot_decide_on_another_tenants_action(admin_engine, tenant_a, tenant_b):
    other = make_pending(tenant_b)
    c = logged_in(admin_engine, tenant_a, "ana@a.ma")
    assert c.post(f"/approvals/{other}/approve").status_code == 404
