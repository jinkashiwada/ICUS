"""Shared numerical step for the whitened residuals in Eq. (11)."""

from scipy.optimize import least_squares


def fit_weighted(residual, initial, derivative, bounds, *, limit, xtol, gtol):
    """Minimize normalized residuals using the supplied Jacobian and bounds."""
    return least_squares(
        residual,
        initial,
        jac=derivative,
        bounds=bounds,
        x_scale="jac",
        max_nfev=limit,
        ftol=1e-10,
        xtol=xtol,
        gtol=gtol,
    )
