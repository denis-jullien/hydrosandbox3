"""The forces of the water on one hull, over one time step (hull contact design, sections 4, 5).

A strip method: each station of `hydrosandbox.hull.tables` moves the water in its own plane, and
the force on it is the rate of change of the momentum of that water, plus the weight of the water
that it displaces (`garme2005` eq. 1 to 4). All values are fp64, all arrays are NumPy.

**The velocity of a station.** `V = (sway, heave, roll)` in the level axes of the station, against
the water. The heave is the velocity of the section into the water: the velocity of its axis, plus
the forward speed times the slope of the lowest line (`faltinsen2005` eq. 9.2: the local trim
angle; the bow camber terms `a31`, `a13`, `a11` of `garme2005` eq. 2 and 4). The same row of the
matrix `E` gives the force, so a lift on a slope also has its part along x.

**The momentum.** A plane of water that stands still sees the hull pass (`faltinsen2005` eq. 9.2).
The plane that is at x at the end of the step was at `x + U dt` at its start. With `A0`, `V0` read
there and `A1`, `V1` at the end, the force of a station over the step is

- entry (the added mass in heave grows): `-(A1 V1 - A0 V0) / dt`
- exit: `-(A1 V1 - A1 V0) / dt`: no slamming force (`faltinsen2005` section 8.3.1).

In front of the bow there is no hull: `A0` is 0 there. So the lift from forward speed, the
slamming and the added-mass force are one term. It is linear in the acceleration `a` of the step:
`HullLoad.wrench - HullLoad.added @ a`. The caller adds `added` to the matrix that it solves.

**The pile-up.** The added mass is read at the immersion times `C_pu = pi/2 - beta (1 - 2/pi)`
(`garme2005` eq. 13, after Keuning). `beta` is the deadrise angle of a wedge. HS takes
`beta = atan(immersion / half water line beam)`: exact for a wedge, a choice with no source for a
round section. For a deep section `beta` goes to 90 deg and the factor to 1.

**The transom.** The 2-D load, with the weight of the water, is multiplied by
`tanh(2.5 x1 / a)`, `a = 0.34 B C_v` (`garme2005` eq. 21, 22), `x1` the distance to the transom,
`B` the largest beam. Its source has `C_v = U / sqrt(g B)` of 2 and more.

**The static pressure on a dry stern** (a hull with `Hull.stern_edge_x_m` only). The weight of the
displaced water is along the vertical: the horizontal pressures on a closed hull that is wet all
around have no sum. When the water leaves the stern edge, no pressure pushes the stern forward.
The bottom then has the drag `lift tan(trim)` (`savitsky1964` eq. 17), here for the static lift,
with the bow up, level and at the lowest point of each station. The dynamic part is in the momentum.
The share of the dry stern is `U^2 / (2 g z)`, 1 at most, `z` the depth of the stern edge: the
condition of `payne1995` eq. 9 to 11. He uses it for the loss of lift; its use for the drag is an
inference of HS. Above 15 deg of trim, the end of the range of `savitsky1964`, the tangent stays
that of 15 deg (a choice of HS).

**The wave drag** (a hull with `Hull.wave_drag` only): `hydrosandbox.hull.wave` gives the drag of
the steady motion with the speed, the slope and the depth of the hull at the start of the step, in
place of the backward pressure force that the strips have in that motion. Slope and depth are those
of the straight line that fits the depths of all stations best. The force is level and backward, at
the centroid of the wet volume (a choice of HS). In a short touch the waves have no time to build,
so it is then too high. A change of the immersion keeps its force: that part is only in the strips.

**Friction** is the ITTC line (`faltinsen2005` eq. 2.4) on the wet girth, along x.

**Side drag** is `0.5 rho C_D D v |v|` for each metre (`faltinsen2005` eq. 10.61) with `D` the wet
depth of the side. `C_D` is that of a circular cylinder that starts from rest (2D+t, eq. 10.65),
at `s = |v| x / (U R)`, `x` from the first wet station. The hull is not a circular cylinder.
`R = D` (the wet section and its image) and the constant value above `s = 25` are choices of HS.

Not in the model: the waves that heave and pitch make, the slope of the sea across a station, the
measured downward force at exit (`tveitnes2001` eq. 7-25).
"""

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._cross import cross
from hydrosandbox.hull.tables import StationTables
from hydrosandbox.hull.wave import WaveTables

__all__ = ["Fluid", "HullLoad", "HullStrips", "Pose", "Water", "pile_up", "side_drag_coefficient"]

Array = NDArray[np.float64]
_FORWARD = np.array([1.0, 0.0, 0.0])
_FORWARD.setflags(write=False)
_RE_LEAST = 1e4  # the ITTC line has a pole at 100; below this the friction is some mN
_CD_TERMS = (2.4805e-7, -3.647e-5, 1.9058e-3, -4.4173e-2, 4.3146e-1, 7.3386e-2)
_CD_START = 0.351  # no separation before this s (`faltinsen2005` section 10.6.2)
_TAN_LAST = float(np.tan(np.radians(15.0)))  # the last trim of `savitsky1964` eq. 15
_CD_LAST = 25.0    # the polynomial is flat here (1.21) and falls without a cause above 30


class Pose(NamedTuple):
    """The place of the body: the rotation body to NED (3, 3) and the NED position of its
    origin (3,); z = 0 is the calm water surface."""

    rotation: Array
    position_m: Array


class Water(NamedTuple):
    """The sea at each station (S): the height of the surface above calm water (m) and the
    velocity of the water there (S, 3), NED, m/s."""

    height_m: Array
    velocity_ms: Array

    @staticmethod
    def calm(stations: int) -> Water:
        """Calm water at `stations` stations."""
        return Water(np.zeros(stations), np.zeros((stations, 3)))


@dataclass(frozen=True)
class Fluid:
    """The water: density (kg/m3), kinematic viscosity (m2/s), gravity (m/s2)."""

    density_kgm3: float
    viscosity_m2s: float
    gravity_ms2: float


@dataclass(frozen=True, eq=False)
class HullLoad:
    """The load of one hull over one step: `wrench - added @ a`, about the body origin, in body
    axes, with `a` the acceleration of the step (6,).

    - `immersion_m` (S): the immersion of each station at the start of the step, 0 when dry.
    - `beam_froude`: `C_v`. The transom factor and the pile-up have sources from 2 up.
    - `heel_out`: the heel is outside the grid of the tables; the last value of the grid is used.
    - `end_added` (S, 3, 3): the added mass of each station at the end of the step, divided by the
      density. The next step starts from it (`last`)."""

    added: Array
    wrench: Array
    immersion_m: Array
    beam_froude: float
    heel_out: bool
    end_added: Array


def pile_up(immersion_m: ArrayLike, beam_m: ArrayLike) -> Array:
    """The factor `C_pu` on the immersion (module docstring); `beam_m` is the full water line
    beam. 1 for a dry station."""
    immersion, beam = np.asarray(immersion_m, float), np.asarray(beam_m, float)
    beta = np.arctan2(immersion, 0.5 * beam)
    return np.where(immersion > 0.0, np.pi / 2 - beta * (1 - 2 / np.pi), 1.0)


def side_drag_coefficient(s: ArrayLike) -> Array:
    """`C_D` of `faltinsen2005` eq. 10.65 at `s = V t / R`; constant above 25."""
    s = np.asarray(s, float)
    return np.where(s <= _CD_START, 0.0,
                    np.polyval(_CD_TERMS, np.minimum(s, _CD_LAST) - _CD_START))


class _Values(NamedTuple):
    """What a station reads at one immersion (`StationTables`), each with S in front."""

    area_m2: Array
    centroid_m: Array
    girth_m: Array
    side_m: Array


def _rows(direction: Array, points: Array) -> Array:
    """(S, 6): the velocity along `direction` of the `points` (S, 3), for a unit of each of nu."""
    direction = np.broadcast_to(direction, points.shape)
    return np.concatenate([direction, cross(points, direction)], axis=1)


def _of_water(e: Array, water: Water, pose: Pose) -> Array:
    """The velocity (S, 3) of the water in the terms of `e`."""
    body = water.velocity_ms @ pose.rotation
    return (e[:, :, :3] @ body[..., None])[..., 0]


class HullStrips:
    """One hull that is ready to give its load: its tables, packed for one read a step, and
    `at_m`, the origin of its mesh in body axes. `sharp_stern`: the tables end at a stern edge
    that the water leaves (module docstring, "The static pressure on a dry stern"). `wave`: the
    tables of the wave drag, or None for a hull without it."""

    def __init__(self, tables: StationTables, at_m: ArrayLike, fluid: Fluid, *,
                 sharp_stern: bool = False, wave: WaveTables | None = None) -> None:
        t, shape = tables, tables.area_m2.shape
        self.tables, self.fluid = tables, fluid
        self._sharp_stern, self._wave = sharp_stern, wave
        self.has_wave = wave is not None
        self.x_m = t.x_m
        self._axis = np.asarray(at_m, float) + t.x_m[:, None] * np.array([1.0, 0.0, 0.0])
        self._plain = np.concatenate(
            [each.reshape(*shape, -1) for each in (t.area_m2, t.centroid_m, t.girth_m, t.side_m)],
            axis=-1)
        self._added = t.added_m.reshape(*shape, 9)
        self._slope = -np.gradient(t.lowest_m, t.x_m, axis=0)
        self._beam = float(t.beam_m.max())
        self._transom = float(t.x_m[0]) - 0.5 * t.length_m
        self._stations = np.arange(len(t.x_m))
        # One more place at each end: no hull in front of the bow or behind the transom.
        self._ends = np.concatenate([[t.x_m[0] - t.length_m], t.x_m, [t.x_m[-1] + t.length_m]])

    def _heel(self, heel_rad: float) -> tuple[int, float, bool]:
        """The place of a heel in its grid: the index below, the share of the next one, and True
        when it is outside."""
        grid = self.tables.heel_rad
        at = float(np.interp(heel_rad, grid, np.arange(len(grid))))
        h = min(int(at), len(grid) - 2)
        return h, at - h, not grid[0] <= heel_rad <= grid[-1]

    def _read(self, table: Array, h: int, f: float, immersion_m: Array) -> Array:
        """`table` (S, H, K, C) at a heel and at (S) immersions: (S, C), linear in both."""
        grid, s = self.tables.immersion_m, self._stations
        depth = np.clip(immersion_m, 0.0, grid[-1])
        k = np.minimum((np.sqrt(depth / grid[-1]) * (len(grid) - 1)).astype(int), len(grid) - 2)
        share = ((depth - grid[k]) / (grid[k + 1] - grid[k]))[:, None]
        low = (1 - share) * table[s, h, k] + share * table[s, h, k + 1]
        if f == 0.0:
            return low
        high = (1 - share) * table[s, h + 1, k] + share * table[s, h + 1, k + 1]
        return (1 - f) * low + f * high

    def points_ned(self, pose: Pose) -> Array:
        """The places (S, 3) of the axis of each station, NED."""
        return pose.position_m + self._axis @ pose.rotation.T

    def immersion_m(self, pose: Pose, height_m: Array) -> Array:
        """The immersion (S) of each station with the surface `height_m` (S) above calm water.
        Negative: how far the station is above the water."""
        h, f, _ = self._heel(float(np.arctan2(pose.rotation[2, 1], pose.rotation[2, 2])))
        return self._immersion(h, f, pose, height_m)[1]

    def _immersion(self, h: int, f: float, pose: Pose, height_m: Array) -> tuple[Array, Array]:
        """The level of the lowest point of each station and its immersion in the plane of the
        station (S each)."""
        down = pose.rotation[2]
        lowest = (1 - f) * self.tables.lowest_m[:, h] + f * self.tables.lowest_m[:, h + 1]
        depth = pose.position_m[2] + self._axis @ down + height_m
        return lowest, lowest + depth / float(np.hypot(down[1], down[2]))

    def _added_at(self, h: int, f: float, immersion_m: Array) -> Array:
        """The added mass (S, 3, 3) at the immersions with their pile-up."""
        beam = self._read(self.tables.beam_m[..., None], h, f, immersion_m)[:, 0]
        return self._read(self._added, h, f,
                          immersion_m * pile_up(immersion_m, beam)).reshape(-1, 3, 3)

    def _from_ahead(self, values: Array, source_m: Array) -> Array:
        """`values` (S, C) of the stations at the places `source_m`, 0 where there is no hull."""
        padded = np.zeros((len(values) + 2, values.shape[1]))
        padded[1:-1] = values
        k = np.clip(np.searchsorted(self._ends, source_m, side="right") - 1, 0, len(values))
        share = np.clip((source_m - self._ends[k]) / self.tables.length_m, 0.0, 1.0)[:, None]
        return (1 - share) * padded[k] + share * padded[k + 1]

    def load(self, *, start: Pose, end: Pose, nu: ArrayLike, dt_s: float,
             water_start: Water | None = None, water_end: Water | None = None,
             last: HullLoad | None = None) -> HullLoad:
        """The load over one step (module docstring).

        `start`: the pose at the start of the step. `end`: the pose that the velocity `nu` (6,) of
        the start gives after `dt_s`. No water given: calm water. `last`: the load of the step
        before. The momentum of the water then goes on from where that step left it: the real pose
        is a little different from `end`, and a new reading there counts a part of the momentum
        two times. None: the added mass of `start`."""
        nu, x, t = np.asarray(nu, float), self.x_m, self.tables
        count = len(x)
        water0, water1 = water_start or Water.calm(count), water_end or Water.calm(count)
        rho, speed = self.fluid.density_kgm3, float(nu[0])
        down = start.rotation[2]
        heel = float(np.arctan2(down[1], down[2]))
        h, f, out = self._heel(heel)
        h1, f1, _ = self._heel(float(np.arctan2(end.rotation[2, 1], end.rotation[2, 2])))
        lowest, imm0 = self._immersion(h, f, start, water0.height_m)
        imm1 = self._immersion(h1, f1, end, water1.height_m)[1]
        froude = abs(speed) / float(np.sqrt(self.fluid.gravity_ms2 * self._beam))
        if imm0.max() <= 0.0 and imm1.max() <= 0.0:
            return HullLoad(np.zeros((6, 6)), np.zeros(6), np.zeros(count), froude, out,
                            np.zeros((count, 3, 3)))

        # The rows of E: sway, heave and roll of each station from nu.
        across = np.array([0.0, np.cos(heel), -np.sin(heel)])
        into = np.array([0.0, np.sin(heel), np.cos(heel)])
        slope = (1 - f) * self._slope[:, h] + f * self._slope[:, h + 1]
        e = np.zeros((count, 3, 6))
        e[:, 0] = _rows(across, self._axis)
        e[:, 1] = _rows(into, self._axis) + slope[:, None] * _rows(
            _FORWARD, self._axis + lowest[:, None] * into)
        e[:, 2, 3] = 1.0

        # The plane of water that is at x at the end of the step was at x + U dt at its start.
        before = self._added_at(h, f, imm0) if last is None else last.end_added
        after = self._added_at(h1, f1, imm1)
        velocity0 = e @ nu - _of_water(e, water0, start)
        velocity1 = e @ nu - _of_water(e, water1, start)
        source = x + speed * dt_s
        before = self._from_ahead(before.reshape(count, 9), source).reshape(count, 3, 3)
        velocity0 = np.stack([np.interp(source, x, v) for v in velocity0.T], axis=1)
        entry = after[:, 1, 1] > before[:, 1, 1]
        kept = np.where(entry[:, None, None], before, after)

        reach = 0.34 * self._beam * froude if speed > 0.0 else 0.0
        weight = t.length_m * (np.tanh(2.5 * (x - self._transom) / reach) if reach > 0.0
                               else np.ones(count))
        pushed = (weight[:, None, None] * e).reshape(-1, 6)
        added = rho * pushed.T @ (after @ e).reshape(-1, 6)
        change = after @ velocity1[..., None] - kept @ velocity0[..., None]
        wrench = -rho / dt_s * pushed.T @ change.ravel()
        if imm0.max() > 0.0:
            wrench += self._still(self._values(h, f, imm0), imm0 > 0.0, weight, nu, down, across,
                                  into, water0.velocity_ms @ start.rotation)
            if self._sharp_stern and speed > 0.0 and down[0] < 0.0:
                wrench += self._dry_stern(self._values(h, f, imm0).area_m2 * weight, speed, imm0,
                                          lowest, down, into)
            if self._wave is not None and speed > 0.0:
                wrench += self._wave_drag(self._wave, self._values(h, f, imm0), speed,
                                          imm0 - lowest, lowest, down, across, into)
        return HullLoad(added, wrench, np.maximum(imm0, 0.0), froude, out, after)

    def _values(self, h: int, f: float, immersion_m: Array) -> _Values:
        found = self._read(self._plain, h, f, immersion_m)
        return _Values(found[:, 0], found[:, 1:3], found[:, 3], found[:, 4])

    def _dry_stern(self, area: Array, speed: float, immersion_m: Array, lowest: Array,
                   down: Array, into: Array) -> Array:
        """The wrench of the backward part of the static pressure on the bottom, the bow up
        (module docstring). `area` (S): the wet areas times their part of the length."""
        rho, g = self.fluid.density_kgm3, self.fluid.gravity_ms2
        level = float(np.hypot(down[1], down[2]))  # the cosine of the trim
        depth = float(immersion_m[0]) * level - 0.5 * self.tables.length_m * float(down[0])
        dry = min(1.0, speed**2 / (2.0 * g * depth)) if depth > 0.0 else 1.0
        slope = min(-float(down[0]) / level, _TAN_LAST)
        ahead = (_FORWARD - down[0] * down) / level
        return _rows(ahead, self._axis + lowest[:, None] * into).T @ (-rho * g * slope * dry * area)

    def _wave_drag(self, wave: WaveTables, at: _Values, speed: float, depth: Array,
                   lowest: Array, down: Array, across: Array, into: Array) -> Array:
        """The wrench of the wave drag less the steady pressure drag of the strips (module
        docstring). `depth` (S): the depth of the axis of each station."""
        x = self.x_m - self.x_m.mean()
        slope = float(x @ depth / (x @ x))
        deepest = float((lowest + depth.mean() + slope * x).max())
        level = float(np.hypot(down[1], down[2]))
        drag = self.fluid.density_kgm3 * wave.added(speed / level, slope, deepest)
        points = self._axis + at.centroid_m[:, :1] * across + at.centroid_m[:, 1:] * into
        middle = at.area_m2 @ points / at.area_m2.sum()
        ahead = (_FORWARD - down[0] * down) / level
        return -drag * _rows(ahead, middle[None])[0]

    def steady_pressure_drag(self, speed_ms: float, slope: float, deepest_m: float) -> float:
        """The backward pressure force (N, level) of the strips of an upright hull in steady motion
        in calm water: `slope` and `deepest_m` as in `hydrosandbox.hull.wave`."""
        trim = -float(np.arctan(slope))
        c, s = float(np.cos(trim)), float(np.sin(trim))
        turn = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
        upright = self._heel(0.0)[:2]
        dry = self._immersion(*upright, Pose(turn, np.zeros(3)), np.zeros(len(self.x_m)))[1]
        pose = Pose(turn, np.array([0.0, 0.0, (deepest_m - float(dry.max())) * c]))
        nu = np.concatenate([turn.T @ np.array([speed_ms, 0.0, 0.0]), np.zeros(3)])
        load = self.load(start=pose, end=pose, nu=nu, dt_s=1e-4)
        rubbed = self._friction(self._values(*upright, load.immersion_m), load.immersion_m > 0.0,
                                self._axis, nu, np.zeros((len(self.x_m), 3)))
        return -float((turn @ (load.wrench - rubbed)[:3])[0])

    def _still(self, at: _Values, wet: NDArray[np.bool_], weight: Array, nu: Array, down: Array,
               across: Array, into: Array, water: Array) -> Array:
        """The wrench of the terms that the pose and the velocity of the start give: the weight of
        the water, the friction and the side drag. `water` (S, 3): its velocity in body axes."""
        x, length, rho = self.x_m, self.tables.length_m, self.fluid.density_kgm3
        points = self._axis + at.centroid_m[:, :1] * across + at.centroid_m[:, 1:] * into
        side_rows = _rows(across, points)
        wrench = _rows(down, points).T @ (-rho * self.fluid.gravity_ms2 * at.area_m2 * weight)
        wrench += self._friction(at, wet, points, nu, water)

        side = side_rows @ nu - water @ across
        run = np.maximum(x[wet].max() + 0.5 * length - x, 0.0)
        past = abs(float(nu[0])) * at.side_m  # at rest: the constant value of C_D
        s = np.divide(np.abs(side) * run, past, where=past > 0.0,
                      out=np.full(len(x), _CD_LAST))
        wrench += side_rows.T @ (-0.5 * rho * length * side_drag_coefficient(s) * at.side_m
                                 * side * np.abs(side))
        return wrench

    def _friction(self, at: _Values, wet: NDArray[np.bool_], points: Array, nu: Array, water: Array
                  ) -> Array:
        """The wrench of the friction at the `points` (S, 3) of the stations."""
        length = self.tables.length_m
        rows = _rows(_FORWARD, points)
        along = rows @ nu - water[:, 0]
        wet_length = float(np.ptp(self.x_m[wet])) + length
        reynolds = np.maximum(np.abs(along) * wet_length / self.fluid.viscosity_m2s, _RE_LEAST)
        friction = 0.075 / (np.log10(reynolds) - 2.0) ** 2
        return rows.T @ (-0.5 * self.fluid.density_kgm3 * length * friction * at.girth_m
                         * along * np.abs(along))
