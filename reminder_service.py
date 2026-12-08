"""Runnable HTTP service that accepts cron callbacks and queues order updates."""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from infrai_client import InfraiClient, InfraiError
from order_reminders import OrderDeadlineRequest, dispatch_order_update, parse_utc


class ReminderHandler(BaseHTTPRequestHandler):
    client_factory = InfraiClient
    pending_orders: dict[str, OrderDeadlineRequest] = {}

    def do_POST(self) -> None:
        if self.path == "/orders":
            self._accept_order()
        elif self.path == "/reminders/dispatch":
            self._dispatch_pending()
        else:
            self._reply(404, {"error": "route_not_found"})

    def _accept_order(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length))
            request = OrderDeadlineRequest(
                order_id=body["order_id"],
                customer_id=body["customer_id"],
                checkout_due_at=parse_utc(body["checkout_due_at"]),
                fulfillment_due_at=parse_utc(body["fulfillment_due_at"]),
                receipt_due_at=parse_utc(body["receipt_due_at"]),
                completed_stages=frozenset(body.get("completed_stages", [])),
            )
            self.pending_orders[request.order_id] = request
            self._reply(202, {"accepted": request.order_id})
        except (KeyError, ValueError, json.JSONDecodeError) as exc:
            self._reply(400, {"error": "invalid_order", "detail": str(exc)})

    def _dispatch_pending(self) -> None:
        try:
            queued = []
            client = self.client_factory()
            for order_id, request in list(self.pending_orders.items()):
                decision = dispatch_order_update(request, client)
                if decision is not None:
                    queued.append(decision.as_payload())
                del self.pending_orders[order_id]
            self._reply(200, {"queued": queued})
        except InfraiError as exc:
            status = exc.status if 400 <= exc.status < 500 else 502
            self._reply(status, {"error": exc.code, "detail": exc.detail})
        except ConnectionError as exc:
            self._reply(502, {"error": "upstream_transport", "detail": str(exc)})

    def _reply(self, status: int, body: dict) -> None:
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def register_schedule(client: InfraiClient, public_url: str) -> str:
    result = client.cron_create(
        cron_expr="*/5 * * * *",
        task=f"{public_url.rstrip('/')}/reminders/dispatch",
        idempotency_key="ecommerce-deadline-dispatch-v1",
    )
    return str(result["job_id"])


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    public_url = os.environ["PUBLIC_URL"]
    job_id = register_schedule(InfraiClient(), public_url)
    print(f"scheduled reminder dispatcher: {job_id}")
    ThreadingHTTPServer(("0.0.0.0", port), ReminderHandler).serve_forever()


if __name__ == "__main__":
    main()
