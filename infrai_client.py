"""Small REST client for the two Infrai calls used by this example."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE_URL = "https://api.infrai.cc"


@dataclass(frozen=True)
class InfraiError(Exception):
    code: str
    detail: dict[str, Any]
    status: int

    def __str__(self) -> str:
        return f"{self.code} (HTTP {self.status})"


class InfraiClient:
    def __init__(self, api_key: str | None = None, max_attempts: int = 4) -> None:
        self.api_key = api_key or os.environ["INFRAI_API_KEY"]
        self.max_attempts = max_attempts

    def cron_create(self, *, cron_expr: str, task: str, idempotency_key: str) -> dict[str, Any]:
        """Call infrai.cron.create with the documented request fields."""
        return self._request(
            method="POST",
            path="/v1/cron/create",
            body={"cron_expr": cron_expr, "task": task},
            idempotency_key=idempotency_key,
        )

    def queue_publish(self, *, payload: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        """Publish the customer update handed off by the reminder decision."""
        return self._request(
            method="POST",
            path="/v1/queue/publish",
            body={"queue": os.environ["INFRAI_QUEUE"], "payload": payload},
            idempotency_key=idempotency_key,
        )

    def _request(
        self,
        *,
        method: str,
        path: str,
        body: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        encoded = json.dumps(body).encode("utf-8")
        for attempt in range(self.max_attempts):
            request = Request(
                f"{BASE_URL}{path}",
                data=encoded,
                method=method,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "Idempotency-Key": idempotency_key,
                },
            )
            try:
                with urlopen(request, timeout=30) as response:
                    return self._decode(response.read(), response.status)
            except HTTPError as exc:
                raw = exc.read()
                if exc.code == 429 and attempt + 1 < self.max_attempts:
                    time.sleep(self._retry_delay(exc.headers.get("Retry-After"), attempt))
                    continue
                return self._decode(raw, exc.code)
            except URLError as exc:
                raise ConnectionError("Infrai request could not be completed") from exc
        raise RuntimeError("retry attempts exhausted")

    @staticmethod
    def _decode(raw: bytes, status: int) -> dict[str, Any]:
        envelope = json.loads(raw.decode("utf-8"))
        if not envelope.get("ok"):
            error = envelope.get("error") or {}
            raise InfraiError(str(error.get("code", "REQUEST_REJECTED")), error, status)
        if status >= 500:
            raise ConnectionError(f"Infrai transport response: HTTP {status}")
        data = envelope.get("data")
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _retry_delay(value: str | None, attempt: int) -> float:
        if value:
            try:
                return max(0.0, float(value))
            except ValueError:
                try:
                    return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
                except (TypeError, ValueError, OverflowError):
                    pass
        return float(2**attempt)
