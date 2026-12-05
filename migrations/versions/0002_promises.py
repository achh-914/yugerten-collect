"""promises table with RLS

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # nécessaire pour la FK composite de promises
    op.execute("ALTER TABLE invoices ADD CONSTRAINT uq_invoice_tenant_id UNIQUE (tenant_id, id)")
    op.execute("""
        CREATE TABLE promises (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            invoice_id uuid NOT NULL,
            amount numeric(18,2) NOT NULL CHECK (amount > 0),
            currency varchar(3) NOT NULL,
            promised_date date,
            status varchar(20) NOT NULL DEFAULT 'declared'
                CHECK (status IN ('declared','confirmed','kept','broken','cancelled')),
            source_text text,
            confidence numeric(3,2),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            -- facture et promesse: même tenant obligatoirement
            CONSTRAINT fk_promise_invoice FOREIGN KEY (tenant_id, invoice_id)
                REFERENCES invoices (tenant_id, id),
            -- une promesse confirmée exige une date
            CONSTRAINT ck_confirmed_has_date
                CHECK (status = 'declared' OR status = 'cancelled' OR promised_date IS NOT NULL)
        )
    """)
    op.execute("CREATE INDEX ix_promises_tenant ON promises (tenant_id)")
    op.execute("CREATE INDEX ix_promises_invoice ON promises (invoice_id)")

    op.execute("ALTER TABLE promises ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE promises FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tenant_isolation ON promises
        USING (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
        WITH CHECK (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON promises TO app_user")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS promises")
    op.execute("ALTER TABLE invoices DROP CONSTRAINT IF EXISTS uq_invoice_tenant_id")
