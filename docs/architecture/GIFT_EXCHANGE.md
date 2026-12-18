# Private gift exchange

Confirmed opted-in participants only; deadline enforced by server. At least two. Serialize enrollment/withdrawal/draw against event row. Secure Fisher–Yates shuffle then cyclic assignment. Each person gives/receives once, no self; one cycle does not uniformly sample every derangement.

Draw assignments, snapshots and completed state commit atomically. Unique giver/recipient per event; composite FKs prevent crossing events. Retries return existing draw status/count without mapping. Never reshuffle. Two-person notice explains inference. Late bookers may attend but do not join drawn exchanges.

Recipient fetched on deliberate reveal by authorized giver only. No admin/host mapping endpoint. Interests snapshot at draw; no public interests. No automated public reveal. Withdrawals preserve original mapping, mark intervention, notify affected parties generically; recipient absent view stops silent shopping. Manual spare handling, no collection codes or guarantee.

![Gift flow](images/08-gifts.png)
