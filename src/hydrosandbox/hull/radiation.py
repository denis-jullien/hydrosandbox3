"""The waves that the hulls make when they move in the water (hull design 5, 2026-12-30).

SOURCE Ohkusu and Faltinsen, "Prediction of Radiation Forces on a Catamaran at High Froude Number"
(`navalhydro1990`), eq. 19 to 29, without the terms of the steady flow (`m_j`: their tests are not
nearer with them). A **slice** is a plane of water that stands still while the hull goes through it.
The flow potential in it is `phi_b + phi_w`. `phi_b`: sources on the section, each with its opposite
image above the water; this is the added mass A of `hydrosandbox.hull.section`. `phi_w`: free waves,

    phi_w = sum a_k cos(k y) exp(-k z),     a_k'' + g k a_k = g c_k
    c_k = -(dk / pi) sum over all sources of q exp(-k z) cos(k y)

(his memory integral, eq. 23, as one equation for each wave number). No water goes through the
section, so its sources follow from its velocity V down and from the waves:

    momentum of the slice / rho = A V - felt . a,     sum over its sources = sent . V - S a

The force is the change of the momentum. `hydrosandbox.hull.forces` has the part `A V`; this module
has the part of the waves: it adds a force to each station of a hull. At rest the slices stay under
the hull, and this is the strip theory of `faltinsen2005` section 7.2.3.

**Two hulls.** A `pair` is two hulls of one file at the same place to each side. They act on one set
of waves, which is even about the middle plane. So opposite motions of the two (roll) make no waves.
A 2-D theory makes the effect between the hulls too strong at low speed (`faltinsen2005` section
7.2.5). Another hull is alone, about its own centre plane.

**Only the motion (a choice of HS with no source, ruling of Denis, 2026-12-30).** V is here the
velocity of the section down against the water from the vertical velocity and the rotation of the
hull. The part `U x slope` of a level motion ahead makes no waves in this module. So the steady
lift is that of `hydrosandbox.hull.forces` and the steady drag that of
`hydrosandbox.hull.wave`. With that part, the median error of the steady lift of the MiniPOC goes
from 5.6 to 7.8 % (54 CFD cases).

**Other choices of HS with no source.** The tables are upright, and they are read at the
immersion with no pile-up: these waves are the rise of the water. With the pile-up of the added mass
the damping of a half circle is 9 to 65 % below the tests of `vugts1968`, without it 5 %. When the
immersion changes, the momentum of the waves changes with it in both directions, also at an exit.
When the deck goes under water, the waves keep the section of that moment: the values of a section
fully under water gave 6 % of the energy of a crash back to the hull. When all hulls are dry the
waves are forgotten.

**The numbers (no physics).** `WAVES` wave numbers up to `REACH / beam`, with equal steps in
frequency. A finite set of waves comes back to the hull after `2 pi / step`: the decay `DECAY x
step` of each wave stops that. The sources also make waves in the water inside the section, which is
not there. With a finite set some of these grow. A lid on that water, a pressure against its
velocity, stops most of them: its rate is `LID sqrt(g / beam)` with the beam of the section at the
water line. The waves of more than half of the largest frequency decay faster, up to `BEACH` times
their frequency. The maker of the tables calculates the growth at each entry; when waves still grow
it makes `S` smaller in steps of 5 % until they die out (2 of 620 entries of the POC). `S` keeps its
`RANK` largest parts. The hull has `SLICES` slices of water on its length.
"""

from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from multiprocessing import get_context
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.hull.section import influence, panels
from hydrosandbox.hull.tables import PANELS, StationTables, cut, one_blas_thread, wet_lines

if TYPE_CHECKING:
    from hydrosandbox.hull.forces import HullLoad

__all__ = ["BEACH", "DECAY", "LID", "RANK", "REACH", "SLICES", "WAVES", "HullWaves",
           "RadiationTables", "WaveState", "radiation_tables", "section_waves", "wave_numbers"]

Array = NDArray[np.float64]
WAVES = 48
REACH = 20.0  # the largest wave number times the beam
DECAY = 0.5  # of each wave, times the step in frequency
LID = 1.6  # the damping of the inner surface, times sqrt(g / its beam)
BEACH = 0.2  # more decay of the short waves: 0 at half of the largest frequency, then up to this
RANK = 12
SLICES = 20  # along the hull; 15 and 120 agree within 0.5 % on the catamaran of the source


def wave_numbers(beam_m: float, count: int = WAVES) -> tuple[Array, Array]:
    """The wave numbers k (K,) in 1/m and their shares dk (K,), for a hull of this beam."""
    root = np.linspace(0.0, np.sqrt(REACH / beam_m), count + 1)
    middle = 0.5 * (root[1:] + root[:-1])
    return middle**2, 2.0 * middle * np.diff(root)


def section_waves(lines: Sequence[ArrayLike], k_m: Array, *, per_run: int = PANELS,
                  apart_m: float = 0.0) -> tuple[Array, Array, Array, Array]:
    """`felt` (K,), `sent` (K,), `S` (K, K) and the lid (K, K) of the wet section `lines` (as
    `added_mass_m2`), for the wave numbers `k_m`. `apart_m`: the place of y = 0 of `lines`; other
    than 0, the mirrored section is there too, with the same motion, and the values are those of
    one of the two. The lid is the integral of `cos(k y) cos(k' y)` over the water plane inside the
    section."""
    points = [np.asarray(line, dtype=np.float64) + (apart_m, 0.0) for line in lines]
    fine, coarse = (_solved(points, k_m, count, apart_m != 0.0)
                    for count in (2 * per_run, per_run))
    felt, sent, own = (2.0 * f - c for f, c in zip(fine, coarse, strict=True))
    lid = np.zeros((len(k_m), len(k_m)))
    for line in points:
        if line[0, 1] == line[-1, 1] == 0.0:  # else the section is under water
            for each in (k_m[:, None] + k_m, k_m[:, None] - k_m):
                # int cos(q y) dy; np.sinc has pi in it.
                a, b = line[0, 0], line[-1, 0]
                lid += 0.5 * abs(b - a) * (np.sinc(each * (b - a) / (2 * np.pi))
                                           * np.cos(each * 0.5 * (a + b)))
    return felt, sent, own, lid


def _solved(lines: Sequence[Array], k: Array, per_run: int, twin: bool
            ) -> tuple[Array, Array, Array]:
    """`felt`, `sent` and `S` of `section_waves` with one panel count."""
    pieces = [panels(line, per_run) for line in lines]
    a = np.concatenate([p[:-1] for p in pieces])
    b = np.concatenate([p[1:] for p in pieces])
    d = b - a
    length = np.hypot(d[:, 0], d[:, 1])
    normal = np.stack([-d[:, 1], d[:, 0]], axis=1) / length[:, None]
    middle = 0.5 * (a + b)
    potential, flow = np.zeros((len(a), len(a))), np.zeros((len(a), len(a)))
    for side in (1.0, -1.0) if twin else (1.0,):
        for up in (1.0, -1.0):
            mirror = np.array([side, up])
            each, velocity = influence(middle, a * mirror, b * mirror)
            potential += up * each
            flow += up * np.einsum("pnk,pk->pn", velocity, normal)
    y, z = middle[:, :1], middle[:, 1:]
    fall = np.exp(-z * k)
    wave = np.cos(y * k) * fall
    through = -k * fall * (np.sin(y * k) * normal[:, :1] + np.cos(y * k) * normal[:, 1:])
    # The strength of the sources for a unit velocity down, and against each unit wave.
    made = np.linalg.solve(flow, np.column_stack([normal[:, 1], -through]))
    pressed = length * normal[:, 1]
    sent = (wave * length[:, None]).T @ made
    return pressed @ (wave + potential @ made[:, 1:]), sent[:, 0], -sent[:, 1:]


@dataclass(frozen=True, eq=False)
class RadiationTables:
    """The tables of a hull: S stations, D immersions, K waves, R columns; read-only.

    - `x_m` (S), `immersion_m` (D): the grids, those of its station tables.
    - `beam_m`: the beam that the wave numbers `k_m`, `dk_m` (K) go with. `apart_m`: the distance
      of the hull to the middle plane of a pair, or 0.
    - `felt_m2`, `sent_m` (S, D, K): the two rows of the module docstring.
    - `give_m`, `take` (S, D, R, K): `S = sum over r of give[r] take[r]`.
    - `lid_m` (S, D, R, K): the lid is `sum over r of lid[r] lid[r]`."""

    x_m: Array
    immersion_m: Array
    beam_m: float
    apart_m: float
    k_m: Array
    dk_m: Array
    felt_m2: Array
    sent_m: Array
    give_m: Array
    take: Array
    lid_m: Array


type _Task = tuple[list[Array], float, Array, Array, Array, float, float]


def _station(task: _Task) -> tuple[Array, Array, Array, Array, Array]:
    """`felt`, `sent`, `give`, `take` and `lid` (D, ..) of one station: one task of a worker.
    `task`: its contours, its lowest point, the immersions, the wave numbers and
    their shares, the beam, `apart_m`."""
    loops, lowest, immersion, k, dk, beam, apart = task
    felt, sent = np.zeros((2, len(immersion), len(k)))
    give, take, lid = np.zeros((3, len(immersion), RANK, len(k)))
    for d in range(1, len(immersion)):
        lines = wet_lines(loops, lowest - immersion[d])
        inside = sum(float(np.ptp(line[:, 0])) for line in lines if line[0, 1] == line[-1, 1] == 0)
        if inside == 0.0 and d > 1:  # the deck is under water
            for each in (felt, sent, give, take, lid):
                each[d] = each[d - 1]
            continue
        felt[d], sent[d], own, inner = section_waves(lines, k, apart_m=apart)
        u, size, v = np.linalg.svd(own)
        give[d], take[d] = (u[:, :RANK] * size[:RANK]).T, v[:RANK]
        size, u = np.linalg.eigh(inner)
        lid[d] = (u[:, -RANK:] * np.sqrt(size[-RANK:].clip(min=0.0))).T
        if inside > 0.0:
            lid[d] *= (beam / inside) ** 0.25  # the lid is a product of two; its rate has the root
        share = 1.0
        while share > 0.0 and _growth(share * give[d].T @ take[d], lid[d].T @ lid[d], k, dk,
                                      beam) > 0.0:
            share = max(share - 0.05, 0.0)
        give[d] *= share
    return felt, sent, give, take, lid


def _decay(k: Array, beam: float) -> Array:
    """The rate of decay of each wave (K,), divided by the root of the gravity."""
    root = np.sqrt(k)
    high = np.clip(2.0 * root * np.sqrt(beam / REACH) - 1.0, 0.0, 1.0)
    return DECAY * np.sqrt(REACH / beam) / len(k) + BEACH * high * root


def _growth(own: Array, lid: Array, k: Array, dk: Array, beam: float) -> float:
    """The largest rate of growth of the waves under a section at rest, divided by the root of the
    gravity; below 0 when all of them die out."""
    count, decay, push = len(k), _decay(k, beam), (dk / np.pi)[:, None]
    stiff = np.diag(k + decay**2) - push * own
    damp = push * lid * LID / np.sqrt(beam) + 2.0 * np.diag(decay)
    return float(np.linalg.eigvals(np.block([[np.zeros((count, count)), np.eye(count)],
                                             [-stiff, -damp]])).real.max())


def radiation_tables(triangles_m: ArrayLike, tables: StationTables, *, apart_m: float = 0.0,
                     workers: int = 1) -> RadiationTables:
    """The tables of the closed mesh `triangles_m` (T, 3, 3) with its station `tables`. `workers` >
    1 needs a `__main__` guard in the caller."""
    tri = np.asarray(triangles_m, dtype=np.float64)
    upright = int(np.abs(tables.heel_rad).argmin())
    beam = float(tables.beam_m[:, upright].max())
    k, dk = wave_numbers(beam)
    tasks: list[_Task] = [
        (cut(tri, float(x)), float(low), np.array(tables.immersion_m), k, dk, beam,
         abs(apart_m))
        for x, low in zip(tables.x_m, tables.lowest_m[:, upright], strict=True)]
    if workers <= 1:
        found = [_station(task) for task in tasks]
    else:
        with (one_blas_thread(),
              ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool):
            found = list(pool.map(_station, tasks))
    arrays = [np.stack(each) for each in zip(*found, strict=True)]
    for array in (k, dk, *arrays):
        array.setflags(write=False)
    return RadiationTables(tables.x_m, tables.immersion_m, beam, abs(apart_m), k, dk, *arrays)


@dataclass(frozen=True, eq=False)
class WaveState:
    """The waves in the N slices of water after a step. Nothing changes it.

    - `aft_m`: the x of the first slice in the axes of the hull.
    - `height`, `rate` (N, K): `a_k` and its rate of change.
    - `momentum` (H, N): what each hull feels of each slice, `felt . a`, divided by the density."""

    aft_m: float
    height: Array
    rate: Array
    momentum: Array


class HullWaves:
    """The waves of a hull or of a pair, ready for the steps of a flight."""

    def __init__(self, tables: RadiationTables, hulls: int, density_kgm3: float,
                 gravity_ms2: float, *, slices: int = SLICES) -> None:
        t = tables
        self.tables, self.hulls = tables, hulls
        length = float(t.x_m[1] - t.x_m[0])
        self._ends = float(t.x_m[0]) - 0.5 * length, float(t.x_m[-1]) + 0.5 * length
        self.spacing_m = (self._ends[1] - self._ends[0]) / slices
        self._count = slices + 2
        rate = np.sqrt(gravity_ms2 / t.beam_m)
        arrays = (np.array(each, dtype=np.float64, order="C") for each in (
            t.x_m, t.immersion_m, t.dk_m, np.sqrt(gravity_ms2 * t.k_m), t.felt_m2, t.sent_m,
            t.give_m, t.take, t.lid_m))
        self._fixed: tuple[Any, ...] = (*arrays, *self._ends, self.spacing_m,
                       np.sqrt(gravity_ms2) * _decay(t.k_m, t.beam_m), LID * rate,
                       float(density_kgm3), float(gravity_ms2))

    def still(self) -> WaveState:
        """Water with no waves."""
        shape = self._count, len(self.tables.k_m)
        return WaveState(self._ends[0] - 0.5 * self.spacing_m, np.zeros(shape), np.zeros(shape),
                         np.zeros((self.hulls, self._count)))

    def step(self, last: WaveState | None, loads: Sequence[HullLoad | None], speed_ms: float,
             dt_s: float) -> tuple[WaveState, Array]:
        """The waves after a step and the mean force down on each station of each hull over it, N,
        (H, S), with no transom factor. `loads`: the loads of the hulls over this step (None: a dry
        hull). `last`: the waves before it, None for water with none."""
        from hydrosandbox.kernels import hull_waves

        was, stations = last or self.still(), len(self.tables.x_m)
        down, depth = np.zeros((2, self.hulls, stations))
        for h, load in enumerate(loads):
            if load is not None:
                down[h], depth[h] = load.down_ms, load.depth_m
        height, rate = was.height.copy(), was.rate.copy()
        momentum, force = was.momentum.copy(), np.empty((self.hulls, stations))
        step: Any = hull_waves  # the checker reads a compiled function with a wrong signature
        aft = step(*self._fixed, float(speed_ms), float(dt_s), down, depth, was.aft_m, height, rate,
                   momentum, force)
        return WaveState(aft, height, rate, momentum), force
