"""The forces of the water on one hull, over one time step (hull contact design, sections 4, 5).

A strip method: each station of `hydrosandbox.hull.tables` moves the water in its own plane, and
the force on it is the rate of change of the momentum of that water, plus the weight of the water
that it displaces (`garme2005` eq. 1 to 4). All values are fp64, all arrays are NumPy. The equations
of this docstring are in compiled code: `kernels.hull_load`, which also has their constants.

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

**The weight of the water** is the mean of that at the start and at the end of the step, each with
its own pose (mid-step body design, 2026-12-31): with the mean velocity in the pose of the body, a
floating hull then gets no false growth and no false damping from the length of the step.

**The pile-up.** The added mass is read at the immersion times `C_pu = pi/2 - beta (1 - 2/pi)`
(`garme2005` eq. 13, after Keuning). `beta` is the deadrise angle of a wedge. HS takes
`beta = atan(immersion / half water line beam)`: exact for a wedge, a choice with no source for a
round section. For a deep section `beta` goes to 90 deg and the factor to 1.

**The transom.** The 2-D load, with the weight of the water, is multiplied by `tanh(2.5 x1 / a)`
(`garme2005` eq. 21, 22), `x1` the distance to the transom, `a = min(0.34 B C_v, 1.36 b)`. `B` is
the largest beam, `b` the water line beam at the transom, the mean of its values at the start and
the end of the step. A dry transom has no loss. The first term is the source, for steady planing
with wet chines and `C_v = U / sqrt(g B)` of 2 to 4. The second is `0.34 x 4 b`: the source at the
end of its range, with the wet width in place of `B`. In a fast landing only a narrow part is wet,
and the loss goes with the wet width (`milwitzky1948` eq. 48, 49; the discussion of `garme2005`).
The factor 1.36 with `b` is a choice, checked with the landings of `smiley1952`: `milwitzky1948` has
0.45, but the entry force of HS is 10 to 25 % too high and 1.36 makes up for a part of that.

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

**The waves that the hull makes** in heave and pitch: with `Hull.wave_drag`
only, `hydrosandbox.hull.radiation`.

Not in the model: the waves of sway, roll and yaw, the slope of the sea across a station, the
measured downward force at exit (`tveitnes2001` eq. 7-25).
"""

from dataclasses import dataclass, replace
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.hull.radiation import RadiationTables
from hydrosandbox.hull.tables import StationTables
from hydrosandbox.hull.wave import WaveTables

__all__ = ["Fluid", "HullLoad", "HullStrips", "Pose", "Water", "pile_up", "side_drag_coefficient"]

Array = NDArray[np.float64]


def _plain(values: ArrayLike) -> Array:
    """A new float64 C-contiguous array: Numba compiles a kernel again for a read-only one."""
    return np.array(values, dtype=np.float64, order="C")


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
      density. The next step starts from it (`last`).
    - `place` (S, 4), `lift_n` (S), `lifted` (S, 6): the centroid of the wet area (m, body axes)
      and the water line beam (m) of each station, and its upward force less the weight of the water
      that it displaces, `lift_n - lifted @ a` (N): for the waves of the desk.
    - `heave` (S, 6), `down_ms`, `depth_m`, `weight_m` (S): for the waves that the hull makes
      (`hydrosandbox.hull.radiation`, `with_waves`): the row of a force down on each station, its
      velocity down against the water at the start of the step without the part of a level motion,
      its immersion at the end (0: dry) and its length times the transom factor."""

    added: Array
    wrench: Array
    immersion_m: Array
    beam_froude: float
    heel_out: bool
    end_added: Array
    place: Array
    lift_n: Array
    lifted: Array
    heave: Array
    down_ms: Array
    depth_m: Array
    weight_m: Array

    def with_waves(self, force_n: Array, length_m: float, down: Array) -> HullLoad:
        """This load with the force down `force_n` (S,) of the waves on each station, times the
        transom factor. `length_m`: that of a station; `down` (3,): the vertical in body axes."""
        push = force_n * self.weight_m / length_m
        return replace(self, wrench=self.wrench + push @ self.heave,
                       lift_n=self.lift_n - push * (self.heave[:, :3] @ down))


def pile_up(immersion_m: ArrayLike, beam_m: ArrayLike) -> Array:
    """The factor `C_pu` on the immersion (module docstring); `beam_m` is the full water line
    beam. 1 for a dry station."""
    from hydrosandbox.kernels import pile_up as factor

    return np.vectorize(factor, otypes=[float])(
        np.asarray(immersion_m, float), np.asarray(beam_m, float))


def side_drag_coefficient(s: ArrayLike) -> Array:
    """`C_D` of `faltinsen2005` eq. 10.65 at `s = V t / R`; constant above 25."""
    from hydrosandbox.kernels import side_drag_coefficient as coefficient

    return np.vectorize(coefficient, otypes=[float])(np.asarray(s, float))


class HullStrips:
    """One hull that is ready to give its load: its tables, packed for one read a step, and
    `at_m`, the origin of its mesh in body axes. `sharp_stern`: the tables end at a stern edge
    that the water leaves (module docstring, "The static pressure on a dry stern"). `wave`: the
    tables of the wave drag, or None for a hull without it. `radiation`: the tables of the waves
    that it makes (`hydrosandbox.hull.radiation`), or None. `load` does not have the force of those
    waves: two hulls can share them, so `hydrosandbox.sim.hulls` adds it."""

    def __init__(self, tables: StationTables, at_m: ArrayLike, fluid: Fluid, *,
                 sharp_stern: bool = False, wave: WaveTables | None = None,
                 radiation: RadiationTables | None = None) -> None:
        t, shape = tables, tables.area_m2.shape
        self.tables, self.fluid = tables, fluid
        self.wave, self.has_wave, self.radiation = wave, wave is not None, radiation
        self.x_m = t.x_m
        self.at_m = tuple(float(v) for v in np.asarray(at_m, float))
        self._axis = np.asarray(at_m, float) + t.x_m[:, None] * np.array([1.0, 0.0, 0.0])
        self._heels, self._lowest = _plain(t.heel_rad), _plain(t.lowest_m)
        # The columns of `kernels.hull_load`, in the order of `kernels.HULL_AREA` and the others.
        table = np.concatenate(
            [each.reshape(*shape, -1) for each in (t.area_m2, t.centroid_m, t.girth_m, t.side_m,
                                                   t.beam_m, t.added_m)], axis=-1)
        # One more place at each end: no hull in front of the bow or behind the transom.
        ends = np.concatenate([[t.x_m[0] - t.length_m], t.x_m, [t.x_m[-1] + t.length_m]])
        none = np.zeros(2)
        waves = ((none, none, none, np.zeros((0, 0, 0))) if wave is None else
                 (wave.speed_ms, wave.slope, wave.deepest_m, wave.net_m4s2))
        self._fixed: tuple[Any, ...] = (
            self._heels, _plain(t.immersion_m), table, self._lowest,
            _plain(-np.gradient(t.lowest_m, t.x_m, axis=0)), _plain(t.x_m), self._axis, ends,
            float(t.length_m), float(t.beam_m.max()), float(t.x_m[0]) - 0.5 * t.length_m,
            sharp_stern, *map(_plain, waves), float(fluid.density_kgm3), float(fluid.viscosity_m2s),
            float(fluid.gravity_ms2))

    def line_ned(self, pose: Pose) -> tuple[Array, Array]:
        """The place of the axis of the first station (3,), NED, and the step (3,) from one station
        to the next: the stations are the middles of equal slices."""
        return (pose.position_m + pose.rotation @ self._axis[0],
                pose.rotation[:, 0] * self.tables.length_m)

    def immersion_m(self, pose: Pose, height_m: Array) -> Array:
        """The immersion (S) of each station with the surface `height_m` (S) above calm water, in
        the plane of the station. Negative: how far the station is above the water."""
        from hydrosandbox.kernels import hull_immersion

        out = np.empty(len(self.x_m))
        hull_immersion(self._heels, self._lowest, self._axis, _plain(pose.rotation[2]),
                       float(pose.position_m[2]), _plain(height_m), out)
        return out

    def load(self, *, start: Pose, end: Pose, nu: ArrayLike, dt_s: float,
             water_start: Water | None = None, water_end: Water | None = None,
             last: HullLoad | None = None) -> HullLoad:
        """The load over one step (module docstring).

        `start`: the pose at the start of the step. `end`: the pose that the velocity `nu` (6,) of
        the start gives after `dt_s`. No water given: calm water. `last`: the load of the step
        before. The momentum of the water then goes on from where that step left it: the real pose
        is a little different from `end`, and a new reading there counts a part of the momentum
        two times. None: the added mass of `start`."""
        return self._load(start, end, nu, dt_s, water_start, water_end, last)[0]

    def _load(self, start: Pose, end: Pose, nu: ArrayLike, dt_s: float, water_start: Water | None,
              water_end: Water | None, last: HullLoad | None) -> tuple[HullLoad, Array]:
        """`load`, and the part of its wrench (6,) that is the friction. Compiled
        (`kernels.hull_load`)."""
        from hydrosandbox.kernels import hull_load

        count = len(self.x_m)
        water0, water1 = water_start or Water.calm(count), water_end or Water.calm(count)
        added, wrench, rubbed = np.empty((6, 6)), np.empty(6), np.empty(6)
        immersion, after = np.empty(count), np.empty((count, 9))
        place, lift, lifted = np.empty((count, 4)), np.empty(count), np.empty((count, 6))
        heave, (going, deep, weight) = np.empty((count, 6)), np.empty((3, count))
        before = np.empty((count, 9)) if last is None else last.end_added.reshape(count, 9)
        step: tuple[Any, ...] = (
            _plain(start.rotation), float(start.position_m[2]), _plain(end.rotation),
            float(end.position_m[2]), _plain(nu), float(dt_s), _plain(water0.height_m),
            _plain(water0.velocity_ms), _plain(water1.height_m), _plain(water1.velocity_ms),
            last is not None, before, added, wrench, rubbed, immersion, after,
            place, lift, lifted, heave, going, deep, weight)
        froude, out = hull_load(*self._fixed, *step)
        return (HullLoad(added, wrench, immersion, froude, out, after.reshape(count, 3, 3),
                         place, lift, lifted, heave, going, deep, weight), rubbed)

    def steady_pressure_drag(self, speed_ms: float, slope: float, deepest_m: float) -> float:
        """The backward pressure force (N, level) of the strips of an upright hull in steady motion
        in calm water: `slope` and `deepest_m` as in `hydrosandbox.hull.wave`."""
        trim = -float(np.arctan(slope))
        c, s = float(np.cos(trim)), float(np.sin(trim))
        turn = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
        dry = self.immersion_m(Pose(turn, np.zeros(3)), np.zeros(len(self.x_m)))
        pose = Pose(turn, np.array([0.0, 0.0, (deepest_m - float(dry.max())) * c]))
        nu = np.concatenate([turn.T @ np.array([speed_ms, 0.0, 0.0]), np.zeros(3)])
        load, rubbed = self._load(pose, pose, nu, 1e-4, None, None, None)
        return -float((turn @ (load.wrench - rubbed)[:3])[0])
