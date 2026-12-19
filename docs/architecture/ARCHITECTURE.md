# Architecture

Modular monolith: identity, organizations/reviews, events/invitations, bookings/payments, gifts, attendance, notifications/jobs, moderation/metrics/audit. Routes validate input and call services; services enforce authorization and own transactions. Separate AsyncSession per request/task.

Two React/Vite apps and shared UI/API-client packages. Local Vite proxies /api; future one HTTPS origin serves /, /admin, /api. No Supabase browser client or database credentials in JavaScript.

Supabase PostgreSQL requires TLS. This machine uses the working direct IPv6 connection; an IPv4-only network needs the actual session-pooler URL from Supabase. Small runtime pools; separate migration role; private merrycircle schema; revoke PUBLIC/anon/authenticated. Alembic is authoritative. Tests use the fixed, isolated merrycircle_test schema in the development project with explicit confirmation; application tables are never reset. This avoids a second paid project. Do not run two test suites against the same test schema concurrently.

Worker is a separate explicit Python process, not an API startup scheduler. PostgreSQL claiming, leases, bounded retries, dedupe and failed-job visibility.

![System](images/01-system.png)
![Ownership](images/03-ownership.png)
![Theme persistence](images/11-theme-draft.png)
