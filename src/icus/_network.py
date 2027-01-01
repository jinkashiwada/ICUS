"""Observation model for multiple registered clips."""

from types import SimpleNamespace
import numpy as np
from numpy import sin, cos, exp, log, arctan2
from numpy.linalg import norm
from scipy.optimize import least_squares
from ._least_squares import fit_weighted
from .camera import stack, rot, horizon, horizon_y
from .uncertainty import quality

SEEDS = (450, 850, 1500, 2600)


def jac(fun, x):
    step = 1e-6 * np.maximum(np.abs(x), 1.0)
    B = np.diag(step)
    return (fun(x + B) - fun(x - B)).T / (2 * step)


def bat(a, b):
    return (a * b).sum(-1)


def mat(A, v):
    return (A @ v[..., None])[..., 0]


def world(y):
    return np.stack([stack(cos(y), -sin(y)), stack(sin(y), cos(y))], axis=-2)


def tr(m):
    return m.swapaxes(-1, -2)


class Joint:
    def __init__(self, data, seed):
        cs = data["clips"]
        rs = self.rs = [clip.r for clip in cs]
        n = self.n = len(rs)
        self.crop_clip = data.get("vertical_principal_point_clip")
        self.crop_sd = data.get("vertical_principal_point_sd_px")
        self.map_sd = data["map_sd_m"]
        self.shift_sd = data["shift_sd_m"]
        X = []
        lo = []
        hi = []
        names = []

        def add(name, val, l=-np.inf, u=np.inf):
            vals = np.asarray(val)
            sl = np.arange(len(X), len(X) + vals.size).reshape(vals.shape)
            X.extend(vals.ravel())
            lo.extend(np.broadcast_to(l, vals.shape).ravel())
            hi.extend(np.broadcast_to(u, vals.shape).ravel())
            names.extend([name] * vals.size)
            return int(sl) if not vals.ndim else sl

        self.pp = np.array([c.pp for c in cs])
        self.scales = np.array([c.focal_scale for c in cs])
        self.xy = np.array([c.xy for c in cs])
        self.uv = np.array([c.uv for c in cs], dtype=float)
        self.f = add("log_f", log(seed), log(100), log(10000))
        if self.crop_clip is not None:
            self.crop = add("crop_z", 0.0, -np.sqrt(3), np.sqrt(3))
            self.cy = self.crop_sd
        # Starting bearing and range from oriented registered segments; no field observations.
        d = self.xy[:, 1] - self.xy[:, 0]
        side = d[:, ::-1] * [-1, 1] / norm(d, axis=1)[:, None]
        mid = self.xy.mean(1)
        f0 = seed * self.scales
        span = norm(self.uv[:, 1] - self.uv[:, 0], axis=1)
        ang = 2 * np.arctan(0.5 * span / f0)

        def align(C):
            t = self.xy - C
            err = (
                np.arctan2(
                    t[:, 0, 1] * t[:, 1, 0] - t[:, 0, 0] * t[:, 1, 1],
                    bat(t[:, 0], t[:, 1]),
                )
                - ang
            )
            return np.r_[err / ang, 0.04 * (C - mid.mean(0)) / 10]

        est = np.median(mid - side * (norm(d, axis=1) * f0 / span)[:, None], axis=0)
        C = least_squares(align, est).x
        self.C = add("C", C)
        self.h = add("h", 1.5, 0.05, 12.0)
        self.delta = add("shift", np.zeros((n, 3)))
        dc = mid - C
        uv = self.uv.mean(1) - self.pp
        yaw = arctan2(dc[:, 0], dc[:, 1]) - np.arctan(uv[:, 0] / f0)
        p = np.arctan(1.5 / norm(dc, axis=1)) - np.arctan(uv[:, 1] / f0)
        self.ypr = add(
            "angles",
            np.stack([yaw, p, np.zeros(n)], axis=-1),
            [-np.inf, -1.45, -1.2],
            [np.inf, 1.45, 1.2],
        )
        self.ctrl = add("EN", self.xy)
        # Cholesky whitening: endpoints sorted visually left to right, including RF510.
        labs = [c.map_group for c in cs]
        cov = self.map_sd**2 * (np.eye(n) + np.equal.outer(labs, labs).astype(float))
        self.whiten = np.linalg.inv(np.linalg.cholesky(cov))
        seg = []
        self.seglabels = []
        ids = []
        groups = []
        theta = []
        hsd = []
        obj = []
        oi = []
        self.olabels = []
        self.ll = []
        lines = []
        self.li = []
        self.htags = []
        for j, c in enumerate(cs):

            def edge(m, k, g):
                seg.append(m["points"])
                ids.append(j)
                groups.append(g)
                self.seglabels.append(c.r + "/" + k + "/" + str(m["number"]))

            for m in c.V:
                edge(m, "Z", -1)
            for k, (tilt_sd, mm) in c.H.items():
                for m in mm:
                    edge(m, k, len(theta))
                self.htags.append(c.r + "/" + k)
                hsd.append(np.radians(tilt_sd))
                # Find azimuth from line incidence at the starting rotation.
                uu = np.array([m["points"] for m in mm])
                a = uu.mean(1) - self.pp[j]
                s = uu[:, 1] - uu[:, 0]
                rr = rot(p[j], 0.0)[:, :2]
                t = f0[j] * rr[:2] - a[:, :, None] * rr[2]
                eq = s[:, 0, None] * t[:, 1] - s[:, 1, None] * t[:, 0]
                hvec = np.linalg.svd(eq, full_matrices=False)[2][-1]
                theta.append(arctan2(*hvec[::-1]))
            for o in c.obj:
                assert o["kind"] == "s"
                oi.append(j)
                obj.append(o["points"])
                self.olabels.append(o["id"])
            for k, q in c.lines.items():
                self.li.append(j)
                self.ll.append((c.r, k))
                lines.append(q)
        self.L = np.array(lines, float).reshape(-1, 2, 2)
        self.li = np.array(self.li, int)
        self.ids = np.array(ids, int)
        self.gs = np.array(groups, int)
        self.seg = np.array(seg, dtype=float).reshape(-1, 2, 2)
        self.s = self.seg[:, 1] - self.seg[:, 0]
        self.mid = self.seg.mean(1)
        self.theta = add("theta", theta)
        self.tilt = add("tilt", np.zeros(len(theta)))
        self.hsd = np.array(hsd)
        self.oi = np.array(oi, int)
        self.obj = np.array(obj, float).reshape(-1, 3, 2)
        self.fams, self.oc = np.unique(self.oi, return_inverse=True)
        # The point straight below each object has two free image coordinates.
        self.water = add("water", self.obj[:, 2])
        uv = (self.obj[:, 2] - self.pp[self.oi]) / f0[self.oi, None]
        z = np.maximum(0.018, np.sin(p[self.oi]) + uv[:, 1] * np.cos(p[self.oi]))
        size = (self.obj[:, 1, 1] - self.obj[:, 0, 1]) / f0[self.oi] * 1.5 / z
        self.size = add(
            "log_size", [log(np.median(size[self.oi == j])) for j in self.fams], -9, 3
        )
        self.dev = add("dev", np.zeros(len(oi)))
        self.bot = add(
            "bottom", (self.obj[:, 2, 1] - self.obj[:, 1, 1]) / f0[self.oi] * 1.5 / z
        )
        self.x = np.array(X)
        self.bounds = (np.array(lo), np.array(hi))
        self.names = np.array(names)
        self.labels = ["edge/" + s for s in self.seglabels] + [
            "tilt/" + s for s in self.htags
        ]
        for k, tt in [("base", "uv"), ("map", "EN")]:
            self.labels.extend(
                k + "/" + c.r + "/" + str(m["number"]) + "/" + t
                for c in cs
                for m in c.points
                for t in tt
            )
        self.labels.extend(
            "repeat/" + m + "/" + s
            for m in self.olabels
            for s in ["u1", "v1", "u2", "v2"]
        )
        self.labels.extend(
            "foot/" + m + "/" + s for m in self.olabels for s in ["u", "v"]
        )
        self.labels.extend("individual/" + m for m in self.olabels)
        if self.crop_clip is not None:
            self.labels.append("crop/" + self.crop_clip)
        self.labels.extend("shift/" + r + "/" + s for r in rs for s in ["E", "N", "z"])

    def camera(self, X):
        f = exp(X[:, self.clip_index]) * self.scales
        pp = np.broadcast_to(self.pp, (len(X), self.n, 2)).copy()
        if self.crop_clip is not None:
            pp[:, self.rs.index(self.crop_clip), 1] += self.cy * X[:, self.crop]
        y, p, r = X[:, self.ypr].transpose(2, 0, 1)
        sh = X[:, self.delta]
        return (
            f,
            pp,
            rot(p, r),
            world(y),
            X[:, self.C][:, None, :] + sh[:, :, :2],
            X[:, self.h, None] + sh[:, :, 2],
        )

    def evaluate(self, X, detail=False):
        X = np.atleast_2d(X)
        f, pp, O, W, C, h = self.camera(X)
        i = self.ids
        g = self.gs
        az = np.column_stack((X[:, self.theta], np.zeros(len(X))))[:, g]
        e = np.column_stack((X[:, self.tilt], np.zeros(len(X))))[:, g]
        v = stack(cos(az) * cos(e), sin(az) * cos(e), sin(e))
        v[:, g < 0] = [0, 0, 1]
        u = mat(O[:, i], v)
        t = f[:, i, None] * u[:, :, :2] - (self.mid - pp[:, i]) * u[:, :, 2:]
        den = 2 * bat(t, t) + 0.5 * u[:, :, 2] ** 2 * bat(self.s, self.s)
        edge = (self.s[:, 0] * t[:, :, 1] - self.s[:, 1] * t[:, :, 0]) / np.sqrt(
            den + 1e-20
        )
        P = X[:, self.ctrl]
        xy = (P - C[:, :, None, :]) @ tr(W)
        q = np.concatenate(
            [xy, np.broadcast_to(-h[:, :, None, None], xy.shape[:-1] + (1,))], axis=-1
        ) @ tr(O)
        pred = pp[:, :, None, :] + f[:, :, None, None] * q[..., :2] / np.maximum(
            q[..., 2:], 1e-5
        )
        ctrl = self.whiten @ (P - self.xy).reshape(len(X), self.n, 4)
        i = self.oi
        uv = X[:, self.water]
        ray = mat(
            tr(O[:, i]),
            stack(*((uv - pp[:, i]) / f[:, i, None]).transpose(2, 0, 1), 1.0),
        )
        dist = h[:, i] / np.maximum(1e-6, -ray[:, :, 2])
        base = dist[:, :, None] * ray
        z = X[:, self.bot]
        S = exp(X[:, self.size][:, self.oc] + X[:, self.dev])
        proj = (
            mat(O[:, i], base)[:, :, None, :]
            + stack(z + S, z)[..., None] * O[:, i][:, :, None, :, 2]
        )
        ob = pp[:, i, None, :] + f[:, i, None, None] * proj[..., :2] / np.maximum(
            1.0e-6, proj[..., 2:]
        )
        residuals = [
            edge,
            X[:, self.tilt] / self.hsd,
            (pred - self.uv) / 2.5,
            ctrl,
            (ob - self.obj[:, :2]) / 2.0,
            (uv - self.obj[:, 2]) / 2.5,
            X[:, self.dev] / 0.03,
        ]
        if self.crop_clip is not None:
            residuals.append(X[:, self.crop])
        residuals.append(X[:, self.delta] / self.shift_sd)
        if detail:
            return [h, q[..., 2], -ray[:, :, 2], proj[..., 2], z]
        return np.column_stack([a.reshape(len(X), -1) for a in residuals])

    def output(self, X):
        X = np.atleast_2d(X)
        f, pp, O, W, C, h = self.camera(X)
        i = self.li
        a = (self.L - pp[:, i, None, :]) / f[:, i, None, None]
        ray = np.concatenate([a, np.ones_like(a[..., :1])], axis=-1) @ O[:, i]
        d = -ray[..., 2]
        xy = (
            ray[..., :2]
            * h[:, i, None, None]
            / np.where(d[..., None] > 0, d[..., None], np.nan)
        )
        L = norm(xy[:, :, 1] - xy[:, :, 0], axis=-1)
        return np.column_stack([L, exp(X[:, self.f]), np.ones(len(X))])


def fit_start(model, max_evaluations):
    # Finite differences, optimizer settings and rank test of the archived calibration.
    opt = fit_weighted(
        lambda x: model.evaluate(x)[0],
        model.x,
        lambda x: jac(model.evaluate, x),
        model.bounds,
        limit=max_evaluations,
        xtol=1e-11,
        gtol=1e-9,
    )
    _, _, rank = quality(opt.jac)
    physical = all(
        np.all(value > 0) & np.all(np.isfinite(value))
        for value in model.evaluate(opt.x, True)[:4]
    )
    values = model.output(opt.x)[0]
    valid_lines = np.isfinite(values[:-2]) & (values[:-2] > 0)
    boundary = (opt.active_mask != 0) | ((opt.x - model.bounds[0]) < 1e-5)
    boundary |= (model.bounds[1] - opt.x) < 1e-5
    df = len(opt.fun) - rank
    return SimpleNamespace(
        model=model,
        x=opt.x,
        values=values,
        rss=2 * opt.cost,
        rank=rank,
        nres=len(opt.fun),
        df=df,
        opt_ok=opt.success,
        physical=physical,
        valid_lines=valid_lines,
        boundary=bool(boundary.any()),
    )


def configure(model, data):
    """Assign shared focal parameters before replacing readings for the fit."""
    by_clip = [clip.focal_group for clip in data["clips"]]
    groups = sorted(set(by_clip))
    extra = len(groups) - 1
    indices = [model.f, *range(len(model.x), len(model.x) + extra)]
    model.focal_groups = dict(zip(groups, indices))
    model.clip_index = np.array([model.focal_groups[name] for name in by_clip])
    if extra:
        model.x = np.r_[model.x, np.repeat(model.x[model.f], extra)]
        model.bounds = tuple(
            np.r_[b, np.repeat(b[model.f], extra)] for b in model.bounds
        )
    model.names = np.r_[model.names, ["log_f_" + name for name in groups[1:]]]
    model.names[model.f] = "log_f_" + groups[0]


class RegisteredModel(Joint):
    """Whitened observation rows for registered clips (Eqs. 10 and 11)."""

    def __init__(self, data, seed):
        self.seed = seed
        super().__init__(data, seed)
        configure(self, data)
        self.edge_sd = np.asarray(data["edge_sd_px"])
        self.uv[:] = data["baseline_px"]
        self.obj[:] = np.asarray(data["repeat_px"]).reshape(self.obj.shape)
        self.seg[:] = data["edge_px"]
        self.s = self.seg[:, 1] - self.seg[:, 0]
        self.mid = self.seg.mean(axis=1)

        pairs = data["pairs"]
        self.wide_idx = np.array(
            [self.rs.index(pair["wide"]) for pair in pairs], dtype=int
        )
        self.portrait_idx = np.array(
            [self.rs.index(pair["portrait"]) for pair in pairs], dtype=int
        )
        self.inverse = np.array([np.linalg.inv(pair["matrix"]) for pair in pairs])
        self.xs = np.array([pair["x_ends_px"] for pair in pairs])
        self.pair_position_sd = np.array([pair["position_sd_m"] for pair in pairs])
        self.pair_horizon_sd = np.array([pair["horizon_sd_px"] for pair in pairs])

    def evaluate(self, x, detail=False):
        obs = super().evaluate(x, detail)
        if detail:
            return obs
        obs[:, : len(self.edge_sd)] /= self.edge_sd
        if not len(self.wide_idx):
            return obs
        f, pp, rotation, _, en, height = self.camera(np.atleast_2d(x))
        w, p = self.wide_idx, self.portrait_idx
        de = en[:, p] - en[:, w]
        dh = height[:, p] - height[:, w]
        delta = np.concatenate((de, dh[..., None]), axis=-1)
        lines = horizon(f, pp, rotation)
        mapped = np.einsum("bpi,pij->bpj", lines[:, w], self.inverse)
        dy = horizon_y(mapped, self.xs) - horizon_y(lines[:, p], self.xs)
        # R3 uses the same weight in all pairs. Divide in pair order.
        return np.column_stack(
            (
                obs,
                (delta / self.pair_position_sd[:, None]).reshape(len(obs), -1),
                (dy / self.pair_horizon_sd[:, None]).reshape(len(obs), -1),
            )
        )


def camera_parameters(model, x):
    """Return [E, N, h (m), yaw, pitch, roll (rad), f, cx, cy (px)]."""
    x = np.atleast_2d(x)
    focal, pp, _, _, en, height = model.camera(x)
    return np.concatenate(
        (en, height[..., None], x[:, model.ypr], focal[..., None], pp), axis=-1
    )


def valid_trial(trial):
    return (
        trial.opt_ok
        and trial.physical
        and trial.rank == len(trial.x)
        and trial.df > 0
        and trial.valid_lines.all()
    )


def same_solution(trial, selected):
    model = selected.model
    delta = trial.x - selected.x
    turns = np.rint(delta[model.theta] / np.pi).astype(int)
    delta[model.theta] -= turns * np.pi
    delta[model.tilt] = (
        trial.x[model.tilt] * np.where(turns % 2, -1, 1) - selected.x[model.tilt]
    )
    yaw = model.ypr[:, 0]
    delta[yaw] -= 2 * np.pi * np.rint(delta[yaw] / (2 * np.pi))
    return bool(
        valid_trial(trial)
        and abs(trial.rss - selected.rss) <= 5e-8
        and np.max(abs(delta)) < 1e-3
        and np.max(abs(trial.values[:-2] - selected.values[:-2]), initial=0.0) < 1e-3
    )


def solve(data, starts=SEEDS, max_evaluations=500):
    trials = [
        fit_start(RegisteredModel(data, seed), max_evaluations) for seed in starts
    ]
    valid = [trial for trial in trials if valid_trial(trial)]
    if not valid:
        return None, {"solved": False, "trials": trials}
    fit = min(valid, key=lambda trial: trial.rss)
    _, factor, rank = quality(jac(fit.model.evaluate, fit.x))
    if rank != fit.rank:
        raise ValueError("Rank changed when recomputing the covariance")
    derivative = jac(fit.model.output, fit.x)
    fit.sd = np.linalg.norm(np.einsum("ij,jk->ik", derivative, factor), axis=1)
    fit.scale = np.sqrt(max(1.0, fit.rss / fit.df))
    fit.factor = factor
    fit.C = np.einsum("ij,kj->ik", factor, factor)
    fit.camera_parameters = camera_parameters(fit.model, fit.x)[0]
    camera_derivative = jac(
        lambda v: camera_parameters(fit.model, v).reshape(len(v), -1), fit.x
    )
    fit.camera_factors = np.einsum(
        "cpi,ij->cpj", camera_derivative.reshape(fit.model.n, 9, -1), factor
    )
    return fit, {
        "solved": True,
        "trials": trials,
        "same_as_selected": [same_solution(trial, fit) for trial in trials],
    }
