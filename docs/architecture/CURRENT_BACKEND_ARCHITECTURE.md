# MerryCircle current backend architecture

This is the current source-based architecture, including Redis cache and rate-limit behavior. It supersedes earlier diagrams that show PostgreSQL-only rate limiting. It describes the checked-out code; hosting/provider settings can differ by environment.

```mermaid
flowchart TB
    Client[React web / admin clients]
    API[FastAPI application\napp/main.py]
    Limits[Request limits middleware\nbody 64 KiB; query 4 KiB; 10 s read]
    Logs[Request ID, safe JSON logs, security headers]
    Routes[Typed API routes\nauth, users, orgs, events, bookings, gifts, media, admin]
    Auth[Auth context\nopaque cookie session, Origin + CSRF, role/object checks]
    Services[Service layer\nproduct workflows and authorization]
    Domain[Domain rules\neligibility, timing, fee rounding, gift pairing]
    DBDep[Request DB dependency\nAsyncSession + transaction commit/rollback]
    PG[(Supabase PostgreSQL\nsource of truth; constraints, indexes, migrations)]
    Rate[Rate limiter\nPostgres fixed-window counter + Redis token bucket]
    Redis[(TLS Redis\npublic discovery cache + atomic token buckets)]
    Cache[Public discovery cache\nfirst cursor page IDs/metadata only]
    Worker[Durable inbox worker\nseparate process or optional supervised API task]
    Jobs[(Postgres jobs/outbox\nleases, dedupe, retries)]
    Notify[(Postgres notifications)]
    Media[Cloudinary signed upload service]

    Client --> Limits --> Logs --> API
    API --> Routes
    Routes --> Auth
    Auth --> Rate
    Rate --> PG
    Rate --> Redis
    Routes --> Services
    Services --> Domain
    Services --> DBDep
    DBDep --> PG
    Services --> Cache
    Cache --> Redis
    Cache --> PG
    DBDep -. successful commit invalidation .-> Redis
    Services --> Jobs
    Jobs --> PG
    Worker --> Jobs
    Worker --> Notify
    Notify --> PG
    Services --> Media
    Media --> Cloudinary[Cloudinary asset storage]
```

## Request and transaction path

1. Middleware rejects oversized/slow request bodies and long query strings before business handlers run. Request logging adds a correlation ID, timing and safe response headers; API responses use `private, no-store`.
2. FastAPI validates Pydantic inputs and dispatches the route. All business routes depend on the shared context, which resolves separate web/admin HttpOnly cookies, checks session state, CSRF and exact allowed Origin for mutations, then applies endpoint authorization and rate limits.
3. Routes call service classes. Services share the request's `AsyncSession` and transaction; reusable rules live in `domain/`. PostgreSQL constraints, row locks and conditional updates protect critical state transitions.
4. The request database dependency commits on success and rolls back on exceptions. Only after a successful commit does a marked mutation invalidate the public cache. Failed/rolled-back mutations do not invalidate it.

## Redis and rate-limit design

- Redis uses a TLS `rediss://` URL, a four-connection bounded pool, 300 ms socket/connect timeouts and a 500 ms operation deadline. Redis exceptions are not logged because provider errors can contain credentials.
- One process-wide circuit bypasses Redis for `cache TTL + 1` seconds after a failure. Public reads fall back to PostgreSQL. Rate limits continue using their PostgreSQL budget; Redis is an additional smoother limiter, not the authority.
- Every protected attempt first atomically increments a PostgreSQL fixed-window row keyed by a digest of the scope. This counter commits in its own transaction so an application-level rejection or later rollback cannot erase the attempt. Old buckets are cleaned in batches (up to 2,000) at most once per minute, with worker maintenance as a second cleanup path.
- If Redis is available, a Lua token bucket uses Redis server time for atomic refill/consume across workers. Limits are checked by both layers. Redis restart/outage cannot reset the PostgreSQL budget; PostgreSQL failure still prevents protected operations from safely proceeding.
- Scopes cover login IP and account+IP+app, registration, session issuance, account/token recovery, user/anonymous mutations, user/anonymous reads, and cover upload/verification. Read budgets are 120/minute anonymous and 300/minute authenticated; general signed-in actions are 60/minute and anonymous session actions 30/minute. Login/registration/recovery have tighter endpoint-specific budgets.
- The rate table stores a hashed scope, time bucket and count, rather than one row per request. It is bounded by cleanup but is not a hard quota under unlimited distinct abusive identities.

## Public discovery cache

- Only first-page cursor-mode discovery without `include_total` is cacheable. Cache keys include the normalized filters, sort, page size and account identity; cache payloads contain event IDs and pagination metadata, not private event projections.
- Defaults are a 30-second TTL, 500-entry LRU and 64 KiB payload limit. Redis Lua atomically reads/writes the entry and maintains the shared LRU; epoch checks reject a late fill that raced with invalidation. In-process generations protect same-process in-flight fills.
- Cache hits still query PostgreSQL using the original eligibility/filter statement. Event views then rebuild seats, prices, permissions and venue projection from live database state. This is a conservative query reduction, not a complete response cache.
- Mutations invalidate broadly after commit. If Redis invalidation fails, the documented worst case is stale discovery membership until TTL expiry; each hit still rechecks current eligible rows. Non-cacheable pages and exact-total requests go to PostgreSQL.
- Private data and responses (venue/private booking details, sessions, invitation details, gift recipient, payment) are not cached. Browser/shared HTTP caching is disabled independently via `Cache-Control: private, no-store`.

## Durable jobs and integrations

Business transactions write notification jobs to PostgreSQL with dedupe keys. The worker claims one available or expired-lease job using `FOR UPDATE SKIP LOCKED`, assigns a 60-second lease, writes the notification with unique dedupe protection and marks the job done. Failures retry with bounded exponential delay and become failed after five attempts. Admin operations expose failed-job state without private payloads. Worker maintenance expires booking holds using the database clock and prunes expired/retained data. The worker can run as `python -m app.worker`; the hosted pilot can optionally supervise it in API lifespan.

Cover images use short-lived signed Cloudinary upload intents and server-side completion verification. The browser uploads bytes directly to Cloudinary; the app does not persist image bytes or expose the Cloudinary API secret. Payment and refund processing are explicit simulations; there is no live payment processor or automated email/SMS provider.

## Main backend stack

- Python 3.12; FastAPI + Uvicorn; Pydantic Settings and schemas.
- SQLAlchemy 2 async ORM with Psycopg 3; Supabase-hosted PostgreSQL; Alembic migrations.
- Redis async client with Lua scripts for bounded cache operations and atomic token buckets.
- Argon2 password hashing; opaque random session/recovery tokens stored as digests.
- Cloudinary signed upload integration.
- pytest, pytest-asyncio, HTTPX and Ruff. OpenAPI is generated from FastAPI and used to generate frontend TypeScript API types.

## Data and business areas

The 23 mapped tables cover user/session/recovery identity; organizer profile, reviews, organizations and memberships; event, venue, invitations/redemptions; bookings, payment attempts/refunds, gift enrollments/assignments and check-ins; notifications/jobs; reports/audit; idempotency and rate-limit buckets.

The API provides public event discovery, account/profile/recovery, organizer onboarding and review, individual and organization hosting, invitations, one-seat booking and simulated checkout/refund, guest lists/check-in/statistics, optional gift exchange, notifications, media upload intents, reporting, admin moderation/operations and health/readiness.

## Limits and operational claims

This is a modular monolith with a separate durable worker, not a microservice fleet. Redis is optional and graceful fallback is implemented. Database remains required. Payments, refunds and organizer review are simulations; email is not verified and no email/SMS delivery is configured. Hosting configuration is prepared, but the Redis implementation notes state that this change was not deployed and that a representative 50-active-user load exercise remains outstanding. Do not state a production scale, SLA, real payment or real identity-verification claim.
