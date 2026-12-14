"""X-01 smoke test on a single disposable MySQL. No external URL or user data."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
from threading import Barrier, Event
from time import monotonic_ns

from lab import application, mysql, request, sql

CUSTOMERS, STOCK, READERS = 200, 50, 8


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def check_history(base, token, owner, product):
    status, page = request(base, "/api/orders/me?page=0&size=100", token)
    check(status == 200, f"history HTTP {status}")
    orders = page["items"]
    check(page["totalElements"] == len(orders) <= 1, "wrong history count")
    if not orders:
        return None
    order = orders[0]
    check(order["userId"] == owner and len(order["items"]) == 1, "wrong owner or missing item")
    item = order["items"][0]
    check((item["productId"], item["productName"], item["quantity"], item["unitPrice"],
           item["lineTotal"], order["totalAmount"]) == (product, "Shared item", 1, 25, 25, 25), "wrong line")
    return order["id"]


def register(base, index):
    payload = {"email": f"buyer{index}@example.test", "fullName": f"Buyer {index}",
               "password": "Demo@9" + secrets.token_hex(12)}
    code, account = request(base, "/api/auth/register", body=payload, method="POST")
    check(code == 201, f"registration HTTP {code}")
    token = account["accessToken"]
    status, profile = request(base, "/api/users/me", token)
    check(status == 200, "profile")
    return profile["id"], token


def race(base, admin):
    code, data = request(base, "/api/products", admin, {"sku": "X-01", "name": "Shared item",
                         "price": 25, "stockQuantity": STOCK}, "POST")
    check(code == 201, "product")
    product = data["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        accounts = dict(pool.map(lambda i: register(base, i), range(CUSTOMERS)))
    check(len(accounts) == CUSTOMERS, "missing customers")
    payload = {"recipientName": "Fixture", "recipientPhone": "0900000000", "shippingAddress": "Test address",
               "items": [{"productId": product, "quantity": 1}]}
    start = Barrier(CUSTOMERS + READERS, timeout=30)
    done = Event()

    def buy(owner):
        start.wait()
        begin = monotonic_ns()
        code, body = request(base, "/api/orders", accounts[owner], payload, "POST")
        end = monotonic_ns()
        if code == 201:
            check(body["userId"] == owner, "wrong POST owner")
            return code, body["id"], begin, end
        errors = {409: "BUSINESS_CONFLICT", 429: "ORDER_RATE_EXCEEDED", 503: "ORDER_CAPACITY_EXCEEDED"}
        check(code in errors and body.get("code") == errors[code], f"unexpected POST {code}")
        return code, body["code"], begin, end

    def observe(owners):
        start.wait()
        seen = []
        while not done.is_set():
            for owner in owners:
                if done.is_set():
                    break
                begin = monotonic_ns()
                order = check_history(base, accounts[owner], owner, product)
                seen.append((owner, order, begin, monotonic_ns()))
        return seen

    with ThreadPoolExecutor(max_workers=CUSTOMERS + READERS) as pool:
        readers = [pool.submit(observe, list(accounts)[i::READERS]) for i in range(READERS)]
        try:
            results = dict(zip(accounts, pool.map(buy, accounts)))
        finally:
            done.set()
        reads = [row for reader in readers for row in reader.result()]
    overlaps = sum(any(begin < submitted_end and submitted < end
                       for _, _, submitted, submitted_end in results.values()) for _, _, begin, end in reads)
    check(overlaps > 0, "no history read during a POST")
    expected = {owner: val for owner, (status, val, _, _) in results.items() if status == 201}
    check(0 < len(expected) <= STOCK, "invalid success count")
    for owner, order, begin, _ in reads:
        if order is not None or begin > results[owner][3]:
            check(order == expected.get(owner), "unexpected concurrent ID")

    def final(owner):
        actual = check_history(base, accounts[owner], owner, product)
        check(actual == expected.get(owner), "final history differs from POST")

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(final, accounts))
    outcomes = Counter(str(code) if code == 201 else f"{code} {value}" for code, value, _, _ in results.values())
    return product, expected, dict(sorted(outcomes.items())), overlaps


def reconcile(container, product, expected):
    # Every order in this fresh schema must have exactly one matching line and sale.
    rows = sql(container, """SELECT o.user_id,o.id,COUNT(i.id),COUNT(m.id),
        SUM(i.quantity),SUM(i.unit_price*i.quantity),SUM(m.quantity_change)
        FROM orders o LEFT JOIN order_items i ON i.order_id=o.id AND i.product_id={0}
        LEFT JOIN inventory_movements m ON m.order_id=o.id AND m.product_id={0} AND m.movement_type='SALE'
        GROUP BY o.user_id,o.id""".format(product))
    actual = {}
    for record in rows.splitlines():
        owner, oid, lines, sales, units, amount, movement = record.split()
        check((lines, sales, units, float(amount), movement) == ("1", "1", "1", 25, "-1"), "sale mismatch")
        check(int(owner) not in actual, "duplicate order")
        actual[int(owner)] = int(oid)
    check(actual == expected, "database differs from HTTP")
    stock, lines, sales, invalid = map(int, sql(container, f"""SELECT
        (SELECT stock_quantity FROM products WHERE id={product}),
        (SELECT COUNT(*) FROM order_items),
        (SELECT COUNT(*) FROM inventory_movements WHERE movement_type='SALE'),
        (SELECT COUNT(*) FROM inventory_movements WHERE product_id={product}
         AND (stock_after<>stock_before+quantity_change OR stock_after<0))""").split())
    check(stock == STOCK - len(actual) and lines == sales == len(actual) and invalid == 0, "inventory mismatch")
    return {"initial": STOCK, "remaining": stock, "orders": len(actual), "lines": lines, "sales": sales}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limits", action="store_true", help="Enable B3 throttle and bulkhead on integrated builds")
    args = parser.parse_args()
    os.environ.update(ORDER_THROTTLE_ENABLED=str(args.limits).lower(),
                      ORDER_BULKHEAD_ENABLED=str(args.limits).lower(), ORDER_RATE_PER_SECOND="50",
                      ORDER_BURST="10", ORDER_WRITE_SLOTS="6")
    with mysql() as (container, address, password), application(args.jar, address, password) as (base, tokens):
        product, expected, outcomes, during = race(base, tokens["admin"])
        counts = reconcile(container, product, expected)
        if args.limits:
            check(any(k.startswith(("429 ", "503 ")) for k in outcomes), "limits not exercised")
        else:
            check(len(expected) == STOCK and outcomes.get("409 BUSINESS_CONFLICT") == CUSTOMERS - STOCK,
                  "unlimited case must sell exactly 50")
        result = dict(scenario="X-01", environment="local", limits=args.limits, customers=CUSTOMERS,
                      posts=outcomes, reads_during=during, reads_after=CUSTOMERS, **counts)
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2)
            file.write("\n")
        print("PASS", result)


if __name__ == "__main__":
    main()
