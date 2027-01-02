"""A "what if" loss of lift by cavitation in a flight (`hs.build(..., cavitation_loss=)`; design
2026-12-29-cavitation-what-if).

**It is not a prediction.** It answers: what if each strip lost the part of its lift that the foil
of a published test lost at the same `x = K / K_fall`? The test foils are 9 % thick and have a
sealed flap. No source supports the use of their curves on another section: twelve rules that do so
are a miss (design 2026-12-28, section 18.5).

For each strip in the water with no air on it, from the loads, the flap angles and the depth of the
last step (one step of lag, as `sim.ventilation`):

    x = K / K_fall        K, K_fall: `sim.cavitation`, K_fall at the wet lift of the strip
    cl = f(x) cl_wet      in the passes of the solver (`solver.ventilation.AirInput.keep`)
    cd = cd_table + K g(x)
    cm = cl_wet m(x)      about the quarter chord, positive with the nose toward the upper side

`f`, `g` and `m` are `CURVES`: straight lines between the means of the cases of a test, from
`scripts/cavitation_rule.py --curves`.

Choices with no source:

- The curves are used on our sections. The error is not known.
- `f` is not above 1: the test has 2 to 3 % more lift just before the fall.
- The drag and the moment go to 0 from `x` 1.0 to 1.1, and from 1.1 up nothing changes. The test
  has a small rest there (`g` 0.004 at 1.1 and 1.2, 0 from 1.6 up). With it a steady flight with no
  loss of lift would have more drag (the POC at 35 kt: `x` 1.15).
- Below `x` 0.4 the curves keep their last value. The tests have few or no points there.
- The drag and the moment of the 64A309 for the two curves: the authors of the 16-309 do not trust
  their drag.
- The table drag is that of the wet section at the incidence of the strip (with `lift="coupled"`;
  else at the lift after the loss), and the hinge moment that at the wet lift.
- For a lift down the curves are turned over, with `K_fall` of the lower side.
- The rules of the ventilation read the lift after the loss.
- No time delay. The peaks of force of an unsteady cavity are not here.

A trim, a captive case, a prescribed march, a linear model and a step with the straight wake have
no loss.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind, build_notes
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sim.cavitation import CavitationCheck, CavitationLimits
from hydrosandbox.sim.group_frames import GroupFrames
from hydrosandbox.solver.drag_tables import StripDrag
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.lift_tables import strip_frames
from hydrosandbox.solver.surface import Pose
from hydrosandbox.solver.ventilation import AirInput, StripFaces

if TYPE_CHECKING:
    from hydrosandbox.sim.engines import EngineStep

__all__ = ["CAVITATION_LOSS_KIND", "CAVITATION_LOSS_ON_KIND", "CAVITATION_LOSS_TRIM_KIND", "CURVES",
           "CavitationLoss", "LossState", "cavitation_loss"]

Array = NDArray[np.float64]

CAVITATION_LOSS_KIND = Kind("cavitation_loss_what_if")
"""The kind of the line of a part that loses lift. Its subject: the part. Its number: the part of
the wet lift of the part (the sum of the sizes of its strips) that is lost."""
CAVITATION_LOSS_ON_KIND = Kind("cavitation_loss_on")
"""The kind of the build note of a simulator with the loss."""
CAVITATION_LOSS_TRIM_KIND = Kind("cavitation_loss_trim_is_wet")
"""The kind of the line of a flight whose first loss is that of its trim."""


class Curve(NamedTuple):
    """The curves of one setting at `X`."""

    lift: tuple[float, ...]
    drag: tuple[float, ...]
    moment: tuple[float, ...]


X: Final = (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1)
_DRAG: Final = (0.044, 0.046, 0.034, 0.024, 0.016, 0.010, 0.005, 0.0)
_MOMENT: Final = (0.090, 0.088, 0.036, 0.007, 0.000, -0.002, -0.002, 0.0)
CURVES: Final[Mapping[str, Curve]] = MappingProxyType({
    "64A309": Curve((0.353, 0.448, 0.673, 0.839, 0.933, 0.988, 1.0, 1.0), _DRAG, _MOMENT),
    "16-309": Curve((0.292, 0.334, 0.442, 0.600, 0.742, 0.863, 0.943, 1.0), _DRAG, _MOMENT),
})
"""The settings of `cavitation_loss` (module docstring): NACA 64A309, `baloga1979`; NACA 16-309,
`jones1979`."""


@dataclass(frozen=True, eq=False)
class LossState:
    """The loss of a flight between two steps. `keep` (S,): the part of the wet lift that stays in
    the last step; `x` and `k` (S,): its `K / K_fall` (`inf` for a strip with no change) and `K`.
    `seen`: the limits of the last step at its wet lift, and `wet` its wet part of each strip
    (None: no step). `given`: the last step had an `AirInput` of this rule. `trim`: `seen` is the
    first step."""

    keep: Array
    x: Array
    k: Array
    seen: CavitationLimits | None = None
    wet: Array | None = None
    given: bool = False
    trim: bool = False


class LossStep(NamedTuple):
    """What `CavitationLoss.loaded` gives: the state for the next step; the flow step with the drag
    and the moment of the loss in its section drag; the section loads and the cavitation limits at
    the wet lift (for the hinge moment and the warning); and the lines."""

    state: LossState
    flow: EngineStep
    at_wet: StripDrag
    limits: CavitationLimits
    lines: tuple[HealthLine, ...]


class CavitationLoss:
    """The loss of the flights of a build (module docstring). Make it with `cavitation_loss`."""

    def __init__(self, lay: Layout, check: CavitationCheck, name: str, density_kgm3: float) -> None:
        self.name = name
        self.notes: tuple[HealthLine, ...] = build_notes((CAVITATION_LOSS_ON_KIND.line(
            f"the loss of lift by cavitation (curve of the NACA {name}) is a what if, not a "
            "prediction"),))
        self._curve = CURVES[name]
        self._check = check
        self._density = density_kgm3
        self._part = lay.strip_part
        self._names = lay.part_names
        self._chord = lay.strip_chord_m
        self._area = lay.strip_chord_m * lay.strip_width_m
        self._group = lay.ring_group[lay.te_ring]
        self._frames = GroupFrames(lay)
        axes = strip_frames(lay)[4]
        self._nose_up = np.cross(axes[:, 1], axes[:, 0])
        self._flapped = np.bincount(lay.strip_part, lay.strip_flap >= 0, len(lay.part_names)) > 0
        strips = len(lay.strip_part)
        none = np.zeros(strips)
        self._no_faces = StripFaces(none, none, none, np.zeros(strips, dtype=np.bool_))
        self._no_loss = LossState(np.ones(strips), np.full(strips, np.inf), none)

    def start(self) -> LossState:
        """The state of a flight before its first step, and of a step with the straight wake."""
        return self._no_loss

    def step(self, state: LossState, air: AirInput | None
             ) -> tuple[LossState, AirInput | None]:
        """The loss of the next flow step, and the `AirInput` of that step: `air`, the one of the
        ventilation, with `keep` where a strip has no air. One step after the last loss it has
        `keep` 1: the solver then puts its corrections back to 0."""
        keep = self._no_loss.keep
        if state.seen is None:
            return state, air
        k, fall = state.seen.k, state.seen.fall
        with np.errstate(divide="ignore", invalid="ignore"):
            x = np.where((fall > 0.0) & np.isfinite(k), k / fall, np.inf)
        loses = x < X[-1]
        if state.wet is not None:
            loses &= state.wet > 0.0
        if air is not None:
            loses &= air.air == 0.0
        x = np.where(loses, x, np.inf)
        if loses.any():
            keep = np.interp(x, X, self._curve.lift)
        made = replace(state, keep=keep, x=x, k=k, given=bool((keep < 1.0).any()))
        if not made.given:
            if air is None and state.given:
                return made, AirInput(np.zeros(len(keep)), self._no_faces)
            return made, air
        if air is None:
            return made, AirInput(np.zeros(len(keep)), self._no_faces, keep)
        return made, AirInput(air.air, air.faces, keep)

    def loaded(self, state: LossState, flow: EngineStep, angles: Mapping[Signal, float], pose: Pose
               ) -> LossStep:
        """After the flow step `flow` with the loss `state`, at `angles` and the plane `pose`."""
        drag = flow.drag
        if drag is None:
            raise ValueError("CavitationLoss.loaded: the step has no section drag (a fault of the "
                             "code, not of the input)")
        first = state.seen is None
        cl_wet = np.asarray(drag.strip_cl) / state.keep
        at_wet = drag._replace(strip_cl=cl_wet)
        limits = self._check.limits(at_wet, angles, pose)
        after = replace(state, seen=limits, wet=flow.strip_wet, trim=first)
        loses = np.isfinite(state.x)
        if not loses.any():
            return LossStep(after, flow, at_wet, limits, ())
        wet = 1.0 if flow.strip_wet is None else np.asarray(flow.strip_wet)
        load = 0.5 * self._density * np.asarray(drag.strip_speed_ms) ** 2 * self._area * wet
        x = np.where(loses, state.x, X[-1])
        more = np.where(loses, state.k, 0.0) * np.interp(x, X, self._curve.drag)
        old = np.asarray(drag.strip_drag_n)
        size = np.linalg.norm(old, axis=1)
        # The section drag is along the flow at the strip, and its moment is that of its point.
        scale = np.divide(load * more, size, out=np.zeros_like(size), where=size > 0.0)[:, None]
        rotation = self._frames.at(angles)[0][self._group]
        couple = (load * self._chord * cl_wet * np.interp(x, X, self._curve.moment))[:, None] * (
            np.einsum("sij,sj->si", rotation, self._nose_up))
        force = old * scale
        moments = np.asarray(flow.strip_drag_moment_nm)
        moment = moments * scale + couple
        parts = np.array(drag.part_wrench)
        np.add.at(parts, self._part, np.concatenate((force, moment), axis=1))
        flow = flow._replace(
            drag=drag._replace(strip_drag_n=old + force, part_wrench=parts),
            strip_drag_moment_nm=moments + moment)
        return LossStep(after, flow, at_wet, limits, self._lines(state, load * np.abs(cl_wet)))

    def _lines(self, state: LossState, lift: Array) -> tuple[HealthLine, ...]:
        """The lines of the parts that lose lift. A part with more drag only has none."""
        count = len(self._names)
        whole = np.bincount(self._part, lift, count)
        lost = np.bincount(self._part, lift * (1.0 - state.keep), count)
        low = np.full(count, np.inf)
        np.minimum.at(low, self._part, state.x)
        lines = []
        for p in np.flatnonzero(lost > 0.0).tolist():
            share = float(lost[p] / whole[p])
            size = "less than 1" if share < 0.01 else f"{100.0 * share:.0f}"
            text = (f"{self._names[p]}: what if, not a prediction: {size} % less lift "
                    f"by cavitation (curve of the NACA {self.name})")
            if low[p] < X[0]:
                text += "; K is below the range of the test"
            if self._flapped[p]:
                text += "; the hinge moment of its flap does not have the change"
            lines.append(CAVITATION_LOSS_KIND.line(text, subject=(self._names[p],), number=share))
        if state.trim and lines:
            lines.append(CAVITATION_LOSS_TRIM_KIND.line(
                "the flight starts with a loss of lift by cavitation (what if) and its trim has "
                "none: the boat starts out of balance"))
        return tuple(lines)


def cavitation_loss(lay: Layout, solve: Solve, check: CavitationCheck | None, name: str | None,
                    site: str) -> CavitationLoss | None:
    """The loss of the flights of a build, None with no `name`. Refused (`InvalidDefinition`): a
    name that is not in `CURVES`, no cavitation check (`cavitation=True`), and a solve with
    `lift="lattice"`, whose strips have no lift correction."""
    if name is None:
        return None
    if name not in CURVES:
        raise refused("build", f"cavitation_loss={name!r}, give one of "
                      f"{', '.join(map(repr, CURVES))}, or None for no loss", site,
                      field="cavitation_loss", value=name)
    missing = [text for text, bad in (
        ("cavitation=True", check is None),
        ('a solve with lift="factors" or "coupled"', solve.lift == "lattice")) if bad]
    if check is None or missing:
        raise refused("build", f"cavitation_loss={name!r} needs {' and '.join(missing)}", site,
                      field="cavitation_loss", value=name)
    return CavitationLoss(lay, check, name, solve.density_kgm3)
