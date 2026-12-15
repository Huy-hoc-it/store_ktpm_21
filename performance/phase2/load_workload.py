"""Generate order traffic and independently scheduled catalogue probes."""

import http.client
import json
import socket
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor


ORDER_PATH = "/api/orders"
PRODUCT_ROUTE = "/api/products/{id}"


def request(base, path, timeout, token=None, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, data, headers), timeout=timeout) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        with error:
            status, raw = error.code, error.read()
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeError):
        result = {}
    return status, result if isinstance(result, dict) else {}, len(raw)


def observe(base, path, route, timeout, origin, kind, token=None, payload=None, expected_product=None):
    started = time.monotonic()
    status, code, order_id, size = "", "", "", 0
    try:
        status, body, size = request(base, path, timeout, token, payload)
        code = body.get("code", "")
        if status == 201 and route == ORDER_PATH and type(body.get("id")) is int:
            order_id = body["id"]
        if status == 200 and expected_product is not None and body.get("id") != expected_product:
            code = "INVALID_PRODUCT_RESPONSE"
        if status == 201 and route == ORDER_PATH and not order_id:
            code = "INVALID_ORDER_RESPONSE"
    except (OSError, http.client.HTTPException) as error:
        reason = getattr(error, "reason", error)
        code = "TIMEOUT" if isinstance(reason, (TimeoutError, socket.timeout)) else "TRANSPORT_ERROR"
    return dict(t_start_ms=round((started - origin) * 1000, 3),
                duration_ms=round((time.monotonic() - started) * 1000, 3), route=route,
                kind=kind, status=status, error_code=code, order_id=order_id, bytes=size)


def purchase(product):
    return {"recipientName": "Load Test", "recipientPhone": "0900000000",
            "shippingAddress": "Synthetic test address", "items": [{"productId": product, "quantity": 1}]}


def run(base, tokens, products, probe, seconds, timeout, interval, one_per_client=False):
    # Prepare all client threads before releasing the timed workload.
    origin = 0.0

    def mark_start():
        nonlocal origin
        origin = time.monotonic()

    start = threading.Barrier(len(tokens) + 1, action=mark_start, timeout=60)
    writes_done = threading.Event()

    def writer(index, token):
        start.wait()
        samples = []
        while True:
            product = products[(index + len(samples)) % len(products)]
            samples.append(observe(base, ORDER_PATH, ORDER_PATH, timeout, origin, "write", token, purchase(product)))
            if one_per_client or time.monotonic() >= origin + seconds:
                return samples

    def prober():
        start.wait()
        samples, missed, consecutive = [], 0, 0
        next_probe = origin
        recovered_at = None
        while consecutive < 3:
            time.sleep(max(0, next_probe - time.monotonic()))
            delayed = int(max(0, time.monotonic() - next_probe) // interval)
            missed += delayed
            next_probe += (delayed + 1) * interval
            recovering = writes_done.is_set()
            sample = observe(base, f"/api/products/{probe}", PRODUCT_ROUTE, timeout, origin,
                             "recovery" if recovering else "probe", expected_product=probe)
            samples.append(sample)
            if recovering:
                consecutive = consecutive + 1 if sample["status"] == 200 and not sample["error_code"] else 0
                if consecutive == 3:
                    recovered_at = (sample["t_start_ms"] + sample["duration_ms"]) / 1000
                if time.monotonic() >= ended_at + max(5, timeout * 3 + 3 * interval):
                    break
        return samples, missed, None if recovered_at is None else round(recovered_at - (ended_at - origin), 3)

    with ThreadPoolExecutor(max_workers=len(tokens) + 1) as pool:
        probes = pool.submit(prober)
        futures = [pool.submit(writer, index, token) for index, token in enumerate(tokens)]
        try:
            writes = [sample for future in futures for sample in future.result()]
        finally:
            ended_at = time.monotonic()
            writes_done.set()
        reads, missed, recovery = probes.result()
    duration = max(row["t_start_ms"] + row["duration_ms"] for row in writes) - min(row["t_start_ms"] for row in writes)
    return sorted(writes + reads, key=lambda row: row["t_start_ms"]), duration / 1000, missed, recovery
