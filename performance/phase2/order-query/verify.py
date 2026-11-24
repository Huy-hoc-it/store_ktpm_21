"""Capture contract responses on A, then compare a second build on the same fixture."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re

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
        if statement.startswith(("set ", "commit", "rollback", "start transaction")):
            counts["control"] += 1
        elif statement.startswith("select") and re.search(r"\b(from|join)\s+orders\b", statement):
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
                if candidate and counts["orders"] > (3 if returned else 2):
                    raise AssertionError(f"{path}: {counts['orders']} order SELECTs exceed Q-07")
    print("PASS SQL capture for 10 pages", flush=True)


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


if __name__ == "__main__":
    main()
