
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.core.db import engine


def test_app_user_cannot_read_tokens():
    with engine.connect() as c, pytest.raises(ProgrammingError):
        c.execute(text("SELECT * FROM api_tokens"))


def test_app_user_cannot_insert_tokens():
    with engine.connect() as c, pytest.raises(ProgrammingError):
        c.execute(text(
            "INSERT INTO api_tokens (id, tenant_id, token_hash) "
            "VALUES (gen_random_uuid(), gen_random_uuid(), 'x')"
        ))
