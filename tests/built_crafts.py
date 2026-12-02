"""Crafts built in Python for the tests: small crafts made from typed sections, and the saved
MiniPOC project. The small crafts are not real crafts and they are not copies of a YAML craft.
Body axes: +x forward, +y starboard, +z down.

The port copy of a mirrored part is the mirror image of the starboard copy in the plane y = 0
(`hydrosandbox.definition.reflection.reflect`): each leading edge gets y -> -y and the sections
go in the opposite order, so the upper side stays up. The eta range of a flap names the mirrored
place: (1 - to, 1 - from). The axis of a mirrored joint is `reflected_axis(axis, False)`,
(-ax, ay, -az): equal angles give mirror-image motions.
"""

from pathlib import Path
from typing import Any, NamedTuple

import hydrosandbox as hs
from hydrosandbox.definition.reflection import reflect, reflected_axis

ROOT = Path(__file__).resolve().parents[1]

NACA0012 = hs.Airfoil.naca4("0012")
NACA4412 = hs.Airfoil.naca4("4412")


def _body() -> hs.RigidBody:
    return hs.RigidBody("body", mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                        inertia_cg_kgm2=((15.0, 0.0, 0.0), (0.0, 30.0, 0.0), (0.0, 0.0, 32.0)))


def _plan(vessel: hs.Vessel[Any]) -> hs.Solve:
    del vessel  # the counts of the rule come when the mesh asks for them
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))


YAW_AXIS = (0.0, 0.0, 1.0)
"""The axis of a starboard yaw joint: z."""
RAKE_AXIS = (0.0, 1.0, 0.0)
"""The axis of a starboard rake joint: y."""


class TwoMassesParts(NamedTuple):
    body: hs.RigidBody
    rudder_stbd: hs.Strut
    rudder_port: hs.Strut
    rudder_mass_stbd: hs.PointMass
    rudder_mass_port: hs.PointMass
    radar: hs.HeightRadar
    yaw_stbd: hs.Servo
    yaw_port: hs.Servo
    rake_stbd: hs.Servo
    rake_port: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller


def two_masses() -> tuple[hs.Vessel[Any], hs.Solve]:
    """Two rudders, each on a revolute rake frame (`rake_stbd`, `rake_port`, axis y, pivots at
    (-0.8, +-0.3, 0)). The parent of each rake frame is a revolute yaw frame (`yaw_stbd` axis z,
    `yaw_port` axis -z) with the same pivot. A point mass of 0.5 kg on each rake frame, half way
    down its rudder at the trailing edge: aft of and below the centre of gravity of the body. A
    height radar on the body, a shaft and its propeller."""
    yaw_stbd = hs.Servo("yaw_stbd", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    yaw_port = hs.Servo("yaw_port", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    rake_stbd = hs.Servo("rake_stbd", time_constant_s=0.05, limits_rad=(-0.3, 0.3))
    rake_port = hs.Servo("rake_port", time_constant_s=0.05, limits_rad=(-0.3, 0.3))
    motor = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 100.0))
    frames = hs.FrameTree()
    yaw_s = frames.revolute("yaw_stbd", at_m=(-0.8, 0.3, 0.0), axis=YAW_AXIS,
                            angle=yaw_stbd.angle)
    yaw_p = frames.revolute("yaw_port", at_m=(-0.8, -0.3, 0.0),
                            axis=reflected_axis(YAW_AXIS, False), angle=yaw_port.angle)
    stbd = frames.revolute("rake_stbd", parent=yaw_s, at_m=(0.0, 0.0, 0.0), axis=RAKE_AXIS,
                           angle=rake_stbd.angle)
    port = frames.revolute("rake_port", parent=yaw_p, at_m=(0.0, 0.0, 0.0),
                           axis=reflected_axis(RAKE_AXIS, False), angle=rake_port.angle)
    sections = (hs.Section((-0.8, 0.3, 0.0), 0.08, NACA0012),     # from the top to the foot
                hs.Section((-0.8, 0.3, 0.4), 0.08, NACA0012))
    parts = TwoMassesParts(
        body=_body(),
        rudder_stbd=hs.Strut("rudder_stbd", sections=sections, frame=stbd),
        rudder_port=hs.Strut("rudder_port", sections=reflect(sections), frame=port),
        rudder_mass_stbd=hs.PointMass("rudder_mass_stbd", 0.5, (-0.88, 0.3, 0.2), frame=stbd),
        rudder_mass_port=hs.PointMass("rudder_mass_port", 0.5, (-0.88, -0.3, 0.2), frame=port),
        radar=hs.HeightRadar("radar", (0.5, 0.0, -0.05)),
        yaw_stbd=yaw_stbd,
        yaw_port=yaw_port,
        rake_stbd=rake_stbd,
        rake_port=rake_port,
        motor=motor,
        prop=hs.Propeller("prop", shaft_speed=motor.speed, diameter_m=0.1,
                          position_m=(-0.3, 0.0, 0.3)),
    )
    vessel = hs.Vessel("two_masses", parts, frames=frames)
    return vessel, _plan(vessel)


class TwinElevatorsParts(NamedTuple):
    body: hs.RigidBody
    rudder_stbd: hs.Strut
    elevator_stbd: hs.Foil
    rudder_port: hs.Strut
    elevator_port: hs.Foil
    flap_stbd: hs.Servo
    flap_port: hs.Servo
    yaw_stbd: hs.Servo
    yaw_port: hs.Servo
    rake_stbd: hs.Servo
    rake_port: hs.Servo


def twin_elevators() -> tuple[hs.Vessel[Any], hs.Solve]:
    """An aft foil set under each hull: a rudder and an elevator (NACA 4412, tapered and
    twisted) on the frame `rake_<side>` (axis y), a child of the frame `yaw_<side>` (axis z on
    starboard, -z on port, pivots at (-0.8, +-0.6, 0)). The elevator has one flap (hinge at
    0.75 chord, eta 0 to 0.4 on starboard, from its inboard end) that its servo turns. The
    rudder foot stands on the middle section of the elevator.

    The plan fails the gate `step_ratio` on the two elevators (U dt / trailing ring chord above 2
    at 10 m/s), so `hs.mesh` raises `GateFailed`: a test meshes it with `hs.mesh_unchecked`."""
    servos = {name: hs.Servo(name, time_constant_s=0.05, limits_rad=limits) for name, limits in (
        ("flap_stbd", (-0.26, 0.26)), ("flap_port", (-0.26, 0.26)), ("yaw_stbd", (-0.35, 0.35)),
        ("yaw_port", (-0.35, 0.35)), ("rake_stbd", (-0.17, 0.17)), ("rake_port", (-0.17, 0.17)))}
    frames = hs.FrameTree()
    yaw_stbd = frames.revolute("yaw_stbd", at_m=(-0.8, 0.6, 0.0), axis=YAW_AXIS,
                               angle=servos["yaw_stbd"].angle)
    yaw_port = frames.revolute("yaw_port", at_m=(-0.8, -0.6, 0.0),
                               axis=reflected_axis(YAW_AXIS, False),
                               angle=servos["yaw_port"].angle)
    rake_stbd = frames.revolute("rake_stbd", parent=yaw_stbd, at_m=(0.0, 0.0, 0.05),
                                axis=RAKE_AXIS, angle=servos["rake_stbd"].angle)
    rake_port = frames.revolute("rake_port", parent=yaw_port, at_m=(0.0, 0.0, 0.05),
                                axis=reflected_axis(RAKE_AXIS, False),
                                angle=servos["rake_port"].angle)
    rudder = (hs.Section((-0.79, 0.6, 0.05), 0.07, NACA0012),    # from the top to the foot
              hs.Section((-0.79, 0.6, 0.45), 0.07, NACA0012))
    elevator = (hs.Section((-0.80, 0.42, 0.45), 0.06, NACA4412, twist_rad=0.03),  # port to stbd
                hs.Section((-0.79, 0.6, 0.45), 0.08, NACA4412, twist_rad=0.02),
                hs.Section((-0.80, 0.84, 0.45), 0.06, NACA4412, twist_rad=0.01))
    parts = TwinElevatorsParts(
        body=_body(),
        rudder_stbd=hs.Strut("rudder_stbd", sections=rudder, frame=rake_stbd),
        elevator_stbd=hs.Foil("elevator_stbd", sections=elevator, frame=rake_stbd, flaps=(
            hs.Flap(servos["flap_stbd"].angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.4),)),
        rudder_port=hs.Strut("rudder_port", sections=reflect(rudder), frame=rake_port),
        elevator_port=hs.Foil("elevator_port", sections=reflect(elevator), frame=rake_port, flaps=(
            hs.Flap(servos["flap_port"].angle, hinge_x_over_c=0.75, eta_from=0.6, eta_to=1.0),)),
        flap_stbd=servos["flap_stbd"],
        flap_port=servos["flap_port"],
        yaw_stbd=servos["yaw_stbd"],
        yaw_port=servos["yaw_port"],
        rake_stbd=servos["rake_stbd"],
        rake_port=servos["rake_port"],
    )
    vessel = hs.Vessel("twin_elevators", parts, frames=frames)
    return vessel, _plan(vessel)


def saved_minipoc() -> tuple[hs.Vessel[Any], hs.Solve]:
    """The saved MiniPOC project (`vessels/minipoc/project`) and its solve."""
    project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
    return project.vessel, project.solve
