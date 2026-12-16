"""Regression checks for the benchmark against a disposable MySQL deployment."""

import csv
import os
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from requests import ReadTimeout

from benchmark import audit_run, measure_contention, measure_reads, measure_request, state
from support import Store, seed_history, sql


class BenchmarkCliTest(unittest.TestCase):
    def test_history_summary_keeps_failed_get_and_separates_success_latency(self):
        from benchmark import history_summary
        rows = [{"operation": "traverse", "duration_ms": 12, "outcome": "success", "status": 200},
                {"operation": "traverse", "duration_ms": 6000, "outcome": "read_timeout", "status": None}]
        item, = history_summary(rows, 1000, 2)
        self.assertEqual((2, 1, 6000, 12),
                         (item["samples"], item["successes"], item["p95_ms"], item["p95_success_ms"]))

    def test_get_timeout_is_recorded_without_exposing_authorization(self):
        from benchmark import history_get
        rows = []
        store = Store("http://127.0.0.1")
        self.addCleanup(store.session.close)
        with patch.object(store.session, "get", side_effect=ReadTimeout()) as get:
            with self.assertRaises(ReadTimeout):
                history_get(store, "private-token", 12, "deep", 2, 1.5, rows)
        self.assertEqual(1.5, get.call_args.kwargs["timeout"])
        self.assertEqual(1, len(rows))
        self.assertEqual(("read_timeout", 2, None), (rows[0]["outcome"], rows[0]["page"], rows[0]["status"]))
        self.assertNotIn("private-token", str(rows))

    def test_zero_timeout_is_rejected_before_the_run(self):
        script = Path(__file__).with_name("benchmark.py")
        for version in ("A", "B4"):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as folder:
                output = Path(folder) / "results"
                result = subprocess.run([
                    sys.executable, "-B", str(script), "--version", version,
                    "--sha", "test", "--environment", "CLI validation",
                    "--timeout", "0", "--output", str(output),
                ], capture_output=True, text=True)
                self.assertEqual(2, result.returncode)
                self.assertIn("positive request, repeat and timeout values", result.stderr)
                self.assertFalse(output.exists())

    def test_negative_repeat_offset_is_rejected_before_the_run(self):
        script = Path(__file__).with_name("benchmark.py")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "results"
            result = subprocess.run([
                sys.executable, "-B", str(script), "--version", "B4", "--sha", "test",
                "--environment", "CLI validation", "--repeat-offset", "-1", "--output", str(output),
            ], capture_output=True, text=True)
            self.assertEqual(2, result.returncode, result.stderr)
            self.assertIn("repeat-offset must be non-negative", result.stderr)
            self.assertFalse(output.exists())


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

    def test_contention_records_the_same_repeat_in_csv_and_summary(self):
        args = SimpleNamespace(sizes=[1000], concurrent_requests=1, timeout=6, base_url=self.store.base_url)
        for repeat in (1, 2, 3):
            with self.subTest(repeat=repeat):
                output = StringIO()
                writer = csv.DictWriter(output, fieldnames=["scenario", "repeat", "status"], extrasaction="ignore")
                writer.writeheader()
                result = measure_contention(args, self.store, self.admin, writer, repeat=repeat)
                output.seek(0)
                rows = list(csv.DictReader(output))
                self.assertEqual(8, len(rows))
                self.assertEqual({("contention", str(repeat), "201")},
                                 {(row["scenario"], row["repeat"], row["status"]) for row in rows})
                self.assertEqual(repeat, result["repeat"])
                self.assertTrue(result["audit_valid"], result["errors"])

    def test_history_reports_count_and_page_query_timings(self):
        seed_history(self.product, 1000)
        args = SimpleNamespace(version="B4", traverse_limit=1200, timeout=6)
        samples = []
        result = measure_reads(args, self.store, self.admin, self.product, samples)
        self.assertEqual(["legacy", "first", "deep"] + ["traverse"] * 10,
                         [s["operation"] for s in samples])
        self.assertEqual(list(range(10)), [s["page"] for s in samples[3:]])
        self.assertAlmostEqual(result["page_traversal"]["elapsed_ms"],
                               sum(s["duration_ms"] for s in samples[3:]))
        self.assertEqual(result["legacy"]["elapsed_ms"], samples[0]["duration_ms"])
        self.assertEqual(1000, result["legacy"]["rows"])
        for page in ("first", "deep"):
            with self.subTest(page=page):
                self.assertEqual(100, result[page]["rows"])
                count = result[page]["sql"]["count"]
                select = result[page]["sql"]["page"]
                self.assertEqual((1, 1, 1000), (count["calls"], count["rows_sent"], count["rows_examined"]))
                self.assertEqual((1, 100), (select["calls"], select["rows_sent"]))
                self.assertGreater(count["duration_ms"], 0)
                self.assertGreater(select["duration_ms"], 0)
