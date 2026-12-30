"""Tests 5 and 6 of design 19.31 (the free ring wake, approved by Denis on 2026-11-25): the
reference boat on the GPU engine (`hs.build`) at 6 m/s, no incidence, dt 0.005 s, with the free
wake of `free_wake_m=...` of `hs.Solve`. The craft and the settled loads are in
`free_wake_craft.py`. A band is hard: a band that fails is reported and not tuned (design
19.31, "Tests and bands"); its test is a strict expected failure with the measured value.
"""

import dataclasses
import functools
import math

import numpy as np
import pytest
from validation.free_wake_craft import (
    ELEVATOR,
    FL,
    RAKES_DEG,
    SIDE_SHIFTS_M,
    SPEEDS_MS,
    SPEEDS_SECOND_MS,
    STRAIGHT,
    boat,
    distance_from_fit,
    drift,
    elevator_fz,
    rake_sweep,
    scatter,
    settled,
    sim_of,
    speed_sweep,
    sway_effect,
)

import hydrosandbox as hs

pytestmark = [pytest.mark.validation_slow, pytest.mark.gpu]


def test_the_boat_of_the_tests_is_the_reference_boat_node_for_node():
    vessel, mesh = boat()
    reference = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    engine="reference", free_surface="none")
    ours = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference")).layout
    theirs = hs.build(reference, hs.mesh(reference, plan), plan).layout
    assert ours.part_names == theirs.part_names
    assert np.array_equal(ours.corners, theirs.corners)
    assert np.array_equal(ours.te_nodes, theirs.te_nodes)
    moved = boat(elevator_dy_m=0.03)[0]
    assert moved.part("elevator", hs.Foil).sections[1].le_m[1] == pytest.approx(0.03)
    assert moved.part("rudder", hs.Strut).sections[0].le_m[1] == pytest.approx(0.03)
    assert moved.part("front_foil", hs.Foil) == reference.part("front_foil", hs.Foil)


@functools.cache
def limit_fz() -> dict[float, float]:
    """The settled elevator Fz (300 steps) with `free_wake_m` 0, 0.4 and `math.inf`."""
    return {m: float(settled(sim_of(free_wake_m=m), STRAIGHT, 300)[ELEVATOR, 2])
            for m in (0.0, 0.4, math.inf)}


def test_5_the_elevator_load_is_the_same_for_a_free_length_of_0_4_and_each_node_free():
    # Amendment 1, part B: the pair for which "a longer free wake changes nothing" holds with
    # rule 3. Measured 72.821 and 72.794 N: 0.04 %. Band 0.1 % (design 19.31, test 5).
    fz = limit_fz()
    print(f"test 5: elevator Fz by free_wake_m: {fz}")
    assert abs(fz[0.4] - fz[math.inf]) <= 1e-3 * abs(fz[math.inf]), fz


def test_5_the_default_free_length_is_near_its_recorded_limit():
    """A record and a limit of the default: the wake of the aftmost lifting part stays fixed.

    Rule 3 at 0 gives this.

    The value at 0 is 72.991 N, 0.27 % above the value at `inf` (72.794 N). The 0.5 % is a guard
    against a regression, not a band of the design (no source).
    """
    fz = limit_fz()
    spread = (fz[0.0] - fz[math.inf]) / abs(fz[math.inf])
    print(f"test 5: elevator Fz at 0 {fz[0.0]:.3f} N, at inf {fz[math.inf]:.3f} N: {100.0 * spread:+.3f} %")
    assert 0.0 < spread <= 5e-3, (spread, fz)


def test_5_twice_the_strips_changes_the_elevator_load_by_less_than_half_a_percent():
    coarse, fine = (settled(sim_of(strips=n), STRAIGHT, 300)[ELEVATOR, 2] for n in (1, 2))
    print(f"test 5: elevator Fz {coarse:.3f} N, mesh x2 {fine:.3f} N, change "
          f"{100.0 * (fine / coarse - 1.0):+.3f} %")
    assert abs(fine / coarse - 1.0) <= 5e-3, (coarse, fine)                    # prototype 0.1 %


def test_5_800_steps_have_no_drift_and_no_health_line():
    result = sim_of().prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=799 * 0.005))
    fz = elevator_fz(result)[-100:]
    trend = np.polyfit(np.arange(100), fz, 1)[0] * 100
    print(f"test 5: 800 steps, elevator Fz {fz[-1]:.4f} N, trend in the last 100 steps "
          f"{trend:+.6f} N ({drift(fz):+.6f})")
    # 0.01 N is a guard against a regression (measured +0.000003 N), no source: 19.31 says
    # "no drift".
    assert abs(trend) <= 0.01, trend                    # N in 100 steps; prototype 0.0000 N
    assert result.health == ()


def test_6_the_sway_effect_on_the_elevator_is_a_line_of_the_side_shift():
    # dy = -60 to +60 mm in steps of 10 mm (13 values); for each, 200 steps at sway 0.5 m/s and
    # at sway 0: effect(dy) = Fz(sway 0.5) - Fz(sway 0) of the elevator (settled). The largest
    # distance of the 13 values from their least-squares line is under 2 N (prototype 1.2 N).
    shifts = np.array(SIDE_SHIFTS_M)
    effects = np.array([sway_effect(dy) for dy in shifts])
    slope, intercept, largest = scatter(shifts, effects)
    print("test 6: sway effect (dy mm, N): " + ", ".join(
        f"({1e3 * dy:+.0f}, {e:.3f})" for dy, e in zip(shifts, effects, strict=True)))
    print(f"test 6: line {slope:.4f} N/mm, {intercept:.3f} N; largest distance {largest:.3f} N")
    assert len(shifts) == 13
    assert largest < 2.0, (largest, effects)


def test_c1_the_settled_load_is_smooth_in_the_rake():
    # Amendment 2, test C1 on the GPU engine: the boat at its trim pitch and 6 m/s, the rake from
    # -0.74 to -0.64 deg in steps of 0.01 deg in one running march (400 steps at the first
    # point, 150 at each other; the mean of the last 20). The vertical force and the pitch
    # moment are within 0.002 N and 0.002 N m of a parabola. The switch gave 0.0174 N and
    # 0.0134 N m.
    values = rake_sweep()
    force, moment = distance_from_fit(RAKES_DEG, values, 2)
    print(f"C1: off the parabola Fz {force:.5f} N, My {moment:.5f} N m")
    assert force <= 0.002, force
    assert moment <= 0.002, moment


def test_c2_the_settled_load_is_smooth_in_the_speed():
    # Amendment 2, test C2 on the GPU engine: the boat at its trim (pitch 1.1672874 deg, rake
    # -0.5972456 deg), the speed from 6.00 to 6.25 m/s in steps of 0.01 m/s, one running march.
    # The vertical force and the pitch moment are within 0.002 N and 0.002 N m of a polynomial
    # of degree 3 in the speed. The switch gave 0.0262 N and 0.0166 N m; the exact wake cut
    # (design 19.33) gives 0.0015 N and 0.0014 N m, both at 6.03 m/s. The range holds one dip of
    # the ripple of the free limit weight (period about 0.24 m/s), near its edge. On 5.90 to
    # 6.15 m/s the distance is above the band (the strict test below).
    force, moment = distance_from_fit(SPEEDS_MS, speed_sweep(), 3)
    print(f"C2: off the cubic Fz {force:.5f} N, My {moment:.5f} N m")
    assert force <= 0.002, force
    assert moment <= 0.002, moment


def test_the_wake_cut_alone_is_smooth_in_the_speed():
    # The sweep of C2 with `free_wake_m=None` (no node moves): the wake cut alone. The same
    # band, 0.002 N and 0.002 N m from the cubic. Measured: 0.00033 N and 0.00011 N m (0.0285 N
    # before design 19.33).
    force, moment = distance_from_fit(SPEEDS_MS, speed_sweep(None), 3)
    print(f"C2 with None: off the cubic Fz {force:.5f} N, My {moment:.5f} N m")
    assert force <= 0.002, force
    assert moment <= 0.002, moment


SECOND_FZ_N, SECOND_MY_NM = 0.00338, 0.00302
"""The measured distances (N, N m) of the sweep 5.90 to 6.15 m/s, the default, from the cubic,
on the GPU engine."""
SECOND_GUARD_FACTOR = 3.0
"""The guard of the passing twin: each distance is at most this factor times its measured value.
No source; a guard against a silent change, not a band of the design."""
SECOND_REASON = (
    "a stated limit, accepted by Denis on 2026-11-27 (design 19.35; measured in 19.33, results): "
    "band 0.002 N and 0.002 N m not met: "
    f"{SECOND_FZ_N} N and {SECOND_MY_NM} N m from the cubic on 5.90 to 6.15 m/s with the "
    "default free wake. Cause measured: a ripple of the free limit weight of amendment 2 of "
    "19.31 (period about 0.24 m/s, dips at 6.03 and 6.27 m/s); with free_wake_m None on 6.00 to 6.25 m/s "
    "it gives 0.00033 N"
)


@functools.cache
def second_distances() -> tuple[float, float]:
    """The distances of the second sweep from the cubic (one sweep for the two tests)."""
    return distance_from_fit(SPEEDS_SECOND_MS, speed_sweep(0.0, SPEEDS_SECOND_MS), 3)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=SECOND_REASON)
def test_the_default_is_smooth_in_the_speed_on_a_second_range():
    # The sweep of C2 on 5.90 to 6.15 m/s in steps of 0.01 m/s with the default free wake:
    # within 0.002 N and 0.002 N m of the cubic.
    force, moment = second_distances()
    print(f"second range: off the cubic Fz {force:.5f} N, My {moment:.5f} N m")
    assert force <= 0.002, force
    assert moment <= 0.002, moment


def test_the_second_range_distances_stay_near_their_measured_values():
    # The passing twin of the strict expected failure above (`SECOND_REASON`): a guard on the
    # known state against a silent change, not a band of the design.
    force, moment = second_distances()
    assert np.isfinite(force) and np.isfinite(moment)
    assert force <= SECOND_GUARD_FACTOR * SECOND_FZ_N, force
    assert moment <= SECOND_GUARD_FACTOR * SECOND_MY_NM, moment


FAR_FZ_N, FAR_MY_NM = 0.00662, 0.00282
"""The measured distances (N, N m) of the sweep 6.00 to 6.25 m/s with `free_wake_m=math.inf`
from the cubic, on the GPU engine."""
FAR_GUARD_FACTOR = 3.0
"""The guard of the passing twin: each distance is at most this factor times its measured value.
No source; a guard against a silent change, not a band of the design."""
FAR_SHIFTS_MS = (0.0, 1e-6, -1e-6, 2e-6, -2e-6)
"""The shifts of all the speeds of the far sweep. One sweep is sensitive to a round-off: a shift of
some 1e-6 m/s puts it above the guard now and then, on each version of the engine that was measured
(docs/validation/step_time.md, 2026-12-30; accepted by Denis that day). So the tests take the median
of the sweeps."""
FAR_REASON = (
    "a stated limit, accepted by Denis on 2026-11-27 (design 19.35; measured in 19.33, results): "
    "band 0.002 N and 0.002 N m not met: "
    f"{FAR_FZ_N} N and {FAR_MY_NM} N m from the cubic on 6.00 to 6.25 m/s with "
    "free_wake_m=math.inf. Cause: the free move of the cut row (its core radii go as t * len, "
    "its node distances as t * len, so the node velocity goes as 1 / (t * len)); a march at one "
    "constant speed is not steady at some speeds"
)


@functools.cache
def far_distances() -> tuple[float, float]:
    """The distances of the sweep with a free far end from the cubic, each the median over
    `FAR_SHIFTS_MS` (one calculation for two tests)."""
    each = []
    for shift in FAR_SHIFTS_MS:
        speeds = tuple(speed + shift for speed in SPEEDS_MS)
        each.append(distance_from_fit(speeds, speed_sweep(math.inf, speeds), 3))
    force, moment = np.median(each, axis=0)
    return float(force), float(moment)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=FAR_REASON)
def test_the_free_far_end_is_smooth_in_the_speed():
    # The sweep of C2 with `free_wake_m=math.inf`: within 0.002 N and 0.002 N m of the cubic.
    force, moment = far_distances()
    print(f"free far end: off the cubic Fz {force:.5f} N, My {moment:.5f} N m")
    assert force <= 0.002, force
    assert moment <= 0.002, moment


def test_the_free_far_end_distances_stay_near_their_measured_values():
    # The passing twin of the strict expected failure above (`FAR_REASON`): a guard on the
    # known state against a silent change, not a band of the design.
    force, moment = far_distances()
    assert np.isfinite(force) and np.isfinite(moment)
    assert force <= FAR_GUARD_FACTOR * FAR_FZ_N, force
    assert moment <= FAR_GUARD_FACTOR * FAR_MY_NM, moment
