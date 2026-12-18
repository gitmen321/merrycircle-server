# Architecture

Modular monolith: identity, organizations/reviews, events/invitations, bookings/payments, gifts, attendance, notifications/jobs, moderation/metrics/audit. Routes validate input and call services; services enforce authorization and own transactions. Separate AsyncSession per request/task.

Two React/Vite apps and shared UI/API-client packages. Local Vite proxies /api; future one HTTPS origin serves /, /admin, /api. No Supabase browser client or database credentials in JavaScript.

Supabase session pooler supports IPv4, TLS required. Small runtime pools; separate migration role; private merrycircle schema; revoke PUBLIC/anon/authenticated. Alembic is authoritative. Dedicated free cloud test database required. Never reset tester databases.

Worker is a separate explicit Python process, not an API startup scheduler. PostgreSQL claiming, leases, bounded retries, dedupe and failed-job visibility.

![System](images/01-system.png)
![Ownership](images/03-ownership.png)
![Theme persistence](images/11-theme-draft.png)
