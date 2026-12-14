"""safety hardening: customer-level stop-contact holds, locked kill switch, RLS on tenants

Revision ID: 0007
Revises: 0006
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TENANT_EQ = "nullif(current_setting('app.current_tenant', true), '')::uuid"


def upgrade() -> None:
    # 1. Opposition au contact: au niveau du CLIENT et du canal, append-only
    op.execute("""
        CREATE TABLE customer_holds (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            customer_id uuid NOT NULL,
            channel varchar(10) NOT NULL
                CHECK (channel IN ('all','email','sms','voice','portal')),
            kind varchar(20) NOT NULL CHECK (kind IN ('stop_contact')),
            event varchar(10) NOT NULL CHECK (event IN ('placed','released')),
            reason text NOT NULL,
            actor varchar(100) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT fk_chold_customer FOREIGN KEY (tenant_id, customer_id)
                REFERENCES customers (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_chold_tenant ON customer_holds (tenant_id)")
    op.execute("CREATE INDEX ix_chold_customer ON customer_holds (customer_id, channel, created_at)")
    op.execute("ALTER TABLE customer_holds ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE customer_holds FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY tenant_isolation ON customer_holds
        USING (tenant_id = {TENANT_EQ}) WITH CHECK (tenant_id = {TENANT_EQ})
    """)
    op.execute("GRANT SELECT, INSERT ON customer_holds TO app_user")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON customer_holds FROM app_user")

    # 2. Le kill switch ne se touche pas depuis l'application (lecture seule)
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenant_controls FROM app_user")

    # 3. tenants: chaque session ne voit que son propre tenant
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON tenants USING (id = {TENANT_EQ})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON tenants")
    op.execute("ALTER TABLE tenants NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants DISABLE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT, INSERT, UPDATE ON tenant_controls TO app_user")
    op.execute("DROP TABLE IF EXISTS customer_holds")
