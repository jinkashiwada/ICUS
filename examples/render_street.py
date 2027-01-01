"""Depth-tested rendering of the paper's synthetic flooded street."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
NEAR = 0.02


def clip_near(points):
    clipped = []
    for a, b in zip(points, np.roll(points, -1, axis=0)):
        if (a[2] >= NEAR) != (b[2] >= NEAR):
            clipped.append(a + (b - a) * ((NEAR - a[2]) / (b[2] - a[2])))
        if b[2] >= NEAR:
            clipped.append(b)
    return clipped


def paint_triangle(points, color, k, image, depth, wet):
    projected = points @ k.T
    uv = projected[:, :2] / projected[:, 2:3]
    x0, y0 = np.maximum(0, np.floor(uv.min(axis=0)).astype(int))
    x1, y1 = np.minimum(np.array(image.shape[:2][::-1]) - 1, np.ceil(uv.max(axis=0)).astype(int))
    if x1 < x0 or y1 < y0:
        return
    a, b, c = uv
    u, v = b - a, c - a
    area = u[0] * v[1] - u[1] * v[0]
    if abs(area) < 1e-9:
        return
    row, col = np.ogrid[y0:y1 + 1, x0:x1 + 1]
    dx, dy = col - a[0], row - a[1]
    s = (dx * v[1] - dy * v[0]) / area
    t = (u[0] * dy - u[1] * dx) / area
    z = 1 / np.maximum((1 - s - t) / points[0, 2] + s / points[1, 2] + t / points[2, 2], 1e-8)
    region = np.s_[y0:y1 + 1, x0:x1 + 1]
    covered = (s >= -1e-8) & (t >= -1e-8) & (s + t <= 1 + 1e-8) & (z <= depth[region] + 1e-8)
    image[region][covered] = color
    depth[region][covered] = z[covered]
    wet[region][covered] = False


def render(scene, width=None):
    camera = scene["camera"]
    width = camera["width"] if width is None else width
    height = round(width * camera["height"] / camera["width"])
    k, rotation, center = (np.array(camera[key]) for key in ("K", "R", "C"))
    scale = np.array([width / camera["width"], height / camera["height"]])
    k[:2] *= scale[:, None]
    k[:2, 2] += (scale - 1) / 2
    row, col = np.mgrid[:height, :width]
    normalized = np.stack(((col - k[0, 2]) / k[0, 0], (row - k[1, 2]) / k[1, 1],
                           np.ones_like(col)), axis=-1)
    rays = np.einsum("...i,ij->...j", normalized, rotation)
    drop = scene["water_z_m"] - center[2]
    depth = np.divide(drop, rays[:, :, 2], out=np.full((height, width), np.inf),
                      where=rays[:, :, 2] < 0)
    wet = np.isfinite(depth)
    distance = np.minimum(depth, 200)
    x = center[0] + rays[:, :, 0] * distance
    y = center[1] + rays[:, :, 1] * distance
    ripple = (np.sin(17 * y + np.sin(2 * x)) + np.sin(6.1 * y + 1.5 * x)) * 1.6 * np.exp(-distance / 40)
    water = [104, 125, 126] + np.clip(distance[:, :, None] / 110, 0, 1) * [75, 67, 58]
    sky = [205, 222, 229] - np.clip(rays[:, :, 2, None], 0, 1) * [66, 45, 30]
    image = np.where(wet[:, :, None], water + ripple[:, :, None], sky).astype(np.uint8)

    def triangle(vertices, color):
        points = (vertices - center) @ rotation.T
        visible = points if np.all(points[:, 2] >= NEAR) else clip_near(points)
        for j in range(1, len(visible) - 1):
            paint_triangle(np.array([visible[0], visible[j], visible[j + 1]]), color, k, image, depth, wet)

    def quad(vertices, color):
        triangle(vertices[[0, 1, 2]], color)
        triangle(vertices[[0, 2, 3]], color)

    for obj in scene["solids"]:
        color = np.array(obj["color"])
        if "cylinder" in obj:
            pole = obj["cylinder"]
            angles = np.linspace(0, 2 * np.pi, 97)
            xy = pole["center_xy"] + pole["radius_m"] * np.stack((np.cos(angles), np.sin(angles)), axis=1)
            low = np.c_[xy, np.full(len(xy), pole["z_min_m"])]
            high = np.c_[xy, np.full(len(xy), pole["z_max_m"])]
            top = np.array([*pole["center_xy"], pole["z_max_m"]])
            stripe_start, stripe_width = scene["pole_stripe_rad"]
            for i, angle in enumerate(angles[:-1]):
                shade = 0.80 + 0.17 * np.cos(angle + 2)
                if stripe_start <= angle < stripe_start + stripe_width:
                    shade *= 0.66
                quad(np.array([low[i], low[i + 1], high[i + 1], high[i]]), color * shade)
                triangle(np.array([high[i], high[i + 1], top]), color)
        else:
            vertices = np.array(obj["vertices"])
            midpoint = vertices.mean(axis=0)
            for indices in obj["triangles"]:
                face = vertices[indices]
                normal = np.cross(face[1] - face[0], face[2] - face[0])
                normal /= np.linalg.norm(normal)
                if normal @ (face[0] - midpoint) < 0:
                    normal = -normal
                triangle(face, color * (0.86 + 0.13 * (normal @ [-0.55, -0.30, 0.78])))

    for panel in scene["panels"]:
        quad(np.array(panel["vertices"]), np.array(panel["color"]))

    road_left, road_right = scene["road_x_m"]
    moving = wet & (x > road_left + 0.25) & (x < road_right - 0.25) & (y >= -5) & (y <= 7)
    rows, cols = np.nonzero(moving)
    return Image.fromarray(image), (cols, rows, x[moving], y[moving])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", type=Path, default=HERE / "street_scene.json")
    parser.add_argument("--width", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    scene = json.loads(args.scene.read_text(encoding="utf-8"))
    image, _ = render(scene, args.width)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    image.save(args.output, optimize=True)


if __name__ == "__main__":
    main()
