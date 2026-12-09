"""The wave part of the free surface on the reference engine (free-surface design 5.5; stage 5
plan task 10): `solver.reference.waves`, the wave columns of the steady matrix, the wave velocity
of the march with one step of lag, the loads with the present circulation, the build with the
table. The twin of the Warp engine (task 11) is in `tests/solver/device/test_wave_twin.py`.

The tests read the coarse table of `tests/data` (`pytest_configure`). They check the wiring and
the algebra of the lattice; the physics of the table is check W2 of task 9."""

import math
import re
import sys
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
from helpers import lone_wing
from wave_fixture import COARSE_TABLE

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.sim.engines import ReferenceEngine
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver import wave_kernel, wave_table
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference import waves
from hydrosandbox.solver.reference.cut import cut, wet_geometry
from hydrosandbox.solver.reference.loads import segment_middles
from hydrosandbox.solver.reference.march import MarchInput, health_lines, march
from hydrosandbox.solver.reference.step import (
    NO_FORWARD_MOTION,
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    step,
)
from hydrosandbox.solver.surface import Pose, depth, pose_of

CHORD_M, SPEED_MS, PITCH = 0.1, 6.0, math.radians(3.0)
WING_Z_M = 0.45
"""The lone wing of `helpers.lone_wing`: chord 0.1 m, span 0.6 m, 0.45 m below the body origin."""


def _wing(strips: int = 4):
    craft, mesh = lone_wing(strips)
    return craft, mesh, layout(craft, mesh), mesh.made_with.with_(engine="reference")


def _height(depth_m: float) -> float:
    """The height of the body origin that puts the wing `depth_m` under calm water (level)."""
    return WING_Z_M - depth_m


def _level(speed_ms: float = SPEED_MS, pitch: float = PITCH) -> dict[hs.Quantity, float]:
    return {hs.flight.surge: speed_ms * math.cos(pitch),
            hs.flight.heave: speed_ms * math.sin(pitch)}


def _nu(speed_ms: float = SPEED_MS, pitch: float = PITCH, sway: float = 0.0) -> np.ndarray:
    return np.array([speed_ms * math.cos(pitch), sway, speed_ms * math.sin(pitch), 0.0, 0.0, 0.0])


def _setup() -> waves.WaveSetup:
    return waves.WaveSetup(wave_table.load(COARSE_TABLE), 2.0)


def _morch(frame: np.ndarray, pose: Pose, points: np.ndarray) -> np.ndarray:
    """The `morch1992` coordinates of body points, made again here: x and y along the rows of
    `frame`, z up from the calm plane (`-depth`)."""
    p = np.asarray(points, dtype=np.float64)
    return np.stack([p @ frame[0], p @ frame[1], -depth(pose, p)], axis=-1)


def _direct_read(table, a, b, zp, *, counts=None):
    """`wave_table.read` with the direct kernel in place of the table (k0 = 1)."""
    a_, b_, z_ = np.broadcast_arrays(*(np.asarray(v, dtype=np.float64) for v in (a, b, zp)))
    shape = a_.shape
    d2 = wave_kernel.wave_part_d2(a_.ravel(), b_.ravel(), -z_.ravel(), 1.0)
    out = np.stack([d2[:, i, j] for i, j in wave_table.D2_INDEX])
    if counts is not None:
        counts["clamped"] = counts.get("clamped", 0)
    return out.reshape((5, *shape))


# 1. Sources and the steady matrix


def test_sources_skip_struts_and_trailing_edge_segments():
    craft, mesh = _tee_mesh()
    lay = layout(craft, mesh)
    pose = pose_of(0.30, 0.0, 0.0)
    geometry = lay.geometry({})
    made = cut(lay, geometry, pose)
    wet = wet_geometry(lay, geometry, made)
    sources = waves.wave_sources(lay, wet, made, pose)
    strut = np.array(lay.strut_parts)
    lifting_rings = np.flatnonzero(~strut[lay.ring_part] & ~made.dry)
    # One source for each leading segment of a wet ring of a part that is not a strut: the
    # trailing-edge segment of a ring is not a bound segment (`Layout`), so it is not a source.
    assert len(sources.start) == len(lifting_rings)
    assert np.array_equal(sources.start, wet.seg_start[lifting_rings])
    assert np.array_equal(sources.end, wet.seg_end[lifting_rings])
    # The map: +1 from the ring of the segment, -1 from the ring ahead of it, none from a ring
    # behind the trailing edge: net = gamma[seg_plus] - gamma[seg_minus].
    gamma = np.random.default_rng(3).normal(size=len(lay.ring_part))
    minus = lay.seg_minus[lifting_rings]
    want = gamma[lifting_rings] - np.where(minus >= 0, gamma[np.maximum(minus, 0)], 0.0)
    assert np.allclose(sources.net(gamma), want, rtol=0.0, atol=1e-15)
    te = set(lay.te_ring.tolist())
    for ring in lifting_rings:
        rows = np.flatnonzero(sources.ring == ring)
        assert sorted(sources.sign[rows].tolist()) == ([1.0] if ring in te else [-1.0, 1.0])
    # Receivers: the wet rings and the segments of the parts that are not struts, no strut.
    assert np.array_equal(sources.ring_receiver, ~strut[lay.ring_part] & ~made.dry)
    assert not np.any(sources.middle_receiver & strut[lay.ring_part[lay.seg_plus]])
    assert np.any(sources.middle_receiver & lay.seg_chordwise)


def test_a_foil_that_cuts_the_surface_has_wave_parts_on_its_wet_rings_only():
    # The cut (design 5.3) with "wave": the wing rolled 0.2 rad with its middle 3 cm deep has one
    # tip above the plane. Dry rings carry no circulation, give no source between two dry rings
    # and are no receivers; no point above the plane enters a pair or the floor count.
    _, _, lay, solve = _wing(8)
    roll = 0.2
    pose = pose_of(math.cos(roll) * WING_Z_M - 0.03, roll, 0.0)
    geometry = lay.geometry({})
    made = cut(lay, geometry, pose)
    assert made.dry.any() and not made.dry.all()
    sources = waves.wave_sources(lay, geometry, made, pose)
    wet = ~made.dry
    for k in range(len(sources.start)):
        assert wet[sources.ring[sources.source == k]].any()
    assert not np.any(sources.ring_receiver & made.dry)
    middles = segment_middles(geometry)
    assert np.all(depth(pose, geometry.collocation[sources.ring_receiver]) >= 0.0)
    assert np.all(depth(pose, middles[sources.middle_receiver]) >= -1e-15)
    assert np.all(depth(pose, sources.start) >= -1e-15)
    assert np.all(depth(pose, sources.end) >= -1e-15)
    out = captive_solve(lay, solve.with_(free_surface="wave"), _nu(), {},
                        largest_span_m(lay), pose=pose, wave=_setup())
    assert np.all(np.isfinite(out.loads.total_wrench))
    assert np.all(out.gamma[made.dry] == 0.0) and np.any(out.gamma[wet] != 0.0)
    image = captive_solve(lay, solve.with_(free_surface="image"), _nu(), {},
                          largest_span_m(lay), pose=pose)
    assert not np.allclose(out.gamma, image.gamma, rtol=1e-6, atol=0.0)


def _tee_mesh():
    from helpers import tee

    return tee(0.0)


def test_steady_wave_matrix_column_equals_horseshoe_sum(monkeypatch):
    # The algebra of the lattice (spec 5.5): a ring is a horseshoe on its front segment (+G) and
    # one on its rear segment (-G); a trailing-edge ring has no rear horseshoe. The table read is
    # the direct kernel here (`_direct_read`), so the band holds the frame, the projection, the
    # span points and the map, not the table (W2 of task 9 holds the table).
    monkeypatch.setattr(wave_table, "read", _direct_read)
    _, _, lay, _ = _wing(2)
    pose = pose_of(_height(0.12), math.radians(4.0), math.radians(3.0))
    geometry = lay.geometry({})
    made = cut(lay, geometry, pose)
    sources = waves.wave_sources(lay, geometry, made, pose)
    nu = np.array([5.0, 0.6, 0.3, 0.0, 0.0, 0.0])                   # with sideslip
    frame, k0, line = waves.wave_frame(pose, nu, 2.0)
    assert line is None
    receive = np.zeros(len(lay.ring_part), dtype=bool)
    receive[[0, 3, 6]] = True
    matrix = waves.wave_matrix(_setup().table, sources, geometry.collocation, geometry.normals,
                               pose, frame, k0, receive=receive)
    assert np.all(matrix[~receive] == 0.0)
    corners = geometry.corners
    te = set(lay.te_ring.tolist())
    for ring in (0, 1, 3):                                       # ring 3: trailing edge
        legs = [(corners[ring, 0], corners[ring, 1], 1.0)]
        if ring not in te:
            legs.append((corners[ring, 3], corners[ring, 2], -1.0))
        for i in np.flatnonzero(receive):
            r = _morch(frame, pose, geometry.collocation[i][None])
            v = np.zeros(3)
            for start, end, sign in legs:
                s0, s1 = _morch(frame, pose, np.array([start, end]))
                mid = 0.5 * (s0 + s1)
                ds = math.hypot(*(s1 - s0)[1:])
                count = int(wave_table.span_points(ds, r[0, 1] - mid[1], r[0, 2] + mid[2]))
                v += sign * wave_kernel.segment_wave_velocity(r, s0, s1, k0,
                                                              span_points=count)[0]
            want = float((v @ frame) @ geometry.normals[i])
            assert abs(matrix[i, ring] - want) <= 1e-6 * abs(want), (i, ring)


# 2. The march: lag one step on the right side, the present circulation in the loads


def _wave_settings(free_surface: Literal["image", "wave"] = "wave") -> FlowSettings:
    return FlowSettings(dt_s=0.005, te_fraction=0.25, wake_length_m=1.0, density_kgm3=1025.0,
                        wake_core=0.0, free_wake_m=None, free_surface=free_surface,
                        wave=_setup() if free_surface == "wave" else None)


def _done(out: object) -> StepOutput:
    assert isinstance(out, StepOutput), out
    return out


def test_march_uses_previous_gamma_and_loads_use_present(monkeypatch):
    _, _, lay, _ = _wing(4)
    pose = pose_of(_height(0.1), 0.0, PITCH)
    nu = _nu()
    inputs = StepInput(nu, {}, None, pose)
    image, wave = _wave_settings("image"), _wave_settings("wave")
    # With a state at rest the lag gives no wave velocity on the right side: the circulation of
    # the step is that of the image; the loads are not (they take the present circulation).
    a, b = FlowState.start(lay), FlowState.start(lay)
    out_a, out_b = _done(step(lay, image, a, inputs)), _done(step(lay, wave, b, inputs))
    assert np.array_equal(out_a.gamma, out_b.gamma)
    assert not np.array_equal(out_a.loads.total_wrench, out_b.loads.total_wrench)
    # The calls of the step: the collocation points with the circulation of the state (the step
    # before), then the segment middles with the circulation of this step.
    calls: list[tuple[np.ndarray, int]] = []
    real = waves.wave_velocity

    def spy(table, sources, gamma, receivers, *args, **kwargs):
        calls.append((np.array(gamma), len(receivers)))
        return real(table, sources, gamma, receivers, *args, **kwargs)

    # The module, not the function `step` of the package of the same name.
    monkeypatch.setattr(sys.modules["hydrosandbox.solver.reference.step"], "wave_velocity", spy)
    before = np.array(b.gamma)
    out = _done(step(lay, wave, b, inputs))
    assert [count for _, count in calls] == [len(lay.ring_part), len(lay.seg_plus)]
    assert np.array_equal(calls[0][0], before)
    assert np.array_equal(calls[1][0], out.gamma)
    # The lag moves the circulation: a second step of the image state has other bits.
    again = _done(step(lay, image, a, inputs))
    assert not np.allclose(again.gamma, out.gamma, rtol=0.0, atol=1e-9)


SETTLE_WAKE_M = 4.0
"""The march wake of the settle test. With the default wake of the march (2 spans, about 1.3 m)
the march and the steady solve (a straight wake of 100 spans) differ by 6.3e-3 of the lift
with the image too (task 10 probe: 6.31e-3 image, 6.13e-3 wave at step 299; with a 10 m wake
1.10e-4 and 1.08e-4); with 4 m, 5.3e-4. The wake length is a setting of the test, not a band."""


@pytest.fixture(scope="module")
def wing_sims():
    craft, mesh, _, solve = _wing(4)
    return {name: hs.build(craft, mesh, solve.with_(free_surface=name,
                                                    wake_length_m=SETTLE_WAKE_M))
            for name in ("image", "wave")}


def _lift(wrench) -> float | np.ndarray:
    """The lift of a level case at `PITCH`: the force against the down vector."""
    down = pose_of(0.0, 0.0, PITCH).down
    return -(np.asarray(wrench)[..., :3] @ down)


def test_march_settles_to_the_steady_solve(wing_sims):
    # A march held at the steady case (300 steps, from the steady circulation: P7) settles to the
    # steady solve with the wave part in the matrix, within 1e-3 of the lift (check W4 of spec 8:
    # the settled difference of today is below 1e-3 here too, `SETTLE_WAKE_M`). Lone wing AR 6,
    # h/c 1, 6 m/s, pitch 3 deg.
    pose = {hs.flight.height: _height(CHORD_M), hs.flight.pitch: PITCH}
    steady = {name: float(_lift(sim.captive(hs.Captive(_level(), pose=pose)).total_wrench_body))
              for name, sim in wing_sims.items()}
    march = wing_sims["wave"].prescribed(
        hs.Prescribed(_level(), duration_s=299 * 0.005, pose=pose))
    lift = np.asarray(_lift(march.total_wrench_body))
    assert len(lift) == 300
    assert waves.WAVE_UNSTEADY in march.health
    difference = abs(lift[-1] - steady["wave"]) / abs(steady["wave"])
    tail = float(np.max(np.abs(np.diff(lift[-50:])))) / abs(steady["wave"])
    print(f"steady {steady}, march {lift[-1]:.4f}, difference {difference:.3e}, tail {tail:.1e}")
    assert abs(steady["wave"] - steady["image"]) > 1e-3 * abs(steady["image"])  # the wave acts
    assert tail < 1e-6                                     # settled: no swing, no growth
    assert difference <= 1e-3


def test_the_seed_of_a_wave_march_keeps_its_lines(wing_sims):
    # Task 6 minor: the steady solve that seeds a march with "wave" (plan ruling P7) keeps its
    # health lines (a fault there is not silent). The wing 2 cm deep is shallower than 0.25 of
    # its chord: the steady solve gives the line of the cut `SHALLOW_PART`.
    from hydrosandbox.sim.engines import SEED_LINE
    from hydrosandbox.solver.reference.cut import SHALLOW_PART

    pose = {hs.flight.height: _height(0.02), hs.flight.pitch: PITCH}
    result = wing_sims["wave"].prescribed(hs.Prescribed(_level(), duration_s=0.01, pose=pose))
    shallow = SHALLOW_PART.format(names="wing")
    assert result.health[0] == SEED_LINE.format(line=shallow)
    assert "steps 0 to 2: " + shallow in result.health  # one line for the run (item 8)


# 3. Health: low speed, depth floor


def test_low_speed_clamps_k0_with_a_line():
    pose = pose_of(0.2, 0.05, 0.1)
    low = 2.5
    for nu in (np.zeros(6), np.array([0.3, 0.0, 0.0, 0.0, 0.0, 0.0]),
               np.array([-0.2, 0.1, 0.05, 0.0, 0.0, 0.0])):
        frame, k0, line = waves.wave_frame(pose, nu, low)
        assert k0 == pytest.approx(wave_table.G_MS2 / low**2, rel=1e-15)
        assert line == waves.WAVE_LOW_SPEED.format(speed=low)
        assert np.allclose(frame @ frame.T, np.eye(3), atol=1e-14)
        assert np.linalg.det(frame) == pytest.approx(1.0, abs=1e-14)
        assert np.allclose(frame[2], -pose.down, atol=1e-15)             # z up
    # Reverse above the low speed: x along the onset (forward in the body), no line.
    nu = np.array([-4.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    frame, k0, line = waves.wave_frame(pose_of(0.2, 0.0, 0.0), nu, low)
    assert line is None and k0 == pytest.approx(wave_table.G_MS2 / 16.0, rel=1e-15)
    assert np.allclose(frame[0], [1.0, 0.0, 0.0], atol=1e-15)


def test_depth_floor_counts_and_is_finite():
    _, _, lay, _ = _wing(4)
    geometry = lay.geometry({})
    pose = pose_of(_height(5e-4), 0.0, 0.0)              # the flat wing 0.5 mm deep
    assert np.all(depth(pose, geometry.corners) > 0.0)
    made = cut(lay, geometry, pose)
    assert not made.dry.any()
    sources = waves.wave_sources(lay, geometry, made, pose)
    assert sources.floor == len(sources.start)
    frame, k0, _ = waves.wave_frame(pose, _nu(pitch=0.0), 2.0)
    gamma = np.full(len(lay.ring_part), 0.1)
    v, counts = waves.wave_velocity(_setup().table, sources, gamma, segment_middles(geometry),
                                    pose, frame, k0, receive=sources.middle_receiver)
    assert np.all(np.isfinite(v))
    assert counts["floor"] == int(np.count_nonzero(sources.middle_receiver))
    out = captive_solve(lay, _wing(4)[3].with_(free_surface="wave"), _nu(pitch=0.0), {},
                        largest_span_m(lay), pose=pose, wave=_setup())
    assert np.all(np.isfinite(out.loads.total_wrench))
    floor = [line for line in out.wave_lines if "depth floor" in line]
    assert len(floor) == 1
    assert re.search(r"\b(\d+) sources or receivers", floor[0])


def test_wave_lines_of_one_kind_give_one_line_for_a_run():
    # Fix round 1: the count is in the text; the run is by kind, with the largest count. A line
    # of the wave part does not stop a run of NO_FORWARD_MOTION.
    floor = waves.WAVE_FLOOR.format
    clamped = waves.WAVE_CLAMPED.format
    low = waves.WAVE_LOW_SPEED.format(speed=2.0)
    health = [(3, floor(count=4)), (3, low), (3, NO_FORWARD_MOTION),
              (4, floor(count=9)), (4, clamped(count=2)), (4, low), (4, NO_FORWARD_MOTION),
              (5, floor(count=6)), (5, low), (5, NO_FORWARD_MOTION),
              (7, floor(count=1)), (7, "other line")]
    assert health_lines(health) == (
        "steps 3 to 5: " + waves.run_line(*_kind(floor(count=9)), 3),
        "steps 3 to 5: " + low,
        "step 4: " + clamped(count=2),
        "steps 3 to 5: " + NO_FORWARD_MOTION,
        "step 7: " + floor(count=1),
        "step 7: other line",
    )
    assert "up to 9 sources" in waves.run_line(*_kind(floor(count=9)), 3)


def _kind(text: str) -> tuple[str, int | None]:
    found = waves.line_kind(text)
    assert found is not None
    return found


def test_a_march_with_a_moving_floor_count_gives_one_line(monkeypatch):
    # The wing pitched 0.03 rad rises 0.3 mm in each of 5 steps from 0.1 mm deep: the count of
    # points above the depth floor changes in each step of the run; the march gives one line.
    _, _, lay, _ = _wing(4)
    pitch = 0.03
    poses = tuple(pose_of(_height(1e-4 + 3e-4 * k), 0.0, pitch) for k in range(5))
    texts: list[tuple[str, ...]] = []
    real = waves.wave_lines

    def spy(*args, **kwargs):
        texts.append(real(*args, **kwargs))
        return texts[-1]

    monkeypatch.setattr(sys.modules["hydrosandbox.solver.reference.step"], "wave_lines", spy)
    out = march(lay, MarchInput(np.array([_nu(pitch=pitch)] * 5), ({},) * 5, None, poses),
                _wave_settings())
    counts = [count for lines in texts for _, count in map(_kind, lines)
              if "floor" in lines[0] and count is not None]
    assert len(counts) >= 3 and len(set(counts)) >= 2     # the count moves in the run
    wave = [line for line in out.health if waves.WAVE_PREFIX in line]
    assert wave == [f"steps 0 to {len(counts) - 1}: "
                    + waves.run_line(_kind(texts[0][0])[0], max(counts), len(counts))]


# 4. The build: the table, the identity, the refusal on Warp


def test_none_and_image_do_not_read_the_table(monkeypatch):
    craft, mesh, _, solve = _wing(4)
    missing = str(COARSE_TABLE.parent / "no_such_table.npz")
    pose = {hs.flight.height: _height(CHORD_M), hs.flight.pitch: PITCH}

    def refuse(path):
        raise AssertionError(f"the table was read: {path}")

    for name in ("none", "image"):
        with_table = hs.build(craft, mesh, solve.with_(free_surface=name,
                                                       wave_table=str(COARSE_TABLE)))
        want = with_table.captive(hs.Captive(_level(), pose=pose))
        monkeypatch.setattr(wave_table, "load", refuse)
        monkeypatch.setattr(wave_table, "DEFAULT_FILE", Path(missing))
        for given in (missing, None):
            sim = hs.build(craft, mesh, solve.with_(free_surface=name, wave_table=given))
            found = sim.captive(hs.Captive(_level(), pose=pose))
            assert np.array_equal(found.total_wrench_body, want.total_wrench_body)
            assert found.health == want.health
        monkeypatch.undo()


def test_two_builds_share_one_table():
    # Final fix wave, item 4: the builds of one table file share one host table
    # (`wave_table.shared`), not one copy each (the full table is 254 MB).
    craft, mesh, _, solve = _wing(4)
    wave = solve.with_(free_surface="wave")
    one = hs.build(craft, mesh, wave)
    two = hs.build(craft, mesh, wave.with_(wave_table=str(COARSE_TABLE)))
    tables = []
    for sim in (one, two):
        engine = sim._engine  # pyright: ignore[reportPrivateUsage]
        assert isinstance(engine, ReferenceEngine)
        setup = engine._settings.wave  # pyright: ignore[reportPrivateUsage]
        assert setup is not None
        tables.append(setup.table)
    assert tables[0] is tables[1]


def test_missing_table_stops_at_build(monkeypatch):
    craft, mesh, _, solve = _wing(4)
    missing = COARSE_TABLE.parent / "no_such_table.npz"
    with pytest.raises(hs.MissingWaveTable, match="make_wave_table.py"):
        hs.build(craft, mesh, solve.with_(free_surface="wave", wave_table=str(missing)))
    monkeypatch.setattr(wave_table, "DEFAULT_FILE", missing)
    with pytest.raises(hs.MissingWaveTable, match="make_wave_table.py --grid full"):
        hs.build(craft, mesh, solve.with_(free_surface="wave"))


def test_wave_identity_takes_the_table_key_not_the_path(tmp_path):
    _, _, _, solve = _wing(4)
    copy = tmp_path / "copy.npz"
    copy.write_bytes(COARSE_TABLE.read_bytes())
    wave = solve.with_(free_surface="wave")
    by_path = solve.with_(free_surface="wave", wave_table=str(copy))
    assert by_path.flow_id == wave.flow_id                    # same table, another path
    assert wave.flow_id != solve.with_(free_surface="image").flow_id
    # Another key (the same file with another key entry) gives another flow id.
    with np.load(COARSE_TABLE, allow_pickle=False) as data:
        entries = {name: data[name] for name in data.files}
    entries["key"] = np.array("0" * 64)
    other = tmp_path / "other.npz"
    with other.open("wb") as handle:
        np.savez(handle, **entries)
    assert solve.with_(free_surface="wave", wave_table=str(other)).flow_id != wave.flow_id


def test_a_solve_whose_id_has_another_table_key_is_refused(tmp_path, monkeypatch):
    # The flow id keeps the key of its first ask. A solve whose id was made with no table, or
    # with another table at its path, does not build: its results would carry a wrong id.
    craft, mesh, _, solve = _wing(4)
    monkeypatch.setattr(wave_table, "DEFAULT_FILE", tmp_path / "not_built_yet.npz")
    early = solve.with_(free_surface="wave")
    assert early.flow_id and early.wave_table_key.startswith("no table at")
    monkeypatch.setattr(wave_table, "DEFAULT_FILE", COARSE_TABLE)
    with pytest.raises(InvalidDefinition, match="make the solve again"):
        hs.build(craft, mesh, early)
    hs.build(craft, mesh, early.with_())                      # a new solve reads the table
    path = tmp_path / "table.npz"
    with np.load(COARSE_TABLE, allow_pickle=False) as data:
        entries = {name: data[name] for name in data.files}
    entries["key"] = np.array("0" * 64)
    with path.open("wb") as handle:
        np.savez(handle, **entries)
    changed = solve.with_(free_surface="wave", wave_table=str(path))
    assert changed.flow_id
    path.write_bytes(COARSE_TABLE.read_bytes())               # the table is built again
    with pytest.raises(InvalidDefinition, match="wave table key"):
        hs.build(craft, mesh, changed)


def test_flow_settings_with_wave_need_the_table():
    # A FlowSettings with "wave" and no wave table is refused (the wave part needs it).
    with pytest.raises(InvalidDefinition, match="wave"):
        FlowSettings(dt_s=0.005, te_fraction=0.25, wake_length_m=1.0, density_kgm3=1025.0,
                     wake_core=0.0, free_wake_m=None, free_surface="wave")


def test_build_sets_the_low_speed_from_the_extents():
    # Plan ruling P4: with wave_min_speed_ms None the build takes the lowest speed at which the
    # pairs of the craft at rest stay in the table (`waves.min_speed_of`); a number overrides.
    craft, mesh, lay, solve = _wing(4)
    table = wave_table.load(COARSE_TABLE)
    low = waves.min_speed_of(lay, table.grid)
    for given, want in ((None, low), (4.5, 4.5)):
        sim = hs.build(craft, mesh, solve.with_(free_surface="wave", wave_min_speed_ms=given))
        engine = sim._engine  # pyright: ignore[reportPrivateUsage]
        assert isinstance(engine, ReferenceEngine)
        setup = engine._settings.wave  # pyright: ignore[reportPrivateUsage]
        assert setup is not None and setup.min_speed_ms == want
    assert 1.0 < low < 4.0
