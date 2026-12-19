"""Initial MerryCircle schema. Fresh project only; never reset an existing application schema."""

import json
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    source = Path(__file__).resolve().parents[1] / "initial_schema.json"
    for statement in json.loads(source.read_text(encoding="utf-8")):
        op.execute(statement)
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA merrycircle FROM PUBLIC")
    # Supabase roles may not exist on a disposable cloud test database.
    op.execute("""DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
        REVOKE ALL ON ALL TABLES IN SCHEMA merrycircle FROM anon, authenticated;
      END IF;
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='merrycircle_runtime') THEN
        GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA merrycircle TO merrycircle_runtime;
        REVOKE UPDATE,DELETE ON merrycircle.audit_records FROM merrycircle_runtime;
      END IF;
    END $$""")


def downgrade():
    raise RuntimeError(
        "Initial schema downgrade is intentionally disabled; restore a reviewed backup instead."
    )
