"""The section drag of a strip, read from a section table by the strip lift coefficient
(design 19.36, "The section drag of a strip").

`branch_of` cuts one setting of a `SectionTable` into a `DragBranch`: for each flap and
Reynolds node, the drag on a uniform grid of the lift coefficient, between the smallest and the
largest lift of the incidence sweep. `read_drag` reads it. The two engines and the host use the
rule of `read_drag`; it has no other source (a call of the plan `2026-11-27-force-balance`).

`strip_tables` matches the section tables of a `Solve` to the strips of a layout, and
`read_strip_drag` reads them (host, fp64). `strip_runs` gives the airfoil run of each strip: the
kept step of the tables (`hydrosandbox.solver.table_jobs`) reads the same runs. The device
engine copies the arrays of `StripTables`. `StripDrag` is the section drag that an engine gives
(`reference.drag.section_drag`).
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final, NamedTuple, Protocol

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil, LiftingPart, flap_hinge
from hydrosandbox.definition.section_table import (
    SETTINGS,
    SectionTable,
    same_hinge,
    section_id,
    uniform_step,
)
from hydrosandbox.definition.shape import AirfoilRun, checked_runs
from hydrosandbox.errors import InvalidDefinition, MissingKeys
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.solve import KEPT, Solve
from hydrosandbox.solver.layout import Layout

CL_NODES: Final = 33
"""The number of values of the lift coefficient of a branch (a call of the plan
`2026-11-27-force-balance`)."""

@dataclass(frozen=True, eq=False)
class DragBranch:
    """One setting of a table, as a drag by lift coefficient.

    - `log_re0`, `dlog_re`, `n_re`: the Reynolds axis, `log10` of the Reynolds number, uniform.
      `dlog_re` is 1.0 when `n_re` is 1.
    - `flap0`, `dflap`, `n_flap`: the flap axis in rad, uniform. `dflap` is 1.0 when `n_flap` is 1.
    - `cl_low`, `cl_high` `(F, R)`: the smallest and the largest lift coefficient of the sweep.
    - `cd (F, R, CL_NODES)`: the drag coefficient at `CL_NODES` values of the lift coefficient,
      uniform from `cl_low` to `cl_high`.
    - `open_low`, `open_high` `(F, R)`: true when that extreme is at an end of the incidence
      sweep. The sweep then did not reach the stall on that side.
    - `confidence (F, R)`: the smallest confidence of the tool in the part of the sweep that the
      branch holds, for each cell (flap node, Reynolds node). It is the number of the tool, not
      an error bound.
    - `confidence_min`: the smallest value of `confidence`.

    The arrays are read-only. A branch is a computed value: it compares and hashes by identity.
    """

    log_re0: float
    dlog_re: float
    n_re: int
    flap0: float
    dflap: float
    n_flap: int
    cl_low: NDArray[np.float64]
    cl_high: NDArray[np.float64]
    cd: NDArray[np.float64]
    open_low: NDArray[np.bool_]
    open_high: NDArray[np.bool_]
    confidence: NDArray[np.float64]
    confidence_min: float

    def __post_init__(self) -> None:
        for name in ("cl_low", "cl_high", "cd", "open_low", "open_high", "confidence"):
            array = np.array(getattr(self, name))
            array.setflags(write=False)
            object.__setattr__(self, name, array)


def uniform_axis(axis: NDArray[np.float64], what: str, branch: str) -> tuple[float, float]:
    """The first value and the step of a uniform axis (`uniform_step`). `what` names the axis
    and `branch` the branch of the caller ("drag branch", "hinge branch") in the error."""
    step = uniform_step(axis)
    if step is None:
        raise InvalidDefinition(
            f"{branch}: the axis {what} is not uniform and increasing", data={"axis": what}
        )
    return float(axis[0]), step


def branch_of(table: SectionTable, setting: str) -> DragBranch:
    """The branch of `setting` (one of `SETTINGS`) of `table`.

    Rule: for each flap and Reynolds node, take the part of the incidence sweep from the
    smallest lift coefficient (`argmin`) to the largest (`argmax`). The lift of that part is made
    non-decreasing (running maximum), so it is a valid abscissa. `cd` is resampled linearly on
    `CL_NODES` values of `cl`, uniform from `cl_low` to `cl_high`. Raise `InvalidDefinition`
    when an axis is not uniform, or when the smallest lift comes after the largest.
    """
    if setting not in SETTINGS:
        raise InvalidDefinition(
            f"drag branch: setting {setting!r} is not one of {SETTINGS}", data={"setting": setting}
        )
    s = SETTINGS.index(setting)
    log_re0, dlog_re = uniform_axis(np.log10(table.re), "re", "drag branch")
    flap0, dflap = uniform_axis(table.flap_rad, "flap_rad", "drag branch")
    n_flap, n_re, n_alpha = table.flap_rad.size, table.re.size, table.alpha_deg.size
    low = np.zeros((n_flap, n_re))
    high = np.zeros((n_flap, n_re))
    drag = np.zeros((n_flap, n_re, CL_NODES))
    open_low = np.zeros((n_flap, n_re), dtype=bool)
    open_high = np.zeros((n_flap, n_re), dtype=bool)
    confidence = np.zeros((n_flap, n_re))
    for f in range(n_flap):
        for r in range(n_re):
            cl, cd = table.cl[s, f, r], table.cd[s, f, r]
            first, last = int(np.argmin(cl)), int(np.argmax(cl))
            if first >= last:
                raise InvalidDefinition(
                    "drag branch: the smallest lift comes after the largest in the sweep",
                    data={"flap": f, "re": r},
                )
            part = np.maximum.accumulate(cl[first : last + 1])
            low[f, r], high[f, r] = cl[first], cl[last]
            grid = np.linspace(cl[first], cl[last], CL_NODES)
            drag[f, r] = np.interp(grid, part, cd[first : last + 1])
            open_low[f, r], open_high[f, r] = first == 0, last == n_alpha - 1
            confidence[f, r] = table.confidence[s, f, r, first : last + 1].min()
    return DragBranch(
        log_re0=log_re0,
        dlog_re=dlog_re,
        n_re=n_re,
        flap0=flap0,
        dflap=dflap,
        n_flap=n_flap,
        cl_low=low,
        cl_high=high,
        cd=drag,
        open_low=open_low,
        open_high=open_high,
        confidence=confidence,
        confidence_min=float(confidence.min()),
    )


def node_cell(
    position: NDArray[np.float64], count: int
) -> tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.float64]]:
    """The two node indices around `position` (already clipped to `0 .. count - 1`) and the
    weight of the second."""
    if count == 1:
        zero = np.zeros(position.shape, dtype=np.intp)
        return zero, zero, np.zeros(position.shape)
    first = np.minimum(np.floor(position).astype(np.intp), count - 2)
    return first, first + 1, position - first


def read_drag(
    branch: DragBranch, cl: ArrayLike, log_re: ArrayLike, flap: ArrayLike
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """The drag coefficient at the lift coefficient `cl`, `log10` of the Reynolds number
    `log_re` and the flap angle `flap` (rad), for three arrays of one shape. Give
    `(cd, cl_low, cl_high)`, each of that shape.

    The rule (the two engines and the host use it; a call of the plan
    `2026-11-27-force-balance`):

    - `x = clip((flap - flap0) / dflap, 0, n_flap - 1)` (0 when `n_flap` is 1) and
      `y = clip((log_re - log_re0) / dlog_re, 0, n_re - 1)`.
    - At each of the four nodes around `(x, y)`:
      `z = clip((cl - cl_low) / (cl_high - cl_low), 0, 1) (CL_NODES - 1)`, and `cd` is linear
      in `z` between the two grid values around it.
    - Then `cd`, `cl_low` and `cl_high` are bilinear in `(x, y)`.

    So a table is never read outside its axes: the end value is taken.
    """
    return read_branch(
        np.asarray(cl, dtype=np.float64), np.asarray(log_re, dtype=np.float64),
        np.asarray(flap, dtype=np.float64), branch.log_re0, branch.dlog_re, branch.n_re,
        branch.flap0, branch.dflap, branch.n_flap, branch.cl_low, branch.cl_high, branch.cd,
    )


def read_branch(
    cl_a: NDArray[np.float64], log_re: NDArray[np.float64], flap: NDArray[np.float64],
    log_re0: float, dlog_re: float, n_re: int, flap0: float, dflap: float, n_flap: int,
    cl_low: NDArray[np.float64], cl_high: NDArray[np.float64], cd: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """The rule of `read_drag` on the arrays of one table (`(F, R)` and `(F, R, CL_NODES)`
    at least; a larger axis is not read past `n_flap` and `n_re`). `cd` is any value on the
    grid of the lift coefficient. The hinge value has its own reader in `hinge.py` (`_read_table`),
    with the same rule for the value."""
    x = np.clip((flap - flap0) / dflap, 0.0, n_flap - 1)
    y = np.clip((log_re - log_re0) / dlog_re, 0.0, n_re - 1)
    if n_flap == 1:
        x = np.zeros_like(x)
    f0, f1, wf = node_cell(x, n_flap)
    r0, r1, wr = node_cell(y, n_re)
    drag = np.zeros(cl_a.shape)
    low = np.zeros(cl_a.shape)
    high = np.zeros(cl_a.shape)
    # A lift coefficient that is not a number reads node 0 and gives a drag that is not a
    # number: the caller then gives the fault of its step (`reference.step.step`), not an
    # `IndexError` from a cast of `nan` to an index.
    not_number = np.isnan(cl_a)
    for f, wf_node in ((f0, 1.0 - wf), (f1, wf)):
        for r, wr_node in ((r0, 1.0 - wr), (r1, wr)):
            weight = wf_node * wr_node
            lo, hi = cl_low[f, r], cl_high[f, r]
            span = hi - lo
            fraction = np.where(span > 0.0, (cl_a - lo) / np.where(span > 0.0, span, 1.0), 0.0)
            z = np.clip(np.where(not_number, 0.0, fraction), 0.0, 1.0) * (CL_NODES - 1)
            j0 = np.minimum(np.floor(z).astype(np.intp), CL_NODES - 2)
            wz = z - j0
            node = cd[f, r, j0] * (1.0 - wz) + cd[f, r, j0 + 1] * wz
            drag += weight * node
            low += weight * lo
            high += weight * hi
    if not_number.any():
        drag = np.where(not_number, np.nan, drag)
    return drag, low, high


CONFIDENCE_NOTE = 0.5
"""A branch with a confidence below this gives a build note (design 19.36)."""

DRAG_TABLE_LOW_CONFIDENCE_KIND = Kind("drag_table_low_confidence")
"""The kind of the note of `strip_tables` for a branch with a confidence below
`CONFIDENCE_NOTE`. Its subject: the part, the name and the section of the table. No number."""
DRAG_TABLE_OPEN_SWEEP_KIND = Kind("drag_table_open_sweep")
"""The kind of the note of `strip_tables` for a branch with an open end. Its subject: the part,
the name and the section of the table, and the side (`"low"` or `"high"`). No number."""


@dataclass(frozen=True, eq=False)
class StripTables:
    """The section tables of a simulator, in the form that the two engines read (host, fp64).

    `T` is the number of tables of the `Solve`, `S` the number of strips, `Fmax` and
    `Rmax` the largest flap and Reynolds counts. A table with fewer cells repeats its last cell
    (a read never goes past `n_flap` and `n_re`).

    - `log_re0, dlog_re, flap0, dflap` `(T,)`: the axes of `DragBranch` for each table.
    - `n_re, n_flap` `(T,)` int.
    - `cl_low, cl_high` `(T, Fmax, Rmax)` and `cd (T, Fmax, Rmax, CL_NODES)`: the arrays of
      `DragBranch` of the chosen setting.
    - `strip_table` `(S, 2)` int: the two tables of each strip, the sections around it.
      `strip_mix` `(S,)`: the weight of the second table (linear in `eta` between the two
      sections). The two indices are equal for two sections of one shape.
    - `viscosity_m2s`: the kinematic viscosity.

    The arrays are read-only. The record is a computed value: it compares and hashes by identity.
    """

    log_re0: NDArray[np.float64]
    dlog_re: NDArray[np.float64]
    flap0: NDArray[np.float64]
    dflap: NDArray[np.float64]
    n_re: NDArray[np.int64]
    n_flap: NDArray[np.int64]
    cl_low: NDArray[np.float64]
    cl_high: NDArray[np.float64]
    cd: NDArray[np.float64]
    strip_table: NDArray[np.int64]
    strip_mix: NDArray[np.float64]
    viscosity_m2s: float

    def __post_init__(self) -> None:
        for name in (
            "log_re0", "dlog_re", "flap0", "dflap", "n_re", "n_flap", "cl_low", "cl_high", "cd",
            "strip_table", "strip_mix",
        ):
            array = np.array(getattr(self, name))
            array.setflags(write=False)
            object.__setattr__(self, name, array)


class StripDrag(NamedTuple):
    """The section drag of the strips at one time, body axes (design 19.36, "The section drag
    of a strip"; the rule is in `reference.drag.section_drag`). S strips.

    - `strip_drag_n` (S, 3), N: the section drag of each strip, along the onset of the strip.
    - `part_wrench` (parts, 6), N and N m: the sum of the strips of each part, in the order of
      `Layout.part_names`. The moment is about the body origin, with the force of a strip at
      its `Geometry.strip_point`.
    - `strip_cl` (S,): the lift coefficient of each strip, `2 Gamma / (|V| c)`.
    - `strip_speed_ms` (S,), m/s: `|V|`, the speed of the onset of each strip.

    In a run in time (K steps) each array has the axis of the steps first: (K, S, 3),
    (K, parts, 6), (K, S). The arrays are read-only.
    """

    strip_drag_n: NDArray[np.float64]
    part_wrench: NDArray[np.float64]
    strip_cl: NDArray[np.float64]
    strip_speed_ms: NDArray[np.float64]


def pad_cells(array: NDArray[np.float64], flaps: int, res: int) -> NDArray[np.float64]:
    """`array` `(F, R, ...)` with the last cell repeated up to `(flaps, res, ...)`."""
    extra = [(0, flaps - array.shape[0]), (0, res - array.shape[1])]
    return np.pad(array, extra + [(0, 0)] * (array.ndim - 2), mode="edge")


def _hinge_text(hinge: float | None) -> str:
    return "none" if hinge is None else f"{hinge:g}"


class TableOfSection(Protocol):
    """What the matching of the tables to the strips reads of a table (`SectionTable`,
    `cavitation_tables.CavitationTable`)."""

    @property
    def section(self) -> str: ...
    @property
    def hinge_x_over_c(self) -> float | None: ...


def _table_for(
    part: LiftingPart, airfoil: Airfoil, hinge_of_flap: float | None,
    tables: Sequence[TableOfSection]
) -> int:
    """The index in `tables` of the table of the airfoil `airfoil` of `part` (an airfoil of a run
    of `Shape.airfoils`), for a strip that has the flap with hinge `hinge_of_flap` (None: no
    flap). Raise `MissingKeys` when there is no table of the section, or none with the hinge
    that is needed.

    A strip with no flap takes a table with no hinge. Else it takes the table of the hinge of
    the flap of its part, and else the table of the one hinge that the tables of the section
    have (ruling F11 of the plan `2026-11-27-force-balance`): a part with no flap and a foil
    with a flap can have one section. The strip reads that table at flap angle 0
    (`read_strip_drag`; a flap angle 0 outside the flap axis of the table gives the flap line
    of `sim.validity.DragCheck`). A part with no flap whose section has two hinged tables and
    no table with no hinge is refused. The kept step (`table_jobs.table_jobs`) lists the
    tables so that this rule takes the table that the step made for the strip."""
    sid = section_id(airfoil)
    same = [i for i, table in enumerate(tables) if table.section == sid]
    part_hinge = flap_hinge(part, part.flaps[0]) if isinstance(part, Foil) and part.flaps else None
    hinges: list[float] = []
    for i in same:
        have = tables[i].hinge_x_over_c
        if have is not None and not any(same_hinge(have, h) for h in hinges):
            hinges.append(have)
    wanted: list[float | None] = [hinge_of_flap]
    if hinge_of_flap is None:
        wanted = [None, part_hinge, *(hinges if len(hinges) == 1 else [])]
    for hinge in wanted:
        for i in same:
            have = tables[i].hinge_x_over_c
            if same_hinge(have, hinge):
                return i
    where = f"part {part.name!r}, section {airfoil.name!r} (id {sid})"
    if not same:
        raise MissingKeys(
            f"viscous: {where} has no section table; give its table, or use the kept tables "
            '(tables="kept", made with scripts/make_tables.py)',
            data={"part": part.name, "section": sid, "name": airfoil.name, "missing": sid},
        )
    have_text = ", ".join(_hinge_text(h) for h in hinges) or "none"
    need = _hinge_text(hinge_of_flap if hinge_of_flap is not None else part_hinge)
    raise MissingKeys(
        f"viscous: {where} needs a section table with the hinge {need}, but the tables of the "
        f"section have the hinges {have_text}. One section with two hinge places (two foils "
        "with a flap, or a part with no flap and two hinged tables) needs a table for each "
        "hinge that the craft needs: give them, give the flaps of the foils with this section "
        "one hinge place, or use the kept tables (tables=\"kept\", made with "
        "scripts/make_tables.py)",
        data={
            "part": part.name, "section": sid, "name": airfoil.name, "hinge": need,
            "available": [tables[i].hinge_x_over_c for i in same],
        },
    )


def _cell_text(branch: DragBranch, cell: tuple[int, int]) -> str:
    flap = math.degrees(branch.flap0 + cell[0] * branch.dflap)
    reynolds = 10.0 ** (branch.log_re0 + cell[1] * branch.dlog_re)
    return f"flap {flap:.1f} deg, Re {reynolds:.3g}"


def strip_runs(lay: Layout, part: int) -> Iterator[tuple[int, AirfoilRun, float]]:
    """For each strip of the lifting part number `part` of `lay`, in the order of the strips:
    the strip, the run of `Shape.airfoils` around its `strip_eta`, and `strip_mix` (the rule of
    `strip_tables`; exactly 0.0 in a run with `step` True). The shape is the shape that the
    mesh read (`Layout.shape_of`). The runs are checked first (`checked_runs`)."""
    shape = lay.shape_of(part)
    runs = checked_runs(shape.owner, shape.airfoils, shape.declared_at)
    # The ends of the runs: the first `eta_from`, then each `eta_to`. For a typed part these
    # are the `eta` of its sections.
    stations = np.array([runs[0].eta_from, *(run.eta_to for run in runs)])
    for s in np.flatnonzero(lay.strip_part == part):
        eta = float(lay.strip_eta[s])
        k = int(np.clip(np.searchsorted(stations, eta, side="right") - 1, 0, len(stations) - 2))
        run = runs[k]
        if run.step:
            yield int(s), run, 0.0
        else:
            mix = float(np.clip((eta - stations[k]) / (stations[k + 1] - stations[k]), 0.0, 1.0))
            yield int(s), run, mix


def match_strips(
    craft: Craft, lay: Layout, found: Sequence[TableOfSection]
) -> tuple[NDArray[np.int64], NDArray[np.float64], dict[tuple[int, int], None]]:
    """The matching of the strips of `lay` to the tables `found` (the rule of `strip_tables`):
    `strip_table (S, 2)`, `strip_mix (S,)` and the used pairs `(part, table)` in order of first
    use."""
    parts = craft.lifting_parts()
    # The hinge of each row of `Layout.flap_signals`: by part, the flaps in the order of
    # `Foil.flaps`, then the moving panels (no hinge; `strip_flap` of their strips is -1).
    hinges: list[float | None] = []
    for part in parts:
        if isinstance(part, Foil):
            hinges += [flap_hinge(part, flap) for flap in part.flaps]
            hinges += [None] * len(part.panels)
    count = len(lay.strip_part)
    strip_table = np.zeros((count, 2), dtype=np.int64)
    strip_mix = np.zeros(count)
    used: dict[tuple[int, int], None] = {}
    for p, part in enumerate(parts):
        for s, run, mix in strip_runs(lay, p):
            flap = int(lay.strip_flap[s])
            hinge = hinges[flap] if flap >= 0 else None
            if run.step:
                # One airfoil in the run: one table and no mix (ruling W14).
                table = _table_for(part, run.airfoil_from, hinge, found)
                strip_table[s] = [table, table]
            else:
                strip_table[s] = [_table_for(part, run.airfoil_from, hinge, found),
                                  _table_for(part, run.airfoil_to, hinge, found)]
            strip_mix[s] = mix
            for index in strip_table[s]:
                used[(p, int(index))] = None
    return strip_table, strip_mix, used


def strip_tables(
    craft: Craft, lay: Layout, solve: Solve
) -> tuple[StripTables, tuple[HealthLine, ...]]:
    """Match the section tables of `solve` to the strips of `lay`, and make the arrays of the
    engines. A solve with no tables (`tables` None) is refused (`InvalidDefinition`).

    Rule (design 19.36, design 6.2): a strip takes the tables of the two airfoils of the run of
    `Shape.airfoils` of its part around its `strip_eta`, with `strip_mix` linear in `eta` between
    the two ends of the run. A strip in a run with `step` True takes the table of `airfoil_from`
    two times, with `strip_mix` exactly 0 (ruling W14). The shape is the shape that the mesh read
    (`Layout.shape_of`, `Mesh.shape_of`). For a typed part a run goes from one section to the
    next. The runs are checked first (`checked_runs`: from 0.0 to 1.0 with no gap; a fault is
    refused with the part). A table
    matches a section when `section == section_id(airfoil)` and its hinge is the hinge of the
    flap of the strip (None for a strip with no flap; a table with a hinge also
    serves a strip with no flap of a part that has that hinge, at flap angle 0). Raise
    `MissingKeys` for a section with no table and for a table with another hinge; the message
    names the part, the section and `scripts/make_tables.py`. A solve with `tables="kept"` is
    refused (`InvalidDefinition`): the build gives this function the kept tables
    (`table_jobs.kept_solve`).

    The notes (the second value, health lines for each part and table that a strip uses; the
    build makes them build notes): a branch of the chosen setting with `confidence_min` below
    `CONFIDENCE_NOTE` (`DRAG_TABLE_LOW_CONFIDENCE_KIND`; the note gives the smallest value and
    its cell: flap angle and Reynolds number), and a branch with an open end
    (`DRAG_TABLE_OPEN_SWEEP_KIND`, one note for each side; the sweep did not reach the stall on
    that side).
    """
    found = solve.tables
    if found is None or found == KEPT:
        raise InvalidDefinition(
            f"viscous: the solve has no section tables (tables={found!r}); give the tables of "
            "the craft (`hs.read_section_tables`), or build with tables=\"kept\" "
            "(`hs.build` reads the kept tables). tables=\"kept\" is a setting: "
            "`table_jobs.kept_solve` must run first and give the kept tables",
            data={"field": "tables"},
        )
    parts = craft.lifting_parts()
    branches = [branch_of(table, solve.transition) for table in found]
    strip_table, strip_mix, used = match_strips(craft, lay, found)
    notes: list[HealthLine] = []
    for p, index in sorted(used):
        branch, table = branches[index], found[index]
        what = f"viscous: part {parts[p].name!r}, section {table.name!r} ({table.section})"
        subject = (parts[p].name, table.name, table.section)
        if branch.confidence_min < CONFIDENCE_NOTE:
            f, r = np.unravel_index(int(np.argmin(branch.confidence)), branch.confidence.shape)
            notes.append(DRAG_TABLE_LOW_CONFIDENCE_KIND.line(
                f"{what}: the confidence of the {solve.transition} setting is "
                f"{branch.confidence_min:.3g} at {_cell_text(branch, (int(f), int(r)))}, "
                f"below {CONFIDENCE_NOTE:g}; the section drag there is not reliable",
                subject=subject,
            ))
        for side, flags in (("low", branch.open_low), ("high", branch.open_high)):
            if flags.any():
                notes.append(DRAG_TABLE_OPEN_SWEEP_KIND.line(
                    f"viscous: part {parts[p].name!r}, section {table.name!r} ({table.section}): "
                    f"the incidence sweep is open {side} in {int(flags.sum())} of {flags.size} "
                    f"cells; it does not reach the stall on that side and the drag outside it "
                    "is the end value",
                    subject=(*subject, side),
                ))
    flaps = max(b.n_flap for b in branches)
    res = max(b.n_re for b in branches)
    tables = StripTables(
        log_re0=np.array([b.log_re0 for b in branches]),
        dlog_re=np.array([b.dlog_re for b in branches]),
        flap0=np.array([b.flap0 for b in branches]),
        dflap=np.array([b.dflap for b in branches]),
        n_re=np.array([b.n_re for b in branches], dtype=np.int64),
        n_flap=np.array([b.n_flap for b in branches], dtype=np.int64),
        cl_low=np.stack([pad_cells(b.cl_low, flaps, res) for b in branches]),
        cl_high=np.stack([pad_cells(b.cl_high, flaps, res) for b in branches]),
        cd=np.stack([pad_cells(b.cd, flaps, res) for b in branches]),
        strip_table=strip_table,
        strip_mix=strip_mix,
        viscosity_m2s=solve.viscosity_m2s,
    )
    return tables, tuple(notes)


def read_strip_drag(
    tables: StripTables,
    cl: ArrayLike,
    speed_ms: ArrayLike,
    chord_m: ArrayLike,
    flap: ArrayLike,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """The section drag coefficient of each strip: `(cd, cl_low, cl_high, log_re)`, each `(S,)`.

    `cl` is the lift coefficient of the strip, `speed_ms` the speed of the flow at the strip,
    `chord_m` the strip chord, `flap` the flap angle (rad; 0 for a strip with no flap).
    `log_re = log10(|speed| chord / viscosity)`. For each of the two tables of a strip the rule
    of `read_drag` applies; then the results mix with `strip_mix`:
    `value = (1 - mix) value_0 + mix value_1`.

    The two tables of all strips are read in one pass over `(2, S)`: the axes, the counts and the
    cells of each table are taken per strip by `strip_table`. Each value is the value of
    `read_branch` on that table, bit for bit (the same operations in the same order); one pass
    costs about a fifth of one call of `read_branch` for each table (the record
    `docs/validation/live_desk.md` section 6.3).
    """
    cl_a, flap_a = np.asarray(cl, dtype=np.float64), np.asarray(flap, dtype=np.float64)
    reynolds = np.abs(np.asarray(speed_ms, dtype=np.float64)) * np.asarray(
        chord_m, dtype=np.float64
    ) / tables.viscosity_m2s
    log_re = np.log10(np.maximum(reynolds, 1e-300))
    table = tables.strip_table.T  # (2, S): the table of each column of each strip
    n_flap, n_re = tables.n_flap[table], tables.n_re[table]
    x = np.clip((flap_a - tables.flap0[table]) / tables.dflap[table], 0.0, n_flap - 1)
    y = np.clip((log_re - tables.log_re0[table]) / tables.dlog_re[table], 0.0, n_re - 1)
    x = np.where(n_flap == 1, 0.0, x)
    f0, f1, wf = _node_cells(x, n_flap)
    r0, r1, wr = _node_cells(y, n_re)
    cl_2 = np.broadcast_to(cl_a, table.shape)
    drag = np.zeros(table.shape)
    low = np.zeros(table.shape)
    high = np.zeros(table.shape)
    not_number = np.isnan(cl_2)
    # The nodes and the sums in the order of `read_branch`.
    for f, wf_node in ((f0, 1.0 - wf), (f1, wf)):
        for r, wr_node in ((r0, 1.0 - wr), (r1, wr)):
            weight = wf_node * wr_node
            lo, hi = tables.cl_low[table, f, r], tables.cl_high[table, f, r]
            span = hi - lo
            fraction = np.where(span > 0.0, (cl_2 - lo) / np.where(span > 0.0, span, 1.0), 0.0)
            z = np.clip(np.where(not_number, 0.0, fraction), 0.0, 1.0) * (CL_NODES - 1)
            j0 = np.minimum(np.floor(z).astype(np.intp), CL_NODES - 2)
            wz = z - j0
            node = tables.cd[table, f, r, j0] * (1.0 - wz) + tables.cd[table, f, r, j0 + 1] * wz
            drag += weight * node
            low += weight * lo
            high += weight * hi
    drag = np.where(not_number, np.nan, drag)
    mix = tables.strip_mix
    return ((1.0 - mix) * drag[0] + mix * drag[1], (1.0 - mix) * low[0] + mix * low[1],
            (1.0 - mix) * high[0] + mix * high[1], log_re)


def _node_cells(
    position: NDArray[np.float64], count: NDArray[np.int64]
) -> tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.float64]]:
    """`node_cell` for each element, with its own `count`: where `count` is 1 both indices are
    0 and the weight is 0."""
    single = count == 1
    first = np.where(single, 0, np.minimum(np.floor(position).astype(np.intp), count - 2))
    return first, np.where(single, 0, first + 1), np.where(single, 0.0, position - first)
