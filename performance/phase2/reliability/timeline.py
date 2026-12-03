"""Fixed arrival times; slow JDBC, MySQL control and HTTP calls never block the clock."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
import json
from threading import BoundedSemaphore
import time

import psutil

from lab import http, wait_for

ROUTES = {"catalog": "/api/products/1", "live": "/api/health", "ready": "/api/health/ready",
          "db": "SELECT 1"}


def fetch(db, port, kind, expected):
    if kind == "db":
        return ("UP" if db.up() else "DOWN"), "", "", 0
    try:
        status, body, retry, size = http(port, ROUTES[kind])
        if status == 200:
            valid = body == expected if kind == "catalog" else body.get("status") == "UP"
            return ("ok" if valid else "invalid"), status, "", size
        if kind == "ready":
            return ("down" if (status, body) == (503, {"status": "DOWN"}) else "invalid"), status, "", size
        code = body.get("code", "")
        if status == 503 and not (retry and retry.isdecimal() and int(retry) > 0):
            return "invalid", status, code, size
        return code or f"http_{status}", status, code, size
    except TimeoutError:
        return "timeout", "", "", 0
    except (HTTPException, OSError, json.JSONDecodeError):
        return "transport", "", "", 0


def measure(db, port, api, variant, expected, timing):
    stop, restart, seconds = timing
    slots = {k: BoundedSemaphore(32 if k == "catalog" else 1) for k in ROUTES}
    skipped, rows, times, resources = Counter(), [], {}, []
    process = psutil.Process(api.pid)
    process.cpu_percent()
    start = time.monotonic()
    epoch = time.time()

    def ms():
        return round((time.monotonic() - start) * 1000, 3)

    def request(kind, tick):
        try:
            begin = ms()
            outcome, status, code, size = fetch(db, port, kind, expected)
            rows.append(dict(request_id=f"{kind}-{tick}", t_start_ms=begin, duration_ms=round(ms()-begin, 3),
                             scenario="R", route=ROUTES[kind].replace("/1", "/{id}"), kind=kind, status=status,
                             error_code=code, outcome=outcome, order_id="", bytes=size, scheduled_ms=tick*100))
        finally:
            slots[kind].release()

    def control(event, function):
        times[event] = ms()
        function()
        times[event + "_returned"] = ms()

    try:
        with ThreadPoolExecutor(max_workers=36) as pool:
            jobs = []
            for tick in range(seconds * 10):
                time.sleep(max(0, start + tick / 10 - time.monotonic()))
                if tick == stop * 10:
                    jobs.append(pool.submit(control, "stop", db.stop))
                if tick == restart * 10:
                    jobs.append(pool.submit(control, "start", db.start))
                kinds = ["catalog"]
                if tick % 2 == 0:
                    kinds.append("db")
                if tick % 10 == 0:
                    kinds.append("live")
                    if variant != "A":
                        kinds.append("ready")
                    resources.append((ms(), process.cpu_percent(), process.memory_info().rss))
                for kind in kinds:
                    if ms() >= tick * 100 + 100 or not slots[kind].acquire(blocking=False):
                        skipped[kind] += 1
                    else:
                        jobs.append(pool.submit(request, kind, tick))
            time.sleep(max(0, start + seconds - time.monotonic()))
            for job in jobs:
                job.result(timeout=30)
    finally:
        if db.process.poll() is not None:
            db.start()
        wait_for(db.up, db.process)
    return sorted(rows, key=lambda r: r["t_start_ms"]), times, skipped, epoch, resources
