"""The start and the return of ventilation in a flight (`Solve.ventilation="on"`; design
2026-12-26, sections 4 to 6). The load of a ventilated strip is in `solver.ventilation` and the
limits are in `sim.ventilation_limits`; this module gives the input of the load law (`AirInput`)
for each step. The rule is on the host, one time for the two engines.

**Units.** Each strut is a unit. A foil is divided at its struts, so it has two halves with a tip
and, with two struts, a middle part. A foil with no strut is divided at mid-span (no source), but
not when it has one strip. The strut of a foil is that of a junction of the mesh. A strut with no
junction feeds each foil that is nearer to its lower end than one chord of the strut (no source;
the mast of the SiFly).

**The angle** of a unit is the mean over its wet area of the angle of the water to the strip, from
the motion of the body and the sea at the joint angles of the step, with no induced velocity. Above
0 the water goes toward the upper side, so the low pressure is there. The engine lays all the strips
of a strut that goes through the surface between its lower end and the plane (`reference.cut` rule
2), and the angle is read at these places. The dry strips of a foil have no weight.

- A strut: the angle to its chord line (the yaw angle of a strut in a tank).
- A foil part: the angle to its zero-lift line: minus `alpha_0p`, plus `tau_p` times the angle of
  a flap (`lift_tables.strip_potential`), plus the angle of a moving panel.
- It is the angle to a **line**, -90 to 90 degrees: with the water from the trailing edge it goes
  to 0 again. So the side does not jump when a boat goes backward (choice; no test).

**The load.** `C` is the normal force coefficient of the wet area of the unit, from the circulation
of the last step (a lag of one step), above 0 toward the upper side. For a unit with air it is
that of the **wet flow**: a second flow state that starts at the first ventilated step and makes
each step with no air at the same motion and water (`sim.advance`). `h` is the deepest point of
the unit, `c` its mean chord, `Fn_h = U / sqrt(g h)`, `Fr_c = U / sqrt(g c)`. The side of the air
is the sign of the angle.

**A strut** has a path when it goes through the plane of the step.

- It starts with a path, an angle above `strut_start_angle` and
  `Fn_h > START_MARGIN strut_return_froude(C, h/c)`, with `C` toward the side of the angle.
- It returns when `Fn_h < strut_return_froude(C, h/c)` with `C` toward its air (always when that
  is 0 or below), or with no path.

The air of a tip stops at the strut: `hauville2024` and `bot2025` saw it go along the wing to the
mast, and 11 of their 11 measured lifts are nearer to air on one half than on the whole wing. The
two have a fuselage at the joint; there is no test of a joint without one.

**A foil part at its tip** has a path when its highest point is more than `TIP_OUT` of the
largest strip chord of the whole foil above the plane and the line between its ends is less than
`STEEP_RAD` from the plane. It starts with an angle above `tip_start_angle`. The whole foil is the
lifting part before the cuts at the struts. A foil that is two mirrored lifting parts has the same
largest chord in each, so the rule does not look for the other part.

**A foil part whose tip is near the surface** also has a path when its highest point is not above
`TIP_OUT` (design 2026-12-27, sections 3 and 5.1). The rule has two steps:

1. Air can reach the tip vortex when `vortex_reach(Fr_c, C, h/c) > 1` (the part is **near**). Here
   `C` is the load toward the low-pressure side, `h` the depth of the highest corner of the free
   end and `c` the mean chord of the part. With no lift there is no vortex. This step gives a line
   one time for each approach, and has no effect on the forces.
2. The air covers the part when it is near, its heel is below `STEEP_RAD` and its angle is above
   `COVER_RAD`. Then it has a path and starts. The start limit of a near part in place of
   `tip_start_angle` is `COVER_RAD`.

**A foil part at a strut** gets the air of the strut when the strut is ventilated down to its lower
end (the change is complete and its lowest strip is in the cavity), the part is on the side of the
strut with the air (the photos of `duncan2023` show one half; the other one is not in the
picture), its angle is above `START_MARGIN tip_return_angle`
(so there is a loop between the start and the return) and the cavity is not choked. A strut whose
lower end has a fairing (`Strut.faired_ends`) gives no air to the foil: `duncan2023` saw air on the
foil in 14 cases, none with a bulb at the joint (4.5 m/s or less). 12 of the 14 had a wire on the
strut and a water spray to start the air; the count of such runs with the bulb is not given. That
it stops all air at each speed is a choice.
Choked (`elata1967` eq. 23): `Fn_h <= 5 sqrt(C_CH)`,
`C_CH = C_D sqrt(rho_air / rho) A / t^2`, with the drag coefficient and the area of the foil and
the thickness of the strut. The part then gets no air from the strut until the strut starts again.

**A foil part returns** when its angle toward its air is below `tip_return_angle`, or out of the
water, or when its air has no source:

- air from a strut: the strut has no more air or the cavity is choked, and the tip has no path.
  With a path at the tip the part keeps its air, and from then on it is air from the surface;
- air from the surface: no path, and each point `CLEAR_DEPTH` or more deep, in the largest
  strip chord of the whole foil.

**Air started by the user** (`StartAir`; design 2026-12-27, section 5.1). The air goes to one unit
at the given step with no look at the start limits, and it is air from the surface. The rules above
for the return then apply from that same step: a unit that cannot keep the air gets a line of the
start and a line of the end. There is no path from a foil to its strut (no source): the user starts
the air of a strut as a unit of its own. The line says that the user started it, because it is no
prediction of a start.

**The change** takes `CHANGE_TRAVEL` chords of travel, for the start and the return. The state has
the linear part of it (`AirState.amount`); the load law and `UnitAir.air` get its `change_shape`.
Near the end of the change the load of a strut goes 10 to 13 % of the wet load below its final
value (0012 and 4412 at 25 degrees); no test confirms this.

Limits: a captive case, a prescribed march, a trim, a linear model and the straight wake of a low
speed (`sim.low_speed`) have no air. The paths read the plane of the step, not the local sea. The
start of a strut is for a clean, smooth surface: a rough one starts at half the angle or less, and
only `UnitAir.stay_ratio` tells that. The angle of an aft foil has no downwash of the front foil,
so its start is early. The air of a tip vortex covers a foil by a law of calm water, from few
points. Above `TIP_OUT` only `tip_start_angle` applies. So below `Fr_c` 4, where it is more than
`COVER_RAD`, a tip at the surface starts at a smaller angle than a tip far out of the water. A foil
end that is joined to another foil counts as a free tip. The free end is the outermost line of the
lattice, which is a little inside the real tip, so the depth there is a little too large or too
small. The other limits are in `docs/validation/ventilation.md`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_type, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import END_NAMES, Foil, Strut
from hydrosandbox.handles import Signal
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sim.ventilation_limits import (
    COVER_RAD,
    START_MARGIN,
    STEEP_RAD,
    TIP_OUT,
    strut_return_froude,
    strut_start_angle,
    tip_return_angle,
    tip_start_angle,
    vortex_reach,
)
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.lift_tables import strip_frames, strip_potential
from hydrosandbox.solver.reference.cut import FOIL_CUTS_SURFACE_KIND, WET_SPAN_FLOOR
from hydrosandbox.solver.sea_step import SeaStep, water_velocity
from hydrosandbox.solver.surface import Pose
from hydrosandbox.solver.ventilation import (
    THICK,
    THICK_ABOVE,
    AirInput,
    strip_faces,
    strip_thickness,
)
from hydrosandbox.solver.wave_table import G_MS2

if TYPE_CHECKING:
    from hydrosandbox.sim.engines import EngineStep  # it imports the simulator, which imports this

__all__ = ["VENTILATION_ENDED_KIND", "VENTILATION_NEAR_KIND", "VENTILATION_STARTED_KIND",
           "VENTILATION_WET_FAULT_KIND", "AirState", "FlightAir", "StartAir", "UnitAir",
           "change_shape", "flight_air", "surface_lines", "wet_fault_line"]

Array = NDArray[np.float64]

VENTILATION_STARTED_KIND = Kind("ventilation_started")
"""The kind of the line of the step at which air goes to a unit. Its subject: the unit. Its number:
the angle over the limit of the start (below 1 only when the user started the air)."""
VENTILATION_ENDED_KIND = Kind("ventilation_ended")
"""The kind of the line of the step at which a unit starts to go back to the wet load. Its subject:
the unit. No number."""
VENTILATION_NEAR_KIND = Kind("ventilation_near")
"""The kind of the line of the step at which a foil part with no air becomes near: air can reach its
tip vortex. The next line comes only after the part was not near. A part that starts in the same
step has only the line of the start. Its subject: the unit. Its number: `UnitAir.reach`."""
VENTILATION_WET_FAULT_KIND = Kind("ventilation_wet_fault")
"""The kind of the line of a step whose wet flow has a fault. The flight goes on; the next step
reads the load of the ventilated flow in place of the wet load. No subject, no number."""

CLEAR_DEPTH: Final = 2.0
"""The depth, in the largest strip chord of the whole foil, from which a cavity of a foil part with
no path clears (`brentjes1964`: 1.5 to 2 chords; `wetzel1965` at 2 chords). The largest chord is a
choice: it is that of `TIP_OUT`. `Fr_c` has the mean chord of the part."""
CHANGE_TRAVEL: Final = 3.5
"""The travel (chords) of the change from wet to ventilated and back. No source (choice): between
the measured 1.4 to 2.1 (`waid1968`) and 3.5 to 7 (`aguiarferreira2026`)."""
SEA_PLACES: Final = (0.21, 0.79)
"""The angle reads the sea at two strips of each lifting part, at these shares of its strips, with a
straight line through them (choice: the cost of a step). They are the two Gauss points, so the mean
over a part is nearly that of all strips: the largest error of the angle of a unit of the reference
boat in a sea of 0.25 m and 2 s is 0.10 degrees for a foil half (with the boat 0.3 m up) and 0.03
degrees for a strut."""
_NEXT, _LAST = (1, 2, 0), (2, 0, 1)
"""The axes of a vector product: `(a x b)_i = a_next b_last - a_last b_next`."""
VAPOUR_MARGIN_PA: Final = 101325.0 - 1700.0
"""The pressure of the atmosphere (ISO 2533) minus that of the vapour of water at 15 degrees C."""
AIR_DENSITY_KGM3: Final = 1.225
"""ISO 2533 at sea level."""


def change_shape(amount: Array) -> Array:
    """The part of the air that the load law gets at the linear part `amount` (0 to 1) of the
    change: `s^2 (3 - 2 s)`, with a slope of 0 at the two ends. No source (choice): with a straight
    line the load depends on the time step at the end of the change."""
    return amount * amount * (3.0 - 2.0 * amount)


def choked(froude: float, drag_coefficient: float, area_m2: float, thickness_m: float,
           density_kgm3: float) -> bool:
    """True when the cavity of a foil on a ventilated strut closes (`elata1967` eq. 23)."""
    number = (max(drag_coefficient, 0.0) * math.sqrt(AIR_DENSITY_KGM3 / density_kgm3)
              * area_m2 / thickness_m**2)
    return froude <= 5.0 * math.sqrt(number)


@dataclass(frozen=True)
class StartAir:
    """Air that the user starts on one unit at a step (`Simulator.advance`, `start_air`).

    - `unit`: a name of `Simulator.air_units`: a strut or a part of a foil.
    - `side`: `"upper"` or `"lower"`. None: the low-pressure side at the step, from the sign of the
      angle. `"upper"` is the upper side of the section. On a strut it is the port or the starboard
      side, by the order of the sections of the strut: `Simulator.air_sides` gives the two words.

    It is not a prediction of a start. The air stays or goes away by the rules of
    `sim.ventilation`: a unit that cannot keep it gives a line of the start and a line of the end in
    the same step."""

    unit: str
    side: Literal["upper", "lower"] | None = None

    def __post_init__(self) -> None:
        site = caller_site()
        check_type("StartAir", "unit", self.unit, str, site)
        if self.side not in ("upper", "lower", None):
            raise refused("StartAir", f'side={self.side!r}, give "upper" or "lower" (or None: the '
                          "low-pressure side)", site, field="side", value=self.side)


@dataclass(frozen=True)
class UnitAir:
    """The ventilation of one unit at a step (`Outputs.ventilation`).

    - `air`: the part of the air in the load, from -1 to 1 (`change_shape`). Above 0: air on the
      upper side; below 0: on the lower side; 0: wet.
    - `load`: `C`, the wet load coefficient, above 0 toward the upper side.
    - `start_ratio`: the size of the angle over its start limit. Above 1 the air starts, if there is
      a path and, on a strut, if the air can stay.
    - `stay_ratio`: above 1 air can stay if something starts it. A strut: `Fn_h` over that of the
      return (0 when the load is not toward the angle, or the air). A foil part: the
      angle over that of the return (with air: the angle toward the air, 0 when it is not).
    - `path`: where the air can come from: `"surface"`, `"strut"` or None. A near tip that is not
      above `TIP_OUT` has the path `"surface"` only when its air covers the part (`start_ratio`
      above 1, heel below `STEEP_RAD`).
    - `reach`: above 1, air can reach the tip vortex of a foil part (`vortex_reach`; `inf` with lift
      and the tip at the surface or out of the water). 0 for a strut, for a middle part and with no
      load toward the low-pressure side. It has no effect on the forces without the angle.
    - `by_user`: the user started the air (`StartAir`); True until the air is 0 or the rule
      starts the unit again.
    """

    air: float
    load: float
    start_ratio: float
    stay_ratio: float
    path: str | None
    reach: float
    by_user: bool


@dataclass(frozen=True, eq=False)
class AirState:
    """The ventilation state of a flight, U units. Its arrays are never written: `FlightAir.step`
    makes a new state, so the copies of a flight can share it.

    `on`: the unit has air or gets it. `side` (+1 upper, -1 lower). `amount` (0 to 1): the part
    of the travel of the change that is done, linear. `blocked`: a choked foil part. `origin`:
    where the air of the unit came from (0 none, 1 the surface, 2 a strut). `load`, `start`,
    `stay` (the two ratios of `UnitAir`), `path` (the numbers of `origin`) and `reach`: the values
    of the last step. `near`: `reach` is above 1, also for a unit with air. `user`: the user started
    the air of the unit, and it is not 0 yet."""

    on: NDArray[np.bool_]
    side: Array
    amount: Array
    blocked: NDArray[np.bool_]
    origin: NDArray[np.int64]
    load: Array
    start: Array
    stay: Array
    path: NDArray[np.int64]
    reach: Array
    near: NDArray[np.bool_]
    user: NDArray[np.bool_]
    last: EngineStep | None = None
    """The loads of the last flow step."""
    wet: EngineStep | None = None
    """The loads of the last step of the wet flow (module docstring), or None with no air."""
    given: bool = False
    """True when the last step had an `AirInput`."""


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


class _Legs:
    """The lattices of the L struts for the cut at the plane, in the rest axes of their groups. A
    strut has its node lines from its lower end at rest (the root) to its top.

    `edges` (N, 2 L, 3): the leading panel nodes of each strut, then the trailing ones; a strut with
    fewer node lines has its top line again. `eta`, `length_m` (N, 2 L): the span parameter and the
    length along the edge, from the root. `ends` (E, 3): the ring nodes and the panel nodes of the
    root of each strut, then those of the top of each; `starts` (2 L,): the first of each.
    `floor_m` (L,): the least wet span. `strips` (K,): the strips of the struts; `line`, `leg` (K,):
    the node line at the root side of each, and its strut. `group` (L,)."""

    def __init__(self, lay: Layout, struts: list[int]) -> None:
        self.count = len(struts)
        lattices = [lay.lattice_of(p) for p in struts]
        most = max((len(lattice.eta) for lattice in lattices), default=0)
        edges, eta, floor, group = [], [], [], []
        strips, line, leg = [], [], []
        ends: list[list[Array]] = [[], []]
        for k, (part, lattice) in enumerate(zip(struts, lattices, strict=True)):
            rows = np.flatnonzero(lay.strip_part == part)
            nodes = np.asarray(lattice.nodes, dtype=np.float64)
            # The corners of a ring: `[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]`.
            ring = lay.corners[lay.ring_part == part].reshape(len(rows), -1, 4, 3)
            sides = [np.concatenate((nodes[at], ring[at, :, ahead], ring[at, -1:, behind]))
                     for at, ahead, behind in ((0, 0, 3), (-1, 1, 2))]
            order = np.arange(len(nodes))
            if nodes[0, :, 2].max() < nodes[-1, :, 2].max():
                order, rows, sides = order[::-1], rows[::-1], sides[::-1]
            order = np.append(order, np.full(most - len(order), order[-1]))
            edges.append(nodes[order][:, [0, -1]])
            eta.append(np.abs(np.asarray(lattice.eta)[order] - lattice.eta[order[0]]))
            for side, points in zip(ends, sides, strict=True):
                side.append(points)
            floor.append(WET_SPAN_FLOOR * float(lay.strip_width_m[rows].min()))
            group.append(int(lay.ring_group[lay.te_ring[rows[0]]]))
            strips += rows.tolist()
            line += range(len(rows))
            leg += [k] * len(rows)
        self.strips, self.line = np.array(strips, dtype=np.int64), np.array(line, dtype=np.int64)
        self.leg, self.group = np.array(leg, dtype=np.int64), np.array(group, dtype=np.int64)
        if not struts:
            return
        self.edges = np.stack(edges, axis=1).transpose(0, 2, 1, 3).reshape(most, -1, 3)
        self.eta = np.tile(np.stack(eta, axis=1), 2)
        step = np.linalg.norm(np.diff(self.edges, axis=0), axis=-1)
        self.length_m = np.concatenate((np.zeros((1, step.shape[1])), np.cumsum(step, axis=0)))
        self.ends = np.concatenate(ends[0] + ends[1])
        sizes = [len(points) for points in ends[0] + ends[1]]
        self.starts = np.concatenate(([0], np.cumsum(sizes)[:-1]))
        self.floor_m = np.array(floor)
        self.edge_group = np.tile(self.group, 2)
        self.end_group = np.repeat(self.edge_group, sizes)
        self.columns = np.arange(2 * self.count)

    def points(self, down: Array, z0_m: Array) -> tuple[NDArray[np.bool_], Array] | None:
        """For each strip of `strips`: True when the engine lays its strut out between the root and
        the plane, and its point there (K, 3), in the rest axes. None when no strut is laid out.
        `down` (G, 3), `z0_m` (G,): the plane in the axes of the groups.

        The rule is that of `reference.cut` rules 2 and 9 (`tests/sim/test_ventilation.py`
        compares the points): the waterline of an edge is linear in `eta` between two node lines,
        and the node lines keep their relative places between the root and the waterline. A strut
        with its top in the water, with its root out of the water or with less than the least wet
        span is not laid out. One difference: the engine also lays out a strut whose upper end at
        rest is the one in the water (a boat upside down); here it keeps its rest points."""
        if not self.count:
            return None
        end = np.einsum("ij,ij->i", self.ends, down[self.end_group]) + z0_m[self.end_group]
        least = np.minimum.reduceat(end, self.starts)
        root, top = least[:self.count], least[self.count:]
        laid = (root >= self.floor_m) & (root > 0.0) & (top <= 0.0)
        if not laid.any():
            return None
        depth = np.einsum("nij,ij->ni", self.edges, down[self.edge_group]) + z0_m[self.edge_group]
        above = depth < 0.0
        crossed = above.any(axis=0)
        after = np.maximum(above.argmax(axis=0), 1)
        columns = self.columns
        d0, d1 = depth[after - 1, columns], depth[after, columns]
        share = np.where(crossed, d0 / np.where(crossed, d0 - d1, 1.0), 0.0)

        def at_plane(values: Array) -> Array:
            low = values[after - 1, columns]
            return np.where(crossed, low + share * (values[after, columns] - low), values[-1])

        span = at_plane(self.length_m)
        laid &= (np.maximum(span[:self.count], span[self.count:]) >= self.floor_m) & (
            crossed[:self.count] | crossed[self.count:])
        eta = self.eta * (at_plane(self.eta) / self.eta[-1])
        k = np.minimum((self.eta[1:-1, None] <= eta).sum(axis=0), len(eta) - 2)
        e0 = self.eta[k, columns]
        part = (eta - e0) / np.maximum(self.eta[k + 1, columns] - e0, 1e-300)
        low = self.edges[k, columns]
        nodes = low + part[..., None] * (self.edges[k + 1, columns] - low)
        quarter = 0.75 * nodes[:, :self.count] + 0.25 * nodes[:, self.count:]
        middle = 0.5 * (quarter[:-1] + quarter[1:])
        return laid[self.leg], middle[self.line, self.leg]


class FlightAir:
    """The ventilation rule of the flights of a craft (module docstring). Make it with
    `flight_air`."""

    def __init__(self, craft: Craft, mesh: Mesh, lay: Layout, solve: Solve) -> None:
        self.density_kgm3 = solve.density_kgm3
        self.dt_s = solve.dt_s
        self._lay = lay
        self._faces = strip_faces(craft, lay)
        self._area = lay.strip_chord_m * lay.strip_width_m
        parts = craft.lifting_parts()
        struts = [isinstance(part, Strut) for part in parts]
        cuts, joined = _joints(mesh, lay, struts)
        self.names: tuple[str, ...]
        self._make_units(lay, struts, cuts)
        self._make_points(lay)
        self._make_angles(lay)
        self._legs = _Legs(lay, np.flatnonzero(struts).tolist())
        self._make_feeds(lay, parts, joined)
        thick = strip_thickness(lay)
        self._thick = np.array([thick[self._unit == u].max() for u in range(len(self.names))])
        for index, feed in enumerate(self._feeds):
            self._feeds[index] = replace(
                feed, thickness_m=float(thick[feed.low] * lay.strip_chord_m[feed.low]))
        self.strip_unit = self._unit.view()  # (S,): the unit of each strip, read-only
        self.strip_unit.flags.writeable = False
        self._last_angles: tuple[tuple[float, ...], tuple[Array, Array]] | None = None

    def _make_units(self, lay: Layout, struts: list[bool], cuts: dict[int, list[float]]) -> None:
        names: list[str] = []
        self._unit = np.zeros(len(lay.strip_part), dtype=np.int64)
        tips: list[tuple[bool, bool]] = []
        is_strut: list[bool] = []
        self._part_units: list[list[int]] = []
        self._cuts: dict[int, list[float]] = {}
        for p, name in enumerate(lay.part_names):
            strips = np.flatnonzero(lay.strip_part == p)
            if struts[p]:
                self._unit[strips] = len(names)
                self._part_units.append([len(names)])
                names.append(name)
                tips.append((False, False))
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
                tips.append((k == 0 and 0.0 not in ends, k == count - 1 and 1.0 not in ends))
                is_strut.append(False)
        self.names = tuple(names)
        self._free_ends = np.array(tips)  # (U, 2): the ends of each unit that are tips
        self._tip = self._free_ends.any(axis=1)
        self._strut = np.array(is_strut)
        units = len(names)
        self._chord = (np.bincount(self._unit, lay.strip_chord_m * self._area, units)
                       / np.bincount(self._unit, self._area, units))
        # Of the whole part, for each unit that is cut from it.
        self._largest_chord = np.array([lay.strip_chord_m[lay.strip_part == p].max()
                                        for p, cut in enumerate(self._part_units) for _ in cut])

    def _make_points(self, lay: Layout) -> None:
        """The four corners of each strip, in the order of the units, and the corners of the free
        ends: `_tip_points` (U, 4) are their places in `_rest`. A unit with one free end has its two
        corners two times. A unit with none has the first corner of `_rest`: no rule reads it."""
        first = np.flatnonzero(lay.ring_chord_index == 0)
        lead = np.empty((len(lay.te_ring), 2, 3))
        lead[lay.ring_strip[first]] = lay.corners[first][:, :2]
        order = np.argsort(self._unit, kind="stable")
        self._rest = np.concatenate((lead, lay.te_nodes), axis=1)[order].reshape(-1, 3)
        self._group = np.repeat(lay.ring_group[lay.te_ring][order], 4)
        self._starts = 4 * np.searchsorted(self._unit[order], np.arange(len(self.names)))
        place = np.argsort(order)  # the place of each strip in `order`
        self._tip_points = np.zeros((len(self.names), 4), dtype=np.int64)
        for u in np.flatnonzero(self._tip).tolist():
            strips = np.flatnonzero(self._unit == u)
            eta = lay.strip_eta[strips]
            # The corners of a strip: leading edge inner, outer, then trailing edge inner, outer.
            corners = [4 * int(place[strips[at]]) + end + edge
                       for end, at in enumerate((eta.argmin(), eta.argmax()))
                       if self._free_ends[u, end] for edge in (0, 2)]
            self._tip_points[u] = np.resize(corners, 4)

    def _make_angles(self, lay: Layout) -> None:
        """What the angle of the water and the heel of a part need, in the rest axes of the
        groups."""
        axes = strip_frames(lay)[4]
        # With the motion `nu` of a group, `-(v + w x p) . e = row . nu`, `row = -(e, p x e)`.
        self.sides = _side_words(self._unit, self._area, axes[:, 1], len(self.names))
        self._rows = -np.concatenate(
            (axes, np.cross(lay.strip_point[:, None], axes)), axis=2)
        self._axes = axes
        self._strip_group = lay.ring_group[lay.te_ring]
        strut = self._strut[self._unit]
        alpha_0p, tau_p = strip_potential(lay)
        self._zero_lift = np.where(strut, 0.0, alpha_0p)
        # The row of a moving panel has no flap efficiency: its strips turn by the whole angle.
        self._flap_row = lay.ring_flap[lay.te_ring]
        whole = np.append(lay.flap_whole, False)[self._flap_row]
        self._flap_gain = np.where(self._flap_row < 0, 0.0, np.where(whole, 1.0, tau_p))
        # The strips where the sea is read, and the share of each in the water of each strip.
        self._sea_strips, self._sea_mix = _sea_strips(lay)
        # The line between the two ends of each unit, at mid-chord.
        lead = np.empty((len(lay.te_ring), 2, 3))
        first = np.flatnonzero(lay.ring_chord_index == 0)
        lead[lay.ring_strip[first]] = lay.corners[first][:, :2]
        middle = 0.5 * (lead + lay.te_nodes)
        span, group = [], []
        for u in range(len(self.names)):
            strips = np.flatnonzero(self._unit == u)
            inner = strips[np.argmin(lay.strip_eta[strips])]
            outer = strips[np.argmax(lay.strip_eta[strips])]
            line = middle[outer, 1] - middle[inner, 0]
            span.append(line / np.linalg.norm(line))
            group.append(self._strip_group[inner])
        self._span, self._span_group = np.array(span), np.array(group)
        self._root_gc = np.sqrt(G_MS2 * self._chord)

    def _make_feeds(self, lay: Layout, parts: tuple[Foil | Strut, ...],
                    joined: list[tuple[int, int, float]]) -> None:
        self._feeds: list[_Feed] = []
        for strut, foil, eta in joined:
            strips = np.flatnonzero(lay.strip_part == strut)
            low = int(strips[np.argmax(lay.strip_point[strips][:, 2])])
            leg, nodes = parts[strut], lay.lattice_of(strut).nodes
            end = END_NAMES[int(nodes[-1][:, 2].max() > nodes[0][:, 2].max())]
            if isinstance(leg, Strut) and end in leg.faired_ends:
                continue  # the fairing stops the air (module docstring)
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
        nowhere = np.zeros(units, dtype=np.int64)
        return AirState(off, np.ones(units), none, off, nowhere, none, none, none, nowhere, none,
                        off, off)

    def stop(self, state: AirState) -> tuple[AirState, tuple[HealthLine, ...]]:
        """The state of a step with the straight wake, which has no air, and a line for each unit
        of `state` that had air and had not started to return."""
        return self.start(), tuple(
            self._ended(u, "the straight wake of a low speed has no air")
            for u in np.flatnonzero(state.on).tolist())

    def refusal(self, state: AirState, start: StartAir, straight: bool) -> str | None:
        """Why the next step from `state` cannot start the air of `start`, or None. `straight`: the
        last or the next step has the straight wake."""
        if start.unit not in self.names:
            return f"there is no unit {start.unit!r}; the units are {', '.join(self.names)}"
        if straight:
            return "the straight wake of a low speed has no air"
        if not _has_loads(state.last):
            return "the flight has made no step: start the air after the first step"
        u = self.names.index(start.unit)
        return f"{start.unit} has air" if state.on[u] or state.amount[u] > 0.0 else None

    def units(self, state: AirState) -> Mapping[str, UnitAir]:
        """`state` by unit, for a reader."""
        air = state.side * change_shape(state.amount)
        return MappingProxyType({
            name: UnitAir(float(air[u]), float(state.load[u]),
                          float(state.start[u]), float(state.stay[u]),
                          (None, "surface", "strut")[int(state.path[u])], float(state.reach[u]),
                          bool(state.user[u]))
            for u, name in enumerate(self.names)})

    def _frames(self, angles: Mapping[Signal, float]) -> tuple[Array, Array]:
        """The rotation (G, 3, 3) and the position (G, 3) of each group at the joint angles."""
        lay = self._lay
        key = tuple(float(angles.get(s, 0.0)) for s in lay.joint_signals)
        if self._last_angles is None or self._last_angles[0] != key:
            joints = dict(zip(lay.joint_signals, key, strict=True))
            made: list[Any] = [lay.frames.motion_arrays(f, joints) for f in lay.group_frames]
            self._last_angles = (key, (np.array([m[0] for m in made]),
                                       np.array([m[1] for m in made])))
        return self._last_angles[1]

    def _depths(self, angles: Mapping[Signal, float], pose: Pose) -> tuple[Array, Array]:
        """The depth of the points of `_make_points`, and the sine of the angle between the span
        line of each unit and the plane (U,)."""
        rotation, position = self._frames(angles)
        down = pose.down @ rotation  # (G, 3): the down vector in the axes of each group
        return (pose.z0_m + (position @ pose.down)[self._group]
                + np.einsum("ij,ij->i", self._rest, down[self._group]),
                np.abs(np.einsum("ij,ij->i", self._span, down[self._span_group])))

    def _angles(self, nu: Array, angles: Mapping[Signal, float], pose: Pose, sea: SeaStep | None,
                wet: Array, area: Array) -> Array:
        """The angle of the water of each unit (U,), rad (module docstring). `wet`: the wet area of
        the strips. `area`: that of the units, above 0. The onset is that of the engine
        (`reference.step.onset_of_body` at the strip points of the cut, `_Legs.points`). The sea is
        read at two strips of each lifting part (`SEA_PLACES`). The axes of a strip are those at
        rest, also for a strip that the cut moves: on a strut with a twist this is an error of the
        size of the twist between the two places."""
        rotation, position = self._frames(angles)
        # The motion of each group at its origin, in its own axes: (G, 6).
        p, q, r = nu[3:].tolist()
        turning = np.array(((0.0, r, -q), (-r, 0.0, p), (q, -p, 0.0)))  # x @ turning = w x x
        motion = np.concatenate(((nu[:3] + position @ turning)[:, None] @ rotation,
                                 nu[3:] @ rotation[:, None]), axis=2)[:, 0]
        group = self._strip_group
        water = np.einsum("ski,si->sk", self._rows, motion[group])
        points = self._lay.strip_point
        found = self._legs.points(pose.down @ rotation, pose.z0_m + position @ pose.down)
        if found is not None:
            # The turning gives a strip that the cut moves by `d` the velocity `w x d` more.
            laid, places = found
            strips, places = self._legs.strips[laid], places[laid]
            moved = places - points[strips]
            w = motion[group[strips], 3:]
            more = (w[:, _NEXT] * moved[:, _LAST] - w[:, _LAST] * moved[:, _NEXT])
            water[strips] -= np.einsum("ski,si->sk", self._axes[strips], more)
            points = points.copy()
            points[strips] = places
        if sea is not None:
            at = self._sea_strips
            turn = rotation[group[at]]
            read = np.einsum("sij,sj->si", turn, points[at]) + position[group[at]]
            flow = np.einsum("si,sij->sj", water_velocity(sea, read), turn)
            water = water + np.einsum("ski,si->sk", self._axes, self._sea_mix @ flow)
        flap = np.array([float(angles.get(s, 0.0)) for s in self._lay.flap_signals] + [0.0])
        angle = (np.arctan2(water[:, 1], water[:, 0]) - self._zero_lift
                 + self._flap_gain * flap[self._flap_row])
        if np.abs(angle).max() > 0.5 * math.pi:
            # The angle to a line: past 90 degrees it goes back to 0.
            angle = np.arctan2(np.sin(angle), np.abs(np.cos(angle)))
        return np.bincount(self._unit, wet * angle, len(self.names)) / area

    def step(self, state: AirState, nu: Array, angles: Mapping[Signal, float], pose: Pose,
             sea: SeaStep | None, start: StartAir | None = None
             ) -> tuple[AirState, AirInput | None, tuple[HealthLine, ...]]:
        """The state of the next flow step at `nu`, `angles`, the plane `pose` and the sea `sea`
        (None: calm water), its `AirInput` (None: no strip has air) and the lines of the units that
        start, return or become near. `state.last` has the loads of the last step; with none the
        units stay as they are. `start`: the air that the user starts, for which `refusal` gave
        None."""
        last = state.last
        if last is None or last.drag is None or last.strip_wet is None:  # `_has_loads`
            return state, None, ()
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
        depths, slope = self._depths(angles, pose)
        deep = np.maximum.reduceat(depths, self._starts)
        high = np.minimum.reduceat(depths, self._starts)
        in_water = (weight > 0.0) & (area > 0.0) & (deep > 0.0)
        safe = np.where(in_water, 1.0, 0.0)
        area = np.where(in_water, area, 1.0)
        weight = np.where(in_water, weight, 1.0)
        deep = np.where(in_water, deep, 1.0)
        load = np.bincount(self._unit, dynamic * cl, units) / weight * safe
        velocity = np.sqrt(weight / area)
        froude = velocity / np.sqrt(G_MS2 * deep)
        froude_c = velocity / self._root_gc
        angle = self._angles(nu, angles, pose, sea, wet, area) * safe
        size = np.abs(angle)
        limit = np.where(self._strut, strut_start_angle(
            VAPOUR_MARGIN_PA / (0.5 * self.density_kgm3 * velocity**2)), tip_start_angle(froude_c))
        # Step 1 at a tip near the surface, and the limit of step 2 (module docstring).
        tip_depth = depths[self._tip_points].min(axis=1)
        reach = np.asarray(vortex_reach(
            froude_c, np.where(self._tip, np.sign(angle) * load, 0.0), tip_depth / self._chord))
        near = reach > 1.0
        gentle = slope < math.sin(STEEP_RAD)
        above = high < -TIP_OUT * self._largest_chord
        close = near & gentle & ~above
        limit = np.where(close, COVER_RAD, limit)
        if start is not None:
            state = self._begun_by_user(state, start, angle)
        # `C` toward the air of a unit with air, else toward its low-pressure side.
        toward = np.where(state.on, state.side, np.sign(angle)) * load
        back = np.asarray(strut_return_froude(toward, deep / self._chord))
        back_angle = np.asarray(tip_return_angle(froude_c))
        ratio = size / limit * safe
        held = np.where(state.on, np.maximum(state.side * angle, 0.0), size)
        stay = np.where(self._strut, froude / back, held / back_angle) * safe
        surface = in_water & np.where(
            self._strut, high < 0.0, (self._tip & gentle & above) | (close & (ratio > 1.0)))
        path = surface.astype(np.int64)
        starts = surface & (ratio > 1.0) & (~self._strut | (froude > START_MARGIN * back))
        made = replace(state, load=load, start=ratio, stay=stay, path=path,
                       reach=reach, near=near, given=False)
        came = near & ~state.near
        if not (state.on.any() or state.amount.any() or starts.any()):
            # The usual step: nothing has air and nothing starts.
            return made, self._dry_input(state), self._near_lines(came, reach, tip_depth)

        on, side = state.on.copy(), state.side.copy()
        blocked, origin, user = state.blocked.copy(), state.origin.copy(), state.user.copy()
        lines: list[HealthLine] = []
        if start is not None:
            u = self.names.index(start.unit)
            lines.append(self._started_by_user(u, float(side[u]), float(ratio[u])))
            self._unblock(u, blocked)

        def begin(u: int, source: int, cause: str, least: float) -> None:
            on[u], side[u], origin[u] = True, 1.0 if angle[u] >= 0.0 else -1.0, source
            user[u] = False  # also when air of the user is still on its way back
            lines.append(self._started(u, float(angle[u]), least, cause))

        def end(u: int, cause: str) -> None:
            on[u], origin[u] = False, 0
            lines.append(self._ended(u, cause))

        # A unit starts on another side only when its last cavity is gone.
        free = (state.amount == 0.0) | (state.side * angle >= 0.0)
        for u in np.flatnonzero(self._strut).tolist():
            if on[u]:
                if not surface[u]:
                    end(u, "the strut does not go through the surface")
                elif toward[u] <= 0.0:
                    end(u, f"the wet load {load[u]:.3f} is not toward the air")
                elif froude[u] < back[u]:
                    end(u, f"the Froude number {froude[u]:.2f} is below the limit {back[u]:.2f} "
                           f"at the wet load {load[u]:.3f} and {math.degrees(angle[u]):.1f} deg")
            elif starts[u] and free[u]:
                begin(u, 1, "the surface", float(limit[u]))
                self._unblock(u, blocked)
        fed: dict[int, str] = {}
        for feed in self._feeds:
            s, u = feed.strut, feed.foil
            if (not (on[s] and state.on[s] and state.amount[s] >= 1.0 and in_water[u])
                    or feed.side != side[s] or blocked[u]
                    or not (on[u] or (last.air_margin is not None
                                      and last.air_margin[feed.low] > 0.0))):
                continue
            if choked(float(froude[u]), self._drag_of(last, feed, nu), feed.area_m2,
                      feed.thickness_m, self.density_kgm3):
                blocked[u] = True
                continue
            fed.setdefault(u, self.names[s])
            if path[u] == 0:
                path[u] = 2
        shallow = high < CLEAR_DEPTH * self._largest_chord
        for u in np.flatnonzero(~self._strut).tolist():
            least = float(back_angle[u])
            if on[u]:
                if origin[u] == 2 and u not in fed and surface[u]:
                    origin[u] = 1
                if not in_water[u]:
                    end(u, "it is out of the water")
                elif side[u] * angle[u] < least:
                    end(u, f"the angle {math.degrees(angle[u]):.1f} deg toward the air is below "
                           f"the limit {math.degrees(least):.1f} deg")
                elif origin[u] == 2 and u not in fed:
                    end(u, "the foil cavity is choked" if blocked[u]
                        else "its strut gives no more air")
                elif path[u] == 0 and not shallow[u]:
                    end(u, "it has no air path")
            elif free[u]:
                if starts[u]:
                    begin(u, 1, "the surface", float(limit[u]))
                elif u in fed and size[u] > START_MARGIN * least:
                    begin(u, 2, fed[u], START_MARGIN * least)
        travel = velocity * self.dt_s / (CHANGE_TRAVEL * self._chord)
        amount = np.where(in_water, np.clip(state.amount + np.where(on, travel, -travel), 0.0, 1.0),
                          0.0)
        lines += self._near_lines(came & ~on & (amount == 0.0), reach, tip_depth)
        made = replace(made, on=on, side=side, amount=amount, blocked=blocked, origin=origin,
                       user=user & (on | (amount > 0.0)))
        if not amount.any():
            return made, self._dry_input(state), tuple(lines)
        air = AirInput((side * change_shape(amount))[self._unit], self._faces)
        return replace(made, given=True), air, tuple(lines)

    def _begun_by_user(self, state: AirState, start: StartAir, angle: Array) -> AirState:
        """`state` with the air of `start`, from the surface, at the angles `angle` of the step. The
        rules of the return then read it as the air of each other unit."""
        u = self.names.index(start.unit)
        on, side = state.on.copy(), state.side.copy()
        origin, user = state.origin.copy(), state.user.copy()
        upper = angle[u] >= 0.0 if start.side is None else start.side == "upper"
        on[u], side[u], origin[u], user[u] = True, 1.0 if upper else -1.0, 1, True
        return replace(state, on=on, side=side, origin=origin, user=user)

    def _unblock(self, strut: int, blocked: NDArray[np.bool_]) -> None:
        """A start of the unit `strut` takes the mark `blocked` from the foil parts at it."""
        for feed in self._feeds:
            if feed.strut == strut:
                blocked[feed.foil] = False

    def _dry_input(self, state: AirState) -> AirInput | None:
        """One step with no air on each strip after the last ventilated step: it puts the
        corrections of the flow state back to 0 (`solver.ventilation.air_pass`)."""
        if not state.given:
            return None
        return AirInput(np.zeros(len(self._unit)), self._faces)

    def _drag_of(self, last: EngineStep, feed: _Feed, nu: Array) -> float:
        """The drag coefficient of the foil of `feed` in the last step, on its whole area.
        At rest `inf`: a cavity with no flow is choked."""
        force = np.asarray(last.part_wrench)[feed.part, :3].copy()
        if last.drag is not None:
            force += last.drag.part_wrench[feed.part, :3]
        speed = float(np.linalg.norm(nu[:3]))
        if speed == 0.0:
            return math.inf
        drag = -float(force @ nu[:3]) / speed
        return drag / (0.5 * self.density_kgm3 * speed**2 * feed.area_m2)

    def _ended(self, u: int, cause: str) -> HealthLine:
        return VENTILATION_ENDED_KIND.line(
            f"{self.names[u]}: the ventilation ends: {cause}", subject=(self.names[u],))

    def _near_lines(self, units: NDArray[np.bool_], reach: Array, depth_m: Array
                    ) -> tuple[HealthLine, ...]:
        """The line of each unit of `units`, whose tip is `depth_m` under the plane."""
        if not units.any():
            return ()
        lines = []
        for u in np.flatnonzero(units).tolist():
            deep = float(depth_m[u] / self._chord[u])
            place = (f"{deep:.2f} chord under the surface, the limit {deep * reach[u]:.2f}"
                     if deep > 0.0 else "at the surface or out of the water")
            lines.append(VENTILATION_NEAR_KIND.line(
                f"{self.names[u]}: air can reach its tip vortex: the tip is {place}",
                subject=(self.names[u],), number=float(reach[u])))
        return tuple(lines)

    def _thick_note(self, u: int) -> str:
        """The end of the line of a start: a section thicker than those of the tests."""
        return ("" if self._thick[u] <= THICK_ABOVE else
                f"; its section is {100.0 * self._thick[u]:.0f} % thick and the tests of the load "
                f"law have {100.0 * THICK:.0f} % or less")

    def _started(self, u: int, angle: float, least: float, cause: str) -> HealthLine:
        name = self.names[u]
        return VENTILATION_STARTED_KIND.line(
            f"{name}: air goes to its {'upper' if angle >= 0.0 else 'lower'} side from {cause}: "
            f"the angle {math.degrees(angle):.1f} deg, the limit {math.degrees(least):.1f} deg"
            f"{self._thick_note(u)}",
            subject=(name,), number=abs(angle) / least)

    def _started_by_user(self, u: int, side: float, ratio: float) -> HealthLine:
        name, place = self.names[u], "upper" if side > 0.0 else "lower"
        return VENTILATION_STARTED_KIND.line(
            f"{name}: air goes to its {place} side: started by the user{self._thick_note(u)}",
            subject=(name,), number=ratio)


def _has_loads(last: EngineStep | None) -> bool:
    """True when the rule can read the loads of the step `last`."""
    return last is not None and last.drag is not None and last.strip_wet is not None


def _sea_strips(lay: Layout) -> tuple[NDArray[np.int64], Array]:
    """The strips (K,) of `SEA_PLACES`, and the matrix (S, K) that gives the value of each strip
    from theirs, linear in the span of each part."""
    chosen: list[int] = []
    count = len(lay.strip_part)
    mix = np.zeros((count, 2 * len(lay.part_names)))
    for part in range(len(lay.part_names)):
        strips = np.flatnonzero(lay.strip_part == part)
        strips = strips[np.argsort(lay.strip_eta[strips])]
        low, high = (int(strips[round(share * (len(strips) - 1))]) for share in SEA_PLACES)
        eta = lay.strip_eta[strips]
        gap = lay.strip_eta[high] - lay.strip_eta[low]
        share = (eta - lay.strip_eta[low]) / gap if gap > 0.0 else np.zeros(len(strips))
        mix[strips, 2 * part], mix[strips, 2 * part + 1] = 1.0 - share, share
        chosen += [low, high]
    return np.array(chosen, dtype=np.int64), mix


def _side_words(unit: NDArray[np.int64], area_m2: Array, upward: Array, units: int
                ) -> tuple[tuple[str, str], ...]:
    """For each unit the word of its upper side and that of its lower side: the larger of the sway
    and the heave part of its mean upper normal decides. `upward` (S, 3): the direction toward the
    upper side of each strip at rest, body axes."""
    words = []
    for u in range(units):
        _, sway, heave = (area_m2[unit == u] @ upward[unit == u]).tolist()
        pair = ("starboard", "port") if abs(sway) > abs(heave) else ("down", "up")
        words.append(pair if (sway if abs(sway) > abs(heave) else heave) > 0.0 else pair[::-1])
    return tuple(words)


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
    section tables, `lift` not `"lattice"` and a free surface: with one of them missing `"on"` is
    refused (`InvalidDefinition`)."""
    if solve.ventilation == "off":
        return None
    missing = [text for text, bad in (
        ("section tables (tables)", solve.tables is None),
        ('lift="factors" or "coupled"', solve.lift == "lattice"),
        ('free_surface="image" or "wave"', solve.free_surface == "none")) if bad]
    if missing:
        raise refused("build", f"ventilation={solve.ventilation!r} needs {', '.join(missing)}",
                      solve.declared_at, field="ventilation", value=solve.ventilation)
    return FlightAir(craft, mesh, lay, solve)
