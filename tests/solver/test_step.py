"""The step function and the state record of the reference (design 19.25, decisions 1 to 3 and
6 to 8): `step`, `FlowState`, `FlowSettings`, and `march` as a loop over `step` that goes on from
a state."""

import dataclasses
import importlib
import math

import numpy as np
import pytest
from helpers import reference, tee

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.health import texts
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import patch_core, straight_wake, straight_wake_core
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import (
    NO_FORWARD_MOTION,
    NO_WAKE_KIND,
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    StepOutput,
    step,
    straight_step_wake,
)

# The T with the strut 30 mm ahead of the foil trailing edge: a junction with a patch.
LAY = layout(*tee(0.0, strut_x_m=-0.03))

SETTINGS = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=0.4, density_kgm3=1025.0,
                        wake_core=1.0, free_wake_m=None)   # 0.4 m: the wake is cut after about 13 rows at 6 m/s
STEPS = 40


def _nu(steps):
    nu = np.tile([6.0, 0.5, 0.2, 0.0, 0.0, 0.0], (steps, 1))
    nu[10:13, 0] = 0.0          # three steps with no forward motion
    nu[:, 1] += 0.2 * np.sin(np.arange(steps))
    return nu


def _same(a, b):
    for name in ("time_s", "gamma", "part_wrench", "strip_force_n"):
        assert np.array_equal(getattr(a, name), getattr(b, name)), name


def test_the_tee_has_a_patch_and_the_wake_is_cut():
    # The tests below need a junction with a patch and a wake that `wake_length_m` cuts.
    out = march(LAY, MarchInput(_nu(STEPS), ({},) * STEPS, None), SETTINGS)
    assert out.patch_gamma.shape[0] > 0
    rows = len(out.wake_gamma) // len(LAY.te_ring)
    assert 0 < rows < STEPS - 4


@pytest.mark.reference_slow
def test_a_march_in_two_parts_equals_one_march():
    nu = _nu(STEPS)
    whole = march(LAY, MarchInput(nu, ({},) * STEPS, None), SETTINGS)
    for cut in (1, 11, 12, 25):         # 11 and 12: inside the steps with no forward motion
        first = march(LAY, MarchInput(nu[:cut], ({},) * cut, None), SETTINGS)
        second = march(LAY, MarchInput(nu[cut:], ({},) * (STEPS - cut), None), SETTINGS,
                       state=first.state)
        assert second.state is first.state
        for name in ("gamma", "part_wrench", "strip_force_n", "time_s"):
            joined = np.concatenate((getattr(first, name), getattr(second, name)))
            assert np.array_equal(joined, getattr(whole, name)), (cut, name)
        for name in ("wake_corners", "wake_gamma", "patch_corners", "patch_gamma"):
            assert np.array_equal(getattr(second, name), getattr(whole, name)), (cut, name)
        assert np.array_equal(second.geometry.corners, whole.geometry.corners)


def test_a_joint_angle_that_changes_at_the_cut_makes_the_inverse_again():
    # The reference boat: the rake angle is 0 in the first part and 0.03 rad after the cut. The
    # first step of the second part makes the inverse again with the new joint angles.
    vessel, mesh = reference()
    lay = layout(vessel, mesh)
    rake = vessel.thing("rake", hs.Joint).angle
    steps, cut = 10, 5
    nu = np.tile([6.0, 0.3, 0.1, 0.0, 0.0, 0.0], (steps, 1))
    angles = tuple({rake: 0.0 if n < cut else 0.03} for n in range(steps))
    settings = dataclasses.replace(SETTINGS, wake_length_m=3.0)
    whole = march(lay, MarchInput(nu, angles, None), settings)
    first = march(lay, MarchInput(nu[:cut], angles[:cut], None), settings)
    kept = first.state.copy()
    second = march(lay, MarchInput(nu[cut:], angles[cut:], None), settings, state=first.state)
    assert second.state is first.state and second.state.steps_done == steps
    for name in ("gamma", "part_wrench", "strip_force_n", "time_s"):
        joined = np.concatenate((getattr(first, name), getattr(second, name)))
        assert np.array_equal(joined, getattr(whole, name)), name
    for name in ("wake_corners", "wake_gamma", "patch_corners", "patch_gamma"):
        assert np.array_equal(getattr(second, name), getattr(whole, name)), name
    assert np.array_equal(second.geometry.corners, whole.geometry.corners)
    rake_index = lay.joint_signals.index(rake)
    assert kept.inverse_key is not None and second.state.inverse_key is not None
    assert kept.inverse_key[0][rake_index] == 0.0
    assert second.state.inverse_key[0][rake_index] == 0.03
    assert kept.inverse is not None and second.state.inverse is not None
    assert not np.array_equal(kept.inverse, second.state.inverse)


@pytest.mark.reference_slow
def test_steps_one_by_one_equal_the_march():
    nu = _nu(STEPS)
    whole = march(LAY, MarchInput(nu, ({},) * STEPS, None), SETTINGS)
    state = FlowState.start(LAY)
    for n in range(STEPS):
        out = step(LAY, SETTINGS, state, StepInput(nu[n], {}))
        assert isinstance(out, StepOutput)
        assert out.time_s == n * SETTINGS.dt_s
        assert np.array_equal(out.gamma, whole.gamma[n])
        assert np.array_equal(out.loads.part_wrench, whole.part_wrench[n])
    assert state.steps_done == STEPS
    assert np.array_equal(state.wake_rows.reshape(-1, 4, 3), whole.wake_corners)


def test_a_fault_leaves_the_state_as_it_was():
    nu = _nu(8)
    state = FlowState.start(LAY)
    for n in range(5):
        step(LAY, SETTINGS, state, StepInput(nu[n], {}))
    before = state.copy()
    bad = nu[5].copy()
    bad[2] = np.nan
    fault = step(LAY, SETTINGS, state, StepInput(bad, {}))
    assert isinstance(fault, StepFault)
    assert texts(fault.health_lines, steps=False) == ("fault, not a number in nu",)
    assert state.steps_done == before.steps_done == 5
    for name in ("wake_rows", "wake_row_gamma", "gamma", "lead", "flap", "inverse"):
        assert np.array_equal(getattr(state, name), getattr(before, name)), name
    assert state.moved is before.moved and state.no_wake_said == before.no_wake_said
    good = step(LAY, SETTINGS, state, StepInput(nu[5], {}))
    whole = march(LAY, MarchInput(nu[:6], ({},) * 6, None), SETTINGS)
    assert isinstance(good, StepOutput)
    assert np.array_equal(good.gamma, whole.gamma[5])


def test_a_fault_in_the_loads_leaves_the_state_as_it_was(monkeypatch):
    # A gust of 1e160 m/s: gamma is finite, the loads overflow (V x gamma of order 1e320; a surge
    # of 1e200 m/s gives finite loads, as it cuts all wake rows). The surge of 7 m/s moves the
    # aft corners, so the step makes a new inverse before the fault: the state does not keep it.
    # The wake rows, gamma and the stored inverse of the state are those of the copy made before.
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    real, made = step_module.assemble, []

    def counted(*args):
        made.append(1)
        return real(*args)

    monkeypatch.setattr(step_module, "assemble", counted)
    nu = _nu(8)
    state = FlowState.start(LAY)
    for n in range(5):
        step(LAY, SETTINGS, state, StepInput(nu[n], {}))
    before = state.copy()
    made.clear()
    faster = nu[5].copy()
    faster[0] = 7.0

    def gust(points, time_s):
        return np.full(points.shape, 1e160)

    fault = step(LAY, SETTINGS, state, StepInput(faster, {}, gust))
    assert isinstance(fault, StepFault)
    assert texts(fault.health_lines, steps=False) == ("fault, not a number in the loads",)
    assert fault.time_s == 5 * SETTINGS.dt_s
    assert made == [1]                                      # a new inverse, not kept
    assert state.steps_done == 5
    for name in ("wake_rows", "wake_row_gamma", "gamma", "lead", "flap", "inverse"):
        assert np.array_equal(getattr(state, name), getattr(before, name)), name
    assert state.inverse_key is not None and before.inverse_key is not None
    for kept, now in zip(before.inverse_key, state.inverse_key, strict=True):
        assert np.array_equal(kept, now)
    assert state.moved is before.moved and state.no_wake_said == before.no_wake_said
    # The next valid step gives the values of a run that never had the faulted step.
    good = step(LAY, SETTINGS, state, StepInput(nu[5], {}))
    whole = march(LAY, MarchInput(nu[:6], ({},) * 6, None), SETTINGS)
    assert isinstance(good, StepOutput)
    assert np.array_equal(good.gamma, whole.gamma[5])
    assert np.array_equal(good.loads.part_wrench, whole.part_wrench[5])
    assert np.array_equal(state.wake_rows.reshape(-1, 4, 3), whole.wake_corners)


def test_another_wake_core_makes_the_inverse_again():
    # With a junction patch the matrix holds the patch core radii, which come from `wake_core`.
    # A state that goes on with another `wake_core` must not use the stored inverse: the step
    # gives the values of the same step from a state with no stored inverse.
    nu = np.array([6.0, 0.5, 0.2, 0.0, 0.0, 0.0])
    other = dataclasses.replace(SETTINGS, wake_core=2.0)
    state = FlowState.start(LAY)
    for _ in range(5):
        step(LAY, SETTINGS, state, StepInput(nu, {}))
    fresh = state.copy()
    fresh.inverse = fresh.inverse_key = None
    kept = step(LAY, other, state, StepInput(nu, {}))
    made = step(LAY, other, fresh, StepInput(nu, {}))
    assert isinstance(kept, StepOutput) and isinstance(made, StepOutput)
    assert np.array_equal(kept.gamma, made.gamma)
    assert np.array_equal(kept.loads.part_wrench, made.loads.part_wrench)
    assert state.inverse_key is not None and state.inverse_key[2] == 2.0
    assert state.inverse is not None and fresh.inverse is not None
    assert np.array_equal(state.inverse, fresh.inverse)


def test_the_inverse_is_used_again_while_its_key_stays(monkeypatch):
    # Constant nu and angles: the joint angles, the aft-corner offsets and `wake_core` stay, so
    # only the first step and the first step with another `wake_core` assemble the matrix.
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    real, made = step_module.assemble, []

    def counted(*args):
        made.append(1)
        return real(*args)

    monkeypatch.setattr(step_module, "assemble", counted)
    nu = np.array([6.0, 0.5, 0.2, 0.0, 0.0, 0.0])
    state = FlowState.start(LAY)
    for _ in range(4):
        step(LAY, SETTINGS, state, StepInput(nu, {}))
    assert made == [1]
    other = dataclasses.replace(SETTINGS, wake_core=2.0)
    for _ in range(3):
        step(LAY, other, state, StepInput(nu, {}))
    assert made == [1, 1]


def test_the_arrays_of_a_step_output_are_read_only():
    state = FlowState.start(LAY)
    for n, nu in enumerate(_nu(3)):
        out = step(LAY, SETTINGS, state, StepInput(nu, {}))
        assert isinstance(out, StepOutput)
        assert out.patch_gamma.shape[0] > 0, n
        for name in ("gamma", "wake_gamma", "patch_gamma"):
            assert not getattr(out, name).flags.writeable, (n, name)


def test_a_fault_in_a_march_from_a_state_gives_the_absolute_step_number():
    nu = _nu(8)
    first = march(LAY, MarchInput(nu[:5], ({},) * 5, None), SETTINGS)
    bad = nu[5:].copy()
    bad[1, 2] = np.nan
    second = march(LAY, MarchInput(bad, ({},) * 3, None), SETTINGS, state=first.state)
    assert texts(second.health_lines) == ("step 6: fault, not a number in nu",)
    assert second.time_s.shape == (1,) and second.state.steps_done == 6


def test_a_copy_shares_no_array_and_keeps_its_values():
    nu = _nu(12)
    state = FlowState.start(LAY)
    for n in range(6):
        step(LAY, SETTINGS, state, StepInput(nu[n], {}))
    kept = state.copy()
    for name in ("wake_rows", "wake_row_gamma", "gamma", "lead", "flap", "inverse"):
        assert not np.shares_memory(getattr(state, name), getattr(kept, name)), name
    assert state.inverse_key is not None and kept.inverse_key is not None
    for index in (0, 1):                                    # the joint angles, the offsets
        assert not np.shares_memory(state.inverse_key[index], kept.inverse_key[index]), index
        assert np.array_equal(state.inverse_key[index], kept.inverse_key[index]), index
    assert kept.inverse_key[2] == state.inverse_key[2] == SETTINGS.wake_core
    rest = MarchInput(nu[6:], ({},) * 6, None)
    a = march(LAY, rest, SETTINGS, state=state)
    assert kept.steps_done == 6
    b = march(LAY, rest, SETTINGS, state=kept)
    _same(a, b)


def test_a_march_of_no_step_returns_the_state_as_it_was():
    empty = MarchInput(np.zeros((0, 6)), (), None)
    out = march(LAY, empty, SETTINGS)
    assert out.state.steps_done == 0 and out.time_s.shape == (0,)
    first = march(LAY, MarchInput(_nu(4), ({},) * 4, None), SETTINGS)
    rows = first.state.wake_rows.copy()
    again = march(LAY, empty, SETTINGS, state=first.state)
    assert again.state.steps_done == 4 and again.time_s.shape == (0,)
    assert np.array_equal(again.state.wake_rows, rows)
    assert np.array_equal(again.wake_corners, first.wake_corners)


def test_the_health_of_a_step_has_no_step_number():
    nu = _nu(13)
    state = FlowState.start(LAY)
    outs = [step(LAY, SETTINGS, state, StepInput(nu[n], {})) for n in range(13)]
    assert texts(outs[10].health_lines, steps=False) == (NO_FORWARD_MOTION,)
    assert all(line.step is None for line in outs[10].health_lines)
    whole = march(LAY, MarchInput(nu, ({},) * 13, None), SETTINGS)
    assert texts(whole.health_lines) == ("steps 10 to 12: no forward motion, no wake shed",)
    first = march(LAY, MarchInput(nu[:11], ({},) * 11, None), SETTINGS)
    second = march(LAY, MarchInput(nu[11:], ({},) * 2, None), SETTINGS, state=first.state)
    assert texts(first.health_lines) == ("step 10: no forward motion, no wake shed",)
    assert texts(second.health_lines) == ("steps 11 to 12: no forward motion, no wake shed",)


def test_no_wake_is_said_once_for_a_state():
    short = dataclasses.replace(SETTINGS, wake_length_m=0.001)
    nu = np.tile([6.0, 0.0, 0.0, 0.0, 0.0, 0.0], (6, 1))
    first = march(LAY, MarchInput(nu[:3], ({},) * 3, None), short)
    second = march(LAY, MarchInput(nu[3:], ({},) * 3, None), short, state=first.state)
    assert [line.kind for line in first.health_lines] == [NO_WAKE_KIND]
    assert second.health_lines == ()


@pytest.mark.parametrize(("name", "value"), [("dt_s", 0.0), ("wake_length_m", -1.0),
                                             ("density_kgm3", 0.0), ("te_fraction", 0.31),
                                             ("te_fraction", 0.19), ("wake_core", -0.1)])
def test_flow_settings_refuse_a_value_outside_its_range(name, value):
    with pytest.raises(InvalidDefinition, match=name) as caught:
        dataclasses.replace(SETTINGS, **{name: value})
    assert caught.value.data["owner"] == "FlowSettings"
    assert caught.value.data["field"] == name and "test_step.py" in caught.value.message


@pytest.mark.parametrize("name", ["dt_s", "te_fraction", "wake_length_m", "density_kgm3",
                                  "wake_core"])
def test_flow_settings_refuse_a_value_that_is_not_a_finite_number(name):
    with pytest.raises(InvalidDefinition, match=name) as caught:
        FlowSettings(**{**dataclasses.asdict(SETTINGS), "declared_at": "here", name: np.nan})
    assert caught.value.data["owner"] == "FlowSettings" and caught.value.data["field"] == name
    assert "declared at here" in caught.value.message


def test_straight_step_wake_gives_the_arrays_of_the_kernels():
    # The wake of the captive solve: the straight wake from the start corners of the junction,
    # its core radii and the core radii of the patch (design 19.23, rule E).
    geometry = LAY.geometry()
    junction = junction_wake(LAY, geometry)
    assert len(junction.patch_strip) > 0
    nu = np.array([6.0, 0.5, 0.2, 0.0, 0.0, 0.0])
    wake = straight_step_wake(LAY, geometry, junction, nu, 50.0, 1.0)
    corners = straight_wake(junction.lead, -nu[:3], 50.0)
    assert np.array_equal(wake.corners, corners)
    assert wake.core_m is not None and wake.patch_core_m is not None
    assert wake.part is not None and wake.patch_part is not None
    assert np.array_equal(wake.core_m, straight_wake_core(corners, LAY.strip_part, 1.0))
    assert np.array_equal(wake.part, LAY.strip_part)
    assert np.array_equal(wake.patch_core_m, patch_core(junction, geometry.te_nodes, 1.0))
    assert np.array_equal(wake.patch_part, LAY.strip_part[junction.patch_strip])
    assert wake.junction is junction
    plain = straight_step_wake(LAY, geometry, junction, nu, 50.0, 0.0)
    assert np.array_equal(plain.corners, corners) and plain.junction is junction
    assert plain.core_m is None and plain.part is None
    assert plain.patch_core_m is None and plain.patch_part is None


@pytest.mark.parametrize("value, kept", [(None, None), (0, 0.0), (0.4, 0.4), (math.inf, math.inf)])
def test_free_wake_m_is_none_a_length_or_infinity(value, kept):
    settings = dataclasses.replace(SETTINGS, free_wake_m=value)
    assert settings.free_wake_m == kept
    assert kept is None or isinstance(settings.free_wake_m, float)


@pytest.mark.parametrize("bad", [-0.1, -math.inf, math.nan, True, "1"])
def test_a_free_wake_m_that_is_not_a_length_is_refused(bad):
    with pytest.raises(InvalidDefinition) as error:
        dataclasses.replace(SETTINGS, free_wake_m=bad)
    assert error.value.data["field"] == "free_wake_m"
