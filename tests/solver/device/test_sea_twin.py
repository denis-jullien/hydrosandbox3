# tests/solver/device/test_sea_twin.py
"""A march in a sea on the device (sea design 6.4 and 7; task 5 of plan 2026-12-12-sea-engines):
the twin of the reference step with a sea (`reference.step`, `solver.sea_step`) within
`RUN_BAND`, the bits of the sea graph, the graph with no sea, which must keep its bits, and
the second run of a step with a sea that the graph held.

The marches of `CASES`: the MiniPOC at 6 m/s, roll 5 degrees and pitch 2 degrees, heading north
(the earth velocity is level), the body origin at the height that puts the shallowest rest ring
corner `TOP_DEPTH_M` under calm water (no part reaches the wave plane). The frame of step n is
at `(SPEED_MS * n * dt_s, 0, -height)` at the time `n * dt_s`. The sea steps come from
`sea_steps` with the fit points of `fit_points`; the pose of each step is the plane of its sea
step.

Three more marches have the models of other twin files: the march with section tables and a
pose that changes at each step (`test_cut_twin`, `test_tables_twin_with_a_moving_pose`), the
march with the tables and joint and flap angles that change at each step (`test_cut_twin`,
`_angles`) and the march with the wave part of the free surface (`test_wave_twin`,
`"march_20_steps"`).

The reference results are kept by `tests/oracle.py` (`stored`): each helper of a stored function
is in this file.
"""

from __future__ import annotations

import dataclasses
import functools
import math

import numpy as np
import pytest
import warp as wp
from built_crafts import typed_tables
from numpy.typing import NDArray
from oracle import stored

import hydrosandbox as hs
from hydrosandbox.case.cases import SineGust
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine
from hydrosandbox.sea import SeaFrame
from hydrosandbox.sim.body import quaternion, rotation
from hydrosandbox.sim.simulator import STRAIGHT_WAKE_SPANS, largest_span_m
from hydrosandbox.solver import wave_table
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device.compare import KERNEL_BAND, RUN_BAND, band_error
from hydrosandbox.solver.device.step import DeviceEngine, DeviceMarchOutput, DeviceStepOutput
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.lift_tables import strip_lift
from hydrosandbox.solver.reference import waves
from hydrosandbox.solver.reference.march import MarchInput, MarchOutput, march
from hydrosandbox.solver.reference.step import FlowSettings, FlowState, StepInput, StepOutput, step
from hydrosandbox.solver.sea_step import SEA_ROWS, SeaStep, fit_points, sea_steps, water_velocity
from hydrosandbox.solver.surface import (
    PRECONDITIONER_LINE,
    PRECONDITIONER_MADE_AGAIN_KIND,
    WAKE_ON_PLANE_KIND,
    Pose,
    depth,
    pose_of,
)

from .cases import craft, rows_of

SPEED_MS, ROLL, PITCH, STEPS = 6.0, math.radians(5.0), math.radians(2.0), 20
TOP_DEPTH_M = 0.3            # the top of the lattice below calm water (0.05 in the image twin)
REGULAR = hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0)
SIXTEEN = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=4, directions=4), seed=2)
CASES = {                    # sea, sea_surface, free_surface, free_wake_m
    "regular": (REGULAR, "plane", "image", None),
    "sixteen": (SIXTEEN, "plane", "image", None),
    "calm": (SIXTEEN, "calm", "image", None),
    "none": (SIXTEEN, "plane", "none", None),
    "free": (SIXTEEN, "plane", "image", 0.0),
}
WAKE_STEPS = 5
"""The steps of the short marches: the wake rows, and the march with no sea after a sea."""


def _lay() -> Layout:
    return craft("minipoc")[2]


def _dt_s() -> float:
    return craft("minipoc")[1].solve.dt_s


def _settings(free_surface: str, free_wake_m: float | None) -> FlowSettings:
    _, _, _, settings = craft("minipoc")
    return dataclasses.replace(settings, free_surface=free_surface, free_wake_m=free_wake_m)


def _height_m(above_m: float = -TOP_DEPTH_M) -> float:
    """The height of the body origin that puts the shallowest rest ring corner `above_m` above
    calm water at `ROLL` and `PITCH` (`_pose` of the image twin; `-TOP_DEPTH_M`: under it)."""
    least = float(np.min(depth(pose_of(0.0, ROLL, PITCH), _lay().geometry({}).corners)))
    # depth = -height + down . x
    return least + above_m


def _calm_pose() -> Pose:
    """The pose of the start against calm water."""
    return pose_of(_height_m(), ROLL, PITCH)


def _nu() -> NDArray[np.float64]:
    """The body velocities of the earth velocity `(SPEED_MS, 0, 0)` at the roll and the pitch of
    the pose: `R^T` of `fossen2011` Eq. 2.18 with no yaw (`_nu` of the image twin)."""
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    cr, sr = math.cos(ROLL), math.sin(ROLL)
    turn = np.array([[cp, sp * sr, sp * cr], [0.0, cr, -sr], [-sp, cp * sr, cp * cr]])
    return np.concatenate((turn.T @ np.array([SPEED_MS, 0.0, 0.0]), np.zeros(3)))


def _frames(height_m: float, steps: int = STEPS) -> tuple[SeaFrame, ...]:
    """The frame of each step: the place `(SPEED_MS * n * dt_s, 0, -height_m)`, the rotation of
    `ROLL` and `PITCH` (heading north), the time `n * dt_s`."""
    dt_s, turn = _dt_s(), rotation(quaternion(ROLL, PITCH))
    return tuple(SeaFrame(np.array([SPEED_MS * n * dt_s, 0.0, -height_m]), turn, n * dt_s)
                 for n in range(steps))


def _seas(name: str, sea: hs.Sea | None = None) -> tuple[SeaStep, ...]:
    """The sea steps of the case `name` (`sea`: another sea than that of the case)."""
    # craft("minipoc") of `.cases`; the start height as `_pose` of the image twin with
    # TOP_DEPTH_M; the frame of step n: the place (SPEED_MS * n * dt_s, 0, -height), the
    # rotation `rotation(quaternion(ROLL, PITCH))` of sim.body, the time n * dt_s.
    own, surface, _, _ = CASES[name]
    return sea_steps(own if sea is None else sea, _frames(_height_m()), *fit_points(_lay()),
                     surface)


def _planes(seas: tuple[SeaStep, ...]) -> list[Pose]:
    return [one.plane for one in seas]


@stored
def _reference_march(name: str) -> MarchOutput:
    """The reference march of the case `name`, `STEPS` steps."""
    # march(lay, MarchInput(nu, ({},) * STEPS, None, poses=poses, seas=_seas(name)), settings):
    # nu = `_nu()` of the image twin at each step; settings = the settings of the craft with
    # `free_surface` and `free_wake_m` of the case; poses = the planes of the sea steps, or None
    # with "none".
    _, _, free_surface, free_wake_m = CASES[name]
    seas = _seas(name)
    poses = None if free_surface == "none" else tuple(_planes(seas))
    return march(_lay(), MarchInput(np.tile(_nu(), (STEPS, 1)), ({},) * STEPS, None, poses=poses,
                                    seas=seas), _settings(free_surface, free_wake_m))


def _engine(name: str, graph: bool = True) -> DeviceEngine:
    """A new engine with the settings of the case `name` (as `_engine` of the image twin, with
    no cache)."""
    _, mesh, lay, _ = craft("minipoc")
    _, _, free_surface, free_wake_m = CASES[name]
    solve = mesh.solve
    return DeviceEngine(lay, _settings(free_surface, free_wake_m), solve.speed_range_ms[0],
                        solve.reference_speed_ms, runtime.start(None),
                        straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay), graph=graph)


def _march_on(engine: DeviceEngine, poses: list[Pose] | None,
              seas: tuple[SeaStep, ...] | None, steps: int = STEPS) -> DeviceMarchOutput:
    """A march of `steps` steps of `_nu()` from a new state of `engine`, with the first `steps`
    of `poses` and of `seas`."""
    return engine.march(np.tile(_nu(), (steps, 1)), [{}] * steps,
                        poses=None if poses is None else poses[:steps],
                        seas=None if seas is None else seas[:steps])


def _device_march(name: str, graph: bool = True) -> DeviceMarchOutput:
    # a new DeviceEngine (as `_engine` of the image twin; `graph` is its keyword) and
    # `.march(nu, [{}] * STEPS, poses=..., seas=_seas(name))`.
    seas = _seas(name)
    poses = None if CASES[name][2] == "none" else _planes(seas)
    return _march_on(_engine(name, graph), poses, seas)


def _errors(device: NDArray[np.float64], reference: NDArray[np.float64]) -> tuple[float, float]:
    """The largest force and moment difference of the parts over the largest part force and
    moment magnitude of the reference (`runs.run_errors`)."""
    force = np.abs(device[..., :3] - reference[..., :3]).max()
    moment = np.abs(device[..., 3:] - reference[..., 3:]).max()
    return (float(force) / float(np.linalg.norm(reference[..., :3], axis=-1).max()),
            float(moment) / float(np.linalg.norm(reference[..., 3:], axis=-1).max()))


def _on_plane(lines: tuple[HealthLine, ...]) -> list[HealthLine]:
    return [line for line in lines if line.kind == WAKE_ON_PLANE_KIND]


# 1. The twin of the reference.


@pytest.mark.gpu
@pytest.mark.parametrize("name", list(CASES))
def test_a_march_in_a_sea_is_in_the_run_band_of_the_reference(gpu, name):
    reference, device = _reference_march(name), _device_march(name)
    assert len(device.time_s) == STEPS == len(reference.time_s)
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"sea twin {name}: force {force:.2e}, moment {moment:.2e}")
    assert force <= RUN_BAND and moment <= RUN_BAND                 # 1e-4
    if name == "free":
        assert _on_plane(device.health_lines) == _on_plane(reference.health_lines)


@pytest.mark.gpu
def test_the_sea_changes_the_loads(gpu):
    # the guard of the twin tests: the march "sixteen" against the march of the same engine
    # with no sea at the calm pose of the start: the largest force difference is above 1e-2 of
    # the largest part force. That difference has the sea velocity and the move of the plane
    # together. So also against the march with no sea at the planes of the sea steps: this
    # difference is the sea velocity alone (the onsets and the wake move), above the same 1e-2.
    engine, seas = _engine("sixteen"), _seas("sixteen")
    sea = _march_on(engine, _planes(seas), seas)
    calm = _march_on(engine, [_calm_pose()] * STEPS, None)
    planes = _march_on(engine, _planes(seas), None)
    assert len(sea.time_s) == STEPS == len(calm.time_s) == len(planes.time_s)
    force, moment = _errors(sea.part_wrench, calm.part_wrench)
    print(f"the sea against no sea: force {force:.2e}, moment {moment:.2e}")
    assert force > 1e-2
    force, moment = _errors(sea.part_wrench, planes.part_wrench)
    print(f"the sea against no sea at the same planes: force {force:.2e}, moment {moment:.2e}")
    assert force > 1e-2


@pytest.mark.gpu
def test_a_sea_of_zero_height_is_near_the_march_with_no_sea(gpu):
    # the march of "calm" with SIXTEEN.scaled(0.0) against the device march with no sea at the
    # same poses: `_errors` below 1e-6 (another graph and other kernels: not bit for bit).
    engine, seas = _engine("calm"), _seas("calm", SIXTEEN.scaled(0.0))
    flat = _march_on(engine, _planes(seas), seas)
    none = _march_on(engine, _planes(seas), None)
    assert len(flat.time_s) == STEPS == len(none.time_s)
    force, moment = _errors(flat.part_wrench, none.part_wrench)
    print(f"a sea of zero height against no sea: force {force:.2e}, moment {moment:.2e}")
    assert force < 1e-6 and moment < 1e-6


# 2. The bits.


@pytest.mark.gpu
def test_the_sea_graph_gives_the_bits_of_the_launches_with_no_graph(gpu):
    one, two = _device_march("sixteen"), _device_march("sixteen", graph=False)
    assert np.array_equal(one.part_wrench, two.part_wrench)


@pytest.mark.gpu
def test_two_marches_in_a_sea_give_the_same_bits(gpu):
    assert np.array_equal(_device_march("free").part_wrench, _device_march("free").part_wrench)
    # `_device_march` has no cache: two engines, two marches.


@pytest.mark.gpu
def test_a_march_with_no_sea_after_a_march_in_a_sea_has_its_bits(gpu):
    # one engine: a march of 5 steps with no sea; a march of 5 steps of "sixteen"; the first
    # march again: the first and the third are np.array_equal. The march in the sea again on
    # the same engine, directly after the first one and after the march with no sea: the state
    # of the first march in the sea does not go into the next, so each is np.array_equal to it.
    engine, seas = _engine("sixteen"), _seas("sixteen")
    calm = [_calm_pose()] * WAKE_STEPS
    first = _march_on(engine, calm, None, WAKE_STEPS)
    sea = _march_on(engine, _planes(seas), seas, WAKE_STEPS)
    direct = _march_on(engine, _planes(seas), seas, WAKE_STEPS)
    assert np.array_equal(direct.part_wrench, sea.part_wrench)
    third = _march_on(engine, calm, None, WAKE_STEPS)
    assert len(first.time_s) == WAKE_STEPS == len(sea.time_s)
    assert np.array_equal(first.part_wrench, third.part_wrench)
    again = _march_on(engine, _planes(seas), seas, WAKE_STEPS)
    assert np.array_equal(again.part_wrench, sea.part_wrench)


# 3. The wake moves with the water.


@stored
def _reference_wake_rows() -> tuple[NDArray[np.float64], ...]:
    """The wake rows of the reference state after each of `WAKE_STEPS` steps of "sixteen"."""
    _, _, free_surface, free_wake_m = CASES["sixteen"]
    lay, settings, seas = _lay(), _settings(free_surface, free_wake_m), _seas("sixteen")
    state, found = FlowState.start(lay), []
    for n in range(WAKE_STEPS):
        out = step(lay, settings, state, StepInput(_nu(), {}, None, seas[n].plane, seas[n]))
        assert isinstance(out, StepOutput)
        found.append(np.array(state.wake_rows))
    return tuple(found)


@pytest.mark.gpu
def test_the_wake_corners_move_with_the_water_as_the_reference(gpu):
    # "sixteen", 5 steps with `engine.step` and with the reference `step`: the live wake rows
    # of the device state (`rows_of` of `.cases`) against `FlowState.wake_rows`:
    # the largest difference is below KERNEL_BAND (2e-5) of the largest coordinate.
    reference = _reference_wake_rows()
    engine, seas = _engine("sixteen"), _seas("sixteen")
    state = engine.new_state()
    worst = 0.0
    for n in range(WAKE_STEPS):
        out = engine.step(state, _nu(), {}, pose=seas[n].plane, sea=seas[n])
        assert isinstance(out, DeviceStepOutput)
        # The first step makes the preconditioner on the host with the dry set of the host cut
        # at the plane of the sea step: the device makes no block there.
        assert n > 0 or out.blocks_made == 0
        wake = engine._current(state).wake  # pyright: ignore[reportPrivateUsage]
        live = int(wake.live.numpy()[0])
        assert live == len(reference[n])
        if live:
            worst = max(worst, band_error(rows_of(wake, live), reference[n]))
    print(f"wake rows in a sea: largest difference {worst:.2e} of the largest coordinate")
    assert len(reference[-1]) == WAKE_STEPS - 1
    assert worst <= KERNEL_BAND


# 4. Section tables and a pose that changes at each step (the model: `test_cut_twin`).

ABOVE_M = 0.15
"""The height of the shallowest rest ring corner (the strut tops) above the plane at the ride
height of `test_cut_twin` and `test_wave_twin`."""


def _tables_settings() -> FlowSettings:
    """`_settings(tables=True)` of `test_cut_twin`: the image, the frozen section tables of the
    MiniPOC and its lift record (part A)."""
    vessel, mesh, lay, settings = craft("minipoc")
    settings = dataclasses.replace(settings, free_surface="image")
    solve = dataclasses.replace(mesh.solve, tables=typed_tables("minipoc"),
                                density_kgm3=settings.density_kgm3, wake_core=settings.wake_core)
    found, _ = strip_tables(vessel, lay, solve)
    lift, _ = strip_lift(vessel, lay, solve, found)
    assert lift is not None and lift.mode == "factors"
    return dataclasses.replace(settings, tables=found, lift=lift)


def _s2_nu(roll: float, down_ms: float, roll_rate: float) -> NDArray[np.float64]:
    """The body velocities of the earth velocity `(SPEED_MS, 0, down_ms)` at `roll` and `PITCH`
    (`R^T` of `fossen2011` Eq. 2.18 with no yaw), with the roll rate `roll_rate` (`_nu` of
    `test_cut_twin`)."""
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    cr, sr = math.cos(roll), math.sin(roll)
    turn = np.array([[cp, sp * sr, sp * cr], [0.0, cr, -sr], [-sp, cp * sr, cp * cr]])
    return np.concatenate((turn.T @ np.array([SPEED_MS, 0.0, down_ms]), [roll_rate, 0.0, 0.0]))


def _s2_poses(steps: int) -> tuple[list[Pose], NDArray[np.float64], tuple[SeaFrame, ...]]:
    """`_s2_poses` of `test_cut_twin`: heave of 0.5 mean chord of the front foil at 1 Hz and
    roll of 10 degrees at 2 Hz about the ride height of the cut (pitch 2 degrees): the poses and
    the body velocities of each step. Also the frame of each step: the place of the body origin
    `(SPEED_MS * t, 0, -height)`, the rotation of its roll and `PITCH`, the time `t`."""
    lay = _lay()
    strips = lay.strip_part == lay.part_names.index("front_foil")
    chord = float(np.average(lay.strip_chord_m[strips], weights=lay.strip_width_m[strips]))
    dt_s = _dt_s()
    least = float(np.min(depth(pose_of(0.0, 0.0, PITCH), lay.geometry({}).corners)))
    centre = least + ABOVE_M
    poses, nus, frames = [], [], []
    for n in range(steps):
        t = n * dt_s
        height = centre + 0.5 * chord * math.sin(2.0 * math.pi * t)
        roll = math.radians(10.0) * math.sin(4.0 * math.pi * t)
        rise = 0.5 * chord * 2.0 * math.pi * math.cos(2.0 * math.pi * t)
        roll_rate = math.radians(10.0) * 4.0 * math.pi * math.cos(4.0 * math.pi * t)
        poses.append(pose_of(height, roll, PITCH))
        nus.append(_s2_nu(roll, -rise, roll_rate))
        frames.append(SeaFrame(np.array([SPEED_MS * t, 0.0, -height]),
                               rotation(quaternion(roll, PITCH)), t))
    return poses, np.array(nus), tuple(frames)


def _s2_seas() -> tuple[SeaStep, ...]:
    """The sea step of step n: `SIXTEEN`, the frame of the step and the pose of the step as
    the plane of the decay depth."""
    poses, _, frames = _s2_poses(STEPS)
    return tuple(SeaStep(SIXTEEN, frame, pose) for frame, pose in zip(frames, poses, strict=True))


@stored
def _reference_tables_march() -> MarchOutput:
    poses, nus, _ = _s2_poses(STEPS)
    return march(_lay(), MarchInput(nus, tuple({} for _ in range(STEPS)), None,
                                    poses=tuple(poses), seas=_s2_seas()), _tables_settings())


@pytest.mark.gpu
def test_a_march_in_a_sea_with_the_tables_is_in_the_run_band(gpu):
    # the model: `test_tables_twin_with_a_moving_pose` of tests/solver/device/test_cut_twin.py
    # (`_lay`, `_engine(tables=True)`, `_s2_poses`, `_reference_moving_march`): copy its
    # helpers; the same poses and velocities; the sea step of step n is
    # `SeaStep(SIXTEEN, frame_n, poses[n])` with the frame at the place of the body origin of
    # `_s2_poses` and the rotation of its roll and pitch. RUN_BAND on the part wrenches and on
    # the part wrenches of the drag (`out.drag.part_wrench`), as that test.
    _, mesh, lay, _ = craft("minipoc")
    poses, nus, _ = _s2_poses(STEPS)
    seas = _s2_seas()
    reference = _reference_tables_march()
    engine = DeviceEngine(lay, _tables_settings(), mesh.solve.speed_range_ms[0],
                          mesh.solve.reference_speed_ms, runtime.start(None),
                          straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))
    state = engine.new_state()
    outs = [engine.step(state, nus[n], {}, pose=poses[n], sea=seas[n]) for n in range(STEPS)]
    outs = [out for out in outs if isinstance(out, DeviceStepOutput)]
    assert len(outs) == STEPS == len(reference.time_s)
    wrench = np.array([out.part_wrench for out in outs])
    drag = np.array([out.drag.part_wrench for out in outs])  # pyright: ignore[reportOptionalMemberAccess]
    assert reference.drag is not None
    force, moment = _errors(wrench, reference.part_wrench)
    drag_force, drag_moment = _errors(drag, reference.drag.part_wrench)
    print(f"sea twin tables, moving pose: force {force:.2e}, moment {moment:.2e}; drag "
          f"{drag_force:.2e}, {drag_moment:.2e}")
    for name, value in (("force", force), ("moment", moment), ("drag force", drag_force),
                        ("drag moment", drag_moment)):
        assert value <= RUN_BAND, (name, value)


# 4a. Part B of the lift corrections (the mode "coupled"), with the tables (the model: the
# settings of `test_wave_twin._settings(lift="coupled")`).

COUPLED_STEPS = 10
"""The steps of the march with part B (designer: few steps, so that the test stays below 10 s
with a cold store)."""


def _coupled_settings() -> FlowSettings:
    """`_tables_settings()` with the lift record of the mode `"coupled"`, 2 passes (the default
    of `Solve.lift_passes`), as `test_wave_twin._settings(lift="coupled")`."""
    settings = _tables_settings()
    assert settings.lift is not None
    return dataclasses.replace(settings,
                               lift=dataclasses.replace(settings.lift, mode="coupled", passes=2))


@stored
def _reference_coupled_march() -> MarchOutput:
    """The reference march of "sixteen" (the wave planes as the poses) with part B,
    `COUPLED_STEPS` steps."""
    seas = _seas("sixteen")[:COUPLED_STEPS]
    return march(_lay(), MarchInput(np.tile(_nu(), (COUPLED_STEPS, 1)),
                                    ({},) * COUPLED_STEPS, None, poses=tuple(_planes(seas)),
                                    seas=seas), _coupled_settings())


@pytest.mark.gpu
def test_a_march_in_a_sea_with_part_b_is_in_the_run_band(gpu):
    # The march "sixteen" with the section tables and the lift record "coupled" on the device
    # against the reference: RUN_BAND on the part wrenches and on the part wrenches of the
    # drag, as the march with the tables. Part B acts in this case: measured (a probe of fix
    # wave 2), the device march with "factors" differs from it by 6.2e-3 in the force and
    # 8.4e-3 in the moment (`_errors`), far above RUN_BAND but below 100 RUN_BAND, so no
    # assertion with that guard.
    _, mesh, lay, _ = craft("minipoc")
    seas = _seas("sixteen")
    reference = _reference_coupled_march()
    engine = DeviceEngine(lay, _coupled_settings(), mesh.solve.speed_range_ms[0],
                          mesh.solve.reference_speed_ms, runtime.start(None),
                          straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))
    device = _march_on(engine, _planes(seas), seas, COUPLED_STEPS)
    assert len(device.time_s) == COUPLED_STEPS == len(reference.time_s)
    assert device.drag is not None and reference.drag is not None
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    drag_force, drag_moment = _errors(device.drag.part_wrench, reference.drag.part_wrench)
    print(f"sea twin part B: force {force:.2e}, moment {moment:.2e}; drag {drag_force:.2e}, "
          f"{drag_moment:.2e}")
    for name, value in (("force", force), ("moment", moment), ("drag force", drag_force),
                        ("drag moment", drag_moment)):
        assert value <= RUN_BAND, (name, value)


# 4b. Joint and flap angles that are not zero and that change at each step, with the tables
# (the model: section 6 of `test_cut_twin`, `_angles`).

ANGLE_STEPS = 10
"""The steps of one period of the angles (`test_cut_twin`)."""


def _angles(n: int) -> dict[Signal, float]:
    """`_angles` of `test_cut_twin`: the joint angles (4 degrees) and the flap angles (6
    degrees) of step `n`. They change at each step, so the strip points move with their rigid
    group (`_sea_kernels.sea_step`) and the flap rate is not zero where the sea is in the
    onset (`ring_lift_sea`)."""
    lay = _lay()
    phase = 2.0 * math.pi * n / ANGLE_STEPS
    angles = {signal: math.radians(4.0) * math.sin(phase) for signal in lay.joint_signals}
    for k, signal in enumerate(lay.flap_signals):
        angles[signal] = math.radians(6.0) * math.cos(phase + k)
    return angles


@stored
def _reference_angle_march() -> MarchOutput:
    """The reference march of "sixteen" with the tables (`_tables_settings`) and the angles
    `_angles(n)`, `STEPS` steps (two periods of the angles)."""
    seas = _seas("sixteen")
    return march(_lay(), MarchInput(np.tile(_nu(), (STEPS, 1)),
                                    tuple(_angles(n) for n in range(STEPS)), None,
                                    poses=tuple(_planes(seas)), seas=seas), _tables_settings())


@pytest.mark.gpu
def test_a_march_in_a_sea_with_angles_that_change_is_in_the_run_band(gpu):
    # The march "sixteen" (the wave planes as the poses) with the section tables and part A,
    # and the joint and flap angles of `_angles`: RUN_BAND on the part wrenches and on the part
    # wrenches of the drag. The guard: the same device march with each angle 0 is far from it
    # (the angles act).
    _, mesh, lay, _ = craft("minipoc")
    seas = _seas("sixteen")
    assert lay.joint_signals and lay.flap_signals
    reference = _reference_angle_march()
    engine = DeviceEngine(lay, _tables_settings(), mesh.solve.speed_range_ms[0],
                          mesh.solve.reference_speed_ms, runtime.start(None),
                          straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))

    def run(angles: list[dict[Signal, float]]) -> tuple[NDArray[np.float64], ...]:
        state = engine.new_state()
        outs = [engine.step(state, _nu(), angles[n], pose=seas[n].plane, sea=seas[n])
                for n in range(STEPS)]
        outs = [out for out in outs if isinstance(out, DeviceStepOutput)]
        assert len(outs) == STEPS
        return (np.array([out.part_wrench for out in outs]),
                np.array([out.drag.part_wrench for out in outs]))  # pyright: ignore[reportOptionalMemberAccess]

    wrench, drag = run([_angles(n) for n in range(STEPS)])
    assert len(reference.time_s) == STEPS and reference.drag is not None
    force, moment = _errors(wrench, reference.part_wrench)
    drag_force, drag_moment = _errors(drag, reference.drag.part_wrench)
    print(f"sea twin tables, angles that change: force {force:.2e}, moment {moment:.2e}; drag "
          f"{drag_force:.2e}, {drag_moment:.2e}")
    for name, value in (("force", force), ("moment", moment), ("drag force", drag_force),
                        ("drag moment", drag_moment)):
        assert value <= RUN_BAND, (name, value)
    rest, _ = run([{}] * STEPS)
    apart, _ = _errors(rest, reference.part_wrench)
    print(f"the same march with each angle 0: force {apart:.2e}")
    assert apart > 1e-2


@pytest.mark.gpu
def test_the_sea_velocity_of_the_strips_is_at_the_strip_points_of_the_step(gpu):
    # The march with the angles is in the band also when the strip points of the sea stay at
    # the rest pose (measured: that part of the strip onset is small in the loads). So the
    # array itself: after one step with the angles of step 2 (the joints near 3.8 degrees),
    # `SeaArrays.strip` against the host water velocity at the strip points that the joints
    # moved (`Geometry.strip_point`), within KERNEL_BAND of the largest velocity. The guard: the
    # velocity at the rest points is outside that band.
    lay, seas = _lay(), _seas("sixteen")
    engine, angles = _engine("sixteen"), _angles(2)
    out = engine.step(engine.new_state(), _nu(), angles, pose=seas[0].plane, sea=seas[0])
    assert isinstance(out, DeviceStepOutput)
    found = engine._sea.strip.numpy()  # pyright: ignore[reportPrivateUsage]
    expected = water_velocity(seas[0], lay.geometry(angles).strip_point)
    error = band_error(found, expected)
    rest = band_error(water_velocity(seas[0], lay.strip_point), expected)
    print(f"sea velocity at the strip points: largest difference {error:.2e} of the largest "
          f"velocity; at the rest points {rest:.2e}")
    assert error <= KERNEL_BAND < rest


# 5. The wave part of the free surface (the model: `test_wave_twin`, "march_20_steps").


@functools.cache
def _wave_settings() -> FlowSettings:
    """`_settings()` of `test_wave_twin`: the MiniPOC with the wave part, the coarse table of
    the tests and the lowest speed of k0 of the MiniPOC (plan ruling P4 of stage 5)."""
    _, _, lay, settings = craft("minipoc")
    table = wave_table.load(wave_table.DEFAULT_FILE)
    setup = waves.WaveSetup(table, waves.min_speed_of(lay, table.grid))
    return dataclasses.replace(settings, free_surface="wave", wave=setup, free_wake_m=None)


WAVE_PART_STEPS = 12
"""The steps of the march with the wave part (not `STEPS`): with 20 steps the test took 10.4 s
with a cold store, above the 10 s line of the default tier (designer: the cost; the band does
not change)."""


def _wave_seas() -> tuple[SeaStep, ...]:
    """The sea steps of the march with the wave part: `SIXTEEN` and the wave plane, the frame
    of step n at `(SPEED_MS * n * dt_s, 0, -height of the ride pose)`."""
    return sea_steps(SIXTEEN, _frames(_height_m(ABOVE_M), WAVE_PART_STEPS),
                     *fit_points(_lay()), "plane")


@stored
def _reference_wave_march() -> MarchOutput:
    """The reference march with the wave part in the sea `SIXTEEN`, `WAVE_PART_STEPS` steps."""
    seas = _wave_seas()
    steps = WAVE_PART_STEPS
    return march(_lay(), MarchInput(np.tile(_nu(), (steps, 1)), tuple({} for _ in range(steps)),
                                    None, poses=tuple(_planes(seas)), seas=seas),
                 _wave_settings())


@pytest.mark.gpu
def test_a_march_in_a_sea_with_the_wave_part_is_in_the_run_band(gpu):
    # the default free surface. The model: the march "march_20_steps" of
    # tests/solver/device/test_wave_twin.py (`_settings`, `_setup`, `_pose`, `_nu`, `_engine`,
    # `_reference_march`; the coarse wave table of the tests): copy its helpers. The same march
    # with SIXTEEN and "plane": the frame of step n at the place (SPEED_MS * n * dt_s, 0,
    # -height of its `_pose`) with the rotation of its ROLL and PITCH; `seas` from `sea_steps`
    # and `fit_points`; the poses are the planes of the sea steps. RUN_BAND on the part
    # wrenches; the reference march is a `@stored` function.
    _, mesh, lay, _ = craft("minipoc")
    reference, seas = _reference_wave_march(), _wave_seas()
    engine = DeviceEngine(lay, _wave_settings(), mesh.solve.speed_range_ms[0],
                          mesh.solve.reference_speed_ms, runtime.start(None),
                          straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))
    device = _march_on(engine, _planes(seas), seas, WAVE_PART_STEPS)
    assert len(device.time_s) == WAVE_PART_STEPS == len(reference.time_s)
    force, moment = _errors(device.part_wrench, reference.part_wrench)
    print(f"sea twin wave part: force {force:.2e}, moment {moment:.2e}")
    assert force <= RUN_BAND and moment <= RUN_BAND


# 6. A step with a sea that the graph held runs the sea graph again (the model: `test_cut_twin`,
# `test_a_step_that_ran_again_gives_the_bits_of_one_run_with_its_preconditioner`).

CROSS_RISE_MS, HELD_STEP = 3.0, 10
"""The rise of the crossing march of `test_cut_twin` (`_crossing`) and its first step whose
solve misses the band with the preconditioner of step 0 (`CROSS_REBUILDS[0]`)."""


def _crossing(steps: int) -> tuple[list[Pose], NDArray[np.float64], tuple[SeaStep, ...]]:
    """`_crossing` of `test_cut_twin`: the poses and the body velocities of a march that rises
    through the plane at `CROSS_RISE_MS`, level roll, pitch 2 degrees, from the ride height of
    the cut. Also the sea step of each step: `SIXTEEN`, the frame at the place of the body
    origin `(SPEED_MS * t, 0, -height)` and the pose of the step as the plane."""
    dt_s = _dt_s()
    least = float(np.min(depth(pose_of(0.0, 0.0, PITCH), _lay().geometry({}).corners)))
    turn = rotation(quaternion(0.0, PITCH))
    poses, seas = [], []
    for n in range(steps):
        height = least + ABOVE_M + CROSS_RISE_MS * n * dt_s
        poses.append(pose_of(height, 0.0, PITCH))
        frame = SeaFrame(np.array([SPEED_MS * n * dt_s, 0.0, -height]), turn, n * dt_s)
        seas.append(SeaStep(SIXTEEN, frame, poses[-1]))
    return poses, np.tile(_s2_nu(0.0, -CROSS_RISE_MS, 0.0), (steps, 1)), tuple(seas)


@pytest.mark.gpu
def test_a_step_with_a_sea_that_ran_again_ran_the_sea_graph(gpu, no_early_blocks):
    # The step `HELD_STEP` of the crossing march in the sea SIXTEEN holds and runs again (the
    # second run makes each block from the device matrix of the step). It gives the bits of one
    # run of the sea graph of a copy of the state taken before that step, with the
    # preconditioner, the dry set and the place that the repair left in the state. The same
    # step with no sea gives other loads (so a second run on the graph with no sea cannot pass).
    engine = _engine("sixteen")
    poses, nus, seas = _crossing(HELD_STEP + 1)
    at = HELD_STEP
    state = engine.new_state()
    engine.march(nus[:at], [{}] * at, state=state, poses=poses[:at], seas=seas[:at])
    before, calm = state.copy(), state.copy()
    again = engine.step(state, nus[at], {}, pose=poses[at], sea=seas[at])
    for other in (before, calm):
        other.preconditioner = state.preconditioner
        other.preconditioner_dry = state.preconditioner_dry
        other.preconditioned_at = state.preconditioned_at
    once = engine.step(before, nus[at], {}, pose=poses[at], sea=seas[at])
    none = engine.step(calm, nus[at], {}, pose=poses[at])
    assert isinstance(again, DeviceStepOutput) and isinstance(once, DeviceStepOutput)
    assert isinstance(none, DeviceStepOutput)
    made = [line.kind == PRECONDITIONER_MADE_AGAIN_KIND for line in again.health_lines]
    assert any(made) and PRECONDITIONER_MADE_AGAIN_KIND not in [
        line.kind for line in once.health_lines]
    assert [line.text for line in again.health_lines if line.kind == PRECONDITIONER_MADE_AGAIN_KIND
            ] == [PRECONDITIONER_LINE]
    assert tuple(line for line in again.health_lines
                 if line.kind != PRECONDITIONER_MADE_AGAIN_KIND) == once.health_lines
    assert again.blocks_made >= len(_lay().group_frames) and once.blocks_made == 0
    for name in ("part_wrench", "strip_force_n", "strip_moment_nm", "flap_moment_nm"):
        assert getattr(again, name).tobytes() == getattr(once, name).tobytes(), name
    assert again.residual == once.residual
    assert again.part_wrench.tobytes() != none.part_wrench.tobytes()


@pytest.mark.gpu
def test_the_sea_graph_is_made_at_the_build(gpu, monkeypatch):
    # Plan C, ruling C9: the sea graph is captured in `__init__`, so that the first step with a
    # sea makes no capture.
    engine = _engine("sixteen")
    assert engine._sea_graph is not None
    assert _engine("sixteen", graph=False)._sea_graph is None

    def forbidden(*args, **keywords):
        raise AssertionError("capture")

    monkeypatch.setattr(wp, "ScopedCapture", forbidden)
    seas = _seas("sixteen")
    state = engine.new_state()
    out = engine.step(state, _nu(), {}, pose=seas[0].plane, sea=seas[0])
    assert isinstance(out, DeviceStepOutput)


# 7. The refusals.


@pytest.mark.gpu
def test_a_gust_and_a_sea_in_one_step_is_a_fault_of_the_code(gpu):
    # As the reference step (`reference.step.step`): the case refuses them in one run.
    engine, seas = _engine("none"), _seas("none")
    gust = SineGust(amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=2.0)
    with pytest.raises(ValueError, match="a gust and a sea"):
        engine.start(engine.new_state(), _nu(), {}, gust, sea=seas[0])
    assert engine.pending is None


@pytest.mark.gpu
def test_a_pose_that_is_not_the_plane_of_the_sea_is_a_fault_of_the_code(gpu):
    # Ruling R29 of plan B, as the reference step: with two planes the image is at one plane
    # and the cut, the preconditioner and the gate at the other, with no line. Also with no
    # free surface, where a pose is not read. A pose with the values of the plane (another
    # object) is that plane.
    seas = _seas("sixteen")
    plane = seas[0].plane
    others = (Pose(plane.z0_m + 1e-3, plane.down), Pose(plane.z0_m, _calm_pose().down))
    for name in ("sixteen", "none"):
        engine = _engine(name)
        state = engine.new_state()
        before = engine._inputs.values.copy()  # pyright: ignore[reportPrivateUsage]
        for other in others:
            with pytest.raises(ValueError, match="not the same plane"):
                engine.start(state, _nu(), {}, pose=other, sea=seas[0])
        assert engine.pending is None and state.steps_done == 0
        assert np.array_equal(engine._inputs.values, before)  # pyright: ignore[reportPrivateUsage]
        same = Pose(plane.z0_m, plane.down.copy())
        assert isinstance(engine.step(state, _nu(), {}, pose=same, sea=seas[0]),
                          DeviceStepOutput)


@pytest.mark.gpu
def test_a_sea_above_the_rows_of_the_engine_is_a_fault_that_writes_nothing(gpu):
    # A sea with more rows than `SEA_ROWS` (33 x 32 = 1056 components) raises before `start`
    # writes: the pinned inputs (here those of the step before, at another plane), the pinned
    # rows of the sea and the state stay as they were, and no step is pending.
    engine, seas = _engine("sixteen"), _seas("sixteen")
    state = engine.new_state()
    assert isinstance(engine.step(state, _nu(), {}, pose=seas[0].plane, sea=seas[0]),
                      DeviceStepOutput)
    large = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=33, directions=32), seed=2)
    assert len(large.amplitude_m) == 1056 > SEA_ROWS
    bad = sea_steps(large, _frames(_height_m() + 0.05)[1:2], *fit_points(_lay()), "plane")[0]
    inputs = engine._inputs.values.copy()  # pyright: ignore[reportPrivateUsage]
    rows = engine._sea.values.copy()  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(ValueError, match="1056 rows"):
        engine.start(state, _nu(), {}, pose=bad.plane, sea=bad)
    assert engine.pending is None and state.steps_done == 1
    assert np.array_equal(engine._inputs.values, inputs)  # pyright: ignore[reportPrivateUsage]
    assert np.array_equal(engine._sea.values, rows)  # pyright: ignore[reportPrivateUsage]
    assert isinstance(engine.step(state, _nu(), {}, pose=seas[1].plane, sea=seas[1]),
                      DeviceStepOutput)


@pytest.mark.gpu
def test_a_march_refuses_seas_of_another_length(gpu):
    with pytest.raises(InvalidDefinition, match="seas has 19 steps and nu has 20"):
        _march_on(_engine("none"), None, _seas("none")[:STEPS - 1])


# 8. The seam of check P3 is of the reference engine.


@pytest.mark.gpu
def test_the_device_engine_refuses_the_seam_of_p3(gpu):
    _, mesh, lay, settings = craft("minipoc")
    with pytest.raises(ValueError, match="sea_moves_wake"):
        DeviceEngine(lay, dataclasses.replace(settings, sea_moves_wake=False),
                     mesh.solve.speed_range_ms[0], mesh.solve.reference_speed_ms,
                     runtime.start(None),
                     straight_wake_m=STRAIGHT_WAKE_SPANS * largest_span_m(lay))
