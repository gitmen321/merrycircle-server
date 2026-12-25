"""Align ordered indexes with keyset tuples and hot administrative lists."""

from alembic import op
from sqlalchemy import text

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None
readiness_required = False

REPLACEMENTS = [
    ("events_admin_order", "events", "created_at, id", "created_at DESC, id"),
    ("events_status_order", "events", "status, created_at, id", "status, created_at DESC, id"),
    ("events_host_order", "events", "owner_id, created_at, id", "owner_id, created_at DESC, id"),
    (
        "events_organization_order",
        "events",
        "organization_id, created_at, id",
        "organization_id, created_at DESC, id",
    ),
    ("bookings_user_order", "bookings", "user_id, created_at, id", "user_id, created_at DESC, id"),
    ("notifications_user_order", "notifications", "user_id, created_at, id", "user_id, created_at DESC, id"),
]
ADDITIONS = [
    ("users_admin_order", "users", "created_at, id"),
    ("bookings_admin_order", "bookings", "created_at, id"),
    ("reviews_state_order", "organizer_reviews", "state, created_at, id"),
]


def replace(name, table, columns):
    temporary = name + "_v4"
    validity = text(
        "SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='merrycircle' AND c.relname=:name"
    )
    online = not op.get_context().as_sql
    if online and op.get_bind().scalar(validity, {"name": temporary}) is False:
        op.execute(f"DROP INDEX CONCURRENTLY merrycircle.{temporary}")
    op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {temporary} ON merrycircle.{table} ({columns})")
    if online and op.get_bind().scalar(validity, {"name": temporary}) is not True:
        raise RuntimeError("Replacement index is not valid; the original index has been retained")
    op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS merrycircle.{name}")
    op.execute(f"ALTER INDEX merrycircle.{temporary} RENAME TO {name}")


def upgrade():
    with op.get_context().autocommit_block():
        for name, table, columns, _ in REPLACEMENTS:
            replace(name, table, columns)
        for name, table, columns in ADDITIONS:
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON merrycircle.{table} ({columns})")
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS bookings_attendee_order ON merrycircle.bookings (event_id, created_at, id) WHERE state='CONFIRMED'"
        )


def downgrade():
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS merrycircle.bookings_attendee_order")
        for name, *_ in reversed(ADDITIONS):
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS merrycircle.{name}")
        for name, table, _, previous in reversed(REPLACEMENTS):
            replace(name, table, previous)
