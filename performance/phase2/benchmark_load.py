"""Run one B3 load scenario against an isolated MySQL-backed application."""

import argparse
import csv
import json
import math
import os
import platform
import subprocess
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from load_workload import ORDER_PATH, observe, purchase, request, run


CONFIGURATIONS = {"A": (False, False), "L0": (False, False), "T": (True, False),
                  "B": (False, True), "TB": (True, True)}


def mysql(sql):
    args = [os.getenv("MYSQL_CLI", "mysql"), "--no-defaults", "--protocol=TCP", "--batch",
            "--raw", "--skip-column-names", "--host", os.getenv("B3_MYSQL_HOST", "127.0.0.1"),
            "--port", os.getenv("B3_MYSQL_PORT", "3306"), "--user", os.environ["B3_MYSQL_USER"],
            "--database", os.environ["B3_MYSQL_DATABASE"]]
    result = subprocess.run(args, input=sql + ";\n", encoding="utf-8", capture_output=True, timeout=30,
                            env={**os.environ, "MYSQL_PWD": os.environ["B3_MYSQL_PASSWORD"]})
    if result.returncode:
        raise RuntimeError("MySQL query failed. Check connectivity, schema and permissions.")
    return [row.split("\t") for row in result.stdout.splitlines()]


def seed(args, key):
    names = [f"{key}-{index}" for index in range(args.skus + 2)]
    sizes = [args.stock] * args.skus + [10, 10]
    values = ",".join(f"('{sku}','{sku}',100,{stock},'ACTIVE')" for sku, stock in zip(names, sizes))
    mysql("INSERT INTO products(sku,name,price,stock_quantity,status) VALUES " + values)
    rows = mysql(f"SELECT sku,id FROM products WHERE sku LIKE '{key}-%'")
    ids = {sku: int(row_id) for sku, row_id in rows}
    probe, recovery_product = (ids[sku] for sku in names[-2:])
    status, body, _ = request(args.base_url, f"/api/products/{probe}", args.timeout)
    if status != 200 or body.get("sku") != names[-2]:
        raise RuntimeError("API and MySQL do not point to the same test schema")
    tokens = []
    for index in range(args.clients):
        status, body, _ = request(args.base_url, "/api/auth/register", args.timeout, payload={
            "email": f"{key}-{index}@example.test", "fullName": "Load Test", "password": uuid.uuid4().hex})
        if status != 201 or not body.get("accessToken"):
            raise RuntimeError(f"Could not register synthetic client (HTTP {status})")
        tokens.append(body["accessToken"])
    return tokens, [ids[sku] for sku in names[:-2]], probe, recovery_product


def audit(key, products, initial, writes):
    ids = ",".join(str(product) for product in products)
    order_ids = [int(row[0]) for row in mysql(f"""SELECT o.id FROM orders o JOIN users u ON u.id=o.user_id
        WHERE u.email LIKE '{key}-%' ORDER BY o.id""")]
    # Match each committed item to precisely one SALE and verify the captured amount.
    invalid = mysql(f"""SELECT i.order_id FROM order_items i JOIN orders o ON o.id=i.order_id
        LEFT JOIN inventory_movements m ON m.order_id=i.order_id AND m.product_id=i.product_id
        WHERE i.product_id IN ({ids}) GROUP BY i.order_id,i.product_id,o.total_amount,i.unit_price,i.quantity
        HAVING COUNT(m.id) <> 1 OR SUM(m.movement_type = 'SALE') <> 1
          OR SUM(m.quantity_change) <> -i.quantity OR o.total_amount <> i.unit_price*i.quantity""")
    orphan_movements = mysql(f"""SELECT m.id FROM inventory_movements m LEFT JOIN order_items i
        ON i.order_id=m.order_id AND i.product_id=m.product_id
        WHERE m.product_id IN ({ids}) AND i.id IS NULL""")
    stocks = {int(pid): int(stock) for pid, stock in mysql(f"SELECT id,stock_quantity FROM products WHERE id IN ({ids})")}
    movements = mysql(f"""SELECT product_id,stock_before,quantity_change,stock_after FROM inventory_movements
        WHERE product_id IN ({ids}) ORDER BY product_id,id""")
    expected = dict.fromkeys(products, initial)
    bad_chain = []
    for pid, before, delta, after in (map(int, row) for row in movements):
        if expected[pid] != before or before + delta != after or after < 0:
            bad_chain.append(pid)
        expected[pid] = after
    returned = [row["order_id"] for row in writes if row["status"] == 201 and row["order_id"]]
    missing = sorted(set(returned) - set(order_ids))
    unacknowledged = sorted(set(order_ids) - set(returned))
    unknown = sum(not row["status"] or row["error_code"] == "INVALID_ORDER_RESPONSE" for row in writes)
    valid = (not invalid and not orphan_movements and not bad_chain and expected == stocks
             and not missing and len(returned) == len(set(returned)) and len(unacknowledged) <= unknown
             and len(movements) == len(order_ids))
    return {"audit_valid": valid, "orders_committed": len(order_ids), "sales": len(movements),
            "stock_initial_each": initial, "stock_final_by_product": stocks,
            "stock_chain_errors": bad_chain, "order_sale_errors": [int(row[0]) for row in invalid],
            "orphan_movement_ids": [int(row[0]) for row in orphan_movements],
            "http_order_ids_missing_from_mysql": missing, "mysql_order_ids_without_http_201": unacknowledged,
            "unknown_post_outcomes": unknown}


def summarize(rows):
    groups = {}
    for row in rows:
        outcome = row["error_code"] or str(row["status"])
        for name in ("all", outcome):
            groups.setdefault((row["kind"], row["route"], name), []).append(row["duration_ms"])
    for (kind, route, outcome), times in sorted(groups.items()):
        times.sort()
        yield dict(kind=kind, route=route, outcome=outcome, count=len(times),
                   **{f"p{p}_ms": times[math.ceil(p / 100 * len(times)) - 1] for p in (50, 95, 99)})


def save_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def sample_mysql(stop, samples, lock_metrics):
    start = time.monotonic()
    while not stop.is_set():
        timestamp = round((time.monotonic() - start) * 1000, 3)
        active, sleeping = map(int, mysql("""SELECT COALESCE(SUM(COMMAND <> 'Sleep'),0),
            COALESCE(SUM(COMMAND = 'Sleep'),0) FROM information_schema.PROCESSLIST
            WHERE ID <> CONNECTION_ID() AND DB = DATABASE() AND USER = SUBSTRING_INDEX(CURRENT_USER(),'@',1)""")[0])
        waits = ""
        if lock_metrics:
            waits = int(mysql("""SELECT COUNT(*) FROM performance_schema.data_lock_waits w
                JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID
                WHERE l.OBJECT_SCHEMA=DATABASE()""")[0][0])
        samples.append(dict(t_ms_from_sampler_start=timestamp, mysql_active=active,
                            mysql_sleeping=sleeping, mysql_row_lock_waits=waits))
        stop.wait(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18081")
    parser.add_argument("--version", choices=[*CONFIGURATIONS, "C"], required=True)
    parser.add_argument("--mode", choices=["L0", "T", "B", "TB"], help="Effective flags of integrated C")
    parser.add_argument("--app-sha", required=True)
    parser.add_argument("--runner-sha", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--clients", type=int, default=10)
    parser.add_argument("--skus", type=int, choices=[1, 100], default=1)
    parser.add_argument("--stock", type=int, default=1_000_000)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--timeout", type=float, default=6)
    parser.add_argument("--probe-interval", type=float, default=0.2)
    parser.add_argument("--one-per-client", action="store_true")
    parser.add_argument("--pool-size", type=int, default=10)
    parser.add_argument("--slots", type=int, default=6)
    parser.add_argument("--rate", type=float, default=50)
    parser.add_argument("--burst", type=int, default=10)
    parser.add_argument("--sample-mysql", action="store_true")
    parser.add_argument("--sample-row-locks", action="store_true", help="requires access to MySQL performance_schema")
    args = parser.parse_args()
    if args.version == "C" and not args.mode:
        parser.error("C requires --mode L0, T, B or TB")
    if args.version != "C" and args.mode:
        parser.error("--mode is only for C")
    if min(args.clients, args.stock, args.seconds, args.timeout, args.probe_interval) <= 0:
        parser.error("clients, stock and timings must be positive")
    if args.rate <= 0 or not math.isfinite(args.rate) or args.burst <= 0 or not 0 < args.slots < args.pool_size:
        parser.error("rate and burst must be positive, and slots must be smaller than the pool")
    args.out.mkdir(parents=True, exist_ok=False)
    key = "b3-" + uuid.uuid4().hex[:16]
    throttle, bulkhead = CONFIGURATIONS[args.mode or args.version]
    db_version = mysql("SELECT VERSION()")[0][0]
    history = mysql("SELECT version,success FROM flyway_schema_history ORDER BY installed_rank")
    if history != [["1", "1"], ["2", "1"]]:
        raise RuntimeError("Expected successful Flyway V1 and V2 in the test schema")
    tokens, products, probe, recovery_product = seed(args, key)
    started = datetime.now(timezone.utc).isoformat()
    stop = threading.Event()
    samples, sampling_errors = [], []

    def sample():
        try:
            sample_mysql(stop, samples, args.sample_row_locks)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            sampling_errors.append(str(error))

    sampler = threading.Thread(target=sample) if args.sample_mysql or args.sample_row_locks else None
    if sampler:
        sampler.start()
    try:
        rows, duration, missed, recovered = run(args.base_url, tokens, products, probe, args.seconds,
                                               args.timeout, args.probe_interval, args.one_per_client)
    finally:
        stop.set()
        if sampler:
            sampler.join()
    writes = [row for row in rows if row["kind"] == "write"]
    result = audit(key, products, args.stock, writes)
    # A distinct post-load order on its own SKU verifies the write path without retrying any load request.
    if throttle:
        time.sleep(1 / args.rate)
    recovery = observe(args.base_url, ORDER_PATH, ORDER_PATH, args.timeout, time.monotonic(),
                       "recovery_write", tokens[0], purchase(recovery_product))
    get_probes = [row for row in rows if row["kind"] == "probe"]
    get_ok = sum(row["status"] == 200 and not row["error_code"] for row in get_probes)
    write_outcomes = Counter(row["error_code"] or str(row["status"]) for row in writes)
    expected_outcomes = {"201", "BUSINESS_CONFLICT"}
    if throttle:
        expected_outcomes.add("ORDER_RATE_EXCEEDED")
    if bulkhead:
        expected_outcomes.add("ORDER_CAPACITY_EXCEEDED")
    unexpected_outcomes = sorted(write_outcomes.keys() - expected_outcomes)
    if args.one_per_client and not throttle and not bulkhead:
        expected_commits = sum(min(args.stock, sum(index % args.skus == sku for index in range(args.clients)))
                               for sku in range(args.skus))
        if result["orders_committed"] != expected_commits:
            unexpected_outcomes.append("UNEXPECTED_STOCK_RACE_ORDER_COUNT")
    result.update(post_outcomes=write_outcomes, get_probes=len(get_probes), get_valid=get_ok,
                  missed_probe_intervals=missed, get_recovery_seconds=recovered,
                  recovery_post_status=recovery["status"], recovery_post_code=recovery["error_code"],
                  unexpected_post_outcomes=unexpected_outcomes,
                  commit_per_second=(result["orders_committed"] / duration
                                     if result["audit_valid"] and not result["unknown_post_outcomes"] else None))
    for file, content in {"audit": result, "metadata": {
            "run_id": key, "utc_start": started, "platform": platform.platform(), "cpu_count": os.cpu_count(),
            "mysql_version": db_version, "measured_seconds": duration, "throttle": throttle, "bulkhead": bulkhead,
            "sampling_errors": sampling_errors,
            **{k: v for k, v in vars(args).items() if k not in {"out", "base_url"}}}}.items():
        (args.out / f"{file}.json").write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    for index, row in enumerate(rows, 1):
        row.update(request_id=index, scenario="hot" if args.skus == 1 else "distributed")
    save_csv(args.out / "requests.csv", rows)
    save_csv(args.out / "summary.csv", list(summarize(rows)))
    if samples:
        save_csv(args.out / "samples.csv", samples)
    print(json.dumps(result, ensure_ascii=True))
    return 0 if (result["audit_valid"] and not unexpected_outcomes and not sampling_errors
                 and recovered is not None and recovery["status"] == 201) else 1


if __name__ == "__main__":
    raise SystemExit(main())
