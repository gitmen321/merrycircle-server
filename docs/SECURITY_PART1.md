# Part 1: backend security and manual verification

Implemented against `C:\Users\Lenovo\projects\event_organizer\server`.
Frontend sibling: `C:\Users\Lenovo\projects\event_organizer\merrycircle-frontend`.
Parts 2 (queries/indexes/cursors) and 3 (Redis/cache/token buckets/load testing) are not included.

## Changes and limits

- New anonymous session issuance: 30 per 60-second fixed window per resolved client identity.
  Valid existing sessions do not consume this budget. Anonymous session mutations: 30/minute per session.
- Login: existing 30 attempts/15 minutes per client identity, plus 5 attempts/15 minutes per
  account + identity + app kind. All attempts, including successful ones, consume the budget
  before account lookup and password verification. There is no global five-failure account lockout.
- Registration remains 5/hour per identity. Recovery adds 10/30 minutes per identity, retaining
  the existing 5/30 minutes per recovery token. User mutations retain 60/minute per user.
- PostgreSQL counters commit separately from rejected requests; failures do not reset them.
  A 429 includes `Retry-After` and `error.details.retry_after_seconds`.
- Unknown-account login reuses one startup-generated dummy Argon2 hash. Password hashing and
  verification retain two concurrent worker slots, now with a one-second queue timeout (503,
  `AUTH_BUSY`, retry after two seconds). HTTP cancellation retains a slot until its worker finishes.
- Suspended accounts cannot use personalized GET endpoints through a previously issued session.
  Existing seven-day user sessions and eight-hour/30-minute-idle admin sessions are unchanged.
- Expired anonymous sessions are removed during worker maintenance. Authenticated session retention
  remains seven days after expiry. Maintenance only runs while a worker is running.
- API request bodies are limited to 64 KiB before JSON parsing or service execution, including
  chunked requests. Body receipt times out after ten seconds; query strings are capped at 4096 bytes.
  Large bodies receive 413, long queries 414, malformed Content-Length 400, slow bodies 408.
  Device image bytes still upload directly to Cloudinary; this limit covers metadata, not those images.
- API responses add frame protection and a narrow CSP for framing/base/object restrictions.
  Private no-store caching and production-safe validation/logging remain in place.

## Proxy identity: deploy conservatively

Both `run.py` and `render.yaml` disable Uvicorn proxy-header interpretation. This leaves the real
socket peer available to the application's resolver. `TRUSTED_PROXY_CIDRS=[]` is the safe default:
forwarded headers are ignored. Limiting can group multiple visitors behind a proxy or NAT.

Only configure actual, verified ingress CIDRs. When the socket peer belongs to a configured
network, the resolver walks all X-Forwarded-For values from right to left, skipping trusted hops
and stopping at the nearest untrusted IP. Malformed, empty, all-trusted, or overly long chains
fall back to the socket peer. A caller's invented leftmost IP is not automatically accepted.
Do not enter universal ranges, guessed private networks, or trust a Vercel-labelled header on
the publicly accessible Render origin. Universal IPv4/IPv6 ranges fail configuration validation.

Render and Vercel documentation describe forwarding, but neither proves this deployment's exact
peer chain. Before enabling trusted CIDRs, verify the chain through controlled platform diagnostics
for both the Vercel rewrite and the direct Render URL. Test with deliberately supplied fake headers
and confirm the limiter identity cannot be changed. Do not log full visitor IPs, tokens, or bodies.
Until verified, keep the default and recognize the shared-proxy limit; this is not a per-visitor
capacity guarantee. Do not set `--forwarded-allow-ips=*`.

References: [Vercel request headers](https://vercel.com/docs/headers/request-headers),
[Vercel external rewrites](https://vercel.com/docs/routing/rewrites),
[Render edge protection](https://render.com/articles/how-render-handles-ddos-attacks),
[FastAPI proxy configuration](https://fastapi.tiangolo.com/advanced/behind-a-proxy/).

## Endpoint access matrix

Every `/api/v1` route depends on the shared identity/CSRF context. Services enforce the following
additional policy; the app-kind header selects a cookie namespace and never grants admin status.
All mutations require an allowed Origin and the matching session's CSRF token before service work.
The public health endpoints and generated API documentation do not require authentication.

| Routes (prefix `/api/v1`) | Service authorization |
| --- | --- |
| GET `/auth/session` | Public bootstrap; issuance limiter applies when a valid session is absent |
| POST `/auth/register`, `/auth/login`, `/admin/auth/login`, `/auth/recovery/complete` | Anonymous-capable with session + CSRF, endpoint budgets; admin login also checks stored admin flag |
| POST `/auth/logout` | Current session only; clears its app-specific cookie |
| GET/PATCH `/me` | Current active account; input cannot set roles or suspension |
| GET/PUT `/me/organizer-profile`; POST `/me/organizer-reviews` | Current active account's own profile/review |
| GET `/host/events` | Own individual events and organizations where caller is OWNER/MANAGER |
| GET/POST `/organizations` | Caller memberships / create an organization as its owner |
| GET `/organizations/{org_id}` | A member of that exact organization |
| PATCH `/organizations/{org_id}`; POST `/organizations/{org_id}/members` | OWNER of that exact organization |
| PATCH/DELETE `/organizations/{org_id}/members/{member_id}` | OWNER; member must belong to that organization; last-owner protection |
| GET `/events` | Public eligible published listings; private fields separately projected |
| GET `/events/{event_id}` | Public/unlisted non-drafts; invite-only requires redemption or existing booking; drafts require management or existing booking |
| POST `/events` | Organizer profile; OWNER/MANAGER if assigned to an organization |
| PATCH `/events/{event_id}`; POST `/events/{event_id}/publish`, `/cancel` | Individual owner or organization's OWNER/MANAGER, plus state eligibility |
| GET/POST `/events/{event_id}/invitations`; DELETE `/invitations/{invitation_id}` | Event manager; invitation deletion rechecks its actual event |
| POST `/invitations/context` | Valid, unexpired token bound to caller's current session |
| POST `/invitations/redeem` | Active account; session-bound invitation; atomic single-user redemption |
| GET `/me/bookings` | Current account's bookings only |
| GET `/bookings/{booking_id}`; POST `/bookings/{booking_id}/simulated-checkout`, `/cancel` | Booking owner, plus state checks |
| POST `/events/{event_id}/bookings` | Active account; event access and eligibility; locked capacity/idempotency |
| GET `/events/{event_id}/attendees`, `/statistics`; POST `/bookings/{booking_id}/check-in` | Event manager; check-in resolves the booking's actual event |
| GET `/events/{event_id}/gift-status` | Active account with event access; only own interests/hint |
| PUT/DELETE `/events/{event_id}/gift-enrollment` | Current account's enrollment and eligibility; enrollment requires confirmed booking |
| POST `/events/{event_id}/gift-draw` | Event manager; locked, one-time eligible draw |
| GET `/events/{event_id}/my-recipient`; POST `/events/{event_id}/gift-withdrawal` | Current giver's assignment/enrollment; no other giver's match |
| POST `/events/{event_id}/reports` | Active account with event access |
| GET `/notifications`; PATCH `/notifications/{notification_id}` | Current account; mutation checks notification owner |
| POST `/media/covers/upload-intents` | Organizer profile or management of supplied event |
| POST `/media/covers/{asset_id}/complete` | Asset owner and applicable event permission; verified Cloudinary metadata |
| GET `/admin/statistics`, `/admin/revenue`, `/admin/{directory}`, `/admin/{directory}/{record_id}` | Active administrator using admin session; allowlisted directories/projections; private inspection audited |
| POST `/admin/reviews/{review_id}/decision`, `/admin/{directory}/{record_id}/{action_name}` | Active administrator; allowlisted action/target, eligibility, idempotency and audit |

Organization MEMBER can view its organization, but cannot manage its events or membership.
MANAGER can manage its events, but organization changes/member administration require OWNER.
An administrator does not automatically gain organizer-service ownership; inspection/moderation
uses the separate admin endpoints. Private venue details require event management, a confirmed
booking, or explicitly audited admin inspection.

## Review findings and remaining boundaries

Confirmed and fixed: unlimited anonymous session issuance, expensive work before account-specific
login throttling (including repeated dummy hashing), and suspended-session personalized reads.
The existing password concurrency cap was retained, not newly invented.

SQLAlchemy filters use bound parameters; dynamic directory/sort/action choices are allowlisted.
No request-controlled SQL string execution was found in application services. Input models forbid
extra fields and cap passwords/text; React renders text normally rather than interpreting HTML.
Cover bytes do not pass through FastAPI, and finalization checks ownership, format, bytes, pixels,
and provider public ID before persisting READY metadata. The application does not fetch arbitrary
user-supplied image URLs. Logs use an allowlist and do not include credentials or gift matches.

On 2026-12-25, OSV batch lookup checked 44 registry packages in `uv.lock` and returned no known
advisories for the pinned versions. This is a point-in-time dependency check, not a guarantee that
all vulnerabilities are absent. No dependency versions were changed.

Cloudinary upload-preset limits still need to be enforced in the provider console: validation after
upload cannot prevent an oversized upload consuming provider quota first. Orphan cleanup and
provider account quotas are separate operational concerns. PostgreSQL counters remain fixed-window
and can allow boundary bursts; distributed token buckets arrive in Part 3. Anonymous reads are not
yet generally rate-limited. Render Free sleeping pauses maintenance and notification delivery.
Proxy topology verification remains a deployment task; no live production attack/load test was run.

## Local start and manual acceptance

No package install or database migration is required for these changes. Do not replace your `.env`.
New settings have defaults, so the existing local configuration still works. Optional entries:

```dotenv
MAX_REQUEST_BYTES=65536
TRUSTED_PROXY_CIDRS=[]
```

Start the backend in one PowerShell terminal:

```powershell
cd C:\Users\Lenovo\projects\event_organizer\server
.\.venv\Scripts\python.exe run.py
```

Start the user frontend in another terminal:

```powershell
cd C:\Users\Lenovo\projects\event_organizer\merrycircle-frontend
npm.cmd run dev
```

Start the admin frontend separately:

```powershell
cd C:\Users\Lenovo\projects\event_organizer\merrycircle-frontend
npm.cmd run dev:admin
```

If `RUN_WORKER_IN_API=false`, start maintenance/inbox processing in another backend terminal:

```powershell
cd C:\Users\Lenovo\projects\event_organizer\server
.\.venv\Scripts\python.exe -m app.worker
```

Verify backend `http://127.0.0.1:8000/health/ready`, user app `http://localhost:5173`,
admin app `http://localhost:5174`. Use separate browser profiles for two test accounts.

1. Browse signed out. A private venue's precise address must remain hidden. Reloading should reuse
   the anonymous cookie. Sign in, reload, navigate, and verify the account remains signed in.
2. Sign out, enter the wrong password five times for a test account, then submit again. Expect a
   safe 429 and Retry-After, not a server exception. The cooldown is up to 15 minutes; do this after
   the normal login checks and do not use your only administrator account. Do not reset production counters.
3. With account A, create a draft and a booking. With B, open A's draft or booking URL. Expect denied
   access. Confirm B cannot mutate A's records and can still use B's own records.
4. Check organization MEMBER/MANAGER/OWNER behavior against the matrix. Test a member ID from
   another organization: membership changes must be denied even when the caller owns both organizations.
5. Verify attendee access, check-in, invitations, public publication, simulated checkout, cancellation,
   and gift enrollment/recipient access behave as before for authorized accounts.
6. Sign in to the separate admin app. Review/inspection/moderation should work. An ordinary user
   opening admin URLs or sending an admin app-kind header must still be denied.
7. Suspend a disposable test user through admin. Their existing signed-in tab must lose personalized
   access immediately. Restore them and verify access returns within the original session lifetime.
8. In DevTools confirm API responses remain private/no-store, normal errors are friendly in production,
   and failed requests do not expose passwords, database URLs, addresses, or gift recipients.

Automated checks (from `server`):

```powershell
.\.venv\Scripts\python.exe -m ruff check --no-cache app tests
.\.venv\Scripts\python.exe -m pytest -m 'not integration' -q
# This suite resets only merrycircle_test; never run two copies simultaneously.
$env:TEST_DATABASE_CONFIRM_ISOLATED='true'
.\.venv\Scripts\python.exe -m pytest -m integration -q
```

## Deployment and rollback

No production environment changes are required for the default behavior. If overriding Render's
start command manually, append `--no-proxy-headers` as in `render.yaml`. A Blueprint reads the
updated declaration on sync. Leave trusted networks empty until verified. No Redis is needed.

The public API schema remains unchanged; no frontend type generation is needed. Deployment can
be rolled back to the preceding backend commit without a schema downgrade. Existing rate counters
remain until their normal cleanup. Login budgets use a new account+IP namespace, so old account
failure counters do not carry over at rollout. No application database migration is part of Part 1.

After the automated checks pass, complete the manual checklist before starting Part 2.

## Verification evidence (2026-12-25)

- 78 unit/static tests passed; Ruff and whitespace checks passed.
- 33 cloud integration tests passed in the dedicated `merrycircle_test` schema. The optional live
  Cloudinary upload test was skipped. Existing booking races, immutable gift draws, recovery,
  session expiry, admin review, media permissions, and private venue tests remained covered.
- An organization fixture in the first regression run omitted its required creator; the fixture
  was corrected and all eight new cloud security tests then passed in a separate run.
- The committed OpenAPI document equals the application-generated schema; no API type changes.
- A temporary Windows backend on port 18000 started with production settings and its worker disabled.
  Liveness and readiness both returned 200. A 65,537-byte request returned 413 with production debug
  details hidden. API responses included private/no-store and frame protection headers.
- OSV batch lookup returned no known advisories for 44 pinned registry dependencies. No packages
  were installed or upgraded, and no application schema migration or production data mutation ran.
- Frontend source was unchanged. Browser/manual acceptance and production proxy-chain verification
  remain for the user; this document does not claim that those checks have been completed.
