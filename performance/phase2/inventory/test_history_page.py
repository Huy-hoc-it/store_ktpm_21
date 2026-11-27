"""Compare the paginated endpoint with the original history on MySQL."""

import os
import unittest

from support import Store, inventory_path, seed_history, sql


class HistoryPageTest(unittest.TestCase):
    def test_pages_preserve_old_order_even_when_timestamps_tie(self):
        store = Store(os.environ["INVENTORY_BASE_URL"])
        self.addCleanup(store.session.close)
        admin = store.admin()
        product = store.product(admin)
        seed_history(product, 25)
        other = store.product(admin, 3)
        store.adjust(admin, other, 1, "Other product")
        sql("UPDATE inventory_movements SET created_at='2026-01-01 00:00:00' WHERE product_id=%s", (product,))
        path = inventory_path(product)
        original = store.call("GET", path, 200, admin)
        combined = []
        for page, size in enumerate((10, 10, 5, 0)):
            result = store.call("GET", f"{path}/page?page={page}&size=10", 200, admin)
            self.assertEqual((25, 3, page, 10),
                             (result["totalElements"], result["totalPages"], result["page"], result["size"]))
            self.assertEqual(size, len(result["items"]))
            combined.extend(result["items"])
        self.assertEqual(original, combined)
        self.assertEqual(25, len({item["id"] for item in combined}))
        self.assertEqual(sorted(item["id"] for item in combined), [item["id"] for item in combined])


if __name__ == "__main__":
    unittest.main()
