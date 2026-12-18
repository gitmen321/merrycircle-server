# Booking concurrency and retries

Order: idempotency record → event row → invitation → bookings in UUID order → payment/refund → exchange. Every capacity writer follows the order. Worker never acquires request idempotency locks. Transactions stay short; no external network within locks.

Under event lock expire elapsed holds using database wall clock after lock acquisition, recount confirmed plus unexpired held seats, validate eligibility then insert. Capacity edits, checkout, cancellation, draw and event cancellation serialize with bookings.

Persistent actor/operation/key hash and canonical request fingerprint. Same key/different payload conflicts. Successful mutation/result reference/outbox commit together. Concurrent duplicates serialize with bounded lock waits. Replay rechecks authorization. A lost response returns the already committed result. Seven-day retention; domain constraints remain afterward.

![Booking states](images/05-booking-lifecycle.png)
![Last seat](images/06-last-seat.png)
![Checkout](images/07-checkout.png)
