import dataclasses
import importlib
import inspect

import numpy as np
import pytest
from helpers import reference as _reference
from helpers import small_reference_boat
from helpers import steady_wrench as _steady_wrench
from helpers import steps_for as _steps_for
from helpers import straight as _straight
from helpers import wing_layout as _wing_layout

import hydrosandbox as hs
from hydrosandbox.health import HealthLine, at_step, texts
from hydrosandbox.mesh.solve import WAKE_CORE
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.loads import loads
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import (
    FAULT_LINE,
    NO_FORWARD_MOTION,
    NO_FORWARD_MOTION_KIND,
    NOT_A_NUMBER_KIND,
    SINGULAR_MATRIX_KIND,
    FlowSettings,
    collocation_onset,
)
from hydrosandbox.solver.reference.wake import StepWake

# dt = c / (N U) for chord 0.1 m, 4 rings, 6 m/s (walree1999 eq. 5.2)
DT = 0.1 / (4 * 6.0)
SETTINGS = FlowSettings(dt_s=DT, te_fraction=0.25, wake_length_m=5.0, density_kgm3=1025.0,
                        wake_core=WAKE_CORE, free_wake_m=None)
SETTINGS_LONG = dataclasses.replace(SETTINGS, wake_length_m=20.0)
SETTINGS_BOAT = FlowSettings(dt_s=0.005, te_fraction=0.25, wake_length_m=3.0, density_kgm3=1025.0,
                             wake_core=WAKE_CORE, free_wake_m=None)


def _faults(out: MarchOutput) -> list[HealthLine]:
    """The fault records of a march."""
    return [line for line in out.health_lines if line.kind.fault]


def _fault(what: str, step: int) -> list[HealthLine]:
    """The fault record of `what` that is not a number at the step `step`."""
    return list(at_step([NOT_A_NUMBER_KIND.line(FAULT_LINE.format(what=what), subject=(what,))],
                        step))


def test_first_step_has_no_wake_and_second_step_sheds_the_last_circulation():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out2 = march(lay, _straight(2, speed=6.0, alpha=np.deg2rad(4.0)), SETTINGS)
    assert out2.wake_gamma.shape == (len(lay.te_ring),)
    np.testing.assert_allclose(out2.wake_gamma, out2.gamma[0, lay.te_ring])      # Eq. 13.142


def test_wake_rows_keep_their_circulation_and_move_with_the_onset():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(6, speed=6.0, alpha=0.05), SETTINGS)
    strips = len(lay.te_ring)
    oldest = out.wake_gamma[-strips:]
    np.testing.assert_allclose(oldest, out.gamma[0, lay.te_ring])
    # the oldest row was shed at step 1 and moved 4 more steps: 4 * U * dt behind where it was made
    assert out.wake_corners[-strips:, :, 0].min() < lay.te_nodes[:, :, 0].min() - 4 * 6.0 * DT


@pytest.mark.reference_slow
def test_impulsive_start_settles_to_the_steady_solution():
    # The march must go to the straight-wake steady solve. A guard, not a band: in 2-D the
    # Wagner function is 1.2 % below 1 after 80 chords (bisplinghoff1955 eq. 5-372 at s = 160)
    # and a wing of finite span settles faster (katz1991 Fig. 13.34), so 1 % at 80 chords. The
    # run stops at 40 chords for the suite time; the error of this wing there is 2.4e-4.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    steady = _steady_wrench(lay, speed=6.0, alpha=np.deg2rad(4.0))
    error = []
    for chords in (10, 20, 40):
        out = march(lay, _straight(_steps_for(chords), 6.0, np.deg2rad(4.0)), SETTINGS_LONG)
        error.append(abs(out.part_wrench[-1].sum(axis=0)[2] / steady[2] - 1.0))
    assert error[0] > error[1] > error[2] and error[2] < 1e-2


def test_lift_after_an_impulsive_start_grows_from_about_half_the_steady_lift():
    # katz1991 §13.7: the lift at t = 0+ "is exactly half of the steady-state lift"; it then
    # grows to the steady value. The exact curve is the band of Task 8. Here: the 2-D stand-in
    # (aspect ratio 2000, 8 rings, one strip; hs.mesh_unchecked), lift over the steady 2-D lift.
    lay = _wing_layout(2000.0, 0.1, 8, 1)
    alpha, speed, rho = np.deg2rad(1.0), 6.0, 1025.0
    out = march(lay, _straight(8 * 10, speed, alpha),
                FlowSettings(dt_s=0.1 / (8 * speed), te_fraction=0.25, wake_length_m=20.0,
                             density_kgm3=rho, wake_core=WAKE_CORE,
                             free_wake_m=None))
    lift = -out.part_wrench[:, 0, 2] * np.cos(alpha) + out.part_wrench[:, 0, 0] * np.sin(alpha)
    ratio = lift / (np.pi * rho * speed**2 * 0.1 * np.sin(alpha) * 200.0)
    assert 0.45 < ratio[4] < 0.75            # after half a chord of travel
    assert np.all(np.diff(ratio[4:]) > 0.0) and ratio[-1] < 1.0


def test_a_stopped_motion_sheds_no_wake_and_reports_it():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.zeros((3, 6)); nu[0, 0] = 6.0; nu[2, 0] = 6.0
    out = march(lay, MarchInput(nu, ({},) * 3, None), SETTINGS)
    assert (NO_FORWARD_MOTION_KIND, 1) in [(line.kind, line.step) for line in out.health_lines]
    assert np.all(np.isfinite(out.gamma))


def test_consecutive_stopped_steps_give_one_health_line():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.zeros((8, 6)); nu[0, 0] = 6.0; nu[4, 0] = 6.0; nu[6:, 0] = 6.0
    out = march(lay, MarchInput(nu, ({},) * 8, None), SETTINGS)
    assert texts(out.health_lines) == ("4 steps from 1 to 5: no forward motion, no wake shed",)


def test_a_march_gives_the_lines_of_each_step():
    # 40 steps with no forward motion at the steps 10, 11 and 12: one record for each step,
    # with the step of the state before the step (ruling H3), and one text for the condition.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.zeros((40, 6)); nu[:, 0] = 6.0; nu[10:13, 0] = 0.0
    out = march(lay, MarchInput(nu, ({},) * 40, None), SETTINGS)
    assert [line.kind for line in out.health_lines] == [NO_FORWARD_MOTION_KIND] * 3
    assert [line.step for line in out.health_lines] == [10, 11, 12]
    assert {line.origin for line in out.health_lines} == {"step"}
    assert texts(out.health_lines) == ("steps 10 to 12: " + NO_FORWARD_MOTION,)


def test_a_not_a_number_stops_the_march_and_keeps_the_steps_before():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.tile([6.0, 0, 0.2, 0, 0, 0], (5, 1)); nu[3, 2] = np.nan
    out = march(lay, MarchInput(nu, ({},) * 5, None), SETTINGS)
    assert out.gamma.shape[0] == 3 and _faults(out) == _fault("nu", 3)


def test_a_not_a_number_in_the_loads_stops_the_march():
    # A gust of 1e160 m/s from step 2: gamma is finite, the forces overflow (V x gamma of order
    # 1e320). The gust does not move the wake, so no wake row is dropped.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.tile([6.0, 0, 0.2, 0, 0, 0], (4, 1))

    def gust(points, time_s):
        return np.full(points.shape, 1e160 if time_s > 1.5 * DT else 0.0)

    out = march(lay, MarchInput(nu, ({},) * 4, gust), SETTINGS)
    assert out.gamma.shape[0] == 2 and np.all(np.isfinite(out.part_wrench))
    assert texts(out.health_lines) == ("step 2: fault, not a number in the loads",)


def test_a_wake_shorter_than_one_row_gives_one_health_line():
    # The newest row starts te_fraction U dt = 0.025 m behind the trailing edge: a wake length of
    # 1e-6 m drops each row. The march gives the solution with no wake, and says so once.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(5, 6.0, 0.05), dataclasses.replace(SETTINGS, wake_length_m=1e-6))
    assert out.wake_gamma.shape == (0,)
    assert texts(out.health_lines) == (
        ("step 1: no wake, wake_length_m=1e-06 m is shorter than one wake row "
         "(said once for a run)"),)


def test_wake_longer_than_the_limit_is_dropped():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(60, 6.0, 0.05), dataclasses.replace(SETTINGS, wake_length_m=0.3))
    assert out.wake_corners[:, :, 0].min() > lay.te_nodes[:, :, 0].min() - 0.3 - 2 * 6.0 * DT


@pytest.mark.reference_slow
def test_a_flap_step_gives_more_lift_and_a_moved_leg_changes_its_own_load():
    # A positive flap angle moves the trailing edge down: more lift, Fz more negative.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (40, 1))
    flap = tuple({vessel.thing("flap_port", hs.Flap).angle: 0.05, vessel.thing("flap_stbd", hs.Flap).angle: 0.05} if n >= 10 else {}
                 for n in range(40))
    base = march(lay, MarchInput(nu, ({},) * 40, None), SETTINGS_BOAT)
    with_flap = march(lay, MarchInput(nu, flap, None), SETTINGS_BOAT)
    front = lay.part_names.index(vessel.part("front_foil", hs.Foil).name)
    np.testing.assert_allclose(with_flap.part_wrench[:10], base.part_wrench[:10])
    assert with_flap.part_wrench[-1, front, 2] < base.part_wrench[-1, front, 2]
    # a yaw of the aft leg gives a side force on the rudder (none at zero yaw); the rudder is on
    # the joint yaw, whose signal is p.yaw.angle
    yaw = tuple({vessel.thing("yaw", hs.Joint).angle: 0.05} for _ in range(40))
    turned = march(lay, MarchInput(nu, yaw, None), SETTINGS_BOAT)
    rudder = lay.part_names.index(vessel.part("rudder", hs.Strut).name)
    assert abs(base.part_wrench[-1, rudder, 1]) < 1e-6 * abs(base.part_wrench[-1, front, 2])
    assert abs(turned.part_wrench[-1, rudder, 1]) > 1e-3 * abs(base.part_wrench[-1, front, 2])


def test_onset_subtracts_the_point_velocity_and_a_growing_flap_comes_from_the_lower_side():
    # A growing positive flap angle moves the surface behind the hinge toward the lower side
    # (-normals); the water meets it as if it came from the lower side: + along the kinematic
    # normal. A collocation point that moves with its group: the water meets it at -velocity.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    geo = lay.geometry({vessel.thing("flap_port", hs.Flap).angle: 0.1})
    zero = np.zeros_like(geo.collocation)
    rate = np.where(lay.ring_flap >= 0, 2.0, 0.0)
    flap = collocation_onset(geo, zero, zero, rate)
    np.testing.assert_allclose(flap, (2.0 * geo.flap_arm_m)[:, None] * geo.normals_kinematic)
    assert np.all(np.sum(flap * geo.normals_kinematic, axis=1)[lay.ring_flap >= 0] > 0.0)
    moving = np.tile([0.5, 0.0, -0.2], (len(zero), 1))
    np.testing.assert_array_equal(collocation_onset(geo, zero, moving, np.zeros(len(zero))),
                                  -moving)


def test_matrix_is_made_again_only_when_a_joint_or_the_aft_corners_change(monkeypatch):
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    # the module (the package attribute `step` is the function)
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    calls = []
    real = step_module.assemble

    def counted(*args):
        calls.append(1)
        return real(*args)

    monkeypatch.setattr(step_module, "assemble", counted)
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (4, 1))
    flaps = tuple({vessel.thing("flap_port", hs.Flap).angle: 0.02 * n} for n in range(4))
    march(lay, MarchInput(nu, flaps, None), SETTINGS_BOAT)
    assert len(calls) == 1                       # a flap angle does not change the matrix
    yaws = tuple({vessel.thing("yaw", hs.Joint).angle: 0.02 * n} for n in range(4))
    march(lay, MarchInput(nu, yaws, None), SETTINGS_BOAT)
    assert len(calls) == 1 + 4                   # a joint angle at each step
    faster = nu.copy(); faster[2:, 0] = 7.0
    march(lay, MarchInput(faster, ({},) * 4, None), SETTINGS_BOAT)
    assert len(calls) == 1 + 4 + 2               # the onset at the trailing edge changed once


def test_a_gust_changes_the_onset_on_the_foil_and_does_not_move_the_wake():
    # 2-D stand-in (aspect ratio 2000, 8 x 1, hs.mesh_unchecked). A uniform upward gust w (water
    # velocity -z in body axes) on a level motion U cos(a) gives at the collocation points and
    # at the segment middles the onset of the motion at incidence a: -(U cos a, 0, U sin a). The
    # two runs differ only in the wake: it moves with the body motion, flat in the gust run and
    # tilted by a in the other. A vertical shift h of a vortex changes its normal velocity at the
    # plate by a term of order h^2: of order a^2 = 1e-4 here (measured 2.4e-5). Band 1e-3 of
    # |F|; a gust that is missing at the segment middles would change Fx by about L a (1e-2 |F|).
    lay = _wing_layout(2000.0, 0.1, 8, 1)
    speed, a, steps = 6.0, 0.01, 80
    settings = FlowSettings(dt_s=0.1 / (8 * speed), te_fraction=0.25, wake_length_m=20.0,
                            density_kgm3=1025.0, wake_core=WAKE_CORE,
                            free_wake_m=None)
    w = speed * np.sin(a)

    def gust(points, time_s):
        return np.tile([0.0, 0.0, -w], (len(points), 1))

    level = np.tile([speed * np.cos(a), 0.0, 0.0, 0.0, 0.0, 0.0], (steps, 1))
    incidence = np.tile([speed * np.cos(a), 0.0, speed * np.sin(a), 0.0, 0.0, 0.0], (steps, 1))
    with_gust = march(lay, MarchInput(level, ({},) * steps, gust), settings)
    still = march(lay, MarchInput(level, ({},) * steps, None), settings)
    tilted = march(lay, MarchInput(incidence, ({},) * steps, None), settings)
    np.testing.assert_array_equal(with_gust.wake_corners, still.wake_corners)
    assert np.all(still.part_wrench == 0.0)
    force = with_gust.part_wrench[:, 0, :3]
    reference = tilted.part_wrench[:, 0, :3]
    assert np.abs(force - reference).max() < 1e-3 * np.abs(reference[-1]).max()
    # sign and size: upward gust, lift toward -z; after 10 chords the Wagner function is 0.93
    # (bisplinghoff1955 eq. 5-372 at s = 20) of the steady 2 pi rho U b w for each metre of span
    ratio = -force[-1, 2] / (2.0 * np.pi * 1025.0 * speed * np.cos(a) * 0.05 * w * 200.0)
    assert 0.9 < ratio < 1.0


def test_a_yaw_rate_moves_the_wake_as_water_that_stays_still():
    # Constant nu = (U, 0, 0, 0, 0, r). A point of the water is fixed in the inertial frame; in
    # body axes z = x + i y obeys dz/dt = -U - i r z: z(t) = z_c + (z0 - z_c) exp(-i r t), with
    # z_c = i U / r. The march moves each wake point by the explicit step of the brief
    # (dt times the onset): global error below t dt / 2 * max|z''|, z'' = -i r dz/dt, and
    # |dz/dt| <= U + r |z - 0| (rough bound with |z| <= 1.5 m here).
    lay = _wing_layout(6.0, 0.1, 4, 12)
    speed, rate, steps = 6.0, 1.0, 40
    nu = np.tile([speed, 0.0, 0.0, 0.0, 0.0, rate], (steps, 1))
    out = march(lay, MarchInput(nu, ({},) * steps, None), SETTINGS)
    strips = len(lay.te_ring)
    te = lay.te_nodes[:, 0]
    onset = -(nu[0, :3] + np.cross(nu[0, 3:], te))
    # aft corner 3 of step 0 (design 19.23, rule D): on the node line, here along x; only the
    # part of the onset along x moves it
    start = te + 0.25 * DT * onset * np.array([1.0, 0.0, 0.0])
    # the aft corners of the last step follow the same rule
    np.testing.assert_allclose(out.geometry.corners[lay.te_ring, 3], start, rtol=0.0, atol=1e-15)
    moved = out.wake_corners[-strips:, 3]             # moved at steps 1 to 39
    t = (steps - 1) * DT
    z0 = start[:, 0] + 1j * start[:, 1]
    centre = 1j * speed / rate
    exact = centre + (z0 - centre) * np.exp(-1j * rate * t)
    error = np.abs(moved[:, 0] + 1j * moved[:, 1] - exact)
    bound = t * DT / 2.0 * rate * (speed + rate * 1.5)
    straight = z0 - speed * t
    assert error.max() < bound < 0.05 * np.abs(exact - straight).min()
    np.testing.assert_allclose(moved[:, 2], start[:, 2], rtol=0.0, atol=1e-15)


@pytest.mark.reference_slow
def test_a_yaw_ramp_of_the_aft_leg_adds_side_force_from_the_motion_of_the_rudder(monkeypatch):
    # Rule: a growing yaw angle (about +z at the pivot x = -0.83 m) moves the rudder, which is
    # aft of the pivot, toward port (-y). The water meets its port face faster, so the side
    # force toward +y grows (a positive yaw angle already gives +y). The ramp ends at the angle
    # that the other run holds from the start: the ramp gives more +y force, and the part from
    # the velocity of the collocation points alone is positive.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (30, 1))
    ramp = tuple({vessel.thing("yaw", hs.Joint).angle: 0.05 + (0.002 * (n - 20) if n > 20 else 0.0)} for n in range(30))
    held = tuple({vessel.thing("yaw", hs.Joint).angle: ramp[-1][vessel.thing("yaw", hs.Joint).angle]} for _ in range(30))
    rudder = lay.part_names.index(vessel.part("rudder", hs.Strut).name)
    moving = march(lay, MarchInput(nu, ramp, None), SETTINGS_BOAT).part_wrench[-1, rudder, 1]
    still = march(lay, MarchInput(nu, held, None), SETTINGS_BOAT).part_wrench[-1, rudder, 1]
    assert still > 0.0 and moving > still
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    real = step_module.collocation_onset

    def no_point_motion(geometry, onset, point_velocity, flap_rate, *, lift=None):
        return real(geometry, onset, 0.0 * point_velocity, flap_rate, lift=lift)

    monkeypatch.setattr(step_module, "collocation_onset", no_point_motion)
    without = march(lay, MarchInput(nu, ramp, None), SETTINGS_BOAT).part_wrench[-1, rudder, 1]
    assert moving - without > 1e-2 * still


def test_not_a_number_in_angles_or_in_gamma_and_a_singular_matrix_stop_the_march(monkeypatch):
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (4, 1))
    angles = ({}, {}, {vessel.thing("flap_port", hs.Flap).angle: np.nan}, {})
    out = march(lay, MarchInput(nu, angles, None), SETTINGS_BOAT)
    assert out.gamma.shape[0] == 2 and _faults(out) == _fault("angles", 2)

    def gust(points, time_s):
        return np.full(points.shape, np.nan if time_s > 0.0 else 0.0)

    out = march(lay, MarchInput(nu, ({},) * 4, gust), SETTINGS_BOAT)
    assert out.gamma.shape[0] == 1 and _faults(out) == _fault("gamma", 1)
    assert out.wake_gamma.shape == (0,)                  # the wake of step 0: none
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    monkeypatch.setattr(step_module, "assemble", lambda *args: np.zeros((len(lay.ring_part),) * 2))
    out = march(lay, MarchInput(nu, ({},) * 4, None), SETTINGS_BOAT)
    assert out.gamma.shape[0] == 0
    assert texts(out.health_lines) == ("step 0: fault, singular matrix",)
    (singular,) = [line for line in out.health_lines if line.kind == SINGULAR_MATRIX_KIND]
    assert singular.kind.fault and singular.step == 0


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"angles": ({},) * 2}, "angles"),
        ({"nu": np.zeros((3, 5))}, "nu"),
    ],
)
def test_wrong_inputs_of_the_march_are_refused(change, field):
    # The settings are checked by `FlowSettings` (tests/solver/test_step.py).
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = change.get("nu", np.tile([6.0, 0.0, 0.0, 0.0, 0.0, 0.0], (3, 1)))
    inputs = MarchInput(nu, change.get("angles", ({},) * 3), None)
    with pytest.raises(hs.InvalidDefinition) as caught:
        march(lay, inputs, SETTINGS)
    assert caught.value.data["owner"] == "march"
    assert caught.value.data["field"] == field and "test_march.py" in caught.value.message


def test_march_output_arrays_are_read_only():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(3, 6.0, 0.05), SETTINGS)
    for name in ("time_s", "gamma", "part_wrench", "strip_force_n", "wake_corners", "wake_gamma"):
        assert not getattr(out, name).flags.writeable, name


# Stage 2b, the wake core (design 19.15).


@pytest.mark.reference_slow
def test_wake_core_zero_is_the_march_with_no_core(monkeypatch):
    vessel, lay = small_reference_boat()
    elevator = lay.part_names.index(vessel.part("elevator", hs.Foil).name)
    inputs = MarchInput(np.tile([6.0, 0.0, 0.2, 0.0, 0.0, 0.0], (30, 1)), ({},) * 30, None)
    plain = march(lay, inputs, dataclasses.replace(SETTINGS_BOAT, wake_core=0.0))
    cored = march(lay, inputs, dataclasses.replace(SETTINGS_BOAT, wake_core=1.0))
    # the module (the package attribute `step` is the function)
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    real = step_module.march_wake_core
    monkeypatch.setattr(step_module, "march_wake_core",
                        lambda rows, part, factor: np.zeros_like(real(rows, part, factor)))
    # `wake_core` is also the junction core of the loads (design 19.17, rule C): 0 here.
    real_loads = step_module.loads
    monkeypatch.setattr(step_module, "loads", lambda *args, **kwargs: real_loads(
        *args, **{**kwargs, "junction_core": 0.0}))
    zero_radii = march(lay, inputs, dataclasses.replace(SETTINGS_BOAT, wake_core=1.0))
    assert np.array_equal(zero_radii.part_wrench, plain.part_wrench)
    assert np.array_equal(zero_radii.gamma, plain.gamma)
    # By step 29 the wake of the front foil (0.78 m ahead) reaches the elevator (0.03 m a step).
    assert abs(cored.part_wrench[-1, elevator, 2] - plain.part_wrench[-1, elevator, 2]) > 1e-3


def test_a_march_with_steps_of_no_forward_motion_runs_with_a_core(monkeypatch):
    # Design 19.15, item 6: the newest row has no core on its leading segment, also in a step
    # that sheds no row. The spies keep the wake that the right side and the loads of each step
    # get (item 3: the loads of a step use the radii of its right side; design 19.25, decision
    # 4: the two get the same `StepWake`).
    _, lay = small_reference_boat()
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    real, real_loads = step_module.right_side, step_module.loads
    wakes, load_wakes = [], []

    def spy(geometry, onset, wake, *args, **kwargs):
        wakes.append(wake)
        return real(geometry, onset, wake, *args, **kwargs)

    def loads_spy(*args, **kwargs):
        load_wakes.append(inspect.signature(real_loads).bind(*args, **kwargs).arguments["wake"])
        return real_loads(*args, **kwargs)

    monkeypatch.setattr(step_module, "right_side", spy)
    monkeypatch.setattr(step_module, "loads", loads_spy)
    nu = np.tile([6.0, 0.0, 0.2, 0.0, 0.0, 0.0], (20, 1))
    nu[5:9, 0] = 0.0
    out = march(lay, MarchInput(nu, ({},) * 20, None), SETTINGS_BOAT)
    assert texts(out.health_lines) == ("steps 5 to 8: no forward motion, no wake shed",)
    assert out.part_wrench.shape[0] == 20
    assert np.all(np.isfinite(out.part_wrench)) and np.all(np.isfinite(out.gamma))
    radii = [np.reshape(wake.core_m, (-1, len(lay.te_ring), 4)) for wake in wakes]
    rows = [len(core) for core in radii]
    assert len(radii) == 20 and rows[4:9] == [4] * 5       # steps 5 to 8 shed no row
    for core in radii[1:]:
        assert np.all(core[0, :, 0] == 0.0)                 # the leading segment of row 0
        assert np.all(core[0, :, 1] > 0.0) and np.all(core[1:, :, 0] > 0.0)
    assert len(load_wakes) == 20
    assert all(load_wake is wake for wake, load_wake in zip(wakes, load_wakes, strict=True))


def test_the_right_side_gives_the_wake_core_at_the_collocation_points_of_another_part():
    # Design 19.15, item 3: a wake segment has its core at a collocation point of another part.
    # The independent sum: `segment_velocity` of each wake segment with a radius matrix made
    # here by hand (the radius of the segment where the parts differ, else 0).
    from hydrosandbox.solver.reference.kernels import (
        segment_velocity,
        straight_wake,
        straight_wake_core,
    )
    from hydrosandbox.solver.reference.step import right_side

    vessel, lay = small_reference_boat()
    geo = lay.geometry()
    velocity = np.array([-6.0, 0.0, 0.0])
    onset = np.tile(velocity, (len(lay.ring_part), 1))
    wake = straight_wake(geo.corners[lay.te_ring][:, [3, 2]], velocity, 50.0)
    wake_gamma = np.linspace(0.1, 0.3, len(lay.te_ring))
    core = straight_wake_core(wake, lay.strip_part, 1.0)
    cored = right_side(geo, onset, StepWake(wake, core_m=core, part=lay.strip_part), wake_gamma,
                       point_part=lay.ring_part)
    plain = right_side(geo, onset, StepWake(wake), wake_gamma)
    start = wake.reshape(-1, 3)
    end = np.roll(wake, -1, axis=1).reshape(-1, 3)
    other = lay.ring_part[:, None] != np.repeat(lay.strip_part, 4)[None, :]
    radius = np.where(other, core.reshape(-1)[None, :], 0.0)
    induced = np.einsum("pqx,q->px", segment_velocity(geo.collocation, start, end, core_m=radius),
                        np.repeat(wake_gamma, 4))
    expected = -(np.sum(onset * geo.normals_kinematic, axis=1)
                 + np.sum(induced * geo.normals, axis=1))
    np.testing.assert_allclose(cored, expected, rtol=0.0, atol=1e-12 * np.abs(expected).max())
    elevator = lay.ring_part == lay.part_names.index(vessel.part("elevator", hs.Foil).name)
    assert np.abs(cored[elevator] - plain[elevator]).max() > 1e-3


@pytest.mark.parametrize("wake_length_m, rows", [(1e-6, 0), (0.02, 1)])
def test_a_march_of_two_parts_with_a_core_and_a_wake_of_zero_or_one_row(wake_length_m, rows):
    # The newest row starts te_fraction U dt = 0.0075 m behind the trailing edge and the next row
    # 0.03 m later: 1e-6 m keeps no row, 0.02 m keeps one.
    _, lay = small_reference_boat()
    nu = np.tile([6.0, 0.0, 0.2, 0.0, 0.0, 0.0], (6, 1))
    out = march(lay, MarchInput(nu, ({},) * 6, None),
                dataclasses.replace(SETTINGS_BOAT, wake_length_m=wake_length_m))
    assert out.part_wrench.shape[0] == 6
    assert np.all(np.isfinite(out.part_wrench)) and np.all(np.isfinite(out.gamma))
    assert out.wake_gamma.shape == (rows * len(lay.te_ring),)
    no_wake = (("step 1: no wake, wake_length_m=1e-06 m is shorter than one wake row (said once "
                "for a run)"),)
    assert texts(out.health_lines) == (no_wake if rows == 0 else ())


# Design 19.17, rule C: the junction core of the loads.


def test_the_march_gives_the_loads_the_junction_core_and_the_radii_of_each_step(monkeypatch):
    # The loads make the radii of the bound rings from the geometry that they get: the march
    # gives the loads of each step the geometry of that step (the yaw joint turns the rudder)
    # and `junction_core` = `wake_core`; with `junction_core` 0 the loads of a step differ.
    vessel, lay = small_reference_boat()
    step_module = importlib.import_module("hydrosandbox.solver.reference.step")
    real, seen = step_module.loads, []

    def spy(*args, **kwargs):
        out = real(*args, **kwargs)
        seen.append((args, kwargs, out))
        return out

    monkeypatch.setattr(step_module, "loads", spy)
    yaw = vessel.thing("yaw", hs.Joint).angle
    steps = 8
    nu = np.tile([6.0, 0.5, 0.2, 0.0, 0.0, 0.0], (steps, 1))
    angles = tuple({yaw: 0.02 * n} for n in range(steps))
    for factor in (0.0, 1.0):
        seen.clear()
        march(lay, MarchInput(nu, angles, None),
              dataclasses.replace(SETTINGS_BOAT, wake_core=factor))
        assert len(seen) == steps
        assert all(kwargs["junction_core"] == factor for _, kwargs, _ in seen)
    rudder = lay.ring_part == lay.part_names.index(vessel.part("rudder", hs.Strut).name)
    for n in (1, steps - 1):
        args, kwargs, out = seen[n]
        geometry = args[1]
        turned = lay.geometry(angles[n]).corners
        np.testing.assert_array_equal(geometry.corners[rudder, :2], turned[rudder, :2])
        assert np.abs(turned[rudder] - lay.geometry().corners[rudder]).max() > 1e-3
        plain = loads(*args, **{**kwargs, "junction_core": 0.0})
        assert np.abs(plain.part_wrench - out.part_wrench).max() > 1e-3
