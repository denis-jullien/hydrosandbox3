"""The section drag of a strip, read from a section table by the strip lift coefficient
(design 19.36, "The section drag of a strip").

`branch_of` cuts one setting of a `SectionTable` into a `DragBranch`: for each flap and
Reynolds node, the drag on a uniform grid of the lift coefficient, between the smallest and the
largest lift of the incidence sweep. `read_drag` reads it. The two engines and the host use the
rule of `read_drag`; it has no other source (a call of the plan `2026-11-27-force-balance`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.section_table import SETTINGS, SectionTable
from hydrosandbox.errors import InvalidDefinition

CL_NODES: Final = 33
"""The number of values of the lift coefficient of a branch (a call of the plan
`2026-11-27-force-balance`)."""

_AXIS_TOL = 1e-6


@dataclass(frozen=True)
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


def _uniform(axis: NDArray[np.float64], what: str) -> tuple[float, float]:
    """The first value and the step of a uniform axis; the step is 1.0 for one value."""
    if axis.size == 1:
        return float(axis[0]), 1.0
    steps = np.diff(axis)
    if np.any(steps <= 0) or np.ptp(steps) > _AXIS_TOL * steps.max():
        raise InvalidDefinition(
            f"drag branch: the axis {what} is not uniform and increasing",
            data={"axis": what},
        )
    return float(axis[0]), float(steps.mean())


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
    log_re0, dlog_re = _uniform(np.log10(table.re), "re")
    flap0, dflap = _uniform(table.flap_rad, "flap_rad")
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


def _cell(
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
    cl_a = np.asarray(cl, dtype=np.float64)
    x = np.clip((np.asarray(flap, dtype=np.float64) - branch.flap0) / branch.dflap,
                0.0, branch.n_flap - 1)
    y = np.clip((np.asarray(log_re, dtype=np.float64) - branch.log_re0) / branch.dlog_re,
                0.0, branch.n_re - 1)
    if branch.n_flap == 1:
        x = np.zeros_like(x)
    f0, f1, wf = _cell(x, branch.n_flap)
    r0, r1, wr = _cell(y, branch.n_re)
    drag = np.zeros(cl_a.shape)
    low = np.zeros(cl_a.shape)
    high = np.zeros(cl_a.shape)
    for f, wf_node in ((f0, 1.0 - wf), (f1, wf)):
        for r, wr_node in ((r0, 1.0 - wr), (r1, wr)):
            weight = wf_node * wr_node
            lo, hi = branch.cl_low[f, r], branch.cl_high[f, r]
            span = hi - lo
            fraction = np.where(span > 0.0, (cl_a - lo) / np.where(span > 0.0, span, 1.0), 0.0)
            z = np.clip(fraction, 0.0, 1.0) * (CL_NODES - 1)
            j0 = np.minimum(np.floor(z).astype(np.intp), CL_NODES - 2)
            wz = z - j0
            node = branch.cd[f, r, j0] * (1.0 - wz) + branch.cd[f, r, j0 + 1] * wz
            drag += weight * node
            low += weight * lo
            high += weight * hi
    return drag, low, high
