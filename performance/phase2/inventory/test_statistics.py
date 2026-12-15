"""Regression tests for SQL counter differences."""

import unittest

from support import read_delta


class ReadDeltaTest(unittest.TestCase):
    def test_first_lookup_keeps_every_counter(self):
        counters = {
            "history": (1, 1, 1),
            "count": (1, 1, 1100, 7200000000),
            "page": (1, 100, 100, 260000000),
        }
        self.assertEqual(counters, read_delta({}, counters))

    def test_only_changed_counters_contribute_to_the_result(self):
        before = {"count": (1, 1, 1100, 1000000), "page": (1, 100, 100, 260000000)}
        after = {"count": (2, 2, 2200, 2000000), "page": before["page"]}
        self.assertEqual({"count": (1, 1, 1100, 1000000)}, read_delta(before, after))
        self.assertEqual({}, read_delta(before, before))

    def test_mismatched_counter_shapes_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Inconsistent SQL statistics for count"):
            read_delta({"count": (1, 1, 1100)}, {"count": (2, 2, 2200, 1000000)})


if __name__ == "__main__":
    unittest.main()
