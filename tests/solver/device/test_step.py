# tests/solver/device/test_step.py
"""The step graph, the state and the march on the device (task 7 of plan
2026-11-24-stage2b-warp-engine; design 19.27, decisions 4 to 10 and 15).

`RUNS` are the marches of the proof probe of design 19.25
(`~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/proof.py`), made at the level of the engine:
the layout and the settings of `cases.craft`, the arrays of `nu` and of the angles as
`Simulator.prescribed` makes them from the laws of the probe. 200 steps where the motion law is
defined for 200 steps (a held value, a sine, the samples that hold their last value); the run
"boat no wake" keeps the 7 steps of the probe (the case is about the first steps).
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
import pytest
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.case.cases import BODY_VELOCITIES, SineGust
from hydrosandbox.case.laws import law_values
from hydrosandbox.handles import Signal
from hydrosandbox.sim.simulator import _gust_velocity  # ruling P3: the gust of the reference run
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.compare import KERNEL_BAND, RESIDUAL_BAND, RUN_BAND, band_error
from hydrosandbox.solver.device.geometry import (
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.device.step import (
    PATCH_SIGN_LINE,
    RESIDUAL_LINE,
    WAKE_FULL_LINE,
    DeviceEngine,
    DeviceMarchOutput,
    DeviceStepFault,
    DeviceStepOutput,
    march_lines,
    step_health,
)
from hydrosandbox.solver.reference.march import (
    MarchInput,
    MarchOutput,
    _stopped_ranges,  # ruling P3: the rule that `march_lines` copies
    march,
)
from hydrosandbox.solver.reference.step import (
    NO_FORWARD_MOTION,
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    step,
)

from .cases import CRAFT, craft, first_step, motion

Laws = Mapping[Any, Any]


@dataclass(frozen=True)
class Run:
    """A march of the proof probe: the craft, the step count, the motion and the angle laws
    (`angles(vessel)`), the gust, and the wake settings of the case (None: those of
    `cases.craft`)."""

    craft: str
    steps: int
    motion: Laws
    angles: Callable[[Any], Laws] = lambda vessel: {}
    gust: SineGust | None = None
    wake_length_m: float | None = None
    wake_core: float | None = None


FL = hs.flight
INCIDENCE = math.radians(2.0)  # `validate_stage2a.CRAFT_INCIDENCE_RAD`
TEE_MOTION = {FL.surge: 6.0, FL.heave: 0.2, FL.sway: 0.5}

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
    "boat stop and go": Run("boat", 200, {
        FL.surge: hs.Samples((0.0, 0.03, 0.035, 0.1, 0.105, 0.2), (6.0, 6.0, 0.0, 0.0, 6.0, 6.0)),
        FL.heave: 0.2}),
    "boat short wake": Run("boat", 200, {FL.surge: 6.0, FL.sway: 0.5}, wake_length_m=0.6,
                           wake_core=0.0),
    "boat no wake": Run("boat", 7, {FL.surge: 6.0}, wake_length_m=0.001),
    "minipoc": Run("minipoc", 200, {FL.surge: 8.0 * math.cos(INCIDENCE),
                                    FL.heave: 8.0 * math.sin(INCIDENCE)}),
    "t_equal": Run("t_equal", 200, TEE_MOTION),
    "t_ahead_flat": Run("t_ahead_flat", 200, TEE_MOTION),
    "t_ahead_4412": Run("t_ahead_4412", 200, TEE_MOTION),
    "t_behind_flat": Run("t_behind_flat", 200, TEE_MOTION),
    "t_behind_4412": Run("t_behind_4412", 200, TEE_MOTION),
}

NO_CORE_RUN = "boat short wake"
NO_CORE_FAILS = ("force 1.70e-3, moment 1.66e-3 of the largest part force and moment magnitude "
                 "(task 7, 200 steps; 1.7e-3 from step 50 to 199)")


def settings_of(run: Run) -> FlowSettings:
    """The settings of the craft of `run` with the wake settings of the case."""
    _, _, _, settings = craft(run.craft)
    length = settings.wake_length_m if run.wake_length_m is None else run.wake_length_m
    core = settings.wake_core if run.wake_core is None else run.wake_core
    return dataclasses.replace(settings, wake_length_m=length, wake_core=core)


@functools.cache
def engine_of(name: str, settings: FlowSettings) -> DeviceEngine:
    """One engine of the craft `name` with `settings` for the test session: the low speed and
    the reference speed of its mesh plan."""
    _, mesh, lay, _ = craft(name)
    plan = mesh.plan
    return DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms,
                        runtime.start(None))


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


@functools.cache
def reference_run(name: str) -> MarchOutput:
    """The reference march of `RUNS[name]` (one time for the session)."""
    run = RUNS[name]
    _, _, lay, _ = craft(run.craft)
    settings = settings_of(run)
    arrays = march_arrays(run)
    gust = None
    if run.gust is not None:
        gust = partial(_gust_velocity, run.gust.velocity_ms, arrays.shift, settings.dt_s)
    return march(lay, MarchInput(arrays.nu, arrays.angles, gust), settings)


@functools.cache
def device_run(name: str) -> DeviceMarchOutput:
    """The device march of `RUNS[name]` (one time for the session)."""
    run = RUNS[name]
    arrays = march_arrays(run)
    engine = engine_of(run.craft, settings_of(run))
    return engine.march(arrays.nu, arrays.angles, run.gust, arrays.shift)


def run_both(name: str) -> tuple[MarchOutput, DeviceMarchOutput]:
    return reference_run(name), device_run(name)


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


def run_errors(name: str) -> tuple[float, float]:
    """The largest force and moment difference of the run over the band scales (the largest
    part force and moment magnitudes of the reference)."""
    reference, device = run_both(name)
    force = np.abs(device.part_wrench[..., :3] - reference.part_wrench[..., :3]).max()
    moment = np.abs(device.part_wrench[..., 3:] - reference.part_wrench[..., 3:]).max()
    return (float(force) / force_magnitude(reference),
            float(moment) / moment_magnitude(reference))


RUN_PARAMS = [
    pytest.param(name, marks=pytest.mark.xfail(strict=True, reason=(
        f"ruling P6: wake_core 0 on the boat (a welded strut foot on a cambered foil, 4.2e-6 m "
        f"from the foil line): {NO_CORE_FAILS}; the reference says this state is not valid "
        f"(junction_without_core) and the band holds with the cores (the other runs)")))
    if name == NO_CORE_RUN else name
    for name in RUNS
]


@pytest.mark.gpu
@pytest.mark.parametrize("name", RUN_PARAMS)
def test_a_march_on_the_device_is_in_the_run_band_of_the_reference(gpu, name):
    force, moment = run_errors(name)
    assert force <= RUN_BAND
    assert moment <= RUN_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", RUNS)
def test_a_march_on_the_device_has_the_steps_and_the_health_of_the_reference(gpu, name):
    reference, device = run_both(name)
    assert len(device.time_s) == len(reference.time_s) == RUNS[name].steps
    assert np.array_equal(device.time_s, reference.time_s)
    assert device.part_wrench.shape == reference.part_wrench.shape
    assert device.strip_force_n.shape == reference.strip_force_n.shape
    for array in (device.part_wrench, device.strip_force_n, device.residual):
        assert np.all(np.isfinite(array))
    assert device.residual.max() <= RESIDUAL_BAND
    assert without_device_lines(device.health) == reference.health


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
def test_the_first_step_is_the_twin_of_the_first_reference_step(gpu, name):
    # Carried item 3: a new state, no velocity of the points, gamma_rate 0, no row shed.
    case = first_step(name)
    _, _, _, settings = craft(name)
    engine = engine_of(name, settings)
    state = engine.new_state()
    out = engine.step(state, case.nu, case.angles)
    assert isinstance(out, DeviceStepOutput)
    assert out.time_s == 0.0
    fields = engine.fields(state)
    assert band_error(fields.gamma, case.gamma) <= KERNEL_BAND
    assert band_error(fields.corners, case.phase.geometry.corners) <= KERNEL_BAND
    assert band_error(out.part_wrench[:, :3], case.loads.part_wrench[:, :3]) <= KERNEL_BAND
    assert band_error(out.part_wrench[:, 3:], case.loads.part_wrench[:, 3:]) <= KERNEL_BAND
    assert band_error(out.strip_force_n, case.loads.strip_force_n) <= KERNEL_BAND
    assert len(fields.wake_gamma) == 0 == case.phase.rows.shape[0]
    assert state.steps_done == 1


def boat_inputs(count: int, stop: range = range(0)) -> list[tuple[NDArray[np.float64],
                                                                 dict[Signal, float]]]:
    """`(nu, angles)` of the first `count` steps of the manoeuvre of `cases.motion` on the boat,
    with no forward motion at the steps of `stop`."""
    _, _, lay, settings = craft("boat")
    return [motion(lay, n * settings.dt_s, n in stop) for n in range(count)]


def boat_engine() -> DeviceEngine:
    _, _, _, settings = craft("boat")
    return engine_of("boat", settings)


def same_state(engine: DeviceEngine, state, other) -> None:
    """Each array of the two states is equal, bit for bit, and so is the host part."""
    assert state.steps_done == other.steps_done
    assert state.no_wake_said == other.no_wake_said
    assert state.last_angles == other.last_angles
    if state.last_poses is None or other.last_poses is None:
        assert state.last_poses is other.last_poses is None
    else:
        for a, b in zip(state.last_poses, other.last_poses, strict=True):
            assert np.array_equal(a, b)
    found, expected = engine.state_values(state), engine.state_values(other)
    assert found.keys() == expected.keys()
    for key in found:
        assert np.array_equal(found[key], expected[key]), key


def same_step(found: DeviceStepOutput, expected: DeviceStepOutput) -> None:
    assert found.time_s == expected.time_s
    assert np.array_equal(found.part_wrench, expected.part_wrench)
    assert np.array_equal(found.strip_force_n, expected.strip_force_n)
    assert found.residual == expected.residual
    assert found.health == expected.health


HUGE = SineGust(amplitude_ms=(0.0, 0.0, 1e30), wavelength_m=2.0)
"""A gust whose loads are not finite in fp32 (fp32 overflows near 3.4e38)."""


@pytest.mark.gpu
def test_a_fault_leaves_the_device_state_as_it_was(gpu):
    engine = boat_engine()
    inputs = boat_inputs(6)
    state = engine.new_state()
    for nu, angles in inputs[:5]:
        assert isinstance(engine.step(state, nu, angles), DeviceStepOutput)
    saved = state.copy()
    nu, angles = inputs[5]

    bad = nu.copy()
    bad[2] = math.nan
    out = engine.step(state, bad, angles)
    assert isinstance(out, DeviceStepFault)
    assert out.health == ("fault, not a number in nu",)
    assert out.time_s == 5 * craft("boat")[3].dt_s
    same_state(engine, state, saved)
    out = engine.step(state, nu, {**angles, next(iter(angles)): math.inf})
    assert isinstance(out, DeviceStepFault)
    assert out.health == ("fault, not a number in angles",)
    same_state(engine, state, saved)

    out = engine.step(state, nu, angles, gust=HUGE)
    assert isinstance(out, DeviceStepFault)
    # The solve scalars overflow in fp32 (from about 3e18 m/s on the boat): the flag of gamma.
    assert out.health[-1] == "fault, not a number in gamma"
    same_state(engine, state, saved)

    valid = engine.step(state, nu, angles)
    clean = engine.new_state()
    expected = [engine.step(clean, nu_n, angles_n) for nu_n, angles_n in inputs][-1]
    assert isinstance(valid, DeviceStepOutput) and isinstance(expected, DeviceStepOutput)
    same_step(valid, expected)
    same_state(engine, state, clean)


@pytest.mark.gpu
def test_the_texts_of_an_input_fault_are_those_of_the_reference(gpu):
    _, _, lay, settings = craft("boat")
    nu, angles = boat_inputs(1)[0]
    bad = nu.copy()
    bad[0] = math.nan
    for given, given_angles in ((bad, angles), (nu, {**angles, next(iter(angles)): math.nan})):
        reference = step(lay, settings, FlowState.start(lay), StepInput(given, given_angles))
        device = boat_engine().step(boat_engine().new_state(), given, given_angles)
        assert isinstance(reference, StepFault) and isinstance(device, DeviceStepFault)
        assert device.health == reference.health


@pytest.mark.gpu
def test_a_device_fault_at_the_first_step_keeps_the_first_step(gpu):
    # Carried item 2: after a faulted first step, the next step is still a first step (no row
    # shed, no velocity of the points, gamma_rate 0).
    engine = boat_engine()
    inputs = boat_inputs(3)
    state = engine.new_state()
    out = engine.step(state, *inputs[0], gust=HUGE)
    assert isinstance(out, DeviceStepFault)
    assert out.time_s == 0.0
    assert state.steps_done == 0
    clean = engine.new_state()
    for nu, angles in inputs:
        found, expected = engine.step(state, nu, angles), engine.step(clean, nu, angles)
        assert isinstance(found, DeviceStepOutput) and isinstance(expected, DeviceStepOutput)
        same_step(found, expected)
    same_state(engine, state, clean)


@pytest.mark.gpu
def test_a_march_in_two_parts_equals_one_march(gpu):
    # The boat, 40 steps cut at 1, 11 and 25, with 3 steps of no forward motion from step 10.
    engine = boat_engine()
    inputs = boat_inputs(40, stop=range(10, 13))
    nu = np.array([value[0] for value in inputs])
    angles = [value[1] for value in inputs]
    whole = engine.march(nu, angles)
    state = engine.new_state()
    parts = [engine.march(nu[a:b], angles[a:b], state=state)
             for a, b in ((0, 1), (1, 11), (11, 25), (25, 40))]
    assert all(part.state is state for part in parts)
    assert np.array_equal(np.concatenate([p.time_s for p in parts]), whole.time_s)
    assert np.array_equal(np.concatenate([p.part_wrench for p in parts]), whole.part_wrench)
    assert np.array_equal(np.concatenate([p.strip_force_n for p in parts]), whole.strip_force_n)
    assert np.array_equal(np.concatenate([p.residual for p in parts]), whole.residual)
    assert whole.health == (f"steps 10 to 12: {NO_FORWARD_MOTION}",)
    assert parts[1].health == (f"step 10: {NO_FORWARD_MOTION}",)
    assert parts[2].health == (f"steps 11 to 12: {NO_FORWARD_MOTION}",)
    for field in dataclasses.fields(whole.fields):
        assert np.array_equal(getattr(parts[-1].fields, field.name),
                              getattr(whole.fields, field.name)), field.name


@pytest.mark.gpu
def test_two_marches_give_the_same_bits(gpu):
    engine = boat_engine()
    inputs = boat_inputs(30, stop=range(20, 23))
    nu = np.array([value[0] for value in inputs])
    angles = [value[1] for value in inputs]
    first, second = engine.march(nu, angles), engine.march(nu, angles)
    for name in ("time_s", "part_wrench", "strip_force_n", "residual"):
        assert np.array_equal(getattr(first, name), getattr(second, name)), name
    assert first.health == second.health
    for field in dataclasses.fields(first.fields):
        assert np.array_equal(getattr(first.fields, field.name),
                              getattr(second.fields, field.name)), field.name


@pytest.mark.gpu
def test_a_copy_keeps_its_values(gpu):
    engine = boat_engine()
    inputs = boat_inputs(14)
    state = engine.new_state()
    for nu, angles in inputs[:8]:
        engine.step(state, nu, angles)
    copy = state.copy()
    held = engine.state_values(copy)
    later = [engine.step(state, nu, angles) for nu, angles in inputs[8:]]
    assert state.steps_done == 14 and copy.steps_done == 8
    found = engine.state_values(copy)
    for key in held:
        assert np.array_equal(found[key], held[key]), key
    # The copy goes on as the state did.
    again = [engine.step(copy, nu, angles) for nu, angles in inputs[8:]]
    for a, b in zip(again, later, strict=True):
        assert isinstance(a, DeviceStepOutput) and isinstance(b, DeviceStepOutput)
        same_step(a, b)
    same_state(engine, copy, state)


@pytest.mark.gpu
def test_a_speed_below_the_range_gives_the_wake_full_line(gpu):
    # The boat at 2 m/s with the buffer of 4 m/s (the low end of its plan): the buffer is full
    # from the step that sheds row K + 1; each step from then on has the line, one time.
    engine = boat_engine()
    capacity = engine.capacity
    steps = 2 * capacity
    nu = np.tile([2.0, 0.0, 0.0, 0.0, 0.0, 0.0], (steps, 1))
    out = engine.march(nu, [{}] * steps)
    line = WAKE_FULL_LINE.format(rows=capacity)
    numbers = [int(text.split(":")[0].split()[1]) for text in out.health if text.endswith(line)]
    assert numbers == list(range(capacity + 1, steps))
    assert len(out.health) == len(numbers)
    for array in (out.part_wrench, out.strip_force_n, out.residual):
        assert np.all(np.isfinite(array))
    assert len(out.fields.wake_gamma) == capacity * len(craft("boat")[2].te_ring)


@pytest.mark.gpu
def test_the_gust_kernel_is_the_twin_of_sine_gust(gpu):
    # The onset with a gust minus the onset with none, at the collocation points and at the
    # segment middles, against `_gust_velocity` of the simulator, at a body origin 4 km away.
    _, _, lay, settings = craft("boat")
    case = first_step("boat")
    gust = SineGust(amplitude_ms=(0.3, -0.2, 0.5), wavelength_m=1.7, along=(1.0, 0.4, -0.2),
                    phase_rad=0.9)
    shift = np.array([3912.37, -55.1, 0.25])
    dl = device_layout(lay, gpu)
    onsets = []
    for given in (None, gust):
        inputs = step_inputs(dl, gpu)
        write_inputs(inputs, lay, case.nu, case.angles, {}, settings, 0.0, True, gust=given,
                     shift_m=shift)
        out = step_geometry(dl, gpu)
        launch_geometry(dl, inputs, out, gpu)
        onsets.append((out.onset.numpy().astype(np.float64),
                       out.middle_onset.numpy().astype(np.float64),
                       out.collocation.numpy().astype(np.float64),
                       out.seg_middle.numpy().astype(np.float64)))
    (plain, plain_middle, _, _), (with_gust, with_gust_middle, points, middles) = onsets
    expected = _gust_velocity(gust.velocity_ms, shift[None], settings.dt_s, points, 0.0)
    expected_middle = _gust_velocity(gust.velocity_ms, shift[None], settings.dt_s, middles, 0.0)
    assert band_error(with_gust - plain, expected) <= KERNEL_BAND
    assert band_error(with_gust_middle - plain_middle, expected_middle) <= KERNEL_BAND


@pytest.mark.gpu
def test_the_fields_hold_the_live_rows_and_the_triangles_with_an_area(gpu):
    # The boat at 6 m/s with a sway and a heave: one patch triangle with an area (the reference
    # has one); the live wake rows of the reference, newest first (one row at the end may differ:
    # the cut in fp32, carried item 12). The circulation of the patch is compared on the scale of
    # the bound circulation.
    _, _, lay, settings = craft("boat")
    steps = 150
    nu = np.tile([6.0, 0.5, 0.2, 0.0, 0.0, 0.0], (steps, 1))
    angles = tuple({} for _ in range(steps))
    reference = march(lay, MarchInput(nu, angles, None), settings)
    device = boat_engine().march(nu, angles).fields
    assert len(reference.patch_gamma) == 1
    assert len(device.patch_gamma) == len(reference.patch_gamma)
    assert band_error(device.patch_corners, reference.patch_corners) <= KERNEL_BAND
    scale = np.abs(reference.gamma[-1]).max()
    assert np.abs(device.patch_gamma - reference.patch_gamma).max() <= KERNEL_BAND * scale
    strips = len(lay.te_ring)
    rows = min(len(device.wake_gamma), len(reference.wake_gamma)) // strips
    assert abs(len(device.wake_gamma) - len(reference.wake_gamma)) <= strips
    assert rows > 0
    assert band_error(device.wake_corners[: rows * strips],
                      reference.wake_corners[: rows * strips]) <= KERNEL_BAND
    assert band_error(device.wake_gamma[: rows * strips],
                      reference.wake_gamma[: rows * strips]) <= KERNEL_BAND
    assert band_error(device.corners, reference.geometry.corners) <= KERNEL_BAND
    assert band_error(device.gamma, reference.gamma[-1]) <= KERNEL_BAND


@pytest.mark.gpu
def test_the_graph_gives_the_bits_of_the_launches_with_no_graph(gpu):
    # Carried item 15: one captured graph against the same launches one by one, over a march
    # with steps of no forward motion.
    _, mesh, lay, settings = craft("minipoc")
    plan = mesh.plan
    inputs = [motion(lay, n * settings.dt_s, n in range(12, 15)) for n in range(24)]
    nu = np.array([value[0] for value in inputs])
    angles = [value[1] for value in inputs]
    runs = [DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms, gpu,
                         graph=graph).march(nu, angles) for graph in (True, False)]
    for name in ("part_wrench", "strip_force_n", "residual"):
        assert np.array_equal(getattr(runs[0], name), getattr(runs[1], name)), name
    for field in dataclasses.fields(runs[0].fields):
        assert np.array_equal(getattr(runs[0].fields, field.name),
                              getattr(runs[1].fields, field.name)), field.name


def test_the_health_lines_of_a_step_are_in_the_order_of_the_brief():
    settings = craft("boat")[3]
    lines = step_health(settings, 120, forward=False, no_wake=True, no_wake_said=False,
                        wake_full=True, sign_flag=True, residual=2e-5, fault=0)
    no_wake = (f"no wake, wake_length_m={settings.wake_length_m:g} m is shorter than one wake "
               "row (said once for a run)")
    assert lines == (
        NO_FORWARD_MOTION,
        no_wake,
        WAKE_FULL_LINE.format(rows=120),
        PATCH_SIGN_LINE,
        RESIDUAL_LINE.format(value=2e-5),
    )
    assert step_health(settings, 120, forward=True, no_wake=True, no_wake_said=True,
                       wake_full=False, sign_flag=False, residual=1e-5, fault=0) == ()
    nan = step_health(settings, 120, forward=True, no_wake=False, no_wake_said=False,
                      wake_full=False, sign_flag=False, residual=math.nan, fault=1)
    assert nan == (RESIDUAL_LINE.format(value=math.nan), "fault, not a number in gamma")
    assert step_health(settings, 120, forward=True, no_wake=False, no_wake_said=False,
                       wake_full=False, sign_flag=False, residual=1e-7, fault=2) == (
        "fault, not a number in the loads",)
    assert RESIDUAL_LINE.format(value=2e-5) == "solve residual 2.0e-05 above 1e-05"


def test_the_lines_of_a_march_follow_the_rule_of_the_reference():
    # `march_lines` is the rule of the private `reference.march._stopped_ranges`: equal lines on
    # each sequence of (step, text) pairs below and on the per-step texts of the twelve runs
    # (the run tests compare the lines of the two engines).
    other, full = "no wake, said", WAKE_FULL_LINE.format(rows=3)
    stop = NO_FORWARD_MOTION
    sequences = [
        [],
        [(0, stop)],
        [(3, stop), (4, stop), (5, stop), (9, stop), (10, stop)],
        [(3, stop), (4, full), (4, stop), (5, stop), (6, other)],
        [(1, other), (2, stop), (2, full), (3, stop), (7, stop), (8, full)],
        [(0, stop), (1, stop), (1, "fault, not a number in gamma")],
    ]
    for pairs in sequences:
        assert march_lines(pairs) == _stopped_ranges(list(pairs))


@pytest.mark.gpu
def test_loads_that_are_not_finite_give_the_fault_of_the_loads(gpu):
    # A density of 1e38 kg/m3 (finite in fp32) and a surge of 60 m/s: the circulation is finite
    # and the loads overflow in fp32 (at 6 m/s the part forces are 2.4e37 N, finite). The device
    # flag 2 gives the text of the reference; the state does not change. (No gust gives this
    # flag: a gust that is large enough to make the loads overflow makes the circulation
    # overflow first, 3e18 m/s on the boat.)
    _, _, _, settings = craft("boat")
    engine = engine_of("boat", dataclasses.replace(settings, density_kgm3=1e38))
    state = engine.new_state()
    before = state.copy()
    nu, angles = boat_inputs(1)[0]
    out = engine.step(state, nu * np.array([10.0, 1.0, 1.0, 1.0, 1.0, 1.0]), angles)
    assert isinstance(out, DeviceStepFault)
    assert out.health == ("fault, not a number in the loads",)
    same_state(engine, state, before)
