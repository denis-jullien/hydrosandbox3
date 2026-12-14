# tests/solver/device/test_captive.py
"""A captive case on the device (task 8 of plan 2026-11-24-stage2b-warp-engine; design 19.27,
decision 11): the twin of `sim.simulator.captive_solve`, with the straight wake in the matrix and
the stored steady inverse as the preconditioner of the solve.

The cases (`CAPTIVE`): the captive cases of the proof probe of design 19.25, the hard case of the
design (a leeway of 10 degrees, each joint at 15 degrees) on the boat and on the MiniPOC, and the
five T shapes. The reference is `captive_solve` with the settings of `cases.craft`.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import pytest
import warp as wp
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.case.cases import BODY_VELOCITIES
from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.handles import Signal
from hydrosandbox.health import texts
from hydrosandbox.sim.simulator import (
    STRAIGHT_WAKE_SPANS,
    CaptiveSolve,
    captive_solve,
    largest_span_m,
)
from hydrosandbox.solver.device import captive
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.captive import launch_steady_matrix, launch_steady_right
from hydrosandbox.solver.device.compare import KERNEL_BAND, RESIDUAL_BAND, RUN_BAND, band_error
from hydrosandbox.solver.device.geometry import (
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.device.junction import launch_patch, patch_form, patch_tables, step_patch
from hydrosandbox.solver.device.lift import no_lift
from hydrosandbox.solver.device.solve import steady_inverse
from hydrosandbox.solver.device.step import (
    PATCH_SIGN_LINE,
    RESIDUAL_LINE,
    DeviceCaptive,
    DeviceEngine,
)
from hydrosandbox.solver.device.wake import launch_straight_wake, wake_buffer
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import add_patch, assemble, ring_velocity
from hydrosandbox.solver.reference.step import (
    CAPTIVE_SOLVES,
    FlowSettings,
    onset_of_body,
    straight_step_wake,
)

from .cases import CRAFT, craft, form_values, motion
from .runs import INCIDENCE, TEE_MOTION, engine_of

FL = hs.flight
LEEWAY = math.radians(10.0)
JOINT = math.radians(15.0)
MINIPOC_SURGE = 8.0 * math.cos(INCIDENCE)
MINIPOC_HEAVE = 8.0 * math.sin(INCIDENCE)

Angles = Callable[[Any, Layout], dict[Signal, float]]


def no_angles(vessel: Any, lay: Layout) -> dict[Signal, float]:
    return {}


def each_joint(vessel: Any, lay: Layout) -> dict[Signal, float]:
    """Each joint of the craft at 15 degrees."""
    return {signal: JOINT for signal in lay.joint_signals}


@dataclass(frozen=True)
class Captive:
    """A captive case: the craft, the body velocities (the quantities of `hs.flight`) and the
    angles (`angles(vessel, layout)`)."""

    craft: str
    motion: Mapping[Any, float]
    angles: Angles = no_angles


CAPTIVE: dict[str, Captive] = {
    # The captive cases of `~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/proof.py`.
    "boat sway flap": Captive("boat", {FL.surge: 6.0, FL.sway: 0.5, FL.heave: 0.2},
                              lambda v, lay: {v.thing("flap_port", hs.Flap).angle: 0.05,
                                              v.thing("rake", hs.Joint).angle: 0.02}),
    "boat pitch rate": Captive("boat", {FL.surge: 6.0, FL.pitch_rate: 0.1}),
    # The hard case of design 19.27 (the captive band).
    "boat leeway 10 deg joints 15 deg": Captive(
        "boat", {FL.surge: 6.0, FL.sway: 6.0 * math.tan(LEEWAY)}, each_joint),
    "minipoc": Captive("minipoc", {FL.surge: MINIPOC_SURGE, FL.heave: MINIPOC_HEAVE}),
    "minipoc leeway 10 deg joints 15 deg": Captive(
        "minipoc", {FL.surge: MINIPOC_SURGE, FL.sway: MINIPOC_SURGE * math.tan(LEEWAY),
                    FL.heave: MINIPOC_HEAVE}, each_joint),
    **{name: Captive(name, TEE_MOTION) for name in CRAFT if name.startswith("t_")},
}

FAR: dict[str, Captive] = {
    # Wake directions far from a straight run (ruling P19): 5 iterations with the stored inverse
    # of a straight run do not hold the residual band; the captive solve runs them again.
    "boat beam flow": Captive("boat", {FL.sway: 6.0}),
    "minipoc beam flow": Captive("minipoc", {FL.sway: 6.0}),
    "minipoc pure heave": Captive("minipoc", {FL.heave: 1.0}),
}
REVERSE = Captive("boat", {FL.surge: -6.0})
"""A flow from behind: the solve does not converge (ruling P20, a known limit; measured up to 8
runs of 5 iterations, `controller/captive_restart.log`). Ruling P25 gives the limit of the
simulator: a flow more than about 90 degrees from the straight run of a part, with its joint
angle counted with its sign, is solved by neither engine; `hs.Captive` refuses a surge of 0 or
less, so this case is of the engine only."""
ALL = {**CAPTIVE, **FAR}


def nu_of(case: Captive) -> NDArray[np.float64]:
    """The body velocities (6,) of `case`, as `Simulator.captive` makes them."""
    return np.array([float(case.motion.get(quantity, 0.0)) for quantity in BODY_VELOCITIES])


def angles_of(case: Captive) -> dict[Signal, float]:
    vessel, _, lay, _ = craft(case.craft)
    return case.angles(vessel, lay)


def straight_wake_m(lay: Layout) -> float:
    """The length of the straight wake of `Simulator.captive`."""
    return STRAIGHT_WAKE_SPANS * largest_span_m(lay)


@functools.cache
def reference_of(name: str) -> CaptiveSolve:
    """`captive_solve` of `CAPTIVE[name]` with the settings of `cases.craft` (one time)."""
    case = ALL[name]
    _, mesh, lay, settings = craft(case.craft)
    config = dataclasses.replace(mesh.solve, density_kgm3=settings.density_kgm3,
                                 wake_core=settings.wake_core)
    return captive_solve(lay, config, nu_of(case), angles_of(case), largest_span_m(lay))


def engine_for(name: str) -> DeviceEngine:
    """The engine of the craft of `CAPTIVE[name]` (`runs.engine_of`, kept for the session)."""
    craft_name = ALL[name].craft
    return engine_of(craft_name, craft(craft_name)[3])


@functools.cache
def device_of(name: str) -> DeviceCaptive:
    """`DeviceEngine.captive` of `ALL[name]` (one time)."""
    case = ALL[name]
    return engine_for(name).captive(nu_of(case), angles_of(case))


def steady_system(lay: Layout, settings: FlowSettings, nu: NDArray[np.float64],
                  angles: Mapping[Signal, float]) -> tuple[NDArray[np.float64],
                                                          NDArray[np.float64]]:
    """The matrix (R, R) and the right side (R,) of `kernels.solve_steady` as `captive_solve`
    calls it (the function solves them and keeps neither): the bound rings, the straight wake
    columns added to the columns of the trailing-edge rings, the patch; `-onset .
    normals_kinematic`."""
    geometry = lay.geometry(angles)
    junction = junction_wake(lay, geometry)
    wake = straight_step_wake(lay, geometry, junction, nu, straight_wake_m(lay),
                              settings.wake_core)
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    velocity = ring_velocity(geometry.collocation, wake.corners, core_m=wake.core_m,
                             point_part=None if wake.core_m is None else lay.ring_part,
                             ring_part=wake.part)
    np.add.at(matrix.T, lay.te_ring, np.einsum("ksx,kx->ks", velocity, geometry.normals).T)
    add_patch(matrix, geometry, lay.te_ring, wake, point_part=lay.ring_part)
    right = -np.sum(onset_of_body(nu, geometry.collocation) * geometry.normals_kinematic, axis=1)
    return matrix, right


def has_no_area(corners: NDArray[np.float64]) -> NDArray[np.bool_]:
    """(P,) True for each triangle whose two path corners are the same point, bit for bit."""
    return (np.all(corners[:, 2] == corners[:, 0], axis=-1)
            | np.all(corners[:, 2] == corners[:, 1], axis=-1))


# The steady inverse and the patch of the captive geometry (host, fp64, no GPU).

@pytest.mark.parametrize("name", CRAFT)
def test_the_steady_inverse_is_that_of_the_steady_matrix_of_a_straight_run(name):
    # Decision 11: the direction of the wake sets the matrix, not the speed (the matrices at 1
    # and 6 m/s straight ahead are the same, bit for bit).
    _, _, lay, settings = craft(name)
    straight = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    matrix, _ = steady_system(lay, settings, straight, {})
    faster, _ = steady_system(lay, settings, 6.0 * straight, {})
    assert np.array_equal(matrix, faster)
    inverse = steady_inverse(lay, settings, straight_wake_m(lay))
    assert np.abs(inverse @ matrix - np.eye(len(matrix))).max() < 1e-10


@pytest.mark.parametrize("name", CAPTIVE)
def test_the_oracle_of_the_steady_system_gives_the_circulation_of_captive_solve(name):
    case = CAPTIVE[name]
    _, _, lay, settings = craft(case.craft)
    matrix, right = steady_system(lay, settings, nu_of(case), angles_of(case))
    assert np.array_equal(np.linalg.solve(matrix, right), reference_of(name).gamma)


def captive_angle_states(lay: Layout, count: int, seed: int):
    """The angles at rest, each joint at +15 and at -15 degrees, and `count` random states with
    each joint and flap angle in +-20 degrees."""
    rng = np.random.default_rng(seed)
    signals = (*lay.joint_signals, *lay.flap_signals)
    yield {}
    yield {signal: JOINT for signal in lay.joint_signals}
    yield {signal: -JOINT for signal in lay.joint_signals}
    for _ in range(count):
        yield {signal: float(rng.uniform(-1.0, 1.0) * np.deg2rad(20.0)) for signal in signals}


@pytest.mark.parametrize("name", CRAFT)
def test_the_form_holds_the_patch_of_the_captive_geometry(name):
    # The captive geometry has the aft corners of the layout (no rule D): the rule of the device
    # kernels (`cases.form_values`, fp64) gives the patch of `junction_wake` at each state: no
    # gap with the other sign, the start corners bit for bit, the form triangles with an area
    # are the reference triangles, the weights that are not 0 are the reference weights.
    lay, tables = craft(name)[2], patch_tables(craft(name)[2])
    angle_sets = list(captive_angle_states(lay, 100, seed=11))
    angle_sets += [angles_of(case) for case in CAPTIVE.values() if case.craft == name]
    for angles in angle_sets:
        geometry = lay.geometry(angles)
        reference = junction_wake(lay, geometry)
        found = form_values(lay, tables, geometry)
        state = f"angles {angles}"
        assert not found.flipped, state
        assert np.array_equal(found.lead, reference.lead), state
        area = ~has_no_area(found.corners)
        assert np.array_equal(found.corners[area], reference.patch_corners), state
        assert np.array_equal(tables.tri_strip[area], reference.patch_strip), state
        assert np.array_equal(np.where(tables.tri_side[area] == 1, 1, 3),
                              reference.patch_edge), state
        weighted = found.weights != 0.0
        assert np.array_equal(tables.seg_index[weighted], reference.seg_index), state
        assert np.array_equal(tables.seg_strip[weighted], reference.seg_strip), state
        assert np.allclose(found.weights[weighted], reference.seg_weight, rtol=0.0,
                           atol=1e-12), state


# The device.

@dataclass(frozen=True, eq=False)
class SteadyRun:
    """The phases of a captive case on the device before the solve: the geometry with the aft
    corners of the layout, the patch, the straight wake, the steady matrix and the right side
    (host copies, fp64), and the sign flag of the patch."""

    corners: NDArray[np.float64]
    aft: NDArray[np.float64]
    te_nodes: NDArray[np.float64]
    matrix: NDArray[np.float64]
    right: NDArray[np.float64]
    sign_flag: int


def steady_run(gpu: Any, name: str) -> SteadyRun:
    case = CAPTIVE[name]
    _, _, lay, settings = craft(case.craft)
    dl = device_layout(lay, gpu)
    inputs = step_inputs(dl, gpu)
    write_inputs(inputs, lay, nu_of(case), angles_of(case), {}, settings, 0.0, True,
                 layout_aft=True)
    geometry = step_geometry(dl, gpu)
    launch_geometry(dl, inputs, geometry, gpu)
    form = patch_form(lay, gpu)
    patch = step_patch(dl, form, gpu)
    launch_patch(dl, form, geometry, settings.wake_core, patch, gpu)
    wake = wake_buffer(dl, 1, gpu)
    launch_straight_wake(dl, patch.lead, inputs.nu, straight_wake_m(lay), settings.wake_core,
                         wake, gpu)
    matrix = wp.zeros((dl.rings, dl.rings), dtype=wp.float32, device=gpu)
    right = wp.zeros(dl.rings, dtype=wp.float32, device=gpu)
    launch_steady_matrix(dl, form, geometry, patch, wake, matrix, gpu)
    launch_steady_right(dl, geometry, no_lift(dl, geometry, gpu), right, gpu)

    def host(array: Any) -> NDArray[np.float64]:
        return array.numpy().astype(np.float64)

    return SteadyRun(corners=host(geometry.corners), aft=host(geometry.aft),
                     te_nodes=host(geometry.te_nodes), matrix=host(matrix), right=host(right),
                     sign_flag=int(patch.sign_flag.numpy()[0]))


@pytest.mark.gpu
@pytest.mark.parametrize("name", CAPTIVE)
def test_the_steady_matrix_is_the_twin_of_solve_steady(gpu, name):
    case = CAPTIVE[name]
    _, _, lay, settings = craft(case.craft)
    matrix, right = steady_system(lay, settings, nu_of(case), angles_of(case))
    run = steady_run(gpu, name)
    assert band_error(run.matrix, matrix) <= KERNEL_BAND
    assert band_error(run.right, right) <= KERNEL_BAND
    # The patch of the captive geometry has the sign of the form on each line.
    assert run.sign_flag == 0


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat leeway 10 deg joints 15 deg",
                                  "minipoc leeway 10 deg joints 15 deg", "t_ahead_4412"])
def test_the_captive_geometry_has_the_aft_corners_of_the_layout(gpu, name):
    # The switch of `StepInputs.scalars`: the trailing-edge rings keep the corners of
    # `Layout.geometry`, and the aft corners of the step are those corners, bit for bit.
    case = CAPTIVE[name]
    _, _, lay, _ = craft(case.craft)
    reference = lay.geometry(angles_of(case))
    run = steady_run(gpu, name)
    assert band_error(run.corners, reference.corners) <= KERNEL_BAND
    assert band_error(run.te_nodes, reference.te_nodes) <= KERNEL_BAND
    assert np.array_equal(run.aft, run.corners[lay.te_ring][:, [3, 2]])


def captive_errors(name: str) -> tuple[float, float]:
    """The largest force and moment difference of the parts over the largest part force and
    moment magnitude of the reference."""
    reference, device = reference_of(name).loads.part_wrench, device_of(name).part_wrench
    force = np.abs(device[:, :3] - reference[:, :3]).max()
    moment = np.abs(device[:, 3:] - reference[:, 3:]).max()
    return (float(force) / float(np.linalg.norm(reference[:, :3], axis=1).max()),
            float(moment) / float(np.linalg.norm(reference[:, 3:], axis=1).max()))


@pytest.mark.gpu
@pytest.mark.parametrize("name", CAPTIVE)
def test_a_captive_case_is_in_the_run_band_of_the_reference(gpu, name):
    reference, device = reference_of(name), device_of(name)
    force, moment = captive_errors(name)
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment
    assert device.residual <= RESIDUAL_BAND, device.residual
    assert band_error(device.fields.gamma, reference.gamma) <= KERNEL_BAND
    # No residual line and no patch-sign line (the packed sign flag is 0; ruling P18), one run
    # of the solve.
    assert device.health_lines == ()
    assert device.solve_runs == 1


@pytest.mark.gpu
@pytest.mark.parametrize("name", FAR)
def test_a_captive_case_far_from_a_straight_run_repeats_the_solve(gpu, name):
    # Ruling P19: the solve runs again from its last circulation until the residual is in the
    # band; the result is in the run band of the reference.
    reference, device = reference_of(name), device_of(name)
    force, moment = captive_errors(name)
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment
    assert device.residual <= RESIDUAL_BAND, device.residual
    assert band_error(device.fields.gamma, reference.gamma) <= KERNEL_BAND
    assert device.health_lines == ()
    assert 1 < device.solve_runs <= CAPTIVE_SOLVES


@pytest.mark.gpu
def test_a_flow_from_behind_gives_the_residual_line_after_the_last_run(gpu):
    # Rulings P20 and P25: a flow from behind does not converge (`REVERSE`). The call returns
    # after `CAPTIVE_SOLVES` runs with the residual line (its loads are not asserted).
    out = engine_of("boat", craft("boat")[3]).captive(nu_of(REVERSE), {})
    assert out.solve_runs == CAPTIVE_SOLVES
    assert not out.residual <= RESIDUAL_BAND
    assert texts(out.health_lines, steps=False) == (RESIDUAL_LINE.format(value=out.residual),)


@pytest.mark.gpu
def test_a_patch_sign_flag_gives_the_patch_sign_line(gpu, monkeypatch):
    # Ruling P18. The flag cannot be reached on the seven craft (the fp64 checks above), so a
    # test-only wrapper of `launch_patch` sets the device flag after each patch launch of an
    # engine with no graph: the packed flag goes to the health of the captive result. The
    # result of the session engine comes first: that engine records its captive graphs when it
    # is built, and a graph recorded with the wrapper sets the flag in each later test.
    name = "boat sway flap"
    expected = device_of(name)
    original = captive.launch_patch

    def flagged(dl, form, geometry, wake_core, out, device):
        original(dl, form, geometry, wake_core, out, device)
        out.sign_flag.fill_(1)

    monkeypatch.setattr(captive, "launch_patch", flagged)
    case = CAPTIVE[name]
    _, mesh, lay, settings = craft("boat")
    plan = mesh.solve
    engine = DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms, gpu,
                          straight_wake_m=straight_wake_m(lay), graph=False)
    out = engine.captive(nu_of(case), angles_of(case))
    assert texts(out.health_lines, steps=False) == (PATCH_SIGN_LINE,)
    assert np.array_equal(out.part_wrench, expected.part_wrench)


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat sway flap", "minipoc leeway 10 deg joints 15 deg",
                                  "t_ahead_flat", "t_behind_4412", "t_equal"])
def test_the_fields_of_a_captive_case_are_those_of_the_reference(gpu, name):
    # The fields of `Simulator.captive`: the ring corners of the captive geometry, the
    # circulation, the straight wake (one ring for each strip, with the circulation of its
    # trailing-edge ring) and the patch triangles that have an area with their circulation.
    reference, fields = reference_of(name), device_of(name).fields
    lay = craft(CAPTIVE[name].craft)[2]
    assert band_error(fields.corners, reference.geometry.corners) <= KERNEL_BAND
    assert band_error(fields.gamma, reference.gamma) <= KERNEL_BAND
    assert fields.wake_corners.shape == reference.wake.corners.shape == (len(lay.te_ring), 4, 3)
    assert band_error(fields.wake_corners, reference.wake.corners) <= KERNEL_BAND
    assert band_error(fields.wake_gamma, reference.gamma[lay.te_ring]) <= KERNEL_BAND
    junction = reference.junction
    assert fields.patch_corners.shape == junction.patch_corners.shape
    if len(junction.patch_strip):
        assert band_error(fields.patch_corners, junction.patch_corners) <= KERNEL_BAND
        expected = reference.gamma[lay.te_ring[junction.patch_strip]]
        assert np.abs(fields.patch_gamma - expected).max() <= (
            KERNEL_BAND * np.abs(reference.gamma).max())


def same_captive(found: DeviceCaptive, expected: DeviceCaptive) -> None:
    assert np.array_equal(found.part_wrench, expected.part_wrench)
    assert np.array_equal(found.strip_force_n, expected.strip_force_n)
    assert found.residual == expected.residual
    assert found.health_lines == expected.health_lines
    for field in dataclasses.fields(found.fields):
        assert np.array_equal(getattr(found.fields, field.name),
                              getattr(expected.fields, field.name)), field.name


@pytest.mark.gpu
def test_two_captive_solves_give_the_same_bits(gpu):
    name = "minipoc leeway 10 deg joints 15 deg"
    case = CAPTIVE[name]
    engine = engine_for(name)
    first = engine.captive(nu_of(case), angles_of(case))
    other = CAPTIVE["minipoc"]
    engine.captive(nu_of(other), angles_of(other))
    same_captive(engine.captive(nu_of(case), angles_of(case)), first)


@pytest.mark.gpu
def test_the_captive_graph_gives_the_bits_of_the_launches_with_no_graph(gpu):
    name = "boat leeway 10 deg joints 15 deg"
    case = CAPTIVE[name]
    _, mesh, lay, settings = craft("boat")
    plan = mesh.solve
    no_graph = DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms, gpu,
                            straight_wake_m=straight_wake_m(lay), graph=False)
    same_captive(no_graph.captive(nu_of(case), angles_of(case)), device_of(name))


def marched(engine: DeviceEngine, inputs, state) -> Any:
    return engine.march(np.array([nu for nu, _ in inputs]), [angles for _, angles in inputs],
                        state=state)


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat leeway 10 deg joints 15 deg", "boat beam flow"])
def test_a_captive_solve_does_not_change_a_march_in_progress(gpu, name):
    # The boat: 12 steps of the manoeuvre, a captive solve, 12 more steps; the second part, the
    # state and the fields are those of the same march with no captive solve, bit for bit. The
    # beam flow runs the solve more than one time (ruling P19).
    case = ALL[name]
    engine = engine_for(name)
    _, _, lay, settings = craft("boat")
    inputs = [motion(lay, n * settings.dt_s, False) for n in range(24)]
    clean = engine.new_state()
    marched(engine, inputs[:12], clean)
    expected = marched(engine, inputs[12:], clean)

    state = engine.new_state()
    marched(engine, inputs[:12], state)
    before = engine.state_values(state)
    out = engine.captive(nu_of(case), angles_of(case))
    assert out.health_lines == ()
    assert (out.solve_runs > 1) == (name in FAR)
    after = engine.state_values(state)
    for key in before:
        assert np.array_equal(after[key], before[key]), key
    found = marched(engine, inputs[12:], state)
    for field in ("time_s", "part_wrench", "strip_force_n", "residual"):
        assert np.array_equal(getattr(found, field), getattr(expected, field)), field
    assert found.health_lines == expected.health_lines
    for field in dataclasses.fields(found.fields):
        assert np.array_equal(getattr(found.fields, field.name),
                              getattr(expected.fields, field.name)), field.name
    final, other = engine.state_values(state), engine.state_values(clean)
    for key in final:
        assert np.array_equal(final[key], other[key]), key


@pytest.mark.gpu
def test_a_residual_that_is_not_a_number_gives_the_residual_line(gpu):
    # A rotation rate that is not a number: the right side, the circulation and the residual are
    # not numbers; the health has the residual line of the march (the form that holds NaN).
    engine = engine_for("boat pitch rate")
    out = engine.captive(np.array([6.0, 0.0, 0.0, 0.0, math.nan, 0.0]), {})
    assert math.isnan(out.residual)
    assert texts(out.health_lines, steps=False) == (RESIDUAL_LINE.format(value=math.nan),)


@pytest.mark.gpu
@pytest.mark.parametrize("nu", [[0.0, 0.0, 0.0, 0.1, 0.0, 0.0], [math.nan, 0.0, 0.0, 0.0, 0.0, 0.0],
                                [6.0, math.inf, 0.0, 0.0, 0.0, 0.0]])
def test_a_wake_direction_that_is_not_a_finite_nonzero_vector_is_refused(gpu, nu):
    # As `kernels.straight_wake` in `captive_solve`: the same error and the same text.
    _, mesh, lay, settings = craft("boat")
    config = dataclasses.replace(mesh.solve, wake_core=settings.wake_core)
    with pytest.raises(InvalidGeometry) as expected:
        captive_solve(lay, config, np.array(nu), {}, largest_span_m(lay))
    with pytest.raises(InvalidGeometry) as found:
        engine_for("boat pitch rate").captive(np.array(nu), {})
    assert str(found.value) == str(expected.value)


@pytest.mark.gpu
def test_a_body_velocity_that_is_not_six_values_is_refused(gpu):
    with pytest.raises(hs.InvalidDefinition, match=r"nu has the shape \(5,\), give \(6,\)"):
        engine_for("boat pitch rate").captive(np.zeros(5), {})
