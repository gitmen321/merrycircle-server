# Business rules and acceptance mapping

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
