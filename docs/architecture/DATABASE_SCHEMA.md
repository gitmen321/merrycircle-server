# Database schema

UUID primary keys; timezone-aware timestamps; explicit checks and foreign keys. See the model metadata and initial Alembic revision for executable columns and constraints. No automatic create_all on API startup.

Users/sessions/recovery: normalized unique email, hash, attestation, admin/suspension; opaque hashed sessions and recovery tokens. Organizer profiles/review snapshots retain decisions. Organizations/memberships enforce unique user membership and owner protection.

Events contain owner/org, lifecycle/suspension, capacity, price, deadlines, IANA timezone, theme, cover/focal point and version. Venue fields are event-specific snapshots and serialized by permission. Bookings are historical attempts and include holds/quotes/display references. Payments/refunds preserve simulated finance history.

Enrollments and assignments use event-scoped composite keys; unique giver and recipient, no self-assignment. Check-in unique per booking. Jobs, notifications, reports, audit, idempotency and rate buckets support actual workflows.

Partial unique active booking index covers HELD/CONFIRMED; expire old held rows before replacement. Never use now() in a partial unique predicate. Index actual list/claim/filter paths and FKs.

![Relationships](images/02-database.png)
