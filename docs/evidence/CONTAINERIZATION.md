# Containerization and README verification

Prepared on 2026-12-31, branch `chore-container-docs-20261231`.

## Scope

- One non-root backend image supports API, worker, explicit migrations and the existing operator CLI.
- Compose separates API/worker runtime settings from opt-in migration settings, uses read-only filesystems and removes capabilities.
- PostgreSQL remains in Supabase; Redis and Cloudinary remain hosted services. No local database/cache containers are added.
- Docker was not installed, built, started or run on the developer workstation. Docker verification runs on GitHub-hosted Linux runners.
- No production deployment or application-schema migration is performed by the workflow.
- All environment templates are removed from the tracked tree; the local existing placeholder is retained privately. Git history is not rewritten.

## Verification

| Check | Evidence |
| --- | --- |
| Local unit suite | 140 passed, 66 integration cases deselected, including the README/OpenAPI drift guard |
| Container command tests | 12 passed without Docker or local database services |
| Ruff | Application/tests/container scripts passed |
| Compose/workflow structure | Parsed locally with existing JS YAML tooling; Compose also validated on GitHub |
| Hosted image job | Multi-stage build and image smoke passed in [run 52931674782](https://github.com/gitmen321/merrycircle-server/actions/runs/52931674782) |
| Image hardening | UID 10001, production-only dependencies, no uv/test/docs/Git artifacts, read-only application source |
| Secret exclusion | Synthetic root/nested env-file canaries excluded; no real build credentials used |
| HTTP/process checks | Nondefault PORT liveness 200; missing-database readiness safely 503; CLI help works; migration role guard rejects missing operator credentials |
| README | Starts with rendered architecture PNG; all 64 endpoint definitions exactly match OpenAPI |

The first image smoke exposed an initial HTTP connection-reset race while the API started; the hosted probe now retries bounded startup errors. The image itself builds and serves correctly. The liveness check does not pretend to be database readiness or a worker heartbeat.

## Cloud CI access

With explicit owner approval, the existing migration credential was stored in GitHub's encrypted `TEST_DATABASE_URL` secret. It was not printed or committed. Direct Supabase access was unreachable from the GitHub runner's IPv4 network; the same project/role was verified read-only through the user-provided TLS session pooler and the CI secret was updated to use it. No local runtime environment was rewritten.

Cloud tests are explicitly confined to the fixed `merrycircle_test` schema. GitHub runs serialize on the existing concurrency group; do not run local cloud suites at the same time. Fork PRs without secret access cannot run these checks. Migration credentials have broader privileges than the test schema alone, so repository write access and workflow changes must remain trusted; a future dedicated test-only role would further reduce credential scope.

The full cloud suite is available through the manual Cloud database checks workflow; automatic push/PR CI runs fast checks and the container smoke job. The linked workflow keeps historical results/logs. It collects 64 normal integration cases plus two optional live-provider checks. Live Cloudinary/Redis retain their explicit opt-ins; synthetic provider/outage tests run normally.

## Documentation and operations

The README covers features, all application endpoints, sessions/Google/MFA, authorization, SQL injection/CSRF/limits, transaction and race protection, idempotency, indexes/keyset pagination, bounded cache/invalidation/fallback, Cloudinary upload/delivery, worker jobs, private settings, migration/container/native startup, logging, tests and current pilot limitations. The architecture image has editable Mermaid and rendered PNG/SVG sources.

Public links are the configured user/admin Vercel apps and Render Swagger/ReDoc/OpenAPI endpoints. Documentation links do not assert continuous free-tier availability.
