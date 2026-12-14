"""users: comptes de connexion (lecture uniquement via fonctions SECURITY DEFINER)

Même principe que 0006 pour api_tokens: app_user n'a AUCUN droit direct sur
la table; il ne peut qu'appeler deux fonctions de lecture. Les comptes sont
créés par l'admin (scripts.create_user). Un tenant suspendu bloque ses comptes.

Revision ID: 0008
Revises: 0007
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            email varchar(255) NOT NULL,
            password_hash text NOT NULL,
            role varchar(20) NOT NULL CHECK (role IN ('admin','accountant')),
            active boolean NOT NULL DEFAULT true,
            -- incrémenter = déconnecter cet utilisateur partout
            session_version integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_users_email_lower CHECK (email = lower(email))
        )
    """)
    op.execute("CREATE UNIQUE INDEX uq_users_email ON users (email)")
    op.execute("CREATE INDEX ix_users_tenant ON users (tenant_id)")
    # init_db.sql accorde SELECT+INSERT par défaut sur toute nouvelle table
    op.execute("REVOKE ALL ON users FROM app_user")

    op.execute("""
        CREATE FUNCTION auth_user_for_email(p_email text)
        RETURNS TABLE (id uuid, tenant_id uuid, password_hash text, role text,
                       active boolean, session_version integer)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
            SELECT u.id, u.tenant_id, u.password_hash, u.role::text,
                   u.active, u.session_version
            FROM users u JOIN tenants t ON t.id = u.tenant_id AND t.status = 'active'
            WHERE u.email = lower(p_email)
        $$
    """)
    op.execute("""
        CREATE FUNCTION auth_user_by_id(p_id uuid)
        RETURNS TABLE (id uuid, tenant_id uuid, email text, role text,
                       active boolean, session_version integer)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
            SELECT u.id, u.tenant_id, u.email::text, u.role::text,
                   u.active, u.session_version
            FROM users u JOIN tenants t ON t.id = u.tenant_id AND t.status = 'active'
            WHERE u.id = p_id
        $$
    """)
    for fn in ("auth_user_for_email(text)", "auth_user_by_id(uuid)"):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO app_user")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS auth_user_by_id(uuid)")
    op.execute("DROP FUNCTION IF EXISTS auth_user_for_email(text)")
    op.execute("DROP TABLE IF EXISTS users")
