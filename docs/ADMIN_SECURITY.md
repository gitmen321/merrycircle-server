# Administrator and user authentication

For the subsequent optional user Google feature, follow [GOOGLE_SIGNIN.md](GOOGLE_SIGNIN.md) as well: that release requires schema revision 0006. It does not enable Google authentication for administrators.

This replaces the former shared-login and combined-Vercel deployment instructions. OAuth and outgoing email remain deferred.

## What changed

Guest/host and administrator identities are independent rows, distinguished by the immutable account category (`is_admin`). The same normalized email may exist once in each category, with different passwords, IDs, recovery and sessions. Public registration cannot create an administrator. The database permits at most one administrator. Existing administrator ID, email, password hash and audit history are preserved.

`app/auth/dependencies.py` resolves the realm from the API path, checks cookie/session/account consistency, checks exact origins and CSRF, and provides explicit user/admin route dependencies. `X-MerryCircle-App` has no authority. Services retain resource ownership and organization checks; public browsing and anonymous invitation context are intentional exceptions to authentication. There is no admin-to-user impersonation feature.

`app/services/auth.py` uses category-scoped lookups. User registration, recovery and operator password changes serialize same-email password changes so two independent accounts cannot reuse the same password. Normalized email/category uniqueness and the singleton administrator are database-enforced. Organization invitations target user accounts only. Administrator accounts are excluded from the user moderation directory.

`app/auth/mfa.py` verifies TOTP or single-use recovery codes after password verification. PyOTP implements standard TOTP; Fernet encrypts the stored secret with `ADMIN_MFA_ENCRYPTION_KEY`. Passwords use existing Argon2id hashing. A row lock protects OTP counters and recovery consumption: simultaneous reuse permits at most one success. Codes use six digits, 30-second steps, one adjacent step for drift and strictly increasing accepted steps. MFA code attempts are also subject to an account-wide 10-attempt/15-minute budget, in addition to existing login limits. These count attempts, including successful attempts. PostgreSQL protection remains active during Redis failure.

Administrator sessions require the enrolled MFA version and expire after eight hours or 30 minutes idle. User sessions retain their seven-day absolute lifetime. Re-enrollment or credential reset revokes admin sessions. MFA setup and replacement require operator terminal access, never a public HTTP endpoint. Authentication failures have generic messages. Safe application logs contain route, status, outcome and request ID; moderation/enrollment/reset have audit records. Credentials, OTPs, recovery codes and secrets never enter logs or API responses.

Migration `0005` revokes legacy administrator sessions and administrator-issued web sessions, invalidates administrator recovery tokens, and installs a database trigger preventing older API processes from minting new password-only admin sessions. The migration is forward-only: old applications do not support the new security contract.

## Environment

Local `.env` has been aligned with separate development origins and a generated encryption key. Existing credentials were not changed. Do not paste that key into chat or commit `.env`.

```dotenv
ALLOWED_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]
ADMIN_ALLOWED_ORIGINS=["http://localhost:5174","http://127.0.0.1:5174"]
ADMIN_MFA_ENCRYPTION_KEY=<existing generated value from your local .env>
```

For production, set ALLOWED_ORIGINS to the exact public Vercel origin and ADMIN_ALLOWED_ORIGINS to the exact new admin Vercel origin. They must not overlap. Retain existing secure-cookie, database, Redis and worker settings. Copy the same encryption key to Render if enrollment is performed locally against the shared application database. Back it up privately. Do not independently generate different keys for servers sharing enrolled accounts. A missing/wrong key prevents new TOTP logins; re-enrollment requires the operator.

## Read-only preflight and migration

From `C:\Users\Lenovo\projects\event_organizer\server`:

```powershell
.\.venv\Scripts\python.exe -m app.cli auth-preflight
```

This prints the administrator count and attached user-record counts in the operator terminal. The preflight on 27 December 2026 found one admin, no duplicate realm/email groups, and no attached guest/host records. No production records were changed. If multiple admins or duplicate emails are reported, stop and resolve with the owner; no account is silently selected or demoted. Attached event/booking records are never automatically transferred or deleted.

The application schema migration has NOT been applied as part of implementation. Before rollout, take a database backup/export and coordinate the backend/frontend release. The existing configuration points local development at the cloud application database: the following is a shared application migration, not a disposable local database migration.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

Expected revision: `0005 (head)`. Alembic uses MIGRATION_DATABASE_URL; never put migration credentials in Vercel. A new backend refuses readiness until this revision exists. Existing user sessions remain valid; administrators must sign in again with MFA after enrollment. Do not downgrade/redeploy the old password-only code after migrating.

## Enroll your existing administrator

Install a standard authenticator app on your phone. No paid domain, SMS service, Google OAuth or email sending is required. After the migration and new backend are ready, run:

```powershell
.\.venv\Scripts\python.exe -m app.cli admin-mfa-setup YOUR_EXISTING_ADMIN_EMAIL
```

Use the existing administrator email shown by preflight, not the developer contact address by default. The command displays a private setup key and provisioning URI only in your terminal. Add a time-based account named MerryCircle Admin in the authenticator, enter the setup key, then type its current six-digit code into the terminal. The command confirms enrollment, revokes previous sessions, and displays ten recovery codes once. Save those in a password manager; do not share screenshots of the terminal. Wait for the next authenticator code before the first login because enrollment consumes the confirmation code.

If a code is invalid or enrollment is superseded, existing active MFA is unchanged. Replacing active MFA requires typing REPLACE in the operator terminal. Losing both the authenticator and recovery codes requires this operator procedure again. Public user recovery cannot reset an administrator.

The existing email and password stay unchanged. On the admin site, enter them plus the authenticator code. Alternatively select Use a recovery code and enter one saved code along with the password. Each recovery code works once.

Operator password reset:

```powershell
.\.venv\Scripts\python.exe -m app.cli admin-password-reset YOUR_EXISTING_ADMIN_EMAIL
```

This prompts privately, retains MFA and revokes sessions. `make-admin EMAIL` now provisions an independent account only when no administrator exists; it never promotes a user. Demo seeding no longer creates administrators.

## Separate Vercel projects

Use the existing frontend repository for two Vercel projects. No repository duplication or purchased domain is required. Each project uses the repository root, Framework Preset Other, Install Command `npm ci`, Build Command `npm run build:hosting`. Clear any old Output Directory override such as `dist/site`: the build produces `.vercel/output` using Vercel's Build Output API.

| Project | Environment | Result |
| --- | --- | --- |
| Existing public app | `MERRYCIRCLE_APP=web` | Guest/host app only; `/admin` and administrative API forwarding return 404 |
| New admin app | `MERRYCIRCLE_APP=admin` | Admin app at `/`; login at `/login`; user API forwarding returns 404 |
| Both | `MERRYCIRCLE_API_ORIGIN=https://merrycircle-api.onrender.com` | Same-origin API proxy to the custom FastAPI backend |

Use the actual assigned administrator project origin in Render ADMIN_ALLOWED_ORIGINS. Administrator HTML has noindex and its own origin; it is still a discoverable login page protected by password, MFA and backend authorization, not a private network. Never rely on a secret URL. No database password, MFA key or provider secret belongs in Vercel. No `VITE_APP_KIND` variable is necessary: each Vite configuration fixes its own app identity at build time.

Local frontend commands, in separate terminals:

```powershell
cd C:\Users\Lenovo\projects\event_organizer\merrycircle-frontend
npm.cmd run dev
```

```powershell
cd C:\Users\Lenovo\projects\event_organizer\merrycircle-frontend
npm.cmd run dev:admin
```

Public: `http://localhost:5173`. Admin: `http://localhost:5174/login` (no `/admin` prefix). Backend: `cd C:\Users\Lenovo\projects\event_organizer\server`, then `.\.venv\Scripts\python.exe run.py`; this requires the shared application migration first.

## Verification and rollout

Automated tests use only the dedicated `merrycircle_test` schema. `tests/test_cloud_admin_auth.py` exercises real category separation, same-email accounts, concurrent TOTP/recovery consumption, legacy sessions and SQL injection payloads. Two different password-reset tokens for the same user are also raced: one reset succeeds, the other is rejected, all remaining tokens are invalidated and existing sessions are revoked. Account locks are acquired before token-row locks to avoid deadlocks. `tests/test_cloud_auth_migration.py` rehearses actual migration SQL in a rolled-back test-schema transaction, checking preserved credentials, constraints and session revocation. The existing access/booking/gift race suites remain required. No local Postgres is installed.

Local verification on 27 December 2026: 108 backend unit tests; 52 distinct isolated-cloud integration tests across the security, migration, MFA, booking/gift races, pagination, media and cache suites; 15 admin browser tests; 13 frontend unit tests and a targeted mobile user sign-in check. TypeScript, both isolated deployment builds and a frozen production-only backend dependency/import check passed. Optional live-provider/performance suites were not repeated. These checks do not constitute live Render/Vercel smoke tests.

Stage the backend and both frontend commits on review branches. Configure both Vercel projects and Render settings; run preflight and backup; apply `0005`; release the new backend and frontend builds; enroll the existing administrator; then smoke-test all three services. Do not run auto-deploy from main before the migration and new settings are ready. Old backend processes cannot issue new administrator sessions after `0005`; this deliberate fail-closed behavior can temporarily interrupt administration during rollout.

Acceptance checks: public `/admin` and `/api/v1/admin/events` return 404; admin user-API routes return 404; direct backend admin data without a valid MFA session returns 401/403; user credentials fail admin sign-in; admin credentials fail user sign-in; same-email user and admin sessions are independent; logout from one app does not affect the other; suspended, expired and revoked sessions fail; no secrets appear in logs. Confirm `/health/ready` and safe outcome logs in Render after release. Production smoke testing remains a release step, not a claim made by local tests.

References: [Google basic sign-in audience exception](https://support.google.com/cloud/answer/15549945), [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html), [PyOTP replay guidance](https://pyauth.github.io/pyotp/), [Vercel Build Output API](https://vercel.com/docs/build-output-api).
