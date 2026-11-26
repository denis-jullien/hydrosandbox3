# tests/solver/device/runs.py
"""The marches of the proof probe of design 19.25 on the two engines (task 7 of plan
2026-11-24-stage2b-warp-engine): the runs, the two marches of a run (kept for the test session),
and the checks of the run band and of the health. `tests/solver/device/test_step.py` (the short
form: 40 steps of two runs of the probe, and the six free runs at their own step counts) and
`tests/validation/test_device_runs.py` (the twelve runs of the probe and `"boat free"`, 200
steps) use them.

`RUNS` are the marches of `~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/proof.py`, made at
the level of the engine (the reference march of a run is kept in the store of
`tests/oracle.py`, design 19.30): the layout and the settings of `cases.craft`, the arrays of `nu` and of
the angles as `Simulator.prescribed` makes them from the laws of the probe. The twelve runs of
the probe (`PROBE_RUNS`) have 200 steps (each law of the probe is defined for 200 steps: a held
value, a sine, a step, the samples of "stop and go" that hold their last value); the free runs
have 40 steps or less.

`FREE_RUNS` are six short marches with the free wake (design 19.31, test 8; task 6 of plan
2026-11-25-free-ring-wake and its final review), 40 steps or less: the boat (one march with
joints in motion and rotation rates), the MiniPOC and the kitefoil. The default run
(`test_step.py`) compares them at their own step counts.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

import numpy as np
from numpy.typing import NDArray
from oracle import stored

import hydrosandbox as hs
from hydrosandbox.case.cases import BODY_VELOCITIES, SineGust
from hydrosandbox.case.laws import law_values
from hydrosandbox.handles import Signal
from hydrosandbox.sim.engines import gust_velocity  # the gust of the reference run
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, largest_span_m
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.compare import RESIDUAL_BAND, RUN_BAND
from hydrosandbox.solver.device.step import DeviceEngine, DeviceMarchOutput
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import FlowSettings

from .cases import craft

Laws = Mapping[Any, Any]


@dataclass(frozen=True)
class Run:
    """A march of the proof probe: the craft, the step count, the motion and the angle laws
    (`angles(vessel)`), the gust, and the wake settings of the case (None: those of
    `cases.craft`). `free_wake_m`: the free wake of design 19.31 (`FlowSettings.free_wake_m`;
    None: no free wake, as `cases.craft`)."""

    craft: str
    steps: int
    motion: Laws
    angles: Callable[[Any], Laws] = lambda vessel: {}
    gust: SineGust | None = None
    wake_length_m: float | None = None
    wake_core: float | None = None
    free_wake_m: float | None = None


FL = hs.flight
INCIDENCE = math.radians(2.0)  # `validate_stage2a.CRAFT_INCIDENCE_RAD`
TEE_MOTION = {FL.surge: 6.0, FL.heave: 0.2, FL.sway: 0.5}
STOP_AND_GO = {
    FL.surge: hs.Samples((0.0, 0.03, 0.035, 0.1, 0.105, 0.2), (6.0, 6.0, 0.0, 0.0, 6.0, 6.0)),
    FL.heave: 0.2}
KITEFOIL_SPEED_MS = 5.0
"""The speed of the kitefoil run: the high end of the speed range of its mesh plan (3 to 5
m/s). The plan range decides (ruling of task 6): the prototype of design 19.31 marched it at
6 m/s, outside that range."""

RUNS: dict[str, Run] = {
    "boat sway heave flap": Run(
        "boat", 200,
        {FL.surge: 6.0, FL.sway: hs.Sine(0.0, 0.5, 4.0), FL.heave: hs.Sine(0.1, 0.3, 6.0, 0.4)},
        lambda v: {v.parts.flap_port.angle: hs.Sine(0.0, 0.1, 5.0),
                   v.parts.yaw.angle: hs.Step(0.0, 0.05, at_s=0.1)}),
    "boat rake held": Run("boat", 200, {FL.surge: 6.0, FL.sway: 0.5},
                          lambda v: {v.parts.rake.angle: 0.03}),
    "boat gust": Run("boat", 200, {FL.surge: 6.0, FL.sway: 0.3}, gust=SineGust(
        amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=2.0, along=(2.0, 0.0, 0.0), phase_rad=0.5)),
    "boat stop and go": Run("boat", 200, STOP_AND_GO),
    "boat short wake": Run("boat", 200, {FL.surge: 6.0, FL.sway: 0.5}, wake_length_m=0.6,
                           wake_core=0.0),
    "boat no wake": Run("boat", 200, {FL.surge: 6.0}, wake_length_m=0.001),
    "minipoc": Run("minipoc", 200, {FL.surge: 8.0 * math.cos(INCIDENCE),
                                    FL.heave: 8.0 * math.sin(INCIDENCE)}),
    "t_equal": Run("t_equal", 200, TEE_MOTION),
    "t_ahead_flat": Run("t_ahead_flat", 200, TEE_MOTION),
    "t_ahead_4412": Run("t_ahead_4412", 200, TEE_MOTION),
    "t_behind_flat": Run("t_behind_flat", 200, TEE_MOTION),
    "t_behind_4412": Run("t_behind_4412", 200, TEE_MOTION),
    # The free wake (design 19.31, test 8): short marches, 40 steps or less.
    "boat free": Run("boat", 40, TEE_MOTION, free_wake_m=0.0),
    "boat free all": Run("boat", 20, TEE_MOTION, free_wake_m=math.inf),
    "boat free stop and go": Run("boat", 40, STOP_AND_GO, free_wake_m=0.0),
    "minipoc free": Run("minipoc", 40, {FL.surge: 8.0 * math.cos(INCIDENCE),
                                        FL.heave: 8.0 * math.sin(INCIDENCE)}, free_wake_m=0.0),
    "kitefoil free": Run("kitefoil", 40, {FL.surge: KITEFOIL_SPEED_MS * math.cos(INCIDENCE),
                                          FL.heave: KITEFOIL_SPEED_MS * math.sin(INCIDENCE)},
                         free_wake_m=0.0),
    # The default free wake with joints in motion and rotation rates (final review of plan
    # 2026-11-25-free-ring-wake, finding 6): the laws of "boat sway heave flap", a step of the
    # rake, a yaw rate and a pitch rate.
    "boat free turn": Run(
        "boat", 40,
        {FL.surge: 6.0, FL.sway: hs.Sine(0.0, 0.5, 4.0), FL.heave: hs.Sine(0.1, 0.3, 6.0, 0.4),
         FL.yaw_rate: hs.Sine(0.0, 0.4, 3.0), FL.pitch_rate: hs.Sine(0.0, 0.2, 5.0)},
        lambda v: {v.parts.flap_port.angle: hs.Sine(0.0, 0.1, 5.0),
                   v.parts.yaw.angle: hs.Step(0.0, 0.05, at_s=0.1),
                   v.parts.rake.angle: hs.Step(0.0, 0.02, at_s=0.05)},
        free_wake_m=0.0),
}

FREE_RUNS = ("boat free", "boat free all", "boat free stop and go", "minipoc free",
             "kitefoil free", "boat free turn")
"""The runs with the free wake (design 19.31, test 8)."""
PROBE_RUNS = tuple(name for name in RUNS if name not in FREE_RUNS)
"""The twelve runs of the proof probe of design 19.25 (`scripts/validate_stage2a.py` has the same
marches)."""

NO_CORE_RUN = "boat short wake"
NO_CORE_FAILS = ("force 1.70e-3, moment 1.66e-3 of the largest part force and moment magnitude "
                 "(task 7, 200 steps; 1.7e-3 from step 50 to 199)")
NO_CORE_REASON = (
    f"ruling P6: wake_core 0 on the boat (a welded strut foot on a cambered foil, 4.2e-6 m from "
    f"the foil line): {NO_CORE_FAILS}; the reference says this state is not valid "
    f"(junction_without_core) and the band holds with the cores (the other runs)")
"""The reason of the strict expected failure of the run band of `NO_CORE_RUN`."""


STOP_FREE_RUN = "boat free stop and go"
STOP_FREE_ERRORS = (8.5e-5, 1.189e-4)
"""The force and the moment error of `STOP_FREE_RUN` (`run_errors`, task 6, 40 steps)."""
STOP_FREE_REASON = (
    f"ruling R7 of plan 2026-11-25-free-ring-wake: force {STOP_FREE_ERRORS[0]:.1e}, moment "
    f"{STOP_FREE_ERRORS[1]:.3e} of the largest part force and moment magnitude (40 steps; first "
    f"outside the band at step 16, front foil): in the stop the free wake nodes near the "
    f"trailing edge move forward onto the front foil, 2 mm above it, and at step 15 a node "
    f"comes within 0.16 mm of a bound segment; the reference itself is not smooth there (front "
    f"foil Fz -213, +724, -61 N at steps 15 to 17, against a steady 24 N with free_wake_m=None); "
    f"design 19.31 has no rule for a free node that enters a lattice; the free nodes are the "
    f"same on the two engines; the fp32 differences of the node places grow in the solve, which "
    f"only the heave onset drives; the same motion with free_wake_m=None is in the band. Waits "
    f"for Denis (ruling R7 of plan 2026-11-25-free-ring-wake)")
"""The reason of the strict expected failure of the run band of `STOP_FREE_RUN`."""


def settings_of(run: Run) -> FlowSettings:
    """The settings of the craft of `run` with the wake settings of the case."""
    _, _, _, settings = craft(run.craft)
    length = settings.wake_length_m if run.wake_length_m is None else run.wake_length_m
    core = settings.wake_core if run.wake_core is None else run.wake_core
    return dataclasses.replace(settings, wake_length_m=length, wake_core=core,
                               free_wake_m=run.free_wake_m)


@functools.cache
def engine_of(name: str, settings: FlowSettings) -> DeviceEngine:
    """One engine of the craft `name` with `settings` for the test session: the low speed and
    the reference speed of its mesh plan, the straight wake of `Simulator.captive`."""
    _, mesh, lay, _ = craft(name)
    plan = mesh.plan
    return DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms,
                        runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


@dataclass(frozen=True, eq=False)
class MarchArrays:
    """The inputs of a march as `Simulator.prescribed` makes them: `nu` (N, 6), the angles of
    each step, and `shift` (N, 3), the body origin in the water axes (the trapezoid sum of the
    body velocity)."""

    nu: NDArray[np.float64]
    angles: tuple[dict[Signal, float], ...]
    shift: NDArray[np.float64]


def march_arrays(run: Run) -> MarchArrays:
    vessel, _, _, settings = craft(run.craft)
    dt_s = settings.dt_s
    time_s = np.asarray(np.arange(run.steps) * dt_s, dtype=np.float64)
    nu = np.zeros((run.steps, 6))
    for column, quantity in enumerate(BODY_VELOCITIES):
        if quantity in run.motion:
            nu[:, column] = law_values(run.motion[quantity], time_s)
    values = {signal: law_values(law, time_s) for signal, law in run.angles(vessel).items()}
    angles = tuple({signal: float(value[n]) for signal, value in values.items()}
                   for n in range(run.steps))
    shift = np.concatenate(
        (np.zeros((1, 3)), np.cumsum(0.5 * dt_s * (nu[1:, :3] + nu[:-1, :3]), axis=0)))
    return MarchArrays(nu, angles, shift)


def run_of(name: str, steps: int | None = None) -> Run:
    """`RUNS[name]`, with `steps` steps (None: those of the run)."""
    run = RUNS[name]
    return run if steps is None else dataclasses.replace(run, steps=steps)


@stored
def reference_run(name: str, steps: int | None = None) -> MarchOutput:
    """The reference march of `run_of(name, steps)` (kept in the store of `tests/oracle.py`)."""
    run = run_of(name, steps)
    _, _, lay, _ = craft(run.craft)
    settings = settings_of(run)
    arrays = march_arrays(run)
    gust = None
    if run.gust is not None:
        gust = partial(gust_velocity, run.gust.velocity_ms, arrays.shift, settings.dt_s)
    return march(lay, MarchInput(arrays.nu, arrays.angles, gust), settings)


@functools.cache
def device_run(name: str, steps: int | None = None) -> DeviceMarchOutput:
    """The device march of `run_of(name, steps)` (one time for the session)."""
    run = run_of(name, steps)
    arrays = march_arrays(run)
    engine = engine_of(run.craft, settings_of(run))
    return engine.march(arrays.nu, arrays.angles, run.gust, arrays.shift)


def run_both(name: str, steps: int | None = None) -> tuple[MarchOutput, DeviceMarchOutput]:
    return reference_run(name, steps), device_run(name, steps)


def force_magnitude(reference: MarchOutput) -> float:
    """The largest force magnitude (3-norm) of a part over the run."""
    return float(np.max(np.linalg.norm(reference.part_wrench[..., :3], axis=-1)))


def moment_magnitude(reference: MarchOutput) -> float:
    """The largest moment magnitude (3-norm) of a part over the run."""
    return float(np.max(np.linalg.norm(reference.part_wrench[..., 3:], axis=-1)))


DEVICE_LINES = ("solve residual", "wake buffer full", "junction patch")


def without_device_lines(health: Sequence[str]) -> tuple[str, ...]:
    """`health` with no line of decisions 5 to 7 (the texts after the step number)."""
    return tuple(line for line in health
                 if not line.split(": ", 1)[-1].startswith(DEVICE_LINES))


def run_errors(name: str, steps: int | None = None) -> tuple[float, float]:
    """The largest force and moment difference of the run over the band scales (the largest
    part force and moment magnitudes of the reference)."""
    reference, device = run_both(name, steps)
    force = np.abs(device.part_wrench[..., :3] - reference.part_wrench[..., :3]).max()
    moment = np.abs(device.part_wrench[..., 3:] - reference.part_wrench[..., 3:]).max()
    return (float(force) / force_magnitude(reference),
            float(moment) / moment_magnitude(reference))


def check_run_band(name: str, steps: int | None = None) -> None:
    """Each force component of each part within `RUN_BAND` of the largest part force magnitude
    of the reference run, and the same for the moments."""
    force, moment = run_errors(name, steps)
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


def check_steps_and_health(name: str, steps: int | None = None) -> None:
    """The steps and their times, finite values, the residual band at each step, and the health
    lines of the reference (the lines of decisions 5 to 7 left out)."""
    reference, device = run_both(name, steps)
    assert len(device.time_s) == len(reference.time_s) == run_of(name, steps).steps
    assert np.array_equal(device.time_s, reference.time_s)
    assert device.part_wrench.shape == reference.part_wrench.shape
    assert device.strip_force_n.shape == reference.strip_force_n.shape
    for array in (device.part_wrench, device.strip_force_n, device.residual):
        assert np.all(np.isfinite(array))
    assert device.residual.max() <= RESIDUAL_BAND
    assert without_device_lines(device.health) == reference.health
