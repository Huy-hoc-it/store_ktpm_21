"""Regression checks for the benchmark against a disposable MySQL deployment."""

import os
import unittest
from unittest.mock import patch

from requests import ReadTimeout

from benchmark import audit_run, measure_request, state
from support import Store, sql


class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(os.environ["INVENTORY_BASE_URL"])
        self.addCleanup(self.store.session.close)
        self.admin = self.store.admin()
        self.product = self.store.product(self.admin)
        self.initial = state(self.product)

    def test_two_orders_cannot_share_one_sale_mapping(self):
        customer = self.store.customer()
        samples = [measure_request(self.store, customer, self.product, "purchase", f"test-order-{self.product}-{i}", 1)
                   for i in range(2)]
        orders = [sample["entity_id"] for sample in samples]
        self.assertTrue(audit_run(self.product, self.initial, samples)["audit_valid"])
        second_sale, = sql("SELECT id FROM inventory_movements WHERE order_id=%s", (orders[1],))
        try:
            sql("UPDATE inventory_movements SET order_id=%s WHERE order_id=%s", orders)
            self.assertFalse(audit_run(self.product, self.initial, samples)["audit_valid"])
        finally:
            sql("UPDATE inventory_movements SET order_id=%s WHERE id=%s", (orders[1], second_sale["id"]))

    def test_conflict_and_timeout_are_logged_and_audited(self):
        marker = f"test-timeout-{self.product}"
        request = self.store.session.request

        def lose_response(*args, **kwargs):
            self.assertEqual(201, request(*args, **kwargs).status_code)
            raise ReadTimeout()

        with patch.object(self.store.session, "request", side_effect=lose_response):
            timeout = measure_request(self.store, self.admin, self.product, "adjustment", marker, 1)
        conflict = measure_request(self.store, self.admin, self.product, "adjustment", f"test-conflict-{self.product}", -30)
        self.assertEqual(("read_timeout", "http_error", 409), (timeout["outcome"], conflict["outcome"], conflict["status"]))
        audit = audit_run(self.product, self.initial, [timeout, conflict])
        self.assertTrue(audit["audit_valid"], audit)
        self.assertEqual((1, 0), (audit["committed_adjustments"], audit["committed_sales"]))
        self.assertEqual(11, audit["final"]["stock_quantity"])
