# API contract

Version /api/v1. OpenAPI/Pydantic authoritative; generated TypeScript client. IDs UUID, times RFC3339, money integer paise INR. List {items,page,page_size,total}, default20/max100; allowlisted filters/sorts. Mutation errors {error:{code,message,details,request_id}}. 401 session; 403 action denied; 404 inaccessible object; 409 domain/version conflict; 422 validation; 429 rate limit.

Auth: register/login/logout/session; separate admin login; manual recovery complete. Profile/organizer review; organization/member CRUD. Events: discovery/detail, create/patch, publish/cancel, management statistics/attendees. Invitations: create/list/revoke/context/redeem. Bookings: create/own list/detail/cancel, simulated checkout. Gifts: enrollment/preferences, own status, draw/status, my-recipient, withdrawal. Check-in, notifications/read, event reports. Admin directories/detail, review decisions, suspend/restore, report resolution, metrics/revenue/audit/jobs.

Consequential commands require Idempotency-Key. Event PATCH requires version. Held responses include server_time,hold_expires_at and quoted amounts. No card inputs. Sensitive fields omitted via explicit projections. /my-recipient no-store and never prefetched.

Stable codes include EVENT_SOLD_OUT, HOLD_EXPIRED, BOOKING_ALREADY_ACTIVE, CANCELLATION_CLOSED, IDEMPOTENCY_KEY_REUSED, STALE_VERSION, PUBLISH_REVIEW_REQUIRED, DRAW_TOO_EARLY, INSUFFICIENT_GIFT_PARTICIPANTS. Completed draw returns already_completed without mapping.
