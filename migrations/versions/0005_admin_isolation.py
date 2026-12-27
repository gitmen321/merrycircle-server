"""Independent account realms, singleton administrator and required MFA."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    # Never choose an administrator or merge identities during a migration.
    op.execute("""DO $$ BEGIN
      IF (SELECT count(*) FROM merrycircle.users WHERE is_admin) > 1 THEN
        RAISE EXCEPTION 'Multiple administrators: run auth-preflight and resolve explicitly before migration';
      END IF;
      IF EXISTS (SELECT 1 FROM merrycircle.users GROUP BY is_admin, lower(email) HAVING count(*) > 1) THEN
        RAISE EXCEPTION 'Duplicate normalized account emails: resolve explicitly before migration';
      END IF;
    END $$""")
    op.execute("UPDATE merrycircle.users SET email=lower(email)")
    op.drop_constraint("uq_users_email", "users", schema="merrycircle", type_="unique")
    op.execute("CREATE UNIQUE INDEX users_realm_email ON merrycircle.users (is_admin, lower(email))")
    op.execute("CREATE UNIQUE INDEX one_administrator ON merrycircle.users (is_admin) WHERE is_admin=true")
    for column in ("admin_mfa_secret", "admin_mfa_pending_secret"):
        op.add_column("users", sa.Column(column, sa.Text(), nullable=True), schema="merrycircle")
    op.add_column(
        "users",
        sa.Column("admin_mfa_last_step", sa.Integer(), nullable=False, server_default="-1"),
        schema="merrycircle",
    )
    op.add_column(
        "users",
        sa.Column("admin_mfa_version", sa.Integer(), nullable=False, server_default="0"),
        schema="merrycircle",
    )
    op.add_column("sessions", sa.Column("mfa_version", sa.Integer(), nullable=True), schema="merrycircle")
    op.create_table(
        "admin_recovery_codes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("merrycircle.users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        schema="merrycircle",
    )
    op.create_index(
        "ix_admin_recovery_codes_user_id", "admin_recovery_codes", ["user_id"], schema="merrycircle"
    )
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='merrycircle_runtime') THEN
      GRANT SELECT,INSERT,UPDATE,DELETE ON merrycircle.admin_recovery_codes TO merrycircle_runtime;
    END IF; END $$""")
    op.execute(
        "UPDATE merrycircle.sessions SET revoked=true WHERE kind='admin' OR user_id IN (SELECT id FROM merrycircle.users WHERE is_admin)"
    )
    op.execute(
        "UPDATE merrycircle.recovery_tokens SET used=true WHERE user_id IN (SELECT id FROM merrycircle.users WHERE is_admin)"
    )
    # Also fail closed while an older API process is being replaced: it cannot
    # mint a password-only admin session or relabel an admin as a web user.
    op.execute("""CREATE FUNCTION merrycircle.enforce_session_realm() RETURNS trigger
    LANGUAGE plpgsql AS $$ DECLARE account merrycircle.users%ROWTYPE; BEGIN
      IF NEW.kind NOT IN ('web','admin') THEN RAISE EXCEPTION 'Invalid session realm'; END IF;
      IF NEW.revoked THEN RETURN NEW; END IF;
      IF NEW.user_id IS NULL THEN
        IF NEW.mfa_version IS NOT NULL THEN RAISE EXCEPTION 'Invalid anonymous session'; END IF;
        RETURN NEW;
      END IF;
      SELECT * INTO account FROM merrycircle.users WHERE id=NEW.user_id;
      IF NOT FOUND OR account.suspended THEN RAISE EXCEPTION 'Account unavailable'; END IF;
      IF account.is_admin THEN
        IF NEW.kind <> 'admin' OR NEW.mfa_version IS NULL OR NEW.mfa_version <> account.admin_mfa_version
          OR account.admin_mfa_secret IS NULL OR account.admin_mfa_last_step < 0
        THEN RAISE EXCEPTION 'Administrator MFA session required'; END IF;
      ELSIF NEW.kind <> 'web' OR NEW.mfa_version IS NOT NULL THEN
        RAISE EXCEPTION 'User session required';
      END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER enforce_session_realm BEFORE INSERT OR UPDATE ON merrycircle.sessions FOR EACH ROW EXECUTE FUNCTION merrycircle.enforce_session_realm()"
    )


def downgrade():
    # A downgrade would reactivate the old password-only boundary and cannot
    # represent independent same-email accounts. Require an explicit restore plan.
    raise RuntimeError("Security migration is forward-only; restore through a reviewed backup procedure")
