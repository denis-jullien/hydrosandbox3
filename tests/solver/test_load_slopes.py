"""The slopes of the load of a joint or a flap (`solver.load_slopes`; design
`docs/superpowers/specs/2027-01-01-hydraulic-linear-load-design.md`, sections 3 and 6)."""

import functools
import math

import numpy as np
import pytest
from solver.device import cases

import hydrosandbox as hs
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.solver.load_slopes import (
    LoadSlopes,
    flap_slopes,
    hinge_theory,
    joint_slopes,
)
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    step,
)
from hydrosandbox.validation.analytic import theodorsen
from hydrosandbox.validation.measure import harmonic
from scripts.validate_stage2a import CHORD_M, stand_in
from scripts.validate_stage2a import SPEED_MS as STAND_IN_SPEED_MS

NUDGE_RAD = 1e-4
SPEED_MS = 6.0


def _flown(lay: Layout, settings: FlowSettings, steps: int) -> FlowState:
    state = FlowState.start(lay)
    for _ in range(steps):
        assert isinstance(step(lay, settings, state, _inputs(lay)), StepOutput)
    return state


def _inputs(lay: Layout, signal=None, angle_rad: float = 0.0) -> StepInput:
    nu = np.array([SPEED_MS, 0.1, 0.25, 0.0, 0.0, 0.0])
    return StepInput(nu, {} if signal is None else {signal: angle_rad})


def _pulse(lay, settings, state, signal, load) -> float:
    """The change of `load` in one step for an angle that comes in that step, in N m/rad."""
    made = []
    for side in (1.0, -1.0):
        out = step(lay, settings, state.copy(), _inputs(lay, signal, side * NUDGE_RAD))
        assert isinstance(out, StepOutput)
        made.append(load(out))
    return (made[0] - made[1]) / (2.0 * NUDGE_RAD)


def _sum(slopes: LoadSlopes, dt_s: float) -> float:
    return slopes.per_rad + slopes.per_rad_s / dt_s + slopes.per_rad_s2 / dt_s**2


@pytest.fixture(scope="module")
def boat():
    craft, _, lay, settings = cases.craft("boat")
    state = _flown(lay, settings, 30)
    out = step(lay, settings, state.copy(), _inputs(lay))
    assert isinstance(out, StepOutput)
    return craft, lay, settings, state, out


def test_the_slopes_of_a_joint_give_the_load_of_an_angle_that_comes_in_one_step(boat) -> None:
    """The step feels the angle, the rate `angle / dt` and the acceleration `angle / dt^2` at the
    same time: `K + D / dt + A / dt^2` is the change of the load of the solver itself."""
    craft, lay, settings, state, out = boat
    joints = [t for t in craft.things() if isinstance(t, hs.Joint)]
    assert joints
    for joint in joints:
        place, axis, parts = cases.carried(craft, lay, joint)
        slopes = joint_slopes(lay, out.slope_flow, place, axis, parts)

        def load(o, place=place, axis=axis, parts=parts) -> float:
            wrench = o.loads.part_wrench[parts].sum(axis=0)
            return float((wrench[3:] - np.cross(place, wrench[:3])) @ axis)

        want = _pulse(lay, settings, state, joint.angle, load)
        assert _sum(slopes, settings.dt_s) == pytest.approx(want, rel=0.01)


@pytest.mark.gpu
def test_the_two_engines_give_the_same_slopes_of_a_joint(boat) -> None:
    from hydrosandbox.solver.device.step import DeviceEngine, DeviceStepOutput

    craft, lay, settings, state, out = boat
    engine = DeviceEngine(lay, settings, SPEED_MS, SPEED_MS, "cuda:0", straight_wake_m=30.0)
    there = engine.new_state()
    for _ in range(state.steps_done + 1):
        assert isinstance(engine.step(there, _inputs(lay).nu, {}), DeviceStepOutput)
    flow = engine.slope_flow()
    for joint in (t for t in craft.things() if isinstance(t, hs.Joint)):
        item = cases.carried(craft, lay, joint)
        assert joint_slopes(lay, flow, *item) == pytest.approx(
            joint_slopes(lay, out.slope_flow, *item), rel=2e-3)


RATIO = 0.25


@functools.cache
def _flap_answer(rings: int, k: float) -> complex:
    """The moment of an oscillating flap about its hinge over the flap angle (complex, for each
    metre of span and with `rho = b = V = 1` scales), from the lattice with `rings` along the
    chord: a 2-D stand-in, 3 periods, the last one is read."""
    craft, solve = stand_in(rings, flap=True)
    lay = layout(craft, hs.mesh_unchecked(craft, solve))
    settings = FlowSettings(dt_s=solve.dt_s, te_fraction=0.2, wake_length_m=30.0 * CHORD_M,
                            density_kgm3=1.0, wake_core=0.0, free_wake_m=None)
    omega = 2.0 * k * STAND_IN_SPEED_MS / CHORD_M
    steps = math.floor(6.0 * math.pi / omega / solve.dt_s) + 1
    time_s, state, size = solve.dt_s * np.arange(steps), FlowState.start(lay), 1e-2
    moment = []
    for now in time_s:
        out = step(lay, settings, state, StepInput(
            np.array([STAND_IN_SPEED_MS, 0.0, 0.0, 0.0, 0.0, 0.0]),
            {lay.flap_signals[0]: size * math.sin(omega * now)}))
        assert isinstance(out, StepOutput)
        moment.append(float(out.loads.flap_moment_nm[0]))
    half, span = 0.5 * CHORD_M, float(lay.strip_width_m.sum())
    found = harmonic(time_s, np.array(moment), omega / (2.0 * math.pi)) / (-1j * size)
    return complex(found / (STAND_IN_SPEED_MS**2 * half**2 * span))


@pytest.mark.parametrize("k", [0.5, 1.0])
def test_the_flap_of_the_lattice_goes_to_the_theory_with_more_rings(k: float) -> None:
    """The theory of the flap terms is right, and its signs too: the lattice, which does not know
    it, goes to it. Its distance is halved with 2 times the rings (measured 2027-01-01, a flap of
    0.362 of the chord, k 0.25: 1.71, 1.24, 1.11 and 1.05 times at 4, 8, 16 and 32 rings)."""
    k0, k1, k2 = hinge_theory(RATIO, complex(theodorsen(k)))
    theory = k0 + 1j * k * k1 - k**2 * k2
    coarse, fine = (abs(_flap_answer(rings, k) / theory - 1.0) for rings in (16, 32))   # 32 rings: 2 to 5 s
    assert fine < 0.6 * coarse
    assert fine < 0.2


def test_a_flap_has_the_sum_of_its_wet_strips(boat) -> None:
    """Half the wet width gives half of each slope, and the speed enters with the powers 2, 1, 0."""
    lay = boat[1]
    strips = len(lay.strip_part)
    speed, wet = np.full(strips, SPEED_MS), np.ones(strips)
    full = flap_slopes(lay, 0, RATIO, speed, 1025.0, wet)
    assert all(value < 0.0 for value in full)
    assert flap_slopes(lay, 0, RATIO, speed, 1025.0, 0.5 * wet) == pytest.approx(
        [0.5 * v for v in full])
    assert flap_slopes(lay, 0, RATIO, 2.0 * speed, 1025.0) == pytest.approx(
        [4.0 * full[0], 2.0 * full[1], full[2]])
