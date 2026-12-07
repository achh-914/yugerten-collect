import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.auth import hash_token, new_token
from app.api.main import app

client = TestClient(app)


@pytest.fixture
def token_a(admin_engine, tenant_a):
    tok = new_token()
    with admin_engine.begin() as c:
        c.execute(
            text("INSERT INTO api_tokens (id, tenant_id, token_hash) VALUES (:i, :t, :h)"),
            {"i": uuid.uuid4(), "t": tenant_a["tenant_id"], "h": hash_token(tok)},
        )
    return tok


def test_health_needs_no_auth():
    assert client.get("/health").json() == {"status": "ok"}


def test_aging_without_token_is_401():
    assert client.get("/aging").status_code == 401


def test_aging_with_bad_token_is_401():
    r = client.get("/aging", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_aging_returns_only_own_tenant_data(token_a, tenant_a, tenant_b):
    r = client.get("/aging", headers={"Authorization": f"Bearer {token_a}"})
    assert r.status_code == 200
    body = r.json()
    assert sum(body["counts"].values()) == 1  # une seule facture (celle de A)


def test_revoked_token_is_rejected(admin_engine, token_a):
    with admin_engine.begin() as c:
        c.execute(text("UPDATE api_tokens SET revoked = true"))
    r = client.get("/aging", headers={"Authorization": f"Bearer {token_a}"})
    assert r.status_code == 401
