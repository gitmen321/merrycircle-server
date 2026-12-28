# MerryCircle server

Optional user-only [Google sign-in setup](docs/GOOGLE_SIGNIN.md) requires migration 0006 and GOOGLE_CLIENT_ID. Existing password sessions and admin password/MFA stay in place; a purchased domain or client secret is not required for the callback flow.

Current security rollout: [independent user/admin accounts, MFA and separate Vercel projects](docs/ADMIN_SECURITY.md). Migration 0005 and operator MFA enrollment are required before using the new admin login. Implementation does not automatically migrate or deploy production.

Custom FastAPI backend for **MerryCircle — Come solo. Find your circle.** PostgreSQL runs only in Supabase. There is no local database, Docker dependency, real payment collection, or automated email.

The separate React repository is [merrycircle-frontend](https://github.com/gitmen321/merrycircle-frontend). This checkout uses sibling folders named `server` and `merrycircle-frontend` under your workspace.

Start with [the backend structure and dependency guide](docs/BACKEND_GUIDE.md) to understand each folder/file, request flow, authentication, rate limiting and cache policy. Routes are HTTP adapters; service classes contain the existing business actions.

The migrated checkout uses `C:\Users\Lenovo\projects\event_organizer\server` and sibling
`merrycircle-frontend`. See [Part 1 security changes and manual checks](docs/SECURITY_PART1.md)
for authentication limits, proxy configuration, the endpoint access matrix, and current local commands.

See [Part 2 performance and race-condition verification](docs/PERFORMANCE_PART2.md) for cursor APIs,
index migration 0004, measured query evidence, rollout order, and the manual acceptance checklist.

The [Redis/local testing guide](docs/REDIS_PART3.md) explains TTL, invalidation, bounded LRU,
PostgreSQL rate-budget cleanup, Redis-outage fallback, and the files/tests implementing those rules.

## Windows setup

Python 3.12 is required. From this folder:

```powershell
python -m venv .tools
.tools\Scripts\python.exe -m pip install uv==0.14.0
.tools\Scripts\uv.exe sync --frozen
Copy-Item .env.example .env
```

Do **not** overwrite an existing configured `.env`. On this machine it already contains the generated local credentials for the new MerryCircle project. Never commit or paste its contents into chat.

For another machine, supply the runtime and migration URLs privately. The runtime login has CRUD on application tables, with append-only audit access. The migration login has CREATE only within application/test schemas, and owns tables it creates. Neither login can create databases/roles or administer the server. Use TLS. A session-pooler URL from the Supabase Connect dialog is appropriate on IPv4-only networks; copy its actual host rather than constructing it.

```powershell
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe run.py
```

The Windows-safe runner explicitly uses the selector loop required by Psycopg. API: http://127.0.0.1:8000/docs. Health: `/health/live`, `/health/ready`.

For this configured checkout, start with `.venv\Scripts\python.exe run.py`; installation, migration and seeding are not required again. Use this runner on Windows. A plain Uvicorn command can select a Proactor loop incompatible with Psycopg. Readiness fails within five seconds when the database cannot be reached; database operations also have connection, pool, statement and lock timeouts.

Start the durable inbox worker in another terminal:

```powershell
.venv\Scripts\python.exe -m app.worker
```

## Development demo and operator actions

```powershell
.venv\Scripts\python.exe -m app.cli seed --batch pilot
```

Seeding is development-only, creates relative future dates, refuses an existing batch, and writes random credentials to `.local/demo-pilot.json`. These are synthetic accounts; the UI contains no default login. Use `accounts.admin` in the separate admin app. Use your own registered account for actual tester activity.

```powershell
.venv\Scripts\python.exe -m app.cli recover person@example.com
.venv\Scripts\python.exe -m app.cli make-admin person@example.com
```

Recovery requires checking the tester offline first. Share `.local/recovery.txt` privately; it expires in 15 minutes. Admin promotion applies only to an existing account and is never selectable at registration.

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

Supabase project: `glvgrcfdonlrpckkkugz`, MerryCircle Development, Primary, ap-south-1. Demo_task was paused with explicit user authorization to free a free-tier slot. No other project was changed. No public deployment has occurred.

See [implementation evidence](docs/evidence/STATUS.md), [product rules](docs/product/BUSINESS_RULES.md), [architecture](docs/architecture/ARCHITECTURE.md), and [API](openapi.json). Free-tier availability and cloud latency limit the pilot; no scale/SLA claim is made.

## Hosting and workflow guides

Follow [Render + Vercel setup](docs/HOSTING_RENDER_VERCEL.md). `render.yaml` declares one free Python service; use the existing Supabase database. An optional worker in the API process is enabled only for the hosted pilot; one process is required, and free-service sleep pauses jobs. Local separate-worker behavior remains the default. `LOG_TO_STDOUT=true` sends safe structured logs to Render.

Plain-language, happy/unhappy-path PDFs are in [output/pdf](output/pdf), with editable sources in [docs/workflows](docs/workflows). The separate hosting PDF includes all environment settings and launch checks. Rebuild with `python scripts/build-guides.py` after installing the isolated document-tool dependencies described in that script. These tools are not backend dependencies.
