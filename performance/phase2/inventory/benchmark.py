"""Run the same workload against one checked-out and running application version."""

import argparse
import csv
import json
import math
import os
import platform
import subprocess
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from statistics import median
from time import perf_counter, sleep, time

import requests

from audit import audit_run, state
from support import Store, concurrently, history_reads, inventory_path, order_body, read_delta, seed_history, sql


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
    return sorted(samples)[math.ceil(len(samples) * percentile) - 1] if samples else None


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


def measure_request(store, token, product, operation, request_id, delta, timeout=6):
    if operation == "purchase":
        route = "/api/orders"
        path = route
        body = order_body((product, delta), recipient=request_id)
    else:
        route = "/api/admin/products/{productId}/inventory/adjustments"
        path = inventory_path(product) + "/adjustments"
        body = {"quantityChange": delta, "note": request_id}
    sample = dict(request_id=request_id, operation=operation, route=route, status=None, error_code=None,
                  entity_id=None, delta=delta, reference_code=None, total=None, bytes=0)
    sample["t_start_ms"] = time() * 1000
    start = perf_counter()
    try:
        response = store.session.request("POST", store.base_url + path, json=body, timeout=timeout,
                                         headers={"Authorization": f"Bearer {token}"})
        sample.update(status=response.status_code, bytes=len(response.content),
                      outcome="success" if response.status_code == 201 else "http_error")
        try:
            result = response.json(parse_float=Decimal)
        except ValueError:
            result = {}
        if not isinstance(result, dict):
            result = {}
        if response.status_code == 201:
            sample.update(entity_id=result.get("id"), reference_code=result.get("referenceCode"))
            if result.get("totalAmount") is not None:
                sample["total"] = str(result["totalAmount"])
        else:
            sample["error_code"] = result.get("code")
    except requests.ConnectTimeout:
        sample["outcome"] = "connect_timeout"
    except requests.Timeout:
        sample["outcome"] = "read_timeout"
    except requests.RequestException:
        sample["outcome"] = "transport_error"
    sample["duration_ms"] = (perf_counter() - start) * 1000
    return sample


def summarize_samples(samples, success_status=201):
    times = [row["duration_ms"] for row in samples]
    success = [row["duration_ms"] for row in samples
               if row["status"] == success_status and row["outcome"] == "success"]
    summary = {"samples": len(times), "successes": len(success),
               "outcomes": dict(Counter(str(row["status"]) if row["status"] else row["outcome"] for row in samples))}
    for p in (50, 95, 99):
        summary[f"p{p}_ms"] = quantile(times, p / 100)
        summary[f"p{p}_success_ms"] = quantile(success, p / 100)
    return summary


def history_summary(samples, size, repeat):
    for operation in dict.fromkeys(row["operation"] for row in samples):
        group = [row for row in samples if row["operation"] == operation]
        yield {"scenario": "history", "operation": operation, "history_size": size, "repeat": repeat,
               **summarize_samples(group, 200)}


def reconcile(product, initial, samples):
    # Give work with an unknown HTTP outcome time to finish before checking the database.
    if any(sample["status"] is None or sample["status"] >= 500 for sample in samples):
        sleep(30)
    return audit_run(product, initial, samples)


def page_statements():
    rows = sql(
        "SELECT DIGEST_TEXT,COUNT_STAR,SUM_ROWS_SENT,SUM_ROWS_EXAMINED,SUM_TIMER_WAIT "
        "FROM performance_schema.events_statements_summary_by_digest WHERE SCHEMA_NAME=DATABASE() "
        "AND (DIGEST_TEXT=%s OR DIGEST_TEXT LIKE %s)",
        ("SELECT COUNT ( * ) FROM `inventory_movements` WHERE `product_id` = ?",
         "SELECT `id` , `product_id` , `order_id`% FROM `inventory_movements` WHERE%"
         "ORDER BY `created_at` , `id` LIMIT ? OFFSET ?"),
        monitor=True,
    )
    return {
        "count" if row["DIGEST_TEXT"].startswith("SELECT COUNT") else "page":
        tuple(int(row[key]) for key in ("COUNT_STAR", "SUM_ROWS_SENT", "SUM_ROWS_EXAMINED", "SUM_TIMER_WAIT"))
        for row in rows
    }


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
    before_epoch_ms = time() * 1000
    rss_before = rss_kib(args)
    before = history_reads()
    tx_before = transaction_totals()
    start = perf_counter()
    samples = [
        measure_request(store, admin, product, "adjustment", f"b4-{product}-{index}",
                        1 if index % 2 == 0 else -1, args.timeout)
        for index in range(args.requests)
    ]
    elapsed = perf_counter() - start
    for index, sample in enumerate(samples):
        raw.writerow({"scenario": "adjustments", "history_size": size, "repeat": repeat, "sequence": index, **sample})
    tx_after = transaction_totals()
    reads = read_delta(before, history_reads())
    after_epoch_ms = time() * 1000
    rss_after = rss_kib(args)
    rows_sent = sum(stats[1] for stats in reads.values())
    observed = summarize_samples(samples)
    audit = reconcile(product, initial, samples)
    expected = args.requests
    if args.version == "A":
        expected = sum(size + index + 1 for index in range(args.requests))
    counters_valid = sum(stats[0] for stats in reads.values()) == args.requests and rows_sent == expected
    valid_for_comparison = observed["successes"] == args.requests and counters_valid and audit["audit_valid"]
    tx_count = tx_after[0] - tx_before[0]
    tx_total_ms = (tx_after[1] - tx_before[1]) / 1e9
    summary = {
        "history_size": size, "repeat": repeat, **observed,
        "mysql_rows_sent": rows_sent, "mysql_rows_examined": sum(stats[2] for stats in reads.values()),
        "mysql_transactions": tx_count, "mysql_transaction_total_ms": tx_total_ms if tx_count else None,
        "mysql_transaction_mean_ms": tx_total_ms / tx_count if tx_count else None,
        "rss_before_kib": rss_before, "rss_after_kib": rss_after,
        "rss_before_epoch_ms": before_epoch_ms, "rss_after_epoch_ms": after_epoch_ms,
        "elapsed_seconds": elapsed, "valid_for_comparison": valid_for_comparison,
        "committed_per_second": audit["committed_adjustments"] / elapsed if valid_for_comparison else None,
        **audit,
    }
    reference = next((sample["reference_code"] for sample in reversed(samples) if sample["reference_code"]), None)
    print(f"History {size}, run {repeat}: {observed['outcomes']}, audit_valid={audit['audit_valid']}", flush=True)
    return summary, product, reference


def history_get(store, admin, product, operation, page, timeout, samples):
    suffix = "" if page is None else f"/page?page={page}&size=100"
    path = inventory_path(product) + suffix
    row = dict(request_id=f"history-{product}-{operation}-{page}", t_start_ms=time()*1000,
               operation=operation, route="/api/admin/products/{productId}/inventory" + ("/page" if suffix else ""),
               page=page, timeout_seconds=timeout, status=None, error_code=None, bytes=0, outcome="transport_error")
    start = perf_counter()
    try:
        response = store.session.get(store.base_url + path, headers={"Authorization": f"Bearer {admin}"},
                                     timeout=timeout)
        row.update(status=response.status_code, bytes=len(response.content), outcome="http_error")
        if response.status_code != 200:
            try:
                body = response.json()
                if isinstance(body, dict):
                    row["error_code"] = body.get("code")
            except ValueError:
                pass
            raise requests.HTTPError(f"History HTTP {response.status_code}", response=response)
        row["outcome"] = "invalid_json"
        data = response.json()
        row["outcome"] = "success"
    except requests.ConnectTimeout:
        row["outcome"] = "connect_timeout"
        raise
    except requests.Timeout:
        row["outcome"] = "read_timeout"
        raise
    finally:
        row["duration_ms"] = (perf_counter() - start) * 1000
        samples.append(row)
    return data, {"elapsed_ms": row["duration_ms"], "bytes": row["bytes"], "http_calls": 1}


def measure_reads(args, store, admin, product, samples=None):
    total = state(product)["n"]
    if samples is None:
        samples = []

    def read(operation, page=None):
        return history_get(store, admin, product, operation, page, getattr(args, "timeout", 6), samples)

    legacy, measured = read("legacy")
    assert isinstance(legacy, list)
    assert len(legacy) == total
    summary = {"legacy": {**measured, "rows": total}}
    if args.version in ("B4", "C"):
        for name, index in (("first", 0), ("deep", max(0, total // 100 - 1))):
            before = page_statements()
            page, measured = read(name, index)
            statements = read_delta(before, page_statements())
            assert statements.keys() == {"count", "page"} and all(value[0] == 1 for value in statements.values())
            assert page["totalElements"] == total and page["items"] == legacy[index * 100:(index + 1) * 100]
            summary[name] = {**measured, "page": index, "rows": len(page["items"]), "sql": {
                key: {"calls": calls, "rows_sent": sent, "rows_examined": examined, "duration_ms": timer / 1e9}
                for key, (calls, sent, examined, timer) in statements.items()
            }}
        if total <= args.traverse_limit:
            elapsed_ms = 0
            byte_count = 0
            combined = []
            for index in range(math.ceil(total / 100)):
                page, measured = read("traverse", index)
                elapsed_ms += measured["elapsed_ms"]
                combined.extend(page["items"])
                byte_count += measured["bytes"]
            assert combined == legacy
            summary["page_traversal"] = {"elapsed_ms": elapsed_ms,
                                         "bytes": byte_count, "http_calls": math.ceil(total / 100), "rows": total}
    return summary


def measure_contention(args, store, admin, raw, *, repeat):
    customer = store.customer()
    product = store.product(admin)
    seed_history(product, max(args.sizes))
    initial = state(product)
    actions = []
    for worker in range(8):
        def run(client, worker=worker):
            operation, token = ("purchase", customer) if worker % 2 == 0 else ("adjustment", admin)
            return [
                measure_request(client, token, product, operation, f"b4-{product}-{worker}-{index}", 1, args.timeout)
                for index in range(args.concurrent_requests)
            ]
        actions.append(run)

    # Give all clients enough available stock to reach the DB lock scenario.
    assert initial["stock_quantity"] >= 4 * args.concurrent_requests
    locks_before = row_lock_totals()
    start = perf_counter()
    result = concurrently(args.base_url, *actions)
    elapsed = perf_counter() - start
    locks_after = row_lock_totals()
    samples = sorted((sample for group in result for sample in group), key=lambda row: row["t_start_ms"])
    for index, sample in enumerate(samples):
        raw.writerow({"scenario": "contention", "history_size": initial["n"], "repeat": repeat,
                      "sequence": index, **sample})
    purchases = summarize_samples([row for row in samples if row["operation"] == "purchase"])
    adjustments = summarize_samples([row for row in samples if row["operation"] == "adjustment"])
    audit = reconcile(product, initial, samples)
    all_confirmed = all(row["status"] == 201 for row in samples)
    return {
        "repeat": repeat, "buyers": 4, "admins": 4, "purchases": purchases, "adjustments": adjustments,
        "elapsed_seconds": elapsed,
        "committed_per_second": len(samples) / elapsed if audit["audit_valid"] and all_confirmed else None,
        "mysql_row_lock_waits": locks_after["Innodb_row_lock_waits"] - locks_before["Innodb_row_lock_waits"],
        "mysql_row_lock_wait_total_ms": locks_after["Innodb_row_lock_time"] - locks_before["Innodb_row_lock_time"],
        **audit,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("A", "B4", "C"), required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--runner-sha", help="SHA-256 of the packaged runner when used outside Git")
    parser.add_argument("--environment", required=True)
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 50000, 100000])
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--concurrent-requests", type=int, choices=(0, 1, 2), default=2)
    parser.add_argument("--traverse-limit", type=int, default=1200)
    parser.add_argument("--timeout", type=float, default=6)
    parser.add_argument("--repeat-offset", type=int, default=0, help="Number of previous runs of this version")
    parser.add_argument("--pid", type=int)
    parser.add_argument("--container")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(*args.sizes, args.requests, args.repeats, args.timeout) <= 0 or max(args.sizes) > 100000:
        parser.error("use history sizes 1–100000 and positive request, repeat and timeout values")
    if args.repeat_offset < 0:
        parser.error("repeat-offset must be non-negative")
    first_repeat = args.repeat_offset + 1
    args.base_url = os.environ["INVENTORY_BASE_URL"]
    args.output.mkdir(parents=True, exist_ok=False)
    store = Store(args.base_url)
    with store.session, (args.output / "requests.csv").open("w", newline="", encoding="utf-8", buffering=1) as output:
        raw = csv.DictWriter(output, ["scenario", "history_size", "repeat", "sequence", "request_id",
                                      "t_start_ms", "operation", "route", "status", "error_code", "outcome",
                                      "duration_ms", "entity_id", "delta", "reference_code", "total", "bytes",
                                      "page", "timeout_seconds"])
        raw.writeheader()
        admin = store.admin()
        warm = store.product(admin)
        warm_until = perf_counter() + 30
        while perf_counter() < warm_until:
            for delta in (1, -1):
                store.adjust(admin, warm, delta, "Warm-up")
        runner_sha = args.runner_sha or subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parents[3]), "rev-parse", "HEAD"],
            text=True, capture_output=True, check=True,
        ).stdout.strip()
        meta = {"run_id": args.output.name, "environment": args.environment, "platform": platform.platform(),
                "cpu_count": os.cpu_count(), "cpu_model": platform.processor(),
                "python": platform.python_version(), "mysql": sql("SELECT VERSION() AS version")[0]["version"],
                "version": args.version, "sha": args.sha, "runner_sha": runner_sha,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "sizes": args.sizes, "requests": args.requests, "repeats": args.repeats,
                "repeat_offset": args.repeat_offset, "sequential_clients": 1,
                "contention_clients": 8 if args.concurrent_requests else 0,
                "contention_repeat": first_repeat if args.concurrent_requests else None,
                "fixture": "stock 10 with alternating +1/-1 movements", "warmup_seconds": 30,
                "http_timeout_seconds": args.timeout, "base_url": args.base_url,
                "history_timing": "HTTP through JSON decode, traversal sums individual GET timings"}
        (args.output / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        all_runs = []
        read_runs = {}
        read_summaries = []
        for size in args.sizes:
            results = []
            for repeat in range(first_repeat, first_repeat + args.repeats):
                result, product, reference = measure_adjustments(args, store, admin, size, repeat, raw)
                results.append(result)
                output.flush()
                (args.output / "adjustments.json").write_text(json.dumps(all_runs + results, indent=2), encoding="utf-8")
            all_runs.extend(results)
            valid = [run["p95_success_ms"] for run in results if run["valid_for_comparison"]]
            if valid:
                print(f"History {size}: median valid run p95={median(valid):.2f} ms ({len(valid)}/{len(results)} runs)",
                      flush=True)
            reads = []
            try:
                read_runs[str(size)] = measure_reads(args, store, admin, product, reads)
                read_runs[str(size)]["valid"] = True
            except (requests.RequestException, AssertionError, KeyError, ValueError, TypeError) as exc:
                read_runs[str(size)] = {"valid": False, "error": type(exc).__name__}
            finally:
                for index, sample in enumerate(reads):
                    raw.writerow(dict(scenario="history", history_size=size, repeat=repeat, sequence=index, **sample))
                read_summaries.extend(history_summary(reads, size, repeat))
        (args.output / "history_reads.json").write_text(json.dumps(read_runs, indent=2), encoding="utf-8")
        (args.output / "explain.json").write_text(json.dumps(plans(product, reference), indent=2), encoding="utf-8")
        if args.concurrent_requests:
            contention = measure_contention(args, store, admin, raw, repeat=first_repeat)
            (args.output / "contention.json").write_text(json.dumps(contention, indent=2), encoding="utf-8")
        with (args.output / "summary.csv").open("w", newline="", encoding="utf-8") as stream:
            fields = ["scenario", "operation", "history_size", "repeat", "samples", "successes", "p50_ms", "p95_ms", "p99_ms",
                      "p50_success_ms", "p95_success_ms", "p99_success_ms", "elapsed_seconds",
                      "committed_per_second", "mysql_rows_sent", "valid_for_comparison"]
            writer = csv.DictWriter(stream, fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(dict(run, scenario="adjustments", operation="adjustment") for run in all_runs)
            writer.writerows(dict(row, valid_for_comparison=read_runs[str(row["history_size"])]["valid"])
                             for row in read_summaries)
        (args.output / "audit.json").write_text(json.dumps([
            {key: run[key] for key in ("history_size", "repeat", "audit_valid", "errors", "initial", "final",
                                       "committed_adjustments", "committed_sales", "reconciled")}
            for run in all_runs
        ], indent=2), encoding="utf-8")
        with (args.output / "samples.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["history_size", "repeat", "point", "t_epoch_ms", "rss_kib"])
            for run in all_runs:
                for point in ("before", "after"):
                    writer.writerow([run["history_size"], run["repeat"], point, run[f"rss_{point}_epoch_ms"],
                                     run[f"rss_{point}_kib"]])


if __name__ == "__main__":
    main()
