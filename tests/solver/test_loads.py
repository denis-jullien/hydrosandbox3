import dataclasses

import numpy as np
import pytest
from helpers import BODY_PART, FLAP, SEC, USER_PLAN, actuated, user_boat
from helpers import steady_plate as _steady_plate
from helpers import wrench_of_plate as _wrench_of_plate

import hydrosandbox as hs
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import solve_steady, straight_wake
from hydrosandbox.solver.reference.loads import loads, segment_middles
from hydrosandbox.solver.reference.wake import StepWake


def _upper_plate():
    # the finite wing of these tests: aspect ratio 6, chord 0.1 m, 4 x 12 rings, 6 m/s, 4 deg
    return _steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0))


def test_two_dimensional_plate_lift_and_no_drag():
    # 2-D thin airfoil: lift rho U Gamma = pi rho U^2 c sin(alpha) for each metre of span,
    # normal to the onset flow; no force along the flow (leading-edge suction is in the
    # Kutta-Joukowski form: walree1999 §4.5).
    rho, speed, chord, alpha = 1025.0, 6.0, 0.1, np.deg2rad(2.0)
    lay, geo, gamma, wake, onset_at = _steady_plate(2000.0, chord, 8, 1, speed, alpha)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], rho)
    span = 2000.0 * chord
    wind = np.array([-np.cos(alpha), 0.0, -np.sin(alpha)])       # direction of the onset flow
    up = np.array([-np.sin(alpha), 0.0, np.cos(alpha)]) * -1.0    # normal to it, toward -z
    force = out.total_wrench[:3]
    assert force @ up == pytest.approx(np.pi * rho * speed**2 * chord * np.sin(alpha) * span, rel=3e-3)
    assert abs(force @ wind) < 2e-3 * abs(force @ up)
    assert force[2] < 0.0                                         # lift is toward -z


def test_finite_wing_has_induced_drag_against_the_motion():
    # The plate is in the plane z = 0 and the onset flow comes from below at alpha: in body
    # axes the lift has a component +L sin(alpha) along +x. The drag is the force along the
    # direction of the onset flow (against the motion of the plate through the fluid).
    alpha = np.deg2rad(4.0)
    lay, geo, gamma, wake, onset_at = _steady_plate(6.0, 0.1, 4, 12, 6.0, alpha)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], 1025.0)
    wind = np.array([-np.cos(alpha), 0.0, -np.sin(alpha)])       # direction of the onset flow
    assert out.total_wrench[:3] @ wind > 0.0 and out.total_wrench[2] < 0.0
    assert abs(out.total_wrench[1]) < 1e-9 * abs(out.total_wrench[2])   # symmetric wing
    np.testing.assert_allclose(out.strip_force_n.sum(axis=0), out.total_wrench[:3], rtol=1e-12,
                               atol=1e-9 * abs(out.total_wrench[2]))     # Fy is round-off


def test_unsteady_term_has_the_direction_of_the_upper_normal():
    lay, geo, gamma, wake, onset_at = _steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0))
    rate = np.full_like(gamma, 2.0)
    out = loads(lay, geo, gamma, rate, onset_at(segment_middles(geo)), wake, gamma[lay.te_ring],
                1025.0)
    np.testing.assert_array_equal(geo.normals, np.tile([0.0, 0.0, -1.0], (len(gamma), 1)))  # upper
    np.testing.assert_allclose(out.ring_unsteady_n, 1025.0 * 2.0 * lay.area_m2[:, None] * geo.normals)


def test_wrench_moment_is_about_the_body_origin():
    # the same wing moved 1 m forward: the same force, pitch moment changed by -1 m * Fz
    a = _wrench_of_plate(offset_x_m=0.0)
    b = _wrench_of_plate(offset_x_m=1.0)
    # Fy of the symmetric wing is round-off (1e-15 N): compare it on the scale of Fz.
    np.testing.assert_allclose(a[:3], b[:3], rtol=1e-9, atol=1e-9 * abs(a[2]))
    assert b[4] - a[4] == pytest.approx(-1.0 * a[2], rel=1e-6)


def test_unsteady_term_goes_into_the_strips_and_the_wrench():
    # A rate that is not uniform: the change of the loads from rate 0 is the unsteady force of
    # the rings, by strip, and its moment about the origin acts at the collocation points.
    lay, geo, gamma, wake, onset_at = _upper_plate()
    rate = np.random.default_rng(3).uniform(-5.0, 5.0, len(gamma))
    still = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                  gamma[lay.te_ring], 1025.0)
    out = loads(lay, geo, gamma, rate, onset_at(segment_middles(geo)), wake, gamma[lay.te_ring],
                1025.0)
    force = 1025.0 * (rate * lay.area_m2)[:, None] * geo.normals
    scale = np.abs(force).sum()
    np.testing.assert_allclose(out.part_wrench[0, :3] - still.part_wrench[0, :3], force.sum(axis=0),
                               rtol=1e-12, atol=1e-12 * scale)
    np.testing.assert_allclose(out.part_wrench[0, 3:] - still.part_wrench[0, 3:],
                               np.cross(geo.collocation, force).sum(axis=0),
                               rtol=1e-10, atol=1e-12 * scale)
    by_strip = np.stack([force[lay.ring_strip == s].sum(axis=0) for s in range(len(lay.te_ring))])
    np.testing.assert_allclose(out.strip_force_n - still.strip_force_n, by_strip,
                               rtol=1e-10, atol=1e-12 * scale)


def test_strip_forces_of_a_symmetric_wing_are_mirror_symmetric():
    # A chordwise segment between two strips gives half its force to each; a tip segment all of
    # it to its strip. Strips run from -y to +y: strip s mirrors strip 11 - s (Fy changes sign).
    lay, geo, gamma, wake, onset_at = _upper_plate()
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], 1025.0)
    mirror = out.strip_force_n[::-1] * np.array([1.0, -1.0, 1.0])
    np.testing.assert_allclose(out.strip_force_n, mirror, rtol=1e-10,
                               atol=1e-12 * np.abs(out.strip_force_n).max())
    np.testing.assert_allclose(out.strip_force_n.sum(axis=0), out.segment_force_n.sum(axis=0),
                               rtol=1e-12, atol=1e-12 * np.abs(out.strip_force_n).max())


def test_loads_arrays_are_read_only():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], 1025.0)
    for values in (out.segment_force_n, out.ring_unsteady_n, out.strip_force_n, out.part_wrench,
                   out.total_wrench):
        with pytest.raises(ValueError, match="read-only"):
            values[0] = 0.0


def test_velocity_of_the_segment_middles_is_subtracted_from_the_onset():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    moving = np.tile([0.3, -0.1, 0.2], (len(lay.seg_plus), 1))
    middle_onset = onset_at(segment_middles(geo))
    out = loads(lay, geo, gamma, np.zeros_like(gamma), middle_onset, wake, gamma[lay.te_ring],
                1025.0, middle_velocity=moving)
    same = loads(lay, geo, gamma, np.zeros_like(gamma), middle_onset - moving, wake,
                 gamma[lay.te_ring], 1025.0)
    np.testing.assert_allclose(out.segment_force_n, same.segment_force_n, rtol=1e-14, atol=1e-12)
    assert not np.allclose(out.segment_force_n, loads(
        lay, geo, gamma, np.zeros_like(gamma), middle_onset, wake, gamma[lay.te_ring], 1025.0
    ).segment_force_n)


# Stage 2b, the wake core (design 19.15).


def test_loads_with_wake_radii_of_zero_are_the_loads_with_no_core():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    rate = np.full_like(gamma, 0.3)
    plain = loads(lay, geo, gamma, rate, onset_at(segment_middles(geo)), wake,
                  gamma[lay.te_ring], 1025.0)
    rings = len(wake.corners)
    for radii in (np.zeros((rings, 4)), np.full((rings, 4), 0.05)):
        # one part: its wake has no core on its own segment middles (design 19.15, item 3)
        cored_wake = StepWake(wake.corners, core_m=radii, part=lay.strip_part)
        cored = loads(lay, geo, gamma, rate, onset_at(segment_middles(geo)), cored_wake,
                      gamma[lay.te_ring], 1025.0)
        for name in ("segment_force_n", "ring_unsteady_n", "strip_force_n", "part_wrench",
                     "total_wrench"):
            assert np.array_equal(getattr(cored, name), getattr(plain, name)), name


def _boat_steady():
    """The small reference boat, captive at 6 m/s with a straight wake of 50 m and the core of
    `straight_wake_core`: the layout, the geometry, gamma, the wake (a `StepWake` with the
    core), the onset, the core radii and the index of the elevator."""
    from helpers import small_reference_boat

    from hydrosandbox.solver.reference.kernels import (
        solve_steady,
        straight_wake,
        straight_wake_core,
    )

    vessel, lay = small_reference_boat()
    geo = lay.geometry()
    velocity = np.array([-6.0, 0.0, 0.0])

    def onset_at(points):
        return np.tile(velocity, (len(points), 1))

    corners = straight_wake(geo.corners[lay.te_ring][:, [3, 2]], velocity, 50.0)
    core = straight_wake_core(corners, lay.strip_part, 1.0)
    wake = StepWake(corners, core_m=core, part=lay.strip_part)
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake,
                         point_part=lay.ring_part)
    elevator = lay.part_names.index(vessel.part("elevator", hs.Foil).name)
    return lay, geo, gamma, wake, onset_at, core, elevator


def test_the_loads_give_the_wake_core_at_the_segment_middles_of_another_part():
    # Design 19.15, item 3: a wake segment has its core at the middle of a bound segment of
    # another part. The independent sum: `induced_velocity` at the middles, with the core inputs
    # made here by hand, then rho V x (net gamma * (end - start)) for the elevator segments.
    from hydrosandbox.solver.reference.kernels import induced_velocity

    lay, geo, gamma, wake, onset_at, core, elevator = _boat_steady()
    rate = np.zeros_like(gamma)
    cored = loads(lay, geo, gamma, rate, onset_at(segment_middles(geo)), wake,
                  gamma[lay.te_ring], 1025.0)
    plain = loads(lay, geo, gamma, rate, onset_at(segment_middles(geo)), StepWake(wake.corners),
                  gamma[lay.te_ring], 1025.0)
    seg_part = lay.ring_part[lay.seg_plus]
    on = seg_part == elevator
    middle = 0.5 * (geo.seg_start + geo.seg_end)
    corners = np.concatenate((geo.corners, wake.corners))
    circulation = np.concatenate((gamma, gamma[lay.te_ring]))
    radii = np.concatenate((np.zeros((len(geo.corners), 4)), core))      # bound rings: no core
    ring_part = np.concatenate((lay.ring_part, lay.strip_part))          # one row of S rings
    velocity = onset_at(middle) + induced_velocity(middle, corners, circulation, core_m=radii,
                                                   point_part=seg_part, ring_part=ring_part)
    minus = np.where(lay.seg_minus >= 0, gamma[lay.seg_minus], 0.0)
    net = gamma[lay.seg_plus] - minus
    force = 1025.0 * np.cross(velocity, net[:, None] * (geo.seg_end - geo.seg_start))
    np.testing.assert_allclose(cored.segment_force_n[on], force[on], rtol=0.0, atol=1e-12)
    change = np.abs(cored.segment_force_n[on] - plain.segment_force_n[on]).max()
    assert change > 1e-3, change


# Design 19.17, rule C: the junction core of the loads (a pair radius; no source).


def _loads_spy(monkeypatch):
    """Count the calls of `induced_velocity` in the loads module (the package attribute `loads`
    is the function: take the module from `importlib`)."""
    import importlib

    module = importlib.import_module("hydrosandbox.solver.reference.loads")
    real, calls = module.induced_velocity, []

    def counted(*args, **kwargs):
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "induced_velocity", counted)
    return calls


def _equal_loads(first, second):
    for name in ("segment_force_n", "ring_unsteady_n", "strip_force_n", "part_wrench",
                 "total_wrench"):
        assert np.array_equal(getattr(first, name), getattr(second, name)), name


def test_one_part_and_no_junction_core_take_the_one_call(monkeypatch):
    lay, geo, gamma, wake, onset_at = _upper_plate()
    rate = np.full_like(gamma, 0.3)
    plate = (lay, geo, gamma, rate, onset_at(segment_middles(geo)), wake,
             gamma[lay.te_ring], 1025.0)
    boat_lay, boat_geo, boat_gamma, boat_wake, boat_onset, _, _ = _boat_steady()
    boat = (boat_lay, boat_geo, boat_gamma, np.zeros_like(boat_gamma),
            boat_onset(segment_middles(boat_geo)), boat_wake, boat_gamma[boat_lay.te_ring], 1025.0)
    before = (loads(*plate), loads(*boat))
    calls = _loads_spy(monkeypatch)
    one_part = loads(*plate, junction_core=1.0)
    assert len(calls) == 1
    no_junction = loads(*boat, junction_core=0.0)
    assert len(calls) == 2
    loads(*boat, junction_core=1.0)
    assert len(calls) == 4
    _equal_loads(one_part, before[0])
    _equal_loads(no_junction, before[1])


def test_the_loads_of_two_parts_against_an_independent_sum():
    # The independent sum: `segment_velocity` of each bound ring segment with the pair radius
    # min(ring segment, segment of the middle) where the parts differ, else 0, and of each wake
    # segment with its wake radius where the parts differ. It takes the radii of the bound
    # segments from `bound_core` (tested alone in `tests/solver/test_kernels.py`); the pair
    # radius, the masks and the sum are made here.
    from helpers import small_reference_boat

    from hydrosandbox.solver.reference.kernels import (
        bound_core,
        segment_velocity,
        solve_steady,
        straight_wake,
        straight_wake_core,
    )

    vessel, lay = small_reference_boat()
    geo = lay.geometry()
    velocity = np.array([-6.0, -0.5, 0.0])                  # surge 6 m/s, sway 0.5 m/s

    def onset_at(points):
        return np.tile(velocity, (len(points), 1))

    wake = straight_wake(geo.corners[lay.te_ring][:, [3, 2]], velocity, 50.0)
    core = straight_wake_core(wake, lay.strip_part, 1.0)
    step_wake = StepWake(wake, core_m=core, part=lay.strip_part)
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), step_wake,
                         point_part=lay.ring_part)
    rate = np.zeros_like(gamma)
    args = (lay, geo, gamma, rate, onset_at(segment_middles(geo)), step_wake,
            gamma[lay.te_ring], 1025.0)
    cored = loads(*args, junction_core=1.0)
    before = loads(*args)

    ring_radius, middle_radius = bound_core(geo.corners, lay.ring_part, lay.te_ring,
                                            geo.seg_start, geo.seg_end, lay.seg_plus,
                                            lay.seg_minus, lay.seg_chordwise, 1.0)
    seg_part = lay.ring_part[lay.seg_plus]
    middle = 0.5 * (geo.seg_start + geo.seg_end)

    def by_segment(corners, circulation, radius, ring_part):
        start = corners.reshape(-1, 3)
        end = np.roll(corners, -1, axis=1).reshape(-1, 3)
        other = seg_part[:, None] != np.repeat(ring_part, 4)[None, :]
        v = segment_velocity(middle, start, end, core_m=np.where(other, radius, 0.0))
        return np.einsum("pqx,q->px", v, np.repeat(circulation, 4))

    pair = np.minimum(ring_radius.reshape(-1)[None, :], middle_radius[:, None])
    v = (onset_at(middle) + by_segment(geo.corners, gamma, pair, lay.ring_part)
         + by_segment(wake, gamma[lay.te_ring], core.reshape(-1)[None, :], lay.strip_part))
    minus = np.where(lay.seg_minus >= 0, gamma[lay.seg_minus], 0.0)
    net = gamma[lay.seg_plus] - minus
    force = 1025.0 * np.cross(v, net[:, None] * (geo.seg_end - geo.seg_start))
    np.testing.assert_allclose(cored.segment_force_n, force, rtol=1e-10,
                               atol=1e-10 * np.abs(force).max())
    strut = lay.part_names.index(vessel.part("front_strut", hs.Strut).name)
    # the strut Fz of the pair forces at the junction goes down with the junction core
    assert abs(cored.part_wrench[strut, 2]) < 0.5 * abs(before.part_wrench[strut, 2])


def test_a_negative_junction_core_is_refused():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    for bad in (-0.5, float("nan")):
        with pytest.raises(hs.InvalidGeometry) as caught:
            loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                  gamma[lay.te_ring], 1025.0, junction_core=bad)
        assert caught.value.data["field"] == "junction_core"


# Design 19.19: the narrow rule C and the free-stream force of each part.


def _captive(vessel, mesh, motion, junction_core):
    """`captive_solve` of `(vessel, mesh)` at the body velocity `motion` (6,) with the default
    configuration (wake core 1.0) and the loads at `junction_core`; the layout."""
    from hydrosandbox.sim.simulator import captive_solve, largest_span_m

    config = dataclasses.replace(mesh.solve, engine="reference")
    lay = hs.build(vessel, mesh, config).layout
    nu = np.asarray(motion, dtype=np.float64)
    return captive_solve(lay, config, nu, {}, largest_span_m(lay),
                         junction_core=junction_core), lay


def _tee_solve(gap_m, motion, junction_core):
    """`_captive` of `tee(gap_m)`."""
    from helpers import tee

    return _captive(*tee(gap_m), motion, junction_core)


def test_a_leading_segment_gets_no_junction_core():
    # Design 19.19, decision 1. With the junction core the loads sum the bound rings and the wake
    # rings in two calls, with no junction core in one call: the floats of a leading segment
    # differ by round-off only (the order of the sum). So the force of a leading segment is
    # compared bit for bit with the same two calls with no junction core, made here. The flat T
    # with a gap of 2 mm and a sway (no leading segment is in a core of rule C of design 19.17
    # there; the core changes the chordwise segments at the gap) and the tip plates of design
    # 19.19, measure 1 (rule C of design 19.17 changes the leading segments of the plates; with
    # the narrow form no segment changes, design 19.19, measure 2).
    from helpers import tee, tip_plates

    from hydrosandbox.solver.reference.kernels import induced_velocity, straight_wake_core
    from hydrosandbox.solver.reference.step import onset_of_body

    for (vessel, mesh), motion, gap in ((tee(0.002), (6.0, 0.5, 0.2, 0.0, 0.0, 0.0), True),
                                        (tip_plates(32, 16), (6.0, 0.0, 0.42, 0.0, 0.0, 0.0),
                                         False)):
        cored, lay = _captive(vessel, mesh, motion, 1.0)
        plain, _ = _captive(vessel, mesh, motion, 0.0)
        assert np.array_equal(cored.gamma, plain.gamma)
        lead = ~lay.seg_chordwise
        geo, gamma, wake = cored.geometry, cored.gamma, cored.wake.corners
        middle = 0.5 * (geo.seg_start + geo.seg_end)
        seg_part = lay.ring_part[lay.seg_plus]
        bound = induced_velocity(middle, geo.corners, gamma)
        wake_part = induced_velocity(
            middle, wake, gamma[lay.te_ring],
            core_m=straight_wake_core(wake, lay.strip_part, 1.0), point_part=seg_part,
            ring_part=lay.strip_part,
        )
        # The test builds the segment force again (a copy of the force law of `loads`, in the
        # same order of operations) to get a bit-equal oracle: if the law of `loads` changes,
        # this copy must change too.
        velocity = onset_of_body(np.asarray(motion), middle) + (bound + wake_part)
        minus = np.where(lay.seg_minus >= 0, gamma[lay.seg_minus], 0.0)
        net = gamma[lay.seg_plus] - minus
        force = 1025.0 * np.cross(velocity, net[:, None] * (geo.seg_end - geo.seg_start))
        assert np.array_equal(cored.loads.segment_force_n[lead], force[lead]), vessel.name
        size = np.abs(plain.loads.segment_force_n).max()
        np.testing.assert_allclose(cored.loads.segment_force_n[lead],
                                   plain.loads.segment_force_n[lead], rtol=0.0, atol=1e-13 * size)
        chordwise = lay.seg_chordwise
        change = np.abs(cored.loads.segment_force_n[chordwise] - force[chordwise]).max()
        assert (change > 1e-3) == gap, (vessel.name, change)


def test_free_stream_force_of_one_wing_is_its_force_across_the_flow():
    # katz1991 §3.11, Eq. 3.113, summed over the span as in §8.1.3, Eq. 8.19: the force of the
    # free stream on the trailing-edge circulation.
    # For one part it is the near-field force with its part along the flow removed (prototype:
    # 0.04 %).
    from helpers import lone_wing

    from hydrosandbox.sim.simulator import captive_solve, largest_span_m
    from hydrosandbox.solver.reference.loads import free_stream_force

    vessel, mesh = lone_wing(16)
    config = dataclasses.replace(mesh.solve, engine="reference")
    lay = hs.build(vessel, mesh, config).layout
    assert lay.ring_part.size == 16 * 4
    nu = np.array([6.0, 0.0, 0.42, 0.0, 0.0, 0.0])
    out = captive_solve(lay, config, nu, {}, largest_span_m(lay))
    onset = -nu[:3]
    free = free_stream_force(lay, out.geometry, out.gamma, onset, config.density_kgm3,
                             lead=out.geometry.te_nodes)
    assert free.shape == (1, 3)
    d = onset / np.linalg.norm(onset)
    near = out.loads.part_wrench[0, :3]
    across = near - (near @ d) * d
    assert np.linalg.norm(across - free[0]) < 1e-3 * np.linalg.norm(free[0])
    assert abs(free[0] @ d) < 1e-12 * np.linalg.norm(free[0])


def test_free_stream_force_sums_the_strips_of_each_part():
    from hydrosandbox.solver.reference.loads import free_stream_force

    out, lay = _tee_solve(0.0, (6.0, 0.5, 0.0, 0.0, 0.0, 0.0), 1.0)
    onset = np.array([-6.0, -0.5, 0.0])
    free = free_stream_force(lay, out.geometry, out.gamma, onset, 1025.0,
                             lead=out.geometry.te_nodes)
    assert free.shape == (2, 3)
    strut = lay.part_names.index("strut")
    # A vertical strut in a level flow: the trailing edge is along z, so U x s has no z part.
    assert abs(free[strut, 2]) < 1e-9
    assert abs(free[strut, 1]) > 1.0
    side = out.geometry.te_nodes[:, 1] - out.geometry.te_nodes[:, 0]
    every = 1025.0 * np.cross(onset, (out.gamma[lay.te_ring][:, None] * side).sum(axis=0))
    np.testing.assert_allclose(free.sum(axis=0), every, rtol=0.0,
                               atol=1e-12 * np.linalg.norm(every))


# Design 19.25, decisions 4 and 5: `StepWake` and the onset at the segment middles.


def test_segment_middles_are_the_middles_of_the_bound_segments():
    lay, geo, _, _, _ = _upper_plate()
    middles = segment_middles(geo)
    assert middles.shape == (len(lay.seg_plus), 3)
    assert np.array_equal(middles, 0.5 * (geo.seg_start + geo.seg_end))


def test_a_wake_with_a_core_and_no_point_part_is_refused_by_each_consumer():
    from hydrosandbox.solver.reference.junction import JunctionWake
    from hydrosandbox.solver.reference.kernels import add_patch, assemble, solve_steady
    from hydrosandbox.solver.reference.step import right_side

    lay, geo, gamma, wake, onset_at = _upper_plate()
    onset = onset_at(geo.collocation)
    strips = len(lay.te_ring)
    cored = StepWake(wake.corners, core_m=np.full((strips, 4), 0.01), part=lay.strip_part)
    # One patch triangle on strip 0 and its core, with no wake core.
    ints = np.zeros(1, dtype=np.int64)
    junction = JunctionWake(lead=np.zeros((strips, 2, 3)), patch_corners=wake.corners[:1],
                            patch_strip=ints, patch_edge=ints + 1, seg_index=ints[:0],
                            seg_strip=ints[:0], seg_weight=np.zeros(0))
    patch_cored = StepWake(wake.corners, junction=junction, patch_core_m=np.full((1, 4), 0.01),
                           patch_part=ints)
    matrix = assemble(geo.collocation, geo.normals, geo.corners)
    calls = {
        "solve_steady": lambda step, part: solve_steady(geo, lay.te_ring, onset, step,
                                                        point_part=part),
        "right_side": lambda step, part: right_side(geo, onset, step, gamma[lay.te_ring],
                                                    point_part=part),
        "add_patch": lambda step, part: add_patch(matrix.copy(), geo, lay.te_ring, step,
                                                  point_part=part),
    }
    for name, call in calls.items():
        for step in (cored, patch_cored):
            with pytest.raises(hs.InvalidGeometry, match=f"{name}: .*point_part") as caught:
                call(step, None)
            assert caught.value.data["field"] == "point_part"
            call(step, lay.ring_part)                   # with the parts of the points it runs
    # A wake with no core needs no point_part.
    assert np.array_equal(solve_steady(geo, lay.te_ring, onset, wake), gamma)


def ring_hinge_moments(lay, geo, out, point, axis):
    """The moment of the force of each ring about the hinge line of its flap (R,), 0 for a ring
    with no flap, written ring by ring for the test: the force of a ring is the force of each of
    its bound segments with its share (a leading segment: all of it to `seg_plus`; a chordwise
    segment between two strips: half to `seg_plus` and half to `seg_minus`; a segment at a tip:
    all of it to `seg_plus`) at the segment middle, plus its unsteady force at its collocation
    point. `point`, `axis` (F, 3): the hinge of each flap at the pose."""
    middle = segment_middles(geo)
    moments = np.zeros(len(lay.ring_part))
    for ring in range(len(lay.ring_part)):
        flap = lay.ring_flap[ring]
        if flap < 0:
            continue
        a, e = point[flap], axis[flap]
        total = np.dot(np.cross(geo.collocation[ring] - a, out.ring_unsteady_n[ring]), e)
        for m in np.flatnonzero((lay.seg_plus == ring) | (lay.seg_minus == ring)):
            shared = lay.seg_strip_other[m] >= 0
            if lay.seg_plus[m] == ring:
                share = 0.5 if shared else 1.0
            elif shared:
                share = 0.5
            else:
                continue  # a leading segment counts for the ring behind it only
            total += share * np.dot(np.cross(middle[m] - a, out.segment_force_n[m]), e)
        moments[ring] = total
    return moments


def _jointed_flap_wing():
    """The foil of `helpers.small` (a full-span flap, hinge at 0.75 of the chord) on a pitch
    joint, and its layout."""
    pitch = hs.Joint("pitch", (0.05, 0.0, 0.45), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))
    foil = hs.Foil("foil", sections=SEC, flaps=(FLAP,), on=pitch)
    craft = hs.Craft("small", [foil], body=BODY_PART, actuators=actuated(FLAP, pitch))
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    return pitch, foil, layout(craft, hs.mesh_unchecked(craft, solve))


def _steady_loads(lay, angles, alpha, rate=None):
    """The steady loads of `lay` at `angles` in the onset flow of 6 m/s at the incidence
    `alpha` (straight wake), with the circulation rate `rate` (None: 0)."""
    geo = lay.geometry(angles)
    onset = -6.0 * np.array([np.cos(alpha), 0.0, np.sin(alpha)])

    def onset_at(points):
        return np.tile(onset, (len(points), 1))

    wake = StepWake(straight_wake(geo.corners[lay.te_ring][:, [3, 2]], onset / 6.0, 1e4))
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake)
    rate = np.zeros_like(gamma) if rate is None else rate
    out = loads(lay, geo, gamma, rate, onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], 1025.0)
    return geo, out


def test_the_flap_moment_is_the_moment_of_the_rings_behind_the_hinge():
    pitch, foil, lay = _jointed_flap_wing()
    flap_signal = FLAP.angle
    angles = {pitch.angle: 0.1, flap_signal: 0.05}
    rate = np.random.default_rng(7).uniform(-5.0, 5.0, len(lay.ring_part))
    geo, out = _steady_loads(lay, angles, np.deg2rad(3.0), rate)
    # The hinge at the pose: the hinge of the layout moved with the frame of the foil.
    pose = lay.frames.motion(frame_of(foil), {pitch.angle: 0.1})
    point = lay.hinge_point @ pose.rotation.T + pose.position_m
    axis = lay.hinge_axis @ pose.rotation.T
    np.testing.assert_allclose(geo.hinge_point, point, rtol=0.0, atol=1e-15)
    np.testing.assert_allclose(geo.hinge_axis, axis, rtol=0.0, atol=1e-15)
    rings = ring_hinge_moments(lay, geo, out, point, axis)
    expected = np.bincount(np.maximum(lay.ring_flap, 0), weights=rings, minlength=1)
    assert out.flap_moment_nm.shape == (1,)
    scale = np.abs(rings).sum()
    np.testing.assert_allclose(out.flap_moment_nm, expected, rtol=1e-12, atol=1e-12 * scale)
    # A positive incidence with the flap at 0: the lift behind the hinge lifts the trailing
    # edge, a moment toward a negative flap angle.
    _, level = _steady_loads(lay, {}, np.deg2rad(4.0))
    print(f"\nflap moment at 4 deg, flap 0: {level.flap_moment_nm[0]:.6f} N m")
    assert level.flap_moment_nm[0] < 0.0


def test_two_flaps_of_a_symmetric_craft_have_the_same_moment():
    # The boat of `helpers.user_boat` in a symmetric flight: its flaps are at eta 0.1 to 0.4
    # and 0.6 to 0.9 of the span. A chordwise segment on a spanwise edge of a flap counts half
    # on each edge, so the two values are equal to the round-off.
    craft = user_boat()
    lay = layout(craft, hs.mesh(craft, hs.Solve(**USER_PLAN, free_surface="none")))
    nu = np.array([6.0, 0.0, 0.3, 0.0, 0.0, 0.0])
    solved = captive_solve(lay, hs.Solve(**USER_PLAN, free_surface="none"), nu, {}, largest_span_m(lay))
    port, stbd = solved.loads.flap_moment_nm
    print(f"\nport {port:.9f} N m, starboard {stbd:.9f} N m")
    assert port < 0.0
    assert stbd == pytest.approx(port, rel=1e-9)
