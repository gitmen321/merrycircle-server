# Part 2: query performance, cursor pagination, and concurrency verification

Workspace: `C:\Users\Lenovo\projects\event_organizer`. Backend: `server`; frontend: `merrycircle-frontend`.
Redis caching and token buckets remain Part 3 and are not included here.

## What changed

- Growing discovery, host-event, booking, notification, attendee, and admin lists support keyset pagination.
  The frontend uses it everywhere on those lists. Organization membership lists remain small existing lists.
- Page navigation uses a deterministic `(sort_value, id)` boundary, a capped page size, and `LIMIT size+1`.
  Cursor requests perform neither OFFSET nor an automatic total-count query. Exact totals are opt-in.
- Tokens are scoped to the endpoint, caller, filters, sort direction, and page size, and expire after one hour.
  Permissions are checked afresh on each request. Tokens are validated using the standard Python HMAC API;
  they are not credentials and do not bypass authorization. Tokens contain an ID and time/price boundary,
  not venue addresses, names, invitation tokens, or gift assignments. They are not encrypted.
- The bookings list batches payments, check-ins, events, and private event projections. Twenty booking
  projections now use at most twelve queries, instead of executing each booking's queries independently.
- User `last_seen_at` writes are coalesced to once per minute. Seven-day absolute expiry and immediate
  suspension/revocation checks remain. Admin activity continues updating every request for its idle limit.
- Mobile and admin use shared Previous/Next/First results controls. Filter changes clear the cursor.
  Back/Forward restores the cursor and known previous boundaries; reloaded deep links can return to the
  first results. Expired links offer First results. Pending navigation cannot be double-submitted.
- Lists report the number shown, not an invented total. Dashboard statistics retain their actual counts.
  Discovery refresh returns to the first results while retaining filters. Controls wrap at phone widths.
  Changing search text retains focus instead of treating each keystroke as a full page navigation.

## API and compatibility

Add `pagination=cursor` to an existing list URL. Optional parameters are `cursor`, `page_size` (1-100),
and `include_total=true`. Example: `/api/v1/events?pagination=cursor&page_size=20&theme=coffee`.

```json
{
  "items": [],
  "has_more": false,
  "next_cursor": null,
  "page_size": 20,
  "total": null
}
```

Existing event-list response settings omit null fields, so `next_cursor`/`total` can be absent on those
responses. Follow `has_more` and use a returned `next_cursor`; do not construct one. `total` is populated
only when explicitly requested. The authoritative OpenAPI contract and generated frontend types are updated.

Discovery sorts by start time, newest, or price, with matching ID direction for ties. Other growing lists
sort newest first; admin also supports oldest first. Cursor attendees are newest-booked first; legacy
attendee pages retain alphabetical order. This keeps guest names out of cursor URLs. Nullable sort fields,
where supported, follow a null-last policy. Published discovery requires a scheduled start.

Old `page`/`page_size` requests still return their original shape during rollout, with page capped at 1000.
Cursor mode requires `page=1` or no page parameter. This adapter protects older deployed frontends; the
new frontend never sends numbered-page requests for these lists. Remove the adapter in a later release
after production clients have migrated. Deploy the backend before the new frontend.

Cursor pagination avoids shifts caused by inserts ahead of the current position; it is not a frozen
snapshot of mutable events. Changes to a sort value or eligibility can change results during browsing.
Refresh to see new records. Old tokens can expire or become invalid following a secret rotation or login
change, and should return a friendly 422 rather than silently ignoring the boundary.

## Index migration 0004

Six existing ordered indexes are rebuilt with matching tuple directions: event created/status/host/
organization order, bookings per user, and notifications per user. Matching ascending columns support
both forward ascending and backward descending tuple scans. Four additions target users/admin bookings,
review status order, and confirmed attendee booking order. Other existing useful indexes remain.

Replacement indexes are constructed CONCURRENTLY before the old index is dropped. Their validity is
checked before the swap; an invalid temporary build is removed on retry. No tables or event data are
rewritten. The migration is performance-only: readiness still accepts schema 0002 and later compatible
revisions. Deploy the new backend before applying 0004: older health checks cannot recognize a migration
revision absent from their own build, even though the data/index changes are compatible. Legacy mixed-direction sorting may need
an extra sort; that temporary interface is not the optimized path.

Apply from `server` using the configured migration role and cloud PostgreSQL:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Do not run multiple migration processes simultaneously. Builds can still wait for active transactions;
the configured lock/statement timeouts bound that wait. On failure, inspect the migration status and retry
after resolving the reported cause. A rollback can first revert application commits without reverting
indexes; downgrade to 0003 only when deliberately restoring the previous index definitions.

## Measured query evidence

An EXPLAIN ANALYZE/BUFFERS test generated 6,000 synthetic users inside `merrycircle_test`, alongside
existing isolated test fixtures. No production user records were used or modified for the measurement.

| Query | Rows processed at busiest node | PostgreSQL execution time | Shared hit blocks |
| --- | ---: | ---: | ---: |
| First 20, before ordered index | 6,120 | 2.171 ms | 113 |
| First 20, after ordered index | 20 | 0.068 ms | 1 |
| Deep OFFSET 5001, indexed | 5,021 | 1.819 ms | 176 |
| Same continuation using keyset | 20 | 0.065 ms | 3 |

The first query changed from a sequential scan plus sort to an index-only scan. These are representative
server execution measurements from one small synthetic dataset, not end-to-end HTTP latency, a universal
speed multiplier, or proof of a production user capacity. Small tables can legitimately use sequential
scans. No trigram indexes were added without representative evidence of a substring-search bottleneck.
The reproducible measurement test stores its sanitized report in `.local/part2-query-evidence.json`.

## Concurrency verification

The cloud tests use independent transactions against `merrycircle_test`. New scenarios start competing
requests together and inspect the resulting database records, not only HTTP status codes:

- Twelve accounts compete for three paid holds: exactly three bookings/payments, nine controlled denials.
- Six simultaneous retries with the same key create one free booking and one confirmation notification job.
- Repeated simulated checkout and cancellation requests leave one payment, at most one full refund,
  and a consistent cancelled state.
- Two edits based on the same version permit one save and reject the stale version.
- Check-in and cancellation cannot both succeed for the same booking.

The existing suite additionally covers eight accounts competing for free seats, hold expiry, price
snapshots, capacity-reduction races, event cancellation versus checkout, invitation redemption contention,
immutable simultaneous gift draws, draw versus withdrawal/cancellation, and duplicate worker leases.
This supplies evidence for the tested invariants; it does not establish immunity to every possible race
or guarantee a particular user count. Payments remain explicit simulation.

## Local manual acceptance and rollout

No new package or environment variable is needed. Keep the existing `.env` and SECRET_KEY.
Run `.\.venv\Scripts\python.exe run.py` from the backend folder. Because the local app and Render
share the cloud database, apply 0004 only after the public backend has deployed the new code.
The local app works against 0003 while that rollout is pending.
From the frontend folder, run `npm.cmd run dev`; use another terminal for `npm.cmd run dev:admin`.

1. In discovery, use Next/Previous, change city/theme/date filters, and refresh. Filters persist;
   changing a filter or refreshing resets the boundary. Check browser Back/Forward.
2. In hosting, plans, inbox, and attendees, reach older rows and return. With only one page, controls
   may be absent. With no results after a mutation, Previous/First results must still be available.
3. In admin, search while typing, change status/sort/city, inspect a record, and return. Search keeps
   focus. Counts say how many records are shown; main dashboard statistics remain actual aggregates.
4. Repeat at 320, 390, and desktop widths using keyboard navigation. No horizontal page overflow.
5. Change a cursor character or use an old cursor after changing filters: expect a safe error and
   First results recovery. An ordinary account must still be denied admin/event management access.
6. Using disposable accounts and payment simulation, have two friends attempt the final seat.
   Exactly one should obtain it. Retry the same action after a connection error and verify one booking.

Automated commands:

```powershell
# server
.\.venv\Scripts\python.exe -m ruff check --no-cache app tests
.\.venv\Scripts\python.exe -m pytest -m 'not integration' -q
$env:TEST_DATABASE_CONFIRM_ISOLATED='true'
.\.venv\Scripts\python.exe -m pytest -m integration -q
# Never run two cloud suites together: they reset only the dedicated test schema.

# merrycircle-frontend
npm.cmd run typecheck
npm.cmd test
npm.cmd run test:admin
npm.cmd run test:mobile
npm.cmd run build:hosting
```

Release order: backend build/API verification, optional performance migration, then frontend build.
Verify discovery responds with `has_more` for `pagination=cursor` before activating the frontend release.
Part 3 begins after manual acceptance; no Redis or caching behavior is introduced by this change.

## Verification results (2026-12-25)

- Full backend regression run: 125 passed, one optional live Cloudinary test skipped.
- After adding further cases, focused runs passed all five race tests, four cursor integration tests,
  and 87 unit/static tests. Combined coverage: 130 distinct passing tests, one optional skipped test.
- Frontend type checking, 13 unit tests, 14 admin browser tests, and 29 mobile/PWA scenarios passed
  across the regression and focused rerun. The inbox test initially used the wrong `/inbox` route;
  it was corrected to `/notifications`, then both new pagination browser tests passed.
- Production frontend builds, API type generation, frame-map checks, Ruff, and migration SQL checks passed.
- Migration 0004 was applied and downgraded successfully to verify rollout compatibility. Its final
  application follows deployment of a backend that recognizes the revision. No application records
  were changed by the index migration/downgrade.
- Human manual acceptance and production capacity/load testing are separate from these results.
- GitHub backend CI passed unit, production-dependency import, lint and API-contract checks. Its cloud
  stage did not run because the repository's `TEST_DATABASE_URL` secret is not configured; the cloud
  results above were obtained locally against Supabase, not inferred from that skipped CI stage.
- The production-mode local API returned the new cursor shape against the real Supabase database.
  The public Render endpoint still returned the previous numbered-page shape at final rollout check.
  Database revision was therefore left at 0003 and the frontend release is staged on its Part 2 branch,
  protecting the currently deployed site until Render is updated. After that, apply 0004 and release
  the frontend branch. No new environment setting is required.

Sanitized measurement artifact: [part2-query-plans.json](evidence/part2-query-plans.json).
