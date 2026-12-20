"""cover_assets"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "events",
        "cover_asset_id",
        schema="merrycircle",
        existing_type=sa.String(16),
        type_=sa.String(64),
        existing_nullable=False,
    )
    op.create_table(
        "cover_assets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("merrycircle.users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("merrycircle.events.id", ondelete="RESTRICT")),
        sa.Column("public_id", sa.String(200), nullable=False, unique=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider_version", sa.Integer()),
        sa.Column("width", sa.Integer()),
        sa.Column("height", sa.Integer()),
        sa.Column("bytes", sa.Integer()),
        sa.Column("format", sa.String(12)),
        sa.CheckConstraint("state IN ('PENDING','READY')", name="state"),
        schema="merrycircle",
    )
    op.create_index("ix_cover_assets_owner_id", "cover_assets", ["owner_id"], schema="merrycircle")
    op.create_index("ix_cover_assets_event_id", "cover_assets", ["event_id"], schema="merrycircle")
    op.execute("ALTER TABLE merrycircle.cover_assets ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON merrycircle.cover_assets FROM PUBLIC")
    # This private schema is accessed only by the custom API's restricted role.
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
        REVOKE ALL ON merrycircle.cover_assets FROM anon, authenticated;
      END IF;
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='merrycircle_runtime') THEN
        GRANT SELECT,INSERT,UPDATE,DELETE ON merrycircle.cover_assets TO merrycircle_runtime;
        CREATE POLICY api_runtime ON merrycircle.cover_assets TO merrycircle_runtime USING (true) WITH CHECK (true);
      END IF;
    END $$""")


def downgrade():
    raise RuntimeError("Cover assets may be attached to existing events. Use a reviewed forward migration.")
