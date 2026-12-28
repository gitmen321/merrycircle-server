# Security and operational privacy

Administrator authentication and deployment are now separated from guest/host identities. See [the current setup and rollout guide](../ADMIN_SECURITY.md) for migration 0005, mandatory MFA, same-email independent identities, operator recovery and separate Vercel projects. The app header never selects a session realm.

Argon2id; 256-bit opaque tokens stored as hashes; HttpOnly SameSite=Lax host-only cookies, Secure under HTTPS. Separate admin and participant cookies. Session rotation, revocation, CSRF token/header and exact Origin checks including authentication. Safe same-origin return paths only.

Participant sessions: seven-day absolute lifetime, including inactivity; no shorter idle cutoff. Sign-out, recovery, suspension, and explicit revocation still apply. Admin: eight-hour absolute, 30-minute idle. Recovery: single-use short-lived token, operator offline identity check, session revocation. Email addresses remain unverified.

Backend object/organization checks on every action; explicit response schemas prevent private field leaks. Gift result no-store, fetched on demand, component memory only. No sensitive URLs or notification bodies. Private invitations exchange fragments through redacted bodies.

JSON logs use allowlisted request ID, route template, status, duration, release, code. No passwords, credentials, cookies, raw bodies, SQL parameters, addresses, contacts, interests or assignments. Rotating 10 MB/five files; gitignored. Admin audit excludes secrets/private mapping.

Login throttling: five failed/account/15 minutes, 30/IP/15 minutes; registration five/IP/hour; recovery five/token. Sensitive account actions 60/minute. PostgreSQL atomic buckets; trusted proxy configuration only.

Retention defaults: expired sessions/recovery seven days; idempotency seven days; jobs/notifications 30 days; gift snapshots 30 days after end; audit and booking/payment history 180 days, preserve unresolved records. Removal anonymizes history and revokes sessions. Pilot choices, no compliance claims.
