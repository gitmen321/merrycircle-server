# Understanding the MerryCircle backend

This is the map of the current Python server after the folder refactor. The change reorganizes existing code; it adds no product feature, database table, dependency, or hosting service.

## Start with these five files

1. `app/main.py`: creates the FastAPI app and connects its parts.
2. `app/routes/auth.py`: shows which URLs handle sign-in and registration.
3. `app/services/auth.py`: contains the actual sign-in and registration actions.
4. `app/auth/dependencies.py`: checks who is making a request and whether it is allowed.
5. `app/database/connection.py`: opens the database session and transaction.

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
|   |   |-- passwords.py            Argon2 password hashing/checking; token digests
|   |   |-- sessions.py             Create/rotate sessions; set separate web/admin cookies
|   |   `-- dependencies.py         Current identity, session expiry, CSRF and admin checks
|   |
|   |-- routes/                     HTTP paths, typed inputs and service calls
|   |   |-- router.py               Collect all route groups in one place
|   |   |-- auth.py                 Sign-in, registration, logout, recovery and session
|   |   |-- users.py                Read/update your own account profile
|   |   |-- organizers.py           Host profile/review, manage events, invitations,
|   |   |                          guest lists, draw, cancellation, check-in and stats
|   |   |-- organizations.py        Organization details and membership endpoints
|   |   |-- events.py               Guest discovery, event details and event reports
|   |   |-- invitations.py          Invitation context and redemption for guests
|   |   |-- bookings.py             My bookings, reserve, demo checkout and cancellation
|   |   |-- gifts.py                Join/leave gifts, exchange status, reveal and withdraw
|   |   |-- notifications.py        Read inbox and mark notifications read
|   |   |-- admin.py                Platform review, moderation, reports, audit and metrics
|   |   `-- health.py               Liveness and database readiness for hosting
|   |
|   |-- services/                   Existing business actions, organized into classes
|   |   |-- base.py                 Shared request database session and identity
|   |   |-- auth.py                 AuthService: register, sign in/out and recover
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
|   |   `-- models.py               All 23 database table definitions and relationships
|   |
|   |-- schemas/
|   |   `-- api.py                  Pydantic request/response shapes and field validation
|   |
|   |-- domain/
|   |   |-- rules.py                Event timing/eligibility, fee rounding and gift pairing
|   |   `-- payments.py             Demo payment interface, outcomes and simulator
|   |
|   |-- core/
|   |   |-- config.py               Load .env/environment values and validate settings
|   |   |-- errors.py               Business exception and require() guard
|   |   |-- error_handlers.py       Turn exceptions into safe development/production JSON
|   |   |-- rate_limit.py           PostgreSQL-backed attempt/action counters and limits
|   |   `-- observability.py        Safe JSON logging, rotation/stdout and slow-query timing
|   |
|   |-- middleware/
|   |   |-- request_logging.py      Request IDs, request timing, unexpected-error logging,
|   |   |                          safe response and security headers
|   |   `-- cache.py                Apply private, no-store API response policy
|   |
|   |-- jobs/
|   |   |-- lifecycle.py            Optional hosted worker startup/shutdown with the API
|   |   `-- worker.py               Durable inbox jobs, leases, retries, expiry and cleanup
|   |
|   `-- commands/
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

Authentication is still custom FastAPI with database-backed sessions. There is no JWT library and no Supabase Auth integration. User passwords are Argon2 hashes in PostgreSQL; the browser holds an HttpOnly session cookie, and the database stores its digest and expiry. Admin and web sessions stay separate. The development seed file is a private testing copy of generated demo credentials, not the login database.

Rate limiting is in `core/rate_limit.py`. It uses the existing rate_buckets table and a small independent database pool, so a rejected sign-in cannot erase its failed-attempt count by rolling back the main request. Policies are called from the auth dependency and relevant services.

There is no Redis, event-data cache or shared private-result cache. `middleware/cache.py` applies `Cache-Control: private, no-store`. Some private endpoints additionally set `Vary: Cookie`. The `lru_cache` decorators in configuration/connection setup only reuse settings and connection-factory objects inside the Python process; they do not cache people's account, booking or gift results.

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
| pytest | Runs automated tests |
| pytest-asyncio | Runs async API/database tests with the correct event loop |
| HTTPX | HTTP client for test requests, smoke checks and the small read-only load script |
| Ruff | Checks Python imports/style mistakes and formats the source |
| uv | Installs/runs the locked Python environment; uv.lock keeps versions repeatable |

ReportLab and PyMuPDF belong only to the optional guide-building tools installed separately under the workspace's tmp/pdf-tools. Mermaid/Puppeteer belong to documentation rendering. They are not new backend runtime dependencies. The frontend has its own JavaScript toolchain in its separate repository.

No dependency was added by this refactor. No new JWT, cache, background-job framework, repository abstraction or payment provider was introduced.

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

The configured authentication, private fields, holds, gift rules, fees, simulation labels, environment handling and hosting choices are unchanged. Deployment remains a separate next step after reviewing this guide.
