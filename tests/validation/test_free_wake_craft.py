"""Tests 5 and 6 of design 19.31 (the free ring wake, approved by Denis on 2026-11-25): the
reference boat on the GPU engine (`hs.build`) at 6 m/s, no incidence, dt 0.005 s, with the free
wake of `hs.Lattice(free_wake_m=...)`. The craft and the settled loads are in
`free_wake_craft.py`. A band is hard: a band that fails is reported and not tuned (design
19.31, "Tests and bands"); its test is a strict expected failure with the measured value.
"""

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
    plan = hs.MeshPlan.for_vessel(reference, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    config = hs.Config(dt_s=0.005)
    ours = hs.build(vessel, mesh, config, engine="reference").layout
    theirs = hs.build(reference, hs.mesh(reference, plan), config, engine="reference").layout
    assert ours.part_names == theirs.part_names
    assert np.array_equal(ours.corners, theirs.corners)
    assert np.array_equal(ours.te_nodes, theirs.te_nodes)
    moved = boat(elevator_dy_m=0.03)[0]
    assert moved.parts.elevator.sections[1].le_m[1] == pytest.approx(0.03)
    assert moved.parts.rudder.sections[0].le_m[1] == pytest.approx(0.03)
    assert moved.parts.front_foil == reference.parts.front_foil


@functools.cache
def limit_fz() -> dict[float, float]:
    """The settled elevator Fz (300 steps) with `free_wake_m` 0, 0.4 and `math.inf`."""
    return {m: float(settled(sim_of(free_wake_m=m), STRAIGHT, 300)[ELEVATOR, 2])
            for m in (0.0, 0.4, math.inf)}


def test_5_the_elevator_load_is_the_same_for_a_free_length_of_0_4_and_each_node_free():
    # Amendment 1, part B: the pair for which "a longer free wake changes nothing" holds with
    # rule 3. Measured 72.820 and 72.794 N: 0.04 %. Band 0.1 % (design 19.31, test 5).
    fz = limit_fz()
    print(f"test 5: elevator Fz by free_wake_m: {fz}")
    assert abs(fz[0.4] - fz[math.inf]) <= 1e-3 * abs(fz[math.inf]), fz


def test_5_the_default_free_length_is_near_its_recorded_limit():
    """A record and a limit of the default: the wake of the aftmost lifting part stays fixed.

    Rule 3 at 0 gives this.

    The value at 0 was 72.959 N, 0.23 % above the value at `inf` (72.794 N). The 0.5 % is a guard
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


@pytest.mark.xfail(strict=True, reason=(
    "C2 band not met: 0.02803 N and 0.01211 N m from the cubic (the switch gave 0.02624 N and "
    "0.01660 N m). The sawtooth has a jump of about 0.05 N at U = 6.07, 6.15 and 6.23 m/s with "
    "free_wake_m None (0.02845 N, 0.01290 N m) and inf (0.02519 N, 0.01154 N m) too: it is not "
    "the free limit. The jumps are where the count of wake rows, the wake length (2.3715 m) over "
    "the row length U cos(theta) dt_s, goes from 78 to 77 to 76 (the wake length is fixed in m)."))
def test_c2_the_settled_load_is_smooth_in_the_speed():
    # Amendment 2, test C2 on the GPU engine: the boat at its trim (pitch 1.1672874 deg, rake
    # -0.5972456 deg), the speed from 6.00 to 6.25 m/s in steps of 0.01 m/s, one running march.
    # The vertical force and the pitch moment are within 0.002 N and 0.002 N m of a polynomial
    # of degree 3 in the speed. The switch gave 0.0262 N and 0.0166 N m.
    values = speed_sweep()
    force, moment = distance_from_fit(SPEEDS_MS, values, 3)
    print(f"C2: off the cubic Fz {force:.5f} N, My {moment:.5f} N m")
    assert force <= 0.002, force
    assert moment <= 0.002, moment
