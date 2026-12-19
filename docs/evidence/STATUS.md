# Local implementation evidence

Checked on 19 December 2026, Windows, Python 3.12, installed Node 25.2 and Google Chrome. Supabase remains the only database. No public deployment has occurred.

## Verified

- Backend liveness, cloud readiness and public event listing return HTTP 200 through the running API.
- 38 backend tests pass against real Supabase PostgreSQL and the isolated merrycircle_test schema. Coverage includes authorization, private fields, idempotency, capacity races, simulated checkout/refunds, invitations, gift draw/withdrawal, worker delivery, recovery and moderation.
- Six frontend component tests pass. Generated OpenAPI types and TypeScript checking pass. Both web/admin production bundles build.
- All six browser tests pass: create/publish, book/simulated checkout, enroll, immutable draw, on-demand private reveal, check-in, cancellation, theme persistence, admin metrics, keyboard entry, 200% text, reduced motion and mobile-width checks. Final TypeScript checking and both production builds pass after the fixes.
- All 193 stable design IDs are mapped in the frontend documentation. Eleven editable Mermaid diagrams have SVG/PNG exports.
- A small read-only workload completed 12 discovery requests at concurrency three without errors: median 1,019 ms, p95 2,320 ms. See load-test.json. This is a local pilot measurement, not a capacity or SLA claim.

## Startup fixes

The Windows API runner explicitly chooses the Selector event loop required by the async database driver. API database connection/pool/query waits are bounded, readiness returns 503 on failure, and the frontend presents a timeout message instead of waiting indefinitely. Web/admin Vite instances use separate caches. Tailwind scans explicit source directories. Initial page load preserves keyboard entry through Skip to content; route changes focus content. An existing booking error links to My plans. Browser booking fixtures clean up only their own previous synthetic reservation before retrying the journey.

## Simulated and deferred

Payments, refunds and organizer review are labelled simulations. Recovery is operator assisted; email is unverified and no email/SMS delivery is configured. Inbox delivery requires the separate worker process. No real payment provider, KYC, upload service, waitlist, group booking, matchmaking, spare-gift codes or public hosting is enabled.

## Limits

Automated mobile checks cover widths 320/390/768/1280; these do not replace testing on actual phones or a manual screen-reader audit. GitHub integration tests need a private TEST_DATABASE_URL secret and otherwise explicitly report that cloud tests were skipped. No cloud CI result is claimed here. Database and seed files under .env/.local contain private local configuration and are excluded from Git.

## Hosting preparation, 19 December 2026

Render Free Blueprint and Vercel configuration are prepared, with an optional API-lifespan worker, configurable idle polling and redacted stdout logging. Latest regression run: 42 backend tests passed; seven frontend component tests and TypeScript passed; both builds plus the combined dist/site package passed. The Vercel file validated against the official JSON schema. A Chrome rehearsal of the built package passed web/admin direct links and refreshes, static asset delivery, separate HttpOnly cookies through a local API proxy, and anonymous admin denial. Missing, HTTP and trailing-slash routing origins were rejected by the hosting packaging check.

These checks are local. Render/Vercel accounts, actual assigned URLs, session-pooler credentials on Render, browser cookies on deployed HTTPS, preview protection and real free-tier sleep/wake behavior still need the guide's live acceptance checks. No cloud service was created or published. Three PDFs (6-page user/organizer, 4-page admin, 5-page hosting) were generated and every page rendered and visually inspected; their editable sources and rebuild script are committed.

## Backend folder refactor, 19 December 2026

Existing code is now categorized under auth, routes, services, database, schemas, domain, core, middleware, jobs and commands. Route functions delegate to request-scoped service classes. All 51 original endpoint business bodies were compared structurally with the moved methods and preserved; the complete OpenAPI object is identical to the pre-refactor snapshot. All 23 SQLAlchemy tables remain registered, and the existing migration revision is still 0001. Alembic's moved metadata imports and the stable operator command launcher were checked.

Validation: 42 backend tests passed against the isolated cloud test schema; all six Chrome browser journeys passed against the restarted backend; Ruff passed; backend readiness returned HTTP 200. No product feature, dependency, database schema, authentication method or hosting resource was added. The complete file map and dependency rationale are in docs/BACKEND_GUIDE.md. No deployment was performed.
