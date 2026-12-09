"""Build, size and check the universal wave table (free-surface design 5.5, 7; check W2).

    pixi run python scripts/make_wave_table.py --grid full [--workers N] [--out PATH]
    pixi run python scripts/make_wave_table.py --grid coarse
    pixi run python scripts/make_wave_table.py --cost [--grid full] [--stride 8]
    pixi run python scripts/make_wave_table.py --check-random 2000 [--table PATH] [--seed 0]

`--grid full` writes `wave_table.DEFAULT_FILE` (`~/.cache/hydrosandbox/wave/wave-<key>.npz`,
plan ruling P3), `--grid coarse` writes `tests/data/wave_table_coarse.npz` (the test table). A
build runs one task per a node in `--workers` processes (default: the CPU count less 2 for the
full grid, 1 for the coarse grid) and keeps each finished a node in `--resume` (default
`<cache>/partial/<key>/`), so a stopped build goes on where it stopped; the folder is deleted
after the table is written. Run the full build as a heavy job:

    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run python scripts/make_wave_table.py --grid full

`--cost`: `wave_kernel.pair_cost` on every `--stride`-th node of each axis of the grid: the I3
nodes per pair, the pairs with no valid rule (the build would raise there) and an estimate of
the build time from a timed sample.

`--check-random N` (check W2): the table of `--table` (default `DEFAULT_FILE`) against the direct
kernel at N random craft pairs, and the span-point rule. The pairs: a craft of `CRAFT_EXTENTS`
(MiniPOC or kitefoil, half each), the speed log-uniform from the P4 speed of that craft
(`min_speed_ms`) to `U_TOP_MS`, dx and dy uniform in +- its extents, each depth log-uniform
from the 1 mm floor to its deepest depth (so the whole range of `FULL_GRID`). The error of a
pair is the largest difference of the five functions over the largest function (band 1e-3).
Then, as records: the same on N / 2 pairs near the track behind a shallow source (dx 0.05 m to
the dx extent, |dy| log-uniform 0.1 mm to the dy extent, both depths 1 mm to 2 cm; the stated
limit of the module docstring), and the segment velocity of the table with the span points of
`SPAN_RULE` against the direct kernel with 64 span points on N / 2 random segments (lengths of
the crafts 7.8 mm to 62.5 mm, dihedral +-30 deg).
"""

from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # before NumPy: one thread per worker

import argparse
import itertools
import math
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from hydrosandbox.solver import wave_kernel, wave_table

REPO = Path(__file__).resolve().parents[1]
COARSE_FILE = REPO / "tests" / "data" / "wave_table_coarse.npz"
W2_BAND = 1e-3
SEGMENT_M = (0.0078, 0.0625)
"""The shortest and longest spanwise bound segment of the lifting parts that are not struts of the
MiniPOC and the kitefoil (task 9 probe)."""


def _log(text: str) -> None:
    print(time.strftime("%H:%M:%S"), text, flush=True)


def _grid(name: str) -> wave_table.WaveGrid:
    return wave_table.FULL_GRID if name == "full" else wave_table.COARSE_GRID


def build(args: argparse.Namespace) -> int:
    grid = _grid(args.grid)
    out = Path(args.out) if args.out else (wave_table.DEFAULT_FILE if args.grid == "full"
                                           else COARSE_FILE)
    workers = args.workers or (max(1, (os.cpu_count() or 2) - 2) if args.grid == "full" else 1)
    resume = Path(args.resume) if args.resume else wave_table.cache_folder() / "partial"
    nodes = math.prod(grid.shape)
    _log(f"grid {grid.name}: {grid.shape} = {nodes} nodes, {nodes * 20 / 1e6:.0f} MB fp32; "
         f"{workers} workers; key {wave_table.key_of(grid)[:16]}...; resume {resume}")
    start = time.monotonic()
    table = wave_table.build_table(grid, workers=workers, resume=resume, log=_log)
    wave_table.save(table, out)
    shutil.rmtree(resume / table.key, ignore_errors=True)
    _log(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB) in {time.monotonic() - start:.0f} s; "
         f"parity {table.parity}")
    return 0


def cost(args: argparse.Namespace) -> int:
    grid = _grid(args.grid)
    k = args.stride
    a, b, z = grid.a_axis()[::k], grid.b_axis()[::k], grid.z_axis()[::k]
    aa, bb, zz = (v.ravel() for v in np.meshgrid(a, b, z, indexing="ij"))
    t0 = time.monotonic()
    nodes = wave_kernel.pair_cost(aa, bb, -zz, 1.0)
    spent = time.monotonic() - t0
    bad = ~np.isfinite(nodes)
    _log(f"pair_cost on {aa.size} of {math.prod(grid.shape)} nodes (stride {k}) in {spent:.0f} s: "
         f"{np.count_nonzero(bad)} with no valid rule; I3 nodes per pair median "
         f"{np.median(nodes[~bad]):.0f}, max {nodes[~bad].max():.0f}; upstream (0) "
         f"{np.count_nonzero(nodes == 0)}")
    if bad.any():
        for i in np.flatnonzero(bad)[:10]:
            _log(f"  no rule at a {aa[i]:.4g}, b {bb[i]:.4g}, z' {zz[i]:.4g}")
    rng = np.random.default_rng(0)
    pick = rng.choice(aa.size, size=min(1024, aa.size), replace=False)
    t0 = time.monotonic()
    wave_kernel.wave_part_d2(aa[pick], bb[pick], -zz[pick], 1.0)
    per = (time.monotonic() - t0) / pick.size
    workers = max(1, (os.cpu_count() or 2) - 2)
    total = per * math.prod(grid.shape)
    _log(f"wave_part_d2 {per * 1e3:.3f} ms per node on a random 1024 of them: build about "
         f"{total / 3600:.2f} h on one core, {total / workers / 60:.0f} min on {workers} workers")
    return 1 if bad.any() else 0


def _craft_extents(rng: np.random.Generator, n: int):
    """Per pair: a craft of `CRAFT_EXTENTS` (half each) as (dx, dy, depth, P4 speed) arrays."""
    rows = np.array([(*e, wave_table.min_speed_ms(wave_table.FULL_GRID, e[0], e[1], 2.0 * e[2]))
                     for e in wave_table.CRAFT_EXTENTS.values()])
    return rows[rng.integers(0, len(rows), n)].T


def _craft_pairs(rng: np.random.Generator, n: int, near_track: bool):
    ex, ey, ed, low = _craft_extents(rng, n)
    speed = np.exp(rng.uniform(np.log(low), math.log(wave_table.U_TOP_MS)))
    k0 = wave_table.G_MS2 / speed**2
    floor = wave_table.DEPTH_FLOOR_M
    if near_track:
        dx = rng.uniform(0.05, ex)
        dy = np.exp(rng.uniform(math.log(1e-4), np.log(ey)))
        dy *= rng.choice((-1.0, 1.0), n)
        deep = np.full(n, 0.02)
    else:
        dx = rng.uniform(-ex, ex)
        dy = rng.uniform(-ey, ey)
        deep = ed
    d1 = np.exp(rng.uniform(math.log(floor), np.log(deep)))
    d2 = np.exp(rng.uniform(math.log(floor), np.log(deep)))
    return speed, k0, dx, dy, d1, d2


def _direct(args):
    a, dy, zp = args
    return wave_table._functions(a, dy, zp)


def _table_errors(table: wave_table.WaveTable, k0, dx, dy, d1, d2, workers: int):
    """Per pair: max |table - kernel| over the five functions / max |kernel|."""
    a, sdy, zp = k0 * dx, k0 * dy, k0 * (d1 + d2)
    got = wave_table.read(table, a, np.abs(sdy), zp)
    sign = np.sign(sdy)
    got = np.stack([got[f] * sign if p < 0 else got[f] for f, p in enumerate(table.parity)])
    parts = np.array_split(np.arange(a.size), max(1, workers * 4))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        ref = np.concatenate(list(pool.map(_direct, [(a[p], sdy[p], zp[p]) for p in parts])),
                             axis=1)
    return np.max(np.abs(got - ref), axis=0) / np.max(np.abs(ref), axis=0), (a, sdy, zp)


def _segment(args):
    """One random segment pair: the direct kernel with 64 span points, the geometry."""
    seed, = args
    rng = np.random.default_rng(seed)
    ex, ey, ed, low = (float(v[0]) for v in _craft_extents(rng, 1))
    speed = math.exp(rng.uniform(math.log(low), math.log(wave_table.U_TOP_MS)))
    k0 = wave_table.G_MS2 / speed**2
    ds = math.exp(rng.uniform(math.log(SEGMENT_M[0]), math.log(SEGMENT_M[1])))
    beta = math.radians(rng.uniform(-30.0, 30.0))
    while True:  # inside the craft extents: |dy| <= dy extent, zsum <= 2 depth
        ratio = math.exp(rng.uniform(math.log(0.01), math.log(1.0)))      # ds / r_c
        rc = ds / ratio
        phi = rng.uniform(0.0, math.pi)
        dy, zs = rc * math.cos(phi), rc * math.sin(phi)
        if abs(dy) <= ey and zs <= 2.0 * ed:
            break
    d_s = max(wave_table.DEPTH_FLOOR_M + 0.5 * ds * abs(math.sin(beta)), rng.uniform(0.0, zs))
    d_r = max(zs - d_s, wave_table.DEPTH_FLOOR_M)
    dx = rng.uniform(-ex, ex)
    mid = np.array([0.0, 0.0, -d_s])
    half = 0.5 * ds * np.array([0.0, math.cos(beta), math.sin(beta)])
    receiver = np.array([[dx, dy, -d_r]])
    ref = wave_kernel.segment_wave_velocity(receiver, mid - half, mid + half, k0, span_points=64)
    count = int(wave_table.span_points(ds, math.hypot(dy, d_r + d_s), 0.0))
    rule = wave_kernel.segment_wave_velocity(receiver, mid - half, mid + half, k0,
                                             span_points=count)
    return ref[0], rule[0], (k0, ds, beta, mid, half, receiver[0], count)


def _segment_errors(table: wave_table.WaveTable, n: int, seed: int, workers: int):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        done = list(pool.map(_segment, [(seed * 100003 + i,) for i in range(n)], chunksize=4))
    errs, ratios, parts = [], [], []
    for ref, rule, (k0, ds, beta, mid, half, receiver, count) in done:
        rc = math.hypot(receiver[1] - mid[1], receiver[2] + mid[2])
        g, gw = np.polynomial.legendre.leggauss(count)
        points = mid + g[:, None] * half
        counts: dict[str, int] = {}
        v = wave_table.segment_velocity_from_table(
            table, receiver[0] - points[:, 0], receiver[1] - points[:, 1],
            receiver[2] + points[:, 2], 0.5 * ds * gw, beta, k0, counts=counts).sum(axis=0)
        size = float(np.linalg.norm(ref))
        errs.append(float(np.linalg.norm(v - ref)) / size)
        ratios.append(ds / rc)
        parts.append((float(np.linalg.norm(v - rule)) / size,
                      float(np.linalg.norm(rule - ref)) / size, counts["clamped"], k0, ds, rc,
                      receiver[0], -mid[2], -receiver[2]))
    return np.array(errs), np.array(ratios), parts


def _summary(name: str, err: np.ndarray) -> str:
    return (f"{name}: {err.size} pairs, worst {err.max():.2e}, p99 {np.quantile(err, 0.99):.2e}, "
            f"median {np.median(err):.2e}, above {W2_BAND:.0e}: {np.count_nonzero(err > W2_BAND)} "
            f"({100.0 * np.mean(err > W2_BAND):.2f} %)")


def check(args: argparse.Namespace) -> int:
    path = Path(args.table) if args.table else wave_table.DEFAULT_FILE
    table = wave_table.load(path)
    workers = args.workers or max(1, (os.cpu_count() or 2) - 2)
    _log(f"W2 on {path} (grid {table.grid.name}, key {table.key[:16]}...), seed {args.seed}")
    rng = np.random.default_rng(args.seed)
    n = args.check_random
    speed, k0, dx, dy, d1, d2 = _craft_pairs(rng, n, near_track=False)
    err, (a, sdy, zp) = _table_errors(table, k0, dx, dy, d1, d2, workers)
    _log("W2 " + _summary("table at random craft pairs", err))
    for i in np.argsort(err)[::-1][:5]:
        _log(f"  {err[i]:.2e} at a {a[i]:.4g}, b {abs(sdy[i]):.4g}, z' {zp[i]:.4g} (U "
             f"{speed[i]:.2f} m/s, dx {dx[i]:.4f} m, dy {dy[i]:.4f} m, depths {d1[i]:.4f} "
             f"{d2[i]:.4f} m)")
    speed_t, k0_t, dx_t, dy_t, d1_t, d2_t = _craft_pairs(rng, n // 2, near_track=True)
    err_t, _ = _table_errors(table, k0_t, dx_t, dy_t, d1_t, d2_t, workers)
    _log("record " + _summary("table near the track behind a shallow source", err_t))
    over = err_t > W2_BAND
    if over.any():
        _log(f"  above the band: |dy| / dx {np.max(np.abs(dy_t[over]) / dx_t[over]):.3f} or "
             f"less, deeper depth {np.max(np.maximum(d1_t, d2_t)[over]):.4f} m or less, U "
             f"{speed_t[over].min():.2f} to {speed_t[over].max():.2f} m/s")
    err_s, ratio, parts = _segment_errors(table, n // 2, args.seed, workers)
    _log("record " + _summary("segment velocity, table and SPAN_RULE against 64 span points",
                              err_s))
    limits = [0.0] + [limit for limit, _ in wave_table.SPAN_RULE[:-1]] + [1.0]
    for lo, hi in itertools.pairwise(limits):          # the bins of SPAN_RULE
        m = (ratio > lo) & (ratio <= hi)
        if m.any():
            _log(f"  ds / r_c in ({lo}, {hi}]: {m.sum()} pairs, worst {err_s[m].max():.2e}")
    for i in np.argsort(err_s)[::-1][:5]:
        table_part, span_part, clamped, k0, ds, rc, dx, d_s, d_r = parts[i]
        _log(f"  {err_s[i]:.2e} = table {table_part:.2e} + span rule {span_part:.2e} (clamped "
             f"reads {clamped}); U {math.sqrt(wave_table.G_MS2 / k0):.2f} m/s, ds {ds:.4f} m, "
             f"r_c {rc:.4f} m, dx {dx:.3f} m, depths {d_s:.4f} {d_r:.4f} m")
    return 0 if err.max() <= W2_BAND else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--grid", choices=("full", "coarse"), default=None)
    parser.add_argument("--out", help="the table file (default: by the grid)")
    parser.add_argument("--workers", type=int, default=0, help="worker processes")
    parser.add_argument("--resume", help="folder of the finished a nodes of a build")
    parser.add_argument("--cost", action="store_true", help="pair_cost pre-flight of the grid")
    parser.add_argument("--stride", type=int, default=8, help="node stride of --cost")
    parser.add_argument("--check-random", type=int, default=0, metavar="N",
                        help="check W2 at N random craft pairs")
    parser.add_argument("--table", help="the table file of --check-random")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    if args.cost:
        args.grid = args.grid or "full"
        return cost(args)
    if args.check_random:
        return check(args)
    if args.grid:
        return build(args)
    parser.error("give --grid, --cost or --check-random")
    return 2


if __name__ == "__main__":
    sys.exit(main())
