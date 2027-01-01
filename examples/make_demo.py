"""Render the bundled synthetic street (guardrail not drawn) as a silent README animation.

ICUS estimates focal length, depression and roll from the marked image
segments, then height from the marked waterline baseline. The inspection
line is measured on the estimated horizontal plane and shown with the
standard deviation predicted for the example's reading uncertainties.

The street mesh supplies the buildings, their edge locations, the water
elevation, and the camera's horizontal position and yaw for the 3-D
illustration. Neither the design camera's focal length, depression, roll
or height nor the design length enters the calibration.

From the checkout, run: PYTHONPATH=src python -B examples/make_demo.py
This uses the ICUS dependencies and Pillow (10.1 or newer).
"""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
from PIL import GifImagePlugin, Image, ImageChops, ImageDraw, ImageFont

from icus.adjust import solve
from icus.camera import Camera, baseline_height, closed_start, horizon, horizon_y, water_length
from icus.uncertainty import propagate
from render_street import NEAR, clip_near, paint_triangle


HERE = Path(__file__).resolve().parent
SIZE = (800, 450)
HEADER_HEIGHT = 50
FRAME_SIZE = (SIZE[0], SIZE[1] + HEADER_HEIGHT)
SCALE = 2
RASTER = tuple(side * SCALE for side in SIZE)
FPS = 10
FRAME_COUNT = 150
VERTICAL = "#FF4438"
HORIZONTAL = ("#6DE447", "#FFA556", "#C68DF3")
BASELINE = "#FFEC39"
GRID = "#EDD9FF"
GRID_OUTLINE = "#73628D"
INK = "#273747"
PALETTE_ACCENTS = (VERTICAL, *HORIZONTAL, BASELINE, GRID, GRID_OUTLINE, INK)
SCENE_COLORS = 96
HEADER_COLORS = 256 - SCENE_COLORS - len(PALETTE_ACCENTS)
SKY = (242, 247, 249)
WATER = (169, 204, 219)
PLANE_DISTANCE = 2.85
HEIGHT_COLOR = "#276A85"
FRUSTUM_COLOR = "#17637C"
HORIZON_COLOR = INK
CAPTION_TOP = 407
HORIZON_START = 4.5
STRUCTURAL_LABEL_FADE = 0.4
OVERVIEW_START = 7.2
SCALE_START = 9.1
RETURN_START = 11.0
STRUCTURAL_LABEL_POSITIONS = ((100, 237), (457, 177), (265, 190), (673, 223))


def load_json(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Calibration:
    camera: Camera
    baseline_px: np.ndarray
    baseline_m: float
    inspection_px: np.ndarray
    inspection_m: float
    inspection_sd_m: float
    marks: list
    groups: tuple


def calibrate(project):
    """Run ICUS Eqs. 4–7 in two stages on the bundled image observations."""
    water = project["water"]
    options = water["options"]
    marks = [mark for mark in water["marks"] if mark["enabled"]]
    groups = tuple(dict.fromkeys(mark["horizontal_group"] for mark in marks
                                 if mark["role"] == "horizontal"))
    center = (np.array([project["video"][axis] for axis in ("width", "height")]) - 1) / 2
    vertical = [mark["points"] for mark in marks if mark["role"] == "vertical"]
    horizontal = {
        f"H{i}": ([mark["points"] for mark in marks if mark.get("horizontal_group") == name],
                  options["tiltSdDeg"])
        for i, name in enumerate(groups, 1)
    }
    theta, reason, _, _ = closed_start({"c": center, "V": vertical, "H": horizontal})
    if theta is None:
        raise ValueError(f"Structural calibration failed: {reason}")
    theta = np.r_[theta, np.zeros(4)]
    points = {point["id"]: point["xy"] for point in project["points"]}
    base = np.array([points[options["baselineA"]], points[options["baselineB"]]])
    length = options["baselineLengthM"]
    theta[3] = np.log(baseline_height(theta, center, base, length))
    camera = Camera.from_single_fit(theta, center)
    line = project["lines"][0]
    inspection = np.array([line["a"], line["b"]])
    reading_sd, baseline_sd = options["readingSdPx"], options["baselineSdM"]
    # The workspace uses the joint fit's covariance and holds the inspection
    # endpoints fixed in the length propagation. The animation's two-stage
    # geometry above is separate from this covariance calculation.
    observations = dict(c=center, V=vertical, H=horizontal,
                        water=dict(zip(("A", "B"), base)),
                        base=["A", "B", length, baseline_sd])
    fit, diagnostic = solve(observations, standard_deviations=dict(
        S=reading_sd, O=reading_sd, W=reading_sd, M=baseline_sd))
    if not diagnostic["solved"]:
        raise ValueError(f"Uncertainty fit failed: {diagnostic['fit_failure']}")
    _, deviations = propagate(fit.x[:8], center, inspection[None], fit.C[:8, :8])
    return Calibration(camera, base, length, inspection, water_length(camera, inspection),
                       deviations[3], marks, groups)


def unit(vector):
    return vector / np.linalg.norm(vector)


def smooth(value):
    value = np.clip(value, 0.0, 1.0)
    return value * value * (3 - 2 * value)


def mix(first, second, fraction):
    return first + (second - first) * fraction


@dataclass(frozen=True)
class View:
    k: np.ndarray
    rotation: np.ndarray
    center: np.ndarray

    def local(self, world):
        return (world - self.center) @ self.rotation.T

    def project_local(self, camera_points):
        image = camera_points @ self.k.T
        return image[..., :2] / image[..., 2:]

    def project(self, world):
        return self.project_local(self.local(world))


def look_at(center, target, focal, horizontal_offset_px=0):
    forward = unit(target - center)
    right = unit(np.cross(forward, [0.0, 0.0, 1.0]))
    down = np.cross(forward, right)
    k = np.array([[focal, 0, (RASTER[0] - 1) / 2 + horizontal_offset_px * SCALE],
                  [0, focal, (RASTER[1] - 1) / 2], [0, 0, 1]])
    return View(k, np.array([right, down, forward]), center)


def move_view(start, end, control, fraction):
    if fraction == 0:
        return start
    if fraction == 1:
        return end
    forward = unit(mix(start.rotation[2], end.rotation[2], fraction))
    right = mix(start.rotation[0], end.rotation[0], fraction)
    right = unit(right - (right @ forward) * forward)
    rotation = np.array([right, np.cross(forward, right), forward])
    center = mix(mix(start.center, control, fraction), mix(control, end.center, fraction), fraction)
    return View(mix(start.k, end.k, fraction), rotation, center)


def world_camera(calibration, scene):
    # The level horizontal component of the scene's forward axis only gives yaw.
    forward_x, forward_y = scene["camera"]["R"][2][:2]
    values = calibration.camera.values.copy()
    values[:2] = scene["camera"]["C"][:2]
    values[3] = np.arctan2(forward_x, forward_y)
    return Camera(values)


def with_height(camera, height):
    values = camera.values.copy()
    values[2] = height
    return Camera(values)


def image_view(camera, project, water_z):
    f, cx, cy = camera.values[6:]
    width, height = (project["video"][axis] for axis in ("width", "height"))
    k = np.array([[f, 0, cx + 0.5], [0, f, cy + 0.5], [0, 0, 1.0]])
    k[:2] *= (np.array(RASTER) / [width, height])[:, None]
    k[:2, 2] -= 0.5
    return View(k, camera.rotation, camera.values[:3] + [0, 0, water_z])


def on_water(camera, pixels, water_z):
    xy = camera.water(pixels)
    return np.column_stack((xy, np.full(len(xy), water_z)))


def rays(camera, pixels):
    f, cx, cy = camera.values[6:]
    uv = (np.asarray(pixels) - [cx, cy]) / f
    return np.column_stack((uv, np.ones(len(uv)))) @ camera.rotation


def mark_geometry(mark, solids, camera, water_z):
    """Place the annotated portions on the known walls or pole in the mesh."""
    solid_name = mark["id"].split(".")[0]
    solid = solids[solid_name]
    origin = camera.values[:3] + [0, 0, water_z]
    directions = rays(camera, mark["points"])
    if "cylinder" in solid:
        pole = solid["cylinder"]
        xy = np.asarray(pole["center_xy"])
        # A tangent ray traces a fixed generator of the vertical cylinder.
        steps = ((xy - origin[:2]) @ directions[:, :2].T) / np.sum(directions[:, :2] ** 2, axis=1)
        points = origin + steps[:, None] * directions
        offset = unit(points[:, :2].mean(axis=0) - xy) * pole["radius_m"]
        points[:, :2] = xy + offset
        return points

    corners = np.array(solid["vertices"])[::2, :2]
    if mark["role"] == "vertical":
        # Identify the corner whose vertical line fits the two marked rays.
        directions_xy = directions[:, :2]
        normals = directions_xy[:, ::-1] * [-1, 1]
        corner = corners[np.argmin(np.linalg.norm((corners - origin[:2]) @ normals.T, axis=1))]
        steps = ((corner - origin[:2]) @ directions_xy.T) / np.sum(directions_xy ** 2, axis=1)
        points = origin + steps[:, None] * directions
        points[:, :2] = corner
        return points

    # Intersect the marked rays with the four facade planes. On the matching
    # facade both intersections lie between the corners at the same height.
    candidates = []
    for i, j in ((0, 1), (0, 2), (1, 3), (2, 3)):
        start, end = corners[[i, j]]
        edge = end - start
        normal = unit(edge[::-1] * [-1, 1])
        steps = ((start - origin[:2]) @ normal) / (directions[:, :2] @ normal)
        points = origin + steps[:, None] * directions
        along = ((points[:, :2] - start) @ edge) / (edge @ edge)
        if np.all((steps > 0) & (along >= -0.02) & (along <= 1.02)):
            candidates.append(points)
    return min(candidates, key=lambda points: abs(points[1, 2] - points[0, 2]))


def mesh(scene):
    """Give the published street geometry a flat, restrained palette."""
    triangles, outlines = [], []
    for obj in scene["solids"]:
        key = obj["id"]
        if key.startswith(("rail_", "post_")):
            continue
        if "cylinder" in obj:
            pole = obj["cylinder"]
            angles = np.linspace(0, 2 * np.pi, 17)
            xy = pole["center_xy"] + pole["radius_m"] * np.column_stack((np.cos(angles), np.sin(angles)))
            lower = np.column_stack((xy, np.full(len(xy), pole["z_min_m"])))
            upper = np.column_stack((xy, np.full(len(xy), pole["z_max_m"])))
            for a, b, c, d in zip(lower[:-1], lower[1:], upper[1:], upper[:-1]):
                triangles.extend((key, face, (139, 151, 158))
                                 for face in (np.array([a, b, c]), np.array([a, c, d])))
            continue
        vertices = np.array(obj["vertices"])
        edges = {}
        for i, j, k in obj["triangles"]:
            face = vertices[[i, j, k]]
            normal = unit(np.cross(face[1] - face[0], face[2] - face[0]))
            tone = 234 if abs(normal[2]) > 0.85 else (218 if abs(normal[0]) > 0.68 else 225)
            if "roof" in key:
                tone -= 30
            elif key.startswith(("wire", "arm")):
                tone -= 68
            triangles.append((key, face, (tone - 2, tone, tone + 3)))
            for a, b in ((i, j), (j, k), (k, i)):
                edges.setdefault(tuple(sorted((a, b))), []).append(normal)
        for ends, adjacent in edges.items():
            if len(adjacent) == 1 or abs(adjacent[0] @ adjacent[1]) < 0.98:
                outlines.append((key, vertices[list(ends)]))
    for index, panel in enumerate(scene["panels"]):
        vertices = np.array(panel["vertices"])
        side = "W" if vertices[:, 0].mean() < 0 else "E"
        triangles.extend((f"{side}.panel_{index}", face, (161, 178, 188))
                         for face in (vertices[[0, 1, 2]], vertices[[0, 2, 3]]))
    return triangles, outlines


def camera_side(key):
    return key.startswith(("W", "step_")) or key == "landing"


def cutaway(geometry, street):
    """Replace camera-side buildings with their water-level footprints."""
    faces, edges = geometry
    outlines = [(key, edge) for key, edge in edges if not camera_side(key)]
    for obj in street["solids"]:
        key = obj["id"]
        if key in ("W0", "W1", "W2", "W3", "landing"):
            corners = np.array(obj["vertices"])[[0, 2, 6, 4, 0]]
            corners[:, 2] = street["water_z_m"]
            outlines.extend((key, (a, b)) for a, b in zip(corners, corners[1:]))
    return [(key, face, color) for key, face, color in faces if not camera_side(key)], outlines


def depth_line(image, depth, view, start, end, color, width, tolerance):
    line = view.local(np.array([start, end]))
    # Clip the 3-D segment to positive camera depth before projection.
    if max(line[:, 2]) < NEAR:
        return
    for i, j in ((0, 1), (1, 0)):
        if line[i, 2] < NEAR:
            line[i] += (line[j] - line[i]) * ((NEAR - line[i, 2]) / (line[j, 2] - line[i, 2]))
    a, b = view.project_local(line)
    delta = b - a
    lo, hi = 0.0, 1.0
    for axis, size in enumerate(RASTER):
        if abs(delta[axis]) < 1e-9:
            if not 0 <= a[axis] < size:
                return
            continue
        near, far = sorted(((-width - a[axis]) / delta[axis],
                            (size + width - a[axis]) / delta[axis]))
        lo, hi = max(lo, near), min(hi, far)
    if hi < lo:
        return
    amount = max(2, int(np.max(np.abs(delta)) * (hi - lo) * 1.4) + 1)
    t = np.linspace(lo, hi, amount)
    xy = np.rint(a + t[:, None] * delta).astype(int)
    z = 1 / ((1 - t) / line[0, 2] + t / line[1, 2])
    for dy in range(-width, width + 1):
        for dx in range(-width, width + 1):
            if dx * dx + dy * dy > width * width + 0.2:
                continue
            x, y = xy.T + np.array([[dx], [dy]])
            inside = (x >= 0) & (y >= 0) & (x < RASTER[0]) & (y < RASTER[1])
            x, y = x[inside], y[inside]
            visible = z[inside] <= depth[y, x] + tolerance + 0.009 * z[inside]
            image[y[visible], x[visible]] = color


def render_street(view, geometry, water_z, face_colors=None):
    x = (np.arange(RASTER[0]) - view.k[0, 2]) / view.k[0, 0]
    y = (np.arange(RASTER[1]) - view.k[1, 2]) / view.k[1, 1]
    ray_z = x[None, :] * view.rotation[0, 2] + y[:, None] * view.rotation[1, 2] + view.rotation[2, 2]
    depth = np.full(ray_z.shape, np.inf)
    wet = ray_z < -1e-10
    np.divide(water_z - view.center[2], ray_z, out=depth, where=wet)
    image = np.empty((*ray_z.shape, 3), dtype=np.uint8)
    image[:] = SKY
    image[wet] = WATER
    # A low-contrast strip makes the inundated road legible from above.
    ray_x = x[None, :] * view.rotation[0, 0] + y[:, None] * view.rotation[1, 0] + view.rotation[2, 0]
    world_x = view.center[0] + np.where(wet, depth, 0.0) * ray_x
    image[wet & (abs(world_x) < 3.0)] = (154, 192, 210)
    if face_colors is not None:
        image[:] = 0
    for key, vertices, color in geometry[0]:
        points = view.local(vertices)
        visible = points if np.all(points[:, 2] >= NEAR) else clip_near(points)
        for j in range(1, len(visible) - 1):
            paint_triangle(np.array([visible[0], visible[j], visible[j + 1]]),
                           color if face_colors is None else face_colors[id(vertices)],
                           view.k, image, depth, wet)
    if face_colors is None:
        for _, (a, b) in geometry[1]:
            depth_line(image, depth, view, a, b, (156, 168, 175), 1, 0.025)
    return image, depth


def rgb(hex_color):
    return tuple(bytes.fromhex(hex_color[1:]))


def draw_world_line(image, depth, view, points, color, width=2, tolerance=0.015):
    depth_line(image, depth, view, *points, rgb(color), width, tolerance)


def pixel_grid(camera, view, water_z):
    """Choose image grid vertices from a square 1 m grid at the calibrated height."""
    world = np.array([[x, y, water_z] for y in range(-4, 7) for x in range(-2, 3)])
    pixels = view.project(world).reshape(11, 5, 2)
    # Convert the supersampled coordinates back to the original image pixels.
    original_size = 2 * camera.values[7:] + 1
    return (pixels + 0.5) * (original_size / RASTER) - 0.5


def grid_at_height(camera, grid_px, water_z):
    return on_water(camera, grid_px.reshape(-1, 2), water_z).reshape(*grid_px.shape[:2], 3)


def draw_grid(image, depth, view, grid):
    segments = [(row[0], row[-1]) for row in grid]
    segments += [(column[0], column[-1]) for column in grid.transpose(1, 0, 2)]
    for segment in segments:
        draw_world_line(image, depth, view, segment, GRID_OUTLINE, width=3)
        draw_world_line(image, depth, view, segment, GRID, width=1)


def perspective_texture(source, quad):
    """Warp the actual input image onto the frustum's 3-D image plane."""
    width, height = source.size
    system, target = [], []
    for (x, y), (u, v) in zip(quad, ((0, 0), (width, 0), (width, height), (0, height))):
        system.extend(([x, y, 1, 0, 0, 0, -u * x, -u * y],
                       [0, 0, 0, x, y, 1, -v * x, -v * y]))
        target.extend((u, v))
    transform = np.linalg.solve(system, target)
    return source.transform(RASTER, Image.Transform.PERSPECTIVE, transform, Image.Resampling.BILINEAR)


def polyline(draw, points, fill, width=2):
    draw.line([tuple(point) for point in points], fill=fill, width=round(width * SCALE), joint="curve")


def marker(draw, point, fill, radius=4, outline=INK):
    x, y = point
    r = radius * SCALE
    draw.ellipse((x-r, y-r, x+r, y+r), fill=fill, outline=outline, width=SCALE)


def draw_caption(image, text):
    font = ImageFont.load_default(size=31 * SCALE)
    left, top, right, bottom = font.getbbox(text)
    x = (RASTER[0] - right + left) // 2 - left
    y = (CAPTION_TOP * SCALE + RASTER[1] - bottom + top) // 2 - top
    band = Image.new("RGBA", (RASTER[0], RASTER[1] - CAPTION_TOP * SCALE), (25, 38, 53, 216))
    image.paste(band, (0, CAPTION_TOP * SCALE), band)
    ImageDraw.Draw(image).text((x, y), text, font=font, fill="white")
    return text, tuple(edge / SCALE for edge in (x + left, y + top, x + right, y + bottom))


@dataclass(frozen=True)
class Badge:
    name: str
    text: str
    preferred: np.ndarray
    sample: str = ""
    anchor: np.ndarray = None
    opacity: float = 1.0
    second_line: str = ""


def draw_badges(image, occupied, badges):
    """Place each badge in the nearest clear rectangle to its preferred position."""
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=22 * SCALE)
    reports = {}
    placed = []
    for badge in badges:
        text = badge.text
        if badge.second_line:
            text = text.removesuffix(" " + badge.second_line) + "\n" + badge.second_line
        preferred = badge.preferred
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font, spacing=2 * SCALE)
        pad_x, pad_y, gap = 11 * SCALE, 7 * SCALE, 3 * SCALE
        sample_space = 22 * SCALE if badge.sample else 0
        width, height = right - left + 2 * pad_x + sample_space, bottom - top + 2 * pad_y
        xs = np.arange(10 * SCALE, RASTER[0] - width - 10 * SCALE, 2 * SCALE)
        ys = np.arange(8 * SCALE, CAPTION_TOP * SCALE - height - 6 * SCALE, 2 * SCALE)
        integral = np.pad(occupied, 1).cumsum(axis=0, dtype=np.int32).cumsum(axis=1, dtype=np.int32)
        a, b = xs[None] + 1 - gap, ys[:, None] + 1 - gap
        c, d = xs[None] + width + 2 + gap, ys[:, None] + height + 2 + gap
        counts = integral[d, c] - integral[b, c] - integral[d, a] + integral[b, a]
        distance = (xs[None] + width / 2 - preferred[0]) ** 2 + (ys[:, None] + height / 2 - preferred[1]) ** 2
        iy, ix = np.unravel_index(np.argmin(np.where(counts == 0, distance, np.inf)), counts.shape)
        if counts[iy, ix] != 0:
            raise ValueError(f"No clear position for {text}")
        x, y = xs[ix], ys[iy]
        overlap = int(occupied[y:y + height + 1, x:x + width + 1].sum())
        occupied[y:y + height + 1, x:x + width + 1] = True
        box = (x, y, x + width, y + height)
        origin = (x + pad_x + sample_space - left, y + pad_y - top)
        placed.append((badge, box, origin, text))
        reports[badge.name] = (text, overlap, tuple(float(v / SCALE) for v in box), badge.sample)
    for badge, (x, y, right, bottom), _, _ in placed:
        if badge.anchor is not None:
            edge = np.clip(badge.anchor, [x, y], [right, bottom])
            delta = edge - badge.anchor
            distance = np.linalg.norm(delta)
            if distance > 12 * SCALE:
                lead = badge.anchor + delta * (3 * SCALE / distance)
                polyline(draw, [lead, edge], "white", width=2)
                polyline(draw, [lead, edge], INK, width=1)
    for badge, box, origin, text in placed:
        layer = image if badge.opacity == 1 else image.copy()
        draw = ImageDraw.Draw(layer)
        draw.rounded_rectangle(box, radius=8 * SCALE, fill=INK)
        if badge.sample:
            x = box[0] + 11 * SCALE
            y = (box[1] + box[3]) // 2
            if badge.sample == HORIZON_COLOR:
                for offset in (0, 9):
                    draw.line((x + offset * SCALE, y, x + (offset + 6) * SCALE, y),
                              fill="white", width=4 * SCALE)
                    draw.line((x + offset * SCALE, y, x + (offset + 6) * SCALE, y),
                              fill=badge.sample, width=2 * SCALE)
            else:
                draw.line((x, y, x + 15 * SCALE, y), fill=badge.sample, width=3 * SCALE)
        draw.text(origin, text, font=font, fill="white", spacing=2 * SCALE)
        if badge.opacity < 1:
            region = (box[0], box[1], box[2] + 1, box[3] + 1)
            image.paste(Image.blend(image.crop(region), layer.crop(region), badge.opacity), region)
    return reports


def frustum(camera, water_z):
    eye = camera.values[:3] + [0, 0, water_z]
    width, height = 2 * camera.values[7:] + 1
    corners = np.array([[-0.5, -0.5], [width - 0.5, -0.5],
                        [width - 0.5, height - 0.5], [-0.5, height - 0.5]])
    directions = rays(camera, corners)
    # Keep the virtual image plane above the surface as the illustrated
    # camera moves vertically. The field of view stays fixed.
    distance = min(PLANE_DISTANCE, (camera.values[2] - 0.08) / -directions[:, 2].min())
    return eye, eye + distance * directions, distance


def overlay_frustum(image, viewing, camera, water_z, texture, amount):
    if amount <= 0:
        return
    eye, plane, _ = frustum(camera, water_z)
    if np.any(viewing.local(plane)[:, 2] <= NEAR):
        return
    quad = viewing.project(plane)
    overlay = Image.new("RGBA", RASTER)
    mask = Image.new("L", RASTER)
    ImageDraw.Draw(mask).polygon([tuple(point) for point in quad], fill=235)
    overlay.paste(perspective_texture(texture, quad), (0, 0), mask)
    draw = ImageDraw.Draw(overlay)
    # The ribs on the observer's side of the image plane cover the texture.
    if viewing.local(eye)[2] > NEAR and (viewing.center - plane[0]) @ camera.rotation[2] < 0:
        source_px = viewing.project(eye)
        for point in quad:
            polyline(draw, [source_px, point], FRUSTUM_COLOR)
        marker(draw, source_px, FRUSTUM_COLOR, radius=5, outline="white")
    polyline(draw, [*quad, quad[0]], FRUSTUM_COLOR)
    if amount < 1:
        overlay.putalpha(overlay.getchannel("A").point(lambda a: round(a * amount)))
    image.paste(overlay, (0, 0), overlay)


def dashed_line(draw, a, b, color, width=1):
    delta = b - a
    distance = np.linalg.norm(delta) / SCALE
    for start in np.arange(0, distance, 9):
        segment = [a + delta * min(1, offset / distance) for offset in (start, start + 5)]
        polyline(draw, segment, "white", width=width + 1.5)
        polyline(draw, segment, color, width=width)
    return distance


def viewing_axis(camera, water_z):
    eye = camera.values[:3] + [0, 0, water_z]
    direction = camera.rotation[2]
    return eye, eye - (camera.values[2] / direction[2]) * direction


def draw_viewing_direction(draw, view, camera, water_z):
    eye, target = viewing_axis(camera, water_z)
    a, b = view.project([eye, target])
    direction = unit(b - a)
    normal = direction[::-1] * [-1, 1]
    dashed_line(draw, a, b - 9 * SCALE * direction, FRUSTUM_COLOR, width=4)
    left = b + SCALE * (-11 * direction + 5 * normal)
    right = b + SCALE * (-11 * direction - 5 * normal)
    polyline(draw, [left, b, right], "white", width=5.5)
    polyline(draw, [left, b, right], FRUSTUM_COLOR, width=4)
    return (a + b) / 2


def draw_height(draw, view, camera, water_z):
    foot = np.array([*camera.values[:2], water_z])
    eye = foot + [0, 0, camera.values[2]]
    a, b = view.project([eye, foot])
    return (a + b) / 2, dashed_line(draw, a, b, HEIGHT_COLOR)


def angle_text(angle_rad):
    rounded = round(float(np.degrees(angle_rad)), 2)
    return f"{rounded + 0.0:.2f}°"


def display_values(calibration):
    _, _, height, _, pitch, roll, focal, *_ = calibration.camera.values
    return {
        "structure": f"f = {focal:.1f} px   |   Tilt {angle_text(pitch)}   |   Roll {angle_text(roll)}",
        "baseline": f"Known length {calibration.baseline_m:.2f} m",
        "height": f"h = {height:.2f} m",
        "inspection": f"{calibration.inspection_m:.2f} ± {calibration.inspection_sd_m:.2f} m",
    }


class Demo:
    def __init__(self, project, street, calibration):
        self.water_z = street["water_z_m"]
        self.camera = world_camera(calibration, street)
        self.final_height = self.camera.values[2]
        self.view = image_view(self.camera, project, self.water_z)
        self.overview = look_at(np.array([-5.0, -20.0, 11.0]),
                                np.array([-1.5, -1.25, 0.0]), 2020, horizontal_offset_px=22)
        self.control = np.array([-5.2, -9.0, 10.0])
        self.geometry = mesh(street)
        self.cutaway = cutaway(self.geometry, street)
        self.base = on_water(self.camera, calibration.baseline_px, self.water_z)
        self.inspection = on_water(self.camera, calibration.inspection_px, self.water_z)
        self.horizon = horizon(self.camera.values[6], self.camera.values[7:], self.camera.rotation)
        self.input_size = np.array([project["video"][axis] for axis in ("width", "height")])
        self.grid_px = pixel_grid(self.camera, self.view, self.water_z)
        self.numbers = display_values(calibration)
        self.marks = calibration.marks
        self.groups = calibration.groups
        solids = {obj["id"]: obj for obj in street["solids"]}
        self.edges = [mark_geometry(mark, solids, self.camera, self.water_z) for mark in self.marks]
        self.image_edges = [(np.array(mark["points"]) + 0.5) * RASTER / self.input_size - 0.5
                            for mark in self.marks]
        layout = Image.new("1", RASTER)
        draw = ImageDraw.Draw(layout)
        for points in self.image_edges:
            polyline(draw, points, 1, width=5)
        x = np.array([0, self.input_size[0] - 1])
        horizon_line = ((np.column_stack([x, horizon_y(self.horizon, x)]) + 0.5)
                        * RASTER / self.input_size - 0.5)
        polyline(draw, horizon_line, 1, width=4)
        self.structural_layout = np.asarray(layout)
        self.street, self.depth = render_street(self.view, self.geometry, self.water_z)
        self.texture = Image.fromarray(self.street).resize(SIZE, Image.Resampling.LANCZOS)

    def viewpoint(self, seconds):
        outgoing = smooth((seconds - 5.8) / 1.53)
        returning = 1 - smooth((seconds - RETURN_START) / 2.35)
        travel = outgoing * returning
        near_opacity = 1 - smooth((travel - 0.04) / 0.30)
        return travel, near_opacity, move_view(self.view, self.overview, self.control, travel)

    def height_at(self, seconds):
        if seconds < 7.65:
            scale = mix(1.0, 0.6, smooth((seconds - 6.15) / 1.5))
        elif seconds <= 9.0:
            scale = mix(0.6, 1.18, smooth((seconds - 7.65) / 1.35))
        else:
            scale = mix(1.18, 1.0, smooth((seconds - 9.3) / 0.7))
        return self.final_height * scale

    def show_marks(self, draw, raster, depth, seconds, view, overview, near=None):
        labels = {}
        opacity = smooth((HORIZON_START - seconds) / STRUCTURAL_LABEL_FADE)
        for i, (mark, edge, image_edge) in enumerate(zip(self.marks, self.edges, self.image_edges)):
            if near is not None and camera_side(mark["id"]) != near:
                continue
            if mark["role"] == "vertical":
                start, color = 1.5 + i * 0.13, VERTICAL
                label = ("vertical", "Vertical edges", STRUCTURAL_LABEL_POSITIONS[0])
            else:
                group = self.groups.index(mark["horizontal_group"])
                start, color = 2.65 + group * 0.49, HORIZONTAL[group]
                label = (f"horizontal_{group}", "Parallel horizontal edges",
                         STRUCTURAL_LABEL_POSITIONS[group + 1])
            fraction = smooth((seconds - start) / 0.24)
            if fraction <= 0:
                continue
            if overview != 0:
                a, b = edge
                points = (a, mix(a, b, fraction))
                draw_world_line(raster, depth, view, points, INK, width=5, tolerance=0.055)
                draw_world_line(raster, depth, view, points, color, width=3, tolerance=0.055)
                continue
            a, b = image_edge
            b = mix(a, b, fraction)
            polyline(draw, [a, b], INK, width=5)
            polyline(draw, [a, b], color, width=3)
            name, text, preferred = label
            if opacity > 0:
                # Fade the swatch and text together before the horizon appears.
                labels.setdefault(name, Badge(name, text, np.array(preferred) * SCALE,
                                              color, a if opacity == 1 else None, opacity))
        return labels.values()

    def frame(self, seconds, diagnostics=None):
        overview, near_opacity, view = self.viewpoint(seconds)
        show_marks = 1.5 <= seconds < 12.0
        solid_with_marks = None
        if overview == 0:
            raster, depth = self.street.copy(), self.depth
        elif near_opacity == 1:
            raster, depth = render_street(view, self.geometry, self.water_z)
        else:
            raster, depth = render_street(view, self.cutaway, self.water_z)
            if near_opacity > 0:
                solid, solid_depth = render_street(view, self.geometry, self.water_z)
                if show_marks:
                    self.show_marks(None, solid, solid_depth, seconds, view, overview, near=True)
                solid_with_marks = solid
                raster = np.array(Image.blend(Image.fromarray(raster), Image.fromarray(solid), near_opacity))

        camera = with_height(self.camera, self.height_at(seconds))
        if seconds > 6.15:
            draw_grid(raster, depth, view, grid_at_height(camera, self.grid_px, self.water_z))
        if show_marks and overview > 0:
            self.show_marks(None, raster, depth, seconds, view, overview,
                            near=False if near_opacity < 1 else None)
        frame = Image.fromarray(raster)
        draw = ImageDraw.Draw(frame)
        badges = []
        if show_marks and overview == 0:
            badges.extend(self.show_marks(draw, raster, depth, seconds, view, overview))
        if HORIZON_START <= seconds <= 6:
            x = np.linspace(0.0, self.input_size[0] - 1, 77)
            xy = (np.column_stack([x, horizon_y(self.horizon, x)]) + 0.5) * RASTER / self.input_size - 0.5
            center = 28  # Start the reveal below the horizon badge.
            reach = round((len(xy) - 1 - center) * smooth((seconds - HORIZON_START) / 0.45))
            for index in range(max(0, center - 2 * (reach // 2)), min(len(xy) - 1, center + reach + 1), 2):
                polyline(draw, xy[index:index + 2], "white", width=4)
                polyline(draw, xy[index:index + 2], HORIZON_COLOR, width=2)
            if overview == 0:
                badges.append(Badge("horizon", "Horizon", np.array([323, 44]) * SCALE,
                                    HORIZON_COLOR, xy[center]))
        if 6 < seconds < 12.1:
            opacity = smooth((seconds - 6.85) / 0.35) * (1 - smooth((seconds - 11.2) / 0.9))
            overlay_frustum(frame, view, camera, self.water_z, self.texture, opacity)
        if OVERVIEW_START <= seconds < RETURN_START:
            midpoint = draw_viewing_direction(draw, view, camera, self.water_z)
            badges.append(Badge("viewing_direction", "Viewing direction",
                                midpoint + np.array([65, -15]) * SCALE))
        if SCALE_START < seconds < 13.2:
            a, b = view.project(self.base)
            current_b = mix(a, b, smooth((seconds - SCALE_START) / 0.42))
            polyline(draw, [a, current_b], INK, width=7)
            polyline(draw, [a, current_b], BASELINE, width=4)
            for point in (a, current_b):
                marker(draw, point, BASELINE)
            anchor = (a + current_b) / 2
            badges.append(Badge("baseline", self.numbers["baseline"],
                                anchor + np.array([28, 22]) * SCALE, BASELINE,
                                second_line=self.numbers["baseline"].split(" ", 2)[2]))
        if 12.5 <= seconds:
            a, b = view.project(self.inspection)
            polyline(draw, [a, b], INK, width=7)
            polyline(draw, [a, b], "white", width=3.5)
            for point in (a, b):
                marker(draw, point, "white")
            if seconds >= 13.4:
                badges.append(Badge("inspection", self.numbers["inspection"],
                                    (a + b) / 2 + np.array([0, 24]) * SCALE))
        if HORIZON_START <= seconds <= 6 and overview == 0:
            badges.append(Badge("structure", self.numbers["structure"],
                                np.array([400, 362]) * SCALE))
        height_display = None
        if OVERVIEW_START <= seconds < RETURN_START:
            midpoint, distance = draw_height(draw, view, camera, self.water_z)
            height_display = "h = ?" if seconds < 10.0 else self.numbers["height"]
            badges.append(Badge("height", height_display, midpoint - np.array([52, 0]) * SCALE))

        if seconds < 1.5:
            caption = "One image of a flooded street"
        elif seconds < 2.65:
            caption = "Mark structural edges on the image"
        elif seconds < HORIZON_START:
            caption = "Group parallel horizontal edges by wall face"
        elif seconds < OVERVIEW_START:
            caption = "The edges give focal length, tilt and roll"
        elif seconds < SCALE_START:
            caption = "The grid scale depends on camera height (h = ?)"
        elif seconds < RETURN_START:
            caption = "One known waterline length sets the camera height"
        elif seconds < 14.0:
            caption = "A 1 m grid on the water surface"
        else:
            caption = "Metric lengths support surface velocity estimates"
        placed = {}
        if badges:
            # Include the mesh edges and the depth-tested lines from the raster
            # as well as all lines and the textured plane drawn into the image.
            occupied = np.any(np.asarray(frame) != raster, axis=2)
            # Reserve the full structural layout before any of its lines
            # animate, so new segments do not move the labels already on screen.
            if show_marks and overview == 0:
                occupied |= self.structural_layout
            for color in ((156, 168, 175), rgb(INK), rgb(GRID), rgb(GRID_OUTLINE)):
                occupied |= np.all(raster == color, axis=2)
                if solid_with_marks is not None:
                    occupied |= np.all(solid_with_marks == color, axis=2)
            placed = draw_badges(frame, occupied, badges)
        caption_info = draw_caption(frame, caption)
        if diagnostics is not None:
            diagnostics.update(caption=caption_info, badges=placed,
                               height=(height_display, distance) if height_display else None)
        return frame.resize(SIZE, Image.Resampling.LANCZOS)


def render_header(logo_path):
    header = Image.new("RGB", (SIZE[0], HEADER_HEIGHT), "white")
    with Image.open(logo_path) as source:
        logo = source.convert("RGBA")
    logo.thumbnail((132, HEADER_HEIGHT - 10), Image.Resampling.LANCZOS)
    header.paste(logo, (14, (HEADER_HEIGHT - logo.height) // 2), logo)

    title = Image.new("L", (SIZE[0] * SCALE, HEADER_HEIGHT * SCALE))
    draw = ImageDraw.Draw(title)
    font = ImageFont.load_default(size=28 * SCALE)
    name = "Image Calibration Guided by Urban Structure"
    left, top, _, bottom = font.getbbox(name)
    x = (14 + logo.width + 16) * SCALE - left
    y = (HEADER_HEIGHT * SCALE - bottom - top) // 2
    emphases = {0, name.index("Calibration"), name.index("Urban"), name.index("Structure")}
    for index, character in enumerate(name):
        position = x + font.getlength(name[:index])
        draw.text((position, y), character, fill=255, font=font,
                  stroke_width=1 if index in emphases else 0, stroke_fill=255)
    header.paste("#393a3c", mask=title.resize(header.size, Image.Resampling.LANCZOS))
    ImageDraw.Draw(header).line((0, HEADER_HEIGHT - 1, SIZE[0] - 1, HEADER_HEIGHT - 1),
                                fill="#d4dde2")
    return header


def indexed_frame(scene, header):
    # Reserve the thin overlay colors so small annotations retain their hues
    # when adaptive quantization favors the large street and water surfaces.
    adaptive = scene.quantize(colors=SCENE_COLORS, dither=Image.Dither.NONE)
    colors = adaptive.getpalette()[:SCENE_COLORS * 3] + [
        component for color in PALETTE_ACCENTS for component in rgb(color)]
    offset = len(colors) // 3
    palette = Image.new("P", FRAME_SIZE)
    palette.putpalette(colors + header.getpalette()[:(256 - offset) * 3])
    palette.paste(scene.quantize(palette=palette, dither=Image.Dither.NONE),
                  (0, HEADER_HEIGHT))
    # Copy the pre-indexed header, keeping the colors identical in every frame.
    palette.paste(header.point([min(index + offset, 255) for index in range(256)]), (0, 0))
    return palette


def save_gif(frames, destination, header):
    # Keep every hold at 10 fps while storing only the changed rectangle.
    # Compare decoded colors because each image has an adaptive palette.
    previous = None
    header = header.quantize(colors=HEADER_COLORS, dither=Image.Dither.NONE)
    with destination.open("wb") as output:
        for index, frame in enumerate(frames):
            indexed = indexed_frame(frame, header)
            decoded = indexed.convert("RGB")
            if previous is None:
                gif_header, _ = GifImagePlugin.getheader(indexed, info={"loop": 0, "optimize": False})
                output.writelines(gif_header)
                bounds = (0, 0, *FRAME_SIZE)
            else:
                bounds = (ImageChops.difference(decoded, previous).getbbox()
                          or (0, HEADER_HEIGHT, 1, HEADER_HEIGHT + 1))
            output.writelines(GifImagePlugin.getdata(
                indexed.crop(bounds), offset=bounds[:2], duration=1000 // FPS,
                include_color_table=index > 0, disposal=1))
            previous = decoded
        output.write(b";")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE.parent / "demo.gif")
    args = parser.parse_args()
    project = load_json("example_project.json")
    calibration = calibrate(project)
    demo = Demo(project, load_json("street_scene.json"), calibration)
    header = render_header(HERE / "assets/icus_logo.png")
    save_gif((demo.frame(i / FPS) for i in range(FRAME_COUNT)), args.output, header)


if __name__ == "__main__":
    main()
