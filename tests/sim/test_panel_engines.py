"""The moving panel on the Warp engine against the reference engine (SiFly design 8.4, "Warp
engine"; E-1).

The device geometry kernel gives the signed arm of a panel ring (design 8.3, `ring_arm_sign`).
A craft with no panel keeps the bits of its device arm: `tests/data/flap_wing_arm.npy` is a copy
of the device `flap_arm_m` of `tests/lattice_hinge.flap_wing(4)` made before the kernel change
(`_flap_wing_arm`; to write it again: `np.save(path, _flap_wing_arm(gpu))`).

The craft is the panel wing of `tests/panel_wing.py` with its formula table (part A of the lift
corrections, the default `lift`; also no table in the seam steps with turning panels) in
unbounded water (`free_surface="none"`).

The bands (design E-1: the bands of the existing engine-pair tests, no new number):

- Part forces and moments: `RUN_BAND` (1e-4, `solver/device/compare.py:17`) by the rule of
  `_same_form` (`tests/sim/test_engine.py:157-159`): the largest difference of a force (moment)
  component of a part over the largest force (moment) magnitude of a part in the run.
- Panel and flap moments (`flap_moment_nm`, the check value of the lattice): `ENGINE_BAND`
  (2e-4, `tests/sim/test_advance_flap_load.py:39`) by the rule of
  `test_the_two_engines_agree` (`tests/sim/test_advance_flap_load.py:256-257`): the largest
  difference over the largest absolute value of the reference.

A captive case gives no flap moment on either engine (`EngineRun` has none), so the panel
moments of a captive case come from two seam steps of a new state at the same velocities and
angles on each engine (the steps of `test_the_two_engines_agree`). A captive case has no panel
rate, so the sign of the arm has no effect on it: the seam steps with turning panels
(`test_reference_against_warp_with_turning_panels`) and the march test the sign.

The tests that run the GPU engine have the marker `gpu`. Body axes: +x forward, +y starboard,
+z down."""

from __future__ import annotations

import dataclasses
import math
import time
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from lattice_hinge import flap_wing_mesh
from panel_wing import SPEED_MS, formula_table, panel_craft, panel_solve, tail_craft
from sim.test_advance_flap_load import ENGINE_BAND
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.handles import Signal
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.simulator import default_wake_length_m
from hydrosandbox.sim.trim import context_of, flow_state_of, settle
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.compare import KERNEL_BAND, RUN_BAND, band_error
from hydrosandbox.solver.device.geometry import (
    StepGeometry,
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.solver.reference.step import FlowSettings

FLAP_WING_ARM = Path(__file__).parents[1] / "data" / "flap_wing_arm.npy"
"""The device `flap_arm_m` of `flap_wing(4)` before the kernel change of the signed arm."""
NU = np.array([6.0, 0.2, 0.3, 0.1, 0.2, 0.05])
"""The body velocities of the geometry cases (m/s, rad/s): plain values of the tests."""
ANGLE_RAD = 0.05
"""The flap or panel angle of the geometry cases: a plain value of the tests."""
FL = hs.flight
VELOCITIES = (FL.surge, FL.sway, FL.heave, FL.roll_rate, FL.pitch_rate, FL.yaw_rate)
INCIDENCE_RAD = math.radians(2.0)
"""The incidence of the captive cases and the seam steps (the case of
`tests/sim/test_advance_flap_load.py:239`): with no incidence the wing at 0 deg has no lift, and
the band of a run is relative to its largest load."""
NU_CASE = np.array([SPEED_MS, 0.0, SPEED_MS * math.sin(INCIDENCE_RAD), 0.0, 0.0, 0.0])
CAPTIVE_DEG = {"0": (0.0, 0.0), "+10": (10.0, 10.0), "-20": (-20.0, -20.0),
               "differential": (10.0, -10.0)}
"""The angles (port, starboard) of the two panels of the captive cases, deg (the brief)."""
TURN_STEPS = 12
TURN_RAD = (0.1, -0.05)
"""The seam steps with turning panels: the angles (port, starboard) go from 0 to `TURN_RAD` in
equal parts over `TURN_STEPS` steps (plain values of the tests: about 1 rad/s and 0.5 rad/s)."""


def _device_geometry(gpu: Any, lay: Layout, angles: dict[Signal, float], dt_s: float
                     ) -> StepGeometry:
    """The geometry phase on the device of a first step at `NU` and `angles` (`write_inputs`,
    then `launch_geometry`), with the settings of `tests/solver/device/cases.craft`."""
    settings = FlowSettings(dt_s=dt_s, te_fraction=0.2,
                            wake_length_m=default_wake_length_m(lay), density_kgm3=1025.0,
                            wake_core=1.0, free_wake_m=None, free_surface="none")
    dl = device_layout(lay, gpu)
    inputs = step_inputs(dl, gpu)
    write_inputs(inputs, lay, NU, angles, {}, settings, 0.0, True)
    out = step_geometry(dl, gpu)
    launch_geometry(dl, inputs, out, gpu)
    return out


def _flap_wing_arm(gpu: Any) -> np.ndarray:
    """The device `flap_arm_m` (R,) fp32 of `flap_wing(4)` at the flap angle `ANGLE_RAD`."""
    craft, mesh, signal = flap_wing_mesh(4)
    lay = layout(craft, mesh)
    out = _device_geometry(gpu, lay, {signal: ANGLE_RAD}, mesh.solve.dt_s)
    return out.flap_arm_m.numpy()


@pytest.mark.gpu
def test_the_device_geometry_has_the_signed_arm(gpu):
    # The rule of `tests/solver/device/test_geometry.py:73-74` for the field `flap_arm_m`:
    # `band_error <= KERNEL_BAND` against the reference geometry.
    craft = panel_craft()
    mesh = hs.mesh_unchecked(craft, panel_solve())
    lay = layout(craft, mesh)
    angles = {craft.thing(name, hs.MovingPanel).angle: ANGLE_RAD
              for name in ("panel_p", "panel_s")}
    found = _device_geometry(gpu, lay, angles, mesh.solve.dt_s).flap_arm_m.numpy()
    expected = lay.geometry(angles).flap_arm_m
    assert band_error(found, expected) <= KERNEL_BAND
    ahead = lay.ring_arm_sign < 0.0
    behind = (lay.ring_flap >= 0) & ~ahead
    assert ahead.any() and behind.any()
    assert np.all(found[ahead] < 0.0)
    assert np.all(found[behind] > 0.0)


@pytest.mark.gpu
def test_the_device_arm_of_a_craft_with_no_panel_keeps_its_bits(gpu):
    found = _flap_wing_arm(gpu)
    kept = np.load(FLAP_WING_ARM)
    assert found.dtype == kept.dtype == np.float32
    assert np.any(found > 0.0)
    assert np.array_equal(found, kept)


# The engine pairs.

def _solve(engine: str, *, lift: str, flapped_tail: bool = False) -> hs.Solve:
    """The solve of the panel wing on `engine`: with `lift` `"none"` no table, else the formula
    table and that `lift` (`"factors"`: part A). With the flapped tail: also the formula table
    with the hinge of the tail flap (0.7), and the lattice lift."""
    solve = panel_solve().with_(free_surface="none", engine=engine)
    if lift == "none":
        return solve
    made = (formula_table(),)
    if not flapped_tail:
        return solve.with_(tables=made, lift=lift)
    # The formula table has no lift change with the flap (`tests/table_fixture.py`), and the
    # lift fit of part A refuses that (`tau_v` 0): the lattice lift, with the section drag.
    hinged = dataclasses.replace(make_table(hinge=0.7), section=made[0].section,
                                 name=made[0].name)
    return solve.with_(tables=(*made, hinged), lift="lattice")


@cache
def _sim(engine: str, *, lift: str = "factors", flapped_tail: bool = False,
         tail: bool = False) -> tuple[hs.Craft, hs.Simulator]:
    """The craft and its simulator on `engine`: the panel wing, with the flapped tail
    (`panel_craft(flapped_tail=True)`) or with the tail with no flap (`tail_craft`)."""
    craft = tail_craft() if tail else panel_craft(flapped_tail=flapped_tail)
    solve = _solve(engine, lift=lift, flapped_tail=flapped_tail)
    return craft, hs.build(craft, hs.mesh_unchecked(craft, solve), solve)


def _panel_angles(craft: hs.Craft, port_rad: float, stbd_rad: float) -> dict[Signal, float]:
    return {craft.thing("panel_p", hs.MovingPanel).angle: port_rad,
            craft.thing("panel_s", hs.MovingPanel).angle: stbd_rad}


def _run_errors(device: np.ndarray, reference: np.ndarray) -> tuple[float, float]:
    """The errors of the rule of `_same_form` (`tests/sim/test_engine.py:157-159`) of the part
    wrenches (..., parts, 6) of the two engines: (force, moment)."""
    out = []
    for cut in (slice(0, 3), slice(3, 6)):
        a, b = device[..., cut], reference[..., cut]
        out.append(float(np.abs(a - b).max()) / float(np.linalg.norm(b, axis=-1).max()))
    return out[0], out[1]


def _moment_error(device: np.ndarray, reference: np.ndarray) -> float:
    """The error of the rule of `tests/sim/test_advance_flap_load.py:256-257` of the flap
    moments."""
    assert np.all(np.isfinite(device)) and np.all(reference != 0.0)
    return float(np.abs(device - reference).max()) / float(np.abs(reference).max())


def _captive_pair(angles_of, flapped_tail: bool) -> tuple[float, float]:
    """The captive case at `NU_CASE` and the angles `angles_of(craft)` on the two engines: the
    same health, and the errors of the part wrenches."""
    wrenches = []
    for engine in ("warp", "reference"):
        craft, sim = _sim(engine, flapped_tail=flapped_tail)
        result = sim.captive(hs.Captive(dict(zip(VELOCITIES, NU_CASE.tolist(), strict=True)),
                                        angles_of(craft)))
        wrenches.append((result, np.stack([result.loads.of(part).wrench_body
                                           for part in craft.lifting_parts()])))
    (device, a), (reference, b) = wrenches
    assert device.health == reference.health
    return _run_errors(a, b)


def _seam_steps(engine: str, angles: list[dict[Signal, float]], *, lift: str = "factors",
                flapped_tail: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Seam steps of a new state at `NU_CASE`, one step for each item of `angles`: the part
    wrenches (K, parts, 6) and the flap moments (K, F) of each step."""
    _, sim = _sim(engine, lift=lift, flapped_tail=flapped_tail)
    seam = sim._engine  # pyright: ignore[reportPrivateUsage]
    state = seam.new_state()
    wrench, moments = [], []
    for item in angles:
        step = seam.step(state, NU_CASE, item, Calm(None))
        assert isinstance(step, EngineStep)
        assert step.part_wrench is not None and step.flap_moment_nm is not None
        wrench.append(np.array(step.part_wrench))
        moments.append(np.array(step.flap_moment_nm))
    return np.stack(wrench), np.stack(moments)


@pytest.mark.gpu
@pytest.mark.parametrize("case", list(CAPTIVE_DEG))
def test_reference_against_warp_captive(gpu, case):
    port_deg, stbd_deg = CAPTIVE_DEG[case]

    def angles_of(craft: hs.Craft) -> dict[Signal, float]:
        return _panel_angles(craft, math.radians(port_deg), math.radians(stbd_deg))

    force, moment = _captive_pair(angles_of, flapped_tail=False)
    craft, _ = _sim("warp")
    two = [angles_of(craft)] * 2
    _, device = _seam_steps("warp", two)
    _, reference = _seam_steps("reference", two)
    error = _moment_error(device[-1], reference[-1])
    print(f"\n{case}: force {force:.2e}, moment {moment:.2e}; panel moments warp "
          f"{device[-1].tolist()}, reference {reference[-1].tolist()}, error {error:.2e}")
    assert force <= RUN_BAND and moment <= RUN_BAND
    assert error <= ENGINE_BAND


@pytest.mark.gpu
def test_reference_against_warp_with_a_flapped_tail(gpu):
    def angles_of(craft: hs.Craft) -> dict[Signal, float]:
        five = math.radians(5.0)
        return {**_panel_angles(craft, five, five),
                craft.thing("tail_flap", hs.Flap).angle: -five}

    force, moment = _captive_pair(angles_of, flapped_tail=True)
    craft, _ = _sim("warp", flapped_tail=True)
    two = [angles_of(craft)] * 2
    _, device = _seam_steps("warp", two, flapped_tail=True)
    _, reference = _seam_steps("reference", two, flapped_tail=True)
    error = _moment_error(device[-1], reference[-1])
    print(f"\nforce {force:.2e}, moment {moment:.2e}; flap moments (panel_p, panel_s, "
          f"tail_flap) warp {device[-1].tolist()}, reference {reference[-1].tolist()}, error "
          f"{error:.2e}")
    assert device.shape[-1] == 3
    assert force <= RUN_BAND and moment <= RUN_BAND
    assert error <= ENGINE_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("lift", ["factors", "none"])
def test_reference_against_warp_with_turning_panels(gpu, lift):
    # The panels turn at each step (a panel rate): the rate term of the rings ahead of the pivot
    # has the sign of the arm. With the table the lift kernel writes the onset again with
    # `flap_arm_m` (`_lift_kernels.ring_lift`); with no table the onset of the geometry kernel
    # stays. Not part B: with the formula table its corrections are about 0 (the reference
    # wrenches of "coupled" and "factors" differ by 9e-13 N), so it would show nothing.
    craft, _ = _sim("warp", lift=lift)
    angles = [_panel_angles(craft, *(value * n / (TURN_STEPS - 1) for value in TURN_RAD))
              for n in range(TURN_STEPS)]
    start = time.perf_counter()
    device = _seam_steps("warp", angles, lift=lift)
    reference = _seam_steps("reference", angles, lift=lift)
    force, moment = _run_errors(device[0], reference[0])
    error = _moment_error(device[1], reference[1])
    print(f"\nforce {force:.2e}, moment {moment:.2e}, panel moments {error:.2e} "
          f"({time.perf_counter() - start:.1f} s)")
    assert force <= RUN_BAND and moment <= RUN_BAND
    assert error <= ENGINE_BAND


# The march of `tests/sim/test_panel_reference.py::test_a_march_with_a_panel_step`.

MARCH_STEPS = 200
STEP_AT = 20
COMMAND_RAD = 0.1
"""The march of Task 3: `MARCH_STEPS` steps from the trim at `SPEED_MS` with the body
velocities held; the two panel commands step from the trim value to `COMMAND_RAD` at step
`STEP_AT`."""


@cache
def _warp_march() -> tuple[hs.Craft, hs.Simulator, hs.Trim, tuple[hs.Outputs, ...], float]:
    """The march on the Warp engine (`tail_craft`, the starboard panel command tied to the port
    one): the craft, the simulator, the trim, the outputs of each step and the time of the trim
    and the march, s."""
    start = time.perf_counter()
    craft, sim = _sim("warp", tail=True)
    port = craft.thing("panel_p", hs.MovingPanel)
    stbd = craft.thing("panel_s", hs.MovingPanel)
    problem = sim.trim_problem(motion=hs.STRAIGHT, ties={stbd.command: port.command})
    trim = problem.solve({FL.surge: SPEED_MS})
    first = trim.angles[port.angle]
    state = sim.state(trim, held=VELOCITIES)
    command = sim.command(trim)
    outs = []
    for n in range(MARCH_STEPS):
        value = COMMAND_RAD if n >= STEP_AT else first
        outs.append(sim.advance(state, command.with_(port.command, value)
                                .with_(stbd.command, value)))
    return craft, sim, trim, tuple(outs), time.perf_counter() - start


def _lift_n(craft: hs.Craft, out: hs.Outputs) -> float:
    """The z force of the lattice and the section drag of all lifting parts, N (+z down)."""
    return sum(float(out.loads.of(part).wrench_body[2]) for part in craft.lifting_parts())


@pytest.mark.gpu
def test_a_warp_march_with_a_panel_step(gpu):
    craft, sim, trim, outs, seconds = _warp_march()
    port = craft.thing("panel_p", hs.MovingPanel)
    stbd = craft.thing("panel_s", hs.MovingPanel)
    first = trim.angles[port.angle]
    handles = (*VELOCITIES, port.angle, port.rate, stbd.angle, stbd.rate)
    for n, out in enumerate(outs):
        assert out.stepped, n
        for part in craft.lifting_parts():
            assert np.all(np.isfinite(out.loads.of(part).wrench_body)), (n, part.name)
        assert all(np.isfinite(out[h]) for h in handles), n
        assert all(np.isfinite(v) for v in out.held_wrench.values()), n
        for panel in (port, stbd):
            load = out.flap_load_of(panel)
            assert load.section_nm is None and np.isfinite(load.lattice_nm), n
    angles = np.array([out[port.angle] for out in outs])
    print(f"\ntrim panel {first:.6g} rad; angles at steps {STEP_AT - 1}, {STEP_AT}, "
          f"{STEP_AT + 5}, end: {angles[STEP_AT - 1]:.6g} {angles[STEP_AT]:.6g} "
          f"{angles[STEP_AT + 5]:.6g} {angles[-1]:.9g}; lift {_lift_n(craft, outs[STEP_AT - 1]):.6g}"
          f" -> {_lift_n(craft, outs[-1]):.6g} N ({seconds:.1f} s)")
    assert first < COMMAND_RAD
    # The first-order servo at each step: the law of `hs.FirstOrder`
    # (`sim.actuators.first_order`), `c + (v - c) exp(-dt / tau)` from the angle before the step
    # (the trim angle before step 0), with the tolerance of the servo test
    # `tests/sim/test_advance.py:680` (abs 1e-15).
    dt = sim.solve.dt_s
    tau = next(a.time_constant_s for a in craft.actuators if a.name == "servo_p")
    before = first
    for n, angle in enumerate(angles):
        command = COMMAND_RAD if n >= STEP_AT else first
        assert angle == pytest.approx(command + (before - command) * math.exp(-dt / tau),
                                      abs=1e-15), n
        before = angle
    assert np.array_equal(angles, [out[stbd.angle] for out in outs])
    # More panel angle: more lift up, a force toward -z.
    assert _lift_n(craft, outs[-1]) < _lift_n(craft, outs[STEP_AT - 1])


@pytest.mark.gpu
@pytest.mark.reference_slow
def test_reference_against_warp_march(gpu):
    # The two engines step at the same velocities and angles: those of each step of the Warp
    # march. The Warp side steps a copy of the flow state of its trim; the reference side
    # settles at the point of the Warp trim (`settle`, as `tests/validation/test_trim_engines.py`
    # does), from rest. The Warp steps are the steps of the march (the same flap loads, bit for
    # bit).
    craft, sim, trim, outs, _ = _warp_march()
    start = time.perf_counter()
    lay = sim.layout
    panels = [craft.thing(name, hs.MovingPanel) for name in ("panel_p", "panel_s")]
    rows = [lay.flap_signals.index(panel.angle) for panel in panels]
    wired = [{s: out[s] for s in (*lay.joint_signals, *lay.flap_signals)} for out in outs]
    for out in outs:
        assert np.array_equal([out[h] for h in VELOCITIES], trim.nu)
    seam = sim._engine  # pyright: ignore[reportPrivateUsage]
    flow = seam.copy_state(flow_state_of(trim))
    _, other = _sim("reference", tail=True)
    problem = other.trim_problem(motion=hs.STRAIGHT, ties={panels[1].command: panels[0].command})
    settled_state = context_of(problem).engine.new_state()
    settled = settle(problem, settled_state, trim.nu, trim.angles)
    reference_seam = other._engine  # pyright: ignore[reportPrivateUsage]
    wrench, moments = [], []
    for n, angles in enumerate(wired):
        device = seam.step(flow, trim.nu, angles, Calm(None))
        reference = reference_seam.step(settled_state, trim.nu, angles, Calm(None))
        for step in (device, reference):
            assert step.part_wrench is not None and step.flap_moment_nm is not None
        assert device.flap_moment_nm is not None and reference.flap_moment_nm is not None
        for panel, row in zip(panels, rows, strict=True):
            load = outs[n].flap_load_of(panel)
            assert load.section_nm is None
            assert load.lattice_nm == float(device.flap_moment_nm[row]), n
        wrench.append((np.array(device.part_wrench), np.array(reference.part_wrench)))
        moments.append((np.array(device.flap_moment_nm), np.array(reference.flap_moment_nm)))
    force, moment = _run_errors(np.stack([a for a, _ in wrench]),
                                np.stack([b for _, b in wrench]))
    device_nm = np.stack([a for a, _ in moments])
    reference_nm = np.stack([b for _, b in moments])
    error = _moment_error(device_nm, reference_nm)
    # `flap_load_of` of the panels on a Warp step against the reference step.
    loads = np.array([[outs[n].flap_load_of(panel).lattice_nm for panel in panels]
                      for n in range(MARCH_STEPS)])
    load_error = _moment_error(loads, reference_nm[:, rows])
    print(f"\nreference settled after {settled.steps} steps; force {force:.2e}, moment "
          f"{moment:.2e}, panel moments {error:.2e}, flap_load_of {load_error:.2e} "
          f"({time.perf_counter() - start:.1f} s)")
    assert force <= RUN_BAND and moment <= RUN_BAND
    assert error <= ENGINE_BAND
    assert load_error <= ENGINE_BAND
