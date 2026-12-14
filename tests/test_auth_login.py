import uuid

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.api import auth_routes
from app.api.auth_routes import require_session_user, router
from app.auth.password import hash_password
from app.core.config import settings
from app.core.db import engine

PASSWORD = "correct-horse-battery"

app = FastAPI()
app.include_router(router)


@app.get("/whoami")
def whoami(user=Depends(require_session_user)):
    return {"tenant_id": str(user.tenant_id), "email": user.email}


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "k" * 48)
    monkeypatch.setattr(settings, "cookie_secure", False)  # TestClient = http
    auth_routes._FAILS.clear()


def make_user(admin_engine, tenant_id, email="ana@exemple.ma", role="admin", active=True):
    uid = uuid.uuid4()
    with admin_engine.begin() as c:
        c.execute(
            text("""INSERT INTO users (id, tenant_id, email, password_hash, role, active)
                    VALUES (:i, :t, :e, :h, :r, :a)"""),
            {"i": uid, "t": tenant_id, "e": email, "h": hash_password(PASSWORD),
             "r": role, "a": active},
        )
    return uid


def login(client, email="ana@exemple.ma", password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_app_user_has_no_direct_access_to_users():
    with engine.connect() as c, pytest.raises(ProgrammingError):
        c.execute(text("SELECT * FROM users"))
    with engine.connect() as c, pytest.raises(ProgrammingError):
        c.execute(text(
            "INSERT INTO users (id, tenant_id, email, password_hash, role) "
            "VALUES (gen_random_uuid(), gen_random_uuid(), 'x@y.z', 'h', 'admin')"))


def test_login_success_sets_httponly_cookie(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    c = TestClient(app)
    r = login(c)
    assert r.status_code == 200 and r.json() == {"email": "ana@exemple.ma", "role": "admin"}
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=lax" in set_cookie
    assert c.get("/auth/me").json()["email"] == "ana@exemple.ma"


def test_email_is_case_insensitive(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    assert login(TestClient(app), email="  ANA@Exemple.MA ").status_code == 200


def test_form_encoded_login_also_works(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    r = TestClient(app).post(
        "/auth/login", content=f"email=ana%40exemple.ma&password={PASSWORD}",
        headers={"content-type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200


def test_wrong_password_and_unknown_email_look_identical(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    a = login(TestClient(app), password="mauvais-mot-de-passe")
    b = login(TestClient(app), email="inconnu@exemple.ma")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_no_cookie_means_401():
    c = TestClient(app)
    assert c.get("/auth/me").status_code == 401
    assert c.get("/whoami").status_code == 401


def test_tampered_cookie_is_refused(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    c = TestClient(app)
    login(c)
    c.cookies.set("yc_session", c.cookies.get("yc_session")[:-3] + "AAA")
    assert c.get("/auth/me").status_code == 401


def test_session_gives_the_users_own_tenant_only(admin_engine, tenant_a, tenant_b):
    make_user(admin_engine, tenant_a["tenant_id"], "a@exemple.ma")
    make_user(admin_engine, tenant_b["tenant_id"], "b@exemple.ma")
    ca, cb = TestClient(app), TestClient(app)
    login(ca, "a@exemple.ma"), login(cb, "b@exemple.ma")
    assert ca.get("/whoami").json()["tenant_id"] == str(tenant_a["tenant_id"])
    assert cb.get("/whoami").json()["tenant_id"] == str(tenant_b["tenant_id"])


def test_deactivating_the_account_logs_out_immediately(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    c = TestClient(app)
    login(c)
    assert c.get("/auth/me").status_code == 200
    with admin_engine.begin() as conn:
        conn.execute(text("UPDATE users SET active = false"))
    assert c.get("/auth/me").status_code == 401


def test_bumping_session_version_logs_out_everywhere(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    c = TestClient(app)
    login(c)
    with admin_engine.begin() as conn:
        conn.execute(text("UPDATE users SET session_version = session_version + 1"))
    assert c.get("/auth/me").status_code == 401


def test_inactive_user_cannot_log_in(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"], active=False)
    assert login(TestClient(app)).status_code == 401


def test_suspended_tenant_blocks_its_users(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    c = TestClient(app)
    login(c)
    with admin_engine.begin() as conn:
        conn.execute(text("UPDATE tenants SET status = 'suspended'"))
    assert c.get("/auth/me").status_code == 401
    assert login(TestClient(app)).status_code == 401


def test_logout_clears_the_cookie(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    c = TestClient(app)
    login(c)
    c.post("/auth/logout")
    assert c.get("/auth/me").status_code == 401


def test_brute_force_is_throttled(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"])
    c = TestClient(app)
    codes = [login(c, password=f"mauvais-{i}-xxxxxx").status_code for i in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]
    assert login(c).status_code == 429   # même le bon mot de passe est bloqué
