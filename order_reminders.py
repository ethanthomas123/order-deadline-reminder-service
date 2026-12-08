"""Deadline choice and the cron-to-queue handoff for an order."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol


Stage = Literal["checkout", "fulfillment", "receipt"]


@dataclass(frozen=True)
class OrderDeadlineRequest:
    order_id: str
    customer_id: str
    checkout_due_at: datetime
    fulfillment_due_at: datetime
    receipt_due_at: datetime
    completed_stages: frozenset[Stage] = frozenset()


@dataclass(frozen=True)
class ReminderDecision:
    order_id: str
    customer_id: str
    stage: Stage
    due_at: datetime

    def as_payload(self) -> dict[str, str]:
        return {
            "event": "customer_order_deadline",
            "order_id": self.order_id,
            "customer_id": self.customer_id,
            "stage": self.stage,
            "due_at": self.due_at.isoformat(),
        }


class ReminderPublisher(Protocol):
    def queue_publish(self, *, payload: dict[str, str], idempotency_key: str) -> dict:
        raise AssertionError("protocol method")


def choose_next_deadline(request: OrderDeadlineRequest) -> ReminderDecision | None:
    deadlines: list[tuple[Stage, datetime]] = [
        ("checkout", request.checkout_due_at),
        ("fulfillment", request.fulfillment_due_at),
        ("receipt", request.receipt_due_at),
    ]
    pending = [(stage, due_at) for stage, due_at in deadlines if stage not in request.completed_stages]
    if not pending:
        return None
    stage, due_at = min(pending, key=lambda item: item[1])
    return ReminderDecision(request.order_id, request.customer_id, stage, due_at)


def dispatch_order_update(request: OrderDeadlineRequest, client: ReminderPublisher) -> ReminderDecision | None:
    decision = choose_next_deadline(request)
    if decision is None:
        return None
    client.queue_publish(
        payload=decision.as_payload(),
        idempotency_key=f"order-{request.order_id}-{decision.stage}-{decision.due_at.isoformat()}",
    )
    return decision


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
