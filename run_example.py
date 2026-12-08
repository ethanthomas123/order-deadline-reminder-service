"""Local, deterministic demonstration of the reminder decision and handoff."""

from datetime import datetime, timezone

from order_reminders import OrderDeadlineRequest, dispatch_order_update


class PrintingPublisher:
    def queue_publish(self, *, payload: dict[str, str], idempotency_key: str) -> dict:
        print({"payload": payload, "idempotency_key": idempotency_key})
        return {"accepted": True}


request = OrderDeadlineRequest(
    order_id="ord_1042",
    customer_id="cus_88",
    checkout_due_at=datetime(2026, 9, 5, 10, 0, tzinfo=timezone.utc),
    fulfillment_due_at=datetime(2026, 9, 6, 16, 0, tzinfo=timezone.utc),
    receipt_due_at=datetime(2026, 9, 10, 9, 0, tzinfo=timezone.utc),
    completed_stages=frozenset({"checkout"}),
)

decision = dispatch_order_update(request, PrintingPublisher())
print(f"next reminder: {decision.stage} at {decision.due_at.isoformat()}")
