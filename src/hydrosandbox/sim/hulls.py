"""The hulls of a craft in a flight (hull contact design, 2026-12-23, sections 5 and 6).

`flight_hulls(craft, solve, store)` gives the hulls that a flight can put in the water, or the
note that says why it cannot. A flight has its hulls when the store has the tables of each hull
(`hs hull <path>` makes them) and the solve has a free surface: with `free_surface="none"` there
is no water surface for a hull to touch.

`FlightHulls.step` gives the load of one step, or None when each hull is dry. It is host work
between the two halves of the flow step. The load is `wrench - added @ a`: `advance` puts `added`
in the matrix of the body update and nothing else changes. A step with dry hulls is the step of a
craft with no hulls, bit for bit.

In a sea each station has the height and the velocity of the sea at its own place, at the start
and at the end of the step. The velocity is that at the surface (a choice: the hull is much less
deep than a wave is long). The end of the step is read first: when it is dry and the step before
was dry, nothing more is read.

The lattice, the trim and `linearize` do not see the hulls. The foils do not see the water that a
hull moves.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import Craft
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.hull.forces import Fluid, HullLoad, HullStrips, Pose, Water
from hydrosandbox.hull.kept import kept_tables
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sea.sea import Sea
from hydrosandbox.sim import body
from hydrosandbox.sim.statics import G_MS2
from hydrosandbox.store import Store

__all__ = ["HULL_IN_WATER_KIND", "HULL_NOT_IN_FLIGHT_KIND", "HULL_OUTSIDE_SOURCE_KIND",
           "FlightHulls", "HullContact", "HullStep", "flight_hulls"]

Array = NDArray[np.float64]

HULL_NOT_IN_FLIGHT_KIND = Kind("hull_not_in_flight")
"""The kind of the note of a flight whose craft has hulls that the water does not touch: no kept
tables, or no free surface. Its subject: the hulls. No number."""

HULL_IN_WATER_KIND = Kind("hull_in_water")
"""The kind of the line of a step with a hull in the water. Its subject: the hull. Its number: the
largest immersion of a station, in m."""

HULL_OUTSIDE_SOURCE_KIND = Kind("hull_outside_source")
"""The kind of the line of a hull in the water outside the range of the sources of its load: a
beam Froude number below 2 (`garme2005`) or a heel outside the tables. Its subject: the hull. Its
number: the beam Froude number."""

LEAST_BEAM_FROUDE = 2.0  # `garme2005` section 4: the correction at the transom is good from 2 up


@dataclass(frozen=True, eq=False)
class HullContact:
    """The contact of one hull in one step (`Outputs.hulls`).

    - `wrench_body` (6,): what the water does to the hull, N and N m about the body origin, body
      axes: the mean over the step. One step can be far above the 20 ms mean at the first touch,
      and it depends on the length of the step.
    - `immersion_m` (S): the immersion of each station at the start of the step, 0 when dry.
    - `clearance_m`: how far the lowest station is above the water at the end of the step, along
      the plane of the station. Negative in the water."""

    wrench_body: Array
    immersion_m: Array
    clearance_m: float


@dataclass(frozen=True, eq=False)
class HullStep:
    """The load of all the hulls over one step. `wet`: False when each hull is dry; `added` and
    `wrench` are then zero and the body update must not read them."""

    wet: bool
    added: Array
    wrench: Array
    loads: tuple[HullLoad | None, ...]
    clearance_m: tuple[float, ...]


class FlightHulls:
    """The hulls of a craft with their tables, ready for the steps of a flight."""

    def __init__(self, strips: Mapping[str, HullStrips]) -> None:
        self.names = tuple(strips)
        self._strips = tuple(strips.values())

    def step(self, position_m: Array, attitude: Array, nu: Array, dt_s: float, time_s: float,
             sea: Sea | None, last: HullStep | None) -> HullStep:
        """The load of the step from the state at its start. `last`: the hull step before."""
        start = Pose(body.rotation(attitude), position_m)
        end_attitude, end_position = body.pose_step(attitude, position_m, nu, dt_s)
        end = Pose(body.rotation(end_attitude), end_position)
        above_end = self._heights(end, sea, time_s + dt_s)
        clearance = tuple(-float(strips.immersion_m(end, height).max())
                          for strips, height in zip(self._strips, above_end, strict=True))
        loads: list[HullLoad | None] = [None] * len(self._strips)
        added, wrench, wet = np.zeros((6, 6)), np.zeros(6), False
        was = (None,) * len(loads) if last is None else last.loads
        if last is None or last.wet or min(clearance) < 0.0:
            above_start = self._heights(start, sea, time_s)
            for i, strips in enumerate(self._strips):
                touched = float(strips.immersion_m(start, above_start[i]).max()) > 0.0
                if not touched and clearance[i] >= 0.0:
                    continue
                before = was[i]
                load = strips.load(
                    start=start, end=end, nu=nu, dt_s=dt_s,
                    water_start=self._water(strips, start, above_start[i], sea, time_s),
                    water_end=self._water(strips, end, above_end[i], sea, time_s + dt_s),
                    last=before)
                loads[i], wet = load, True
                added += load.added
                wrench += load.wrench
        return HullStep(wet, added, wrench, tuple(loads), clearance)

    def _heights(self, pose: Pose, sea: Sea | None, time_s: float) -> list[Array]:
        """The height of the sea at the stations of each hull: one call for all."""
        counts = [len(strips.x_m) for strips in self._strips]
        if sea is None:
            return [np.zeros(count) for count in counts]
        points = np.concatenate([strips.points_ned(pose) for strips in self._strips])
        return np.split(sea._height(points[:, :2], time_s), np.cumsum(counts)[:-1])

    @staticmethod
    def _water(strips: HullStrips, pose: Pose, height_m: Array, sea: Sea | None, time_s: float
               ) -> Water | None:
        if sea is None:
            return None
        points = strips.points_ned(pose)
        return Water(height_m, sea._velocity(points[:, :2], np.zeros(len(points)), time_s))

    def lines(self, step: HullStep) -> tuple[HealthLine, ...]:
        """The health lines of a step."""
        found: list[HealthLine] = []
        for name, load, clearance in zip(self.names, step.loads, step.clearance_m, strict=True):
            if load is None:
                continue
            found.append(HULL_IN_WATER_KIND.line(
                f"the hull {name} is in the water: its load is in the step (a strip method, with "
                "no wave drag)", subject=(name,),
                number=max(float(load.immersion_m.max()), -clearance)))
            if load.beam_froude < LEAST_BEAM_FROUDE or load.heel_out:
                found.append(HULL_OUTSIDE_SOURCE_KIND.line(
                    f"the hull {name} is in the water outside the range of the sources of its "
                    f"load: a beam Froude number below {LEAST_BEAM_FROUDE:g} or a heel outside "
                    "its tables", subject=(name,), number=load.beam_froude))
        return tuple(found)

    def contacts(self, step: HullStep, accel: Array) -> Mapping[str, HullContact]:
        """The contact of each hull, by name, with the acceleration (6,) that the step found."""
        found: dict[str, HullContact] = {}
        for name, strips, load, clearance in zip(self.names, self._strips, step.loads,
                                                 step.clearance_m, strict=True):
            wrench = np.zeros(6) if load is None else load.wrench - load.added @ accel
            immersion = np.zeros(len(strips.x_m)) if load is None else load.immersion_m
            wrench.setflags(write=False)
            immersion.setflags(write=False)
            found[name] = HullContact(wrench, immersion, clearance)
        return MappingProxyType(found)


def flight_hulls(craft: Craft, solve: Solve, store: Store | None
                 ) -> tuple[FlightHulls | None, str]:
    """The hulls of the flights of `craft`, or None with the words that say why the hulls are not
    in them (module docstring; the text of `HULL_NOT_IN_FLIGHT_KIND`). A craft with no hull: None
    and no words."""
    if not craft.hulls:
        return None, ""
    names = tuple(hull.name for hull in craft.hulls)
    if solve.free_surface == "none":
        return None, (f"the water does not touch the hulls {', '.join(names)} in this flight: the "
                      'solve has free_surface="none"')
    tables = {hull.name: None if store is None else kept_tables(hull, store)
              for hull in craft.hulls}
    missing = tuple(name for name, found in tables.items() if found is None)
    if missing:
        return None, (f"the water does not touch the hulls {', '.join(names)} in this flight: the "
                      f"store has no tables of {', '.join(missing)}; make them with "
                      "`hs hull <craft file>`")
    fluid = Fluid(solve.density_kgm3, solve.viscosity_m2s, G_MS2)
    return FlightHulls({
        hull.name: HullStrips(found, hull.placement.at_m, fluid,
                              sharp_stern=hull.stern_edge_x_m is not None)
        for hull in craft.hulls if (found := tables[hull.name]) is not None}), ""
