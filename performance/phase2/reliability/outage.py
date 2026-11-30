"""Short functional check before measuring an outage. Run with --jar path/to/app.jar."""
import argparse
import time

from lab import http, lab, wait_for
from audit import purchase


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def exercise(jar, ready=False, circuit=False):
    with lab(jar) as (db, port, api, _):
        start = time.monotonic()

        def observe(stage):
            live = http(port, "/api/health")
            if ready:
                probe_start = time.monotonic()
                probe = http(port, "/api/health/ready")
                duration = time.monotonic() - probe_start
                print(f"ready={probe[0]} in {duration:.3f}s", flush=True)
                # Hikari may still be reconnecting after the separate MySQL probe succeeds.
                if stage == "recovery" and probe[:2] == (503, {"status": "DOWN"}) and duration < 2:
                    return probe
                expected = (503, {"status": "DOWN"}) if stage == "down" else (200, {"status": "UP"})
                check(probe[:2] == expected and duration < 2, "Incorrect or slow readiness")
            product = http(port, "/api/products/1")
            print(f"{time.monotonic()-start:.3f}s {stage} live={live[0]} GET={product[0]}", flush=True)
            check(live[0] == 200 and live[1]["status"] == "UP", "Liveness changed")
            return product

        before = observe("up")
        check(before[0] == 200 and before[1]["sku"] == "KB-001", "Missing test SKU")
        try:
            db.stop()
            check(not db.up(), "MySQL is still responding")
            failed = observe("down")
            check(failed[0] >= 500, "Unexpected response during outage")
            if circuit:
                check(failed[0] == 503 and failed[1]["code"] == "CATALOG_UNAVAILABLE"
                      and int(failed[2]) > 0, "Expected a classified database failure")
                for _ in range(12):
                    status, body, retry, _ = http(port, "/api/products/1")
                    check(status == 503 and int(retry) > 0, "Missing Retry-After")
                    check(set(body) == {"timestamp", "status", "code", "message", "path", "fields"}
                          and body["fields"] is None and "jdbc" not in str(body).lower(), "Unsafe ApiError")
                    if body["code"] == "CATALOG_CIRCUIT_OPEN":
                        print("Circuit open", flush=True)
                        break
                    check(body["code"] == "CATALOG_UNAVAILABLE", "Wrong failure code")
                else:
                    raise AssertionError("Circuit did not open")
                check(http(port, "/api/health/ready")[:2] == (503, {"status": "DOWN"}), "Wrong DB state")
        finally:
            if db.process.poll() is not None:
                db.start()
            wait_for(db.up, db.process)
            print(f"{time.monotonic()-start:.3f}s SELECT 1 succeeded", flush=True)
        wait_for(lambda: observe("recovery")[:2] == before[:2], api, 25)
        for _ in range(3):
            check(http(port, "/api/products/1")[:2] == before[:2], "Unstable catalog")
        audit = purchase(db, port)
        print(audit, flush=True)
        check(audit["audit_valid"], "Recovery order audit failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", required=True)
    parser.add_argument("--ready", action="store_true")
    parser.add_argument("--circuit", action="store_true")
    args = parser.parse_args()
    exercise(args.jar, args.ready or args.circuit, args.circuit)
