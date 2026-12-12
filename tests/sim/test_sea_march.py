"""The march of the simulator in a sea (plan B of stage 6, task 6): `hs.Simulator.prescribed`
with `hs.Prescribed(..., sea=, heading_deg=)` on the reference engine and on the Warp engine.

The tests that run the GPU engine have the marker `gpu`: with no CUDA device they fail, they do
not skip (decision 13)."""

import copy
import dataclasses
from functools import cache

import numpy as np
import pytest
from oracle import stored

import hydrosandbox as hs
from hydrosandbox.sim.simulator import POSE_NO_EFFECT, SEA_HOST_LOADS, march_frames

FL = hs.flight
SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=4, directions=4), seed=2)
DT = 0.005
HEIGHT = -0.3             # the body origin 0.3 m below calm water: each part is in the water


@cache
def _boat():
    """The reference boat as `_boat` of `tests/sim/test_engine.py`: dt_s 0.005, reference speed
    6.0, speed range (4.0, 10.0), `free_wake_m` None. The mesh does not depend on
    `free_surface` or `sea_surface` (`_sim` sets them on the config)."""
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    free_surface="none")
    return vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, free_wake_m=None)


@cache
def _sim(engine: str, free_surface: str = "none", sea_surface: str = "plane") -> hs.Simulator:
    vessel, mesh, config = _boat()
    solve = dataclasses.replace(config, free_surface=free_surface, sea_surface=sea_surface)
    if engine == "reference":
        solve = dataclasses.replace(solve, engine="reference")
    return hs.build(vessel, mesh, solve)


def _case(steps=10, heading_deg=0.0, sea=SEA, pose=None):
    return hs.Prescribed({FL.surge: 6.0}, duration_s=(steps - 1) * DT, sea=sea,
                         heading_deg=heading_deg, pose={FL.height: HEIGHT, **(pose or {})})


def _stored(result: hs.Result) -> hs.Result:
    """`result` as the store keeps it (`_stored` of `tests/sim/test_engine.py`): a copy, with
    `step_time_s` 0 and `made_by["code"]` `"stored"`."""
    kept = copy.deepcopy(result)
    return dataclasses.replace(kept, step_time_s=0.0, made_by={**kept.made_by, "code": "stored"})


@stored
def _reference_march(name: str) -> hs.Result:
    """The reference result that more than one test reads (kept in the store of
    `tests/oracle.py`): `"sea"`, `_case()` with no free surface; `"no sea"`, the same motion
    with no sea and no pose; `"image sea"`, `_case()` with the image."""
    if name == "sea":
        return _stored(_sim("reference").prescribed(_case()))
    if name == "no sea":
        return _stored(_sim("reference").prescribed(
            hs.Prescribed({FL.surge: 6.0}, duration_s=9 * DT)))
    assert name == "image sea", name
    return _stored(_sim("reference", "image").prescribed(_case()))


def test_the_frames_of_a_march():
    case = _case(steps=4, heading_deg=90.0)
    nu = np.tile([6.0, 0.0, 0.0, 0.0, 0.0, 0.0], (4, 1))
    frames = march_frames(case, nu, DT)
    assert len(frames) == 4
    assert frames[0].position_ned == pytest.approx([0.0, 0.0, 0.3])
    assert frames[0].time_s == 0.0 and frames[3].time_s == pytest.approx(3 * DT)
    east = np.array([0.0, 1.0, 0.0])                    # heading 90: the body x axis points east
    assert frames[0].rotation @ np.array([1.0, 0.0, 0.0]) == pytest.approx(east, abs=1e-12)
    assert frames[3].position_ned == pytest.approx([0.0, 6.0 * 3 * DT, 0.3], abs=1e-12)


def test_the_heading_changes_the_march():
    lift = [(_reference_march("sea") if h == 0.0
             else _sim("reference").prescribed(_case(heading_deg=h))).total_wrench_body[:, 2]
            for h in (0.0, 90.0, 180.0)]
    scale = np.max(np.abs(lift[0]))
    for one, two in ((0, 1), (0, 2), (1, 2)):
        assert np.max(np.abs(lift[one] - lift[two])) > 1e-3 * scale


def test_a_march_in_a_sea_differs_from_the_march_with_no_sea_and_a_still_sea_does_not():
    sim = _sim("reference")
    calm = _reference_march("no sea")
    still = sim.prescribed(_case(sea=SEA.scaled(0.0)))
    moved = _reference_march("sea")
    assert np.array_equal(still.total_wrench_body, calm.total_wrench_body)
    assert not np.allclose(moved.total_wrench_body, calm.total_wrench_body, rtol=1e-3)


@pytest.mark.parametrize("free_surface", ["none", "image"])
def test_a_sea_needs_the_start_height(free_surface):
    case = hs.Prescribed({FL.surge: 6.0}, duration_s=9 * DT, sea=SEA)
    with pytest.raises(hs.InvalidDefinition, match="a sea needs the start height"):
        _sim("reference", free_surface).prescribed(case)


def test_with_no_free_surface_a_case_with_a_sea_has_no_pose_line():
    assert POSE_NO_EFFECT not in _reference_march("sea").health


@pytest.mark.gpu
def test_the_warp_engine_refuses_a_sea_above_its_capacity(gpu):
    big = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=60, directions=18), seed=1)
    with pytest.raises(hs.InvalidDefinition, match="1080 components.*1024"):
        _sim("warp").prescribed(_case(sea=big))


@pytest.mark.gpu
def test_the_default_sea_of_three_systems_runs_on_the_warp_engine(gpu):
    three = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0), hs.Swell(0.1, 4.0, from_deg=40.0),
                      hs.Swell(0.1, 5.0, from_deg=200.0), seed=1)
    assert len(three) == 675
    result = _sim("warp").prescribed(_case(steps=3, sea=three))
    assert result.time_s is not None and len(result.time_s) == 3


def test_the_two_sea_surface_settings_give_other_results():
    plane = _reference_march("image sea")
    calm = _sim("reference", "image", "calm").prescribed(_case())
    assert not np.allclose(plane.total_wrench_body, calm.total_wrench_body, rtol=1e-4)


def test_the_result_of_a_case_with_a_sea_has_the_line_of_the_host_loads():
    assert SEA_HOST_LOADS in _reference_march("sea").health
    calm = _reference_march("no sea")
    assert SEA_HOST_LOADS not in calm.health


@pytest.mark.gpu
def test_the_two_engines_in_a_march_in_a_sea_through_the_simulator(gpu):
    reference = _reference_march("image sea")
    device = _sim("warp", "image").prescribed(_case())
    scale = np.max(np.abs(reference.total_wrench_body[:, :3]))
    assert np.max(np.abs(device.total_wrench_body[:, :3]
                         - reference.total_wrench_body[:, :3])) <= 1e-4 * scale
