"""Recalculate the printed numerical examples for E1."""

from icus.camera import distance_per_pixel
from icus.uncertainty import slope_bias_first_order, slope_magnification
import numpy as np

if __package__:
    from .regression import compare, print_summary
else:
    from regression import compare, print_summary


def regression():
    rows = []
    for distance, saved in [(10, 0.05), (40, 0.77)]:
        along, _ = distance_per_pixel(distance, 1.65, 1229, np.deg2rad(11))
        rows.append(
            compare(
                "E1", f"eq9/along_m_per_px/{distance}m", saved, along, 0.0, decimals=2
            )
        )
    for orientation, k, saved in [("across", 1, -6), ("along", 2, -3)]:
        bias = slope_bias_first_order(0.005, 10, 30, 1.65, k, 1)
        rows.append(
            compare(
                "E1", f"eq14/{orientation}_bias_pct", saved, 100 * bias, 0.0, decimals=0
            )
        )
    for height, saved in [(1.65, 20), (7.0, 4)]:
        along, _ = slope_magnification(0.02, 10, height)
        _, across = slope_magnification(0.02, 6, height)
        rows.append(
            compare(
                "E1",
                f"eqS8_S9/bias_pct/{height}m",
                saved,
                100 * (along / across - 1),
                0.0,
                decimals=0,
            )
        )
    return rows


if __name__ == "__main__":
    results = regression()
    print_summary(results)
    raise SystemExit(int(any(row["verdict"] == "FAIL" for row in results)))
