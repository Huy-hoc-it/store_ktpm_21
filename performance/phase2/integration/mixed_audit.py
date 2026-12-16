"""Reconcile the one-item MIX fixture in a dedicated MySQL schema, after load stops."""

from collections import Counter


def stocks(db, products):
    ids = ",".join(str(int(pid)) for pid in products)
    return dict(db.sql(f"SELECT id, stock_quantity FROM products WHERE id IN ({ids})"))


def snapshot(db, products):
    initial = stocks(db, products)
    if len(initial) != len(products) or set(initial.values()) != {100000}:
        raise ValueError("Missing or unexpected MIX stock")
    order, movement = db.sql(
        "SELECT COALESCE(MAX(id),0), "
        "(SELECT COALESCE(MAX(id),0) FROM inventory_movements) FROM orders"
    )[0]
    return initial, int(order), int(movement)


def audit_mix(db, before, rows):
    initial, last_order, last_movement = before
    # The warm-up and measurement use disjoint products. Exclude opening balances.
    orders = db.sql(f"""
        SELECT o.id, o.total_amount, i.product_id, i.unit_price, i.quantity
        FROM orders o LEFT JOIN order_items i ON i.order_id=o.id
        WHERE o.id > {last_order}
    """)
    movements = db.sql(f"""
        SELECT order_id, product_id, movement_type, stock_before, quantity_change, stock_after
        FROM inventory_movements WHERE id > {last_movement} ORDER BY product_id, id
    """)
    ids = Counter(row[0] for row in orders)
    created = [r for r in rows if r["status"] == "201" and r["name"] == "POST /api/orders"]
    returned = [int(r["order_id"]) for r in created if r["order_id"]]
    bad_orders = [
        oid
        for oid, total, pid, price, qty in orders
        if ids[oid] != 1 or pid not in initial or qty != 1 or price != 1000 or total != price * qty
    ]
    expected = Counter((oid, pid) for oid, _, pid, _, _ in orders)
    actual = Counter()
    remaining = initial.copy()
    bad_chain = []
    for oid, pid, kind, start, delta, end in movements:
        if kind == "SALE":
            actual[oid, pid] += 1
        if (
            kind != "SALE"
            or remaining.get(pid) != start
            or delta != -1
            or start + delta != end
            or end < 0
        ):
            bad_chain.append(pid)
        remaining[pid] = end
    final = stocks(db, initial)
    errors = {
        "invalid_orders": bad_orders,
        "missing_sale": list((expected - actual).elements()),
        "extra_sale": list((actual - expected).elements()),
        "stock_chain_errors": bad_chain,
        "missing_in_db": sorted(set(returned) - ids.keys()),
        "missing_http_201": sorted(ids.keys() - set(returned)),
    }
    return dict(
        audit_valid=bool(rows)
        and len(set(returned)) == len(returned) == len(created)
        and not any(errors.values())
        and remaining == final,
        confirmed=len(created),
        orders=len(ids),
        sales=sum(actual.values()),
        stock_initial=initial,
        stock_final=final,
        **errors,
    )
