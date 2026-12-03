import tempfile
from pathlib import Path
import unittest

from metrics import events, recovery, summary


class ReliabilityMetricsTest(unittest.TestCase):
    def test_adapter_counts_ignore_jpa_cleanup_and_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "app.log"
            log.write_text(
                "2026-01-01T00:00:00.100Z Creating new transaction with name [repo.findById]\n"
                "2026-01-01T00:00:00.120Z Closing [repo.findById]\n"
                "2026-01-01T00:00:00.130Z catalog-read from=CLOSED to=OPEN samples=10\n"
                "2026-01-01T00:00:00.140Z SELECT 1\n"
                "2026-01-01T00:00:01.000Z Creating new transaction with name [repo.findById]\n")
            found = events(log, 1767225600, 1000)
            self.assertEqual([e["event"] for e in found], ["adapter", "transition"])
            self.assertEqual(found[0]["t_ms"], 100)

    def test_recovery_uses_db_observations_and_resets_streak(self):
        def row(t, kind, outcome):
            return dict(t_start_ms=t, kind=kind, outcome=outcome, duration_ms=10)

        rows = [row(100, "db", "DOWN"), row(140, "ready", "down"), row(200, "db", "UP"),
                row(220, "catalog", "ok"), row(230, "catalog", "timeout"),
                row(240, "catalog", "ok"), row(250, "catalog", "ok")]
        changes = [dict(t_ms=t, event="adapter") for t in (109, 110, 209, 210)]
        control = dict(stop=70, start=160)
        result = recovery(rows, changes, control)
        self.assertEqual(result["adapter_down"], 2)
        self.assertEqual(result["first_ok_ms"], 230)
        self.assertIsNone(result["stable_ms"])
        self.assertEqual(result["ready_down_ms"] - result["db_down_ms"], 40)
        rows.append(row(260, "catalog", "ok"))
        self.assertEqual(recovery(rows, changes, control)["stable_ms"], 270)

    def test_percentiles_do_not_mix_open_rejections_with_success(self):
        rows = [dict(kind="catalog", route="products", outcome="ok", duration_ms=i) for i in range(1, 21)]
        rows.append(dict(kind="catalog", route="products", outcome="CATALOG_CIRCUIT_OPEN", duration_ms=100))
        groups = {row["outcome"]: row for row in summary(rows, 1)}
        self.assertEqual(groups["ok"]["p95_ms"], 19)
        self.assertEqual(groups["all"]["p95_ms"], 20)
        self.assertEqual(groups["CATALOG_CIRCUIT_OPEN"]["n"], 1)
