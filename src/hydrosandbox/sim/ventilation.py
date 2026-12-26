"""The start and the return of ventilation in a flight (ventilation design, 2026-12-25, sections 4
to 7). The load of a ventilated strip is in `solver.ventilation`; this module gives its input
(`AirInput`) for each step. The rule is on the host, one time for the two engines.

**Units.** Each strut is a unit. A foil is divided at its struts, so it has two halves with a tip
and, with two struts, a middle part. A foil with no strut is divided at mid-span (no source), but
not when it has one strip. The strut of a foil is that of a junction of the mesh. A strut with no
junction feeds each foil that is nearer to its lower end than one chord of the strut (no source;
the mast of the SiFly).

**The load.** `C` is the normal force coefficient of the wet area of the unit, from the circulation
of the last step (a lag of one step), above 0 toward the upper side. For a unit with air it is
that of the **wet flow**: a second flow state that starts at the first ventilated step and makes
each step with no air at the same motion and water (`sim.advance`). `h` is the deepest point of
the unit, `Fn_h = U / sqrt(g h)`.

**The start** needs an air path and a load above the limit. `sigma_v` is the vapour cavitation
number at the surface.

- `"mild"`: `C_16 = Fn_h^-0.5 (1 - exp(-sigma_v Fn_h))` (`damleystrnad2019` eq. 16).
- `"severe"`: `min(5 / Fn_h^2, C_16)` (`breslin1959`: above the first a cavity stays, and a small
  disturbance starts it).
- The path of a strut is the surface. The path of a foil part with a tip is a point less than
  `TIP_DEPTH` chord deep (`brentjes1964`).
- The path of each part of a foil is also its strut, when the strut is ventilated down to its
  lower end: the change is complete and its lowest strip is in the cavity. `"severe"`: the parts at
  the strut get the air with no test of their load. `"mild"`: only the part on the side of the
  strut with the air, above its own limit. No source tells which half gets the air.

**The return.** Between the start and the return the state stays (`martin1967`, `kozlowska2020`).

- A strut, `"severe"`: `C` below `(pi/3)^3 / (Fn_h + 0.5)^2` (`damleystrnad2019` eq. 17).
  `"mild"`: below `min(5 / Fn_h^2, C_16)`.
- A foil part, `"severe"`: no path, and each point `CLEAR_DEPTH` chords deep or more
  (`brentjes1964`). `"mild"`: no path, or choked.
- Choked (`elata1967` eq. 23): the path is the strut and `Fn_h <= 5 sqrt(C_CH)`,
  `C_CH = C_D sqrt(rho_air / rho) A / t^2`, with the drag coefficient and the area of the foil and
  the thickness of the strut. The part then gets no air from the strut until the strut starts again.

**The change** is a straight line over `CHANGE_CHORDS` chords of travel: `waid1968` (1.4 to 2.1
chords) and `aguiarferreira2026` (3.5 to 7 chords). The straight line has no source.

**`"auto"`** is `"severe"` in a sea and `"mild"` in calm water: eq. 16 is for calm water and a wave
is a disturbance. When a sea starts or ends while a unit has air, the setting stays until no unit
has air: the two settings have different wet faces, and a change in one step is a jump of the load.

Limits: a captive case, a prescribed march, a trim, a linear model and the straight wake of a low
speed (`sim.low_speed`) have no air. The path of a tip reads the plane of the step, not the local
sea. The air stays on the side where it started; when the load of a foil part changes sign, its
strips get the wet load by the law. The tests have sections of 12 % or less.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Strut
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.solver.drag_tables import strip_runs
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.cut import FOIL_CUTS_SURFACE_KIND
from hydrosandbox.solver.surface import Pose
from hydrosandbox.solver.ventilation import AirInput, strip_faces
from hydrosandbox.solver.wave_table import G_MS2

if TYPE_CHECKING:
    from hydrosandbox.sim.engines import EngineStep  # it imports the simulator, which imports this

__all__ = ["VENTILATION_ENDED_KIND", "VENTILATION_STARTED_KIND", "VENTILATION_WET_FAULT_KIND",
           "AirState", "FlightAir", "UnitAir", "flight_air", "surface_lines",
           "wet_fault_line"]

Array = NDArray[np.float64]
Setting = Literal["severe", "mild"]

VENTILATION_STARTED_KIND = Kind("ventilation_started")
"""The kind of the line of the step at which air goes to a unit. Its subject: the unit. Its number:
the load over the limit of the start."""
VENTILATION_ENDED_KIND = Kind("ventilation_ended")
"""The kind of the line of the step at which a unit starts to go back to the wet load. Its subject:
the unit. No number."""
VENTILATION_WET_FAULT_KIND = Kind("ventilation_wet_fault")
"""The kind of the line of a step whose wet flow has a fault. The flight goes on; the next step
reads the load of the ventilated flow in place of the wet load. No subject, no number."""

TIP_DEPTH: Final = 0.2
"""The depth (chords) above which a tip has an air path (`brentjes1964`: the full upper face
ventilates at 0.1 to 0.2 chord)."""
CLEAR_DEPTH: Final = 2.0
"""The depth (chords) from which a cavity of a foil with no path clears (`brentjes1964`: 1.5 to 2
chords; `wetzel1965` at 2 chords)."""
CHANGE_CHORDS: Final[Mapping[str, float]] = MappingProxyType({"severe": 2.0, "mild": 7.0})
"""The travel of the change (module docstring)."""
THICK: Final = 0.12
"""The largest thickness over chord of the tests of the load law."""
VAPOUR_MARGIN_PA: Final = 101325.0 - 1700.0
"""The pressure of the atmosphere (ISO 2533) minus that of the vapour of water at 15 degrees C."""
AIR_DENSITY_KGM3: Final = 1.225
"""ISO 2533 at sea level."""


def start_limits(froude: Array, sigma_v: Array) -> tuple[Array, Array]:
    """`(C_16, min(5 / Fn_h^2, C_16))` (module docstring) at `froude` above 0."""
    natural = (1.0 - np.exp(-sigma_v * froude)) / np.sqrt(froude)
    return natural, np.minimum(5.0 / froude**2, natural)


def late_return(froude: Array) -> Array:
    """`(pi/3)^3 / (Fn_h + 0.5)^2` (`damleystrnad2019` eq. 17)."""
    return (math.pi / 3.0) ** 3 / (froude + 0.5) ** 2


def choked(froude: float, drag_coefficient: float, area_m2: float, thickness_m: float,
           density_kgm3: float) -> bool:
    """True when the cavity of a foil on a ventilated strut closes (`elata1967` eq. 23)."""
    number = (max(drag_coefficient, 0.0) * math.sqrt(AIR_DENSITY_KGM3 / density_kgm3)
              * area_m2 / thickness_m**2)
    return froude <= 5.0 * math.sqrt(number)


@dataclass(frozen=True)
class UnitAir:
    """The ventilation of one unit at a step (`Outputs.ventilation`).

    - `air`: the part of the change that is done, from -1 to 1. Above 0: air on the upper side;
      below 0: on the lower side; 0: wet.
    - `load`: `C`, and `load_ratio`: `|C|` over the limit of the start. At 1 or more the unit
      ventilates if it has an air path.
    - `path`: where the air can come from: `"surface"`, `"strut"` or None.
    """

    air: float
    load: float
    load_ratio: float
    path: str | None


@dataclass(frozen=True, eq=False)
class AirState:
    """The ventilation state of a flight, U units. Its arrays are never written: `FlightAir.step`
    makes a new state, so the copies of a flight can share it.

    `on`: the unit has air or gets it. `side` (+1 upper, -1 lower). `amount` (0 to 1): the part of
    the change that is done. `blocked`: a choked foil part. `load`, `ratio`, `path` (0 none, 1 the
    surface, 2 a strut): the values of the last step."""

    on: NDArray[np.bool_]
    side: Array
    amount: Array
    blocked: NDArray[np.bool_]
    load: Array
    ratio: Array
    path: NDArray[np.int64]
    last: EngineStep | None = None
    """The loads of the last flow step."""
    wet: EngineStep | None = None
    """The loads of the last step of the wet flow (module docstring), or None with no air."""
    given: bool = False
    """True when the last step had an `AirInput`."""
    setting: Setting | None = None
    """The setting of the last step (`"auto"`: module docstring), or None before the first one."""


@dataclass(frozen=True)
class _Feed:
    """A foil part `foil` at a strut `strut` (unit numbers). `side`: the side of the strut on which
    the part is, +1 its upper side. `low`: the lowest strip of the strut. `thickness_m`: that of
    the strut there. `area_m2`: that of the whole foil. `part`: the foil in the layout."""

    foil: int
    strut: int
    side: float
    low: int
    thickness_m: float
    area_m2: float
    part: int


class FlightAir:
    """The ventilation rule of the flights of a craft (module docstring). Make it with
    `flight_air`."""

    def __init__(self, craft: Craft, mesh: Mesh, lay: Layout, solve: Solve) -> None:
        self.setting = solve.ventilation
        self.density_kgm3 = solve.density_kgm3
        self.dt_s = solve.dt_s
        self._lay = lay
        faces = strip_faces(craft, lay)
        self._faces = {"severe": faces, "mild": faces.flat()}
        self._area = lay.strip_chord_m * lay.strip_width_m
        parts = craft.lifting_parts()
        struts = [isinstance(part, Strut) for part in parts]
        cuts, joined = _joints(mesh, lay, struts)
        self.names: tuple[str, ...]
        self._make_units(lay, struts, cuts)
        self._make_points(lay)
        self._make_feeds(lay, struts, joined)
        thick = _thickness(lay)
        self._thick = np.array([thick[self._unit == u].max() for u in range(len(self.names))])
        for index, feed in enumerate(self._feeds):
            self._feeds[index] = replace(
                feed, thickness_m=float(thick[feed.low] * lay.strip_chord_m[feed.low]))
        self._last_angles: tuple[tuple[float, ...], tuple[Array, Array]] | None = None

    def _make_units(self, lay: Layout, struts: list[bool], cuts: dict[int, list[float]]) -> None:
        names: list[str] = []
        self._unit = np.zeros(len(lay.strip_part), dtype=np.int64)
        tips: list[bool] = []
        is_strut: list[bool] = []
        self._part_units: list[list[int]] = []
        self._cuts: dict[int, list[float]] = {}
        for p, name in enumerate(lay.part_names):
            strips = np.flatnonzero(lay.strip_part == p)
            if struts[p]:
                self._unit[strips] = len(names)
                self._part_units.append([len(names)])
                names.append(name)
                tips.append(False)
                is_strut.append(True)
                continue
            inner: list[float] = []
            eta = lay.strip_eta[strips]
            for cut in sorted({e for e in cuts.get(p, [0.5]) if 0.0 < e < 1.0}):
                # A cut stays only with a strip on each side of it. That of a strut is a line of
                # the lattice, so it always has them; mid-span of a foil with one strip has not.
                before = eta <= cut if not inner else (eta > inner[-1]) & (eta <= cut)
                if before.any() and (eta > cut).any():
                    inner.append(cut)
            self._cuts[p] = inner
            piece = np.searchsorted(np.array(inner), eta)
            count = len(inner) + 1
            at = [lay.strip_point[strips[piece == k]].mean(axis=0) for k in range(count)]
            words = _words(at)
            # An end of a foil that stands on a strut is no tip.
            ends = cuts.get(p, [])
            self._part_units.append([len(names) + k for k in range(count)])
            for k in range(count):
                self._unit[strips[piece == k]] = len(names)
                names.append(f"{name} {words[k]}".strip())
                tips.append((k == 0 and 0.0 not in ends) or (k == count - 1 and 1.0 not in ends))
                is_strut.append(False)
        self.names = tuple(names)
        self._tip = np.array(tips)
        self._strut = np.array(is_strut)
        units = len(names)
        self._chord = (np.bincount(self._unit, lay.strip_chord_m * self._area, units)
                       / np.bincount(self._unit, self._area, units))

    def _make_points(self, lay: Layout) -> None:
        """The four corners of each strip, in the order of the units, with the chord of the
        strip."""
        first = np.flatnonzero(lay.ring_chord_index == 0)
        lead = np.empty((len(lay.te_ring), 2, 3))
        lead[lay.ring_strip[first]] = lay.corners[first][:, :2]
        order = np.argsort(self._unit, kind="stable")
        self._rest = np.concatenate((lead, lay.te_nodes), axis=1)[order].reshape(-1, 3)
        self._group = np.repeat(lay.ring_group[lay.te_ring][order], 4)
        self._tip_chord = np.repeat(lay.strip_chord_m[order], 4)
        self._starts = 4 * np.searchsorted(self._unit[order], np.arange(len(self.names)))

    def _make_feeds(self, lay: Layout, struts: list[bool], joined: list[tuple[int, int, float]]
                    ) -> None:
        self._feeds: list[_Feed] = []
        for strut, foil, eta in joined:
            strips = np.flatnonzero(lay.strip_part == strut)
            low = int(strips[np.argmax(lay.strip_point[strips][:, 2])])
            normal = lay.normals[lay.te_ring[low]]
            units, inner = self._part_units[foil], self._cuts[foil]
            if eta in inner:
                near = units[inner.index(eta): inner.index(eta) + 2]
            else:  # the strut stands at an end of the foil
                near = [units[0] if eta <= 0.0 else units[-1]]
            for u in near:
                away = lay.strip_point[self._unit == u].mean(axis=0) - lay.strip_point[low]
                self._feeds.append(_Feed(
                    foil=u, strut=self._part_units[strut][0],
                    side=1.0 if float(away @ normal) >= 0.0 else -1.0, low=low, thickness_m=0.0,
                    area_m2=float(self._area[lay.strip_part == foil].sum()), part=foil))

    def start(self) -> AirState:
        """The state of a flight with no air."""
        units = len(self.names)
        none = np.zeros(units)
        off = np.zeros(units, dtype=np.bool_)
        return AirState(off, np.ones(units), none, off, none, none,
                        np.zeros(units, dtype=np.int64))

    def stop(self, state: AirState) -> tuple[AirState, tuple[HealthLine, ...]]:
        """The state of a step with the straight wake, which has no air, and a line for each unit
        of `state` that had air and had not started to return."""
        return self.start(), tuple(
            self._ended(u, "the straight wake of a low speed has no air")
            for u in np.flatnonzero(state.on).tolist())

    def units(self, state: AirState) -> Mapping[str, UnitAir]:
        """`state` by unit, for a reader."""
        return MappingProxyType({
            name: UnitAir(float(state.side[u] * state.amount[u]), float(state.load[u]),
                          float(state.ratio[u]), (None, "surface", "strut")[int(state.path[u])])
            for u, name in enumerate(self.names)})

    def _depths(self, angles: Mapping[Signal, float], pose: Pose) -> Array:
        """The depth of the points of `_make_points`."""
        lay = self._lay
        key = tuple(float(angles.get(s, 0.0)) for s in lay.joint_signals)
        if self._last_angles is None or self._last_angles[0] != key:
            joints = dict(zip(lay.joint_signals, key, strict=True))
            made: list[Any] = [lay.frames.motion_arrays(f, joints) for f in lay.group_frames]
            self._last_angles = (key, (np.array([m[0] for m in made]),
                                       np.array([m[1] for m in made])))
        rotation, position = self._last_angles[1]
        down = pose.down @ rotation  # (G, 3): the down vector in the axes of each group
        return (pose.z0_m + (position @ pose.down)[self._group]
                + np.einsum("ij,ij->i", self._rest, down[self._group]))

    def step(self, state: AirState, nu: Array, angles: Mapping[Signal, float], pose: Pose,
             in_sea: bool) -> tuple[AirState, AirInput | None, tuple[HealthLine, ...]]:
        """The state of the next flow step at `nu`, `angles` and the plane `pose`, its `AirInput`
        (None: no strip has air) and the lines of the units that start or return. `state.last`
        has the loads of the last step; with none the units stay as they are."""
        last = state.last
        if last is None or last.drag is None or last.strip_wet is None:
            return state, None, ()
        moving = bool(state.on.any() or state.amount.any())
        setting: Setting = (self.setting if self.setting != "auto"  # type: ignore[assignment]
                            else state.setting if moving and state.setting is not None
                            else "severe" if in_sea else "mild")
        units = len(self.names)
        cl = last.drag.strip_cl
        if state.wet is not None and state.wet.drag is not None:
            cl = np.where((state.on | (state.amount > 0.0))[self._unit], state.wet.drag.strip_cl,
                          cl)
        speed = last.drag.strip_speed_ms
        wet = self._area * last.strip_wet
        dynamic = wet * speed * speed
        weight = np.bincount(self._unit, dynamic, units)
        area = np.bincount(self._unit, wet, units)
        depths = self._depths(angles, pose)
        deep = np.maximum.reduceat(depths, self._starts)
        in_water = (weight > 0.0) & (area > 0.0) & (deep > 0.0)
        safe = np.where(in_water, 1.0, 0.0)
        load = np.bincount(self._unit, dynamic * cl, units) / np.where(in_water, weight, 1.0) * safe
        velocity = np.sqrt(np.where(in_water, weight, 1.0) / np.where(in_water, area, 1.0))
        froude = velocity / np.sqrt(G_MS2 * np.where(in_water, deep, 1.0))
        natural, closure = start_limits(
            froude, VAPOUR_MARGIN_PA / (0.5 * self.density_kgm3 * velocity**2))
        limit = natural if setting == "mild" else closure
        ratio = np.abs(load) / limit * safe
        surface = in_water & np.where(
            self._strut, np.minimum.reduceat(depths, self._starts) < 0.0,
            self._tip & (np.minimum.reduceat(depths - TIP_DEPTH * self._tip_chord, self._starts)
                         < 0.0))
        path = surface.astype(np.int64)
        if not moving and not np.any(surface & (ratio > 1.0)):
            # The usual step: nothing has air and nothing starts.
            out = replace(state, load=load, ratio=ratio, path=path, given=False,
                          setting=setting)
            return out, self._dry_input(state, setting), ()

        on, side, blocked = state.on.copy(), state.side.copy(), state.blocked.copy()
        lines: list[HealthLine] = []

        def begin(u: int, cause: str) -> None:
            on[u], side[u] = True, 1.0 if load[u] >= 0.0 else -1.0
            lines.append(self._started(u, float(load[u]), float(limit[u]), setting, cause,
                                       side[u]))

        def end(u: int, cause: str) -> None:
            on[u] = False
            lines.append(self._ended(u, cause))

        back = late_return(froude) if setting == "severe" else closure
        for u in np.flatnonzero(self._strut).tolist():
            if on[u]:
                if not in_water[u] or not surface[u]:
                    end(u, "the strut does not go through the surface")
                elif side[u] * load[u] < back[u]:
                    end(u, f"the wet load {load[u]:.3f} is below the limit {back[u]:.3f}")
            elif surface[u] and ratio[u] > 1.0 and self._free(state, u, load[u]):
                begin(u, "the surface")
                for feed in self._feeds:
                    if feed.strut == u:
                        blocked[feed.foil] = False
        cause = {}
        for feed in self._feeds:
            s, u = feed.strut, feed.foil
            down = on[s] and state.on[s] and state.amount[s] >= 1.0 and in_water[u] and (
                on[u] or (last.air_margin is not None and last.air_margin[feed.low] > 0.0))
            if not down or (setting == "mild" and (feed.side != side[s] or blocked[u])):
                continue
            if setting == "mild" and choked(float(froude[u]), self._drag_of(last, feed, nu),
                                            feed.area_m2, feed.thickness_m, self.density_kgm3):
                blocked[u] = True
                continue
            if path[u] == 0:
                path[u], cause[u] = 2, self.names[s]
        shallow = np.minimum.reduceat(depths - CLEAR_DEPTH * self._tip_chord, self._starts) < 0.0
        for u in np.flatnonzero(~self._strut).tolist():
            if on[u]:
                if not in_water[u]:
                    end(u, "it is out of the water")
                elif path[u] == 0 and not (setting == "severe" and shallow[u]):
                    end(u, "the foil cavity is choked" if blocked[u] else "it has no air path")
            elif path[u] and self._free(state, u, load[u]) and (
                    ratio[u] > 1.0 or (setting == "severe" and path[u] == 2)):
                begin(u, cause.get(u, "the surface"))
        travel = velocity * self.dt_s / (CHANGE_CHORDS[setting] * self._chord)
        amount = np.where(in_water, np.clip(state.amount + np.where(on, travel, -travel), 0.0, 1.0),
                          0.0)
        made = replace(state, on=on, side=side, amount=amount, blocked=blocked, load=load,
                       ratio=ratio, path=path, given=False, setting=setting)
        if not amount.any():
            return made, self._dry_input(state, setting), tuple(lines)
        air = AirInput((side * amount)[self._unit], self._faces[setting])
        return replace(made, given=True), air, tuple(lines)

    def _dry_input(self, state: AirState, setting: Setting) -> AirInput | None:
        """One step with no air on each strip after the last ventilated step: it puts the
        corrections of the flow state back to 0 (`solver.ventilation.air_pass`)."""
        if not state.given:
            return None
        return AirInput(np.zeros(len(self._unit)), self._faces[setting])

    @staticmethod
    def _free(state: AirState, u: int, load: float) -> bool:
        """A unit starts on another side only when its last cavity is gone."""
        return state.amount[u] == 0.0 or state.side[u] * load >= 0.0

    def _drag_of(self, last: EngineStep, feed: _Feed, nu: Array) -> float:
        """The drag coefficient of the foil of `feed` in the last step, on its whole area."""
        force = np.asarray(last.part_wrench)[feed.part, :3].copy()
        if last.drag is not None:
            force += last.drag.part_wrench[feed.part, :3]
        speed = float(np.linalg.norm(nu[:3]))
        drag = -float(force @ nu[:3]) / speed
        return drag / (0.5 * self.density_kgm3 * speed**2 * feed.area_m2)

    def _ended(self, u: int, cause: str) -> HealthLine:
        return VENTILATION_ENDED_KIND.line(
            f"{self.names[u]}: the ventilation ends: {cause}", subject=(self.names[u],))

    def _started(self, u: int, load: float, limit: float, setting: str, cause: str, side: float
                 ) -> HealthLine:
        name = self.names[u]
        thick = ("" if self._thick[u] <= THICK + 1e-3 else
                 f"; its section is {100.0 * self._thick[u]:.0f} % thick and the tests of the load "
                 f"law have {100.0 * THICK:.0f} % or less")
        return VENTILATION_STARTED_KIND.line(
            f"{name}: air goes to its {'upper' if side > 0 else 'lower'} side from {cause}: the "
            f"wet load {load:.3f}, the {setting} limit {limit:.3f}{thick}",
            subject=(name,), number=abs(load) / limit)


def _words(at: list[Array]) -> list[str]:
    """The words of the parts of a foil with the centres `at`."""
    if len(at) == 1:
        return [""]
    port = at[0][1] <= at[-1][1]
    ends = ("port half", "starboard half") if port else ("starboard half", "port half")
    middle = (["middle"] if len(at) == 3 else [f"middle {k}" for k in range(1, len(at) - 1)])
    return [ends[0], *(middle if len(at) > 2 else []), ends[1]]


def _place(eta: Array, line: int) -> float:
    """The `eta` of the line `line` of a foil. The first and the last line are the ends, 0 and 1:
    at a free tip the outermost line is inside the tip, and no strip is outside of it."""
    return 0.0 if line == 0 else 1.0 if line == len(eta) - 1 else float(eta[line])


def _joints(mesh: Mesh, lay: Layout, struts: list[bool]
            ) -> tuple[dict[int, list[float]], list[tuple[int, int, float]]]:
    """The places of the struts on each foil, and `(strut, foil, eta)` for each pair (module
    docstring, "Units")."""
    index = {name: p for p, name in enumerate(lay.part_names)}
    pairs: list[tuple[int, int, float]] = []
    for item in mesh.junctions:
        a, b = index[item.part], index[item.other]
        if struts[a] and not struts[b]:
            pairs.append((a, b, _place(lay.lattice_of(b).eta, item.line)))
        elif struts[b] and not struts[a]:
            pairs.append((b, a, float(item.end)))
    pairs = list(dict.fromkeys(pairs))  # an end on an end has two junctions
    known = {strut for strut, _, _ in pairs}
    for p, is_strut in enumerate(struts):
        if not is_strut or p in known:
            continue
        nodes = lay.lattice_of(p).nodes
        end = nodes[0] if nodes[0][:, 2].max() > nodes[-1][:, 2].max() else nodes[-1]
        reach = float(np.linalg.norm(end[-1] - end[0]))
        for q, other in enumerate(struts):
            if other:
                continue
            foil = lay.lattice_of(q)
            gaps = np.linalg.norm(foil.nodes[:, :, None] - end[None, None], axis=-1)
            if float(gaps.min()) <= reach:
                line = int(np.unravel_index(int(gaps.argmin()), gaps.shape)[0])
                pairs.append((p, q, _place(foil.eta, line)))
    cuts: dict[int, list[float]] = {}
    for _, foil, eta in pairs:
        cuts.setdefault(foil, []).append(eta)
    return cuts, pairs


def _thickness(lay: Layout) -> Array:
    """The largest thickness over chord of the section of each strip."""
    x = np.linspace(0.0, 1.0, 101)
    out = np.zeros(len(lay.strip_part))
    known: dict[Any, float] = {}
    for p in range(len(lay.part_names)):
        for s, run, mix in strip_runs(lay, p):
            for airfoil in (run.airfoil_from, run.airfoil_to):
                if airfoil not in known:
                    known[airfoil] = float(np.max(airfoil.thickness(x)))
            out[s] = (1.0 - mix) * known[run.airfoil_from] + mix * known[run.airfoil_to]
    return out


def surface_lines(lines: tuple[HealthLine, ...]) -> tuple[HealthLine, ...]:
    """The lines of an engine step for a flight with a ventilation rule: `cut.FOIL_CUTS_SURFACE`
    without its words that ventilation is not modelled."""
    return tuple(
        replace(line, text=f"lifting foil {', '.join(line.subject)} cuts the surface")
        if line.kind == FOIL_CUTS_SURFACE_KIND else line for line in lines)


def wet_fault_line(lines: tuple[HealthLine, ...]) -> HealthLine:
    """The line of a step whose wet flow has a fault with the engine lines `lines`."""
    return VENTILATION_WET_FAULT_KIND.line(
        "the wet flow of the ventilation has a fault; the next step reads the load of the "
        "ventilated flow in its place, so a part can return too early: "
        + "; ".join(line.text for line in lines))


def flight_air(craft: Craft, mesh: Mesh, lay: Layout, solve: Solve) -> FlightAir | None:
    """The rule of the flights of a build, or None with `ventilation="off"`. The load law needs
    section tables, `lift` not `"lattice"` and a free surface: with one of them missing `"auto"`
    gives None, and `"severe"` and `"mild"` are refused (`InvalidDefinition`)."""
    if solve.ventilation == "off":
        return None
    missing = [text for text, bad in (
        ("section tables (tables)", solve.tables is None),
        ('lift="factors" or "coupled"', solve.lift == "lattice"),
        ('free_surface="image" or "wave"', solve.free_surface == "none")) if bad]
    if missing:
        if solve.ventilation == "auto":
            return None
        raise refused("build", f"ventilation={solve.ventilation!r} needs {', '.join(missing)}",
                      solve.declared_at, field="ventilation", value=solve.ventilation)
    return FlightAir(craft, mesh, lay, solve)
