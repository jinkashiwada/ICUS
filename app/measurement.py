"""Adapt v2 project observations to the paper's single-image model."""

from collections import defaultdict

import numpy as np
from scipy.ndimage import map_coordinates

from icus.adjust import solve
from icus.camera import Camera, horizon, plane_matrix
from icus.io import numbers
from icus.sti import sample_line, velocity
from icus.uncertainty import accept, propagate
from sti_contrast import contrast_lut

MIN_PX = 2
MAX_STI_SAMPLES = 12_000_000


def endpoints(values, media, label):
    points = numbers(values, (2, 2), label)
    if np.any((points < 0) | (points > [media.width - 1, media.height - 1])):
        raise ValueError(f"{label} must lie inside the reference frame.")
    if np.linalg.norm(points[1] - points[0]) < MIN_PX:
        raise ValueError(f"{label} must span at least {MIN_PX} px.")
    return points


def interval(project, media):
    start, end = project["start"], project["end"]
    if type(start) is not int or type(end) is not int or not 0 <= start <= end < len(media.times):
        raise ValueError("Set a valid inclusive frame range.")
    return start, end


def observations(project, media):
    water = project["water"]
    options = water["options"]
    center = [options.get("cx"), options.get("cy")]
    center = [default if number is None else number for number, default in
              zip(center, [(media.width - 1) / 2, (media.height - 1) / 2])]
    center = numbers(center, (2,), "principal point").tolist()
    prior = water.get("result") or {}
    baseline = (prior.get("calibration_input") or {}).get("baseline") or {}
    pair = (list(project.get("pointPair") or baseline.get("ids") or []) + [None, None])[:2]
    ids = [options.get("baselineA") or pair[0], options.get("baselineB") or pair[1]]
    lookup = {p["id"]: p for p in project["points"]}
    if ids[0] == ids[1] or any(key not in lookup for key in ids):
        raise ValueError("Select two distinct baseline points.")
    base = endpoints([lookup[key]["xy"] for key in ids], media, "Baseline")
    length = float(options.get("baselineLengthM") or baseline.get("length") or 0)
    length_sd = float(options.get("baselineSdM", 0.02))
    pixel_sd = float(options.get("readingSdPx", 1))
    tilt_sd = float(options.get("tiltSdDeg", 0.5))
    if not np.isfinite([length, length_sd, pixel_sd, tilt_sd]).all() or min(length, length_sd, pixel_sd) <= 0 or tilt_sd < 0:
        raise ValueError("Enter a positive baseline length and reading uncertainties, with group tilt SD at least zero.")
    vertical, groups = [], defaultdict(list)
    for mark in water["marks"]:
        if mark.get("kind") not in ("edge", "upper") or mark.get("enabled") is False or mark.get("usage", "calibration") != "calibration":
            continue
        role = mark.get("role")
        if role == "vertical":
            vertical.append(endpoints(mark["points"], media, "Vertical edge").tolist())
        elif role == "horizontal" and mark.get("parallel") is True:
            group = mark.get("horizontal_group") or mark.get("direction_group_id") or mark.get("group") or "Wall 1"
            groups[group].append(endpoints(mark["points"], media, "Horizontal edge").tolist())
    if len(vertical) < 2 or not any(len(edges) >= 2 for edges in groups.values()):
        raise ValueError("Draw at least two vertical edges and two parallel horizontal edges on the same wall face (in one group).")
    if len(vertical) + sum(map(len, groups.values())) > 100:
        raise ValueError("Use up to 100 structural edges in one adjustment.")
    # Reserve model keys V and base and avoid prefix collisions in group tests.
    horizontal = {f"H{i}": (edges, tilt_sd) for i, edges in enumerate(groups.values(), 1)}
    scene = dict(c=center, V=vertical, H=horizontal, water=dict(zip(("A", "B"), base.tolist())),
                 base=["A", "B", length, length_sd])
    names = {f"Horizontal {i}": name for i, name in enumerate(groups, 1)}
    return scene, dict(S=pixel_sd, O=pixel_sd, W=pixel_sd, M=length_sd), ids, names


def calibrate(project, media):
    scene, weights, ids, names = observations(project, media)
    start, end = interval(project, media)
    fit, diagnostic = solve(scene, standard_deviations=weights)
    if not diagnostic["solved"]:
        raise ValueError(f"No converged, interior, full-rank solution ({diagnostic['fit_failure']}). Review the edges and baseline.")
    camera = Camera.from_single_fit(fit.x, scene["c"])
    matrix = plane_matrix(camera, np.zeros(2), np.eye(2))
    # Use the legacy H convention: image to water, positive denominator on the water side.
    inverse = np.linalg.inv(matrix)
    inverse *= camera.values[2]
    line = horizon(camera.values[6], camera.values[7:], camera.rotation)
    values, sd = propagate(fit.x, scene["c"], [], fit.C)
    stage = dict(interior=True, full_rank=True, distinct_solution=not diagnostic["multi"],
                 group_p=float(diagnostic["pmin"]))
    groups = {label: float(diagnostic[f"p_{key}"]) for label, key in zip(names, scene["H"])}
    groups.update(Vertical=float(diagnostic["p_V"]), Baseline=float(diagnostic["p_base"]))
    first, second = scene["base"][:2]
    base = dict(ids=ids, xy=[scene["water"][first], scene["water"][second]], length=scene["base"][2])
    result = dict(H=inverse.tolist(), Hinv=matrix.tolist(), horizon=line.tolist(),
                  status="metric", range=[start, end], stale=False,
                  focal=float(values[0]), height=float(values[2]), focalSdPx=float(sd[0]), heightSdM=float(sd[2]),
                  calibration_input=dict(baseline=base, camera=dict(cx=scene["c"][0], cy=scene["c"][1])),
                  icus=dict(theta=fit.x[:8].tolist(), center=scene["c"], covariance=fit.C[:8, :8].tolist(),
                            camera=camera.values.tolist(), conditions=stage, groupP=groups, groupNames=names,
                            observations=scene, weights=weights))
    return dict(result=result, lines=line_results(project, media, result))


def line_results(project, media, result):
    rows = {}
    if not result or result.get("stale") or not result.get("icus"):
        return rows
    numbers_, positions = [], []
    for line in project["lines"]:
        try:
            positions.append(endpoints([line["a"], line["b"]], media, "Inspection line"))
        except ValueError:
            rows[line["id"]] = dict(decision="Invalid endpoints", accept5=False, accept10=False)
        else:
            numbers_.append(line["id"])
    fit = result["icus"]
    if not positions:
        return rows
    values, deviations = propagate(np.asarray(fit["theta"]), np.asarray(fit["center"]),
                                   np.asarray(positions), np.asarray(fit["covariance"]))
    for key, length, sd in zip(numbers_, values[3:], deviations[3:]):
        if not np.isfinite([length, sd]).all() or length <= 0:
            rows[key] = dict(decision="No water-plane intersection", accept5=False, accept10=False)
            continue
        flags = fit["conditions"]
        passes5 = bool(accept(length, sd, **flags))
        passes10 = bool(accept(length, sd, **flags, relative_limit=0.1))
        rows[key] = dict(lengthM=float(length), sdM=float(sd), relativeSd=float(sd / length),
                         accept5=passes5, accept10=passes10, conditions=flags,
                         decision="Pass 5%" if passes5 else "Pass 10%" if passes10 else "Fail")
    return rows


def sample_sti(media, project, line, result):
    """Adapt v2 exact-frame, bilinear STI sampling to the library water map."""
    start, end = interval(project, media)
    if media.kind != "video" or start == end:
        raise ValueError("Space–time images require at least two video frames.")
    if not result or result.get("stale") or not result.get("icus"):
        raise ValueError("Run the single-image calibration first.")
    if start < result["range"][0] or end > result["range"][1]:
        raise ValueError("Recalibrate for the selected frame range.")
    points = endpoints([line["a"], line["b"]], media, "Inspection line")
    camera = Camera(np.asarray(result["icus"]["camera"]))
    mapped = camera.water(points)
    length = np.linalg.norm(mapped[1] - mapped[0])
    if not np.isfinite(length) or length <= 0:
        raise ValueError("Both endpoints must intersect the forward water plane.")
    count = end - start + 1
    if count > 10_000:
        raise ValueError("Choose a range of up to 10,000 frames.")
    columns = min(2400, MAX_STI_SAMPLES // count, max(32, int(np.ceil(np.linalg.norm(points[1] - points[0]))) + 1))
    # One ULP below length / (columns - 1) keeps the second endpoint within the segment.
    spacing = np.nextafter(length / (columns - 1), 0)
    distance, coordinates = sample_line(camera, points, spacing)
    coordinates = np.clip(coordinates, [0, 0], [media.width - 1, media.height - 1])
    pixels = np.empty((count, len(distance)), dtype=np.uint8)
    seen = 0
    for index, image in media.gray_frames(start, end):
        pixels[index - start] = map_coordinates(image, coordinates[:, ::-1].T, order=1, mode="nearest")
        seen += 1
    if seen != count:
        raise ValueError("Could not decode the full requested frame range.")
    lut = contrast_lut(pixels, np.ones_like(pixels))
    image_distance = np.linalg.norm(coordinates - points[0], axis=1)
    return dict(times=media.times[start:end + 1], distanceM=distance.tolist(), imageDistancePx=image_distance.tolist(),
                width=len(distance), height=count, pixels=pixels, contrast=lut)


def read_streaks(sti, readings):
    distances = sti["distanceM"]
    pixels = sti["imageDistancePx"]
    times = sti["times"]
    rows = []
    for item in readings:
        def endpoint(value):
            column, row = numbers(value, (2,), "streak endpoint")
            if not (0 <= column <= len(distances) - 1 and 0 <= row <= len(times) - 1):
                raise ValueError("A streak endpoint lies outside the space–time image.")
            return dict(col=float(column), row=float(row),
                        distanceM=float(np.interp(column, np.arange(len(distances)), distances)),
                        px=float(np.interp(column, np.arange(len(pixels)), pixels)),
                        time=float(np.interp(row, np.arange(len(times)), times)))
        a, b = sorted((endpoint(item["a"]), endpoint(item["b"])), key=lambda p: p["time"])
        speed = velocity(a["distanceM"], a["time"], b["distanceM"], b["time"])
        rows.append(dict(a=a, b=b, velocity=speed))
    return rows
