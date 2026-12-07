"""api_tokens: hashed bearer tokens per tenant

Revision ID: 0005
Revises: 0004
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE api_tokens (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            token_hash char(64) NOT NULL UNIQUE,
            label varchar(100) NOT NULL DEFAULT '',
            revoked boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_api_tokens_tenant ON api_tokens (tenant_id)")
    # Pas de RLS: la recherche se fait AVANT de connaitre le tenant.
    # app_user peut seulement lire; la creation se fait par l'admin.
    op.execute("GRANT SELECT ON api_tokens TO app_user")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS api_tokens")
