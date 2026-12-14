"""The lone wing of design 19.31, tests 1 to 3: a march with the free ring wake, then the sheet
and the downwash in wind axes, for the comparison with NACA Reports 651 and 648
(`data/naca_651_648.json`).

The wing: `helpers.plate(6.0, 0.1, chordwise, 24, 6.0)`, a flat rectangular foil of aspect
ratio 6 and chord c = 0.1 m. 6 m/s at 10 deg, `dt = c / (chordwise U)`, wake 20 c, 35 c of
travel, `te_fraction` 0.2, `wake_core` 1.0, density 1025, `free_wake_m=math.inf`. The
quarter-chord line is on the body y axis, so the quarter-chord point is the body origin.

Wind axes at the last step: `s` along the relative flow (aft), `n` normal to it in the plane of
symmetry, positive in the direction of the downwash (the lift is along -n). The downwash angle
is `atan2(v . n, U + v . s)`, `v` the velocity of the bound rings, the wake rings and a straight
extension of the last wake row (`kernels.straight_wake`, 1e4 m, with the circulation of the
last row), with no core. The extension keeps the cut of the wake at 20 c out of the downwash.

The wake is the wake that the solve of the last step used (`StepOutput.wake`, before phase
`wake_free`): it goes with the bound circulation of that step. The march does the first
steps; the last step is a call of `step`.

Units of the reports: x in semispans behind the quarter-chord point (1 semispan = 3 c); h in
semispans below the trailing edge, along n. The trailing edge is at x = 0.25 (0.75 c behind the
quarter-chord point), as in the prototype (`wing.py`, `naca_compare.py`).
"""

import functools
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from helpers import plate
from numpy.typing import NDArray

from hydrosandbox.health import texts
from hydrosandbox.solver.reference.kernels import induced_velocity, straight_wake
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import FlowSettings, StepInput, StepOutput, step

DATA: dict[str, Any] = json.loads(
    (Path(__file__).parent / "data" / "naca_651_648.json").read_text())
"""The numbers of NACA Reports 651 and 648, with their figure and reading uncertainty."""

CHORD_M = 0.1
SPEED_MS = 6.0
ALPHA_RAD = math.radians(10.0)
ASPECT_RATIO = 6.0
SPANWISE = 24
DENSITY_KGM3 = 1025.0
WAKE_CHORDS = 20.0
TRAVEL_CHORDS = 35.0
CHORDS_IN_A_SEMISPAN = 0.5 * ASPECT_RATIO
TE_BEHIND_QUARTER_CHORD = 0.75
"""The trailing edge in chords behind the quarter-chord point."""
STATIONS = tuple(sorted({point[0] for series in DATA["fig_18"] for point in series["points"]}))
"""The stations of the largest downwash: each x of R651 Fig. 18, in semispans behind the
quarter-chord point. Test 1 reads the model at these x; it does not interpolate between
stations."""
ZETA = np.linspace(-1.5, 1.5, 121)
"""The points of a downwash profile along n, in chords from the level of the trailing edge."""


@dataclass(frozen=True)
class WingRun:
    """The result of one march of the lone wing. P nodes on the centre line of the sheet.

    - `cl`: the lift coefficient at the last step (force along -n over `0.5 rho U^2 S`).
    - `sheet` (P, 2): the centre line of the sheet (the node line of the plane of symmetry),
      sorted by x: x in semispans behind the quarter-chord point, h in semispans below the
      trailing edge (along n).
    - `peak` (len(STATIONS), 2): x in semispans, and the largest downwash angle (deg) on the
      line along n at this x (`STATIONS`, `ZETA`).
    - `on_sheet` (P,): the downwash angle (deg) at each node of `sheet`.
    - `seconds`: the time of the march.
    """

    cl: float
    sheet: NDArray[np.float64]
    peak: NDArray[np.float64]
    on_sheet: NDArray[np.float64]
    seconds: float


def wind_axes() -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """`(s, n)` in body axes: s along the relative flow (aft), n normal to it in the plane of
    symmetry, positive in the direction of the downwash."""
    s = -np.array([math.cos(ALPHA_RAD), 0.0, math.sin(ALPHA_RAD)])
    n = np.array([-math.sin(ALPHA_RAD), 0.0, math.cos(ALPHA_RAD)])
    return s, n


def wing_result(force_n: NDArray[np.float64], bound_corners: NDArray[np.float64],
                bound_gamma: NDArray[np.float64], te_nodes: NDArray[np.float64],
                wake_corners: NDArray[np.float64], wake_gamma: NDArray[np.float64],
                seconds: float = 0.0) -> WingRun:
    """The `WingRun` of the arrays of the last step: the force (3,) on the wing, the bound
    rings (R, 4, 3) and their circulation (R,), the trailing-edge nodes (S, 2, 3), the wake rings
    (W, 4, 3) by row, the newest row first, one ring for each strip in a row, and their
    circulation (W,)."""
    s_dir, n_dir = wind_axes()
    q_n = 0.5 * DENSITY_KGM3 * SPEED_MS**2 * ASPECT_RATIO * CHORD_M**2
    cl = float(-force_n @ n_dir / q_n)

    rows = wake_corners.reshape(-1, SPANWISE, 4, 3)
    gamma = wake_gamma.reshape(-1, SPANWISE)
    # The node line of the plane of symmetry: corner 0 of the strip SPANWISE // 2 in each row,
    # then the aft corner 3 of the last row. It starts at the trailing-edge node 0 of the strip.
    middle = SPANWISE // 2
    points = np.concatenate((rows[:, middle, 0], rows[-1:, middle, 3]))
    te_mid = te_nodes[middle, 0]
    xi = (points - te_mid) @ s_dir / CHORD_M
    h = (points - te_mid) @ n_dir / CHORD_M

    far = straight_wake(rows[-1][:, [3, 2]], s_dir, 1.0e4)
    rings = np.concatenate((bound_corners, rows.reshape(-1, 4, 3), far))
    strength = np.concatenate((bound_gamma, gamma.reshape(-1), gamma[-1]))

    def downwash(at: NDArray[np.float64]) -> NDArray[np.float64]:
        v = induced_velocity(at, rings, strength)
        return np.degrees(np.arctan2(v @ n_dir, SPEED_MS + v @ s_dir))

    # The quarter-chord point is the body origin; zeta is measured from the level of the
    # trailing edge along n.
    level = (te_mid @ n_dir) * n_dir
    peak = [(station, float(downwash(station * CHORDS_IN_A_SEMISPAN * CHORD_M * s_dir
                                     + ZETA[:, None] * CHORD_M * n_dir + level).max()))
            for station in STATIONS]
    on_sheet = downwash(te_mid + (xi[:, None] * s_dir + h[:, None] * n_dir) * CHORD_M)

    order = np.argsort(xi)
    # An approximation of the prototype: x puts the trailing edge 0.75 c (0.25 semispan) behind
    # the quarter-chord point along the wind. Along the wind it is 0.75 c cos(alpha), 0.2462
    # semispan at 10 deg. The x of the sheet is thus 0.0038 semispan too large.
    x = (xi + TE_BEHIND_QUARTER_CHORD) / CHORDS_IN_A_SEMISPAN
    sheet = np.stack((x[order], h[order] / CHORDS_IN_A_SEMISPAN), axis=1)
    return WingRun(cl, sheet, np.array(peak), on_sheet[order], seconds)


@functools.cache
def wing_run(chordwise: int = 4) -> WingRun:
    """March the lone wing with `chordwise` rings along the chord (kept for the session)."""
    _, lay = plate(ASPECT_RATIO, CHORD_M, chordwise, SPANWISE, SPEED_MS)
    settings = FlowSettings(dt_s=CHORD_M / (chordwise * SPEED_MS), te_fraction=0.2,
                            wake_length_m=WAKE_CHORDS * CHORD_M, density_kgm3=DENSITY_KGM3,
                            wake_core=1.0, free_wake_m=math.inf)
    steps = round(TRAVEL_CHORDS * chordwise)
    nu = np.array([SPEED_MS * math.cos(ALPHA_RAD), 0.0, SPEED_MS * math.sin(ALPHA_RAD),
                   0.0, 0.0, 0.0])
    start = time.perf_counter()
    first = march(lay, MarchInput(np.tile(nu, (steps - 1, 1)), ({},) * (steps - 1), None),
                  settings)
    last = step(lay, settings, first.state, StepInput(nu, {}))
    seconds = time.perf_counter() - start
    if first.health_lines or not isinstance(last, StepOutput) or last.health_lines:
        # Not an AssertionError: the strict expected failure of test 3b must not take a bad
        # march as its own failure.
        raise RuntimeError(f"the march of the wing is not healthy: {texts(first.health_lines)}, "
                           f"{texts(last.health_lines, steps=False)}")
    return wing_result(np.asarray(last.loads.part_wrench).sum(axis=0)[:3],
                       np.asarray(last.geometry.corners), np.asarray(last.gamma),
                       np.asarray(last.geometry.te_nodes), np.asarray(last.wake.corners),
                       np.asarray(last.wake_gamma), seconds)


def slope_ratio(run: WingRun) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """`(xi, ratio)` at each node of the centre line but the first and the last: xi in chords
    behind the trailing edge, and the slope of the line (central differences of h over x) over
    the tangent of the downwash at the node (`on_sheet`)."""
    x, h = run.sheet[:, 0], run.sheet[:, 1]
    slope = (h[2:] - h[:-2]) / (x[2:] - x[:-2])
    xi = x[1:-1] * CHORDS_IN_A_SEMISPAN - TE_BEHIND_QUARTER_CHORD
    return xi, slope / np.tan(np.radians(run.on_sheet[1:-1]))


def interval_ratio(run: WingRun, first_c: float, last_c: float) -> tuple[float, float, float]:
    """`(ratio, xi of the first node, xi of the last node)` on the interval of the centre line
    from `first_c` to `last_c` chords behind the trailing edge (the nodes with xi in this
    closed interval). The ratio is `(h(b) - h(a)) / integral of tan(on_sheet) dx`, a and b the
    first and the last node of the interval. The integral is the trapezoid rule over the nodes
    of the interval. The chord limits, not node numbers, set the interval: the code is the
    same for each mesh."""
    x, h = run.sheet[:, 0], run.sheet[:, 1]
    xi = x * CHORDS_IN_A_SEMISPAN - TE_BEHIND_QUARTER_CHORD
    inside = (xi >= first_c) & (xi <= last_c)
    tangent = np.tan(np.radians(run.on_sheet[inside]))
    integral = float(np.trapezoid(tangent, x[inside]))
    rise = float(h[inside][-1] - h[inside][0])
    return rise / integral, float(xi[inside][0]), float(xi[inside][-1])


def measured_h(panel: dict[str, Any]) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """`(x, h)` of a panel of R651 Fig. 20: h in semispans below the trailing edge,
    `h = -0.25 sin(alpha) - z` (z positive up from the quarter-chord point)."""
    points = np.array(panel["points"], dtype=np.float64)
    te_z = -0.25 * math.sin(math.radians(panel["alpha_deg"]))
    return points[:, 0], te_z - points[:, 1]


def lift_part(panels: list[dict[str, Any]], high: float, low: float,
              x: NDArray[np.float64]) -> NDArray[np.float64]:
    """The part of the measured h at `x` that changes with the lift, for C_L = 1, in percent of
    the semispan: `(h of C_L high - h of C_L low) / (high - low)`."""
    of = {panel["cl"]: panel for panel in panels}
    return 100.0 * (np.interp(x, *measured_h(of[high])) - np.interp(x, *measured_h(of[low]))) \
        / (high - low)


def sinking(panels: list[dict[str, Any]], high: float, low: float) -> float:
    """How much the measured sheet sinks from x = 0.62 to 1.62 for C_L = 1, in percent of the
    semispan (the part that changes with the lift, `lift_part`)."""
    at = lift_part(panels, high, low, np.array([0.62, 1.62]))
    return float(at[1] - at[0])
