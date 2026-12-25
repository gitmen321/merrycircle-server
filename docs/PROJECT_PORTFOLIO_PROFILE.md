# MerryCircle — portfolio and resume notes

## One-line description

MerryCircle is a mobile-first platform for discovering and hosting small in-person gatherings, booking a seat, and optionally participating in a private gift exchange. It is a full-stack pilot with a custom Python API, two React applications, and a transactional PostgreSQL backend.

## What problem it solves

People who want to attend local gatherings need a way to find suitable events and understand the experience, price and arrival details. Hosts need tools to publish events, manage capacity and invitations, review attendees and check guests in. Platform administrators need organizer review, moderation and operational visibility. MerryCircle supports these flows in one product while keeping private venue and gift-exchange information behind server-side authorization.

## Product capabilities

- Public discovery with city, category, theme, price, gift and date filters; cursor navigation supports growing lists.
- Account registration/login, profile updates, recovery flow, separate participant/admin sessions and organizer onboarding/review.
- Individual and organization hosting: draft/edit/publish/cancel events, manage organization membership, invitations, capacity and guest lists.
- One-seat booking with temporary holds, simulated checkout/refunds, cancellation, event statistics and manual check-in.
- Optional gift exchange enrollment, organizer-triggered draw, private on-demand recipient reveal and withdrawal rules.
- Notifications/inbox, reports, administration/moderation, audit trail and signed cover-image upload flow.

## Backend stack and structure

- **Language/runtime:** Python 3.12, async FastAPI/Uvicorn.
- **API/data validation:** Pydantic request and response schemas; generated OpenAPI contract.
- **Persistence:** SQLAlchemy 2 async ORM + Psycopg 3; Supabase PostgreSQL over TLS; Alembic schema/index migrations. PostgreSQL is the source of truth.
- **Cache and throttling:** optional TLS Redis via async client and Lua; PostgreSQL rate-budget fallback/authority.
- **Security/integrations:** Argon2id password hashing, hashed opaque session tokens, HttpOnly cookies, CSRF/origin checks, Cloudinary signed upload intents.
- **Architecture:** modular monolith organized into routes, service classes, domain rules, authentication, database, middleware, background jobs and operator commands. One transaction/session per request; a worker handles durable notification jobs.

## Backend engineering work worth highlighting

### Transactional correctness and concurrency

- Booking availability is recalculated under an event-row lock using the database clock; confirmed bookings and still-live holds occupy capacity. This prevents overselling when callers race for the last seat.
- Related capacity-changing flows serialize consistently. Tests exercise booking/checkout/cancellation, event cancellation, capacity reduction, hold expiry, invitation redemption, gift draw/withdrawal, check-in and versioned event editing races.
- Database constraints and ordered row locking complement application checks. External network calls are kept out of critical database locks.
- Payment amounts are snapshotted in integer minor currency units (paise); the current checkout/refund outcomes are simulated.

### Idempotency

- Mutating operations accept an idempotency key. A durable record is scoped to actor and operation and stores a digest of the key plus a canonical request fingerprint.
- Repeated same-key/same-payload requests serialize and replay the committed outcome; same-key/different-payload requests fail with a conflict. Authorization is rechecked on replay.
- The idempotency record and business write/outbox job commit together. This protects clients retrying after a lost response without duplicating bookings, payment attempts, refunds or notifications. Records expire after seven days; ordinary state constraints still apply afterward.

### Updated cache and rate limiting

- Redis discovery cache is narrow: only first cursor page IDs and pagination metadata are stored, with 30-second default TTL, 500-entry bounded LRU and a 64 KiB payload cap. Live PostgreSQL eligibility/filter checks and projections still run on hits, keeping seat counts and private projections fresh.
- A Redis epoch plus same-process generation prevents stale in-flight fills from undoing cache invalidation. Cache invalidation runs only after a successful mutation commit; rollback keeps existing entries intact.
- Redis Lua implements a server-clock token bucket for smooth, atomic rate limiting across processes. PostgreSQL fixed-window counters are checked first and commit independently, so Redis outage/restart cannot reset the authoritative budget.
- Redis has TLS-only config, bounded connections and short deadlines. A circuit bypasses Redis after failure; discovery falls back to PostgreSQL, and rate limiting retains its PostgreSQL layer. Private API responses always use `private, no-store`.
- Hashed counter scopes avoid storing raw identities in the rate bucket table. Cleanup is batched and periodic; it is not a hard database quota against unlimited distinct identities.

### Security and privacy

- Participant and admin cookie namespaces are separate; a request header does not grant admin. Admin authorization checks both stored privilege and admin session kind.
- Random opaque session/recovery tokens are stored as hashes. Participant sessions have seven-day absolute lifetime; admin sessions have eight-hour absolute lifetime and 30-minute idle expiry.
- Mutations require exact allowed Origin and CSRF token. Authorization checks are scoped to the relevant account, event, booking, invitation or organization membership.
- Pydantic inputs reject privilege mass assignment. Response schemas and service projections limit private venue, gift recipient and admin data. Gift reveal is requested on demand and not persisted in browser/shared cache.
- Request buffering limits body size to 64 KiB, query strings to 4 KiB and body read duration to 10 seconds. Password hashing has bounded worker slots and a queue timeout.
- Structured logging allowlists fields and redacts bodies, credentials, query values, contact details and private gift data. Slow database operations are logged by safe operation name and duration.

### Query and job design

- Cursor/keyset pagination avoids deep OFFSET scans and binds cursors to their scope, actor and filters. Exact totals are opt-in. Ordered indexes support high-traffic lists; migration 0004 builds replacement indexes concurrently.
- List projections batch related rows to reduce N+1 query patterns. The documented booking projection reduced a 20-booking view to at most 12 queries.
- Durable PostgreSQL jobs use dedupe keys, `SKIP LOCKED` claiming, 60-second leases, retry backoff and a five-attempt failure ceiling. Expired worker leases can be reclaimed. Maintenance expires holds and prunes retained data.

## Frontend overview

- **Stack:** React 19, TypeScript 5.9, Vite 8, React Router 7, TanStack Query 5, Tailwind CSS 4, shared UI package and generated OpenAPI TypeScript types.
- **Apps:** mobile-first guest/organizer web app and a separate admin app, plus shared account/session primitives, UI tokens/components and API client.
- **Experience:** discovery, event detail, host dashboard/event wizard, booking, gift exchange, inbox, admin review/operations and PWA install/offline shell. Responsive, keyboard/focus, reduced-motion and zoom behaviors are represented in tests/docs.
- **Testing/build:** Vitest + React Testing Library; Playwright suites for web journeys, admin and mobile/PWA; separate production bundles and a hosting package.

## Testing and evidence recorded in the project

The latest Redis implementation verification note is dated **2026-12-25**:

- 92 unit/static tests passed.
- 46 cloud integration tests passed against the isolated Supabase `merrycircle_test` schema; one optional live Cloudinary test was skipped.
- An opt-in live Redis test checked TTL expiry, LRU eviction, concurrent token consumption and stale-fill rejection; test keys were isolated and deleted without a global flush.
- Cache integration tests checked live eligibility/seat projections on cache hits; outage tests verified successful booking and continued PostgreSQL rate enforcement with Redis unavailable.
- Existing cloud tests cover security boundaries, idempotency, worker recovery, bookings/refunds, invitations, gifts, moderation, pagination and query plans.
- Separate earlier Part 2 evidence records frontend typechecking, 13 unit tests, 14 admin browser tests and 29 mobile/PWA scenarios passing. Treat this as the recorded Part 2 run, not as a claim that those exact commands were rerun with the latest Redis change.
- Recorded read-only load sample: 12 public discovery requests at concurrency 3, 0 errors, 2.09 requests/second, median 1,019 ms and p95 2,320 ms against a small free-tier cloud database. It is a smoke sample, not capacity evidence.

No tests were run while preparing this profile. The figures above are taken from committed project verification notes, not freshly reproduced in this inspection.

## Claims and limits to state clearly

- The backend is a **modular monolith**, with a durable background worker, not microservices.
- PostgreSQL is required. Redis is optional and improves shared caching/rate smoothing; fallback behavior is implemented.
- Payments/refunds and organizer verification/review are simulations. There is no real payment collection, KYC or email/SMS delivery.
- Hosting configs and acceptance guides exist, but the Redis verification notes say the Redis work was not deployed. A representative 50-active-user exercise remains outstanding.
- The recorded query and load numbers are bounded measurements in a test/development environment, not an SLA or production-scale guarantee.

## Resume bullet options

**Backend-focused**

> Built a Python 3.12/FastAPI event-organizing backend on async SQLAlchemy and Supabase PostgreSQL, implementing transactional seat holds, idempotent booking retries, row-lock-based race protection, and durable notification jobs.

> Added a bounded Redis discovery cache and Lua token-bucket limiter with PostgreSQL-authoritative rate budgets, commit-aware invalidation, stale-fill protection, and circuit-breaker fallback to preserve API availability during Redis outages.

> Hardened session-based APIs with Argon2id, hashed opaque tokens, separate admin sessions, CSRF/origin checks, scoped authorization, request limits and redacted structured logs; validated behavior with isolated cloud integration and concurrency tests.

**Full-stack**

> Delivered MerryCircle, a mobile-first event discovery and hosting platform, with separate React/TypeScript guest-organizer and admin apps backed by a custom FastAPI/PostgreSQL API and generated OpenAPI client types.

## Portfolio project card

**MerryCircle — Social Gathering Organizer**  
Discover local events, host gatherings, manage bookings and run optional private gift exchanges. Built with React/TypeScript, FastAPI, PostgreSQL, Redis and Cloudinary. Backend highlights: race-safe capacity management, idempotent mutations, cursor pagination, durable worker jobs, scoped security, bounded caching and layered rate limiting. Payments and organizer review are demo simulations.
