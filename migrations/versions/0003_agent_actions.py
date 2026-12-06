"""agent_actions: append-only audit + approval queue

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE agent_actions (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            invoice_id uuid NOT NULL,
            -- toutes les lignes d'une même décision partagent ce groupe
            action_group uuid NOT NULL,
            status varchar(20) NOT NULL
                CHECK (status IN ('proposed','pending','approved','rejected','executed','blocked')),
            decision varchar(20) NOT NULL
                CHECK (decision IN ('auto','approval','escalate','block')),
            intent varchar(20) NOT NULL,
            language varchar(10) NOT NULL,
            confidence numeric(3,2) NOT NULL,
            amount numeric(18,2),
            promised_date date,
            source_text text NOT NULL,
            reasons text NOT NULL,
            mandate_version varchar(30) NOT NULL,
            actor varchar(100) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT fk_action_invoice FOREIGN KEY (tenant_id, invoice_id)
                REFERENCES invoices (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_agent_actions_tenant ON agent_actions (tenant_id)")
    op.execute("CREATE INDEX ix_agent_actions_group ON agent_actions (action_group, created_at)")

    op.execute("ALTER TABLE agent_actions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE agent_actions FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation ON agent_actions
        USING (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
        WITH CHECK (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
    """)
    # Append-only: INSERT et SELECT seulement. Jamais UPDATE/DELETE pour app_user.
    op.execute("GRANT SELECT, INSERT ON agent_actions TO app_user")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON agent_actions FROM app_user")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS agent_actions")
