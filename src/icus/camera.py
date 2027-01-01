"""Camera geometry for ICUS, using x-right and y-down image pixels."""

from dataclasses import dataclass
import numpy as np
from numpy import sin, cos, exp, log


def norm(x):
    return np.linalg.norm(x, axis=-1)


def stack(*a):
    return np.stack(np.broadcast_arrays(*a), axis=-1)


def angle(d):
    return np.arctan2(d[..., 1], d[..., 0])


def polar(a):
    return stack(cos(a), sin(a))


def rot(p, r):
    """World-to-camera rotation for depression and roll in radians (Eq. 1)."""
    return np.stack(
        (
            stack(cos(r), -sin(r) * sin(p), -sin(r) * cos(p)),
            stack(-sin(r), -cos(r) * sin(p), -cos(r) * cos(p)),
            stack(0, cos(p), -sin(p)),
        ),
        axis=-2,
    )


def camera(x, c):
    """Decode log focal (px), angles (rad), log height (m), centre shift and slope."""
    x = np.asarray(x)
    f, p, r, h = x[:4]
    return exp(f), rot(p, r), exp(h), np.asarray(c) + x[4:6], x[6:8]


def ground(x, c, uv, init=False):
    """Map image pixels to local right/forward metres (Eq. 2, Text S4).

    Ray intersections behind the camera yield NaN. The initializer can
    temporarily clamp the ray denominator to produce a finite starting point.
    """
    f, R, h, pp, slope = camera(x, c)
    u = np.asarray(uv) - pp
    d = stack(u[..., 0] / f, u[..., 1] / f, 1.0) @ R
    den = d[..., :2] @ slope - d[..., 2]
    return (
        d[..., :2]
        * h
        / (np.maximum(den, 0.01) if init else np.where(den > 0, den, np.nan))[..., None]
    )


def initial(scene, f):
    c = scene["c"]
    v = np.array(scene.get("V", []))
    p = 0.15
    r = 0.0
    if len(v) >= 2:
        a = (v - c) / 1000
        l = np.cross(stack(a[:, 0, 0], a[:, 0, 1], 1), stack(a[:, 1, 0], a[:, 1, 1], 1))
        w = np.linalg.svd(l / norm(l[:, :2])[:, None])[-1][-1] * [1, 1, f / 1000]
        w *= np.sign(w[1]) or 1
        r = np.arctan2(w[0], w[1])
        p = np.arctan2(w[2], norm(w[:2]))
    return np.array([log(f), p, r, log(1.5)])


def vanishing_point(segments, center):
    """Fit a finite vanishing point in pixels relative to the principal point (Eqs. 4–6)."""
    uv = np.asarray(segments) - center
    if len(uv) < 2:
        return None
    directions = uv[:, 1] - uv[:, 0]
    lengths = norm(directions)
    if np.any(lengths == 0):
        return None
    normals = directions[:, ::-1] * [-1, 1] / lengths[:, None]
    point, _, rank, _ = np.linalg.lstsq(
        normals, np.sum(normals * uv[:, 0], axis=1), rcond=None
    )
    return point if rank == 2 and np.isfinite(point).all() else None


def dimension_height(obj, theta, center):
    """Scale by a known dimension in metres, with object coordinates in pixels.

    Use upper, lower and water-contact pixels for a vertical segment (Eq. 8),
    or four silhouette and waterline tangent points for a cylinder (Text S1).
    """
    size = obj.get("size")
    if not size:
        return np.nan
    f, rot, _, _, _ = camera(theta, center)
    uv = np.asarray(obj["px"]) - center
    rays = np.column_stack((uv, np.full(len(uv), f))) @ rot
    horizontal = norm(rays[:, :2])
    with np.errstate(divide="ignore", invalid="ignore"):
        tangent = -rays[:, 2] / horizontal
        if obj["kind"] == "s":
            return size * tangent[2] / (tangent[1] - tangent[0])
        if obj["kind"] == "c":
            # The waterline rays end on the two cylinder tangencies.
            # Their contact range is D / (2 tan(half azimuth separation)).
            a, b = rays[2:, :2] / horizontal[2:, None]
            half = 0.5 * np.arctan2(abs(a[0] * b[1] - a[1] * b[0]), a @ b)
            if np.all(tangent[2:] > 0):
                return size * tangent[2:].mean() / (2 * np.tan(half))
    return np.nan


def closed_start(scene):
    """Return a closed-form candidate and its diagnostics (Eqs. 4–8).

    The candidate is [log(focal_px), pitch_rad, roll_rad, log(height_m)].
    The other outputs describe why a candidate could not be formed, how many
    horizontal groups gave positive estimates, and which length set its scale.
    """
    center = scene["c"]
    vertical = vanishing_point(scene["V"], center)
    if vertical is None or (dv := norm(vertical)) == 0:
        return None, "no_finite_vertical_vp", 0, ""
    normal = vertical / dv
    products = []
    for segments, _ in scene["H"].values():
        vp = vanishing_point(segments, center)
        if vp is not None:
            product = -dv * (vp @ normal)
            if np.isfinite(product) and product > 0:
                products.append(product)
    if not products:
        return None, "no_positive_horizontal_group", 0, ""
    f = np.median(np.sqrt(products))
    if not 150 <= f <= 40000:
        return None, "f_outside_bounds", len(products), ""
    theta = np.array(
        [np.log(f), np.arctan(f / dv), np.arctan2(*normal), 0.0, 0.0, 0.0, 0.0, 0.0]
    )
    source = "default_no_dimension"
    height = 1.5
    if scene.get("base"):
        a, b, length, _ = scene["base"]
        xy = ground(theta, center, [scene["water"][a], scene["water"][b]])
        distance = norm(xy[1] - xy[0])
        if np.isfinite(distance) and distance > 0:
            height = length / distance
            source = "baseline_eq7"
        else:
            source = "default_baseline_geometry"
    else:
        known = [o for o in scene.get("objects", {}).values() if o.get("size")]
        heights = [dimension_height(o, theta, center) for o in known]
        finite = [h for h in heights if np.isfinite(h) and h > 0]
        if finite:
            height = np.median(finite)
            source = "median_object_eq8_or_tangency"
        elif known:
            source = "default_object_geometry"
    theta[3] = np.log(height)
    return theta[:4], "", len(products), source


@dataclass(frozen=True)
class Camera:
    """Level-water camera in a local metric reference system (Eqs. 1–3).

    Values are east, north and height (m), yaw, depression and roll (rad),
    focal length and principal point u and v (px). With yaw zero the world
    axes are camera-relative right and forward.
    """

    values: np.ndarray  # E, N, h, yaw, pitch, roll, f, cx, cy

    @classmethod
    def from_single_fit(cls, theta, center_px):
        """Create a level-water camera at the single fit's local origin."""
        focal, _, height, center, slope = camera(theta, center_px)
        if np.any(slope):
            raise ValueError("Camera.from_single_fit requires a level water plane")
        return cls(np.r_[0.0, 0.0, height, 0.0, theta[1:3], focal, center])

    @property
    def rotation(self):
        _, _, _, yaw, pitch, roll, *_ = self.values
        sy, sp, sr = np.sin([yaw, pitch, roll])
        cy, cp, cr = np.cos([yaw, pitch, roll])
        camera = np.array(
            [[cr, -sr * sp, -sr * cp], [-sr, -cr * sp, -cr * cp], [0.0, cp, -sp]]
        )
        world = np.array([[cy, -sy, 0.0], [sy, cy, 0.0], [0.0, 0.0, 1.0]])
        return camera @ world

    def water(self, canvas):
        """Project zero-based canvas (u, v) pixels onto the water plane in metres."""
        focal, cx, cy = self.values[6:]
        xy = (np.asarray(canvas) - [cx, cy]) / focal
        rays = homogeneous(xy) @ self.rotation
        with np.errstate(divide="ignore", invalid="ignore"):
            scale = np.where(
                rays[..., 2] < -1e-12, -self.values[2] / rays[..., 2], np.nan
            )
            return np.asarray(self.values[:2]) + rays[..., :2] * scale[..., None]


def homogeneous(points):
    points = np.asarray(points, dtype=float)
    return np.concatenate((points, np.ones_like(points[..., :1])), axis=-1)


def transform(matrix, points):
    vectors = homogeneous(points) @ np.asarray(matrix).T
    return vectors[..., :2] / vectors[..., 2:]


def plane_matrix(camera, origin, axes):
    f, cx, cy = camera.values[6:]
    calibration = np.array([[f, 0.0, cx], [0.0, f, cy], [0.0, 0.0, 1.0]])
    water = np.column_stack(
        (np.column_stack((axes, [0.0, 0.0])).T, np.r_[origin, 0.0] - camera.values[:3])
    )
    return calibration @ camera.rotation @ water


def horizon(f, pp, rotation):
    """Return homogeneous image line coefficients from focal, centre (px) and rotation (Eq. 5)."""
    # A horizon ray has zero vertical component in world coordinates.
    normal = rotation[..., :2, 2]
    offset = f * rotation[..., 2, 2] - (normal * pp).sum(axis=-1)
    return np.concatenate((normal, offset[..., None]), axis=-1)


def horizon_y(lines, xs):
    return -(lines[..., 0, None] * xs + lines[..., 2, None]) / lines[..., 1, None]


def transverse_lengths(camera, pixels):
    """Orthogonally move both endpoints in the image to equal horizon distance."""
    normal = camera.rotation[:2, 2]
    pixels = np.asarray(pixels)
    norm = np.linalg.norm(normal)
    if norm < 1e-12:
        unavailable = np.full(pixels.shape[:-2], np.nan)
        direct = camera.water(pixels)
        return unavailable, np.linalg.norm(
            direct[..., 1, :] - direct[..., 0, :], axis=-1
        )
    normal /= norm
    offset = (pixels - pixels.mean(axis=-2, keepdims=True)) @ normal
    leveled = pixels - offset[..., None] * normal
    transverse = camera.water(leveled)
    direct = camera.water(pixels)
    return (
        np.linalg.norm(transverse[..., 1, :] - transverse[..., 0, :], axis=-1),
        np.linalg.norm(direct[..., 1, :] - direct[..., 0, :], axis=-1),
    )


def water_length(model, endpoints_px):
    """Return horizontal length in metres from two (u, v) pixels (Eq. 3)."""
    first, second = model.water(endpoints_px)
    return np.linalg.norm(second - first)


def baseline_height(theta, center_px, endpoints_px, length_m):
    """Recover height in metres from a horizontal baseline of known length (Eq. 7)."""
    unit = np.array(theta, dtype=float, copy=True)
    unit[3] = 0.0
    first, second = ground(unit, center_px, endpoints_px)
    separation = norm(second - first)
    if not np.isfinite(separation) or separation <= 0 or length_m <= 0:
        raise ValueError("Baseline must have a positive length and two forward rays")
    return length_m / separation


def distance_per_pixel(distance_m, height_m, focal_px, pitch_rad):
    """Return along-view and transverse resolution in metres/pixel (Eq. 9)."""
    offset = np.asarray(distance_m) + height_m * np.tan(pitch_rad)
    transverse = offset * np.cos(pitch_rad) / focal_px
    along = offset**2 * np.cos(pitch_rad) ** 2 / (height_m * focal_px)
    return along, transverse
