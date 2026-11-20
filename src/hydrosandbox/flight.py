"""The flight quantities of a craft: handles of the motion that commands and judgements use.

The 16 quantities are the same as those of pycontrol (`fcs_poc_pycontrol.core.flight`): the same
names, sizes and units, in the same order. Names follow SNAME (Lewandowski 2004, eq. 1.1; Fossen
2011, Fig. 2.1): `surge`, `sway` and `heave` are the body velocities u, v, w. `speed` is
U = |nu[0:3]|. `down` is the NED down position z. `height` is -z.

This module gives only the handles. It does not compute the values.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

from hydrosandbox.handles import Quantity


class FlightQuantities:
    """All flight quantities of a craft, the body state blocks first. Read-only. There is one
    instance, `flight`. Iteration gives the quantities in declaration order."""

    __slots__ = ()

    position: Final = Quantity("position", 3, "m")  # NED, of the body origin
    q: Final = Quantity("q", 4)  # attitude, unit quaternion, scalar first
    nu: Final = Quantity("nu", 6)  # body velocities u v w p q r, m/s and rad/s
    height: Final = Quantity("height", unit="m")  # of the body origin above calm water
    down: Final = Quantity("down", unit="m")  # position[2], NED, +down: -height
    roll: Final = Quantity("roll", unit="rad")
    pitch: Final = Quantity("pitch", unit="rad")
    surge: Final = Quantity("surge", unit="m/s")  # u = nu[0]
    sway: Final = Quantity("sway", unit="m/s")  # v = nu[1]
    heave: Final = Quantity("heave", unit="m/s")  # w = nu[2]
    roll_rate: Final = Quantity("roll_rate", unit="rad/s")  # p = nu[3]
    pitch_rate: Final = Quantity("pitch_rate", unit="rad/s")  # q = nu[4]
    yaw_rate: Final = Quantity("yaw_rate", unit="rad/s")  # r = nu[5]
    turn_rate: Final = Quantity("turn_rate", unit="rad/s")  # heading rate
    climb_rate: Final = Quantity("climb_rate", unit="m/s")  # up, in NED
    speed: Final = Quantity("speed", unit="m/s")  # U = |nu[0:3]|

    def __iter__(self) -> Iterator[Quantity]:
        return (q for q in vars(FlightQuantities).values() if isinstance(q, Quantity))


flight: Final = FlightQuantities()
"""The one set of flight quantities. Read-only."""
