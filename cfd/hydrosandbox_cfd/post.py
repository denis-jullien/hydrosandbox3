"""Coefficients, convergence classes and wall health of a finished OpenFOAM case.

Only numpy. The functions read the OpenFOAM output files of a case folder:
`postProcessing/forcesAll`, `forcesFlap`, `residuals` and `wallSample`.

Units: U = 1, c = 1, rho = 1, slab depth 1, so q = 0.5. Sign rules:

- `cl` and `cd` follow the inflow direction. `cm` is about (0.25, 0), nose up positive.
- `ch` is positive when the hinge moment pushes the trailing edge toward the lower side.
  It is `-Mz / q`, with `Mz` about the hinge point. `ch_f = ch / (1 - hinge)^2`.
- The OpenFOAM field `wallShearStress` is the stress on the fluid. The force on the body is
  minus this stress.
"""

import math
from pathlib import Path
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

Q = 0.5  # dynamic pressure: U = 1, rho = 1
SPAN_WINDOW = 500  # iterations for the steady convergence rule
SPAN_LIMIT = 1e-5  # span limit of cl, cd, cm, ch_f in that window
DROP_LIMIT = 4.0  # orders of magnitude of each initial residual
ABS_FLOOR = 1e-5  # absolute floor of the window rule (a coefficient near 0 must settle)
TURBULENCE_RESIDUALS = (("k", "omega"), ("nuTilda",))
"""The turbulence residuals of a run: one of these sets, by its model."""
RESIDUAL_FIELDS = ("Ux", "Uy", "p", "k", "omega")
"""The residuals of a run with SST."""
ALL_RESIDUALS = (*RESIDUAL_FIELDS, "nuTilda")
COEFFICIENT_KEYS = ("cl", "cd", "cm", "ch_f")
CORNER_BAND = 0.002  # faces this close (in x) to the trailing edge are corner cells
NEAR_SEPARATION_CF = 5e-4


class Coefficients(NamedTuple):
    cl: float
    cd: float
    cm: float
    ch: float
    ch_f: float


class Steady(NamedTuple):
    converged: bool
    means: Coefficients
    half_amplitudes: Coefficients
    residual_drops: dict[str, float]
    iterations: int


class WallCheck(NamedTuple):
    ch_own: float
    yplus_mean: float
    yplus_max_away: float
    yplus_base_max: float
    reversed_x: float | None
    near_separation_x: float | None


# ---------------------------------------------------------------- coefficients


def coefficients(
    force: NDArray,
    moment_all: NDArray,
    moment_flap: NDArray,
    alpha_deg: float,
    hinge: float,
) -> Coefficients:
    """Coefficients from raw `forces` totals. Each input holds `total_x, total_y, total_z` in
    its last axis (one row, or many rows). `moment_all` is about (0.25, 0). `moment_flap` is
    about the hinge point and of the flap patch only."""
    a = math.radians(alpha_deg)
    fx, fy = force[..., 0], force[..., 1]
    cl = (-fx * math.sin(a) + fy * math.cos(a)) / Q
    cd = (fx * math.cos(a) + fy * math.sin(a)) / Q
    cm = -moment_all[..., 2] / Q
    ch = -moment_flap[..., 2] / Q
    return Coefficients(float(cl), float(cd), float(cm), float(ch), float(ch / (1.0 - hinge) ** 2))


# ---------------------------------------------------------------- file readers


def _time_dirs(folder: Path) -> list[Path]:
    """The time folders of a function object, oldest first."""
    if not folder.is_dir():
        return []
    dirs = []
    for d in folder.iterdir():
        try:
            float(d.name)
        except ValueError:
            continue
        if d.is_dir():
            dirs.append(d)
    return sorted(dirs, key=lambda d: float(d.name))


def _read_dat(path: Path) -> NDArray:
    """A `.dat` file without comment lines, as float rows. Parentheses are removed."""
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("#") or not line.strip():
            continue
        rows.append([float(v) for v in line.replace("(", " ").replace(")", " ").split()])
    return np.array(rows, float) if rows else np.zeros((0, 0))


def _merged(folder: Path, name: str) -> NDArray:
    """All restarts of one file, sorted by time. A later restart wins for a repeated time."""
    parts = [_read_dat(d / name) for d in _time_dirs(folder) if (d / name).exists()]
    parts = [p for p in parts if len(p)]
    if not parts:
        return np.zeros((0, 0))
    a = np.vstack(parts[::-1])  # newest restart first, so np.unique keeps it
    _, idx = np.unique(a[:, 0], return_index=True)
    return a[idx]


def _read_residuals(folder: Path) -> dict[str, NDArray]:
    """The `*_initial` residual columns of `solverInfo.dat`, keyed by field name, plus `it`."""
    cols: dict[str, list[tuple[float, float]]] = {}
    for d in _time_dirs(folder):
        path = d / "solverInfo.dat"
        if not path.exists():
            continue
        header: list[str] = []
        for line in path.read_text().splitlines():
            if line.startswith("#"):
                if "Time" in line:
                    header = line[1:].split()
                continue
            parts = line.split()
            if not header or len(parts) != len(header):
                continue
            t = float(parts[0])
            for j, name in enumerate(header):
                if name.endswith("_initial"):
                    cols.setdefault(name[:-8], []).append((t, float(parts[j])))
    out: dict[str, NDArray] = {}
    for name, pairs in cols.items():
        a = np.array(pairs)
        _, idx = np.unique(a[::-1, 0], return_index=True)
        a = a[::-1][idx]
        out[name] = a
    return out


def history(case_dir: Path, alpha_deg: float, hinge: float) -> dict[str, NDArray]:
    """Per-iteration coefficients and initial residuals of a steady case.

    Keys: `it`, `cl`, `cd`, `cm`, `ch`, `ch_f` and the residuals `Ux`, `Uy`, `p`, and `k` and
    `omega` or `nuTilda`.
    Only the iterations present in all files are kept."""
    pp = Path(case_dir) / "postProcessing"
    force = _merged(pp / "forcesAll", "force.dat")
    mom_all = _merged(pp / "forcesAll", "moment.dat")
    mom_flap = _merged(pp / "forcesFlap", "moment.dat")
    res = _read_residuals(pp / "residuals")
    if not len(force) or not len(mom_all) or not len(mom_flap):
        raise FileNotFoundError(f"no force output in {pp}")
    its = np.intersect1d(np.intersect1d(force[:, 0], mom_all[:, 0]), mom_flap[:, 0])
    for name in ALL_RESIDUALS:
        if name in res:
            its = np.intersect1d(its, res[name][:, 0])

    def pick(a: NDArray) -> NDArray:
        return a[np.isin(a[:, 0], its)]

    f, m, mh = pick(force), pick(mom_all), pick(mom_flap)
    a = math.radians(alpha_deg)
    fx, fy = f[:, 1], f[:, 2]
    out: dict[str, NDArray] = {
        "it": f[:, 0],
        "cl": (-fx * math.sin(a) + fy * math.cos(a)) / Q,
        "cd": (fx * math.cos(a) + fy * math.sin(a)) / Q,
        "cm": -m[:, 3] / Q,
        "ch": -mh[:, 3] / Q,
    }
    out["ch_f"] = out["ch"] / (1.0 - hinge) ** 2
    for name in ALL_RESIDUALS:
        if name in res:
            out[name] = pick(res[name])[:, 1]
    return out


# ---------------------------------------------------------------- steady class


def _cycle_mean(v: NDArray) -> float:
    """Mean over whole cycles of a periodic signal. A cycle runs from one upward crossing of the
    window mean to the next. The FFT of the detrended signal gives the dominant period; it
    checks that at least two periods fit in the window. With no cycle, the mean of the window."""
    n = len(v)
    if n < 8:
        return float(np.mean(v))
    x = np.arange(n)
    d = v - np.polyval(np.polyfit(x, v, 1), x)
    spec = np.abs(np.fft.rfft(d))
    k = int(np.argmax(spec[1:]) + 1)
    if k < 2:
        return float(np.mean(v))
    c = d - np.mean(d)
    up = np.nonzero((c[:-1] < 0.0) & (c[1:] >= 0.0))[0] + 1
    if len(up) < 2:
        return float(np.mean(v))
    return float(np.mean(v[up[0] : up[-1]]))


def classify_steady(h: dict[str, NDArray]) -> Steady:
    """The convergence class of a steady run (spec 5.4).

    Converged: over the last 500 iterations the span of `cl`, `cd`, `cm` and `ch_f` is below
    1e-5, and each initial residual is 4 orders or more below its maximum in the first 20
    iterations. The means are the last values when converged. They are the means over whole
    cycles otherwise. The half amplitudes are half the peak to peak of the last window."""
    n = len(h["it"])
    window = min(SPAN_WINDOW, n)
    spans = {k: float(np.ptp(h[k][-window:])) for k in COEFFICIENT_KEYS}
    drops: dict[str, float] = {}
    for name in ALL_RESIDUALS:
        v = h.get(name)
        if v is None or len(v) < 60:
            continue
        drops[name] = float(np.log10(np.max(v[:20]) / np.mean(v[-50:])))
    forces_ok = n >= SPAN_WINDOW and all(s < SPAN_LIMIT for s in spans.values())
    complete = {"Ux", "Uy", "p"} <= drops.keys() and any(
        drops.keys() >= set(names) for names in TURBULENCE_RESIDUALS)
    res_ok = complete and all(d >= DROP_LIMIT for d in drops.values())
    converged = forces_ok and res_ok
    keys = ("cl", "cd", "cm", "ch", "ch_f")
    if converged:
        means = [float(h[k][-1]) for k in keys]
    else:
        means = [_cycle_mean(h[k][-window:]) for k in keys]
    halves = [0.5 * float(np.ptp(h[k][-window:])) for k in keys]
    return Steady(
        converged,
        Coefficients(*means),
        Coefficients(*halves),
        drops,
        int(h["it"][-1]),
    )


# ---------------------------------------------------------------- URANS window


def settled_urans(
    t: NDArray,
    values: dict[str, NDArray],
    window: float = 0.1,
    tolerance: float = 0.001,
) -> Coefficients | None:
    """The URANS value, or `None` when the window rule fails (spec 5.4).

    The means of the last two windows must differ by less than `tolerance` of the value, or
    1e-5 absolute, whichever is larger, in each of `cl`, `cd`, `cm` and `ch_f`. The value is the
    mean of the last window. The means are over time: each value counts with the step that ends at
    it. `values` may hold `ch`; if not, `ch` is NaN."""
    t = np.asarray(t, float)
    t_end = t[-1]
    if t_end - t[0] < 2.0 * window:
        return None
    last = t > t_end - window
    prev = (t > t_end - 2.0 * window) & ~last
    step = np.diff(t, prepend=2.0 * t[0] - t[1])

    def mean(v: NDArray, rows: NDArray) -> float:
        return float(np.average(v[rows], weights=step[rows]))

    means: dict[str, float] = {}
    for k in COEFFICIENT_KEYS:
        m_last = mean(values[k], last)
        m_prev = mean(values[k], prev)
        if abs(m_last - m_prev) >= max(tolerance * abs(m_last), ABS_FLOOR):
            return None
        means[k] = m_last
    ch = mean(values["ch"], last) if "ch" in values else float("nan")
    return Coefficients(means["cl"], means["cd"], means["cm"], ch, means["ch_f"])


# ---------------------------------------------------------------- wall samples


class _Wall(NamedTuple):
    """Wall faces in loop order. Normals point into the body."""

    centre: NDArray  # (n, 2)
    length: NDArray
    normal: NDArray  # (n, 2), into the body
    tangent: NDArray  # (n, 2), toward the trailing edge
    p: NDArray
    tau: NDArray  # (n, 2), force per area on the body
    yplus: NDArray
    side: NDArray  # +1 upper, -1 lower, 0 base


def _read_raw(path: Path) -> NDArray:
    return np.loadtxt(path, comments="#", ndmin=2)


def _wall_faces(case_dir: Path) -> _Wall:
    pp = Path(case_dir) / "postProcessing" / "wallSample"
    dirs = _time_dirs(pp)
    if not dirs:
        raise FileNotFoundError(f"no wallSample output in {pp}")
    d = dirs[-1]
    p = _read_raw(d / "p_walls.raw")
    tau = _read_raw(d / "wallShearStress_walls.raw")
    yp = _read_raw(d / "yPlus_walls.raw")
    centre = p[:, :2]
    n = len(centre)
    # Chain the face centres: start at the upper trailing-edge corner, then take the nearest
    # unused centre each time. The wall is one closed loop.
    used = np.zeros(n, bool)
    first = int(np.argmax(centre[:, 0] + 10.0 * centre[:, 1] * (centre[:, 0] > 0.99)))
    order = [first]
    used[first] = True
    for _ in range(n - 1):
        dist = np.hypot(*(centre - centre[order[-1]]).T)
        dist[used] = np.inf
        j = int(np.argmin(dist))
        order.append(j)
        used[j] = True
    idx = np.array(order)
    pts = centre[idx]
    ends0 = 0.5 * (np.roll(pts, 1, axis=0) + pts)
    ends1 = 0.5 * (pts + np.roll(pts, -1, axis=0))
    seg = ends1 - ends0
    length = np.hypot(*seg.T)
    normal = np.column_stack([seg[:, 1], -seg[:, 0]]) / length[:, None]
    if np.mean(np.sum((pts.mean(axis=0) - pts) * normal, axis=1)) < 0.0:
        normal = -normal
    tangent = np.column_stack([-normal[:, 1], normal[:, 0]])
    sx = np.sign(tangent[:, 0])
    sx[sx == 0] = 1.0
    tangent = tangent * sx[:, None]
    base = np.abs(normal[:, 0]) > 0.9
    # The two arcs between the nose and the trailing edge: the one with the higher mean y is
    # the upper side.
    ile = int(np.argmin(pts[:, 0]))
    arc_a = np.arange(n) <= ile
    mean_a = float(np.mean(pts[arc_a & ~base, 1]))
    mean_b = float(np.mean(pts[~arc_a & ~base, 1]))
    sign_a = 1.0 if mean_a > mean_b else -1.0
    side = np.where(arc_a, sign_a, -sign_a)
    side[base] = 0.0
    # OpenFOAM `wallShearStress` is the stress on the fluid: the force on the body is minus it.
    return _Wall(pts, length, normal, tangent, p[idx, 3], -tau[idx, 3:5], yp[idx, 3], side)


def wall_distribution(case_dir: Path, alpha_deg: float) -> dict[str, NDArray]:
    """cp and signed cf along the wall, from the raw `wallSample` of the latest time.

    Keys: `x`, `y`, `side` (+1 upper, -1 lower, 0 base), `cp`, `cf`. `cf` is the force on the
    body along the tangent toward the trailing edge, divided by q: negative means reversed
    flow. On the base `cf` is NaN. The faces follow the wall loop. The wall values are in body
    axes, so `alpha_deg` does not change them."""
    del alpha_deg
    w = _wall_faces(case_dir)
    cf = Q**-1 * np.sum(w.tau * w.tangent, axis=1)
    cf = np.where(w.side == 0.0, np.nan, cf)
    return {
        "x": w.centre[:, 0],
        "y": w.centre[:, 1],
        "side": w.side,
        "cp": w.p / Q,
        "cf": cf,
    }


def wall_check(
    case_dir: Path, hinge_xy: tuple[float, float], alpha_deg: float, hinge: float
) -> WallCheck:
    """Health of the wall (spec 5.6): own hinge moment, y+ and the start of reversed flow.

    `ch_own` is `ch` (not `ch_f`): the moment of pressure and shear on all faces aft of the
    hinge, about the hinge point. The scan for reversed flow and near separation covers the
    flap only (spec 5.6):
    the wall faces with x > hinge x on both sides. The base and the trailing-edge corner cells
    are not scanned. `reversed_x` is the smallest x there with cf < 0. `near_separation_x` is
    the smallest x there with cf < 5e-4. Each is `None` when no face qualifies."""
    del alpha_deg, hinge
    w = _wall_faces(case_dir)
    xh, yh = hinge_xy
    aft = w.centre[:, 0] > xh
    r = w.centre - np.array([xh, yh])
    f = (w.p[:, None] * w.normal + w.tau) * w.length[:, None]  # slab depth 1
    mz = float(np.sum(r[aft, 0] * f[aft, 1] - r[aft, 1] * f[aft, 0]))
    ch_own = -mz / Q

    base = w.side == 0.0
    wall = ~base
    x_max = float(np.max(w.centre[:, 0]))
    away = wall & (w.centre[:, 0] < x_max - CORNER_BAND)
    yplus_mean = float(np.average(w.yplus[wall], weights=w.length[wall]))
    yplus_max_away = float(np.max(w.yplus[away]))
    yplus_base_max = float(np.max(w.yplus[base])) if base.any() else float("nan")

    cf = Q**-1 * np.sum(w.tau * w.tangent, axis=1)
    x = w.centre[:, 0]
    flap = away & (x > xh)  # the scan covers the flap only: no base, no corner cells
    neg = x[flap & (cf < 0.0)]
    low = x[flap & (cf < NEAR_SEPARATION_CF)]
    return WallCheck(
        ch_own,
        yplus_mean,
        yplus_max_away,
        yplus_base_max,
        float(neg.min()) if len(neg) else None,
        float(low.min()) if len(low) else None,
    )
