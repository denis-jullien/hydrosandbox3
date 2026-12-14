"""The time march of the reference solver: a loop over `step.step` (design 19.25, decision 6).

The phases of one step, the wake, the wake core and the junction core are in the docstring of
`step.py`. `march` runs the N steps of a `MarchInput` from a `FlowState` (a new state when none
is given) and writes that state. A march of N steps and a march of N1 steps followed by a march
of N - N1 steps from the returned state give the same arrays, bit for bit.

The health of a march is the health lines of each step that was made (and of the step with a
fault), each a step line with the step of the state before the step (`health.at_step`). The
march does not group them: `health.grouped` and `health.texts` do (design 19.46).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, at_step
from hydrosandbox.solver.drag_tables import StripDrag
from hydrosandbox.solver.layout import Geometry, Layout, read_only
from hydrosandbox.solver.reference.drag import strip_drag_moments
from hydrosandbox.solver.reference.loads import strip_moments
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    step,
)
from hydrosandbox.solver.sea_step import SeaStep
from hydrosandbox.solver.surface import Pose


@dataclass(frozen=True, eq=False)
class MarchInput:
    """Arrays over the N steps of a run, made by the simulator from a case.

    - `nu` (N, 6): the body velocities u, v, w (m/s) and p, q, r (rad/s) at each step.
    - `angles` (N,): the joint and flap angles (rad) at each step; a missing angle is 0.
    - `gust`: `gust(points_body (P, 3), time_s) -> (P, 3)`, the velocity of the water in body
      axes, or None.
    - `poses` (N,): the pose of the plane at the start of each step (`solver.surface.Pose`,
      `step.StepInput.pose`), or None. Needed when `FlowSettings.free_surface` is not
      `"none"`. With no sea it is the pose against calm water, and with `"none"` it is not
      read. With a sea a pose that is given must be the plane of the sea step of its step, for
      each `free_surface` value (also `"none"`; else `step.step` raises `ValueError`).
    - `seas` (N,): the sea of each step (`sea_step.SeaStep`, `step.StepInput.sea`), or None.
      Not with a gust.
    """

    nu: NDArray[np.float64]
    angles: tuple[Mapping[Signal, float], ...]
    gust: Callable[[NDArray[np.float64], float], NDArray[np.float64]] | None
    poses: tuple[Pose, ...] | None = None
    seas: tuple[SeaStep, ...] | None = None


@dataclass(frozen=True, eq=False)
class MarchOutput:
    """The result of `march`: K <= N steps done in this call, R rings, S strips, W wake rings.

    - `time_s` (K,): `n * dt_s`, n the step number of the state (`FlowState.steps_done` before
      the step).
    - `gamma` (K, R), m^2/s. `part_wrench` (K, parts, 6), N and N m about the body origin.
      `strip_force_n` (K, S, 3).
    - `wake_corners` (W, 4, 3), `wake_gamma` (W,): the wake of the state after the march, by
      row, the newest row first; in a row, one ring for each strip. With `free_wake_m` not
      None, the rows are after the free move of the last step (phase `wake_free`), not the
      rows that the solve of that step used.
    - `patch_corners` (P, 4, 3), `patch_gamma` (P,): the patch triangles of the junctions at the
      last step done in this call (`JunctionWake.patch_corners`, design 19.23 rule E) and their
      circulation, that of the trailing-edge ring of their strip at that step. Empty with no
      patch or no step.
    - `geometry`: the geometry of the last step done in this call, with the aft corners of the
      trailing-edge rings of the march. If no step was done: `Layout.geometry()` at zero angles.
    - `health_lines`: the health lines of each step done in this call and of a step with a
      fault, in step order, each with its step (`FlowState.steps_done` before the step). Not
      grouped.
    - `state`: the state after the march, the state that `march` got when it got one.
    - `drag`: with `FlowSettings.tables`, the section drag of the K steps (`StepOutput.drag`),
      each array with the axis of the steps first; else None.
    - `strip_moment_nm` (K, S, 3), N m: the moment of the lattice loads of each strip about the
      body origin (`loads.strip_moments` of each step). `strip_drag_moment_nm` (K, S, 3): the
      moment of the section drag of each strip (`drag.strip_drag_moments`) with
      `FlowSettings.tables`, else None. The loads of an element (design 6.4) read them.
    - `lift_incidence` (K, S), rad: the summed corrections of part B of the lift corrections
      that the last solve of each step used (`StepOutput.lift_incidence`); zeros with no part
      B. `sim.validity.DragCheck` reads it for the stall line of part B.

    The arrays are read-only.
    """

    time_s: NDArray[np.float64]
    gamma: NDArray[np.float64]
    part_wrench: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    wake_corners: NDArray[np.float64]
    wake_gamma: NDArray[np.float64]
    patch_corners: NDArray[np.float64]
    patch_gamma: NDArray[np.float64]
    geometry: Geometry
    health_lines: tuple[HealthLine, ...]
    state: FlowState
    drag: StripDrag | None
    strip_moment_nm: NDArray[np.float64]
    strip_drag_moment_nm: NDArray[np.float64] | None
    lift_incidence: NDArray[np.float64]


def _checked(inputs: MarchInput, site: str) -> NDArray[np.float64]:
    """`inputs.nu` as an (N, 6) array, after the checks of the inputs of `march`."""
    owner = "march"
    nu = np.asarray(inputs.nu, dtype=np.float64)
    if nu.ndim != 2 or nu.shape[1] != 6:
        raise refused(owner, f"nu has the shape {nu.shape}, give (N, 6)", site, field="nu",
                      value=list(nu.shape))
    if len(inputs.angles) != len(nu):
        raise refused(
            owner,
            f"angles has {len(inputs.angles)} steps and nu has {len(nu)}: give one mapping of "
            "angles for each step",
            site,
            field="angles",
            value=len(inputs.angles),
            steps=len(nu),
        )
    if inputs.poses is not None and len(inputs.poses) != len(nu):
        raise refused(
            owner,
            f"poses has {len(inputs.poses)} steps and nu has {len(nu)}: give one pose for each "
            "step, or None",
            site,
            field="poses",
            value=len(inputs.poses),
            steps=len(nu),
        )
    if inputs.seas is not None and len(inputs.seas) != len(nu):
        raise refused(
            owner,
            f"seas has {len(inputs.seas)} steps and nu has {len(nu)}: give one sea step for each "
            "step, or None",
            site,
            field="seas",
            value=len(inputs.seas),
            steps=len(nu),
        )
    return nu


def step_runs(keys: Sequence[object]) -> tuple[tuple[int, int], ...]:
    """The runs of consecutive steps with equal keys (`keys[n]` of the step `n`), in step order:
    `(first, last)` for each run, the step number from 0. A health line of the host names a run
    with `steps_text` (`validity.march_lines`); `sea_report.points_above_sea` counts the runs."""
    runs: list[tuple[int, int]] = []
    first = 0
    for number in range(1, len(keys) + 1):
        if number < len(keys) and keys[number] == keys[first]:
            continue
        runs.append((first, number - 1))
        first = number
    return tuple(runs)


def steps_text(first: int, last: int) -> str:
    """The steps of a run in a health line of the host: `"step <first>"` for one step, else
    `"steps <first> to <last>"` (`validity.march_lines`)."""
    return f"step {first}" if first == last else f"steps {first} to {last}"


def march(
    layout: Layout,
    inputs: MarchInput,
    settings: FlowSettings,
    *,
    state: FlowState | None = None,
) -> MarchOutput:
    """March the N steps of `inputs` with `settings` (`step.step` at each step), from `state`
    (None: `FlowState.start(layout)`). `march` writes the state and returns it in
    `MarchOutput.state`.

    The health lines of each step get the step of the state (`steps_done` before the step,
    `health.at_step`); the lines of each march are those of its own steps, not grouped. A step
    with a fault (`step.StepFault`): the march stops, returns the steps before it, and
    `health_lines` gets the lines of that step, with its line of a fault kind. The state is then
    the state after the last step done.

    A given `state` must come from `layout` (not checked). The state does not keep the settings:
    the time of a step is `steps_done * settings.dt_s`, so a march with another `dt_s` than the
    steps before it gives times that are not the time that went by. A change of `wake_core`
    makes the stored inverse again; a change of `te_fraction` or `dt_s` does so through the
    aft-corner offsets (`FlowState`).

    Step n gets the sea `inputs.seas[n]` when `seas` is not None.

    Refused (`InvalidDefinition`, owner `march`): `nu` that is not (N, 6), `angles`, `poses` or
    `seas` with a length other than N. The settings are checked by `FlowSettings`.
    """
    nu_all = _checked(inputs, caller_site())
    if state is None:
        state = FlowState.start(layout)

    times: list[float] = []
    gammas: list[NDArray[np.float64]] = []
    wrenches: list[NDArray[np.float64]] = []
    strip_forces: list[NDArray[np.float64]] = []
    moments: list[NDArray[np.float64]] = []
    drags: list[StripDrag] = []
    drag_moments: list[NDArray[np.float64]] = []
    incidences: list[NDArray[np.float64]] = []
    health: list[HealthLine] = []
    geometry = layout.geometry()
    patch_corners = np.zeros((0, 4, 3))
    patch_gamma = np.zeros(0)

    for n, angles in enumerate(inputs.angles):
        number = int(state.steps_done)
        pose = None if inputs.poses is None else inputs.poses[n]
        sea = None if inputs.seas is None else inputs.seas[n]
        out = step(layout, settings, state, StepInput(nu_all[n], angles, inputs.gust, pose, sea))
        health.extend(at_step(out.health_lines, number))
        if isinstance(out, StepFault):
            break
        times.append(out.time_s)
        gammas.append(out.gamma)
        wrenches.append(np.asarray(out.loads.part_wrench))
        strip_forces.append(np.asarray(out.loads.strip_force_n))
        moments.append(strip_moments(layout, out.geometry, out.loads))
        incidences.append(state.lift_incidence)
        if out.drag is not None:
            drags.append(out.drag)
            drag_moments.append(strip_drag_moments(out.geometry, out.drag))
        geometry = out.geometry
        junction = out.wake.junction       # a march step always gives one
        patch_corners = np.zeros((0, 4, 3)) if junction is None else junction.patch_corners
        patch_gamma = out.patch_gamma

    done = len(times)
    rings, parts = len(layout.ring_part), len(layout.part_names)
    strips = len(layout.te_ring)
    drag = drag_moment = None
    if settings.tables is not None:
        drag_moment = read_only(np.reshape(drag_moments, (done, strips, 3)), np.float64)
        drag = StripDrag(
            strip_drag_n=read_only(np.reshape([d.strip_drag_n for d in drags], (done, strips, 3)),
                                   np.float64),
            part_wrench=read_only(np.reshape([d.part_wrench for d in drags], (done, parts, 6)),
                                  np.float64),
            strip_cl=read_only(np.reshape([d.strip_cl for d in drags], (done, strips)),
                               np.float64),
            strip_speed_ms=read_only(
                np.reshape([d.strip_speed_ms for d in drags], (done, strips)), np.float64
            ),
        )
    return MarchOutput(
        time_s=read_only(times, np.float64),
        gamma=read_only(np.reshape(gammas, (done, rings)), np.float64),
        part_wrench=read_only(np.reshape(wrenches, (done, parts, 6)), np.float64),
        strip_force_n=read_only(np.reshape(strip_forces, (done, strips, 3)), np.float64),
        wake_corners=read_only(state.wake_rows.reshape(-1, 4, 3), np.float64),
        wake_gamma=read_only(state.wake_row_gamma.reshape(-1), np.float64),
        patch_corners=read_only(patch_corners, np.float64),
        patch_gamma=read_only(patch_gamma, np.float64),
        geometry=geometry,
        health_lines=tuple(health),
        state=state,
        drag=drag,
        strip_moment_nm=read_only(np.reshape(moments, (done, strips, 3)), np.float64),
        strip_drag_moment_nm=drag_moment,
        lift_incidence=read_only(np.reshape(incidences, (done, strips)), np.float64),
    )
