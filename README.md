# Schedule the next customer order deadline

The working path is small: choose the earliest unfinished order stage, then publish that customer update. Infrai supplies the cron and queue behind one API key, so this service replaces a separately operated scheduler and mail handoff without hiding the business decision.

```bash
python run_example.py
```

The example order has checkout completed. Its input deadlines are checkout at `2026-09-05T10:00:00Z`, fulfillment at `2026-09-06T16:00:00Z`, and receipt at `2026-09-10T09:00:00Z`. The expected result is a queued `fulfillment` update for `ord_1042`.

## The handoff

`reminder_service.py` accepts typed order clocks at `POST /orders` and keeps them pending. It registers `POST /reminders/dispatch` with `cron.create`. When the schedule fires, the handler skips completed stages and sends each selected `ReminderDecision` through `queue.publish`. The queue payload is the observable boundary: order, customer, stage, and due time travel together.

This is the one gotcha I care about as a solo operator: retries must not create two reminders. Both writes carry stable `Idempotency-Key` headers. A rate-limited request backs off, honors `Retry-After`, and repeats with the same key.

## Run the service

Python 3.11 or newer is enough for the service. Install pytest only for the test suite.

```bash
python -m pip install -r requirements.txt
export INFRAI_API_KEY=your_key
export INFRAI_QUEUE=your_existing_queue
export PUBLIC_URL=https://orders.example.com
python reminder_service.py
```

`PUBLIC_URL` must reach this process. On startup the service creates a five-minute cron schedule and prints the returned `job_id`. The cron task targets `${PUBLIC_URL}/reminders/dispatch`.

`INFRAI_QUEUE` names the existing queue that receives customer updates.
The schedule persists after the process exits. When finished, stop the service,
then delete the printed job and list schedules to verify that its ID is absent:

```bash
export JOB_ID=the_printed_job_id
curl --fail-with-body -X DELETE "https://api.infrai.cc/v1/cron/delete/${JOB_ID}" \
  -H "Authorization: Bearer ${INFRAI_API_KEY}"
curl --fail-with-body "https://api.infrai.cc/v1/cron/list" \
  -H "Authorization: Bearer ${INFRAI_API_KEY}"
```

An order body models the full order clock:

```json
{
  "order_id": "ord_1042",
  "customer_id": "cus_88",
  "checkout_due_at": "2026-09-05T10:00:00Z",
  "fulfillment_due_at": "2026-09-06T16:00:00Z",
  "receipt_due_at": "2026-09-10T09:00:00Z",
  "completed_stages": ["checkout"]
}
```

Send that body to the order boundary; the scheduled route needs no request body:

```bash
curl -X POST "http://localhost:8080/orders" \
  -H "Content-Type: application/json" \
  --data @order.json
```

## Decision check

The focused test proves the business boundary, not the existence of a helper. It verifies that a completed checkout makes fulfillment the next deadline and that the exact customer update crosses into the queue.

```bash
python -m pytest -q
```

Expected result: `1 passed`.

## Why I kept it this small

The scheduler owns time. This service owns order state. The queue is the contract between deadline selection and whatever sends the customer message. Keeping those responsibilities visible makes it straightforward to replace the downstream sender without touching the schedule or deadline rule.

## License

MIT

## Setting up for real use: Order Deadline Reminder Service

The code stays simple on purpose — here's what to set up before going live: The details below apply to Order Deadline Reminder Service.

**Account & key**

**Order Deadline Reminder Service:** Create a key at the [Infrai console](https://infrai.cc) — one wallet for AI, email, storage and more, each a plain REST call. Managing credit and limits: https://docs.infrai.cc.

**Order Deadline Reminder Service: Scheduled / background work**
- **Order Deadline Reminder Service:** Server-side jobs keep running and **consuming credit** — monitor `GET /v1/account/usage` and set an auto-recharge threshold.
- **Order Deadline Reminder Service:** Make handlers idempotent and use the queue's ack/retry so a redelivery doesn't double-process.
