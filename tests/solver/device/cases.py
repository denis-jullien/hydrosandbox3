# tests/solver/device/cases.py
"""The craft and the reference states of the device tests (the data model of plan
2026-11-24-stage2b-warp-engine).

`craft(name)` gives `(vessel, mesh, layout, settings)` for each name of `CRAFT`: the reference
boat with the default plan, the saved MiniPOC, and the five T shapes of the proof probe of
design 19.25 at 32/16 strips x 4 chordwise rings.

`reference_states(name)` marches the fp64 reference to two states and gives, for each, every
intermediate array of the step that follows (`StepArrays`). Each array comes from the reference
functions on a copy of the state before the step, in the order of `step.step`. The test
`test_the_reference_arrays_are_those_of_the_step` makes sure that they give the `gamma` and the
loads of `step.step` bit for bit. The results are kept for the test session.

State "manoeuvre": 40 steps of the motion law of `motion`, and the step that follows at its
time. State "stop": the same run with `nu[0] = 0` in the last 3 steps of the 40 and in the step
that follows.
"""

from __future__ import annotations

import functools
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from helpers import tee
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.handles import Signal
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.sim.simulator import default_wake_length_m
from hydrosandbox.solver.device.arrays import device_layout
from hydrosandbox.solver.device.geometry import (
    StepGeometry,
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.layout import Geometry, Layout, layout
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
)

ROOT = Path(__file__).resolve().parents[3]
"""The root of the repository (this file is `tests/solver/device/cases.py`)."""

CRAFT = ("boat", "minipoc", "t_equal", "t_ahead_flat", "t_ahead_4412", "t_behind_flat",
         "t_behind_4412")
STATES = ("manoeuvre", "stop")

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
def craft(name: str) -> tuple[hs.Vessel[Any], Mesh, Layout, FlowSettings]:
    """`(vessel, mesh, layout, settings)` of the craft `name` (one of `CRAFT`). The settings:
    `dt_s` of the mesh plan, `te_fraction` 0.2, the default wake length of the simulator, the
    density of sea water, `wake_core` 1."""
    if name == "boat":
        vessel = hs.reference_boat()
        plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                      speed_range_ms=(4.0, 10.0))
        mesh = hs.mesh(vessel, plan)
    elif name == "minipoc":
        project = hs.Project.load(ROOT / "vessels" / "minipoc" / "project")
        vessel = project.vessel
        mesh = hs.mesh(vessel, project.plan, import_report=project.import_report)
    elif name in TEE_SHAPES:
        vessel, mesh = tee(0.0, foil_strips=32, strut_strips=16, chordwise=4, **TEE_SHAPES[name])
    else:
        raise KeyError(f"no craft {name!r}; give one of {CRAFT}")
    lay = layout(vessel, mesh)
    settings = FlowSettings(dt_s=mesh.plan.dt_s, te_fraction=0.2,
                            wake_length_m=default_wake_length_m(lay), density_kgm3=1025.0,
                            wake_core=1.0)
    return vessel, mesh, lay, settings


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
        aft = aft_corners(moved, te_ring, nu, dt_s, settings.te_fraction)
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


@functools.cache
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


def run_geometry(gpu: Any, name: str, case: StepArrays, *, first: bool | None = None
                 ) -> StepGeometry:
    """The geometry phase of the step of `case` on the device (`write_inputs` and
    `launch_geometry`). `first`: the first-step flag (None: that of `case`)."""
    _, _, lay, settings = craft(name)
    dl = device_layout(lay, gpu)
    inputs = step_inputs(dl, gpu)
    flag = case.first if first is None else first
    write_inputs(inputs, lay, case.nu, case.angles, case.last_angles, settings, case.time_s, flag)
    out = step_geometry(dl, gpu)
    launch_geometry(dl, inputs, out, gpu)
    return out
