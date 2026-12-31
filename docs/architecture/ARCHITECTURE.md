# Architecture

Modular monolith: identity, organizations/reviews, events/invitations, bookings/payments, gifts, attendance, notifications/jobs, moderation/metrics/audit. Routes declare typed APIs and delegate to controllers; controllers adapt HTTP/cookies and request policies; services enforce authorization/business rules; repositories execute queries and locks in the request transaction. The database dependency owns request commit/rollback. Separate AsyncSession per request/task.

Source is organized into routes/, controllers/, services/, repositories/, policies/, integrations/, auth/, database/, schemas/, domain/, core/, middleware/, jobs/ and commands/ under app/. Service classes use the request's existing transaction; database/connection.py owns the dependency transaction boundary. app/main.py only assembles the application. See [the full file map and dependency explanation](../BACKEND_GUIDE.md).

Two React/Vite apps share UI/API-client packages and a repository, but deploy to independent Vercel projects. Each project packages only its selected app and proxies its own `/api`; the public project blocks admin paths, while the admin project forwards only admin APIs. User Google login creates the same custom seven-day opaque session; administrators retain independent passwords, TOTP MFA and their own cookies. No Supabase browser client or database credentials exist in JavaScript.

Supabase PostgreSQL requires TLS; connection/pooler choice depends on the deployment network. Small runtime pools, a separate migration role, and private merrycircle schema keep database access limited. Alembic is authoritative; current head is 0006. Tests use the fixed, isolated merrycircle_test schema with explicit confirmation; application tables are never reset. Do not run two cloud test suites against the same test schema concurrently. See [the stack and operations guide](../STACK_AND_OPERATIONS.md) for another hosted PostgreSQL provider.

The durable worker uses PostgreSQL jobs, claiming, leases, bounded retries, deduplication and failed-job visibility. Locally it is an explicit Python process. Redis serves conservative discovery caching and additional token buckets; PostgreSQL remains authoritative when Redis is unavailable. Cloudinary stores cover images and serves optimized delivery; the backend authorizes and verifies device uploads. Payments remain simulated and automated email is not configured.

Render Free pilot exception: RUN_WORKER_IN_API=true starts the same durable worker as a supervised lifespan task in a single API process, with configurable polling and graceful cancellation. It is off by default. Free-service sleep pauses job execution; database-time booking expiry is still enforced in transactions. There is no paid worker or always-on delivery guarantee. See docs/HOSTING_RENDER_VERCEL.md.

![System](images/01-system.png)
[Editable system source](mermaid/01-system.mmd) · [Full-size SVG](images/01-system.svg) · [Backend detail](CURRENT_BACKEND_ARCHITECTURE.md)
![Ownership](images/03-ownership.png)
![Theme persistence](images/11-theme-draft.png)
