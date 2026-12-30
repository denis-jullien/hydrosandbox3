"""The hulls of a craft in a flight (hull contact design, 2026-12-23, sections 5 and 6).

`flight_hulls(craft, solve, store, wanted)` gives the hulls of the flights of a craft. A flight
without its hulls is a choice: `hs.build(..., hulls=False)`, or a solve with `free_surface="none"`,
which has no water surface for a hull to touch. The flight then has the note
`HULL_NOT_IN_FLIGHT_KIND`. Else the store must have the tables of each hull (`hs hull <path>` makes
them): with a missing table no flight starts (`hs.MissingHullTables`).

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
from hydrosandbox.hull.kept import kept_strips
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sea.sea import Sea
from hydrosandbox.sim import body
from hydrosandbox.sim.statics import G_MS2
from hydrosandbox.store import Store

__all__ = ["HULL_IN_WATER_KIND", "HULL_NOT_IN_FLIGHT_KIND", "HULL_OUTSIDE_SOURCE_KIND",
           "FlightHulls", "HullContact", "HullStep", "HullsOfFlight", "flight_hulls"]

Array = NDArray[np.float64]

HULL_NOT_IN_FLIGHT_KIND = Kind("hull_not_in_flight")
"""The kind of the note of a flight whose craft has hulls that the water does not touch: a build
with `hulls=False`, or no free surface. Its subject: the hulls. No number."""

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
      the plane of the station. Negative in the water.
    - `place` (S, 4): the centroid of the wet area (m, body axes) and the water line beam (m) of
      each station. `extra_lift_n` (S): its upward force less the weight of the water that it
      displaces, N. A dry hull has zeros."""

    wrench_body: Array
    immersion_m: Array
    clearance_m: float
    place: Array
    extra_lift_n: Array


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
        was = (None,) * len(self._strips) if last is None else last.loads
        # The velocity of the water costs as much as its height, so it is read with the height
        # for a hull that was in the water, and for another one only when its load needs it.
        ends = [self._water(strips, end, sea, time_s + dt_s, moving=before is not None)
                for strips, before in zip(self._strips, was, strict=True)]
        clearance = tuple(-float(strips.immersion_m(end, water.height_m).max())
                          for strips, water in zip(self._strips, ends, strict=True))
        loads: list[HullLoad | None] = [None] * len(self._strips)
        added, wrench, wet = np.zeros((6, 6)), np.zeros(6), False
        if last is None or last.wet or min(clearance) < 0.0:
            for i, strips in enumerate(self._strips):
                near = was[i] is not None or clearance[i] < 0.0
                water = self._water(strips, start, sea, time_s, moving=near)
                if clearance[i] >= 0.0 and strips.immersion_m(start, water.height_m).max() <= 0.0:
                    continue
                if was[i] is None:
                    ends[i] = self._water(strips, end, sea, time_s + dt_s, moving=True)
                    if not near:
                        water = self._water(strips, start, sea, time_s, moving=True)
                load = strips.load(start=start, end=end, nu=nu, dt_s=dt_s, water_start=water,
                                   water_end=ends[i], last=was[i])
                loads[i], wet = load, True
                added += load.added
                wrench += load.wrench
        return HullStep(wet, added, wrench, tuple(loads), clearance)

    def warm(self, sea: Sea) -> None:
        """One throwaway load of each hull, level and 1 cm in the water of `sea`, so that the
        first touch of a flight finds its kernels loaded: that step took 2.25 s with an empty cache
        of Numba and 5.2 ms with a full one, against 0.1 ms (2026-12-30)."""
        level, still = np.array([1.0, 0.0, 0.0, 0.0]), np.zeros(6)
        above = self.step(np.zeros(3), level, still, 1e-3, 0.0, None, None).clearance_m
        deep = np.array([0.0, 0.0, max(above) + 0.01 + float(sea.amplitude_m.sum())])
        self.step(deep, level, still, 1e-3, 0.0, sea, None)

    @staticmethod
    def _water(strips: HullStrips, pose: Pose, sea: Sea | None, time_s: float, *, moving: bool
               ) -> Water:
        """The sea at the stations of a hull. `moving`: with the velocity of the water; else that
        velocity is 0 and only the height is good."""
        if sea is None:
            return Water.calm(len(strips.x_m))
        points = strips.points_ned(pose)[:, :2]
        if moving:
            return Water(*sea._surface(points, time_s))
        return Water(sea._height(points, time_s), np.zeros((len(points), 3)))

    def lines(self, step: HullStep) -> tuple[HealthLine, ...]:
        """The health lines of a step."""
        found: list[HealthLine] = []
        for name, strips, load, clearance in zip(self.names, self._strips, step.loads,
                                                 step.clearance_m, strict=True):
            if load is None:
                continue
            found.append(HULL_IN_WATER_KIND.line(
                f"the hull {name} is in the water: its load is in the step (a strip method"
                + (")" if strips.has_wave else ", with no wave drag)"), subject=(name,),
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
            place = np.zeros((len(immersion), 4)) if load is None else load.place
            lift = np.zeros(len(immersion)) if load is None else load.lift_n - load.lifted @ accel
            for each in (wrench, immersion, place, lift):
                each.setflags(write=False)
            found[name] = HullContact(wrench, immersion, clearance, place, lift)
        return MappingProxyType(found)


@dataclass(frozen=True, eq=False)
class HullsOfFlight:
    """What `flight_hulls` finds. `hulls`: the hulls, or None. `note`: why the water touches no hull
    by choice (the text of `HULL_NOT_IN_FLIGHT_KIND`), or empty. `missing`: the hulls with no
    tables in the store; no flight starts then."""

    hulls: FlightHulls | None = None
    note: str = ""
    missing: tuple[str, ...] = ()


def flight_hulls(craft: Craft, solve: Solve, store: Store | None, wanted: bool = True
                 ) -> HullsOfFlight:
    """The hulls of the flights of `craft` (module docstring). `wanted`: the `hulls` of
    `hs.build`. A craft with no hull has no hulls, no note and nothing missing."""
    if not craft.hulls:
        return HullsOfFlight()
    names = ", ".join(hull.name for hull in craft.hulls)
    why = ("the build has hulls=False" if not wanted else
           'the solve has free_surface="none"' if solve.free_surface == "none" else "")
    if why:
        return HullsOfFlight(
            note=f"the water does not touch the hulls {names} in this flight: {why}")
    fluid = Fluid(solve.density_kgm3, solve.viscosity_m2s, G_MS2)
    strips = {hull.name: None if store is None else kept_strips(hull, store, fluid)
              for hull in craft.hulls}
    missing = tuple(name for name, found in strips.items() if found is None)
    if missing:
        return HullsOfFlight(missing=missing)
    return HullsOfFlight(
        FlightHulls({name: found for name, found in strips.items() if found is not None}))
