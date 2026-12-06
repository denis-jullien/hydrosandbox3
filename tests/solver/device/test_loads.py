# tests/solver/device/test_loads.py
import dataclasses
import hashlib
from pathlib import Path

import numpy as np
import pytest
import warp as wp
from helpers import plate

import hydrosandbox as hs
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, captive_solve, largest_span_m
from hydrosandbox.solver.device._velocity_kernels import CUTOFF_SINE
from hydrosandbox.solver.device.arrays import device_layout, floats, ints, vec3s
from hydrosandbox.solver.device.compare import KERNEL_BAND, band_error
from hydrosandbox.solver.device.geometry import step_geometry
from hydrosandbox.solver.device.junction import patch_form, step_patch
from hydrosandbox.solver.device.loads import (
    StepLoads,
    launch_flap_moments,
    launch_loads,
    step_loads,
)
from hydrosandbox.solver.device.step import DeviceEngine, DeviceStepOutput
from hydrosandbox.solver.device.velocity import NO_POINT_CORE, launch_induced, partial_sums
from hydrosandbox.solver.device.wake import wake_buffer
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.reference.kernels import bound_core, induced_velocity, segment_velocity
from hydrosandbox.solver.reference.loads import strip_moments

from .cases import (
    CRAFT,
    NO_CORE_GUARD,
    STATES,
    craft,
    motion,
    reference_loads,
    reference_states,
    run_loads,
)

TABLES = Path(__file__).parents[2] / "data" / "tables"

NO_CORE_FAILS = {
    # Rulings P6 and P13: the band errors of the loads with no core (wake_core 0, junction_core
    # 0), manoeuvre state (task 6): the velocity at the middles, the strip forces, the part
    # forces, the part moments; and the distance of the load point that sets them. With no core
    # a craft with a welded junction is not a supported state (ruling of Denis, 2026-11-27):
    # no band, only the guard of `test_the_no_core_loads_are_finite_and_near_their_known_errors`.
    "boat": ((1.9e-3, 1.8e-3, 1.6e-3, 1.6e-3), "the strut foot 4.2e-6 m from the foil line"),
    "minipoc": ((2.4e-4, 2.6e-5, 1.9e-6, 2.3e-5),
                ("a rudder middle 7.9e-5 m from the path of the elevator patch; the foot "
                 "3.7e-4 m from the foil line")),
    "t_ahead_4412": ((6.3e-4, 7.5e-4, 1.1e-3, 9.0e-4), "the foot 1.4e-5 m from the foil line"),
    "t_behind_4412": ((7.9e-5, 3.2e-5, 2.5e-5, 3.7e-5), "the foot 6.3e-5 m from the foil line"),
}


def wrench_errors(found: np.ndarray, reference: np.ndarray) -> tuple[float, float]:
    """The band errors of the part forces and of the part moments (two arrays: a force is in
    N, a moment in N m)."""
    return (band_error(found[:, :3], reference[:, :3]),
            band_error(found[:, 3:], reference[:, 3:]))


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_velocity_at_the_segment_middles_is_the_twin_of_the_reference(gpu, name, state):
    # The onset at the middles, the bound rings with the junction core and the own segments
    # (ruling P9), the wake rings with their core, the patch, minus the velocity of the middle.
    case = reference_states(name)[state]
    found = run_loads(gpu, name, case).loads.velocity.numpy()
    assert np.all(np.isfinite(found))
    assert band_error(found, case.middle_velocity_total) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_strip_forces_and_the_part_wrenches(gpu, name, state):
    case = reference_states(name)[state]
    out = run_loads(gpu, name, case).loads
    reference = case.loads
    assert band_error(out.segment_force, reference.segment_force_n) <= KERNEL_BAND
    assert band_error(out.unsteady, reference.ring_unsteady_n) <= KERNEL_BAND
    assert band_error(out.strip_force, reference.strip_force_n) <= KERNEL_BAND
    wrench = out.part_wrench.numpy()
    assert wrench.shape == reference.part_wrench.shape
    assert np.all(np.isfinite(wrench))
    force, moment = wrench_errors(wrench, reference.part_wrench)
    assert force <= KERNEL_BAND
    assert moment <= KERNEL_BAND
    # The moment of each strip (stage 3, Task 5): the twin of `loads.strip_moments`.
    _, _, lay, _ = craft(name)
    expected = strip_moments(lay, case.phase.geometry, reference)
    assert band_error(out.strip_moment, expected) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_junction_core_radii_are_those_of_bound_core(gpu, name, state):
    # The radii at the step geometry (the aft corners of the step in the trailing-edge rings).
    case = reference_states(name)[state]
    _, _, lay, settings = craft(name)
    geometry = case.phase.geometry
    ring_core, point_core = bound_core(
        geometry.corners, lay.ring_part, lay.te_ring, geometry.seg_start, geometry.seg_end,
        lay.seg_plus, lay.seg_minus, lay.seg_chordwise, settings.wake_core)
    out = run_loads(gpu, name, case).loads
    assert band_error(out.ring_core.numpy(), ring_core) <= KERNEL_BAND
    assert band_error(out.point_core.numpy(), point_core) <= KERNEL_BAND
    # Segment 2 of a trailing-edge ring has no core; a leading segment has no point radius.
    assert np.all(out.ring_core.numpy()[lay.te_ring, 2] == 0.0)
    assert np.all(out.point_core.numpy()[~lay.seg_chordwise] == 0.0)


def loads_with_no_core(gpu, name: str) -> tuple[StepLoads, tuple[float, float, float, float]]:
    """The device loads with no core (wake_core 0 and junction_core 0: no core on the wake, the
    patch and the bound rings) in the manoeuvre state, and their band errors against the
    reference loads with the same settings, the same circulation and the same wake rows: the
    velocity at the middles, the strip forces, the part forces, the part moments."""
    case = reference_states(name)["manoeuvre"]
    _, _, _, settings = craft(name)
    out = run_loads(gpu, name, case, settings=dataclasses.replace(settings, wake_core=0.0)).loads
    velocity, reference = reference_loads(name, case, wake_core=0.0)
    force, moment = wrench_errors(out.part_wrench.numpy(), reference.part_wrench)
    return out, (band_error(out.velocity, velocity),
                 band_error(out.strip_force, reference.strip_force_n), force, moment)


@pytest.mark.gpu
@pytest.mark.parametrize("name", [name for name in CRAFT if name not in NO_CORE_FAILS])
def test_the_loads_with_no_core(gpu, name):
    # The kernel band with no core. The craft of `NO_CORE_FAILS` are not in it: the next test
    # holds them near their known errors.
    _, errors = loads_with_no_core(gpu, name)
    assert max(errors) <= KERNEL_BAND


@pytest.mark.gpu
@pytest.mark.parametrize("name", CRAFT)
def test_the_no_core_loads_are_finite_and_near_their_known_errors(gpu, name):
    # Ruling P28: the craft of `NO_CORE_FAILS` have finite loads and each band error is at most
    # `NO_CORE_GUARD` times its known value; the other craft are in the kernel band. No ring
    # has a core.
    out, errors = loads_with_no_core(gpu, name)
    for array in (out.velocity, out.strip_force, out.part_wrench):
        assert np.all(np.isfinite(array.numpy()))
    assert np.all(out.ring_core.numpy() == 0.0)
    known = NO_CORE_FAILS.get(name)
    limits = (KERNEL_BAND,) * 4 if known is None else tuple(NO_CORE_GUARD * e for e in known[0])
    for error, limit in zip(errors, limits, strict=True):
        assert error <= limit, (errors, limits)


@pytest.mark.gpu
@pytest.mark.parametrize("name", ("boat", "minipoc"))
def test_the_unsteady_term(gpu, name):
    # A rate that is not zero: the change of the part wrench and of the strip forces from rate
    # 0 is the change of the reference.
    case = reference_states(name)["manoeuvre"]
    assert np.max(np.abs(case.gamma_rate)) > 0.0
    zero = np.zeros_like(case.gamma_rate)
    with_rate = run_loads(gpu, name, case).loads
    without = run_loads(gpu, name, case, gamma_rate=zero).loads
    _, reference_zero = reference_loads(name, case, gamma_rate=zero)
    change = with_rate.part_wrench.numpy() - without.part_wrench.numpy()
    expected = case.loads.part_wrench - reference_zero.part_wrench
    force, moment = wrench_errors(change, expected)
    assert force <= KERNEL_BAND
    assert moment <= KERNEL_BAND
    strips = with_rate.strip_force.numpy() - without.strip_force.numpy()
    assert band_error(strips, case.loads.strip_force_n - reference_zero.strip_force_n) <= (
        KERNEL_BAND)


@pytest.mark.gpu
def test_two_runs_give_the_same_bits(gpu):
    # The MiniPOC: several patch weights on one bound segment, and all the sums of the loads.
    case = reference_states("minipoc")["manoeuvre"]
    _, _, _, settings = craft("minipoc")
    first = run_loads(gpu, "minipoc", case)
    run, out = first.run, first.loads
    fields = ("velocity", "strip_force", "part_wrench", "segment_force", "ring_core",
              "point_core")
    before = [getattr(out, field).numpy() for field in fields]
    assert run.form is not None and run.patch is not None
    gamma, rate = floats(case.gamma, gpu), floats(case.gamma_rate, gpu)
    launch_loads(run.dl, run.form, run.geometry, run.wake, run.patch, gamma, rate,
                 settings.density_kgm3, settings.wake_core, out, gpu)
    again = [getattr(out, field).numpy() for field in fields]
    fresh = step_loads(run.dl, run.form, gpu)
    launch_loads(run.dl, run.form, run.geometry, run.wake, run.patch, gamma, rate,
                 settings.density_kgm3, settings.wake_core, fresh, gpu)
    new = [getattr(fresh, field).numpy() for field in fields]
    for a, b, c in zip(before, again, new, strict=True):
        assert np.array_equal(a, b)
        assert np.array_equal(a, c)


@pytest.mark.gpu
def test_the_launches_capture_in_one_graph(gpu):
    # Ruling P1: no allocation, no read of a device value and no host branch on one.
    case = reference_states("minipoc")["stop"]
    _, _, _, settings = craft("minipoc")
    first = run_loads(gpu, "minipoc", case)
    run, out = first.run, first.loads
    assert run.form is not None and run.patch is not None
    expected = (out.velocity.numpy(), out.strip_force.numpy(), out.part_wrench.numpy())
    for array in (out.velocity, out.strip_force, out.part_wrench):
        array.zero_()
    gamma, rate = floats(case.gamma, gpu), floats(case.gamma_rate, gpu)
    with wp.ScopedCapture(device=gpu) as capture:
        launch_loads(run.dl, run.form, run.geometry, run.wake, run.patch, gamma, rate,
                     settings.density_kgm3, settings.wake_core, out, gpu)
    assert capture.graph is not None
    wp.capture_launch(capture.graph)
    wp.synchronize_device(gpu)
    found = (out.velocity.numpy(), out.strip_force.numpy(), out.part_wrench.numpy())
    for a, b in zip(found, expected, strict=True):
        assert np.array_equal(a, b)


@pytest.mark.gpu
def test_the_own_segments_count_in_the_bound_sum_only(gpu):
    # Ruling P9. A flat foil turned and put 37 m from the origin: the fp32 middle of a segment
    # is off its line by the round-off of the position (a sine up to about 4 ulp(37 m) / 25 mm
    # = 6e-4, above CUTOFF_SINE), so only the own indices leave its own segments out. A wake
    # ring j (j < R) is the bound ring j moved 20 mm along the normal of the foil: given to the
    # wake sum, the own indices would leave out a wake segment 20 mm from the middle. The
    # oracle is the reference law at the fp32 positions: the bound rings with the own segments
    # left out by their index (and the cut-off of the device, below), plus the wake rings.
    lay = plate(6.0, 0.1, 4, 12)[1]
    dl = device_layout(lay, gpu)
    rings, segments = dl.rings, dl.segments
    rng = np.random.default_rng(5)
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    angle = 0.7
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]],
                  [-axis[1], axis[0], 0.0]])
    turn = np.eye(3) + np.sin(angle) * k + (1.0 - np.cos(angle)) * (k @ k)
    centre = np.array([30.0, -20.0, 10.0])

    def far(points):
        return np.asarray(points) @ turn.T + centre

    def cast(values):
        return np.asarray(values, dtype=np.float32).astype(np.float64)

    corners = cast(far(lay.corners))
    start, end = cast(far(lay.seg_start)), cast(far(lay.seg_end))
    middle = ((start.astype(np.float32) + end.astype(np.float32)) * np.float32(0.5)).astype(
        np.float64)
    normal = turn @ np.array([0.0, 0.0, 1.0])
    wake_corners = cast(corners + 0.02 * normal)
    gamma = 1.0 + 0.3 * rng.normal(size=rings)
    wake_gamma = 1.0 + 0.3 * rng.normal(size=rings)

    geometry = step_geometry(dl, gpu)
    geometry = dataclasses.replace(
        geometry, corners=vec3s(corners, gpu), seg_start=vec3s(start, gpu),
        seg_end=vec3s(end, gpu), seg_middle=vec3s(middle, gpu),
        collocation=vec3s(cast(far(lay.collocation)), gpu),
        normals=vec3s(lay.normals @ turn.T, gpu))
    form = patch_form(lay, gpu)
    patch = step_patch(dl, form, gpu)
    capacity = lay.corners.shape[0] // dl.strips + 1
    wake = wake_buffer(dl, capacity, gpu)
    wake_rows = np.zeros((capacity * dl.strips, 4, 3))
    wake_rows[:rings] = wake_corners
    rows_gamma = np.zeros(capacity * dl.strips)
    rows_gamma[:rings] = wake_gamma
    wake.corners.assign(wake_rows.astype(np.float32))
    wake.gamma.assign(rows_gamma.astype(np.float32))
    out = step_loads(dl, form, gpu)
    launch_loads(dl, form, geometry, wake, patch, floats(gamma, gpu),
                 floats(np.zeros(rings), gpu), 1025.0, 1.0, out, gpu)
    # One part: no junction core, also with junction_core 1 (as `loads._induced`).
    assert not out.tables.many_parts
    assert np.all(out.ring_core.numpy() == 0.0)
    assert np.all(out.point_core.numpy() == 0.0)

    a, b = corners.reshape(-1, 3), np.roll(corners, -1, axis=1).reshape(-1, 3)
    terms = segment_velocity(middle, a, b).reshape(segments, rings, 4, 3)
    own_ring, own_side = dl.seg_own_ring.numpy(), dl.seg_own_side.numpy()
    own = np.zeros((segments, rings, 4), dtype=bool)
    for n in range(2):
        rows = np.flatnonzero(own_ring[:, n] >= 0)
        own[rows, own_ring[rows, n], own_side[rows, n]] = True
    # The straight node lines of the foil put middles on the extension of other segments; at
    # 37 m the round-off gives them sines of 1e-5 to 1e-4. The device cuts a pair with a sine
    # at or below CUTOFF_SINE (rulings P7, P14), so the oracle does too; no pair that is not
    # an own pair has a sine within 5 % of the cut-off.
    r1, r2 = middle[:, None] - a[None], middle[:, None] - b[None]
    sine = (np.linalg.norm(np.cross(r1, r2), axis=-1)
            / (np.linalg.norm(r1, axis=-1) * np.linalg.norm(r2, axis=-1))).reshape(own.shape)
    assert not np.any(~own & (np.abs(sine / CUTOFF_SINE - 1.0) < 0.05))
    assert np.sum(own & (sine > CUTOFF_SINE)) > 0
    terms[own | (sine <= CUTOFF_SINE)] = 0.0
    bound = np.einsum("mqkx,q->mx", terms, gamma)
    from_wake = induced_velocity(middle, wake_corners, wake_gamma)
    found = out.velocity.numpy()
    assert np.all(np.isfinite(found))
    assert band_error(found, bound + from_wake) <= KERNEL_BAND

    # The mechanism of the test: the bound sum with no own indices, and the wake sum with the
    # own indices, are outside the band.
    points = vec3s(middle, gpu)
    part, partial = ints(np.zeros(segments), gpu), partial_sums(segments, gpu)
    no_radius = floats(np.full(segments, NO_POINT_CORE), gpu)
    zero_core = wp.zeros(rings, dtype=wp.vec4, device=gpu)
    velocity = wp.zeros(segments, dtype=wp.vec3, device=gpu)
    launch_induced(points, part, no_radius, vec3s(corners, gpu), floats(gamma, gpu), zero_core,
                   dl.ring_part, rings, velocity, partial, gpu)
    assert band_error(velocity, bound) > KERNEL_BAND
    launch_induced(points, part, no_radius, vec3s(wake_corners, gpu), floats(wake_gamma, gpu),
                   zero_core, dl.ring_part, rings, velocity, partial, gpu,
                   own_ring=dl.seg_own_ring, own_side=dl.seg_own_side)
    assert band_error(velocity, from_wake) > KERNEL_BAND


@pytest.mark.gpu
def test_the_host_checks_of_launch_loads(gpu):
    case = reference_states("t_equal")["manoeuvre"]
    first = run_loads(gpu, "t_equal", case)
    run, out = first.run, first.loads
    assert run.form is not None and run.patch is not None
    gamma = floats(case.gamma, gpu)
    with pytest.raises(ValueError, match="gamma_rate"):
        launch_loads(run.dl, run.form, run.geometry, run.wake, run.patch, gamma,
                     floats(case.gamma[:-1], gpu), 1025.0, 1.0, out, gpu)
    with pytest.raises(ValueError, match="junction_core"):
        launch_loads(run.dl, run.form, run.geometry, run.wake, run.patch, gamma, gamma,
                     1025.0, -1.0, out, gpu)
    with pytest.raises(ValueError, match="junction_core"):
        launch_loads(run.dl, run.form, run.geometry, run.wake, run.patch, gamma, gamma,
                     1025.0, float("nan"), out, gpu)


FLAP_CRAFT = ("boat", "minipoc")
"""The craft of `CRAFT` with a flap."""


@pytest.mark.gpu
@pytest.mark.parametrize("name", FLAP_CRAFT)
@pytest.mark.parametrize("state", STATES)
def test_the_flap_moment_of_the_device_is_that_of_the_reference(gpu, name, state):
    # The check value of the lattice (design "The check value of the lattice", check 5): the
    # moment of the rings behind each hinge about the hinge axis at the pose of the step, in
    # the kernel band of the part wrench.
    case = reference_states(name)[state]
    first = run_loads(gpu, name, case)
    run, out = first.run, first.loads
    launch_flap_moments(run.dl, run.inputs, run.geometry, out, gpu)
    found = out.flap_moment.numpy()
    expected = case.loads.flap_moment_nm
    assert found.shape == expected.shape == (len(craft(name)[2].flap_signals),)
    assert np.all(np.isfinite(found))
    error = band_error(found, expected)
    print(f"\n{name} {state}: device {found.tolist()}, reference {expected.tolist()}, "
          f"band error {error:.2e}")
    assert error <= KERNEL_BAND


PINS = {
    # The sha256 of the fp64 bytes, recorded on the tree before the check value of the lattice
    # (commit d6278ce, `~/claude-scratch/2026-12-06/task5/pin_wrench.py`, one OpenBLAS thread).
    "reference captive part_wrench":
        "60284604de1e26b702c7665425a870bf52948064c718e62c5b3df329ad0ee684",
    "reference captive strip_force":
        "749bcca5039aa042ac60fabddad11642187e0d9c383582ed0b85358b3347163e",
    "device captive part_wrench":
        "d7917afa378e1e929338197bcd334717d06c199b930bf5c01435aeca5c0f0fbb",
    "device captive strip_force":
        "6abbf6fd99c86c8395256b187089b8318a9ce65ef28ea1f5705780d717280b97",
    "device step part_wrench":
        "d5904e1f05a4023fac21b021e39d6add6b7e4a46a1cb0e5b96067f939a355cc2",
    "device step strip_force":
        "dcdd1905cddbbf99f0ac8e2a3b6d31cb42a005f1fe47594d7ef6d6eff2ec5c6a",
    "device step strip_moment":
        "0a408a196ffc667c4d67b06828f4abe5bc4c265aabfa5f79673174a310e0865f",
    "device step drag part_wrench":
        "efb6fe1612dbfd9e1dc68b868315848a48512d21e8ee9554f0c25f2aaaf45034",
    "device step drag strip_drag":
        "a22bf4d79542e64c323b00f3176d148c34b7bdb50f16378f1bd7711f9ba51041",
    "device step strip_drag_moment":
        "e56b1ce1e688c4c3fc64bb48c8e128513c3934ac21e38dd0f3231aebb335e8de",
}


def _digest(values) -> str:
    return hashlib.sha256(np.ascontiguousarray(values, dtype=np.float64).tobytes()).hexdigest()


@pytest.mark.gpu
def test_the_part_wrench_did_not_change(gpu):
    # The new sum is a new output only: the loads that exist keep their bits. The boat with
    # the tables of `tests/data/tables/boat`, at the motion of `cases.motion` at 0.3 s (joint
    # and flap angles not zero): a captive case of each engine and step 3 of a device march
    # (the step pack holds the flap values after the drag).
    vessel, mesh, lay, settings = craft("boat")
    viscous = dataclasses.replace(mesh.solve, tables=hs.read_section_tables(TABLES / "boat"))
    tables, _ = strip_tables(vessel, lay, viscous)
    nu, angles = motion(lay, 0.3, False)
    config = dataclasses.replace(mesh.solve, density_kgm3=settings.density_kgm3,
                                 wake_core=settings.wake_core)
    found = {}
    reference = captive_solve(lay, config, nu, angles, largest_span_m(lay), tables=tables)
    found["reference captive part_wrench"] = reference.loads.part_wrench
    found["reference captive strip_force"] = reference.loads.strip_force_n
    plan = mesh.solve
    engine = DeviceEngine(lay, dataclasses.replace(settings, tables=tables),
                          plan.speed_range_ms[0], plan.reference_speed_ms, gpu,
                          straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))
    captive = engine.captive(nu, angles)
    found["device captive part_wrench"] = captive.part_wrench
    found["device captive strip_force"] = captive.strip_force_n
    state = engine.new_state()
    step = engine.step(state, *motion(lay, 0.0, False))
    for n in (1, 2):
        step = engine.step(state, *motion(lay, n * settings.dt_s, False))
    assert isinstance(step, DeviceStepOutput) and step.drag is not None
    assert step.strip_drag_moment_nm is not None
    found["device step part_wrench"] = step.part_wrench
    found["device step strip_force"] = step.strip_force_n
    found["device step strip_moment"] = step.strip_moment_nm
    found["device step drag part_wrench"] = step.drag.part_wrench
    found["device step drag strip_drag"] = step.drag.strip_drag_n
    found["device step strip_drag_moment"] = step.strip_drag_moment_nm
    assert {key: _digest(value) for key, value in found.items()} == PINS
    # The flap values of the step: those of the reference loads function at the same step are
    # in the band of `test_the_flap_moment_of_the_device_is_that_of_the_reference`.
    assert step.flap_moment_nm.shape == (len(lay.flap_signals),)
    assert np.all(np.isfinite(step.flap_moment_nm))
