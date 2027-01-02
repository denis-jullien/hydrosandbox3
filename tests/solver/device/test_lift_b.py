# tests/solver/device/test_lift_b.py
"""Part B of the lift corrections on the device (lift-corrections design 6.3; checks C6 and C3):
the twin of the passes of `reference.step.step` and of `simulator.captive_solve` (Task 6) in
the step graph and in the captive path of `DeviceEngine`.

The reference is `captive_solve` and `march` with a lift record of the mode `"coupled"` (the
product path). The band of a run is `RUN_BAND`, as `test_lift_a.py`. The summed corrections
`D` (`lift_incidence`) are compared at `INCIDENCE_BAND` (its docstring gives the cause).
"""

from __future__ import annotations

import dataclasses
import functools
import math

import numpy as np
import pytest
import warp as wp

import hydrosandbox as hs
from hydrosandbox.errors import MissingKeys
from hydrosandbox.sim import validity
from hydrosandbox.sim.simulator import (
    FP32_DIFFERS_KIND,
    STRAIGHT_WAKE_SPANS,
    captive_solve,
    largest_span_m,
)
from hydrosandbox.sim.validity import SECTION_FLAP_KIND, SECTION_STALL_KIND
from hydrosandbox.solver import stall_delay
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.compare import KERNEL_BAND, RUN_BAND
from hydrosandbox.solver.device.step import DeviceEngine, DeviceStepOutput
from hydrosandbox.solver.lift_tables import (
    COUPLING_BAND,
    LIFT_COUPLING_RESIDUAL_KIND,
    StripLift,
    StripStall,
    effective_incidence,
    read_factors,
    strip_attached_incidence,
    strip_pitch_rate,
)
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import (
    CAPTIVE_SOLVES,
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    step,
)
from tests.solver.device.test_lift_a import (
    APART,
    SPEED_MS,
    TABLES,
    angles_of,
    flap_march,
    lift_settings,
    nu_of,
    wrench_errors,
)
from tests.solver.reference.test_lift_b import (
    FLAP_PAST_LINE,
    KNEE_DEG,
    SPEED,
    TWO_PI,
    _angle_drag_table,
    _flap_drag_table,
    _flap_table,
    _knee_table,
    _middle,
    _nu,
    _peak_wing,
    _records,
    _settings,
    _wing,
)
from tests.solver.test_panel_layout import AF as PANEL_AIRFOIL
from tests.solver.test_panel_layout import _panel_layout

from .cases import craft

PASSES = 2
"""`Solve.lift_passes` of the twins: the default."""
INCIDENCE_BAND = 2e-6
"""The band of `D` (rad, absolute) on the device against the reference. Cause of the difference:
a pass adds `(cl_t - cl_l) / a_v`, and `cl_l` comes from the circulation of 5 Bi-CGSTAB
iterations in fp32 (relative residual up to `RESIDUAL_BAND`, 1e-5) against an exact solve in
fp64. So `cl_l` can differ by about 1e-5 of a lift coefficient of order 1, and `D` by about
`1e-5 / (2 pi)`, 1.6e-6 rad. A relative band is not used: on a case with a small `D` (the boat at
2 deg, largest `|D|` 2.8e-4 rad) the fp32 floor is a large part of `D`. Measured (largest
difference): captive boat 3.5e-8, MiniPOC 3.5e-8, kitefoil 3.1e-8; boat march 5.1e-8; C3 march
1.0e-7, C3 captive 5.0e-8 rad."""
COUPLING_KERNELS = ("coupling_pass", "coupling_right", "coupling_residual", "coupling_stall",
                    "coupling_out")


def coupled(lift: StripLift, passes: int = PASSES) -> StripLift:
    return dataclasses.replace(lift, mode="coupled", passes=passes)


@functools.cache
def coupled_settings(name: str) -> tuple[FlowSettings, hs.Solve]:
    """`test_lift_a.lift_settings` with the lift record of the mode `"coupled"`, `PASSES`."""
    settings, solve = lift_settings(name)
    assert settings.lift is not None
    return dataclasses.replace(settings, lift=coupled(settings.lift)), solve


def make_engine(lay, settings: FlowSettings, solve: hs.Solve, graph: bool = True
                ) -> DeviceEngine:
    return DeviceEngine(lay, settings, solve.speed_range_ms[0], solve.reference_speed_ms,
                        runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay), graph=graph)


@functools.cache
def coupled_engine(name: str) -> DeviceEngine:
    _, mesh, lay, _ = craft(name)
    return make_engine(lay, coupled_settings(name)[0], mesh.solve)


def incidence_error(found: np.ndarray, expected: np.ndarray) -> float:
    """The largest difference of `D` (rad)."""
    return float(np.abs(np.asarray(found) - expected).max())


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc", "kitefoil"])
def test_twin_captive_coupled(gpu, name):
    """C6: the captive case of each craft with part B on the two engines (`CAPTIVE_SOLVES`
    solves on each, no early stop), within `RUN_BAND`; `D` within `INCIDENCE_BAND`, the
    residual of part B within `KERNEL_BAND` of `cl` (absolute); the limits `low` and `high` of
    the stall test of the graph against `strip_attached_incidence` within `KERNEL_BAND` (rad,
    absolute). Part B acts: the wrench is far from that of part A."""
    settings, solve = coupled_settings(name)
    _, _, lay, _ = craft(name)
    nu, angles = nu_of(name), angles_of(name)
    expected = captive_solve(lay, solve, nu, angles, largest_span_m(lay),
                             tables=settings.tables, lift=settings.lift)
    found = coupled_engine(name).captive(nu, angles)
    force, moment = wrench_errors(found.part_wrench, expected.loads.part_wrench)
    assert found.lift_incidence is not None
    incidence = incidence_error(found.lift_incidence, expected.lift_incidence)
    print(f"\n{name} captive with part B: force {force:.2e}, moment {moment:.2e}, D {incidence:.2e}"
          f" (largest |D| {np.abs(expected.lift_incidence).max():.2e} rad), residual "
          f"{found.lift_residual:.2e} / {expected.lift_residual:.2e}")
    assert found.solve_runs == CAPTIVE_SOLVES
    assert force <= RUN_BAND and moment <= RUN_BAND, (force, moment)
    assert incidence <= INCIDENCE_BAND, incidence
    assert abs(found.lift_residual - expected.lift_residual) <= KERNEL_BAND
    # The limits of the stall test of the graph against the host read on the reference (the
    # real tables of the craft): band `KERNEL_BAND`, rad, absolute, as in
    # `test_the_stall_test_of_the_graph_is_the_twin_of_the_host_test`. Cause: fp32 only (the
    # node values, the Reynolds number from the fp32 strip speed and the linear read in fp32).
    lift, drag = settings.lift, expected.drag
    assert lift is not None and drag is not None and found.lift_stall is not None
    chord = lay.strip_chord_m
    flap = np.append([angles.get(s, 0.0) for s in lay.flap_signals], 0.0)[lay.strip_flap]
    speed = np.asarray(drag.strip_speed_ms)
    _, log_re = effective_incidence(lift, np.asarray(drag.strip_cl), speed, chord, flap,
                                    read_factors(lift, speed, chord), expected.lift_incidence)
    low, high = strip_attached_incidence(lift, log_re, flap)
    limits = max(float(np.abs(found.lift_stall.low - low).max()),
                 float(np.abs(found.lift_stall.high - high).max()))
    print(f"{name} stall limits of the graph: largest difference {limits:.2e} rad")
    assert limits <= KERNEL_BAND, limits
    factors = captive_solve(lay, solve, nu, angles, largest_span_m(lay),
                            tables=settings.tables, lift=lift_settings(name)[0].lift)
    assert max(wrench_errors(factors.loads.part_wrench, expected.loads.part_wrench)) > APART


@pytest.mark.gpu
def test_twin_march_coupled(gpu):
    """C6: 20 steps of the boat with the flaps in motion, part B (`PASSES` passes) on the two
    engines: the same health, the wrench within `RUN_BAND`, `D` of each step within
    `INCIDENCE_BAND`, the residual of each step within `KERNEL_BAND` (absolute). Part B acts."""
    _, _, lay, _ = craft("boat")
    settings = coupled_settings("boat")[0]
    nu, angles = flap_march("boat")
    expected = march(lay, MarchInput(nu, tuple(angles), None), settings)
    found = coupled_engine("boat").march(nu, angles)
    assert len(found.time_s) == len(expected.time_s) == len(nu)
    assert found.health_lines == expected.health_lines
    force, moment = wrench_errors(found.part_wrench, expected.part_wrench)
    assert found.lift_incidence is not None and found.lift_residual is not None
    incidence = incidence_error(found.lift_incidence, expected.lift_incidence)
    reference_residual = np.array(_march_residuals(lay, settings, nu, angles))
    residual = float(np.abs(found.lift_residual - reference_residual).max())
    print(f"\nboat march with part B: force {force:.2e}, moment {moment:.2e}, D {incidence:.2e}"
          f" (largest |D| {np.abs(expected.lift_incidence).max():.2e} rad), residual "
          f"{residual:.2e} (largest {reference_residual.max():.2e})")
    assert force <= RUN_BAND and moment <= RUN_BAND, (force, moment)
    assert incidence <= INCIDENCE_BAND, incidence
    assert residual <= KERNEL_BAND, residual
    factors = march(lay, MarchInput(nu, tuple(angles), None), lift_settings("boat")[0])
    assert max(wrench_errors(factors.part_wrench, expected.part_wrench)) > APART


def _march_residuals(lay, settings, nu, angles) -> list[float]:
    """The residual of part B of each step of the reference march (`StepOutput.lift_residual`;
    `MarchOutput` does not keep it)."""
    state, found = FlowState.start(lay), []
    for values, step_angles in zip(nu, angles, strict=True):
        out = step(lay, settings, state, StepInput(values, step_angles))
        assert isinstance(out, StepOutput)
        found.append(out.lift_residual)
    return found


@pytest.mark.gpu
def test_device_state_has_lift_incidence_round_trip(gpu):
    """`D` is in the device state: `host_state` gives it (not zero after coupled steps),
    `state_from_host` and `copy_state` keep its bits, and one step of each gives the same bits
    as one step of the state. A host form with no `lift_incidence` (a state kept before part B)
    is refused with a message that names it (review focus 5)."""
    engine = coupled_engine("boat")
    nu, angles = flap_march("boat")
    state = engine.march(nu[:10], angles[:10]).state
    arrays, record = engine.host_state(state)
    assert arrays["lift_incidence"].shape == (len(craft("boat")[2].te_ring),)
    assert np.abs(arrays["lift_incidence"]).max() > 1e-4
    back = engine.state_from_host(arrays, record)
    copy = engine.copy_state(state)
    for other in (back, copy):
        np.testing.assert_array_equal(engine.host_state(other)[0]["lift_incidence"],
                                      arrays["lift_incidence"])
    outs: list[DeviceStepOutput] = []
    for one in (state, back, copy):
        out = engine.step(one, nu[10], angles[10])
        assert isinstance(out, DeviceStepOutput)
        outs.append(out)
    first = outs[0].lift_incidence
    assert first is not None
    for out in outs[1:]:
        np.testing.assert_array_equal(out.part_wrench, outs[0].part_wrench)
        np.testing.assert_array_equal(out.lift_incidence, first)
    # The state got the D of its last step.
    np.testing.assert_array_equal(engine.host_state(state)[0]["lift_incidence"],
                                  first.astype(np.float32))
    old = {name: array for name, array in arrays.items() if name != "lift_incidence"}
    with pytest.raises(MissingKeys, match="saved state has no lift_incidence"):
        engine.state_from_host(old, record)


@pytest.mark.gpu
def test_c3_march_and_captive_on_the_device(gpu):
    """C3 of `test_lift_b.py` on the device: the foil of aspect ratio 40 at 9 deg with a table
    whose slope halves above 6 deg, `lift_passes=2`. Each of the 40 steps from rest has a
    residual of part B in `COUPLING_BAND`, and the middle strip ends past the knee; the captive
    case is in the band. `D` of the last step and of the captive case agree with the reference
    within `INCIDENCE_BAND`."""
    craft_, lay = _wing(4.0)
    solve, tables, lift = _records(craft_, lay, _knee_table(TWO_PI, 0.0, 0.5 * TWO_PI),
                                   lift="coupled")
    assert lift.passes == PASSES
    settings = _settings(tables, lift)
    engine = make_engine(lay, settings, solve)
    nu = np.tile(_nu(math.radians(9.0)), (40, 1))
    found = engine.march(nu, [{}] * 40)
    expected = march(lay, MarchInput(nu, tuple({} for _ in range(40)), None), settings)
    assert found.lift_residual is not None and found.lift_incidence is not None
    assert found.drag is not None
    residuals = found.lift_residual
    incidence = incidence_error(found.lift_incidence[-1], expected.lift_incidence[-1])
    print("\nC3 B march on the device, K = 2: residuals "
          + ", ".join(f"{r:.2e}" for r in residuals[::5])
          + f"; largest {residuals.max():.2e}; D of the last step {incidence:.2e}")
    assert residuals.max() <= COUPLING_BAND
    assert LIFT_COUPLING_RESIDUAL_KIND not in [line.kind for line in found.health_lines]
    middle = _middle(lay)
    alpha_e = (float(found.drag.strip_cl[-1, middle]) / TWO_PI
               - float(found.lift_incidence[-1, middle]))
    assert alpha_e > math.radians(KNEE_DEG)
    assert incidence <= INCIDENCE_BAND, incidence
    captive = engine.captive(_nu(math.radians(9.0)), {})
    reference = captive_solve(lay, solve, _nu(math.radians(9.0)), {}, largest_span_m(lay),
                              tables=tables, lift=lift)
    assert captive.lift_incidence is not None
    print(f"C3 B captive on the device: residual {captive.lift_residual:.2e} (reference "
          f"{reference.lift_residual:.2e}), D "
          f"{incidence_error(captive.lift_incidence, reference.lift_incidence):.2e}")
    assert captive.lift_residual <= COUPLING_BAND
    assert incidence_error(captive.lift_incidence, reference.lift_incidence) <= INCIDENCE_BAND


@pytest.mark.gpu
def test_twin_of_the_drag_at_the_incidence_of_the_strip(gpu):
    """The drag of a table whose drag rises past the knee, where its lift is flat: the march and
    the captive case at 12 deg give the strip drag of the reference, far above the drag at the
    highest lift."""
    craft_, lay = _wing(4.0)
    solve, tables, lift = _records(craft_, lay, _angle_drag_table(), lift="coupled")
    settings = _settings(tables, lift)
    engine = make_engine(lay, settings, solve)
    nu = np.tile(_nu(math.radians(12.0)), (20, 1))
    pairs = (
        (engine.march(nu, [{}] * 20).drag.strip_drag_n[-1],
         march(lay, MarchInput(nu, tuple({} for _ in range(20)), None),
               settings).drag.strip_drag_n[-1]),
        (engine.captive(nu[0], {}).drag.strip_drag_n,
         captive_solve(lay, solve, nu[0], {}, largest_span_m(lay), tables=tables,
                       lift=lift).drag.strip_drag_n),
    )
    at_knee = (0.5 * 1025.0 * SPEED**2 * lay.strip_chord_m * lay.strip_width_m
               * (0.01 + math.radians(KNEE_DEG) ** 2))
    for found, expected in pairs:
        error = float(np.abs(found - expected).max() / np.abs(expected).max())
        print(f"\nstrip drag at 12 deg: twin {error:.2e}")
        assert error <= RUN_BAND
        middle = _middle(lay)
        assert np.linalg.norm(expected[middle]) > 1.3 * at_knee[middle]


@pytest.mark.gpu
def test_residual_line_on_the_device(gpu):
    """The hard case of `test_lift_b.py` (aspect ratio 8, a table flat above 6 deg, one pass):
    a captive case at 12 deg is above `COUPLING_BAND` on the device too and its health has the
    line of part B; a march step above the band has the line."""
    craft_, lay = _wing(0.8)
    solve, tables, lift = _records(craft_, lay, _knee_table(TWO_PI, 0.0, 0.0), lift="coupled",
                                   lift_passes=1)
    settings = _settings(tables, lift)
    engine = make_engine(lay, settings, solve)
    captive = engine.captive(_nu(math.radians(12.0)), {})
    print(f"\nhard case on the device, captive: residual {captive.lift_residual:.4f}")
    assert captive.lift_residual > COUPLING_BAND
    assert [line.text for line in captive.health_lines
            if line.kind == LIFT_COUPLING_RESIDUAL_KIND] == [
        f"lift coupling: residual {captive.lift_residual:.4f} above 0.005 in cl"]
    nu = np.vstack((np.tile(_nu(math.radians(4.0)), (40, 1)),
                    np.tile(_nu(math.radians(30.0)), (10, 1))))
    found = engine.march(nu, [{}] * 50)
    assert found.lift_residual is not None
    above = np.flatnonzero(found.lift_residual > COUPLING_BAND)
    assert len(above) > 0
    lines = [line for line in found.health_lines if line.kind == LIFT_COUPLING_RESIDUAL_KIND]
    assert [line.step for line in lines] == above.tolist()
    assert [line.text for line in lines] == [
        f"lift coupling: residual {found.lift_residual[step]:.4f} above 0.005 in cl"
        for step in above]


def kernel_keys(engine: DeviceEngine) -> list[list[str]]:
    """The kernel keys of one march step and of the three captive launches, with no graph."""
    matrix, first, again, last = engine._captive_launches()
    assert matrix is None  # the matrix launch is there only with the cut
    found: list[list[str]] = []
    real = wp.launch
    for run in (engine._launch, first, again, last):
        keys: list[str] = []

        def counted(kernel, *args, keys=keys, **kwargs):
            keys.append(kernel.key)
            return real(kernel, *args, **kwargs)

        wp.launch = counted
        try:
            run()
        finally:
            wp.launch = real
        found.append(keys)
    return found


@pytest.mark.gpu
def test_the_graph_has_the_fixed_passes(gpu):
    """With `lift=None` and with `"factors"` no launch of part B. With `"coupled"` and K passes
    the march step has K + 1 passes, K + 1 right-side updates (the state D, then each pass),
    K + 1 solves, one residual, one stall test (R18) and one output launch; the captive `again`
    has one pass and one update, `last` the residual pass, the stall test and the output;
    `first` none."""
    _, mesh, lay, plain = craft("boat")
    factors = lift_settings("boat")[0]
    assert factors.lift is not None
    for none in (plain, factors):
        for keys in kernel_keys(make_engine(lay, none, mesh.solve, graph=False)):
            assert not set(COUPLING_KERNELS) & set(keys), keys
    for passes in (1, 2):
        settings = dataclasses.replace(factors, lift=coupled(factors.lift, passes))
        step_keys, first, again, last = kernel_keys(make_engine(lay, settings, mesh.solve,
                                                                graph=False))
        counts = [step_keys.count(k) for k in COUPLING_KERNELS]
        assert counts == [passes + 1, passes + 1, 1, 1, 1], counts
        assert step_keys.count("solve_block") == passes + 1
        # The stall delay moves one time in a march step, before the passes; never in a captive.
        assert step_keys.count("advance_delay") == 1
        assert step_keys.index("advance_delay") < step_keys.index("coupling_pass")
        assert "advance_delay" not in {*first, *again, *last}
        assert [first.count(k) for k in COUPLING_KERNELS] == [0, 0, 0, 0, 0]
        assert [again.count(k) for k in COUPLING_KERNELS] == [1, 1, 0, 0, 0]
        assert [last.count(k) for k in COUPLING_KERNELS] == [1, 0, 1, 1, 1]
        # Every pass and update is before the rate of the circulation and the loads.
        rate = step_keys.index("circulation_rate")
        assert max(i for i, k in enumerate(step_keys) if k in COUPLING_KERNELS[:4]) < rate
        assert step_keys.index("coupling_out") < step_keys.index("pack")


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_fp32_test_solve_of_a_coupled_build_has_no_false_line(gpu, name):
    """The test solve of a Warp build (`engines.fp32_test`) with `lift="coupled"`: the two sides
    run part B, the difference is in `KERNEL_BAND` and no result gets `FP32_LINE`."""
    from built_crafts import typed_tables

    vessel, mesh, _, _ = craft(name)
    found = hs.read_section_tables(TABLES / "boat") if name == "boat" else typed_tables(name)
    solve = dataclasses.replace(mesh.solve, tables=found, lift="coupled", engine="warp")
    sim = hs.build(vessel, mesh, solve)
    difference = sim.fp32_difference
    print(f"\n{name} coupled: fp32_difference {difference:.2e}")
    assert difference is not None and difference <= KERNEL_BAND, difference
    result = sim.captive({hs.flight.surge: SPEED_MS[name]})
    assert FP32_DIFFERS_KIND not in {line.kind for line in result.health_lines}, result.health


STALL_BAND = 1e-5
"""The band of `alpha_e` (rad, absolute) of the stall test of the graph against the host test
of the reference engine (R18). Cause: `alpha_e = cl_l / a_v + alpha_0v - tau_v delta - D`, and
`cl_l` of the device comes from fp32 Bi-CGSTAB (relative residual up to 1e-5, about 1e-5 of a
lift coefficient below 1, over `a_v` near `2 pi`: 2e-6 rad), plus `D` (`INCIDENCE_BAND`) and
the fp32 read of the factors. Measured: 7.1e-8 rad (largest, 4 cases). The limits are node values read
linearly in fp32 (round-off only). At a limit, within the fp32 resolution, the flag of a strip
can differ between the engines (as the clamp flag of part A); the cases here are far from
it."""


@pytest.mark.gpu
def test_the_stall_test_of_the_graph_is_the_twin_of_the_host_test(gpu):
    """R18: the peak table of `test_lift_b.py` (AR 8, lift peak at 6 deg) at 2 m/s, 3 deg (below
    the knee, no strip past) and 12 deg (past the knee, each strip past), captive and in a
    march of 30 steps. The flag of the graph equals the flag of the host test on the reference
    engine (`effective_incidence`, `strip_attached_incidence`) at each strip; `alpha_e` within
    `STALL_BAND`; the limits within `KERNEL_BAND` of the limit."""
    _, lay, _, solve, tables, lift = _peak_wing()
    settings = _settings(tables, lift)
    engine = make_engine(lay, settings, solve)
    chord = lay.strip_chord_m
    flap = np.zeros(len(lay.te_ring))
    worst = 0.0
    for alpha_deg in (3.0, 12.0):
        nu = _nu(math.radians(alpha_deg), 2.0)
        reference = captive_solve(lay, solve, nu, {}, largest_span_m(lay), tables=tables,
                                  lift=lift)
        assert reference.drag is not None
        march_nu = np.tile(nu, (30, 1))
        expected_march = march(lay, MarchInput(march_nu, tuple({} for _ in range(30)), None),
                               settings)
        assert expected_march.drag is not None
        cases = [
            (engine.captive(nu, {}).lift_stall, reference.drag.strip_cl,
             reference.drag.strip_speed_ms, reference.lift_incidence),
            (_last(engine.march(march_nu, [{}] * 30).lift_stall),
             expected_march.drag.strip_cl[-1], expected_march.drag.strip_speed_ms[-1],
             expected_march.lift_incidence[-1]),
        ]
        for found, cl, speed, incidence in cases:
            assert found is not None
            alpha_e, log_re = effective_incidence(lift, cl, speed, chord, flap,
                                                  read_factors(lift, speed, chord), incidence)
            low, high = strip_attached_incidence(lift, log_re, flap)
            past = (speed > 0.0) & ((alpha_e > high) | (alpha_e < low))
            np.testing.assert_array_equal(found.past, past)
            assert past.all() if alpha_deg == 12.0 else not past.any()
            error = float(np.abs(found.alpha_e - alpha_e).max())
            worst = max(worst, error)
            assert error <= STALL_BAND, error
            assert float(np.abs(found.low - low).max()) <= KERNEL_BAND
            assert float(np.abs(found.high - high).max()) <= KERNEL_BAND
    print(f"\nstall test of the graph: largest alpha_e difference {worst:.2e} rad")


def _last(stall: StripStall | None) -> StripStall | None:
    """The stall test of the last step of a march."""
    return None if stall is None else StripStall(*(np.asarray(v)[-1] for v in stall))


@pytest.mark.gpu
def test_the_coupled_stall_line_on_the_warp_engine(gpu, monkeypatch):
    """R16 and R18 on the Warp engine: the simulator gives `DragCheck` the stall test of the
    graph (`EngineRun.lift_stall`), so the captive case of the peak table at 12 deg and 2 m/s
    has the stall line of part B with the text of the reference engine (`test_lift_b.py`), and
    the Warp check reads no table on the host (`read_factors` and `strip_attached_incidence`
    are not called)."""
    craft_, _, _, solve, _, _ = _peak_wing()
    counts = hs.PartMesh(chordwise=4, max_ring_aspect=4.0, tip_inset=0.0, least_strips=4)
    nu = _nu(math.radians(12.0), 2.0)
    pins = {hs.flight.surge: float(nu[0]), hs.flight.heave: float(nu[2])}
    sims = {}
    for engine in ("reference", "warp"):
        built = solve.with_(engine=engine, parts={"wing": counts})
        sims[engine] = hs.build(craft_, hs.mesh_unchecked(craft_, built), built)
    lines = {"reference": sims["reference"].captive(pins).health_lines}
    calls: list[str] = []
    for name in ("read_factors", "strip_attached_incidence"):
        real = getattr(validity, name)

        def counted(*args, _real=real, _name=name, **kwargs):
            calls.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(validity, name, counted)
    lines["warp"] = sims["warp"].captive(pins).health_lines
    stall = {engine: [line.text for line in found if line.kind == SECTION_STALL_KIND]
             for engine, found in lines.items()}
    print(f"\nstall line: {stall}")
    assert calls == []
    assert len(stall["warp"]) == 1
    assert stall["warp"] == stall["reference"]


def _flap_wing(lift_effect: float = 1.0):
    """The wing of aspect ratio 2 with a flap at 0.75 c and a linear table whose flap axis is
    -10 to 10 deg (the travel of the flap is +-0.3 rad): `(craft, lay, solve, tables, lift)`.
    `lift_effect`: `Flap.lift_effect` of the flap."""
    craft_, lay = _wing(0.8, flap_at=0.75)
    foil = craft_.parts[0]
    flap = dataclasses.replace(foil.flaps[0], lift_effect=lift_effect)
    craft_ = hs.Craft(craft_.name, [dataclasses.replace(foil, flaps=(flap,))], body=craft_.body)
    return (craft_, lay, *_records(craft_, lay, _flap_table(), lift="coupled"))


@pytest.mark.gpu
def test_twin_of_a_flap_with_a_lift_effect_below_one(gpu):
    """`Flap.lift_effect` 0.8 (an open hinge gap): the flap gives 0.8 of the lift of the sealed
    flap, and the two engines agree within `RUN_BAND`."""
    nu = _nu(math.radians(2.0))
    wrench = {}
    for effect, flap_deg in ((0.8, 5.0), (1.0, 5.0)):
        _, lay, solve, tables, lift = _flap_wing(effect)
        angles = {lay.flap_signals[0]: math.radians(flap_deg)}
        expected = captive_solve(lay, solve, nu, angles, largest_span_m(lay), tables=tables,
                                 lift=lift)
        found = make_engine(lay, _settings(tables, lift), solve).captive(nu, angles)
        force, moment = wrench_errors(found.part_wrench, expected.loads.part_wrench)
        assert force <= RUN_BAND and moment <= RUN_BAND, (force, moment)
        wrench[effect] = -expected.loads.part_wrench[0, 2]
    angles = {lay.flap_signals[0]: 0.0}
    none = -captive_solve(lay, solve, nu, angles, largest_span_m(lay), tables=tables,
                          lift=lift).loads.part_wrench[0, 2]
    ratio = (wrench[0.8] - none) / (wrench[1.0] - none)
    print(f"\nflap lift with the effect 0.8 over the full one: {ratio:.4f}")
    assert ratio == pytest.approx(0.8, abs=0.01)


@pytest.mark.gpu
def test_twin_past_the_flap_axis(gpu):
    """R22 on the device: the wing of `_flap_wing` with the flap past the flap axis of its table
    (15 and -15 deg; the axis ends at +-10 deg), captive, and a march of 20 steps with the flap
    from 8 to 16 deg (it goes past the axis end). The two engines agree within `RUN_BAND`, `D`
    within `INCIDENCE_BAND`. The table is linear and its fit exact, so with R22 the strips are
    closed and `D` stays near 0 on the device too (before R22 it was about `-tau_v 5 deg`,
    -0.044 rad, at 15 deg)."""
    craft_, lay, *_ = _flap_wing()
    solve, tables, lift = _records(craft_, lay, _flap_drag_table(), lift="coupled")
    settings = _settings(tables, lift)
    engine = make_engine(lay, settings, solve)
    signal = lay.flap_signals[0]
    nu = _nu(math.radians(2.0))
    for flap_deg in (15.0, -15.0):
        angles = {signal: math.radians(flap_deg)}
        expected = captive_solve(lay, solve, nu, angles, largest_span_m(lay), tables=tables,
                                 lift=lift)
        found = engine.captive(nu, angles)
        force, moment = wrench_errors(found.part_wrench, expected.loads.part_wrench)
        assert found.lift_incidence is not None
        incidence = incidence_error(found.lift_incidence, expected.lift_incidence)
        print(f"\nflap {flap_deg:g} deg captive: force {force:.2e}, moment {moment:.2e}, D "
              f"{incidence:.2e}, largest |D| device {np.abs(found.lift_incidence).max():.2e}")
        assert force <= RUN_BAND and moment <= RUN_BAND, (force, moment)
        drag = np.abs(found.drag.strip_drag_n - expected.drag.strip_drag_n).max()
        assert drag <= RUN_BAND * np.abs(expected.drag.strip_drag_n).max()
        assert incidence <= INCIDENCE_BAND, incidence
        assert float(np.abs(found.lift_incidence).max()) <= 1e-3
    steps = 20
    flap = np.radians(np.linspace(8.0, 16.0, steps))
    march_nu = np.tile(nu, (steps, 1))
    angles = [{signal: float(value)} for value in flap]
    expected = march(lay, MarchInput(march_nu, tuple(angles), None), settings)
    found = engine.march(march_nu, angles)
    assert found.health_lines == expected.health_lines
    force, moment = wrench_errors(found.part_wrench, expected.part_wrench)
    assert found.lift_incidence is not None
    incidence = incidence_error(found.lift_incidence, expected.lift_incidence)
    print(f"march 8 to 16 deg: force {force:.2e}, moment {moment:.2e}, D {incidence:.2e}")
    assert force <= RUN_BAND and moment <= RUN_BAND, (force, moment)
    assert incidence <= INCIDENCE_BAND, incidence


@pytest.mark.gpu
def test_the_flap_line_on_the_warp_engine(gpu, monkeypatch):
    """R22 health on the Warp engine: a captive case of `_flap_wing` with the flap at 15 deg
    (past the axis end of 10 deg) has the flap line of `DragCheck` with the text of part B,
    the same as on the reference engine, and the Warp check reads no table on the host
    (`read_factors` and `strip_attached_incidence` are not called)."""
    craft_, lay, solve, _, _ = _flap_wing()
    counts = hs.PartMesh(chordwise=4, max_ring_aspect=4.0, tip_inset=0.0, least_strips=4)
    nu = _nu(math.radians(2.0))
    case = hs.Captive({hs.flight.surge: float(nu[0]), hs.flight.heave: float(nu[2])},
                      {lay.flap_signals[0]: math.radians(15.0)})
    sims = {}
    for engine in ("reference", "warp"):
        built = solve.with_(engine=engine, parts={"wing": counts})
        sims[engine] = hs.build(craft_, hs.mesh_unchecked(craft_, built), built)
    lines = {"reference": sims["reference"].captive(case).health_lines}
    calls: list[str] = []
    for name in ("read_factors", "strip_attached_incidence"):
        real = getattr(validity, name)

        def counted(*args, _real=real, _name=name, **kwargs):
            calls.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(validity, name, counted)
    lines["warp"] = sims["warp"].captive(case).health_lines
    said = {engine: [line.text for line in found if line.kind == SECTION_FLAP_KIND]
            for engine, found in lines.items()}
    print(f"\nflap line: {said}")
    assert calls == []
    assert len(said["warp"]) == 1 and said["warp"] == said["reference"]
    assert said["warp"][0].endswith(f"the drag takes its value at the limit; {FLAP_PAST_LINE}")


@pytest.mark.gpu
@pytest.mark.parametrize("flow", ["pitch", "flap", "joint"])
def test_twin_of_the_stall_delay(gpu, flow):
    """A pitch of the body, a flap, or a joint with two moving panels, through the stall and back:
    the state of the stall delay and the circulation of the two engines."""
    if flow == "joint":
        craft_, lay = _panel_layout(on_joint=True)
        table = dataclasses.replace(_knee_table(TWO_PI, 0.0, -2.0, knee_deg=8.0),
                                    section=hs.section_id(PANEL_AIRFOIL))
    else:
        craft_, lay = _wing(1.0, flap_at=0.7)
        table = _knee_table(TWO_PI, 0.0, -2.0, tau=0.5, flap_at=0.7, knee_deg=8.0)
    solve, tables, lift = _records(craft_, lay, table, lift="coupled")
    settings = dataclasses.replace(_settings(tables, lift), dt_s=0.01)
    engine = make_engine(lay, settings, solve)
    host, device = FlowState.start(lay), engine.new_state()
    stalled, apart, last, moved = 0, 0.0, 0.0, lay.geometry()
    for i in range(90):
        phase = 2.0 * math.pi * i / 60.0
        nu = _nu(math.radians(12.0 - 12.0 * math.cos(phase) if flow == "pitch" else 9.0))
        if flow == "pitch":
            nu[4] = math.radians(12.0) * math.sin(phase) * 2.0 * math.pi / (60.0 * settings.dt_s)
        turn = 0.0 if flow == "pitch" else math.radians(4.0 * math.sin(phase))
        angles = dict.fromkeys(lay.flap_signals, turn) | dict.fromkeys(lay.joint_signals,
                                                                       1.5 * turn)
        want = step(lay, settings, host, StepInput(nu, angles))
        found = engine.step(device, nu, angles)
        assert isinstance(want, StepOutput) and isinstance(found, DeviceStepOutput)
        arrays = engine.state_values(device)
        values = arrays["stall_delay"]
        stalled += int(host.stall_delay[:, stall_delay.STALLED].any())
        apart = max(apart, float(np.abs(values[:, :4] - host.stall_delay[:, :4]).max()))
        np.testing.assert_allclose(arrays["gamma"], want.gamma, rtol=0.0, atol=1e-4)
        if flow == "joint" and i > 0:
            # The joint and the panel turn the strip about +y: the two rates add up.
            rate, strips = (turn - last) / settings.dt_s, lift.panel >= 0
            got = strip_pitch_rate(lift, lay, lay.geometry(angles), moved, nu,
                                   np.full(len(lay.flap_signals), rate), settings.dt_s)
            assert strips.any()
            assert got[strips] == pytest.approx(2.5 * rate, rel=0.01, abs=1e-3)
        last, moved = turn, lay.geometry(angles)
    print(f"\n{flow}: stalled in {stalled} steps, largest difference of the state {apart:.1e}")
    assert stalled > 10
    assert apart < 1e-4
