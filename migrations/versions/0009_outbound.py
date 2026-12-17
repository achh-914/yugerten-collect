"""outbound: emails sortants (contenu immuable + événements append-only)

Revision ID: 0009
Revises: 0008
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

POLICY = """
    CREATE POLICY tenant_isolation ON {t}
    USING (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
    WITH CHECK (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
"""


def upgrade() -> None:
    op.execute("""
        CREATE TABLE outbound_messages (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            invoice_id uuid NOT NULL,
            customer_id uuid NOT NULL,
            channel varchar(10) NOT NULL CHECK (channel IN ('email')),
            language varchar(10) NOT NULL,
            to_address varchar(255) NOT NULL,
            subject text NOT NULL,
            body text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT uq_outbound_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT fk_outbound_invoice FOREIGN KEY (tenant_id, invoice_id)
                REFERENCES invoices (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE outbound_events (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            message_id uuid NOT NULL,
            event varchar(10) NOT NULL
                CHECK (event IN ('pending','approved','rejected','sent','failed')),
            actor varchar(100) NOT NULL,
            detail text NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT fk_outbound_event_msg FOREIGN KEY (tenant_id, message_id)
                REFERENCES outbound_messages (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_outbound_msg_tenant ON outbound_messages (tenant_id)")
    op.execute("CREATE INDEX ix_outbound_msg_invoice ON outbound_messages (invoice_id)")
    op.execute("CREATE INDEX ix_outbound_evt_msg ON outbound_events (message_id, created_at)")

    for t in ("outbound_messages", "outbound_events"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(POLICY.format(t=t))
        # Append-only: jamais d'UPDATE/DELETE pour app_user
        op.execute(f"GRANT SELECT, INSERT ON {t} TO app_user")
        op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {t} FROM app_user")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS outbound_events")
    op.execute("DROP TABLE IF EXISTS outbound_messages")
