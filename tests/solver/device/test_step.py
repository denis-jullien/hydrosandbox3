# tests/solver/device/test_step.py
"""The step graph, the state and the march on the device (task 7 of plan
2026-11-24-stage2b-warp-engine; design 19.27, decisions 4 to 10 and 15).

The comparison with the reference march in this file is the short form (ruling P16): two runs of
`runs.RUNS`, 40 steps each. The twelve runs of 200 steps are in
`tests/validation/test_device_runs.py` (marker `validation_slow`, `pixi run test-all`).

The free wake (design 19.31, test 8; task 6 of plan 2026-11-25-free-ring-wake): the six runs of
`runs.FREE_RUNS` at their own step counts, the move of the wake, the joined rings, and the bit
tests of the graph with the settings of `"boat free"`.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence

import numpy as np
import pytest
from helpers import plate
from numpy.typing import NDArray
from oracle import stored

import hydrosandbox as hs
import hydrosandbox.solver.device.step as step_module
from hydrosandbox.case.cases import SineGust
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, texts
from hydrosandbox.sim.engines import (
    WarpEngine,
    gust_velocity,  # the gust of the reference run
)
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, largest_span_m
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.geometry import (
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.device.step import (
    JUNCTION_PATCH_SIGN_KIND,
    PATCH_SIGN_LINE,
    RESIDUAL_LINE,
    SOLVE_RESIDUAL_KIND,
    WAKE_BUFFER_FULL_KIND,
    WAKE_FULL_LINE,
    DeviceEngine,
    DeviceMarchOutput,
    DeviceStepFault,
    DeviceStepOutput,
    step_health,
)
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.march import (
    MarchInput,
    MarchOutput,
    march,
)
from hydrosandbox.solver.reference.step import (
    NO_FORWARD_MOTION,
    NO_FORWARD_MOTION_KIND,
    NO_WAKE_KIND,
    NOT_A_NUMBER_KIND,
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    step,
)

from .cases import CRAFT, craft, first_step, motion
from .runs import (
    FREE_RUNS,
    RUNS,
    TEE_MOTION,
    Run,
    check_run_band,
    check_steps_and_health,
    device_run,
    engine_of,
    march_arrays,
    reference_run,
    settings_of,
)

SHORT_RUNS = ("boat sway heave flap", "minipoc")
SHORT_STEPS = 40
"""The short form of the comparison with the reference march in the default run (ruling P16)."""


@pytest.mark.gpu
@pytest.mark.parametrize("name", SHORT_RUNS)
def test_a_short_march_on_the_device_is_in_the_run_band_of_the_reference(gpu, name):
    check_run_band(name, SHORT_STEPS)


@pytest.mark.gpu
@pytest.mark.parametrize("name", SHORT_RUNS)
def test_a_short_march_on_the_device_has_the_steps_and_the_health_of_the_reference(gpu, name):
    check_steps_and_health(name, SHORT_STEPS)


@pytest.mark.gpu
def test_the_engine_of_a_default_build_is_the_engine_of_the_device_tests(gpu):
    # Ruling P30 (final review, M10): `runs.engine_of` makes its `DeviceEngine` with its own
    # copy of the arguments of `engines.WarpEngine`. The engine of a default `hs.build` of the
    # boat has the same settings, the same wake capacity (the low speed of the plan), the same
    # preconditioner (the reference speed of the plan) and the same straight wake of a captive
    # case (its length and its steady inverse). The settings of the device tests have
    # `free_wake_m` None and `wake_merge` 0; the default build has 0, the free wake (design 19.31),
    # and 0.2, the merged far wake.
    vessel, mesh, _, settings = craft("boat")
    warp = hs.build(vessel, mesh, mesh.solve)._engine
    assert isinstance(warp, WarpEngine)
    free = dataclasses.replace(settings, free_wake_m=0.0, wake_merge=0.2)
    built, tested = warp._engine, engine_of("boat", free)
    assert built._settings == tested._settings == free
    assert built.capacity == tested.capacity
    assert built._captive.length_m == tested._captive.length_m
    pairs = ((built._solver, tested._solver), (built._captive.solver, tested._captive.solver))
    for a, b in pairs:
        np.testing.assert_array_equal(a.preconditioner.numpy(), b.preconditioner.numpy())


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
    assert out.drag is None  # no section tables in the settings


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


def same_drag(found, expected) -> None:
    """Two section drags (`StripDrag` or None) have the same bits."""
    if found is None or expected is None:
        assert found is expected is None
        return
    for name in found._fields:
        assert np.array_equal(getattr(found, name), getattr(expected, name)), name


def same_step(found: DeviceStepOutput, expected: DeviceStepOutput) -> None:
    assert found.time_s == expected.time_s
    assert np.array_equal(found.part_wrench, expected.part_wrench)
    assert np.array_equal(found.strip_force_n, expected.strip_force_n)
    assert found.residual == expected.residual
    assert found.health_lines == expected.health_lines
    same_drag(found.drag, expected.drag)


def same_march(found: DeviceMarchOutput, expected: DeviceMarchOutput) -> None:
    """Two marches give the same bits: the times, the loads, the residuals, the health lines and
    the fields at the end."""
    for name in ("time_s", "part_wrench", "strip_force_n", "residual"):
        assert np.array_equal(getattr(found, name), getattr(expected, name)), name
    assert found.health_lines == expected.health_lines
    same_drag(found.drag, expected.drag)
    for field in dataclasses.fields(found.fields):
        assert np.array_equal(getattr(found.fields, field.name),
                              getattr(expected.fields, field.name)), field.name


def march_of(engine: DeviceEngine, inputs, state=None) -> DeviceMarchOutput:
    """`engine.march` of the `(nu, angles)` pairs `inputs` from `state`."""
    return engine.march(np.array([nu for nu, _ in inputs]), [angles for _, angles in inputs],
                        state=state)


def faults(lines: Sequence[HealthLine]) -> list[HealthLine]:
    """The lines of a fault kind of the health lines `lines`."""
    return [line for line in lines if line.kind.fault]


def not_a_number(what: str) -> list[HealthLine]:
    """The fault line of `what` that is not a number, as a list of one record."""
    return [NOT_A_NUMBER_KIND.line(f"fault, not a number in {what}", subject=(what,))]


HUGE = SineGust(amplitude_ms=(0.0, 0.0, 1e30), wavelength_m=2.0)
"""A gust whose loads are not finite in fp32 (fp32 overflows near 3.4e38)."""


@pytest.mark.gpu
def test_a_fault_leaves_the_device_state_as_it_was(gpu):
    engine = boat_engine()
    inputs = boat_inputs(16)
    state = engine.new_state()
    for nu, angles in inputs[:5]:
        assert isinstance(engine.step(state, nu, angles), DeviceStepOutput)
    saved = state.copy()
    nu, angles = inputs[5]

    bad = nu.copy()
    bad[2] = math.nan
    out = engine.step(state, bad, angles)
    assert isinstance(out, DeviceStepFault)
    assert texts(out.health_lines, steps=False) == ("fault, not a number in nu",)
    assert out.time_s == 5 * craft("boat")[3].dt_s
    same_state(engine, state, saved)
    out = engine.step(state, nu, {**angles, next(iter(angles)): math.inf})
    assert isinstance(out, DeviceStepFault)
    assert texts(out.health_lines, steps=False) == ("fault, not a number in angles",)
    same_state(engine, state, saved)

    out = engine.step(state, nu, angles, gust=HUGE)
    assert isinstance(out, DeviceStepFault)
    # The solve scalars overflow in fp32 (from about 3e18 m/s on the boat): the flag of gamma.
    assert faults(out.health_lines) == not_a_number("gamma")
    same_state(engine, state, saved)

    # The next valid step and 10 steps after it give the bits of a march that never had the
    # faulted steps.
    clean = engine.new_state()
    march_of(engine, inputs[:5], clean)
    same_march(march_of(engine, inputs[5:], state), march_of(engine, inputs[5:], clean))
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
        assert device.health_lines == reference.health_lines


@pytest.mark.gpu
def test_a_device_fault_at_the_first_step_keeps_the_first_step(gpu):
    # Carried item 2: after a faulted first step, the next step is still a first step (no row
    # shed, no velocity of the points, gamma_rate 0).
    engine = boat_engine()
    inputs = boat_inputs(11)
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


def free_boat_engine() -> DeviceEngine:
    """The engine of the boat with the settings of the run `"boat free"` (`free_wake_m` 0)."""
    return engine_of("boat", settings_of(RUNS["boat free"]))


@pytest.mark.gpu
def test_a_march_in_two_parts_equals_one_march(gpu):
    march_in_two_parts(boat_engine())


@pytest.mark.gpu
def test_a_free_march_in_two_parts_equals_one_march(gpu):
    march_in_two_parts(free_boat_engine())


def march_in_two_parts(engine: DeviceEngine) -> None:
    # The boat, 40 steps cut at 1, 11 and 25, with 3 steps of no forward motion from step 10.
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
    assert texts(whole.health_lines) == (f"steps 10 to 12: {NO_FORWARD_MOTION}",)
    # The step of a line is the count of steps of the state before the step (ruling H3).
    assert [line.step for line in parts[1].health_lines] == [10]
    assert [line.step for line in parts[2].health_lines] == [11, 12]
    assert texts(parts[1].health_lines) == (f"step 10: {NO_FORWARD_MOTION}",)
    assert texts(parts[2].health_lines) == (f"steps 11 to 12: {NO_FORWARD_MOTION}",)
    for field in dataclasses.fields(whole.fields):
        assert np.array_equal(getattr(parts[-1].fields, field.name),
                              getattr(whole.fields, field.name)), field.name


@pytest.mark.gpu
def test_two_marches_give_the_same_bits(gpu):
    two_marches(boat_engine())


@pytest.mark.gpu
def test_two_free_marches_give_the_same_bits(gpu):
    two_marches(free_boat_engine())


def two_marches(engine: DeviceEngine) -> None:
    inputs = boat_inputs(30, stop=range(20, 23))
    nu = np.array([value[0] for value in inputs])
    angles = [value[1] for value in inputs]
    first, second = engine.march(nu, angles), engine.march(nu, angles)
    for name in ("time_s", "part_wrench", "strip_force_n", "residual"):
        assert np.array_equal(getattr(first, name), getattr(second, name)), name
    assert first.health_lines == second.health_lines
    for field in dataclasses.fields(first.fields):
        assert np.array_equal(getattr(first.fields, field.name),
                              getattr(second.fields, field.name)), field.name


@pytest.mark.gpu
def test_outputs_of_a_step_do_not_change_at_the_next_step(gpu):
    # The engine reads its output through one buffer that it keeps (lever H2 of design
    # 2026-12-07-step-time). The arrays of a step that the caller keeps must not change when
    # the next step writes that buffer.
    engine = boat_engine()
    (nu, angles), (later_nu, later_angles) = boat_inputs(2)
    state = engine.new_state()
    first = engine.step(state, nu, angles)
    assert isinstance(first, DeviceStepOutput)
    names = ("part_wrench", "strip_force_n", "flap_moment_nm")
    kept = {name: np.array(getattr(first, name), copy=True) for name in names}
    assert all(kept[name].size for name in names)
    other = later_nu * np.array([1.2, 1.0, 1.0, 1.0, 1.0, 1.0]) + np.array([0, 0.3, 0, 0, 0, 0])
    second = engine.step(state, other, later_angles)
    assert isinstance(second, DeviceStepOutput)
    for name in names:
        assert not np.array_equal(getattr(second, name), kept[name]), name
        assert np.array_equal(getattr(first, name), kept[name]), name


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
    full = [found for found in out.health_lines if found.kind == WAKE_BUFFER_FULL_KIND]
    assert [found.step for found in full] == list(range(capacity + 1, steps))
    assert {found.text for found in full} == {line}
    assert len(out.health_lines) == len(full)
    for array in (out.part_wrench, out.strip_force_n, out.residual):
        assert np.all(np.isfinite(array))
    assert len(out.fields.wake_gamma) == capacity * len(craft("boat")[2].te_ring)


@pytest.mark.gpu
def test_the_gust_kernel_is_the_twin_of_sine_gust(gpu):
    # The onset with a gust minus the onset with none, at the collocation points and at the
    # segment middles, against `engines.gust_velocity`, at a body origin 4 km away.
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
    expected = gust_velocity(gust.velocity_ms, shift[None], settings.dt_s, points, 0.0)
    expected_middle = gust_velocity(gust.velocity_ms, shift[None], settings.dt_s, middles, 0.0)
    assert band_error(with_gust - plain, expected) <= KERNEL_BAND
    assert band_error(with_gust_middle - plain_middle, expected_middle) <= KERNEL_BAND


FIELDS_STEPS = 150


def _fields_inputs() -> tuple[np.ndarray, tuple[dict, ...]]:
    """The boat at 6 m/s with a sway and a heave, `FIELDS_STEPS` steps, no joint angle."""
    nu = np.tile([6.0, 0.5, 0.2, 0.0, 0.0, 0.0], (FIELDS_STEPS, 1))
    return nu, tuple({} for _ in range(FIELDS_STEPS))


@stored
def _fields_reference() -> MarchOutput:
    """The reference march of `_fields_inputs` (kept in the store of `tests/oracle.py`)."""
    _, _, lay, settings = craft("boat")
    nu, angles = _fields_inputs()
    return march(lay, MarchInput(nu, angles, None), settings)


@pytest.mark.gpu
def test_the_fields_hold_the_live_rows_and_the_triangles_with_an_area(gpu):
    # The boat at 6 m/s with a sway and a heave: one patch triangle with an area (the reference
    # has one); the live wake rows of the reference, newest first (one row at the end may differ:
    # the cut in fp32, carried item 12). The circulation of the patch is compared on the scale of
    # the bound circulation.
    _, _, lay, _ = craft("boat")
    nu, angles = _fields_inputs()
    reference = _fields_reference()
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
    _, _, _, settings = craft("minipoc")
    graph_and_no_graph(gpu, "minipoc", settings)


@pytest.mark.gpu
def test_the_graph_gives_the_bits_of_the_launches_with_no_graph_with_the_free_wake(gpu):
    graph_and_no_graph(gpu, "boat", settings_of(RUNS["boat free"]))


def graph_and_no_graph(gpu, craft_name: str, settings: FlowSettings) -> None:
    """One captured graph against the same launches one by one, with `settings`, over 24 steps
    of the manoeuvre of `cases.motion` with no forward motion at steps 12 to 14."""
    _, mesh, lay, _ = craft(craft_name)
    plan = mesh.solve
    inputs = [motion(lay, n * settings.dt_s, n in range(12, 15)) for n in range(24)]
    nu = np.array([value[0] for value in inputs])
    angles = [value[1] for value in inputs]
    runs = [DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms, gpu,
                         straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay),
                         graph=graph).march(nu, angles) for graph in (True, False)]
    for name in ("part_wrench", "strip_force_n", "residual"):
        assert np.array_equal(getattr(runs[0], name), getattr(runs[1], name)), name
    for field in dataclasses.fields(runs[0].fields):
        assert np.array_equal(getattr(runs[0].fields, field.name),
                              getattr(runs[1].fields, field.name)), field.name


def test_a_step_gives_one_line_of_each_kind_that_its_flags_set():
    # Ruling H12: the set of the kinds of a step, each with its words (the order of the lines is
    # not a contract, question 24).
    settings = craft("boat")[3]
    lines = step_health(settings, 120, forward=False, no_wake=True, no_wake_said=False,
                        wake_full=True, sign_flag=True, residual=2e-5, fault=0)
    no_wake = (f"no wake, wake_length_m={settings.wake_length_m:g} m is shorter than one wake "
               "row (said once for a run)")
    assert len(lines) == 5 and {line.kind: line.text for line in lines} == {
        NO_FORWARD_MOTION_KIND: NO_FORWARD_MOTION,
        NO_WAKE_KIND: no_wake,
        WAKE_BUFFER_FULL_KIND: WAKE_FULL_LINE.format(rows=120),
        JUNCTION_PATCH_SIGN_KIND: PATCH_SIGN_LINE,
        SOLVE_RESIDUAL_KIND: RESIDUAL_LINE.format(value=2e-5),
    }
    assert step_health(settings, 120, forward=True, no_wake=True, no_wake_said=True,
                       wake_full=False, sign_flag=False, residual=1e-5, fault=0) == ()
    nan = step_health(settings, 120, forward=True, no_wake=False, no_wake_said=False,
                      wake_full=False, sign_flag=False, residual=math.nan, fault=1)
    assert len(nan) == 2 and {line.kind: line.text for line in nan} == {
        SOLVE_RESIDUAL_KIND: RESIDUAL_LINE.format(value=math.nan),
        NOT_A_NUMBER_KIND: "fault, not a number in gamma"}
    # The number of the residual line: the distance past the band, infinity for a `nan`.
    assert [line.number for line in nan if line.kind == SOLVE_RESIDUAL_KIND] == [math.inf]
    assert [line.number for line in lines if line.kind == SOLVE_RESIDUAL_KIND] == [
        pytest.approx(1e-5, rel=1e-12)]
    assert tuple(line.text for line in step_health(
        settings, 120, forward=True, no_wake=False, no_wake_said=False, wake_full=False,
        sign_flag=False, residual=1e-7, fault=2)) == ("fault, not a number in the loads",)
    assert RESIDUAL_LINE.format(value=2e-5) == "solve residual 2.0e-05 above 1e-05"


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
    inputs = boat_inputs(10)
    nu, angles = inputs[0]
    out = engine.step(state, nu * np.array([10.0, 1.0, 1.0, 1.0, 1.0, 1.0]), angles)
    assert isinstance(out, DeviceStepFault)
    assert texts(out.health_lines, steps=False) == ("fault, not a number in the loads",)
    same_state(engine, state, before)
    # 10 steps of the manoeuvre (the loads are finite at 6 m/s) give the bits of a march that
    # never had the faulted step.
    after = march_of(engine, inputs, state)
    assert len(after.time_s) == 10
    same_march(after, march_of(engine, inputs, engine.new_state()))


@pytest.mark.gpu
def test_a_fault_leaves_the_state_of_the_free_wake_as_it_was(gpu):
    # The settings of the run "boat free" (`free_wake_m` 0), with the density of the test above
    # so that a surge of 60 m/s gives the fault of the loads. After 6 steps the free nodes have
    # moved. A step with the fault of the loads and a step with the fault of gamma (the gust
    # `HUGE`) leave the state with the values of before (the moved wake nodes and the start
    # corners included), and a march from that state gives the bits of the same march from a
    # copy made before the faults (design 19.31, rule 8: the state is not written).
    free = dataclasses.replace(settings_of(RUNS["boat free"]), density_kgm3=1e38)
    engine = engine_of("boat", free)
    inputs = boat_inputs(16)
    state = engine.new_state()
    march_of(engine, inputs[:6], state)
    saved = state.copy()
    nu, angles = inputs[6]
    out = engine.step(state, nu * np.array([10.0, 1.0, 1.0, 1.0, 1.0, 1.0]), angles)
    assert isinstance(out, DeviceStepFault)
    assert texts(out.health_lines, steps=False) == ("fault, not a number in the loads",)
    same_state(engine, state, saved)
    out = engine.step(state, nu, angles, gust=HUGE)
    assert isinstance(out, DeviceStepFault)
    assert faults(out.health_lines) == not_a_number("gamma")
    same_state(engine, state, saved)
    after = march_of(engine, inputs[6:], state)
    assert len(after.time_s) == 10
    same_march(after, march_of(engine, inputs[6:], saved))
    # The free wake moved the wake: the corners are not those of the same march with None.
    fixed = engine_of("boat", dataclasses.replace(free, free_wake_m=None))
    straight = march_of(fixed, inputs)
    assert straight.fields.wake_corners.shape == after.fields.wake_corners.shape
    assert not np.array_equal(straight.fields.wake_corners, after.fields.wake_corners)


@pytest.mark.gpu
def test_a_wake_that_is_not_finite_after_an_early_finish_is_the_fault_of_the_next_step(
    gpu, monkeypatch
):
    # The free wake phase gets a start corner that is not a number, so the wake of the step is not
    # finite and its loads are (an engine with no graph, so that the launch can be another one). `step` gives the fault in the step. After the early finish the
    # caller has the loads, and the next `start` launches nothing and gives the fault. In each case
    # the device state keeps the values of before the step.
    _, mesh, lay, _ = craft("boat")
    engine = DeviceEngine(lay, settings_of(RUNS["boat free"]), mesh.solve.speed_range_ms[0],
                          mesh.solve.reference_speed_ms, gpu, straight_wake_m=1.0, graph=False)
    inputs = boat_inputs(8)
    state = engine.new_state()
    march_of(engine, inputs[:6], state)
    saved, early = state.copy(), state.copy()
    nu, angles = inputs[6]
    launch_free = step_module.launch_free

    def broken(dl, form, free, *args, **kwargs):
        launch_free(dl, form, free, *args, **kwargs)
        free.lead.fill_(math.nan)

    monkeypatch.setattr(step_module, "launch_free", broken)
    whole = engine.step(state, nu, angles)
    out = engine.finish(engine.start(early, nu, angles), wake=False)
    assert early.steps_done == 7
    late = engine.finish(engine.start(early, nu, angles), wake=False)
    monkeypatch.undo()
    assert isinstance(whole, DeviceStepFault) and isinstance(late, DeviceStepFault)
    assert faults(whole.health_lines) == faults(late.health_lines) == not_a_number("the wake")
    assert isinstance(out, DeviceStepOutput) and np.all(np.isfinite(out.part_wrench))
    assert faults(out.health_lines) == []
    same_state(engine, state, saved)
    for name, values in engine.state_values(saved).items():
        assert engine.state_values(early)[name].tobytes() == values.tobytes(), name
    # A copy keeps the fault, and a state with it has no host form.
    assert early.copy().wake_fault and not saved.wake_fault
    with pytest.raises(RuntimeError, match="fault of the wake"):
        engine.host_state(early)
    # The engine goes on with another state.
    assert isinstance(engine.step(saved, nu, angles), DeviceStepOutput)


# The free wake (design 19.31, test 8).

@pytest.mark.gpu
@pytest.mark.parametrize("name", FREE_RUNS)
def test_a_free_march_on_the_device_is_in_the_run_band_of_the_reference(gpu, name):
    # Rule 9 (design 19.31, amendment 1): `"boat free stop and go"` is a plain member.
    check_run_band(name)


LONE_SETTINGS = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=3.0,
                             density_kgm3=1025.0, wake_core=1.0, free_wake_m=0.0)
"""The settings of the lone wing of the test of the default against None."""


@pytest.mark.gpu
def test_a_lone_wing_with_the_default_is_bit_equal_to_none_on_the_device(gpu):
    # Amendment 1, A3: a lone wing with a straight trailing edge has no free node on a step
    # with `nu[0] <= 0`: forward, stop (0 and -0.0) and short reverse give the bits of None.
    # The test passes because the reverse is short (3 steps at -1 m/s: 15 mm, under the about
    # 36 mm that the first forward step takes back). It does not show the bits of None after
    # a longer reverse: wake nodes ahead of the trailing edge are free by rule 3 (ruling A2).
    _, lay = plate(6.0, 0.1, 4, 8)
    forward = np.array([6.0, 0.0, 0.3, 0.0, 0.0, 0.0])
    stop, minus_zero, reverse = forward.copy(), forward.copy(), forward.copy()
    stop[0], minus_zero[0], reverse[0] = 0.0, -0.0, -1.0
    nus = np.array([forward] * 5 + [stop] * 2 + [minus_zero] + [reverse] * 3 + [forward] * 4)
    marches, values = [], []
    for free_wake_m in (0.0, None):
        engine = DeviceEngine(lay, dataclasses.replace(LONE_SETTINGS, free_wake_m=free_wake_m),
                              5.9, 6.0, gpu,
                              straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))
        marches.append(engine.march(nus, [{}] * len(nus)))
        values.append(engine.state_values(marches[-1].state))
    default, none = marches
    assert default.part_wrench.tobytes() == none.part_wrench.tobytes()
    for key in ("wake_corners", "lead"):
        assert values[0][key].tobytes() == values[1][key].tobytes(), key


@pytest.mark.gpu
@pytest.mark.parametrize("name", FREE_RUNS)
def test_a_free_march_on_the_device_has_the_steps_and_the_health_of_the_reference(gpu, name):
    check_steps_and_health(name)


MOVE_M = 1e-3
"""Test of the move: the free wake moves one wake corner at least by more than this."""
WAKE_TOLERANCE_M = 1e-4
"""Test of the move: the device wake corners against those of the reference."""


@pytest.mark.gpu
def test_the_free_wake_moves_the_wake_on_the_device(gpu):
    # `"boat free"` against the device march of the same motion with no free wake, and against
    # the reference march of the run. The row count can differ by one row (the cut in fp32,
    # carried item 12).
    name = "boat free"
    run = RUNS[name]
    arrays = march_arrays(run)
    fixed = engine_of("boat", dataclasses.replace(settings_of(run), free_wake_m=None)).march(
        arrays.nu, arrays.angles, run.gust, arrays.shift).fields.wake_corners
    free = device_run(name).fields.wake_corners
    reference = reference_run(name).wake_corners
    strips = len(craft("boat")[2].te_ring)
    rings = min(len(free), len(fixed))
    assert rings > 0
    assert np.abs(free[:rings] - fixed[:rings]).max() > MOVE_M
    assert abs(len(free) - len(reference)) <= strips
    rings = min(len(free), len(reference))
    assert np.abs(free[:rings] - reference[:rings]).max() <= WAKE_TOLERANCE_M


def joined(lay: Layout, values: dict[str, NDArray]) -> None:
    """The rings of the live rows of a device state are joined, bit for bit: in each row, the
    corners of the strip sides of one node line (`Layout.strip_line`); corners 3 and 2 of row k
    and corners 0 and 1 of row k + 1; corners 0 and 1 of row 0 and the start corners."""
    strips = len(lay.te_ring)
    live = int(values["wake_live"][0])
    assert live >= 2
    bits = np.ascontiguousarray(values["wake_corners"], dtype=np.float32).view(np.uint32)
    rows = bits.reshape(-1, strips, 4, 3)[:live]
    lead = np.ascontiguousarray(values["lead"], dtype=np.float32).view(np.uint32)
    line = np.asarray(lay.strip_line)
    for number in np.unique(line):
        strip, side = np.nonzero(line == number)
        if len(strip) < 2:
            continue
        # The leading nodes (corners 0 and 1) and the trailing nodes (corners 3 and 2).
        leading = rows[:, strip, side]
        trailing = rows[:, strip, 3 - side]
        assert np.all(leading == leading[:, :1]), number
        assert np.all(trailing == trailing[:, :1]), number
    assert np.array_equal(rows[:-1, :, 3], rows[1:, :, 0])
    assert np.array_equal(rows[:-1, :, 2], rows[1:, :, 1])
    assert np.array_equal(rows[0, :, :2], lead)


@pytest.mark.gpu
def test_the_rings_stay_joined_on_the_device(gpu):
    out = device_run("boat free all")
    lay = craft("boat")[2]
    engine = engine_of("boat", settings_of(RUNS["boat free all"]))
    joined(lay, engine.state_values(out.state))
    # A T shape with a cambered foil, each node free, 20 steps.
    run = Run("t_ahead_4412", 20, TEE_MOTION, free_wake_m=math.inf)
    arrays = march_arrays(run)
    engine = engine_of(run.craft, settings_of(run))
    out = engine.march(arrays.nu, arrays.angles, None, arrays.shift)
    assert len(out.time_s) == run.steps
    joined(craft(run.craft)[2], engine.state_values(out.state))


def test_the_text_of_a_wake_fault_is_that_of_the_reference():
    settings = craft("boat")[3]
    lines = step_health(settings, 120, forward=True, no_wake=False, no_wake_said=False,
                        wake_full=False, sign_flag=False, residual=1e-7, fault=3)
    assert faults(lines) == not_a_number("the wake")


@pytest.mark.gpu
def test_with_none_no_array_of_the_free_wake_is_made(gpu):
    _, _, _, settings = craft("boat")
    assert settings.free_wake_m is None
    assert engine_of("boat", settings)._free is None
    assert free_boat_engine()._free is not None
