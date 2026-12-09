"""The wave part of the free surface on the reference engine (free-surface design 5.5; stage 5
plan task 10): `solver.reference.waves`, the wave columns of the steady matrix, the wave velocity
of the march with one step of lag, the loads with the present circulation, the build with the
table, and the refusal of `"wave"` on the Warp engine until task 11.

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
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    step,
)
from hydrosandbox.solver.surface import WAVE_ON_WARP, Pose, depth, pose_of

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
    for ring in (0, 1, 3):                                       # rings 1 and 3: trailing edge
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


@pytest.fixture(scope="module")
def wing_sims():
    craft, mesh, _, solve = _wing(4)
    return {name: hs.build(craft, mesh, solve.with_(free_surface=name))
            for name in ("image", "wave")}


def _lift(wrench) -> float:
    """The lift of a level case at `PITCH`: the force against the down vector."""
    down = pose_of(0.0, 0.0, PITCH).down
    return -float(np.asarray(wrench)[..., :3] @ down)


def test_march_settles_to_the_steady_solve(wing_sims):
    # Check W4 (spec 8): a march held at the steady case (300 steps, the march of "wave" from
    # the steady circulation, P7) settles to the steady solve with the wave part in the matrix.
    # Band: the settled difference of the image (today) plus 1e-3 of the lift. Today the march
    # and the steady solve differ by about 6e-3 with the image too (the march wake is cut at
    # 2 spans, the straight wake of a captive case is 100 spans long), so the lag alone is
    # checked as well: the wave part of the lift in the march against that in the steady solve.
    pose = {hs.flight.height: _height(CHORD_M), hs.flight.pitch: PITCH}
    case = hs.Prescribed(_level(), duration_s=299 * 0.005, pose=pose)
    steady, settled = {}, {}
    for name, sim in wing_sims.items():
        steady[name] = _lift(sim.captive(hs.Captive(_level(), pose=pose)).total_wrench_body)
        march = sim.prescribed(case)
        assert len(march.time_s) == 300
        settled[name] = _lift(march.total_wrench_body[-1])
        assert (waves.WAVE_UNSTEADY in march.health) == (name == "wave")
    scale = abs(steady["image"])
    difference = {name: abs(settled[name] - steady[name]) / scale for name in steady}
    lag = abs((settled["wave"] - settled["image"]) - (steady["wave"] - steady["image"])) / scale
    print(f"lift steady {steady}, settled {settled}, differences {difference}, lag {lag:.3e}")
    assert abs(steady["wave"] - steady["image"]) > 1e-3 * scale       # the wave part acts
    assert difference["wave"] <= difference["image"] + 1e-3
    assert lag <= 1e-3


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
    assert "step 0: " + shallow in result.health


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


def test_missing_table_stops_at_build(monkeypatch):
    craft, mesh, _, solve = _wing(4)
    missing = COARSE_TABLE.parent / "no_such_table.npz"
    with pytest.raises(wave_table.MissingWaveTable, match="make_wave_table.py"):
        hs.build(craft, mesh, solve.with_(free_surface="wave", wave_table=str(missing)))
    monkeypatch.setattr(wave_table, "DEFAULT_FILE", missing)
    with pytest.raises(wave_table.MissingWaveTable, match="make_wave_table.py --grid full"):
        hs.build(craft, mesh, solve.with_(free_surface="wave"))


def test_wave_identity_takes_the_table_key_not_the_path(tmp_path):
    _, _, _, solve = _wing(4)
    copy = tmp_path / "copy.npz"
    copy.write_bytes(COARSE_TABLE.read_bytes())
    wave = solve.with_(free_surface="wave")
    by_path = solve.with_(free_surface="wave", wave_table=str(copy))
    assert by_path.flow_id == wave.flow_id                    # same table, another path
    assert wave.flow_id != solve.with_(free_surface="image").flow_id


def test_wave_is_refused_on_warp_until_task_11():
    # Ruling F1: the old refusal of "wave" on each engine is now the refusal on Warp only.
    craft, mesh, _, solve = _wing(4)
    with pytest.raises(InvalidDefinition, match=re.escape(WAVE_ON_WARP)):
        hs.build(craft, mesh, solve.with_(free_surface="wave", engine="warp"))
    hs.build(craft, mesh, solve.with_(free_surface="wave"))   # the reference builds
    # Carry C8: a device engine with "wave" in its settings is refused too (before any device
    # work), not run as the image with no message.
    from hydrosandbox.solver.device.step import DeviceEngine

    with pytest.raises(InvalidDefinition, match=re.escape(WAVE_ON_WARP)):
        DeviceEngine(layout(craft, mesh), _wave_settings("wave"), 4.0, 6.0, None,
                     straight_wake_m=60.0)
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
