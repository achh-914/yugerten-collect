import uuid

import pytest

from app.auth import session as sess
from app.core.config import settings

SECRET = "x" * 48


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", SECRET)


U, T = uuid.uuid4(), uuid.uuid4()


def test_roundtrip():
    tok = sess.sign_session(U, T, 3, now=1000, ttl_seconds=60)
    assert sess.read_session(tok, now=1010) == {"u": str(U), "t": str(T), "v": 3, "exp": 1060}


def test_expired_is_refused():
    tok = sess.sign_session(U, T, 1, now=1000, ttl_seconds=60)
    assert sess.read_session(tok, now=1061) is None


def test_tampered_payload_is_refused():
    tok = sess.sign_session(U, T, 1, now=1000, ttl_seconds=60)
    other = sess.sign_session(uuid.uuid4(), T, 1, now=1000, ttl_seconds=60)
    forged = other.split(".")[0] + "." + tok.split(".")[1]   # payload d'un autre, signature de ce token
    assert sess.read_session(forged, now=1010) is None


def test_signature_from_another_key_is_refused(monkeypatch):
    tok = sess.sign_session(U, T, 1, now=1000, ttl_seconds=60)
    monkeypatch.setattr(settings, "secret_key", "y" * 48)
    assert sess.read_session(tok, now=1010) is None


@pytest.mark.parametrize("tok", [None, "", "abc", "a.b.c", "....", "e30.e30"])
def test_garbage_is_refused(tok):
    assert sess.read_session(tok) is None


@pytest.mark.parametrize("bad", [None, "", "trop-court"])
def test_missing_or_short_secret_refuses_to_sign(monkeypatch, bad):
    monkeypatch.setattr(settings, "secret_key", bad)
    with pytest.raises(RuntimeError):
        sess.sign_session(U, T, 1)
