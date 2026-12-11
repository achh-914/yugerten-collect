
"""token lookup via SECURITY DEFINER function"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION tenant_for_token(p_hash text) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
            SELECT tenant_id FROM api_tokens
            WHERE token_hash = p_hash AND revoked = false
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION tenant_for_token(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION tenant_for_token(text) TO app_user")
    op.execute("REVOKE ALL ON api_tokens FROM app_user")


def downgrade() -> None:
    op.execute("GRANT SELECT ON api_tokens TO app_user")
    op.execute("DROP FUNCTION IF EXISTS tenant_for_token(text)")
