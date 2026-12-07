"""controls: kill switch per tenant, append-only invoice holds

Revision ID: 0004
Revises: 0003
"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

POLICY = """
    CREATE POLICY tenant_isolation ON {t}
    USING (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
    WITH CHECK (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
"""


def upgrade() -> None:
    op.execute("""
        CREATE TABLE tenant_controls (
            tenant_id uuid PRIMARY KEY REFERENCES tenants(id),
            outbound_enabled boolean NOT NULL DEFAULT false,
            updated_by varchar(100) NOT NULL DEFAULT 'system',
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE invoice_holds (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            invoice_id uuid NOT NULL,
            kind varchar(20) NOT NULL
                CHECK (kind IN ('dispute','stop_contact','manual')),
            event varchar(10) NOT NULL
                CHECK (event IN ('placed','released')),
            reason text NOT NULL,
            actor varchar(100) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT fk_hold_invoice FOREIGN KEY (tenant_id, invoice_id)
                REFERENCES invoices (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_holds_tenant ON invoice_holds (tenant_id)")
    op.execute("CREATE INDEX ix_holds_invoice ON invoice_holds (invoice_id, kind, created_at)")

    for t in ("tenant_controls", "invoice_holds"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(POLICY.format(t=t))

    op.execute("GRANT SELECT, INSERT, UPDATE ON tenant_controls TO app_user")
    op.execute("GRANT SELECT, INSERT ON invoice_holds TO app_user")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON invoice_holds FROM app_user")
    op.execute("ALTER TABLE agent_actions ALTER COLUMN created_at SET DEFAULT clock_timestamp()")


def downgrade() -> None:
    op.execute("ALTER TABLE agent_actions ALTER COLUMN created_at SET DEFAULT now()")
    op.execute("DROP TABLE IF EXISTS invoice_holds")
    op.execute("DROP TABLE IF EXISTS tenant_controls")
