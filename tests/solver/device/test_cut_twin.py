# tests/solver/device/test_cut_twin.py
"""The cut of the lifting parts at the calm-water plane on the device (free-surface design 5.3,
as amended on 2026-12-08: the wetted-span layout of a crossed strut, the zero form of a crossed
foil; stage 5 plan task 5), against the reference cut (`solver.reference.cut`, task 2), and the
preconditioner of the solve made with the image (plan ruling P8).

The MiniPOC at 6 m/s. The ride height of the cut: roll 5 degrees and pitch 2 degrees (the
incidence, given as pitch: the earth velocity is level, decision D3), the plane `ABOVE_M` above
the shallowest rest ring corner, so the plane crosses the two front struts and the two rudders
(the strut tops are dry) and the foils stay under it.

A dry ring has the circulation 0 on both engines (an identity row, a zero column and a zero
right side), so the dry set of the device is the set of rings with `gamma == 0`.

A stated limit (controller ruling (c) of 2026-12-09): near the plane the twin leaves
`RUN_BAND`, also with the same dry set and a converged solve. Measured on the captive case at
pitch 2 degrees, roll 0, with the plane `delta` from the shallowest node of the root line of the
front port strut (`_root_pose`), after the fix of the fold of the laid strut (ruling (i) of fix
round 3: the ring nodes are laid out between the snapped root corner and the waterline, rule 2
of `reference.cut`). The force error is from `probe_near.py`, the folded rings and the worst
segment from `probe_fold.py` (the task 5 probes in `~/claude-scratch/2026-12-08/free-surface/
task5/`):

    delta  shallowest wet foil corner  force error  folded rings  worst segment
    -1e-2  8.3 mm                      4.5e-07      none          front foil, leading
    -3e-3  1.3 mm                      2.6e-06      none          front foil, leading
    -1e-3  0.74 mm, struts laid out    3.0e-05      none          front foil, leading (in band)
    -1e-4  0.43 mm, struts laid out    2.9e-04      none          front foil, leading
    -2e-5  0.35 mm, struts laid out    1.7e-04      none          front foil, leading
    +2e-5  0.31 mm, struts zero form   1.5e-04      -             cause not shown
    +1e-4  0.23 mm, struts zero form   1.5e-04      -             cause not shown
    +1e-3  1.1 mm,  struts zero form   3.5e-05      -             (in band)

Before the fix, the force error at -1e-3, -1e-4 and -2e-5 was 6.1e-03, 8.3e-04 and 1.5e-02: the
root ring row of each front strut (rings 93 and 117) folded, and the two engines took two
different values from a degenerate pair of segments. Now no ring folds, and the worst segment is
a leading segment of the front foil (not of a strut) at each pose; the cause of the misses that
are left is not shown.

These poses have the line FOIL_CUTS_SURFACE and/or SHALLOW_PART (outside the linear model). So
the twins of this module keep to poses where the shallowest wet ring corner of a foil is at least
1 mm deep (`test_strut_zero_form_twin`), and
`test_the_twin_misses_within_half_a_mm_of_the_plane` is a strict xfail at the three poses that
miss. The exceptions are the poses of
`test_plane_1e_9_from_a_ring_edge_on_warp` (roll 5 degrees, so one corner of one ring only is at
the plane): the brief asks for them as a test of the decisions at the edge, and they are in band;
and `test_a_strut_laid_out_1_mm_from_its_root_twin` (-1e-3), in band after the fix.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections import Counter
from collections.abc import Iterable
from typing import Any

import numpy as np
import pytest
import warp as wp
from built_crafts import typed_minipoc, typed_tables
from oracle import stored

import hydrosandbox as hs
from hydrosandbox.health import HealthLine, Kind, texts
from hydrosandbox.sim.simulator import (
    STRAIGHT_WAKE_SPANS,
    CaptiveSolve,
    captive_solve,
    largest_span_m,
)
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.arrays import device_layout, vec3s
from hydrosandbox.solver.device.compare import RESIDUAL_BAND, RUN_BAND
from hydrosandbox.solver.device.geometry import _poses as geometry_poses  # pyright: ignore[reportPrivateUsage]
from hydrosandbox.solver.device.solve import ITERATIONS
from hydrosandbox.solver.device.step import (
    EARLY_BAND,
    RESIDUAL_LINE,
    SOLVE_RESIDUAL_KIND,
    DeviceEngine,
    DeviceStepFault,
    DeviceStepOutput,
)
from hydrosandbox.solver.device.surface import cut_arrays, cut_values, launch_cut, write_cut_plane
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.lift_tables import strip_lift
from hydrosandbox.solver.reference.cut import (
    FOIL_CUTS_SURFACE,
    FOIL_CUTS_SURFACE_KIND,
    PART_SHALLOW_KIND,
    STRUT_CUTS_SURFACE_KIND,
    cut,
    cut_lines,
    wet_geometry,
)
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import FlowSettings
from hydrosandbox.solver.surface import (
    PRECONDITIONER_LINE,
    PRECONDITIONER_MADE_AGAIN_KIND,
    Pose,
    depth,
    pose_of,
)

from .cases import craft
from .runs import without_device_lines

SPEED_MS = 6.0
ROLL = math.radians(5.0)
PITCH = math.radians(2.0)
ABOVE_M = 0.15
"""The height of the shallowest rest ring corner (the strut tops) above the plane at the ride
height of the cut (module docstring)."""
STEPS = 20
STRUT = "front_strut_port"
EDGE_LINE = 5
"""A node line of the rest lattice of the front port strut (0 at the top), as in the reference
test of check I3 (`tests/solver/reference/test_cut.py`)."""


def _settings(tables: bool = False) -> FlowSettings:
    _, _, _, settings = craft("minipoc")
    settings = dataclasses.replace(settings, free_surface="image")
    if not tables:
        return settings
    vessel, mesh, lay, _ = craft("minipoc")
    solve = dataclasses.replace(mesh.solve, tables=typed_tables("minipoc"),
                                density_kgm3=settings.density_kgm3, wake_core=settings.wake_core)
    found, _ = strip_tables(vessel, lay, solve)
    lift, _ = strip_lift(vessel, lay, solve, found)
    assert lift is not None and lift.mode == "factors"
    return dataclasses.replace(settings, tables=found, lift=lift)


@functools.cache
def _engine(tables: bool = False) -> DeviceEngine:
    _, mesh, lay, _ = craft("minipoc")
    solve = mesh.solve
    return DeviceEngine(lay, _settings(tables), solve.speed_range_ms[0],
                        solve.reference_speed_ms, runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


def _lay() -> Layout:
    return craft("minipoc")[2]


def _nu(roll: float = ROLL, pitch: float = PITCH, down_ms: float = 0.0,
        roll_rate: float = 0.0) -> np.ndarray:
    """The body velocities of the earth velocity `(SPEED_MS, 0, down_ms)` at `roll` and `pitch`
    (`R^T` of `fossen2011` Eq. 2.18 with no yaw), with the roll rate `roll_rate`."""
    cp, sp = math.cos(pitch), math.sin(pitch)
    cr, sr = math.cos(roll), math.sin(roll)
    rotation = np.array([[cp, sp * sr, sp * cr], [0.0, cr, -sr], [-sp, cp * sr, cp * cr]])
    return np.concatenate((rotation.T @ np.array([SPEED_MS, 0.0, down_ms]),
                           [roll_rate, 0.0, 0.0]))


def _height(above_m: float, roll: float = ROLL, pitch: float = PITCH) -> float:
    """The height that puts the shallowest rest ring corner `above_m` above the plane."""
    least = float(np.min(depth(pose_of(0.0, roll, pitch), _lay().geometry({}).corners)))
    # depth = -height + down . x
    return least + above_m


def _ride() -> Pose:
    return pose_of(_height(ABOVE_M), ROLL, PITCH)


def _captive(pose: Pose, nu: np.ndarray) -> CaptiveSolve:
    _, mesh, lay, settings = craft("minipoc")
    config = dataclasses.replace(mesh.solve, density_kgm3=settings.density_kgm3,
                                 wake_core=settings.wake_core, free_surface="image")
    return captive_solve(lay, config, nu, {}, largest_span_m(lay), pose=pose)


CUT_KINDS = (FOIL_CUTS_SURFACE_KIND, STRUT_CUTS_SURFACE_KIND, PART_SHALLOW_KIND)
"""The kinds of the health lines of a cut."""


def _cut_lines(lines: Iterable[HealthLine]) -> Counter[HealthLine]:
    """The health lines of a kind of `CUT_KINDS` in `lines`, each with its count (no order)."""
    return Counter(line for line in lines if line.kind in CUT_KINDS)


def _kinds(out: Any) -> list[Kind]:
    """The kinds of the health lines of a step or of a march `out`."""
    return [line.kind for line in out.health_lines]


def _errors(device: np.ndarray, reference: np.ndarray) -> tuple[float, float]:
    """The largest force and moment difference of the parts over the largest part force and
    moment magnitude of the reference (`runs.run_errors`)."""
    force = np.abs(device[..., :3] - reference[..., :3]).max()
    moment = np.abs(device[..., 3:] - reference[..., 3:]).max()
    return (float(force) / float(np.linalg.norm(reference[..., :3], axis=-1).max()),
            float(moment) / float(np.linalg.norm(reference[..., 3:], axis=-1).max()))


def _check_captive(pose: Pose, nu: np.ndarray, name: str) -> CaptiveSolve:
    """The captive case at `pose` on the two engines: the same dry set, the same strip
    fractions (fp32), the same cut lines, the loads in `RUN_BAND`."""
    reference = _captive(pose, nu)
    assert reference.cut is not None
    device = _engine().captive(nu, {}, pose=pose)
    force, moment = _errors(device.part_wrench, reference.loads.part_wrench)
    print(f"{name}: force {force:.2e}, moment {moment:.2e}, residual {device.residual:.2e}, "
          f"solve runs {device.solve_runs}, dry {int(reference.cut.dry.sum())}")
    assert np.all(np.isfinite(device.part_wrench))
    assert np.array_equal(np.flatnonzero(device.fields.gamma == 0.0),
                          np.flatnonzero(reference.cut.dry))
    assert device.strip_wet is not None
    assert np.max(np.abs(device.strip_wet - reference.cut.strip_wet)) <= 1e-6
    made = reference.cut
    assert _cut_lines(device.health_lines) == _cut_lines(
        cut_lines(made.foils_cut, made.struts_cut, made.shallow)), device.health_lines
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment
    return reference


# 1. Check I4 at the ride height of the cut.


@stored
def _reference_march() -> MarchOutput:
    nu = np.tile(_nu(), (STEPS, 1))
    return march(_lay(), MarchInput(nu, tuple({} for _ in range(STEPS)), None,
                                    poses=(_ride(),) * STEPS), _settings())


@pytest.mark.gpu
@pytest.mark.parametrize("case", ["captive", "march_20_steps"])
def test_i4_cut_twin_at_ride_height(gpu, case):
    lay = _lay()
    made = cut(lay, lay.geometry({}), _ride())
    struts = sorted(span.part for span in made.spans)
    assert struts == [i for i, strut in enumerate(lay.strut_parts) if strut]
    assert not made.dry.any()
    if case == "captive":
        _check_captive(_ride(), _nu(), "I4 cut captive")
        return
    reference = _reference_march()
    device = _engine().march(np.tile(_nu(), (STEPS, 1)), [{}] * STEPS, poses=[_ride()] * STEPS)
    assert len(device.time_s) == STEPS
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"I4 cut march: force {force:.2e}, moment {moment:.2e}, largest residual "
          f"{device.residual.max():.2e}")
    assert without_device_lines(device.health_lines) == reference.health_lines
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


# 2. The plane 1e-9 m from a node line of a strut and from a ring edge of a foil.


def _strut_node_pose(offset_m: float) -> Pose:
    """Level: the plane `offset_m` above (> 0) or below the leading node of the rest node line
    `EDGE_LINE` of the front port strut."""
    lay = _lay()
    node = np.asarray(lay.lattice_of(lay.part_names.index(STRUT)).nodes)[EDGE_LINE, 0]
    return pose_of(float(depth(pose_of(0.0, 0.0, 0.0), node)) - offset_m, 0.0, 0.0)


def _foil_edge_pose(offset_m: float) -> Pose:
    """Roll 5 degrees, level: the plane at `offset_m` above (> 0) or below the shallowest wet
    ring corner of the front foil at the height 0.41 m. Below, that corner is in the water and
    its rings are wet; above, they are dry (the zero form)."""
    lay = _lay()
    geometry = lay.geometry({})
    start = pose_of(0.41, ROLL, 0.0)
    foil = (lay.ring_part == lay.part_names.index("front_foil")) & ~cut(lay, geometry, start).dry
    corners = geometry.corners[foil].reshape(-1, 3)
    corner = corners[int(np.argmin(depth(start, corners)))]
    return pose_of(float(depth(pose_of(0.0, ROLL, 0.0), corner)) + offset_m, ROLL, 0.0)


@pytest.mark.gpu
@pytest.mark.parametrize("where", ["strut", "foil"])
@pytest.mark.parametrize("offset_m", [1e-9, -1e-9])
def test_plane_1e_9_from_a_ring_edge_on_warp(gpu, where, offset_m):
    if where == "strut":
        pose, nu = _strut_node_pose(offset_m), np.array([SPEED_MS, 0.3, 0.0, 0.0, 0.0, 0.0])
    else:
        pose, nu = _foil_edge_pose(offset_m), _nu(ROLL, 0.0)
    reference = _check_captive(pose, nu, f"{where} {offset_m:+.0e}")
    assert reference.cut is not None
    if where == "foil":
        assert "front_foil" in reference.cut.foils_cut


# 3. A whole foil out of the water.


WHOLE_DRY_M = 0.42
"""Level: the plane 6 mm above the elevators (each elevator ring dry, the rudders dry), the
front foil about 5 mm deep (shallower than 0.25 chord)."""


@stored
def _reference_dry_march() -> MarchOutput:
    nu = np.tile([SPEED_MS, 0.3, 0.0, 0.0, 0.0, 0.0], (5, 1))
    return march(_lay(), MarchInput(nu, tuple({} for _ in range(5)), None,
                                    poses=(pose_of(WHOLE_DRY_M, 0.0, 0.0),) * 5), _settings())


@pytest.mark.gpu
def test_whole_foil_dry_on_warp(gpu):
    lay = _lay()
    pose = pose_of(WHOLE_DRY_M, 0.0, 0.0)
    nu = np.array([SPEED_MS, 0.3, 0.0, 0.0, 0.0, 0.0])
    made = cut(lay, lay.geometry({}), pose)
    assert made.foils_cut == ("elevator_port", "elevator_stbd")
    assert "front_foil" in made.shallow
    _check_captive(pose, nu, "whole foil dry, captive")
    reference = _reference_dry_march()
    device = _engine().march(np.tile(nu, (5, 1)), [{}] * 5, poses=[pose] * 5)
    assert len(device.time_s) == 5
    line = FOIL_CUTS_SURFACE.format(names="elevator_port, elevator_stbd")
    # One line for the run (final wave, item 8).
    assert f"steps 0 to 4: {line}" in texts(device.health_lines)
    assert without_device_lines(device.health_lines) == reference.health_lines
    elevators = [lay.part_names.index(name) for name in ("elevator_port", "elevator_stbd")]
    assert np.all(device.part_wrench[:, elevators] == 0.0)
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"whole foil dry, march: force {force:.2e}, moment {moment:.2e}")
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


# 4. Check S2: the residual of the solve in a heave and a roll (plan ruling P8).

S2_STEPS = 200


def _s2_poses(steps: int) -> tuple[list[Pose], np.ndarray]:
    """Heave of 0.5 mean chord of the front foil at 1 Hz and roll of 10 degrees at 2 Hz about
    the ride height of the cut (pitch 2 degrees): the poses and the body velocities of each
    step."""
    lay = _lay()
    strips = lay.strip_part == lay.part_names.index("front_foil")
    chord = float(np.average(lay.strip_chord_m[strips], weights=lay.strip_width_m[strips]))
    dt_s = craft("minipoc")[1].solve.dt_s
    centre = _height(ABOVE_M, 0.0, PITCH)
    poses, nus = [], []
    for n in range(steps):
        t = n * dt_s
        height = centre + 0.5 * chord * math.sin(2.0 * math.pi * t)
        roll = math.radians(10.0) * math.sin(4.0 * math.pi * t)
        rise = 0.5 * chord * 2.0 * math.pi * math.cos(2.0 * math.pi * t)
        roll_rate = math.radians(10.0) * 4.0 * math.pi * math.cos(4.0 * math.pi * t)
        poses.append(pose_of(height, roll, PITCH))
        nus.append(_nu(roll, PITCH, -rise, roll_rate))
    return poses, np.array(nus)


@pytest.mark.gpu
def test_s2_residual_in_a_heave_and_a_roll(gpu):
    poses, nus = _s2_poses(S2_STEPS)
    device = _engine().march(nus, [{}] * S2_STEPS, poses=poses)
    assert len(device.time_s) == S2_STEPS
    worst = float(device.residual.max())
    print(f"S2: worst residual {worst:.2e} in {S2_STEPS} steps, {ITERATIONS} iterations; "
          f"health {device.health_lines[:4]}")
    assert worst <= RESIDUAL_BAND, worst
    assert SOLVE_RESIDUAL_KIND not in _kinds(device)


# 5. A twin with section tables (lift "factors") and a pose that changes at each step.


@stored
def _reference_moving_march() -> MarchOutput:
    poses, nus = _s2_poses(STEPS)
    return march(_lay(), MarchInput(nus, tuple({} for _ in range(STEPS)), None,
                                    poses=tuple(poses)), _settings(tables=True))


@pytest.mark.gpu
def test_tables_twin_with_a_moving_pose(gpu):
    lay = _lay()
    poses, nus = _s2_poses(STEPS)
    reference = _reference_moving_march()
    engine = _engine(tables=True)
    state = engine.new_state()
    outs = [engine.step(state, nus[n], {}, pose=poses[n]) for n in range(STEPS)]
    outs = [out for out in outs if isinstance(out, DeviceStepOutput)]
    assert len(outs) == STEPS
    wrench = np.array([out.part_wrench for out in outs])
    drag = np.array([out.drag.part_wrench for out in outs])  # pyright: ignore[reportOptionalMemberAccess]
    assert reference.drag is not None
    force, moment = _errors(wrench, reference.part_wrench)
    drag_force, drag_moment = _errors(drag, reference.drag.part_wrench)
    print(f"tables, moving pose: force {force:.2e}, moment {moment:.2e}; drag {drag_force:.2e}, "
          f"{drag_moment:.2e}")
    last = outs[-1]
    assert isinstance(last, DeviceStepOutput) and last.strip_wet is not None
    want = cut(lay, lay.geometry({}), poses[-1]).strip_wet
    assert np.max(np.abs(last.strip_wet - want)) <= 1e-6
    assert np.any(want < 1.0)
    for name, value in (("force", force), ("moment", moment), ("drag force", drag_force),
                        ("drag moment", drag_moment)):
        assert value <= RUN_BAND, (name, value)


# 6. The strip fraction of the engine seam on Warp (the dry flap of task 2).


@pytest.mark.gpu
def test_a_dry_flap_has_no_section_hinge_moment_on_warp(gpu):
    vessel, solve = typed_minipoc()
    solve = solve.with_(engine="warp", free_surface="image", tables=typed_tables("minipoc"),
                        transition="tripped")
    sim = hs.build(vessel, hs.mesh(vessel, solve), solve)
    lay = sim.layout
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    angles = {signal: 0.05 for signal in lay.flap_signals}
    foil = lay.ring_part == lay.part_names.index("front_foil")
    high = float(lay.geometry().corners[foil, :, 2].max()) + 0.01
    nu = np.array([SPEED_MS, 0.3, 0.0, 0.0, 0.0, 0.0])
    out = engine.step(engine.new_state(), nu, angles, Calm(pose_of(high, 0.0, 0.0)))
    assert out.drag is not None and out.strip_wet is not None
    flap_strips = lay.strip_flap >= 0
    assert np.all(out.strip_wet[flap_strips] == 0.0)
    dry, _ = sim._trim_flap_section(out.drag, angles, out.strip_wet)  # pyright: ignore[reportPrivateUsage]
    assert dry is not None and np.all(dry == 0.0)
    out = engine.step(engine.new_state(), nu, angles, Calm(pose_of(-1.0, 0.0, 0.0)))
    assert out.strip_wet is not None and np.all(out.strip_wet == 1.0)


# 7. A pose is needed with the image.


@pytest.mark.gpu
def test_a_step_with_the_image_and_no_pose_is_a_fault_of_the_code(gpu):
    engine = _engine()
    state = engine.new_state()
    with pytest.raises(ValueError, match="needs the pose"):
        engine.step(state, _nu(), {})
    with pytest.raises(ValueError, match="needs the pose"):
        engine.captive(_nu(), {})
    assert state.steps_done == 0 and engine.pending is None


# 6. Joint and flap angles that are not zero and that change at each step.


ANGLE_STEPS = 10


def _angles(n: int) -> dict:
    """The joint angles (4 degrees) and flap angles (6 degrees) of step `n`: they change at each
    step, so the plane of each rigid group, the velocities of the joints (rule 6 of
    `reference.cut`) and the flap normals all change."""
    lay = _lay()
    phase = 2.0 * math.pi * n / ANGLE_STEPS
    angles = {signal: math.radians(4.0) * math.sin(phase) for signal in lay.joint_signals}
    for k, signal in enumerate(lay.flap_signals):
        angles[signal] = math.radians(6.0) * math.cos(phase + k)
    return angles


@stored
def _reference_angle_march() -> MarchOutput:
    nu = np.tile(_nu(ROLL, 0.0), (ANGLE_STEPS, 1))
    return march(_lay(), MarchInput(nu, tuple(_angles(n) for n in range(ANGLE_STEPS)), None,
                                    poses=(_foil_edge_pose(-1e-3),) * ANGLE_STEPS), _settings())


@pytest.mark.gpu
def test_joint_and_flap_angles_twin_at_the_foil_edge(gpu):
    lay = _lay()
    pose, angles = _foil_edge_pose(-1e-3), [_angles(n) for n in range(ANGLE_STEPS)]
    made = cut(lay, lay.geometry(angles[-1]), pose)
    assert made.dry.any() and made.spans
    reference = _reference_angle_march()
    device = _engine().march(np.tile(_nu(ROLL, 0.0), (ANGLE_STEPS, 1)), angles,
                             poses=[pose] * ANGLE_STEPS)
    assert len(device.time_s) == ANGLE_STEPS
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"angles march: force {force:.2e}, moment {moment:.2e}, largest residual "
          f"{device.residual.max():.2e}, dry {int(made.dry.sum())}")
    assert without_device_lines(device.health_lines) == reference.health_lines
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


# 7. Near the plane: the strut zero form, the misses of the twin, a march that crosses the plane
# (the preconditioner made again on a missed band).


def _root_pose(delta_m: float) -> Pose:
    """Pitch 2 degrees, roll 0: the plane `delta_m` above (> 0) or below the shallowest node of
    the root line of the front port strut. Above it, both front struts have no end in the water (the
    zero form); below it, they are laid out over a wet span of about `-delta_m`."""
    lay = _lay()
    nodes = np.asarray(lay.lattice_of(lay.part_names.index(STRUT)).nodes)
    root = float(np.min(depth(pose_of(0.0, 0.0, PITCH), nodes[-1])))
    return pose_of(root + delta_m, 0.0, PITCH)


def _shallowest_wet_foil_corner(pose: Pose) -> float:
    lay = _lay()
    geometry = lay.geometry({})
    made = cut(lay, geometry, pose)
    foils = ~np.asarray(lay.strut_parts)[lay.ring_part] & ~made.dry
    return float(np.min(depth(pose, geometry.corners[foils])))


@pytest.mark.gpu
def test_strut_zero_form_twin(gpu):
    pose = _root_pose(1e-3)
    assert _shallowest_wet_foil_corner(pose) >= 1e-3
    reference = _check_captive(pose, _nu(0.0, PITCH), "strut zero form")
    assert reference.cut is not None
    assert set(reference.cut.struts_cut) == {"front_strut_port", "front_strut_stbd"}


INSIDE_M = 0.032
"""`_root_pose(-INSIDE_M)`: the front struts laid out over a largest wet span of 37.7 mm, with the
waterline in the root strip of each station (so the ring nodes of each station are on the line
from the snapped root corner to the top ring node, `c = 1 - s` of rule 2 of `reference.cut`),
and no `SHALLOW_PART` (the front foil collocation points deeper than 0.25 chord: the line is on
up to about 26 mm, `probe_inside6.py`)."""
INSIDE_STEPS = 8


@stored
def _reference_inside_march() -> MarchOutput:
    nu = np.tile(_nu(0.0, PITCH), (INSIDE_STEPS, 1))
    return march(_lay(), MarchInput(nu, tuple({} for _ in range(INSIDE_STEPS)), None,
                                    poses=(_root_pose(-INSIDE_M),) * INSIDE_STEPS), _settings())


@pytest.mark.gpu
@pytest.mark.parametrize("case", ["captive", "march_8_steps"])
def test_the_ruled_layout_inside_the_model_twin(gpu, case):
    # Fix round 4 of task 5: a twin of the layout of ruling (i) inside the linear model.
    lay = _lay()
    pose = _root_pose(-INSIDE_M)
    made = cut(lay, lay.geometry({}), pose)
    assert made.shallow == ()
    for name in ("front_strut_port", "front_strut_stbd"):
        part = lay.part_names.index(name)
        (span,) = [span for span in made.spans if span.part == part]
        eta = np.asarray(lay.lattice_of(part).eta)
        after = span.root - 1 if span.root else 1
        assert np.all((span.eta[len(eta) - 1 - span.root] - eta[after])
                      * (eta[span.root] - eta[after]) > 0.0)
    if case == "captive":
        _check_captive(pose, _nu(0.0, PITCH), "ruled layout inside the model")
        return
    reference = _reference_inside_march()
    device = _engine().march(np.tile(_nu(0.0, PITCH), (INSIDE_STEPS, 1)), [{}] * INSIDE_STEPS,
                             poses=[pose] * INSIDE_STEPS)
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"ruled layout inside the model, march: force {force:.2e}, moment {moment:.2e}, "
          f"largest residual {device.residual.max():.2e}")
    assert without_device_lines(device.health_lines) == reference.health_lines
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


class _BandMiss(Exception):
    """The twin left `RUN_BAND` (the only failure that the strict xfail accepts)."""


@pytest.mark.gpu
def test_a_strut_laid_out_1_mm_from_its_root_twin(gpu):
    # In band after the fix of the fold (module docstring): force error 3.0e-05 (probe_near.py).
    pose = _root_pose(-1e-3)
    reference = _check_captive(pose, _nu(0.0, PITCH), "strut laid out 1 mm from its root")
    assert reference.cut is not None
    laid = {_lay().part_names[span.part] for span in reference.cut.spans}
    assert {"front_strut_port", "front_strut_stbd"} <= laid


_FLOOR_MISSES = (
    (1e-4, "struts zero form, shallowest wet foil corner 0.23 mm deep, force error 1.5e-04"),
    (-1e-4, "struts laid out, shallowest wet foil corner 0.43 mm deep, force error 2.9e-04"),
    (-2e-5, "struts laid out, shallowest wet foil corner 0.35 mm deep, force error 1.7e-04"),
)


@pytest.mark.gpu
@pytest.mark.parametrize("delta_m", [
    pytest.param(delta, marks=pytest.mark.xfail(strict=True, raises=_BandMiss, reason=(
        f"stated limit (ruling (c) 2026-12-09): {text} against RUN_BAND 1e-04 with the same dry "
        "set and a residual in RESIDUAL_BAND; no ring folds")))
    for delta, text in _FLOOR_MISSES])
def test_the_twin_misses_within_half_a_mm_of_the_plane(gpu, delta_m):
    pose, nu = _root_pose(delta_m), _nu(0.0, PITCH)
    assert _shallowest_wet_foil_corner(pose) < 1e-3
    reference = _captive(pose, nu)
    assert reference.cut is not None
    device = _engine().captive(nu, {}, pose=pose)
    assert np.array_equal(np.flatnonzero(device.fields.gamma == 0.0),
                          np.flatnonzero(reference.cut.dry))
    assert device.residual <= RESIDUAL_BAND
    force, moment = _errors(device.part_wrench, reference.loads.part_wrench)
    print(f"near the plane: force {force:.2e}, moment {moment:.2e}, residual {device.residual:.1e}")
    if force > RUN_BAND or moment > RUN_BAND:
        raise _BandMiss(f"force {force:.2e}, moment {moment:.2e}")


CROSS_STEPS, CROSS_RISE_MS = 20, 3.0


def _crossing() -> tuple[list[Pose], np.ndarray]:
    """The poses and the body velocities of a march that rises through the plane at
    `CROSS_RISE_MS`, level roll, pitch 2 degrees, from the ride height of the cut: the dry set is
    empty up to step 11 and changes at steps 12, 13 and 14 (all rings dry after)."""
    dt_s = craft("minipoc")[1].solve.dt_s
    start = _height(ABOVE_M, 0.0, PITCH)
    poses = [pose_of(start + CROSS_RISE_MS * n * dt_s, 0.0, PITCH) for n in range(CROSS_STEPS)]
    return poses, np.tile(_nu(0.0, PITCH, -CROSS_RISE_MS), (CROSS_STEPS, 1))


def _rebuilt_steps(lines: tuple[HealthLine, ...]) -> list[int]:
    """The steps of the lines of `PRECONDITIONER_MADE_AGAIN_KIND` of a march."""
    return [line.step for line in lines
            if line.kind == PRECONDITIONER_MADE_AGAIN_KIND and line.step is not None]


def _recorded(monkeypatch: pytest.MonkeyPatch) -> list[DeviceStepOutput | DeviceStepFault]:
    """Each result of `DeviceEngine.finish` from now to the end of the test, in order (the
    output of a march has no `blocks_made`)."""
    outs: list[DeviceStepOutput | DeviceStepFault] = []
    real = DeviceEngine.finish

    def finish(self: DeviceEngine, pending):
        out = real(self, pending)
        outs.append(out)
        return out

    monkeypatch.setattr(DeviceEngine, "finish", finish)
    return outs


def _made_steps(outs: list[DeviceStepOutput | DeviceStepFault]) -> list[int]:
    """The steps of `outs` (a march from a new state: step n is `outs[n]`) that made a block of
    the preconditioner again (`blocks_made > 0`) and did not run again."""
    return [n for n, out in enumerate(outs) if isinstance(out, DeviceStepOutput)
            and out.blocks_made > 0
            and PRECONDITIONER_MADE_AGAIN_KIND not in _kinds(out)]


@pytest.mark.gpu
def test_a_residual_above_the_early_band_makes_the_blocks_in_the_next_step(gpu, monkeypatch):
    # The same march as `test_a_crossing_march_up_and_down_stays_in_the_band`: on the way down the
    # residual of step 35 is above EARLY_BAND, so step 36 makes each block before its solve. A
    # state read back after step 35 has the same bits. Step 11 runs again: the residual of step 10
    # is 4e-7, so nothing tells that the blocks are old.
    at = EARLY_STEP
    poses, nus = _crossing_back()
    outs = _recorded(monkeypatch)
    engine = _engine()
    device = engine.march(nus, [{}] * len(poses), poses=poses)
    assert _rebuilt_steps(device.health_lines) == CROSS_BACK_REBUILDS
    assert np.all(device.residual <= RESIDUAL_BAND), device.residual
    assert device.residual[at - 1] > EARLY_BAND
    assert outs[at].blocks_made == len(_lay().part_names)
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at])
    other = _engine()
    back = other.state_from_host(*engine.host_state(state))
    a = engine.step(state, nus[at], {}, pose=poses[at])
    b = other.step(back, nus[at], {}, pose=poses[at])
    assert isinstance(a, DeviceStepOutput) and isinstance(b, DeviceStepOutput)
    assert a.blocks_made == b.blocks_made == len(_lay().part_names)
    assert a.part_wrench.tobytes() == b.part_wrench.tobytes()


EARLY_STEP = 36
"""The step of `_crossing_back` that makes each block because the residual of step 35 is above
`EARLY_BAND` (measured 2027-01-01)."""
CROSS_REBUILDS = [11]
"""The steps of the crossing march that run again (the solve missed the band; the second run
makes each block of the preconditioner from the device matrix of the step). Measured with one block
for each part and at most 8 iterations (2027-01-01). Before, one block for each rigid group and 5
iterations: [10]. Before that (the host `part_inverse` at the
pose of the step, 2026-12-09): [10, 12, 13]. With the preconditioner of step 0 only, the residual
was 4.9e-5, 1.7e-3, 1.3e-2 and 1.0e-1 at steps 10 to 13."""
CROSS_MADE = [12, 13, 14]
"""The steps of the crossing march that made a block again in the step (the dry set
changed) and did not run again: the steps where the dry set of the host cut changes (0, 120, 176
and 216 dry rings at steps 11 to 14). Measured in task 2 of the plan of the device
preconditioner (2026-12-13), the same steps with one block for each part (each block made)."""


@pytest.mark.gpu
def test_a_crossing_march_makes_the_preconditioner_again(gpu, monkeypatch, no_early_blocks):
    # Design of the device preconditioner, section 3: a step whose dry set changed makes the
    # blocks again before its solve (no second run); a step whose solve
    # misses RESIDUAL_BAND runs again and makes each block from the device matrix of the step.
    # Before the rule: residual up to 1.0e-1 (steps 10 to 13), the first two before the dry set
    # changes. The first step makes the preconditioner on the host with the dry set of the host
    # cut at its pose: the device makes no block there.
    lay = _lay()
    poses, nus = _crossing()
    dry = [int(cut(lay, lay.geometry({}), pose).dry.sum()) for pose in poses]
    assert dry[0] == 0 and dry[11] == 0 and dry[-1] > 0
    outs = _recorded(monkeypatch)
    device = _engine().march(nus, [{}] * CROSS_STEPS, poses=poses)
    rebuilt, made = _rebuilt_steps(device.health_lines), _made_steps(outs)
    print(f"crossing march: dry {dry}, worst residual {device.residual.max():.1e}, rebuilds "
          f"{len(rebuilt)} at steps {rebuilt}, blocks made in the step at {made}, blocks "
          f"{[getattr(out, 'blocks_made', None) for out in outs]}; health {device.health_lines}")
    assert len(device.time_s) == CROSS_STEPS == len(outs)
    first = outs[0]
    assert isinstance(first, DeviceStepOutput) and first.blocks_made == 0
    assert np.all(np.isfinite(device.part_wrench))
    assert np.all(device.residual <= RESIDUAL_BAND), device.residual
    assert SOLVE_RESIDUAL_KIND not in _kinds(device), device.health_lines
    assert rebuilt == CROSS_REBUILDS
    assert made == CROSS_MADE
    # One line for each condition (`hydrosandbox.health.texts`).
    assert [line for line in texts(device.health_lines) if PRECONDITIONER_LINE in line] == [
        f"step {CROSS_REBUILDS[0]}: {PRECONDITIONER_LINE}"]
    state = device.state
    assert state.preconditioned_at is not None
    assert state.preconditioned_at[0] == poses[max(CROSS_REBUILDS + CROSS_MADE)].z0_m


CROSS_BACK_REBUILDS = [11]
"""The steps of the crossing march up and down again (`_crossing_back`) that run again: one on
the way up (as `CROSS_REBUILDS`) and none on the way down (largest residual 7e-6). Before, one
block for each rigid group and 5 iterations: [10, 32]. Before that (the host `part_inverse`, reviewer probe of the
final review of stage 5 decisions, 2026-12-10): [10, 12, 13, 27, 28, 32]."""
CROSS_BACK_MADE = [12, 13, 14, 26, 27, 28]
"""The steps of the crossing march up and down again that made a block again in the step and did
not run again: the steps where the dry set of the host cut changes, on the way up and on the way
down (measured in task 2 of the plan of the device preconditioner, 2026-12-13)."""


def _crossing_back() -> tuple[list[Pose], np.ndarray]:
    """The poses and the body velocities of the march of `_crossing`, then of the same poses in
    the opposite order with the heave sign flipped (a descent at `CROSS_RISE_MS`): the dry set
    becomes empty again on the way down."""
    poses, nus = _crossing()
    down = np.tile(_nu(0.0, PITCH, CROSS_RISE_MS), (CROSS_STEPS, 1))
    return poses + poses[::-1], np.concatenate((nus, down))


@pytest.mark.gpu
def test_a_crossing_march_up_and_down_stays_in_the_band(gpu, monkeypatch, no_early_blocks):
    # Final review of stage 5 decisions, item 2: the crossing march of
    # `test_a_crossing_march_makes_the_preconditioner_again` only rises. Here it goes down again
    # through the plane: each step is in RESIDUAL_BAND with no residual line.
    lay = _lay()
    poses, nus = _crossing_back()
    steps = len(poses)
    dry = [int(cut(lay, lay.geometry({}), pose).dry.sum()) for pose in poses]
    assert dry[0] == 0 and dry[CROSS_STEPS] > 0 and dry[-1] == 0
    assert nus[0, 2] * nus[-1, 2] < 0  # the heave of the two legs has opposite signs
    outs = _recorded(monkeypatch)
    device = _engine().march(nus, [{}] * steps, poses=poses)
    rebuilt, made = _rebuilt_steps(device.health_lines), _made_steps(outs)
    print(f"crossing up and down: worst residual {device.residual.max():.1e}, rebuilds "
          f"{len(rebuilt)} at steps {rebuilt}, blocks made in the step at {made}; health "
          f"{device.health_lines}")
    assert len(device.time_s) == steps
    assert np.all(np.isfinite(device.part_wrench))
    assert np.all(device.residual <= RESIDUAL_BAND), device.residual
    assert SOLVE_RESIDUAL_KIND not in _kinds(device), device.health_lines
    assert rebuilt == CROSS_BACK_REBUILDS
    assert made == CROSS_BACK_MADE


@pytest.mark.gpu
def test_no_miss_keeps_the_preconditioner_and_the_bits(gpu, monkeypatch):
    # A march with no step out of the band makes no preconditioner after its first step, and
    # the hold of the graph does not change a bit: the same march with the gate open at each
    # step (no hold possible) gives the same bits.
    engine = _engine()
    poses, nus = _s2_poses(STEPS)
    state = engine.new_state()
    held = engine.march(nus, [{}] * STEPS, state=state, poses=poses)
    assert np.all(held.residual <= RESIDUAL_BAND)
    assert PRECONDITIONER_MADE_AGAIN_KIND not in _kinds(held), held.health_lines
    assert state.preconditioned_at is not None and state.preconditioned_at[0] == poses[0].z0_m

    real = DeviceEngine._open_gate  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(DeviceEngine, "_open_gate", lambda self, _: real(self, True))
    free = engine.march(nus, [{}] * STEPS, poses=poses)
    monkeypatch.undo()
    for name in ("part_wrench", "strip_force_n", "residual", "strip_moment_nm"):
        assert getattr(held, name).tobytes() == getattr(free, name).tobytes(), name
    assert held.health_lines == free.health_lines


@pytest.mark.gpu
def test_a_miss_that_the_rebuild_cannot_fix_runs_again_one_time(gpu, monkeypatch):
    # The repair reads the device matrix, so a broken host matrix is repaired now. So the band
    # of the hold and of the health is patched to 1e-12, which no solve reaches, before the
    # build (the graph keeps the band of its capture). The first step makes the preconditioner
    # at its pose (no second run); a step at a new pose runs again one time and keeps its
    # residual line; a step at that same pose again does not run again.
    from hydrosandbox.solver.device import step

    monkeypatch.setattr(step, "RESIDUAL_BAND", 1e-12)
    engine = _new_engine()
    runs: list[int] = []
    real = DeviceEngine._run_graph  # pyright: ignore[reportPrivateUsage]

    def counted(self: DeviceEngine, sea: bool = False, air: bool = False) -> None:
        runs[-1] += 1
        real(self, sea, air)

    monkeypatch.setattr(DeviceEngine, "_run_graph", counted)
    other = pose_of(_height(ABOVE_M + 0.01), ROLL, PITCH)
    state = engine.new_state()
    outs = []
    for pose in (_ride(), other, other):
        runs.append(0)
        outs.append(engine.step(state, _nu(), {}, pose=pose))
    for out in outs:
        assert isinstance(out, DeviceStepOutput)
        assert np.all(np.isfinite(out.part_wrench))
        assert [line.text for line in out.health_lines if line.kind == SOLVE_RESIDUAL_KIND] == [
            RESIDUAL_LINE.format(value=out.residual)], out.health_lines
    assert [PRECONDITIONER_MADE_AGAIN_KIND in _kinds(out) for out in outs] == [False, True, False]
    assert runs == [1, 2, 1]
    assert state.steps_done == 3


@pytest.mark.gpu
def test_a_step_that_ran_again_gives_the_bits_of_one_run_with_its_preconditioner(gpu, no_early_blocks):
    # The step that runs again (hold, the blocks made again from the device matrix, second run)
    # gives the bits of one run of the same step with the preconditioner, the dry set and the
    # place that the repair left in the state: the first run leaves no trace.
    engine = _engine()
    poses, nus = _crossing()
    at = CROSS_REBUILDS[0]
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at])
    # `again`: the state marched to CROSS_REBUILDS[0], then the step that holds and runs again.
    # `once`: a copy of the state taken BEFORE that step, with the preconditioner, the dry set
    # and the place that the repair left in the state; its step runs one time.
    before = state.copy()
    again = engine.step(state, nus[at], {}, pose=poses[at])
    before.preconditioner = state.preconditioner
    before.preconditioner_dry = state.preconditioner_dry
    before.preconditioned_at = state.preconditioned_at
    once = engine.step(before, nus[at], {}, pose=poses[at])
    assert isinstance(again, DeviceStepOutput) and isinstance(once, DeviceStepOutput)
    assert PRECONDITIONER_MADE_AGAIN_KIND in _kinds(again)
    assert PRECONDITIONER_MADE_AGAIN_KIND not in _kinds(once)
    assert tuple(line for line in again.health_lines
                 if line.kind != PRECONDITIONER_MADE_AGAIN_KIND) == once.health_lines
    assert again.blocks_made >= len(_lay().part_names) and once.blocks_made == 0
    for name in ("part_wrench", "strip_force_n", "strip_moment_nm", "flap_moment_nm"):
        assert getattr(again, name).tobytes() == getattr(once, name).tobytes(), name
    assert again.residual == once.residual
    live, copy = engine.state_values(state), engine.state_values(before)
    assert live.keys() == copy.keys()
    for name in live:
        assert live[name].tobytes() == copy[name].tobytes(), name


@pytest.mark.gpu
def test_a_state_read_back_keeps_the_place_of_its_preconditioner(gpu, monkeypatch, no_early_blocks):
    # The host form keeps `preconditioned_at`: a state read back at the pose of its
    # preconditioner does not run a missed step again, as the live state (each step misses here:
    # a block that cannot be inverted, as in
    # `test_a_march_step_with_a_block_that_cannot_be_inverted_goes_on`).
    from hydrosandbox.solver.device import solve, step

    engine = _engine()  # built before the patch
    own = np.flatnonzero(_lay().ring_part == 1)
    real_assemble, real_inverse = solve.assemble, step.part_inverse
    calls: list[Pose] = []

    def broken(*args, **kwargs):
        matrix = real_assemble(*args, **kwargs)
        matrix[own[0], own[0]] = np.nan
        return matrix

    def counted(*args, **kwargs):
        calls.append(kwargs["pose"])
        return real_inverse(*args, **kwargs)

    monkeypatch.setattr(solve, "assemble", broken)
    monkeypatch.setattr(step, "part_inverse", counted)
    state = engine.new_state()
    engine.march(np.tile(_nu(), (3, 1)), [{}] * 3, state=state, poses=[_ride()] * 3)
    assert len(calls) == 1
    arrays, record = engine.host_state(state)
    assert record["preconditioned_at"] and record["preconditioned_at_angles"] == []
    back = engine.state_from_host(arrays, record)
    assert back.preconditioned_at == state.preconditioned_at
    one = engine.step(state, _nu(), {}, pose=_ride())
    two = engine.step(back, _nu(), {}, pose=_ride())
    assert isinstance(one, DeviceStepOutput) and isinstance(two, DeviceStepOutput)
    assert len(calls) == 1
    assert one.health_lines == two.health_lines
    assert [line.text for line in one.health_lines if line.kind == SOLVE_RESIDUAL_KIND] == [
        RESIDUAL_LINE.format(value=one.residual)]
    assert one.part_wrench.tobytes() == two.part_wrench.tobytes()
    # A host form kept before the key (no flag `preconditioned_at`) gives None, as before.
    old = {key: value for key, value in record.items() if not key.startswith("preconditioned_at")}
    assert engine.state_from_host(arrays, old).preconditioned_at is None


@pytest.mark.gpu
def test_the_hold_takes_a_finite_residual_above_the_band_only(gpu):
    # `hold_on_band` alone: a residual that is not finite does not hold (the step keeps its
    # residual line). A NaN residual with a finite circulation and finite loads is not cheap to
    # make in a step, so the kernel is checked alone.
    from hydrosandbox.solver.device._step_kernels import HOLD, hold_on_band

    device = _engine()._device  # pyright: ignore[reportPrivateUsage]

    def fault_of(residual: float, gate: int = 1, fault: int = 0) -> int:
        flag = wp.array([fault], dtype=wp.int32, device=device)
        wp.launch(hold_on_band, dim=1, device=device,
                  inputs=[wp.array([residual], dtype=wp.float32, device=device),
                          wp.array([gate], dtype=wp.int32, device=device), RESIDUAL_BAND],
                  outputs=[flag])
        return int(flag.numpy()[0])

    assert fault_of(1e-3) == HOLD
    assert fault_of(1e-6) == 0
    assert fault_of(RESIDUAL_BAND) == 0
    assert fault_of(float("nan")) == 0
    assert fault_of(float("inf")) == 0
    assert fault_of(1e-3, gate=0) == 0
    assert fault_of(1e-3, fault=2) == 2


@pytest.mark.gpu
def test_a_state_read_back_after_a_rebuild_steps_to_the_same_bits(gpu, no_early_blocks):
    # The host form keeps the preconditioner and the dry set made in the second run of a step
    # (plan ruling P8, ruling I1) and in a step that made a block again: the state read back
    # steps to the same bits, also at a step that runs again.
    engine = _engine()
    poses, nus = _crossing_back()
    first = CROSS_BACK_REBUILDS[0]
    state = engine.new_state()
    before = engine.march(nus[:first], [{}] * first, state=state, poses=poses[:first])
    assert _rebuilt_steps(before.health_lines) == []
    arrays, record = engine.host_state(state)
    back = engine.state_from_host(arrays, record)
    assert back.preconditioner is not None and state.preconditioner is not None
    assert back.preconditioner.tobytes() == state.preconditioner.tobytes()
    assert back.preconditioner_dry is not None and state.preconditioner_dry is not None
    assert back.preconditioner_dry.tobytes() == state.preconditioner_dry.tobytes()
    one = engine.step(state, nus[first], {}, pose=poses[first])
    two = engine.step(back, nus[first], {}, pose=poses[first])
    assert isinstance(one, DeviceStepOutput) and isinstance(two, DeviceStepOutput)
    assert PRECONDITIONER_MADE_AGAIN_KIND in _kinds(one)
    assert one.health_lines == two.health_lines
    assert one.part_wrench.tobytes() == two.part_wrench.tobytes()
    assert one.strip_force_n.tobytes() == two.strip_force_n.tobytes()
    assert state.preconditioner is not None and back.preconditioner is not None
    assert state.preconditioner.tobytes() == back.preconditioner.tobytes()
    # The host form after the step that ran again, then the next step.
    again = engine.state_from_host(*engine.host_state(state))
    three = engine.step(state, nus[first + 1], {}, pose=poses[first + 1])
    four = engine.step(again, nus[first + 1], {}, pose=poses[first + 1])
    assert isinstance(three, DeviceStepOutput) and isinstance(four, DeviceStepOutput)
    assert three.part_wrench.tobytes() == four.part_wrench.tobytes()

    # A step of CROSS_MADE (a block made in the step, no second run), then the host form.
    made = CROSS_MADE[0]
    state = engine.new_state()
    engine.march(nus[:made + 1], [{}] * (made + 1), state=state, poses=poses[:made + 1])
    assert state.preconditioned_at is not None
    assert state.preconditioned_at[0] == poses[made].z0_m
    back = engine.state_from_host(*engine.host_state(state))
    one = engine.step(state, nus[made + 1], {}, pose=poses[made + 1])
    two = engine.step(back, nus[made + 1], {}, pose=poses[made + 1])
    assert isinstance(one, DeviceStepOutput) and isinstance(two, DeviceStepOutput)
    assert one.health_lines == two.health_lines
    assert one.blocks_made == two.blocks_made
    assert one.part_wrench.tobytes() == two.part_wrench.tobytes()
    assert one.strip_force_n.tobytes() == two.strip_force_n.tobytes()
    assert one.residual == two.residual


def _place(pose: Pose) -> tuple[float, bytes, dict]:
    """The place of a preconditioner made at `pose` with no angle (`step._preconditioned_at`)."""
    return (float(pose.z0_m), np.asarray(pose.down, dtype=np.float64).tobytes(), {})


@pytest.mark.gpu
def test_a_block_made_in_the_step_keeps_the_solve_in_the_band(gpu):
    # Trigger 1 of the design (a dry-set change): the step makes the blocks of the changed
    # groups before its solve. At each step of CROSS_MADE the solve is in the band with no
    # second run, and the state keeps the place of that step.
    engine = _engine()
    poses, nus = _crossing()
    state = engine.new_state()
    for n in range(CROSS_STEPS):
        out = engine.step(state, nus[n], {}, pose=poses[n])
        assert isinstance(out, DeviceStepOutput)
        if n not in CROSS_MADE:
            continue
        assert out.blocks_made > 0, n
        assert out.residual <= RESIDUAL_BAND, (n, out.residual)
        assert PRECONDITIONER_MADE_AGAIN_KIND not in _kinds(out), (n, out.health_lines)
        assert state.preconditioned_at == _place(poses[n]), n


HELD_STEPS = 5


@pytest.mark.gpu
def test_a_held_pose_after_a_block_made_in_the_step_stays_in_the_band(gpu):
    # Final review, finding I1 (ruling Q14): after a step of CROSS_MADE (some blocks made in the
    # step, no second run) the place of the state is that of this step, and the gate skips a
    # repair there. The march then holds the pose, the `nu` and the angles of that step for
    # HELD_STEPS steps: each step is in the band with no residual line, no second run and no
    # block made.
    engine = _engine()
    poses, nus = _crossing()
    for made in (CROSS_MADE[0], CROSS_MADE[-1]):
        state = engine.new_state()
        outs = [engine.step(state, nus[n], {}, pose=poses[n]) for n in range(made + 1)]
        last = outs[-1]
        assert all(isinstance(out, DeviceStepOutput) for out in outs), made
        assert isinstance(last, DeviceStepOutput)
        assert last.blocks_made > 0, (made, last.blocks_made)
        assert PRECONDITIONER_MADE_AGAIN_KIND not in _kinds(last), (made, last.health_lines)
        for k in range(HELD_STEPS):
            held = engine.step(state, nus[made], {}, pose=poses[made])
            assert isinstance(held, DeviceStepOutput), (made, k)
            assert held.residual <= RESIDUAL_BAND, (made, k, held.residual)
            assert SOLVE_RESIDUAL_KIND not in _kinds(held), (made, k, held.health_lines)
            assert PRECONDITIONER_MADE_AGAIN_KIND not in _kinds(held), (made, k, held.health_lines)
            assert held.blocks_made == 0, (made, k, held.blocks_made)


@pytest.mark.gpu
def test_two_states_on_one_engine_give_their_own_bits(gpu):
    # State A on the crossing march and state B on the same march 5 steps behind, stepped in
    # turn on one engine: the engine puts the preconditioner and the dry set of each state on
    # the device before its step, so each output has the bytes of the same march alone on a
    # new engine.
    poses, nus = _crossing()
    lag = 5
    alone_engine = _new_engine()
    alone_state = alone_engine.new_state()
    alone = [alone_engine.step(alone_state, nus[n], {}, pose=poses[n])
             for n in range(CROSS_STEPS)]
    engine = _engine()
    a, b = engine.new_state(), engine.new_state()
    for n in range(CROSS_STEPS):
        outs = [(engine.step(a, nus[n], {}, pose=poses[n]), alone[n])]
        if n >= lag:
            outs.append((engine.step(b, nus[n - lag], {}, pose=poses[n - lag]), alone[n - lag]))
        for found, want in outs:
            assert isinstance(found, DeviceStepOutput) and isinstance(want, DeviceStepOutput)
            assert found.part_wrench.tobytes() == want.part_wrench.tobytes(), n
            assert found.residual == want.residual, n
            assert found.blocks_made == want.blocks_made, n


@pytest.mark.gpu
def test_a_fault_after_a_block_was_made_changes_nothing(gpu):
    # A step of CROSS_MADE with the gust HUGE of `test_step` (it reaches the graph and gives the
    # fault of gamma): the device made a block, but the state keeps its preconditioner, its dry
    # set and its place (the same objects), and the engine forgets which preconditioner the
    # device holds. The same step again with no fault gives the bytes of that step on a state
    # that never had the fault.
    from .test_step import HUGE

    engine = _engine()
    poses, nus = _crossing()
    at = CROSS_MADE[0]
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at])
    clean = state.copy()
    kept = (state.preconditioner, state.preconditioner_dry, state.preconditioned_at)
    fault = engine.step(state, nus[at], {}, HUGE, pose=poses[at])
    assert isinstance(fault, DeviceStepFault)
    assert [line.text for line in fault.health_lines if line.kind.fault] == [
        "fault, not a number in gamma"], fault.health_lines
    assert state.preconditioner is kept[0] and state.preconditioner_dry is kept[1]
    assert state.preconditioned_at is kept[2] and state.steps_done == at
    assert engine._preconditioner is None  # pyright: ignore[reportPrivateUsage]
    found = engine.step(state, nus[at], {}, pose=poses[at])
    expected = engine.step(clean, nus[at], {}, pose=poses[at])
    assert isinstance(found, DeviceStepOutput) and isinstance(expected, DeviceStepOutput)
    assert found.blocks_made == expected.blocks_made > 0
    assert found.health_lines == expected.health_lines
    for name in ("part_wrench", "strip_force_n", "strip_moment_nm", "flap_moment_nm"):
        assert getattr(found, name).tobytes() == getattr(expected, name).tobytes(), name
    assert found.residual == expected.residual


@pytest.mark.gpu
def test_an_old_host_form_gets_the_dry_set_of_its_place(gpu):
    # A host form kept before the dry set (no array and no flag `preconditioner_dry`): the
    # state made from it gets the dry set of the host cut at the place of its preconditioner,
    # so its next step gives the bytes and the blocks of the state itself.
    engine, lay = _engine(), _lay()
    poses, nus = _crossing()
    at = 5
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at])
    assert state.preconditioned_at == _place(poses[0])
    arrays, record = engine.host_state(state)
    assert record["preconditioner_dry"] and "preconditioner_dry" in arrays
    old = engine.state_from_host(
        {key: value for key, value in arrays.items() if key != "preconditioner_dry"},
        {key: value for key, value in record.items() if key != "preconditioner_dry"})
    want = cut(lay, lay.geometry({}), poses[0]).dry.astype(np.int32)
    assert old.preconditioner_dry is not None
    assert np.array_equal(old.preconditioner_dry, want)
    one = engine.step(state, nus[at], {}, pose=poses[at])
    two = engine.step(old, nus[at], {}, pose=poses[at])
    assert isinstance(one, DeviceStepOutput) and isinstance(two, DeviceStepOutput)
    assert one.blocks_made == two.blocks_made
    assert one.part_wrench.tobytes() == two.part_wrench.tobytes()
    assert one.residual == two.residual

    # A place with dry rings (after the step CROSS_MADE[0], which made a block): the dry set is
    # that of the host cut there, not a fill of zeros.
    made = CROSS_MADE[0]
    state = engine.new_state()
    engine.march(nus[:made + 1], [{}] * (made + 1), state=state, poses=poses[:made + 1])
    assert state.preconditioned_at == _place(poses[made])
    arrays, record = engine.host_state(state)
    old = engine.state_from_host(
        {key: value for key, value in arrays.items() if key != "preconditioner_dry"},
        {key: value for key, value in record.items() if key != "preconditioner_dry"})
    want = cut(lay, lay.geometry({}), poses[made]).dry.astype(np.int32)
    assert want.any() and old.preconditioner_dry is not None
    assert np.array_equal(old.preconditioner_dry, want)
    one = engine.step(state, nus[made + 1], {}, pose=poses[made + 1])
    two = engine.step(old, nus[made + 1], {}, pose=poses[made + 1])
    assert isinstance(one, DeviceStepOutput) and isinstance(two, DeviceStepOutput)
    assert one.blocks_made == two.blocks_made
    assert one.part_wrench.tobytes() == two.part_wrench.tobytes()
    assert one.residual == two.residual


class _Broken(Exception):
    """The exception of a patched wait or launch (`test_a_step_that_raises_...`)."""


@pytest.mark.gpu
@pytest.mark.parametrize("run", ["first", "second"])
def test_a_step_that_raises_leaves_no_preconditioner_of_its_own(gpu, monkeypatch, run, no_early_blocks):
    # Fix round 1 of task 2 (review, Important 1). A step that raises after its graph made
    # blocks: "first", the wait after the first run of the step CROSS_MADE[0] (a block made by
    # a dry-set change); "second", the second run of the step CROSS_REBUILDS[0] (each block
    # made). After it the force flag reads 0, and a copy of the state taken before (it holds
    # the same preconditioner object as the state) gives the bytes of the same step on a new
    # engine: the engine put its preconditioner and its dry set on the device again. The state
    # that raised is not stepped again: the commit of its graph wrote its device arrays before
    # the exception (a hole of each exception in `finish`, not of the preconditioner).
    from hydrosandbox.solver.device import step

    engine = _engine()
    poses, nus = _crossing()
    at = CROSS_MADE[0] if run == "first" else CROSS_REBUILDS[0]
    alone_engine = _new_engine()
    alone = alone_engine.new_state()
    alone_engine.march(nus[:at], [{}] * at, state=alone, poses=poses[:at])
    expected = alone_engine.step(alone, nus[at], {}, pose=poses[at])
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at])
    clean = state.copy()
    assert clean.preconditioner is state.preconditioner
    calls = [0]
    if run == "first":
        real_sync = step.wp.synchronize_device

        def sync(device) -> None:
            real_sync(device)
            calls[0] += 1
            if calls[0] == 1:
                raise _Broken

        monkeypatch.setattr(step.wp, "synchronize_device", sync)
    else:
        real_run = DeviceEngine._run_graph  # pyright: ignore[reportPrivateUsage]

        def run_graph(self: DeviceEngine, sea: bool = False, air: bool = False) -> None:
            real_run(self, sea, air)
            calls[0] += 1
            if calls[0] == 2:
                raise _Broken

        monkeypatch.setattr(DeviceEngine, "_run_graph", run_graph)
    with pytest.raises(_Broken):
        engine.step(state, nus[at], {}, pose=poses[at])
    monkeypatch.undo()
    blocks = engine._blocks  # pyright: ignore[reportPrivateUsage]
    assert blocks is not None and int(blocks.force.numpy()[0]) == 0
    assert state.steps_done == at and engine.pending is None
    found = engine.step(clean, nus[at], {}, pose=poses[at])
    assert isinstance(found, DeviceStepOutput) and isinstance(expected, DeviceStepOutput)
    assert found.blocks_made == expected.blocks_made > 0
    assert found.health_lines == expected.health_lines
    for name in ("part_wrench", "strip_force_n", "strip_moment_nm", "flap_moment_nm"):
        assert getattr(found, name).tobytes() == getattr(expected, name).tobytes(), name
    assert found.residual == expected.residual


@pytest.mark.gpu
def test_a_launch_that_raises_in_start_leaves_no_preconditioner_of_its_own(gpu, monkeypatch):
    # The `except` around `_load` and `_run_graph` in `DeviceEngine.start`: the first launch of
    # the step CROSS_MADE[0] (a block made by a dry-set change) raises. The engine forgets which
    # preconditioner the device holds, no step stays pending, and a copy of the state taken
    # before gives the bytes of the same step on a new engine.
    engine = _engine()
    poses, nus = _crossing()
    at = CROSS_MADE[0]
    alone_engine = _new_engine()
    alone = alone_engine.new_state()
    alone_engine.march(nus[:at], [{}] * at, state=alone, poses=poses[:at])
    expected = alone_engine.step(alone, nus[at], {}, pose=poses[at])
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at])
    clean = state.copy()
    real_run = DeviceEngine._run_graph  # pyright: ignore[reportPrivateUsage]
    calls = [0]

    def run_graph(self: DeviceEngine, sea: bool = False, air: bool = False) -> None:
        calls[0] += 1
        if calls[0] == 1:
            raise _Broken
        real_run(self, sea, air)

    monkeypatch.setattr(DeviceEngine, "_run_graph", run_graph)
    with pytest.raises(_Broken):
        engine.step(state, nus[at], {}, pose=poses[at])
    monkeypatch.undo()
    assert engine._preconditioner is None  # pyright: ignore[reportPrivateUsage]
    assert engine.pending is None and state.steps_done == at
    found = engine.step(clean, nus[at], {}, pose=poses[at])
    assert isinstance(found, DeviceStepOutput) and isinstance(expected, DeviceStepOutput)
    assert found.blocks_made == expected.blocks_made > 0
    for name in ("part_wrench", "strip_force_n", "strip_moment_nm", "flap_moment_nm"):
        assert getattr(found, name).tobytes() == getattr(expected, name).tobytes(), name
    assert found.residual == expected.residual


# 8. A state read back from its host form steps to the same bits (plan ruling P8).


@pytest.mark.gpu
def test_a_state_read_back_with_the_image_steps_to_the_same_bits(gpu):
    engine = _engine()
    state = engine.new_state()
    for _ in range(3):
        engine.step(state, _nu(), {}, pose=_ride())
    arrays, record = engine.host_state(state)
    assert record["preconditioner"]
    assert arrays["preconditioner"].nbytes == 4 * len(_lay().ring_part) ** 2
    back = engine.state_from_host(arrays, record)
    assert back.preconditioner is not None and state.preconditioner is not None
    assert back.preconditioner.tobytes() == state.preconditioner.tobytes()
    # Another pose: a state that made its preconditioner again here would give other bits.
    other = _s2_poses(40)[0][-1]
    one = engine.step(state, _nu(), {}, pose=other)
    two = engine.step(back, _nu(), {}, pose=other)
    assert isinstance(one, DeviceStepOutput) and isinstance(two, DeviceStepOutput)
    assert one.part_wrench.tobytes() == two.part_wrench.tobytes()
    assert one.strip_force_n.tobytes() == two.strip_force_n.tobytes()


# 9. The cut kernels alone against `reference.cut`, on paths that the MiniPOC twins above do not
# reach (review of task 5, I4): the root at node line 0 (the boat upside down), ruling R10 (a
# raised floor), normals that change along the span, and the cut with the free wake.


def _kernel_cut(pose: Pose, *, floor_m: np.ndarray | None = None,
                normals: np.ndarray | None = None):
    """`surface.launch_cut` alone at `pose` (zero angles), with the floor of R10 `floor_m` (P,)
    and the rest normals `normals` (R, 3) when given. Gives the `CutArrays` and the packed
    values (the flags of the parts, then the strip fractions)."""
    lay, device = _lay(), _engine()._device  # pyright: ignore[reportPrivateUsage]
    dl = device_layout(lay, device)
    if normals is not None:
        dl = dataclasses.replace(dl, normals=vec3s(normals.astype(np.float32), device))
    made = cut_arrays(lay, dl, device)
    if normals is not None:
        made.normals64.assign(np.asarray(normals, dtype=np.float64))
    if floor_m is not None:
        made.part_floor.assign(np.asarray(floor_m, dtype=np.float64))
    rotation, position = geometry_poses(lay, {})
    write_cut_plane(made, rotation, position, pose)
    out = wp.zeros(cut_values(dl), dtype=wp.float32, device=device)
    launch_cut(made, out, 0, device)
    return made, out.numpy().astype(np.float64)


def _span_normals() -> np.ndarray:
    """The rest normals of the layout, each ring of a strut turned about the body x axis by 0.05
    rad times its strip index in the part: normals that change along the span."""
    lay = _lay()
    normals = np.array(lay.normals, dtype=np.float64)
    for index, strut in enumerate(lay.strut_parts):
        if not strut:
            continue
        rings = np.flatnonzero(lay.ring_part == index)
        first = int(np.flatnonzero(lay.strip_part == index)[0])
        angle = 0.05 * (lay.ring_strip[rings] - first)
        y, z = normals[rings, 1].copy(), normals[rings, 2].copy()
        normals[rings, 1] = y * np.cos(angle) - z * np.sin(angle)
        normals[rings, 2] = y * np.sin(angle) + z * np.cos(angle)
    return normals


KERNEL_CASES = ("ride", "upside_down", "raised_floor", "span_normals", "level_window",
                "level_switch", "level_exact_switch_wet", "level_exact_switch_dry")


def _level_root_pose(case: str) -> Pose:
    """Level. `level_window`: the deepest panel node of the root line of the front port strut
    5.0e-4 m deep (a largest wet span of 0.53 mm from the grid nodes), with a snapped root corner
    above the plane, so the strut takes the zero form (the root-line decision reads the snapped
    ring nodes, rule 2 of `reference.cut`). The other cases are at the switch of the strut (the
    floor of R10 on the snapped root ring nodes, rule 9): `level_switch` 1e-6 m below it, laid
    out; `level_exact_switch_wet` and `_dry` the two heights of the bisection, 1.1e-16 m or less
    apart, laid out and in the zero form."""
    lay = _lay()
    part = lay.part_names.index(STRUT)
    root = float(np.asarray(lay.lattice_of(part).nodes)[-1, :, 2].max())
    if case == "level_window":
        return pose_of(root - 5.0e-4, 0.0, 0.0)
    geometry = lay.geometry({})
    deep, high = root - 0.05, root
    for _ in range(80):
        middle = 0.5 * (deep + high)
        if part in [span.part for span in cut(lay, geometry, pose_of(middle, 0.0, 0.0)).spans]:
            deep = middle
        else:
            high = middle
    height = {"level_switch": deep - 1e-6, "level_exact_switch_wet": deep,
              "level_exact_switch_dry": high}[case]
    return pose_of(height, 0.0, 0.0)


@pytest.mark.gpu
@pytest.mark.parametrize("case", KERNEL_CASES)
def test_the_cut_kernels_alone_against_the_reference(gpu, case, monkeypatch):
    import hydrosandbox.solver.reference.cut as reference_cut

    lay = _lay()
    rest = lay.geometry({})
    pose, floor_m, normals = _ride(), None, None
    if case == "upside_down":
        # Roll pi: node line 0 (the strut tops) is the wet end, so the root is line 0.
        pose = pose_of(-0.25, math.pi, 0.0)
    elif case == "raised_floor":
        monkeypatch.setattr(reference_cut, "WET_SPAN_FLOOR", 100.0)
        floor_m = np.array([100.0 * float(np.min(lay.strip_width_m[lay.strip_part == p]))
                            for p in range(len(lay.part_names))])
    elif case == "span_normals":
        normals = _span_normals()
        rest = dataclasses.replace(rest, normals=normals)
    elif case.startswith("level"):
        pose = _level_root_pose(case)
    made = cut(lay, rest, pose)
    wet = wet_geometry(lay, rest, made)
    device, out = _kernel_cut(pose, floor_m=floor_m, normals=normals)
    if case == "upside_down":
        assert any(span.root == 0 for span in made.spans), made.spans
    if case == "raised_floor":
        struts = [i for i, strut in enumerate(lay.strut_parts) if strut]
        assert not made.spans and all(made.dry[lay.ring_part == i].all() for i in struts)
    if case == "span_normals":
        assert made.spans
    if case.startswith("level"):
        laid = lay.part_names.index(STRUT) in [span.part for span in made.spans]
        assert laid == (case in ("level_switch", "level_exact_switch_wet"))
        assert laid or made.dry[lay.ring_part == lay.part_names.index(STRUT)].all()
    parts = len(lay.part_names)
    np.testing.assert_array_equal(device.dry.numpy() != 0, made.dry)
    for name, want in (("corners", wet.corners), ("collocation", wet.collocation),
                       ("seg_start", wet.seg_start), ("seg_end", wet.seg_end),
                       ("te_nodes", wet.te_nodes), ("strip_point", wet.strip_point)):
        found = getattr(device, name).numpy().astype(np.float64)
        np.testing.assert_allclose(found, want, rtol=0.0, atol=1e-7, err_msg=name)
    np.testing.assert_allclose(device.normals.numpy().astype(np.float64), wet.normals,
                               rtol=0.0, atol=1e-6, err_msg="normals")
    np.testing.assert_allclose(device.area_m2.numpy().astype(np.float64),
                               lay.area_m2 * made.ring_wet, rtol=1e-6, atol=1e-12,
                               err_msg="area")
    np.testing.assert_allclose(device.strip_wet.numpy().astype(np.float64), made.strip_wet,
                               rtol=0.0, atol=1e-6, err_msg="strip_wet")
    np.testing.assert_allclose(out[parts:], made.strip_wet, rtol=0.0, atol=1e-6)
    np.testing.assert_allclose(device.strip_width_m.numpy().astype(np.float64),
                               lay.strip_width_m * made.strip_wet, rtol=1e-6, atol=1e-12)
    flags = out[:parts].astype(np.int64)
    for flag, names in ((1, made.foils_cut), (2, made.struts_cut), (4, made.shallow)):
        assert [n for n, v in zip(lay.part_names, flags, strict=True) if v & flag] == list(names)


FREE_STEPS = 20


@functools.cache
def _free_engine() -> DeviceEngine:
    _, mesh, lay, _ = craft("minipoc")
    return DeviceEngine(lay, dataclasses.replace(_settings(), free_wake_m=0.0),
                        mesh.solve.speed_range_ms[0], mesh.solve.reference_speed_ms,
                        runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


@stored
def _reference_free_march() -> MarchOutput:
    nu = np.tile(_nu(), (FREE_STEPS, 1))
    return march(_lay(), MarchInput(nu, tuple({} for _ in range(FREE_STEPS)), None,
                                    poses=(_ride(),) * FREE_STEPS),
                 dataclasses.replace(_settings(), free_wake_m=0.0))


@pytest.mark.gpu
def test_the_cut_with_the_free_wake_twin(gpu):
    reference = _reference_free_march()
    device = _free_engine().march(np.tile(_nu(), (FREE_STEPS, 1)), [{}] * FREE_STEPS,
                                  poses=[_ride()] * FREE_STEPS)
    assert len(device.time_s) == FREE_STEPS
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"free wake march: force {force:.2e}, moment {moment:.2e}, largest residual "
          f"{device.residual.max():.2e}")
    assert without_device_lines(device.health_lines) == reference.health_lines
    assert force <= RUN_BAND, force
    assert moment <= RUN_BAND, moment


# 10. The preconditioner of a captive case is that of the case only (controller ruling I2).


def _new_engine() -> DeviceEngine:
    _, mesh, lay, _ = craft("minipoc")
    return DeviceEngine(lay, _settings(), mesh.solve.speed_range_ms[0],
                        mesh.solve.reference_speed_ms, runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))


@pytest.mark.gpu
def test_a_captive_case_does_not_depend_on_the_cases_before_it(gpu, monkeypatch, no_early_blocks):
    lay = _lay()
    rest = lay.geometry({})
    foil = lay.ring_part == lay.part_names.index("front_foil")
    strips = lay.strip_part == lay.part_names.index("front_foil")
    chord = float(np.average(lay.strip_chord_m[strips], weights=lay.strip_width_m[strips]))
    top = float(np.min(depth(pose_of(0.0, ROLL, PITCH), rest.collocation[foil])))
    deep = pose_of(-1.0, ROLL, PITCH)
    shallow = pose_of(top - 0.1 * chord, ROLL, PITCH)   # the front foil 0.1 chord deep
    for pose in (deep, shallow):
        assert not cut(lay, rest, pose).dry.any()
    engine = _new_engine()
    engine.captive(_nu(), {}, pose=deep)
    after = engine.captive(_nu(), {}, pose=shallow)
    alone = _new_engine().captive(_nu(), {}, pose=shallow)
    print(f"order: residual {after.residual:.1e}, solve runs {after.solve_runs}")
    assert after.part_wrench.tobytes() == alone.part_wrench.tobytes()
    assert after.strip_force_n.tobytes() == alone.strip_force_n.tobytes()
    assert after.fields.gamma.tobytes() == alone.fields.gamma.tobytes()
    assert after.solve_runs == 1
    # After the crossing march (blocks made in the march preconditioner, one step that ran
    # again): the captive case has its own solver and its own launches, so the same bytes.
    poses, nus = _crossing()
    outs = _recorded(monkeypatch)
    crossed = engine.march(nus, [{}] * CROSS_STEPS, poses=poses)
    assert _rebuilt_steps(crossed.health_lines) == CROSS_REBUILDS
    assert _made_steps(outs) == CROSS_MADE
    later = engine.captive(_nu(), {}, pose=shallow)
    assert later.part_wrench.tobytes() == alone.part_wrench.tobytes()
    assert later.strip_force_n.tobytes() == alone.strip_force_n.tobytes()
    assert later.fields.gamma.tobytes() == alone.fields.gamma.tobytes()
    assert later.solve_runs == alone.solve_runs


def test_the_captive_inverse_is_the_identity_when_it_cannot_be_made():
    from hydrosandbox.solver.device.step import _case_inverse  # pyright: ignore[reportPrivateUsage]

    matrix = np.array([[2.0, 0.0], [0.0, 4.0]], dtype=np.float32)
    np.testing.assert_array_equal(_case_inverse(matrix), np.diag([0.5, 0.25]).astype(np.float32))
    identity = np.eye(2, dtype=np.float32)
    for bad in (np.array([[1.0, np.nan], [0.0, 1.0]]),        # not finite
                np.array([[1.0, 2.0], [2.0, 4.0]]),           # singular: inv refuses it
                np.array([[1e-39, 0.0], [0.0, 1.0]])):        # inverse 1e39: not finite in fp32
        found = _case_inverse(bad)
        assert found.dtype == np.float32
        np.testing.assert_array_equal(found, identity)


@pytest.mark.gpu
def test_a_march_step_with_a_block_that_cannot_be_inverted_goes_on(gpu, monkeypatch):
    # Final fix wave, item 5: the march preconditioner of a state (plan ruling P8) with one part
    # block that cannot be inverted (a value that is not a number in the host matrix of part
    # 1) gets the identity on that block: the step does not raise, gives finite loads and the
    # residual line. A step with a fault keeps no new preconditioner in the state.
    from hydrosandbox.solver.device import solve, step
    from hydrosandbox.solver.device._step_kernels import FAULT

    engine = _engine()  # built before the patch: the inverse of its build stays whole
    lay = _lay()
    own = np.flatnonzero(lay.ring_part == 1)
    real = solve.assemble

    def broken(*args, **kwargs):
        matrix = real(*args, **kwargs)
        matrix[own[0], own[0]] = np.nan
        return matrix

    monkeypatch.setattr(solve, "assemble", broken)
    state = engine.new_state()
    out = engine.step(state, _nu(), {}, pose=_ride())
    assert isinstance(out, DeviceStepOutput)
    assert np.all(np.isfinite(out.part_wrench))
    assert SOLVE_RESIDUAL_KIND in _kinds(out), out.health_lines
    assert state.preconditioner is not None
    assert np.array_equal(state.preconditioner[np.ix_(own, own)], np.eye(len(own)))
    # A step at another pose misses the band and runs again: the repair makes the blocks from
    # the device matrix (not from the broken host matrix), so its solve is in the band.
    other = pose_of(_height(ABOVE_M + 0.01), ROLL, PITCH)
    again = engine.step(state, _nu(), {}, pose=other)
    assert isinstance(again, DeviceStepOutput)
    assert PRECONDITIONER_MADE_AGAIN_KIND in _kinds(again), again.health_lines
    assert SOLVE_RESIDUAL_KIND not in _kinds(again), again.health_lines
    # A step with a fault (the fault flag of the packed output set after the device wait).
    sync = step.wp.synchronize_device

    def faulty(device):
        sync(device)
        engine._out_values[engine._flags + FAULT] = 1.0  # pyright: ignore[reportPrivateUsage]

    monkeypatch.setattr(step.wp, "synchronize_device", faulty)
    fresh = engine.new_state()
    assert not isinstance(engine.step(fresh, _nu(), {}, pose=_ride()), DeviceStepOutput)
    assert fresh.preconditioner is None and fresh.steps_done == 0


@pytest.mark.gpu
@pytest.mark.parametrize("below_m", [3e-6, 1e-4])
def test_a_strut_end_just_below_the_plane_twin(gpu, below_m):
    # Level, with a sway: the top end of the front struts `below_m` below the plane. The own image
    # of a chordwise segment of a strut gives no velocity at its point (`reference.loads`); before,
    # the strut had 247 N along its span at 3e-6 m on the reference in place of 40 N.
    lay = _lay()
    top = float(np.min(np.asarray(lay.lattice_of(lay.part_names.index(STRUT)).nodes)[0, :, 2]))
    nu = np.array([6.0, 0.3, 0.0, 0.0, 0.0, 0.0])
    _check_captive(pose_of(top - below_m, 0.0, 0.0), nu, f"strut end {below_m:.0e} m deep")
