"""Run the same workload against one checked-out and running application version."""

import argparse
import csv
import json
import math
import os
import platform
import subprocess
from pathlib import Path
from statistics import median
from time import perf_counter, time

from support import Store, history_reads, inventory_path, read_delta, seed_history, sql
from test_inventory import concurrently, order_body


def transaction_totals():
    # The MySQL application account is idle except for HTTP during each measured interval.
    row, = sql(
        "SELECT COALESCE(SUM(COUNT_STAR),0) AS n, COALESCE(SUM(SUM_TIMER_WAIT),0) AS ps "
        "FROM performance_schema.events_transactions_summary_by_account_by_event_name WHERE USER=%s",
        (os.environ.get("INVENTORY_MYSQL_APP_USER", os.environ["INVENTORY_DB_USER"]),), monitor=True,
    )
    return int(row["n"]), int(row["ps"])


def row_lock_totals():
    return {
        row["Variable_name"]: int(row["Value"])
        for row in sql("SHOW GLOBAL STATUS WHERE Variable_name IN "
                       "('Innodb_row_lock_time', 'Innodb_row_lock_waits')", monitor=True)
    }


def quantile(samples, percentile):
    return sorted(samples)[math.ceil(len(samples) * percentile) - 1]


def rss_kib(args):
    if args.container:
        result = subprocess.run(["docker", "exec", args.container, "cat", "/proc/1/status"],
                                capture_output=True, text=True, check=True)
        status = result.stdout
    elif args.pid:
        status = Path(f"/proc/{args.pid}/status").read_text()
    else:
        return None
    return int(next(line.split()[1] for line in status.splitlines() if line.startswith("VmRSS:")))


def state(product):
    result, = sql(
        "SELECT p.stock_quantity,COUNT(m.id) AS n,MAX(m.id) AS last_id "
        "FROM products p LEFT JOIN inventory_movements m ON p.id=m.product_id "
        "WHERE p.id=%s GROUP BY p.id,p.stock_quantity", (product,),
    )
    return result


def audit(product, initial, adjustments, sales=0):
    current = state(product)
    changes = sql(
        "SELECT movement_type,quantity_change,stock_before,stock_after,order_id "
        "FROM inventory_movements WHERE product_id=%s AND id>%s ORDER BY id",
        (product, initial["last_id"]),
    )
    assert current["n"] == initial["n"] + adjustments + sales, current
    assert sum(row["movement_type"] == "SALE" for row in changes) == sales, changes
    balance = initial["stock_quantity"]
    for row in changes:
        assert balance == row["stock_before"], row
        balance += row["quantity_change"]
        assert balance == row["stock_after"], row
    assert balance == current["stock_quantity"], current
    orders, = sql("SELECT COUNT(DISTINCT order_id) AS n FROM order_items WHERE product_id=%s", (product,))
    assert orders["n"] == sales
    return current


def plans(product, reference):
    return {
        name: json.loads(sql("EXPLAIN FORMAT=JSON " + query, parameters)[0]["EXPLAIN"])
        for name, query, parameters in (
            ("history", "SELECT * FROM inventory_movements WHERE product_id=%s ORDER BY created_at,id", (product,)),
            ("reference", "SELECT * FROM inventory_movements WHERE reference_code=%s AND product_id=%s",
             (reference, product)),
        )
    }


def measure_adjustments(args, store, admin, size, repeat, raw):
    product = store.product(admin)
    seed_history(product, size)
    initial = state(product)
    rss_before = rss_kib(args)
    before = history_reads()
    tx_before = transaction_totals()
    latency = []
    reference = None
    start = perf_counter()
    for index in range(args.requests):
        change = 1 if index % 2 == 0 else -1
        request_start = perf_counter()
        result = store.adjust(admin, product, change, "Benchmark adjustment")
        latency.append((perf_counter() - request_start) * 1000)
        reference = result["referenceCode"]
        raw.writerow([size, repeat, index, 201, f"{latency[-1]:.6f}"])
    elapsed = perf_counter() - start
    tx_after = transaction_totals()
    reads = read_delta(before, history_reads())
    assert sum(stats[0] for stats in reads.values()) == args.requests, reads
    rows_sent = sum(stats[1] for stats in reads.values())
    expected = sum(size + index + 1 for index in range(args.requests)) if args.version == "A" else args.requests
    assert rows_sent == expected, (rows_sent, expected)
    tx_count = tx_after[0] - tx_before[0]
    tx_total_ms = (tx_after[1] - tx_before[1]) / 1e9
    summary = {
        "history_size": size, "repeat": repeat, "samples": len(latency),
        "p50_ms": quantile(latency, .50), "p95_ms": quantile(latency, .95), "p99_ms": quantile(latency, .99),
        "mysql_rows_sent": rows_sent, "mysql_rows_examined": sum(stats[2] for stats in reads.values()),
        "mysql_transactions": tx_count, "mysql_transaction_total_ms": tx_total_ms if tx_count else None,
        "mysql_transaction_mean_ms": tx_total_ms / tx_count if tx_count else None,
        "rss_before_kib": rss_before, "rss_after_kib": rss_kib(args),
        "committed_per_second": args.requests / elapsed, "initial": initial,
        "final": audit(product, initial, args.requests), "audit_valid": True,
    }
    print(json.dumps(summary), flush=True)
    return summary, product, reference


def measure_reads(args, store, admin, product):
    path = inventory_path(product)
    total = state(product)["n"]

    def read(suffix):
        start = perf_counter()
        response = store.session.get(store.base_url + path + suffix,
                                     headers={"Authorization": f"Bearer {admin}"}, timeout=45)
        duration_ms = (perf_counter() - start) * 1000
        response.raise_for_status()
        return response.json(), {"elapsed_ms": duration_ms, "bytes": len(response.content), "http_calls": 1}

    legacy, measured = read("")
    assert len(legacy) == total
    summary = {"legacy": {**measured, "rows": total}}
    if args.version == "B4":
        for name, index in (("first", 0), ("deep", max(0, total // 100 - 1))):
            page, measured = read(f"/page?page={index}&size=100")
            assert page["totalElements"] == total and page["items"] == legacy[index * 100:(index + 1) * 100]
            summary[name] = {**measured, "rows": len(page["items"])}
        if total <= args.traverse_limit:
            start = perf_counter()
            byte_count = 0
            combined = []
            for index in range(math.ceil(total / 100)):
                page, measured = read(f"/page?page={index}&size=100")
                combined.extend(page["items"])
                byte_count += measured["bytes"]
            assert combined == legacy
            summary["page_traversal"] = {"elapsed_ms": (perf_counter() - start) * 1000,
                                         "bytes": byte_count, "http_calls": math.ceil(total / 100), "rows": total}
    return summary


def measure_contention(args, store, admin):
    customer = store.customer()
    product = store.product(admin)
    seed_history(product, max(args.sizes))
    initial = state(product)
    actions = []
    for worker in range(8):
        def run(client, is_buyer=worker % 2 == 0):
            timings = []
            for _ in range(args.concurrent_requests):
                start = perf_counter()
                if is_buyer:
                    client.call("POST", "/api/orders", 201, customer, order_body((product, 1)))
                else:
                    client.adjust(admin, product, 1, "Concurrent restock")
                timings.append((perf_counter() - start) * 1000)
            return is_buyer, timings
        actions.append(run)

    # Give all clients enough available stock to reach the DB lock scenario.
    assert initial["stock_quantity"] >= 4 * args.concurrent_requests
    locks_before = row_lock_totals()
    start = perf_counter()
    result = concurrently(args.base_url, *actions)
    elapsed = perf_counter() - start
    locks_after = row_lock_totals()
    purchases = [ms for buyer, timings in result if buyer for ms in timings]
    adjustments = [ms for buyer, timings in result if not buyer for ms in timings]
    return {
        "buyers": 4, "admins": 4, "sales": len(purchases), "adjustments": len(adjustments),
        "purchase_p95_ms": quantile(purchases, .95), "adjustment_p95_ms": quantile(adjustments, .95),
        "committed_per_second": (len(purchases) + len(adjustments)) / elapsed,
        "mysql_row_lock_waits": locks_after["Innodb_row_lock_waits"] - locks_before["Innodb_row_lock_waits"],
        "mysql_row_lock_wait_total_ms": locks_after["Innodb_row_lock_time"] - locks_before["Innodb_row_lock_time"],
        "final": audit(product, initial, len(adjustments), len(purchases)), "audit_valid": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("A", "B4"), required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 50000, 100000])
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--concurrent-requests", type=int, choices=(0, 1, 2), default=2)
    parser.add_argument("--traverse-limit", type=int, default=1200)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--container")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.base_url = os.environ["INVENTORY_BASE_URL"]
    if min(*args.sizes, args.requests, args.repeats) < 1:
        parser.error("sizes, requests, and repeats must be positive")
    args.output.mkdir(parents=True, exist_ok=False)
    store = Store(args.base_url)
    with store.session, (args.output / "requests.csv").open("w", newline="", encoding="utf-8") as output:
        raw = csv.writer(output)
        raw.writerow(["history_size", "repeat", "sequence", "status", "elapsed_ms"])
        admin = store.admin()
        warm = store.product(admin)
        warm_until = perf_counter() + 30
        while perf_counter() < warm_until:
            for delta in (1, -1):
                store.adjust(admin, warm, delta, "Warm-up")
        meta = {"environment": args.environment, "platform": platform.platform(), "cpu_count": os.cpu_count(),
                "python": platform.python_version(), "mysql": sql("SELECT VERSION() AS version")[0]["version"],
                "version": args.version, "sha": args.sha, "timestamp_utc_epoch": time(),
                "sizes": args.sizes, "requests": args.requests, "repeats": args.repeats, "http_timeout_seconds": 20}
        (args.output / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        all_runs = []
        read_runs = {}
        for size in args.sizes:
            results = []
            for repeat in range(1, args.repeats + 1):
                result, product, reference = measure_adjustments(args, store, admin, size, repeat, raw)
                results.append(result)
                output.flush()
                (args.output / "adjustments.json").write_text(json.dumps(all_runs + results, indent=2), encoding="utf-8")
            all_runs.extend(results)
            print(f"History {size}: median run p95={median(run['p95_ms'] for run in results):.2f} ms", flush=True)
            read_runs[str(size)] = measure_reads(args, store, admin, product)
        (args.output / "history_reads.json").write_text(json.dumps(read_runs, indent=2), encoding="utf-8")
        (args.output / "explain.json").write_text(json.dumps(plans(product, reference), indent=2), encoding="utf-8")
        if args.concurrent_requests:
            contention = measure_contention(args, store, admin)
            (args.output / "contention.json").write_text(json.dumps(contention, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
