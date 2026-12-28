# User Google sign-in: setup and rollout

Google sign-in is an additional authentication method for guest/host accounts. Administrator authentication remains independent: password plus MFA only. Supabase remains PostgreSQL only; no Supabase Auth or Firebase migration is introduced.

## Cost, domain and audience

Basic Sign in with Google using Google Identity Services has no per-login fee and does not require purchasing a domain. Use the existing Vercel user-app origin. This does not add paid Google Cloud Identity Platform, Gmail sending, SMTP, Google Drive, contacts or calendar access. Existing hosting/provider limits still apply.

Choose External audience, and request only openid, email and profile. Google's documented testing exception for basic sign-in means users do not need to be on a hand-picked test-user list, and the generic seven-day Google test authorization expiration does not apply to this sign-in-only request. Workspace administrators, supervised-account rules, browser restrictions and Google's service availability may still prevent individual accounts from authorizing an app. Do not promise that every possible Google account can bypass those restrictions. Branding/consent verification is a separate public-launch requirement; buying a domain is not a prerequisite to starting this integration.

## How this fits existing authentication

| Method | Proof checked by FastAPI | How later API requests authenticate |
| --- | --- | --- |
| Email/password | Existing Argon2 password hash | Existing opaque, HttpOnly MerryCircle session cookie |
| Google | Google-signed ID token: signature, issuer, audience, authorized party, expiry, verified-email claim and session-bound nonce | The same opaque, HttpOnly MerryCircle session cookie |
| JWT-based API authentication | A signed token's claims, plus any revocation/authorization state the app needs | Not introduced in MerryCircle |

OAuth/OpenID Connect is a sign-in protocol; JWT is a token format; a session is the application's ongoing sign-in state. Google's proof happens to be a JWT. The backend exchanges it for our existing seven-day user session. It is never accepted as a MerryCircle bearer token, stored in browser local/session storage or persisted in the query cache. Logout, suspension and recovery continue to revoke or deny sessions. Admin eight-hour/30-minute limits are unchanged.

Google-only users have no local password (NULL, never a fabricated secret). Password login still performs dummy hash work and rejects those accounts. They can use Google's account recovery; an optional local password can only be established through the existing operator-verified MerryCircle recovery process. No public password-creation or Google-unlink endpoint is added.

## Google Console setup

1. Open https://console.cloud.google.com/ and create/select a Google project for MerryCircle development. Use a separate production project for the public release.
2. Open Google Auth Platform. Set app name MerryCircle, a monitored support/contact email, and audience External. Do not choose Internal or Personal.
3. Data Access: request only openid, userinfo.email and userinfo.profile. Do not add sensitive or restricted Google API scopes. Do not add a logo until ready to handle any requested branding verification.
4. Clients -> Create client -> Web application.
5. Development Authorized JavaScript origins: `http://localhost` and `http://localhost:5173`. Open the local app using localhost, not an unregistered IP origin.
6. Production Authorized JavaScript origin: `https://merrycircle-frontend.vercel.app` (or the actual future user-app origin). No path or trailing slash. Do not add the admin site or Render backend.
7. Leave Authorized redirect URIs EMPTY for both clients. This implementation uses the Google JavaScript callback, not a redirect/code-exchange endpoint. `/api/v1/auth/google/login` is our protected frontend-to-backend POST, not a Google redirect destination.
8. Copy the Web client ID, ending `.apps.googleusercontent.com`. No client secret is needed for this sign-in-only approach.
9. For public branding, use the actual homepage and a real public privacy policy. This feature adds `/privacy`, available once the user frontend is deployed. Production policy URL: `https://merrycircle-frontend.vercel.app/privacy`. Complete any Console verification requirements before broad release; do not invent ownership of vercel.app.

## Configuration

Local server `.env`:

```dotenv
GOOGLE_CLIENT_ID=YOUR_DEVELOPMENT_WEB_CLIENT_ID.apps.googleusercontent.com
```

Render -> merrycircle-api -> Environment:

```dotenv
GOOGLE_CLIENT_ID=YOUR_PRODUCTION_WEB_CLIENT_ID.apps.googleusercontent.com
```

Only this new backend variable is needed. The frontend reads the public client ID from `/api/v1/auth/google/config`, avoiding separate frontend/backend audience values. Do not add a Google client secret. Existing Vercel MERRYCIRCLE_APP and MERRYCIRCLE_API_ORIGIN settings stay unchanged. Existing user/admin origin lists stay separate; do not add accounts.google.com to ALLOWED_ORIGINS. Google features stay hidden when the client ID is blank, and ordinary password login continues to work.

## Safe linking and first-time signup

- New users: open `/signup`, confirm 18+ self-attestation, then choose Continue with Google. Name/password fields are not required for the Google path. Google supplies a profile name; any entered display name is preserved. Organizer eligibility and review rules are unchanged.
- New users starting from `/login`: a verified Google proof with `GOOGLE_SIGNUP_REQUIRED` opens an inline "One last step" panel instead of a red error. Confirm 18+ and choose Create account and continue. The same proof is resubmitted with explicit attestation; there is no second Google popup or password requirement. Its continuation exists only in memory and is cleared on challenge expiry, refresh, account switch, failure, success or unmount. Returning users skip this panel. The backend's 409 remains the expected protocol signal and its age gate is unchanged.
- Existing Google-linked users: Continue with Google on `/login`. Safe next links and pending invitations survive session rotation.
- Existing password users: matching email alone never links accounts. First sign in with the MerryCircle password. In Profile -> Google sign-in, enter the current password and choose the Google account with the same email. Linking rotates the current session and retains the password method.
- Google email matching an administrator's address creates/authenticates only an independent non-admin account. A database trigger prevents Google identities from pointing at administrators.
- The Google subject (`sub`), not email, identifies returning users. A provider email change does not silently replace the stored account email or attach a different account.
- Google's Gmail/Workspace authority can verify the matching email. For arbitrary third-party addresses without Workspace authority, Google sign-in is allowed but MerryCircle does not claim current mailbox ownership just because an old Google email_verified claim exists.

## Implementation and failure handling

Routes: `app/routes/google_auth.py`. Business logic: `app/services/google_auth.py`. Official token verification and public-key caching: `app/auth/google.py`. Frontend provider UI: `apps/shared/GoogleSignIn.tsx` in the frontend repository.

New endpoints under `/api/v1/auth/google`: GET config; POST challenge; POST login; GET status; POST link. All use existing origin/CSRF/session infrastructure. Status/link require a user account; link also requires fresh password confirmation. There are no Google admin endpoints.

Nonce challenges are random, hashed in the current session, expire after five minutes and are purpose-bound (login/link). Successful authentication/linking consumes the challenge and rotates/revokes the old session. Row locks and unique Google subject/user constraints protect concurrent callbacks. Account locks precede session locks; web last_seen updates are deferred to reads to avoid an early session-row lock on auth POSTs.

The official Google SDK verifies signed tokens using HTTPS public certificates cached with Google's cache headers. Only public certificates are cached, never tokens. Verification concurrency and transport timeouts are bounded; cancellation keeps the slot until the thread finishes. Google outages fail closed with a safe 503, without disabling email/password authentication. Existing PostgreSQL-backed rate limiting still protects attempts when Redis is unavailable.

Client script/nonce failures offer a retry. Credentials are held only in the callback, not mutation variables, URLs or persisted storage. Redirects use safe local paths. The admin production bundle excludes Google's script. Production uses origin-only cross-site referrers and popup-compatible COOP; local HTTP development uses Google's documented referrer policy.

Useful error codes: GOOGLE_NOT_CONFIGURED (missing ID), GOOGLE_UNAVAILABLE (certificate transport unavailable), GOOGLE_SIGN_IN_FAILED (invalid proof), GOOGLE_CHALLENGE_EXPIRED (expired/reused/cross-browser/purpose mismatch), GOOGLE_LINK_REQUIRED (password account must link explicitly), GOOGLE_SIGNUP_REQUIRED (first-time user needs age attestation), GOOGLE_EMAIL_MISMATCH (wrong Google account), GOOGLE_LINK_CONFLICT (already connected elsewhere).

## Migration and testing

Migration `0006` adds Google identities, persisted email-verification state and nonce fields, and permits passwordless non-admin accounts. It preserves existing IDs, password hashes and sessions; existing emails remain unverified. Administrator passwords remain mandatory at database level. It is forward-only once Google-only accounts exist.

No application-schema migration is performed automatically. Local `.env` currently points to the shared cloud application database. Applying the command below changes that shared database, so back up and coordinate the backend release. Keep Google disabled in production until the new backend is live.

```powershell
cd C:\Users\Lenovo\projects\event_organizer\server
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

Expected: `0006 (head)`. The new backend requires this revision even while Google is disabled. Deploy the new backend after migration, then the frontend, then configure production GOOGLE_CLIENT_ID and redeploy the backend. Keep existing admin MFA key/origins unchanged. Do not roll back to password-required code after creating Google-only users.

Local manual testing after the coordinated migration:

```powershell
# Terminal 1
cd C:\Users\Lenovo\projects\event_organizer\server
.\.venv\Scripts\python.exe run.py
```

```powershell
# Terminal 2
cd C:\Users\Lenovo\projects\event_organizer\merrycircle-frontend
npm.cmd run dev
```

Open http://localhost:5173/signup. Confirm 18+, use Google, check Profile, sign out, then sign in again. For an existing password account, test explicit linking from Profile. Administrator login at localhost:5174/login must have no Google option. In production repeat these checks on the public user origin; confirm the admin app remains password/MFA only. Check that `/api/v1/auth/google/config` reports enabled=true and the expected public client ID; never share passwords, session cookies or actual ID tokens in debugging.

Automated tests require no real Google account or API key: generated signing keys exercise the official token verifier, and synthetic SDK fixtures exercise UI callbacks. Real PostgreSQL tests use only merrycircle_test and include nonce/replay races, account separation, suspension and a rolled-back actual migration rehearsal. These do not replace an owner's first live Google consent/sign-in check.

Verified locally on 2026-12-28: 120 backend unit tests; 30 cloud PostgreSQL Google/admin/security/race/migration regression tests; 34 mobile/PWA browser tests (including five Google scenarios); 15 admin browser tests; and 13 frontend unit tests passed. Type checking, Ruff, production-only backend imports, generated API types, all 193 frame mappings and both isolated Vercel artifacts passed. The application schema was not migrated, production was not deployed, and live Google consent was not exercised.

References: [Google setup and JavaScript callback](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid), [server-side token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token), [basic-sign-in audience exception](https://support.google.com/cloud/answer/15549945), [production OAuth policies](https://developers.google.com/identity/protocols/oauth2/production-readiness/policy-compliance).
