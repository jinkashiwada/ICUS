"""Recompute the 24 Figure 7 counts for the roadside transverse view."""

import argparse
import csv
from itertools import combinations
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import leastsq

from icus.camera import homogeneous, transform
from icus.io import read_csv, read_json

if __package__:
    from .run_synthetic import Street
else:
    from run_synthetic import Street


SYNTHETIC = Path(__file__).resolve().parent / "data/synthetic"
DATA = SYNTHETIC / "gcp_conditions"
TRIALS = 1000
SHORT_TRIALS = 100
POOLS = ("NB", "NF", "B", "F")
COORDINATE_SDS = (0.02, 0.3)
H_FITTERS = ("H_dlt", "H_img", "H_world")
DESIGNS = {"H(4)": "H4-best", "H(all)": "Hall", "ICUS": "ICUS-H7"}


def normalize(points):
    center = points.mean(axis=1)
    centered = points - center[:, None]
    scale = np.sqrt(2) / np.maximum(np.linalg.norm(centered, axis=2).mean(axis=1), 1e-15)
    matrix = np.broadcast_to(np.eye(3), (len(points), 3, 3)).copy()
    matrix[:, 0, 0] = matrix[:, 1, 1] = scale
    matrix[:, :2, 2] = -center * scale[:, None]
    return centered * scale[:, None, None], matrix


def residuals(matrix, source, target):
    projected = source @ matrix.swapaxes(1, 2)
    return projected[:, :, :2] / projected[:, :, 2:] - target


def reprojection_jacobian(projected, source):
    basis = source / projected[..., 2, None]
    jac = np.zeros((*source.shape[:-1], 2, 9))
    jac[..., 0, :3] = jac[..., 1, 3:6] = basis
    jac[..., 6:] = -projected[..., :2, None] / projected[..., 2, None, None] * basis[..., None, :]
    return jac


def minpack_residual(params, source, target):
    matrix = np.r_[params, 1.0].reshape(3, 3)
    return residuals(matrix[None], source[None], target[None]).ravel()


def minpack_jacobian(params, source, target):
    projected = source @ np.r_[params, 1.0].reshape(3, 3).T
    return reprojection_jacobian(projected, source)[..., :8].reshape(-1, 8)


def refine(initial, source, target, eligible):
    """Fit geometric residuals with a fixed homogeneous gauge."""
    matrix = initial.copy()
    flat = matrix.reshape(-1, 9)
    gauge = np.argmax(np.abs(flat), axis=1)
    flat /= flat[np.arange(len(flat)), gauge, None]
    free = np.broadcast_to(np.arange(9), flat.shape)
    free = free[free != gauge[:, None]].reshape(-1, 8)
    residual = residuals(matrix, source, target)
    cost = (residual * residual).sum(axis=(1, 2))
    damping = np.full(len(flat), 1e-3)
    active = eligible & (cost > 1e-24)
    for _ in range(60):
        ids = np.flatnonzero(active)
        if not len(ids):
            break
        old = matrix[ids]
        projected = source[ids] @ old.swapaxes(1, 2)
        jac = reprojection_jacobian(projected, source[ids]).reshape(len(ids), -1, 9)
        cols = free[ids, None, :]
        jac = np.take_along_axis(jac, cols, axis=2)
        scale = np.maximum(np.linalg.norm(jac, axis=1), 1e-14)
        jac /= scale[:, None]
        transpose = jac.swapaxes(1, 2)
        lhs = transpose @ jac + damping[ids, None, None] * np.eye(8)
        rhs = -transpose @ residual[ids].reshape(len(ids), -1, 1)
        step = np.linalg.solve(lhs, rhs)[:, :, 0] / scale
        trial = old.copy()
        coefficients = trial.reshape(-1, 9)
        np.put_along_axis(
            coefficients, free[ids],
            np.take_along_axis(coefficients, free[ids], axis=1) + step, axis=1,
        )
        new_residual = residuals(trial, source[ids], target[ids])
        new_cost = (new_residual * new_residual).sum(axis=(1, 2))
        accepted = new_cost <= cost[ids]
        take = ids[accepted]
        change = cost[take] - new_cost[accepted]
        active[take[change <= 1e-13 * (cost[take] + 1e-12)]] = False
        matrix[take], residual[take], cost[take] = trial[accepted], new_residual[accepted], new_cost[accepted]
        damping[take] = np.maximum(1e-12, damping[take] / 3)
        reject = ids[~accepted]
        damping[reject] *= 8
        active[reject[damping[reject] > 1e12]] = False

    unfinished = active.copy()
    for i in np.flatnonzero(active):
        if abs(matrix[i, 2, 2]) < 1e-14:
            continue
        start = (matrix[i] / matrix[i, 2, 2]).ravel()[:8]
        params, _, info, _, status = leastsq(
            minpack_residual, start, args=(source[i], target[i]),
            Dfun=minpack_jacobian, full_output=True, maxfev=900,
            ftol=1e-13, xtol=1e-13, gtol=1e-13,
        )
        if (info["fvec"] ** 2).sum() <= cost[i] * (1 + 1e-12):
            matrix[i] = np.r_[params, 1.0].reshape(3, 3)
        unfinished[i] = status not in (1, 2, 3, 4)
    return matrix, unfinished


def inverse(matrix):
    invertible = np.abs(np.linalg.det(matrix)) > 0
    result = np.full_like(matrix, np.nan)
    result[invertible] = np.linalg.inv(matrix[invertible])
    return result


def affine_start(source, target):
    matrix = np.broadcast_to(np.eye(3), (len(source), 3, 3)).copy()
    matrix[:, :2] = (np.linalg.pinv(source) @ target).swapaxes(1, 2)
    return matrix


def lower_residual(first, second, source, target):
    first_cost = (residuals(first, source, target) ** 2).sum(axis=(1, 2))
    second_cost = (residuals(second, source, target) ** 2).sum(axis=(1, 2))
    take_second = (second_cost < first_cost) | ~np.isfinite(first_cost)
    return np.where(take_second[:, None, None], second, first)


def homographies(world, image):
    """Return image-to-water matrices for DLT and the two geometric fits."""
    n, k = world.shape[:2]
    xy, world_normalizer = normalize(world)
    uv, image_normalizer = normalize(image)
    x, u = homogeneous(xy), homogeneous(uv)
    design = np.zeros((n, k, 2, 9))
    design[:, :, 0, :3] = design[:, :, 1, 3:6] = x
    design[:, :, :, 6:] = -uv[:, :, :, None] * x[:, :, None, :]
    _, singular, right = np.linalg.svd(design.reshape(n, 2 * k, 9), full_matrices=k == 4)
    full_rank = singular[:, 7] > singular[:, 0] * 1e-12
    if k == 4:
        for points in (xy, uv):
            for a, b, c in combinations(range(4), 3):
                v, w = points[:, b] - points[:, a], points[:, c] - points[:, a]
                det = v[:, 0] * w[:, 1] - v[:, 1] * w[:, 0]
                full_rank &= np.abs(det) > 12 * np.finfo(float).eps * (
                    np.linalg.norm(v, axis=1) * np.linalg.norm(w, axis=1)
                )
    dlt = right[:, -1].reshape(n, 3, 3).copy()
    dlt[~full_rank] = np.eye(3)
    singular = np.linalg.svd(dlt, compute_uv=False)
    usable = singular[:, -1] > 3 * np.finfo(float).eps * singular[:, 0]
    reverse_dlt = inverse(dlt)
    reverse_dlt[~usable] = np.nan
    normalizer_inverse = inverse(world_normalizer)

    def finish(matrix):
        water = normalizer_inverse @ matrix @ image_normalizer
        w = np.einsum("ni,ni->n", water[:, 2], homogeneous(image.mean(axis=1)))
        water /= w[:, None, None]
        water[~full_rank] = np.nan
        return water

    direct = finish(reverse_dlt)
    if k == 4:
        return dict.fromkeys(H_FITTERS, direct)

    image_fit, unfinished = refine(dlt, x, uv, full_rank)
    if unfinished.any():
        source, target = x[unfinished], uv[unfinished]
        alt, _ = refine(affine_start(source, target), source, target, full_rank[unfinished])
        image_fit[unfinished] = lower_residual(image_fit[unfinished], alt, source, target)

    affine = affine_start(u, xy)
    start = np.where(usable[:, None, None], reverse_dlt, affine)
    world_fit, _ = refine(start, u, xy, full_rank)
    alt, _ = refine(affine, u, xy, full_rank)
    world_fit = lower_residual(world_fit, alt, u, xy)
    return dict(zip(H_FITTERS, (direct, finish(inverse(image_fit)), finish(world_fit))))


def map_pixels(matrix, pixels):
    """Map pixel rays to homogeneous water-plane coordinates."""
    return np.einsum("nij,abj->nabi", matrix, homogeneous(pixels))


def successful(matrix, segments):
    rays = map_pixels(matrix, segments)
    w = rays[..., 2]
    floor = np.maximum(0.04, 8 * np.linalg.norm(matrix[:, 2, :2], axis=1))
    inside = (w >= floor[:, None, None]).all(axis=2)
    xy = rays[..., :2] / w[..., None]
    lengths = np.linalg.norm(xy[:, :, 1] - xy[:, :, 0], axis=2)
    return int(np.count_nonzero(np.all(inside & (np.abs(100 * (lengths - 1)) <= 10 + 1e-10), axis=1)))


def scale_icus(raw, image, world):
    """Set metric scale and local axes from the trial's two noisy waterline points."""
    q = np.einsum("nij,nkj->nki", raw, homogeneous(image))
    w = q[..., 2].mean(axis=1)
    relative_w = q[..., 2] / w[:, None]
    matrix = raw / w[:, None, None]
    xy = np.array([transform(fit, pair) for fit, pair in zip(raw, image)])
    delta = xy[:, 1] - xy[:, 0]
    distance = np.linalg.norm(delta, axis=1)
    axis = delta / distance[:, None]
    rotation = np.stack([axis, np.stack([-axis[:, 1], axis[:, 0]], axis=1)], axis=1)
    length_m = np.linalg.norm(world[:, 1] - world[:, 0], axis=1)
    matrix[:, :2] = rotation @ (matrix[:, :2] - xy[:, 0, :, None] * matrix[:, 2:3])
    matrix[:, :2] *= (length_m / distance)[:, None, None]
    valid = (
        np.isfinite(matrix).all(axis=(1, 2))
        & (np.abs(w) >= 1e-10)
        & (np.abs(w) >= 12 * np.linalg.norm(raw[:, 2, :2], axis=1))
        & (relative_w.min(axis=1) >= 0.04)
        & (distance > 1e-9)
        & (np.linalg.norm(image[:, 1] - image[:, 0], axis=1) >= 2)
    )
    matrix[~valid] = np.nan
    return matrix


def load_inputs(data, view):
    world, image, layouts = {}, {}, {}
    for row in read_csv(data / "pools.csv"):
        if row["view"] == view:
            index = int(row["point_index"])
            world[index] = [float(row[key]) for key in ("x_m", "y_m")]
            image[index] = [float(row[key]) for key in ("u_px", "v_px")]
    for row in read_csv(data / "layouts.csv"):
        if (row["view"] == view and float(row["front_width_m"]) == 2.5
                and row["design"] in DESIGNS.values()):
            layouts[row["pool"], row["design"]] = np.fromstring(row["point_indices"], sep=" ", dtype=int)
    indices = range(len(world))
    return np.array([world[i] for i in indices]), np.array([image[i] for i in indices]), layouts


def point_noise(view_index, point_count, anchor, has_near_side):
    # Keep the dedicated four-point streams and share other errors by point ID.
    near_index = 0 if has_near_side else 1
    other = np.random.default_rng([20270101, 135, view_index, near_index])
    original = np.random.default_rng([99, view_index, near_index, 4, 0])
    image, world = other.normal(size=(2, TRIALS, point_count, 2))
    image[:, anchor] = original.normal(size=(TRIALS, 4, 2))
    world[:, anchor] = original.normal(size=(TRIALS, 4, 2))
    return image, world


def replay(*, full=False, data=DATA):
    """Return Figure 7 counts and the corresponding archived comparisons."""
    view = "across"
    design = read_json(data.parent / "design.json")
    view_index = list(design["views"]).index(view)
    street = Street(design, view)
    segments = street.target[street.common]
    world, image, layouts = load_inputs(data, view)
    references = {
        (row["pool"], float(row["coordinate_sd_m"]), row["method"]): row
        for row in read_csv(data / "success_counts.csv")
        if row["view"] == view and float(row["front_width_m"]) == 2.5
    }
    trials = TRIALS if full else SHORT_TRIALS
    saved_count = "successes" if full else "successes_first_100"
    direction_rows = read_csv(data / "across_h7_directions.csv")
    keys = [f"m{i}{j}" for i in range(1, 4) for j in range(1, 4)]
    directions = np.array([[float(row[key]) for key in keys] for row in direction_rows[:trials]])
    directions = directions.reshape(trials, 3, 3)
    noises = {
        near: point_noise(view_index, len(world), layouts[pool, "H4-best"], near)
        for near, pool in ((True, "NB"), (False, "B"))
    }
    rows = []
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        for pool in POOLS:
            pixel_noise, xy_noise = noises[pool in ("NB", "NF")]
            for method, layout in DESIGNS.items():
                ids = layouts[pool, layout]
                observed_image = image[ids] + pixel_noise[:trials, ids]
                for sigma in COORDINATE_SDS:
                    observed_world = world[ids] + sigma * xy_noise[:trials, ids]
                    saved = references[pool, sigma, method]
                    if method == "ICUS":
                        matrix = scale_icus(directions, observed_image, observed_world)
                        counts = {"ICUS-H7": successful(matrix, segments)}
                    else:
                        matrices = homographies(observed_world, observed_image)
                        counts = {fit: successful(matrix, segments) for fit, matrix in matrices.items()}
                    fitter = max(counts, key=counts.get) if full else saved["fitter"]
                    count = counts[fitter]
                    expected = int(saved[saved_count])
                    rows.append(dict(
                        pool=pool, coordinate_sd_m=sigma, method=method, trials=trials,
                        fitter=fitter, saved_fitter=saved["fitter"],
                        recalculated=count, saved=expected, difference=count - expected,
                    ))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="replay all 1,000 trials per condition")
    args = parser.parse_args()
    rows = replay(full=args.full)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
