"""initial schema + RLS

Revision ID: 0001
Revises:
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = ["customers", "invoices"]


def upgrade() -> None:
    op.execute("""
        CREATE TABLE tenants (
            id uuid PRIMARY KEY,
            name varchar(200) NOT NULL,
            status varchar(20) NOT NULL,
            plan varchar(20) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        CREATE TABLE customers (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            legal_name varchar(200) NOT NULL,
            preferred_language varchar(10) NOT NULL,
            email varchar(255),
            phone varchar(50),
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id)
        )
    """)

    op.execute("""
        CREATE TABLE invoices (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            invoice_number varchar(64) NOT NULL,
            customer_id uuid NOT NULL,
            currency varchar(3) NOT NULL,
            gross_amount numeric(18,2) NOT NULL,
            open_balance numeric(18,2) NOT NULL,
            issue_date date NOT NULL,
            due_date date NOT NULL,
            status varchar(30) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_invoice_number UNIQUE (tenant_id, invoice_number),
            -- FK composite: facture et client DOIVENT être du même tenant
            CONSTRAINT fk_invoice_customer FOREIGN KEY (tenant_id, customer_id)
                REFERENCES customers (tenant_id, id)
        )
    """)

    op.execute("CREATE INDEX ix_customers_tenant ON customers (tenant_id)")
    op.execute("CREATE INDEX ix_invoices_tenant ON invoices (tenant_id)")

    # RLS: filtre par tenant; sans tenant dans la session => 0 ligne
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY tenant_isolation ON {table}
            USING (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('app.current_tenant', true), '')::uuid)
        """)

    # Droits pour app_user (les tables sont créées par l'admin)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON customers, invoices TO app_user")
    # app_user ne peut que lire les tenants (jamais en créer/modifier)
    op.execute("GRANT SELECT ON tenants TO app_user")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS invoices")
    op.execute("DROP TABLE IF EXISTS customers")
    op.execute("DROP TABLE IF EXISTS tenants")
