# Cloud CI isolation and contention fix

Prepared 2027-01-01. Applies to the test harness and workflow; no production schema migration or runtime pool change.

## What failed

The main-branch [run 52937165524](https://github.com/gitmen321/merrycircle-server/actions/runs/52937165524) had a working database connection: 63 integration tests passed. The twelve-account/three-seat test obtained exactly three HTTP 201 responses, but two callers returned `DATABASE_UNAVAILABLE` at about 30 seconds rather than reaching a sold-out state check. The same source had passed [an earlier full run](https://github.com/gitmen321/merrycircle-server/actions/runs/52933886032).

The harness admitted eight database connections for twelve simultaneous requests and inherited SQLAlchemy's 30-second queue timeout. Under hosted CI latency, two queued requests expired before a connection became available. This is admission backpressure, not missing credentials or evidence of overselling.

## Changes

- Test-only application/rate pools keep their existing connection counts, with a 120-second queue allowance. Production still uses its existing five-second pool timeout.
- No race assertions are relaxed: exactly three successful holds, other results 409, three held rows/payment attempts, and deduplicated jobs/payments/refunds remain required.
- A unit test verifies that production pool exhaustion renders a safe, private 503 without connection details.
- All test engines validate the fixed `merrycircle -> merrycircle_test` mapping. A conservative pre-execution SQL guard rejects references to the application schema, including inside migration bodies. Guard errors do not include SQL or parameters.
- CI runs contention tests first, then the rest of the cloud suite sequentially. Trusted runs fail when their test secret is absent; untrusted fork PRs do not receive that secret and skip cloud checks explicitly.

## Isolation limits

CI writes fake data and rehearses/reset tables only in `merrycircle_test`; migration rehearsals also use rolled-back transactions. The application schema is `merrycircle`. Runtime/rate engines are both translated and guarded. The SQL guard is a regression safeguard, not a database privilege boundary against malicious Python/workflow code.

The owner-approved encrypted GitHub secret uses the existing migration role through the project's verified TLS session pooler. That role has privileges beyond the test schema; a dedicated test-only role or separate project would strengthen isolation. Tests also consume resources on the shared PostgreSQL project, so transient performance impact is possible even though application records are not modified. No local PostgreSQL or Docker is started.

Do not overlap local cloud suites with CI. The workflow's concurrency group serializes hosted runs; the two pytest invocations run sequentially and each resets only the guarded test schema.

## Verification

- Local unit suite: 150 passed, 66 integration tests deselected.
- Focused cloud suite: all five race tests and both migration rehearsals passed (7 passed in 46.87 seconds), with SQL guards enabled against the isolated schema.
- Hosted workflow: follow the fix branch's GitHub Actions run for the final result.
