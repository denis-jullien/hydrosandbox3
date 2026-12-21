"""The universal wave table (free-surface design 5.5, 7, 11): five functions of (a, b, z').

A pair of a receiver and a source enters the wave part (I2 + I3 of `morch1992`) only through
`a = k0 dx_M`, `b = k0 |dy_M|`, `z' = k0 (d_receiver + d_source)` (`z' = -k0 (z + zeta)` in the
frame of `morch1992`, z up), times `k0^2` (`wave_kernel.wave_part_d2`: the value is
`k0^2 F(k0 dx, k0 dy, k0 zsum)`). So one table of F serves every craft, speed and pose. Its
entries are the five independent entries of the 2 x 3 block `d2 (I2 + I3) / d(eta, zeta) d(x, y,
z)` (`FUNCTIONS`); the sixth is `d2/dzeta dy = -d2/deta dz` (`morch1992` App. B: B7 = -B6). The
three functions of the (claimed) fcs-sandbox2 table and two of the x column (spec 5.5).

Segment velocity (`segment_velocity_from_table`), per unit circulation, frame of `morch1992`:
`(1 / 4 pi) k0^2 ds [-F_eta sin(beta) + F_zeta cos(beta)]`, one row of three per function row;
the one-point form of `wave_kernel.segment_wave_velocity` (`morch1992` Eq. 2.2.14 with I1 dropped,
differentiated as Eq. 2.5.2-2.5.3).

The axes (the method of the claimed fcs-sandbox2 table, recon C §4.1; no number of it is used):

- a on a sinh map `a = s sinh(u)`, u uniform, symmetric about 0. b on the same map from 0, and z'
  on a log map `z' = e^w`, w uniform. Near the source the functions change over a length of
  about z' (behind a shallow source F_eta_y is about 4 / z'^2, the -2 x biplane image of the
  trailing legs, `morch1992` §2.2.3, and it rises from the upstream value over |a| of about z'),
  so the sinh scale s is `z_min`: the cells are about `s du` wide at 0 and `a du` wide far away.
- One ghost node beyond each end of each axis, from the kernel itself (no extrapolation). The b
  ghost is at b < 0: the kernel at dy < 0 gives the mirror `F(-b) = parity F(b)` by itself.
- Read: separable Catmull-Rom (uniform in u and w), C1 in a, b and z'. A read outside the range
  is clamped to the end of the axis and counted (spec 5.5: clamp, count, health line; no refusal
  in a step).
- Built in fp64 by `wave_kernel.wave_part_d2` at k0 = 1, stored in fp32.

The range of `FULL_GRID` (spec 11: from the crafts and the speeds). Measured on the craft files
`vessels/minipoc/minipoc.py` and `vessels/kitefoil/kitefoil.py` with `hs.load`, at rest, in body
axes (task 9 probe): the sources are the spanwise bound segment middles of the lifting parts that
are not struts (all of them, the trailing-edge segment too: at most one panel chord more), the
receivers the collocation points and segment middles of the same parts.

- `CRAFT_EXTENTS`: per craft the largest |dx| and |dy| over all pairs and the deepest source
  or receiver at the lowest ride height, taken as the ride height with the top of the struts at
  the calm plane. MiniPOC 0.8713, 1.0369, 0.3471 m; kitefoil 0.5858, 0.5941, 0.9190 m (front
  wing 0.0390 m below the body origin, mast top 0.8800 m above it).
  `tests/solver/test_wave_table.py` measures them again from the craft files.
- `DEPTH_FLOOR_M` 1 mm (`morch1992` §2.5): the shallowest source or receiver.
- `U_LOW_MS` 2.0 m/s: a controller call with no source (stage 5 decisions design, item 1; it
  was 3.0, the lowest end of the `speed_range_ms` of the two crafts: kitefoil 3.0, MiniPOC 4.5).
  The W5 wing at a chord Froude number of 1.6 needs b 2.13, and the crafts get the wave part
  down to about 2 m/s (take-off and low speed). Cost if wrong: a larger table (626 MB with the
  a density of 48, was 254 MB) and a longer build; below the P4 speed of a craft k0 stays at
  its value there.
  `U_TOP_MS` 20 m/s: above the highest end of the speed ranges of the crafts of `vessels/`
  (POC 35 kn = 18.0 m/s; MiniPOC 8.0, kitefoil 5.0).
- So `a_max = k0(U_LOW) max dx` (2.1361) and `b_max = k0(U_LOW) max dy` (2.5421), both from the
  MiniPOC; `z_min = k0(U_TOP) 2 DEPTH_FLOOR` (4.903e-5), `k0(U) = g / U^2`.
- `z_max` (6.7023): the largest `k0(U_c) 2 depth_c` over the crafts, U_c the speed at which the
  a and b of craft c stay inside the table (the kitefoil: 1.6399 m/s, 2 x 0.919 m; the MiniPOC
  2.0 m/s gives 1.702). So no pair of these crafts clamps in z' at or above its P4 speed. The
  kitefoil U_c is below `U_LOW_MS` (its |dx| and |dy| are smaller than those of the MiniPOC),
  and it sets z_max. With this rule the table was 315 MB at the a density of 24, below the
  800 MB stop of the design, so the rule stays; z_max at max(U_c, U_LOW_MS) per craft would
  give 4.506 and 304 MB.
- The default of `Solve.wave_min_speed_ms` (plan ruling P4) is `min_speed_ms(grid, dx, dy,
  depth_sum)`: the lowest speed at which a, b and z' all stay inside the table. The MiniPOC
  gives 2.0 m/s, the kitefoil 1.64 m/s. Below that speed k0 stays at its value there (task 10).
  Above `U_TOP_MS` the shallowest pairs read z' clamped at `z_min` (counted).
- The POC (`vessels/poc/poc.py`, the full craft with struts and aft units) does not set the
  range: it is checked against it. |dx| 6.5518 m, |dy| 7.7763 m, deepest point 2.6742 m below the
  top of its struts: its P4 speed is 5.48 m/s (from a; b gives 5.48 m/s too), where its z' is at
  most 1.74, inside. That is below 7.717 m/s, the low end of the speed range of its solve.

The node density (nodes per unit of u or w, `FULL_DENSITY`) is a measured choice (no source): the
Catmull-Rom error at random craft pairs, estimated from the kernel on the 4 x 4 x 4 stencil of
each pair before the build (`scripts/make_wave_table.py`, task 9 of the stage 5 plan). The a axis
needs the most: near the track behind a shallow source the wave train turns its phase by about
`a / (2 b)` rad per unit a, damped by about `exp(-z' a^2 / (4 b^2))` (stationary phase of the I3
integrand, measured to follow it). A pair with |dy| small against dx and a point within about
2.5 mm of the plane at low speed (with the a density 24, below 2.5 m/s: within about 1 cm)
turns faster than any grid of this size can follow: there the table misses the band of W2 (a
stated limit).

`FULL_DENSITY` (48, 20, 10), Denis 2026-12-09 (stage 5 decisions task 3): the a density goes
from 24 to 48 because W2 missed its band on the first table of `U_LOW_MS` 2.0 m/s (below). A
probe on 7 miss pairs (the W2 worst of seeds 0 and 1, the 5 worst near-track pairs of seed 0)
refined one axis of a local Catmull-Rom stencil at a time against the kernel: the a axis drives
the error (a 0.72 to 1.94, the outer cells of the a sinh map, about a du wide: 0.6 to 1.2 rad
of the phase turn per cell); b and z' refined alone change little; the kernel with a
quadrature 4 times tighter agrees to 2.6e-14. With a x 2 the two W2 misses go to 2.88e-4 and
8.4e-5; two near-track pairs stay above the band (3.9e-3 and 3.0e-3: there b is the limit; a
stated limit). So `FULL_GRID` has 1095, 232, 120 nodes (1097 x 234 x 122 with the ghost
nodes), 31.32 M nodes, 626 MB, key df5ad1921a02, built in 3498 s on 22 workers. Cost if
wrong: a table 2 times larger and a build 2 times longer.

Measured on this table (2000 random craft pairs and N / 2 = 1000 record pairs per seed): W2
worst 5.38e-4, 5.06e-4 and 4.87e-4 at seeds 0, 1 and 2, no pair above the band of 1e-3 (W2
passes). Near-track record: worst 4.71e-3, 5.62e-3 and 1.39e-2; 2, 4 and 4 of 1000 above the
band, all with |dy| / dx 0.043 or less, the deeper point 6.6 mm deep or less, U 1.64 to
3.12 m/s (the stated limit). Segment record: worst 1.25e-2, 2.27e-2 and 9.58e-4; 1, 1 and 0
of 1000 above the band, each miss a table miss of a shallow pair (both points 1.7 to 4.2 mm
deep) at U 2.02 to 2.05 m/s (a stated limit).

The first table of `U_LOW_MS` 2.0 m/s (history; a density 24: 549, 232, 120 nodes, 15.73 M nodes,
315 MB, key e76c9ddd8379): built in 1758 s on 22 workers (the 3.0 m/s table: 1151 s). W2, seed 0,
2000 random craft pairs: worst 1.84e-3, 1 pair above the band of 1e-3, so W2 MISSED its band. That
pair: U 1.67 m/s (a kitefoil pair below `U_LOW_MS`), depths 10.1 and 9.4 mm, |dy| / dx 0.066; the
next worst 5.36e-4. Near-track record: 14 of 1000 above the band, worst 2.66e-2, |dy| / dx 0.065 or
less, deeper depth 7.8 mm or less, U 1.67 to 4.61 m/s. Segment record: 2 of 1000 above the band,
worst 2.29e-2 (table part 2.14e-2; U 2.02 m/s, depths 4.2 and 1.7 mm). Seeds 1 and 2 (record only):
W2 worst 3.16e-3 (1 pair above: U 2.51 m/s, depths 2.6 and 4.4 mm, |dy| / dx 0.024) and 4.84e-4
(none above).

The measurements below are of the tables of `U_LOW_MS` 3.0 m/s (history). Task 9,
first full table, 4000 pairs near the track with depths up to the deepest point, U from 3 m/s:
5 misses (worst 2.4e-3), each with the shallower point 1.1 to 1.6 mm deep, the deeper one 2 cm
deep or less, |dy| below dx / 20, U 3.0 to 6.0 m/s. On the first full table the largest corner
errors of W2 were 5.93e-3 (a table read, near-track record) and 5.31e-3 (a segment velocity,
segment record). Task 9 fix 1 (U from the P4 speed of each craft, 2.46 m/s for the kitefoil;
1000 near-track pairs): 6 misses, worst 1.47e-2 (U 2.58 m/s, shallower point 1.6 mm, deeper
2.2 mm), all with the shallower point 1.0 to 2.4 mm deep, the deeper one 6.6 mm deep or less,
|dy| / dx 0.025 or less, U 2.58 to 4.21 m/s; the segment record had no miss (worst 5.09e-4).
A collocation point that shallow on a part with a
mean chord of 9.6 mm or more gives SHALLOW_PART (`reference.cut` rule
8: depth below 0.25 of the mean chord). Cost if wrong: a less exact wave part on those pairs.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
import types
import weakref
import zipfile
from collections.abc import Callable, MutableMapping
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import MissingWaveTable
from hydrosandbox.solver import wave_kernel

__all__ = ["COARSE_GRID", "DEFAULT_FILE", "FULL_GRID", "FUNCTIONS", "SPAN_RULE",
           "WaveGrid", "WaveTable", "build_table", "cache_folder", "key_of",
           "load", "min_speed_ms", "read", "save", "segment_velocity_from_table", "shared",
           "span_points", "stored_key"]

G_MS2 = 9.80665
"""Standard gravity, as `k0 = g / U^2` of the global constraints."""

FORMAT = 1
"""The version of the file layout and of the grid record (in the key)."""

FUNCTIONS = ("eta_x", "zeta_x", "eta_y", "eta_z", "zeta_z")
"""The five table functions: `d2 (I2 + I3) / d(source) d(receiver)` at k0 = 1, source direction
eta (spanwise) or zeta (up), receiver direction x, y or z (`morch1992` frame)."""

D2_INDEX = ((0, 0), (1, 0), (0, 1), (0, 2), (1, 2))
"""The place of each of `FUNCTIONS` in the (2, 3) block of `wave_kernel.wave_part_d2`."""

PARITY_POINTS = ((0.7, 0.4, 0.3), (-0.5, 1.1, 0.05), (1.3, 0.2, 1.2), (0.0, 0.6, 0.02))
"""(a, b, z') where `build_table` measures the parity in dy of each function on the kernel."""

CRAFT_EXTENTS = types.MappingProxyType(
    {"minipoc": (0.8713, 1.0369, 0.3471), "kitefoil": (0.5858, 0.5941, 0.9190)})
"""Per craft file of `vessels/`: (largest |dx|, largest |dy|, deepest depth) in m (module
docstring); the range of `FULL_GRID` comes from them. Read-only (no global state)."""

DX_MAX_M = max(e[0] for e in CRAFT_EXTENTS.values())
DY_MAX_M = max(e[1] for e in CRAFT_EXTENTS.values())
DEPTH_MAX_M = max(e[2] for e in CRAFT_EXTENTS.values())
DEPTH_FLOOR_M = 1e-3
U_LOW_MS = 2.0
U_TOP_MS = 20.0


def k0_of(speed_ms: float) -> float:
    """`k0 = g / U^2` in 1/m."""
    return G_MS2 / (speed_ms * speed_ms)


@dataclass(frozen=True)
class WaveGrid:
    """The axes of a table: a in [-a_max, a_max] on `a = scale sinh(u)` (`a_nodes`, odd, so a = 0
    is a node), b in [0, b_max] on `b = scale sinh(u)` (`b_nodes`), z' in [z_min, z_max] on
    `z' = e^w` (`z_nodes`). Each axis has one more ghost node beyond each end in the file."""

    name: str
    a_max: float
    b_max: float
    z_min: float
    z_max: float
    scale: float
    a_nodes: int
    b_nodes: int
    z_nodes: int

    @property
    def a_step(self) -> float:
        return 2.0 * math.asinh(self.a_max / self.scale) / (self.a_nodes - 1)

    @property
    def b_step(self) -> float:
        return math.asinh(self.b_max / self.scale) / (self.b_nodes - 1)

    @property
    def z_step(self) -> float:
        return math.log(self.z_max / self.z_min) / (self.z_nodes - 1)

    @property
    def shape(self) -> tuple[int, int, int]:
        """The node counts of the file, the ghost nodes in."""
        return self.a_nodes + 2, self.b_nodes + 2, self.z_nodes + 2

    def a_axis(self) -> NDArray[np.float64]:
        u = -math.asinh(self.a_max / self.scale) + self.a_step * np.arange(-1, self.a_nodes + 1)
        out = self.scale * np.sinh(u)
        out[(self.a_nodes - 1) // 2 + 1] = 0.0
        return out

    def b_axis(self) -> NDArray[np.float64]:
        return self.scale * np.sinh(self.b_step * np.arange(-1, self.b_nodes + 1))

    def z_axis(self) -> NDArray[np.float64]:
        return self.z_min * np.exp(self.z_step * np.arange(-1, self.z_nodes + 1))

    def record(self) -> dict[str, object]:
        """The grid as it goes into the key and the file: the fields and the fixed layout."""
        return {"format": FORMAT,
                "axes": {"a": "scale sinh(-asinh(a_max / scale) + a_step i), i = -1 .. a_nodes",
                         "b": "scale sinh(b_step i), i = -1 .. b_nodes",
                         "z": "z_min exp(z_step i), i = -1 .. z_nodes"},
                "ghosts": "one beyond each end; b ghost at b < 0 from the kernel",
                "kernel": "wave_part_d2(a, b, -z', k0 = 1), fp64, stored fp32",
                "functions": list(FUNCTIONS), "d2_index": [list(ij) for ij in D2_INDEX],
                "read": "separable Catmull-Rom", "grid": asdict(self)}


def grid_of(name: str, density: tuple[float, float, float], *, a_max: float, b_max: float,
            z_min: float, z_max: float, scale: float) -> WaveGrid:
    """A grid with at least `density` nodes per unit of u (a, b) and of w (z')."""
    half = math.ceil(math.asinh(a_max / scale) * density[0])
    b_n = math.ceil(math.asinh(b_max / scale) * density[1]) + 1
    z_n = math.ceil(math.log(z_max / z_min) * density[2]) + 1
    return WaveGrid(name, a_max, b_max, z_min, z_max, scale, 2 * half + 1, b_n, z_n)


def _z_max(a_max: float, b_max: float) -> float:
    """The largest `k0(U_c) 2 depth_c` over `CRAFT_EXTENTS`, U_c the speed at which the a and b
    of craft c stay inside `a_max` and `b_max`."""
    return max(2.0 * depth / max(dx / a_max, dy / b_max)          # k0(U_c) = 1 / max(...)
               for dx, dy, depth in CRAFT_EXTENTS.values())


def _grid_range() -> dict[str, float]:
    """The range of `FULL_GRID` and `COARSE_GRID`: a and b at `U_LOW_MS` over the largest |dx|
    and |dy|, z' from the depth floor at `U_TOP_MS` to `_z_max`."""
    a_max, b_max = k0_of(U_LOW_MS) * DX_MAX_M, k0_of(U_LOW_MS) * DY_MAX_M
    return {"a_max": a_max, "b_max": b_max, "z_min": k0_of(U_TOP_MS) * 2.0 * DEPTH_FLOOR_M,
            "z_max": _z_max(a_max, b_max)}


_RANGE = types.MappingProxyType(_grid_range())

FULL_DENSITY = (48.0, 20.0, 10.0)
"""Nodes per unit of u (a, b) and of w (z') of `FULL_GRID`: measured (module docstring); the a
density 48 (was 24) is the decision of Denis on 2026-12-09 after the W2 miss."""

COARSE_DENSITY = (2.0, 2.0, 1.5)
"""Nodes per unit of `COARSE_GRID`: a small file for the tests (same range)."""

FULL_GRID = grid_of("full", FULL_DENSITY, scale=_RANGE["z_min"], **_RANGE)
COARSE_GRID = grid_of("coarse", COARSE_DENSITY, scale=_RANGE["z_min"], **_RANGE)


def min_speed_ms(grid: WaveGrid, dx_max_m: float, dy_max_m: float, depth_sum_m: float) -> float:
    """The lowest speed at which the largest |dx_M|, |dy_M| and depth sum (receiver plus source)
    of a craft stay inside the a, b and z' range of `grid` (plan ruling P4): `sqrt(g max(dx /
    a_max, dy / b_max, depth_sum / z_max))`. Above it no pair of the craft clamps (z' at the 1 mm
    floor stays above `z_min` up to `U_TOP_MS`)."""
    return math.sqrt(G_MS2 * max(dx_max_m / grid.a_max, dy_max_m / grid.b_max,
                                 depth_sum_m / grid.z_max))


def key_of(grid: WaveGrid) -> str:
    """The table key (plan ruling P3): sha256 of the source text of `wave_kernel.py` and of the
    grid record (`WaveGrid.record`: fields, axis formulas, ghosts, kernel call, function order and
    d2 places, read rule, format). A change of the kernel file (a comment too) or of the grid gives
    a new key. Not in the key: the NumPy version and the rest of this module (a change of the
    build code here must change `FORMAT`)."""
    source = Path(wave_kernel.__file__).read_text(encoding="utf-8")
    record = json.dumps(grid.record(), sort_keys=True)
    return hashlib.sha256((source + "\n" + record).encode("utf-8")).hexdigest()


def cache_folder() -> Path:
    """`$XDG_CACHE_HOME/hydrosandbox/wave` (`~/.cache` when it is not set)."""
    root = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(root) / "hydrosandbox" / "wave"


DEFAULT_FILE: Path = cache_folder() / f"wave-{key_of(FULL_GRID)}.npz"
"""The file of the full table (plan ruling P3). Read it as `wave_table.DEFAULT_FILE` at the time
of the call: the tests set it to the coarse table (`tests/wave_fixture.py`)."""


@dataclass(frozen=True, eq=False)
class WaveTable:
    """`values` (5, *grid.shape) float32, in the order of `FUNCTIONS`, at k0 = 1; `parity` +1
    (even) or -1 (odd) in dy per function."""

    grid: WaveGrid
    key: str
    values: NDArray[np.float32]
    parity: tuple[int, ...]


# --- build ----------------------------------------------------------------------------------------

def _functions(a: NDArray[np.float64], dy: NDArray[np.float64],
               zp: NDArray[np.float64]) -> NDArray[np.float64]:
    """The five functions at k0 = 1, (5, P)."""
    d2 = wave_kernel.wave_part_d2(a, dy, -zp, 1.0)
    return np.stack([d2[:, i, j] for i, j in D2_INDEX])


def measure_parity() -> tuple[int, ...]:
    """The parity in dy of each function, measured on the kernel at `PARITY_POINTS`. Raises
    RuntimeError when a function is neither even nor odd to 1e-9 at all points."""
    a, b, zp = np.array(PARITY_POINTS).T
    plus, minus = _functions(a, b, zp), _functions(a, -b, zp)
    out = []
    for f in range(len(FUNCTIONS)):
        scale = np.max(np.abs(plus[f]))
        if np.all(np.abs(minus[f] - plus[f]) <= 1e-9 * scale):
            out.append(1)
        elif np.all(np.abs(minus[f] + plus[f]) <= 1e-9 * scale):
            out.append(-1)
        else:
            raise RuntimeError(f"wave table: {FUNCTIONS[f]} is neither even nor odd in dy")
    return tuple(out)


def _slab(args: tuple[WaveGrid, int]) -> tuple[int, NDArray[np.float64]]:
    """The values of one a node (5, Nb, Nz) in fp64: one task of a worker."""
    grid, i = args
    _, b_n, z_n = grid.shape
    b, zp = np.meshgrid(grid.b_axis(), grid.z_axis(), indexing="ij")
    a = np.full(b.size, grid.a_axis()[i])
    return i, _functions(a, b.ravel(), zp.ravel()).reshape(5, b_n, z_n)


def build_table(grid: WaveGrid, *, workers: int = 1, resume: Path | None = None,
                log: Callable[[str], None] | None = None) -> WaveTable:
    """Build the table of `grid`: fp64 by `wave_kernel.wave_part_d2` at k0 = 1, stored fp32.

    One task per a node. `workers` > 1 runs the tasks in worker processes (the caller needs a
    `__main__` guard). `resume`: a folder that keeps each finished a node (`<key>/a-<i>.npy`) and
    reads it again in a later call, so a stopped build goes on where it stopped. The values do not
    depend on the worker count at the band of a comparison; they are not the same bits in every
    block layout (task 8 review: up to 1.1e-13 relative)."""
    key = key_of(grid)
    parity = measure_parity()
    values = np.empty((5, *grid.shape), dtype=np.float32)
    done: set[int] = set()
    folder = None
    if resume is not None:
        folder = resume / key
        folder.mkdir(parents=True, exist_ok=True)
        for path in folder.glob("a-*.npy"):          # the temp files end in .npy.tmp
            i = int(path.stem[2:])
            values[:, i] = np.load(path).astype(np.float32)
            done.add(i)
    todo = [i for i in range(grid.shape[0]) if i not in done]
    start = time.monotonic()
    count = len(done)

    def keep(i: int, slab: NDArray[np.float64]) -> None:
        nonlocal count
        values[:, i] = slab.astype(np.float32)
        if folder is not None:
            tmp = folder / f"a-{i}.npy.tmp"
            with tmp.open("wb") as handle:
                np.save(handle, slab)
            tmp.replace(folder / f"a-{i}.npy")
        count += 1
        if log is not None and (count % max(1, grid.shape[0] // 50) == 0
                                or count == grid.shape[0]):
            spent = time.monotonic() - start
            rate = (count - len(done)) / spent if spent > 0 else 0.0
            left = (grid.shape[0] - count) / rate if rate > 0 else float("nan")
            log(f"{count}/{grid.shape[0]} a nodes, {spent:.0f} s, about {left:.0f} s left")

    if workers <= 1:
        for i in todo:
            keep(*_slab((grid, i)))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_slab, (grid, i)) for i in todo]
            for future in as_completed(futures):
                keep(*future.result())
    if not np.all(np.isfinite(values)):
        raise RuntimeError("wave table: a value is not finite")
    return WaveTable(grid, key, values, parity)


# --- file -----------------------------------------------------------------------------------------

def _command(name: str) -> str:
    """The command that builds the table of the grid `name`."""
    return f"pixi run python scripts/make_wave_table.py --grid {name}"


def _missing(text: str, path: Path, name: str) -> MissingWaveTable:
    """`MissingWaveTable` with `text`, the command that builds the table of the grid `name`, and
    the data `path` and `command`."""
    command = _command(name)
    return MissingWaveTable(f"{text}; run: {command}",
                            data={"path": str(path), "command": command})


def save(table: WaveTable, path: Path) -> None:
    """Write `table` to `path` (.npz, not compressed), through a temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as handle:
        np.savez(handle, values=table.values, parity=np.array(table.parity, dtype=np.int8),
                 key=np.array(table.key), grid=np.array(json.dumps(table.grid.record())))
    tmp.replace(path)


def load(path: Path) -> WaveTable:
    """Read the table of `path`. No file, or a key that is not the key of its grid with the
    present kernel source, raises `MissingWaveTable` with the command that builds it."""
    path = Path(path)
    if not path.is_file():
        raise _missing(f"no wave table at {path}", path, "full")
    try:
        with np.load(path, allow_pickle=False) as data:
            record = json.loads(str(data["grid"]))
            if not isinstance(record, dict) or record.get("format") != FORMAT:
                raise _missing(f"the wave table at {path} has another file format (not "
                               f"{FORMAT})", path, "full")
            grid = WaveGrid(**record["grid"])
            stored = str(data["key"])
            values = np.asarray(data["values"], dtype=np.float32)
            parity = tuple(int(p) for p in data["parity"])
    except MissingWaveTable:
        raise
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        raise _missing(f"cannot read the wave table at {path} ({error})", path,
                       "full") from error
    if stored != key_of(grid):
        raise _missing(
            f"the wave table at {path} has the key {stored[:12]}..., not the key of its grid "
            f"with the present wave_kernel.py ({key_of(grid)[:12]}...)", path, grid.name)
    if values.shape != (5, *grid.shape):
        raise _missing(f"the wave table at {path} has the shape {values.shape}, not "
                       f"{(5, *grid.shape)}", path, grid.name)
    return WaveTable(grid, stored, values, parity)


class _SharedTables:
    """The holder of the tables of `shared` (as the holder in memory of design 6.7): by
    (resolved path, `st_mtime_ns`, `st_size`), held weakly, so a table that no simulator holds
    goes. It keeps the values of a table file only, no state of a craft."""

    def __init__(self) -> None:
        self.tables: weakref.WeakValueDictionary[tuple[str, int, int], WaveTable] = (
            weakref.WeakValueDictionary())


_SHARED = _SharedTables()


def shared(path: Path) -> WaveTable:
    """The table of `path` (`load`), read one time while a holder keeps it: the builds of one
    file share one read-only table (`values.flags.writeable` False; the full table is 626 MB).
    The cache key is the resolved path, the modification time in ns and the size of the file, so
    a file that is written again is read again. The cache holds each table weakly: a table that
    no simulator holds goes. No file: `MissingWaveTable` of `load`. No source for the key
    (a file stamp, not a content hash). Cost if wrong: a file written again in the same
    nanosecond with the same size gives the old table (`load` checks the key of the new file at
    the next read)."""
    path = Path(path)
    try:
        resolved = path.resolve()
        stat = resolved.stat()
    except OSError:
        return load(path)
    name = (str(resolved), stat.st_mtime_ns, stat.st_size)
    found = _SHARED.tables.get(name)
    if found is None:
        found = load(path)
        found.values.flags.writeable = False
        _SHARED.tables[name] = found
    return found


def stored_key(path: Path) -> str | None:
    """The key that the table file `path` holds, or None when there is no file that NumPy can
    read with a key. Only the key entry of the file is read, not the values: the flow id of a
    solve with `free_surface="wave"` holds it (`Solve.flow_id`, carry C3 of the stage 5 plan).
    It does not check the key against the kernel and the grid: `load` does that at build."""
    path = Path(path)
    if not path.is_file():
        return None
    try:
        with np.load(path, allow_pickle=False) as data:
            return str(data["key"])
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        return None


# --- read -----------------------------------------------------------------------------------------

def _catmull_rom(t: NDArray[np.float64]) -> NDArray[np.float64]:
    """The four Catmull-Rom weights (P, 4) of the nodes i-1, i, i+1, i+2 at t in [0, 1]."""
    t2, t3 = t * t, t * t * t
    return 0.5 * np.stack([-t3 + 2.0 * t2 - t, 3.0 * t3 - 5.0 * t2 + 2.0,
                           -3.0 * t3 + 4.0 * t2 + t, t3 - t2], axis=-1)


def _stencil(f: NDArray[np.float64], n: int) -> tuple[NDArray[np.int64], NDArray[np.float64]]:
    """First file index (the ghost node is 0) and weights of the cell of the node coordinate f in
    [0, n - 1]."""
    i = np.minimum(np.floor(f), n - 2).astype(np.int64)
    return i, _catmull_rom(f - i)


_READ_CHUNK = 8192

_END_TOL = 1e-12
"""Relative tolerance of the clamp count at the ends of an axis: a value that is on an end to a
few ulp (as k0 dx of the farthest pair at the P4 speed) is not counted."""


def read(table: WaveTable, a: ArrayLike, b: ArrayLike, zp: ArrayLike, *,
         counts: MutableMapping[str, int] | None = None) -> NDArray[np.float64]:
    """The five functions (5, ...) at k0 = 1 at (a, b, z'), `b = k0 |dy| >= 0`, `z' > 0`.

    Separable Catmull-Rom. A point outside the range of an axis is read at the end of that axis
    and counted: `counts["clamped"]` (when `counts` is given) gets the number of such points. A
    point on an end within `_END_TOL` (relative) is not counted. A NaN on an axis is read at the
    start of that axis (a = 0, b = 0, z' = z_min) and counted, the same on all three axes."""
    a_, b_, z_ = np.broadcast_arrays(*(np.asarray(v, dtype=np.float64) for v in (a, b, zp)))
    shape = a_.shape
    a_, b_, z_ = a_.ravel(), b_.ravel(), z_.ravel()
    g = table.grid
    tol = _END_TOL
    outside = (~(np.abs(a_) <= g.a_max * (1.0 + tol)) | ~(b_ >= 0.0)
               | ~(b_ <= g.b_max * (1.0 + tol)) | ~(z_ >= g.z_min * (1.0 - tol))
               | ~(z_ <= g.z_max * (1.0 + tol)))
    a_ = np.nan_to_num(a_, nan=0.0)
    b_ = np.nan_to_num(b_, nan=0.0)
    z_ = np.nan_to_num(z_, nan=g.z_min)
    if counts is not None:
        counts["clamped"] = counts.get("clamped", 0) + int(np.count_nonzero(outside))
    fa = (np.arcsinh(np.clip(a_, -g.a_max, g.a_max) / g.scale)
          + math.asinh(g.a_max / g.scale)) / g.a_step
    fb = np.arcsinh(np.clip(b_, 0.0, g.b_max) / g.scale) / g.b_step
    fz = np.log(np.clip(z_, g.z_min, g.z_max) / g.z_min) / g.z_step
    ia, wa = _stencil(np.clip(fa, 0.0, g.a_nodes - 1), g.a_nodes)
    ib, wb = _stencil(np.clip(fb, 0.0, g.b_nodes - 1), g.b_nodes)
    iz, wz = _stencil(np.clip(fz, 0.0, g.z_nodes - 1), g.z_nodes)
    _, nb, nz = g.shape
    flat_values = table.values.reshape(5, -1)
    step = np.arange(4)
    out = np.empty((5, a_.size))
    for lo in range(0, a_.size, _READ_CHUNK):
        s = slice(lo, lo + _READ_CHUNK)
        flat = (((ia[s, None, None, None] + step[:, None, None]) * nb
                 + ib[s, None, None, None] + step[None, :, None]) * nz
                + iz[s, None, None, None] + step[None, None, :])
        near = flat_values[:, flat].astype(np.float64)                  # (5, P, 4, 4, 4)
        out[:, s] = np.einsum("fpijk,pi,pj,pk->fp", near, wa[s], wb[s], wz[s])
    return out.reshape((5, *shape))


def segment_velocity_from_table(table: WaveTable, dx: ArrayLike, dy: ArrayLike, zsum: ArrayLike,
                                ds: ArrayLike, beta: ArrayLike, k0: float, *,
                                counts: MutableMapping[str, int] | None = None
                                ) -> NDArray[np.float64]:
    """Wave-part velocity (..., 3) per unit circulation of a source segment of length `ds` (on
    the plane normal to x) and dihedral `beta` at its one point, frame of `morch1992` (z up, x
    downstream): `(1 / 4 pi) k0^2 ds [-F_eta sin(beta) + F_zeta cos(beta)]`, F_eta = (eta_x, eta_y,
    eta_z), F_zeta = (zeta_x, -eta_z, zeta_z), each at (k0 dx, k0 |dy|, -k0 zsum) with the sign of
    dy on the odd functions. `dx = x - xi`, `dy = y - eta`, `zsum = z + zeta < 0` in m, `k0` in
    1/m. The same form as `wave_kernel.segment_wave_velocity` with one span point; the depth floor
    is the caller's (`morch1992` §2.5)."""
    dx_, dy_, zs_, ds_, beta_ = np.broadcast_arrays(
        *(np.asarray(v, dtype=np.float64) for v in (dx, dy, zsum, ds, beta)))
    f = read(table, k0 * dx_, k0 * np.abs(dy_), -k0 * zs_, counts=counts)
    sign = np.sign(dy_)
    f = np.stack([f[k] * sign if p < 0 else f[k] for k, p in enumerate(table.parity)])
    ex, zx, ey, ez, zz = f
    eta = np.stack([ex, ey, ez], axis=-1)
    zeta = np.stack([zx, -ez, zz], axis=-1)
    scale = (k0 * k0 / (4.0 * math.pi)) * ds_[..., None]
    return scale * (-eta * np.sin(beta_)[..., None] + zeta * np.cos(beta_)[..., None])


SPAN_RULE = ((0.035, 1), (0.2, 2), (0.5, 4), (math.inf, 8))
"""The span-point rule of near pairs (spec 5.5, check W2): `(limit, n)` rows; a source segment of
length ds and a receiver at the crossflow distance `r_c = sqrt(dy^2 + zsum^2)` (to the mirrored
segment middle, x left out: downstream the trailing legs keep the pair near) take n
Gauss-Legendre span points for the first row with `ds / r_c <= limit`. Measured in task 9 on
3000 random segment pairs of the crafts (direct kernel, n points against 64, error relative to
|v| of the segment): one point misses 1e-3 from ds / r_c = 0.039 (error about 0.65 (ds / r_c)^2);
2 points 1.2e-4 below 0.2 and 8.6e-4 in 0.2-0.3; 4 points 5.9e-6 below 0.5; 8 points 6.3e-7
below 1.0. A second sample (3000 segments, the span part of the W2 record): 5.8e-4 at 1 point
below 0.035, 1.3e-4 at 2 points in 0.1-0.2, 2.9e-5 at 4 points in 0.3-0.5; one pair in the
near-track corner of the module docstring gave 2.4e-3 at 2 points (ds / r_c 0.27), so the
2-point limit is 0.2, not 0.3. Above ds / r_c = 1 (a foil shallower than half its strip width)
8 points do not converge (1.2e-2 to O(1)): a stated limit. No source; numerical. Cost if wrong:
a wave part of a near pair off by more than the W2 band, or more table reads than needed."""


def span_points(ds: ArrayLike, dy: ArrayLike, zsum: ArrayLike) -> NDArray[np.int64]:
    """The span points of each pair by `SPAN_RULE` (`ds` in m, `dy` and `zsum` of the segment
    middle in m, frame of `morch1992`)."""
    ratio = np.asarray(ds, dtype=np.float64) / np.hypot(dy, zsum)
    out = np.full(ratio.shape, SPAN_RULE[-1][1], dtype=np.int64)
    for limit, n in reversed(SPAN_RULE[:-1]):
        out = np.where(ratio <= limit, n, out)
    return out
