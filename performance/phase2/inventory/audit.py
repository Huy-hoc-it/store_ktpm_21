"""Reconcile recorded HTTP outcomes with the committed state of a synthetic SKU."""

from collections import Counter
from decimal import Decimal

from support import sql


def state(product):
    result, = sql(
        "SELECT p.stock_quantity,COUNT(m.id) AS n,MAX(m.id) AS last_id "
        "FROM products p LEFT JOIN inventory_movements m ON p.id=m.product_id "
        "WHERE p.id=%s GROUP BY p.id,p.stock_quantity", (product,),
    )
    return result


def audit_run(product, initial, samples):
    final = state(product)
    changes = sql(
        "SELECT id,movement_type,quantity_change,stock_before,stock_after,order_id,reference_code,note "
        "FROM inventory_movements WHERE product_id=%s AND id>%s ORDER BY id",
        (product, initial["last_id"]),
    )
    order_markers = tuple(sample["request_id"] for sample in samples if sample["operation"] == "purchase")
    orders = sql(
        "SELECT o.id,o.recipient_name,o.total_amount,i.quantity,i.unit_price,i.product_id "
        "FROM orders o LEFT JOIN order_items i ON i.order_id=o.id "
        "WHERE EXISTS (SELECT 1 FROM order_items sku WHERE sku.order_id=o.id AND sku.product_id=%s)"
        + (" OR o.recipient_name IN %s" if order_markers else ""),
        (product, order_markers) if order_markers else (product,),
    )
    sales = Counter(row["order_id"] for row in changes if row["movement_type"] == "SALE")
    adjustments = [row for row in changes if row["movement_type"] in ("ADJUSTMENT_IN", "ADJUSTMENT_OUT")]
    checks = {"purchase": {}, "adjustment": {}}
    errors = []
    balance = initial["stock_quantity"]
    for row in changes:
        after = balance + row["quantity_change"]
        if (balance, after) != (row["stock_before"], row["stock_after"]) or after < 0:
            errors.append(f"Movement {row['id']} breaks the stock chain")
        balance = after
    if final["stock_quantity"] != balance or final["n"] != initial["n"] + len(changes):
        errors.append("Final stock or movement count does not match the stock chain")
    if sales != Counter(order["id"] for order in orders) or len(changes) != len(adjustments) + sales.total():
        errors.append("Each order must have exactly one SALE and each new movement must be classified")
    sale_by_order = {row["order_id"]: row for row in changes if row["movement_type"] == "SALE"}
    for order in orders:
        sale = sale_by_order.get(order["id"])
        if (sale is None or order["product_id"] != product or sale["quantity_change"] != -order["quantity"]
                or order["total_amount"] != order["quantity"] * order["unit_price"]):
            errors.append(f"Order {order['id']} has the wrong SALE or total")
        checks["purchase"][order["recipient_name"]] = order
    for movement in adjustments:
        checks["adjustment"][movement["note"]] = movement

    if len(checks["purchase"]) != len(orders) or len(checks["adjustment"]) != len(adjustments):
        errors.append("Duplicate request marker in committed data")
    reconciled = []
    for sample in samples:
        request_id = sample["request_id"]
        committed = checks[sample["operation"]].pop(request_id, None)
        confirmed = sample["status"] == 201
        ambiguous = sample["status"] is None or sample["status"] >= 500
        if committed is None:
            if confirmed or ambiguous:
                errors.append(f"{request_id}: commit missing or unknown")
            continue
        reconciled.append({"request_id": request_id, "entity_id": committed["id"]})
        if confirmed and sample["entity_id"] != committed["id"]:
            errors.append(f"{request_id}: wrong entity in HTTP response")
        if not confirmed and not ambiguous:
            errors.append(f"{request_id}: rejected request still committed")
        if sample["operation"] == "purchase":
            if committed["quantity"] != sample["delta"] or (
                confirmed and (sample["total"] is None or Decimal(sample["total"]) != committed["total_amount"])
            ):
                errors.append(f"{request_id}: purchased quantity or HTTP total does not match")
        elif committed["quantity_change"] != sample["delta"] or (
            confirmed and sample["reference_code"] != committed["reference_code"]
        ):
            errors.append(f"{request_id}: adjustment quantity or HTTP reference does not match")

    for untracked in checks.values():
        errors.extend(f"{marker}: unexpected commit" for marker in untracked)
    return {
        "audit_valid": not errors, "errors": errors, "initial": initial, "final": final,
        "committed_sales": len(orders), "committed_adjustments": len(adjustments),
        "reconciled": reconciled,
    }
