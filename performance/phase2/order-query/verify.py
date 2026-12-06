"""Capture contract responses on A, then compare a second build on the same fixture."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import re
import time

from lab import application, mysql, request, sql

# Bootstrap admin is first on the new schema.
CUSTOMER_IDS = {"alice": 2, "bob": 3}
MINE = "/api/orders/me"
ADMIN = "/api/admin/orders"
FILTER = "?status=PENDING&code=%20ord-q-01%20"


def capture(base, tokens):
    responses = {}
    for actor, path, total in [
        ("alice", MINE, 125),
        ("bob", MINE + "?userId=2", 25),
        ("alice", MINE + "/search" + FILTER, 7),
        ("bob", MINE + "/search" + FILTER, 6),
        ("admin", ADMIN + "?status=SHIPPING", 38),
        ("admin", ADMIN + "/search" + FILTER, 13),
        ("admin", ADMIN + "?page=15&size=10", 150),
        ("alice", MINE + "/search?code=missing", 0),
    ]:
        status, page = request(base, path, tokens[actor])
        if status != 200 or page["totalElements"] != total:
            raise AssertionError(f"{actor} {path}: expected HTTP 200 with {total} orders, got {status}, "
                                 f"total={page.get('totalElements')}")
        if actor != "admin" and any(o["userId"] != CUSTOMER_IDS[actor] for o in page["items"]):
            raise AssertionError(f"{actor} saw someone else's order")
        responses[f"{actor} {path}"] = [status, page]
    return responses


def measure(container, base, token, path):
    # Only this isolated server is instrumented. Count executions, not prepares.
    sql(container, "SET GLOBAL log_output='TABLE'; TRUNCATE mysql.general_log; SET GLOBAL general_log=ON;")
    try:
        status, page = request(base, path, token)
    finally:
        sql(container, "SET GLOBAL general_log=OFF")
    if status != 200:
        raise AssertionError(f"{path}: HTTP {status}")
    log = sql(container, """
        SELECT LOWER(CONVERT(argument USING utf8mb4)) FROM mysql.general_log
        WHERE user_host LIKE 'q_app[%' AND command_type IN ('Query', 'Execute')
    """)
    counts = Counter()
    for line in log.splitlines():
        statement = line.replace(r"\n", " ").strip()
        if statement.startswith(("set ", "commit", "rollback", "start transaction", "select @@session.")):
            counts["control"] += 1
        elif statement.startswith("select") and re.search(r"\b(from|join)\s+(orders|order_items)\b", statement):
            counts["orders"] += 1
        elif statement.startswith("select") and re.search(r"\bfrom\s+users\b", statement):
            counts["users"] += 1
        else:
            counts["other"] += 1
    return page, counts


def verify_sql(container, base, tokens, output, candidate):
    with (output / "sql.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["actor", "page", "size", "returned", "orders", "users", "control", "other", "total"])
        for actor, route in [("alice", MINE), ("admin", ADMIN)]:
            for index, size in [(0, 10), (0, 20), (0, 50), (0, 100), (20, 10)]:
                path = f"{route}?page={index}&size={size}"
                page, counts = measure(container, base, tokens[actor], path)
                returned = len(page["items"])
                writer.writerow([actor, index, size, returned, counts["orders"], counts["users"],
                                 counts["control"], counts["other"], sum(counts.values())])
                if returned != (size if index == 0 else 0) or not counts["orders"]:
                    raise AssertionError(f"Missing items or SQL for {path}")
                if counts["other"]:
                    raise AssertionError(f"Unclassified SQL for {path}: review the counter")
                if candidate and counts["orders"] > (3 if returned else 2):
                    raise AssertionError(f"{path}: {counts['orders']} order SELECTs exceed Q-07")
    print("PASS SQL capture for 10 pages", flush=True)


def verify_snapshot(base, token):
    # Confirm real orders in parallel with a filtered GET that fits on one page.
    path = ADMIN + "?status=PENDING&size=100"

    def pending():
        status, page = request(base, path, token)
        if status != 200 or page["totalElements"] != len(page["items"]):
            raise AssertionError("Q-06: inconsistent count and contents")
        return page["items"]

    initial = pending()
    if len(initial) != 37 or any(o["status"] != "PENDING" for o in initial):
        raise AssertionError("Q-06: unexpected initial orders")

    def confirm():
        for order in initial:
            status, updated = request(base, f"{ADMIN}/{order['id']}/status", token,
                                      {"status": "CONFIRMED"}, method="PATCH")
            if status != 200 or updated["status"] != "CONFIRMED":
                raise AssertionError("Q-06: failed to commit status change")
            time.sleep(0.04)

    observed = set()
    with ThreadPoolExecutor(max_workers=1) as pool:
        writing = pool.submit(confirm)
        while not writing.done():
            orders = pending()
            # Each commit removes exactly the first remaining order, preserving all other data.
            if orders != initial[len(initial) - len(orders):]:
                raise AssertionError("Q-06: unexpected order, line, status or sequence")
            if 0 < len(orders) < len(initial):
                observed.add(len(orders))
            time.sleep(0.01)
        writing.result()
    if not observed or pending():
        raise AssertionError("Q-06: missing intermediate or final snapshot")
    print(f"PASS Q-06 with {len(initial)} commits and {len(observed)} distinct intermediate pages")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path, help="New directory outside version control")
    parser.add_argument("--compare", type=Path, help="Directory captured on A")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with mysql() as (container, address, password), application(args.jar, address, password) as (base, tokens):
        sql(container, Path(__file__).with_name("fixture.sql").read_text(encoding="utf-8"))
        responses = capture(base, tokens)
        (args.output / "responses.json").write_text(json.dumps(responses, indent=2), encoding="utf-8")
        if args.compare:
            expected = json.loads((args.compare / "responses.json").read_text(encoding="utf-8"))
            if responses != expected:
                changed = [key for key in expected.keys() | responses.keys()
                           if expected.get(key) != responses.get(key)]
                raise AssertionError(f"HTTP or JSON mismatch: {changed}")
        print(f"PASS {len(responses)} HTTP snapshots", flush=True)
        verify_sql(container, base, tokens, args.output, candidate=args.compare is not None)
        if args.compare:
            verify_snapshot(base, tokens["admin"])


if __name__ == "__main__":
    main()
