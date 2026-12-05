import sys
import uuid

from sqlalchemy import create_engine, text

from app.core.config import settings


def main() -> None:
    if len(sys.argv) < 2:
        print('Usage: python -m scripts.create_tenant "Nom de la société"')
        sys.exit(1)
    name = sys.argv[1]
    tenant_id = uuid.uuid4()
    engine = create_engine(settings.database_admin_url)
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO tenants (id, name, status, plan) VALUES (:i, :n, 'active', 'starter')"),
            {"i": tenant_id, "n": name},
        )
    print(f"Tenant créé: {name}")
    print(f"TENANT_ID={tenant_id}")


if __name__ == "__main__":
    main()
