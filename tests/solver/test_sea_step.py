"""The sea in the reference step (sea plan B, task 3): `solver.sea_step` and the sea in
`reference.step` and `reference.march`."""

import dataclasses
import importlib

import numpy as np
import pytest
from helpers import AF, BODY_PART, small_reference_boat
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.sea.frame import SeaFrame, calm_plane, fit_plane, velocity_body
from hydrosandbox.solver.drag_tables import StripDrag, strip_tables
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.lift_tables import strip_lift
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    step,
    wake_advance,
)
from hydrosandbox.solver.sea_step import (
    FIT_POINTS,
    SeaStep,
    fit_points,
    sea_steps,
    water_velocity,
)
from hydrosandbox.solver.surface import Pose, depth

step_module = importlib.import_module("hydrosandbox.solver.reference.step")

SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=4, directions=4), seed=3)
NU = np.array([6.0, 0.3, 0.2, 0.0, 0.0, 0.0])
DT = 0.005
CALM = Pose(0.4, np.array([0.0, 0.0, 1.0]))          # the body origin 0.4 m below calm water


def _lay():
    return small_reference_boat()[1]


def _settings(lay, **fields):
    # the settings of `_settings(lay, 3.0)` of tests/solver/test_step_wake.py
    model = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    base = FlowSettings(dt_s=0.005, te_fraction=model.te_fraction, wake_length_m=3.0,
                        density_kgm3=1025.0, wake_core=model.wake_core, free_wake_m=None)
    return dataclasses.replace(base, **fields)


def _sea_step(n, sea=SEA, plane=CALM):
    place = np.array([NU[0] * n * DT, NU[1] * n * DT, plane.z0_m])
    return SeaStep(sea, SeaFrame(place, np.eye(3), n * DT), plane)


def test_water_velocity_uses_the_depth_below_the_plane_and_keeps_the_shape():
    step_3 = _sea_step(3)
    points = np.random.Generator(np.random.PCG64(1)).uniform(-1.0, 1.0, (5, 4, 3))
    flat = points.reshape(-1, 3)
    want = velocity_body(SEA, step_3.frame, flat, np.maximum(depth(CALM, flat), 0.0))
    assert water_velocity(step_3, points).shape == (5, 4, 3)
    assert np.array_equal(water_velocity(step_3, points), want.reshape(5, 4, 3))
    deep = SeaStep(SEA, step_3.frame, Pose(3.0, CALM.down))
    assert np.max(np.abs(water_velocity(deep, flat))) < np.max(np.abs(want))


def test_with_the_wake_seam_off_the_sea_is_a_gust_of_the_water_velocity():
    lay = _lay()
    settings = _settings(lay, sea_moves_wake=False)
    one, two = FlowState.start(lay), FlowState.start(lay)
    for n in range(4):
        sea = _sea_step(n)
        with_sea = step(lay, settings, one, StepInput(NU, {}, None, None, sea))
        with_gust = step(lay, settings, two, StepInput(
            NU, {}, lambda points, time_s, sea=sea: water_velocity(sea, points)))
        assert isinstance(with_sea, StepOutput) and isinstance(with_gust, StepOutput)
        assert np.allclose(with_sea.loads.part_wrench, with_gust.loads.part_wrench,
                           rtol=1e-12, atol=1e-12)
        assert np.allclose(with_sea.gamma, with_gust.gamma, rtol=1e-12, atol=1e-14)
        assert np.array_equal(one.wake_rows, two.wake_rows)
    calm = FlowState.start(lay)
    no_sea = step(lay, settings, calm, StepInput(NU, {}, None))
    first = step(lay, settings, FlowState.start(lay), StepInput(NU, {}, None, None, _sea_step(0)))
    assert isinstance(no_sea, StepOutput) and isinstance(first, StepOutput)
    assert not np.allclose(first.loads.part_wrench, no_sea.loads.part_wrench, rtol=1e-6)


def test_a_sea_of_zero_height_gives_the_step_with_no_sea():
    lay = _lay()
    settings = _settings(lay)
    one, two = FlowState.start(lay), FlowState.start(lay)
    for n in range(3):
        still = step(lay, settings, one,
                     StepInput(NU, {}, None, None, _sea_step(n, SEA.scaled(0.0))))
        none = step(lay, settings, two, StepInput(NU, {}, None))
        assert isinstance(still, StepOutput) and isinstance(none, StepOutput)
        assert np.array_equal(still.loads.part_wrench, none.loads.part_wrench)
        assert np.array_equal(one.wake_rows, two.wake_rows)


def test_wake_advance_adds_the_water_velocity():
    corners = np.random.Generator(np.random.PCG64(2)).uniform(-2.0, 0.5, (3, 6, 4, 3))
    sea = _sea_step(5)
    assert np.array_equal(wake_advance(corners, NU, DT, None), wake_advance(corners, NU, DT))
    want = wake_advance(corners, NU, DT) + DT * water_velocity(sea, corners)
    assert np.allclose(wake_advance(corners, NU, DT, sea), want, rtol=0.0, atol=1e-15)


@pytest.mark.parametrize("moves, sea_on", [(True, True), (False, True), (True, False)])
def test_the_step_gives_the_sea_to_each_wake_move_when_the_seam_is_on(monkeypatch, moves, sea_on):
    lay = _lay()
    settings = _settings(lay, sea_moves_wake=moves)
    seen = []
    real = step_module.wake_advance

    def spy(wake_corners, nu, dt_s, sea=None):
        seen.append(sea)
        return real(wake_corners, nu, dt_s, sea)

    monkeypatch.setattr(step_module, "wake_advance", spy)
    state = FlowState.start(lay)
    for n in range(3):
        seen.clear()
        sea = _sea_step(n) if sea_on else None
        assert isinstance(step(lay, settings, state, StepInput(NU, {}, None, None, sea)),
                          StepOutput)
        want = sea if (moves and sea_on) else None
        assert all(item is want for item in seen)
    assert len(seen) == 2          # the rows of the state and the start corners of the last step


def test_with_no_free_surface_the_decay_uses_the_plane_of_the_sea():
    lay = _lay()
    settings = _settings(lay)
    shallow = step(lay, settings, FlowState.start(lay),
                   StepInput(NU, {}, None, None, _sea_step(0)))
    deep = step(lay, settings, FlowState.start(lay),
                StepInput(NU, {}, None, None, _sea_step(0, plane=Pose(3.0, CALM.down))))
    assert isinstance(shallow, StepOutput) and isinstance(deep, StepOutput)
    assert not np.allclose(shallow.loads.part_wrench, deep.loads.part_wrench, rtol=1e-3)


def test_the_time_of_the_sea_is_the_time_of_the_frame():
    lay = _lay()
    settings = _settings(lay, sea_moves_wake=False)
    late = SeaStep(SEA, SeaFrame(np.array([0.0, 0.0, 0.4]), np.eye(3), 7.0), CALM)
    with_sea = step(lay, settings, FlowState.start(lay), StepInput(NU, {}, None, None, late))
    with_gust = step(lay, settings, FlowState.start(lay), StepInput(
        NU, {}, lambda points, time_s: water_velocity(late, points)))
    assert isinstance(with_sea, StepOutput) and isinstance(with_gust, StepOutput)
    assert np.allclose(with_sea.loads.part_wrench, with_gust.loads.part_wrench, rtol=1e-12,
                       atol=1e-12)


def test_a_gust_and_a_sea_in_one_step_is_a_fault_of_the_code():
    lay = _lay()
    with pytest.raises(ValueError, match="gust.*sea"):
        step(lay, _settings(lay), FlowState.start(lay),
             StepInput(NU, {}, lambda points, time_s: np.zeros_like(points), None, _sea_step(0)))


@pytest.mark.parametrize("pose", [Pose(CALM.z0_m + 1e-3, CALM.down),
                                  Pose(CALM.z0_m, np.array([0.0, 0.6, 0.8]))])
@pytest.mark.parametrize("free_surface", ["none", "image"])
def test_a_pose_that_is_not_the_plane_of_the_sea_is_a_fault_of_the_code(pose, free_surface):
    # Ruling R29 of plan B: the image at one plane and the decay depth of the sea from another
    # is a wrong step with no line. Also with no free surface, where the pose is not read.
    lay = _lay()
    settings, state = _settings(lay, free_surface=free_surface), FlowState.start(lay)
    with pytest.raises(ValueError, match="not the same plane"):
        step(lay, settings, state, StepInput(NU, {}, None, pose, _sea_step(0)))
    assert state.steps_done == 0
    # A pose with the values of the plane (another object) is that plane.
    same = Pose(CALM.z0_m, CALM.down.copy())
    out = step(lay, settings, state, StepInput(NU, {}, None, same, _sea_step(0)))
    assert isinstance(out, StepOutput) and state.steps_done == 1


def test_the_fit_points():
    # The cases of the GPU engine import warp at the top: import them here only.
    from solver.device.cases import craft

    lay = _lay()                                    # 28 strips: each strip is a fit point
    points, weights = fit_points(lay)
    assert np.array_equal(points, lay.strip_point)
    assert np.array_equal(weights, lay.strip_chord_m * lay.strip_width_m)
    # a layout with more than 48 strips: `cases.craft("minipoc")[2]` of tests/solver/device/cases.py
    big = craft("minipoc")[2]
    points, weights = fit_points(big)
    keep = np.unique(np.round(np.linspace(0, len(big.strip_point) - 1, FIT_POINTS)).astype(int))
    assert len(points) == len(keep) <= FIT_POINTS
    assert np.array_equal(points, big.strip_point[keep])
    assert np.array_equal(weights, (big.strip_chord_m * big.strip_width_m)[keep])


@pytest.mark.parametrize("surface", ["plane", "calm"])
def test_sea_steps(surface):
    points, weights = fit_points(_lay())
    frames = [_sea_step(n).frame for n in range(3)]
    steps = sea_steps(SEA, frames, points, weights, surface)
    assert len(steps) == 3
    make = fit_plane if surface == "plane" else calm_plane
    args = (points, weights) if surface == "plane" else (points,)
    for item, frame in zip(steps, frames):
        want = make(SEA, frame, *args)
        assert item.sea is SEA and item.frame is frame
        assert item.plane.z0_m == want.z0_m and np.array_equal(item.plane.down, want.down)
        assert item.fit is not None
        assert item.fit.miss_m == want.miss_m


def test_the_march_gives_each_step_its_sea():
    lay = _lay()
    settings = _settings(lay)
    points, weights = fit_points(lay)
    seas = sea_steps(SEA, [_sea_step(n).frame for n in range(4)], points, weights, "calm")
    nu = np.tile(NU, (4, 1))
    out = march(lay, MarchInput(nu, ({},) * 4, None, None, seas), settings)
    assert len(out.part_wrench) == 4
    state = FlowState.start(lay)
    for n in range(4):
        one = step(lay, settings, state, StepInput(NU, {}, None, None, seas[n]))
        assert isinstance(one, StepOutput)
        assert np.array_equal(out.part_wrench[n], one.loads.part_wrench)


def test_a_march_with_one_sea_step_less_than_its_steps_is_refused():
    lay = _lay()
    nu = np.tile(NU, (3, 1))
    with pytest.raises(hs.InvalidDefinition) as caught:
        march(lay, MarchInput(nu, ({},) * 3, None, None, (_sea_step(0), _sea_step(1))),
              _settings(lay))
    assert caught.value.data["owner"] == "march" and caught.value.data["field"] == "seas"
    assert "test_sea_step.py" in caught.value.message


def _plate_with_tables():
    """The flat plate of tests/solver/test_section_drag.py (NACA 0012, span 1 m, chord 0.1 m,
    4 x 10 rings) with the formula table of `table_fixture`: `(layout, tables, lift)` (lift
    "factors", part A)."""
    chord_m = 0.1
    foil = hs.Foil("plate", sections=(hs.Section((0.25 * chord_m, -0.5, 0.0), chord_m, AF),
                                      hs.Section((0.25 * chord_m, 0.5, 0.0), chord_m, AF)))
    vessel = hs.Craft("plate", [foil], body=BODY_PART)
    aspect = (1.0 / 10) / (chord_m / 4) * (1.0 + 1e-9)
    part_plan = hs.PartMesh(chordwise=4, max_ring_aspect=aspect, tip_inset=0.0, least_strips=1)
    solve = hs.Solve(dt_s=DT, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     parts={"plate": part_plan}, tables=(make_table(hinge=None),),
                     free_surface="none")
    lay = layout(vessel, hs.mesh_unchecked(vessel, solve))
    tables, _ = strip_tables(vessel, lay, solve)
    lift, _ = strip_lift(vessel, lay, solve, tables)
    assert lift is not None
    return lay, tables, lift


def test_with_tables_the_sea_in_the_strip_onset_is_a_gust_of_the_water_velocity():
    # The onset of the strips (step.py, `strip_onset`) is read only with tables: the section
    # drag and the factors of part A. The same bands as the case with no tables.
    lay, tables, lift = _plate_with_tables()
    settings = _settings(lay, sea_moves_wake=False, tables=tables, lift=lift)
    one, two = FlowState.start(lay), FlowState.start(lay)
    for n in range(4):
        sea = _sea_step(n)
        with_sea = step(lay, settings, one, StepInput(NU, {}, None, None, sea))
        with_gust = step(lay, settings, two, StepInput(
            NU, {}, lambda points, time_s, sea=sea: water_velocity(sea, points)))
        assert isinstance(with_sea, StepOutput) and isinstance(with_gust, StepOutput)
        assert isinstance(with_sea.drag, StripDrag) and isinstance(with_gust.drag, StripDrag)
        assert np.allclose(with_sea.loads.part_wrench, with_gust.loads.part_wrench,
                           rtol=1e-12, atol=1e-12)
        assert np.allclose(with_sea.drag.part_wrench, with_gust.drag.part_wrench,
                           rtol=1e-12, atol=1e-12)
        assert np.allclose(with_sea.gamma, with_gust.gamma, rtol=1e-12, atol=1e-14)
        assert np.array_equal(one.wake_rows, two.wake_rows)
    no_sea = step(lay, settings, FlowState.start(lay), StepInput(NU, {}, None))
    first = step(lay, settings, FlowState.start(lay), StepInput(NU, {}, None, None, _sea_step(0)))
    assert isinstance(no_sea, StepOutput) and isinstance(first, StepOutput)
    assert isinstance(no_sea.drag, StripDrag) and isinstance(first.drag, StripDrag)
    assert not np.allclose(first.drag.part_wrench, no_sea.drag.part_wrench, rtol=1e-6)


def test_sea_steps_with_a_surface_that_is_not_plane_or_calm_is_a_fault_of_the_code():
    points, weights = fit_points(_lay())
    with pytest.raises(ValueError, match="sea_surface='wave'"):
        sea_steps(SEA, [_sea_step(0).frame], points, weights, "wave")


@pytest.mark.parametrize("scale", [0.0, np.nan])
def test_sea_steps_with_weights_that_sum_to_no_value_above_zero_is_a_fault_of_the_code(scale):
    # `fit_plane` divides by the sum of the weights: a sum of 0 gives a NaN plane.
    points, weights = fit_points(_lay())
    with pytest.raises(ValueError, match="sum of the weights of the fit"):
        sea_steps(SEA, [_sea_step(0).frame], points, weights * scale, "plane")
    # "calm" does not read the weights
    assert len(sea_steps(SEA, [_sea_step(0).frame], points, weights * scale, "calm")) == 1


@pytest.mark.parametrize("bad", [1, 0.0, "yes", None, np.bool_(True)])
def test_a_sea_moves_wake_that_is_not_a_bool_is_refused(bad):
    lay = _lay()
    with pytest.raises(hs.InvalidDefinition, match="sea_moves_wake") as caught:
        _settings(lay, sea_moves_wake=bad)
    assert caught.value.data["owner"] == "FlowSettings"
    assert caught.value.data["field"] == "sea_moves_wake"
