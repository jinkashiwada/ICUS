"""Observation model for a single image (paper virtual experiments)."""

from itertools import combinations
from types import SimpleNamespace
import numpy as np
from numpy import sin, cos, exp, log
from . import uncertainty as t
from ._least_squares import fit_weighted
from .camera import (
    norm,
    stack,
    angle,
    polar,
    rot,
    camera,
    ground,
    initial,
    closed_start,
)
from .uncertainty import covar

M = np.hypot(0.03, 0.10)
SIG = dict(S=1.0, O=2.0, W=2.5, M=M, P=1.0)
UNIT_SIGMA = dict(S=1.0, O=1.0, W=1.0, M=M)
LIMIT = 300


class Model:
    def __init__(self, scene, th):
        self.scene = scene
        c = self.c = np.array(scene["c"], float)
        x = list(th[:4]) + [0.0] * 4
        self.names = ["lnf", "pitch", "roll", "lnh", "dcx", "dcy", "sx", "sy"]
        self.fixed = [4, 5, 6, 7]
        self.priors = []

        def param(key, value, sd=0):
            i = len(x)
            self.names.append(key)
            x.append(value)
            if sd:
                self.priors.append((i, value, sd, key))
            return i

        for i, key in [(4, "pp"), (6, "slope")]:
            if scene.get(key):
                for j in (i, i + 1):
                    self.fixed.remove(j)
                    self.priors.append((j, 0.0, scene[key], self.names[j]))
        if scene.get("fixed"):
            self.fixed.extend([0, 1, 2])
        if scene.get("prior"):
            for k, val, sd in scene["prior"]:
                self.priors.append((k, val, sd, self.names[k]))
        self.meta = scene.get("meta")
        self.V = np.asarray(scene.get("V", []))
        self.vtilt = []
        for i, sd in scene.get("vtilt", {}).items():
            self.vtilt.append(
                (
                    i,
                    param("vx" + str(i), 0, np.radians(sd)),
                    param("vy" + str(i), 0, np.radians(sd)),
                )
            )
        self.H = []
        f, R, h, _, _ = camera(np.array(x), c)
        for key, (segs, deg) in scene.get("H", {}).items():
            segs = np.asarray(segs)
            u = (segs - c) / f
            L = np.cross(
                stack(u[:, 0, 0], u[:, 0, 1], 1), stack(u[:, 1, 0], u[:, 1, 1], 1)
            )
            B = (L / norm(L[:, :2])[:, None]) @ R[:, :2]
            a = angle(np.linalg.svd(B)[2][-1]) % np.pi
            self.H.append(
                (
                    key,
                    segs,
                    param("az:" + key, a),
                    param("eps:" + key, 0, np.radians(deg)) if deg else None,
                )
            )
        self.base = scene.get("base")
        self.survey = scene.get("survey", {})
        self.objs = scene.get("objects", {})
        self.water = {}
        self.ignore = set()

        def register(k, u):
            if k in self.water:
                np.testing.assert_array_equal(self.water[k], u)
            self.water[k] = np.array(u)

        if self.base:
            a, b, L, sd = self.base
            for k in (a, b):
                register(k, scene["water"][k])
            test = ground(np.array(x), c, [self.water[a], self.water[b]])
            if np.isfinite(test).all() and not scene.get("keep_h"):
                x[3] = log(np.clip(h * L / norm(test[1] - test[0]), 0.02, 100))
        for k in self.survey:
            register(k, scene["water"][k])
        for k, o in self.objs.items():
            if o["kind"] == "c":
                continue
            w = o.get("water", k)
            register(w, o["px"][2])
            if (
                o.get("ignore_x")
                and w not in self.survey
                and not (self.base and w in self.base[:2])
            ):
                self.ignore.add(w)
        xcam = np.array(x)
        h = exp(x[3])
        self.wkeys = list(self.water)
        self.widx = {k: i for i, k in enumerate(self.wkeys)}
        self.wpars = []
        if self.water:
            self.wp = np.array(list(self.water.values()))
            xy = ground(xcam, c, self.wp, True)
            for k, t in zip(self.wkeys, xy):
                if self.base and k == b:
                    self.ib = param("bearing", angle(t - xy[0]))
                    self.il = param("distance", L, sd) if sd else None
                    self.wpars.append([0, 0])
                else:
                    self.wpars.append([param(k + ".x", t[0]), param(k + ".y", t[1])])
            self.wmask = np.array(
                [[k not in self.ignore, True] for k in self.wkeys]
            ).ravel()
        if self.survey:
            self.sel = [self.widx[k] for k in self.survey]
            en = np.array(list(self.survey.values()))
            self.origin = en.mean(0)
            self.en = en - self.origin
            z = xy[self.sel]
            t = z.mean(0)
            w = np.arctan2(
                np.sum(self.en[:, 0] * z[:, 1] - self.en[:, 1] * z[:, 0]),
                np.sum(self.en * (z - t)),
            )
            self.ig = [param(k, a) for k, a in zip(("tx", "ty", "omega"), [*t, w])]
        # Build one common dimension per family. The multiplicative deviation
        # of each copy is independent of the common manufacturing offset.
        self.obj = []
        sizes = {}
        guess = {}
        for k, o in self.objs.items():
            P = np.array(o["px"], float)
            kind = o["kind"]
            fam = o.get("family", k)
            if kind == "c":
                t = ground(xcam, c, P[2:], True).mean(0)
                pos = [param(k + ".x", t[0]), param(k + ".y", t[1])]
            else:
                pos = self.widx[o.get("water", k)]
                t = xy[pos]
            ray = stack(*(P[1] - c), f) @ R
            z = h + ray[2] * (ray[:2] @ t) / (ray[:2] @ ray[:2])
            iz = param(k + ".z", z)
            if fam not in sizes:
                s = o.get("size")
                sd = o.get("sd", 0)
                sizes[fam] = (
                    param("lnD:" + fam, log(s or 1.0), sd) if sd or not s else None
                )
            if not o.get("size"):
                guess.setdefault(fam, []).append(norm(P[1] - P[0]) * norm(t) / f)
            dev = param("delta:" + k, 0, o["dev"]) if o.get("dev") else None
            ia = (
                param("dir:" + k, o.get("angle", 0.0), o.get("angle_sd", 0))
                if kind == "horizontal"
                else None
            )
            self.obj.append((k, kind, P, pos, iz, sizes[fam], o.get("size"), dev, ia))
        for fam, g in guess.items():
            x[sizes[fam]] = log(max(np.median(g), 0.001))
        self.x = np.array(x)
        self.free = np.setdiff1d(np.arange(len(x)), self.fixed)
        self.tags = []
        self.ids = []
        self.residual(self.x[None], True)
        self.tags = np.array(self.tags)
        self.ids = np.array(self.ids)

    def residual(self, X, labels=False):
        """Compute batched unweighted observation residuals (Eq. 11)."""
        A = []

        def add(y, k, name):
            t = y.reshape(len(X), -1)
            A.append(t)
            if labels:
                self.tags.extend([k] * t.shape[1])
                self.ids.extend([name] * t.shape[1] if isinstance(name, str) else name)

        f = exp(X[:, 0])
        h = exp(X[:, 3])
        R = rot(X[:, 1], X[:, 2])
        pp = self.c + X[:, 4:6]
        sl = X[:, 6:8]

        def line(u, d, key):
            q = d @ R.transpose(0, 2, 1)
            v = q[:, :, :2] * f[:, None, None]
            w = q[:, :, 2:]
            m = u.mean(1) - pp[:, None]
            t = v - m * w
            s = u[:, 1] - u[:, 0]
            den = 2 * (t * t).sum(-1) + 0.5 * w[..., 0] ** 2 * (s * s).sum(1)
            add(
                (s[:, 0] * t[..., 1] - s[:, 1] * t[..., 0]) / np.sqrt(den + 1.0e-24),
                "S",
                [key + "." + str(i) for i in range(len(u))],
            )

        if len(self.V):
            d = np.zeros((len(X), len(self.V) if self.vtilt else 1, 3))
            d[..., 2] = -1
            for i, a, b in self.vtilt:
                d[:, i, :2] = X[:, [a, b]]
            line(self.V, d, "V")
        for key, u, i, j in self.H:
            a = X[:, i]
            e = X[:, j] if j else 0.0
            line(u, stack(cos(a) * cos(e), sin(a) * cos(e), sin(e))[:, None], key)

        def proj(t, z):
            d = stack(t[..., 0], t[..., 1], z - h[:, None]) @ R.transpose(0, 2, 1)
            return pp[:, None] + f[:, None, None] * d[..., :2] / np.maximum(
                d[..., 2:], 1.0e-6
            )

        if self.water:
            T = X[:, self.wpars]
            if self.base:
                L = X[:, self.il] if self.il else self.base[2]
                T[:, 1] = T[:, 0] + polar(X[:, self.ib]) * np.asarray(L).reshape(-1, 1)
            e = proj(T, (T * sl[:, None]).sum(2)) - self.wp
            add(
                e.reshape(len(X), -1)[:, self.wmask],
                "W",
                np.repeat(self.wkeys, 2)[self.wmask] if labels else None,
            )
            if self.survey:
                tx, ty, a = X[:, self.ig].T
                xx, yy = self.en.T
                en = stack(
                    tx[:, None] + cos(a[:, None]) * xx - sin(a[:, None]) * yy,
                    ty[:, None] + sin(a[:, None]) * xx + cos(a[:, None]) * yy,
                )
                add(
                    en - T[:, self.sel],
                    "M",
                    np.repeat(list(self.survey), 2) if labels else None,
                )
        for key, kind, P, pos, iz, ii, size, idev, ia in self.obj:
            S = exp(X[:, ii]) if ii else np.full(len(X), size)
            if idev:
                S = S * exp(X[:, idev])
            z = X[:, iz : iz + 1]
            if kind == "c":
                mid = X[:, pos]
                rho = norm(mid)
                a = angle(mid)
                b = np.arcsin(np.clip(0.5 * S / rho, -0.99999, 0.99999))
                # Left and right limb contact points in plan.
                t = (
                    polar(a[:, None] + b[:, None] * [1, -1])
                    * (rho * cos(b))[:, None, None]
                )
                add(proj(t, z) - P[:2], "O", key)
                add(proj(t, (t * sl[:, None]).sum(2)) - P[2:], "W", key)
            else:
                t = T[:, pos : pos + 1]
                if kind == "s":
                    z = z + S[:, None] * [1.0, 0.0]
                elif kind == "horizontal":
                    t = t + polar(X[:, ia])[:, None] * S[:, None, None] * np.array(
                        [[0.0], [1.0]]
                    )
                elif kind == "width":
                    d = polar(angle(t[:, 0]) - np.pi / 2)
                    t = t + d[:, None] * S[:, None, None] * np.array([[-0.5], [0.5]])
                else:
                    raise ValueError(kind)
                add(proj(t, z) - P[:2], "O", key)
        if self.priors:
            i, y, s, k = zip(*self.priors)
            add((X[:, i] - y) / s, "P", k)
        if self.meta:
            a, b = self.meta
            add((2 * f - a - b) / (b - a), "P", "metadata")
        return np.concatenate(A, axis=1)

    def fit(self, sig=None, limit=120):
        sig = {**SIG, **(sig or {})}
        x = self.x.copy()
        idx = self.free
        lo = np.full(len(x), -np.inf)
        hi = -lo
        lo[:4] = [log(150), -1.53, -1.55, log(0.00001)]
        hi[:4] = [log(40000), 1.53, 1.55, log(500)]
        for i, key in enumerate(self.names):
            if key.startswith("lnD:"):
                lo[i], hi[i] = -12, 8
            if key == "distance":
                lo[i] = 0.0001
        sd = np.array([sig[key] for key in self.tags])

        def fun(z):
            x[idx] = z
            return self.residual(x[None])[0] / sd

        def jac(z):
            x[idx] = z
            step = 1.0e-6 * np.maximum(1.0, abs(z))
            t = np.tile(x, (2 * len(z), 1))
            i = np.arange(len(z))
            t[i, idx] += step
            t[i + len(z), idx] -= step
            plus, minus = np.split(self.residual(t), 2)
            return ((plus - minus) / (2 * step[:, None] * sd)).T

        sol = fit_weighted(
            fun,
            np.clip(x[idx], lo[idx], hi[idx]),
            jac,
            (lo[idx], hi[idx]),
            limit=limit,
            xtol=1.0e-10,
            gtol=1.0e-8,
        )
        x[idx] = sol.x
        C = np.zeros((len(x), len(x)))
        C[np.ix_(idx, idx)] = covar(sol.jac)
        return SimpleNamespace(
            x=x.copy(),
            C=C,
            r=sol.fun,
            sig=sig,
            cost=sol.cost,
            ok=sol.success,
            edge=bool(sol.active_mask.any()),
            model=self,
            nfev=sol.nfev,
        )


def fit_start(scene, theta, sig, keep_height, fit_limit):
    model = Model(dict(scene, keep_h=True) if keep_height else scene, theta)
    z = model.fit(sig, limit=fit_limit)
    reason = ""
    if not z.ok:
        reason = "unconverged"
    elif z.edge:
        reason = "boundary"
    elif not all(np.isfinite(a).all() for a in (z.x, z.r, z.C, z.cost)):
        reason = "nonfinite"
    else:
        J = t.jac(z)
        if not np.isfinite(J).all():
            reason = "nonfinite"
        else:
            b = np.linalg.svd(J / np.maximum(norm(J.T), 1e-12), compute_uv=False)
            if len(J) < J.shape[1] or b[-1] <= 1e-10 * b[0]:
                reason = "rank"
    return z, reason, model.x[:4]


def solve(scene, sig=None, *, focal_starts=None, max_evaluations=None):
    """Nominal weighted least squares with the old validity tests and minimum cost."""
    sig = UNIT_SIGMA if sig is None else sig
    closed, skip, n_groups, height_source = closed_start(scene)
    row = dict(
        closed_skip=skip, closed_groups=n_groups, closed_height_source=height_source
    )
    starts = [
        (str(f), initial(scene, f))
        for f in ((800, 1800) if focal_starts is None else focal_starts)
    ]
    if closed is not None:
        starts.insert(0, ("closed", closed))
    fits = []
    for label, theta in starts:
        try:
            z, reason, init = fit_start(
                scene,
                theta,
                sig,
                label == "closed",
                LIMIT if max_evaluations is None else max_evaluations,
            )
        except (np.linalg.LinAlgError, FloatingPointError, ValueError) as error:
            if isinstance(error, ValueError) and "finite" not in str(error):
                raise
            row.update(
                {
                    f"valid_{label}": False,
                    f"conv_{label}": False,
                    f"edge_{label}": False,
                    f"reason_{label}": "nonfinite",
                    f"error_{label}": str(error),
                }
            )
            fits.append((label, None, "nonfinite"))
            continue
        row.update(
            {
                f"{k}_{label}": v
                for k, v in zip(
                    (
                        "valid",
                        "conv",
                        "edge",
                        "rss",
                        "lnf",
                        "pitch",
                        "roll",
                        "lnh",
                        "nfev",
                        "reason",
                        "init_lnf",
                        "init_pitch",
                        "init_roll",
                        "init_lnh",
                    ),
                    (
                        not reason,
                        z.ok,
                        z.edge,
                        2 * z.cost,
                        *z.x[:4],
                        z.nfev,
                        reason,
                        *init,
                    ),
                )
            }
        )
        fits.append((label, z, reason))
    valid = [(label, z) for label, z, reason in fits if not reason]
    available = [(label, z) for label, z, _ in fits if z is not None]
    label, z = min(
        valid or available, key=lambda pair: pair[1].cost, default=("", None)
    )
    reasons = {reason for _, _, reason in fits}
    outcome = next(
        (
            key
            for key in ("rank", "nonfinite", "boundary", "unconverged")
            if key in reasons
        ),
        "",
    )
    row.update(
        solved=bool(valid),
        selected_start=label if valid else "",
        fit_failure="" if valid else outcome,
        lnf=z.x[0] if valid else np.nan,
        lnh=z.x[3] if valid else np.nan,
        rss=2 * z.cost if valid else np.nan,
        n_valid_starts=len(valid),
        multi=False,
        pmin=np.nan,
    )
    if valid:
        row["multi"] = any(
            2 * abs(a.cost - b.cost) <= 3.841459
            and np.max(abs(a.x[:4] - b.x[:4])) > 1e-4
            for (_, a), (_, b) in combinations(valid, 2)
        )
        tests = t.network(z)[3]
        row.update({"p_" + key: test["p"] for key, test in tests.items()})
        row.update(
            groups=len(tests),
            pmin=min((a["p"] for a in tests.values()), default=np.nan),
        )
    return z, row
