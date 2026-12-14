# tests/solver/device/test_geometry.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import LooksLikeDegrees
from hydrosandbox.health import texts
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.geometry import step_inputs, write_inputs
from hydrosandbox.solver.reference.step import aft_corners, te_node_velocity

from .cases import CRAFT, STATES, craft, phase_one, reference_states, run_geometry

GEOMETRY_FIELDS = ("collocation", "normals", "normals_kinematic", "flap_arm_m", "te_nodes",
                   "seg_start", "seg_end")


@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_reference_arrays_are_those_of_the_step(name, state):
    # The arrays of the harness are recomputed on a copy of the state: they must give the
    # circulation and the loads of `step.step` bit for bit.
    case = reference_states(name)[state]
    assert np.array_equal(case.gamma, case.output.gamma)
    assert np.array_equal(case.loads.part_wrench, case.output.loads.part_wrench)
    assert np.array_equal(case.loads.strip_force_n, case.output.loads.strip_force_n)
    assert np.array_equal(case.phase.geometry.corners, case.output.geometry.corners)
    _, _, lay, settings = craft(name)
    te_corners = case.phase.geometry.corners[lay.te_ring]
    assert np.array_equal(te_corners[:, 2], case.aft[:, 1])
    assert np.array_equal(te_corners[:, 3], case.aft[:, 0])
    # The total velocity at the middles gives the segment forces of the loads.
    minus = np.where(lay.seg_minus >= 0, case.gamma[lay.seg_minus], 0.0)
    net = case.gamma[lay.seg_plus] - minus
    junction = case.phase.junction
    if case.phase.wake.patched:
        np.add.at(net, junction.seg_index,
                  junction.seg_weight * case.gamma[lay.te_ring[junction.seg_strip]])
    geometry = case.phase.geometry
    force = settings.density_kgm3 * np.cross(case.middle_velocity_total,
                                             net[:, None] * (geometry.seg_end - geometry.seg_start))
    assert np.array_equal(force, case.loads.segment_force_n)


def test_band_error():
    reference = np.array([[1.0, -4.0, 0.0], [2.0, 0.0, 0.5]])
    assert band_error(reference + 1e-4, reference) == pytest.approx(2.5e-5)
    assert band_error(np.zeros((2, 3)), np.zeros((2, 3))) == 0.0
    assert band_error(np.ones((2, 3)), np.zeros((2, 3))) == float("inf")
    assert np.isnan(band_error(np.full((2, 3), np.nan), reference))
    with pytest.raises(ValueError, match="shape"):
        band_error(np.zeros(6), reference)


def test_the_stop_state_has_no_forward_motion_and_the_manoeuvre_has():
    for name in ("boat", "t_equal"):
        states = reference_states(name)
        assert states["stop"].nu[0] == 0.0
        assert states["manoeuvre"].nu[0] > 0.0
        assert not states["stop"].first and not states["manoeuvre"].first
        assert "no forward motion, no wake shed" in texts(states["stop"].output.health_lines,
                                                          steps=False)


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_geometry_phase_is_the_twin_of_the_reference(gpu, name, state):
    case = reference_states(name)[state]
    geometry = run_geometry(gpu, name, case)  # write_inputs + launch_geometry
    for field in GEOMETRY_FIELDS:
        error = band_error(getattr(geometry, field), getattr(case.moved, field))
        assert error <= KERNEL_BAND, field
    assert band_error(geometry.corners, case.phase.geometry.corners) <= KERNEL_BAND
    assert band_error(geometry.aft, case.aft) <= KERNEL_BAND
    assert band_error(geometry.onset, case.onset) <= KERNEL_BAND
    assert band_error(geometry.point_velocity, case.point_velocity) <= KERNEL_BAND
    assert band_error(geometry.seg_middle, case.middle) <= KERNEL_BAND
    assert band_error(geometry.middle_onset, case.middle_onset) <= KERNEL_BAND
    _, _, lay, _ = craft(name)
    if lay.joint_signals:
        assert band_error(geometry.middle_velocity, case.middle_velocity) <= KERNEL_BAND
    else:
        # No joint: the velocity of the middles is 0. The reference makes it from four fp64
        # positions, so it holds round-off of about 1e-15 m/s, and the device gives 0.
        assert not np.any(geometry.middle_velocity.numpy())
        assert np.max(np.abs(case.middle_velocity)) < 1e-12


@pytest.mark.gpu
def test_no_forward_motion_puts_the_aft_corners_on_the_trailing_edge_nodes(gpu):
    case = reference_states("boat")["stop"]
    geometry = run_geometry(gpu, "boat", case)
    assert np.array_equal(geometry.aft.numpy(), geometry.te_nodes.numpy())
    _, _, lay, _ = craft("boat")
    corners = geometry.corners.numpy()[lay.te_ring]
    assert np.array_equal(corners[:, 2], geometry.te_nodes.numpy()[:, 1])
    assert np.array_equal(corners[:, 3], geometry.te_nodes.numpy()[:, 0])


@pytest.mark.gpu
def test_forward_motion_puts_the_aft_corners_behind_the_trailing_edge_nodes(gpu):
    case = reference_states("boat")["manoeuvre"]
    geometry = run_geometry(gpu, "boat", case)
    _, _, lay, _ = craft("boat")
    behind = geometry.aft.numpy() - geometry.te_nodes.numpy()
    assert np.all(behind[..., 0] < 0.0)  # aft: toward -x
    corners = geometry.corners.numpy()[lay.te_ring]
    assert np.array_equal(corners[:, 2], geometry.aft.numpy()[:, 1])
    assert np.array_equal(corners[:, 3], geometry.aft.numpy()[:, 0])


@pytest.mark.gpu
def test_the_first_step_has_no_point_velocity(gpu):
    case = reference_states("boat")["manoeuvre"]
    geometry = run_geometry(gpu, "boat", case, first=True)
    assert not np.any(geometry.point_velocity.numpy())
    assert not np.any(geometry.middle_velocity.numpy())


@pytest.mark.gpu
def test_the_device_layout_holds_the_layout(gpu):
    _, _, lay, _ = craft("minipoc")
    dl = device_layout(lay, gpu)
    assert (dl.rings, dl.strips, dl.segments) == (len(lay.ring_part), len(lay.te_ring),
                                                  len(lay.seg_plus))
    assert (dl.groups, dl.flaps, dl.parts) == (len(lay.group_frames), len(lay.flap_signals),
                                               len(lay.part_names))
    assert band_error(dl.corners, lay.corners) <= 1e-7
    assert np.array_equal(dl.te_ring.numpy(), lay.te_ring)
    for field in ("ring_part", "ring_strip", "ring_group", "ring_flap", "strip_part", "seg_plus",
                  "seg_minus", "seg_strip", "seg_strip_other", "seg_group", "seg_chordwise"):
        assert np.array_equal(getattr(dl, field).numpy(), getattr(lay, field)), field
        assert getattr(dl, field).numpy().dtype == np.int32, field
    for field in ("collocation", "normals", "area_m2", "te_nodes", "seg_start", "seg_end"):
        assert band_error(getattr(dl, field), getattr(lay, field)) <= 1e-7, field
    zero = np.zeros((1, 3))
    for field in ("hinge_point", "hinge_axis"):
        expected = np.vstack((getattr(lay, field), zero)).astype(np.float32)
        assert np.array_equal(getattr(dl, field).numpy(), expected), field
    assert dl.corners.numpy().dtype == np.float32


@pytest.mark.gpu
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_poses_of_the_inputs_are_the_motion_of_each_group_frame(gpu, name):
    _, _, lay, settings = craft(name)
    inputs = step_inputs(device_layout(lay, gpu), gpu)
    rng = np.random.default_rng(3)
    angles = {signal: float(rng.uniform(-0.25, 0.25)) for signal in lay.joint_signals}
    rotation, position = write_inputs(inputs, lay, np.array([6.0, 0, 0, 0, 0, 0]), angles, angles,
                                      settings, 0.0, True)
    for k, frame in enumerate(lay.group_frames):
        pose = lay.frames.motion(frame, angles)
        assert np.max(np.abs(rotation[k] - pose.rotation)) <= 1e-15
        assert np.max(np.abs(position[k] - pose.position_m)) <= 1e-15


@pytest.mark.gpu
def test_a_joint_angle_in_degrees_is_refused_by_the_inputs(gpu):
    _, _, lay, settings = craft("boat")
    inputs = step_inputs(device_layout(lay, gpu), gpu)
    signal = lay.joint_signals[0]
    with pytest.raises(LooksLikeDegrees, match=str(signal)):
        write_inputs(inputs, lay, np.array([6.0, 0, 0, 0, 0, 0]), {signal: 5.0}, {}, settings, 0.0, True)


RAKE_STEP_RAD = 0.002


@pytest.mark.gpu
def test_the_aft_corners_follow_the_velocity_of_the_node_from_its_joint(gpu):
    # Design 19.34: the rake joint of the boat turns by 0.002 rad in a step (0.4 rad/s). The
    # device aft corners are those of the reference with the node velocity of the joint.
    vessel, _, lay, settings = craft("boat")
    rake = vessel.thing("rake", hs.Joint).angle
    last_angles, angles = {rake: 0.1}, {rake: 0.1 + RAKE_STEP_RAD}
    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    moved, last = lay.geometry(angles), lay.geometry(last_angles)
    velocity = te_node_velocity(moved, last, settings.dt_s)
    expected = aft_corners(moved, lay.te_ring, nu, settings.dt_s, settings.te_fraction, velocity)
    body_only = aft_corners(moved, lay.te_ring, nu, settings.dt_s, settings.te_fraction,
                            np.zeros_like(velocity))
    out = phase_one(gpu, "boat", nu, angles, last_angles, 0.1, False)[2]
    assert band_error(out.aft, expected) <= KERNEL_BAND
    assert band_error(out.aft, body_only) > KERNEL_BAND  # the joint velocity is in the device


@pytest.mark.gpu
def test_joint_angles_that_do_not_change_keep_the_aft_corners_of_the_body_velocity(gpu):
    # Same angles (not zero) at two steps: the joint rate is 0 and the bytes are those of the
    # first step of a state (no rate).
    vessel, _, _, _ = craft("boat")
    angles = {vessel.thing("rake", hs.Joint).angle: 0.1, vessel.thing("yaw", hs.Joint).angle: 0.05}
    nu = np.array([6.0, 0.3, 0.1, 0.0, 0.0, 0.2])
    moving = phase_one(gpu, "boat", nu, angles, angles, 0.1, False)[2]
    first = phase_one(gpu, "boat", nu, angles, angles, 0.1, True)[2]
    assert np.array_equal(moving.aft.numpy(), first.aft.numpy())
    assert np.array_equal(moving.corners.numpy(), first.corners.numpy())
