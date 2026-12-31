# Layered backend refactor verification

Verified locally on 2026-12-31 in `C:\Users\Lenovo\projects\event_organizer\server`, branch `refactor-layered-backend-20261231`. Pre-refactor source checkpoint: `16f8a4c`. This records automated evidence, not a production deployment or capacity guarantee.

| Check | Result |
| --- | --- |
| `python -m pytest -m "not integration" -q` | 127 passed; 66 integration tests deselected |
| `TEST_DATABASE_CONFIRM_ISOLATED=true; python -m pytest -m integration -q --tb=short` | 64 passed, 2 optional checks skipped; 393.51 seconds |
| `TEST_REDIS_CONFIRM=true; python -m pytest tests/test_redis_cache.py::test_live_redis_expiry_lru_invalidation_and_token_bucket -q` | 1 passed, against randomized temporary Redis keys; keys cleaned afterward |
| `ruff check app tests scripts/export-endpoint-map.py` | Passed |
| `python -m compileall -q app` | Passed |
| `python -m app.cli --help` | Existing operator entry point imports and lists commands |
| `python scripts/export-openapi.py` and byte comparison | Identical to pre-refactor contract; all 64 definitions preserved |
| `python scripts/export-endpoint-map.py --check` | All routes/controllers/services resolved and map current |
| Markdown target checks / Mermaid render | Guide and endpoint links exist; backend SVG/PNG rendered and inspected |
| Temporary Uvicorn startup on port 8019 | Liveness and Google config returned 200; server stopped afterward, worker disabled |

OpenAPI SHA256: `1DBE062C197663CB1FDFD7E5AF05316F9B6382DA99A7C7E4C05FABA305DCE978`. No frontend type regeneration is required.

The integration run used only the fixed `merrycircle_test` schema for PostgreSQL workflow/security/migration checks. No application schema migration/reset was performed. The local HTTP config smoke test used the normal runtime configuration and consumed its ordinary read-rate attempt budget; it did not create accounts/events/bookings. Redis failure fallback was exercised by the existing cloud cache tests.

The two checks skipped in the full cloud run were explicit provider opt-ins: live Cloudinary upload and live Redis. Redis was then verified separately as shown above. No live Cloudinary upload was performed; Cloudinary adapter and upload authorization/completion workflows were covered with synthetic provider responses.

## Concurrency evidence

All five tests in `tests/test_cloud_races.py` passed against real PostgreSQL:

- Twelve distinct accounts compete for three paid holds without overselling.
- Parallel retries create one booking and one notification job.
- Parallel checkout/cancellation cannot duplicate payments or refunds.
- Competing event edits allow one version to win.
- Check-in and cancellation cannot both succeed.

Other cloud tests cover independent user/admin realms, MFA/recovery replay, Google nonce/login/linking, private fields and object ownership, invitation retries, worker leases/deduplication, cursor filters/access scope, cached-ID revalidation, Redis-outage booking behavior, index query plans, and the existing auth migrations. New repository tests verify scoped operator account/session queries and refusal criteria for demo cleanup when non-demo accounts interacted. No real operator admin provision/reset was executed.

## Layer safeguards

`tests/test_architecture.py` checks that services do not import HTTP/SQL/rate infrastructure or execute SQL, queries stay out of routes/controllers/auth/commands/workers, repositories do not depend on HTTP/business-service layers or commit directly, controller fields cannot shadow handler methods, service repository references resolve, repositories share the same request session, and idempotency encoding remains compatible.

No environment keys, dependency versions, migration files, public endpoint behavior or frontend implementation were changed for the refactor. Existing deployment/start commands remain valid. Manual guest/host/admin acceptance steps are in [the backend guide](../BACKEND_GUIDE.md).
