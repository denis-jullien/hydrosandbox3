import numpy as np
import pytest
from helpers import steady_plate as _steady_plate
from helpers import wrench_of_plate as _wrench_of_plate

import hydrosandbox as hs
from hydrosandbox.solver.reference.loads import loads


def _upper_plate():
    # the finite wing of these tests: aspect ratio 6, chord 0.1 m, 4 x 12 rings, 6 m/s, 4 deg
    return _steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0))


def test_two_dimensional_plate_lift_and_no_drag():
    # 2-D thin airfoil: lift rho U Gamma = pi rho U^2 c sin(alpha) for each metre of span,
    # normal to the onset flow; no force along the flow (leading-edge suction is in the
    # Kutta-Joukowski form: walree1999 §4.5).
    rho, speed, chord, alpha = 1025.0, 6.0, 0.1, np.deg2rad(2.0)
    lay, geo, gamma, wake, onset_at = _steady_plate(2000.0, chord, 8, 1, speed, alpha)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], rho)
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
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0)
    wind = np.array([-np.cos(alpha), 0.0, -np.sin(alpha)])       # direction of the onset flow
    assert out.total_wrench[:3] @ wind > 0.0 and out.total_wrench[2] < 0.0
    assert abs(out.total_wrench[1]) < 1e-9 * abs(out.total_wrench[2])   # symmetric wing
    np.testing.assert_allclose(out.strip_force_n.sum(axis=0), out.total_wrench[:3], rtol=1e-12,
                               atol=1e-9 * abs(out.total_wrench[2]))     # Fy is round-off


def test_unsteady_term_has_the_direction_of_the_upper_normal():
    lay, geo, gamma, wake, onset_at = _steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0))
    rate = np.full_like(gamma, 2.0)
    out = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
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
    still = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0)
    out = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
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
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0)
    mirror = out.strip_force_n[::-1] * np.array([1.0, -1.0, 1.0])
    np.testing.assert_allclose(out.strip_force_n, mirror, rtol=1e-10,
                               atol=1e-12 * np.abs(out.strip_force_n).max())
    np.testing.assert_allclose(out.strip_force_n.sum(axis=0), out.segment_force_n.sum(axis=0),
                               rtol=1e-12, atol=1e-12 * np.abs(out.strip_force_n).max())


def test_loads_arrays_are_read_only():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0)
    for values in (out.segment_force_n, out.ring_unsteady_n, out.strip_force_n, out.part_wrench,
                   out.total_wrench):
        with pytest.raises(ValueError, match="read-only"):
            values[0] = 0.0


def test_velocity_of_the_segment_middles_is_subtracted_from_the_onset():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    moving = np.tile([0.3, -0.1, 0.2], (len(lay.seg_plus), 1))
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0,
                middle_velocity=moving)
    same = loads(lay, geo, gamma, np.zeros_like(gamma), lambda points: onset_at(points) - moving,
                 wake, gamma[lay.te_ring], 1025.0)
    np.testing.assert_allclose(out.segment_force_n, same.segment_force_n, rtol=1e-14, atol=1e-12)
    assert not np.allclose(out.segment_force_n, loads(
        lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0
    ).segment_force_n)


# Stage 2b, the wake core (design 19.15).


def test_loads_with_wake_radii_of_zero_are_the_loads_with_no_core():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    rate = np.full_like(gamma, 0.3)
    plain = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
    for radii in (np.zeros((len(wake), 4)), np.full((len(wake), 4), 0.05)):
        # one part: its wake has no core on its own segment middles (design 19.15, item 3)
        cored = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0,
                      wake_core_m=radii)
        for name in ("segment_force_n", "ring_unsteady_n", "strip_force_n", "part_wrench",
                     "total_wrench"):
            assert np.array_equal(getattr(cored, name), getattr(plain, name)), name


def test_loads_refuse_wake_radii_of_a_wrong_shape():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    two_rows = np.concatenate((wake, wake - np.array([1.0, 0.0, 0.0])))
    wake_gamma = np.tile(gamma[lay.te_ring], 2)
    loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, two_rows, wake_gamma, 1025.0,
          wake_core_m=np.zeros((len(two_rows), 4)))
    for corners, circulation, radii in (
        (wake, gamma[lay.te_ring], np.zeros((len(wake), 3))),
        (wake, gamma[lay.te_ring], np.zeros((len(wake) + 1, 4))),
        (wake[:-1], gamma[lay.te_ring][:-1], np.zeros((len(wake) - 1, 4))),
    ):
        with pytest.raises(hs.InvalidGeometry) as caught:
            loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, corners, circulation, 1025.0,
                  wake_core_m=radii)
        assert caught.value.data["field"] == "wake_core_m"


def _boat_steady():
    """The small reference boat, captive at 6 m/s with a straight wake of 50 m and the core of
    `straight_wake_core`: the layout, the geometry, gamma, the wake, the onset, the core radii
    and the index of the elevator."""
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

    wake = straight_wake(geo, lay.te_ring, velocity, 50.0)
    core = straight_wake_core(wake, lay.strip_part, 1.0)
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake, core_m=core,
                         point_part=lay.ring_part, ring_part=lay.strip_part)
    elevator = lay.part_names.index(vessel.parts.elevator.name)
    return lay, geo, gamma, wake, onset_at, core, elevator


def test_the_loads_give_the_wake_core_at_the_segment_middles_of_another_part():
    # Design 19.15, item 3: a wake segment has its core at the middle of a bound segment of
    # another part. The independent sum: `induced_velocity` at the middles, with the core inputs
    # made here by hand, then rho V x (net gamma * (end - start)) for the elevator segments.
    from hydrosandbox.solver.reference.kernels import induced_velocity

    lay, geo, gamma, wake, onset_at, core, elevator = _boat_steady()
    rate = np.zeros_like(gamma)
    cored = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0,
                  wake_core_m=core)
    plain = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
    seg_part = lay.ring_part[lay.seg_plus]
    on = seg_part == elevator
    middle = 0.5 * (geo.seg_start + geo.seg_end)
    corners = np.concatenate((geo.corners, wake))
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
    plate = (lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
    boat_lay, boat_geo, boat_gamma, boat_wake, boat_onset, core, _ = _boat_steady()
    boat = (boat_lay, boat_geo, boat_gamma, np.zeros_like(boat_gamma), boat_onset, boat_wake,
            boat_gamma[boat_lay.te_ring], 1025.0)
    before = (loads(*plate), loads(*boat, wake_core_m=core))
    calls = _loads_spy(monkeypatch)
    one_part = loads(*plate, junction_core=1.0)
    assert len(calls) == 1
    no_junction = loads(*boat, wake_core_m=core, junction_core=0.0)
    assert len(calls) == 2
    loads(*boat, wake_core_m=core, junction_core=1.0)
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

    wake = straight_wake(geo, lay.te_ring, velocity, 50.0)
    core = straight_wake_core(wake, lay.strip_part, 1.0)
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake, core_m=core,
                         point_part=lay.ring_part, ring_part=lay.strip_part)
    rate = np.zeros_like(gamma)
    args = (lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
    cored = loads(*args, wake_core_m=core, junction_core=1.0)
    before = loads(*args, wake_core_m=core)

    ring_radius, middle_radius = bound_core(geo.corners, lay.ring_part, lay.te_ring,
                                            geo.seg_start, geo.seg_end, lay.seg_plus,
                                            lay.seg_minus, 1.0)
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
    strut = lay.part_names.index(vessel.parts.front_strut.name)
    # the strut Fz of the pair forces at the junction goes down with the junction core
    assert abs(cored.part_wrench[strut, 2]) < 0.5 * abs(before.part_wrench[strut, 2])


def test_a_negative_junction_core_is_refused():
    lay, geo, gamma, wake, onset_at = _upper_plate()
    for bad in (-0.5, float("nan")):
        with pytest.raises(hs.InvalidGeometry) as caught:
            loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring],
                  1025.0, junction_core=bad)
        assert caught.value.data["field"] == "junction_core"
