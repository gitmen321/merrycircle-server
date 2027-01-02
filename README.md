![MerryCircle system architecture](docs/architecture/images/01-system.png)

# MerryCircle backend

**Come solo. Find your circle.** MerryCircle helps people arrive alone at small gatherings, understand the first ten minutes, reserve a seat and optionally exchange a gift. One user account can attend or host; administrators use an independent application and authentication realm.

A custom **FastAPI modular monolith**, backed by **Supabase PostgreSQL**, optional **Redis**, **Cloudinary** and a durable PostgreSQL worker. One non-root Docker image supports API, worker, migration and operator processes. Two React/Vite frontends deploy separately on Vercel.

| Link | Destination |
| --- | --- |
| User application | [merrycircle-frontend.vercel.app](https://merrycircle-frontend.vercel.app/) |
| Administrator application | [merrycircle-admin.vercel.app](https://merrycircle-admin.vercel.app/) |
| Frontend source | [gitmen321/merrycircle-frontend](https://github.com/gitmen321/merrycircle-frontend) |
| Swagger UI | [merrycircle-api.onrender.com/docs](https://merrycircle-api.onrender.com/docs) |
| ReDoc / live schema | [ReDoc](https://merrycircle-api.onrender.com/redoc) / [OpenAPI](https://merrycircle-api.onrender.com/openapi.json) |
| Automatic CI | [Server checks](https://github.com/gitmen321/merrycircle-server/actions/workflows/checks.yml) |
| Manual cloud tests | [Cloud database checks](https://github.com/gitmen321/merrycircle-server/actions/workflows/cloud-tests.yml) |

These are configured deployment addresses; free hosting can sleep or be unavailable. Local Swagger is `http://127.0.0.1:8000/docs`. The committed [OpenAPI contract](openapi.json) describes this source revision.

[Architecture SVG](docs/architecture/images/01-system.svg) | [Editable Mermaid](docs/architecture/mermaid/01-system.mmd) | [Database diagram](docs/architecture/images/02-database.svg) | [Backend layers](docs/architecture/images/12-current-backend.svg)

## Stack and dependency choices

| Technology | Why it is here |
| --- | --- |
| Python 3.12, FastAPI, Uvicorn | Typed asynchronous API declarations and an ASGI server |
| Pydantic, pydantic-settings, email-validator | Request/response contracts, validated private configuration and email syntax checks |
| SQLAlchemy 2, Psycopg 3, Alembic | Async PostgreSQL access, explicit transactions/locks and versioned schema changes |
| Supabase PostgreSQL | Hosted relational source of truth; no local database or Supabase Auth dependency |
| redis | Optional TLS cache operations and atomic Lua token buckets |
| google-auth with requests, CacheControl | Official Google ID-token verification and cached verification-key HTTP responses |
| argon2-cffi, pyotp, cryptography | Password hashing, TOTP and Fernet-encrypted administrator MFA secrets |
| cloudinary | Restricted upload signing, provider resource verification and optimized image URLs |
| tzdata | Portable timezone data, including Windows |
| pytest, pytest-asyncio, HTTPX, Ruff | Unit/async/HTTP regression tests and static checks |
| uv, Docker/Compose, GitHub Actions | Frozen installs, reproducible process packaging and hosted verification |

Exact locked versions are in [uv.lock](uv.lock); declared runtime/development dependencies are in [pyproject.toml](pyproject.toml). Provider services remain separate from process packaging: the image contains no PostgreSQL/Redis server or media storage volume.

## Implemented features

| Area | Backend behavior |
| --- | --- |
| User identity | Google Identity Services, one-use nonce challenges, explicit linking, email-claim checks and adult attestation. The user UI is Google-only; password registration/login/recovery APIs are retained. |
| Administrator identity | Independent password account, mandatory TOTP MFA or single-use recovery code, separate cookies/origins/session lifetime. Enrollment and resets are operator-only. |
| Guest and host roles | One ordinary user can attend and organize. Organizer profiles, demo host review and organization permissions govern host actions. |
| Event creation | Theme, essentials, schedule, venue, seats/pricing, visibility, optional gifting, review and publish; drafts and version-checked edits. Server publication validation includes arrival guidance and venue permission. |
| Themes and covers | Stable Christmas, New Year, Coffee and Custom themes; curated illustrations or verified device uploads, focal points and responsive Cloudinary delivery. |
| Discovery | Eligible public events, city/theme/category/date/price/gift filters, stable ordering, keyset pages and conservative Redis caching. |
| Visibility and privacy | Public, unlisted and invitation-only access; explicit private-venue projections based on ownership/membership/booking rules. |
| Organizations | Organization creation and owner/manager/member permissions; management checks current membership. |
| Invitations | Expiring single-use links, revocation, anonymous context, pending context through login and atomic redemption. Redemption does not reserve a seat. |
| Booking | One active booking per guest/event, temporary holds, server-time expiry, capacity locking, stored price quotes and retry-safe reservation. |
| Checkout and refunds | Explicit simulated success/failure, confirmed passes, cancellation rules and deduplicated simulated refunds; integer paise and zero pilot fees. |
| Gifts and interests | Confirmed guests opt in with event-specific interests/hints, update before cutoff, withdraw, and privately reveal a recipient after the host's draw. |
| Host operations | Guest search/list, check-in, statistics, event cancellation and version-checked editing. |
| Inbox and jobs | Transactional jobs, deduplicated notifications, read state, leases, retries, failed-job visibility and maintenance. |
| Administration | Demo host-review decisions, allowlisted directories, event/user suspension/restoration, reports, audit history, simulated revenue/statistics and operations. |
| Operations | Liveness/readiness, migration-aware readiness, structured production logs, request bounds and database/pool timeouts. |

**Host approval is attached to the organizer profile**, not a per-event approval queue. Approved hosts can publish future eligible public gatherings. Publication still validates content, dates, venue permission, host status and review policy. Unlisted/invitation-only events follow their own policy.

Payments/refunds and host verification are explicitly a **pilot simulation**, not real financial processing or identity verification. Automated SMTP/email verification, push delivery, city-event marketing, matchmaking and unsolicited messages are not implemented. Password recovery currently requires offline operator verification/code issuance. No production capacity/SLA claim is made without representative load testing.

## Architecture and source structure

`route -> controller -> service -> repository -> PostgreSQL`

| Layer | Responsibility |
| --- | --- |
| `routes/` | URL/method declarations, typed inputs, response schemas and FastAPI security dependencies |
| `controllers/` | HTTP adaptation, cookies/headers, provider proofs and endpoint-specific rate policies |
| `services/` | Business rules, resource authorization, workflows and safe output projections |
| `repositories/` | Parameterized queries, aggregates, locks, persistence and pagination |
| `database/` | ORM models, pools, shared request transaction and keyset query infrastructure |
| `auth/`, `policies/` | Password/Google/session/MFA helpers and named inbound attempt policies |
| `domain/`, `schemas/` | Pure rules, identity context, simulator/serialization and Pydantic API contracts |
| `integrations/` | Cloudinary provider details |
| `middleware/`, `core/` | Request bounds, safe errors/logs, configuration, Redis and rate algorithms |
| `jobs/`, `commands/` | Durable worker/lifecycle and explicit operator/development commands |
| `migrations/`, `tests/`, `scripts/` | Alembic history, automated verification, exporters and container entry points |

The database dependency owns commit/rollback; feature repositories share its AsyncSession. Services do not execute SQL or import HTTP/rate infrastructure. ORM objects remain internal entities: this is a pragmatic layered monolith, not independently deployable microservices or a fully detached domain model. Classes encapsulate dependencies; pure calculations stay functions.

[File-by-file guide](docs/BACKEND_GUIDE.md) | [Layering decision](docs/architecture/LAYERING_DECISION.md) | [Endpoint-to-source map](docs/ENDPOINT_MAP.md)

## Authentication, authorization and security

### Google, passwords and opaque sessions

Google supplies a signed ID token as identity proof. Python `google-auth` verifies signature, issuer, audience, expiry and relevant claims. The application checks a short-lived purpose-specific nonce and explicit account-linking rules. Existing same-email password accounts are not silently taken over. Google authentication does not grant another person's booking or administrator privileges.

After login, MerryCircle issues its own opaque session, stores the token digest in PostgreSQL and sends the raw token in an HttpOnly cookie. This is **not JWT bearer-session authentication**, and Supabase is used for PostgreSQL, not Supabase Auth. The Google client ID is public configuration; this ID-token flow does not use a client secret.

| Realm | Cookie | Lifetime/checks |
| --- | --- | --- |
| Guest/host | `mc_web` | Seven-day absolute lifetime; expiry, revocation, category and suspension checked server-side |
| Administrator | `mc_admin` | Eight-hour absolute lifetime, 30-minute idle limit, active MFA enrollment/version and admin category |
| Anonymous context | Realm-specific cookie | Thirty-minute bootstrap for CSRF/challenges/pending invitations; not authenticated access |

Login rotates sessions and revokes the previous one. User/admin rows, passwords and cookies are independent; one normalized email may exist in both realms with distinct IDs/passwords. Public signup cannot create admins; the database permits one administrator. There is no administrator-to-guest impersonation feature.

Passwords use Argon2id; unknown-account login still checks a dummy hash to avoid a trivial fast account oracle. PyOTP verifies TOTP with replay protection. Fernet encrypts MFA secrets with the private `ADMIN_MFA_ENCRYPTION_KEY`. Account/recovery locks protect accepted OTP steps and one-use recovery codes. Operator enrollment/reset revokes relevant sessions.

### Request/data protections

| Protection | Implementation |
| --- | --- |
| Authentication | `CTX` resolves identity; `USER` requires the web realm; `ADMIN` requires the separate administrator realm. Public browsing/health/config are intentional exceptions. |
| Authorization / IDOR | Services recheck ownership, organization membership, booking ownership and invitation access. Changing a UUID does not grant permission. |
| Origin / CSRF | Exact separate user/admin allowlists; mutations need a valid session, allowed Origin and matching `X-CSRF-Token`. Production cookies are Secure, HttpOnly and SameSite=Lax. |
| SQL injection | Bound SQLAlchemy parameters; allowlisted directories, actions and ordering. Migration/operator SQL is separate from user-controlled input. |
| Private fields | Explicit projections exclude unauthorized venue details, invitation secrets, auth fields and private gift results. |
| Brute force / abuse | Independent PostgreSQL budgets plus Redis token buckets; tighter auth, recovery, Google and media limits. |
| Resource exhaustion | Default 64 KiB body, 4 KiB query string and 10-second body-read deadline; bounded pools, connection/statement/lock timeouts. |
| Proxy identity | Uvicorn rewriting is disabled; only configured ingress CIDRs are trusted. Never trust all forwarded addresses. |
| Errors and logs | Centralized safe production errors; development-only details; request IDs retained in headers/logs. No bodies, credentials, private addresses or gift results in logs. |
| Containers | Non-root UID/GID 10001, production-only dependencies, context/source allowlists, read-only/capability restrictions in Compose and separate migration settings. |

The two Vercel projects proxy their own `/api`: the user project blocks admin paths; the admin proxy permits only admin APIs. Backend guards remain authoritative. Swagger is documentation, not an auth bypass: authenticated mutations still require the correct realm/session, Origin and CSRF token. Do not loosen these checks for Swagger.

[Administrator security](docs/ADMIN_SECURITY.md) | [Google setup](docs/GOOGLE_SIGNIN.md) | [Security model](docs/architecture/SECURITY.md)

## Transactions, race conditions and idempotency

PostgreSQL is the source of truth for capacity, authorization, payments, invitations, gifts and jobs. Each request/task has its own session; participating repositories share its transaction. Success commits; exceptions roll back. Cache invalidation happens only **after commit**.

Critical booking operations lock the event before dependent booking mutations. Database time expires holds before inventory checks. Unique/check/foreign-key constraints backstop service rules. Event edits compare an expected version under the lock.

| Transition | Protection |
| --- | --- |
| Seat reservation | Event lock, live hold expiry, occupied count and one-active-booking constraint |
| Mutation retry | Actor/operation/key uniqueness, payload fingerprint and idempotency-row lock |
| Checkout vs cancellation | Locked transition and unique payment/refund relationships |
| Concurrent edits | Expected-version check; stale edits fail rather than overwrite |
| Check-in vs cancellation | Serialized state checks and one check-in per booking |
| Invitation redemption | Event/invitation state locking and unique redemption |
| Gift draw | Event serialization, unique giver/recipient constraints, no self-assignment or completed-draw reshuffle |
| MFA/recovery reuse | Locked account/recovery state and replay/used checks |
| Worker competition | `FOR UPDATE SKIP LOCKED`, lease matching and deduplicated inbox writes |

Retry-safe commands require **`Idempotency-Key`**. A request fingerprint binds the key to its payload, actor and operation. Same-key/same-payload retries return the recorded result; different-payload reuse is rejected. Authorization is repeated on replay. Records expire after seven days and maintenance cleans them. Keep the same key across uncertain retries. This does not promise exactly-once execution across arbitrary external providers: current payments are simulated and notifications use deduplication. Follow [the command workflow](app/services/shared.py) and [its repository locks](app/repositories/shared.py) to inspect the implementation.

[Concurrency design](docs/architecture/BOOKING_CONCURRENCY.md) | [Booking states](docs/architecture/images/05-booking-lifecycle.svg) | [Last-seat sequence](docs/architecture/images/06-last-seat.svg) | [Verification evidence](docs/evidence/LAYERED_REFACTOR.md)

## PostgreSQL, indexing and pagination

PostgreSQL runs in Supabase; local PostgreSQL/SQLite fallbacks are intentionally unsupported. Runtime permissions are limited, with append-only audit access. Migration credentials are separate; neither role is a server administrator. Connections require TLS. Use the actual Supabase session-pooler address where direct IPv6 connectivity is unavailable.

Each runtime process has a **2-connection pool + 1 overflow**, plus a separate one-connection rate-budget pool. Replicas multiply those limits; budget database capacity before increasing processes. Pool, connection, statement and lock timeouts bound waits.

| Query/invariant | Representative indexes |
| --- | --- |
| Eligible public date/city discovery | Partial `events_public_discovery`, `events_public_city` with normalized city ordering |
| Host/organization/admin events | `events_host_order`, `events_organization_order`, `events_admin_order`, `events_status_order` |
| Inventory and guest plans | `bookings_event_state`, `bookings_user_order`, partial unique `one_active_booking` |
| Inbox, attendees and admin pages | `notifications_user_order`, `bookings_attendee_order`, `reviews_state_order`, `users_admin_order`, `bookings_admin_order` |
| Integrity/retries | Realm/email, singleton admin and actor/operation/key uniqueness; invitation/payment/refund/gift constraints |

Migrations `0003`/`0004` add/align hot indexes with keyset tuples. `0004` builds replacement indexes concurrently, verifies them and swaps them. Indexes are not a blanket optimization for every filter combination or substring search: query-plan tests and slow-query observations are the evidence. Current schema head: **0006**.

Growing discovery, host-event, booking, attendee, notification and admin lists support **`pagination=cursor`**: stable `(sort_value, id)` seek boundaries and `LIMIT page_size + 1` avoid deep OFFSET and automatic exact counts. `include_total=true` opts into a count; page size is capped at 100. A bounded legacy numbered-page adapter remains for older clients.

Cursors expire after one hour and are HMAC-bound to endpoint/account/filters/order/page size. They are not credentials or encrypted private records. Permissions are rechecked, and mutable sort/filter values mean browsing is not a frozen snapshot. Event/booking views batch related venues, hosts, covers, payments and check-ins instead of per-row queries. User activity writes are coalesced; admin activity retains stricter idle tracking.

[Query/index evidence](docs/PERFORMANCE_PART2.md) | [Database schema](docs/architecture/DATABASE_SCHEMA.md)

## Redis caching and rate limiting

### Conservative discovery cache

Only the **first cursor discovery page without exact totals** is cacheable. Cache values contain IDs/metadata scoped by filter/order/page size/account. PostgreSQL still rechecks current eligibility/filters on a hit; seats, prices, permissions and private projections are rebuilt from current data.

| Default | Value/behavior |
| --- | --- |
| TTL / entries / payload | 30 seconds / 500-entry bounded LRU / 64 KiB maximum |
| Concurrent invalidation | Redis epoch plus local generation checks reject late fills |
| Writes | Invalidate after successful commit; rolled-back changes do not invalidate |
| Redis failure | Short operation timeout/circuit breaker; reads use PostgreSQL |
| Failed invalidation | Discovery membership may remain stale until TTL, with live eligibility rechecks |

Sessions, addresses, invitation secrets, payments and gift-recipient responses are not cached. Private/no-store HTTP headers are independent of this server cache. It reduces some database work; it is not a whole-response cache or an instant-page guarantee.

### Brute-force and request budgets

Every protected attempt first consumes a **PostgreSQL fixed-window counter in an independent committed transaction**. A failed login/business rollback cannot erase the attempt. Redis adds an atomic Lua **token bucket** using Redis server time. Both apply while Redis is healthy; PostgreSQL remains authoritative through Redis outage/restart. PostgreSQL failure cannot safely authorize protected operations.

| Scope | Budget |
| --- | --- |
| Login IP / account+IP+realm | 30 / 15 minutes; 5 / 15 minutes |
| Admin MFA | 10 / 15 minutes after valid password verification |
| Registration / session issuance | 5 / hour; 30 / minute |
| Recovery IP / token | 10 / 30 minutes; 5 / 30 minutes |
| Google challenge / subject+IP / link | 30 / 15 minutes; 5 / 15 minutes; 5 / 15 minutes |
| Reads, anonymous / authenticated | 120 / minute; 300 / minute |
| Mutations, anonymous / authenticated | 30 / minute; 60 / minute |
| Cover upload / verification | 10 / hour; 30 / hour |

Storage is one hashed-scope/time-bucket counter, not a request log. Cleanup is bounded and worker maintenance provides a second path. Unlimited distinct abusive identities can still grow storage; monitor it. Application LRU evicts cache entries explicitly; keep provider policy appropriate for rate state.

[Redis behavior and diagnostics](docs/REDIS_PART3.md)

## Cloudinary storage and image optimization

1. An authorized host requests a cover upload intent for a draft/event.
2. The backend checks access/rate budgets, stores a pending asset and returns restricted signed parameters.
3. The browser sends bytes directly to Cloudinary, keeping large images out of FastAPI buffering/PostgreSQL.
4. Completion checks ownership/expiry and verifies the expected public ID, resource type, format, dimensions, bytes and version with Cloudinary.
5. PostgreSQL stores asset reference/public ID, version, dimensions and state. Event responses generate HTTPS delivery URLs/srcsets from that metadata, not image bytes or arbitrary remote URLs.
6. Responsive 480/800/1200-width variants use automatic format/quality and bounded resizing; frontend object-fit/focal points handle card crops while preserving the original ratio.

Still JPEG/PNG/WebP photos are limited to **8 MiB / 25 megapixels**. The API secret stays server-side; preset/public-ID/overwrite choices are constrained. Pending/unowned assets cannot be attached as ready covers. Curated/generated photos remain labelled illustrations, not actual attendees. Signed upload authorization does not replace completion verification.

[Provider adapter](app/integrations/cloudinary.py) | [Media workflow](app/services/media.py) | [Cloudinary setup](docs/hosting/CLOUDINARY.md)

## Durable worker and maintenance

Business transactions enqueue jobs with dedupe keys. The worker claims available/expired-lease jobs with `FOR UPDATE SKIP LOCKED`, assigns a **60-second lease**, writes a deduplicated inbox record and completes the job. Bounded exponential retries become failed after five attempts. Admin failure views omit private payloads.

Inbox scenarios include booking confirmation, changed/cancelled events, review decisions, changed access and gift availability/intervention. Recipient/address details never enter notification text. Maintenance expires holds, completes ended events, cleans retained job/notification/session/recovery/rate/idempotency data and expires old gift-interest snapshots.

This is a **PostgreSQL-backed worker**, not Celery, Redis Queue, SMTP or an external broker. It can run standalone or as the existing optional hosted API task. Avoid deliberately running both modes just to duplicate polling. Free-service sleep pauses embedded jobs; there is no always-on email/delivery guarantee.

## Containers

Docker is prepared for a capable host/CI. It was **not started or built on the low-memory workstation**; real Docker builds and smoke checks run on GitHub-hosted machines.

| File | Purpose |
| --- | --- |
| `Dockerfile` | Multi-stage Python 3.12, pinned uv, frozen production dependencies, non-root runtime; no dependency installer in the final image |
| `.dockerignore` | Context allowlist and nested environment/key exclusions |
| `compose.yaml` | Read-only API/worker and opt-in migration command; no PostgreSQL/Redis container |
| `scripts/container-entrypoint.py` | Explicit api/worker/migrate/cli roles; validated port and direct exec without a shell |
| `scripts/container-healthcheck.py` | API liveness on the actual platform PORT |

Environment templates are not tracked. `.env*`/`*.env*` files and secrets are Git-ignored and excluded from images. Removing the old public placeholder template does not rewrite Git history. Never put real credentials into Docker build arguments, Dockerfile ENV or committed Compose values.

### Supply settings privately

Use the host's secret store. Compose reads private `.env.runtime` / `.env.migrations`, or paths selected with `MERRYCIRCLE_RUNTIME_ENV_FILE` / `MERRYCIRCLE_MIGRATION_ENV_FILE`. Restrict private file access to the deployment/operator account. No environment example files need to be copied from GitHub.

| Setting | Purpose |
| --- | --- |
| `DATABASE_URL` | Runtime Supabase Psycopg SQLAlchemy connection with TLS and limited runtime role |
| `MIGRATION_DATABASE_URL` | Operator connection only in migration process settings; never API/worker containers |
| `ENVIRONMENT`, `SECRET_KEY`, `COOKIE_SECURE` | Production mode, stable random 32+ character secret and secure cookies |
| `ALLOWED_ORIGINS`, `ADMIN_ALLOWED_ORIGINS` | JSON arrays of exact, separate public user/admin origins |
| `ADMIN_MFA_ENCRYPTION_KEY` | Backed-up Fernet key matching enrolled administrators |
| `GOOGLE_CLIENT_ID` | Public OAuth Web client ID with matching Google JavaScript origins |
| `REDIS_URL` | Optional TLS rediss endpoint; absent means PostgreSQL fallback |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `CLOUDINARY_UPLOAD_PRESET`, `CLOUDINARY_COVER_FOLDER` | Provider account/preset and environment-specific folder |
| `LOG_TO_STDOUT`, `RELEASE`, `WORKER_POLL_SECONDS` | Logging destination, release identifier and polling |
| `TRUSTED_PROXY_CIDRS` | Verified ingress networks only |
| `CACHE_ENABLED`, `CACHE_TTL_SECONDS`, `CACHE_MAX_ENTRIES` | Existing optional bounded-cache controls |

[Settings validation](app/core/config.py) documents defaults. A migration-only file can contain its migration URL with unrelated settings left at defaults; if it explicitly selects production, it must meet production validation too. Runtime files must not contain migration/test credentials. Compose forces port 8000 and disables embedded workers. Direct image deployment honors the platform PORT.

### Commands for the intended container host

Run these there, not on the low-memory workstation:

```sh
docker build --target runtime -t merrycircle-server:local .

# Explicit operator step only when the release needs a schema migration:
docker compose --profile tools run --rm migrate

docker compose up -d api worker
docker compose ps
docker compose logs --tail 100 api worker
```

The API publishes only to host loopback by default; place HTTPS ingress/reverse proxy in front. Compose starts no local database/cache. Coordinate/back up schema-changing releases and never run migrations concurrently. Current head: 0006. Startup does not migrate or seed automatically.

```sh
docker compose --profile tools run --rm migrate migrate current
docker compose --profile tools run --rm migrate migrate heads
docker compose run --rm api cli --help
docker compose down
```

Operator commands writing `.local` need an explicitly mounted private writable directory. Do not make the whole application filesystem writable for recovery-code output. The image probes liveness; ingress/deploy readiness uses `/health/ready`. Worker containers have no HTTP port/API health check: monitor job progress/retries/failures. A direct `docker run ... worker` needs its API health check disabled; Compose already does this.

The existing Render Python deployment is unchanged. To deliberately switch to Docker, select this Dockerfile/runtime target, keep its default api command, supply private production settings and use `/health/ready`. A separate worker needs its own hosting process/resources; the free pilot can retain the existing embedded worker when a separate service is unavailable. Frontends stay on Vercel.

[Hosting guide](docs/HOSTING_RENDER_VERCEL.md) | [Separate Vercel applications](docs/ADMIN_SECURITY.md) | [Docker build guidance](https://docs.docker.com/build/building/best-practices/) | [uv Docker integration](https://docs.astral.sh/uv/guides/integration/docker/)

## Run locally without Docker

Keep the existing private settings. Fresh checkouts need Python 3.12 and obtain configuration privately; there is no committed template to copy. If uv is not already installed, bootstrap the pinned tool in the ignored `.tools` environment:

```powershell
cd C:\Users\Lenovo\projects\event_organizer\server
python -m venv .tools
.\.tools\Scripts\python.exe -m pip install uv==0.14.0
.\.tools\Scripts\uv.exe sync --frozen
.\.venv\Scripts\python.exe run.py

# Another terminal, only when not using the embedded worker:
.\.venv\Scripts\python.exe -m app.worker
```

The Windows runner selects the Psycopg-compatible event loop. PostgreSQL remains hosted in Supabase. Local Swagger: `http://127.0.0.1:8000/docs`.

```powershell
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic current
# Only for a coordinated schema-changing release, using operator credentials:
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Alembic applies versioned queries to the configured cloud PostgreSQL database, not a local filesystem database. Another PostgreSQL host would require compatible permissions/TLS/connectivity and migration verification; PostgreSQL-specific locks/indexes/job queries remain PostgreSQL-specific.

## Tests and CI

```powershell
.\.venv\Scripts\python.exe -m pytest -m "not integration" -q
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\python.exe scripts/export-openapi.py
.\.venv\Scripts\python.exe scripts/export-endpoint-map.py --check

# Explicit isolated cloud suite:
$env:TEST_DATABASE_CONFIRM_ISOLATED='true'
.\.venv\Scripts\python.exe -m pytest -m integration -q
```

### Automatic checks and manual cloud checks

| Trigger | Checks |
| --- | --- |
| Every push / pull request | Unit tests, lint, production imports, OpenAPI/source-map checks and Docker build/security smoke |
| Manual: suite `all` | Five race/idempotency tests, then all remaining database/security/migration tests |
| Manual: suite `races` | The five contention tests only, for focused diagnosis |

Automatic CI does not connect to Supabase or receive the test database secret. Newer commits cancel superseded fast checks on the same branch. Cloud checks have their own serialized concurrency group and do not block normal CI.

To run the database suite:

1. Merge the workflow change into the default branch so GitHub exposes its manual trigger.
2. Open **Actions -> Cloud database checks -> Run workflow**.
3. Select the branch to test and choose **all** for release/database-change verification, or **races** for focused diagnosis.
4. Expand the separate race and remaining-tests steps. Verbose, unbuffered output shows each test name/result; the job has a 60-minute timeout.

The CLI equivalent, after the workflow exists on the default branch:

```sh
gh workflow run cloud-tests.yml --ref main -f suite=all
```

Run the full manual suite before a planned release or schema change. Release/deployment coordination remains manual; this optional workflow is not an automatic deployment gate.

Only `merrycircle_test` is reset/rehearsed. Test engines require the fixed mapping and reject SQL mentioning the application schema before execution. Application tables are not reset. Tests share PostgreSQL CPU/I/O/connections with the app; a separate test-only role/project would strengthen isolation. Do not overlap local cloud tests with a manual GitHub cloud run.

The manual workflow uses the existing encrypted `TEST_DATABASE_URL` repository secret; it is never committed or printed. IPv4-only runners use the verified TLS session pooler. Missing secret configuration fails the manual run visibly. Repository write access is required to start a manual workflow.

The test harness retains eight application connections, one rate-budget connection and a 120-second queue allowance for the slow hosted connection. Production retains its smaller pools and five-second admission timeout. Race assertions remain strict: three successful reservations for three seats, other completed attempts sold out, and no duplicate payments/jobs/refunds. See [the isolation/failure analysis](docs/evidence/CI_TEST_ISOLATION.md).

| Suite | Coverage |
| --- | --- |
| Unit/domain/security | Business/input rules, cookies/session lifetime, Google verification, MFA, safe errors and logs |
| Architecture | Layer boundaries, shared session, resolved persistence references and controller collisions |
| Cloud workflows | Ownership/privacy/realms, invitations, booking/refunds, gifts, worker leases and moderation |
| [Race conditions](tests/test_cloud_races.py) | Twelve guests/three holds; retry deduplication; checkout/cancel; concurrent edits; check-in/cancel |
| Performance | Index plans, cursor scopes/filter access, bounded queries and cached-ID revalidation |
| Migrations | Actual auth/Google migration SQL rehearsed in rolled-back isolated-schema transactions |
| Redis | Outage fallback; separately opted-in TTL/LRU/invalidation/token bucket with random temporary keys |
| Cloudinary | Synthetic provider responses; real upload/delete remains a separate explicit opt-in |
| Containers | Port/exec/role/migration guards plus actual hosted image build, private-file canaries, non-root/read-only checks and HTTP probes |

Docker runs on GitHub's runner, not this workstation. CI does not deploy or run production migrations. OpenAPI and the generated endpoint map are checked for drift. Frontend API types are generated in the separate repository; do not hand-edit them.

[Refactor results](docs/evidence/LAYERED_REFACTOR.md) | [Container/CI results](docs/evidence/CONTAINERIZATION.md)

Passing tests cover defined cases, not unlimited traffic or every possible defect. Manual acceptance should still exercise Google login, guest/host journeys, private invitation/booking/gift views and administrator MFA/moderation before rollout.

## Logs and operations

Production emits allowlisted JSON to stdout: startup flags, request IDs, route templates, durations/status, slow-query operation, cache/rate outcomes and worker retries. Logs exclude credentials, bodies/query strings, private addresses and gift results. Development can use rotating files. Request IDs remain in response headers/logs even when the production UI hides debugging IDs.

- `/health/live`: process liveness without dependency checks.
- `/health/ready`: bounded database/schema compatibility check; safe 503 on unavailability.
- Readiness derives its required revision from committed migrations; current head is 0006.
- Monitor pool waits, slow queries, rate storage, worker failures and provider errors before scaling.
- Redis is optional; PostgreSQL is required. Free-service cold starts/sleep affect availability/jobs.
- Back up stable secrets and the MFA key privately; uncoordinated changes can invalidate cursors/sessions or prevent secret decryption.

[Dependencies/commands](docs/STACK_AND_OPERATIONS.md) | [Detailed architecture](docs/architecture/CURRENT_BACKEND_ARCHITECTURE.md) | [Plain-language workflow PDFs](output/pdf)

## Complete endpoint inventory

All **64 application method/path definitions** follow, grouped by route module. `USER` requires the guest/host realm; `ADMIN` requires the administrator realm; `CTX` resolves optional identity plus request security and resource-specific service checks. Health is unauthenticated. See [the source map](docs/ENDPOINT_MAP.md) and Swagger for exact bodies, responses and status codes.

Admin directories are allowlisted: users, organizers, organizations, events, bookings, reviews, reports, audit and jobs. Moderation supports user/event suspend/restore and report resolution; dynamic URLs are not arbitrary database/function access. Host-review decisions stay labelled demo approval/rejection.

<!-- ENDPOINT_INVENTORY_START -->
### admin.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/admin/statistics` | `ADMIN` | Admin Statistics |
| `GET /api/v1/admin/revenue` | `ADMIN` | Admin Statistics |
| `GET /api/v1/admin/{directory}` | `ADMIN` | Directory List |
| `GET /api/v1/admin/{directory}/{record_id}` | `ADMIN` | Directory Detail |
| `POST /api/v1/admin/reviews/{review_id}/decision` | `ADMIN` | Review Decision |
| `POST /api/v1/admin/{directory}/{record_id}/{action_name}` | `ADMIN` | Moderate |

### auth.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/auth/session` | `CTX` | Current Session |
| `GET /api/v1/admin/auth/session` | `CTX` | Current Session |
| `POST /api/v1/auth/register` | `CTX` | Register |
| `POST /api/v1/auth/login` | `CTX` | Login |
| `POST /api/v1/admin/auth/login` | `CTX` | Admin Login |
| `POST /api/v1/auth/logout` | `CTX` | Logout |
| `POST /api/v1/admin/auth/logout` | `CTX` | Logout |
| `POST /api/v1/auth/recovery/complete` | `CTX` | Complete Recovery |

### bookings.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/me/bookings` | `USER` | My Bookings |
| `GET /api/v1/bookings/{booking_id}` | `USER` | Booking Detail |
| `POST /api/v1/events/{event_id}/bookings` | `USER` | Reserve |
| `POST /api/v1/bookings/{booking_id}/simulated-checkout` | `USER` | Checkout |
| `POST /api/v1/bookings/{booking_id}/cancel` | `USER` | Cancel Booking |

### events.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/events` | `CTX` | Discovery |
| `GET /api/v1/events/{event_id}` | `CTX` | Detail |
| `POST /api/v1/events/{event_id}/reports` | `USER` | Report |

### gifts.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/events/{event_id}/gift-status` | `USER` | Gift Status |
| `PUT /api/v1/events/{event_id}/gift-enrollment` | `USER` | Enroll |
| `DELETE /api/v1/events/{event_id}/gift-enrollment` | `USER` | Leave |
| `GET /api/v1/events/{event_id}/my-recipient` | `USER` | Recipient |
| `POST /api/v1/events/{event_id}/gift-withdrawal` | `USER` | Withdrawal |

### google_auth.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/auth/google/config` | `CTX` | Config |
| `POST /api/v1/auth/google/challenge` | `CTX` | Challenge |
| `POST /api/v1/auth/google/login` | `CTX` | Login |
| `GET /api/v1/auth/google/status` | `USER` | Status |
| `POST /api/v1/auth/google/link` | `USER` | Link |

### health.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /health/live` | `None (health/config)` | Live |
| `GET /health/ready` | `None (health/config)` | Ready |

### invitations.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `POST /api/v1/invitations/context` | `CTX` | Invitation Context |
| `POST /api/v1/invitations/redeem` | `USER` | Redeem Invitation |

### media.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `POST /api/v1/media/covers/upload-intents` | `USER` | Create Intent |
| `POST /api/v1/media/covers/{asset_id}/complete` | `USER` | Complete |

### notifications.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/notifications` | `USER` | Notifications |
| `PATCH /api/v1/notifications/{notification_id}` | `USER` | Read Notification |

### organizations.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/organizations` | `USER` | Organizations |
| `POST /api/v1/organizations` | `USER` | Create Organization |
| `GET /api/v1/organizations/{org_id}` | `USER` | Organization Detail |
| `PATCH /api/v1/organizations/{org_id}` | `USER` | Update Organization |
| `POST /api/v1/organizations/{org_id}/members` | `USER` | Add Member |
| `PATCH /api/v1/organizations/{org_id}/members/{member_id}` | `USER` | Edit Member |
| `DELETE /api/v1/organizations/{org_id}/members/{member_id}` | `USER` | Remove Member |

### organizers.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/me/organizer-profile` | `USER` | My Organizer |
| `PUT /api/v1/me/organizer-profile` | `USER` | Save Organizer |
| `POST /api/v1/me/organizer-reviews` | `USER` | Request Review |
| `GET /api/v1/host/events` | `USER` | Host Events |
| `POST /api/v1/events` | `USER` | Create Event |
| `PATCH /api/v1/events/{event_id}` | `USER` | Edit Event |
| `POST /api/v1/events/{event_id}/publish` | `USER` | Publish |
| `GET /api/v1/events/{event_id}/invitations` | `USER` | Invitations |
| `POST /api/v1/events/{event_id}/invitations` | `USER` | Create Invitation |
| `DELETE /api/v1/invitations/{invitation_id}` | `USER` | Revoke Invitation |
| `POST /api/v1/events/{event_id}/cancel` | `USER` | Cancel Event |
| `GET /api/v1/events/{event_id}/attendees` | `USER` | Attendees |
| `POST /api/v1/bookings/{booking_id}/check-in` | `USER` | Check In |
| `GET /api/v1/events/{event_id}/statistics` | `USER` | Event Statistics |
| `POST /api/v1/events/{event_id}/gift-draw` | `USER` | Draw |

### users.py

| Method and path | Access | Operation |
| --- | --- | --- |
| `GET /api/v1/me` | `USER` | Me |
| `PATCH /api/v1/me` | `USER` | Edit Me |
<!-- ENDPOINT_INVENTORY_END -->

Framework `/docs`, `/redoc` and `/openapi.json` are additional documentation endpoints. Every application endpoint remains subject to validation, authorization and state rules.

Developer contact: [raazraz621@gmail.com](mailto:raazraz621@gmail.com), not a default administrator credential.
