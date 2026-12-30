"""The hinge moment of a flap, read from the section tables (design "The hinge moment of a flap").

A table with a hinge holds the hinge-moment coefficient `ch` against the lift coefficient `ch_cl`
of the hinge tool, for one setting, the tripped one (`SectionTable.ch`, `SectionTable.ch_cl`).
`hinge_branch_of` cuts it into a `HingeBranch`: for each flap and Reynolds node, `ch` on a uniform
grid of the lift coefficient. It follows the rule of `drag_tables.branch_of`. `flap_tables` matches
the branches to the strips of a layout, and `flap_section_moments` sums the moment of each flap
(host, fp64; the sum is the compiled `kernels.hinge_moments`). The reading is the rule of
`drag_tables.read_branch` with a flag of each cell (`kernels._hinge_read`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.section_table import SectionTable
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.solve import KEPT, Solve
from hydrosandbox.solver.drag_tables import (
    CL_NODES,
    StripDrag,
    match_strips,
    pad_cells,
    uniform_axis,
)
from hydrosandbox.solver.layout import Layout, read_only


@dataclass(frozen=True, eq=False)
class HingeBranch:
    """The hinge value of a table, as `ch` by lift coefficient.

    - `log_re0`, `dlog_re`, `n_re`, `flap0`, `dflap`, `n_flap`: the axes, as in `DragBranch`.
    - `cl_low`, `cl_high` `(F, R)`: the smallest and the largest `ch_cl` of the part of the sweep
      that the cell holds.
    - `ch (F, R, CL_NODES)`: `ch` at `CL_NODES` values of the lift coefficient, uniform from
      `cl_low` to `cl_high`.
    - `borrowed (F, R)`: true for a cell with no branch of its own, which holds the arrays of the
      nearest cell that has one (`hinge_branch_of`).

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
    ch: NDArray[np.float64]
    borrowed: NDArray[np.bool_]

    def __post_init__(self) -> None:
        for name in ("cl_low", "cl_high", "ch", "borrowed"):
            array = np.array(getattr(self, name))
            array.setflags(write=False)
            object.__setattr__(self, name, array)


def _own_cell(
    ch: NDArray[np.float64], ch_cl: NDArray[np.float64]
) -> tuple[float, float, NDArray[np.float64]] | None:
    """The branch of one cell, or None when the cell has none (see `hinge_branch_of`)."""
    have = np.isfinite(ch) & np.isfinite(ch_cl)
    if have.sum() < 2:
        return None
    cl, value = ch_cl[have], ch[have]
    first, last = int(np.argmin(cl)), int(np.argmax(cl))
    if first >= last:
        return None
    part = np.maximum.accumulate(cl[first : last + 1])
    grid = np.linspace(cl[first], cl[last], CL_NODES)
    return float(cl[first]), float(cl[last]), np.interp(grid, part, value[first : last + 1])


def hinge_branch_of(table: SectionTable) -> HingeBranch:
    """The hinge branch of `table`. Raise `InvalidDefinition` for a table with no hinge, for an
    axis that is not uniform, and for a table with no cell that has a branch.

    Rule (a call of the design; the part of the sweep and its resampling are those of
    `drag_tables.branch_of`):

    1. In a cell (flap node, Reynolds node), keep the points of the incidence sweep that have
       a value: `ch` and `ch_cl` are both finite.
    2. Take the part from the smallest `ch_cl` to the largest. Make `ch_cl` there non-decreasing
       (running maximum). Resample `ch` linearly on `CL_NODES` values, uniform from the
       smallest to the largest `ch_cl`.
    3. A cell with fewer than 2 points, or with its smallest `ch_cl` after its largest, has no
       branch of its own. It takes the arrays of the nearest cell of the flap axis that has
       one, at the same Reynolds node (a tie: the smaller flap angle in absolute value). Else it
       takes the same from the nearest Reynolds node (a tie: the smaller node). `borrowed` is
       true for it.
    """
    if table.ch is None or table.ch_cl is None:
        raise InvalidDefinition(
            "hinge branch: the table has no hinge value (a table with no hinge)",
            data={"section": table.section},
        )
    log_re0, dlog_re = uniform_axis(np.log10(table.re), "re", "hinge branch")
    flap0, dflap = uniform_axis(table.flap_rad, "flap_rad", "hinge branch")
    n_flap, n_re = table.flap_rad.size, table.re.size
    own = {
        (f, r): _own_cell(table.ch[f, r], table.ch_cl[f, r])
        for f in range(n_flap) for r in range(n_re)
    }
    if all(cell is None for cell in own.values()):
        raise InvalidDefinition(
            "hinge branch: no cell of the table has two points with a hinge value",
            data={"section": table.section},
        )
    low = np.zeros((n_flap, n_re))
    high = np.zeros((n_flap, n_re))
    value = np.zeros((n_flap, n_re, CL_NODES))
    borrowed = np.zeros((n_flap, n_re), dtype=bool)
    for f in range(n_flap):
        for r in range(n_re):
            source = (f, r)
            if own[source] is None:
                borrowed[f, r] = True
                for r2 in sorted(range(n_re), key=lambda node: (abs(node - r), node)):
                    near = [g for g in range(n_flap) if own[(g, r2)] is not None]
                    if near:
                        source = (min(near, key=lambda g: (
                            abs(g - f), abs(float(table.flap_rad[g])))), r2)
                        break
            cell = own[source]
            assert cell is not None
            low[f, r], high[f, r], value[f, r] = cell
    return HingeBranch(
        log_re0=log_re0, dlog_re=dlog_re, n_re=n_re, flap0=flap0, dflap=dflap, n_flap=n_flap,
        cl_low=low, cl_high=high, ch=value, borrowed=borrowed,
    )


@dataclass(frozen=True, eq=False)
class FlapTables:
    """The hinge branches of a simulator, in the padded form of `StripTables` (host, fp64).

    `T` is the number of tables that a strip of a flap uses, `S` the number of strips, `Fmax` and
    `Rmax` the largest flap and Reynolds counts. A table with fewer cells repeats its last cell.

    - `log_re0, dlog_re, flap0, dflap` `(T,)`, `n_re, n_flap` `(T,)` int: the axes.
    - `cl_low, cl_high` `(T, Fmax, Rmax)`, `ch (T, Fmax, Rmax, CL_NODES)`, `borrowed
      (T, Fmax, Rmax)`: the arrays of `HingeBranch`.
    - `strip_table (S, 2)` int and `strip_mix (S,)`: the matching of `StripTables`, in the rows of
      these arrays. A strip with no flap has `[0, 0]` and 0.0: it is not read.
    - `viscosity_m2s`: the kinematic viscosity.
    - `_prepared`: one record for each layout; a `FlapTables` is made for one layout.

    The hinge branch has one setting, so it is the same for a solve with the free setting and a
    solve with the tripped one. The arrays are read-only. The record compares and hashes by
    identity.
    """

    log_re0: NDArray[np.float64]
    dlog_re: NDArray[np.float64]
    flap0: NDArray[np.float64]
    dflap: NDArray[np.float64]
    n_re: NDArray[np.int64]
    n_flap: NDArray[np.int64]
    cl_low: NDArray[np.float64]
    cl_high: NDArray[np.float64]
    ch: NDArray[np.float64]
    borrowed: NDArray[np.bool_]
    strip_table: NDArray[np.int64]
    strip_mix: NDArray[np.float64]
    viscosity_m2s: float
    _prepared: list[_Prepared] = field(init=False, repr=False, compare=False, default_factory=list)

    def __post_init__(self) -> None:
        for name in (
            "log_re0", "dlog_re", "flap0", "dflap", "n_re", "n_flap", "cl_low", "cl_high", "ch",
            "borrowed", "strip_table", "strip_mix",
        ):
            array = np.array(getattr(self, name))
            array.setflags(write=False)
            object.__setattr__(self, name, array)


def flap_tables(craft: Craft, lay: Layout, solve: Solve) -> FlapTables | None:
    """The hinge branches for the strips of the flaps of `lay`, or None for a craft with no flap.

    A strip takes the tables of its two sections as `drag_tables.strip_tables` does
    (`match_strips`). Only the tables of strips with a flap are cut into branches. Raise
    `InvalidDefinition` for a solve with no tables, as `strip_tables` does.
    """
    if not (lay.strip_flap >= 0).any():
        return None
    found = solve.tables
    if found is None or found == KEPT:
        raise InvalidDefinition(
            f"hinge: the solve has no section tables (tables={found!r}); give the tables of the "
            "craft, or build with tables=\"kept\"",
            data={"field": "tables"},
        )
    matched, mix, _ = match_strips(craft, lay, found)
    flapped = lay.strip_flap >= 0
    used = sorted({int(t) for t in matched[flapped].reshape(-1)})
    row = {table: i for i, table in enumerate(used)}
    branches = [hinge_branch_of(found[table]) for table in used]
    strip_table = np.zeros_like(matched)
    strip_table[flapped] = np.vectorize(row.__getitem__)(matched[flapped])
    flaps = max(b.n_flap for b in branches)
    res = max(b.n_re for b in branches)
    return FlapTables(
        log_re0=np.array([b.log_re0 for b in branches]),
        dlog_re=np.array([b.dlog_re for b in branches]),
        flap0=np.array([b.flap0 for b in branches]),
        dflap=np.array([b.dflap for b in branches]),
        n_re=np.array([b.n_re for b in branches], dtype=np.int64),
        n_flap=np.array([b.n_flap for b in branches], dtype=np.int64),
        cl_low=np.stack([pad_cells(b.cl_low, flaps, res) for b in branches]),
        cl_high=np.stack([pad_cells(b.cl_high, flaps, res) for b in branches]),
        ch=np.stack([pad_cells(b.ch, flaps, res) for b in branches]),
        borrowed=np.stack(
            [pad_cells(b.borrowed.astype(np.float64), flaps, res) > 0.5 for b in branches]
        ),
        strip_table=strip_table,
        strip_mix=np.where(flapped, mix, 0.0),
        viscosity_m2s=solve.viscosity_m2s,
    )


HINGE_CAUSES = ("lift", "borrowed", "flap", "reynolds")
"""The causes of a reading at an end value, in the order of the columns of `FlapMoments.causes`:
the lift coefficient is outside the range of a cell (`cl_low`, `cl_high` of that cell), the
reading uses a cell that borrowed its arrays, the flap angle is outside the flap axis, the
Reynolds number is outside the Reynolds axis."""


class FlapMoments(NamedTuple):
    """The moment of each flap about its hinge axis, N m (F flaps, S strips), for one step.

    - `flap_nm` `(F,)`: the sum over the strips of the flap, positive toward a positive flap
      angle.
    - `strip_ch` `(S,)`: the hinge-moment coefficient of each strip, mixed from its two tables;
      0 for a strip with no flap and for a strip with no speed; NaN for a speed that is not a
      number.
    - `outside` `(S,)` bool: one or more of the causes is true for the strip.
    - `causes` `(S, 4)` bool: the causes of `HINGE_CAUSES` for each strip, in the cells and
      tables that have a weight above zero in the reading (`flap_section_moments`, step 3).
    """

    flap_nm: NDArray[np.float64]
    strip_ch: NDArray[np.float64]
    outside: NDArray[np.bool_]
    causes: NDArray[np.bool_]


_Array = NDArray[Any]


@dataclass(frozen=True, eq=False)
class _Prepared:
    """What `flap_section_moments` needs of a layout, made one time for a `FlapTables`: `fixed`,
    the first arguments of `kernels.hinge_moments` (the tables, then the strips with a flap:
    their row, their flap, their two tables, `strip_mix`, chord, width and hinge cosine)."""

    layout: Layout
    fixed: tuple[_Array, _Array, _Array, _Array, _Array, _Array, _Array, _Array, _Array, _Array,
                 _Array, _Array, _Array, float]


def _prepare(tables: FlapTables, lay: Layout) -> _Prepared:
    """The record of `lay` for `tables`; kept in `tables` for the next call with the same layout."""
    for kept in tables._prepared:
        if kept.layout is lay:
            return kept
    rows = np.flatnonzero(lay.strip_flap >= 0)

    def plain(values: ArrayLike, dtype: Any = np.float64) -> NDArray[Any]:
        """A new array: Numba compiles a kernel again for a read-only one."""
        return np.array(values, dtype=dtype, order="C")

    axes = np.stack((tables.flap0, tables.dflap, tables.log_re0, tables.dlog_re), axis=1)
    fixed = (
        plain(axes), plain(np.stack((tables.n_flap, tables.n_re), axis=1), np.int64),
        plain(tables.cl_low), plain(tables.cl_high), plain(tables.ch),
        plain(tables.borrowed, np.bool_), plain(rows, np.int64),
        plain(lay.strip_flap[rows], np.int64), plain(tables.strip_table[rows], np.int64),
        plain(tables.strip_mix[rows]), plain(lay.strip_chord_m[rows]),
        plain(lay.strip_width_m[rows]), plain(lay.strip_hinge_cos[rows]),
        float(tables.viscosity_m2s),
    )
    made = _Prepared(lay, fixed)
    tables._prepared.append(made)
    return made


def flap_section_moments(
    lay: Layout,
    tables: FlapTables,
    drag: StripDrag,
    flap_rad: ArrayLike,
    density_kgm3: float,
    *,
    wet: ArrayLike | None = None,
) -> FlapMoments:
    """The moment of each flap of `lay` about its hinge axis, from the lift coefficient and the
    speed of the strips in `drag` (`StripDrag.strip_cl`, `strip_speed_ms`), the flap angles
    `flap_rad` (F,) in rad (the order of `Layout.flap_signals`) and the density `density_kgm3`.

    `drag` is the section drag of one step: its strip arrays are `(S,)`. The rule, for each
    strip `s` with a flap (`strip_flap[s] >= 0`):

    1. `c_l = drag.strip_cl[s]` and `|V| = drag.strip_speed_ms[s]` (`reference.drag.section_drag`).
    2. `Re = |V| c / nu`, with `c = Layout.strip_chord_m` and `nu = tables.viscosity_m2s`.
    3. `c_h` of a strip: its cells are, in each of its two tables, the two flap nodes and the
       two Reynolds nodes around the flap angle and `log10 Re` (the end node outside an axis).
       Each cell is read at `c_l` of the strip, clamped to the ends of that cell
       (`cl_low[f, r]`, `cl_high[f, r]`), linear between its `CL_NODES` values. The cell
       values mix linearly in the flap angle, in `log10 Re` and between the two tables
       (`strip_mix`). This is the rule of `drag_tables.read_branch`: each cell has its own ends.
    4. `dM = 1/2 rho |V|^2 c^2 w c_h cos`, with `w = Layout.strip_width_m` and
       `cos = Layout.strip_hinge_cos`: the projection of the strip on the hinge axis. A strip
       with `|V| = 0` has `dM = 0`. With `wet` (S,), the area fraction of each strip of the cut
       at the calm-water plane (`reference.cut.Cut.strip_wet`, free-surface design 5.3), `w` is
       `Layout.strip_width_m * wet`: a dry strip (0) has `dM = 0` (the zero form of 5.3: a dry
       ring carries no load) and a laid-out strut strip has its laid-out width. None: the rest
       width (no cut).
    5. `flap_nm[f]` is the sum of `dM` over the strips of flap `f`. The sign is that of the
       flap angle: positive when it turns the trailing edge toward the lower side. In normal
       flight (positive lift, flap near 0) it is negative.

    `causes` (`HINGE_CAUSES`) of a strip: `c_l` is below `cl_low` or above `cl_high` of a cell
    of step 3 that has a weight above zero ("lift"), such a cell is `borrowed` ("borrowed"),
    the flap angle ("flap") or `Re` ("reynolds") is outside the axis of a table that the strip
    uses with a weight above zero. `outside` is true when one cause is true. A strip with no
    speed or no flap: all false. A speed that is not a number gives a moment that is not a
    number for its flap, and no cause.

    The use of the lift coefficient of the lattice in place of the one of the hinge tool, the
    place of the hinge value in the chord (`c_h` by `1/2 rho V^2 c^2` on the whole strip chord)
    and a strip with sweep (`cos`) have no source: they are calls of the design.
    """
    flap = np.asarray(flap_rad, dtype=np.float64)
    if flap.shape != (len(lay.flap_signals),):
        raise InvalidDefinition(
            f"hinge moment: the flap angles have the shape {flap.shape}, the layout has "
            f"{len(lay.flap_signals)} flaps: give one angle for each flap",
            data={"shape": flap.shape, "flaps": len(lay.flap_signals)},
        )
    cl = np.asarray(drag.strip_cl, dtype=np.float64)
    speed = np.abs(np.asarray(drag.strip_speed_ms, dtype=np.float64))
    if cl.shape != (len(lay.strip_part),) or speed.shape != cl.shape:
        raise InvalidDefinition(
            f"hinge moment: the section drag has the strip shape {cl.shape}, the layout has "
            f"{len(lay.strip_part)} strips: give the section drag of one step",
            data={"shape": cl.shape, "strips": len(lay.strip_part)},
        )
    from hydrosandbox.kernels import hinge_moments

    share = np.ones(cl.shape) if wet is None else np.array(wet, dtype=np.float64)
    flap_nm, strip_ch = np.zeros(len(flap)), np.zeros(cl.shape)
    causes = np.zeros((len(cl), len(HINGE_CAUSES)), dtype=np.bool_)
    hinge_moments(*_prepare(tables, lay).fixed, np.array(cl), np.array(speed), np.array(flap),
                  share, float(density_kgm3), flap_nm, strip_ch, causes)
    return FlapMoments(
        read_only(flap_nm, np.float64),
        read_only(strip_ch, np.float64),
        read_only(causes.any(axis=1), np.bool_),
        read_only(causes, np.bool_),
    )


LIFT_GAP_NOTE = 0.10
"""The size of `SectionTable.ch_cl_gap` above which a build gives a note (a call of the design)."""

HINGE_FREE_SETTING_KIND = Kind("hinge_free_setting")
"""The kind of note 1 of `hinge_notes` (a solve with the free setting). No subject, no number."""
HINGE_LIFT_GAP_KIND = Kind("hinge_lift_gap")
"""The kind of the note of `hinge_notes` for a `ch_cl_gap` above `LIFT_GAP_NOTE`. Its subject:
the part, the name and the section of the table. No number."""
HINGE_GAP_NOT_CHECKED_KIND = Kind("hinge_gap_not_checked")
"""The kind of the note of `hinge_notes` for a `ch_cl_gap` that is NaN. Its subject: the part,
the name and the section of the table. No number."""
HINGE_EMPTY_CELLS_KIND = Kind("hinge_empty_cells")
"""The kind of the note of `hinge_notes` for a table with empty cells. Its subject: the part,
the name and the section of the table. No number."""


def hinge_notes(craft: Craft, lay: Layout, solve: Solve) -> tuple[HealthLine, ...]:
    """The notes of the hinge value (health lines; the build makes them build notes), for a craft
    with a flap and a solve with section tables (none for a craft with no flap):

    1. A solve with the free setting: the hinge value has one setting, the tripped one, so it is
       the same for the two settings. One note (`HINGE_FREE_SETTING_KIND`).
    2. For each part and table that a strip with a flap uses, in order of the part and the table:
       - a note when `ch_cl_gap` is above `LIFT_GAP_NOTE` (`HINGE_LIFT_GAP_KIND`). The lift
         coefficient of the hinge tool is then far from that of the tripped table, and the
         hinge value there is not reliable;
       - a note when `ch_cl_gap` is NaN (`HINGE_GAP_NOT_CHECKED_KIND`): no point had the two
         values, so the gap is not checked;
       - a note when the table has empty cells (`ch_empty`, `HINGE_EMPTY_CELLS_KIND`): a reading
         there uses the cell of the nearest flap angle (`hinge_branch_of`) and gives a health
         line at each step.
    """
    found = solve.tables
    if not (lay.strip_flap >= 0).any() or found is None or found == KEPT:
        return ()
    notes: list[HealthLine] = []
    if solve.transition == "free":
        notes.append(HINGE_FREE_SETTING_KIND.line(
            "hinge: the solve has the free setting; the hinge value is that of the tripped "
            "setting (the hinge value has one setting)"
        ))
    matched, _, _ = match_strips(craft, lay, found)
    parts = craft.lifting_parts()
    used: set[tuple[int, int]] = set()
    for strip in np.flatnonzero(lay.strip_flap >= 0):
        used.update((int(lay.strip_part[strip]), int(table)) for table in matched[strip])
    for part, index in sorted(used):
        table = found[index]
        where = f"hinge: part {parts[part].name!r}, section {table.name!r} ({table.section}): "
        subject = (parts[part].name, table.name, table.section)
        gap = table.ch_cl_gap
        if gap is not None and gap > LIFT_GAP_NOTE:
            notes.append(HINGE_LIFT_GAP_KIND.line(
                f"{where}the lift coefficient of the hinge tool differs from the tripped table by "
                f"{gap:.3g} at the flap angle nearest 0, above {LIFT_GAP_NOTE:g}; the hinge value "
                "there is not reliable",
                subject=subject,
            ))
        elif gap is not None and np.isnan(gap):
            notes.append(HINGE_GAP_NOT_CHECKED_KIND.line(
                f"{where}the lift coefficient of the hinge tool is not checked against the "
                "tripped table: no point at the flap angle nearest 0 has the two values",
                subject=subject,
            ))
        if table.ch_empty:
            cells = table.flap_rad.size * table.re.size
            notes.append(HINGE_EMPTY_CELLS_KIND.line(
                f"{where}{table.ch_empty} of the {cells} cells of the hinge value "
                f"{'is' if table.ch_empty == 1 else 'are'} empty (XFOIL gave too few points); a "
                "reading there uses the cell of the nearest flap angle and gives a health line",
                subject=subject,
            ))
    return tuple(notes)
