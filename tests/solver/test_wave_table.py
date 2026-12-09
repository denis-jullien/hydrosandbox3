"""The universal wave table `solver.wave_table` (free-surface design 5.5, 7, 11).

The table holds five functions of (a, b, z') at k0 = 1 from the direct kernel
`solver.wave_kernel.wave_part_d2` (task 8). These checks compare the table with that kernel: at
the nodes (fp32 store only), under a change of k0 (the k0^2 scale and the k0 in a, b, z'), with
dihedral (both x functions), and the read error under refinement. The committed coarse table
(`tests/data/wave_table_coarse.npz`) is the default table of every test (`tests/wave_fixture.py`).
The table values are not the same bits in every block layout of a build (task 8 review), so no
check compares a digest of them.
"""

import math

import numpy as np
import pytest
import wave_fixture

from hydrosandbox.solver import wave_kernel as wk
from hydrosandbox.solver import wave_table as wt

NODE_BAND = 1e-6
"""A read at a node against the kernel: the fp32 store only (2.4e-8 relative is one fp32 step)."""


@pytest.fixture(scope="module")
def coarse() -> wt.WaveTable:
    return wt.load(wave_fixture.COARSE_TABLE)


def _worst(got: np.ndarray, ref: np.ndarray) -> float:
    """Largest difference of each pair over its largest component (axis 0: the components), then
    the worst pair."""
    return float(np.max(np.max(np.abs(got - ref), axis=0) / np.max(np.abs(ref), axis=0)))


def _nodes(table: wt.WaveTable, count: int, seed: int) -> tuple[np.ndarray, ...]:
    """`count` random inner nodes (a, b, z') of `table` (the ghost nodes left out)."""
    rng = np.random.default_rng(seed)
    shape = table.grid.shape
    idx = [rng.integers(1, n - 1, count) for n in shape]
    return table.grid.a_axis()[idx[0]], table.grid.b_axis()[idx[1]], table.grid.z_axis()[idx[2]]


def _one_point(receivers: np.ndarray, middles: np.ndarray, ds: float, beta: float,
               k0: float) -> np.ndarray:
    """The direct kernel with one span point: a segment of length ds and dihedral beta about each
    middle (`wave_kernel.segment_wave_velocity`, its own beta, ds* and six d2 entries)."""
    half = 0.5 * ds * np.array([0.0, math.cos(beta), math.sin(beta)])
    return np.array([wk.segment_wave_velocity(r[None], m - half, m + half, k0, span_points=1)[0]
                     for r, m in zip(receivers, middles, strict=True)])


def _pairs_at_nodes(table: wt.WaveTable, k0: float, count: int, seed: int):
    """Receivers and segment middles whose (k0 dx, k0 |dy|, -k0 zsum) are inner nodes, with
    both signs of dy; the middle at half the depth sum."""
    a, b, zp = _nodes(table, count, seed)
    sign = np.where(np.arange(count) % 2 == 0, 1.0, -1.0)
    dx, dy, zsum = a / k0, sign * b / k0, -zp / k0
    middles = np.stack([np.zeros(count), np.zeros(count), 0.5 * zsum], axis=1)
    receivers = np.stack([dx, dy, 0.5 * zsum], axis=1)
    return dx, dy, zsum, receivers, middles


def test_table_equals_direct_kernel_at_nodes(coarse):
    """At 50 inner nodes the read gives the node value (the Catmull-Rom weights are 0, 1, 0, 0):
    the kernel to the fp32 store."""
    a, b, zp = _nodes(coarse, 50, seed=1)
    assert _worst(wt.read(coarse, a, b, zp), wt._functions(a, b, zp)) < NODE_BAND


def test_parity_in_dy_matches_the_direct_kernel(coarse):
    """The parity in the file is the parity of the kernel at 20 random points that are not the
    points of the build (eta_x and eta_z odd, the others even); the read of a pair with dy < 0
    takes it."""
    assert coarse.parity == (-1, 1, 1, -1, 1)
    rng = np.random.default_rng(2)
    a, b, zp = rng.uniform(-0.9, 0.9, 20), rng.uniform(0.01, 1.1, 20), rng.uniform(0.01, 2.0, 20)
    plus, minus = wt._functions(a, b, zp), wt._functions(a, -b, zp)
    parity = np.array(coarse.parity, dtype=float)[:, None]
    assert np.max(np.abs(minus - parity * plus)) <= 1e-9 * np.max(np.abs(plus))
    dx, dy, zsum, receivers, middles = _pairs_at_nodes(coarse, 1.0, 20, seed=3)
    got = wt.segment_velocity_from_table(coarse, dx, dy, zsum, 0.03, 0.0, 1.0)
    assert _worst(got.T, _one_point(receivers, middles, 0.03, 0.0, 1.0).T) < NODE_BAND


@pytest.mark.parametrize("k0", [0.5, 2.0])
def test_scaling_with_k0(coarse, k0):
    """At k0 0.5 and 2.0 (speeds 4.43 and 2.21 m/s) the composition from the table equals the
    direct kernel with one span point, at pairs whose scaled arguments are nodes: the k0^2 scale
    and k0 in (a, b, z') of `segment_velocity_from_table` are right."""
    dx, dy, zsum, receivers, middles = _pairs_at_nodes(coarse, k0, 16, seed=4)
    beta = math.radians(12.0)
    got = wt.segment_velocity_from_table(coarse, dx, dy, zsum, 0.04, beta, k0)
    assert _worst(got.T, _one_point(receivers, middles, 0.04, beta, k0).T) < NODE_BAND


def test_error_falls_with_refinement():
    """Two small grids (2 times the nodes per unit on each axis): the read error at 40 random
    points falls by 2^2 or more (Catmull-Rom is third order where the function is smooth). The
    points are away from the track behind a shallow source (b >= 0.15, z' >= 0.4), where the
    wave train turns fast (module docstring)."""
    box = {"a_max": 0.8, "b_max": 0.8, "z_min": 0.3, "z_max": 2.0, "scale": 0.4}
    rng = np.random.default_rng(5)
    a, b, zp = rng.uniform(-0.6, 0.6, 40), rng.uniform(0.15, 0.7, 40), rng.uniform(0.4, 1.6, 40)
    ref = wt._functions(a, b, zp)
    errors = [_worst(wt.read(wt.build_table(wt.grid_of(f"r{n}", (n, n, n), **box)), a, b, zp), ref)
              for n in (3.0, 6.0)]
    assert errors[1] < errors[0] / 4.0, errors


def test_dihedral_segment_reads_both_x_functions(coarse):
    """beta 30 deg: the x velocity is `(k0^2 ds / 4 pi) (-eta_x sin(beta) + zeta_x cos(beta))`,
    so both x functions are read (a flat foil reads zeta_x only). Against the direct kernel at
    nodes; a table with eta_x set to 0 misses it by much more than the band."""
    dx, dy, zsum, receivers, middles = _pairs_at_nodes(coarse, 1.0, 16, seed=6)
    beta = math.radians(30.0)
    direct = _one_point(receivers, middles, 0.05, beta, 1.0)
    got = wt.segment_velocity_from_table(coarse, dx, dy, zsum, 0.05, beta, 1.0)
    assert _worst(got.T, direct.T) < NODE_BAND
    values = coarse.values.copy()
    values[wt.FUNCTIONS.index("eta_x")] = 0.0
    no_eta_x = wt.WaveTable(coarse.grid, coarse.key, values, coarse.parity)
    missed = wt.segment_velocity_from_table(no_eta_x, dx, dy, zsum, 0.05, beta, 1.0)
    assert float(np.max(np.abs(missed[:, 0] - direct[:, 0]))) > 1e-2 * np.max(np.abs(direct))


def test_missing_table_teaches_the_command(tmp_path):
    with pytest.raises(wt.MissingWaveTable,
                       match=r"run: pixi run python scripts/make_wave_table.py --grid full"):
        wt.load(tmp_path / "wave-none.npz")


def test_wrong_key_is_refused(tmp_path, coarse):
    """A file whose key is not the key of its grid with the present `wave_kernel.py` (here: a key
    of an other kernel) is refused with the command of its grid."""
    path = tmp_path / "wave-old.npz"
    wt.save(wt.WaveTable(coarse.grid, "0" * 64, coarse.values, coarse.parity), path)
    with pytest.raises(wt.MissingWaveTable,
                       match=r"run: pixi run python scripts/make_wave_table.py --grid coarse"):
        wt.load(path)


def test_committed_coarse_table_key_is_current(coarse):
    """The committed coarse table has the key of `COARSE_GRID` with the present `wave_kernel.py`.
    When this fails, the kernel file changed: build the coarse table again (`--grid coarse`) in
    the same commit, and the full table too (global constraints)."""
    assert coarse.grid == wt.COARSE_GRID
    assert coarse.key == wt.key_of(wt.COARSE_GRID)
    assert wave_fixture.COARSE_TABLE.stat().st_size < 5_000_000


def test_the_tests_read_the_coarse_table_by_default():
    """The autouse fixture (plan ruling P3) sets the module default to the coarse table."""
    assert wt.DEFAULT_FILE == wave_fixture.COARSE_TABLE


def test_a_read_out_of_range_is_clamped_and_counted(coarse):
    """Out of the range: read at the end of the axis, finite, counted (spec 5.5: no refusal)."""
    g = coarse.grid
    counts: dict[str, int] = {}
    inside = wt.read(coarse, [0.5 * g.a_max], [0.5 * g.b_max], [g.z_max], counts=counts)
    assert counts == {"clamped": 0}
    out = wt.read(coarse, [0.5 * g.a_max, 3.0 * g.a_max, 0.0], [0.5 * g.b_max, 0.1, 9.0],
                  [9.0 * g.z_max, 0.5, 0.1 * g.z_min], counts=counts)
    assert counts == {"clamped": 3}
    assert np.all(np.isfinite(out))
    assert np.array_equal(out[:, 0], inside[:, 0])


def test_full_grid_range_comes_from_the_crafts_and_the_speeds():
    """The range of the full table (module docstring): a and b from the MiniPOC extents at
    `U_LOW_MS`, z' from the 1 mm floor at `U_TOP_MS` to the deepest point at `U_LOW_MS`; the
    coarse table has the same range. The P4 default speed of the MiniPOC is `U_LOW_MS`."""
    full, coarse_grid = wt.FULL_GRID, wt.COARSE_GRID
    k_low, k_top = 9.80665 / 3.0**2, 9.80665 / 20.0**2
    assert full.a_max == pytest.approx(k_low * 0.8713, rel=1e-12)
    assert full.b_max == pytest.approx(k_low * 1.0369, rel=1e-12)
    assert full.z_min == pytest.approx(k_top * 0.002, rel=1e-12)
    assert full.z_max == pytest.approx(k_low * 2.0 * 0.919, rel=1e-12)
    for field in ("a_max", "b_max", "z_min", "z_max", "scale"):
        assert getattr(coarse_grid, field) == getattr(full, field)
    assert wt.min_speed_ms(full, 0.8713, 1.0369) == pytest.approx(3.0, rel=1e-12)
    assert wt.min_speed_ms(full, 0.5858, 0.5941) < 3.0


def test_span_points_follow_the_rule():
    """`SPAN_RULE` by ds / r_c, r_c = |(dy, zsum)|: 1, 2, 4, 8 points."""
    ds = np.array([0.03, 0.04, 0.2, 0.3, 0.5, 0.9, 3.0])
    got = wt.span_points(ds, np.zeros(7), np.full(7, -1.0))
    assert got.tolist() == [1, 2, 2, 4, 4, 8, 8]
