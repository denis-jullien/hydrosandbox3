import importlib

import numpy as np
from helpers import reference as _reference
from helpers import steady_wrench as _steady_wrench
from helpers import steps_for as _steps_for
from helpers import straight as _straight
from helpers import wing_layout as _wing_layout

from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.march import MarchInput, collocation_onset, march

# dt = c / (N U) for chord 0.1 m, 4 rings, 6 m/s (walree1999 eq. 5.2)
DT = 0.1 / (4 * 6.0)
SETTINGS = {"dt_s": DT, "te_fraction": 0.25, "wake_length_m": 5.0, "density_kgm3": 1025.0}
SETTINGS_LONG = {**SETTINGS, "wake_length_m": 20.0}
SETTINGS_BOAT = {"dt_s": 0.005, "te_fraction": 0.25, "wake_length_m": 3.0, "density_kgm3": 1025.0}


def test_first_step_has_no_wake_and_second_step_sheds_the_last_circulation():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out2 = march(lay, _straight(2, speed=6.0, alpha=np.deg2rad(4.0)), **SETTINGS)
    assert out2.wake_gamma.shape == (len(lay.te_ring),)
    np.testing.assert_allclose(out2.wake_gamma, out2.gamma[0, lay.te_ring])      # Eq. 13.142


def test_wake_rows_keep_their_circulation_and_move_with_the_onset():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(6, speed=6.0, alpha=0.05), **SETTINGS)
    strips = len(lay.te_ring)
    oldest = out.wake_gamma[-strips:]
    np.testing.assert_allclose(oldest, out.gamma[0, lay.te_ring])
    # the oldest row was shed at step 1 and moved 4 more steps: 4 * U * dt behind where it was made
    assert out.wake_corners[-strips:, :, 0].min() < lay.te_nodes[:, :, 0].min() - 4 * 6.0 * DT


def test_impulsive_start_settles_to_the_steady_solution():
    # The march must go to the straight-wake steady solve. A guard, not a band: in 2-D the
    # Wagner function is 1.2 % below 1 after 80 chords (bisplinghoff1955 eq. 5-372 at s = 160)
    # and a wing of finite span settles faster (katz1991 Fig. 13.34), so 1 % at 80 chords.
    lay = _wing_layout(6.0, 0.1, 4, 12)
    steady = _steady_wrench(lay, speed=6.0, alpha=np.deg2rad(4.0))
    error = []
    for chords in (20, 40, 80):
        out = march(lay, _straight(_steps_for(chords), 6.0, np.deg2rad(4.0)), **SETTINGS_LONG)
        error.append(abs(out.part_wrench[-1].sum(axis=0)[2] / steady[2] - 1.0))
    assert error[0] > error[1] > error[2] and error[2] < 1e-2


def test_lift_after_an_impulsive_start_grows_from_about_half_the_steady_lift():
    # katz1991 §13.7: the lift at t = 0+ "is exactly half of the steady-state lift"; it then
    # grows to the steady value. The exact curve is the band of Task 8. Here: the 2-D stand-in
    # (aspect ratio 2000, 8 rings, one strip; hs.mesh_unchecked), lift over the steady 2-D lift.
    lay = _wing_layout(2000.0, 0.1, 8, 1)
    alpha, speed, rho = np.deg2rad(1.0), 6.0, 1025.0
    out = march(lay, _straight(8 * 10, speed, alpha), dt_s=0.1 / (8 * speed), te_fraction=0.25,
                wake_length_m=20.0, density_kgm3=rho)
    lift = -out.part_wrench[:, 0, 2] * np.cos(alpha) + out.part_wrench[:, 0, 0] * np.sin(alpha)
    ratio = lift / (np.pi * rho * speed**2 * 0.1 * np.sin(alpha) * 200.0)
    assert 0.45 < ratio[4] < 0.75            # after half a chord of travel
    assert np.all(np.diff(ratio[4:]) > 0.0) and ratio[-1] < 1.0


def test_a_stopped_motion_sheds_no_wake_and_reports_it():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.zeros((3, 6)); nu[0, 0] = 6.0; nu[2, 0] = 6.0
    out = march(lay, MarchInput(nu, ({},) * 3, None), **SETTINGS)
    assert any("step 1: no forward motion" in line for line in out.health)
    assert np.all(np.isfinite(out.gamma))


def test_a_not_a_number_stops_the_march_and_keeps_the_steps_before():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    nu = np.tile([6.0, 0, 0.2, 0, 0, 0], (5, 1)); nu[3, 2] = np.nan
    out = march(lay, MarchInput(nu, ({},) * 5, None), **SETTINGS)
    assert out.gamma.shape[0] == 3 and "step 3: fault" in out.health[-1]


def test_wake_longer_than_the_limit_is_dropped():
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(60, 6.0, 0.05), dt_s=DT, te_fraction=0.25,
                wake_length_m=0.3, density_kgm3=1025.0)
    assert out.wake_corners[:, :, 0].min() > lay.te_nodes[:, :, 0].min() - 0.3 - 2 * 6.0 * DT


def test_a_flap_step_gives_more_lift_and_a_moved_leg_changes_its_own_load():
    # A positive flap angle moves the trailing edge down: more lift, Fz more negative.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    p = vessel.parts
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (40, 1))
    flap = tuple({p.flap_port.angle: 0.05, p.flap_stbd.angle: 0.05} if n >= 10 else {}
                 for n in range(40))
    base = march(lay, MarchInput(nu, ({},) * 40, None), **SETTINGS_BOAT)
    with_flap = march(lay, MarchInput(nu, flap, None), **SETTINGS_BOAT)
    front = lay.part_names.index(p.front_foil.name)
    np.testing.assert_allclose(with_flap.part_wrench[:10], base.part_wrench[:10])
    assert with_flap.part_wrench[-1, front, 2] < base.part_wrench[-1, front, 2]
    # a yaw of the aft leg gives a side force on the rudder (none at zero yaw); the rudder is on
    # the frame aft_yaw, whose joint signal is p.yaw.angle
    yaw = tuple({p.yaw.angle: 0.05} for _ in range(40))
    turned = march(lay, MarchInput(nu, yaw, None), **SETTINGS_BOAT)
    rudder = lay.part_names.index(p.rudder.name)
    assert abs(base.part_wrench[-1, rudder, 1]) < 1e-6 * abs(base.part_wrench[-1, front, 2])
    assert abs(turned.part_wrench[-1, rudder, 1]) > 1e-3 * abs(base.part_wrench[-1, front, 2])


def test_last_row_bound_segments_are_on_the_sides_of_their_rings():
    # The aft corners of the march follow the onset and leave the plane of the last panel. The
    # aft end of each chordwise bound segment of the last row moves onto the side of its ring,
    # so its middle is on that side (no false velocity of the near side).
    lay = _wing_layout(6.0, 0.1, 4, 12)
    out = march(lay, _straight(3, 6.0, np.deg2rad(4.0)), **SETTINGS)
    geo = out.geometry
    last = (np.arange(len(lay.seg_plus)) >= len(lay.ring_part)) & np.isin(lay.seg_plus, lay.te_ring)
    ring = geo.corners[lay.seg_plus[last]]
    middle = 0.5 * (geo.seg_start[last] + geo.seg_end[last])
    lines = (ring[:, [0, 3]], ring[:, [1, 2]])
    gap = np.min([np.linalg.norm(np.cross(middle - a[:, 0], a[:, 1] - a[:, 0]), axis=1)
                  / np.linalg.norm(a[:, 1] - a[:, 0], axis=1) for a in lines], axis=0)
    assert gap.max() < 1e-15
    assert np.abs(ring[:, 2:, 2]).min() > 1e-4          # the aft corners are out of the plane z = 0
    np.testing.assert_allclose(lay.geometry().seg_start, lay.seg_start)


def test_onset_subtracts_the_point_velocity_and_a_growing_flap_comes_from_the_lower_side():
    # A growing positive flap angle moves the surface behind the hinge toward the lower side
    # (-normals); the water meets it as if it came from the lower side: + along the kinematic
    # normal. A collocation point that moves with its group: the water meets it at -velocity.
    vessel, mesh = _reference()
    lay = layout(vessel, mesh)
    geo = lay.geometry({vessel.parts.flap_port.angle: 0.1})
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
    p = vessel.parts
    # the module (the package attribute `march` is the function)
    march_module = importlib.import_module("hydrosandbox.solver.reference.march")
    calls = []
    real = march_module.assemble

    def counted(*args):
        calls.append(1)
        return real(*args)

    monkeypatch.setattr(march_module, "assemble", counted)
    nu = np.tile([6.0, 0.0, 0.1, 0.0, 0.0, 0.0], (4, 1))
    flaps = tuple({p.flap_port.angle: 0.02 * n} for n in range(4))
    march(lay, MarchInput(nu, flaps, None), **SETTINGS_BOAT)
    assert len(calls) == 1                       # a flap angle does not change the matrix
    yaws = tuple({p.yaw.angle: 0.02 * n} for n in range(4))
    march(lay, MarchInput(nu, yaws, None), **SETTINGS_BOAT)
    assert len(calls) == 1 + 4                   # a joint angle at each step
    faster = nu.copy(); faster[2:, 0] = 7.0
    march(lay, MarchInput(faster, ({},) * 4, None), **SETTINGS_BOAT)
    assert len(calls) == 1 + 4 + 2               # the onset at the trailing edge changed once
