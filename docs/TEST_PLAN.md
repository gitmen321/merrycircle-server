# Verification plan

pytest/HTTPX and isolated real Supabase PostgreSQL; Vitest/React Testing Library; Playwright. Never use SQLite to claim concurrency correctness.

Required races: last seat/many contenders; same idempotency key and conflicting payload; cancellation/rebooking; expiry vs checkout; capacity vs booking; event cancel vs confirmation; price changes/quote snapshots; duplicate payments/refunds; invite redeem/revoke; gift draw vs enrollment/withdrawal; duplicate workers and lease recovery.

Authorization: cross-account/org, admin privilege escalation, private addresses/maps, gift outputs, CSRF/session expiry/revocation, manual recovery, rate limits. E2E: admin review → publish → book/fake pay → gift enroll/draw/private reveal → check-in → actual metrics.

Design: 193 IDs classified; 320/390/768/1280 widths; keyboard/focus, text zoom, reduced motion, all palette contrasts, theme isolation/persistence, no fixture identity/metrics, private cache exclusions, server-clock countdown and navigation restoration.

CI: migrations empty/prior schema, backend, generated API drift, TS, frontend tests/builds. Cloud secrets absent must explicitly fail/skip integration with reason. Load evidence records workload/environment/concurrency/latency/errors; no unmeasured scale claims.
