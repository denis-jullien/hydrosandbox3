"""The public engine argument of `hs.build` (design 19.27, decisions 1, 2, 14 and 15; task 9 of
plan 2026-11-24-stage2b-warp-engine): the GPU engine `"warp"` is the default, `"reference"` is
the fp64 oracle, and a result has the same form on the two engines.

The tests that run the GPU engine have the marker `gpu`: with no CUDA device they fail, they do
not skip (decision 13)."""

import copy
import dataclasses
import math
import os
import subprocess
import sys
from functools import cache
from typing import Any

import numpy as np
import pytest
from built_crafts import typed_project
from helpers import tee
from oracle import stored

import hydrosandbox as hs
from hydrosandbox.handles import Quantity
from hydrosandbox.sim import engines, simulator
from hydrosandbox.sim.validity import FLOW_FROM_TRAILING_EDGE_KIND
from hydrosandbox.solver.device.compare import KERNEL_BAND, RUN_BAND
from hydrosandbox.solver.device.step import SOLVE_RESIDUAL_KIND
from hydrosandbox.validation import wings

FL = hs.flight

BUILD_BOAT = (
    "vessel = hs.reference_boat()\n"
    "plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, "
    "speed_range_ms=(4.0, 10.0), free_surface='none')\n"
    "mesh = hs.mesh(vessel, plan)\n"
    "config = plan\n"
)
"""The reference boat of the tests, as code for a subprocess ("none": a check of stages 2 and 3
in unbounded water, free-surface design D1)."""


@cache
def _boat():
    vessel = hs.reference_boat()  # on line 45: the `declared_at` in the stored values of before (design 19.31, test 4)
    # The configuration of the tests of this file that are not tests of the free wake:
    # `free_wake_m=None` (the wake of design 19.25). Their reference marches are stored cases of
    # design 19.30 and test other things (the form of a result, the health lines, a flow past 90
    # degrees), so they keep their values (design 19.31, "Which engine runs which test"; task 7
    # of plan 2026-11-25-free-ring-wake).
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    return vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, free_wake_m=None)


@cache
def _device_boat() -> hs.Simulator:
    vessel, mesh, config = _boat()
    return hs.build(vessel, mesh, config)


@cache
def _reference_boat() -> hs.Simulator:
    vessel, mesh, config = _boat()
    return hs.build(vessel, mesh, dataclasses.replace(config, engine="reference"))


@pytest.mark.gpu
def test_the_default_engine_is_the_gpu(gpu):
    sim = _device_boat()
    assert sim.engine == "warp" and sim.document()["engine"] == "warp-fp32"
    out = sim.captive({FL.surge: 6.0, FL.heave: 0.2})
    assert out.made_by["engine"] == "warp-fp32"
    run = sim.prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=0.02))
    assert run.made_by["engine"] == "warp-fp32"
    assert out.step_time_s > 0.0 and run.step_time_s > 0.0


def test_the_reference_engine_is_the_oracle():
    sim = _reference_boat()
    assert sim.engine == "reference" and sim.fp32_difference is None
    assert sim.document()["engine"] == "reference-numpy"
    assert sim.captive({FL.surge: 6.0}).made_by["engine"] == "reference-numpy"
    assert simulator.ENGINES == {"warp": "warp-fp32", "reference": "reference-numpy"}


@pytest.mark.gpu
def test_the_two_engines_have_two_identities(gpu):
    vessel, mesh, config = _boat()
    device, reference = _device_boat(), _reference_boat()
    assert device.id != reference.id
    assert "engine" in " ".join(hs.compare(reference.document(), device.document()))
    # The device name is not in the document: two GPUs give the same identity.
    named = hs.build(vessel, mesh, config, device="cuda:0")
    assert named.id == device.id and named.document() == device.document()
    assert "cuda" not in str(device.document())
    # `fp32_difference` is not in the document (a document gives the same identity each run).
    assert "fp32" not in str(device.document()).replace("warp-fp32", "")


def test_an_unknown_engine_is_refused():
    with pytest.raises(hs.InvalidDefinition) as error:
        hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), engine="numpy")  # pyright: ignore[reportArgumentType]
    message = error.value.message
    assert "'numpy'" in message and '"warp"' in message and '"reference"' in message
    assert error.value.data["field"] == "engine" and error.value.data["value"] == "numpy"
    assert str(error.value.data["site"]).startswith(f"{__file__}:")


def test_a_device_with_the_reference_engine_is_refused():
    vessel, mesh, config = _boat()
    with pytest.raises(hs.InvalidDefinition) as error:
        hs.build(vessel, mesh, dataclasses.replace(config, engine="reference"), device="cuda:0")
    assert "device" in error.value.message and 'engine="warp"' in error.value.message
    assert error.value.data["field"] == "device"
    assert str(error.value.data["site"]).startswith(f"{__file__}:")
    with pytest.raises(hs.InvalidDefinition) as other:
        hs.build(vessel, mesh, config, device=0)  # pyright: ignore[reportArgumentType]
    assert other.value.message.startswith("build: device=0 is int, give the name of a CUDA "
                                          'device as a text (for example "cuda:0")')
    assert other.value.data["field"] == "device" and other.value.data["value"] == 0


@pytest.mark.gpu
def test_a_device_that_is_not_a_cuda_device_names_the_reference_engine_and_the_site(gpu):
    vessel, mesh, config = _boat()
    with pytest.raises(hs.NoDevice) as error:
        hs.build(vessel, mesh, config, device="cpu")
    assert 'engine="reference"' in error.value.message
    assert error.value.data["device"] == "cpu"
    assert str(error.value.data["site"]).startswith(f"{__file__}:")
    assert f"{__file__}:" in error.value.message


def _same_form(device: hs.Result, reference: hs.Result, vessel, strips: int | None = None
               ) -> None:
    """The arrays of the two results have the same shapes, their health is the same and their
    loads are within `RUN_BAND`. The wake fields can differ by one row at the end of the wake
    (an fp32 cut of a row at `wake_length_m`, carried item 4): the count of wake rings may
    differ by the strips of one row (`strips`; None: those of the reference boat)."""
    if reference.time_s is None:
        assert device.time_s is None
    else:
        assert device.time_s is not None
        np.testing.assert_array_equal(device.time_s, reference.time_s)
    assert device.total_wrench_body.shape == reference.total_wrench_body.shape
    assert device.health == reference.health
    forces, moments = [], []
    for part in vessel.lifting_parts():
        a, b = device.loads.of(part), reference.loads.of(part)
        assert a.wrench_body.shape == b.wrench_body.shape
        assert a.strip_force_n.shape == b.strip_force_n.shape
        forces.append((a.wrench_body[..., :3], b.wrench_body[..., :3]))
        moments.append((a.wrench_body[..., 3:], b.wrench_body[..., 3:]))
    for pairs in (forces, moments):
        scale = max(float(np.linalg.norm(b, axis=-1).max()) for _, b in pairs)
        error = max(float(np.abs(a - b).max()) for a, b in pairs) / scale
        assert error <= RUN_BAND, error
    f, g = device.fields, reference.fields
    assert f.corners.shape == g.corners.shape and f.gamma.shape == g.gamma.shape
    assert np.array_equal(f.ring_part, g.ring_part) and f.part_names == g.part_names
    row = len(_reference_boat().layout.te_ring) if strips is None else strips
    assert abs(len(f.wake_gamma) - len(g.wake_gamma)) in (0, row)
    assert f.wake_corners.shape[1:] == g.wake_corners.shape[1:] == (4, 3)
    assert len(f.wake_corners) == len(f.wake_gamma)


@pytest.mark.gpu
def test_a_result_has_the_same_form_on_the_two_engines(gpu):
    vessel, _, _ = _boat()
    device, reference = _device_boat().prescribed(_marches()["form"]), _reference_march("form")
    assert device.time_s is not None and len(device.time_s) == 40
    _same_form(device, reference, vessel)
    captive = hs.Captive({FL.surge: 6.0, FL.sway: 0.5, FL.heave: 0.2},
                         {vessel.thing("flap_port", hs.Flap).angle: 0.05, vessel.thing("rake", hs.Joint).angle: 0.02})
    _same_form(_device_boat().captive(captive), _reference_boat().captive(captive), vessel)


@pytest.mark.gpu
def test_the_simulator_gives_its_health_lines_on_the_gpu_engine(gpu):
    # Carried item 3: the rotation line of a captive case and the junction line of `wake_core` 0
    # come from the simulator on the two engines, after the lines of the engine.
    vessel, mesh, _ = _boat()
    turn = {FL.surge: 6.0, FL.sway: 0.5, FL.yaw_rate: 0.1}
    assert _device_boat().captive(turn).health == (simulator.ROTATION_WITH_STRAIGHT_WAKE,)
    no_core = dataclasses.replace(mesh.solve, wake_core=0.0)
    line = tuple(note.text for note in simulator.junction_without_core(mesh, no_core))
    assert len(line) == 1
    plain = hs.build(vessel, mesh, no_core)
    assert plain.captive(turn).health == (simulator.ROTATION_WITH_STRAIGHT_WAKE, *line)
    assert plain.prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=0.02)).health == line


@pytest.mark.gpu
def test_the_build_reports_the_fp32_difference(gpu):
    # Ruling P22: the test case has an incidence and a leeway of 2 degrees, so a craft with
    # symmetric sections (the flat T, exactly 0 straight ahead) has a circulation to compare.
    project = typed_project("minipoc")
    minipoc = hs.mesh(project.craft, project.solve)
    flat_tee, tee_mesh = tee(0.0)
    sims = {"boat": _device_boat(),
            "minipoc": hs.build(project.craft, minipoc, minipoc.solve),
            "flat T": hs.build(flat_tee, tee_mesh, tee_mesh.solve)}
    for name, sim in sims.items():
        difference = sim.fp32_difference
        assert difference is not None and 0.0 < difference <= KERNEL_BAND, (name, difference)
    assert _device_boat().captive({FL.surge: 6.0}).health == ()


def _run_of(gamma):
    """An `EngineRun` of a captive case with the circulation `gamma` and nothing else (a test
    stand-in of the device side of `engines.fp32_test`)."""
    rings = len(gamma)
    return engines.EngineRun(None, np.zeros((4, 6)), np.zeros((1, 3)), (), 0.0,
                             np.zeros((rings, 4, 3)), np.asarray(gamma, dtype=np.float64),
                             np.zeros((0, 4, 3)), np.zeros(0), np.zeros((0, 4, 3)), np.zeros(0))


def test_the_test_solve_is_at_an_incidence_and_a_leeway_of_2_degrees(monkeypatch):
    # Ruling P22: surge U, sway U tan(2 deg), heave U tan(2 deg), U the reference speed of the
    # solve; no angle. The device side is a test function that gets the same fp64 solve, so
    # no GPU is needed and the difference is 0.
    lay, config = _reference_boat().layout, _boat()[1].solve
    span = simulator.largest_span_m(lay)
    real, seen = engines.captive_solve, []

    def spy(lay, config, nu, angles, span_m, **kwargs):
        seen.append(("reference", np.array(nu), dict(angles)))
        return real(lay, config, nu, angles, span_m, **kwargs)

    def device(nu, angles, *, pose):
        seen.append(("device", np.array(nu), dict(angles)))
        return _run_of(real(lay, config, nu, angles, span).gamma)

    monkeypatch.setattr(engines, "captive_solve", spy)
    assert engines.fp32_test(lay, config, span, 6.0, device) == 0.0
    tan = 6.0 * math.tan(math.radians(2.0))
    assert [name for name, _, _ in seen] == ["reference", "device"]
    for _, nu, angles in seen:
        np.testing.assert_array_equal(nu, [6.0, tan, tan, 0.0, 0.0, 0.0])
        assert angles == {}


def test_a_test_solve_with_a_reference_of_zeros_gives_no_false_line(monkeypatch):
    # Ruling P22: a reference circulation of exactly 0 has no scale. Then the value is the
    # largest absolute device circulation in m^2/s: a device round-off gives a small value and
    # no line, a real circulation gives a large value and the line.
    lay, config = _reference_boat().layout, _boat()[1].solve
    span = simulator.largest_span_m(lay)
    rings = len(lay.ring_part)
    real = engines.captive_solve

    def zeros(*args, **kwargs):
        solved = real(*args, **kwargs)
        return solved._replace(gamma=np.zeros_like(solved.gamma))

    monkeypatch.setattr(engines, "captive_solve", zeros)

    def test(gamma):
        return engines.fp32_test(lay, config, span, 6.0, lambda nu, angles, *, pose: _run_of(gamma))

    assert test(np.zeros(rings)) == 0.0
    assert test(np.full(rings, -3e-9)) == 3e-9
    assert test(np.linspace(0.0, 0.2, rings)) == pytest.approx(0.2)


@pytest.mark.gpu
def test_an_fp32_difference_above_the_band_gives_a_build_note(gpu, monkeypatch):
    # Decision 14: above `KERNEL_BAND` each result of the simulator gets the build note
    # `FP32_LINE` (ruling H13). The difference is made large by a test value of `band_error`.
    from hydrosandbox.solver.device import compare

    monkeypatch.setattr(compare, "band_error", lambda device, reference: 3e-4)
    vessel, mesh, _ = _boat()
    no_core = dataclasses.replace(mesh.solve, wake_core=0.0)
    sim = hs.build(vessel, mesh, no_core)
    assert sim.fp32_difference == 3e-4
    fp32 = simulator.FP32_LINE.format(value=3e-4)
    assert fp32 == "fp32 test solve differs from fp64 by 3.0e-04 (above 2e-05)"
    (note,) = sim._engine.health_lines  # pyright: ignore[reportPrivateUsage]
    assert note.kind == simulator.FP32_DIFFERS_KIND and note.origin == "build"
    assert note.text == fp32 and note.subject == ()
    assert note.number == pytest.approx(3e-4 - KERNEL_BAND, rel=1e-12)
    junction = tuple(note.text for note in simulator.junction_without_core(mesh, no_core))
    turn = {FL.surge: 6.0, FL.yaw_rate: 0.1}
    # The order of the lines is not a contract (question 24): the texts, in any order.
    assert sorted(sim.captive(turn).health) == sorted(
        (simulator.ROTATION_WITH_STRAIGHT_WAKE, *junction, fp32))
    run = sim.prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=0.01))
    assert sorted(run.health) == sorted((*junction, fp32))


@pytest.mark.gpu
def test_the_gpu_engine_runs_no_reference_function_after_its_build(gpu, monkeypatch):
    # Ruling P23: after the build (whose test solve runs one reference captive solve), a
    # captive and a prescribed case of the GPU engine call neither `captive_solve` nor `march`.
    sim = _device_boat()

    def refused(*args, **kwargs):
        raise AssertionError("a reference function ran on the GPU engine")

    monkeypatch.setattr(engines, "captive_solve", refused)
    monkeypatch.setattr(engines, "march", refused)
    assert sim.captive({FL.surge: 6.0}).made_by["engine"] == "warp-fp32"
    run = sim.prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=0.01))
    assert run.time_s is not None and len(run.time_s) == 3


def _leeway(degrees: float) -> dict[Quantity, float]:
    """The body velocities of the boat at 6 m/s with a leeway of `degrees` (sway to port)."""
    leeway = math.radians(degrees)
    return {FL.surge: 6.0 * math.cos(leeway), FL.sway: -6.0 * math.sin(leeway)}


def _largest_force(result: hs.Result, vessel) -> float:
    """The largest part force magnitude of `result` (N), over its steps."""
    return max(float(np.linalg.norm(result.loads.of(part).wrench_body[..., :3], axis=-1).max())
               for part in vessel.lifting_parts())


FLOW_LINE = "flow from the trailing edge of elevator, rudder: outside the lattice model"
"""The health line of design 19.29 for the two parts on the aft yaw joint of the reference
boat (`sim.validity`), the same text on the two engines."""


@pytest.mark.gpu
def test_a_captive_case_past_90_degrees_has_the_flow_line_on_the_two_engines(gpu):
    # Design 19.29: when the flow is more than 90 degrees from the chord of a part, with the
    # joint angle counted with its sign, the result has the line of `sim.validity` on the two
    # engines. The reference boat at 6 m/s with a leeway of 85 degrees (sway to port) and the
    # aft yaw joint at +0.35 rad (its servo limit; 105 degrees at the aft parts).
    vessel, _, _ = _boat()
    yaw = vessel.thing("yaw", hs.Joint).angle
    motion = _leeway(85.0)
    far = hs.Captive(motion, {yaw: 0.35})
    device, reference = _device_boat().captive(far), _reference_boat().captive(far)
    assert reference.health == (FLOW_LINE,)
    # The GPU solve does not converge there (design 19.28): it also has its residual line.
    assert sorted(line.kind.name for line in device.health_lines) == sorted(
        (FLOW_FROM_TRAILING_EDGE_KIND.name, SOLVE_RESIDUAL_KIND.name))
    (flow,) = [line for line in device.health_lines
               if line.kind == FLOW_FROM_TRAILING_EDGE_KIND]
    assert flow.text == FLOW_LINE
    (residual,) = [line for line in device.health_lines if line.kind == SOLVE_RESIDUAL_KIND]
    assert residual.number is not None and residual.number > 0.0
    # Why the line is there: the largest part force of the reference is more than 100 times
    # that of the same leeway with no joint angle (measured 8.3e6 N against 3.8e3 N).
    straight = hs.Captive(motion)
    normal = _reference_boat().captive(straight)
    assert _largest_force(reference, vessel) > 100.0 * _largest_force(normal, vessel)
    # The other sign of the yaw angle (65 degrees) and no joint angle (85 degrees) are in the
    # run band on the two engines with no line.
    other = hs.Captive(motion, {yaw: -0.35})
    _same_form(_device_boat().captive(other), _reference_boat().captive(other), vessel)
    assert _device_boat().captive(other).health == ()
    _same_form(_device_boat().captive(straight), normal, vessel)
    assert normal.health == ()


@pytest.mark.gpu
def test_a_march_inside_90_degrees_is_in_the_run_band(gpu):
    # Inside 90 degrees (design 19.29): the boat at 6 m/s with a leeway of 85 degrees and the
    # aft yaw joint held at -0.35 rad (64.9 degrees at the aft parts), 40 steps: in the run
    # band on the two engines with no line (measured: force 7.4e-7, moment 2.0e-6).
    vessel, _, _ = _boat()
    device = _device_boat().prescribed(_marches()["inside"])
    reference = _reference_march("inside")
    assert device.time_s is not None and len(device.time_s) == 40
    _same_form(device, reference, vessel)
    assert device.health == ()


PAST_STEPS = 20
"""The steps of the march past 90 degrees: at 95.1 degrees the largest part force is 2.6e3 N
after 5 steps, 7.0e5 N after 10 and 6.4e7 N after 20 on the two engines
(`final-fix/march_gap_probe.log` of the run records of the Warp plan; equal on two runs)."""


def _marches() -> dict[str, hs.Prescribed]:
    """The marches of the reference boat that the two engines run.

    - "form": a sway and a heave sine, a flap sine and a gust, 40 steps.
    - "inside": 6 m/s with a leeway of 85 degrees and the aft yaw joint held at -0.35 rad
      (64.9 degrees at the aft parts), 40 steps.
    - "past": a leeway of 75 degrees and the yaw joint held at +0.35 rad (95.1 degrees at the
      aft parts), `PAST_STEPS` steps. "past straight": the same leeway with no joint angle.
    """
    vessel, _, _ = _boat()
    past_s = (PAST_STEPS - 1) * 0.005
    return {
        "form": hs.Prescribed(
            {FL.surge: 6.0, FL.sway: hs.Sine(0.0, 0.5, 4.0),
             FL.heave: hs.Sine(0.1, 0.3, 6.0, 0.4)},
            {vessel.thing("flap_port", hs.Flap).angle: hs.Sine(0.0, 0.1, 5.0)},
            duration_s=39 * 0.005,
            gust=hs.SineGust(amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=2.0,
                             along=(2.0, 0.0, 0.0), phase_rad=0.5),
        ),
        "inside": hs.Prescribed(_leeway(85.0), {vessel.thing("yaw", hs.Joint).angle: -0.35}, duration_s=39 * 0.005),
        "past": hs.Prescribed(_leeway(75.0), {vessel.thing("yaw", hs.Joint).angle: 0.35}, duration_s=past_s),
        "past straight": hs.Prescribed(_leeway(75.0), duration_s=past_s),
    }


@stored
def _reference_march(name: str) -> hs.Result:
    """The result of the march `name` of `_marches` on the reference engine (kept in the store
    of `tests/oracle.py`, as `_stored` gives it)."""
    return _stored(_reference_boat().prescribed(_marches()[name]))


STORED_CODE = "stored"
"""The `made_by["code"]` of a stored result (`_stored`)."""


def _stored(result: hs.Result) -> hs.Result:
    """`result` as the store keeps it: a copy (`Result.__getstate__`: the centre of gravity is
    made, with no resolver and no craft), so a result made in the session and a result read from
    the store have the same fields (`pytest --oracle check` compares each field). `step_time_s`
    is 0: a wall time is not a result of the reference. `made_by["code"]` is `STORED_CODE`: the
    code id reads `src/hydrosandbox/solver/device`, which is not in the key of the store
    (`oracle.NOT_KEY`), so a change there must not fail the check."""
    kept = copy.deepcopy(result)
    return dataclasses.replace(kept, step_time_s=0.0,
                               made_by={**kept.made_by, "code": STORED_CODE})


FREE_CONFIGS: dict[str, dict[str, Any]] = {"default": {}, "no free wake": {"free_wake_m": None}}
"""The solve fields of `_surge_result`: the default (the free wake, `free_wake_m` 0) and the
wake of design 19.25 (`free_wake_m` None)."""

SURGE = hs.Prescribed({FL.surge: 6.0}, duration_s=19 * 0.005)
"""The march of `_surge_result`: 6 m/s, 20 steps."""


@stored
def _surge_result(config: str) -> hs.Result:
    """The result of `SURGE` on the reference boat with the solve fields `FREE_CONFIGS[config]`
    on the reference engine (kept in the store of `tests/oracle.py`), as `_reference_march`."""
    craft, mesh, _ = _boat()
    return _stored(
        hs.build(craft, mesh, mesh.solve.with_(engine="reference",
                                               **FREE_CONFIGS[config])).prescribed(SURGE)
    )


@pytest.mark.gpu
def test_a_default_build_marches_the_free_wake_on_the_two_engines(gpu):
    # Design 19.31 (the interface; decision 1 of Denis): the free wake is on by default. The
    # reference boat with the default configuration, 6 m/s, 20 steps: the two engines agree in
    # the run band, and the elevator Fz of the last step is not that of `free_wake_m=None`.
    vessel, mesh, _ = _boat()
    assert FREE_CONFIGS["default"] == {} and mesh.solve.free_wake_m == 0.0
    device = hs.build(vessel, mesh, mesh.solve).prescribed(SURGE)
    reference = _surge_result("default")
    fixed = _surge_result("no free wake")
    assert device.time_s is not None and len(device.time_s) == 20
    _same_form(device, reference, vessel)
    assert device.health == reference.health == ()
    elevator = vessel.part("elevator", hs.Foil)
    free_fz = reference.loads.of(elevator).wrench_body[-1, 2]
    fixed_fz = fixed.loads.of(elevator).wrench_body[-1, 2]
    assert abs(free_fz - fixed_fz) > 1e-3, (free_fz, fixed_fz)


@pytest.mark.gpu
def test_a_march_past_90_degrees_has_the_flow_line_on_the_two_engines(gpu):
    # Design 19.29. The boat at 6 m/s with a leeway of 75 degrees and the aft yaw joint held
    # at +0.35 rad (95.1 degrees at the aft parts): the loads grow step by step (3.9e21 N after
    # 80 steps), the solve converges, and the engines give no line of their own. The simulator
    # gives the line of `sim.validity` for each step; the run goes on (design 6, rule 13).
    vessel, _, _ = _boat()
    cases = _marches()
    device = _device_boat()
    runs = {"warp": (device.prescribed(cases["past straight"]), device.prescribed(cases["past"])),
            "reference": (_reference_march("past straight"), _reference_march("past"))}
    for engine, (normal, far) in runs.items():
        assert far.time_s is not None and len(far.time_s) == PAST_STEPS, engine
        assert _largest_force(far, vessel) > 100.0 * _largest_force(normal, vessel), engine
        assert far.health == (f"steps 0 to {PAST_STEPS - 1}: {FLOW_LINE}",), engine
        assert normal.health == (), engine


def test_a_march_and_its_host_lines_count_from_the_same_step():
    """Design 19.46, ruling H3: the step of a line of the engine (a step of the march) and the
    step of a host line (the row of the result) count from the same step 0. The reference boat
    goes back from step 3 (surge -1 m/s): the engine gives `NO_FORWARD_MOTION` and the simulator
    gives the flow line of `sim.validity` from that step, so the two groups start at step 3."""
    from hydrosandbox.health import grouped
    from hydrosandbox.sim.validity import FLOW_FROM_TRAILING_EDGE_KIND
    from hydrosandbox.solver.reference.step import NO_FORWARD_MOTION_KIND

    dt = _boat()[2].dt_s
    case = hs.Prescribed({FL.surge: hs.Step(6.0, -1.0, at_s=2.5 * dt)}, duration_s=5 * dt)
    result = _reference_boat().prescribed(case)
    assert result.time_s is not None and len(result.time_s) == 6
    groups = {group.line.kind: group for group in grouped(result.health_lines)}
    engine, host = groups[NO_FORWARD_MOTION_KIND], groups[FLOW_FROM_TRAILING_EDGE_KIND]
    assert (engine.first, engine.last, engine.count) == (3, 5, 3)
    assert (host.first, host.last, host.count) == (3, 5, 3)


@pytest.mark.gpu
def test_a_march_that_stops_on_a_fault_has_the_flow_line_for_the_steps_it_made(gpu):
    # Design 19.29 with design 19.28 ("Limits"): at 100.1 degrees at the aft parts (a leeway of
    # 80 degrees, the yaw joint at +0.35 rad) the fp32 values of the GPU march overflow and the
    # march stops with a fault (measured: step 33, the fault `not_a_number` of gamma at the step
    # after the last step made). The line of the simulator is for the steps that the march made.
    vessel, _, _ = _boat()
    case = hs.Prescribed(_leeway(80.0), {vessel.thing("yaw", hs.Joint).angle: 0.35}, duration_s=59 * 0.005)
    result = _device_boat().prescribed(case)
    assert result.time_s is not None
    made = len(result.time_s)
    assert 5 < made < 60
    from hydrosandbox.health import grouped
    from hydrosandbox.sim.validity import FLOW_FROM_TRAILING_EDGE_KIND
    from hydrosandbox.solver.reference.step import NOT_A_NUMBER_KIND

    (fault,) = [line for line in result.health_lines if line.kind.fault]
    assert (fault.kind, fault.subject, fault.step) == (NOT_A_NUMBER_KIND, ("gamma",), made)
    (flow,) = [text for group, text in zip(grouped(result.health_lines), result.health,
                                           strict=True)
               if group.line.kind == FLOW_FROM_TRAILING_EDGE_KIND]
    assert flow == f"steps 0 to {made - 1}: {FLOW_LINE}"


@pytest.mark.gpu
def test_a_craft_with_no_junction_has_the_same_form_on_the_two_engines(gpu):
    # Ruling P30 (final review, M1): the seven craft of the device tests each have a junction.
    # A lone rectangular wing has none (a patch of size 0, one part): a captive case at an
    # incidence of 4 degrees and a march of 10 steps with a heave, on the default engine and on
    # the reference.
    vessel, plan = wings.rectangular(aspect_ratio=6.0, chord_m=0.2, chordwise=4, spanwise=12,
                                     speed_ms=6.0)
    mesh = hs.mesh(vessel, plan)
    device = hs.build(vessel, mesh, plan)
    reference = hs.build(vessel, mesh, dataclasses.replace(plan, engine="reference"))
    assert device.engine == "warp" and device.layout.junction_line.shape[0] == 0
    strips = len(reference.layout.te_ring)
    alpha = math.radians(4.0)
    surge, heave = 6.0 * math.cos(alpha), 6.0 * math.sin(alpha)
    captive = hs.Captive({FL.surge: surge, FL.heave: heave})
    _same_form(device.captive(captive), reference.captive(captive), vessel, strips)
    march = hs.Prescribed({FL.surge: surge, FL.heave: hs.Sine(heave, 0.2, 3.0)},
                          duration_s=9 * plan.dt_s)
    run, oracle = device.prescribed(march), reference.prescribed(march)
    assert run.time_s is not None and len(run.time_s) == 10
    _same_form(run, oracle, vessel, strips)
    assert run.health == ()


def test_the_reference_engine_runs_the_reference_functions(monkeypatch):
    # The reference path calls `captive_solve` and `march`; the GPU path does not (the test
    # above). A spy counts the calls.
    seen = []
    real_solve, real_march = engines.captive_solve, engines.march

    def solve(*args, **kwargs):
        seen.append("captive_solve")
        return real_solve(*args, **kwargs)

    def march(*args, **kwargs):
        seen.append("march")
        return real_march(*args, **kwargs)

    monkeypatch.setattr(engines, "captive_solve", solve)
    monkeypatch.setattr(engines, "march", march)
    sim = _reference_boat()
    sim.captive({FL.surge: 6.0})
    sim.prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=0.005))
    assert seen == ["captive_solve", "march"]


def test_with_no_cuda_device_the_default_build_names_the_reference_engine():
    # Review focus 5 (design 19.27, decision 2): with the device hidden, the default build raises
    # `NoDevice` that names `engine="reference"` and the site of the call; the reference engine,
    # `hs.describe` and `hs.mesh` work.
    code = ("import dataclasses\n"
            "import sys\n"
            "import hydrosandbox as hs\n" + BUILD_BOAT +
            "try:\n"
            "    hs.build(vessel, mesh, config)\n"
            "except hs.NoDevice as error:\n"
            "    assert 'engine=\"reference\"' in str(error), str(error)\n"
            "    assert error.data['cuda_devices'] == [], error.data\n"
            "    assert error.data['site'].startswith('<string>:'), error.data\n"
            "else:\n"
            "    raise SystemExit(1)\n"
            "sim = hs.build(vessel, mesh, dataclasses.replace(config, engine='reference'))\n"
            "assert sim.captive({hs.flight.surge: 6.0}).total_wrench_body[2] < 0.0\n"
            "print(str(hs.describe(vessel, plan))[:10])\n")
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="")
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                          check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip()


def _junction_notes(result: hs.Jacobian | hs.LinearModel) -> list[tuple[str, str]]:
    """The text and the origin of each line of `JUNCTION_WITHOUT_CORE_KIND` of `result`."""
    return [(line.text, line.origin) for line in result.health_lines
            if line.kind == simulator.JUNCTION_WITHOUT_CORE_KIND]


@pytest.mark.gpu
def test_wake_core_0_with_a_junction_gives_the_line_in_the_trim_and_the_flight(gpu):
    # Ruling of Denis (2026-11-27): `wake_core` 0 on a craft with a welded junction is not a
    # supported state. Each public path gives the line of `junction_without_core`, one time:
    # the trim (`Trim.health`), `linearize` (`Jacobian.health`, a build note), the linear model
    # (the lines of its Jacobian) and each step of `advance` (`Outputs.health`). The captive
    # and the prescribed results are in
    # `test_the_simulator_gives_its_health_lines_on_the_gpu_engine`.
    from trim_craft import boat_craft, boat_solve, solve

    no_core = boat_solve(wake_core=0.0)
    craft = boat_craft(settings=no_core)
    sim = craft.sim
    (note,) = simulator.junction_without_core(sim.mesh, no_core)
    line = note.text
    trim = solve(craft).trim
    print(f"\ntrim health: {trim.health}")
    assert trim.health.count(line) == 1
    jac = sim.linearize(trim)
    print(f"jacobian health: {jac.health}")
    assert jac.health.count(line) == 1 and _junction_notes(jac) == [(line, "build")]
    model = sim.linear_model(trim)
    assert model.health.count(line) == 1 and _junction_notes(model) == [(line, "build")]
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    for _ in range(3):
        out = sim.advance(state, command, outside=push)
        assert out.stepped and out.health == (line,), out.health
