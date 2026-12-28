"""User-only Google identities and short-lived session-bound login challenges."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema="merrycircle",
    )
    op.alter_column("users", "password_hash", nullable=True, schema="merrycircle")
    op.create_check_constraint(
        "admin_password_required", "users", "NOT is_admin OR password_hash IS NOT NULL", schema="merrycircle"
    )
    for name, kind in (
        ("google_nonce_hash", sa.String(64)),
        ("google_nonce_expires_at", sa.DateTime(timezone=True)),
        ("google_nonce_purpose", sa.String(12)),
    ):
        op.add_column("sessions", sa.Column(name, kind, nullable=True), schema="merrycircle")
    op.create_table(
        "google_identities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("merrycircle.users.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column("subject", sa.String(255), nullable=False, unique=True),
        schema="merrycircle",
    )
    op.execute("""CREATE FUNCTION merrycircle.enforce_google_user() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM merrycircle.users WHERE id=NEW.user_id AND is_admin=false) THEN
        RAISE EXCEPTION 'Google identity requires a user account';
      END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER enforce_google_user BEFORE INSERT OR UPDATE ON merrycircle.google_identities FOR EACH ROW EXECUTE FUNCTION merrycircle.enforce_google_user()"
    )
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='merrycircle_runtime') THEN
      GRANT SELECT,INSERT,UPDATE,DELETE ON merrycircle.google_identities TO merrycircle_runtime;
    END IF; END $$""")


def downgrade():
    raise RuntimeError(
        "Google-only users cannot be downgraded to password-required accounts; use a reviewed restore procedure"
    )
