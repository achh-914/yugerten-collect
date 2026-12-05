from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.tenant_context import get_current_tenant

# Engine applicatif: role app_user, RLS actif
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def tenant_session() -> Iterator[Session]:
    """Session liée au tenant courant. RLS filtre toutes les requêtes.

    Sans tenant dans le contexte, on refuse: pas de session "ouverte".
    """
    tenant_id = get_current_tenant()
    if tenant_id is None:
        raise RuntimeError("No tenant in context")

    session = SessionLocal()
    try:
        # set_config(..., true) = équivalent de SET LOCAL (limité à la transaction)
        session.execute(
            text("SELECT set_config('app.current_tenant', :t, true)"),
            {"t": str(tenant_id)},
        )
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
