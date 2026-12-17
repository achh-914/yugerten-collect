"""Active/coupe le kill switch d'un tenant (admin seulement).

  python -m scripts.set_outbound TENANT_ID on
  python -m scripts.set_outbound TENANT_ID off
"""
import sys

from sqlalchemy import create_engine, text

from app.core.config import settings

if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[2] not in ("on", "off"):
        sys.exit(__doc__)
    eng = create_engine(settings.database_admin_url)
    with eng.begin() as c:
        c.execute(
            text("""INSERT INTO tenant_controls (tenant_id, outbound_enabled, updated_by)
                    VALUES (:t, :e, 'cli:admin')
                    ON CONFLICT (tenant_id) DO UPDATE
                    SET outbound_enabled = :e, updated_by = 'cli:admin', updated_at = now()"""),
            {"t": sys.argv[1], "e": sys.argv[2] == "on"},
        )
    print(f"outbound_enabled = {sys.argv[2] == 'on'} pour {sys.argv[1]}")
