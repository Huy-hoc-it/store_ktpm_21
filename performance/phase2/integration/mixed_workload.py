"""Reuse the phase 1 weights. Record no request bodies, headers or customer identifiers."""

import csv
import os
from time import time

from locust import events
from locustfile import StoreCustomer

_stream = open(os.environ["MIX_SAMPLES"], "x", encoding="utf8", newline="", buffering=1)
_rows = csv.writer(_stream)
_rows.writerow(["start_ms", "method", "name", "duration_ms", "status", "failed", "code"])


@events.request.add_listener
def record(request_type, name, response_time, response=None, exception=None, start_time=None, **kwargs):
    status = getattr(response, "status_code", 0) or 0
    code = ""
    if status >= 400:
        try:
            body = response.json()
            if isinstance(body, dict):
                code = body.get("code", "")
        except ValueError:
            pass
    if not status:
        code = type(exception).__name__ if exception else "NO_RESPONSE"
    _rows.writerow(
        [
            round(1000 * (start_time or time()), 3),
            request_type,
            name,
            response_time,
            status,
            int(exception is not None),
            code,
        ]
    )


class IntegratedCustomer(StoreCustomer):
    def on_start(self):
        super().on_start()
        request = self.client.request

        def timed(method, url, **kwargs):
            kwargs.setdefault("timeout", 6)
            return request(method, url, **kwargs)

        self.client.request = timed


# Locust discovers all concrete classes in this module, including imports.
del StoreCustomer
