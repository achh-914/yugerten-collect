from alembic import context
from sqlalchemy import create_engine

from app.core.base import Base
from app.core.config import settings
from app.customers import models as _customers  # noqa: F401
from app.invoices import models as _invoices  # noqa: F401
from app.tenants import models as _tenants  # noqa: F401

target_metadata = Base.metadata


def run_migrations_online() -> None:
    # Migrations: connexion ADMIN (propriétaire des tables)
    engine = create_engine(settings.database_admin_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
