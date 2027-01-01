"""Recompute the R3 calibration and Table S5 from the published tables."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from icus.adjust import solve
from icus.camera import Camera, transverse_lengths
from icus.io import read_csv, read_json, read_observations, write_csv
from icus.sti import velocity
from icus.uncertainty import (
    gradient,
    plate_pixels,
    registered_slope_bias,
    segment_weights,
)

if __package__:
    from .regression import compare, print_summary
else:
    from regression import compare, print_summary

DATA = Path(__file__).resolve().parent / "data/kamishizu"


def key(row):
    return row["rf"], row["line"]


def compute(data=DATA):
    """Return independently computed K1–K5 values and Table S5 records."""
    obs = read_observations(data / "adjustment.json")
    config = read_json(data / "checks.json")
    fit, diag = solve(obs)
    if not diag["solved"]:
        raise RuntimeError("R3 failed to produce a valid calibration")
    model = fit.model
    cameras = dict(zip(model.rs, map(Camera, fit.camera_parameters)))
    factors = dict(zip(model.rs, fit.camera_factors))
    samples = read_csv(data / "box_tracks.csv")
    tracks = {}
    for clip in dict.fromkeys(row["rf"] for row in samples):
        rows = [row for row in samples if row["rf"] == clip]
        pixels = np.array([[float(row["x_px"]), float(row["y_px"])] for row in rows])
        time = np.array([float(row["t_s"]) for row in rows])
        time -= time.mean()
        weights = time / (time @ time)
        tracks[clip] = pixels, weights

    focus = {}
    for group, index in model.focal_groups.items():
        focal = np.exp(fit.x[index])
        width = focal * np.linalg.norm(fit.factor[index])
        focus[group] = dict(
            focal_px=focal, nominal_sd_px=width, expanded_sd_px=width * fit.scale
        )
    shared = dict(
        height_common_m=fit.x[model.h],
        height_common_nominal_sd_m=np.linalg.norm(fit.factor[model.h]),
        rank=fit.rank,
        df=fit.df,
        residual_count=fit.nres,
        residual_sum_squares=fit.rss,
        n_seeds_same=sum(diag["same_as_selected"]),
        seed_focal_px=fit.model.seed,
    )
    camera_rows = {}
    for clip, cam in cameras.items():
        width = np.linalg.norm(factors[clip], axis=1)
        camera_rows[clip] = dict(
            height_m=cam.values[2],
            nominal_sd_height_m=width[2],
            focal_px=cam.values[6],
            nominal_sd_focal_px=width[6],
        )
    convergence = {
        str(trial.model.seed): int(same)
        for trial, same in zip(diag["trials"], diag["same_as_selected"])
    }

    edge = np.array(config["road_edge_en_m"])
    along = edge[1] - edge[0]
    along /= np.linalg.norm(along)
    across = np.array([-along[1], along[0]])
    lines, values = {}, {}
    for i, ((clip, line), endpoints) in enumerate(zip(model.ll, model.L)):
        water = cameras[clip].water(endpoints)
        length = np.linalg.norm(water[1] - water[0])
        axis = (water[1] - water[0]) / length
        cross = (water - edge[0]) @ across
        values[clip, line] = dict(length_m=fit.values[i], nominal_sd_m=fit.sd[i])
        relative = 100 * fit.sd[i] / length
        lines[clip, line] = dict(
            across_min_m=min(cross),
            across_mid_m=cross.mean(),
            across_max_m=max(cross),
            along_mid_m=(water.mean(0) - edge[0]) @ along,
            angle_to_axis_deg=np.degrees(
                np.arctan2(abs(axis @ across), abs(axis @ along))
            ),
            length_m=length,
            rel_sd_pct=relative,
            meets_10pct=int(relative <= 10),
        )

    known_m = config["plate_length_m"]
    plates, directions = {}, {}
    for clip, raw in config["plate_px"].items():
        cam = cameras[clip]
        points = np.array(raw)
        length, _ = transverse_lengths(cam, points)
        read_gradient = gradient(
            lambda p: transverse_lengths(cam, p.reshape(2, 2))[0], points.ravel()
        )
        cal_gradient = (
            gradient(lambda v: transverse_lengths(Camera(v), points)[0], cam.values)
            / known_m
        )
        sd_read = np.linalg.norm(read_gradient) * config["plate_sd_px"][clip] / known_m
        factor = factors[clip]
        covariance = np.einsum("ij,kj->ik", factor, factor)
        sd_cal = np.sqrt(max(0.0, cal_gradient @ covariance @ cal_gradient))
        directions[clip] = np.einsum("i,ij->j", cal_gradient, factor)
        plates["clip", clip] = plate_row(
            length, length / known_m, sd_read, sd_cal, fit.scale
        )
    for group in sorted(
        {clip["focal_group"] for clip in obs["clips"] if clip["r"] in directions}
    ):
        members = [
            clip["r"]
            for clip in obs["clips"]
            if clip["r"] in directions and clip["focal_group"] == group
        ]
        q = np.mean([plates["clip", clip]["q"] for clip in members])
        sd_read = np.linalg.norm(
            [plates["clip", clip]["q_reading_sd"] for clip in members]
        ) / len(members)
        sd_cal = np.linalg.norm(np.mean([directions[clip] for clip in members], axis=0))
        plates["scene_mean", group] = plate_row(
            q * known_m, q, sd_read, sd_cal, fit.scale
        )

    slopes = {}
    for i, clip in enumerate(model.rs):
        cam = cameras[clip]
        inputs = [
            ("inspection", line, pixels, segment_weights())
            for line, pixels in config["slope_inspection_px"][clip].items()
        ]
        if clip in directions:
            pixels = plate_pixels(cam, np.array(config["plate_px"][clip]))
            inputs.append(("plate", "L_perp", pixels, segment_weights()))
        if clip in tracks:
            inputs.append(("box", "NCC", *tracks[clip]))
        for kind, target, pixels, weights in inputs:
            slopes[clip, kind, target] = registered_slope_bias(
                cam,
                model.uv[i],
                config["slope_baseline_en_m"][clip],
                pixels,
                weights,
                config["slope_pct"],
                config["downhill_azimuth_deg"],
            )

    streaks, speeds = {}, defaultdict(list)
    fields = ("a_distance_m", "a_time_s", "b_distance_m", "b_time_s")
    for row in read_csv(
        data / "streak_readings.csv", ("rf", "line", "streak", *fields)
    ):
        a, t_a, b, t_b = (float(row[field]) for field in fields)
        speed = velocity(a, t_a, b, t_b)
        if key(row) not in lines:
            raise ValueError("Unknown inspection line in streak readings")
        speeds[key(row)].append(speed)
        streaks[(*key(row), row["streak"])] = dict(
            velocity_m_per_s=speed,
            length_m=abs(b - a),
            duration_s=abs(t_b - t_a),
            rel_1frame_pct=100 / (29.97 * abs(t_b - t_a)),
        )
    table_s9 = []
    for (clip, line), row in lines.items():
        group = speeds[clip, line]
        row.update(
            n_streaks=len(group),
            **{
                f"{fn.__name__}_m_per_s": fn(group) if group else ""
                for fn in (min, median, max)
            },
        )
        table_s9.append(
            dict(
                rf=clip,
                line=line,
                **row,
                slope_only_bias_pct=slopes[clip, "inspection", line][
                    "slope_only_bias_pct"
                ],
            )
        )
    return dict(
        focus=focus,
        shared=shared,
        cameras=camera_rows,
        convergence=convergence,
        lengths=values,
        lines=lines,
        plates=plates,
        slopes=slopes,
        streaks=streaks,
        table_s9=table_s9,
    )


def plate_row(length, q, sd_read, sd_cal, scale):
    return dict(
        length_perp_m=length,
        q=q,
        q_reading_sd=sd_read,
        q_calibration_nominal_sd=sd_cal,
        q_calibration_expanded_sd=sd_cal * scale,
        q_combined_nominal_sd=np.hypot(sd_read, sd_cal),
        q_combined_expanded_sd=np.hypot(sd_read, sd_cal * scale),
    )


def regression(result, data=DATA):
    """Compare K1–K5 against the independent saved values."""
    rows = []
    discrete = {
        "rank", "df", "residual_count", "n_seeds_same", "seed_focal_px",
        "meets_10pct", "n_streaks", "same_as_selected",
    }

    def add(case, label, saved, value):
        field = label.rsplit("/", 1)[-1]
        tolerance = 1e-9 if case == "K5" else 1e-6
        rows.append(compare(case, label, saved, value, 0.0 if field in discrete else tolerance))

    reference = read_json(data / "reference_fit.json")
    for field, value in result["shared"].items():
        add("K1", field, reference[field], value)
    for group, record in result["focus"].items():
        for field, value in record.items():
            add(
                "K1",
                f"{group}/{field}",
                reference["focal_by_group"][group][field],
                value,
            )

    for filename, code, records, index in [
        ("reference_camera.csv", "K1", result["cameras"], lambda r: r["rf"]),
        ("reference_lengths.csv", "K2", result["lengths"], key),
        ("reference_lines.csv", "K2", result["lines"], key),
        (
            "reference_k1.csv",
            "K3",
            result["plates"],
            lambda r: (r["scope"], r["rf"] or r["scene"]),
        ),
        (
            "reference_slope_bias.csv",
            "K4",
            result["slopes"],
            lambda r: (r["rf"], r["kind"], r["target"]),
        ),
        (
            "reference_streaks.csv",
            "K5",
            result["streaks"],
            lambda r: (*key(r), r["streak"]),
        ),
    ]:
        saved = read_csv(data / filename)
        if {index(row) for row in saved} != records.keys() or len(saved) != len(
            records
        ):
            raise ValueError(
                f"Archive and calculation disagree on observation IDs: {filename}"
            )
        for record in saved:
            identifier = index(record)
            label = identifier if isinstance(identifier, str) else "/".join(identifier)
            for field, value in records[identifier].items():
                if (
                    code == "K2"
                    and field == "n_streaks"
                    or code == "K2"
                    and field.endswith("_m_per_s")
                ):
                    # Velocity and missing readings belong to K5.
                    add(
                        "K5",
                        f"{label}/{field}",
                        record[field] or "nan",
                        value if value != "" else "nan",
                    )
                else:
                    add(code, f"{label}/{field}", record[field], value)
    for row in read_csv(data / "reference_convergence.csv"):
        seed = row["seed_px"]
        add(
            "K1",
            seed + "/same_as_selected",
            row["same_as_selected"],
            result["convergence"][seed],
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--regression", type=Path, help="write the K1–K5 comparison CSV"
    )
    parser.add_argument(
        "--line-table", "--table-s9", type=Path, help="write the calculated Table S5"
    )
    args = parser.parse_args()
    result = compute()
    rows = regression(result)
    print_summary(rows)
    if args.regression:
        write_csv(args.regression, rows)
    if args.line_table:
        write_csv(args.line_table, result["table_s9"])
    return int(any(row["verdict"] == "FAIL" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
