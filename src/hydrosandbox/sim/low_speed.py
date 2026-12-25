"""The foils of a flight near zero speed (SiFly take-off design, section 3).

The wake of a march stays at the foil when the speed goes to 0, and its load is then not reliable.
With `Solve.straight_wake_below_ms` a flight has two flow models:

- **Below the value**: the load is that of the captive solve at the velocity of the step: a straight
  wake, new at each step (quasi-steady lift: `faltinsen2005` section 7.2.8, eq. 7.76 to 7.78).
- **At 0 or less**: no load of the lattice and no section drag. The lift goes to 0 with the speed
  (eq. 7.77), and a straight wake that goes forward passes through the foil: it has no meaning.
- **From the value**: the wake of a march.

The change between the two:

- **Up**: at the value the march starts with the circulation of the captive solve and with no wake,
  as `Simulator.prescribed` starts, and makes one flow step with the body held (`march_start`).
  Then `K` and `Ma` are measured. The one step is necessary: the first step of a flow state has no
  load from the rate of the circulation, so a measurement there gives a heave added mass of -1.4 kg
  for the SiFly, and +13.3 kg after one step (the same after 50 steps; 12.5 kg at 6 m/s).
- **Down**: at `DOWN` times the value the flight goes back to the straight wake, so a small change
  of the speed does not switch back and forth.
- The value, `DOWN` and the change between the models have no source in the corpus.

A step with the straight wake has no force from an acceleration in its load. So the body update gets
the added mass `Ma` and not `K`, the whole inertia of a march step.

Its limits: no delay of the lift (in 2-D the true damping is 50 to 100 % of it, `faltinsen2005`
eq. 7.80), no rate of a joint or a flap in the onset, no water velocity of a sea (the plane of the
sea is in it), no lattice moment of a flap (NaN).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.sim.engines import Engine, EngineStep
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.surface import Pose

__all__ = ["DOWN", "STRAIGHT_WAKE_KIND", "march_start", "straight_step", "straight_wake"]

DOWN = 0.8
"""The share of `Solve.straight_wake_below_ms` at which a flight that slows down goes back to the
straight wake. No source (module docstring)."""

STRAIGHT_WAKE_KIND = Kind("straight_wake")
"""The kind of the line of a step with the straight wake. No subject. Its number: the forward
speed, m/s."""


def straight_wake(speed_ms: float, limit_ms: float | None, before: bool) -> bool:
    """True when a step at the forward speed `speed_ms` has the straight wake. `limit_ms`:
    `Solve.straight_wake_below_ms`. `before`: the step before had it."""
    if limit_ms is None:
        return False
    return speed_ms < (limit_ms if before else DOWN * limit_ms)


def march_start(engine: Engine, nu: NDArray[np.float64], angles: Mapping[Signal, float],
                pose: Pose | None) -> Any:
    """The flow state of a march that starts at `nu`, `angles` and `pose` (module docstring): the
    circulation of the captive solve, then one flow step in calm water. None when the solve or the
    step is not finite."""
    gamma = np.asarray(engine.captive(nu, angles, pose=pose).gamma, dtype=np.float64)
    if not np.all(np.isfinite(gamma)):
        return None
    flow = engine.new_state(gamma)
    return None if engine.step(flow, nu, angles, Calm(pose)).part_wrench is None else flow


def straight_step(engine: Engine, layout: Layout, nu: NDArray[np.float64],
                  angles: Mapping[Signal, float], pose: Pose | None) -> EngineStep:
    """The load of a step with the straight wake (module docstring), as a step of the engine."""
    speed = float(nu[0])
    line: HealthLine = STRAIGHT_WAKE_KIND.line(
        "the forward speed is low: the foils have a straight wake that is new at each step (no "
        "delay of the lift, no water velocity of a sea)", number=speed)
    flaps = np.full(len(layout.flap_signals), np.nan)
    if speed <= 0.0:
        strips = np.zeros((len(layout.te_ring), 3))
        parts = np.zeros((len(layout.part_names), 6))
        return EngineStep(parts, strips, (line,), None, strips, None, flaps)
    run = engine.captive(nu, angles, pose=pose)
    good = bool(np.all(np.isfinite(run.part_wrench)))
    return EngineStep(
        run.part_wrench if good else None, run.strip_force_n if good else None,
        (line, *run.health_lines), run.drag if good else None, run.strip_moment_nm,
        run.strip_drag_moment_nm, flaps, run.lift_incidence, run.lift_stall)
