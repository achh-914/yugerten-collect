import pytest
from sqlalchemy import text

from app.core.db import SessionLocal, tenant_session


def test_tenant_session_refuses_without_context(tenant_a):
    with pytest.raises(RuntimeError):
        with tenant_session():
            pass


def test_raw_session_without_tenant_sees_nothing(tenant_a, tenant_b):
    # Même si le code oublie le contexte: RLS => 0 ligne
    s = SessionLocal()
    try:
        assert s.execute(text("SELECT * FROM invoices")).all() == []
        assert s.execute(text("SELECT * FROM customers")).all() == []
    finally:
        s.close()
