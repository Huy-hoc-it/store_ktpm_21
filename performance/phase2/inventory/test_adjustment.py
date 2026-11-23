"""Run against A or B4 using a fresh database and the HTTP adjustment endpoint."""

import os
import unittest

from support import Store, history_reads, read_delta, seed_history, sql


class AdjustmentTest(unittest.TestCase):
    def test_adjustment_returns_the_exact_new_movement(self):
        store = Store(os.environ["INVENTORY_BASE_URL"])
        self.addCleanup(store.session.close)
        token = store.admin()
        product = store.product(token)
        stock = seed_history(product, 1000)
        before = history_reads()
        result = store.adjust(token, product, 5, "Baseline fixture")
        observed = read_delta(before, history_reads())
        rows = sum(stat[1] for stat in observed.values())
        self.assertEqual(int(os.environ["INVENTORY_EXPECTED_ROWS"]), rows, observed)
        self.assertEqual((stock, stock + 5), (result["stockBefore"], result["stockAfter"]))
        audit, = sql("SELECT * FROM inventory_movements WHERE id=%s", (result["id"],))
        self.assertEqual(product, audit["product_id"])
        self.assertEqual(5, audit["quantity_change"])
        self.assertEqual(result["referenceCode"], audit["reference_code"])
        print(f"Adjustment returned the committed movement. MySQL returned {rows} row(s) to the app.")


if __name__ == "__main__":
    unittest.main()
