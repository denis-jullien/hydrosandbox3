# pyright: reportInvalidTypeForm=false
"""The read of the wave table on the device (`_surface_kernels.table_read`, kernel joining task 3,
lever C1) against the read of the flat table before it (bc9f628): the same bytes. The old read
stays here as the oracle (`old_table_read`): one flat fp32 array, node by node with z' last and
the five functions side by side, five 4 B loads a node. The new read has the two arrays of
`surface.DeviceTable` (b last) and one 16 B load for the first four functions (`quad_at`). The
Catmull-Rom weights and the order of the sums do not change, so each value must have the same
bits.

The points: random in the node coordinates and in the physical range of each axis (out of range
too, so the clamps run), and the ends and the corners of the table (the last cell reads the last
ghost node, the last entry of the arrays). The coarse table of `tests/data` always; the full table
when it is in the cache (`wave_table.cache_folder`).
"""

from __future__ import annotations

import dataclasses
import itertools
import math

import numpy as np
import pytest
import warp as wp

from hydrosandbox.solver import wave_table
from hydrosandbox.solver.device import runtime
from hydrosandbox.solver.device._surface_kernels import (
    A_MAX,
    A_OFF,
    A_STEP,
    B_MAX,
    B_STEP,
    SCALE,
    Z_MAX,
    Z_MIN,
    Z_STEP,
    arc_sinh,
    catmull_rom,
    node_cell,
    table_read,
    vec5,
)
from hydrosandbox.solver.device.surface import DeviceTable, device_table, wave_arrays
from hydrosandbox.solver.reference import waves

from .cases import craft

RANDOM_POINTS = 20000


@wp.func
def old_table_read(table: wp.array(dtype=wp.float32), grid: wp.array(dtype=wp.float32),
                   nodes: wp.array(dtype=wp.int32), a: float, b: float, z: float) -> vec5:
    """`table_read` of bc9f628: the flat table, five 4 B loads a node."""
    scale = grid[SCALE]
    a_nodes = nodes[0]
    b_nodes = nodes[1]
    z_nodes = nodes[2]
    fa = (arc_sinh(wp.clamp(a, -grid[A_MAX], grid[A_MAX]) / scale) + grid[A_OFF]) / grid[A_STEP]
    fb = arc_sinh(wp.clamp(b, 0.0, grid[B_MAX]) / scale) / grid[B_STEP]
    fz = wp.log(wp.clamp(z, grid[Z_MIN], grid[Z_MAX]) / grid[Z_MIN]) / grid[Z_STEP]
    fa = wp.clamp(fa, 0.0, float(a_nodes - 1))
    fb = wp.clamp(fb, 0.0, float(b_nodes - 1))
    fz = wp.clamp(fz, 0.0, float(z_nodes - 1))
    ia = node_cell(fa, a_nodes)
    ib = node_cell(fb, b_nodes)
    iz = node_cell(fz, z_nodes)
    wa = catmull_rom(fa - float(ia))
    wb = catmull_rom(fb - float(ib))
    wz = catmull_rom(fz - float(iz))
    nb = b_nodes + 2
    nz = z_nodes + 2
    total = vec5()
    for i in range(4):
        for j in range(4):
            weight = wa[i] * wb[j]  # pyright: ignore[reportOperatorIssue]
            base = ((ia + i) * nb + ib + j) * nz + iz
            for k in range(4):
                w = weight * wz[k]  # pyright: ignore[reportOperatorIssue]
                index = (base + k) * 5
                total = total + w * vec5(table[index], table[index + 1], table[index + 2],
                                         table[index + 3], table[index + 4])
    return total


@wp.kernel
def old_reads(table: wp.array(dtype=wp.float32), grid: wp.array(dtype=wp.float32),
              nodes: wp.array(dtype=wp.int32), points: wp.array(dtype=wp.vec3),
              out: wp.array(dtype=vec5)):
    i = wp.tid()
    p = points[i]
    out[i] = old_table_read(table, grid, nodes, p[0], p[1], p[2])


@wp.kernel
def new_reads(quad: wp.array(dtype=wp.vec4), last: wp.array(dtype=wp.float32),
              grid: wp.array(dtype=wp.float32), nodes: wp.array(dtype=wp.int32),
              points: wp.array(dtype=wp.vec3), out: wp.array(dtype=vec5)):
    i = wp.tid()
    p = points[i]
    out[i] = table_read(quad, last, grid, nodes, p[0], p[1], p[2])


def _points(grid: wave_table.WaveGrid, seed: int) -> np.ndarray:
    """(n, 3) fp32 points (a, b, z'): random in the node coordinates (10 % out of range at each
    end), random in the physical range (10 % out), and the ends and corners of the table."""
    rng = np.random.default_rng(seed)
    n = RANDOM_POINTS // 2
    u_a = math.asinh(grid.a_max / grid.scale)
    u_b = math.asinh(grid.b_max / grid.scale)
    w_z = math.log(grid.z_max / grid.z_min)
    by_node = np.stack([grid.scale * np.sinh(rng.uniform(-1.1, 1.1, n) * u_a),
                        grid.scale * np.sinh(rng.uniform(-0.1, 1.1, n) * u_b),
                        grid.z_min * np.exp(rng.uniform(-0.1, 1.1, n) * w_z)], axis=1)
    by_range = np.stack([rng.uniform(-1.1, 1.1, n) * grid.a_max,
                         rng.uniform(-0.1, 1.1, n) * grid.b_max,
                         rng.uniform(0.5 * grid.z_min, 1.1 * grid.z_max, n)], axis=1)
    ends = np.array(list(itertools.product(
        (-2.0 * grid.a_max, -grid.a_max, 0.0, grid.a_max, 2.0 * grid.a_max),
        (-1.0, 0.0, grid.b_max, 2.0 * grid.b_max),
        (0.5 * grid.z_min, grid.z_min, grid.z_max, 2.0 * grid.z_max))))
    return np.concatenate([by_node, by_range, ends]).astype(np.float32)


def _same_bytes(table: wave_table.WaveTable, device) -> None:
    _, _, lay, _ = craft("minipoc")
    wave = wave_arrays(lay, waves.WaveSetup(table, 3.0), device)
    count = int(np.prod(table.grid.shape))
    assert wave.table.quad.shape[0] == count and wave.table.last.shape[0] == count
    assert wave.table.quad.ptr is not None and wave.table.quad.ptr % 16 == 0
    flat = wp.array(np.ascontiguousarray(np.moveaxis(table.values, 0, -1)).reshape(-1),
                    dtype=wp.float32, device=device)
    points = wp.array(_points(table.grid, seed=3), dtype=wp.vec3, device=device)
    old = wp.zeros(points.shape[0], dtype=vec5, device=device)
    new = wp.zeros(points.shape[0], dtype=vec5, device=device)
    wp.launch(old_reads, dim=points.shape[0], device=device,
              inputs=[flat, wave.grid, wave.nodes, points], outputs=[old])
    wp.launch(new_reads, dim=points.shape[0], device=device,
              inputs=[wave.table.quad, wave.table.last, wave.grid, wave.nodes, points],
              outputs=[new])
    before, after = old.numpy(), new.numpy()
    assert np.all(np.isfinite(before))
    assert before.tobytes() == after.tobytes(), int(np.sum(np.any(before != after, axis=1)))


@pytest.mark.gpu
def test_the_read_of_the_coarse_table_gives_the_bytes_of_the_flat_read(gpu):
    _same_bytes(wave_table.load(wave_table.DEFAULT_FILE), runtime.start(None))


@pytest.mark.gpu
def test_the_read_of_the_full_table_gives_the_bytes_of_the_flat_read(gpu):
    path = wave_table.cache_folder() / f"wave-{wave_table.key_of(wave_table.FULL_GRID)}.npz"
    if not path.is_file():
        pytest.skip(f"no full wave table in the cache ({path.name})")
    _same_bytes(wave_table.load(path), runtime.start(None))


def test_a_device_that_is_not_cuda_is_refused():
    with pytest.raises(ValueError, match="not a CUDA device"):
        device_table(wave_table.load(wave_table.DEFAULT_FILE), "cpu")


@pytest.mark.gpu
def test_a_device_table_with_another_layout_is_refused(gpu):
    device = runtime.start(None)
    quad = wp.zeros(8, dtype=wp.vec4, device=device)
    last = wp.zeros(8, dtype=wp.float32, device=device)
    DeviceTable(quad=quad, last=last)  # the layout of `device_table`
    flat = wp.zeros(8 * 4 + 1, dtype=wp.float32, device=device)
    assert flat.ptr is not None
    shifted = wp.array(ptr=flat.ptr + 4, dtype=wp.vec4, shape=(8,), device=device)
    wide = wp.zeros((8, 2), dtype=wp.vec4, device=device)
    bad = [
        ("must be vec4", (wp.zeros(8, dtype=wp.vec3, device=device), last)),
        ("and last fp32", (quad, wp.zeros(8, dtype=wp.float64, device=device))),
        ("one entry a node", (quad, wp.zeros(7, dtype=wp.float32, device=device))),
        ("must be 1-D", (wide, last)),  # contiguous, 8 rows: only the ndim check refuses it
        ("contiguous", (wide[:, 0], last)),
        ("multiple of 16 B", (shifted, last)),
    ]
    assert wide.is_contiguous and wide.shape[0] == last.shape[0]
    for text, (q, f) in bad:
        with pytest.raises(ValueError, match=text):
            DeviceTable(quad=q, last=f)


@pytest.mark.gpu
def test_a_table_with_four_functions_is_refused(gpu):
    table = wave_table.load(wave_table.DEFAULT_FILE)
    short = dataclasses.replace(table, key="four-functions", values=table.values[:4])
    with pytest.raises(ValueError, match="4 functions, not 5"):
        device_table(short, runtime.start(None))
