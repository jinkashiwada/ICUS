"""Small analytic checks for the public geometry and adjustment API."""

import unittest

import numpy as np
from numpy.testing import assert_allclose

from icus.adjust import solve
from icus.camera import (
    Camera,
    baseline_height,
    closed_start,
    dimension_height,
    ground,
    horizon,
    water_length,
)
from icus.io import validate_scene
from icus.sti import projective_fraction, sample_line, velocity
from icus.uncertainty import (
    accept,
    covariance,
    horizon_shift_bias,
    length_sd,
    level_from_sloped,
)
from paper.run_equations import regression


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.camera = Camera(
            np.array([0.0, 0.0, 1.65, 0.0, 0.22, 0.04, 1229.0, 959.5, 539.5])
        )
        self.center = self.camera.values[7:]
        self.theta = np.r_[np.log(1229.0), 0.22, 0.04, np.log(1.65), 0.0, 0.0, 0.0, 0.0]

    def image(self, world):
        rays = (np.asarray(world) - self.camera.values[:3]) @ self.camera.rotation.T
        return self.center + self.camera.values[6] * rays[..., :2] / rays[..., 2:]

    def test_map_and_scale(self):
        world = np.array([[1.0, 5.0, 0.0], [2.0, 8.0, 0.0]])
        pixels = self.image(world)
        assert_allclose(self.camera.water(pixels), world[:, :2])
        assert_allclose(ground(self.theta, self.center, pixels), world[:, :2])
        length = np.sqrt(10.0)
        self.assertAlmostEqual(water_length(self.camera, pixels), length)
        self.assertAlmostEqual(
            baseline_height(self.theta, self.center, pixels, length), 1.65
        )
        obj = dict(
            kind="s",
            size=0.4,
            px=self.image([[2.0, 7.0, 1.0], [2.0, 7.0, 0.6], [2.0, 7.0, 0.0]]),
        )
        self.assertAlmostEqual(dimension_height(obj, self.theta, self.center), 1.65)

    def test_closed_start_and_adjustment(self):
        vertical = self.image(
            [[[1.0, 7.0, 0.5], [1.0, 7.0, 3.0]], [[-2.0, 8.0, 0.5], [-2.0, 8.0, 3.0]]]
        )
        horizontal = self.image(
            [[[1.0, 6.0, 0.5], [3.0, 9.0, 0.5]], [[1.0, 6.0, 2.0], [3.0, 9.0, 2.0]]]
        )
        points = self.image([[0.0, 6.0, 0.0], [2.0, 6.0, 0.0]])
        observations = dict(
            c=self.center,
            V=vertical,
            H={"wall": (horizontal, 0.5)},
            water=dict(zip("AB", points)),
            base=("A", "B", 2.0, 0.0),
        )
        theta, reason, count, source = closed_start(observations)
        self.assertEqual((reason, count, source), ("", 1, "baseline_eq7"))
        assert_allclose(theta, self.theta[:4], atol=1e-10)
        fitted, diagnostics = solve(observations)
        self.assertTrue(diagnostics["solved"])
        assert_allclose(fitted.x[:4], self.theta[:4], atol=1e-8)
        assert_allclose(
            Camera.from_single_fit(fitted.x, self.center).water(points),
            self.camera.water(points),
            atol=1e-8,
        )

    def test_horizon_and_uniform_sampling(self):
        line = horizon(1229.0, self.center, self.camera.rotation)
        horizon_at_center = -(line[0] * self.center[0] + line[2]) / line[1]
        self.assertTrue(
            np.all(np.isnan(self.camera.water([self.center[0], horizon_at_center - 1])))
        )
        endpoints = self.image([[0.0, 5.0, 0.0], [0.0, 8.0, 0.0]])
        distance, coordinates = sample_line(self.camera, endpoints, 0.27)
        mapped = self.camera.water(coordinates)
        assert_allclose(mapped[:, 1], 5 + distance, atol=1e-12)
        assert_allclose(np.diff(distance), 0.27)
        assert_allclose(
            projective_fraction([0.0, 0.5, 1.0], [1.0, 2.0]), [0.0, 1 / 3, 1.0]
        )
        self.assertAlmostEqual(velocity(2.0, 0.1, 1.0, 0.6), -2.0)
        with self.assertRaises(ValueError):
            velocity(0.0, 0.2, 1.0, 0.2)

    def test_uncertainty_and_slope(self):
        self.assertAlmostEqual(horizon_shift_bias(3.0, 69.0, 69.0, 1), 0.0)
        C = covariance([[2.0, 0.0], [0.0, 4.0]])
        assert_allclose(C, np.diag([0.25, 0.0625]))
        self.assertAlmostEqual(length_sd([1.0, 2.0], C), np.sqrt(0.5))
        self.assertTrue(
            accept(
                4.0,
                0.2,
                interior=True,
                full_rank=True,
                distinct_solution=True,
                group_p=0.01,
            )
        )
        self.assertFalse(
            accept(
                4.0,
                0.2,
                interior=True,
                full_rank=True,
                distinct_solution=True,
                group_p=0.009,
            )
        )
        self.assertFalse(
            accept(
                4.0,
                0.2,
                interior=False,
                full_rank=True,
                distinct_solution=True,
                group_p=1.0,
            )
        )
        assert_allclose(
            level_from_sloped([0.0, 10.0], [0.0, 0.02], 1.65),
            [0.0, 10.0 / (1.0 - 0.2 / 1.65)],
        )
        for row in regression():
            self.assertEqual(row["verdict"], "PASS", row["quantity"])

    def test_invalid_observations(self):
        with self.assertRaises(ValueError):
            validate_scene({"c": self.center, "V": [[[1.0, 1.0], [1.0, 1.0]]]})
        with self.assertRaises(ValueError):
            solve({"c": self.center}, starts=(0,))


if __name__ == "__main__":
    unittest.main()
