"""The march of the simulator in a sea (plan B of stage 6, tasks 6 and 7): `hs.Simulator.prescribed`
with `hs.Prescribed(..., sea=, heading_deg=)` on the reference engine and on the Warp engine.

The tests that run the GPU engine have the marker `gpu`: with no CUDA device they fail, they do
not skip (decision 13)."""

import copy
import dataclasses
import subprocess
import sys
from functools import cache

import numpy as np
import pytest
from built_crafts import typed_minipoc, typed_tables
from flight_craft import pod_on_joint
from oracle import stored
from trim_craft import TABLES, boat_craft, coarse_boat_solve

import hydrosandbox as hs
from hydrosandbox.case.result import result_arrays, result_from
from hydrosandbox.health import Group, grouped
from hydrosandbox.sea.report import SEA_NOT_DEEP_KIND, SEA_PERIOD_RANGE_KIND, SEA_STEEP_KIND
from hydrosandbox.sim import sea_report
from hydrosandbox.sim.engines import ReferenceEngine, WarpEngine
from hydrosandbox.sim.sea_report import (
    POINT_ABOVE_SEA_STEP,
    POINTS_ABOVE_SEA_KIND,
    above_counts,
    foil_fit_points,
)
from hydrosandbox.sim.simulator import POSE_NO_EFFECT, march_frames, march_poses
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.sea_step import fit_points, sea_steps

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
    with pytest.raises(hs.InvalidDefinition, match="1080 components; the engine 'warp' takes 1024"):
        _sim("warp").prescribed(_case(sea=big))


def test_the_row_limit_is_a_class_value_of_each_engine_and_the_refusal_names_the_engine(
        monkeypatch):
    # No Warp import: the limit of the Warp engine is a class value (`solver.sea_step.SEA_ROWS`).
    assert (ReferenceEngine.SEA_ROW_LIMIT, WarpEngine.SEA_ROW_LIMIT) == (None, 1024)
    probe = subprocess.run(
        [sys.executable, "-c", ("import sys, hydrosandbox.sim.engines as e; "
                                "print(e.WarpEngine.SEA_ROW_LIMIT, 'warp' in sys.modules)")],
        capture_output=True, text=True, check=True)
    assert probe.stdout.split() == ["1024", "False"]
    sim = _sim("reference")
    monkeypatch.setattr(sim._engine, "SEA_ROW_LIMIT", 15)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(hs.InvalidDefinition,
                       match="16 components; the engine 'reference' takes 15") as caught:
        sim.prescribed(_case())
    assert caught.value.data["engine"] == "reference"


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


@pytest.mark.gpu
def test_the_two_engines_in_a_march_in_a_sea_through_the_simulator(gpu):
    reference = _reference_march("image sea")
    device = _sim("warp", "image").prescribed(_case())
    scale = np.max(np.abs(reference.total_wrench_body[:, :3]))
    assert np.max(np.abs(device.total_wrench_body[:, :3]
                         - reference.total_wrench_body[:, :3])) <= 1e-4 * scale


def test_the_result_has_the_record_of_the_sea():
    result = _sim("reference").prescribed(_case())
    assert result.sea is not None and result.time_s is not None   # the types for the checker
    assert result.sea.height_m.shape == result.time_s.shape == result.sea.plane_miss_m.shape
    want = [float(SEA.height_m([[6.0 * n * DT, 0.0]], n * DT)[0]) for n in range(10)]
    assert result.sea.height_m == pytest.approx(want, abs=1e-12)
    assert np.all(result.sea.plane_miss_m >= 0.0) and np.any(result.sea.plane_miss_m > 0.0)
    assert not result.sea.height_m.flags.writeable


def test_a_case_with_no_sea_has_no_record():
    calm = _sim("reference").prescribed(hs.Prescribed({FL.surge: 6.0}, duration_s=9 * DT))
    assert calm.sea is None


STEEP = hs.Sea.jonswap(significant_height_m=1.0, peak_period_s=3.0, from_deg=0.0, seed=1,
                       frequencies=4, directions=4)
"""A sea with limit lines (`Sea.describe`): too steep for its spectrum."""


SEA_KINDS = (SEA_STEEP_KIND, SEA_PERIOD_RANGE_KIND, SEA_NOT_DEEP_KIND)
"""The kinds of the limit lines of a sea (`Sea.describe`)."""


def _sea_lines(result: hs.Result) -> list[tuple[str, tuple[str, ...], str]]:
    """The name of the kind, the subject and the text of each limit line of the sea in `result`,
    sorted (the order of the lines is not a contract, question 24)."""
    return sorted((line.kind.name, line.subject, line.text) for line in result.health_lines
                  if line.kind in SEA_KINDS)


def _described(sea: hs.Sea) -> list[tuple[str, tuple[str, ...], str]]:
    """`_sea_lines` of the limit lines of `sea.describe()`, with the words "sea: " that the
    simulator puts before each."""
    return sorted((line.kind.name, line.subject, "sea: " + line.text)
                  for line in sea.describe().health_lines)


def _above(result: hs.Result) -> list[Group]:
    """The groups of the lines of `POINTS_ABOVE_SEA_KIND` of `result`."""
    return [group for group in grouped(result.health_lines)
            if group.line.kind == POINTS_ABOVE_SEA_KIND]


def test_the_limit_lines_of_the_sea_are_in_the_health_one_time():
    assert STEEP.describe().lines                     # the test needs one line or more
    result = _sim("reference").prescribed(_case(sea=STEEP))
    for want in STEEP.describe().lines:
        assert result.health.count("sea: " + want) == 1
    # Each limit line of the sea one time, with its kind and its subject.
    assert _sea_lines(result) == _described(STEEP)
    # With "none": no line of the points above the sea.
    assert not _above(result)


def test_a_sea_that_is_not_deep_gives_its_line_in_a_march():
    # The sea `SEA` in water 1 m deep: the peak period 2.5 s gives a length of about 9.8 m
    # (estimate), so 1 m is less than half the length (dnv2010 3.2.2.6). Two steps: a count of
    # steps is not a value of the line.
    shallow = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=4, directions=4), seed=2,
                        depth_m=1.0)
    result = _sim("reference").prescribed(_case(steps=2, sea=shallow))
    (want,) = [line for line in shallow.describe().health_lines
               if line.kind == SEA_NOT_DEEP_KIND]
    assert [line.text for line in result.health_lines if line.kind == SEA_NOT_DEEP_KIND] == [
        "sea: " + want.text]


def _top_m(foil: bool) -> float:
    """The body z of the highest fit point of the reference boat: of a lifting part that is not
    a strut (`foil` True), or of any lifting part."""
    vessel, mesh, _ = _boat()          # the craft and the mesh that `_sim` builds
    lay = layout(vessel, mesh)
    points = fit_points(lay)[0]
    if foil:
        points = points[foil_fit_points(lay)]
    return float(np.min(points[:, 2]))


def _shallow_marches(free_surface: str, foil: bool = True) -> tuple[hs.Result, hs.Result]:
    """Two marches of 200 steps on the Warp engine with `sea_surface` "calm" and the highest fit
    point (`_top_m(foil)`) 0.05 m below calm water: in a high regular head sea and in a low
    one."""
    # sea_surface "calm": the plane stays at calm water, so in a trough a point just below calm
    # water is above the local sea. 200 steps are 1 s: one encounter period of this head sea at
    # 6 m/s is 0.985 s, so the craft goes through a trough (0.3 m below calm water). The Warp
    # engine: the line is made on the host, and 200 reference steps are too slow for the
    # default tier.
    shallow = {FL.height: _top_m(foil) - 0.05}
    high = hs.Sea.regular(height_m=0.6, period_s=2.5, from_deg=0.0)
    low = hs.Sea.regular(height_m=0.02, period_s=2.5, from_deg=0.0)
    sim = _sim("warp", free_surface, "calm")
    return (sim.prescribed(_case(steps=200, sea=high, pose=shallow)),
            sim.prescribed(_case(steps=200, sea=low, pose=shallow)))


@pytest.mark.gpu
def test_a_point_above_the_local_sea_and_below_the_plane_gives_the_line(gpu):
    # With a free surface (the image): the plane keeps the point in the water (R34). The point
    # is a foil point (R37: the line counts no strut point).
    high, low = _shallow_marches("image")
    for result in (high, low):
        assert result.time_s is not None and len(result.time_s) == 200
    # One group of more than one step, with no gap (the words "steps a to b").
    (group,) = _above(high)
    assert group.count > 1 and group.first is not None and group.last is not None
    assert group.first < group.last and group.last - group.first + 1 == group.count
    assert not _above(low)


@cache
def _steep_march() -> tuple[hs.Prescribed, hs.Result]:
    """The case and the result of the march with the two kinds of sea line: the steep sea, the
    image and `sea_surface` "calm", the highest foil point 0.05 m below calm water, 200 steps on
    the Warp engine (as `_shallow_marches`). Measured before this change: two runs of steps
    above the sea (steps 0 to 40 and 164 to 199)."""
    shallow = {FL.height: _top_m(foil=True) - 0.05}
    case = _case(steps=200, sea=STEEP, pose=shallow)
    return case, _sim("warp", "image", "calm").prescribed(case)


@pytest.mark.gpu
def test_a_march_has_the_two_kinds_of_sea_line(gpu):
    # One result with each kind (`Simulator.prescribed`): the limit lines of the sea with the
    # prefix "sea: ", and the one group of `POINTS_ABOVE_SEA_KIND` (the order of the lines is
    # not a contract, question 24).
    _, result = _steep_march()
    assert result.time_s is not None and len(result.time_s) == 200
    assert STEEP.describe().lines and _sea_lines(result) == _described(STEEP)
    assert len(_above(result)) == 1


@pytest.mark.gpu
def test_a_march_gives_one_line_for_the_points_above_the_sea(gpu):
    # The march of `_steep_march`, which gives several runs of steps above the sea. Each step
    # with a count above 0 gives a step line; the lines make one group (design 19.46, change 3).
    case, result = _steep_march()
    sim = _sim("warp", "image", "calm")
    fit = sim._sea_fit  # pyright: ignore[reportPrivateUsage]
    assert result.time_s is not None
    nu = np.tile([6.0, 0.0, 0.0, 0.0, 0.0, 0.0], (len(result.time_s), 1))
    seas = sea_steps(STEEP, march_frames(case, nu, DT), fit.points, fit.weights, fit.surface)
    counts = above_counts(seas, fit.points, fit.foil)
    steps = [step for step, count in enumerate(counts) if count > 0]
    runs = sum(1 for step in steps if step - 1 not in steps)
    assert runs > 1
    (group,) = _above(result)
    assert (group.first, group.last, group.count) == (steps[0], steps[-1], len(steps))
    assert group.line.number == max(counts)
    assert group.line.text == POINT_ABOVE_SEA_STEP.format(count=max(counts))


def test_the_one_line_gives_the_ends_of_the_runs_with_a_count(monkeypatch):
    # The rule of the step lines with given counts (`above_counts` replaced): steps with no
    # point above the sea at the two ends of the march and between the runs give no line.
    points, foil = np.zeros((1, 3)), np.ones(1, dtype=bool)
    monkeypatch.setattr(sea_report, "above_counts", lambda *_: [0, 2, 2, 0, 0, 5, 1, 0])
    lines = sea_report.points_above_sea((), points, foil)
    assert [(line.step, line.number, line.origin) for line in lines] == [
        (1, 2.0, "step"), (2, 2.0, "step"), (5, 5.0, "step"), (6, 1.0, "step")]
    assert all(line.kind == POINTS_ABOVE_SEA_KIND for line in lines)
    assert lines[2].text == POINT_ABOVE_SEA_STEP.format(count=5)
    monkeypatch.setattr(sea_report, "above_counts", lambda *_: [0, 0, 0])
    assert sea_report.points_above_sea((), points, foil) == ()


@pytest.mark.gpu
def test_a_strut_point_above_the_local_sea_gives_no_line(gpu):
    # R37: the highest fit point is a strut strip (the top of the front strut). It is 0.05 m
    # below calm water; the highest foil point is then more than 0.35 m below calm water, below
    # the trough of the high sea (0.3 m), so only strut strips are between the sea and the
    # plane: no line.
    assert _top_m(foil=True) - _top_m(foil=False) > 0.3
    high, _ = _shallow_marches("image", foil=False)
    assert high.time_s is not None and len(high.time_s) == 200
    assert not _above(high)


@pytest.mark.gpu
def test_with_no_free_surface_a_point_above_the_local_sea_gives_no_line(gpu):
    # With "none" no plane keeps a point in the water: no health line of the surface (sea design
    # 6.3, R34).
    high, _ = _shallow_marches("none")
    assert high.time_s is not None and len(high.time_s) == 200
    assert not _above(high)


@pytest.mark.gpu
def test_a_march_in_a_sea_with_section_tables_runs_through_the_simulator(gpu):
    # The frozen typed MiniPOC with its section tables, the image, 5 steps: the loads are
    # finite, the viscous loads are there, and the sea changes the loads.
    vessel, plan = typed_minipoc()
    solve = dataclasses.replace(plan, tables=typed_tables("minipoc"), free_surface="image")
    sim = hs.build(vessel, hs.mesh(vessel, solve), solve)
    motion = {FL.surge: 6.0}
    pose = {FL.height: 0.15, FL.pitch: 0.02}
    duration = 4 * solve.dt_s
    run = sim.prescribed(hs.Prescribed(motion, duration_s=duration, sea=SEA, pose=pose))
    calm = sim.prescribed(hs.Prescribed(motion, duration_s=duration, pose=pose))
    assert run.time_s is not None and len(run.time_s) == 5
    assert np.all(np.isfinite(run.total_wrench_body))
    parts = [vessel.part(name) for name in vessel.part_names()]
    viscous = [run.loads.of(part).viscous_wrench_body for part in parts
               if isinstance(part, hs.Foil | hs.Strut)]
    assert viscous and any(np.any(value != 0.0) for value in viscous)
    assert not np.allclose(run.total_wrench_body, calm.total_wrench_body, rtol=1e-3)


def test_the_frames_of_a_march_give_the_poses_of_the_march():
    # The frame of the engines (`march_frames`, with the heading) and the calm pose of a march
    # with no sea (`march_poses`, no heading) come from two loops: they must give one pose.
    steps = 50
    case = _case(steps=steps, heading_deg=30.0, pose={FL.roll: 0.05, FL.pitch: 0.03})
    nu = np.tile([6.0, 0.2, -0.1, 0.3, -0.2, 0.4], (steps, 1))
    frames, poses = march_frames(case, nu, DT), march_poses(case, nu, DT)
    assert len(frames) == len(poses) == steps
    e_z = np.array([0.0, 0.0, 1.0])
    for n, (frame, pose) in enumerate(zip(frames, poses, strict=True)):
        assert frame.position_ned[2] == pytest.approx(pose.z0_m, abs=1e-12)
        assert frame.rotation.T @ e_z == pytest.approx(pose.down, abs=1e-12)
        assert frame.time_s == n * DT


def test_the_kept_form_holds_the_record():
    result = _sim("reference").prescribed(_case())
    arrays, record = result_arrays(result)
    assert record["sea"] is True and "sea/height_m" in arrays and "sea/plane_miss_m" in arrays
    # `result_from` of these values (its other arguments as the present tests of the kept
    # results give them) has np.array_equal arrays in `.sea`; the same record with no "sea"
    # key and no "sea/..." arrays gives `.sea is None`.
    craft = _boat()[0]
    back = result_from(arrays, record, craft)
    assert result.sea is not None and back.sea is not None       # the types for the checker
    assert np.array_equal(back.sea.height_m, result.sea.height_m)
    assert np.array_equal(back.sea.plane_miss_m, result.sea.plane_miss_m)
    before = {key: value for key, value in record.items() if key != "sea"}
    plain = {key: value for key, value in arrays.items() if not key.startswith("sea/")}
    assert result_from(plain, before, craft).sea is None
    # A case with no sea has no "sea" key and no "sea/..." array in its kept form.
    calm_arrays, calm_record = result_arrays(_reference_march("no sea"))
    assert "sea" not in calm_record
    assert not [key for key in calm_arrays if key.startswith("sea/")]


HELD = (FL.surge, FL.sway, FL.heave, FL.roll_rate, FL.pitch_rate, FL.yaw_rate)
"""The six body velocities: a held flight keeps them at the trim."""


def test_the_pods_of_a_march_in_a_sea_are_the_pods_of_a_flight():
    # A craft with section tables and a pod on a joint, the reference engine, coarse, the trim
    # at 0.35 (BUILT with the prototype, probe/real_steps.py: 4.4 s; the pod force in SEA
    # differs from calm water by 1.7e-3 N in x and 3.5e-2 N in z at the first step). A held
    # flight of K = 4 steps and the march with the same velocities, angles, pose and sea (the
    # pod drag does not read the flow state). The march has the pose of the state of the trim
    # (`make_state`: roll 0, the pitch of the trim, the height of the trim) and heading 0, so
    # the two see the same frames (`test_sea_flight.py`).
    steps = 4
    craft = pod_on_joint()
    solve = dataclasses.replace(coarse_boat_solve("image"),
                                tables=hs.read_section_tables(TABLES / "boat"),
                                transition="tripped")
    boat = boat_craft(craft, "reference", solve)
    sim = boat.sim
    trim = sim.trim_problem(motion=hs.STRAIGHT).solve({**boat.pins, FL.height: 0.35})
    pod = craft.part("pod", hs.Pod)
    state = sim.state(trim, held=HELD)
    command = sim.command(trim)
    outs = [sim.advance(state, command, sea=SEA) for _ in range(steps)]
    assert all(out.stepped for out in outs)
    motion = {q: float(v) for q, v in zip(HELD, trim.nu, strict=True)}
    pose = {FL.height: 0.35, FL.pitch: float(trim[FL.pitch]), FL.roll: 0.0}
    duration = (steps - 1) * sim.solve.dt_s
    angles = dict(trim.angles)
    result = sim.prescribed(hs.Prescribed(motion, duration_s=duration, angles=angles, sea=SEA,
                                          heading_deg=0.0, pose=pose))
    calm_result = sim.prescribed(hs.Prescribed(motion, duration_s=duration, angles=angles,
                                               pose=pose))
    assert result.time_s is not None and len(result.time_s) == steps
    for k, out in enumerate(outs):
        assert np.allclose(out.loads.of(pod).wrench_body,
                           result.loads.of(pod).wrench_body[k], rtol=0.0, atol=1e-12)
    assert np.abs(result.loads.of(pod).wrench_body[0]
                  - calm_result.loads.of(pod).wrench_body[0]).max() > 1e-6
