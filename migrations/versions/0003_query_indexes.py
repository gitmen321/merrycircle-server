"""query_indexes"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Performance-only: application correctness still requires schema 0002.
readiness_required = False

INDEXES = [
    ("events_admin_order", "events", "created_at DESC, id"),
    ("events_status_order", "events", "status, created_at DESC, id"),
    ("events_host_order", "events", "owner_id, created_at DESC, id"),
    ("events_organization_order", "events", "organization_id, created_at DESC, id"),
    (
        "events_public_discovery",
        "events",
        "starts_at, id",
        "status='PUBLISHED' AND visibility='PUBLIC' AND suspended=false",
    ),
    (
        "events_public_city",
        "events",
        "lower(city), starts_at, id",
        "status='PUBLISHED' AND visibility='PUBLIC' AND suspended=false",
    ),
    ("bookings_event_state", "bookings", "event_id, state, hold_expires_at"),
    ("bookings_user_order", "bookings", "user_id, created_at DESC, id"),
    ("notifications_user_order", "notifications", "user_id, created_at DESC, id"),
]


def upgrade():
    # Concurrent construction avoids blocking bookings and event edits.
    with op.get_context().autocommit_block():
        for name, table, columns, *predicate in INDEXES:
            where = f" WHERE {predicate[0]}" if predicate else ""
            op.execute(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON merrycircle.{table} ({columns}){where}"
            )


def downgrade():
    with op.get_context().autocommit_block():
        for name, *_ in reversed(INDEXES):
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS merrycircle.{name}")
