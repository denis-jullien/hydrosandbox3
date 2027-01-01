# tests/solver/device/cases.py
"""The craft and the reference states of the device tests (the data model of plan
2026-11-24-stage2b-warp-engine).

`craft(name)` gives `(craft, mesh, layout, settings)` for each name of `CRAFT`: the reference
boat with the default solve, the frozen typed MiniPOC (`built_crafts.typed_project`), and the
five T shapes of the proof probe of design 19.25 at 32/16 strips x 4 chordwise rings.

`reference_states(name)` marches the fp64 reference to two states and gives, for each, every
intermediate array of the step that follows (`StepArrays`). Each array comes from the reference
functions on a copy of the state before the step, in the order of `step.step`. The test
`test_the_reference_arrays_are_those_of_the_step` makes sure that they give the `gamma` and the
loads of `step.step` bit for bit. The results of `reference_states`, `first_step` and
`reference_march` are kept in the store of `tests/oracle.py` (design 19.30): a session reads
them from a file when no file of the reference changed, and computes them with `--oracle live`.

State "manoeuvre": 40 steps of the motion law of `motion`, and the step that follows at its
time. State "stop": the same run with `nu[0] = 0` in the last 3 steps of the 40 and in the step
that follows.
"""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
from built_crafts import typed_project
from helpers import tee
from numpy.typing import NDArray
from oracle import stored

import hydrosandbox as hs
from hydrosandbox.handles import Signal
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.sim.simulator import default_wake_length_m
from hydrosandbox.solver.device.arrays import DeviceLayout, device_layout, floats, vec3s
from hydrosandbox.solver.device.geometry import (
    StepGeometry,
    StepInputs,
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.device.junction import (
    COMMON,
    OWN,
    PatchForm,
    PatchTables,
    StepPatch,
    launch_patch,
    patch_form,
    step_patch,
)
from hydrosandbox.solver.device.loads import StepLoads, launch_loads, step_loads
from hydrosandbox.solver.device.segments import WakeSegments, wake_segments
from hydrosandbox.solver.device.wake import (
    WakeBuffer,
    WakeScratch,
    launch_wake,
    wake_buffer,
    wake_capacity,
    wake_scratch,
)
from hydrosandbox.solver.layout import Geometry, Layout, layout
from hydrosandbox.solver.reference.junction import SAME_POINT_M
from hydrosandbox.solver.reference.kernels import add_patch, assemble, solve
from hydrosandbox.solver.reference.loads import (
    Loads,
    _from_patch,  # ruling P3: a private helper of the reference for an intermediate value
    _induced,  # ruling P3
    loads,
    segment_middles,
)
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    WakePhase,
    aft_corners,
    collocation_onset,
    march_wake,
    onset_of_body,
    right_side,
    step,
    te_node_velocity,
)
from hydrosandbox.solver.reference.wake import StepWake

"""The root of the repository (this file is `tests/solver/device/cases.py`)."""

CRAFT = ("boat", "minipoc", "t_equal", "t_ahead_flat", "t_ahead_4412", "t_behind_flat",
         "t_behind_4412")
STATES = ("manoeuvre", "stop")

NO_CORE_GUARD = 3.0
"""The no-core cases of rulings P6 and P13, the no-core node velocity of the MiniPOC
(`test_free.py`) and the no-core march "boat short wake" (`test_device_runs.py`): each band
error is at most this factor times its measured value. With no core a craft with a welded
junction is not a supported state (ruling of Denis, 2026-11-27): these cases have no band. A
guard on a known state against a silent break (a value that is not finite, a launch error, an
error of 0.5 in place of 1.9e-3), not a band (ruling P28)."""

TEE_SHAPES: dict[str, dict[str, Any]] = {
    # The keywords of `helpers.tee` for the T shapes of the proof probe of design 19.25.
    "t_equal": {},
    "t_ahead_flat": {"strut_x_m": -0.03},
    "t_ahead_4412": {"strut_x_m": -0.03, "foil_airfoil": "4412"},
    "t_behind_flat": {"strut_x_m": 0.03},
    "t_behind_4412": {"strut_x_m": 0.03, "foil_airfoil": "4412"},
}

STEPS = 40
"""The steps before the state."""
STOP_STEPS = 3
"""State "stop": the last steps of the `STEPS` with `nu[0] = 0`."""


@functools.cache
def craft(name: str) -> tuple[hs.Craft, Mesh, Layout, FlowSettings]:
    """`(craft, mesh, layout, settings)` of the craft `name` (one of `CRAFT`, or `"kitefoil"`:
    the frozen typed kitefoil, for the free-wake run of `runs.RUNS` only). The settings:
    `dt_s` of the solve, `te_fraction` 0.2, the default wake length of the simulator, the
    density of sea water, `wake_core` 1."""
    if name == "boat":
        made = hs.reference_boat()
        # "none": the oracle of the twins of stages 2 and 3 is in unbounded water (C2, D1).
        solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                         free_surface="none")
        mesh = hs.mesh(made, solve)
    elif name in ("minipoc", "kitefoil"):
        project = typed_project(name)
        made = project.craft
        mesh = hs.mesh(made, project.solve)
    elif name in TEE_SHAPES:
        made, mesh = tee(0.0, foil_strips=32, strut_strips=16, chordwise=4, **TEE_SHAPES[name])
    else:
        raise KeyError(f"no craft {name!r}; give one of {(*CRAFT, 'kitefoil')}")
    lay = layout(made, mesh)
    settings = FlowSettings(dt_s=mesh.solve.dt_s, te_fraction=0.2,
                            wake_length_m=default_wake_length_m(lay), density_kgm3=1025.0,
                            wake_core=1.0, free_wake_m=None,
                            free_surface="none")  # the twins of stages 2 and 3 (C2, design D1)
    return made, mesh, lay, settings


def carried(made: hs.Craft, lay: Layout, joint: hs.Joint
            ) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.int64]]:
    """The place and the axis of `joint` at zero angles in body axes, and the lifting parts (an
    index in `Layout.part_names`) that it carries."""
    moved = lay.geometry({joint.angle: 1e-3}).collocation - lay.geometry({}).collocation
    parts = np.unique(lay.ring_part[np.linalg.norm(moved, axis=1) > 0.0])
    axis = np.asarray(joint.axis, dtype=np.float64)
    return np.asarray(joint.at_m, dtype=np.float64), axis / np.linalg.norm(axis), parts


def motion(lay: Layout, time_s: float, stop: bool) -> tuple[NDArray[np.float64],
                                                               dict[Signal, float]]:
    """`(nu, angles)` of the motion law at `time_s`: surge 6 m/s x (1 + 0.3 sin(2 pi 0.7 t)),
    sway 0.5 sin(2 pi 1.3 t), heave 0.3 sin(2 pi 2.1 t + 0.4), pitch rate 0.1 sin(2 pi 1.1 t),
    yaw rate 0.2 sin(2 pi 0.9 t); joint k 5 degrees sin(2 pi t + 0.7 k), each flap 3 degrees
    sin(2 pi 2 t). With `stop`, `nu[0]` is 0."""
    t = time_s
    nu = np.array([
        6.0 * (1.0 + 0.3 * np.sin(2.0 * np.pi * 0.7 * t)),
        0.5 * np.sin(2.0 * np.pi * 1.3 * t),
        0.3 * np.sin(2.0 * np.pi * 2.1 * t + 0.4),
        0.0,
        0.1 * np.sin(2.0 * np.pi * 1.1 * t),
        0.2 * np.sin(2.0 * np.pi * 0.9 * t),
    ])
    if stop:
        nu[0] = 0.0
    angles: dict[Signal, float] = {
        signal: float(np.deg2rad(5.0) * np.sin(2.0 * np.pi * t + 0.7 * k))
        for k, signal in enumerate(lay.joint_signals)
    }
    for signal in lay.flap_signals:
        angles[signal] = float(np.deg2rad(3.0) * np.sin(2.0 * np.pi * 2.0 * t))
    return nu, angles


@dataclass(frozen=True, eq=False)
class StepArrays:
    """The inputs and every intermediate array of one reference step (`step.step`), in fp64.
    R rings, S strips, M bound segments, F flaps.

    - `nu` (6,), `angles`: the inputs of the step. `time_s`: its time. `first`: True when the
      state before has no step done (no velocity of the points, no `gamma_rate`).
    - `before`: a copy of the state before the step (the wake rows, `gamma`, `lead`, `moved`,
      `flap` of the last step). `last` (`before.moved`): the geometry of the last step.
      `last_angles`: the joint and flap angles of the last step (`last` is
      `Layout.geometry(last_angles)`). `last_flap` (F,), `last_gamma` (R,): the flap angles and
      the circulation of the last step.
    - `flap`, `flap_rate` (F,): the flap angles of the step and their rate.
    - `moved`: `Layout.geometry(angles)`, before the aft corners.
    - `point_velocity` (R, 3), `middle_velocity` (M, 3): the velocity of the collocation points
      and of the segment middles relative to the body.
    - `onset` (R, 3): `collocation_onset`. `aft` (S, 2, 3): the aft corners (`aft_corners`, or
      the trailing-edge nodes for `nu[0] <= 0`).
    - `phase`: the `WakePhase` of `march_wake` (the geometry with the aft corners, the junction
      wake, the wake rows and their core radii).
    - `matrix` (R, R): `assemble` with `add_patch`. `right` (R,): `right_side`. `gamma` (R,),
      `gamma_rate` (R,).
    - `middle` (M, 3): the segment middles. `middle_onset` (M, 3): the onset of the body at the
      middles. `middle_velocity_total` (M, 3): the velocity at the middles that the loads use
      (onset, bound and wake rings, patch, minus `middle_velocity`). `loads`: `loads.loads`.
    - `output`: what `step.step` gave for the same step.
    """

    nu: NDArray[np.float64]
    angles: Mapping[Signal, float]
    time_s: float
    first: bool
    before: FlowState
    last: Geometry | None
    last_angles: Mapping[Signal, float]
    last_flap: NDArray[np.float64]
    last_gamma: NDArray[np.float64]
    flap: NDArray[np.float64]
    flap_rate: NDArray[np.float64]
    moved: Geometry
    point_velocity: NDArray[np.float64]
    middle_velocity: NDArray[np.float64]
    onset: NDArray[np.float64]
    aft: NDArray[np.float64]
    phase: WakePhase
    matrix: NDArray[np.float64]
    right: NDArray[np.float64]
    gamma: NDArray[np.float64]
    gamma_rate: NDArray[np.float64]
    middle: NDArray[np.float64]
    middle_onset: NDArray[np.float64]
    middle_velocity_total: NDArray[np.float64]
    loads: Loads
    output: StepOutput


def step_arrays(lay: Layout, settings: FlowSettings, state: FlowState, nu: NDArray[np.float64],
                angles: Mapping[Signal, float], last_angles: Mapping[Signal, float]
                ) -> StepArrays:
    """The arrays of the next step of `state` (computed on a copy, as `step.step` does), then
    that step on `state` itself. `last_angles`: the angles of the last step done."""
    before = state.copy()
    dt_s, te_ring = settings.dt_s, lay.te_ring
    time_s = before.steps_done * dt_s
    moved = lay.geometry(angles)
    flap = np.array([float(angles.get(s, 0.0)) for s in lay.flap_signals])
    last = before.moved
    if last is None:
        point_velocity = np.zeros_like(moved.collocation)
        middle_velocity = np.zeros_like(moved.seg_start)
        flap_rate = np.zeros_like(flap)
    else:
        # `last_angles` must be the angles of the geometry of the last step.
        assert np.array_equal(lay.geometry(last_angles).collocation, last.collocation)
        point_velocity = (moved.collocation - last.collocation) / dt_s
        middle_velocity = (
            moved.seg_start + moved.seg_end - last.seg_start - last.seg_end
        ) / (2.0 * dt_s)
        flap_rate = (flap - before.flap) / dt_s
    onset = collocation_onset(moved, onset_of_body(nu, moved.collocation), point_velocity,
                              np.append(flap_rate, 0.0)[lay.ring_flap])
    phase = march_wake(lay, settings, before, moved, nu)
    if nu[0] > 0.0:
        aft = aft_corners(moved, te_ring, nu, dt_s, settings.te_fraction,
                          te_node_velocity(moved, last, dt_s))
    else:
        aft = moved.te_nodes.copy()
    geometry, wake = phase.geometry, phase.wake
    wake_gamma = phase.row_gamma.reshape(-1)
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    add_patch(matrix, geometry, te_ring, wake, point_part=lay.ring_part)
    # The inverse as `step.step` takes it: the stored one when its key holds.
    joints = np.array([float(angles.get(s, 0.0)) for s in lay.joint_signals])
    key = before.inverse_key
    if before.inverse is not None and key is not None and (
        np.array_equal(joints, key[0]) and np.array_equal(phase.offset, key[1])
        and settings.wake_core == key[2]
    ):
        inverse = before.inverse
    else:
        inverse = np.linalg.inv(matrix)
    right = right_side(geometry, onset, wake, wake_gamma, point_part=lay.ring_part)
    gamma = solve(inverse, right)
    gamma_rate = (np.zeros_like(gamma) if before.steps_done == 0
                  else (gamma - before.gamma) / dt_s)
    middle = segment_middles(geometry)
    middle_onset = onset_of_body(nu, middle)
    velocity = middle_onset + _induced(lay, geometry, middle, gamma, wake, wake_gamma,
                                       settings.wake_core)
    if wake.junction is not None and wake.patched:
        velocity += _from_patch(lay, middle, gamma, wake.junction, wake)
    velocity -= middle_velocity
    found = loads(lay, geometry, gamma, gamma_rate, middle_onset, wake, wake_gamma,
                  settings.density_kgm3, middle_velocity=middle_velocity,
                  junction_core=settings.wake_core)
    output = step(lay, settings, state, StepInput(nu, angles))
    assert isinstance(output, StepOutput), output
    return StepArrays(
        nu=nu, angles=dict(angles), time_s=time_s, first=last is None, before=before, last=last,
        last_angles=dict(last_angles), last_flap=before.flap, last_gamma=before.gamma, flap=flap,
        flap_rate=flap_rate, moved=moved, point_velocity=point_velocity,
        middle_velocity=middle_velocity, onset=onset,
        aft=aft, phase=phase, matrix=matrix, right=right, gamma=gamma, gamma_rate=gamma_rate,
        middle=middle, middle_onset=middle_onset, middle_velocity_total=velocity, loads=found,
        output=output,
    )


def _march(lay: Layout, settings: FlowSettings, state: FlowState, steps: range,
           stop: bool) -> None:
    for n in steps:
        nu, angles = motion(lay, n * settings.dt_s, stop)
        output = step(lay, settings, state, StepInput(nu, angles))
        assert isinstance(output, StepOutput), output


@stored
def reference_states(name: str) -> dict[str, StepArrays]:
    """`{"manoeuvre": StepArrays, "stop": StepArrays}` of the craft `name` (module docstring).
    The two runs share their first `STEPS - STOP_STEPS` steps."""
    _, _, lay, settings = craft(name)
    common = FlowState.start(lay)
    _march(lay, settings, common, range(STEPS - STOP_STEPS), stop=False)
    found: dict[str, StepArrays] = {}
    for label, stop in (("manoeuvre", False), ("stop", True)):
        state = common.copy()
        _march(lay, settings, state, range(STEPS - STOP_STEPS, STEPS), stop)
        nu, angles = motion(lay, STEPS * settings.dt_s, stop)
        _, last_angles = motion(lay, (STEPS - 1) * settings.dt_s, stop)
        found[label] = step_arrays(lay, settings, state, nu, angles, last_angles)
    return found


@stored
def first_step(name: str) -> StepArrays:
    """The arrays of the first step of a new state (`FlowState.start`) of the craft `name`, at
    the time 0 of the motion law of `motion`: no velocity of the points, `gamma_rate` 0, no row
    shed (carried item 3 of task 7)."""
    _, _, lay, settings = craft(name)
    nu, angles = motion(lay, 0.0, stop=False)
    return step_arrays(lay, settings, FlowState.start(lay), nu, angles, {})


def phase_one(gpu: Any, name: str, nu: NDArray[np.float64], angles: Mapping[Signal, float],
              last_angles: Mapping[Signal, float], time_s: float, first: bool
              ) -> tuple[DeviceLayout, StepInputs, StepGeometry]:
    """`(device layout, inputs, geometry)` of one step of the craft `name` on the device: the
    inputs of the step (`write_inputs`), then the geometry phase (`launch_geometry`)."""
    _, _, lay, settings = craft(name)
    dl = device_layout(lay, gpu)
    inputs = step_inputs(dl, gpu)
    write_inputs(inputs, lay, nu, angles, last_angles, settings, time_s, first)
    out = step_geometry(dl, gpu)
    launch_geometry(dl, inputs, out, gpu)
    return dl, inputs, out


def run_geometry(gpu: Any, name: str, case: StepArrays, *, first: bool | None = None
                 ) -> StepGeometry:
    """The geometry phase of the step of `case` on the device (`write_inputs` and
    `launch_geometry`). `first`: the first-step flag (None: that of `case`)."""
    flag = case.first if first is None else first
    return phase_one(gpu, name, case.nu, case.angles, case.last_angles, case.time_s, flag)[2]


# The wake on the device (task 3).

def capacity_of(name: str, settings: FlowSettings | None = None) -> int:
    """The row count of the wake buffer of the craft `name`: `wake_capacity` with the low speed
    of its solve, with `settings` (None: those of `craft`)."""
    _, mesh, _, base = craft(name)
    return wake_capacity(base if settings is None else settings, mesh.solve.speed_range_ms[0])


def wake_of(gpu: Any, lay: Layout, rows: NDArray[np.float64], row_gamma: NDArray[np.float64],
            capacity: int) -> WakeBuffer:
    """A new wake buffer of `capacity` rows with the reference rows `rows` (N, S, 4, 3) and
    their circulation `row_gamma` (N, S) in its first N rows (cast to fp32); the other rows
    hold zeros. The radii are 0 (`launch_wake` makes them)."""
    dl = device_layout(lay, gpu)
    out = wake_buffer(dl, capacity, gpu)
    count, strips = row_gamma.shape
    corners = np.zeros((capacity, strips, 4, 3))
    corners[:count] = rows
    gamma = np.zeros((capacity, strips))
    gamma[:count] = row_gamma
    out.corners.assign(np.asarray(corners.reshape(-1, 4, 3), dtype=np.float32))
    out.gamma.assign(np.asarray(gamma.reshape(-1), dtype=np.float32))
    out.live.assign(np.array([count], dtype=np.int32))
    return out


def rows_of(wake: WakeBuffer, live: int) -> NDArray[np.float32]:
    """The corners (live, S, 4, 3) of the first `live` rows of `wake`."""
    corners = np.asarray(wake.corners.numpy(), dtype=np.float32)
    return corners.reshape(wake.capacity, wake.strips, 4, 3)[:live]


def gamma_of(wake: WakeBuffer, live: int) -> NDArray[np.float32]:
    """The circulation (live, S) of the first `live` rows of `wake`."""
    gamma = np.asarray(wake.gamma.numpy(), dtype=np.float32)
    return gamma.reshape(wake.capacity, -1)[:live]


def core_of(wake: WakeBuffer, live: int) -> NDArray[np.float32]:
    """The core radii (live * S, 4) of the rings of the first `live` rows of `wake`."""
    return np.asarray(wake.core.numpy(), dtype=np.float32)[: live * wake.strips]


@dataclass(frozen=True, eq=False)
class WakeRun:
    """One step of the wake phase on the device (`run_wake`, `march_on_device`). `segments`:
    the segment table of the buffer. `form` and `patch`: the patch of the step when `run_wake`
    made it on the device, else None."""

    dl: DeviceLayout
    inputs: StepInputs
    geometry: StepGeometry
    wake: WakeBuffer
    segments: WakeSegments
    scratch: WakeScratch
    form: PatchForm | None = None
    patch: StepPatch | None = None


def run_wake(gpu: Any, name: str, case: StepArrays, *, settings: FlowSettings | None = None,
             capacity: int | None = None, patch: bool = False) -> WakeRun:
    """The wake phase of the step of `case` on the device: the reference state before the step
    in a wake buffer, the device geometry of the step, the start corners of the step and those
    of the last step, then `launch_wake`. The start corners of the step: the reference
    `case.phase.junction.lead`, or with `patch` those of `launch_patch` on the device (task 4).
    `settings` (None: those of `craft`) give the wake length and the core; `capacity` (None:
    `capacity_of(name)`, with the settings of `craft`)."""
    _, _, lay, base = craft(name)
    settings = base if settings is None else settings
    capacity = capacity_of(name) if capacity is None else capacity
    dl, inputs, geometry = phase_one(gpu, name, case.nu, case.angles, case.last_angles,
                                     case.time_s, case.first)
    form = values = None
    if patch:
        form = patch_form(lay, gpu)
        values = step_patch(dl, form, gpu)
        launch_patch(dl, form, geometry, settings.wake_core, values, gpu)
        lead = values.lead
    else:
        lead = vec3s(case.phase.junction.lead, gpu)
    before = case.before
    state = wake_of(gpu, lay, before.wake_rows, before.wake_row_gamma, capacity)
    out = wake_buffer(dl, capacity, gpu)
    scratch = wake_scratch(dl, capacity, gpu)
    last_lead = np.zeros((dl.strips, 2, 3)) if before.lead is None else before.lead
    launch_wake(dl, inputs, geometry, lead, vec3s(last_lead, gpu), floats(case.last_gamma, gpu),
                state, out, settings.wake_length_m, settings.wake_core, scratch, gpu)
    segments = wake_segments(lay.strip_line, lay.strip_part, capacity, gpu)
    return WakeRun(dl, inputs, geometry, out, segments, scratch, form, values)


@dataclass(frozen=True, eq=False)
class MarchStep:
    """One step of a reference march (`reference_march`), in fp64. R rings, S strips.

    - `nu` (6,), `angles`, `last_angles`, `time_s`, `first`: the inputs of the step.
    - `last_lead` (S, 2, 3) or None (first step), `last_gamma` (R,): the start corners and the
      circulation of the last step (the state before the step).
    - `lead` (S, 2, 3): the start corners of the step (`JunctionWake.lead`).
    - `rows` (N, S, 4, 3), `row_gamma` (N, S), `core` (N * S, 4): the wake rows after the step,
      their circulation and their core radii (`march_wake`).
    """

    nu: NDArray[np.float64]
    angles: Mapping[Signal, float]
    last_angles: Mapping[Signal, float]
    time_s: float
    first: bool
    last_lead: NDArray[np.float64] | None
    last_gamma: NDArray[np.float64]
    lead: NDArray[np.float64]
    rows: NDArray[np.float64]
    row_gamma: NDArray[np.float64]
    core: NDArray[np.float64]


@stored
def reference_march(name: str, steps: int) -> tuple[MarchStep, ...]:
    """The first `steps` steps of the manoeuvre of `motion` on the reference (`step.step`) of
    the craft `name`, with the settings of `craft`."""
    _, _, lay, settings = craft(name)
    state = FlowState.start(lay)
    found: list[MarchStep] = []
    for n in range(steps):
        nu, angles = motion(lay, n * settings.dt_s, stop=False)
        _, last_angles = motion(lay, (n - 1) * settings.dt_s, stop=False)
        last_lead, last_gamma = state.lead, state.gamma
        output = step(lay, settings, state, StepInput(nu, angles))
        assert isinstance(output, StepOutput), output
        assert state.lead is not None and output.wake.core_m is not None
        found.append(MarchStep(
            nu=nu, angles=angles, last_angles=last_angles, time_s=output.time_s, first=n == 0,
            last_lead=last_lead, last_gamma=last_gamma, lead=state.lead, rows=state.wake_rows,
            row_gamma=state.wake_row_gamma, core=output.wake.core_m))
    return tuple(found)


def march_on_device(gpu: Any, name: str, steps: int, *, settings: FlowSettings | None = None,
                    capacity: int | None = None) -> Iterator[tuple[MarchStep, WakeRun]]:
    """The wake phase of the steps of `reference_march(name, steps)` on the device, one after
    the other: the rows stay on the device from step to step (two buffers, the output of a step
    is the state of the next); the inputs, the start corners and the circulation of the last
    step come from the reference step. Gives each reference step with the device run after
    it. `settings`, `capacity`: as `run_wake`."""
    _, _, lay, base = craft(name)
    settings = base if settings is None else settings
    capacity = capacity_of(name) if capacity is None else capacity
    dl = device_layout(lay, gpu)
    state, out = wake_buffer(dl, capacity, gpu), wake_buffer(dl, capacity, gpu)
    scratch = wake_scratch(dl, capacity, gpu)
    segments = wake_segments(lay.strip_line, lay.strip_part, capacity, gpu)
    no_lead = np.zeros((dl.strips, 2, 3))
    for record in reference_march(name, steps):
        _, inputs, geometry = phase_one(gpu, name, record.nu, record.angles, record.last_angles,
                                        record.time_s, record.first)
        last_lead = no_lead if record.last_lead is None else record.last_lead
        launch_wake(dl, inputs, geometry, vec3s(record.lead, gpu), vec3s(last_lead, gpu),
                    floats(record.last_gamma, gpu), state, out, settings.wake_length_m,
                    settings.wake_core, scratch, gpu)
        yield record, WakeRun(dl, inputs, geometry, out, segments, scratch)
        state, out = out, state


# The junction patch (task 4).

def layout_and_settings(name: str) -> tuple[Layout, FlowSettings]:
    """`(layout, settings)` of the craft `name` (`craft`)."""
    _, _, lay, settings = craft(name)
    return lay, settings


def with_aft(lay: Layout, geometry: Geometry, aft: NDArray[np.float64]) -> Geometry:
    """`geometry` with the aft corners `aft` (S, 2, 3) in corners 3 (side 0) and 2 (side 1) of
    each trailing-edge ring, as `march_wake` puts them."""
    corners = geometry.corners.copy()
    corners[lay.te_ring, 2] = aft[:, 1]
    corners[lay.te_ring, 3] = aft[:, 0]
    corners.setflags(write=False)
    return dataclasses.replace(geometry, corners=corners)


def rest_geometry(lay: Layout) -> Geometry:
    """The geometry of the form of the patch: zero joint angles, the aft corners on the
    trailing-edge nodes (`march_wake` with `nu[0] <= 0`)."""
    geometry = lay.geometry({})
    return with_aft(lay, geometry, geometry.te_nodes)


def step_geometry_of(lay: Layout, settings: FlowSettings, nu: NDArray[np.float64],
                     angles: Mapping[Signal, float]) -> Geometry:
    """The reference geometry of a step at `nu` and `angles`, with the aft corners of rule D
    (`aft_corners`; the trailing-edge nodes when `nu[0] <= 0`), as `march_wake` makes it."""
    moved = lay.geometry(angles)
    if nu[0] > 0.0:
        aft = aft_corners(moved, lay.te_ring, nu, settings.dt_s, settings.te_fraction,
                          np.zeros_like(moved.te_nodes))
    else:
        aft = moved.te_nodes.copy()
    return with_aft(lay, moved, aft)


@dataclass(frozen=True, eq=False)
class FormValues:
    """The values of a patch form at one geometry, in fp64 (`form_values`). S strips, P
    triangles, W weighted segments of the form.

    - `lead` (S, 2, 3); `corners` (P, 4, 3); `weights` (W,).
    - `flipped`: True when a gap of a line has not the sign of the build (by more than
      `junction.SAME_POINT_M`).
    """

    lead: NDArray[np.float64]
    corners: NDArray[np.float64]
    weights: NDArray[np.float64]
    flipped: bool


def form_values(lay: Layout, tables: PatchTables, geometry: Geometry) -> FormValues:
    """The rule of the device kernels of `junction` in fp64 on the host: the values of the
    patch form `tables` at `geometry` (with the aft corners of the step). The oracle of the
    claim of decision 7 (the form holds each patch of `junction_wake`) and of the reference
    positions of the form triangles."""
    te_ring = lay.te_ring
    aft = geometry.corners[te_ring][:, [3, 2]]
    lines = len(tables.line_sign)
    common = np.zeros((lines, 3))
    direction = np.zeros((lines, 3))
    flipped = False
    for line in range(lines):
        strip_a, side_a, strip_b, side_b = (int(v) for v in tables.line_sides[line])
        sign = int(tables.line_sign[line])
        t = geometry.te_nodes[strip_b, side_b] - geometry.corners[te_ring[strip_b], side_b]
        t /= np.linalg.norm(t)
        gap = float((aft[strip_a, side_a] - aft[strip_b, side_b]) @ t)
        if sign == 0:
            flipped |= abs(gap) > SAME_POINT_M
        else:
            flipped |= sign * gap < -SAME_POINT_M
        far_a = gap > 0.0 or (gap == 0.0 and sign > 0)
        common[line] = aft[strip_a, side_a] if far_a else aft[strip_b, side_b]
        direction[line] = t
    lead = aft.copy()
    code = tables.lead_line
    lead[code >= 0] = common[code[code >= 0]]

    corners = np.zeros((len(tables.tri_strip), 4, 3))
    for p, (line, strip, side, apex_code) in enumerate(zip(
            tables.tri_line, tables.tri_strip, tables.tri_side, tables.tri_apex, strict=True)):
        own = aft[strip, side]
        t = direction[line]
        apex = aft[strip, 1 - side] if apex_code < 0 else common[apex_code]
        path = []
        for code in tables.tri_path[p]:
            if code == OWN:
                path.append(own)
            elif code == COMMON:
                path.append(common[line])
            else:
                point = geometry.corners[code, tables.line_donor_side[line]]
                path.append(point if (point - own) @ t > 0.0 else own)
        first = (apex, path[0]) if side == 1 else (path[0], apex)
        corners[p] = np.stack((*first, path[1], path[1]))

    weights = np.zeros(len(tables.seg_index))
    for w, (m, strip, side, runs_aft) in enumerate(zip(
            tables.seg_index, tables.seg_strip, tables.seg_side, tables.seg_runs_aft,
            strict=True)):
        start, end = geometry.seg_start[m], geometry.seg_end[m]
        front, along = (start, end - start) if runs_aft else (end, start - end)
        ratio = float((aft[strip, side] - front) @ along) / float(along @ along)
        weights[w] = (1.0 - min(max(ratio, 0.0), 1.0)) * tables.seg_sign[w]
    return FormValues(lead=lead, corners=corners, weights=weights, flipped=flipped)


@dataclass(frozen=True, eq=False)
class PatchRun:
    """The patch of one step on the device (`run_patch`)."""

    dl: DeviceLayout
    inputs: StepInputs
    geometry: StepGeometry
    form: PatchForm
    patch: StepPatch


def run_patch(gpu: Any, name: str, case: StepArrays, *, wake_core: float | None = None
              ) -> PatchRun:
    """The patch of the step of `case` on the device: the geometry phase, then `launch_patch`
    with the form of the craft. `wake_core` (None: that of the settings of `craft`)."""
    lay, settings = layout_and_settings(name)
    factor = settings.wake_core if wake_core is None else wake_core
    dl, inputs, geometry = phase_one(gpu, name, case.nu, case.angles, case.last_angles,
                                     case.time_s, case.first)
    form = patch_form(lay, gpu)
    patch = step_patch(dl, form, gpu)
    launch_patch(dl, form, geometry, factor, patch, gpu)
    return PatchRun(dl, inputs, geometry, form, patch)


# The solve (task 5).

HARSH_STEPS = 160
"""The steps of `harsh_run`."""


def harsh_surge(n: int) -> float:
    """The surge (m/s) of step n of `harsh_run`: a rest (steps 0 to 3), a ramp to 10 m/s in 40
    steps, a ramp down to 6 m/s, a stop (steps 90 to 95, a jump), a jump back to 6 m/s, then
    6 m/s x (1 + 0.3 sin(2 pi 0.7 (n - 100) 0.02 s))."""
    if n < 4:
        return 0.0
    if n < 44:
        return 10.0 * (n - 4) / 40.0
    if n < 90:
        return 10.0 - 4.0 * (n - 44) / 46.0
    if n < 96:
        return 0.0
    if n < 100:
        return 6.0
    return 6.0 * (1.0 + 0.3 * np.sin(2.0 * np.pi * 0.7 * (n - 100) * 0.005 * 4))


def step_matrix(lay: Layout, settings: FlowSettings, state: FlowState,
                angles: Mapping[Signal, float], nu: NDArray[np.float64]) -> NDArray[np.float64]:
    """The reference matrix (R, R) of the next step of `state` at `angles` and `nu`:
    `assemble` with `add_patch` on the geometry and the wake of `march_wake` (`state` does not
    change)."""
    phase = march_wake(lay, settings, state, lay.geometry(angles), nu)
    geometry = phase.geometry
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    add_patch(matrix, geometry, lay.te_ring, phase.wake, point_part=lay.ring_part)
    return matrix


def rest_matrix(lay: Layout, settings: FlowSettings, speed_ms: float) -> NDArray[np.float64]:
    """The reference matrix of the first step at zero joint angles for `nu = (speed_ms, 0, 0,
    0, 0, 0)`: the matrix of `solve.group_inverse`."""
    return step_matrix(lay, settings, FlowState.start(lay), {},
                       np.array([speed_ms, 0.0, 0.0, 0.0, 0.0, 0.0]))


@dataclass(frozen=True, eq=False)
class HarshSystem:
    """The linear system of one step of `harsh_run`, in fp64: `surge` (m/s), `matrix` (R, R)
    with the patch, `right` (R,) = `matrix @ gamma`, `gamma` (R,): the circulation of
    `step.step`."""

    surge: float
    matrix: NDArray[np.float64]
    right: NDArray[np.float64]
    gamma: NDArray[np.float64]


@functools.cache
def harsh_run(name: str) -> tuple[HarshSystem, ...]:
    """The systems of the `HARSH_STEPS` steps of the "harsh run" of the craft `name` (design
    19.27, measurements; the function `dump` of `warp-recon/trajectory.py`, with the settings
    of `craft`): the surge of `harsh_surge`, sway 0.5 sin(2 pi 1.3 t), heave 0.3 sin(2 pi 2.1 t
    + 0.4), pitch rate 0.1 sin(2 pi 1.1 t), yaw rate 0.2 sin(2 pi 0.9 t), each joint 5 degrees
    sin(2 pi t + 0.7 k), no flap angle. The right side is `matrix @ gamma` (as the script; the
    reference right side to the round-off of fp64)."""
    _, _, lay, settings = craft(name)
    state = FlowState.start(lay)
    found: list[HarshSystem] = []
    for n in range(HARSH_STEPS):
        t = n * settings.dt_s
        surge = harsh_surge(n)
        nu = np.array([surge, 0.5 * np.sin(2.0 * np.pi * 1.3 * t),
                       0.3 * np.sin(2.0 * np.pi * 2.1 * t + 0.4), 0.0,
                       0.1 * np.sin(2.0 * np.pi * 1.1 * t), 0.2 * np.sin(2.0 * np.pi * 0.9 * t)])
        angles: dict[Signal, float] = {
            signal: float(np.deg2rad(5.0) * np.sin(2.0 * np.pi * t + 0.7 * k))
            for k, signal in enumerate(lay.joint_signals)
        }
        before = state.copy()
        output = step(lay, settings, state, StepInput(nu, angles))
        assert isinstance(output, StepOutput), output
        matrix = step_matrix(lay, settings, before, angles, nu)
        gamma = np.array(output.gamma)  # a copy: `output.gamma` can be an array of the state
        found.append(HarshSystem(surge=surge, matrix=matrix, right=matrix @ gamma, gamma=gamma))
    return tuple(found)


# The loads (task 6).

@dataclass(frozen=True, eq=False)
class LoadsRun:
    """The loads of one step on the device (`run_loads`): the wake run of the step (with the
    device patch) and the loads."""

    run: WakeRun
    loads: StepLoads


def run_loads(gpu: Any, name: str, case: StepArrays, *, settings: FlowSettings | None = None,
              gamma_rate: NDArray[np.float64] | None = None) -> LoadsRun:
    """The loads of the step of `case` on the device: the geometry, the patch and the wake of
    the step on the device (`run_wake` with the device patch), then `launch_loads` with the
    reference circulation `case.gamma` and the rate `gamma_rate` (None: `case.gamma_rate`),
    cast to fp32. `settings` (None: those of `craft`) give the wake core, the junction core
    (`wake_core`, as `step.step`) and the density."""
    _, _, _, base = craft(name)
    settings = base if settings is None else settings
    run = run_wake(gpu, name, case, settings=settings, patch=True)
    assert run.form is not None and run.patch is not None
    out = step_loads(run.dl, run.form, gpu)
    rate = case.gamma_rate if gamma_rate is None else gamma_rate
    launch_loads(run.dl, run.form, run.geometry, run.wake, run.segments, run.patch,
                 floats(case.gamma, gpu), floats(rate, gpu), settings.density_kgm3,
                 settings.wake_core, out, gpu)
    return LoadsRun(run, out)


def reference_loads(name: str, case: StepArrays, *, wake_core: float | None = None,
                    gamma_rate: NDArray[np.float64] | None = None
                    ) -> tuple[NDArray[np.float64], Loads]:
    """`(velocity at the segment middles (M, 3), Loads)` of the reference for the step of
    `case`, with the circulation `case.gamma` and the rate `gamma_rate` (None:
    `case.gamma_rate`). `wake_core` (None: that of `craft`): 0 gives the wake, the patch and the
    bound rings with no core (`StepWake` with no radii, `junction_core` 0); else the wake of the
    step as `march_wake` made it with the core of `craft`."""
    _, _, lay, settings = craft(name)
    factor = settings.wake_core if wake_core is None else wake_core
    wake = case.phase.wake
    if factor == 0.0:
        wake = StepWake(wake.corners, junction=wake.junction)
    else:
        assert factor == settings.wake_core, "the reference states have the core of craft()"
    geometry = case.phase.geometry
    wake_gamma = case.phase.row_gamma.reshape(-1)
    rate = case.gamma_rate if gamma_rate is None else gamma_rate
    velocity = case.middle_onset + _induced(lay, geometry, case.middle, case.gamma, wake,
                                            wake_gamma, factor)
    if wake.junction is not None and wake.patched:
        velocity += _from_patch(lay, case.middle, case.gamma, wake.junction, wake)
    velocity -= case.middle_velocity
    found = loads(lay, geometry, case.gamma, rate, case.middle_onset, wake, wake_gamma,
                  settings.density_kgm3, middle_velocity=case.middle_velocity,
                  junction_core=factor)
    return velocity, found
