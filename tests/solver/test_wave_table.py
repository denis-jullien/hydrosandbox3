"""The universal wave table `solver.wave_table` (free-surface design 5.5, 7, 11).

The table holds five functions of (a, b, z') at k0 = 1 from the direct kernel
`solver.wave_kernel.wave_part_d2` (task 8). These checks compare the table with that kernel: at
the nodes (fp32 store only), under a change of k0 (the k0^2 scale and the k0 in a, b, z'), with
dihedral (both x functions), and the read error under refinement. The committed coarse table
(`tests/data/wave_table_coarse.npz`) is the default table of every test (`tests/wave_fixture.py`).
The table values are not the same bits in every block layout of a build (task 8 review), so no
check compares a digest of them.
"""

import json
import math

import numpy as np
import pytest
import wave_fixture

import hydrosandbox as hs
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.solver import wave_kernel as wk
from hydrosandbox.solver import wave_table as wt
from hydrosandbox.solver.layout import layout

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
    # Final fix wave, item 1: a kind of `hs.HsError` with the path and the command as data.
    path = tmp_path / "wave-none.npz"
    with pytest.raises(hs.MissingWaveTable,
                       match=r"run: pixi run python scripts/make_wave_table.py --grid full") as error:
        wt.load(path)
    assert isinstance(error.value, hs.HsError)
    assert error.value.data == {"path": str(path),
                                "command": "pixi run python scripts/make_wave_table.py --grid full"}
    assert "MissingWaveTable" in hs.__all__


def test_the_shared_table_is_read_one_time_while_it_is_used(tmp_path):
    # Final fix wave, item 4: `shared` reads a file one time and gives one read-only table while
    # a holder keeps it; a changed file (its mtime) is read again; with no holder it goes.
    import gc
    import os
    import shutil

    path = tmp_path / "wave-copy.npz"
    shutil.copy(wave_fixture.COARSE_TABLE, path)
    first = wt.shared(path)
    assert wt.shared(path) is first
    assert wt.shared(tmp_path / "." / "wave-copy.npz") is first      # one resolved path
    assert not first.values.flags.writeable
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    again = wt.shared(path)
    assert again is not first and again.key == first.key
    assert np.array_equal(again.values, first.values)
    gc.collect()      # a table of an earlier test, held only by a reference cycle, is not counted
    count = len(wt._SHARED.tables)  # pyright: ignore[reportPrivateUsage]
    del first, again
    gc.collect()
    assert len(wt._SHARED.tables) == count - 2  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(hs.MissingWaveTable, match="no wave table"):
        wt.shared(tmp_path / "wave-none.npz")


def test_wrong_key_is_refused(tmp_path, coarse):
    """A file whose key is not the key of its grid with the present `wave_kernel.py` (here: a key
    of an other kernel) is refused with the command of its grid."""
    path = tmp_path / "wave-old.npz"
    wt.save(wt.WaveTable(coarse.grid, "0" * 64, coarse.values, coarse.parity), path)
    with pytest.raises(hs.MissingWaveTable,
                       match=r"run: pixi run python scripts/make_wave_table.py --grid coarse"):
        wt.load(path)


def test_committed_coarse_table_key_is_current(coarse):
    """The committed coarse table has the key of `COARSE_GRID` with the present `wave_kernel.py`.
    When this fails, the kernel file changed: build the coarse table again (`--grid coarse`) in
    the same commit, and the full table too (global constraints)."""
    assert coarse.grid == wt.COARSE_GRID
    assert coarse.key == wt.key_of(wt.COARSE_GRID)
    assert wave_fixture.COARSE_TABLE.stat().st_size < 5_000_000


@pytest.fixture(scope="module")
def default_seen_by_a_module_fixture():
    """The default table as a module-scoped fixture sees it when it is made (before the
    function-scoped fixtures of the first test of the module)."""
    return wt.DEFAULT_FILE


def test_the_tests_read_the_coarse_table_by_default(default_seen_by_a_module_fixture):
    """`pytest_configure` (plan ruling P3) sets the module default to the coarse table before any
    fixture: a module-scoped fixture sees it too."""
    assert default_seen_by_a_module_fixture == wave_fixture.COARSE_TABLE
    assert wt.DEFAULT_FILE == wave_fixture.COARSE_TABLE


def test_a_file_of_another_format_or_no_npz_teaches_the_command(tmp_path, coarse):
    """An old format, a file that is not npz, and an npz with no grid raise `MissingWaveTable`
    with the command, never a parse error."""
    old = tmp_path / "wave-old-format.npz"
    record = coarse.grid.record() | {"format": wt.FORMAT - 1}
    np.savez(old, values=coarse.values, parity=np.array(coarse.parity), key=np.array(coarse.key),
             grid=np.array(json.dumps(record)))
    text = tmp_path / "wave-text.npz"
    text.write_text("not a table")
    empty = tmp_path / "wave-empty.npz"
    np.savez(empty, values=np.zeros(3))
    for path in (old, text, empty):
        with pytest.raises(hs.MissingWaveTable, match=r"make_wave_table.py --grid"):
            wt.load(path)


def test_a_read_in_an_end_cell_uses_the_ghost_nodes():
    """A point in the first or the last cell of each axis reads the ghost node beyond the end
    (the 4-node stencil): against the kernel it is as good as an inner point. With the ghost
    values set to 0 it misses by much more."""
    box = {"a_max": 0.8, "b_max": 0.8, "z_min": 0.3, "z_max": 2.0, "scale": 0.4}
    table = wt.build_table(wt.grid_of("ends", (6.0, 6.0, 6.0), **box))
    g = table.grid
    a_ax, b_ax, z_ax = g.a_axis(), g.b_axis(), g.z_axis()
    mid = (lambda ax, i: 0.5 * (ax[i] + ax[i + 1]))
    inner = (mid(a_ax, g.a_nodes // 2 + 2), mid(b_ax, g.b_nodes // 2), mid(z_ax, g.z_nodes // 2))
    points = np.array([(mid(a_ax, 1), inner[1], inner[2]), (mid(a_ax, g.a_nodes - 1), *inner[1:]),
                       (inner[0], mid(b_ax, 1), inner[2]), (inner[0], mid(b_ax, g.b_nodes - 1),
                                                            inner[2]),
                       (*inner[:2], mid(z_ax, 1)), (*inner[:2], mid(z_ax, g.z_nodes - 1)),
                       inner]).T
    ref = wt._functions(*points)
    err = np.max(np.abs(wt.read(table, *points) - ref), axis=0) / np.max(np.abs(ref), axis=0)
    assert np.max(err[:-1]) < 1e-2, err
    values = table.values.copy()
    values[:, [0, -1]] = 0.0
    values[:, :, [0, -1]] = 0.0
    values[:, :, :, [0, -1]] = 0.0
    no_ghost = wt.WaveTable(g, table.key, values, table.parity)
    missed = np.max(np.abs(wt.read(no_ghost, *points) - ref), axis=0) / np.max(np.abs(ref), axis=0)
    assert np.all(missed[:-1] > 10.0 * err[:-1]), (missed, err)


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
    on_end = wt.read(coarse, [g.a_max * (1.0 + 1e-15)], [g.b_max], [g.z_min * (1.0 - 1e-15)],
                     counts=counts)
    assert counts == {"clamped": 3}                      # an end to a few ulp is not counted
    nan = wt.read(coarse, [math.nan, 0.1, 0.1], [0.1, math.nan, 0.1], [0.5, 0.5, math.nan],
                  counts=counts)
    assert counts == {"clamped": 6}                      # NaN on any axis: counted, finite
    assert np.all(np.isfinite(on_end)) and np.all(np.isfinite(nan))


def _extents(loaded: hs.Loaded) -> tuple[float, float, float]:
    """(largest |dx|, largest |dy|, deepest depth) in m of the loaded craft file at rest, as the
    module docstring defines them: sources the spanwise bound segment middles of the lifting parts
    that are not struts, receivers their collocation points and segment middles; the depth with
    the top of the struts at the calm plane (no strut: the body origin at the plane)."""
    assert loaded.solve is not None
    lay = layout(loaded.craft, mesh_unchecked(loaded.craft, loaded.solve))
    geo = lay.geometry()
    struts = np.array(lay.strut_parts)
    seg_part = lay.ring_part[lay.seg_plus]
    sources = 0.5 * (geo.seg_start + geo.seg_end)[~struts[seg_part] & ~lay.seg_chordwise]
    receivers = np.concatenate([geo.collocation[~struts[lay.ring_part]],
                                0.5 * (geo.seg_start + geo.seg_end)[~struts[seg_part]]])
    d = receivers[:, None, :] - sources[None, :, :]
    top = geo.corners[struts[lay.ring_part]][..., 2].min() if struts.any() else 0.0
    deepest = max(sources[:, 2].max(), receivers[:, 2].max())
    return float(np.abs(d[..., 0]).max()), float(np.abs(d[..., 1]).max()), float(deepest - top)


@pytest.mark.parametrize("craft", [
    "minipoc", pytest.param("kitefoil", marks=pytest.mark.cad_slow), "poc"])
def test_the_crafts_fit_the_full_table_above_their_p4_speed(craft):
    """The range of `FULL_GRID` holds the crafts of `vessels/` (a guard against craft edits): the
    extents of the MiniPOC and the kitefoil (64 s of CAD time for its solid parts: `cad_slow`) are
    the `CRAFT_EXTENTS` of the range; at the P4 speed of each craft (`min_speed_ms`, from a, b and
    z') no pair clamps, and up to `U_TOP_MS` the 1 mm floor stays above `z_min`. The POC does not
    set the range; it is checked against it (the full craft: P4 speed 5.48 m/s, from a), and its
    P4 speed is below the low end of the speed range of its solve (7.717 m/s, design
    2026-12-21-poc-craft 6.8)."""
    loaded = hs.load(f"vessels/{craft}/{craft}.py")
    dx, dy, depth = _extents(loaded)
    if craft in wt.CRAFT_EXTENTS:
        assert (dx, dy, depth) == pytest.approx(wt.CRAFT_EXTENTS[craft], abs=1e-4)
    g = wt.FULL_GRID
    k0 = wt.k0_of(wt.min_speed_ms(g, dx, dy, 2.0 * depth))
    counts: dict[str, int] = {}
    wt.read(wt.load(wave_fixture.COARSE_TABLE), [k0 * dx, -k0 * dx], [k0 * dy, 0.0],
            [2.0 * k0 * depth, 2.0 * k0 * wt.DEPTH_FLOOR_M], counts=counts)
    assert counts == {"clamped": 0}
    assert 2.0 * wt.k0_of(wt.U_TOP_MS) * wt.DEPTH_FLOOR_M >= g.z_min * (1.0 - 1e-12)
    if craft == "poc":
        assert loaded.solve is not None
        assert wt.min_speed_ms(g, dx, dy, 2.0 * depth) < loaded.solve.speed_range_ms[0]


def test_full_grid_range_comes_from_the_craft_extents_and_the_speeds():
    """a and b from the MiniPOC at `U_LOW_MS` (2.0 m/s), z' from the 1 mm floor at `U_TOP_MS`
    to the deepest pair of the kitefoil at its P4 speed (1.64 m/s, below `U_LOW_MS`); the coarse
    table has the same range. The P4 speed of the MiniPOC is `U_LOW_MS`."""
    full, coarse_grid = wt.FULL_GRID, wt.COARSE_GRID
    k_low, k_top = 9.80665 / 2.0**2, 9.80665 / 20.0**2
    assert full.a_max == pytest.approx(k_low * 0.8713, rel=1e-12)
    assert full.b_max == pytest.approx(k_low * 1.0369, rel=1e-12)
    assert full.z_min == pytest.approx(k_top * 0.002, rel=1e-12)
    k_kite = full.a_max / 0.5858                       # the kitefoil a ends at the table end
    assert full.z_max == pytest.approx(k_kite * 2.0 * 0.9190, rel=1e-12)
    for field in ("a_max", "b_max", "z_min", "z_max", "scale"):
        assert getattr(coarse_grid, field) == getattr(full, field)
    assert wt.min_speed_ms(full, 0.8713, 1.0369, 2.0 * 0.3471) == pytest.approx(2.0, rel=1e-12)
    assert wt.min_speed_ms(full, 0.5858, 0.5941, 2.0 * 0.9190) == pytest.approx(1.6399, abs=1e-4)


def test_span_points_follow_the_rule():
    """`SPAN_RULE` by ds / r_c, r_c = |(dy, zsum)|: 1, 2, 4, 8 points."""
    ds = np.array([0.03, 0.04, 0.2, 0.3, 0.5, 0.9, 3.0])
    got = wt.span_points(ds, np.zeros(7), np.full(7, -1.0))
    assert got.tolist() == [1, 2, 2, 4, 4, 8, 8]
