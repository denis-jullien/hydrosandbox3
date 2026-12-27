"""The cavitating forces of `kermeen1956` on the NACA 4412 and the comparison with a CFD record.

The rows are typed from the scan of Table IC (pdf page 81), 30 ft/s, Reynolds number 0.8e6. The OCR
text of this table has errors and is not a source. The data have no correction for the channel, so
a CFD case has the channel in its mesh. The limits are those of section 5 of the design of
2026-12-27, set before the runs.
"""

from typing import Any, NamedTuple

import numpy as np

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


TABLE: dict[float, tuple[Row, ...]] = {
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


def at(alpha_deg: float, k: float) -> Row:
    """The test at `k`, on a straight line between two rows."""
    rows = np.array(TABLE[alpha_deg][::-1])
    if not rows[0, 0] <= k <= rows[-1, 0]:
        raise ValueError(f"K {k:g} is outside the table at {alpha_deg:g} deg")
    return Row(k, *(float(np.interp(k, rows[:, 0], rows[:, j])) for j in (1, 2, 3)))


def compare(alpha_deg: float, wet: dict[str, float], value: dict[str, float]) -> dict[str, Any]:
    """The CFD against the test, at the K that the CFD has at its inlet. For each quantity: the
    CFD, the test, the limit and if it passes. `k_shift` is the change of K, from the K of the CFD,
    at which the test has the lift part of the CFD (`None`: nowhere in the table)."""
    first, test = TABLE[alpha_deg][0], at(alpha_deg, value["k"])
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
        "k_shift": _shift(alpha_deg, part, value["k"]),
    }


def _shift(alpha_deg: float, part: float, k: float) -> float | None:
    rows = np.array(TABLE[alpha_deg])
    parts = rows[:, 1] / rows[0, 1] - part
    places = [float(rows[i, 0] + (rows[i + 1, 0] - rows[i, 0]) * parts[i]
                    / (parts[i] - parts[i + 1]))
              for i in range(len(rows) - 1)
              if parts[i] != parts[i + 1] and parts[i] * parts[i + 1] <= 0.0]
    return min((p - k for p in places), key=abs) if places else None
