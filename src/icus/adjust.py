"""Public entry point for the weighted adjustment (Eqs. 10 and 11)."""

from numbers import Integral
from types import SimpleNamespace

import numpy as np

from . import _network, _single
from .io import validate_registered, validate_scene


def solve(observations, *, starts=None, standard_deviations=None, max_evaluations=None):
    """Fit one or more clips and return (fit, diagnostics).

    Single-image input has a principal point in zero-based (u, v) pixels,
    vertical and grouped horizontal segments, water points and optional
    known dimensions in metres. Registered input has a 'clips' collection,
    local east/north coordinates in metres and optional cross-clip ties.
    See docs/data_schema.md for coordinate and weight conventions.

    For a single image, starts are focal lengths in pixels. The closed-form
    initial estimate is tried first when available. For registered clips,
    starts are focal lengths in the nominal focal-group coordinate system.
    """
    if max_evaluations is not None and (
        not isinstance(max_evaluations, Integral) or max_evaluations < 1
    ):
        raise ValueError("max_evaluations must be a positive integer")
    if starts is not None:
        starts = tuple(starts)
        low, high = (100, 10000) if "clips" in observations else (150, 40000)
        if not starts or any(
            not np.isfinite(focal) or not low <= focal <= high for focal in starts
        ):
            raise ValueError(f"Each focal start must be within [{low}, {high}] pixels")
    if "clips" in observations:
        if standard_deviations is not None:
            raise ValueError(
                "Registered observations carry their own standard deviations"
            )
        data = validate_registered(observations)
        data["clips"] = [SimpleNamespace(**clip) for clip in data["clips"]]
        return _network.solve(
            data,
            _network.SEEDS if starts is None else starts,
            500 if max_evaluations is None else max_evaluations,
        )

    if standard_deviations is not None and any(
        key not in _single.SIG or not np.isfinite(sd) or sd <= 0
        for key, sd in standard_deviations.items()
    ):
        raise ValueError(
            "Single-image observation weights must be known, positive standard deviations"
        )
    scene = validate_scene(observations)
    return _single.solve(
        scene, standard_deviations, focal_starts=starts, max_evaluations=max_evaluations
    )
