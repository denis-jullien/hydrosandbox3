# tests/solver/device/test_drag.py
"""The section drag on the device (task 4 of plan 2026-11-27-force-balance; design 19.36, "The
section drag of a strip"): the twin of `reference.drag.section_drag` in the step graph and in
the captive path of `DeviceEngine`.

The reference is the fp64 engine of task 3 (`captive_solve` and `march` with
`FlowSettings.tables`). The settings with tables also have the lift tables (`FlowSettings.lift`,
part A of the lift corrections), as `Simulator` gives them: the two engines run the product path
(ruling R11 of plan 2026-12-08-lift-corrections). The band is `BAND` relative to the largest
value of each array. With no tables the step graph has the launches of today and the packed
output the size of today (with the strip moments of stage 3, Task 5)."""

from __future__ import annotations

import dataclasses
import functools
import math
from functools import partial
from pathlib import Path

import numpy as np
import pytest
import warp as wp

import hydrosandbox as hs
from hydrosandbox.case.cases import SineGust
from hydrosandbox.health import texts
from hydrosandbox.sim.engines import WarpEngine, gust_velocity
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, captive_solve, largest_span_m
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.captive import CAPTIVE_VALUES
from hydrosandbox.solver.device.step import (
    OUTPUT_VALUES,
    DeviceEngine,
    DeviceMarchOutput,
    DeviceStepFault,
    DeviceStepOutput,
)
from hydrosandbox.solver.drag_tables import StripDrag, strip_tables
from hydrosandbox.solver.lift_tables import strip_lift
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import FlowSettings

from .cases import craft, motion

TABLES = Path(__file__).parents[2] / "data" / "tables"
BAND = 2e-4
"""The largest difference of a drag array of the two engines, relative to the largest value of
the array of the reference: the fp32 of the circulation (a call of the plan
`2026-11-27-force-balance`)."""
STEPS = 50
SPEED_MS = 6.0
INCIDENCE_RAD = math.radians(2.0)
FLAP_RAD = math.radians(3.0)
RAKE_STEP_RAD = math.radians(0.1)

LAUNCHES_TODAY = (39, 30, 1, 16)
"""The launches of the boat with no free wake at commit d3647c2 (before the section drag on the
device): one march step, then the three captive launches (`first`, `again`, `last`); plus the
launch of the strip moments in `loads.launch_loads` (stage 3, Task 5; ruling W7: 87, 80, 53, 14
before); plus the launch of the flap moments in the march step (`loads.launch_flap_moments`, the
check value of the lattice, for a craft with a flap; the boat has two flaps; 88 before); plus
the launch `wake_lines` before each wake sum (lever K1 of design 2026-12-07-step-time: two in a
march step, one in `first` and one in `last`; 89, 81, 53, 15 before); then the solve in one
kernel (kernel joining task 1: 53 launches of a solve become 1; 91, 82, 53, 16 before). The
captive launches do not change with the tables. A count has `wp.launch` and `wp.launch_tiled`."""
DRAG_LAUNCHES = 2
"""The launches of `drag.launch_drag`: the strips, then the packed values and the sums."""
LIFT_LAUNCHES = 2
"""The launches of `lift.launch_lift_factors` (part A of the lift corrections): the strips, then
the rings. In a march step and in the first captive launch only."""


@functools.cache
def boat_settings() -> tuple[FlowSettings, FlowSettings]:
    """The settings of the boat of `cases.craft` with no tables, and with the tables of
    `tests/data/tables/boat` and their lift tables (`Solve.lift` "factors")."""
    vessel, mesh, lay, settings = craft("boat")
    viscous = dataclasses.replace(mesh.solve, tables=hs.read_section_tables(TABLES / "boat"),
                                  lift="factors")
    tables, _ = strip_tables(vessel, lay, viscous)
    lift, _ = strip_lift(vessel, lay, viscous, tables)
    assert lift is not None
    return settings, dataclasses.replace(settings, tables=tables, lift=lift)


def lattice_settings() -> FlowSettings:
    """The settings with the tables of the boat and no lift record (`Solve.lift="lattice"`)."""
    return dataclasses.replace(boat_settings()[1], lift=None)


def engine(settings: FlowSettings, graph: bool = True) -> DeviceEngine:
    _, mesh, lay, _ = craft("boat")
    plan = mesh.solve
    return DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms,
                        runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay), graph=graph)


@functools.cache
def tables_engine() -> DeviceEngine:
    return engine(boat_settings()[1])


@functools.cache
def plain_engine() -> DeviceEngine:
    return engine(boat_settings()[0])


@functools.cache
def lattice_engine() -> DeviceEngine:
    return engine(lattice_settings())


def present(drag: StripDrag | None) -> StripDrag:
    assert isinstance(drag, StripDrag)
    return drag


def worst(found: StripDrag, expected: StripDrag) -> dict[str, float]:
    """For each array: the largest difference over the largest value of the reference."""
    out = {}
    for name in StripDrag._fields:
        a = np.asarray(getattr(found, name))
        b = np.asarray(getattr(expected, name))
        assert a.shape == b.shape, name
        scale = float(np.abs(b).max())
        assert scale > 0.0, name
        out[name] = float(np.abs(a - b).max()) / scale
    return out


def check_close(found: StripDrag | None, expected: StripDrag | None) -> None:
    differences = worst(present(found), present(expected))
    assert all(value <= BAND for value in differences.values()), differences


def nu_at_incidence() -> np.ndarray:
    return np.array([SPEED_MS * math.cos(INCIDENCE_RAD), 0.0, SPEED_MS * math.sin(INCIDENCE_RAD),
                     0.0, 0.0, 0.0])


def reference_captive(nu, angles) -> StripDrag:
    _, mesh, lay, _ = craft("boat")
    settings = boat_settings()[1]
    config = dataclasses.replace(mesh.solve, density_kgm3=settings.density_kgm3,
                                 wake_core=settings.wake_core)
    solved = captive_solve(lay, config, nu, angles, largest_span_m(lay), tables=settings.tables,
                           lift=settings.lift)
    return present(solved.drag)


def both_marches(nu, angles, gust: SineGust | None = None
                 ) -> tuple[DeviceMarchOutput, StripDrag, np.ndarray]:
    """The march of `nu` and `angles` on the two engines with the tables, with the gust `gust`
    and the body origin at the origin of the water axes at each step; the third value is the
    moment of the section drag of each strip of the reference (`MarchOutput`)."""
    _, _, lay, _ = craft("boat")
    settings = boat_settings()[1]
    shift = np.zeros((len(nu), 3))
    water = None if gust is None else partial(gust_velocity, gust.velocity_ms, shift,
                                                settings.dt_s)
    reference = march(lay, MarchInput(nu, tuple(angles), water), settings)
    device = tables_engine().march(nu, list(angles), gust, shift)
    assert len(device.time_s) == len(reference.time_s) == len(nu)
    assert reference.strip_drag_moment_nm is not None
    return device, present(reference.drag), reference.strip_drag_moment_nm


@pytest.mark.gpu
def test_the_two_engines_give_the_same_section_drag(gpu):
    nu = nu_at_incidence()
    captive = tables_engine().captive(nu, {})
    check_close(captive.drag, reference_captive(nu, {}))
    # A craft that goes forward has a drag toward -x.
    assert present(captive.drag).part_wrench[:, 0].sum() < 0.0
    device, reference, _ = both_marches(np.tile(nu, (STEPS, 1)), [{}] * STEPS)
    drag = present(device.drag)
    strips, parts = len(craft("boat")[2].te_ring), len(craft("boat")[2].part_names)
    assert drag.strip_drag_n.shape == (STEPS, strips, 3)
    assert drag.part_wrench.shape == (STEPS, parts, 6)
    assert drag.strip_cl.shape == drag.strip_speed_ms.shape == (STEPS, strips)
    check_close(drag, reference)
    assert drag.part_wrench[-1, :, 0].sum() < 0.0


@pytest.mark.gpu
def test_the_same_with_a_turning_joint_and_a_flap(gpu):
    p = craft("boat")[0]
    nu = nu_at_incidence()
    held = {p.thing("flap_port", hs.Flap).angle: FLAP_RAD, p.thing("rake", hs.Joint).angle: 10 * RAKE_STEP_RAD}
    check_close(tables_engine().captive(nu, held).drag, reference_captive(nu, held))
    angles = [{p.thing("flap_port", hs.Flap).angle: FLAP_RAD, p.thing("rake", hs.Joint).angle: n * RAKE_STEP_RAD}
              for n in range(STEPS)]
    device, reference, _ = both_marches(np.tile(nu, (STEPS, 1)), angles)
    check_close(device.drag, reference)


GUST = SineGust(amplitude_ms=(0.2, -0.1, 0.4), wavelength_m=1.7, along=(1.0, 0.4, -0.2),
                phase_rad=0.9)


@pytest.mark.gpu
def test_the_same_in_the_manoeuvre_of_the_device_tests_with_a_gust(gpu):
    # Not in the brief: the motion law of `cases.motion` (surge, sway, heave, pitch and yaw
    # rates, each joint and each flap in motion) with a gust, 40 steps.
    _, _, lay, settings = craft("boat")
    inputs = [motion(lay, n * settings.dt_s, False) for n in range(40)]
    device, reference, moment = both_marches(np.array([value[0] for value in inputs]),
                                             [value[1] for value in inputs], GUST)
    check_close(device.drag, reference)
    # The moment of the section drag of each strip (stage 3, Task 5), with the strip points
    # moved by the joints: in the band of the drag arrays.
    found = device.strip_drag_moment_nm
    assert found is not None and found.shape == moment.shape
    assert float(np.abs(found - moment).max()) <= BAND * float(np.abs(moment).max())


def count_launches(run) -> int:
    """The launches of `run`: `wp.launch` and `wp.launch_tiled`."""
    real, real_tiled = wp.launch, wp.launch_tiled
    count = [0]

    def counted(*args, **kwargs):
        count[0] += 1
        return real(*args, **kwargs)

    def counted_tiled(*args, **kwargs):
        count[0] += 1
        return real_tiled(*args, **kwargs)

    wp.launch, wp.launch_tiled = counted, counted_tiled
    try:
        run()
    finally:
        wp.launch, wp.launch_tiled = real, real_tiled
    return count[0]


def launches(settings: FlowSettings) -> tuple[int, ...]:
    """The launches of one march step and of the three captive launches, with no graph."""
    plain = engine(settings, graph=False)
    matrix, first, again, last = plain._captive_launches()
    assert matrix is None  # the matrix launch is there only with the cut
    return tuple(count_launches(run) for run in (plain._launch, first, again, last))


NO_FLAP_LAUNCHES = 34
"""The launches of one march step of the T shape `t_equal` (no flap, no tables, no free wake),
measured on the tree before the check value of the lattice (commit d6278ce) and after it: the
same count (84). Then 86: the launch `wake_lines` before each of the two wake sums (lever K1 of
design 2026-12-07-step-time). Then 34: the solve in one kernel (kernel joining task 1, 53
launches become 1)."""


@pytest.mark.gpu
def test_a_craft_with_no_flap_has_no_flap_launch_and_no_flap_value(gpu):
    # The check value of the lattice adds a launch and F values to a march step only for a
    # craft with a flap.
    def kernels_of(name: str) -> tuple[list[str], DeviceEngine, int]:
        _, mesh, lay, settings = craft(name)
        plan = mesh.solve
        found = DeviceEngine(lay, settings, plan.speed_range_ms[0], plan.reference_speed_ms, gpu,
                             straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay),
                             graph=False)
        keys: list[str] = []
        real, real_tiled = wp.launch, wp.launch_tiled

        def counted(kernel, *args, **kwargs):
            keys.append(kernel.key)
            return real(kernel, *args, **kwargs)

        def counted_tiled(kernel, *args, **kwargs):
            keys.append(kernel.key)
            return real_tiled(kernel, *args, **kwargs)

        wp.launch, wp.launch_tiled = counted, counted_tiled
        try:
            found._launch()
        finally:
            wp.launch, wp.launch_tiled = real, real_tiled
        return keys, found, len(lay.part_names) * 6 + len(lay.te_ring) * 6

    keys, plain, values = kernels_of("t_equal")
    assert len(keys) == NO_FLAP_LAUNCHES
    assert "flap_moments" not in keys
    assert plain._out.shape[0] == values + OUTPUT_VALUES
    keys, flapped, values = kernels_of("boat")
    assert keys.count("flap_moments") == 1
    assert flapped._out.shape[0] == values + 2 + OUTPUT_VALUES

@pytest.mark.gpu
def test_no_tables_keeps_the_output_of_today(gpu):
    # The tables with no lift record (`Solve.lift="lattice"`): the lattice outputs are those of
    # no tables, bit for bit (the right side of part A with `lift.no_lift`).
    none, with_tables = boat_settings()
    _, _, lay, _ = craft("boat")
    parts, strips = len(lay.part_names), len(lay.te_ring)
    plain, tabled = plain_engine(), lattice_engine()
    # The packed outputs: the size of today with None (the strip forces and, from stage 3, Task
    # 5, the strip moments: `strips * 6`; `strips * 3` before); the drag values (with the
    # moments of the strips last: `+ strips * 3`) before the flags. The packed output of a
    # march step also has the moment of each flap just before the flags (the check value of the
    # lattice: `+ flaps`); that of a captive case does not.
    flaps = len(lay.flap_signals)
    assert flaps == 2
    assert plain._out.shape[0] == parts * 6 + strips * 6 + flaps + OUTPUT_VALUES
    assert plain._captive.out.shape[0] == parts * 6 + strips * 6 + CAPTIVE_VALUES
    drag_values = strips * 3 + parts * 6 + 2 * strips + strips * 3
    assert tabled._out.shape[0] == plain._out.shape[0] + drag_values
    assert tabled._captive.out.shape[0] == plain._captive.out.shape[0] + drag_values
    # No launch more with None.
    assert launches(none) == LAUNCHES_TODAY
    first, again, last = LAUNCHES_TODAY[1:]
    assert launches(lattice_settings()) == (LAUNCHES_TODAY[0] + DRAG_LAUNCHES,
                                            first + DRAG_LAUNCHES, again, last + DRAG_LAUNCHES)
    assert launches(with_tables) == (LAUNCHES_TODAY[0] + DRAG_LAUNCHES + LIFT_LAUNCHES,
                                     first + DRAG_LAUNCHES + LIFT_LAUNCHES, again,
                                     last + DRAG_LAUNCHES)
    # The lattice outputs of the two engines are the same bits; None gives no drag.
    inputs = [motion(lay, n * none.dt_s, n in range(12, 15)) for n in range(30)]
    nu = np.array([value[0] for value in inputs])
    angles = [value[1] for value in inputs]
    a, b = plain.march(nu, angles), tabled.march(nu, angles)
    assert a.drag is None
    assert present(b.drag).strip_cl.shape == (30, strips)
    for name in ("time_s", "part_wrench", "strip_force_n", "residual", "strip_moment_nm"):
        assert getattr(a, name).tobytes() == getattr(b, name).tobytes(), name
    assert a.strip_drag_moment_nm is None and b.strip_drag_moment_nm is not None
    assert a.health_lines == b.health_lines
    for field in dataclasses.fields(a.fields):
        assert (getattr(a.fields, field.name).tobytes()
                == getattr(b.fields, field.name).tobytes()), field.name
    state = plain.new_state()
    out = plain.step(state, nu[0], angles[0])
    assert isinstance(out, DeviceStepOutput) and out.drag is None
    captive, tabled_captive = plain.captive(nu[3], angles[3]), tabled.captive(nu[3], angles[3])
    assert captive.drag is None
    assert captive.part_wrench.tobytes() == tabled_captive.part_wrench.tobytes()
    assert captive.strip_force_n.tobytes() == tabled_captive.strip_force_n.tobytes()
    assert captive.residual == tabled_captive.residual


@pytest.mark.gpu
def test_the_graph_gives_the_bits_of_the_launches_with_no_graph_with_tables(gpu):
    # Not in the brief: the drag launches in a captured graph give the bits of the same
    # launches one by one (a march with steps of no forward motion, and a captive case).
    _, _, lay, settings = craft("boat")
    inputs = [motion(lay, n * settings.dt_s, n in range(12, 15)) for n in range(24)]
    nu = np.array([value[0] for value in inputs])
    angles = [value[1] for value in inputs]
    engines = (tables_engine(), engine(boat_settings()[1], graph=False))
    runs = [e.march(nu, angles) for e in engines]
    captives = [e.captive(nu[3], angles[3]) for e in engines]
    for one, other in ((runs[0].drag, runs[1].drag), (captives[0].drag, captives[1].drag)):
        for name in StripDrag._fields:
            assert (getattr(present(one), name).tobytes()
                    == getattr(present(other), name).tobytes()), name


@pytest.mark.gpu
def test_a_drag_that_is_not_finite_gives_the_fault_of_the_loads(gpu):
    # Not in the brief: tables with an infinite drag give the fault of the loads on the two
    # engines (the reference: "fault, not a number in the loads"), and the device state does not
    # change.
    _, _, lay, _ = craft("boat")
    tables = boat_settings()[1].tables
    assert tables is not None
    bad = dataclasses.replace(boat_settings()[1],
                              tables=dataclasses.replace(tables, cd=np.full(tables.cd.shape,
                                                                            np.inf)))
    nu = np.tile(nu_at_incidence(), (3, 1))
    reference = march(lay, MarchInput(nu, ({},) * 3, None), bad)
    broken = engine(bad)
    device = broken.march(nu, [{}] * 3)
    assert reference.health_lines == device.health_lines
    assert texts(device.health_lines) == ("step 0: fault, not a number in the loads",)
    assert present(device.drag).strip_cl.shape == (0, len(lay.te_ring))
    state = broken.new_state()
    out = broken.step(state, nu[0], {})
    assert isinstance(out, DeviceStepFault)
    assert texts(out.health_lines, steps=False) == ("fault, not a number in the loads",)
    assert state.steps_done == 0
    fresh = broken.state_values(broken.new_state())
    for key, value in broken.state_values(state).items():
        assert np.array_equal(value, fresh[key]), key


@pytest.mark.gpu
def test_the_warp_engine_gives_the_section_drag(gpu):
    # The engine seam: `WarpEngine` gives the drag of its `DeviceEngine` in `EngineStep` and in
    # `EngineRun`, in the band of the reference engine.
    vessel, mesh, _, _ = craft("boat")
    config = dataclasses.replace(mesh.solve, tables=hs.read_section_tables(TABLES / "boat"))
    warp = hs.build(vessel, mesh, config)._engine
    reference = hs.build(vessel, mesh, dataclasses.replace(config, engine="reference"))._engine
    assert isinstance(warp, WarpEngine)
    nu = nu_at_incidence()
    check_close(warp.captive(nu, {}, pose=None).drag, reference.captive(nu, {}, pose=None).drag)
    steps = np.tile(nu, (5, 1))
    check_close(warp.prescribed(steps, [{}] * 5, None, None, poses=None, seas=None).drag,
                reference.prescribed(steps, [{}] * 5, None, None, poses=None, seas=None).drag)
    state, other = warp.new_state(), reference.new_state()
    pairs = [(warp.step(state, nu, {}, Calm(None)), reference.step(other, nu, {}, Calm(None)))
             for _ in range(3)]
    for found, expected in pairs:
        check_close(found.drag, expected.drag)
