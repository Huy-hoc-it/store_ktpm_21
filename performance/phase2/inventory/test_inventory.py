"""Acceptance tests I-01 through I-08 against a disposable MySQL deployment."""

import os
import unittest
from uuid import uuid4

from support import Store, concurrently, inventory_path, movements, order_body, sql


RECIPIENT = {"recipientName": "Inventory test", "recipientPhone": "0900000000", "shippingAddress": "Test address"}


class InventoryAcceptanceTest(unittest.TestCase):
    def setUp(self):
        self.base_url = os.environ["INVENTORY_BASE_URL"]
        self.store = Store(self.base_url)
        self.addCleanup(self.store.session.close)
        self.admin = self.store.admin()

    def stock(self, product):
        return sql("SELECT stock_quantity FROM products WHERE id=%s", (product,))[0]["stock_quantity"]

    def assert_receipt(self, receipt, product, change, before, after, note):
        record, = sql("SELECT * FROM inventory_movements WHERE id=%s", (receipt["id"],))
        self.assertEqual((product, change, before, after, note),
                         tuple(record[k] for k in ("product_id", "quantity_change", "stock_before", "stock_after", "note")))
        self.assertEqual((product, change, before, after, note),
                         tuple(receipt[k] for k in ("productId", "quantityChange", "stockBefore", "stockAfter", "note")))
        self.assertIsNone(receipt["orderId"])
        self.assertEqual("ADJUSTMENT_IN" if change > 0 else "ADJUSTMENT_OUT", receipt["type"])
        self.assertEqual(record["reference_code"], receipt["referenceCode"])
        self.assertEqual(record["created_by_user_id"], receipt["actorUserId"])
        history = self.store.call("GET", inventory_path(product), 200, self.admin)
        self.assertEqual(receipt, next(item for item in history if item["id"] == record["id"]))

    def test_i01_import_and_export_return_committed_receipts(self):
        product = self.store.product(self.admin)
        added = self.store.adjust(self.admin, product, 5, "Restock")
        removed = self.store.adjust(self.admin, product, -3, "Correction")
        self.assert_receipt(added, product, 5, 10, 15, "Restock")
        self.assert_receipt(removed, product, -3, 15, 12, "Correction")
        self.assertEqual(12, self.stock(product))
        self.assertEqual([added["id"], removed["id"]], [row["id"] for row in movements(product)[1:]])

    def test_i02_invalid_changes_preserve_stock_and_audit(self):
        product = self.store.product(self.admin)
        path = inventory_path(product) + "/adjustments"
        for payload in ({"quantityChange": 0}, {}, {"quantityChange": 1, "note": "x" * 501}):
            self.store.call("POST", path, 400, self.admin, payload)
        for change in (-11, 2147483647):
            self.store.adjust(self.admin, product, change, "Rejected", 409)
        self.assertEqual(10, self.stock(product))
        self.assertEqual(1, len(movements(product)))
        self.store.adjust(self.admin, product, -10, "Drain stock")
        self.assertEqual(0, self.stock(product))

    def test_i03_inventory_write_failure_rolls_back_product_update(self):
        product = self.store.product(self.admin)
        constraint = "b4_test_" + uuid4().hex[:12]
        sql(f"ALTER TABLE inventory_movements ADD CONSTRAINT {constraint} "
            f"CHECK (product_id <> {product} OR quantity_change <> 7)")
        try:
            self.store.adjust(self.admin, product, 7, "Rejected by database", 500)
            self.assertEqual(10, self.stock(product))
            self.assertEqual(1, len(movements(product)))
        finally:
            sql(f"ALTER TABLE inventory_movements DROP CHECK {constraint}")
        result = self.store.adjust(self.admin, product, 7, "Retry")
        self.assert_receipt(result, product, 7, 10, 17, "Retry")
        self.assertEqual(17, self.stock(product))

    def test_i04_adjustment_and_purchase_reconcile(self):
        product = self.store.product(self.admin)
        customer = self.store.customer()
        receipt, order = concurrently(
            self.base_url,
            lambda client: client.adjust(self.admin, product, 5, "Restock"),
            lambda client: client.call("POST", "/api/orders", 201, customer, order_body((product, 2))),
        )
        self.assertEqual(13, self.stock(product))
        first, second = sorted(movements(product)[1:], key=lambda row: row["id"])
        self.assertEqual((10, first["stock_after"], 13),
                         (first["stock_before"], second["stock_before"], second["stock_after"]))
        self.assertEqual([(-2, "SALE"), (5, "ADJUSTMENT_IN")],
                         sorted((row["quantity_change"], row["movement_type"]) for row in (first, second)))
        sale = next(row for row in (first, second) if row["movement_type"] == "SALE")
        self.assertEqual(order["id"], sale["order_id"])
        self.assertIn(receipt["id"], (first["id"], second["id"]))

    def test_i03_missing_receipt_rolls_back_and_returns_api_error(self):
        product = self.store.product(self.admin)
        path = inventory_path(product) + "/adjustments"
        trigger = "b4_receipt_" + uuid4().hex[:12]
        sql(f"CREATE TRIGGER {trigger} BEFORE INSERT ON inventory_movements FOR EACH ROW "
            f"SET NEW.reference_code=IF(NEW.product_id={product},'test-{trigger}',NEW.reference_code)", monitor=True)
        try:
            error = self.store.adjust(self.admin, product, 5, "Receipt cannot be read back", 500)
            self.assertEqual(10, self.stock(product))
            self.assertEqual(1, len(movements(product)))
            self.assertEqual({"timestamp", "status", "code", "message", "path", "fields"}, set(error))
            self.assertEqual((500, "DATABASE_ERROR", path), (error["status"], error["code"], error["path"]))
        finally:
            sql(f"DROP TRIGGER {trigger}", monitor=True)
        self.assertEqual(15, self.store.adjust(self.admin, product, 5, "Retry")["stockAfter"])

    def test_i05_two_admins_receive_their_own_receipts(self):
        product = self.store.product(self.admin)
        credentials = {"email": f"inventory-admin-{uuid4().hex}@example.test", "password": f"Inv!9{uuid4().hex}"}
        self.store.call("POST", "/api/auth/register", 201, body={**credentials, "fullName": "Second test admin"})
        sql("UPDATE users SET role='ADMIN' WHERE email=%s", (credentials["email"],))
        actor, = sql("SELECT id FROM users WHERE email=%s", (credentials["email"],))
        second_token = self.store.call("POST", "/api/auth/login", 200, body=credentials)["accessToken"]
        results = concurrently(
            self.base_url,
            lambda client: client.adjust(self.admin, product, 1, "Admin A"),
            lambda client: client.adjust(second_token, product, 1, "Admin B"),
        )
        self.assertEqual(["Admin A", "Admin B"], [receipt["note"] for receipt in results])
        rows = sorted(results, key=lambda result: result["stockBefore"])
        self.assertEqual([(10, 11), (11, 12)], [(r["stockBefore"], r["stockAfter"]) for r in rows])
        self.assertEqual(2, len({r["referenceCode"] for r in rows}))
        self.assertEqual(2, len({r["actorUserId"] for r in rows}))
        self.assertEqual(actor["id"], results[1]["actorUserId"])
        for r in rows:
            self.assert_receipt(r, product, 1, r["stockBefore"], r["stockAfter"], r["note"])
        self.assertEqual(12, self.stock(product))

    def test_i07_history_permissions_empty_and_inactive_products(self):
        product = self.store.product(self.admin, 0)
        path = inventory_path(product)
        self.assertEqual({"items": [], "page": 0, "size": 20, "totalElements": 0, "totalPages": 0},
                         self.store.call("GET", path + "/page", 200, self.admin))
        customer = self.store.customer()
        self.store.call("GET", path + "/page", 401)
        self.store.call("GET", path + "/page", 403, customer)
        self.store.call("GET", inventory_path(9223372036854775807) + "/page", 404, self.admin)
        for query in ("page=-1", "size=0", "size=101", "size=wrong"):
            self.store.call("GET", path + "/page?" + query, 400, self.admin)
        self.store.adjust(self.admin, product, 2, "Before deactivation")
        self.store.call("DELETE", f"/api/products/{product}", 204, self.admin)
        self.assertEqual(1, self.store.call("GET", path + "/page", 200, self.admin)["totalElements"])
        last = self.store.call("GET", path + "/page?page=2147483647&size=100", 200, self.admin)
        self.assertEqual([], last["items"])
        self.assertEqual(1, last["totalElements"])

    def test_i08_multi_item_purchase_cancel_and_competing_checkout(self):
        a = self.store.product(self.admin)
        b = self.store.product(self.admin)
        customer = self.store.customer()
        order = self.store.call("POST", "/api/orders", 201, customer, order_body((a, 2), (b, 3)))
        self.store.call("PATCH", f"/api/orders/{order['id']}/cancel", 200, customer)
        for product, quantity in ((a, 2), (b, 3)):
            self.store.call("PUT", f"/api/cart/items/{product}", 200, customer, {"quantity": quantity})
            audit = movements(product)[1:]
            self.assertEqual([("SALE", -quantity), ("SALE_REVERSAL", quantity)],
                             [(row["movement_type"], row["quantity_change"]) for row in audit])
            self.assertEqual(10, self.stock(product))

        def checkout(client):
            response = client.session.post(client.base_url + "/api/cart/checkout",
                                           headers={"Authorization": f"Bearer {customer}"},
                                           json=RECIPIENT, timeout=20)
            return response.status_code

        self.assertEqual([201, 409], sorted(concurrently(self.base_url, checkout, checkout)))
        self.assertEqual([], self.store.call("GET", "/api/cart", 200, customer))
        for product, quantity in ((a, 2), (b, 3)):
            self.assertEqual(10 - quantity, self.stock(product))
            self.assertEqual(["OPENING_BALANCE", "SALE", "SALE_REVERSAL", "SALE"],
                             [row["movement_type"] for row in movements(product)])


if __name__ == "__main__":
    unittest.main()
