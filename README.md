# MerryCircle server

The user frontend currently shows Google-only sign-in; its [backend setup](docs/GOOGLE_SIGNIN.md) requires migration 0006 and GOOGLE_CLIENT_ID. Password APIs/credentials remain available for a future email-enabled UI, and admin password/MFA stays separate. A purchased domain or client secret is not required for the callback flow.

![MerryCircle current system design](docs/architecture/images/01-system.png)

[Full-size SVG](docs/architecture/images/01-system.svg) · [Editable Mermaid source](docs/architecture/mermaid/01-system.mmd) · [Backend detail](docs/architecture/CURRENT_BACKEND_ARCHITECTURE.md) · [Packages, tests, deployments, commands and migration guide](docs/STACK_AND_OPERATIONS.md)

Security architecture: [independent user/admin accounts, MFA and separate Vercel projects](docs/ADMIN_SECURITY.md). Current migration head is 0006; administrator MFA enrollment is required before admin sign-in. Documentation updates do not automatically migrate or deploy production.

Custom FastAPI backend for **MerryCircle — Come solo. Find your circle.** PostgreSQL runs only in Supabase. There is no local database, Docker dependency, real payment collection, or automated email.

The separate React repository is [merrycircle-frontend](https://github.com/gitmen321/merrycircle-frontend). This checkout uses sibling folders named `server` and `merrycircle-frontend` under your workspace.

Start with [the backend structure and dependency guide](docs/BACKEND_GUIDE.md) to understand each folder/file, request flow, authentication, rate limiting and cache policy. Routes declare APIs, controllers adapt HTTP, services enforce business rules, and repositories contain queries and locks. The [layering decision](docs/architecture/LAYERING_DECISION.md) explains transactions, security boundaries and tradeoffs.

The [complete endpoint map](docs/ENDPOINT_MAP.md) links all 64 method/path definitions to their route handlers, controllers, service methods, repositories, access dependencies, request bodies and response models. Regenerate/check it with `python scripts/export-endpoint-map.py` / `python scripts/export-endpoint-map.py --check`; it reads source and OpenAPI without opening database connections.

The migrated checkout uses `C:\Users\Lenovo\projects\event_organizer\server` and sibling
`merrycircle-frontend`. See [Part 1 security changes and manual checks](docs/SECURITY_PART1.md)
for authentication limits, proxy configuration, the endpoint access matrix, and current local commands.

See [Part 2 performance and race-condition verification](docs/PERFORMANCE_PART2.md) for cursor APIs,
index migration 0004, measured query evidence, rollout order, and the manual acceptance checklist.

The [Redis/local testing guide](docs/REDIS_PART3.md) explains TTL, invalidation, bounded LRU,
PostgreSQL rate-budget cleanup, Redis-outage fallback, and the files/tests implementing those rules.

## Backend code structure

![Layered backend](docs/architecture/images/12-current-backend.png)

`app/routes -> app/controllers -> app/services -> app/repositories -> PostgreSQL`

The existing database dependency owns the request transaction. Auth/media request policies live in `app/policies`; provider code lives in `app/integrations`. Services contain no FastAPI, SQLAlchemy query or rate-limiter imports. See the [file-by-file guide](docs/BACKEND_GUIDE.md) and [editable diagram](docs/architecture/mermaid/12-current-backend.mmd). No new environment settings, dependencies or migrations are required for this refactor.

## Windows setup

Python 3.12 is required. From this folder:

```powershell
python -m venv .tools
.tools\Scripts\python.exe -m pip install uv==0.14.0
.tools\Scripts\uv.exe sync --frozen
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Do **not** overwrite an existing configured `.env`. On this machine it already contains the generated local credentials for the new MerryCircle project. Never commit or paste its contents into chat.

For another machine, supply the runtime and migration URLs privately. The runtime login has CRUD on application tables, with append-only audit access. The migration login has CREATE only within application/test schemas, and owns tables it creates. Neither login can create databases/roles or administer the server. Use TLS. A session-pooler URL from the Supabase Connect dialog is appropriate on IPv4-only networks; copy its actual host rather than constructing it.

```powershell
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe run.py
```

The Windows-safe runner explicitly uses the selector loop required by Psycopg. API: http://127.0.0.1:8000/docs. Health: `/health/live`, `/health/ready`.

For an already configured checkout, start with `.venv\Scripts\python.exe run.py`; use `python -m alembic current` and `heads` to check whether a release requires migration, rather than reseeding. Use this runner on Windows. A plain Uvicorn command can select a Proactor loop incompatible with Psycopg. Readiness fails within five seconds when the database cannot be reached; database operations also have connection, pool, statement and lock timeouts.

Start the durable inbox worker in another terminal:

```powershell
.venv\Scripts\python.exe -m app.worker
```

## Development demo and operator actions

```powershell
.venv\Scripts\python.exe -m app.cli seed --batch pilot
```

Seeding is development-only, creates relative future dates, refuses an existing batch, and writes random synthetic user credentials to `.local/demo-pilot.json`. It does not create an administrator. The Google-only public UI does not expose the synthetic password form; optional product-journey tests use the retained API for those accounts. Use your own Google account for tester activity.

```powershell
.venv\Scripts\python.exe -m app.cli recover person@example.com
.venv\Scripts\python.exe -m app.cli make-admin person@example.com
```

Recovery requires checking the tester offline first. Share `.local/recovery.txt` privately; it expires in 15 minutes. `make-admin` provisions an independent administrator with an operator-entered password; it does not convert a guest account or bypass the singleton restriction. Complete `admin-mfa-setup` before admin sign-in. Administrator recovery/enrollment is operator-only; see [the security guide](docs/ADMIN_SECURITY.md).

## Verify

```powershell
.venv\Scripts\python.exe -m pytest -m "not integration" -q
$env:TEST_DATABASE_CONFIRM_ISOLATED='true'
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\ruff.exe check app tests
.venv\Scripts\python.exe scripts/export-openapi.py
.venv\Scripts\python.exe scripts/load-test.py --requests 12 --concurrency 3
```

Cloud tests use the dedicated `merrycircle_test` schema on this project and the migration login, never the application schema. Only test-schema tables are reset. They require explicit confirmation. Do not run multiple cloud suites against that shared test schema simultaneously. This schema isolation avoids a paid second project; it is a documented change from the original two-project preference.

Copy the exported `openapi.json` to the frontend repository's `packages/api-client/openapi.json`, then regenerate types there. Do not edit generated frontend schemas by hand.

## Operations

JSON logs rotate in `logs/` (10 MB × five). With `ENVIRONMENT=development`, error pages show technical field paths and request/support IDs. With `ENVIRONMENT=production`, validation uses readable field labels and safe messages; debug controls and IDs are hidden from the interface. Request IDs remain in response headers and server logs for correlation. Logs exclude request bodies, query strings, credentials, contacts, addresses, and gift details. The admin Operations page lists failed jobs without their private payloads. Worker retries are bounded and reclaim expired leases.

Configured database: MerryCircle Development on Supabase, Primary, ap-south-1. Current hosting uses separate Vercel user/admin projects and the Render API; provider environment values and live health must be checked during each rollout. No application data, migration or deployment is changed by this documentation refresh.

See [implementation evidence](docs/evidence/STATUS.md), [product rules](docs/product/BUSINESS_RULES.md), [architecture](docs/architecture/ARCHITECTURE.md), and [API](openapi.json). Free-tier availability and cloud latency limit the pilot; no scale/SLA claim is made.

## Hosting and workflow guides

Follow [Render + Vercel setup](docs/HOSTING_RENDER_VERCEL.md). `render.yaml` declares one free Python service; use the existing Supabase database. An optional worker in the API process is enabled only for the hosted pilot; one process is required, and free-service sleep pauses jobs. Local separate-worker behavior remains the default. `LOG_TO_STDOUT=true` sends safe structured logs to Render.

Plain-language, happy/unhappy-path PDFs are in [output/pdf](output/pdf), with editable sources in [docs/workflows](docs/workflows). The separate hosting PDF includes all environment settings and launch checks. Rebuild with `python scripts/build-guides.py` after installing the isolated document-tool dependencies described in that script. These tools are not backend dependencies.
