"""The lift of a section table, and its viscous line (lift-corrections design 6.1).

`lift_branch_of` cuts the lift of one setting of a `SectionTable` into a `LiftBranch`: the
lift coefficient on the uniform axes of the table. `read_cl` reads it (trilinear, clamped at
each axis end). `fit_viscous_line` fits, for each Reynolds node, the line of `walree1999`
eq. 2.86, `C_lv = a_v (alpha - alpha_0v + tau_v delta)`, to the table points of a window about
zero incidence and zero flap angle.

The window (`WINDOW_ALPHA_DEG`, `WINDOW_FLAP_DEG`) has no source. It is inside the range where
`walree1999` states that the line is valid, and it holds more than 10 table points. Cost if
wrong: a different window gives a different line. A check that fails refuses the table. No
value is clamped or replaced.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.section_table import SETTINGS, SectionTable
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.solver.drag_tables import (
    CONFIDENCE_NOTE,
    StripTables,
    node_cell,
    uniform_axis,
)
from hydrosandbox.solver.layout import Layout

WINDOW_ALPHA_DEG: Final = 4.0
"""The fit uses the points with an incidence from minus this to plus this (deg)."""

WINDOW_FLAP_DEG: Final = 5.0
"""The fit uses the points with a flap angle from minus this to plus this (deg)."""

FLAP_STEP_RAD: Final = math.radians(1.0)
"""The flap angle of the central difference of `strip_potential` (rad). The lattice is linear in
the flap angle for a small angle, so the step changes only the round-off."""

_EDGE = 1e-9
"""A point on the edge of the window is inside it (the axes are in rad)."""


@dataclass(frozen=True, eq=False)
class LiftBranch:
    """One setting of a table, as the lift coefficient on the uniform axes of the table.

    - `alpha0_rad`, `dalpha_rad`, `n_alpha`: the incidence axis in rad.
    - `log_re0`, `dlog_re`, `n_re`: `log10` of the Reynolds number.
    - `flap0_rad`, `dflap_rad`, `n_flap`: the flap axis in rad. The step is 1.0 for one node.
    - `cl (n_flap, n_re, n_alpha)`: the lift coefficient. Read-only.

    A branch is a computed value: it compares and hashes by identity.
    """

    alpha0_rad: float
    dalpha_rad: float
    n_alpha: int
    log_re0: float
    dlog_re: float
    n_re: int
    flap0_rad: float
    dflap_rad: float
    n_flap: int
    cl: NDArray[np.float64]

    def __post_init__(self) -> None:
        array = np.array(self.cl, dtype=np.float64)
        array.setflags(write=False)
        object.__setattr__(self, "cl", array)


@dataclass(frozen=True, eq=False)
class ViscousLine:
    """The line `C_lv = a_v (alpha - alpha_0v + tau_v delta)` of each Reynolds node.

    - `a_v (n_re,)`: the lift slope, per rad.
    - `alpha_0v (n_re,)`: the zero-lift angle, rad.
    - `tau_v (n_re,)`: the flap efficiency. NaN when the table has one flap node.
    - `notes`: build notes (a point of the window with a low confidence).
    """

    a_v: NDArray[np.float64]
    alpha_0v: NDArray[np.float64]
    tau_v: NDArray[np.float64]
    notes: tuple[str, ...]

    def __post_init__(self) -> None:
        for name in ("a_v", "alpha_0v", "tau_v"):
            array = np.array(getattr(self, name), dtype=np.float64)
            array.setflags(write=False)
            object.__setattr__(self, name, array)


def lift_branch_of(table: SectionTable, setting: str) -> LiftBranch:
    """The lift branch of `setting` (one of `SETTINGS`) of `table`. Raise `InvalidDefinition`
    when the setting is unknown or an axis is not uniform."""
    if setting not in SETTINGS:
        raise InvalidDefinition(
            f"lift branch: setting {setting!r} is not one of {SETTINGS}", data={"setting": setting}
        )
    s = SETTINGS.index(setting)
    alpha0, dalpha = uniform_axis(np.radians(table.alpha_deg), "alpha_deg", "lift branch")
    log_re0, dlog_re = uniform_axis(np.log10(table.re), "re", "lift branch")
    flap0, dflap = uniform_axis(table.flap_rad, "flap_rad", "lift branch")
    return LiftBranch(
        alpha0_rad=alpha0,
        dalpha_rad=dalpha,
        n_alpha=table.alpha_deg.size,
        log_re0=log_re0,
        dlog_re=dlog_re,
        n_re=table.re.size,
        flap0_rad=flap0,
        dflap_rad=dflap,
        n_flap=table.flap_rad.size,
        cl=table.cl[s],
    )


def fit_viscous_line(branch: LiftBranch, confidence: NDArray[np.float64], name: str) -> ViscousLine:
    """The viscous line of each Reynolds node of `branch`.

    Rule (`walree1999` eq. 2.86): for one Reynolds node, least squares of
    `cl = A alpha + B flap + C` over the table points with `|alpha| <= WINDOW_ALPHA_DEG` and
    `|flap| <= WINDOW_FLAP_DEG`. Then `a_v = A`, `alpha_0v = -C / A`, `tau_v = B / A`. With one
    flap node the fit is `cl = A alpha + C` and `tau_v` is NaN.

    `confidence (n_flap, n_re, n_alpha)` is the confidence of the same setting. A point of the
    window below `CONFIDENCE_NOTE` gives a note that names `name`, the Reynolds node, the
    incidence, the flap angle and the confidence. Raise `InvalidDefinition` when `a_v <= 0`, when
    `tau_v <= 0` (more than one flap node), when the window holds too few points or a point
    that is not finite. No value is clamped or replaced.
    """
    if confidence.shape != branch.cl.shape:
        raise InvalidDefinition(
            f"lift fit: {name}: the confidence has shape {confidence.shape}, the lift has "
            f"{branch.cl.shape}",
            data={"table": name},
        )
    alpha = branch.alpha0_rad + branch.dalpha_rad * np.arange(branch.n_alpha)
    flap = branch.flap0_rad + branch.dflap_rad * np.arange(branch.n_flap)
    if branch.n_flap == 1:
        flap = np.zeros(1)
    in_alpha = np.abs(alpha) <= math.radians(WINDOW_ALPHA_DEG) + _EDGE
    in_flap = np.abs(flap) <= math.radians(WINDOW_FLAP_DEG) + _EDGE
    fit_flap = int(in_flap.sum()) > 1 and branch.n_flap > 1
    if branch.n_flap > 1 and not fit_flap:
        raise InvalidDefinition(
            f"lift fit: {name}: fewer than two flap nodes inside +-{WINDOW_FLAP_DEG:g} deg",
            data={"table": name},
        )
    ia, jf = np.nonzero(in_alpha)[0], np.nonzero(in_flap)[0]
    if ia.size < 2:
        raise InvalidDefinition(
            f"lift fit: {name}: fewer than two incidence nodes inside +-{WINDOW_ALPHA_DEG:g} deg",
            data={"table": name},
        )
    grid_f, grid_a = np.meshgrid(jf, ia, indexing="ij")
    grid_f, grid_a = grid_f.ravel(), grid_a.ravel()
    columns = [alpha[grid_a]]
    if fit_flap:
        columns.append(flap[grid_f])
    columns.append(np.ones(grid_a.size))
    design = np.stack(columns, axis=1)
    a_v = np.zeros(branch.n_re)
    alpha_0v = np.zeros(branch.n_re)
    tau_v = np.full(branch.n_re, np.nan)
    notes: list[str] = []
    for r in range(branch.n_re):
        node = 10.0 ** (branch.log_re0 + branch.dlog_re * r)
        cl = branch.cl[grid_f, r, grid_a]
        if not np.all(np.isfinite(cl)):
            raise InvalidDefinition(
                f"lift fit: {name}: Reynolds node {node:.4g}: a lift value in the window is not "
                "a number",
                data={"table": name, "re": node},
            )
        conf = confidence[grid_f, r, grid_a]
        for k in np.nonzero(conf < CONFIDENCE_NOTE)[0]:
            notes.append(
                f"lift fit: {name}: Reynolds node {node:.4g}, incidence "
                f"{math.degrees(alpha[grid_a[k]]):.3g} deg, flap "
                f"{math.degrees(flap[grid_f[k]]):.3g} deg: the confidence is {conf[k]:.3g}, "
                f"below {CONFIDENCE_NOTE:g}; the viscous line there is not reliable"
            )
        coefficient = np.linalg.lstsq(design, cl, rcond=None)[0]
        slope, offset = float(coefficient[0]), float(coefficient[-1])
        if not slope > 0.0:
            raise InvalidDefinition(
                f"lift fit: {name}: Reynolds node {node:.4g}: a_v = {slope:.4g} per rad, it "
                "must be greater than 0",
                data={"table": name, "re": node, "a_v": slope},
            )
        a_v[r], alpha_0v[r] = slope, -offset / slope
        if fit_flap:
            efficiency = float(coefficient[1]) / slope
            if not efficiency > 0.0:
                raise InvalidDefinition(
                    f"lift fit: {name}: Reynolds node {node:.4g}: tau_v = {efficiency:.4g}, it "
                    "must be greater than 0",
                    data={"table": name, "re": node, "tau_v": efficiency},
                )
            tau_v[r] = efficiency
    return ViscousLine(a_v=a_v, alpha_0v=alpha_0v, tau_v=tau_v, notes=tuple(notes))


def read_cl(
    branch: LiftBranch, alpha_rad: ArrayLike, log_re: ArrayLike, flap_rad: ArrayLike
) -> NDArray[np.float64]:
    """The lift coefficient at the incidence `alpha_rad`, `log10` of the Reynolds number `log_re`
    and the flap angle `flap_rad`, for three arrays of one shape. Trilinear in the three axes.
    A position outside an axis is clamped to the end node, so a table is never read outside its
    axes. A position that is not a number gives NaN."""
    a, r, f = np.broadcast_arrays(
        np.asarray(alpha_rad, dtype=np.float64),
        np.asarray(log_re, dtype=np.float64),
        np.asarray(flap_rad, dtype=np.float64),
    )
    bad = np.isnan(a) | np.isnan(r) | np.isnan(f)
    x = np.clip(
        np.where(bad, 0.0, (a - branch.alpha0_rad) / branch.dalpha_rad), 0, branch.n_alpha - 1
    )
    y = np.clip(np.where(bad, 0.0, (r - branch.log_re0) / branch.dlog_re), 0, branch.n_re - 1)
    z = np.clip(np.where(bad, 0.0, (f - branch.flap0_rad) / branch.dflap_rad), 0, branch.n_flap - 1)
    a0, a1, wa = node_cell(x, branch.n_alpha)
    r0, r1, wr = node_cell(y, branch.n_re)
    f0, f1, wf = node_cell(z, branch.n_flap)
    out = np.zeros(a.shape)
    for fi, wfi in ((f0, 1.0 - wf), (f1, wf)):
        for ri, wri in ((r0, 1.0 - wr), (r1, wr)):
            for ai, wai in ((a0, 1.0 - wa), (a1, wa)):
                out += wfi * wri * wai * branch.cl[fi, ri, ai]
    return np.where(bad, np.nan, out)


def _strip_frames(lay: Layout) -> tuple[NDArray, NDArray, NDArray, NDArray, NDArray]:
    """The chord plane of each strip and the places of its rings in it.

    Gives `(first, count, x_vortex, x_colloc, axes)`: for each strip the first ring and the
    ring count; for each ring the place of its vortex (the middle of its leading segment, the
    quarter point of the panel) and of its collocation point (the three-quarter point) along the
    chord, from the leading edge; and for each strip the chord direction `e_c` (leading edge to
    trailing edge) and the direction `e_n` toward the upper side, as `axes (S, 2, 3)`.
    The leading edge of a strip is the quarter point moved forward by half of the distance from
    the quarter point to the three-quarter point of its first ring (the panel chord is twice
    that distance).
    """
    count = lay.ring_chord_index[lay.te_ring] + 1
    first = lay.te_ring - count + 1
    vortex = 0.5 * (lay.corners[:, 0] + lay.corners[:, 1])
    lead = vortex[first] - 0.5 * (lay.collocation[first] - vortex[first])
    e_c = 0.5 * (lay.te_nodes[:, 0] + lay.te_nodes[:, 1]) - lead
    e_c /= np.linalg.norm(e_c, axis=1, keepdims=True)
    mean_n = np.add.reduceat(lay.normals, first, axis=0)
    e_n = mean_n - np.sum(mean_n * e_c, axis=1, keepdims=True) * e_c
    e_n /= np.linalg.norm(e_n, axis=1, keepdims=True)
    strip = lay.ring_strip
    x_vortex = np.sum((vortex - lead[strip]) * e_c[strip], axis=1)
    x_colloc = np.sum((lay.collocation - lead[strip]) * e_c[strip], axis=1)
    return first, count, x_vortex, x_colloc, np.stack((e_c, e_n), axis=1)


def _zero_lift_angles(
    first: NDArray, count: NDArray, x_vortex: NDArray, x_colloc: NDArray,
    axes: NDArray, ring_normals: NDArray, ring_strip: NDArray,
) -> NDArray[np.float64]:
    """The incidence of zero total circulation of each strip, from the normals `ring_normals`."""
    n_x = np.sum(ring_normals * axes[ring_strip, 0], axis=1)
    n_z = np.sum(ring_normals * axes[ring_strip, 1], axis=1)
    size = np.hypot(n_x, n_z)  # the part out of the chord plane is dropped
    n_x, n_z = n_x / size, n_z / size
    out = np.empty(count.size)
    for rings in np.unique(count):
        rows = np.flatnonzero(count == rings)
        at = first[rows][:, None] + np.arange(rings)[None, :]
        # katz1991 11.1.1: a point vortex of strength G at x_v gives, at x_c, the normal
        # velocity -G / (2 pi (x_c - x_v)) (unit speed, G positive for positive lift).
        gap = x_colloc[at][:, :, None] - x_vortex[at][:, None, :]
        influence = -n_z[at][:, :, None] / (2.0 * np.pi * gap)
        # No normal flow, linear in the incidence: -n_x - alpha n_z = influence . G.
        gamma_camber = np.linalg.solve(influence, -n_x[at][:, :, None])[:, :, 0]
        gamma_alpha = np.linalg.solve(influence, -n_z[at][:, :, None])[:, :, 0]
        out[rows] = -gamma_camber.sum(axis=1) / gamma_alpha.sum(axis=1)
    return out


def strip_potential(lay: Layout) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The potential zero-lift angle `alpha_0p` (rad) and flap efficiency `tau_p` of each strip.

    Both come from a 2-D discrete vortex lattice of the strip itself (`katz1991` 11.1.1): its
    chordwise rings, in the chord plane of the strip, with one point vortex at the quarter
    point and the collocation point at the three-quarter point of each ring. The normal of each
    ring is its normal projected on the chord plane (unit length). The 2-D slope is not fitted:
    the lift slope is `2 pi` (see `walree1999` eq. 2.86). `alpha_0p` is the incidence for which
    the total circulation is zero. `tau_p = -d alpha_0 / d delta` is the central difference of
    that angle at the flap angles +1 and -1 degree, with the kinematic normals of the rings
    behind the hinge (`Layout.geometry`). So `tau_p` is positive for a flap that lowers the
    trailing edge. It is NaN for a strip with no flap.

    No source: the use of the strip's own lattice (the choice of the design, 6.1) in place of
    thin-wing values of `walree1999`. Cost if wrong: this one function changes. A swept hinge
    turns the normals out of the chord plane: the part out of the plane is dropped.
    """
    first, count, x_vortex, x_colloc, axes = _strip_frames(lay)
    rows = (first, count, x_vortex, x_colloc, axes)
    alpha_0p = _zero_lift_angles(*rows, lay.normals, lay.ring_strip)
    tau_p = np.full(count.size, np.nan)
    if lay.flap_signals:
        up = lay.geometry({s: FLAP_STEP_RAD for s in lay.flap_signals}).normals_kinematic
        down = lay.geometry({s: -FLAP_STEP_RAD for s in lay.flap_signals}).normals_kinematic
        plus = _zero_lift_angles(*rows, up, lay.ring_strip)
        minus = _zero_lift_angles(*rows, down, lay.ring_strip)
        tau_p = np.where(lay.strip_flap >= 0, -(plus - minus) / (2.0 * FLAP_STEP_RAD), np.nan)
    return alpha_0p, tau_p


_AXES_FLOAT = ("alpha0_rad", "dalpha_rad", "log_re0", "dlog_re", "flap0_rad", "dflap_rad")
_AXES_INT = ("n_alpha", "n_re", "n_flap")
_ARRAYS = (
    *_AXES_FLOAT, *_AXES_INT, "cl", "a_v", "alpha_0v", "tau_v", "strip_table", "strip_mix",
    "alpha_0p", "tau_p",
)


@dataclass(frozen=True, eq=False)
class StripLift:
    """The lift tables of the strips of a simulator, in the form that the engines read (host,
    fp64). `T` is the number of tables of the `Solve`, `S` the number of strips, `Fmax`, `Rmax`
    and `Amax` the largest flap, Reynolds and incidence counts.

    - `mode`: `"factors"` (part A) or `"coupled"` (part A, then part B). `passes`: the `K` of
      part B (`Solve.lift_passes`).
    - `alpha0_rad, dalpha_rad, log_re0, dlog_re, flap0_rad, dflap_rad` `(T,)`: the axes of
      `LiftBranch` for each table. `n_alpha, n_re, n_flap` `(T,)` int.
    - `cl (T, Fmax, Rmax, Amax)`: the lift of `LiftBranch` of the chosen setting. A table with
      fewer cells repeats its last cell.
    - `a_v, alpha_0v, tau_v` `(T, Rmax)`: the viscous line of each Reynolds node
      (`fit_viscous_line`). NaN for a table that no strip uses (its fit is not made).
    - `strip_table (S, 2)` int and `strip_mix (S,)`: the two tables of each strip and the weight
      of the second, as in `StripTables`.
    - `alpha_0p, tau_p` `(S,)`: the potential zero-lift angle and flap efficiency of each strip
      (`strip_potential`). `tau_p` is NaN for a strip with no flap.
    - `viscosity_m2s`: the kinematic viscosity.

    The arrays are read-only. The record is a computed value: it compares and hashes by identity.
    """

    mode: Literal["factors", "coupled"]
    passes: int
    alpha0_rad: NDArray[np.float64]
    dalpha_rad: NDArray[np.float64]
    n_alpha: NDArray[np.int64]
    log_re0: NDArray[np.float64]
    dlog_re: NDArray[np.float64]
    n_re: NDArray[np.int64]
    flap0_rad: NDArray[np.float64]
    dflap_rad: NDArray[np.float64]
    n_flap: NDArray[np.int64]
    cl: NDArray[np.float64]
    a_v: NDArray[np.float64]
    alpha_0v: NDArray[np.float64]
    tau_v: NDArray[np.float64]
    strip_table: NDArray[np.int64]
    strip_mix: NDArray[np.float64]
    alpha_0p: NDArray[np.float64]
    tau_p: NDArray[np.float64]
    viscosity_m2s: float

    def __post_init__(self) -> None:
        for name in _ARRAYS:
            array = np.array(getattr(self, name))
            array.setflags(write=False)
            object.__setattr__(self, name, array)


@dataclass(frozen=True)
class StripFactors:
    """The factors of part A for each strip (design 6.2), each `(S,)`: the slope factor `f_s`,
    the flap factor `f_d`, the camber incidence `incidence_rad = alpha_0p - alpha_0v` (rad), and
    `clamped` True where the Reynolds number is outside the axis of a table that the strip uses
    (the value is the one of the end node)."""

    f_s: NDArray[np.float64]
    f_d: NDArray[np.float64]
    incidence_rad: NDArray[np.float64]
    clamped: NDArray[np.bool_]


def _pad(array: NDArray[np.float64], shape: tuple[int, ...]) -> NDArray[np.float64]:
    """`array` with its last cell repeated on each axis up to `shape`."""
    extra = [(0, want - have) for want, have in zip(shape, array.shape, strict=True)]
    return np.pad(array, extra, mode="edge")


def strip_lift(
    craft: Craft, lay: Layout, solve: Solve, tables: StripTables
) -> tuple[StripLift | None, tuple[str, ...]]:
    """The lift record of the strips of `lay`, and the build notes.

    `tables` is the result of `strip_tables` for the same `solve` (it holds the table match of
    each strip). Returns `(None, ())` when `solve.lift` is `"lattice"`. Else, for the setting
    `solve.transition` (decision D2), the lift branch and the viscous line of each table that a
    strip uses (`fit_viscous_line`), and the potential values of the strips
    (`strip_potential`). The notes are the notes of the fits (a point of the window with a
    confidence below `CONFIDENCE_NOTE`), in the order of the tables. A fit that fails refuses
    the table (`InvalidDefinition`, naming the section, the Reynolds node and the value).
    A `solve` with no tables is refused (`InvalidDefinition`).
    """
    found = solve.tables
    if found is None or isinstance(found, str):
        raise InvalidDefinition(
            f"lift: the solve has no section tables (tables={found!r})", data={"field": "tables"}
        )
    if solve.lift == "lattice":
        return None, ()
    setting = SETTINGS.index(solve.transition)
    branches = [lift_branch_of(table, solve.transition) for table in found]
    used = sorted({int(i) for i in tables.strip_table.ravel()})
    res = max(b.n_re for b in branches)
    a_v = np.full((len(found), res), np.nan)
    alpha_0v = np.full((len(found), res), np.nan)
    tau_v = np.full((len(found), res), np.nan)
    notes: list[str] = []
    for index in used:
        table, branch = found[index], branches[index]
        fit = fit_viscous_line(
            branch, table.confidence[setting], f"section {table.name!r} ({table.section})"
        )
        a_v[index, : branch.n_re] = fit.a_v
        alpha_0v[index, : branch.n_re] = fit.alpha_0v
        tau_v[index, : branch.n_re] = fit.tau_v
        # A cell that a table does not have repeats its last cell.
        for out in (a_v, alpha_0v, tau_v):
            out[index, branch.n_re :] = out[index, branch.n_re - 1]
        notes.extend(fit.notes)
    shape = (
        max(b.n_flap for b in branches), res, max(b.n_alpha for b in branches)
    )
    alpha_0p, tau_p = strip_potential(lay)
    lift = StripLift(
        mode=solve.lift,
        passes=solve.lift_passes,
        alpha0_rad=np.array([b.alpha0_rad for b in branches]),
        dalpha_rad=np.array([b.dalpha_rad for b in branches]),
        n_alpha=np.array([b.n_alpha for b in branches], dtype=np.int64),
        log_re0=np.array([b.log_re0 for b in branches]),
        dlog_re=np.array([b.dlog_re for b in branches]),
        n_re=np.array([b.n_re for b in branches], dtype=np.int64),
        flap0_rad=np.array([b.flap0_rad for b in branches]),
        dflap_rad=np.array([b.dflap_rad for b in branches]),
        n_flap=np.array([b.n_flap for b in branches], dtype=np.int64),
        cl=np.stack([_pad(b.cl, shape) for b in branches]),
        a_v=a_v,
        alpha_0v=alpha_0v,
        tau_v=tau_v,
        strip_table=tables.strip_table,
        strip_mix=tables.strip_mix,
        alpha_0p=alpha_0p,
        tau_p=tau_p,
        viscosity_m2s=solve.viscosity_m2s,
    )
    return lift, tuple(notes)


def _mix_flap_efficiency(
    first: NDArray[np.float64], second: NDArray[np.float64], mix: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The mix of two flap efficiencies. Where one of the two is NaN (a table with no flap) the
    other one is used. NaN where both are NaN."""
    both = (1.0 - mix) * first + mix * second
    return np.where(np.isnan(first), second, np.where(np.isnan(second), first, both))


def read_factors(
    lift: StripLift, speed_ms: ArrayLike, chord_m: ArrayLike
) -> StripFactors:
    """The factors of part A of each strip at the speed `speed_ms` of the flow at the strip and
    the chord `chord_m` of the strip (`(S,)` each).

    Rule (`walree1999` eq. 2.86 to 2.88; design 6.2): the Reynolds number is
    `|speed| chord / viscosity`. For each of the two tables of a strip `a_v`, `alpha_0v` and
    `tau_v` are read linearly in `log10` of the Reynolds number, clamped at the end of the
    axis; then the two values mix linearly with `strip_mix`. Then `f_s = a_v / (2 pi)`,
    `f_d = tau_v / tau_p` (1 for a strip with no flap, where `tau_p` is NaN) and
    `incidence_rad = alpha_0p - alpha_0v`. A speed of 0 gives the lowest Reynolds node (no
    division by zero).

    The mix of `tau_v` where one table has NaN (no flap) uses the value of the other table. No
    source: the design gives no rule for a strip between a section with a flap and one with no
    flap. Cost if wrong: the flap factor of such a strip is off. The match of the strips
    (`match_strips`) refuses a table with no flap on a strip with a flap, so the case is rare.
    """
    speed = np.asarray(speed_ms, dtype=np.float64)
    chord = np.asarray(chord_m, dtype=np.float64)
    reynolds = np.abs(speed) * chord / lift.viscosity_m2s
    log_re = np.log10(np.maximum(reynolds, 1e-300))
    count = lift.strip_mix.size
    values = np.zeros((3, 2, count))  # a_v, alpha_0v, tau_v; first and second table
    outside = np.zeros((2, count), dtype=bool)
    for column in range(2):
        tables = lift.strip_table[:, column]
        for table in np.unique(tables):
            rows = tables == table
            n = int(lift.n_re[table])
            x = (log_re[rows] - lift.log_re0[table]) / lift.dlog_re[table]
            outside[column, rows] = (x < -_EDGE) | (x > n - 1 + _EDGE)
            i0, i1, w = node_cell(np.clip(x, 0, n - 1), n)
            for k, name in enumerate(("a_v", "alpha_0v", "tau_v")):
                line = getattr(lift, name)[table]
                values[k, column, rows] = (1.0 - w) * line[i0] + w * line[i1]
    mix = lift.strip_mix
    a_v = (1.0 - mix) * values[0, 0] + mix * values[0, 1]
    alpha_0v = (1.0 - mix) * values[1, 0] + mix * values[1, 1]
    tau_v = _mix_flap_efficiency(values[2, 0], values[2, 1], mix)
    ratio = np.divide(tau_v, lift.tau_p, out=np.ones(count), where=~np.isnan(lift.tau_p))
    f_d = np.where(np.isnan(lift.tau_p), 1.0, ratio)
    # A table with no weight in the mix does not set the flag (a step run reads one table twice).
    clamped = (outside[0] & (mix < 1.0)) | (outside[1] & (mix > 0.0))
    return StripFactors(
        f_s=a_v / (2.0 * math.pi),
        f_d=f_d,
        incidence_rad=lift.alpha_0p - alpha_0v,
        clamped=clamped,
    )
