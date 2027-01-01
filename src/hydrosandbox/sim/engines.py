"""The two engines of the simulator (design 19.27, decision 1). Internal: `hs.build` makes one.

Each engine has the same two methods, `captive(nu, angles, *, pose)` and `prescribed(nu, angles,
gust, shift, *, poses, seas)`, and gives the same record, `EngineRun`: the host arrays from which
`Simulator` makes a `Result`. So the code that makes a `Result` is the same for the two engines.

Each engine also has the methods of the engine seam (design 19.32): `new_state()`,
`step(state, nu, angles, water)` and `copy_state(state)`. A step gives `EngineStep`. The state is
an object of the engine (a `FlowState` or a `DeviceState`); the caller does not look inside it.
`water` is the water of the step (`sim.water.Water`, design 19.45): `Calm(plane)`, a
`GustStep` (a gust and the body origin in the water axes at the step) or a `SeaStep`. It has no
default: "no plane" is `Calm(None)`. A value of another type gives `TypeError` before the engine
writes or launches. The protocol `Engine` is the type of the seam: the ten methods that `sim`
needs of an engine. A step can also be made in two halves (lever H1 of design
2026-12-07-step-time): `start(state, nu, angles, water)` gives a `PendingStep`, and
`finish(pending)` gives its `EngineStep`.
`step` is `finish(start(...))`. Between the two halves the caller can do host work that does not
use the flow output (`advance` does), while the GPU engine runs its graph. One step at a time is
pending on an engine: `start` while a step is pending, and `finish` of a step that is not
pending, raise `RuntimeError`. While a step is pending, call no other method of the engine.
`host_state(state)` gives a state as host arrays and a plain record, and
`state_from_host(arrays, record)` makes a new state with the same bits (a kept trim,
`sim.kept`). They run only when a trim is kept, read or adopted: a step does not call them.

- `ReferenceEngine` (`"reference"`): the fp64 NumPy reference on the host, the test oracle:
  `simulator.captive_solve` and `reference.march.march`. Its methods also take the pose against
  calm water (`solver.surface.Pose`, free-surface design 5.1): `captive(..., pose=)`,
  `prescribed(..., poses=, seas=)` (one for each step). `poses` and `seas` are required (None:
  no plane, no sea); `start` and `step` take the plane inside the water (`Calm(None)`: no
  plane). With `Solve.free_surface` not `"none"` the pose is needed (None raises `ValueError`, a
  fault of the code); with `"none"` and calm water it is not read. With a sea step the pose is
  the plane of the sea step, for each `free_surface` value; with `"none"` the solver only
  compares it with the plane of the sea step: no value of the flow reads it.
  With `"wave"` it has the wave part (`reference.waves`, stage 5 plan task 10). The
  `WarpEngine` takes the same arguments and has
  the image and the cut at the plane too (`solver.device.surface`, stage 5 plan tasks 4 and 5);
  its steps give the strip fractions of the cut (`EngineStep.strip_wet`), and with `"wave"` the
  wave part (stage 5 plan task 11), with the start state of plan ruling P7 in `prescribed`.
- `WarpEngine` (`"warp"`): the GPU engine (`hydrosandbox.solver.device.step.DeviceEngine`) in
  fp32 on a CUDA device. It imports the device package inside its functions, so `import
  hydrosandbox` and the engine `"reference"` do not import Warp (decision 2). Its build solves
  one test case on the two engines (decision 14, `fp32_test`).

`simulator` imports this module inside `Simulator.__init__`: this module uses the reference
solve of a captive case of `simulator`.

Each engine has the text `platform` (`platform_of`): what its bits depend on beside the code,
as far as the text holds it. The engine makes it one time. A trim, a linear model, a state, a
command and a result hold it in `made_by["platform"]`; it is not in an id (design 6.6).
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any, NamedTuple, Protocol

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.case.cases import SineGust
from hydrosandbox.errors import InvalidDefinition, UnknownKeys
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind, build_notes, of_start_state
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sim.simulator import (
    FP32_DIFFERS_KIND,
    FP32_LINE,
    STRAIGHT_WAKE_SPANS,
    captive_solve,
)
from hydrosandbox.sim.water import Water, solver_arguments
from hydrosandbox.solver.drag_tables import StripDrag, StripTables
from hydrosandbox.solver.layout import Layout, read_only
from hydrosandbox.solver.lift_tables import COUPLING_BAND, StripLift, StripStall, coupling_line
from hydrosandbox.solver.load_slopes import SlopeFlow
from hydrosandbox.solver.pod_flow import PodFlow
from hydrosandbox.solver.reference.cut import cut_lines
from hydrosandbox.solver.reference.drag import strip_drag_moments
from hydrosandbox.solver.reference.loads import strip_moments
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    not_a_number_line,
    step,
)
from hydrosandbox.solver.reference.waves import WaveSetup
from hydrosandbox.solver.sea_step import SEA_ROWS, SeaStep
from hydrosandbox.solver.surface import Pose, pose_of
from hydrosandbox.solver.ventilation import AirInput


def platform_of(engine: str, device: str | None = None) -> str:
    """The platform of the engine `engine`: a text in the key of each kept trim, linear model
    and case result.

    - `"reference"`: `"numpy <version>"`. It does not import Warp. A `device` is refused. The
      text does not hold the count of OpenBLAS threads, and the last bits of a reference solve
      change with that count (measured: 153 to 158 flight values of one craft differ between 1
      and 24 threads). So a kept reference result that is read at another thread count has
      other last bits than a cold run, and `hs.status` says "current". It does not hold the
      build of BLAS and LAPACK or the CPU either.
    - `"warp"`: `"<GPU name>, driver <release>, Warp <version>"` for the CUDA device `device`
      (None: `"cuda:0"`; `solver.device.runtime.platform`). The driver is read one time in a
      process with `nvidia-smi`; with no `nvidia-smi` the text says `"driver unknown"`.

    Another engine name gives `UnknownKeys`."""
    if engine == "reference":
        if device is not None:
            raise InvalidDefinition(
                f'platform_of: the engine "reference" has no device; got device={device!r}',
                data={"engine": engine, "device": device})
        return f"numpy {np.__version__}"
    if engine == "warp":
        from hydrosandbox.solver.device import runtime

        return runtime.platform(device)
    raise UnknownKeys(f'platform_of: the engine {engine!r} is not known; the engines are '
                      '"warp" and "reference"', data={"keys": [repr(engine)]})


SEED_SKIPPED = ("start state: no steady solve of step 1 (plan ruling P7), because the first step "
                "has no finite nonzero onset speed; the march starts from rest")
"""The health line of a march with `free_surface="wave"` whose first step has no onset speed
(`seeds`): the steady solve needs a direction for its straight wake, so the march starts from
rest (circulation 0), as with `"image"`. Final fix wave of stage 5, item 2, option (a) of the
controller. No source: with rotation rates at zero speed, circulation 0 is not the steady state
of the first step. Cost if wrong: the first steps of such a march have a start transient that a
seeded march does not have. A teaching refusal is the other option (Denis)."""
START_STATE_SKIPPED_KIND = Kind("start_state_skipped")
"""The kind of `SEED_SKIPPED`: a run line of the march, not a line of the start state (it has no
flag `start_state`). No subject, no number."""


def seeds(nu: NDArray[np.float64]) -> bool:
    """True when a march with `free_surface="wave"` starts from the steady solve of its first
    step (plan ruling P7): the onset speed `|nu[0, :3]|` of the first step is finite and above 0.
    Else the march starts from rest with the line `SEED_SKIPPED`. The same rule on both
    engines."""
    if not len(nu):
        return False
    speed = float(np.linalg.norm(np.asarray(nu, dtype=np.float64)[0, :3]))
    return math.isfinite(speed) and speed > 0.0

TEST_ANGLE_RAD = math.radians(2.0)
"""The incidence and the leeway of the test solve of a GPU build (`fp32_test`, ruling P22): the
incidence of record item 6 of stage 2a. A test input, not physics."""


@dataclass(frozen=True, eq=False)
class PendingStep:
    """A step that `start` of an engine began and that `finish` of the same engine ends. The
    caller does not look inside. `value`: for the reference engine the `EngineStep` (its
    `start` makes the whole step); for the GPU engine the `DevicePending` of the device."""

    value: Any


def _pending_error(owner: str) -> RuntimeError:
    """The error of a `start` while a step of the engine `owner` is pending."""
    return RuntimeError(
        f"{owner}.start: a step is pending; give it to {owner}.finish before the next start "
        "(one pending step for each engine)")


def _not_pending_error(owner: str) -> RuntimeError:
    """The error of a `finish` of a step that is not pending on the engine `owner`."""
    return RuntimeError(
        f"{owner}.finish: this step is not pending on this engine (no start, a step that "
        "finish gave already, or a step of another engine)")


class EngineStep(NamedTuple):
    """The result of one step of the engine seam.

    - `part_wrench`: (parts, 6), N and N m about the body origin, in body axes. None when the
      step has a fault: the state then keeps its values.
    - `strip_force_n`: (S, 3), N, the strip forces of the step in the order of the lattice. None
      when the step has a fault.
    - `health_lines`: the health lines of the step (`hydrosandbox.health`), as run lines with no
      step: the caller counts its steps and gives them their step (`health.at_step`). A step
      with a fault has a line of a fault kind.
    - `drag`: the section drag of the strips of the step (`StripDrag`, design 19.36) when the
      settings of the engine have section tables (`FlowSettings.tables`), else None. None when
      the step has a fault. `part_wrench` is the wrench of the lattice only.
    - `strip_moment_nm`: (S, 3), N m, the moment about the body origin of the lattice loads of
      each strip (the moment of `strip_force_n`). `strip_drag_moment_nm`: (S, 3), the moment of
      the section drag of each strip, with `drag` only. None when the step has a fault. The loads
      of an element read them (design 6.4).
    - `flap_moment_nm`: (F,), N m, the moment of the lattice loads behind the hinge of each flap
      about its hinge axis, or of all rings of a moving panel about its pivot, positive toward
      a positive flap angle, in the order of
      `Layout.flap_signals` (`reference.loads.flap_moments`; the check value of the lattice).
      None when the step has a fault.
    - `lift_incidence`: (S,), rad, the summed corrections of part B of the lift corrections that
      the last solve of the step used (`sim.validity.DragCheck` reads it with
      `lift="coupled"`). None when the step has a fault, and from an engine that gives none.
    - `lift_stall`: (S,) each, the stall test of part B that the Warp graph makes
      (`StripStall`, ruling R18 of the lift-corrections plan); `DragCheck` takes it in place of
      a host read of the tables. None from the reference engine (it checks on the host), with
      no part B and when the step has a fault.
    - `strip_wet`: (S,), the area fraction of each strip of the cut at the calm-water plane
      (`reference.cut.Cut.strip_wet`, 0 for a dry strip; free-surface design 5.3). None with no
      cut, when the step has a fault, and from an engine that gives none. The section hinge
      moment reads it (`hinge.flap_section_moments`, `wet`).
    - `air_margin`: (S,), of a step with ventilated strips (`reference.step.StepOutput`); else
      None.
    """

    part_wrench: NDArray[np.float64] | None
    strip_force_n: NDArray[np.float64] | None
    health_lines: tuple[HealthLine, ...]
    drag: StripDrag | None
    strip_moment_nm: NDArray[np.float64] | None = None
    strip_drag_moment_nm: NDArray[np.float64] | None = None
    flap_moment_nm: NDArray[np.float64] | None = None
    lift_incidence: NDArray[np.float64] | None = None
    lift_stall: StripStall | None = None
    strip_wet: NDArray[np.float64] | None = None
    air_margin: NDArray[np.float64] | None = None


@dataclass(frozen=True)
class EngineRun:
    """The host fp64 values of a case on an engine. A settled case (`time_s` None) has the
    shapes (parts, 6) and (S, 3); a case in time K steps: `time_s` (K,), (K, parts, 6) and
    (K, S, 3).

    - `part_wrench`: N and N m about the body origin; `strip_force_n`.
    - `health_lines`: the health lines of the engine (`hydrosandbox.health`): run lines for a
      settled case; for a case in time the step lines of each step (the step from 0, the row of
      the arrays) and the run lines of the start (the lines of the start-state solve with the
      flag `start_state`, or `SEED_SKIPPED`). The simulator adds its own lines.
    - `step_time_s`: the mean wall time of one flow step (on the GPU with a device
      synchronisation after each step: the read of the output of a step).
    - The fields of the last step: `corners` (R, 4, 3), `gamma` (R,), the wake rings
      `wake_corners` (W, 4, 3) and `wake_gamma` (W,), the patch triangles `patch_corners`
      (P, 4, 3) and `patch_gamma` (P,).
    - `drag`: the section drag of the strips (`StripDrag`, design 19.36; in a case in time each
      array has the axis of the steps first) when the settings of the engine have section
      tables (`FlowSettings.tables`), else None. `part_wrench` is the wrench of the lattice
      only.
    - `strip_moment_nm`: (S, 3) or (K, S, 3), N m, the moment about the body origin of the
      lattice loads of each strip; `strip_drag_moment_nm`: the moment of the section drag of each
      strip, with `drag` only. None from an engine that gives none (a test seam). The loads of an
      element read them (design 6.4).
    - `lift_incidence`: (S,) or (K, S), rad, the summed corrections of part B of the lift
      corrections that the last solve used (`sim.validity.DragCheck` reads it with
      `lift="coupled"`); None from an engine that gives none.
    - `lift_stall`: the stall test of part B of the Warp graph (`StripStall`, (S,) or (K, S)
      each), as `EngineStep.lift_stall`; None from the reference engine.
    """

    time_s: NDArray[np.float64] | None
    part_wrench: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    health_lines: tuple[HealthLine, ...]
    step_time_s: float
    corners: NDArray[np.float64]
    gamma: NDArray[np.float64]
    wake_corners: NDArray[np.float64]
    wake_gamma: NDArray[np.float64]
    patch_corners: NDArray[np.float64]
    patch_gamma: NDArray[np.float64]
    drag: StripDrag | None = None
    strip_moment_nm: NDArray[np.float64] | None = None
    strip_drag_moment_nm: NDArray[np.float64] | None = None
    lift_incidence: NDArray[np.float64] | None = None
    lift_stall: StripStall | None = None


class FlowFields(NamedTuple):
    """The flow of a state on the host, body axes, fp64, read only (`Engine.start_fields`). R rings,
    S strips, K wake rows, the newest first.

    - `corners` (R, 4, 3), m, and `gamma` (R,), m2/s: the rings of the lattice, in the ring order of
      the layout. The reference engine gives the trailing edge without its aft corners.
    - `wake_corners` (K, S, 4, 3), m, and `wake_gamma` (K, S), m2/s: the wake rings. Corners 0 and 1
      are on the newer side, corners 0 and 3 on the side of the strip before."""

    corners: NDArray[np.float64]
    gamma: NDArray[np.float64]
    wake_corners: NDArray[np.float64]
    wake_gamma: NDArray[np.float64]


class Engine(Protocol):
    """The engine seam: what `sim` needs of a flow engine (design 19.45, change 6). The two
    wrappers `ReferenceEngine` and `WarpEngine` have it. The flow state is `Any`: an opaque value
    of its engine. A test fake of the seam can have only some of the methods (the type checker
    does not check a fake that goes in by `dataclasses.replace`)."""

    health_lines: tuple[HealthLine, ...]
    """The build notes of the engine: none, or the fp32 note of the GPU engine. A captive or a
    prescribed result, a trim and each step of `advance` get them after the build notes of the
    simulator; a Jacobian and a linear model do not get them."""

    def captive(self, nu: NDArray[np.float64], angles: Mapping[Signal, float], *,
                pose: Pose | None) -> EngineRun: ...

    def prescribed(self, nu: NDArray[np.float64], angles: Sequence[Mapping[Signal, float]],
                   gust: SineGust | None, shift: NDArray[np.float64] | None, *,
                   poses: Sequence[Pose] | None, seas: Sequence[SeaStep] | None
                   ) -> EngineRun: ...

    def new_state(self, gamma: NDArray[np.float64] | None = None) -> Any: ...

    def start(self, state: Any, nu: NDArray[np.float64], angles: Mapping[Signal, float],
              water: Water, *, air: AirInput | None = None) -> PendingStep: ...

    def finish(self, pending: PendingStep) -> EngineStep: ...

    def step(self, state: Any, nu: NDArray[np.float64], angles: Mapping[Signal, float],
             water: Water) -> EngineStep: ...

    def slope_flow(self) -> SlopeFlow: ...

    def copy_state(self, state: Any) -> Any: ...

    def start_fields(self, state: Any) -> Callable[[], FlowFields]: ...

    def host_state(self, state: Any) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]: ...

    def state_from_host(self, arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any]
                        ) -> Any: ...


class ReferenceEngine:
    """The fp64 NumPy reference: `captive_solve` for a captive case, `march` for a case in time,
    with the settings `settings` of the simulator. `span_m`: `largest_span_m` of `lay`. With
    `settings.tables` each run and each step also gives the section drag of the strips."""

    fp32_difference: float | None = None
    """No test solve: the reference is the oracle."""
    health_lines: tuple[HealthLine, ...] = ()
    """The build notes of this engine: none."""
    SEA_ROW_LIMIT: int | None = None
    """The most components of a sea in a march: no limit on the host."""

    def __init__(self, lay: Layout, solve: Solve, settings: FlowSettings, span_m: float
                 ) -> None:
        self._layout = lay
        self._solve = solve
        self._settings = settings
        self._span_m = span_m
        self.platform: str = platform_of("reference")
        """The platform (`platform_of`): the numpy version."""
        self._pending: PendingStep | None = None
        self._slope_flow: SlopeFlow | None = None

    def capture_air(self) -> None:
        """Nothing to make: this engine has no graph (`WarpEngine.capture_air`)."""

    def captive(self, nu: NDArray[np.float64], angles: Mapping[Signal, float], *,
                pose: Pose | None) -> EngineRun:
        """The steady solve of the body velocities `nu` (6,) at `angles`
        (`simulator.captive_solve`, with the section tables and the lift tables of the
        settings, and the pose `pose` against calm water: needed with `free_surface` not
        `"none"`, not read with `"none"`; required, None for no plane). A circulation that is not
        a number gives the fault line of `gamma` (`reference.step.not_a_number_line`; the loads
        are then not a number, design 19.46, D11). With part B of the lift corrections, a
        residual above `COUPLING_BAND` gives `coupling_line`. A lifting part that is not a strut
        and cuts the plane gives `cut.FOIL_CUTS_SURFACE`, a strut in the zero form
        `cut.STRUT_CUTS_SURFACE`, a foil shallower than 0.25 of its chord `cut.SHALLOW_PART`
        (design 5.3; `cut.cut_lines`). With `"wave"` the solve has the wave part of the settings
        (`FlowSettings.wave`) and its lines (`CaptiveSolve.wave_lines`). Each line is a run
        line."""
        lay = self._layout
        start = time.perf_counter()
        solved = captive_solve(
            lay, self._solve, nu, angles, self._span_m, tables=self._settings.tables,
            lift=self._settings.lift, pose=pose, wave=self._settings.wave,
            pods=self._settings.pods,
        )
        elapsed = time.perf_counter() - start
        geometry, gamma, out, junction, drag = (
            solved.geometry, solved.gamma, solved.loads, solved.junction, solved.drag)
        lines: list[HealthLine] = list(solved.wave_lines)
        if solved.cut is not None:
            lines.extend(cut_lines(solved.cut.foils_cut, solved.cut.struts_cut,
                                   solved.cut.shallow))
        if solved.lift_residual > COUPLING_BAND:
            lines.append(coupling_line(solved.lift_residual))
        if not np.all(np.isfinite(gamma)):
            lines.append(not_a_number_line("gamma"))
        return EngineRun(
            time_s=None,
            part_wrench=out.part_wrench,
            strip_force_n=out.strip_force_n,
            health_lines=tuple(lines),
            step_time_s=elapsed,
            corners=geometry.corners,
            gamma=gamma,
            wake_corners=solved.wake.corners,
            wake_gamma=gamma[lay.te_ring],
            patch_corners=junction.patch_corners,
            patch_gamma=gamma[lay.te_ring[junction.patch_strip]],
            drag=drag,
            strip_moment_nm=strip_moments(lay, geometry, out),
            strip_drag_moment_nm=None if drag is None else strip_drag_moments(geometry, drag),
            lift_incidence=solved.lift_incidence,
        )

    def prescribed(self, nu: NDArray[np.float64], angles: Sequence[Mapping[Signal, float]],
                   gust: SineGust | None, shift: NDArray[np.float64] | None, *,
                   poses: Sequence[Pose] | None,
                   seas: Sequence[SeaStep] | None) -> EngineRun:
        """The march of the steps of `nu` (N, 6) and `angles` (N mappings), with the gust `gust`
        and the body origin `shift` (N, 3) in the water axes at each step (None with no gust),
        and the pose of the plane at the start of each step `poses` (N; needed with
        `free_surface` not `"none"`; None: no plane), and the sea of each step `seas` (N,
        `MarchInput.seas`; None: no sea). `poses` and `seas` are required. With no sea a pose is
        the pose against calm water, and with `"none"` it
        is not read. With a sea a pose that is given must be the plane of its sea step
        (`SeaStep.plane`), for each `free_surface` value (also `"none"`; else `ValueError`).

        Plan ruling P7: with `"wave"` the march starts from a flow state whose circulation is
        that of the steady solve (`captive`) at the first body velocities, angles and pose (the
        wave part of step 1 reads the circulation of the step before, design 5.5); the wake
        starts from rest. With a sea that pose is the plane of the first sea step, and the
        steady solve has no water velocity of the sea. With `"none"` and `"image"` it starts
        from rest. The lines of that steady solve are run lines of the march with the flag
        `start_state` (`health.of_start_state`; a fault of `gamma` there is not silent), and its
        time is not in `step_time_s` (the mean time of the march steps). A first step with no
        finite nonzero onset speed (`seeds`) has no steady solve: the march starts from rest
        with the run line `SEED_SKIPPED`. The lines of the steps are step lines (the step from
        0, `march`)."""
        lay, settings = self._layout, self._settings
        water = None
        if gust is not None and shift is not None:
            water = partial(gust_velocity, gust.velocity_ms, shift, settings.dt_s)
        state = None
        seed_lines: tuple[HealthLine, ...] = ()
        if settings.free_surface == "wave" and poses is not None and len(nu):
            if not seeds(nu):
                seed_lines = (START_STATE_SKIPPED_KIND.line(SEED_SKIPPED),)
            else:
                seed = self.captive(nu[0], angles[0], pose=poses[0])
                state = self.new_state(seed.gamma)
                seed_lines = of_start_state(seed.health_lines)
        start = time.perf_counter()
        out = march(lay, MarchInput(nu, tuple(angles), water,
                                    None if poses is None else tuple(poses),
                                    None if seas is None else tuple(seas)), settings,
                    state=state)
        done = len(out.time_s)
        elapsed = (time.perf_counter() - start) / max(done, 1)
        gamma = out.gamma[-1] if done else np.zeros(len(lay.ring_part))
        return EngineRun(
            time_s=out.time_s,
            part_wrench=out.part_wrench,
            strip_force_n=out.strip_force_n,
            health_lines=(*seed_lines, *out.health_lines),
            step_time_s=elapsed,
            corners=out.geometry.corners,
            gamma=gamma,
            wake_corners=out.wake_corners,
            wake_gamma=out.wake_gamma,
            patch_corners=out.patch_corners,
            patch_gamma=out.patch_gamma,
            drag=out.drag,
            strip_moment_nm=out.strip_moment_nm,
            strip_drag_moment_nm=out.strip_drag_moment_nm,
            lift_incidence=out.lift_incidence,
        )

    def new_state(self, gamma: NDArray[np.float64] | None = None) -> FlowState:
        """A flow state with no step done and no wake (`FlowState.start`), with the circulation
        `gamma` (R,), or 0 with None."""
        state = FlowState.start(self._layout)
        if gamma is not None:
            own = np.array(gamma, dtype=np.float64)
            own.setflags(write=False)
            state.gamma = own
        return state

    def start(self, state: FlowState, nu: NDArray[np.float64], angles: Mapping[Signal, float],
              water: Water, *, air: AirInput | None = None) -> PendingStep:
        """The first half of a march step of `state` at `nu` (6,) and `angles`
        (`reference.step.step`) in the water of the step `water` (`sim.water`, design 19.45):
        - `Calm(plane)`: calm water, at the pose `plane` of the state at the start of the step
          (needed with `free_surface` not `"none"`, not read with `"none"`).
        - `GustStep(gust, shift_m, plane)`: also the gust at the body points moved by the body
          origin `shift_m` (3,) in the water axes at this step (the expression of
          `gust_velocity` of the march at that step).
        - A `SeaStep` (a free flight in a sea, `advance`): the water velocity of the sea is in
          the onset, and the pose is the plane of the sea step, for each `free_surface` value
          (with `"none"` the solver only compares it with the plane of the sea step: no value
          of the flow reads it).
        `air`: the ventilated strips of the step, or None.
        A value of another type gives `TypeError`, with no step pending and `state` as it was.
        On the host there is nothing to overlap: it makes the
        whole step, and `finish` gives its result. A step that is done writes `state`; a step
        with a fault leaves it as it was. A step that is pending gives `RuntimeError`."""
        if self._pending is not None:
            raise _pending_error("ReferenceEngine")
        gust, shift_m, pose, sea = solver_arguments(water)
        inputs = StepInput(
            nu, angles,
            None if gust is None or shift_m is None
            else lambda points, time_s: gust.velocity_ms(points + shift_m),
            pose, sea, air)
        out = step(self._layout, self._settings, state, inputs)
        if isinstance(out, StepFault):
            made = EngineStep(None, None, out.health_lines, None)
        else:
            made = EngineStep(
                np.array(out.loads.part_wrench, dtype=np.float64),
                np.array(out.loads.strip_force_n, dtype=np.float64),
                out.health_lines,
                out.drag,
                strip_moments(self._layout, out.geometry, out.loads),
                None if out.drag is None else strip_drag_moments(out.geometry, out.drag),
                np.array(out.loads.flap_moment_nm, dtype=np.float64),
                out.lift_incidence,
                strip_wet=out.strip_wet,
                air_margin=out.air_margin,
            )
            self._slope_flow = out.slope_flow
        self._pending = PendingStep(made)
        return self._pending

    def finish(self, pending: PendingStep) -> EngineStep:
        """The `EngineStep` of the step `pending` of `start` (no wrench for a step with a
        fault). A step that is not pending on this engine gives `RuntimeError`."""
        if self._pending is None or pending is not self._pending:
            raise _not_pending_error("ReferenceEngine")
        self._pending = None
        made: EngineStep = pending.value
        return made

    def step(self, state: FlowState, nu: NDArray[np.float64], angles: Mapping[Signal, float],
             water: Water) -> EngineStep:
        """One march step of `state` at `nu` (6,) and `angles` in the water `water` (as in
        `start`): `finish(start(...))`. A step that is done writes `state`. A step with a fault
        leaves it as it was and gives no wrench."""
        return self.finish(self.start(state, nu, angles, water))

    def slope_flow(self) -> SlopeFlow:
        """What the slopes of the loads need of the last step with no fault
        (`solver.load_slopes`)."""
        if self._slope_flow is None:
            raise RuntimeError("ReferenceEngine.slope_flow: the engine has made no step")
        return self._slope_flow

    def copy_state(self, state: FlowState) -> FlowState:
        """A copy of `state`. A later step of one state does not change the other
        (`FlowState.copy`)."""
        return state.copy()

    def start_fields(self, state: FlowState) -> Callable[[], FlowFields]:
        """The flow of `state` (`FlowFields`), as `WarpEngine.start_fields`. There is nothing to
        wait for: a later step does not change the result."""
        moved = self._layout.geometry() if state.moved is None else state.moved
        fields = FlowFields(
            read_only(moved.corners, np.float64), read_only(state.gamma, np.float64),
            read_only(state.wake_rows, np.float64), read_only(state.wake_row_gamma, np.float64))
        return lambda: fields

    def host_state(self, state: FlowState) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]:
        """`state` as host arrays and a plain record (`FlowState.host_form`; a kept trim):
        every part of the state, also the stored inverse and its key."""
        return state.host_form()

    def state_from_host(self, arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any]
                        ) -> FlowState:
        """A new state from the arrays and the record of `host_state`, with the same bits
        (`FlowState.from_host_form`)."""
        return FlowState.from_host_form(arrays, record)


class WarpEngine:
    """The GPU engine on the CUDA device `device` (None: `"cuda:0"`): one `DeviceEngine` of
    `lay` with `settings`, the low end of `solve.speed_range_ms` and `solve.reference_speed_ms`,
    and a straight wake of `STRAIGHT_WAKE_SPANS` times `span_m` for a captive case. With
    `settings.tables` each run and each step also gives the section drag of the strips
    (`DeviceEngine`, design 19.36); with `settings.tables` and `settings.lift` each run and each
    step also applies part A of the lift corrections (`solver.device.lift`, lift-corrections
    design 6.2), and with `StripLift.mode` `"coupled"` part B (design 6.3; `lift_incidence` of
    each run and step is the `D` of the device), as the reference engine does.

    No CUDA device, or a name that is not one: `NoDevice` (`runtime.start`). The build then
    solves the test case of `fp32_test` on the two engines: `fp32_difference`, and above
    `KERNEL_BAND` the build note `FP32_LINE` in `health_lines` (`FP32_DIFFERS_KIND`; its number
    is the distance past the band, infinity for a difference that is not a number). The
    simulator gives this note to the result of a case, of a trim and of a step; a Jacobian and a
    linear model do not get it."""

    SEA_ROW_LIMIT: int | None = SEA_ROWS
    """The most components of a sea in a march: the capacity of the sea table of the device
    (`solver.sea_step.SEA_ROWS`, which `solver.device.sea` uses)."""

    def __init__(self, lay: Layout, solve: Solve, settings: FlowSettings, span_m: float,
                 device: str | None) -> None:
        from hydrosandbox.solver.device import runtime
        from hydrosandbox.solver.device.compare import KERNEL_BAND
        from hydrosandbox.solver.device.step import DeviceEngine

        cuda = runtime.start(device)
        self.platform: str = platform_of("warp", device)
        """The platform (`platform_of`): the GPU, the driver and the Warp version."""
        self._engine = DeviceEngine(
            lay, settings, solve.speed_range_ms[0], solve.reference_speed_ms, cuda,
            straight_wake_m=STRAIGHT_WAKE_SPANS * span_m,
        )
        if solve.ventilation == "on":
            self._engine.capture_air()
        self._strips = len(lay.te_ring)
        self._free_surface = settings.free_surface
        self.fp32_difference: float | None = fp32_test(
            lay, solve, span_m, solve.reference_speed_ms, self.captive, tables=settings.tables,
            lift=settings.lift, wave=settings.wave, pods=settings.pods,
        )
        difference = self.fp32_difference
        self.health_lines: tuple[HealthLine, ...] = () if difference <= KERNEL_BAND else (
            build_notes((FP32_DIFFERS_KIND.line(
                FP32_LINE.format(value=difference),
                number=math.inf if math.isnan(difference) else difference - KERNEL_BAND),))
        )

    def capture_air(self) -> None:
        """Make the graphs of a step with an `AirInput` now (`DeviceEngine.capture_air`)."""
        self._engine.capture_air()

    def captive(self, nu: NDArray[np.float64], angles: Mapping[Signal, float], *,
                pose: Pose | None) -> EngineRun:
        """The steady solve on the device (`DeviceEngine.captive`) at the pose `pose` against
        calm water (needed with a free surface, not read with `"none"`; required, None for no
        plane). The time is that of
        the whole call, with the reads of the output and of the fields."""
        start = time.perf_counter()
        out = self._engine.captive(nu, angles, pose=pose)
        elapsed = time.perf_counter() - start
        fields = out.fields
        return EngineRun(
            time_s=None,
            part_wrench=out.part_wrench,
            strip_force_n=out.strip_force_n,
            health_lines=out.health_lines,
            step_time_s=elapsed,
            corners=fields.corners,
            gamma=fields.gamma,
            wake_corners=fields.wake_corners,
            wake_gamma=fields.wake_gamma,
            patch_corners=fields.patch_corners,
            patch_gamma=fields.patch_gamma,
            drag=out.drag,
            strip_moment_nm=out.strip_moment_nm,
            strip_drag_moment_nm=out.strip_drag_moment_nm,
            lift_incidence=out.lift_incidence,
            lift_stall=out.lift_stall,
        )

    def prescribed(self, nu: NDArray[np.float64], angles: Sequence[Mapping[Signal, float]],
                   gust: SineGust | None, shift: NDArray[np.float64] | None, *,
                   poses: Sequence[Pose] | None,
                   seas: Sequence[SeaStep] | None) -> EngineRun:
        """The march on the device from a new state (`DeviceEngine.march`), with the pose of
        the plane at the start of each step `poses` (N; needed with a free surface; None: no
        plane) and the sea of each step `seas` (N; None: no sea; at most `SEA_ROW_LIMIT`
        components, `DeviceEngine.start` gives `ValueError` above it). `poses` and `seas` are
        required. With no sea a pose is the pose
        against calm water, and with `"none"` it is not read. With a sea a pose that is given
        must be the plane of its sea step (`SeaStep.plane`), for each `free_surface` value
        (also `"none"`; else `ValueError`). Each step
        reads its output, a device synchronisation, so the mean time of a step is the time of
        the march over its steps.

        Plan ruling P7, as `ReferenceEngine.prescribed`: with `"wave"` the march starts from a
        new state whose circulation is that of the steady solve (`captive`) at the first body
        velocities, angles and pose (with a sea: the plane of the first sea step, and no water
        velocity of the sea); the wake starts from rest. The lines of that steady solve are run
        lines with the flag `start_state`, and its time is not in `step_time_s`. With no finite
        nonzero onset speed at the first step (`seeds`): from rest, with the run line
        `SEED_SKIPPED`."""
        state = None
        seed_lines: tuple[HealthLine, ...] = ()
        if self._free_surface == "wave" and poses is not None and len(nu):
            if not seeds(nu):
                seed_lines = (START_STATE_SKIPPED_KIND.line(SEED_SKIPPED),)
            else:
                seed = self.captive(nu[0], angles[0], pose=poses[0])
                state = self._engine.new_state(gamma=seed.gamma)
                seed_lines = of_start_state(seed.health_lines)
        start = time.perf_counter()
        out = self._engine.march(nu, angles, gust, shift, state=state, poses=poses,
                                 seas=seas)
        done = len(out.time_s)
        elapsed = (time.perf_counter() - start) / max(done, 1)
        fields = out.fields
        return EngineRun(
            time_s=out.time_s,
            part_wrench=out.part_wrench,
            strip_force_n=out.strip_force_n,
            health_lines=(*seed_lines, *out.health_lines),
            step_time_s=elapsed,
            corners=fields.corners,
            gamma=fields.gamma,
            wake_corners=fields.wake_corners,
            wake_gamma=fields.wake_gamma,
            patch_corners=fields.patch_corners,
            patch_gamma=fields.patch_gamma,
            drag=out.drag,
            strip_moment_nm=out.strip_moment_nm,
            strip_drag_moment_nm=out.strip_drag_moment_nm,
            lift_incidence=out.lift_incidence,
            lift_stall=out.lift_stall,
        )

    def new_state(self, gamma: NDArray[np.float64] | None = None) -> Any:
        """A flow state on the device with no step done and no wake, with the circulation `gamma`
        (R,), or 0 with None (`DeviceEngine.new_state`)."""
        return self._engine.new_state(gamma)

    def start(self, state: Any, nu: NDArray[np.float64], angles: Mapping[Signal, float],
              water: Water, *, air: AirInput | None = None) -> PendingStep:
        """The first half of a march step of `state` at `nu` (6,) and `angles`
        (`DeviceEngine.start`) in the water of the step `water`, as in
        `ReferenceEngine.start`: `Calm(plane)` at the pose `plane` against calm water (as in
        `captive`); a `GustStep` also gives its gust and its body origin `shift_m` to the
        device; a `SeaStep` (a free flight in a sea, `advance`; the sea graph) gives its plane
        as the pose, for each `free_surface` value. `air`: the ventilated strips, or
        None. Check the values, write the inputs and
        launch the graph. It does not wait for the device. A value that is not finite makes no
        launch: the result holds the fault. A value of `water` of another type gives
        `TypeError` before a write or a launch. A step that is pending gives `RuntimeError`: the
        graph copies the pinned host inputs when it runs, so they must not change before
        `finish`."""
        if self._engine.pending is not None:
            raise _pending_error("WarpEngine")
        gust, shift_m, pose, sea = solver_arguments(water)
        return PendingStep(self._engine.start(state, nu, angles, gust, shift_m, pose=pose,
                                              sea=sea, air=air))

    def finish(self, pending: PendingStep) -> EngineStep:
        """The second half of the step `pending` of `start` (`DeviceEngine.finish`): wait for
        the loads and read them. A step that is done writes `state`. A step with a fault
        leaves it as it was and gives no wrench. A step that is not pending on this engine gives
        `RuntimeError`.

        This is the early finish of the device: the free wake still moves when the caller gets
        the loads. A wake that is not finite, and the count of the wake nodes put on the plane,
        come with the next step of `state` (module docstring of `solver.device.step`). `step`
        waits for all of it."""
        return self._finish(pending, wake=False)

    def _finish(self, pending: PendingStep, wake: bool) -> EngineStep:
        from hydrosandbox.solver.device.step import DeviceStepFault

        if self._engine.pending is None or pending.value is not self._engine.pending:
            raise _not_pending_error("WarpEngine")
        out = self._engine.finish(pending.value, wake=wake)
        if isinstance(out, DeviceStepFault):
            return EngineStep(None, None, out.health_lines, None)
        return EngineStep(out.part_wrench, out.strip_force_n, out.health_lines, out.drag,
                          out.strip_moment_nm, out.strip_drag_moment_nm, out.flap_moment_nm,
                          out.lift_incidence, out.lift_stall, out.strip_wet, out.air_margin)

    def step(self, state: Any, nu: NDArray[np.float64], angles: Mapping[Signal, float],
             water: Water) -> EngineStep:
        """One march step of `state` at `nu` (6,) and `angles` in the water `water` (as in
        `start`), with the wait for the free wake. A step that is done writes `state`. A step with a
        fault leaves it as it was and gives no wrench."""
        return self._finish(self.start(state, nu, angles, water), wake=True)

    def slope_flow(self) -> SlopeFlow:
        """What the slopes of the loads need of the last step (`DeviceEngine.slope_flow`): call it
        after its `finish` and before the next `start`."""
        return self._engine.slope_flow()

    def copy_state(self, state: Any) -> Any:
        """A copy of `state`. A later step of one state does not change the other
        (`DeviceEngine.copy_state`)."""
        return self._engine.copy_state(state)

    def start_fields(self, state: Any) -> Callable[[], FlowFields]:
        """Begin a copy of the flow of `state` behind the work of the device, with no wait; the
        result, called, waits for the copy and gives the flow. A step can start between the two.
        Only the newest copy can be read (`DeviceEngine.start_fields`)."""
        read = self._engine.start_fields(state)

        def flow() -> FlowFields:
            fields = read()
            strips = self._strips
            return FlowFields(fields.corners, fields.gamma,
                              fields.wake_corners.reshape(-1, strips, 4, 3),
                              fields.wake_gamma.reshape(-1, strips))

        return flow

    def host_state(self, state: Any) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]:
        """`state` as host arrays and a plain record (`DeviceEngine.host_state`; a kept trim):
        the device arrays and the host part of the state."""
        return self._engine.host_state(state)

    def state_from_host(self, arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any]
                        ) -> Any:
        """A new state on the device from the arrays and the record of `host_state`, with the
        same bits (`DeviceEngine.state_from_host`)."""
        return self._engine.state_from_host(arrays, record)


def fp32_test(lay: Layout, solve: Solve, span_m: float, speed_ms: float,
              device_captive: Callable[..., EngineRun], *, tables: StripTables | None = None,
              lift: StripLift | None = None, wave: WaveSetup | None = None,
              pods: PodFlow | None = None) -> float:
    """The test solve of the build of a GPU engine (design 19.27, decision 14; section 12: "The
    build reports the fp32 against fp64 difference of a test solve"; the case of ruling P22 of
    plan 2026-11-24-stage2b-warp-engine): one captive case with `captive_solve` and with
    `device_captive`, at surge `U = speed_ms` (the reference speed of the solve), sway
    `U tan(TEST_ANGLE_RAD)` and heave `U tan(TEST_ANGLE_RAD)` (an incidence and a leeway of 2
    degrees, so that a craft with symmetric sections has a circulation), no rate, zero joint and
    flap angles. The value is the `band_error` of the circulation of the device against that of
    the reference. `tables` and `lift`: the section tables and the lift tables of the settings of
    the device engine; the reference side gets the same (`captive_solve`), so the two sides
    solve the same system (with part A of the lift corrections when both are set).

    When the reference circulation is exactly 0 at each ring, there is no scale: the value is
    then the largest absolute circulation of the device in m^2/s. So a device round-off near 0
    gives a small value and no line, and a device circulation where the reference has none gives
    a large value and the line (`band_error` would give infinity for each of the two).

    With `solve.free_surface` not `"none"` the two sides solve the case with the image at the
    pose `fp32_pose(lay, span_m)`; with `"wave"` also with the wave part of `wave` (the setup of
    the device engine; `captive_solve` needs it). `device_captive` gets the pose as `pose=`,
    None with `"none"`."""
    from hydrosandbox.solver.device import compare

    side = speed_ms * math.tan(TEST_ANGLE_RAD)
    nu = np.array([speed_ms, side, side, 0.0, 0.0, 0.0])
    pose = None if solve.free_surface == "none" else fp32_pose(lay, span_m)
    reference = captive_solve(lay, solve, nu, {}, span_m, tables=tables, lift=lift, pose=pose,
                              wave=wave, pods=pods)
    run = device_captive(nu, {}, pose=pose)
    device = np.asarray(run.gamma, dtype=np.float64)
    if not np.any(reference.gamma != 0.0):
        return float(np.max(np.abs(device), initial=0.0))
    return compare.band_error(device, reference.gamma)


def fp32_pose(lay: Layout, span_m: float) -> Pose:
    """The pose of the test solve of `fp32_test` with a free surface: level (no roll, no pitch),
    the shallowest ring corner of `lay` at zero joint angles `span_m` (`largest_span_m`) below
    calm water. No source (a choice of this build check): the test sees the fp32 error of the
    image kernels with each part well in the water and no cut. Cost if wrong: an fp32 fault of
    the image that shows only near the plane is not in this line (check I4 of the free-surface
    design tests it)."""
    # The depth of a corner is `-height + z` (body z down): the height that gives the smallest
    # depth `span_m` is `min(z) - span_m` (below 0: the body origin is in the water).
    corners = np.asarray(lay.corners, dtype=np.float64)
    return pose_of(float(np.min(corners[..., 2])) - span_m, 0.0, 0.0)


def gust_velocity(
    velocity_ms: Callable[[NDArray[np.float64]], NDArray[np.float64]],
    shift: NDArray[np.float64],
    dt_s: float,
    points: NDArray[np.float64],
    time_s: float,
) -> NDArray[np.float64]:
    """The gust at the body points `points` (P, 3) at the step time `time_s` for the reference
    march: the water velocity at the points moved by the position of the body origin in the
    water axes at that step (`shift` (N, 3), row n at the step n of the march)."""
    return velocity_ms(points + shift[round(time_s / dt_s)])
