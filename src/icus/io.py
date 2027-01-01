"""CSV/JSON observation tables and validation for the adjustment API."""

import csv
import json
from pathlib import Path

import numpy as np


def _unique_object(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate JSON object key")
    return values


def _invalid_constant(value):
    raise ValueError("Nonfinite JSON number: " + value)


def read_json(path):
    return json.loads(
        Path(path).read_text(encoding="utf-8-sig"),
        object_pairs_hook=_unique_object,
        parse_constant=_invalid_constant,
    )


def write_json(path, value):
    text = json.dumps(
        value,
        indent=2,
        allow_nan=False,
        default=lambda item: (
            item.tolist() if isinstance(item, (np.ndarray, np.generic)) else item
        ),
    )
    Path(path).write_text(text + "\n", encoding="utf-8")


def read_csv(path, required=()):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        names = reader.fieldnames
        if (
            not names
            or len(set(names)) != len(names)
            or not set(required).issubset(names)
        ):
            raise ValueError(f"Invalid CSV headers in {path}: {names}")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f"Ragged CSV table: {path}")
    return rows


def write_csv(path, rows, fields=None):
    rows = list(rows)
    columns = tuple(rows[0]) if fields is None and rows else tuple(fields or ())
    if not columns or len(columns) != len(set(columns)):
        raise ValueError("Provide distinct CSV column names")
    if any(set(row) != set(columns) for row in rows):
        raise ValueError("CSV rows must have the same columns")
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def numbers(value, shape, field):
    array = np.asarray(value, dtype=float)
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(f"{field} must be finite with shape {shape}")
    return array


def segments(value, field, *, allow_empty=False):
    array = np.asarray(value, dtype=float)
    if allow_empty and array.size == 0:
        return np.empty((0, 2, 2))
    array = numbers(value, (len(array), 2, 2), field)
    if not len(array) or np.any(np.all(array[:, 0] == array[:, 1], axis=1)):
        raise ValueError(f"{field} must contain nondegenerate segments")
    return array


def validate_scene(scene):
    """Validate single-image observations before constructing Eq. (10)."""
    scene = dict(scene, c=numbers(scene["c"], (2,), "c"))
    scene["V"] = segments(scene.get("V", []), "V", allow_empty=True)
    scene["H"] = {
        label: (segments(edges, label), float(tilt))
        for label, (edges, tilt) in scene.get("H", {}).items()
    }
    if any(not np.isfinite(tilt) or tilt < 0 for _, tilt in scene["H"].values()):
        raise ValueError(
            "Group tilt standard deviations must be finite and nonnegative"
        )
    water = scene.get("water", {})
    for label, point in water.items():
        numbers(point, (2,), label)
    if scene.get("base"):
        a, b, length, sd = scene["base"]
        length, sd = numbers(
            [length, sd], (2,), "baseline length and standard deviation"
        )
        if a == b or a not in water or b not in water or length <= 0 or sd < 0:
            raise ValueError("Invalid baseline")
    for label, obj in scene.get("objects", {}).items():
        kind = obj["kind"]
        if kind not in {"s", "c", "horizontal", "width"}:
            raise ValueError(f"Invalid object kind: {kind}")
        numbers(obj["px"], (4 if kind == "c" else 3, 2), label)
        if obj.get("size") is not None and (
            not np.isfinite(obj["size"]) or obj["size"] <= 0
        ):
            raise ValueError(f"Invalid known dimension: {label}")
    return scene


def validate_registered(value):
    """Validate the clip, edge, repeat, baseline and tie dimensions."""
    result = dict(value)
    clips = result["clips"]
    ids = [clip["r"] for clip in clips]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Provide distinct clip identifiers")
    n_edges = n_repeats = 0
    for clip in clips:
        clip_id = clip["r"]
        numbers(clip["pp"], (2,), clip_id + " principal point")
        for key in ("xy", "uv"):
            points = numbers(clip[key], (2, 2), clip_id + "/" + key)
            if np.array_equal(points[0], points[1]):
                raise ValueError(f"Coincident baseline endpoints: {clip_id}/{key}")
        if not np.isfinite(clip["focal_scale"]) or clip["focal_scale"] <= 0:
            raise ValueError("Focal magnification must be positive")
        segments(
            [mark["points"] for mark in clip["V"]],
            clip_id + " vertical",
            allow_empty=True,
        )
        n_edges += len(clip["V"])
        for group, (tilt, marks) in clip["H"].items():
            segments([mark["points"] for mark in marks], group)
            if not np.isfinite(tilt) or tilt <= 0:
                raise ValueError("Registered horizontal-group tilt SD must be positive")
            n_edges += len(marks)
        for label, line in clip["lines"].items():
            segments([line], label)
        for obj in clip["obj"]:
            numbers(obj["points"], (3, 2), obj["id"])
            if obj["kind"] != "s":
                raise ValueError(
                    "Registered repeats require vertical segment observations"
                )
        n_repeats += len(clip["obj"])
    segments(result["edge_px"], "adopted structure lines")
    numbers(result["edge_px"], (n_edges, 2, 2), "edge_px")
    numbers(result["baseline_px"], (len(clips), 2, 2), "baseline_px")
    repeats = result["repeat_px"]
    if n_repeats or len(repeats):
        numbers(repeats, (n_repeats, 3, 2), "repeat_px")
    edge_sd = numbers(result["edge_sd_px"], (n_edges,), "edge_sd_px")
    shift_sd = numbers(result["shift_sd_m"], (3,), "shift_sd_m")
    map_sd = numbers(result["map_sd_m"], (), "map_sd_m")
    if np.any(edge_sd <= 0) or np.any(shift_sd <= 0) or map_sd <= 0:
        raise ValueError("Observation standard deviations must be positive")
    crop = result.get("vertical_principal_point_clip")
    if crop is not None:
        sd = numbers(result["vertical_principal_point_sd_px"], (), "principal point SD")
        if crop not in ids or sd <= 0:
            raise ValueError("Invalid vertical principal-point observation")
    for pair in result["pairs"]:
        w, p = pair["wide"], pair["portrait"]
        matrix = numbers(pair["matrix"], (3, 3), "pair matrix")
        numbers(pair["x_ends_px"], (2,), "pair x coordinates")
        sd = numbers(
            [pair["position_sd_m"], pair["horizon_sd_px"]], (2,), "pair weights"
        )
        if (
            w not in ids
            or p not in ids
            or w == p
            or np.linalg.matrix_rank(matrix) < 3
            or np.any(sd <= 0)
        ):
            raise ValueError("Invalid clip pair")
    return result


def read_observations(path):
    """Read and validate a JSON observation table."""
    value = read_json(path)
    if "clips" in value:
        validate_registered(value)
    else:
        validate_scene(value)
    return value


def write_observations(path, value):
    """Validate and serialize a JSON observation table, preserving row order."""
    if "clips" in value:
        validate_registered(value)
    else:
        validate_scene(value)
    write_json(path, value)
