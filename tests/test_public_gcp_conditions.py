"""Public short replay of the Figure 7 trial counts."""

import unittest

from paper.run_gcp_conditions import replay


class GCPConditionsReproduction(unittest.TestCase):
    def test_figure_7_first_100_trials(self):
        rows = replay()
        self.assertEqual(len(rows), 24)
        for row in rows:
            with self.subTest(pool=row["pool"], method=row["method"], sd=row["coordinate_sd_m"]):
                self.assertEqual(row["trials"], 100)
                self.assertEqual(row["recalculated"], row["saved"])
