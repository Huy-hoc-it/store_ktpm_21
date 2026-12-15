"""Public plan and comparison checks. No live DB or network needed."""

import subprocess
import sys
import unittest
from pathlib import Path

from matrix import plan, validate


class MatrixTest(unittest.TestCase):
    def test_packaged_notebook_has_executable_cells_and_separate_runner_fingerprint(self):
        from bundle import PERF, build, fingerprint, sources

        doc = build()
        cells = [cell for cell in doc["cells"] if cell["cell_type"] == "code"]
        for cell in cells:
            compile("".join(cell["source"]), "Kaggle-C", "exec")
        (runner,) = [c for c in cells if "runner" in c["metadata"].get("tags", [])]
        self.assertIn(fingerprint(sources(PERF)), "".join(runner["source"]))

    def test_load_meter_rejects_unreleased_slot(self):
        from matrix import validate_meter

        rows = [{"slots_used": "2"}, {"slots_used": "1"}]
        with self.assertRaises(ValueError):
            validate_meter(rows, 2)
        validate_meter(rows + [{"slots_used": "0"}], 2)
        validate_meter([{"slots_used": ""}], None)

    def test_partial_pair_never_counts_as_completed(self):
        import json
        import tempfile

        from summarize import summarize

        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            cfg = dict(
                confirmed=False,
                throttle=True,
                bulkhead=True,
                rate=50,
                burst=10,
                slots=6,
                normal=10,
                high=100,
            )
            (root / "manifest.json").write_text(json.dumps(dict(pilot=True, config=cfg, kinds=["I"])))
            report = summarize(root)
            self.assertFalse(report["complete"])
            self.assertEqual(["A/I/1", "C/I/1"], report["missing"])

    def test_load_requires_explicit_configuration_for_c(self):
        script = Path(__file__).resolve().parents[1] / "benchmark_load.py"
        p = subprocess.run(
            [
                sys.executable,
                "-B",
                str(script),
                "--version",
                "C",
                "--runner-sha",
                "id",
                "--app-sha",
                "id",
                "--out",
                "unused",
            ],
            text=True,
            capture_output=True,
        )
        self.assertIn("C requires --mode", p.stderr)
        self.assertEqual(2, p.returncode)

    def test_recorded_run_requires_frozen_limits_and_three_alternating_pairs(self):
        with self.assertRaises(ValueError):
            validate({"confirmed": False}, pilot=False)
        v = dict(
            confirmed=True, throttle=True, bulkhead=False, rate=30, burst=8, slots=4, normal=10, high=50
        )
        validate(v, pilot=False)
        with self.assertRaises(ValueError):
            validate(dict(v, slots=10), pilot=False)
        runs = list(plan(v, ["I", "L"], pilot=False))
        self.assertEqual(["A", "C", "C", "A", "A", "C"], [r["label"] for r in runs if r["kind"] == "I"])
        self.assertEqual(24, len([r for r in runs if r["kind"] == "L"]))
        self.assertEqual(30, len({r["path"] for r in runs}))
