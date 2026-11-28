"""The thrust, torque and power of the propellers of a craft, as a host function (design 19.36).

`propeller_loads` gives the load of each propeller that has an `OpenWater` record. The trim adds
it to its rows (`sim.trim`, design 19.36).

- Advance speed: `U_a = (1 - w) (v + omega x r) . axis`. This is the velocity of the hub against
  the water along the thrust axis (`faltinsen2005` section 2.10.3). The hub place `r` and the
  axis are moved by the joint angles of the frame of the propeller. `w` is the wake fraction.
- Advance ratio: `J = U_a / (n D)`, with `n` the shaft speed in rev/s and `D` the diameter.
- Thrust and torque: `T = rho n^2 D^4 K_T(J)`, `Q = rho n^2 D^5 K_Q(J)`, power `P = 2 pi n Q`
  (`walree1999` eq. 2.96 and 2.97). `K_T` and `K_Q` are cubics in `J` (`lewandowski2004`).
- Force: `T` along the axis at the hub. Its moment about the body origin is `r x F` (`walree1999`
  eq. 2.98, written for any axis). The thrust deduction is 0.
- Limits: `J` is clipped to `j_range`, so a table is never read outside its axes. A clipped
  `J` gives a health line. With `n = 0` there is no force, `J` is `nan`, and the line says that
  the drag of a stopped propeller is not modelled. With `n < 0` there is no force and a line:
  a reversed shaft is outside the range.
- The torque is not applied to the craft: the definition has no direction of rotation.

Body axes: a thrust has `force_x > 0` for a propeller with the axis `(1, 0, 0)`. A wrench is
`(force (3), moment (3))` about the body origin.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import Propeller
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.handles import BODY, Signal

_Array = NDArray[np.float64]


class PropellerLoad(NamedTuple):
    """The load of one propeller. `advance_ratio` is the `J` that the curve used (clipped to the
    range), or `nan` for a stopped shaft. `wrench_body` (6,) is the force and the moment about
    the body origin; it is zero for a stopped or a reversed shaft."""

    propeller: str
    thrust_n: float
    torque_nm: float
    power_w: float
    advance_ratio: float
    wrench_body: _Array


def _cubic(coefficients: tuple[float, float, float, float], j: float) -> float:
    a0, a1, a2, a3 = coefficients
    return a0 + j * (a1 + j * (a2 + j * a3))


def propeller_loads(
    vessel: Vessel,
    nu: _Array,
    angles: Mapping[Signal, float],
    speeds: Mapping[Signal, float],
    density_kgm3: float,
) -> tuple[tuple[PropellerLoad, ...], tuple[str, ...]]:
    """The loads of the propellers of `vessel` that have an `OpenWater` record, in the order of
    the vessel, and the health lines.

    `nu` (6,) is the body velocity, `angles` the joint angles, `speeds` the shaft speed in rev/s
    for each shaft speed signal. A missing speed raises `KeyError`.
    """
    nu = np.asarray(nu, dtype=np.float64)
    loads: list[PropellerLoad] = []
    lines: list[str] = []
    zero = np.zeros(6)
    for name in vessel.part_names():
        prop = vessel.part(name)
        if not isinstance(prop, Propeller) or prop.open_water is None:
            continue
        record = prop.open_water
        n = float(speeds[prop.shaft_speed])
        if n == 0.0:
            lines.append(
                f"propeller {prop.name}: the shaft is stopped, so there is no force; "
                "the drag of a stopped propeller is not modelled"
            )
            loads.append(PropellerLoad(prop.name, 0.0, 0.0, 0.0, float("nan"), zero))
            continue
        if n < 0.0:
            lines.append(
                f"propeller {prop.name}: the shaft speed {n:g} rev/s is negative; a reversed "
                "shaft is outside the range, so there is no force"
            )
            loads.append(PropellerLoad(prop.name, 0.0, 0.0, 0.0, 0.0, zero))
            continue
        hub = np.array(prop.position_m)
        axis = np.array(prop.axis) / np.linalg.norm(prop.axis)
        if prop.frame != BODY:
            rotation, position = vessel.frames.motion_arrays(prop.frame, angles)
            hub = rotation @ hub + position
            axis = rotation @ axis
        velocity = nu[:3] + np.cross(nu[3:], hub)
        advance_speed = (1.0 - record.wake_fraction) * float(velocity @ axis)
        j_raw = advance_speed / (n * prop.diameter_m)
        low, high = record.j_range
        j = min(max(j_raw, low), high)
        if j != j_raw:
            lines.append(
                f"propeller {prop.name}: J {j_raw:.3g} is outside the range "
                f"({low:g}, {high:g}) of its open-water record, so J {j:g} is used"
            )
        thrust = density_kgm3 * n**2 * prop.diameter_m**4 * _cubic(record.kt, j)
        torque = density_kgm3 * n**2 * prop.diameter_m**5 * _cubic(record.kq, j)
        force = thrust * axis
        wrench = np.concatenate((force, np.cross(hub, force)))
        loads.append(PropellerLoad(prop.name, thrust, torque, 2.0 * np.pi * n * torque, j, wrench))
    return tuple(loads), tuple(lines)
