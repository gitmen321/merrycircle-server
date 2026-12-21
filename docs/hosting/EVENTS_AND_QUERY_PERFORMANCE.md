# Event states, gift enrollment and query performance

## Investigation

The reported admin Events page subsequently loaded. Production requests through
the Vercel proxy were verified with the pilot admin: list HTTP 200 (15 events),
draft filter HTTP 200 (7 drafts), and individual draft inspection HTTP 200. No
production event was published, approved, enabled for gifting, or otherwise
modified during investigation. The exact earlier 404 was not reproduced, so it
is not attributed to indexing or an invented application failure.

Karate Event was DRAFT, its host profile VERIFIED, and gift_enabled false.
Host review approval is Demo verification of the host profile; it does not
publish the host's drafts. There is no per-event PENDING approval state under
the existing business rules. The host must finish the wizard and publish.
The admin Events directory includes drafts; the Host reviews pending queue
contains host review requests. Invalid event status PENDING now returns an
explicit validation message rather than an unexplained empty result.

Host review screens now refresh on mount/window focus, offer a manual refresh,
and poll every 15 seconds while review is pending (not in background tabs).
Host event cards and event detail refetch when the window regains focus.
The user sees the distinction between host approval and draft publication.

## Gift flow

The host enables gifting in wizard step 7, sets a budget and enrollment/draw
schedule, then publishes. A guest must have a confirmed seat before opting in.
Interests and an optional hint are event-specific, not a public profile. The
confirmed pass now explicitly says "Join gift exchange and add interests";
events without gifting explain why interests are unavailable. Gift status
includes confirmed_seat so the interests form is not offered to a held or
unconfirmed booking. Server authorization remains authoritative.

The host draws once from Host tools → Gift exchange after enrollment and the
planned draw time, before event start. At least two eligible confirmed opted-in
participants are required. Draws are idempotent; no reshuffle or public mapping.
Each giver reveals only their own recipient on demand. Existing cancellation,
withdrawal, private result, notification and no-unsolicited-message rules remain.

## Query changes

Event list projection now batches venue, host, organizer, cover, membership and
booking aggregates per page. It shares one server-time snapshot, preserves
confirmed-seat private-address access, manager permissions and held-seat counts,
and runs queries sequentially on the request's existing AsyncSession.

On the existing 15-event dataset, the old projection made 103 SQL calls; the new
one made 7. This measures projection after selecting the page, not the total HTTP
request including auth/rate limits and list count. Observed times varied with
connection warmup and network conditions; no fixed latency improvement is claimed.
An integration test asserts bounded calls for 20 projections and verifies private
fields and counts match the single-event projection.

Admin organizer projection batches accounts and admin event projection shares
server time. Organizer and review name/reference search now runs in SQL with
pagination. The frontend no longer downloads every page to search names.
Substring name search is not claimed to be accelerated by ordinary B-tree
indexes; a trigram index is deferred until scale and EXPLAIN justify it.

## Index migration 0003

| Index | Query supported |
| --- | --- |
| events_admin_order | Admin event creation order and stable page tie-breaker |
| events_status_order | Admin event status filter and creation order |
| events_host_order | Host-owned event listing |
| events_organization_order | Organization event listing |
| events_public_discovery | Partial index for public, published, unsuspended discovery ordered by start |
| events_public_city | Same discovery predicate with case-insensitive city equality |
| bookings_event_state | Event confirmed/held counts and expiry checks |
| bookings_user_order | Account booking history |
| notifications_user_order | Account notification listing |

Indexes are created CONCURRENTLY, are not unique, and do not change booking race
constraints. No indexes, existing data, or access grants are removed. Small tables
may correctly retain sequential scans. The migration is performance-only; the
health check accepts schema 0002 or 0003 while still rejecting missing required
cover schema or an unknown revision. Deploy this code before migrating so the
old strict-head health check remains healthy during rollout.

The migration is version-controlled and model metadata includes the same indexes
for isolated tests. Inspect validity and EXPLAIN after migration. A forced-index
plan can demonstrate index eligibility but is not evidence of a production speedup.

No Redis, application response cache, paid infrastructure, or local PostgreSQL was
added. Further caching is deferred until the user requests it.
