"""C1: reminder drafts (create / edit / approve) — NO sending

Pas de statut 'sent' ici, volontairement: C2 l'ajoutera par une migration explicite.

Revision ID: 0009
Revises: 0008
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TENANT_EQ = "nullif(current_setting('app.current_tenant', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE reminder_drafts (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            invoice_id uuid NOT NULL,
            channel varchar(10) NOT NULL CHECK (channel IN ('email','sms','portal')),
            language varchar(10) NOT NULL CHECK (language IN ('fr','en','ar','darija')),
            status varchar(10) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved')),
            current_version integer NOT NULL DEFAULT 1 CHECK (current_version >= 1),
            approved_version integer,
            approved_by varchar(100),
            approved_at timestamptz,
            created_by varchar(100) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_rdraft_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT fk_rdraft_invoice FOREIGN KEY (tenant_id, invoice_id)
                REFERENCES invoices (tenant_id, id),
            -- approuvé => approuvé SUR LA VERSION COURANTE, par quelqu'un, à une date
            CONSTRAINT ck_rdraft_approval CHECK (
                (status = 'draft' AND approved_version IS NULL AND approved_by IS NULL AND approved_at IS NULL)
                OR
                (status = 'approved' AND approved_version = current_version
                 AND approved_by IS NOT NULL AND approved_at IS NOT NULL)
            )
        )
    """)
    op.execute("CREATE INDEX ix_rdraft_tenant ON reminder_drafts (tenant_id)")
    op.execute("CREATE INDEX ix_rdraft_invoice ON reminder_drafts (invoice_id)")

    # Journal append-only: contenu de chaque version + décisions
    op.execute("""
        CREATE TABLE reminder_draft_events (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id),
            draft_id uuid NOT NULL,
            event varchar(20) NOT NULL
                CHECK (event IN ('created','edited','approved','approval_revoked')),
            version integer NOT NULL,
            subject text,
            body text,
            actor varchar(100) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT fk_revent_draft FOREIGN KEY (tenant_id, draft_id)
                REFERENCES reminder_drafts (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_revent_draft ON reminder_draft_events (draft_id, created_at)")
    # une seule version de contenu par numéro
    op.execute("""
        CREATE UNIQUE INDEX uq_revent_content ON reminder_draft_events (draft_id, version)
        WHERE event IN ('created','edited')
    """)

    for t in ("reminder_drafts", "reminder_draft_events"):
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY tenant_isolation ON {t}
            USING (tenant_id = {TENANT_EQ}) WITH CHECK (tenant_id = {TENANT_EQ})
        """)
    op.execute("GRANT SELECT, INSERT, UPDATE ON reminder_drafts TO app_user")
    op.execute("REVOKE DELETE, TRUNCATE ON reminder_drafts FROM app_user")
    op.execute("GRANT SELECT, INSERT ON reminder_draft_events TO app_user")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON reminder_draft_events FROM app_user")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reminder_draft_events")
    op.execute("DROP TABLE IF EXISTS reminder_drafts")
