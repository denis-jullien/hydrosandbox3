"""The time march of the reference solver: a loop over `step.step` (design 19.25, decision 6).

The phases of one step, the wake, the wake core and the junction core are in the docstring of
`step.py`. `march` runs the N steps of a `MarchInput` from a `FlowState` (a new state when none
is given) and writes that state. A march of N steps and a march of N1 steps followed by a march
of N - N1 steps from the returned state give the same arrays, bit for bit.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.handles import Signal
from hydrosandbox.solver.drag_tables import StripDrag
from hydrosandbox.solver.layout import Geometry, Layout, read_only
from hydrosandbox.solver.reference.cut import FOIL_CUTS_SURFACE, SHALLOW_PART, STRUT_CUTS_SURFACE
from hydrosandbox.solver.reference.drag import strip_drag_moments
from hydrosandbox.solver.reference.loads import strip_moments
from hydrosandbox.solver.reference.step import (
    NO_FORWARD_MOTION,
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    step,
)
from hydrosandbox.solver.reference.waves import line_kind, run_line
from hydrosandbox.solver.sea_step import SeaStep
from hydrosandbox.solver.surface import PRECONDITIONER_LINE, WAKE_ON_PLANE, Pose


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
    - `health`: one line for each event, in step order.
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
    health: tuple[str, ...]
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


_NAMED_LINES = (SHALLOW_PART, FOIL_CUTS_SURFACE, STRUT_CUTS_SURFACE)
"""The lines of the cut with part names (`reference.cut`): the kind of such a line in a run is
its whole text, so a step with other names starts another run."""

_PLANE_HEAD, _, _PLANE_TAIL = WAKE_ON_PLANE.partition("{count}")


def _run_kind(text: str) -> tuple[str, str, int | None] | None:
    """The family (`"wave"`, `"cut"`, `"plane"` or `"line"`), the kind and the count of a line
    that `health_lines` groups into runs, or None for another text. The wave part (`"wave"`):
    `waves.line_kind`. A line of the cut with names (`"cut"`, `_NAMED_LINES`): its whole text,
    no count. `WAKE_ON_PLANE` (`"plane"`): the text after the count, and the count.
    `PRECONDITIONER_LINE` (`"line"`, Warp only): its text, no count."""
    wave = line_kind(text)
    if wave is not None:
        return "wave", wave[0], wave[1]
    for template in _NAMED_LINES:
        head, _, tail = template.partition("{names}")
        if len(text) > len(head) + len(tail) and text.startswith(head) and text.endswith(tail):
            return "cut", text, None
    if text.startswith(_PLANE_HEAD) and text.endswith(_PLANE_TAIL):
        count = text[len(_PLANE_HEAD): len(text) - len(_PLANE_TAIL)]
        if count.isdigit():
            return "plane", _PLANE_TAIL, int(count)
    if text == PRECONDITIONER_LINE:
        return "line", text, None
    return None


@dataclass
class _Run:
    """A run of consecutive steps with a line of one family and kind (`_run_kind`): the first
    and the last step, the family, the kind and the largest count of one step."""

    first: int
    last: int
    family: str
    kind: str
    count: int | None

    def line(self) -> str:
        steps = self.last - self.first + 1
        if self.family == "wave":
            text = run_line(self.kind, self.count, steps)
        elif self.family == "plane":
            text = f"{_PLANE_HEAD}{'' if steps == 1 else 'up to '}{self.count}{self.kind}"
        else:
            text = self.kind
        return f"{steps_text(self.first, self.last)}: {text}"


def health_lines(health: Sequence[tuple[int, str]]) -> tuple[str, ...]:
    """The health lines of a march from the `(step, text)` pairs in step order (both engines:
    `solver.device.step.DeviceEngine.march` uses this function too). Consecutive steps with the text
    `NO_FORWARD_MOTION` (with no other line between them) give one line: `"steps <first> to
    <last>: ..."`. Consecutive steps with a line of the same kind give one line in the same form,
    at the place of its first step (`_run_kind`): a line of the wave part (the depth floor, the
    clamped reads, the low speed: `waves.line_kind`, with the largest count of one step,
    `waves.run_line`), a line of the cut with part names (`SHALLOW_PART`, `FOIL_CUTS_SURFACE`,
    `STRUT_CUTS_SURFACE`: the same names), `PRECONDITIONER_LINE` (the Warp march) and
    `WAKE_ON_PLANE` (with `"up to <count>"`, the largest count of one step, for a run of more
    than one step). Such a line does not stop a
    run of `NO_FORWARD_MOTION`. Another text gives `"step <n>: <text>"`. The largest count of
    one step has no source (fix round 1 of task 10); the cost if wrong: the line shows the worst
    single step, not the sum over the run."""
    lines: list[str | _Run] = []
    run: list[int] = []
    runs: dict[tuple[str, str], _Run] = {}

    def close() -> None:
        if run:
            lines.append(f"{steps_text(run[0], run[-1])}: {NO_FORWARD_MOTION}")
            run.clear()

    for number, text in health:
        grouped = _run_kind(text)
        if grouped is not None:
            if run and number > run[-1] + 1:
                close()                                    # the run stopped before this step
            family, kind, count = grouped
            open_run = runs.get((family, kind))
            if open_run is not None and number == open_run.last + 1:
                open_run.last = number
                if count is not None and open_run.count is not None:
                    open_run.count = max(open_run.count, count)
            else:
                runs[(family, kind)] = _Run(number, number, family, kind, count)
                lines.append(runs[(family, kind)])
            continue
        if text == NO_FORWARD_MOTION and (not run or number == run[-1] + 1):
            run.append(number)
            continue
        close()
        if text == NO_FORWARD_MOTION:
            run.append(number)
        else:
            lines.append(f"step {number}: {text}")
    close()
    return tuple(item.line() if isinstance(item, _Run) else item for item in lines)


def step_runs(keys: Sequence[object]) -> tuple[tuple[int, int], ...]:
    """The runs of consecutive steps with equal keys (`keys[n]` of the step `n`), in step order:
    `(first, last)` for each run, the step number from 0. A health line names a run with
    `steps_text` (`validity.march_lines`, `sea_report.points_above_sea`)."""
    runs: list[tuple[int, int]] = []
    first = 0
    for number in range(1, len(keys) + 1):
        if number < len(keys) and keys[number] == keys[first]:
            continue
        runs.append((first, number - 1))
        first = number
    return tuple(runs)


def steps_text(first: int, last: int) -> str:
    """The steps of a run in a health line: `"step <first>"` for one step, else `"steps <first>
    to <last>"` (`health_lines`, `validity.march_lines`, `sea_report.points_above_sea`)."""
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

    The health texts of each step get the step number of the state (`steps_done` before the
    step): `"step <n>: <text>"`. Consecutive steps with no forward motion give one line `"steps
    <first> to <last>: no forward motion, no wake shed"`; the lines of the wave part, of the cut
    and of the plane are grouped into runs in the same form (`health_lines`); the lines of each
    march are made from its own steps. A step with a fault (`step.StepFault`): the march stops,
    returns the steps before it, and `health` gets the texts of that step, the fault text last
    (`"step <n>: fault, ..."`). The state is then the state after the last step done.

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
    health: list[tuple[int, str]] = []
    geometry = layout.geometry()
    patch_corners = np.zeros((0, 4, 3))
    patch_gamma = np.zeros(0)

    for n, angles in enumerate(inputs.angles):
        number = state.steps_done
        pose = None if inputs.poses is None else inputs.poses[n]
        sea = None if inputs.seas is None else inputs.seas[n]
        out = step(layout, settings, state, StepInput(nu_all[n], angles, inputs.gust, pose, sea))
        health.extend((number, text) for text in out.health)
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
        health=health_lines(health),
        state=state,
        drag=drag,
        strip_moment_nm=read_only(np.reshape(moments, (done, strips, 3)), np.float64),
        strip_drag_moment_nm=drag_moment,
        lift_incidence=read_only(np.reshape(incidences, (done, strips)), np.float64),
    )
