"""One synthetic purchase on a freshly migrated V2 fixture, outside the timed load."""
import secrets

from lab import http


def purchase(db, port):
    status, user, *_ = http(port, "/api/auth/register", {
        "email": "test@example.test", "password": secrets.token_hex(12), "fullName": "Recovery"})
    if status != 201:
        raise AssertionError("Cannot register after recovery")
    status, body, *_ = http(port, "/api/orders", {
        "recipientName": "Lab", "recipientPhone": "0", "shippingAddress": "Test",
        "items": [{"productId": 1, "quantity": 1}]}, user["accessToken"])
    rows = db.sql("""
        SELECT o.id, o.status, o.total_amount, i.quantity, i.unit_price, p.stock_quantity,
               m.movement_type, m.stock_before, m.quantity_change, m.stock_after
        FROM orders o LEFT JOIN order_items i ON i.order_id = o.id
        LEFT JOIN products p ON i.product_id = p.id
        LEFT JOIN inventory_movements m ON m.order_id = o.id AND m.product_id = p.id
        WHERE i.product_id=1
    """)
    counts = db.sql("""
        SELECT (SELECT COUNT(*) FROM orders), (SELECT COUNT(*) FROM order_items),
               (SELECT COUNT(*) FROM inventory_movements WHERE movement_type = 'SALE'),
               (SELECT COUNT(*) FROM inventory_movements WHERE movement_type = 'SALE_REVERSAL'),
               (SELECT COUNT(*) FROM inventory_movements),
               (SELECT stock_quantity FROM products WHERE id=2)
    """)[0]
    valid = (status == 201 and body.get("id") is not None and counts == (1, 1, 1, 0, 3, 35)
             and rows == ((body["id"], "PENDING", 890000, 1, 890000, 19, "SALE", 20, -1, 19),))
    return dict(audit_valid=valid, status=status, order_id=body.get("id"), orders=counts[0],
                items=counts[1], sales=counts[2], reversals=counts[3], stock_before=20,
                stock_after=rows[0][5] if rows else None, other_stock=counts[5],
                reason="" if valid else "Unexpected HTTP, totals, movements or stock")
