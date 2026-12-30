# Understanding the MerryCircle backend

Current source map reviewed on 2026-12-30, including Google user login, admin MFA, Cloudinary, Redis and the durable worker. This documentation update changes no application behavior or database data.

For every API method/path, handler, service method, access dependency and response model, open the [complete endpoint map](ENDPOINT_MAP.md). It covers all 64 definitions and is checked against the committed OpenAPI contract. For dependency versions and commands, see [the stack and operations guide](STACK_AND_OPERATIONS.md).

## Route, controller, service and repository responsibilities

There is no `controllers/` or `repositories/` directory. FastAPI functions in `routes/` act as HTTP controllers: declare the method/path, parse typed input, inject the database/context, call a service, and return its result. Classes in `services/` implement workflows and most SQLAlchemy queries directly. This is a modular monolith with a service layer, not a strict controller/service/repository implementation.

`database/connection.py` supplies the shared transaction and pools; `database/models.py` supplies ORM tables, not a repository API. Services, authorization helpers, workers and the rate limiter use those sessions. The readiness handler makes a small direct SQL check; configuration handlers can return settings without a service class. Introducing repository classes would be a future refactor, not something this guide claims already exists.

## Start with these five files

1. `app/main.py`: creates the FastAPI app and connects its parts.
2. `app/routes/auth.py`: shows which URLs handle sign-in and registration.
3. `app/services/auth.py`: contains the actual sign-in and registration actions.
4. `app/auth/dependencies.py`: checks who is making a request and whether it is allowed.
5. `app/database/connection.py`: opens the database session and transaction.

For current user sign-in, also read `routes/google_auth.py`, `services/google_auth.py` and `auth/google.py`. Email/password APIs remain implemented even though the public frontend currently hides their forms. There is no Supabase SDK call: SQLAlchemy calls Psycopg, which connects to Supabase-hosted PostgreSQL using `DATABASE_URL`.

For example, `POST /api/v1/auth/login` enters the route in routes/auth.py. It calls `AuthService.login()` in services/auth.py. That method looks up the account, checks its password, applies rate limits and creates a session cookie through auth/sessions.py. The route returns the result. No SQL query or password check lives in the route function.

## Project tree and each file's job

```text
server/
|-- app/
|   |-- __init__.py                 Python package marker
|   |-- main.py                     Connect routes, middleware, errors and lifecycle
|   |-- cli.py                      Stable entrypoint: python -m app.cli
|   |-- worker.py                   Stable entrypoint: python -m app.worker
|   |
|   |-- auth/                       Low-level authentication and access checks
|   |   |-- accounts.py             Account/email locks and separate-realm password checks
|   |   |-- google.py               Official Google ID-token verifier; cached public keys
|   |   |-- mfa.py                  Admin TOTP checks, encrypted secrets, replay protection
|   |   |-- passwords.py            Argon2 password hashing/checking; token digests
|   |   |-- sessions.py             Create/rotate sessions; set separate web/admin cookies
|   |   `-- dependencies.py         Current identity, session expiry, CSRF and admin checks
|   |
|   |-- routes/                     HTTP paths, typed inputs and service calls
|   |   |-- router.py               Collect all route groups in one place
|   |   |-- auth.py                 Sign-in, registration, logout, recovery and session
|   |   |-- google_auth.py          Google config, nonce challenge, login, status and linking
|   |   |-- users.py                Read/update your own account profile
|   |   |-- organizers.py           Host profile/review, manage events, invitations,
|   |   |                          guest lists, draw, cancellation, check-in and stats
|   |   |-- organizations.py        Organization details and membership endpoints
|   |   |-- events.py               Guest discovery, event details and event reports
|   |   |-- invitations.py          Invitation context and redemption for guests
|   |   |-- media.py                Signed cover-upload intent and completion endpoints
|   |   |-- bookings.py             My bookings, reserve, demo checkout and cancellation
|   |   |-- gifts.py                Join/leave gifts, exchange status, reveal and withdraw
|   |   |-- notifications.py        Read inbox and mark notifications read
|   |   |-- admin.py                Platform review, moderation, reports, audit and metrics
|   |   `-- health.py               Liveness and database readiness for hosting
|   |
|   |-- services/                   Existing business actions, organized into classes
|   |   |-- base.py                 Shared request database session and identity
|   |   |-- auth.py                 AuthService: register, sign in/out and recover
|   |   |-- google_auth.py          GoogleAuthService: user signup/login, linking and nonce
|   |   |-- media.py                MediaService: cover intents, validation and completion
|   |   |-- cloudinary.py           Cloudinary signatures, HTTPS calls and asset checks
|   |   |-- users.py                UsersService: account profile actions
|   |   |-- organizers.py           OrganizersService: host profile and review submission
|   |   |-- organizations.py        OrganizationsService: teams, owners and memberships
|   |   |-- events.py               EventsService: discover, draft, edit, publish and report
|   |   |-- invitations.py          InvitationsService: create/revoke/redeem invitation links
|   |   |-- bookings.py             BookingsService: holds, checkout, refunds, guests,
|   |   |                          event cancellation, check-in and event statistics
|   |   |-- gifts.py                GiftsService: opt-in, draw once, reveal and withdraw
|   |   |-- notifications.py        NotificationsService: inbox queries and read state
|   |   |-- admin.py                AdminService: review decisions and platform operations
|   |   |-- identity_helpers.py     Safe profile outputs and organization access helpers
|   |   |-- shared.py               Shared event authorization, private-field outputs,
|   |   |                          hold expiry, retry protection and notification outbox
|   |   `-- metrics.py              Calculate real aggregate counts and simulated totals
|   |
|   |-- database/
|   |   |-- connection.py           SQLAlchemy pools, per-request transaction, database clock
|   |   |-- models.py               ORM database tables, indexes, checks and foreign keys
|   |   `-- pagination.py           Scoped cursor encoding/validation and keyset queries
|   |
|   |-- schemas/
|   |   |-- api.py                  Main Pydantic request/response shapes and validation
|   |   |-- google_auth.py          Google request and response shapes
|   |   `-- media.py                Cover-upload request and response shapes
|   |
|   |-- domain/
|   |   |-- rules.py                Event timing/eligibility, fee rounding and gift pairing
|   |   `-- payments.py             Demo payment interface, outcomes and simulator
|   |
|   |-- core/
|   |   |-- config.py               Load .env/environment values and validate settings
|   |   |-- errors.py               Business exception and require() guard
|   |   |-- error_handlers.py       Turn exceptions into safe development/production JSON
|   |   |-- rate_limit.py           PostgreSQL budgets plus Redis atomic token buckets
|   |   |-- redis_cache.py          TLS Redis client, cache TTL/LRU, epochs and fallback
|   |   |-- client_identity.py      Trusted-proxy-aware client IP identity
|   |   |-- debug.py                Development-only diagnostics, separate from safe logs
|   |   `-- observability.py        Safe JSON logging, rotation/stdout and slow-query timing
|   |
|   |-- middleware/
|   |   |-- request_limits.py       Body/query-size and request-read-time limits
|   |   |-- request_logging.py      Request IDs, request timing, unexpected-error logging,
|   |   |                          safe response and security headers
|   |   `-- cache.py                Apply private, no-store API response policy
|   |
|   |-- jobs/
|   |   |-- lifecycle.py            Optional hosted worker startup/shutdown with the API
|   |   `-- worker.py               Durable inbox jobs, leases, retries, expiry and cleanup
|   |
|   `-- commands/
|       |-- admin_security.py       Operator admin provision, MFA enrollment and reset
|       |-- cli.py                  Operator actions: seed, reset-demo, recover, make-admin
|       `-- demo.py                 Guarded development-only demo batch/reset helpers
|
|-- migrations/
|   |-- env.py                      Connect Alembic and register the model metadata
|   |-- initial_schema.json         Frozen SQL for the initial schema
|   `-- versions/0001_initial.py    Apply/remove the initial versioned schema
|
|-- tests/
|   |-- conftest.py                 Fixtures, isolated cloud test schema and test identities
|   |-- test_api_static.py          Health, contract, safe errors/logs and hosted lifecycle
|   |-- test_domain.py              Business rules, configuration and input checks
|   `-- test_cloud.py               Real database auth, permissions, races and workflows
|
|-- scripts/
|   |-- export-openapi.py           Export API contract; preserve ordering if unchanged
|   |-- load-test.py                Small read-only discovery workload and evidence output
|   |-- build-guides.py             Create/render workflow and hosting PDFs
|   |-- prepare-design.py           Extract the supplied design-reference package
|   |-- write-planning-docs.py      Original planning-document generation helper
|   |-- render-diagrams.mjs         Render editable Mermaid sources as SVG/PNG
|   `-- puppeteer.json              Browser configuration for diagram rendering
|
|-- docs/                          Product rules, architecture, design, testing and guides
|-- output/pdf/                    Three generated user/admin/hosting PDFs
|-- .github/workflows/checks.yml    GitHub automated backend checks
|-- .env                           Private local settings and database credentials; ignored
|-- .env.example                   Safe setting names/placeholders for another environment
|-- .gitignore                     Exclude secrets, logs, caches and generated local files
|-- .venv/                         Local installed Python environment; ignored
|-- .local/                        Private demo credentials, recovery code and local evidence
|-- logs/                          Local rotating logs; ignored
|-- run.py                         Windows-safe local API runner
|-- render.yaml                    Prepared free Render service configuration
|-- pyproject.toml                 Dependency declarations and test/lint settings
|-- uv.lock                        Exact resolved Python dependency versions
|-- alembic.ini                    Alembic migration tool entry settings
|-- openapi.json                   Authoritative generated API contract for the frontend
`-- README.md                      Setup, run, test and guide links
```

Each package folder also has a small `__init__.py` marker. Those files identify Python packages; they do not hide endpoint/business logic. Python may generate `__pycache__/`, and tests/tools generate cache folders; these are not application source and are ignored by Git.

## The folders, in plain language

- **routes** is the front desk: which URL was called, what input it accepts, and which service should handle it. `routes/router.py` is the one central list of all groups. Keeping separate route files makes auth, users, hosts and admins easy to find.
- **services** performs the action: reserve a seat, approve a review, create a draft, or join gifting. A service object receives the request's existing database session and identity. It does not create a competing database transaction.
- **auth** checks passwords, cookies, the signed-in person, request origin and CSRF protection. An ordinary user can host; that never grants admin access.
- **database** knows how to connect and what is stored. Models are Python classes describing tables. Services use those models through SQLAlchemy.
- **schemas** describes accepted and returned data. For example, a registration cannot smuggle in an admin flag. Safe outputs keep private venue/gift information out of unauthorized responses.
- **domain** contains reusable product rules. These helpers remain functions where a class would add no useful state. Payment simulation already uses an interface and implementation class.
- **core** contains settings, errors, rate limiting and logging used across the app.
- **middleware** runs around requests. It gives each request a log reference and applies the common response/cache policy.
- **jobs** processes durable inbox notifications and maintenance, including retry and interrupted-job recovery.
- **commands** contains operator tools. They do not automatically run when someone opens the website.

The health route is a deliberate small infrastructure exception: it directly checks database readiness. It is not a product business action.

## How one request moves through the app

```text
Browser sends a request
  -> Middleware assigns a request ID
  -> FastAPI checks the route's input schema
  -> Database dependency opens a transaction
  -> Auth dependency identifies the person and checks protected actions
  -> Route calls its service class
  -> Service applies business rules and reads/writes database models
  -> Successful transaction commits; a failed transaction rolls back
  -> Response schema limits the returned fields
  -> Middleware adds safe headers and records the result
```

FastAPI resolves validation and dependencies as part of the same request; the diagram is a reading guide, not a promise that all validation happens before every dependency. Database locks, authorization checks and retry keys stay in the same places in the business actions as before the move.

For a concrete booking: `routes/bookings.py` accepts the request, `BookingsService.reserve()` in `services/bookings.py` applies existing eligibility/capacity rules, `services/shared.py` supplies retry protection and event locking helpers, and `database/connection.py` provides the transaction. `schemas/api.py` defines the safe booking result.

## Authentication, rate limiting and caching

Authentication is custom FastAPI with PostgreSQL-backed sessions, not Supabase Auth. Google provides a signed JWT identity proof, verified by `auth/google.py`; the application then issues its own opaque HttpOnly session cookie. Google-only users have no local password. Retained password accounts/admin passwords use Argon2. `auth/sessions.py` rotates cookies and stores their digests/expiry; `auth/dependencies.py` checks session state, Origin, CSRF, suspension and user/admin realm. Admin MFA is in `auth/mfa.py`; enrollment is operator-only in `commands/admin_security.py`.

Rate limiting is in `core/rate_limit.py`. Its `rate_limit()` first atomically increments a PostgreSQL `rate_buckets` row through the independent `rate_session_factory()`. That transaction commits separately, so rejected login/validation cannot erase the attempt by rolling back the main request. It then uses Redis Lua `TOKEN_BUCKET` for additional smoothing, using Redis server time. Policies are called from the auth dependency and relevant services. Exceeding a budget raises a safe 429 response. Redis outage leaves PostgreSQL protection active; PostgreSQL remains required.

Redis connection and execution live in `core/redis_cache.py`: `PublicCache.execute()` lazily builds `redis.asyncio.BlockingConnectionPool` from the secret `REDIS_URL` and creates `Redis(connection_pool=pool)`. Configuration requires `rediss://` TLS. The pool is bounded at four connections, with 300ms connection/socket/pool waits and a 500ms operation deadline. Failure opens a short circuit for cache TTL + one second, preventing every request from waiting on the failed provider. Provider exception details are not logged because they can contain credentials.

`services/events.py: EventsService.discovery()` uses `public_cache.get()`/`put()` only for eligible first cursor-page discovery without an exact total. It caches event IDs and pagination metadata, not complete private event responses. Keys bind normalized filters/sort/page size/account identity. Defaults are 30-second TTL, 500-entry LRU and 64KiB payload limit. Hits still recheck current eligible events in PostgreSQL and rebuild permission-sensitive fields, seats and prices. This reduces selected list work; it does not eliminate all database reads.

Mutation context marks `db.info['invalidate_public_cache']`; after the transaction commits, `database/connection.py: database()` calls `public_cache.invalidate()`. Rolled-back changes do not invalidate. Redis epoch and process-generation checks prevent a late cache fill from repopulating an invalidated entry. When Redis invalidation fails, TTL and live PostgreSQL rechecks remain; stale list membership can persist until TTL. Cache outages fall back to PostgreSQL.

`middleware/cache.py` is different: it applies HTTP `Cache-Control: private, no-store` to browser/proxy responses. It is not the Redis data cache. Python `lru_cache` in settings/session factories only reuses configuration/connection-factory objects inside a process.

## Worker and database jobs

`app/worker.py` is the small standalone entrypoint for `python -m app.worker`. Real logic is in `app/jobs/worker.py`: `run()` polls, `tick()` claims PostgreSQL jobs with row locking and `SKIP LOCKED`, and `maintenance()` expires holds, completes ended events and cleans old records. Notification jobs are enqueued by `services/shared.py: notify()` within the caller's transaction, then processed into `notifications` rows with deduplication, leases and bounded retries. It currently delivers in-app inbox notifications, not SMTP/email, and uses neither Celery nor a Redis job queue.

`jobs/lifecycle.py: lifespan()` optionally runs the same worker as a supervised API task when `RUN_WORKER_IN_API=true`, and cancels it/ closes Redis during shutdown. This is the hosted pilot setting; a sleeping free API pauses worker execution. Default local operation uses the separate worker process. Database-time checks still enforce expired holds on business actions.

## Request/response locations and a concrete example

For `POST /api/v1/events/{event_id}/bookings`, start with `routes/bookings.py: reserve()`. `event_id` is a UUID path parameter; `Idempotency-Key` is a header; the endpoint declares `BookingView` with success status 201. FastAPI injects `DB` and the user-only context (imported locally as `CTX`). The handler calls `BookingsService(db, ctx).reserve()`.

`services/bookings.py` applies authorization, eligibility, capacity, pricing and hold rules using `services/shared.py` helpers. ORM operations such as `await db.scalar(select(...))`, `db.add(...)` and `await db.execute(...)` use the injected transaction. `services/shared.py: command()` coordinates idempotent mutation retries, while `booking_view()`/`booking_views()` build safe output. Services may call helpers rather than placing every query directly in the method.

The returned Python model/dictionary is validated and serialized by FastAPI according to the declared `response_model`; some admin/invitation handlers return manually allowlisted dictionaries instead. A `Response` parameter allows cookies/headers to be set, for example during login or uploads. `core/error_handlers.py` turns validation, business and database errors into safe JSON. `middleware/request_logging.py` adds request IDs, security/cache headers and safe timing logs. The function-scoped DB dependency commits before a successful response is sent, rolls back exceptions, and performs marked cache invalidation only after commit.

Health readiness is a small direct database query in `routes/health.py`. Authentication dependencies, shared projections, metrics, the rate limiter and the worker also query PostgreSQL. There is deliberately no claim that only service classes can touch the database.

## Dependencies and why they are here

| Dependency | Purpose in this server |
|---|---|
| Python 3.12 | Application language; async network/database operations and standard-library utilities |
| FastAPI | HTTP endpoints, dependency injection, validation integration and OpenAPI documentation |
| Uvicorn | Runs the FastAPI application as an ASGI web server locally/on Render |
| Pydantic | Typed input/output models and validation; supplied through the existing FastAPI/settings dependencies |
| pydantic-settings | Reads environment variables/.env and validates runtime configuration |
| SQLAlchemy | ORM table classes, async sessions, transactions, queries and row locks |
| psycopg[binary] | Actual PostgreSQL connection/driver used by SQLAlchemy; Supabase is the cloud database host |
| Alembic | Versioned schema migrations; changing a model alone does not migrate a deployed database |
| argon2-cffi | Password hashing and verification; passwords are not stored as reversible plaintext in the users table |
| email-validator | Validates email syntax; it does not prove that someone owns an address |
| tzdata | Consistent named time zones, including on Windows where system zone data may be missing |
| google-auth[requests] and CacheControl | Google signed-token verification and public certificate HTTP caching |
| pyotp and cryptography | Administrator authenticator checks and encrypted MFA secrets |
| redis | Async Redis connection, Lua cache operations and token buckets |
| cloudinary | Upload signatures and asset verification |
| pytest | Runs automated tests |
| pytest-asyncio | Runs async API/database tests with the correct event loop |
| HTTPX | HTTP client for test requests, smoke checks and the small read-only load script |
| Ruff | Checks Python imports/style mistakes and formats the source |
| uv | Installs/runs the locked Python environment; uv.lock keeps versions repeatable |

ReportLab and PyMuPDF belong only to the optional guide-building tools installed separately under the workspace's tmp/pdf-tools. Mermaid/Puppeteer belong to documentation rendering. They are not new backend runtime dependencies. The frontend has its own JavaScript toolchain in its separate repository.

The current dependency/version table is maintained in [STACK_AND_OPERATIONS.md](STACK_AND_OPERATIONS.md). No controller/repository framework, Celery queue or real payment provider has been added. This source-map refresh itself changes documentation only.

## Documentation and generated assets

- `docs/product/`: product specification, approved decisions, business rules and user workflows.
- `docs/architecture/`: system, database, security, concurrency and gift-exchange explanations.
- `docs/architecture/mermaid/`: editable diagram sources; matching `images/` SVG and PNG files are rendered versions. Prefixes 01-11 cover system, database, ownership, event lifecycle, booking lifecycle, last-seat race, checkout, gifts, review, journeys and theme persistence.
- `docs/design/`: design tokens/system notes, frame index and discrepancies with examples.
- `docs/workflows/`: editable plain-language participant/organizer and admin guides.
- `docs/evidence/`: verification status and the recorded read-only load measurement.
- `docs/HOSTING_RENDER_VERCEL.md`: hosting sequence, variables, secret placement and live checks.
- `docs/IMPLEMENTATION_PLAN.md`, `TEST_PLAN.md`, `DEMO_WALKTHROUGH.md` and `PARTNER_OVERVIEW.md`: original plan, acceptance coverage, demo and product explanation.
- `output/pdf/`: rendered Users and Organizers, Admin Workflow, and Hosting Guide documents.

## What remains unchanged

The 51 existing endpoint business bodies were preserved when moved into service methods. Full OpenAPI content is unchanged, including URLs, request/response schemas, operation IDs and tags. All 23 database tables and the existing migration stay the same. Local `run.py`, `python -m app.cli`, `python -m app.worker`, and Render's `app.main:app` entrypoint still work. The two root command modules are intentionally tiny launchers into their categorized implementations.

The configured authentication, private fields, holds, gift rules, fees, simulation labels, environment handling and hosting choices are unchanged by this documentation refresh. It does not deploy or migrate anything.
