"""Metric inspection-line sampling and signed velocities (Eq. 13)."""

import numpy as np
from .camera import plane_matrix, transform
from .io import numbers


def sample_line(camera, endpoints_px, spacing_m=0.01):
    """Return distances (m) and corresponding canvas (u,v) pixels.

    Sampling starts at the first endpoint and includes only full spacing
    increments inside the forward-projected water segment.
    """
    endpoints = numbers(endpoints_px, (2, 2), "inspection line")
    if not np.isfinite(spacing_m) or spacing_m <= 0:
        raise ValueError("Sample spacing must be positive")
    water = camera.water(endpoints)
    length = np.linalg.norm(water[1] - water[0])
    if not np.isfinite(length) or length <= 0:
        raise ValueError("Inspection line must map to a nonzero forward segment")
    axis = (water[1] - water[0]) / length
    distance = np.arange(int(np.floor(length / spacing_m)) + 1) * spacing_m
    matrix = plane_matrix(camera, np.zeros(2), np.eye(2))
    points = transform(matrix, water[0] + distance[:, None] * axis)
    return distance, points


def projective_fraction(fraction, weights):
    """Map fractional water-plane distance to fractional image-line distance."""
    d0, d1 = numbers(weights, (2,), "projective weights")
    fraction = np.asarray(fraction, dtype=float)
    if (
        np.any(~np.isfinite(fraction) | (fraction < 0) | (fraction > 1))
        or min(d0, d1) <= 0
    ):
        raise ValueError("Use fractions in [0, 1] and positive projective weights")
    return fraction * d0 / ((1 - fraction) * d1 + fraction * d0)


def velocity(a_distance_m, a_time_s, b_distance_m, b_time_s):
    """Return signed distance difference (m) per elapsed time (s), Eq. (13)."""
    values = numbers([a_distance_m, a_time_s, b_distance_m, b_time_s], (4,), "streak")
    dx = float(values[2]) - float(values[0])
    dt = float(values[3]) - float(values[1])
    if not dt:
        raise ValueError("Streak endpoints must have distinct times")
    return dx / dt
