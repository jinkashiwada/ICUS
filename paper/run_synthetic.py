"""Replay the 1 px virtual street blocks from the published synthetic-street design."""

import argparse
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from platform import python_version

import numpy as np
import scipy

from icus.adjust import solve
from icus.camera import ground
from icus.io import read_csv, read_json, write_csv
from icus.uncertainty import accept, propagate

if __package__:
    from .regression import compare, print_summary
else:
    from regression import compare, print_summary

DATA = Path(__file__).resolve().parent / "data/synthetic"
REFERENCE_VERSIONS = ("3.9.6", "2.0.2", "1.13.1")


def project(camera, xyz):
    """Project street points (metres) to (u, v) pixels using the saved camera."""
    local = (np.asarray(xyz) - camera["C"]) @ np.asarray(camera["R"]).T
    pixel = local @ np.asarray(camera["K"]).T
    return pixel[..., :2] / pixel[..., 2:3]


class Street:
    def __init__(self, design, view):
        self.seed = design["seed"]
        self.index = list(design["views"]).index(view)
        self.view = design["views"][view]
        camera = self.view["camera"]
        grid = [cell for cell in design["grid"] if view in cell["visible_views"]]
        self.target = project(camera, [cell["xyz"] for cell in grid]).reshape(-1, 2, 2)
        self.common = np.repeat([len(cell["visible_views"]) == 4 for cell in grid], 2)
        self.center = np.asarray(camera["K"])[:2, 2]
        self.lines = {line["id"]: line for line in self.view["lines"]}
        endpoints = {}
        for name, line in self.lines.items():
            ref = self.lines[line.get("noise_key", name)]
            endpoints[name] = [tuple(np.round(point, 9)) for point in ref["uv"]]
        locations = sorted(
            {point for segment in endpoints.values() for point in segment}
        )
        index = {point: i for i, point in enumerate(locations)}
        self.noise_index = {
            name: [index[p] for p in pair] for name, pair in endpoints.items()
        }
        self.n_endpoints = len(index)
        self.specs = {(row["h"], row["v"]): row["groups"] for row in self.view["specs"]}

    @lru_cache(maxsize=400)
    def noise(self, repeat):
        point_seed, edge_seed, _ = np.random.SeedSequence(
            [self.seed, self.index, repeat]
        ).spawn(3)
        point_noise = np.random.default_rng(point_seed).normal(
            size=(len(self.view["points"]), 2)
        )
        return (
            dict(zip(sorted(self.view["points"]), point_noise)),
            np.random.default_rng(edge_seed).normal(size=(self.n_endpoints, 2)),
        )

    def scene(self, horizontal, vertical, repeat, sigma, baseline):
        groups = self.specs[horizontal, vertical]
        vertical_ids = self.view["vertical"][vertical]
        ids = vertical_ids + sum(groups, [])
        tags = np.repeat(
            np.arange(len(groups) + 1), [len(vertical_ids)] + [len(g) for g in groups]
        )
        point_noise, edge_noise = self.noise(repeat)
        coords = np.array([self.lines[name]["uv"] for name in ids])
        pixels = coords + sigma * edge_noise[[self.noise_index[name] for name in ids]]
        base = self.view["baselines"][baseline]
        names = base["point_ids"]
        ideal = np.array([self.view["points"][name]["uv"] for name in names])
        observed = ideal + sigma * np.array([point_noise[name] for name in names])
        return dict(
            c=self.center,
            V=pixels[tags == 0],
            H={f"H{k}": (pixels[tags == k + 1], 0.5) for k in range(len(groups))},
            base=(*names, base["length_m"], 0.0),
            water=dict(zip(names, observed)),
        )


def compute(condition, street, repeat):
    sigma = float(condition["sigma_px"])
    name = condition["horizontal"]
    scene = street.scene(
        name, condition["vertical"], repeat, sigma, condition["baseline"]
    )
    fit, diagnosis = solve(scene, standard_deviations={"S": sigma, "W": sigma})
    length = np.full(len(street.target), np.nan)
    sd = np.full_like(length, np.nan)
    if diagnosis["solved"]:
        if name == "HX":
            points = ground(fit.x, street.center, street.target)
            length = np.linalg.norm(points[:, 1] - points[:, 0], axis=-1)
        else:
            fitted, widths = propagate(fit.x, street.center, street.target, fit.C)
            length = fitted[3:]
            sd = np.where(np.isfinite(length), widths[3:], np.nan)
    relative = sd / length
    good = dict(
        interior=diagnosis["solved"],
        full_rank=diagnosis["solved"],
        distinct_solution=not diagnosis["multi"],
        group_p=diagnosis["pmin"],
    )
    pass_5 = accept(length, sd, relative_limit=0.05, **good)
    pass_10 = accept(length, sd, relative_limit=0.10, **good)
    return dict(
        length_m=length,
        error_m=length - 1.0,
        sd_m=sd,
        relative_sd=relative,
        accept_5pct=pass_5,
        accept_10pct=pass_10,
        solved=diagnosis["solved"],
        success=bool(np.all(np.abs(length[street.common] - 1.0) <= 0.1 + 1e-12)),
        multi=diagnosis["multi"],
        pmin=diagnosis["pmin"],
    )


def replay(data=DATA, *, view=None, horizontal=None, vertical=None, repeats=5):
    """Return computed trials indexed by the archived condition and repeat."""
    design = read_json(data / "design.json")
    conditions = [
        c
        for c in read_csv(data / "conditions.csv")
        if (view is None or c["view"] == view)
        and (horizontal is None or c["horizontal"] == horizontal)
        and (vertical is None or c["vertical"] == vertical)
    ]
    if not conditions or not 1 <= repeats <= 100:
        raise ValueError("Select at least one archived condition and 1–100 repeats")
    streets = {
        name: Street(design, name)
        for name in dict.fromkeys(c["view"] for c in conditions)
    }
    return {
        (c["file"], repeat): compute(c, streets[c["view"]], repeat)
        for c in conditions
        for repeat in range(1, repeats + 1)
    }


def regression(result, data=DATA):
    """Compare every archived segment and the adoption flags for each replayed trial."""
    versions = (python_version(), np.__version__, scipy.__version__)
    # Use the public replay tolerance for numerical differences across builds.
    tolerance = 1e-9 if versions == REFERENCE_VERSIONS else 1e-5
    rows = []
    counts = defaultdict(int)
    seen = set()
    fields = {
        "length_m": tolerance,
        "error_m": tolerance,
        "sd_m": tolerance,
        "relative_sd": tolerance,
        "accept_5pct": 0.0,
        "accept_10pct": 0.0,
    }
    fit_fields = {"solved": 0.0, "multi": 0.0, "pmin": tolerance}
    for record in read_csv(data / "reference.csv"):
        condition, repeat, segment = (
            record["condition"],
            int(record["repeat"]),
            int(record["segment"]),
        )
        name = condition, repeat
        if name not in result:
            continue
        trial = result[name]
        counts[name] += 1
        label = f"{condition}/{repeat}/{segment}"
        for field, rtol in fields.items():
            rows.append(
                compare(
                    "V1", f"{label}/{field}", record[field], trial[field][segment], rtol
                )
            )
        if name not in seen:
            seen.add(name)
            for field, rtol in fit_fields.items():
                rows.append(
                    compare(
                        "V1",
                        f"{condition}/{repeat}/{field}",
                        record[field],
                        trial[field],
                        rtol,
                    )
                )
    for name, trial in result.items():
        if counts[name] != len(trial["length_m"]):
            raise ValueError(f"Missing saved segments for {name}")
    return rows


def compare_condition_counts(result, data=DATA):
    """Compare complete 100-trial blocks with the saved aggregates."""
    by_condition = defaultdict(list)
    for (name, repeat), trial in result.items():
        by_condition[name].append(trial)
    references = {
        (row["view"], row["set"], int(row["n_vertical"])): row
        for row in read_csv(data / "reference_conditions.csv")
    }
    rows = []
    for condition in read_csv(data / "conditions.csv"):
        name = condition["file"]
        if name not in by_condition:
            continue
        trials = by_condition[name]
        vertical_count = {"V2": 2, "V6": 6, "Vall": 24}[condition["vertical"]]
        reference = references[
            condition["view"], condition["horizontal"], vertical_count
        ]
        estimates = dict(
            n_trials=len(trials),
            n_valid=sum(trial["solved"] for trial in trials),
            n_success=sum(trial["success"] for trial in trials),
        )
        for field, estimate in estimates.items():
            rows.append(
                compare("V1", f"{name}/{field}", reference[field], estimate, 0.0)
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full-check",
        action="store_true",
        help="all saved conditions and first five trials",
    )
    parser.add_argument("--view", choices=("main", "across", "forward", "high_oblique"))
    parser.add_argument(
        "--horizontal", choices=tuple(f"H{i}" for i in range(1, 8)) + ("HX",)
    )
    parser.add_argument("--vertical", choices=("V2", "V6", "Vall"))
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--regression", type=Path)
    args = parser.parse_args()
    full = args.full_check or args.view or args.horizontal or args.vertical
    result = replay(
        view=args.view if full else "main",
        horizontal=args.horizontal if full else "H7",
        vertical=args.vertical if full else "V6",
        repeats=args.repeats,
    )
    if args.repeats > 5:
        print(
            f"Calculated {len(result)} trials. Comparing the first five repeats with the archive."
        )
    rows = regression({name: trial for name, trial in result.items() if name[1] <= 5})
    if args.repeats == 100:
        rows.extend(compare_condition_counts(result))
    print_summary(rows)
    if args.regression:
        write_csv(args.regression, rows)
    return int(any(row["verdict"] == "FAIL" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
