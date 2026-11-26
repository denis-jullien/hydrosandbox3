"""The reference boat of design 19.31, tests 5 and 6 and record item 15: the craft with the
elevator and the rudder moved along y, a finer mesh, and the settled loads of a straight march
on the GPU engine (`hs.build`).

The craft is `hs.reference_boat()`; `boat` changes only the y of the sections of the elevator
and the rudder and the least strip count of each lifting part. The mesh plan is that of the
record (`hs.MeshPlan.for_vessel`, dt 0.005 s, reference speed 6 m/s, speed range 4 to 10 m/s).
It is the port of `boat`, `layout` and `scale` of the prototype
(`~/claude-scratch/2026-11-25/free-wake-proto/boat.py`, not in the repository).
"""

import dataclasses
from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.solver.device.step import DeviceStepOutput

FL = hs.flight
DT_S = 0.005
SPEED_MS = 6.0
SPEED_RANGE_MS = (4.0, 10.0)
STRAIGHT: dict[Any, float] = {FL.surge: SPEED_MS}
"""The straight run of tests 5 and 6: surge 6 m/s, no incidence."""
SETTLED_STEPS = 20
"""`settled` takes the mean of the last 20 steps (the prototype, `cases.one`)."""
PARTS = tuple(part.name for part in hs.reference_boat().lifting_parts())
ELEVATOR = PARTS.index("elevator")
FRONT_FOIL = PARTS.index("front_foil")
MOVED = ("elevator", "rudder")
"""The parts that `boat` moves along y (the aft T-foil)."""


def boat(elevator_dy_m: float = 0.0, strips: int = 1) -> tuple[hs.Vessel[Any], hs.Mesh]:
    """The reference boat with the elevator and the rudder moved by `elevator_dy_m` along y,
    and its mesh with `strips` times the default least strip count of each lifting part (16 on
    a foil, 8 on a strut). The other values are those of `hs.reference_boat()`."""
    reference = hs.reference_boat()
    parts = reference.parts
    if elevator_dy_m:
        moved = {}
        for name in MOVED:
            part = getattr(parts, name)
            sections = tuple(dataclasses.replace(
                section, le_m=(section.le_m[0], section.le_m[1] + elevator_dy_m,
                               section.le_m[2])) for section in part.sections)
            moved[name] = dataclasses.replace(part, sections=sections)
        parts = parts._replace(**moved)
    vessel = hs.Vessel(reference.name, parts, frames=reference.frames)
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=DT_S, reference_speed_ms=SPEED_MS,
                                  speed_range_ms=SPEED_RANGE_MS)
    for part in vessel.lifting_parts():
        plan = plan.with_(part, least_strips=strips * plan.of(part).least_strips)
    return vessel, hs.mesh(vessel, plan)


def sim_of(free_wake_m: float | None = 0.0, strips: int = 1,
           elevator_dy_m: float = 0.0) -> hs.Simulator:
    """The GPU simulator (`hs.build`) of `boat(elevator_dy_m, strips)` with dt 0.005 s and
    `hs.Lattice(free_wake_m=free_wake_m)` (0.0: the default)."""
    vessel, mesh = boat(elevator_dy_m, strips)
    config = hs.Config(dt_s=DT_S, model=hs.Lattice(free_wake_m=free_wake_m))
    return hs.build(vessel, mesh, config)


def part_wrench(result: hs.Result) -> NDArray[np.float64]:
    """The wrench of each lifting part of a march (K, parts, 6), in the order of the lifting
    parts (`PARTS` for the reference boat). From `Result.document`: the moved parts of `boat`
    are not the part objects of `hs.reference_boat()`."""
    return np.stack([np.asarray(part["wrench_body"], dtype=np.float64)
                     for part in result.document()["parts"]], axis=-2)


def settled(sim: hs.Simulator, nu: Mapping[Any, float], steps: int) -> NDArray[np.float64]:
    """The mean part wrenches (parts, 6) of the last `SETTLED_STEPS` steps of a march of `steps`
    steps of dt `DT_S` with the constant body velocities `nu` (`hs.flight` quantities). The
    march must have no health line."""
    result = sim.prescribed(hs.Prescribed(nu, duration_s=(steps - 1) * DT_S))
    if result.health:
        raise RuntimeError(f"the march has health lines: {result.health}")
    return part_wrench(result)[-SETTLED_STEPS:].mean(axis=0)


def elevator_fz(result: hs.Result) -> NDArray[np.float64]:
    """The elevator Fz of each step of a march of the reference boat (K,)."""
    return part_wrench(result)[:, ELEVATOR, 2]


def drift(values: NDArray[np.float64]) -> float:
    """The change of the least-squares line of `values` over their count of steps."""
    count = len(values)
    return float(np.polyfit(np.arange(count), values, 1)[0] * count)


SWAY_MS = 0.5
SWAY_STEPS = 200
SIDE_SHIFTS_M = tuple(round(1e-3 * mm, 3) for mm in range(-60, 61, 10))
"""Test 6: the side shifts of the elevator and the rudder, -60 to +60 mm in steps of 10 mm."""


def sway_effect(elevator_dy_m: float, free_wake_m: float | None = 0.0) -> float:
    """Test 6: the settled elevator Fz at sway `SWAY_MS` minus that at sway 0, both after
    `SWAY_STEPS` steps at 6 m/s, with the elevator and the rudder moved by `elevator_dy_m`."""
    sim = sim_of(free_wake_m, elevator_dy_m=elevator_dy_m)
    with_sway = settled(sim, {**STRAIGHT, FL.sway: SWAY_MS}, SWAY_STEPS)[ELEVATOR, 2]
    straight = settled(sim, STRAIGHT, SWAY_STEPS)[ELEVATOR, 2]
    return float(with_sway - straight)


def scatter(shifts_m: NDArray[np.float64], effects: NDArray[np.float64]
            ) -> tuple[float, float, float]:
    """Test 6: `(slope N/mm, intercept N, largest distance N)` of `effects` from their
    least-squares line in the side shift (mm)."""
    shift_mm = np.asarray(shifts_m) * 1e3
    slope, intercept = np.polyfit(shift_mm, effects, 1)
    distance = np.abs(np.asarray(effects) - (slope * shift_mm + intercept))
    return float(slope), float(intercept), float(distance.max())



TRIM_PITCH_RAD = float(np.radians(1.1672874))
TRIM_RAKE_DEG = -0.5972456
"""The trim of the boat at 6 m/s (design 19.32): pitch and rake, used by tests C1 and C2."""
SWEEP_FIRST_STEPS = 400
SWEEP_STEPS = 150
"""A sweep is one running march: 400 steps at the first point, 150 at each other point."""
RAKES_DEG = tuple(float(r) for r in np.arange(-0.74, -0.6399, 0.01))
"""Test C1: the rake sweep, -0.74 to -0.64 deg in steps of 0.01 deg (the jump of the switch is
at -0.69 deg)."""
SPEEDS_MS = tuple(float(u) for u in np.arange(6.0, 6.2501, 0.01))
"""Test C2: the speed sweep, 6.00 to 6.25 m/s in steps of 0.01 m/s."""


def sweep(free_wake_m: float | None, points: tuple[float, ...], nu_of: Any, angle_of: Any,
          wake_length_m: float | None = None, live: list[int] | None = None
          ) -> NDArray[np.float64]:
    """The settled vertical force and pitch moment (points, 2) of the sum of the part wrenches
    of the boat on the GPU engine, in one running march: `nu_of(point)` gives the body velocity
    (6,) and `angle_of(point, vessel)` the joint angles of a point. The first point has
    `SWEEP_FIRST_STEPS` steps, each other point `SWEEP_STEPS`; the mean of the last
    `SETTLED_STEPS` steps is the value.

    A running march with an input that changes is not in the `Simulator` interface:
    `sim._engine._engine` is the `DeviceEngine`. This is the only place of the tests that
    reaches it. `wake_length_m`: the wake length in m (None: the default). `live`: a list that
    gets the count of live wake rows after the last step of each point."""
    vessel, mesh = boat()
    config = hs.Config(dt_s=DT_S, model=hs.Lattice(free_wake_m=free_wake_m,
                                                  wake_length_m=wake_length_m))
    sim = hs.build(vessel, mesh, config)
    engine = sim._engine._engine  # pyright: ignore[reportAttributeAccessIssue]
    state = engine.new_state()
    values = []
    for k, point in enumerate(points):
        wrench = []
        for _ in range(SWEEP_FIRST_STEPS if k == 0 else SWEEP_STEPS):
            out = engine.step(state, nu_of(point), angle_of(point, vessel))
            assert isinstance(out, DeviceStepOutput), out
            wrench.append(np.asarray(out.part_wrench).sum(axis=0))
        values.append(np.array(wrench)[-SETTLED_STEPS:].mean(axis=0)[[2, 4]])
        if live is not None:
            live.append(int(engine.state_values(state)["wake_live"][0]))
    return np.array(values)


def rake_sweep(free_wake_m: float | None = 0.0) -> NDArray[np.float64]:
    """Test C1: `sweep` over `RAKES_DEG` at the trim pitch and 6 m/s."""
    nu = np.array([SPEED_MS * np.cos(TRIM_PITCH_RAD), 0.0, SPEED_MS * np.sin(TRIM_PITCH_RAD),
                   0.0, 0.0, 0.0])
    return sweep(free_wake_m, RAKES_DEG, lambda _: nu,
                 lambda rake, vessel: {vessel.parts.rake.angle: float(np.radians(rake))})


def speed_sweep(free_wake_m: float | None = 0.0, wake_length_m: float | None = None,
                live: list[int] | None = None) -> NDArray[np.float64]:
    """Test C2: `sweep` over `SPEEDS_MS` at the trim pitch and rake."""
    rake = float(np.radians(TRIM_RAKE_DEG))
    return sweep(free_wake_m, SPEEDS_MS,
                 lambda u: np.array([u * np.cos(TRIM_PITCH_RAD), 0.0, u * np.sin(TRIM_PITCH_RAD),
                                     0.0, 0.0, 0.0]),
                 lambda _, vessel: {vessel.parts.rake.angle: rake}, wake_length_m, live)


def distance_from_fit(points: tuple[float, ...], values: NDArray[np.float64], degree: int
                      ) -> tuple[float, float]:
    """The largest distance of the force column and of the moment column of `values` from their
    least-squares polynomial of `degree` in `points`."""
    x = np.asarray(points)
    force, moment = (float(np.abs(values[:, c] - np.polyval(np.polyfit(x, values[:, c], degree),
                                                            x)).max()) for c in (0, 1))
    return force, moment
