# Decision: explicit layers for the MerryCircle modular monolith

Date: 2026-12-31. Status: implemented on the refactor branch; production rollout is separate.

## Why this structure

FastAPI provides routers and dependency injection, not a required controller/repository convention. A route function can be its own controller in a small application. MerryCircle now has enough authentication, booking, privacy and operational behavior that explicit classes make ownership easier to inspect. This uses familiar layered architecture with feature-named modules while retaining one application and one relational transaction per request.

References: [FastAPI bigger applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/), [FastAPI dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/), and [SQLAlchemy transaction management](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html). These documents explain the underlying mechanisms; they do not declare this folder layout the only industry standard.

## Direction of responsibility

- Routes: API declaration, schemas and injected access dependencies.
- Controllers: HTTP adaptation, provider proof verification, cookies/headers and inbound rate policies.
- Services: business authorization, workflows, invariants, safe projections and orchestration.
- Repositories: SQLAlchemy query construction/execution, locks and persistence.
- Domain: small pure rules, identity context and JSON serialization.
- Database: pools, shared ORM model and transaction/paging infrastructure.
- Integrations: provider protocol details; middleware/core/jobs: their existing cross-cutting mechanisms.

Some controllers simply forward typed arguments. That is an intentional navigation boundary requested for this project; it gives each endpoint a stable adapter as transport concerns grow. Pure calculations remain functions. Classes encapsulate dependencies/state where that helps; empty controller interfaces, base-class hierarchies and interfaces for hypothetical providers are avoided.

## Transaction and security invariants

All feature repositories in a request receive the same AsyncSession. The database dependency owns commit/rollback; the existing request boundary is the unit of work. We did not add a redundant UnitOfWork wrapper. Services still enforce object ownership/membership after locked reads; repositories cannot authorize a request on their own. Bound SQL parameters and allowlisted directory/order choices are preserved.

Explicit exceptions: attempt counters use an independently committed PostgreSQL transaction so rejected attempts survive rollback; worker/CLI commands own their own transactions; readiness uses a short-lived read session. Redis remains optional and mutation invalidation runs only after commit. No changes to migrations, API URLs/contracts, auth realms, session lifetime, draw privacy, lock ordering or business policy are intended.

Google verification is controller-orchestrated before service account/nonce work, using the existing official verifier. MFA identity/rate sequencing is preserved. Opaque session creation returns an internal grant; only the controller attaches its cookie and returns the safe SessionView.

## Pragmatic limits

Services continue to manipulate ORM entities; they no longer construct or execute SQL. This is not a pure domain model or an assertion of independently deployable bounded contexts. Feature files are grouped under layers for easy navigation, rather than duplicated into deeply nested feature packages. Shared access/idempotency/view helpers have explicit matching repositories. The existing PostgreSQL-specific worker and concurrency primitives remain PostgreSQL-specific.

`services/cloudinary.py` is a compatibility export for existing scripts; its implementation lives in `integrations/cloudinary.py`. `routes/health.py` retains an explicit compatibility export of required_schema_revision for existing CI/startup commands. New code should import readiness policy from `services/health.py`.

## Verification and rollout

Compare exported OpenAPI with the saved pre-refactor contract. Run architecture/unit tests, isolated cloud workflow/security tests and real concurrent booking/payment/edit/check-in tests. Preserve all test assertions when moving monkeypatch targets to the new boundaries. Check the generated endpoint map and rendered diagram. Existing env values, dependency lock and migration head stay unchanged.

A green test suite is evidence for covered behavior, not a promise of zero possible errors or a load-capacity guarantee. The owner should perform the manual application checks in BACKEND_GUIDE before deployment.
