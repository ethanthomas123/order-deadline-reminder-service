from datetime import datetime, timezone

from order_reminders import OrderDeadlineRequest, dispatch_order_update


class RecordingPublisher:
    def __init__(self) -> None:
        self.calls: list[tuple[dict[str, str], str]] = []

    def queue_publish(self, *, payload: dict[str, str], idempotency_key: str) -> dict:
        self.calls.append((payload, idempotency_key))
        return {"accepted": True}


def test_completed_checkout_hands_fulfillment_deadline_to_queue() -> None:
    publisher = RecordingPublisher()
    request = OrderDeadlineRequest(
        order_id="ord_1042",
        customer_id="cus_88",
        checkout_due_at=datetime(2026, 9, 5, 10, 0, tzinfo=timezone.utc),
        fulfillment_due_at=datetime(2026, 9, 6, 16, 0, tzinfo=timezone.utc),
        receipt_due_at=datetime(2026, 9, 10, 9, 0, tzinfo=timezone.utc),
        completed_stages=frozenset({"checkout"}),
    )

    decision = dispatch_order_update(request, publisher)

    assert decision is not None
    assert decision.stage == "fulfillment"
    assert publisher.calls == [
        (
            {
                "event": "customer_order_deadline",
                "order_id": "ord_1042",
                "customer_id": "cus_88",
                "stage": "fulfillment",
                "due_at": "2026-09-06T16:00:00+00:00",
            },
            "order-ord_1042-fulfillment-2026-09-06T16:00:00+00:00",
        )
    ]
