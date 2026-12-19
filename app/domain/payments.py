"""Payment boundary. No external calls or real financial instruments in this pilot."""

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class PaymentOutcome:
    status: Literal["SUCCEEDED", "FAILED"]
    booking_state: Literal["CONFIRMED", "CANCELLED"]


class PaymentSimulator(Protocol):
    def simulate(self, outcome: Literal["SUCCESS", "FAILURE"]) -> PaymentOutcome: ...


class DemoPayments:
    def simulate(self, outcome: Literal["SUCCESS", "FAILURE"]) -> PaymentOutcome:
        return (
            PaymentOutcome("SUCCEEDED", "CONFIRMED")
            if outcome == "SUCCESS"
            else PaymentOutcome("FAILED", "CANCELLED")
        )


payments: PaymentSimulator = DemoPayments()
# A future provider uses verified webhooks/outside-lock I/O and explicit late-payment reconciliation.
