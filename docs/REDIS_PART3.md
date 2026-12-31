# Redis and PostgreSQL protections: local testing

The PostgreSQL fixed-window limiter remains authoritative on every attempt, including when Redis is
healthy. Redis adds an atomic token bucket using its own clock. Its outage or restart cannot reset the
PostgreSQL budget. Redis failure does not cause an application-wide failure; if PostgreSQL itself is
unavailable, protected operations cannot safely proceed and return the existing temporary error.

Existing login, recovery, registration, upload and mutation budgets remain. GET business APIs also
have a shared 120/minute anonymous budget per resolved client identity and 300/minute per signed-in
account/app kind. Session bootstrap retains its separate issuance budget; health probes remain outside
these limits. Proxy identity configuration from Part 1 still applies. Tune these policies from observed
traffic; the PostgreSQL fixed windows can permit boundary bursts while Redis adds smoother token refill.

Rate storage contains a hashed scope, window timestamp and counter, not one row per request. Requests
in the same window increment one row. Successful traffic triggers bounded cleanup at most once per minute
(up to 2,000 expired rows per batch, retaining two days). Existing worker maintenance also removes expired
buckets. Growth depends on distinct active identities/windows and is not an unlimited request log.
This is not a hard storage quota under unlimited abusive identities. Monitor database size; do not claim
the table cannot fill. The small per-request PostgreSQL counter transaction is the availability/security
tradeoff, rather than independent counter stores that reset allowances during failover.

On 2026-12-25, the application rate table contained two rows and occupied 57,344 bytes including indexes.
This includes PostgreSQL page overhead, not a per-row size estimate. Deletes make space reusable after
normal PostgreSQL vacuuming; physical files need not shrink immediately. No identity values were read.

Files:

- `app/core/rate_limit.py`: rate algorithm and Redis token bucket; `app/repositories/rate_limits.py`: PostgreSQL counters and bounded cleanup.
- `app/core/redis_cache.py`: TLS Redis client, short timeouts, circuit breaker, TTL, bounded LRU and epochs.
- `app/repositories/events.py`: discovery query/cache integration and fresh eligibility checks; `app/services/events.py`: input policy and safe views.
- `app/database/connection.py`: invalidation after successful mutation commit.
- `app/auth/dependencies.py`: marks mutation transactions for invalidation.
- `app/middleware/cache.py`: browser no-store policy, separate from server-side caching.

Only first-page discovery IDs and pagination metadata are cached. Rows are rechecked against the original
database filters on every hit; seats, prices, permissions and venue projections are rebuilt from live
data. No private venue, session, invitation, recipient or payment response is cached. Other pages and
exact-total queries bypass caching. This conservative cache does not eliminate all discovery queries;
measure end-to-end latency before claiming speed gains.

Defaults: TTL 30 seconds, 500 entries, maximum 64 KiB per payload. LRU eviction applies to cache entries
only. Keep provider eviction disabled to preserve rate counters, which have independent expirations.
Writes use a Redis epoch so an in-flight reader cannot repopulate data invalidated by another process.
API mutations invalidate broadly after commit, including host approval and moderation. Rollbacks do not
invalidate. Direct SQL/operator changes rely on TTL. During failed invalidation, new public discovery may
be stale up to the TTL, but fresh eligibility checks prevent a removed event bypassing its access rules.

Redis operations have a 500 ms deadline and four bounded connections. After a failure, requests bypass
Redis for TTL+1 seconds, ensuring old entries expire before reentry. Error logs contain only a safe code,
never the connection URL. A first failing operation may incur that bounded delay. Cache fallback reads
PostgreSQL; rate fallback retains its normal database protections. Cache invalidation uses bounded Lua
work (at most the configured entry limit); no FLUSHDB, global key scans or provider setting changes.

Local `.env` (keep your existing secret URL):

```dotenv
REDIS_URL=rediss://<private-connection-details>
CACHE_ENABLED=true
CACHE_TTL_SECONDS=30
CACHE_MAX_ENTRIES=500
```

The environment prefix separates development/test/production; share one database only if you understand
the provider quota is shared. Rate limiting still uses Redis when CACHE_ENABLED=false. To disable all
Redis use for an outage drill, temporarily remove REDIS_URL from local configuration and restart, then
restore it afterward. Never edit production credentials for a local drill.

```powershell
cd C:\Users\Lenovo\projects\event_organizer\server
..\.venv\Scripts\uv.exe sync --frozen
.\.venv\Scripts\python.exe run.py
```

Browse discovery, book a disposable simulated seat, refresh and verify live seat counts. Edit/publish or
cancel an event and verify discovery changes. During a local Redis outage, those actions should continue
through PostgreSQL and excessive login attempts should still return 429.

Tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -m 'not integration' -q
$env:TEST_REDIS_CONFIRM='true'
.\.venv\Scripts\python.exe -m pytest tests/test_redis_cache.py -q
# Uses random isolated Redis keys and deletes only those keys.
$env:TEST_DATABASE_CONFIRM_ISOLATED='true'
.\.venv\Scripts\python.exe -m pytest -m integration -q
# Resets only merrycircle_test; do not run two cloud suites together.
```

Ordinary tests disable Redis to avoid touching shared rate budgets. The explicit live Redis test verifies
TTL expiry, LRU, concurrent consumption and stale-fill rejection. Test-outage cases use a deliberately
failing client, not disruption of your real Redis service. No paid infrastructure is introduced. The
50-active-user production capacity goal still requires a separate representative load test; these checks
are correctness tests, not a capacity guarantee. Test locally before deploying this branch.

Observe safe `CACHE_HIT`, `CACHE_MISS` and `REDIS_CACHE_BYPASS` log codes and provider command usage.
Lua commands also consume the provider's command allowance. If the allowance is exhausted, the Redis
operations follow the same database fallback. This does not make sustained traffic unlimited or free.

### Production log diagnostics

Production now always sends the MerryCircle logger to stdout, even if LOG_TO_STDOUT is omitted or false.
Repeated configuration does not duplicate handlers, and a previous file handler is replaced when the
destination changes. Startup re-enables the application logger and emits BACKEND_STARTUP with safe
environment, log_destination, redis_configured and cache_enabled fields. These booleans do not disclose
the Redis URL and redis_configured=true alone does not prove a successful Redis connection.

RATE_LIMIT_ALLOWED with backend=postgres_and_redis confirms successful Redis token checks.
RATE_LIMIT_POSTGRES_ONLY identifies fallback. RATE_LIMIT_BLOCKED identifies the rejecting backend.
REDIS_NOT_CONFIGURED is reported once when the URL is missing. CACHE_SKIPPED identifies discovery
requests excluded from caching, such as legacy pagination or later pages. Existing cache hit/miss/error
events remain available. Development print statements remain disabled in production.

On the follow-up deployment investigation, the live frontend bundle included cursor navigation. A public
API request returned 200, but the Redis database configured locally had zero production cache/rate keys
immediately afterward. This establishes no activity in that inspected database, not that Render has the
same Redis URL. Check BACKEND_STARTUP first, then the Redis/fallback decision codes in Render logs.

## Verification (2026-12-25)

- 92 unit/static tests passed, including commit-only invalidation, rollback preservation, circuit
  bypass and cursor validation. Ruff, lockfile checks and unchanged OpenAPI verification passed.
- 46 cloud integration tests passed; one optional live Cloudinary upload test was skipped. This includes
  simulated booking with Redis unavailable, live seat counts on cache hits, draft visibility, and all
  existing booking/refund/invitation/gift races.
- An opt-in live Redis run used random isolated keys to confirm TTL expiry, LRU, stale-fill rejection
  and concurrent token consumption. Those test keys were deleted afterward; no global flush occurred.
- Two local app requests against real Supabase/Redis produced CACHE_MISS then CACHE_HIT and HTTP 200.
  Two further requests with Redis deliberately unreachable in a temporary process also returned 200.
  Saved credentials were unchanged. These requests used normal read-rate counters only.
- OSV reported no known advisories for the newly locked redis 6.4.0 dependency at check time.
- No production deployment or schema migration was performed. Local/manual acceptance and the separate
  representative 50-active-user capacity exercise remain outstanding.
