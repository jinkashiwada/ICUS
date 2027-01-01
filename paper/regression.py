"""Shared comparison format for the numerical reproductions."""

import math
from collections import Counter


def compare(case, item, saved, calculated, rtol, *, decimals=None):
    """Compare numeric values, matching NaNs when the archive has no estimate."""
    reference, actual = float(saved), float(calculated)
    if math.isnan(reference) or math.isnan(actual):
        passed = math.isnan(reference) and math.isnan(actual)
        difference = ""
        relative = ""
    else:
        difference = actual - reference
        relative = abs(difference) / abs(reference) if reference else ""
        passed = (
            math.isclose(reference, actual, rel_tol=rtol, abs_tol=0.0)
            if decimals is None
            else round(actual, decimals) == reference
        )
    return dict(
        case=case,
        quantity=item,
        saved_value=reference,
        recalculated_value=actual,
        difference=difference,
        relative_difference=relative,
        relative_tolerance=rtol,
        comparison_decimals="" if decimals is None else decimals,
        verdict="PASS" if passed else "FAIL",
    )


def print_summary(rows):
    counts = Counter((row["case"], row["verdict"]) for row in rows)
    for case in sorted({row["case"] for row in rows}):
        print(f"{case}: {counts[case, 'PASS']} passed, {counts[case, 'FAIL']} failed")
