# Reading the MerryCircle backend

Updated 2026-12-31. MerryCircle is a layered modular monolith: one FastAPI application, feature-specific classes, a shared relational model and a durable worker. FastAPI does not prescribe one mandatory folder structure. This project now uses explicit routes, controllers, services and repositories so you can follow a request in the same order every time.

Start with the [complete endpoint map](ENDPOINT_MAP.md): every one of the 64 method/path definitions links to its route, controller, service and primary repository. For the tradeoffs behind this structure, read [the layering decision](architecture/LAYERING_DECISION.md).

![Current backend layers](architecture/images/12-current-backend.png)

[Editable diagram](architecture/mermaid/12-current-backend.mmd) | [Full-size SVG](architecture/images/12-current-backend.svg)

## The request path

`route -> controller -> service -> repository -> PostgreSQL`

1. **Route:** declares the URL, method, request/response schema and FastAPI dependencies. It delegates the request.
2. **Security dependency:** resolves the session, checks expiry, app realm, origin, CSRF and generic request budgets. `USER` and `ADMIN` enforce their respective realms.
3. **Controller:** handles HTTP concerns such as cookies, response headers, request identity and endpoint-specific rate policies, then calls a service.
4. **Service:** decides whether the action is allowed, checks ownership/membership and business state, coordinates repositories and produces a safe result.
5. **Repository:** executes parameterized SQLAlchemy queries, pagination, aggregates and row locks using the request's session.
6. **Transaction dependency:** commits once after success; rolls back on failure. Cache invalidation happens after commit. The controller's response reaches the client after the function-scoped dependency completes.

A controller should not contain a booking rule. A repository should not decide whether the signed-in guest may view a home address. A service should not read a FastAPI Request, set a cookie or execute SQL. Error formatting belongs to centralized error handlers.

## Folder map

```text
server/
|-- app/
|   |-- main.py                  Application composition and middleware installation
|   |-- routes/                  Paths, typed inputs and dependencies
|   |-- controllers/             HTTP adapters and response/cookie handling
|   |-- services/                Business workflows and authorization decisions
|   |-- repositories/            SQL, row locks, projections' data and paging
|   |-- policies/                Named inbound rate-limit policies
|   |-- auth/                    Password, Google token, session and MFA helpers
|   |-- database/                Connections, transaction boundary, models and paging engine
|   |-- schemas/                 Pydantic API contracts
|   |-- domain/                  Pure rules, identity context and serialization
|   |-- integrations/            External provider adapter: Cloudinary
|   |-- core/                    Configuration, safe errors, logs, Redis and rate algorithm
|   |-- middleware/              Cross-cutting HTTP limits, logging and cache headers
|   |-- jobs/                    Worker orchestration and lifecycle
|   |-- commands/                Explicit operator/development commands
|   |-- cli.py                   Stable operator entry point
|   `-- worker.py                Stable worker entry point
|-- migrations/                  Alembic schema history (head: 0006)
|-- tests/                       Unit, architecture and isolated cloud regressions
|-- scripts/                     Contract/doc exporters and operational checks
|-- docs/                        Product rules, architecture and hosting guides
|-- openapi.json                 Unchanged generated API contract
|-- run.py                       Windows-safe local API runner
|-- pyproject.toml / uv.lock      Dependencies and frozen versions
|-- render.yaml                  Existing Render configuration
`-- .env.example                 Public template; real .env is private
```

The same feature name appears across layers. For example, booking routes are in `routes/bookings.py`, HTTP adaptation in `controllers/bookings.py`, business rules in `services/bookings.py`, and database operations in `repositories/bookings.py`. Related host actions are routed in `routes/organizers.py` and delegated by its controller to the relevant feature service.

## Feature files

| Feature file | Responsibility |
| --- | --- |
| `auth.py` | Password registration/login, session view/logout and recovery; separate user/admin realms |
| `google_auth.py` | User Google challenge, login and explicit linking; no Google admin login |
| `users.py` | Safe profile actions; uses the small base persistence API |
| `organizers.py` | Host profile and demo review submission |
| `organizations.py` | Teams, membership and owner/manager rules |
| `events.py` | Discovery, details, drafts, editing, publishing and reports |
| `invitations.py` | Invitation creation, revocation, context and redemption |
| `bookings.py` | Holds, simulated checkout/refunds, cancellation, check-in and guest lists |
| `gifts.py` | Opt-in/interests, draw, private recipient reveal and withdrawal |
| `notifications.py` | Inbox and read state |
| `media.py` | Signed upload intentions, ownership, expiry and completion validation |
| `admin.py` | Allowlisted directories, review decisions, moderation and operations |
| `health.py` | Liveness and migration-aware database readiness |

`routes/router.py` combines feature routers. `controllers/cookies.py` attaches/deletes opaque session cookies. `services/results.py` holds internal authentication results; only their public `view` is returned, never the raw session grant.

## Shared files and important boundaries

| File | What to inspect there |
| --- | --- |
| `services/base.py` | Per-request service identity and typed repository binding |
| `services/shared.py` | Event access/privacy projections, eligibility, idempotent commands, notification enqueue policy and gift withdrawal |
| `services/identity_helpers.py` | Safe account/profile views and organization access checks |
| `services/metrics.py` | Business calculations over repository aggregates |
| `repositories/base.py` | Shared session handle, clock, get/add/flush/delete; no commit |
| `repositories/shared.py` | Queries used by access, event/booking views, idempotency and outbox helpers |
| `repositories/identity.py` | Email advisory locks, session lookup, cross-realm account lookup and recovery-code consumption |
| `repositories/identity_helpers.py` | Membership and host-review data needed for safe views/access decisions |
| `repositories/metrics.py` | Aggregate SQL for counts and simulated financial statistics |
| `repositories/predicates.py` | Shared occupied-seat SQL predicate |
| `repositories/rate_limits.py` | Independently committed PostgreSQL attempt counters and bounded cleanup |
| `repositories/worker.py` | Job claiming, leases, inbox deduplication and maintenance SQL |
| `repositories/operators.py` | Queries for explicit operator actions and guarded demo reset |
| `integrations/cloudinary.py` | Cloudinary signing, provider calls and delivery URLs |
| `services/cloudinary.py` | Compatibility imports only; new provider code belongs in integrations |

ORM objects remain the internal entities for this pragmatic refactor. Services can create or change their attributes; repositories persist them in the same SQLAlchemy identity map. That does not introduce new database sessions or commits. The project does not pretend to implement a fully isolated domain model or interchangeable database engine.

## Authentication and authorization

| File | Purpose |
| --- | --- |
| `auth/dependencies.py` | FastAPI `CTX`, `USER`, `ADMIN`; session/origin/CSRF checks and generic read/action budgets |
| `domain/context.py` | Transport-independent identity plus `authenticated()` and `admin()` guards |
| `auth/passwords.py` | Argon2 hash/verification and token digests |
| `auth/accounts.py` | Same-email realm separation and password-distinctness rules |
| `auth/sessions.py` | Session issue/rotation; returns an internal grant, never sets HTTP cookies |
| `auth/google.py` | Official Google ID-token verification and cached Google public keys |
| `auth/mfa.py` | TOTP verification, encrypted secrets and one-use recovery/replay rules |
| `controllers/auth.py` | Login attempt budgets, cookie handling and MFA attempt phase |
| `controllers/google_auth.py` | Challenge/subject budgets, verified Google proof and cookie adaptation |
| `policies/rate_limits.py` | Named auth/media request policies and their existing numerical budgets |

Rate checks have more than one valid boundary. IP-level limits happen before password/provider work. The administrator factor budget happens after a valid password identifies the account and before factor verification. Moving that check to a decorator at the very beginning would change its security meaning. No service imports the rate-limit engine.

## Database connections, transactions and races

`database/connection.py` constructs the small runtime pool and per-request transaction. It also provides a separate one-connection pool for committed attempt counters. `database/models.py` defines tables, foreign keys, constraints and indexes. `database/pagination.py` implements scoped cursor parsing and stable keyset queries; repositories choose filters/order and call it.

Repositories receive the same `AsyncSession` from a controller. Shared helpers adapt that handle to their own repository with `coerce()`; they do not open another connection. Services never commit. This preserves existing event-before-booking locks, idempotency serialization, optimistic edit versions, payment/refund uniqueness and gift-draw constraints. The worker owns each job transaction explicitly.

The rate repository intentionally owns a separate, short transaction: a failed login/business action must not roll back its attempt count. Readiness intentionally uses its own short-lived read connection. Those exceptions are explicit, not accidental service commits.

## Redis and worker code

`core/redis_cache.py` owns the TLS Redis client, timeouts, bounded cache/LRU operations, TTL, epochs and fallback. `repositories/events.py` composes the discovery SQL and conservative cached-ID lookup. Cache hits still rebuild eligible rows from PostgreSQL and private fields from safe service projections. `database/connection.py` invalidates after commit.

`core/rate_limit.py` combines authoritative PostgreSQL budgets (`repositories/rate_limits.py`) with optional atomic Redis token buckets. Redis loss falls back to PostgreSQL; PostgreSQL failure cannot safely authorize a protected attempt. See [Redis behavior and tests](REDIS_PART3.md).

`jobs/worker.py` orchestrates job leases/retries and maintenance using `repositories/worker.py`. `jobs/lifecycle.py` optionally runs the same worker in the hosted pilot's API process. The standalone entry point remains `python -m app.worker`. Notifications are durable in-app inbox jobs, not SMTP, Celery or an external broker.

## Errors and middleware

- `core/errors.py`: transport-independent `DomainError` and `require()`.
- `core/error_handlers.py`: validation, business and unexpected-error responses; safe production text.
- `core/observability.py`: redacted JSON logging and slow-query timing.
- `middleware/request_logging.py`: request ID, timing, security headers and unexpected-error capture.
- `middleware/request_limits.py`: body/query/read-time protection.
- `middleware/cache.py`: private/no-store response helper.

Do not wrap every service in `try/except Exception`. Let domain errors reach the central handler and transaction dependency. Catch only a failure with a defined recovery strategy, such as Redis/provider availability or a worker retry.

## Run and verify locally

No new environment variables, packages or database migrations are introduced by this refactor. Keep your existing private `.env`.

```powershell
cd C:\Users\Lenovo\projects\event_organizer\server
.\.venv\Scripts\python.exe run.py
```

In a second terminal:

```powershell
.\.venv\Scripts\python.exe -m pytest -m "not integration" -q
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe scripts/export-endpoint-map.py --check
```

For cloud integration tests, explicitly opt into the fixed isolated test schema, and run only one suite at a time:

```powershell
$env:TEST_DATABASE_CONFIRM_ISOLATED='true'
.\.venv\Scripts\python.exe -m pytest -m integration -q
```

That suite resets only `merrycircle_test`. It does not reset the application schema. Optional live Cloudinary/Redis checks have separate opt-ins. `tests/test_architecture.py` guards boundaries, unresolved repository calls and handler-name collisions; `tests/test_cloud_races.py` exercises real concurrent bookings, retry deduplication, checkout/cancellation, event versions and check-in/cancellation.

Manual checks before rollout: sign in with Google, confirm guest/host navigation, save/publish a draft, redeem an invitation, reserve/checkout/cancel, join gifts and reveal only an authorized recipient, then test admin password/MFA, review/moderation and failed-job visibility. Ensure rejected cross-account/admin operations still fail safely. Deploy only the reviewed refactor branch after validation; there is no new migration to apply for this change.

For dependencies, command explanations and current hosting, see [stack and operations](STACK_AND_OPERATIONS.md).

Automated results for this refactor are recorded in [verification evidence](evidence/LAYERED_REFACTOR.md).
