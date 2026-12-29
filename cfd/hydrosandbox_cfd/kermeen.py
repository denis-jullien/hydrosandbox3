"""The cavitating forces of `kermeen1956` on the NACA 4412 and the comparison with a CFD record.

The rows are typed from the scan of Table IC (pdf page 81), 30 ft/s, Reynolds number 0.8e6. The OCR
text of this table has errors and is not a source. The data have no correction for the channel, so
a CFD case has the channel in its mesh. The limits are those of section 5 of the design of
2026-12-27, set before the runs.

`START` has the cavitation numbers at which cavitation goes away on the upper side (Table IB, typed
from the scan, pdf pages 78 and 79). The source takes these values, and not those where cavitation
begins, as the measure of the start, because of the hysteresis.

The names with `66` are of the second report, `kermeen1956a`: the NACA 66(1)-012 in the same tunnel.
It has no table of the start of cavitation.
"""

import itertools
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import CubicSpline

CHORD = 0.0762
"""m (3.00 in)."""
HEIGHT = 14.0 / 3.0
"""The height of the channel, in chords (14 in)."""
SPEED = 9.144
"""m / s (30 ft/s)."""
RE = 8e5


class Row(NamedTuple):
    k: float
    cl: float
    cd: float
    cm: float


type Table = dict[float, tuple[Row, ...]]
TABLE: Table = {
    4.0: (
        Row(5.033, 0.788, 0.0179, -0.096), Row(1.135, 0.773, 0.0179, -0.096),
        Row(0.850, 0.772, 0.0208, -0.098), Row(0.736, 0.756, 0.0241, -0.096),
        Row(0.705, 0.734, 0.0294, -0.104), Row(0.661, 0.708, 0.0410, -0.109),
        Row(0.583, 0.596, 0.0505, -0.106), Row(0.505, 0.503, 0.0514, -0.093),
        Row(0.407, 0.366, 0.0490, -0.072), Row(0.345, 0.256, 0.0453, -0.055),
        Row(0.260, 0.126, 0.0383, -0.035),
    ),
    8.0: (
        Row(5.182, 1.102, 0.0308, -0.084), Row(2.009, 1.107, 0.0308, -0.086),
        Row(1.684, 1.131, 0.0371, -0.090), Row(1.506, 1.116, 0.0499, -0.094),
        Row(1.331, 1.092, 0.0731, -0.106), Row(1.114, 1.045, 0.1041, -0.137),
        Row(0.971, 0.966, 0.1135, -0.141), Row(0.836, 0.872, 0.1092, -0.131),
        Row(0.675, 0.713, 0.1037, -0.114), Row(0.510, 0.519, 0.0869, -0.081),
        Row(0.358, 0.326, 0.0659, -0.047), Row(0.218, 0.187, 0.0481, -0.028),
    ),
}
"""The first row of each incidence is the wet one."""

WET_LIFT = 0.05
"""Relative limit of the wet lift."""
LIFT_PART = 0.05
"""Limit of the lift as a part of the wet lift."""
DRAG_CHANGE, DRAG_CHANGE_FLOOR = 0.20, 0.005
"""Relative limit of the change of drag from wet, and the limit where that change is small."""
MOMENT_CHANGE = 0.015
"""Limit of the change of the moment from wet."""

START: dict[float, tuple[tuple[float, float], ...]] = {
    0.0: (
        (33.09, 0.439), (32.93, 0.408), (32.57, 0.459), (33.04, 0.493), (39.82, 0.465),
        (39.69, 0.451), (38.77, 0.473), (38.52, 0.502), (43.73, 0.541), (43.51, 0.507),
        (43.30, 0.552), (43.47, 0.523), (48.95, 0.560), (48.81, 0.542), (50.62, 0.518),
        (51.00, 0.504), (50.74, 0.544), (50.54, 0.576), (55.70, 0.589), (55.45, 0.592),
        (55.70, 0.574), (55.51, 0.615), (63.22, 0.425), (63.08, 0.620), (63.60, 0.608),
        (62.67, 0.608),
    ),
    2.0: (
        (27.93, 0.621), (33.49, 0.599), (33.25, 0.591), (39.75, 0.627), (40.08, 0.628),
        (43.60, 0.664), (43.71, 0.686), (48.13, 0.700), (48.17, 0.718), (50.72, 0.725),
        (51.20, 0.724), (55.87, 0.767), (55.42, 0.771), (62.45, 0.767), (62.44, 0.790),
    ),
    4.0: (
        (20.88, 0.837), (28.05, 0.726), (28.22, 0.748), (33.26, 0.766), (33.14, 0.731),
        (40.05, 0.849), (40.09, 0.838), (43.42, 0.872), (43.38, 0.921), (47.93, 0.906),
        (48.09, 0.900), (50.72, 0.930), (51.40, 0.976), (55.94, 1.033), (55.71, 0.991),
    ),
    8.0: (
        (21.71, 1.623), (21.63, 1.618), (28.23, 1.814), (28.19, 1.888), (33.03, 1.876),
        (32.89, 1.833), (39.50, 2.091), (39.55, 2.036), (43.17, 2.198), (43.33, 2.235),
        (47.95, 2.366), (48.24, 2.391),
    ),
}
"""Incidence, deg -> (speed in ft / s, K) in the order of the source."""
START_CL = {0.0: 0.378, 2.0: 0.553, 4.0: 0.736, 8.0: 1.056}
"""The wet lift at Re 8e5 with the correction for the channel (Table IA, scan, pdf page 77)."""
START_LIMIT = 0.15
"""Limit of the start value at 0 to 4 deg, in K (design of 2026-12-28, section 4)."""
SPEED_GAP = 1.2
"""Two rows of `START` with neighbour speeds less than this apart (ft / s) are of one group."""


class Start(NamedTuple):
    speed: float
    """m / s."""
    re: float
    k: float
    """The mean of the rows of the group."""
    n: int


RE_66 = 1.185e6
"""41.2 ft / s."""
NOSE_RADIUS_66 = 0.00952
ORDINATES_66 = (
    (0.5, 0.906), (0.75, 1.087), (1.25, 1.358), (2.5, 1.808), (5.0, 2.496), (7.5, 3.037),
    (10.0, 3.496), (15.0, 4.234), (20.0, 4.801), (25.0, 5.238), (30.0, 5.568), (35.0, 5.803),
    (40.0, 5.947), (45.0, 6.000), (50.0, 5.965), (55.0, 5.836), (60.0, 5.588), (65.0, 5.139),
    (70.0, 4.515), (75.0, 3.767), (80.0, 2.944), (85.0, 2.083), (90.0, 1.234), (95.0, 0.474),
    (100.0, 0.0),
)
"""x and y of the upper side, percent of the chord (Table I, scan, pdf page 4)."""


class Start66(NamedTuple):
    cl: float
    """The wet lift at `RE_66`, corrected for the channel (data table I, scan, pdf page 18)."""
    k: float


START_66 = {
    0.0: Start66(-0.002, 0.346), 1.0: Start66(0.091, 0.374), 2.0: Start66(0.184, 0.450),
    3.0: Start66(0.247, 0.609), 4.0: Start66(0.331, 0.953), 5.0: Start66(0.416, 1.432),
    6.0: Start66(0.503, 2.032), 7.0: Start66(0.582, 2.724),
}
"""Incidence, deg -> lift and K of the line "incipient cavitation" of the upper side, 40 ft / s. K
is read from the drawn line of Fig. 5 (scan, 300 dpi); the scatter of the reading is below 0.003.
The report gives no error of its own for the line."""


TABLE_66: Table = {
    6.0: (Row(2.0, 0.520, 0.0168, 0.008), Row(0.5, 0.313, 0.0630, -0.032),
          Row(0.4, 0.192, 0.0539, -0.010), Row(0.3, 0.096, 0.0453, 0.014)),
    8.0: (Row(2.7, 0.680, 0.0300, 0.011), Row(0.5, 0.313, 0.0806, -0.020),
          Row(0.4, 0.197, 0.0644, 0.004), Row(0.3, 0.101, 0.0520, 0.022)),
}
"""The NACA 66(1)-012, read from the scan of `kermeen1956a`: lift from Fig. 4 (wet: Fig. 7), drag
from Fig. 8, moment from Fig. 10. The first row is the wet flow. Reading error about 0.005 in lift,
0.001 in drag and 0.001 in moment. Fig. 5: the cavity ends behind the foil below K 0.60 at 6 deg
and 0.64 at 8 deg, and it starts at the nose. Not corrected for the channel."""
HEIGHT_66 = 14.0 / 3.30
"""The height of the channel in chords of this foil."""


def points_66(n: int = 120) -> NDArray[np.float64]:
    """The section from the trailing edge over the upper side and back, with `2 n + 1` points.
    Between the ordinates `y / sqrt(x)` is a cubic spline over `sqrt(x)`; at the nose it has the
    value of the nose radius (choice)."""
    x, y = np.array(ORDINATES_66).T / 100.0
    root = np.sqrt(np.r_[0.0, x])
    curve = CubicSpline(root, np.r_[np.sqrt(2.0 * NOSE_RADIUS_66), y / root[1:]])
    s = np.sin(np.linspace(0.0, np.pi / 2.0, n + 1))  # sqrt(x): close points at both ends
    upper = np.stack([s**2, s * curve(s)], axis=1)
    upper[-1, 1] = 0.0
    return np.concatenate([upper[::-1], upper[1:] * [1.0, -1.0]])


def start_groups(alpha_deg: float) -> tuple[Start, ...]:
    """The rows of `START` in groups of one speed, from low to high. The Reynolds number goes with
    the speed from the value `RE` at `SPEED`."""
    rows = sorted(START[alpha_deg])
    groups = [[rows[0]]]
    for before, row in itertools.pairwise(rows):
        if row[0] - before[0] > SPEED_GAP:
            groups.append([])
        groups[-1].append(row)
    out = []
    for group in groups:
        speed, k = np.mean(group, axis=0)
        speed *= 0.3048
        out.append(Start(float(speed), float(RE * speed / SPEED), float(k), len(group)))
    return tuple(out)


def at(alpha_deg: float, k: float, table: Table = TABLE) -> Row:
    """The test at `k`, on a straight line between two rows."""
    rows = np.array(table[alpha_deg][::-1])
    if not rows[0, 0] <= k <= rows[-1, 0]:
        raise ValueError(f"K {k:g} is outside the table at {alpha_deg:g} deg")
    return Row(k, *(float(np.interp(k, rows[:, 0], rows[:, j])) for j in (1, 2, 3)))


def compare(alpha_deg: float, wet: dict[str, float], value: dict[str, float],
            table: Table = TABLE) -> dict[str, Any]:
    """The CFD against the test, at the K that the CFD has at its inlet. For each quantity: the
    CFD, the test, the limit and if it passes. `k_shift` is the change of K, from the K of the CFD,
    at which the test has the lift part of the CFD (`None`: nowhere in the table)."""
    first, test = table[alpha_deg][0], at(alpha_deg, value["k"], table)
    part, test_part = value["cl"] / wet["cl"], test.cl / first.cl
    drag, test_drag = value["cd"] - wet["cd"], test.cd - first.cd
    moment, test_moment = value["cm"] - wet["cm"], test.cm - first.cm

    def line(cfd: float, reference: float, limit: float) -> dict[str, Any]:
        return {"cfd": cfd, "test": reference, "limit": limit,
                "good": abs(cfd - reference) <= limit}

    return {
        "k": value["k"],
        "wet lift": line(wet["cl"], first.cl, WET_LIFT * first.cl),
        "lift part": line(part, test_part, LIFT_PART),
        "drag change": line(drag, test_drag,
                            max(DRAG_CHANGE * abs(test_drag), DRAG_CHANGE_FLOOR)),
        "moment change": line(moment, test_moment, MOMENT_CHANGE),
        "k_shift": _shift(table[alpha_deg], part, value["k"]),
    }


def _shift(table: tuple[Row, ...], part: float, k: float) -> float | None:
    rows = np.array(table)
    parts = rows[:, 1] / rows[0, 1] - part
    places = [float(rows[i, 0] + (rows[i + 1, 0] - rows[i, 0]) * parts[i]
                    / (parts[i] - parts[i + 1]))
              for i in range(len(rows) - 1)
              if parts[i] != parts[i + 1] and parts[i] * parts[i + 1] <= 0.0]
    return min((p - k for p in places), key=abs) if places else None
