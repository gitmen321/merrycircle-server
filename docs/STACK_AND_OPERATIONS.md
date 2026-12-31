# MerryCircle stack, tests and everyday commands

Source and installed-environment review: 2026-12-28. Versions below describe this checkout, not the latest releases. `uv.lock` and `package-lock.json` control reproducible installs. Tables list direct application/development dependencies and three important Python transitive dependencies, not every nested package.

## Authentication libraries

User Google sign-in uses `google-auth[requests]` in `app/auth/google.py`, with Requests transport and CacheControl for Google's public signing certificates. Google Identity Services is loaded directly from Google's hosted browser script; there is no Google React npm wrapper. The backend checks signed identity tokens and issues our own opaque session cookie. No Google client secret, Supabase Auth, Authlib, or application JWT bearer authentication is used.

Administrator authenticator codes use `pyotp` in `app/auth/mfa.py`. It checks time-based six-digit codes and rejects replayed steps. `cryptography.fernet.Fernet` encrypts the stored MFA secret; `argon2-cffi` hashes passwords. `app/auth/sessions.py` and `dependencies.py` implement session creation/validation and user/admin separation. The `secrets`, `hashlib`, `hmac`, `asyncio` and logging modules are Python standard-library tools, not additional installed authentication frameworks.

## What the tests cover

Tests are executable checks, not production pages. Browser tests open actual React routes with controlled synthetic API/Google responses; backend tests call functions or HTTP endpoints and, where marked integration, a real isolated cloud PostgreSQL schema.

| Test file in its repository | Page/API or behavior | Why it matters |
| --- | --- | --- |
| Frontend `tests/mobile/google.mobile.spec.ts` | `/login`, old `/signup` and `/recovery` redirects, `/profile` Google linking | New/returning users, explicit age confirmation, nonce, expiry, duplicate clicks, safe return links, unavailable Google, mobile/desktop reflow and enlarged text |
| Frontend `tests/mobile/mobile.spec.ts`, `pwa.spec.ts` | Discovery, host screens, navigation, install/offline assets | Responsive layouts, refresh, mode changes, browser installation, no private API caching |
| Frontend `tests/mobile/covers.spec.ts`, `gifts.spec.ts`, `wizard.spec.ts`, `pagination.mobile.spec.ts` | Covers, gifting, host wizard, paginated lists | Upload retry/cancel, private interests, inline validation, cursor navigation and Back behavior |
| Frontend `tests/admin/admin.spec.ts` | Admin login/MFA, recovery, directories, reviews, reports, operations | Keep the separate admin experience functional and reject unauthorized access |
| Frontend `tests/unit/ui.test.tsx`, `wizard.test.tsx` | Reusable UI and wizard validation helpers | Fast feedback on component/rule behavior without a database |
| Frontend `scripts/check-hosting.mjs` | Built Vercel artifacts, not a page | Public artifact excludes admin UI/APIs; admin artifact excludes Google script and public PWA assets |
| Backend `tests/test_google_auth.py` | Official Google token verifier | Valid signed proofs accepted; wrong audience/issuer, expired, malformed, modified or unverified proofs rejected; transport errors handled |
| Backend `tests/test_cloud_google_auth.py` | `/api/v1/auth/google/*` | Real database signup/linking, session rotation, nonce replay races, expiry, suspension and independent admin/user identities |
| Backend `tests/test_admin_auth.py`, `test_cloud_admin_auth.py`, `test_cloud_security.py` | Admin/user auth endpoints and authorization boundaries | Password/MFA, CSRF/origin checks, session realms, protected actions and safe recovery |
| Backend `tests/test_cloud_races.py` | Booking, checkout/cancel, editing and check-in APIs | Concurrent customers cannot oversell seats, duplicate payment/refund records, overwrite versions or both check in and cancel |
| Backend `tests/test_cloud_google_migration.py`, `test_cloud_auth_migration.py` | Actual migration DDL in a rolled-back test-schema rehearsal | Preserve accounts and verify new constraints before application rollout |
| Backend `tests/test_redis_cache.py`, `test_cloud_cache.py`, `test_cloud_pagination.py`, `test_cloud_query_plans.py` | Cache/rate-limit and query behavior | TTL/invalidation, Redis outage fallback, keyset boundaries and representative query plans |

Latest preceding UI verification: 38 mobile/PWA, 15 admin and 13 frontend unit tests passed; final Google-specific rerun: nine passed. Google backend release verification: 120 unit and 30 selected cloud regression tests passed. These are earlier recorded runs, not rerun by this documentation update. Synthetic Google tests do not replace a real account's consent/sign-in check. They also do not prove unlimited load capacity or absence of all vulnerabilities.

## Two Vercel deployments from one frontend repository

Two Vercel projects import the same repository but have different project environment settings:

| Project | `MERRYCIRCLE_APP` | Entry/build output | Auth and API boundary |
| --- | --- | --- | --- |
| `merrycircle-frontend` | `web` | `apps/web` -> `dist/web` | Google user UI; `/admin` and `/api/v1/admin/*` blocked |
| `merrycircle-admin` | `admin` | `apps/admin` -> `dist/admin` | Password/MFA admin UI; only `/api/v1/admin/*` forwarded |

Both set `MERRYCIRCLE_API_ORIGIN` to the exact HTTPS Render origin, and run `npm run build:hosting`. `scripts/build-hosting.mjs` selects the Vite config from `MERRYCIRCLE_APP`. The Vite configs fix `VITE_APP_KIND` at build time, enabling removal of the other app's UI. `scripts/package-isolated-hosting.mjs` copies only the selected output into `.vercel/output/static` and writes its own `.vercel/output/config.json` routes and headers. The root `vercel.json` selects Vercel Build Output API rather than a shared `dist/site` directory. Admin packaging removes the public service worker/manifest and disallows indexing.

The public app sends same-origin `/api/v1/...` requests through its project's proxy; the admin does likewise through its separate project's proxy. FastAPI still independently verifies authorization and separate host-only `mc_web`/`mc_admin` cookies. Frontend route blocking is an extra boundary, not a replacement for backend security.

## Everyday commands

Run from `server`. Examples use the explicit virtual-environment interpreter; after activating `.venv`, `python` is equivalent. On this Windows/Psycopg setup, use `run.py` rather than starting a generic reloader command.

| Command | Purpose |
| --- | --- |
| `.\.venv\Scripts\python.exe run.py` | Start local API on port 8000 using the Windows-compatible event loop; stop with Ctrl+C |
| `.\.venv\Scripts\python.exe -m app.worker` | Run durable inbox jobs/maintenance separately; hosted pilot can run the same worker inside the API |
| `.\.venv\Scripts\python.exe -m pytest -m "not integration" -q` | Run unit tests without cloud integration |
| `.\.venv\Scripts\python.exe -m pytest tests/test_google_auth.py -q` | Run one focused test file |
| `.\.venv\Scripts\ruff.exe check app tests` | Check Python imports and static errors |
| `.\.venv\Scripts\python.exe scripts/export-openapi.py` | Export backend API contract for frontend type generation |
| `.\.venv\Scripts\python.exe -m alembic current` | Read the configured database's applied migration revision |
| `.\.venv\Scripts\python.exe -m alembic heads` | Read the newest migration revision in the code |
| `.\.venv\Scripts\python.exe -m alembic history` | Read migration history |
| `.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe_change"` | Draft a new migration file; inspect/edit it before applying |
| `.\.venv\Scripts\python.exe -m alembic upgrade head` | Apply pending migrations to the configured database; this changes it |
| `uv sync --frozen` | Install the locked development environment when uv is available |

Local interactive API reference: http://localhost:8000/docs. Health endpoints: `/health/live` and `/health/ready`. On Linux hosting, the Uvicorn command is configured in `render.yaml`; generic FastAPI `fastapi dev`/`fastapi run` commands require the optional FastAPI CLI package, which this project does not install. FastAPI is a Python framework; not every command above is a FastAPI command.

Cloud integration tests reset only `merrycircle_test`, require `TEST_DATABASE_CONFIRM_ISOLATED=true` and a correctly scoped test URL. Never point that setup at application tables or run cloud suites against the same shared test schema concurrently. No database or migration command was executed for this documentation update.

Frontend equivalents, from `merrycircle-frontend`: `npm.cmd run dev` (user, open http://localhost:5173 for Google), `npm.cmd run dev:admin` (admin, port 5174), `npm.cmd run typecheck`, `npm.cmd test`, `npm.cmd run test:mobile`, `npm.cmd run test:admin`, and `npm.cmd run build:hosting` with the appropriate build environment.

## Backend packages

| Package | Installed version | Purpose |
| --- | --- | --- |
| `fastapi` | 0.168.3 | HTTP routes, dependency injection and API schema |
| `uvicorn` | 0.58.0 | ASGI server running FastAPI |
| `pydantic-settings` | 2.16.4 | Typed environment and `.env` configuration |
| `sqlalchemy` | 2.0.59 | ORM, parameterized queries and transaction/locking support |
| `psycopg[binary]` | 3.3.10 | PostgreSQL driver; packaged native implementation |
| `alembic` | 1.20.1 | Versioned schema changes |
| `argon2-cffi` | 25.1.0 | Password hashing/verification |
| `email-validator` | 2.4.0 | Email-address syntax checks; does not send email |
| `tzdata` | 2026.6 | IANA timezone data, including Windows support |
| `cloudinary` | 1.48.0 | Signed cover-upload parameters and uploaded-asset verification |
| `redis` | 6.4.0 | Async Redis client for cache and token buckets |
| `pyotp` | 2.12.5 | Administrator TOTP authenticator codes |
| `cryptography` | 48.0.1 | Fernet encryption of stored admin MFA secrets |
| `google-auth[requests]` | 2.63.7 | Official verification of Google ID tokens with Requests transport |
| `CacheControl` | 0.15.0 | Cache public Google certificates according to HTTP cache headers |
| `pytest` (development) | 9.2.0 | Test runner and assertions |
| `pytest-asyncio` (development) | 1.5.0 | Async Python tests |
| `httpx` (development) | 0.29.0 | HTTP/ASGI test client and explicit provider smoke checks |
| `ruff` (development) | 0.17.8 | Linter/import checks |
| `pydantic` (transitive) | 2.14.4 | Request/response model validation |
| `starlette` (transitive) | 1.10.0 | FastAPI's underlying ASGI/web primitives |
| `requests` (transitive) | 2.34.2 | Google verifier's HTTPS certificate transport |

## Frontend packages

Versions are the exact entries in the project's package manifest/lockfile. Only the first five are declared runtime dependencies; the rest support build, development and tests.

| Package | Version | Purpose |
| --- | --- | --- |
| `react` | 19.3.1 | Components and state |
| `react-dom` | 19.3.1 | Render React into browser DOM |
| `react-router-dom` | 7.18.8 | Page routing, navigation and safe return destinations |
| `@tanstack/react-query` | 5.108.8 | API requests, loading/error states and client query invalidation |
| `lucide-react` | 1.94.0 | SVG icons |
| `typescript` | 5.9.3 | Static types and type checks |
| `vite` | 8.4.4 | Development servers and production bundles |
| `@vitejs/plugin-react` | 6.3.1 | React integration in Vite |
| `tailwindcss` | 4.3.5 | CSS utility tooling alongside shared authored CSS/tokens |
| `@tailwindcss/vite` | 4.3.5 | Tailwind's Vite integration |
| `openapi-typescript` | 7.13.0 | Generate frontend types from FastAPI's OpenAPI schema |
| `prettier` | 3.10.3 | Format code and generated types |
| `@playwright/test` | 1.66.1 | Browser, responsive, navigation and deployment UI tests |
| `vitest` | 4.1.12 | Frontend unit test runner |
| `@testing-library/react` | 16.3.3 | Render components in unit tests |
| `@testing-library/user-event` | 14.6.15 | Simulate user interactions in unit tests |
| `@testing-library/jest-dom` | 6.9.1 | DOM-focused assertions |
| `jsdom` | 29.1.1 | Browser-like DOM environment for unit tests |
| `@types/node` | 26.6.12 | Node.js type declarations |
| `@types/react` | 19.3.4 | React type declarations |
| `@types/react-dom` | 19.3.0 | React DOM type declarations |
| `@mermaid-js/mermaid-cli` | 12.2.0 | Render editable architecture diagrams as SVG/PNG |

Google's hosted Identity Services script, the PWA manifest/service worker, and the custom PostgreSQL worker do not add npm/Celery packages. PWA logic is authored in the repository; no PWA plugin, Celery, RQ or Supabase browser client is installed. Optional PDF/document tooling is separate from the application runtime.

## What a migration does, and using another PostgreSQL host

Yes: Alembic runs versioned SQL against the PostgreSQL server selected by `MIGRATION_DATABASE_URL`, falling back to `DATABASE_URL` when absent. It creates/alters tables, indexes, constraints, triggers and any explicitly included data updates. It records the applied revision in `merrycircle.alembic_version`; `upgrade head` applies pending revisions rather than recreating the database on every run. Current code head is `0006`.

Supabase hosts PostgreSQL; the migration mechanism is not Supabase Auth or a Supabase-only feature. Another compatible hosted PostgreSQL service can run the same application, provided schema/roles/grants, PostgreSQL capabilities, TLS and network connectivity are prepared. Both runtime and migration URLs must target that intended database using their respective limited roles. Provider-specific connection settings and role assumptions need review; the initial `merrycircle` schema must already exist before this project's migration environment starts. Supabase-only grants are conditional in the migration scripts.

An empty replacement database needs reviewed schema/role bootstrap and all migrations. Moving existing events/users requires a separately planned backup/restore or data transfer, preservation of IDs, and revision reconciliation. Changing a URL and running migrations does not copy existing data. Back up before applying schema changes; several security/auth migrations intentionally disable automatic downgrade. Autogeneration is a draft, not a substitute for reviewing grants, triggers, data changes and rollout compatibility.

## Diagram sources and regeneration

The server repository owns editable `docs/architecture/mermaid/01-system.mmd`, `02-database.mmd` and `12-current-backend.mmd`; rendered PNG/SVG files replace the existing images. The renderer also copies the system source/image to the sibling frontend so its README has a local, branch-independent image link.

From the frontend: `npm.cmd run diagrams -- 01-system 02-database 12-current-backend`. This uses existing Mermaid/Chrome tools and does not call a cloud service, run migrations or deploy. With no basenames, all existing diagram sources render. Application and test-schema data remain untouched.

References: [Google ID token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token), [PyOTP](https://pyauth.github.io/pyotp/), [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html), [Vercel Build Output API](https://vercel.com/docs/build-output-api), [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/).
