"""Portable numerical reference checks, including exact decisions."""

import math
import unittest

from test_equations import GeometryTests  # Include the public analytic checks.
from paper import run_kamishizu, run_synthetic


def matches(row, tolerance):
    saved, actual = row["saved_value"], row["recalculated_value"]
    if math.isnan(saved) or math.isnan(actual):
        return math.isnan(saved) and math.isnan(actual)
    return math.isclose(saved, actual, rel_tol=tolerance)


class PortableReproduction(unittest.TestCase):
    def test_kamishizu(self):
        result = run_kamishizu.compute()
        self.assertEqual((len(result["table_s9"]), len(result["streaks"])), (13, 37))
        rows = run_kamishizu.regression(result)
        failures = [row for row in rows if not matches(
            row, 0 if row["relative_tolerance"] == 0 else 1e-6
        )]
        self.assertEqual(len(rows), 564)
        self.assertEqual(failures[:5], [])

    def test_synthetic(self):
        cases = [("main", "H7", 100, True), ("main", "H3", 34, True), ("forward", "H2", 19, False)]
        for view, horizontal, expected, compare_all_metrics in cases:
            with self.subTest(view=view, horizontal=horizontal):
                replay = run_synthetic.replay(view=view, horizontal=horizontal, vertical="V6", repeats=100)
                self.assertEqual(len(replay), 100)
                self.assertEqual(sum(trial["success"] for trial in replay.values()), expected)
                counts = run_synthetic.compare_condition_counts(replay)
                self.assertTrue(counts)
                self.assertTrue(all(row["verdict"] == "PASS" for row in counts))
                rows = run_synthetic.regression({key: trial for key, trial in replay.items() if key[1] <= 5})
                # In the forward-view stress case, the near-horizon
                # derivatives of rejected segments are ill-conditioned.
                # Retain exact decisions and compare every admitted estimate.
                admitted = {
                    row["quantity"].rsplit("/", 1)[0] for row in rows
                    if row["quantity"].endswith("/accept_10pct") and row["saved_value"] == 1
                }
                failures = []
                for row in rows:
                    prefix, field = row["quantity"].rsplit("/", 1)
                    if row["relative_tolerance"] == 0:
                        tolerance = 0
                    elif compare_all_metrics or prefix in admitted or field == "pmin":
                        tolerance = 1e-5
                    else:
                        continue
                    if not matches(row, tolerance):
                        failures.append(row)
                self.assertTrue(rows)
                self.assertEqual(failures[:5], [])


if __name__ == "__main__":
    unittest.main()
