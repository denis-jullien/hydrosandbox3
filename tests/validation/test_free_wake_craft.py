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
from solver.device.cases import NO_CORE_GUARD
from validation.free_wake_craft import (
    ELEVATOR,
    FL,
    SIDE_SHIFTS_M,
    STRAIGHT,
    boat,
    drift,
    elevator_fz,
    scatter,
    settled,
    sim_of,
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


LIMIT_REASON = (
    "waits for Denis (task 8 of plan 2026-11-25-free-ring-wake): elevator Fz 72.959 N with "
    "free_wake_m 0, 72.820 N with 0.4 and 72.794 N with inf (GPU, 300 steps); the largest minus "
    "the smallest is 0.165 N, 0.23 % of the value at 0 (band 0.1 %). 0.4 and inf are 0.04 % "
    "apart. With 0 no node of the elevator wake is free (rule 3 takes one x for the craft: the "
    "aftmost trailing edge is that of the elevator); the prototype freed a length behind each "
    "trailing edge, so its 0.03 % had the elevator wake free")


LIMIT_SPREAD = 0.165 / 72.959
"""The spread of the elevator Fz in `LIMIT_REASON` over the value at 0 (0.23 %)."""


@functools.cache
def limit_fz() -> dict[float, float]:
    """The settled elevator Fz (300 steps) with `free_wake_m` 0, 0.4 and `math.inf`."""
    return {m: float(settled(sim_of(free_wake_m=m), STRAIGHT, 300)[ELEVATOR, 2])
            for m in (0.0, 0.4, math.inf)}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=LIMIT_REASON)
def test_5_the_elevator_load_does_not_change_with_a_longer_free_wake():
    fz = limit_fz()
    print(f"test 5: elevator Fz by free_wake_m: {fz}")
    assert max(fz.values()) - min(fz.values()) <= 1e-3 * abs(fz[0.0]), fz      # prototype 0.03 %


def test_5_the_free_limit_is_finite_and_near_its_known_spread():
    # The run of the expected failure above has finite values, and its spread is at most
    # `NO_CORE_GUARD` times the spread of the reason of the mark.
    fz = limit_fz()
    assert all(math.isfinite(value) for value in fz.values()), fz
    spread = (max(fz.values()) - min(fz.values())) / abs(fz[0.0])
    assert spread <= NO_CORE_GUARD * LIMIT_SPREAD, (spread, fz)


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
    # 0.01 N is a number of the plan, with no source: 19.31 says "no drift", the prototype gave
    # 0.0000 N in fp64, and 0.01 N is the run band (1e-4) on the elevator Fz of 72.8 N.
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
