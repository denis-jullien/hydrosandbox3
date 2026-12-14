import dataclasses
import importlib
import math
from typing import NamedTuple

import numpy as np
import pytest
from helpers import small_reference_boat, tee
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.mesh.solve import WAKE_CORE
from hydrosandbox.sim.simulator import default_wake_length_m
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.junction import JunctionWake
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    cut_fraction,
    cut_last_row,
    step,
    wake_advance,
)
from hydrosandbox.solver.reference.wake import StepWake

step_module = importlib.import_module("hydrosandbox.solver.reference.step")

RINGS = np.zeros((6, 4, 3))


def _junction(triangles):
    ints = np.zeros(triangles, dtype=np.int64)
    return JunctionWake(lead=np.zeros((3, 2, 3)), patch_corners=np.zeros((triangles, 4, 3)),
                        patch_strip=ints, patch_edge=ints + 1, seg_index=ints[:0],
                        seg_strip=ints[:0], seg_weight=np.zeros(0))


def test_a_plain_wake_has_no_core_and_no_patch():
    wake = StepWake(RINGS)
    assert wake.core_m is None and wake.part is None and wake.junction is None
    assert not wake.patched
    assert not wake.corners.flags.writeable


def test_the_arrays_are_copies():
    rings = RINGS.copy()
    wake = StepWake(rings)
    rings[0, 0, 0] = 1.0
    assert wake.corners[0, 0, 0] == 0.0


@pytest.mark.parametrize(("kwargs", "field"), [
    ({"corners": np.zeros((6, 3, 3))}, "corners"),
    ({"corners": RINGS, "core_m": np.zeros((6, 4))}, "part"),
    ({"corners": RINGS, "part": np.zeros(6, dtype=np.int64)}, "core_m"),
    ({"corners": RINGS, "core_m": np.zeros((5, 4)), "part": np.zeros(6, dtype=np.int64)}, "core_m"),
    ({"corners": RINGS, "core_m": np.zeros((6, 4)), "part": np.zeros(5, dtype=np.int64)}, "part"),
    ({"corners": RINGS, "patch_core_m": np.zeros((2, 4)),
      "patch_part": np.zeros(2, dtype=np.int64)}, "junction"),
])
def test_a_wake_of_wrong_arrays_is_refused(kwargs, field):
    with pytest.raises(InvalidGeometry) as error:
        StepWake(**kwargs)
    assert error.value.data["field"] == field


def test_a_patch_with_a_wake_core_and_no_patch_core_is_refused():
    with pytest.raises(InvalidGeometry, match="patch_core_m") as error:
        StepWake(RINGS, core_m=np.zeros((6, 4)), part=np.zeros(6, dtype=np.int64),
                 junction=_junction(2))
    assert error.value.data["field"] == "patch_core_m"


def test_patch_radii_need_their_parts_and_the_count_of_triangles():
    core = {"core_m": np.zeros((6, 4)), "part": np.zeros(6, dtype=np.int64)}
    with pytest.raises(InvalidGeometry) as error:
        StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((2, 4)))
    assert error.value.data["field"] == "patch_part"
    with pytest.raises(InvalidGeometry) as error:
        StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((3, 4)),
                 patch_part=np.zeros(3, dtype=np.int64))
    assert error.value.data["field"] == "patch_core_m"


def test_the_legal_cases():
    core = {"core_m": np.zeros((6, 4)), "part": np.zeros(6, dtype=np.int64)}
    assert not StepWake(RINGS, **core, junction=_junction(0)).patched
    assert StepWake(RINGS, junction=_junction(2)).patched
    assert StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((2, 4)),
                    patch_part=np.zeros(2, dtype=np.int64)).patched


# The exact cut of the last live row (design 19.33).

NU_SIX = np.array([6.0, 0.0, 0.2, 0.0, 0.0, 0.0])


def _settings(lay, wake_length_m, free_wake_m=None):
    model = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    return FlowSettings(dt_s=0.005, te_fraction=model.te_fraction, wake_length_m=wake_length_m,
                        density_kgm3=1025.0, wake_core=model.wake_core, free_wake_m=free_wake_m)


class _Cut(NamedTuple):
    """One step: the state rows before it, the rows that the cut got and gave, `t`."""

    out: StepOutput
    rows_before: NDArray[np.float64]
    uncut: NDArray[np.float64]
    cut: NDArray[np.float64]
    fraction: float


def _march_cut(monkeypatch, lay, settings, steps, nu=NU_SIX):
    """`_Cut` of each of `steps` steps from a new state; the fractions come from `cut_fraction`
    as `cut_last_row` calls it."""
    seen = []
    real = step_module.cut_fraction

    def spy(last_row, te_nodes, wake_length_m):
        seen.append(real(last_row, te_nodes, wake_length_m))
        return seen[-1]

    real_cut = step_module.cut_last_row
    rows = []

    def spy_cut(wake_rows, te_nodes, wake_length_m):
        out = real_cut(wake_rows, te_nodes, wake_length_m)
        rows.append((wake_rows, out))
        return out

    state = FlowState.start(lay)
    result = []
    monkeypatch.setattr(step_module, "cut_fraction", spy)
    monkeypatch.setattr(step_module, "cut_last_row", spy_cut)
    for _ in range(steps):
        seen.clear()
        rows.clear()
        before = state.wake_rows
        out = step(lay, settings, state, StepInput(nu, {}, None))
        assert isinstance(out, StepOutput), out
        result.append(_Cut(out, before, rows[0][0], rows[0][1], seen[0] if seen else 1.0))
    return result


def _first_cut_steps(result):
    """The index of the first step with `t < 1`, and of the first step where a row goes."""
    first = next(n for n, c in enumerate(result) if c.fraction < 1.0)
    gone = next(n for n, c in enumerate(result) if n and len(c.uncut) <= len(c.rows_before))
    return first, gone


def test_the_nearest_line_of_the_last_row_ends_at_the_wake_length(monkeypatch):
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    lay = layout(vessel, hs.mesh(vessel, plan))
    length = default_wake_length_m(lay)
    settings = _settings(lay, length)
    result = _march_cut(monkeypatch, lay, settings, 112)
    first, gone = _first_cut_steps(result)
    assert first < gone                   # `t < 1` at a step with no row gone yet
    for n in (first, gone, gone + 30):
        c = result[n]
        assert 0.0 <= c.fraction <= 1.0
        te = c.out.geometry.te_nodes
        aft = c.cut[-1][:, [3, 2]]
        distance = np.linalg.norm(aft - te, axis=-1)
        if c.fraction < 1.0:
            assert np.abs(distance - length).min() < 1e-12
            assert distance.min() >= length - 1e-12
        # Each row but the last: the rows of the choice of before, from the state before.
        advanced = wake_advance(c.rows_before, NU_SIX, 0.005)
        expected = np.concatenate((c.uncut[:1], advanced))
        near = np.linalg.norm(expected[:, :, :2] - te[None], axis=-1).min(axis=(1, 2))
        kept = expected[: np.flatnonzero(near > length)[0]] if np.any(near > length) else expected
        assert len(kept) == len(c.cut)
        assert c.cut[:-1].tobytes() == kept[:-1].tobytes()
    # At the first cut no row has gone: the wake has grown by one row at each step but the first.
    assert len(result[first].cut) == first


def _cut_row(offset_x_m=0.0, strips=1):
    """A last row of strip `s`: x from -1.9 to -2.2 (plus `offset_x_m`), y from `2 s` to `2 s + 1`."""
    row = np.zeros((strips, 4, 3))
    for s in range(strips):
        x_lead, x_aft = -1.9 - offset_x_m * s, -2.2 - offset_x_m * s
        row[s] = [[x_lead, 2 * s, 0], [x_lead, 2 * s + 1, 0], [x_aft, 2 * s + 1, 0],
                  [x_aft, 2 * s, 0]]
    te = np.zeros((strips, 2, 3))
    te[:, 1, 1] = 1.0
    te[:, :, 1] += 2.0 * np.arange(strips)[:, None]
    return row, te


def test_cut_fraction_values():
    row, te = _cut_row()
    assert abs(cut_fraction(row, te, 2.0) - 1.0 / 3.0) < 1e-12
    assert cut_fraction(row, te, 2.5) == 1.0
    rows = row[None]
    assert cut_last_row(rows, te, 2.5) is rows
    assert cut_fraction(row, te, 1.9) == 0.0
    cut = cut_last_row(rows, te, 2.0)
    assert np.allclose(cut[0, :, 3, 0], -2.0, atol=1e-12) and cut[0].shape == row.shape
    assert cut[0, :, :2].tobytes() == row[:, :2].tobytes()
    # A second strip 0.1 m farther aft: the nearest line gives t.
    two, te2 = _cut_row(0.1, 2)
    assert cut_fraction(two, te2, 2.0) == pytest.approx(1.0 / 3.0, abs=1e-12)
    assert cut_fraction(two, te2, 2.05) == pytest.approx(0.5, abs=1e-12)
    assert cut_last_row(np.zeros((0, 1, 4, 3)), te, 2.0).shape == (0, 1, 4, 3)


def test_aft_nodes_with_equal_bits_have_equal_bits_after_the_cut(monkeypatch):
    vessel, mesh = tee(0.0)
    lay = layout(vessel, mesh)
    result = _march_cut(monkeypatch, lay, _settings(lay, 0.2), 14)
    c = next(c for c in result if c.fraction < 1.0)
    aft_before = c.uncut[-1][:, [3, 2]].reshape(-1, 3)
    aft_after = c.cut[-1][:, [3, 2]].reshape(-1, 3)
    part = np.repeat(lay.strip_part, 2)
    groups = {}
    for n, point in enumerate(aft_before):
        groups.setdefault(point.tobytes(), []).append(n)
    shared = [g for g in groups.values() if len(g) > 1 and len(set(part[g])) > 1]
    assert shared                                   # a pair of aft nodes on two parts
    for g in shared:
        assert len({aft_after[n].tobytes() for n in g}) == 1


def test_a_last_row_of_zero_length_gives_finite_loads():
    vessel, mesh = tee(0.0)
    lay = layout(vessel, mesh)
    state = FlowState.start(lay)
    long_settings = _settings(lay, 5.0)
    for _ in range(6):
        assert isinstance(step(lay, long_settings, state, StepInput(NU_SIX, {}, None)), StepOutput)
    assert state.moved is not None
    te = state.moved.te_nodes
    last = wake_advance(state.wake_rows, NU_SIX, 0.005)[-1]
    length = float(np.linalg.norm(last[:, [0, 1]] - te, axis=-1).min())
    out = step(lay, _settings(lay, length), state, StepInput(NU_SIX, {}, None))
    assert isinstance(out, StepOutput), out
    assert np.all(np.isfinite(out.loads.part_wrench)) and np.all(np.isfinite(out.gamma))
    assert not out.health_lines
    rows = state.wake_rows
    distance = np.linalg.norm(rows[-1][:, [3, 2]] - te, axis=-1)
    # t is 0 within the round-off of the last bit: the aft nodes are at the leading nodes.
    assert np.abs(rows[-1][:, [3, 2]] - rows[-1][:, [0, 1]]).max() < 1e-12
    assert distance.min() == pytest.approx(length, abs=1e-12)


@pytest.mark.parametrize("wake_length_m, rows", [(1e-6, 0), (0.02, 1)])
def test_a_wake_shorter_than_one_row_keeps_its_row_count(wake_length_m, rows):
    _, lay = small_reference_boat()
    settings = dataclasses.replace(_settings(lay, wake_length_m), te_fraction=0.25,
                                   wake_core=WAKE_CORE)
    state = FlowState.start(lay)
    health = []
    for _ in range(6):
        out = step(lay, settings, state, StepInput(NU_SIX, {}, None))
        assert isinstance(out, StepOutput), out
        health.extend(line.text for line in out.health_lines)
    assert state.moved is not None
    assert state.wake_rows.shape[0] == rows
    text = "no wake, wake_length_m=1e-06 m is shorter than one wake row (said once for a run)"
    assert tuple(health) == ((text,) if rows == 0 else ())
    if rows:
        te = state.moved.te_nodes
        distance = np.linalg.norm(state.wake_rows[0][:, [3, 2]] - te, axis=-1)
        assert np.abs(distance - 0.02).min() < 1e-12 and distance.min() >= 0.02 - 1e-12


def test_the_cut_with_each_node_free_stays_in_range(monkeypatch):
    _, lay = small_reference_boat()
    result = _march_cut(monkeypatch, lay, _settings(lay, 0.5, math.inf), 50)
    first, _ = _first_cut_steps(result)
    assert len(result) - first >= 20
    for c in result[first:]:
        assert 0.0 <= c.fraction <= 1.0
        assert np.all(np.isfinite(c.out.loads.part_wrench))
