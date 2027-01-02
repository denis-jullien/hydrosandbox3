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

Part B (`lift="coupled"`) reads the lift with its highest and its lowest value brought to
`roskam2004` eq. 8.3 (`hydrosandbox.definition.section_stall`), for a table of our maker. The line
of part A, the drag and the kept table stay as the tool gave them.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal, NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil
from hydrosandbox.definition.section_stall import (
    corrected,
    corrected_sweeps,
    past_stall,
    stall_shape,
)
from hydrosandbox.definition.section_table import SETTINGS, SectionTable
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.solver import stall_delay
from hydrosandbox.solver.drag_tables import (
    CONFIDENCE_NOTE,
    StripTables,
    node_cell,
    section_id,
    strip_runs,
    uniform_axis,
)
from hydrosandbox.solver.layout import Geometry, Layout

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
    - `cl`, `cd` `(n_flap, n_re, n_alpha)`: the lift and the drag coefficient. Read-only.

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
    cd: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("cl", "cd"):
            array = np.array(getattr(self, name), dtype=np.float64)
            array.setflags(write=False)
            object.__setattr__(self, name, array)


@dataclass(frozen=True, eq=False)
class ViscousLine:
    """The line `C_lv = a_v (alpha - alpha_0v + tau_v delta)` of each Reynolds node.

    - `a_v (n_re,)`: the lift slope, per rad.
    - `alpha_0v (n_re,)`: the zero-lift angle, rad.
    - `tau_v (n_re,)`: the flap efficiency. NaN when the table has one flap node.
    - `notes`: the health lines of a point of the window with a low confidence
      (`LIFT_FIT_LOW_CONFIDENCE_KIND`); the build makes them build notes.
    """

    a_v: NDArray[np.float64]
    alpha_0v: NDArray[np.float64]
    tau_v: NDArray[np.float64]
    notes: tuple[HealthLine, ...]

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
        cd=table.cd[s],
    )


LIFT_FIT_LOW_CONFIDENCE_KIND = Kind("lift_fit_low_confidence")
"""The kind of the note of `fit_viscous_line` for a point of the window with a confidence below
`CONFIDENCE_NOTE`. Its subject: the name and the section of the table (as in the subject of
`DRAG_TABLE_LOW_CONFIDENCE_KIND`, with no part), then the cell. No number."""


def fit_viscous_line(branch: LiftBranch, confidence: NDArray[np.float64], name: str, *,
                     section: tuple[str, str]) -> ViscousLine:
    """The viscous line of each Reynolds node of `branch`.

    Rule (`walree1999` eq. 2.86): for one Reynolds node, least squares of
    `cl = A alpha + B flap + C` over the table points with `|alpha| <= WINDOW_ALPHA_DEG` and
    `|flap| <= WINDOW_FLAP_DEG`. Then `a_v = A`, `alpha_0v = -C / A`, `tau_v = B / A`. With one
    flap node the fit is `cl = A alpha + C` and `tau_v` is NaN.

    `confidence (n_flap, n_re, n_alpha)` is the confidence of the same setting. A point of the
    window below `CONFIDENCE_NOTE` gives a note (`LIFT_FIT_LOW_CONFIDENCE_KIND`) that names
    `name`, the Reynolds node, the incidence, the flap angle and the confidence. `section` is the
    name and the section of the table (`SectionTable.name`, `SectionTable.section`). The subject
    of the note is `section` and the cell (the Reynolds node, the incidence and the flap angle
    in the format of the text). Raise `InvalidDefinition` when `a_v <= 0`, when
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
    notes: list[HealthLine] = []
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
            cell = (f"{node:.4g}", f"{math.degrees(alpha[grid_a[k]]):.3g}",
                    f"{math.degrees(flap[grid_f[k]]):.3g}")
            notes.append(LIFT_FIT_LOW_CONFIDENCE_KIND.line(
                f"lift fit: {name}: Reynolds node {cell[0]}, incidence {cell[1]} deg, flap "
                f"{cell[2]} deg: the confidence is {conf[k]:.3g}, below {CONFIDENCE_NOTE:g}; "
                "the viscous line there is not reliable",
                subject=(*section, *cell),
            ))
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
    out = _trilinear(branch.cl, x, y, z, (branch.n_flap, branch.n_re, branch.n_alpha))
    return np.where(bad, np.nan, out)


def _trilinear(
    cl: NDArray[np.float64], x: NDArray[np.float64], y: NDArray[np.float64],
    z: NDArray[np.float64], counts: tuple[int, int, int],
) -> NDArray[np.float64]:
    """The trilinear read of `cl (n_flap, n_re, n_alpha)` at the node positions `x` (incidence),
    `y` (Reynolds) and `z` (flap), each clipped to its axis already. `counts`: the three node
    counts `(n_flap, n_re, n_alpha)` of the table (a padded table can have more cells)."""
    a0, a1, wa = node_cell(x, counts[2])
    r0, r1, wr = node_cell(y, counts[1])
    f0, f1, wf = node_cell(z, counts[0])
    out = np.zeros(x.shape)
    for fi, wfi in ((f0, 1.0 - wf), (f1, wf)):
        for ri, wri in ((r0, 1.0 - wr), (r1, wr)):
            for ai, wai in ((a0, 1.0 - wa), (a1, wa)):
                out += wfi * wri * wai * cl[fi, ri, ai]
    return out


def strip_frames(lay: Layout, at: Geometry | None = None
                 ) -> tuple[NDArray, NDArray, NDArray, NDArray, NDArray]:
    """The chord plane of each strip and the places of its rings in it, at zero joint angles or at
    the geometry `at`.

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
    geo = lay if at is None else at
    vortex = 0.5 * (geo.corners[:, 0] + geo.corners[:, 1])
    lead = vortex[first] - 0.5 * (geo.collocation[first] - vortex[first])
    e_c = 0.5 * (geo.te_nodes[:, 0] + geo.te_nodes[:, 1]) - lead
    e_c /= np.linalg.norm(e_c, axis=1, keepdims=True)
    mean_n = np.add.reduceat(geo.normals, first, axis=0)
    e_n = mean_n - np.sum(mean_n * e_c, axis=1, keepdims=True) * e_c
    e_n /= np.linalg.norm(e_n, axis=1, keepdims=True)
    strip = lay.ring_strip
    x_vortex = np.sum((vortex - lead[strip]) * e_c[strip], axis=1)
    x_colloc = np.sum((geo.collocation - lead[strip]) * e_c[strip], axis=1)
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

    No source: the small-disturbance form on the chord line. The vortex and collocation points
    are on the chord line (the offset of the camber line is dropped), and the onset is
    `(1, alpha)`, linear in the incidence. So the ratio of the two circulations is
    `tan alpha_0` of an onset `(cos alpha, sin alpha)`, and this function gives it as
    `alpha_0`: about 0.2 % larger at `|alpha_0|` 0.08 rad (`0.08 / atan(0.08)` is 1.0021; a
    camber of 0.04 of the chord, `katz1991` eq. 5.87). Cost if wrong: the added incidence of part
    A (`alpha_0p - alpha_0v`) is wrong by the same part of `alpha_0p`, about 2e-4 rad at
    0.08 rad.
    """
    first, count, x_vortex, x_colloc, axes = strip_frames(lay)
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
    *_AXES_FLOAT, *_AXES_INT, "cl", "cd", "attached_rad", "a_v", "alpha_0v", "tau_v", "strip_table",
    "strip_mix", "alpha_0p", "tau_p", "separation", "gain", "zero_rad", "axes", "panel",
    "panel_turn",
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
      fewer cells repeats its last cell. `cd`, the same shape: the drag at the same nodes; only
      part B reads it (`table_cd`).
    - `attached_rad (T, Fmax, Rmax, 2)`: the limit incidences of the attached branch of each
      table at each flap and Reynolds node (`attached_nodes`), made one time at build; the
      stall test of part B reads them on the two engines (ruling R18 of the lift-corrections
      plan).
    - `a_v, alpha_0v, tau_v` `(T, Rmax)`: the viscous line of each Reynolds node
      (`fit_viscous_line`). NaN for a table that no strip uses (its fit is not made).
    - `strip_table (S, 2)` int and `strip_mix (S,)`: the two tables of each strip and the weight
      of the second, as in `StripTables`.
    - `alpha_0p, tau_p` `(S,)`: the potential zero-lift angle and flap efficiency of each strip
      (`strip_potential`). `tau_p` is NaN for a strip with no flap.
    - `separation`, `gain` (the shape of `cl`) and `zero_rad (T, Fmax, Rmax)`: the cells of the
      stall delay of part B (`stall_delay.section_cells`); zeros with `"factors"`.
    - `axes (S, 2, 3)`: the directions `e_c` and `e_n` of each strip at zero joint angles
      (`strip_frames`). `panel (S,)`: the flap row of the moving panel that holds the strip, or
      -1. `panel_turn (S,)`: the pitch angle of the strip for one unit of that panel angle
      (positive toward more incidence). The pitch rate of the stall delay reads them.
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
    cd: NDArray[np.float64]
    attached_rad: NDArray[np.float64]
    a_v: NDArray[np.float64]
    alpha_0v: NDArray[np.float64]
    tau_v: NDArray[np.float64]
    strip_table: NDArray[np.int64]
    strip_mix: NDArray[np.float64]
    alpha_0p: NDArray[np.float64]
    tau_p: NDArray[np.float64]
    separation: NDArray[np.float64]
    gain: NDArray[np.float64]
    zero_rad: NDArray[np.float64]
    axes: NDArray[np.float64]
    panel: NDArray[np.int64]
    panel_turn: NDArray[np.float64]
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


def _flap_effects(craft: Craft) -> list[float]:
    """`Flap.lift_effect` of each row of `Layout.flap_signals`: by part, the flaps in the order of
    `Foil.flaps`, then the moving panels (1; `strip_flap` of their strips is -1)."""
    effects: list[float] = []
    for part in craft.lifting_parts():
        if isinstance(part, Foil):
            effects += [flap.lift_effect for flap in part.flaps] + [1.0] * len(part.panels)
    return effects


def _rows_of_effects(
    craft: Craft, lay: Layout, strip_table: NDArray[np.int64], tables: int
) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.float64]]:
    """The rows of the lift record: `strip_table (S, 2)` of the rows, and the table and the lift
    effect of each row.

    The rows start with the `tables` tables at the effect 1. Each other pair (table, lift effect)
    of a strip adds one row, in order of first use. So a craft with sealed flaps only has the
    rows of its tables."""
    effects = _flap_effects(craft)
    rows = [(index, 1.0) for index in range(tables)]
    out = np.array(strip_table)
    for s, flap in enumerate(lay.strip_flap):
        effect = effects[int(flap)] if flap >= 0 else 1.0
        if effect == 1.0:
            continue
        for column in range(2):
            pair = (int(strip_table[s, column]), effect)
            if pair not in rows:
                rows.append(pair)
            out[s, column] = rows.index(pair)
    return out, np.array([r[0] for r in rows], dtype=np.int64), np.array([r[1] for r in rows])


def _corrected_branches(
    craft: Craft, lay: Layout, found: Sequence[SectionTable], branches: Sequence[LiftBranch],
    setting: int,
) -> list[LiftBranch]:
    """The branches with the lift and the drag of `section_stall.corrected_sweeps`, for each table
    of our maker whose airfoil is in a run of `lay`; each other branch as it is. A table of our
    maker with no `lift_ends` is refused."""
    airfoils = {}
    for p in range(len(craft.lifting_parts())):
        for _, run, _ in strip_runs(lay, p):
            for airfoil in (run.airfoil_from, run.airfoil_to):
                airfoils.setdefault(airfoil, section_id(airfoil))
    shapes = {section: stall_shape(airfoil) for airfoil, section in airfoils.items()}
    out = list(branches)
    for i, (table, branch) in enumerate(zip(found, branches, strict=True)):
        if corrected(table.tool) and table.section in shapes:
            if table.lift_ends is None:
                raise InvalidDefinition(
                    f"lift: the table of {table.name} has no highest lift of the section "
                    "(lift_ends), which lift=\"coupled\" needs for a table of our maker; "
                    "a build with tables=\"kept\" gives the command that makes it",
                    data={"field": "lift_ends", "section": table.section})
            cl, cd = corrected_sweeps(branch.cl, branch.cd, np.radians(table.alpha_deg), table.re,
                                      table.flap_rad, shapes[table.section],
                                      table.lift_ends[setting])
            out[i] = dataclasses.replace(branch, cl=cl, cd=cd)
    return out


def _wide_branch(table: SectionTable, branch: LiftBranch) -> LiftBranch:
    """`branch` of `table` on the wide incidence axis of `section_stall.past_stall`."""
    alpha = branch.alpha0_rad + branch.dalpha_rad * np.arange(branch.n_alpha)
    flap_chord = 0.0 if table.hinge_x_over_c is None else 1.0 - table.hinge_x_over_c
    axis, cl, cd = past_stall(branch.cl, branch.cd, alpha, table.flap_rad, flap_chord)
    return dataclasses.replace(branch, alpha0_rad=float(axis[0]), n_alpha=axis.size, cl=cl, cd=cd)


def _delay_cells(
    branches: Sequence[LiftBranch], limits: NDArray[np.float64], a_v: NDArray[np.float64],
    shape: tuple[int, int, int], used: set[int], coupled: bool,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """`StripLift.separation`, `gain` and `zero_rad` of the rows that a strip uses."""
    separation = np.zeros((len(branches), *shape))
    gain = np.zeros((len(branches), *shape))
    zero = np.zeros((len(branches), *shape[:2]))
    for t, branch in enumerate(branches):
        if not coupled or t not in used:
            continue
        nodes = branch.cl.shape
        alpha = branch.alpha0_rad + branch.dalpha_rad * np.arange(branch.n_alpha)
        made = stall_delay.section_cells(
            branch.cl.reshape(-1, nodes[2]), alpha, np.tile(a_v[t, :nodes[1]], nodes[0]),
            limits[t, :nodes[0], :nodes[1]].reshape(-1, 2))
        separation[t] = _pad(made.separation.reshape(nodes), shape)
        gain[t] = _pad(made.gain.reshape(nodes), shape)
        zero[t] = _pad(made.zero_rad.reshape(nodes[:2]), shape[:2])
    return separation, gain, zero


def strip_lift(
    craft: Craft, lay: Layout, solve: Solve, tables: StripTables
) -> tuple[StripLift | None, tuple[HealthLine, ...]]:
    """The lift record of the strips of `lay`, and the notes of the fits (health lines; the
    build makes them build notes).

    `tables` is the result of `strip_tables` for the same `solve` (it holds the table match of
    each strip). Returns `(None, ())` when `solve.lift` is `"lattice"`. Else, for the setting
    `solve.transition` (decision D2), the lift branch and the viscous line of each table that a
    strip uses (`fit_viscous_line`), and the potential values of the strips
    (`strip_potential`). The notes are the notes of the fits (a point of the window with a
    confidence below `CONFIDENCE_NOTE`), in the order of the tables. A fit that fails refuses
    the table (`InvalidDefinition`, naming the section, the Reynolds node and the value).
    A `solve` with no tables, or with `tables="kept"` (`table_jobs.kept_solve` must run first),
    is refused (`InvalidDefinition`).

    With `lift="coupled"` the lift `cl` and the drag `cd` of a table of our maker are those of
    `section_stall.corrected_sweeps` (the highest lift of `roskam2004` eq. 8.3), then of
    `section_stall.past_stall` (the two up to 160 deg). `attached_rad` is that of the sweep before
    `past_stall`: the second peak of the lift, at 45 deg, is no stall limit. The lines of the fits
    are those of the table.

    A flap with a lift effect `k` below 1 (`Flap.lift_effect`, an open hinge gap) has its own rows:
    the row holds the lift of the table at the flap angle `k delta`. So its flap axis is the axis
    of the table divided by `k`, and its flap efficiency is `k tau_v`. `phillips2004` eq. 1.7.13
    has the hinge as a factor on the flap effectiveness in this way (its hinge efficiency).
    """
    found = solve.tables
    if found is None or isinstance(found, str):
        raise InvalidDefinition(
            f"lift: the solve has no section tables (tables={found!r}); tables=\"kept\" is a "
            "setting: `table_jobs.kept_solve` must run first and give the kept tables "
            "(`hs.build` runs it)",
            data={"field": "tables"},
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
    notes: list[HealthLine] = []
    for index in used:
        table, branch = found[index], branches[index]
        fit = fit_viscous_line(
            branch, table.confidence[setting], f"section {table.name!r} ({table.section})",
            section=(table.name, table.section),
        )
        a_v[index, : branch.n_re] = fit.a_v
        alpha_0v[index, : branch.n_re] = fit.alpha_0v
        tau_v[index, : branch.n_re] = fit.tau_v
        # A cell that a table does not have repeats its last cell.
        for out in (a_v, alpha_0v, tau_v):
            out[index, branch.n_re :] = out[index, branch.n_re - 1]
        notes.extend(fit.notes)
    if solve.lift == "coupled":  # after the fits: part A keeps the line of the table
        branches = _corrected_branches(craft, lay, found, branches, setting)
    sweeps = branches
    if solve.lift == "coupled":
        branches = [_wide_branch(table, branch) if corrected(table.tool) else branch
                    for table, branch in zip(found, branches, strict=True)]
    shape = (
        max(b.n_flap for b in branches), res, max(b.n_alpha for b in branches)
    )
    alpha_0p, tau_p = strip_potential(lay)
    strip_table, row, effect = _rows_of_effects(craft, lay, tables.strip_table, len(found))
    branches = [
        dataclasses.replace(branches[i], flap0_rad=branches[i].flap0_rad / k,
                            dflap_rad=branches[i].dflap_rad / k) if k != 1.0 else branches[i]
        for i, k in zip(row, effect, strict=True)
    ]
    limits = attached_nodes([sweeps[i] for i in row], (shape[0], res))
    separation, gain, zero = _delay_cells(
        branches, limits, a_v[row], shape, {int(i) for i in strip_table.ravel()},
        solve.lift == "coupled")
    axes = strip_frames(lay)[4]
    ring_flap = lay.ring_flap[lay.te_ring]
    panel = np.where(np.append(lay.flap_whole, False)[ring_flap], ring_flap, -1)
    hinge = np.vstack((lay.hinge_axis, np.zeros((1, 3))))[panel]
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
        cd=np.stack([_pad(b.cd, shape) for b in branches]),
        attached_rad=limits,
        a_v=a_v[row],
        alpha_0v=alpha_0v[row],
        tau_v=tau_v[row] * effect[:, None],
        strip_table=strip_table,
        strip_mix=tables.strip_mix,
        alpha_0p=alpha_0p,
        tau_p=tau_p,
        separation=separation,
        gain=gain,
        zero_rad=zero,
        axes=axes,
        panel=panel,
        panel_turn=np.sum(np.cross(hinge, axes[:, 1]) * axes[:, 0], axis=1),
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


COUPLING_RELAXATION: Final = 1.0
"""`omega` of part B (lift-corrections design 6.3): the part of the lift difference that one
pass corrects. 1 in attached flow: the alpha method needs no relaxation. The plan may change it
only to a value in 0.1 to 0.3, measured past stall (`kontogiannis2021` §III.D), by a ruling."""

COUPLING_BAND: Final = 0.005
"""The residual band of part B in the lift coefficient (decision D5): a step or a captive case
whose residual is above it gets the health line `coupling_line`."""


LIFT_COUPLING_RESIDUAL_KIND = Kind("lift_coupling_residual")
"""The kind of `coupling_line`."""


def coupling_line(residual: float) -> HealthLine:
    """The health line of a step or a captive case whose part B residual is above
    `COUPLING_BAND` (part B did not converge). Its number is the distance past the band,
    `residual - COUPLING_BAND`, and infinity for a residual that is not a number."""
    distance = math.inf if math.isnan(residual) else residual - COUPLING_BAND
    return LIFT_COUPLING_RESIDUAL_KIND.line(
        f"lift coupling: residual {residual:.4f} above {COUPLING_BAND:g} in cl", number=distance)


def lattice_cl(
    shed: ArrayLike, speed_ms: ArrayLike, chord_m: ArrayLike
) -> NDArray[np.float64]:
    """The lift coefficient of each strip of the lattice, `2 Gamma / (|V| c)`
    (`alvarez2024a` §II.D.3), as the drag read makes it (`reference.drag.section_drag`):
    `shed` (S,) the circulation of the trailing-edge ring of each strip, `speed_ms` (S,) the
    speed of the strip onset, `chord_m` (S,) the strip chord. Positive for a lift toward the
    upper side (the side of the ring normals), as the `cl` of a table. 0 where the speed is 0 (no
    division)."""
    shed = np.asarray(shed, dtype=np.float64)
    speed = np.asarray(speed_ms, dtype=np.float64)
    chord = np.asarray(chord_m, dtype=np.float64)
    moving = speed > 0.0
    return np.where(moving, 2.0 * shed / (np.where(moving, speed, 1.0) * chord), 0.0)


def table_cl(
    lift: StripLift, alpha_rad: NDArray[np.float64], log_re: NDArray[np.float64],
    flap_rad: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The lift coefficient of the tables of each strip, `cl_v(alpha, Re, delta)` (design 6.1),
    at the incidence `alpha_rad`, `log10` of the Reynolds number `log_re` and the flap angle
    `flap_rad` (S,) each: the read of `read_cl` (trilinear, clamped at each axis end) in each of
    the two tables of the strip, mixed linearly with `strip_mix`. A position that is not a number
    gives NaN, as `read_cl`."""
    return _table_read(lift, lift.cl, alpha_rad, log_re, flap_rad)


def table_cd(
    lift: StripLift, alpha_rad: NDArray[np.float64], log_re: NDArray[np.float64],
    flap_rad: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The drag coefficient of the tables of each strip at the incidence `alpha_rad`: the read of
    `table_cl` on `StripLift.cd`. Part B gives the incidence of the strip (`effective_incidence`);
    past stall one lift has two incidences with different drag, so the lift cannot give it.
    `alpha_rad` is (S,), or (2, S) for an incidence of each of the two tables."""
    return _table_read(lift, lift.cd, alpha_rad, log_re, flap_rad)


def _table_read(
    lift: StripLift, cells: NDArray[np.float64], alpha_rad: NDArray[np.float64],
    log_re: NDArray[np.float64], flap_rad: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The read of `table_cl` on `cells`. `alpha_rad`: (S,), or (2, S) for an incidence of each of
    the two tables of a strip."""
    count = lift.strip_mix.size
    alpha_rad = np.broadcast_to(alpha_rad, (2, count))
    bad = np.isnan(alpha_rad).any(axis=0) | np.isnan(log_re) | np.isnan(flap_rad)
    alpha_rad, log_re, flap_rad = (np.where(bad, 0.0, v) for v in (alpha_rad, log_re, flap_rad))
    values = np.zeros((2, count))
    for column in range(2):
        tables = lift.strip_table[:, column]
        for table in np.unique(tables):
            rows = tables == table
            counts = (int(lift.n_flap[table]), int(lift.n_re[table]), int(lift.n_alpha[table]))
            x = np.clip((alpha_rad[column, rows] - lift.alpha0_rad[table]) / lift.dalpha_rad[table],
                        0, counts[2] - 1)
            y = np.clip((log_re[rows] - lift.log_re0[table]) / lift.dlog_re[table],
                        0, counts[1] - 1)
            z = np.clip((flap_rad[rows] - lift.flap0_rad[table]) / lift.dflap_rad[table],
                        0, counts[0] - 1)
            values[column, rows] = _trilinear(cells[table], x, y, z, counts)
    return np.where(bad, np.nan, (1.0 - lift.strip_mix) * values[0] + lift.strip_mix * values[1])


def coupling_pass(
    lift: StripLift,
    cl_l: ArrayLike,
    speed_ms: ArrayLike,
    chord_m: ArrayLike,
    flap_rad: ArrayLike,
    factors: StripFactors,
    incidence_rad: ArrayLike,
    delay: NDArray[np.float64] | None = None,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """One pass of part B (lift-corrections design 6.3, steps 2 to 4) for each strip: the
    correction `d_alpha` (S,, rad) and the difference `cl_t - cl_l` (S,).

    Inputs (S,) each: `cl_l` the lift coefficient of the lattice (`lattice_cl`), `speed_ms`
    the speed of the strip onset and `chord_m` the strip chord (the Reynolds number of the
    factors), `flap_rad` the flap angle of the strip (0 with no flap), `factors` the factors of
    part A of the same step (`read_factors` at the same speed), `incidence_rad` the sum `D` of
    the corrections of part B that the solve of `cl_l` had (`FlowState.lift_incidence` plus the
    passes of the step before this one), `delay` the state (S, 6) of the stall delay in this step
    (`advance_delay`), or None in a steady case.

    Rule (the alpha method, `kontogiannis2021` eq. 8 and 9, with the viscous line of 6.1 in
    place of the linear slope):

    1. The effective incidence `alpha_e` of `effective_incidence` (steps 1 and 2 there).
    2. `cl_t = table_cl(alpha_e, Re, delta)`. Past the flap axis of a table, plus the linear
       flap term of the fit (`flap_past_axis`, ruling R22 of the plan). With `delay`, plus
       `stall_delay.lift_change`.
    3. `d_alpha = COUPLING_RELAXATION (cl_t - cl_l) / a_v`, with `a_v = 2 pi f_s`.

    A speed of 0 gives `cl_l` 0 (`lattice_cl`) and the lowest Reynolds node: no division by 0.
    """
    cl_l = np.asarray(cl_l, dtype=np.float64)
    flap = np.asarray(flap_rad, dtype=np.float64)
    alpha_e, log_re = effective_incidence(
        lift, cl_l, speed_ms, chord_m, flap, factors, incidence_rad
    )
    cl_t = _table_target(lift, alpha_e, log_re, flap, factors, delay)
    difference = cl_t - cl_l
    return COUPLING_RELAXATION * difference / (2.0 * math.pi * factors.f_s), difference


def table_target(
    lift: StripLift, alpha_e: NDArray[np.float64], speed_ms: NDArray[np.float64],
    chord_m: NDArray[np.float64], flap_rad: NDArray[np.float64], factors: StripFactors,
    delay: NDArray[np.float64] | None = None,
) -> NDArray[np.float64]:
    """`cl_t` of step 2 of `coupling_pass` (S,) at the effective incidence `alpha_e`."""
    log_re = np.log10(np.maximum(np.abs(speed_ms) * chord_m / lift.viscosity_m2s, 1e-300))
    return _table_target(lift, alpha_e, log_re, flap_rad, factors, delay)


def _table_target(
    lift: StripLift, alpha_e: NDArray[np.float64], log_re: NDArray[np.float64],
    flap: NDArray[np.float64], factors: StripFactors, delay: NDArray[np.float64] | None,
) -> NDArray[np.float64]:
    """The read of the tables, plus the stall delay and the linear flap term past their flap
    axis."""
    cl_t = table_cl(lift, alpha_e, log_re, flap)
    if delay is not None:
        cl_t = cl_t + stall_delay.lift_change(
            delay, _table_read(lift, lift.separation, alpha_e, log_re, flap),
            _table_read(lift, lift.gain, alpha_e, log_re, flap))
    past = flap_past_axis(lift, flap)
    outside = (past[0] != 0.0) | (past[1] != 0.0)
    if outside.any():
        # The linear flap term of the fit past the axis (`flap_past_axis`): `a_v tau_v` of the
        # strip, the values of `alpha_e` (`tau_v = f_d tau_p`; 0 for a strip with no flap).
        flapped = ~np.isnan(lift.tau_p)
        flap_slope = np.where(
            flapped,
            2.0 * math.pi * factors.f_s * factors.f_d * np.where(flapped, lift.tau_p, 0.0), 0.0)
        mix = lift.strip_mix
        cl_t = np.where(outside, cl_t + flap_slope * ((1.0 - mix) * past[0] + mix * past[1]),
                        cl_t)
    return cl_t


def strip_pitch_rate(
    lift: StripLift, lay: Layout, moved: Geometry, last: Geometry | None,
    nu: NDArray[np.float64], flap_rate: NDArray[np.float64], dt_s: float,
) -> NDArray[np.float64]:
    """The pitch rate of each strip (S,) in rad/s, positive toward more incidence: the turn of the
    normal of its chord plane toward its trailing edge, by the body rates `nu[3:]`, by the joints
    (`moved` less `last`) and by a moving panel. A flap does not pitch the strip."""
    e_c, e_n = np.moveaxis(strip_frames(lay, moved)[4], 1, 0)
    rate = np.cross(nu[3:], e_n)
    if last is not None:
        rate = rate + (e_n - strip_frames(lay, last)[4][:, 1]) / dt_s
    return (np.sum(rate * e_c, axis=1)
            + lift.panel_turn * np.append(flap_rate, 0.0)[lift.panel])


def advance_delay(
    lift: StripLift, state: NDArray[np.float64], cl_l: NDArray[np.float64],
    speed_ms: NDArray[np.float64], chord_m: NDArray[np.float64], flap_rad: NDArray[np.float64],
    factors: StripFactors, incidence_rad: NDArray[np.float64], pitch_rate: NDArray[np.float64],
    dt_s: float,
) -> NDArray[np.float64]:
    """The state of the stall delay after this step (`stall_delay.advance`), a new array. The
    inputs are those of `coupling_pass` at the first solve of the step, before the passes, and
    `pitch_rate` of `strip_pitch_rate`. The passes of the step hold the state."""
    alpha_e, log_re = effective_incidence(lift, cl_l, speed_ms, chord_m, flap_rad, factors,
                                          incidence_rad)
    zero = _node_read(lift, lift.zero_rad, log_re, flap_rad)
    low, high = strip_attached_incidence(lift, log_re, flap_rad)
    moving = speed_ms > 0.0
    speed = np.where(moving, speed_ms, 1.0)
    return stall_delay.advance(
        state, alpha_e,
        stall_delay.SectionRead(
            zero, np.stack((zero - low, high - zero), axis=1),
            lambda angle: _table_read(lift, lift.separation, angle, log_re, flap_rad)),
        np.where(moving, 0.5 * pitch_rate * chord_m / speed, 0.0),
        np.where(moving, 2.0 * speed * dt_s / chord_m, 0.0))


def flap_past_axis(lift: StripLift, flap_rad: NDArray[np.float64]) -> NDArray[np.float64]:
    """The flap angle past the flap axis of each of the two tables of each strip,
    `delta - delta_c` (2, S) rad, where `delta_c` is `flap_rad` (S,) clamped to the flap axis of
    that table (the flap angle at which `table_cl` reads it). 0 inside the axis (exactly: the
    value is made from the node position of the read, `(z - clip(z)) dflap`), and 0 for a table
    with one flap node (no flap axis).

    Rule of part B past the flap axis (ruling R22 of the lift-corrections plan): each table of
    the strip gives `cl_table(alpha_e, Re, delta_c) + a_v tau_v (delta - delta_c)`, then the two
    mix with `strip_mix` (`coupling_pass`). `a_v` and `tau_v` are the values of the strip at its
    Reynolds number that `effective_incidence` uses (the `strip_mix` mix of `read_factors`), so
    `alpha_e` and the table value use one flap angle. The term is the linear flap term of
    `walree1999` eq. 2.86 (flap increment eq. 2.84), the term that part A applies at any flap
    angle. Inside the axis nothing changes; the lift is continuous at the axis ends.

    No source for the composition (the table value at the limit plus the linear term). Cost if
    wrong: past the table data the flap lift follows the linear fit (as part A), and the flap
    line of `sim.validity.DragCheck` says so. The likely direction of the error: `walree1999`
    section 2.6 (Table 2.10, Fig. 2.26) gives flap data that hold below about 15 deg of flap,
    and the flap efficiency falls as the deflection grows (0.625 at 0 deg to 0.243 at 10 deg,
    NACA 16-309, measured). So the linear term past the axis likely gives too much flap lift.
    Why: with the table read at the clamped flap and `alpha_e` at the real flap, part B held
    the lift at the table limit (the flap slope of the kitefoil was half at 0 and 20 deg, and
    its trim from zero failed; task 9 of the plan)."""
    flap = np.asarray(flap_rad, dtype=np.float64)
    out = np.zeros((2, lift.strip_mix.size))
    for column in range(2):
        tables = lift.strip_table[:, column]
        for table in np.unique(tables):
            count = int(lift.n_flap[table])
            if count == 1:
                continue
            rows = tables == table
            z = (flap[rows] - lift.flap0_rad[table]) / lift.dflap_rad[table]
            out[column, rows] = (z - np.clip(z, 0, count - 1)) * lift.dflap_rad[table]
    return out


def effective_incidence(
    lift: StripLift,
    cl_l: ArrayLike,
    speed_ms: ArrayLike,
    chord_m: ArrayLike,
    flap_rad: ArrayLike,
    factors: StripFactors,
    incidence_rad: ArrayLike,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The effective incidence `alpha_e` (S,, rad) of each strip and `log10` of its Reynolds
    number (S,). The inputs are those of `coupling_pass`.

    1. The viscous line of the strip at its Reynolds number, from the factors: `a_v = 2 pi f_s`,
       `alpha_0v = alpha_0p - factors.incidence_rad`, `tau_v delta = f_d tau_p delta` (0 for a
       strip with no flap). These are the values that `read_factors` mixes.
    2. `alpha_e = cl_l / a_v + alpha_0v - tau_v delta - D`: the incidence at which the strip
       of part A with no correction of part B gives `cl_l`.

    The term `- D` is `- delta alpha` of `kontogiannis2021` eq. 9 (ruling R14 of the plan).
    Design 6.3 step 2 prints `alpha_e` with no `- D`; then the fixed point is where the table
    meets its own viscous line (the knee of a table), not `cl_v` at the incidence of the strip
    (test `test_one_pass_closes_a_2d_strip`). With `- D` a 2-D strip closes in one pass with
    `omega = 1`. Measured on C3 (foil of aspect ratio 40 at 9 deg, a table whose slope halves
    above 6 deg): with `- D` the captive residual is 1.6e-4 and the largest residual of a march
    at `K = 2` is 1.2e-3; with no `- D` they are 2.1e-2 and 1.2e-2, and the lift of the middle
    strip goes to the knee (0.699 against 0.810; the table is 0.658 at the knee).

    `DragCheck` of `sim.validity` reads `alpha_e` too: with part B the stall line is on it.
    """
    cl_l = np.asarray(cl_l, dtype=np.float64)
    speed = np.asarray(speed_ms, dtype=np.float64)
    chord = np.asarray(chord_m, dtype=np.float64)
    flap = np.asarray(flap_rad, dtype=np.float64)
    a_v = 2.0 * math.pi * factors.f_s
    alpha_0v = lift.alpha_0p - factors.incidence_rad
    flapped = ~np.isnan(lift.tau_p)
    tau_delta = np.where(flapped, factors.f_d * np.where(flapped, lift.tau_p, 0.0) * flap, 0.0)
    alpha_e = cl_l / a_v + alpha_0v - tau_delta - np.asarray(incidence_rad, dtype=np.float64)
    log_re = np.log10(np.maximum(np.abs(speed) * chord / lift.viscosity_m2s, 1e-300))
    return alpha_e, log_re


def part_b_drag(
    lift: StripLift, cl_l: ArrayLike, speed_ms: ArrayLike, chord_m: ArrayLike,
    flap_rad: ArrayLike, factors: StripFactors, incidence_rad: ArrayLike,
    delay: NDArray[np.float64] | None = None,
) -> NDArray[np.float64]:
    """The section drag coefficient (S,) of each strip with part B: `table_cd` at
    `effective_incidence` after the last solve. The inputs are those of `coupling_pass`. With
    `delay`, plus `stall_delay.drag_change`.

    A ventilated or cavitating strip gets the drag of the wet section at its incidence: no rule
    for the drag of a section in air is here. Cost if wrong: past the stall of the wet section the
    drag is that of separated flow in water, more than the pressure of a cavity gives.

    Past the flap axis of a table the rest of the flap angle is an incidence, `tau_v (delta -
    delta_c)`: the linear flap term that the lift has there (`flap_past_axis`, ruling R22). No
    source. Cost if wrong: the drag of a flap past the table data is wrong by the difference
    between a flap and an incidence of the same lift."""
    flap = np.asarray(flap_rad, dtype=np.float64)
    alpha_e, log_re = effective_incidence(lift, cl_l, speed_ms, chord_m, flap, factors,
                                          incidence_rad)
    tau_v = np.where(np.isnan(lift.tau_p), 0.0, factors.f_d * np.nan_to_num(lift.tau_p))
    cd = table_cd(lift, alpha_e + tau_v * flap_past_axis(lift, flap), log_re, flap)
    if delay is None:
        return cd
    zero = _node_read(lift, lift.zero_rad, log_re, flap)
    return cd + stall_delay.drag_change(
        delay, _table_read(lift, lift.separation, alpha_e, log_re, flap), cd,
        table_cd(lift, zero, log_re, flap))


def attached_nodes(branches: Sequence[LiftBranch], cells: tuple[int, int]
                   ) -> NDArray[np.float64]:
    """The attached branch of each table as an incidence range, `(T, Fmax, Rmax, 2)` rad, from
    the branches of the tables, with `cells` the counts `(Fmax, Rmax)`: for each table, flap and
    Reynolds node, the incidence of the smallest lift coefficient of the sweep (`argmin`) and of
    the largest (`argmax`). This is the rule of `drag_tables.branch_of`. A cell that a table does
    not have repeats its last cell (as `StripLift.cl`). `strip_lift` makes it one time
    (`StripLift.attached_rad`).

    No source: no paper of the corpus gives a stall test for a time march with part B. The
    limit (the incidence of the smallest and of the largest lift of the sweep) is a choice of
    ruling R16, made to agree with the attached branch of the drag. Cost if wrong: a wrong limit
    gives the stall line too early or too late; the loads do not change (it is a text and a host
    check)."""
    out = np.zeros((len(branches), *cells, 2))
    for t, branch in enumerate(branches):
        nodes = np.stack((np.argmin(branch.cl, axis=-1), np.argmax(branch.cl, axis=-1)), axis=-1)
        limits = np.asarray(branch.alpha0_rad + branch.dalpha_rad * nodes, dtype=np.float64)
        out[t] = _pad(limits, (*cells, 2))
    return out


class StripStall(NamedTuple):
    """The stall test of part B of each strip as the Warp engine makes it in its graph (ruling
    R18 of the lift-corrections plan), the twin of the test of `sim.validity.DragCheck` on the
    host: `alpha_e` (rad), the effective incidence of `effective_incidence` (with `- D`, after
    the last solve); `low` and `high` (rad), the limits of `strip_attached_incidence`; `past`
    True for a moving strip (speed above 0) with `alpha_e` outside `(low, high)`. Each array is
    (S,) for one step or a captive case, (K, S) for K steps of a march. In fp32 a strip at a
    limit (within the fp32 resolution) can have another flag than on the reference engine, as
    the clamp flag of part A."""

    alpha_e: NDArray[np.float64]
    low: NDArray[np.float64]
    high: NDArray[np.float64]
    past: NDArray[np.bool_]


def strip_attached_incidence(
    lift: StripLift, log_re: NDArray[np.float64], flap_rad: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The attached incidence range `(low, high)` (S,) each, rad, of each strip at `log10` of
    its Reynolds number and its flap angle: the node values `StripLift.attached_rad`
    (`attached_nodes`, made at build) read bilinearly in
    the flap and the Reynolds axes of each of the two tables of the strip (clamped at each axis
    end, as `table_cl`), mixed linearly with `strip_mix` (as `read_strip_drag` mixes the lift
    range of the drag branch).

    No source: no paper of the corpus gives a stall test for a time march with part B. The
    limit (the incidence of the smallest and of the largest lift of the sweep) is a choice of
    ruling R16, made to agree with the attached branch of the drag. Cost if wrong: a wrong limit
    gives the stall line too early or too late; the loads do not change (it is a text and a host
    check). The linear read of the limit incidences
    between the nodes of the Reynolds and flap axes, and their mix with `strip_mix`, are a
    numerical choice (no source); a node value is exact."""
    return (_node_read(lift, lift.attached_rad[..., 0], log_re, flap_rad),
            _node_read(lift, lift.attached_rad[..., 1], log_re, flap_rad))


def _node_read(
    lift: StripLift, cells: NDArray[np.float64], log_re: NDArray[np.float64],
    flap_rad: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The bilinear read (S,) of `cells (T, Fmax, Rmax)` in the flap and the Reynolds axes of the
    two tables of each strip, clamped at each axis end and mixed with `strip_mix`."""
    values = np.zeros((2, lift.strip_mix.size))
    for column in range(2):
        tables = lift.strip_table[:, column]
        for table in np.unique(tables):
            rows = tables == table
            counts = (int(lift.n_flap[table]), int(lift.n_re[table]), 1)
            y = np.clip((log_re[rows] - lift.log_re0[table]) / lift.dlog_re[table],
                        0, counts[1] - 1)
            z = np.clip((flap_rad[rows] - lift.flap0_rad[table]) / lift.dflap_rad[table],
                        0, counts[0] - 1)
            values[column, rows] = _trilinear(cells[table][..., None], np.zeros(y.shape), y, z,
                                              counts)
    return (1.0 - lift.strip_mix) * values[0] + lift.strip_mix * values[1]
