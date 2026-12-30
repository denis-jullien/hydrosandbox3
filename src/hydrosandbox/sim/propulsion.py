"""The thrust, torque and power of the propellers of a craft, as a host function (design 19.36).

`propeller_items` makes the items of a craft: one for each propeller that has an `OpenWater`
record, with the constants of its hub and axis. `propeller_loads` gives their loads. The trim
(its rows), `linearize` (each difference) and `advance` (each step) add them, through
`sim.trim.terms_of` (design 19.36, "Where the terms enter").

- Advance speed: `U_a = (1 - w) (v + omega x r) . axis`. This is the velocity of the hub against
  the water along the thrust axis (`faltinsen2005` section 2.10.3). The hub place `r` and the
  axis are moved by the joint angles of the frame of the propeller. `w` is the wake fraction.
  The rate of a joint that carries the propeller is not in the advance speed (a limit of this
  build; `carried_notes` gives a build note for such a propeller).
- Advance ratio: `J = U_a / (n D)`, with `n` the speed of the propeller in rev/s and `D`
  the diameter.
- Thrust and torque: `T = rho n^2 D^4 K_T(J)`, `Q = rho n^2 D^5 K_Q(J)`, power `P = 2 pi n Q`
  (`walree1999` eq. 2.96 and 2.97). `K_T` and `K_Q` are cubics in `J` (`lewandowski2004`).
- Force: `T` along the axis at the hub. Its moment about the body origin is `r x F` (`walree1999`
  eq. 2.98, written for any axis). The thrust deduction is 0.
- Limits: `J` is clipped to `j_range`, so a table is never read outside its axes. A clipped
  `J` gives a health line. With `n = 0` there is no force, `J` is `nan`, and the line says that
  the drag of a stopped propeller is not modelled. With `n < 0` there is no force and a line:
  a reversed propeller is outside the range.
- Motor limits (`Propeller.power_limit_w`, `Propeller.torque_limit_nm`): when the speed `n` of the
  actuator needs more power or more torque than its limit, the propeller turns at the highest speed
  where `2 pi n Q` and `Q` are within the limits, and there is a health line. This is the shaft
  balance of `lewandowski2004` eq. 3.96 (engine torque against propeller torque) in its steady
  form, with a constant engine power or a constant engine torque at the limit (his section 7.3
  gives the two: turbines and diesel engines). Not modelled: the inertia of the shaft, the
  friction. The speed state of the actuator stays
  the reference of the drive: it is not lowered.
- Torque curve (`Propeller.torque_curve`): the same balance with a largest torque that changes with
  the speed (eq. 3.96 takes the engine torque as a function of the speed). The curve can cross the
  torque of the propeller more than one time. The propeller then turns at the lowest crossing, where
  a motor that runs up from rest stops (a choice: this function has no memory of the speed).
- The side force of a propeller in water that comes at an angle (`lewandowski2004` eq. 3.94) is
  left out: a decision of Denis (2026-12-30), with its reasons in section 9 of
  `docs/superpowers/specs/2026-12-30-pods-design.md`.
- The torque is not applied to the craft: the definition has no direction of rotation.
- The thrust is not in the load of a joint that carries the propeller (`advance.JointLoad`; a
  limit of this build, ruling F13 of the plan `2026-11-27-force-balance`).

Body axes: a thrust has `force_x > 0` for a propeller with the axis `(1, 0, 0)`. A wrench is
`(force (3), moment (3))` about the body origin.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._cross import cross
from hydrosandbox.case.result import PropellerLoad
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import OpenWater, Propeller, TorqueCurve, frame_of
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.solver.sea_step import SeaStep, water_velocity
from hydrosandbox.wrench import Wrench

_Array = NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class PropellerItem:
    """One propeller with an `OpenWater` record. `hub_m` (3,) is its position and `axis` (3,)
    its unit thrust axis, body axes at zero joint angles: constants of the build."""

    prop: Propeller
    hub_m: _Array
    axis: _Array


def propeller_items(craft: Craft) -> tuple[PropellerItem, ...]:
    """The items of the propellers of `craft` that have an `OpenWater` record, in the order of
    the craft."""
    items: list[PropellerItem] = []
    for name in craft.part_names():
        prop = craft.part(name)
        if not isinstance(prop, Propeller) or prop.open_water is None:
            continue
        items.append(
            PropellerItem(prop, np.array(prop.position_m),
                          np.array(prop.axis) / np.linalg.norm(prop.axis))
        )
    return tuple(items)


PROPELLER_ON_JOINT_FRAME_KIND = Kind("propeller_on_joint_frame")
"""The kind of the note of `carried_notes`. Its subject: the propeller. No number."""


def carried_notes(frames: FrameTree, items: tuple[PropellerItem, ...]
                  ) -> tuple[HealthLine, ...]:
    """A note (a health line that the build makes a build note) for each propeller of `items` on
    a frame that a revolute joint carries (ruling F13 of the plan `2026-11-27-force-balance`):
    its thrust is not in the joint load (`Outputs.joint_load_of`), and the joint rate is not in
    its advance speed."""
    notes: list[HealthLine] = []
    for item in items:
        frame: Frame | None = frame_of(item.prop)
        signals: list[str] = []
        while frame is not None and frame != BODY:
            joint = frames.joint(frame)
            if joint is not None and joint.angle is not None:
                signals.append(str(joint.angle))
            frame = frames.parent(frame)
        if signals:
            notes.append(PROPELLER_ON_JOINT_FRAME_KIND.line(
                f"propeller {item.prop.name} is on the frame {frame_of(item.prop)}, which the "
                f"joint of {', '.join(signals)} carries: the thrust is not in the joint load, "
                "and the joint rate is not in the advance speed",
                subject=(item.prop.name,),
            ))
    return tuple(notes)


def _cubic(coefficients: tuple[float, float, float, float], j: float) -> float:
    a0, a1, a2, a3 = coefficients
    return a0 + j * (a1 + j * (a2 + j * a3))


def _curve_at(prop: Propeller, record: OpenWater, advance_speed: float, n: float
              ) -> tuple[float, float]:
    """The advance ratio `J` at the speed `n` > 0, and `J` clipped to the range of the record."""
    j_raw = advance_speed / (n * prop.diameter_m)
    low, high = record.j_range
    return j_raw, min(max(j_raw, low), high)


_HALVINGS = 60
"""The steps of the bisection of `_speed_at_limit`: 2^-60 of the speed is below its last digit."""


_RUN_UP = 128
"""The speeds between 0 and the asked speed where `_speed_on_curve` looks for the first crossing."""
_RUN_UP_PARTS = np.arange(1, _RUN_UP + 1) / _RUN_UP
_RUN_UP_PARTS.flags.writeable = False


def _torque_on_curve(curve: TorqueCurve, speed: float) -> float:
    """The largest torque of the motor at `speed`: linear between the points, else the end value."""
    speeds, torques = curve.speed_revps, curve.torque_nm
    right = bisect.bisect_right(speeds, speed)
    if right == 0:
        return torques[0]
    if right == len(speeds):
        return torques[-1]
    part = (speed - speeds[right - 1]) / (speeds[right] - speeds[right - 1])
    return torques[right - 1] + part * (torques[right] - torques[right - 1])


def _speed_on_curve(prop: Propeller, record: OpenWater, curve: TorqueCurve, advance_speed: float,
                    n: float, density_kgm3: float) -> float:
    """The speed that the propeller turns at with the torque curve of its motor: `n`, or the lowest
    speed below `n` where the torque of the propeller passes the curve."""
    scale = density_kgm3 * prop.diameter_m**5
    speeds = n * _RUN_UP_PARTS
    j = np.clip(advance_speed / (speeds * prop.diameter_m), *record.j_range)
    a0, a1, a2, a3 = record.kq
    asked = scale * speeds**2 * (a0 + j * (a1 + j * (a2 + j * a3)))
    above = asked > np.interp(speeds, curve.speed_revps, curve.torque_nm)
    if not above.any():
        return n
    first = int(np.argmax(above))
    low, high = (0.0 if first == 0 else float(speeds[first - 1])), float(speeds[first])
    for _ in range(_HALVINGS):
        middle = 0.5 * (low + high)
        if middle in (low, high):
            break
        _, at = _curve_at(prop, record, advance_speed, middle)
        if scale * middle**2 * _cubic(record.kq, at) > _torque_on_curve(curve, middle):
            high = middle
        else:
            low = middle
    return high


def _speed_at_limit(prop: Propeller, record: OpenWater, advance_speed: float, n: float,
                    density_kgm3: float) -> float:
    """The speed that the propeller turns at: `n`, or the highest speed below `n` where the shaft
    power and the torque are within the limits of the motor. The two rise with the speed: the
    definition refuses another curve (`Propeller`)."""
    if prop.torque_curve is not None:
        return _speed_on_curve(prop, record, prop.torque_curve, advance_speed, n, density_kgm3)
    if prop.power_limit_w is None and prop.torque_limit_nm is None:
        return n
    scale = density_kgm3 * prop.diameter_m**5
    torque = math.inf if prop.torque_limit_nm is None else prop.torque_limit_nm / scale
    power = (math.inf if prop.power_limit_w is None
             else prop.power_limit_w / (2.0 * np.pi * scale))

    def above(speed: float) -> bool:
        _, j = _curve_at(prop, record, advance_speed, speed)
        q = speed**2 * _cubic(record.kq, j)
        return q > torque or speed * q > power

    if not above(n):
        return n
    low, high = 0.0, n
    for _ in range(_HALVINGS):
        middle = 0.5 * (low + high)
        if above(middle):
            high = middle
        else:
            low = middle
    return high


def _limit_text(prop: Propeller, speed: float) -> str:
    """The limit of the motor of `prop` that acts at the limited `speed`: below `P / (2 pi Q)` the
    torque limit comes first, above it the power limit."""
    if prop.torque_curve is not None:
        return (f"the limit of its torque curve "
                f"({_torque_on_curve(prop.torque_curve, speed):.4g} N m)")
    power, torque = prop.power_limit_w, prop.torque_limit_nm
    if torque is not None and (power is None or 2.0 * np.pi * speed * torque < power):
        return f"its torque limit {torque:.4g} N m"
    return f"its power limit {power:g} W"


def _stopped(name: str, advance_ratio: float) -> PropellerLoad:
    zero = np.zeros(6)
    zero.flags.writeable = False
    return PropellerLoad(name, 0.0, 0.0, 0.0, advance_ratio, zero, 0.0)


def _posed(
    item: PropellerItem,
    frames: FrameTree,
    angles: Mapping[Signal, float],
    poses: Mapping[Frame, tuple[_Array, _Array]] | None,
) -> tuple[_Array, _Array]:
    """The hub and the axis of `item` in body axes at the joint `angles`: the rest values for a
    propeller on the body, else moved by the motion of its frame."""
    frame = frame_of(item.prop)
    if frame == BODY:
        return item.hub_m, item.axis
    rotation, position = frames.motion_arrays(frame, angles) if poses is None else poses[frame]
    return rotation @ item.hub_m + position, rotation @ item.axis


PROPELLER_STOPPED_KIND = Kind("propeller_stopped")
"""The kind of the line of a propeller at speed 0 (`propeller_loads`). Its subject: the
propeller. No number."""
PROPELLER_REVERSED_KIND = Kind("propeller_reversed")
"""The kind of the line of a propeller at a negative speed (`propeller_loads`). Its subject: the
propeller. Its number: the distance of the speed below 0, in rev/s."""
PROPELLER_MOTOR_LIMITED_KIND = Kind("propeller_motor_limited")
"""The kind of the line of a motor at its power or torque limit (`propeller_loads`). Its subject:
the propeller. Its number: how far the speed of the propeller is below that of its actuator,
rev/s."""
PROPELLER_OVER_MOTOR_KIND = Kind("propeller_over_motor")
"""The kind of the line of a trim that needs more than the motor gives (`propeller_loads` with
`limited` False). Its subject: the propeller. Its number: how far its speed is above the speed
that the motor can hold, rev/s."""
PROPELLER_ADVANCE_RATIO_KIND = Kind("propeller_advance_ratio")
"""The kind of the line of an advance ratio outside the range of the open-water record
(`propeller_loads`). Its subject: the propeller. Its number: the distance of `J` past the end of
the range."""


def propeller_loads(
    items: tuple[PropellerItem, ...],
    frames: FrameTree,
    nu: _Array,
    angles: Mapping[Signal, float],
    speeds: Mapping[Signal, float],
    density_kgm3: float,
    poses: Mapping[Frame, tuple[_Array, _Array]] | None = None,
    *,
    sea: SeaStep | None = None,
    limited: bool = True,
) -> tuple[tuple[PropellerLoad, ...], tuple[HealthLine, ...]]:
    """The loads of the propellers `items` (`propeller_items`), in their order, and the health
    lines (`PROPELLER_STOPPED_KIND`, `PROPELLER_REVERSED_KIND`, `PROPELLER_MOTOR_LIMITED_KIND`,
    `PROPELLER_OVER_MOTOR_KIND`, `PROPELLER_ADVANCE_RATIO_KIND`).

    `nu` (6,) is the body velocity, `angles` the joint angles, `speeds` the speed in rev/s
    of each propeller, by `propeller.speed`. A missing speed raises `KeyError`. `poses`: the
    motion of the frames at `angles` (`advance.StepTable.poses`: `FrameTree.motion_arrays` at
    the same angles, so the same values), or None to compute it with `frames`.

    Limits (module docstring): the joint rate of a frame that carries a propeller is not in
    the advance speed, and the thrust is not in the joint load (`carried_notes`). Each
    `wrench_body` is read-only, and each stopped propeller has an array of its own.

    `limited`: True (a flight) applies the limits of the motor. False (the trim and `linearize`)
    gives the loads at the speeds as they are, and a line when the motor cannot hold a speed: a
    trim finds the speed that the craft needs, and past the limit the thrust does not change with
    the command, so the trim would have no solution.

    `sea`: the sea of the step, or None for calm water. In a sea the advance speed is
    `(1 - w) (v_body - v_water) . axis` at the hub, with `w` the wake fraction of calm water.
    Source (`spyrou2006` section 4): in a wave the inflow velocity of the propeller holds the
    local velocity of the water particles, the corrected velocity replaces `U` in the thrust
    equation, and the wake fraction is taken at its still-water value. The sign and the form
    here are the definition of a relative velocity (sea design 5.2) with the particle
    velocity of sea design 5.1. Two differences from the source: the water velocity is at the
    hub point (the source takes the mean of the horizontal part over the propeller disc), and it
    is along the propeller axis (the source has its own axes and a factor `(omega - k U)`).
    The water velocity is made in one call for all the hubs.
    """
    nu = np.asarray(nu, dtype=np.float64)
    loads: list[PropellerLoad] = []
    lines: list[HealthLine] = []
    water = posed = None
    if sea is not None and items:
        posed = [_posed(item, frames, angles, poses) for item in items]
        water = water_velocity(sea, np.array([hub for hub, _ in posed]))
    for index, item in enumerate(items):
        prop = item.prop
        record = prop.open_water
        assert record is not None  # `propeller_items` keeps only the propellers with a record
        n = float(speeds[prop.speed])
        if n == 0.0:
            lines.append(PROPELLER_STOPPED_KIND.line(
                f"propeller {prop.name}: the propeller is stopped, so there is no force; "
                "the drag of a stopped propeller is not modelled",
                subject=(prop.name,),
            ))
            loads.append(_stopped(prop.name, float("nan")))
            continue
        if n < 0.0:
            lines.append(PROPELLER_REVERSED_KIND.line(
                f"propeller {prop.name}: the speed {n:g} rev/s is negative; a reversed "
                "propeller is outside the range, so there is no force",
                subject=(prop.name,), number=abs(n),
            ))
            loads.append(_stopped(prop.name, 0.0))
            continue
        hub, axis = posed[index] if posed is not None else _posed(item, frames, angles, poses)
        velocity = nu[:3] + cross(nu[3:], hub)
        if water is not None:
            velocity = velocity - water[index]
        advance_speed = (1.0 - record.wake_fraction) * float(velocity @ axis)
        asked = n
        turned = _speed_at_limit(prop, record, advance_speed, asked, density_kgm3)
        n = turned if limited else asked
        if n < asked:
            lines.append(PROPELLER_MOTOR_LIMITED_KIND.line(
                f"propeller {prop.name}: the motor is at {_limit_text(prop, turned)}, so the "
                f"propeller turns at {n:.3g} rev/s, not at {asked:.3g} rev/s",
                subject=(prop.name,), number=asked - n,
            ))
        low, high = record.j_range
        j_raw, j = _curve_at(prop, record, advance_speed, n)
        if j != j_raw:
            lines.append(PROPELLER_ADVANCE_RATIO_KIND.line(
                f"propeller {prop.name}: J {j_raw:.3g} is outside the range "
                f"({low:g}, {high:g}) of its open-water record, so J {j:g} is used",
                subject=(prop.name,), number=abs(j_raw - j),
            ))
        thrust = density_kgm3 * n**2 * prop.diameter_m**4 * _cubic(record.kt, j)
        torque = density_kgm3 * n**2 * prop.diameter_m**5 * _cubic(record.kq, j)
        power = 2.0 * np.pi * n * torque
        if turned < n:
            lines.append(PROPELLER_OVER_MOTOR_KIND.line(
                f"propeller {prop.name}: this point needs {power:.4g} W and {torque:.4g} N m at "
                f"{n:.3g} rev/s, but the motor is at {_limit_text(prop, turned)} from "
                f"{turned:.3g} rev/s; a flight does not hold this point",
                subject=(prop.name,), number=n - turned,
            ))
        wrench = Wrench._at(thrust * axis, hub).as_array()
        wrench.flags.writeable = False
        loads.append(PropellerLoad(prop.name, thrust, torque, power, j, wrench, n))
    return tuple(loads), tuple(lines)
