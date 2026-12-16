"""Offline regression tests for the notebook and its companion report."""

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from xml.etree import ElementTree

from matrix import KINDS, plan
from mixed_audit import audit_mix
from publish import publish
from summarize import mix_metrics, read, rows, summarize

PILOT = Path(__file__).resolve().parents[1] / "results" / "AC-pilot-20261215T163658Z-43ce08"


class MixTest(unittest.TestCase):
    def run_audit(self, orders=(11, 12), sales=(11, 12), total=1000):
        db = Mock()
        db.sql.side_effect = [
            [(11, total, 7, 1000, 1), (12, 1000, 7, 1000, 1)],
            [(oid, 7, "SALE", 10 - i, -1, 9 - i) for i, oid in enumerate(sales)],
            [(7, 8)],
        ]
        samples = [dict(status="201", name="POST /api/orders", order_id=str(i)) for i in orders]
        return audit_mix(db, ({7: 10}, 10, 8), samples)

    def test_reconcile_each_order_even_when_totals_match(self):
        self.assertTrue(self.run_audit()["audit_valid"])
        a = self.run_audit(sales=(11, 11))
        self.assertFalse(a["audit_valid"])
        self.assertEqual([(12, 7)], a["missing_sale"])
        self.assertEqual([(11, 7)], a["extra_sale"])
        self.assertFalse(self.run_audit(orders=(11, 11))["audit_valid"])
        self.assertFalse(self.run_audit(total=500)["audit_valid"])

    def test_success_excludes_fast_rejections_and_failed_http_200(self):
        data = [
            dict(name="x", status=s, failed=f, duration_ms=t)
            for s, f, t in [("429", "1", 1), ("200", "1", 90), ("201", "0", 42)]
        ]
        metrics = dict(mix_metrics(data, dict(requests=3, seconds=2, errors=2)))
        self.assertEqual(1.5, metrics["throughput_rps"])
        self.assertEqual(0.5, metrics["success_rps"])
        self.assertEqual(90, metrics["x/p95_ms"])
        self.assertEqual(42, metrics["x/success/p99_ms"])
        with self.assertRaises(ValueError):
            dict(mix_metrics(data, dict(requests=4, seconds=2, errors=2)))


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "report"
        self.root = Path(tmp.name) / "run"

    def test_replay_raw_pilot_without_warmup_or_changed_values(self):
        report = publish(PILOT, self.out)
        self.assertIn("PILOT", report.read_text(encoding="utf8"))
        self.assertEqual(6, len(list(self.out.glob("*.svg"))))
        for chart in self.out.glob("*.svg"):
            ElementTree.parse(chart)
        results = {(r["case"], r["metric"]): r for r in rows(self.out / "comparison.csv")}
        for original in rows(PILOT / "comparison.csv"):
            current = results[original["case"], original["metric"]]
            self.assertEqual(original, {k: current[k] for k in original})
        samples = rows(self.out / "endpoints.csv")
        self.assertEqual(
            32,
            sum(
                int(r["n"])
                for r in samples
                if r["case"] == "MIX" and r["version"] == "C" and r["group"] == "all"
            ),
        )
        with self.assertRaises(ValueError):
            publish(PILOT, self.out)

    def test_refuse_corrupt_or_incomplete_results(self):
        shutil.copytree(PILOT, self.root)
        for filename, attr, bad in [
            ("C/MIX/1/mix-audit.json", "audit_valid", False),
            ("C/I/1/completed.json", "order_config", {}),
            ("C/R/1/completed.json", "jar_sha256", "other"),
            ("C/Q-admin/1/done.json", "checksum", "other"),
        ]:
            p = self.root / filename
            original = p.read_bytes()
            data = read(p)
            data[attr] = bad
            p.write_text(json.dumps(data), encoding="utf8")
            with self.subTest(attr=attr), self.assertRaises(ValueError):
                publish(self.root, self.out)
            self.assertFalse(self.out.exists())
            p.write_bytes(original)
        samples = self.root / "C/R/1/requests.csv"
        data = samples.read_bytes()
        samples.write_bytes(data.replace(data.splitlines(keepends=True)[1], b"", 1))
        with self.assertRaises(ValueError):
            publish(self.root, self.out)
        samples.write_bytes(data)
        (self.root / "C/R/1/completed.json").unlink()
        with self.assertRaises(ValueError):
            publish(self.root, self.out)

    def test_three_round_medians_and_ranges_on_synthetic_samples(self):
        self.root.mkdir()
        meta = read(PILOT / "manifest.json")
        meta["pilot"] = False
        meta["config"]["confirmed"] = True
        tasks = list(plan(meta["config"], KINDS, False))
        self.assertEqual(54, len({t["path"] for t in tasks}))
        meta["kinds"] = ["MIX"]
        (self.root / "manifest.json").write_text(json.dumps(meta))
        for t in plan(meta["config"], ["MIX"], False):
            target = self.root / t["path"]
            target.mkdir(parents=True)
            stamp = read(PILOT / t["label"] / "MIX/1/completed.json")
            stamp.update(pilot=False, repeat=t["repeat"])
            (target / "completed.json").write_text(json.dumps(stamp))
            (target / "mix-audit.json").write_text(
                json.dumps(dict(requests=1, errors=0, seconds=1))
            )
            ms = [50, 11, 23][t["repeat"] - 1] if t["label"] == "A" else 10
            (target / "mix-requests.csv").write_text(
                f"name,status,failed,duration_ms\nx,200,0,{ms}\n"
            )
        self.assertTrue(summarize(self.root)["complete"])
        r = next(x for x in rows(self.root / "comparison.csv") if x["metric"] == "x/p95_ms")
        self.assertEqual(
            [11, 23, 50, -13], [float(r[k]) for k in ("A_min", "A_median", "A_max", "C_minus_A")]
        )
