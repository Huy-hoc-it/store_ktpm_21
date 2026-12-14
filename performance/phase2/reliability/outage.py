"""Short functional check before measuring an outage. Run with --jar path/to/app.jar."""
import argparse
import time

from lab import http, lab, wait_for


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def exercise(jar):
    with lab(jar) as (db, port, api, _):
        start = time.monotonic()

        def observe(stage):
            live = http(port, "/api/health")
            product = http(port, "/api/products/1")
            print(f"{time.monotonic()-start:.3f}s {stage} live={live[0]} GET={product[0]}", flush=True)
            check(live[0] == 200 and live[1]["status"] == "UP", "Liveness changed")
            return product

        before = observe("up")
        check(before[0] == 200 and before[1]["sku"] == "KB-001", "Missing test SKU")
        try:
            db.stop()
            check(not db.up(), "MySQL is still responding")
            check(observe("down")[0] >= 500, "Unexpected response during outage")
        finally:
            if db.process.poll() is not None:
                db.start()
            wait_for(db.up, db.process)
            print(f"{time.monotonic()-start:.3f}s SELECT 1 succeeded", flush=True)
        wait_for(lambda: observe("recovery")[:2] == before[:2], api, 25)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", required=True)
    exercise(parser.parse_args().jar)
