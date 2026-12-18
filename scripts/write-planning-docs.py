"""Materialize the approved planning artifacts before application work."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIAGRAMS = {
'01-system': '''flowchart LR
  UI[Shared UI and tokens] --> Web[Event React application]
  UI --> Admin[Separate admin React application]
  Web --> Proxy[Same-origin API proxy]
  Admin --> Proxy
  Proxy --> API[Custom FastAPI modular monolith]
  API --> DB[(Supabase PostgreSQL)]
  Worker[Separate Python worker] --> DB
  API --> Logs[Redacted JSON logs]
  Worker --> Logs
''',
'02-database': '''erDiagram
  USER ||--o{ SESSION : authenticates
  USER ||--o| ORGANIZER_PROFILE : hosts
  ORGANIZER_PROFILE ||--o{ REVIEW : requests
  USER ||--o{ MEMBERSHIP : joins
  ORGANIZATION ||--o{ MEMBERSHIP : contains
  ORGANIZATION o|--o{ EVENT : owns
  USER ||--o{ EVENT : hosts
  EVENT ||--o{ INVITATION : shares
  INVITATION ||--o| REDEMPTION : binds
  EVENT ||--o{ BOOKING : receives
  USER ||--o{ BOOKING : attempts
  BOOKING ||--o{ PAYMENT : simulates
  PAYMENT ||--o| REFUND : reverses
  BOOKING ||--o| CHECKIN : attends
  EVENT ||--o{ ENROLLMENT : offers
  EVENT ||--o{ ASSIGNMENT : assigns
  USER ||--o{ NOTIFICATION : receives
''',
'03-ownership': '''flowchart TD
  User[One account] --> Participant[Own bookings and private recipient]
  User --> Host[Organizer profile]
  Host --> Personal[Personally owned events]
  User --> Membership[Organization membership]
  Membership --> Owner[Owner: members and organization events]
  Membership --> Manager[Manager: organization events]
  Membership --> Member[Member: no management rights]
  User --> Admin[Operator-assigned administrator]
  Admin --> Moderation[Moderation and aggregate reporting]
''',
'04-event-lifecycle': '''stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> PUBLISHED: Eligible manager publishes
  DRAFT --> CANCELLED: Manager cancels
  PUBLISHED --> CANCELLED: Cancel and refund
  PUBLISHED --> COMPLETED: End passes
  note right of PUBLISHED
    Suspension is independent.
    It blocks new activity and discovery.
  end note
''',
'05-booking-lifecycle': '''stateDiagram-v2
  [*] --> CONFIRMED: Free booking
  [*] --> HELD: Priced demo booking
  HELD --> CONFIRMED: Simulated success before expiry
  HELD --> EXPIRED: Database deadline
  HELD --> CANCELLED: Failure or cancellation
  CONFIRMED --> CANCELLED: Eligible cancellation
  EXPIRED --> [*]
  CANCELLED --> [*]
  note right of EXPIRED
    Rebooking creates a new attempt.
  end note
''',
'06-last-seat': '''sequenceDiagram
  participant A as Account A
  participant B as Account B
  participant API as FastAPI
  participant DB as PostgreSQL
  A->>API: Book with key A
  B->>API: Book with key B
  API->>DB: A locks event
  API->>DB: B waits
  API->>DB: A counts and reserves last seat
  DB-->>API: A commits
  API->>DB: B acquires lock and recounts
  DB-->>API: Sold out
  API-->>A: Booking created
  API-->>B: EVENT_SOLD_OUT
''',
'07-checkout': '''flowchart TD
  Hold[Server quote and held seat] --> Lock[Lock event and booking]
  Lock --> Valid{Eligible and unexpired?}
  Valid -->|No| Reject[Reject and reconcile current state]
  Valid -->|Yes| Choice{Simulation choice}
  Choice -->|Success| Confirm[Confirm payment and booking]
  Choice -->|Failure| Fail[Cancel hold and fail payment]
  Hold --> Cleanup[Worker or later booking transaction]
  Cleanup --> Expired[Expire elapsed holds]
  Reject --> New[New attempt requires availability]
''',
'08-gifts': '''flowchart TD
  Seat[Confirmed booking] --> Enroll[Optional private enrollment]
  Enroll --> Deadline[Enrollment closes]
  Deadline --> Draw[Host requests draw]
  Draw --> Lock[Lock and validate]
  Lock --> Existing{Already drawn?}
  Existing -->|Yes| Return[Return completed state]
  Existing -->|No| Assign[Secure shuffle and atomic cyclic assignments]
  Assign --> Reveal[Giver activates reveal]
  Reveal --> Recipient[Fetch only own recipient]
  Recipient --> Withdraw[Withdrawal]
  Withdraw --> Preserve[Preserve mapping and create safe notices]
  Preserve --> Manual[Manual host intervention]
''',
'09-organizer-review': '''stateDiagram-v2
  [*] --> UNVERIFIED
  UNVERIFIED --> PENDING: Submit
  PENDING --> VERIFIED: Demo approval
  PENDING --> REJECTED: Reason recorded
  REJECTED --> PENDING: New submission
  note right of VERIFIED
    Always label Demo verification.
    Suspension remains separate.
  end note
''',
'10-journeys': '''flowchart LR
  subgraph Host
    Profile[Profile] --> Wizard[Eight-step wizard]
    Wizard --> Publish[Preview and publish]
    Publish --> Manage[Invitations and guests]
    Manage --> Draw[Draw and check-in]
  end
  subgraph Guest
    Discover[Browse or invitation] --> Login[Sign in if needed]
    Login --> Book[Review and book]
    Book --> Checkout[Fake checkout if priced]
    Checkout --> Gift[Optional gifting]
    Gift --> Pass[Pass and private reveal]
    Pass --> Arrive[Arrive and meet host]
  end
  Publish --> Discover
  Book --> Manage
  Draw --> Pass
''',
'11-theme-draft': '''flowchart LR
  Theme[Choose curated theme] --> Form[Shared wizard form]
  Form --> Preview[Immediate scoped preview]
  Form --> Draft[Versioned server draft]
  Draft --> Resume[Reload or resume]
  Resume --> Form
  Draft --> Publish[Publish same event]
  Publish --> Detail[Detail and invitation]
  Detail --> Pass[Reservation checkout and pass]
  Pass --> Gifts[Gift screens]
  Publish --> Inspect[Host management and admin inspection]
'''
}

DOCS = {
'product/PRODUCT_SPEC.md': '''# MerryCircle product specification

Come solo. Find your circle.

MerryCircle organizes physical gatherings. One account may host and attend. Two separate mobile-first React applications share a custom FastAPI backend and cloud Supabase PostgreSQL. This pilot collects no real money and performs no real identity verification.

## Included
Public discovery, public/unlisted/invite-only events, individual and organization hosting, demo host review, one-seat bookings, expiring fake checkout, full eligible simulated refunds, optional private gift exchange, manual check-in, durable inbox, reports, moderation, real database aggregates.

## Explicitly deferred
Demographic allocations, residency/nationality controls, waitlists, groups, event-specific delegation, uploads, real KYC/payments, email/WhatsApp delivery, matchmaking, public interest profiles, spare collection codes, deployment.

## Experience
Warm candid fictional gathering images, everyday language, first-ten-minute arrival overview, a named greeting role, complete price and optional gift budget. No romance or replacement-gift guarantee. About lists raazraz621@gmail.com; it is never a default admin identity.
''',
'product/BUSINESS_RULES.md': '''# Business rules and acceptance mapping

| ID | Rule and practical example | Responsible component/data | Acceptance |
|---|---|---|---|
| BR01 | One person hosts one event and attends another | identity/ownership policies | cross-role journey |
| BR02 | Only demo-approved hosts publish public events | events/profile review | unreviewed public publish denied |
| BR03 | Public, unlisted, invite-only are independent of venue type | events/visibility | private public listing hides address |
| BR04 | Private address/map only after confirmation or management authorization | explicit event outputs | anonymous and held seat omit fields |
| BR05 | One seat per account/event, preserve attempts | bookings/partial unique index | cancel then rebook |
| BR06 | Confirmed plus unexpired holds never exceed capacity | event lock/database time | last-seat race |
| BR07 | Expired checkout starts a new attempt; never revive | bookings/payments | expiry-confirmation race |
| BR08 | Retries replay one result; different request/key reuse conflicts | persistent idempotency | concurrent same-key test |
| BR09 | Quotes are server snapshots; all pilot fees zero | payment quote fields | changed ticket price preserves hold |
| BR10 | Before cutoff, refund fully; event cancellation refunds once | refund unique constraint | duplicate cancellation |
| BR11 | Single-use invitation binds to account, not seat | invitations/redemptions | two-account redemption race |
| BR12 | Gifting optional, confirmed participants only, two minimum | enrollment/draw | property and race tests |
| BR13 | Draw immutable; only giver gets own recipient | assignments/safe responses | cross-user/admin denied |
| BR14 | Withdrawal preserves mappings and alerts affected people | gift workflow/jobs | recipient absent notice |
| BR15 | Check-in requires manager, confirmed seat, eligible event | unique check-in | duplicate and unauthorized requests |
| BR16 | Suspension separate from review/lifecycle | moderation/audit | restore cannot reopen cancellation |
| BR17 | Organization owner manages members; manager handles all org events | membership | last-owner and cross-org tests |
| BR18 | Self-declared 18+, no age/gender/nationality collection | registration | adult attestation required |
| BR19 | Theme persists but changes no permissions or prices | event theme/version | theme isolation and resume |
| BR20 | Notifications and logs exclude private gifts/tokens/addresses | outbox/log allowlists | sensitive-output tests |

Capacity defaults 1–500, configurable maximum. Hold default ten minutes. Cancellation cutoff defaults to start. Draw requires opt-in deadline and planned draw time to pass before start. Check-in window two hours before start through end, with reasoned override only for otherwise eligible seats. All are pilot product choices, not legal claims.
''',
'product/USER_WORKFLOWS.md': '''# User workflows

Guest: browse anonymously → inspect greeting, venue summary, price and gifts → sign in with safe return path → redeem invitation if needed → review → book → fake checkout if priced → optional gifting → pass → arrive.

Host: profile → optional organization → demo review → theme → essentials → schedule → venue → seats/pricing → visibility → gifting → review/publish → share → manage → draw → check-in.

Admin: separate sign-in → review queue → decision with reason → reports/moderation → aggregate metrics → audit/failed jobs.

All pending states preserve context. Lost responses retry with the same idempotency key. Browser back restores values/focus/scroll. Completed draws and cancellation cannot be undone by navigation.

![Journeys](../architecture/images/10-journeys.png)
''',
'product/DECISIONS.md': '''# Approved decisions

- Custom FastAPI; Supabase PostgreSQL only; no local database or Docker.
- Local-first, free services only. Deployment is separate.
- Fake checkout retained; all fees start at zero.
- One account hosts/attends; admins assigned by operator only.
- Organization-wide owner/manager/member permissions, no event grants.
- Public hosts require Demo verification; unlisted/invite-only do not.
- Manual recovery with short-lived operator-issued code, emails unverified.
- Manual gift draw, immutable cycle, snapshot interests, manual withdrawal intervention.
- Curated covers/fonts; four themes; generated photos are fictional illustrations.
- Self-declared adult eligibility; no category allocations or waitlist.
- Private Gitmen321/merrycircle, local author and verified noreply address; no global Git changes.

Future real payments need provider webhook verification and explicit late-payment reconciliation/refunds. Future KYC needs signed status updates, minimal references, audit and revocation; never government document storage in this pilot.
''',
'architecture/ARCHITECTURE.md': '''# Architecture

Modular monolith: identity, organizations/reviews, events/invitations, bookings/payments, gifts, attendance, notifications/jobs, moderation/metrics/audit. Routes validate input and call services; services enforce authorization and own transactions. Separate AsyncSession per request/task.

Two React/Vite apps and shared UI/API-client packages. Local Vite proxies /api; future one HTTPS origin serves /, /admin, /api. No Supabase browser client or database credentials in JavaScript.

Supabase session pooler supports IPv4, TLS required. Small runtime pools; separate migration role; private merrycircle schema; revoke PUBLIC/anon/authenticated. Alembic is authoritative. Dedicated free cloud test database required. Never reset tester databases.

Worker is a separate explicit Python process, not an API startup scheduler. PostgreSQL claiming, leases, bounded retries, dedupe and failed-job visibility.

![System](images/01-system.png)
![Ownership](images/03-ownership.png)
![Theme persistence](images/11-theme-draft.png)
''',
'architecture/DATABASE_SCHEMA.md': '''# Database schema

UUID primary keys; timezone-aware timestamps; explicit checks and foreign keys. See the model metadata and initial Alembic revision for executable columns and constraints. No automatic create_all on API startup.

Users/sessions/recovery: normalized unique email, hash, attestation, admin/suspension; opaque hashed sessions and recovery tokens. Organizer profiles/review snapshots retain decisions. Organizations/memberships enforce unique user membership and owner protection.

Events contain owner/org, lifecycle/suspension, capacity, price, deadlines, IANA timezone, theme, cover/focal point and version. Venue fields are event-specific snapshots and serialized by permission. Bookings are historical attempts and include holds/quotes/display references. Payments/refunds preserve simulated finance history.

Enrollments and assignments use event-scoped composite keys; unique giver and recipient, no self-assignment. Check-in unique per booking. Jobs, notifications, reports, audit, idempotency and rate buckets support actual workflows.

Partial unique active booking index covers HELD/CONFIRMED; expire old held rows before replacement. Never use now() in a partial unique predicate. Index actual list/claim/filter paths and FKs.

![Relationships](images/02-database.png)
''',
'architecture/SECURITY.md': '''# Security and operational privacy

Argon2id; 256-bit opaque tokens stored as hashes; HttpOnly SameSite=Lax host-only cookies, Secure under HTTPS. Separate admin and participant cookies. Session rotation, revocation, CSRF token/header and exact Origin checks including authentication. Safe same-origin return paths only.

Participant sessions: seven-day absolute, 24-hour idle. Admin: eight-hour absolute, 30-minute idle. Recovery: single-use short-lived token, operator offline identity check, session revocation. Email addresses remain unverified.

Backend object/organization checks on every action; explicit response schemas prevent private field leaks. Gift result no-store, fetched on demand, component memory only. No sensitive URLs or notification bodies. Private invitations exchange fragments through redacted bodies.

JSON logs use allowlisted request ID, route template, status, duration, release, code. No passwords, credentials, cookies, raw bodies, SQL parameters, addresses, contacts, interests or assignments. Rotating 10 MB/five files; gitignored. Admin audit excludes secrets/private mapping.

Login throttling: five failed/account/15 minutes, 30/IP/15 minutes; registration five/IP/hour; recovery five/token. Sensitive account actions 60/minute. PostgreSQL atomic buckets; trusted proxy configuration only.

Retention defaults: expired sessions/recovery seven days; idempotency seven days; jobs/notifications 30 days; gift snapshots 30 days after end; audit and booking/payment history 180 days, preserve unresolved records. Removal anonymizes history and revokes sessions. Pilot choices, no compliance claims.
''',
'architecture/BOOKING_CONCURRENCY.md': '''# Booking concurrency and retries

Order: idempotency record → event row → invitation → bookings in UUID order → payment/refund → exchange. Every capacity writer follows the order. Worker never acquires request idempotency locks. Transactions stay short; no external network within locks.

Under event lock expire elapsed holds using database wall clock after lock acquisition, recount confirmed plus unexpired held seats, validate eligibility then insert. Capacity edits, checkout, cancellation, draw and event cancellation serialize with bookings.

Persistent actor/operation/key hash and canonical request fingerprint. Same key/different payload conflicts. Successful mutation/result reference/outbox commit together. Concurrent duplicates serialize with bounded lock waits. Replay rechecks authorization. A lost response returns the already committed result. Seven-day retention; domain constraints remain afterward.

![Booking states](images/05-booking-lifecycle.png)
![Last seat](images/06-last-seat.png)
![Checkout](images/07-checkout.png)
''',
'architecture/GIFT_EXCHANGE.md': '''# Private gift exchange

Confirmed opted-in participants only; deadline enforced by server. At least two. Serialize enrollment/withdrawal/draw against event row. Secure Fisher–Yates shuffle then cyclic assignment. Each person gives/receives once, no self; one cycle does not uniformly sample every derangement.

Draw assignments, snapshots and completed state commit atomically. Unique giver/recipient per event; composite FKs prevent crossing events. Retries return existing draw status/count without mapping. Never reshuffle. Two-person notice explains inference. Late bookers may attend but do not join drawn exchanges.

Recipient fetched on deliberate reveal by authorized giver only. No admin/host mapping endpoint. Interests snapshot at draw; no public interests. No automated public reveal. Withdrawals preserve original mapping, mark intervention, notify affected parties generically; recipient absent view stops silent shopping. Manual spare handling, no collection codes or guarantee.

![Gift flow](images/08-gifts.png)
''',
'api/API_SPEC.md': '''# API contract

Version /api/v1. OpenAPI/Pydantic authoritative; generated TypeScript client. IDs UUID, times RFC3339, money integer paise INR. List {items,page,page_size,total}, default20/max100; allowlisted filters/sorts. Mutation errors {error:{code,message,details,request_id}}. 401 session; 403 action denied; 404 inaccessible object; 409 domain/version conflict; 422 validation; 429 rate limit.

Auth: register/login/logout/session; separate admin login; manual recovery complete. Profile/organizer review; organization/member CRUD. Events: discovery/detail, create/patch, publish/cancel, management statistics/attendees. Invitations: create/list/revoke/context/redeem. Bookings: create/own list/detail/cancel, simulated checkout. Gifts: enrollment/preferences, own status, draw/status, my-recipient, withdrawal. Check-in, notifications/read, event reports. Admin directories/detail, review decisions, suspend/restore, report resolution, metrics/revenue/audit/jobs.

Consequential commands require Idempotency-Key. Event PATCH requires version. Held responses include server_time,hold_expires_at and quoted amounts. No card inputs. Sensitive fields omitted via explicit projections. /my-recipient no-store and never prefetched.

Stable codes include EVENT_SOLD_OUT, HOLD_EXPIRED, BOOKING_ALREADY_ACTIVE, CANCELLATION_CLOSED, IDEMPOTENCY_KEY_REUSED, STALE_VERSION, PUBLISH_REVIEW_REQUIRED, DRAW_TOO_EARLY, INSUFFICIENT_GIFT_PARTICIPANTS. Completed draw returns already_completed without mapping.
''',
'TEST_PLAN.md': '''# Verification plan

pytest/HTTPX and isolated real Supabase PostgreSQL; Vitest/React Testing Library; Playwright. Never use SQLite to claim concurrency correctness.

Required races: last seat/many contenders; same idempotency key and conflicting payload; cancellation/rebooking; expiry vs checkout; capacity vs booking; event cancel vs confirmation; price changes/quote snapshots; duplicate payments/refunds; invite redeem/revoke; gift draw vs enrollment/withdrawal; duplicate workers and lease recovery.

Authorization: cross-account/org, admin privilege escalation, private addresses/maps, gift outputs, CSRF/session expiry/revocation, manual recovery, rate limits. E2E: admin review → publish → book/fake pay → gift enroll/draw/private reveal → check-in → actual metrics.

Design: 193 IDs classified; 320/390/768/1280 widths; keyboard/focus, text zoom, reduced motion, all palette contrasts, theme isolation/persistence, no fixture identity/metrics, private cache exclusions, server-clock countdown and navigation restoration.

CI: migrations empty/prior schema, backend, generated API drift, TS, frontend tests/builds. Cloud secrets absent must explicitly fail/skip integration with reason. Load evidence records workload/environment/concurrency/latency/errors; no unmeasured scale claims.
''',
'IMPLEMENTATION_PLAN.md': '''# Implementation milestones

1. Documents/frame mapping/diagrams: save and inspect SVG/PNG before coding.
2. Foundation: API/two apps/UI, fonts, logging/config, health, dependency locks.
3. Persistence/auth: cloud migrations, sessions, policies, manual recovery, synthetic seed.
4. Hosting/events: review, organizations, themes/wizard, visibility/invites/discovery.
5. Booking/payment: event locks, idempotency, expiry, fake checkout/cancel/refunds.
6. Gifts/operations: private immutable draw, withdrawals, worker, notifications/check-in.
7. Complete responsive interfaces/admin with tests.
8. Run demo, evidence/load checks, setup docs and honest limitations report.

Each phase depends on previous invariants; commit/push coherent verified groups. Never force push. Private Gitmen321/merrycircle, repository-local author and verified noreply; GitHub auth presently requires repair. Cloud target undecided; unrelated connected databases untouched. Deployment separate.
''',
'DEMO_WALKTHROUGH.md': '''# Demo walkthrough

Use only synthetic marked seed records in development. Dates relative to seed time. Generate local credentials during seeding; never hardcode in UI or enable seed in production.

Admin reviews pending organizer (Demo verification). Host creates public themed event and previews greeting, price and optional gift instructions. Participant browses anonymously, signs in, books and uses explicit simulation. Two confirmed people opt into gifts. After deadline host draws once; each sees only own recipient. Host checks in attendee; admin counts update. Exercise expired hold, private venue, sold out, cancellation/rebook, withdrawal and report.

Reset only an explicitly named demo batch. Record working/simulated/deferred/untested features separately. See README for verified setup and run commands as implementation progresses.
''',
'PARTNER_OVERVIEW.md': '''# MerryCircle

## Come solo. Find your circle.

Find a welcoming gathering, understand the first ten minutes, reserve a place and meet people in person. Hosts explain who greets you, where to arrive, what a ticket costs, and whether to join an optional gift exchange.

The pilot demonstrates public discovery, private invitations, thoughtful host tools and a private gift surprise. Payments and host review are explicitly simulated. There is no matchmaking or unsolicited messaging.

![Guest and host journeys](architecture/images/10-journeys.png)
![Platform overview](architecture/images/01-system.png)
''',
'design/DESIGN_SYSTEM.md': '''# Responsive design system

Reference 390×844; reflow from320 with16–24px gutters, natural scroll,16px body,44px targets, safe areas and virtual keyboard. DM Sans body/control/data; Fraunces expressive headings/italic accents only. Bundle OFL files and rupee-capable fallback. SVG names for controls, decorative SVG aria-hidden.

Shared UI primitives: buttons/fields/chips, photo cards, private address panels, pass cards, confirmation dialogs, inbox rows, step progress, bottom navigation, mobile admin lists and desktop sortable paginated tables. At most one dominant action per view.

Scoped christmas/new_year/coffee/custom variables from package tokens; stable cross-event/security/admin shell. Independent semantic error/success/warning/focus contrast. Themes never alter authorization or prices. Curated covers and focal point; generated fictional photos never host identities.

Press100ms, navigation180–240ms/8px, theme200ms, deliberate reveal450–580ms. Brief sparkle settles. Reduced motion immediate. No snow/flashing/audio/continuous form animation. No private prefetch or animation-triggered mutations.

![Draft propagation](../architecture/images/11-theme-draft.png)
''',
'design/DISCREPANCIES.md': '''# Reference discrepancies

| Frames | Resolution |
|---|---|
| seats*,stats,revenue | Zero fees; no5% deducted; future buyer fee added |
| pay* | Ten-minute configured hold, server time |
| reset,sent,password | Operator-assisted recovery, no email claim/sample link |
| member,membership,org | Organization-wide roles; owner-only changes |
| backup,spare | Manual guidance; no collection codes |
| cover | Curated selector; no uploads |
| ticket*,private,record* | Real opaque server reference; no authorization by code |
| change | Date/venue edits always notify durably |
| denied | No identity-switch shortcut |
| wait,leave | Deadline gates enrollment, manual draw; post-draw withdrawal |
| person | Event host summary only, no public interests/messaging |
| all | Real session/resources/counts; no hardcoded sample credentials/links |

All193 frame IDs live in frame-index.json and FRAME_MAP.md. Design-kit frames are documentation; repeated themes parameterize one component; feedback derives from real mutation/resource state. Missing responsive/expired-session/failed-job/concurrent-edit states follow shared primitives and backend rules.
'''
}

for name, source in DIAGRAMS.items():
    target = ROOT / 'docs/architecture/mermaid' / (name + '.mmd')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding='utf-8')
for name, content in DOCS.items():
    target = ROOT / 'docs' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding='utf-8')
print(f'Wrote {len(DOCS)} documents and {len(DIAGRAMS)} editable diagrams.')
