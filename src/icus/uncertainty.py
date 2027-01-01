"""First-order uncertainty, group tests and water-surface slope bias."""

import numpy as np
from scipy.special import chdtrc
from .camera import ground, norm, homogeneous
from numpy import exp


def covar(J):
    # Work in scaled columns. Null directions have large uncertainty.
    s = np.maximum(norm(J.T), 1.0e-10)
    U, b, V = np.linalg.svd(J / s, full_matrices=False)
    T = V / s / np.maximum(b[:, None], 1.0e-10)
    return T.T @ T


def metrics(x, c, lines=()):
    f, p, r, h = x[:4]
    q = [exp(f), exp(f) * np.tan(p), exp(h)]
    if len(lines):
        xy = ground(x, c, lines)
        q.extend(norm(xy[:, 0] - xy[:, 1]))
    return np.array(q)


def propagate(x, c, lines, C):
    """Return focal/offset (px), height/lengths (m) and their SDs (Eq. 12).

    Lines have shape (N, 2, 2) in (u, v) pixels. This propagation uses the
    single-image parameter order and holds the inspection endpoints fixed.
    """
    y = metrics(x, c, lines)
    e = np.eye(len(x))[:8] * 1.0e-6
    G = np.array(
        [(metrics(x + a, c, lines) - metrics(x - a, c, lines)) / 2.0e-6 for a in e]
    ).T
    return y, np.sqrt(np.maximum(0, ((G @ C[:8, :8]) * G).sum(1)))


def jac(a):
    m = a.model
    x = a.x
    d = m.free
    step = 1e-6 * np.maximum(1.0, abs(x[d]))
    E = np.eye(len(x))[d] * step[:, None]
    J = (m.residual(x + E) - m.residual(x - E)).T / (2 * step)
    return J / np.array([a.sig[k] for k in m.tags])[:, None]


def partitions(m):
    g = {}
    s = m.scene
    ids = m.ids
    if len(m.V):
        g["V"] = [k for k in ids if k.startswith(("V.", "vx", "vy"))]
    for k in s.get("H", {}):
        g[k] = [i for i in ids if i.startswith(k + ".") or i == "eps:" + k]
    if m.base:
        g["base"] = ["distance", *[k for k in m.base[:2] if k not in m.survey]]
    for k in m.survey:
        g[k] = [k]
    fam = {}
    for k, o in m.objs.items():
        f = o.get("family", k)
        g[k] = [k, "delta:" + k]
        fam.setdefault(f, []).append(k)
    for f, keys in fam.items():
        names = ["lnD:" + f] + sum([g[k] for k in keys], [])
        if len(keys) > 1:
            g["family:" + f] = names
        else:
            g[keys[0]] = names
    idx = {k: [] for k in g}
    for key, names in g.items():
        pool = set(names)
        idx[key] = np.array([i for i, t in enumerate(ids) if t in pool], int)
    return idx


def inv(A, eps=1e-8):
    vals, V = np.linalg.eigh((A + A.T) / 2)
    ok = vals > eps
    return (V[:, ok] / vals[ok]) @ V[:, ok].T, int(ok.sum())


def quadratic(x, A):
    t = max(0.0, x @ A @ x)
    return t


def network(a):
    """Compute Bonferroni-corrected single-clip group tests (§2.7 condition 3)."""
    m = a.model
    J = jac(a)
    scale = np.maximum(norm(J.T), 1e-12)
    B = np.linalg.pinv(J / scale, rcond=1e-10) / scale[:, None]
    Q = np.eye(len(J)) - J @ B
    g = partitions(m)
    tests = {}
    T = (
        np.linalg.inv(np.linalg.cholesky(B[:4] @ B[:4].T))
        if np.linalg.matrix_rank(B[:4]) == 4
        else np.eye(4)
    )
    for key, I in g.items():
        W, d = inv(Q[np.ix_(I, I)])
        z = a.r[I]
        t = quadratic(z, W)
        # Woodbury deletion at the full tangent point, expressed in common theta.
        K = B[:4, I]
        D = K @ W @ K.T
        delta = K @ W @ z
        A, r = inv(T @ D @ T.T)
        A = T.T @ A @ T
        t2 = quadratic(delta, A)

        def p(x, d):
            return min(1.0, len(g) * chdtrc(d, x)) if d else 1.0

        tests[key] = dict(
            df=d,
            t=t,
            p=p(t, d),
            linear_df=r,
            linear_t=t2,
            linear_p=p(t2, r),
            n_groups=len(g),
            norm=norm(z),
        )
        tests[key].update(_aux=(I, W, A, D, delta))
    return J, B, Q, tests


def quality(J):
    d = np.maximum(np.linalg.norm(J, axis=0), 1e-15)
    u, s, v = np.linalg.svd(J / d, full_matrices=False)
    return (
        s[-1] / s[0],
        v.T / (d[:, None] * np.maximum(s, s[0] * 1e-13)),
        sum(s > s[0] * 1e-10),
    )


def gradient(function, value):
    steps = 1e-5 * np.maximum(1.0, np.abs(value))
    result = []
    for delta, step in zip(np.diag(steps), steps):
        result.append(
            (function(value + delta) - function(value - delta)) / (2.0 * step)
        )
    return np.asarray(result)


def plate_pixels(camera, pixels):
    normal = camera.rotation[:2, 2]
    normal /= np.linalg.norm(normal)
    return pixels - np.outer((pixels - pixels.mean(axis=0)) @ normal, normal)


def segment_weights():
    return np.asarray([-1.0, 1.0])


def measure(points, weights):
    return np.linalg.norm(weights @ points)


def rate(level_points, gradient, height):
    """Derivative of relative horizontal position under inversion of SI Eq. 5."""
    return -level_points * ((level_points @ gradient) / height)[:, None]


def relative_rate(points, derivative, weights):
    vector = weights @ points
    return (vector @ (weights @ derivative)) / (vector @ vector)


def intersect(camera, pixels, gradient, pivot, camera_elevation):
    focal, cx, cy = camera.values[6:]
    xyz = homogeneous((np.asarray(pixels) - [cx, cy]) / focal) @ camera.rotation
    plane_under_camera = gradient @ (camera.values[:2] - pivot)
    denominator = xyz[:, :2] @ gradient - xyz[:, 2]
    effective_height = camera_elevation - plane_under_camera
    assert effective_height > 0 and np.all(denominator > 0)
    return xyz[:, :2] * (effective_height / denominator)[:, None]


def covariance(jacobian):
    """Return the nominal parameter covariance from the whitened Jacobian (Eq. 12)."""
    return covar(np.asarray(jacobian, dtype=float))


def length_sd(derivative, covariance_matrix):
    """Propagate length derivatives through the parameter covariance (Eq. 12)."""
    g = np.asarray(derivative, dtype=float)
    return np.sqrt(np.maximum(0.0, ((g @ covariance_matrix) * g).sum(axis=-1)))


def accept(
    length_m,
    sd_m,
    *,
    interior,
    full_rank,
    distinct_solution,
    group_p,
    relative_limit=0.05,
):
    """Apply §2.7 conditions (1)–(4) with a 0.01 corrected group-test threshold."""
    length, sd = np.broadcast_arrays(length_m, sd_m)
    finite = np.isfinite(length) & np.isfinite(sd) & (length > 0) & (sd > 0)
    ratio = np.divide(sd, length, where=finite, out=np.full(length.shape, np.inf))
    return (
        finite
        & interior
        & full_rank
        & distinct_solution
        & (group_p >= 0.01)
        & (ratio <= relative_limit)
    )


def slope_bias_first_order(gradient, distance_m, base_distance_m, height_m, k, base_k):
    """Return fractional length bias for the view-axis slope (Eq. 14)."""
    return gradient * (k * np.asarray(distance_m) - base_k * base_distance_m) / height_m


def level_from_sloped(xy_m, gradient, height_m):
    """Map true horizontal offsets on a sloping surface onto level water (Eq. S8)."""
    xy = np.asarray(xy_m)
    denominator = 1 - (xy @ np.asarray(gradient)) / height_m
    return xy / np.where(denominator > 0, denominator, np.nan)[..., None]


def slope_magnification(gradient, distance_m, height_m):
    """Return along-view and transverse local dilation factors (Eq. S9)."""
    denominator = 1 - gradient * np.asarray(distance_m) / height_m
    inverse = 1 / np.where(denominator > 0, denominator, np.nan)
    return inverse**2, inverse


def registered_slope_bias(
    camera, base_pixels, base_world, pixels, weights, slope_pct, downhill_deg
):
    """Return R3 exact and first-order biases for a baseline-matched sloping plane.

    World coordinates are local east/north metres, slope is in percent and
    downhill bearing is clockwise from true north in degrees. Use [-1, 1]
    weights for a segment or centred time regression weights for a track.
    """
    origin, height = camera.values[:2], camera.values[2]
    pivot = np.asarray(base_world).mean(axis=0)
    base_weights = segment_weights()
    registered = measure(base_world, base_weights)
    base_level = camera.water(base_pixels) - origin
    length_level = measure(base_level, base_weights)
    offset_ratio = length_level / registered
    angle = np.deg2rad(downhill_deg)
    gradient_vector = -slope_pct / 100 * np.array([np.sin(angle), np.cos(angle)])
    plane_offset = gradient_vector @ (origin - pivot)
    base_at_original_height = intersect(
        camera, base_pixels, gradient_vector, pivot, height
    )
    length_raw = measure(base_at_original_height, base_weights)
    height_new = plane_offset + (height - plane_offset) * registered / length_raw
    base_rate = relative_rate(
        base_level, rate(base_level, gradient_vector, height), base_weights
    )
    level = camera.water(pixels) - origin
    value_level = measure(level, weights)
    sloped = intersect(camera, pixels, gradient_vector, pivot, height_new)
    value_sloped = measure(sloped, weights)
    level_scaled = value_level / offset_ratio
    derivative = rate(level, gradient_vector, height)
    first = base_rate - relative_rate(level, derivative, weights)
    return dict(
        R_level=value_level,
        baseline_matched_level=level_scaled,
        baseline_matched_sloped=value_sloped,
        bias_pct=100 * (value_level / value_sloped - 1),
        first_order_bias_pct=100 * (offset_ratio * (1 + first) - 1),
        slope_only_bias_pct=100 * (level_scaled / value_sloped - 1),
        slope_only_first_order_pct=100 * first,
    )


def horizon_shift_bias(shift_px, target_gap_px, base_gap_px, k):
    """Return fractional bias from a horizon shift in pixels (Eq. 10).

    Each gap is the row distance below the horizon in pixels. The baseline
    is transverse to the view. Use k=1 for transverse targets and k=2 for
    longitudinal targets.
    """
    return shift_px * (k / np.asarray(target_gap_px) - 1 / np.asarray(base_gap_px))
