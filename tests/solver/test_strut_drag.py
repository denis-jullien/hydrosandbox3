"""The spray and the wave drag of a strut that pierces the calm-water surface (free-surface
design 5.6; `walree1999` eq. 2.111, 2.112; stage 5 plan task 7).

The term is a host term next to the pod drag of design 19.36 (`sim.appendages`): the trim,
`linearize`, `advance` (through `trim.terms_of`) and the captive and prescribed cases
(`Simulator._viscous_loads`) read it on both engines. The coarse reference boat of
`trim_craft.coarse_boat_solve` with its section tables: its two struts (chord 0.1 m and
0.08 m, t/c 0.12) pass the plane at a height of 0.30 m.
"""

import dataclasses
import math

import numpy as np
import pytest
from trim_craft import TABLES, TrimSetup, boat_craft, coarse_boat_solve

import hydrosandbox as hs
from hydrosandbox.health import grouped
from hydrosandbox.sim import appendages as appendages_module
from hydrosandbox.sim import simulator as simulator_module
from hydrosandbox.sim.appendages import (
    SPRAY_COEFFICIENT,
    STRUT_LOW_FROUDE_KIND,
    StrutLoads,
    WaterlineItem,
    strut_loads,
    strut_waterline_drag,
    waterline_of,
)
from hydrosandbox.sim.statics import G_MS2
from hydrosandbox.solver.surface import pose_of

RHO = 1025.0
HEIGHT_M = 0.30
PITCH = 0.05


def _q_t2(speed: float, t: float) -> float:
    return 0.5 * RHO * speed**2 * t**2


def test_spray_and_wave_drag_values():
    """`walree1999` eq. 2.111/2.112: Fn_c 1.0 -> C_Ds 0.24, C_Dw 1.0 on t^2; Fn_c 2.5 -> C_Dw 0;
    Fn_c 0.3 -> C_Dw 0 and the health line."""
    chord, t = 0.1, 0.012
    speed_of = lambda froude: froude * math.sqrt(G_MS2 * chord)
    for froude, wave in ((1.0, 1.0), (1.9, 0.1), (0.6, 1.4), (2.0, 0.0), (2.5, 0.0)):
        speed = speed_of(froude)
        drag, line = strut_waterline_drag(t, speed, chord, RHO, strut="s")
        assert drag == pytest.approx(_q_t2(speed, t) * (0.24 + wave), rel=1e-12), froude
        assert line is None, froude
    assert SPRAY_COEFFICIENT == 0.24
    for froude in (0.3, 0.5):
        speed = speed_of(froude)
        drag, line = strut_waterline_drag(t, speed, chord, RHO, strut="s")
        assert drag == pytest.approx(_q_t2(speed, t) * 0.24, rel=1e-12)
        assert line is not None and "2.112" in line.text and f"{froude:.3g}" in line.text
        # The number of the record: the distance of the Froude number from the limit 0.5.
        assert line.kind == STRUT_LOW_FROUDE_KIND and line.subject == ("s",)
        assert line.text.startswith("strut s: the chord Froude number")
        assert line.number == pytest.approx(0.5 - froude, abs=1e-12)
    assert strut_waterline_drag(t, 0.0, chord, RHO, strut="s") == (0.0, None)


def _solve(free_surface: str) -> hs.Solve:
    return dataclasses.replace(coarse_boat_solve(free_surface),  # type: ignore[arg-type]
                               tables=hs.read_section_tables(TABLES / "boat"),
                               transition="tripped")


@pytest.fixture(scope="module")
def reference() -> TrimSetup:
    return boat_craft(engine="reference", settings=_solve("image"))


def _items(boat: TrimSetup) -> tuple[WaterlineItem, ...]:
    items = boat.sim._waterlines  # pyright: ignore[reportPrivateUsage]
    assert items
    return items


def _level(speed: float, pitch: float) -> dict:
    return {hs.flight.surge: speed * math.cos(pitch), hs.flight.heave: speed * math.sin(pitch)}


def test_the_waterline_section_of_a_strut(reference: TrimSetup) -> None:
    """Level pose, the body origin 0.30 m above the plane: the front strut (a straight vertical
    strut of one section) meets the plane at body z 0.30 m; its waterline section has the chord
    0.1 m and the thickness t/c x chord (the airfoil of the shape: 1e-4 relative, the chordwise
    sampling of `WATERLINE_POINTS`). The drag of the item is `strut_waterline_drag` along the
    onset at the middle of that chord."""
    boat = reference
    items = _items(boat)
    by_name = {item.part.name: item for item in items}
    assert set(by_name) == {"front_strut", "rudder"}
    item = by_name["front_strut"]
    pose = pose_of(HEIGHT_M, 0.0, 0.0)
    section = waterline_of(item, np.eye(3), np.zeros(3), pose)
    assert section is not None
    assert section.point_m[2] == pytest.approx(HEIGHT_M, rel=0, abs=1e-12)
    shape = boat.sim.mesh.shape_of(item.part)
    ratio = shape.airfoil(section.eta).thickness_ratio
    assert section.chord_m == pytest.approx(0.1, rel=1e-12)
    assert section.thickness_m == pytest.approx(ratio * 0.1, rel=1e-4)
    # No waterline: the whole craft under the plane, or above it.
    assert waterline_of(item, np.eye(3), np.zeros(3), pose_of(-1.0, 0.0, 0.0)) is None
    assert waterline_of(item, np.eye(3), np.zeros(3), pose_of(1.0, 0.0, 0.0)) is None

    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    joints = {signal: 0.0 for signal in boat.sim._layout.joint_signals}  # pyright: ignore[reportPrivateUsage]
    with_pose = strut_loads(items, boat.sim._layout.frames, nu, joints, RHO, pose)  # pyright: ignore[reportPrivateUsage]
    row = items.index(item)
    drag, line = strut_waterline_drag(section.thickness_m, 6.0, section.chord_m, RHO,
                                       strut="front_strut")
    assert line is None  # Fn_c = 6 / sqrt(g 0.1) = 6.06: spray only
    force = with_pose.wrench[row, :3]
    np.testing.assert_allclose(force, [-drag, 0.0, 0.0], rtol=0, atol=1e-12 * drag)
    np.testing.assert_allclose(with_pose.wrench[row, 3:], np.cross(section.point_m, force),
                               rtol=0, atol=1e-12 * drag)
    assert np.array_equal(with_pose.total, with_pose.wrench.sum(axis=0))
    print(f"front strut at the waterline: t {section.thickness_m * 1e3:.4f} mm, spray drag "
          f"{drag:.4f} N at 6 m/s")


def test_a_slow_captive_case_has_the_wave_drag_and_a_slower_one_the_line(
        reference: TrimSetup, monkeypatch: pytest.MonkeyPatch) -> None:
    """The strut drag is in the captive result (`Simulator._viscous_loads`): the result with
    the term less the result with no term (the same solve, `strut_loads` replaced by zeros) is
    the wrench of `strut_loads`. At 1.0 m/s the chord Froude number of the front
    strut is 1.01 (wave drag on); at 0.4 m/s it is 0.40 and the health line is in the result."""
    boat = reference
    pose = {hs.flight.height: HEIGHT_M, hs.flight.pitch: PITCH}
    case = hs.Captive(_level(1.0, PITCH), pose=pose)
    found = boat.sim.captive(case)
    real = appendages_module.strut_loads

    def no_term(*args, **kwargs) -> StrutLoads:
        found = real(*args, **kwargs)
        return StrutLoads(np.zeros_like(found.wrench), np.zeros(6), ())

    monkeypatch.setattr(simulator_module, "strut_loads", no_term)
    without = boat.sim.captive(case)
    monkeypatch.undo()
    items = _items(boat)
    nu = np.array([math.cos(PITCH), 0.0, math.sin(PITCH), 0.0, 0.0, 0.0])
    joints = {signal: 0.0 for signal in boat.sim._layout.joint_signals}  # pyright: ignore[reportPrivateUsage]
    loads = real(items, boat.sim._layout.frames, nu, joints, RHO, pose_of(HEIGHT_M, 0.0, PITCH))  # pyright: ignore[reportPrivateUsage]
    term = loads.total
    assert term[0] < 0.0 and term[2] != 0.0  # drag along the onset (the heave of the pitch)
    np.testing.assert_allclose(np.asarray(found.total_wrench_body)
                               - np.asarray(without.total_wrench_body), term, rtol=0,
                               atol=1e-9 * np.abs(term).max())
    for item, row in zip(items, loads.wrench, strict=True):
        part = boat.craft.part(item.part.name)
        np.testing.assert_allclose(found.loads.of(part).viscous_wrench_body
                                   - without.loads.of(part).viscous_wrench_body, row, rtol=0,
                                   atol=1e-9 * np.abs(term).max())
    slow = boat.sim.captive(hs.Captive(_level(0.4, PITCH), pose=pose))
    (front,) = [line for line in slow.health_lines
                if line.kind == STRUT_LOW_FROUDE_KIND and line.subject == ("front_strut",)]
    # The words typed here are the guard of the words of the line in a result. The Froude number
    # in the words is not typed: it is the speed of this case in the words only.
    assert front.text.startswith("strut front_strut: the chord Froude number at the waterline is ")
    assert front.text.endswith(": walree1999 eq. 2.112 gives no strut wave drag there, so the "
                               "wave drag is 0 (the spray drag of eq. 2.111 stays)")
    print(f"strut term at 1.0 m/s: {term[:3].round(5).tolist()} N")


@pytest.mark.gpu
def test_warp_captive_with_the_strut_drag_is_in_the_run_band_of_the_reference(
        reference: TrimSetup) -> None:
    """Twin (check I4): the coarse boat with its section tables on the two engines, a captive
    case at a pose with the two struts through the plane, at 1.0 m/s (wave and spray drag): the
    total wrench and the wrench of each strut within `RUN_BAND`. The term is a host term that
    the two engines share (`Simulator._viscous_loads`); the twin checks that it meets the
    engine values at the pose of each engine run. The strut term is more than ten times the
    band, so the band does not hide it."""
    from hydrosandbox.solver.device.compare import RUN_BAND

    warp = boat_craft(engine="warp", settings=_solve("image"))
    case = hs.Captive(_level(1.0, PITCH), pose={hs.flight.height: HEIGHT_M,
                                                hs.flight.pitch: PITCH})
    want, found = reference.sim.captive(case), warp.sim.captive(case)
    total_want = np.asarray(want.total_wrench_body)
    total_found = np.asarray(found.total_wrench_body)
    for rows in (slice(0, 3), slice(3, 6)):
        scale = np.abs(total_want[rows]).max()
        assert np.abs(total_found[rows] - total_want[rows]).max() <= RUN_BAND * scale
    items = _items(reference)
    nu = np.array([math.cos(PITCH), 0.0, math.sin(PITCH), 0.0, 0.0, 0.0])
    joints = {signal: 0.0 for signal in reference.sim._layout.joint_signals}  # pyright: ignore[reportPrivateUsage]
    term = strut_loads(items, reference.sim._layout.frames, nu, joints, RHO,  # pyright: ignore[reportPrivateUsage]
                       pose_of(HEIGHT_M, 0.0, PITCH))
    force_scale = max(float(np.linalg.norm(want.loads.of(p).wrench_body[:3]))
                      for p in reference.craft.lifting_parts())
    assert np.abs(term.wrench[:, :3]).max() > 10.0 * RUN_BAND * force_scale
    for item in items:
        part = reference.craft.part(item.part.name)
        a, b = want.loads.of(part).viscous_wrench_body, found.loads.of(part).viscous_wrench_body
        assert np.abs(b[:3] - a[:3]).max() <= RUN_BAND * force_scale, item.part.name


@pytest.mark.gpu
def test_a_flight_step_has_the_strut_drag(monkeypatch: pytest.MonkeyPatch) -> None:
    """`advance` with "image" and the section tables (the coarse boat on the Warp engine, trimmed
    at 0.30 m): one step of a state less one step of its copy with no strut term (`terms_of`
    with no pose) is the wrench of `strut_loads` at the pose of the state, on the
    viscous loads of each strut (at the frame poses of the step: the rudder is on the rake and
    the yaw joints)."""
    from hydrosandbox.sim import advance as advance_module

    boat = boat_craft(engine="warp", settings=_solve("image"))
    sim = boat.sim
    trim = sim.trim_problem(motion=hs.STRAIGHT).solve({**boat.pins, hs.flight.height: HEIGHT_M})
    state = sim.state(trim)
    other = state.copy()
    command, push = sim.command(trim), sim.thrust_of(trim)
    found = sim.advance(state, command, outside=push)
    real = advance_module.terms_of

    def no_pose(*args, **kwargs):
        kwargs.pop("pose", None)
        return real(*args, **kwargs)

    monkeypatch.setattr(advance_module, "terms_of", no_pose)
    without = sim.advance(other, command, outside=push)
    monkeypatch.undo()
    pose = pose_of(HEIGHT_M, 0.0, trim[hs.flight.pitch])
    items = _items(boat)
    joints = {**{s: 0.0 for s in sim._layout.joint_signals}, **trim.angles}  # pyright: ignore[reportPrivateUsage]
    context = state._context  # pyright: ignore[reportPrivateUsage]
    loads = real(context, trim.nu, joints, trim.speeds, pose=pose).struts
    assert loads is not None
    assert np.abs(loads.wrench[:, 0]).min() > 0.1  # spray drag of each strut, N
    for item, row in zip(items, loads.wrench, strict=True):
        part = boat.craft.part(item.part.name)
        np.testing.assert_allclose(found.loads.of(part).viscous_wrench_body
                                   - without.loads.of(part).viscous_wrench_body, row, rtol=0,
                                   atol=1e-9 * np.abs(row).max())


def test_a_prescribed_march_has_the_strut_drag_of_each_step(
        reference: TrimSetup, monkeypatch: pytest.MonkeyPatch) -> None:
    """A prescribed march with "image" and the section tables (reference engine, 3 steps at
    0.4 m/s level, the pose of the captive cases): the result less the result with
    `strut_loads` zeroed is the wrench of `strut_loads` at the pose of each step
    (`march_poses`), on each strut. The chord Froude number of the front strut is 0.40, so each
    step has the health line, and the text has one line with the steps."""
    from hydrosandbox.sim.simulator import march_poses

    boat = reference
    pose = {hs.flight.height: HEIGHT_M, hs.flight.pitch: PITCH}
    steps = 3
    case = hs.Prescribed(_level(0.4, PITCH), duration_s=steps * boat.sim.solve.dt_s, pose=pose)
    found = boat.sim.prescribed(case)
    real = appendages_module.strut_loads

    def no_term(*args, **kwargs) -> StrutLoads:
        made = real(*args, **kwargs)
        return StrutLoads(np.zeros_like(made.wrench), np.zeros(6), ())

    monkeypatch.setattr(simulator_module, "strut_loads", no_term)
    without = boat.sim.prescribed(case)
    monkeypatch.undo()
    assert found.time_s is not None
    count = len(found.time_s)
    nu = np.tile([0.4 * math.cos(PITCH), 0.0, 0.4 * math.sin(PITCH), 0.0, 0.0, 0.0], (count, 1))
    poses = march_poses(case, nu, boat.sim.solve.dt_s)
    items = _items(boat)
    joints = {signal: 0.0 for signal in boat.sim._layout.joint_signals}  # pyright: ignore[reportPrivateUsage]
    for k in range(count):
        term = real(items, boat.sim._layout.frames, nu[k], joints, RHO, poses[k])  # pyright: ignore[reportPrivateUsage]
        assert term.total[0] < 0.0
        for item, row in zip(items, term.wrench, strict=True):
            part = boat.craft.part(item.part.name)
            np.testing.assert_allclose(
                np.asarray(found.loads.of(part).viscous_wrench_body)[k]
                - np.asarray(without.loads.of(part).viscous_wrench_body)[k], row, rtol=0,
                atol=1e-9 * np.abs(term.wrench).max())
    groups = [group for group in grouped(found.health_lines)
              if group.line.kind == STRUT_LOW_FROUDE_KIND and group.line.subject == ("front_strut",)]
    # One group for the condition, with a line at each step and the same text at each step
    # (design 19.46, change 1: the text "steps 0 to {count - 1}: T").
    assert len(groups) == 1, found.health
    (group,) = groups
    assert (group.first, group.last, group.count, group.uniform) == (0, count - 1, count, True)
    print(f"{count} steps; {group.line.text[-48:]}")
