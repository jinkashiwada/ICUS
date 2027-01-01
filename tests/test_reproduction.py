"""Reproduction tests using only the release inputs and NumPy/SciPy."""

import unittest

from paper import run_kamishizu, run_synthetic


class PaperReproduction(unittest.TestCase):
    def test_kamishizu_readings_and_fit(self):
        result = run_kamishizu.compute()
        self.assertEqual(len(result["table_s9"]), 13)
        self.assertEqual(len(result["streaks"]), 37)
        self.assertEqual(result["shared"]["n_seeds_same"], 4)
        failures = [
            row for row in run_kamishizu.regression(result) if row["verdict"] == "FAIL"
        ]
        self.assertEqual(failures[:5], [])

    def test_seeded_replay(self):
        result = run_synthetic.replay(
            view="main", horizontal="H7", vertical="V6", repeats=5
        )
        self.assertEqual(len(result), 5)
        failures = [
            row for row in run_synthetic.regression(result) if row["verdict"] == "FAIL"
        ]
        self.assertEqual(failures[:5], [])
