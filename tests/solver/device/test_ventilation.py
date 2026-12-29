# tests/solver/device/test_ventilation.py
"""The ventilated strips on the device against the reference step (ventilation design, check 8),
and a step with no air after a ventilated one. The MiniPOC of `test_wave_twin`."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
from numpy.typing import NDArray

from hydrosandbox.sea import Sea, SeaFrame
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver import ventilation
from hydrosandbox.solver.device.compare import RUN_BAND
from hydrosandbox.solver.device.step import DeviceStepOutput
from hydrosandbox.solver.lift_tables import read_factors
from hydrosandbox.solver.sea_step import fit_points, sea_steps
from hydrosandbox.solver.surface import depth, pose_of
from hydrosandbox.solver.ventilation import AirInput, strip_faces

from .cases import craft
from .test_wave_twin import SPEED_MS, _engine, _errors, _nu, _pose, _reference

STEPS = 6
CL_BAND = 2e-4
"""The band of a lift coefficient: `cl` from the fp32 circulation of an iterative solve."""


def _air(amounts: tuple[float, ...]) -> AirInput:
    """The air `amounts` on the strips of each part, in the order of the parts."""
    vessel, _, lay, _ = craft("minipoc")
    air = np.zeros(len(lay.strip_part))
    for part, amount in enumerate(amounts):
        air[lay.strip_part == part] = amount
    return AirInput(air, strip_faces(vessel, lay))


def _convex(air: AirInput, thick: tuple[int, ...], thin: tuple[int, ...]) -> AirInput:
    """`air` with a face angle of -1 rad on the strips of the parts `thick` and `thin`, so the load
    of the full cavity is below 0 there. `thick` is True on the first and False on the second."""
    _, _, lay, _ = craft("minipoc")
    up, down = np.isin(lay.strip_part, thick), np.isin(lay.strip_part, thin)
    faces = air.faces
    return AirInput(air.air, replace(
        faces, lower_rad=np.where(up | down, -1.0, faces.lower_rad),
        upper_rad=np.where(up | down, -1.0, faces.upper_rad), thick=(faces.thick | up) & ~down))


def _strips(found: NDArray[np.float64], expected: NDArray[np.float64]) -> float:
    return float(np.abs(found - expected).max())


@pytest.mark.gpu
@pytest.mark.parametrize("lift", ["factors", "coupled"])
def test_twin_of_a_ventilated_march(gpu, lift, monkeypatch):
    """Full air, a part of the change and air on the lower side, then steps with no air: the
    loads within `RUN_BAND`, the margin and the corrections within their bands.

    All strips of the MiniPOC are thick. Parts 0, 1 (air on each side) and parts 4, 5, made not
    thick, have a cavity load below 0: with full air the wet strips of the first stop at 0 and
    those of the second go below 0."""
    thick_parts, thin_parts = (0, 1), (4, 5)
    last: list[NDArray[np.float64]] = []
    law = ventilation.ventilated_cl

    def counted(cl_wet, alpha_e, flap_rad, sigma, air, faces):
        cl, margin = law(cl_wet, alpha_e, flap_rad, sigma, air, faces)
        last[:] = [np.sign(air) * cl_wet, np.sign(air) * cl]
        return cl, margin

    monkeypatch.setattr(ventilation, "ventilated_cl", counted)
    device = _engine(lift=lift)
    engine = _reference(lift=lift)
    mine, his = engine.new_state(), device.new_state()
    lay = craft("minipoc")[2]
    parts = len(lay.part_names)
    amounts = tuple((1.0, -1.0, 0.4, 0.0)[k % 4] for k in range(parts))
    pose = _pose()
    for k in range(STEPS):
        air = _air(amounts) if k < STEPS - 2 else _air((0.0,) * parts) if k == STEPS - 2 else None
        if air is not None:
            air = _convex(air, thick_parts, thin_parts)
        nu = _nu(sway_ms=0.5)
        expected = engine.finish(engine.start(mine, nu, {}, Calm(pose), air=air))
        found = device.finish(device.start(his, nu, {}, pose=pose, air=air))
        assert isinstance(found, DeviceStepOutput) and expected.part_wrench is not None
        force, moment = _errors(found.part_wrench, expected.part_wrench)
        print(f"{lift} step {k}: force {force:.1e}, moment {moment:.1e}")
        assert max(force, moment) <= RUN_BAND
        if air is not None and k < STEPS - 2:
            assert expected.strip_wet is not None
            toward_wet, toward = last
            full = (np.abs(air.air) == 1.0) & (expected.strip_wet > 0.0)
            stops = full & np.isin(lay.strip_part, thick_parts) & (toward_wet > 0.0)
            below = full & np.isin(lay.strip_part, thin_parts)
            assert stops.any() and below.any()
            assert not toward[stops].any() and (toward[below] < 0.0).all()
        if air is None:
            assert found.air_margin is None and expected.air_margin is None
            continue
        assert found.lift_incidence is not None and expected.lift_incidence is not None
        assert found.air_margin is not None and expected.air_margin is not None
        assert _strips(found.air_margin, expected.air_margin) <= CL_BAND
        assert _strips(found.lift_incidence, expected.lift_incidence) <= CL_BAND
        if lift == "factors" and k == STEPS - 2:
            assert not found.lift_incidence.any() and not expected.lift_incidence.any()


@pytest.mark.gpu
@pytest.mark.parametrize("lift", ["factors", "coupled"])
def test_twin_when_ventilated_strips_are_dry_and_then_wet_again(gpu, lift):
    """Full air; the boat goes up, so each strip is dry; one step with air 0, then none; the
    boat goes down with no air; then air on the first part. A strip that is dry in a step with an
    `AirInput` has the correction 0 after it, in the two engines."""
    device, engine = _engine(lift=lift), _reference(lift=lift)
    mine, his = engine.new_state(), device.new_state()
    parts = len(craft("minipoc")[2].part_names)
    full, none = _air((1.0,) * parts), _air((0.0,) * parts)
    first = _air((1.0,) + (0.0,) * (parts - 1))
    march = [(full, 0.15)] * 4 + [(full, 0.9), (none, 0.9), (None, 0.9), (None, 0.15),
                                  (None, 0.15)] + [(first, 0.15)] * 3
    nu = _nu(sway_ms=0.5)
    for k, (air, above_m) in enumerate(march):
        pose = _pose(above_m)
        expected = engine.finish(engine.start(mine, nu, {}, Calm(pose), air=air))
        found = device.finish(device.start(his, nu, {}, pose=pose, air=air))
        assert isinstance(found, DeviceStepOutput) and expected.part_wrench is not None
        assert expected.strip_wet is not None and expected.lift_incidence is not None
        dry = expected.strip_wet == 0.0
        if above_m == 0.9:
            assert dry.all() and not found.part_wrench.any()
        else:
            force, moment = _errors(found.part_wrench, expected.part_wrench)
            print(f"{lift} step {k}: force {force:.1e}, moment {moment:.1e}")
            assert max(force, moment) <= RUN_BAND, k
        if air is not None:
            assert found.lift_incidence is not None
            assert not expected.lift_incidence[dry].any() and not found.lift_incidence[dry].any()


@pytest.mark.gpu
@pytest.mark.parametrize("lift", ["factors", "coupled"])
def test_twin_of_a_ventilated_march_in_a_sea(gpu, lift):
    """The sea graph, with joints and flaps that move and strips that are partly wet."""
    device, engine = _engine(lift=lift), _reference(lift=lift)
    mine, his = engine.new_state(), device.new_state()
    _, mesh, lay, _ = craft("minipoc")
    angles = {**dict.fromkeys(lay.flap_signals, 0.1), **dict.fromkeys(lay.joint_signals, 0.05)}
    air = _air(tuple((1.0, -1.0, 0.4, 0.0)[k % 4] for k in range(len(lay.part_names))))
    sea = Sea.jonswap(significant_height_m=0.2, peak_period_s=3.0, from_deg=60.0, seed=1)
    points, weights = fit_points(lay)
    corners = lay.geometry({}).corners
    height_m = float(np.min(depth(pose_of(0.0, 0.0, 0.0), corners))) + 0.15
    nu = _nu(sway_ms=0.5)
    partly = 0
    for k in range(STEPS):
        time_s = k * mesh.solve.dt_s
        frame = SeaFrame(np.array([SPEED_MS * time_s, 0.0, -height_m]), np.eye(3), time_s)
        water = sea_steps(sea, (frame,), points, weights, "plane")[0]
        moved = {signal: angle * (1.0 + 0.1 * k) for signal, angle in angles.items()}
        expected = engine.finish(engine.start(mine, nu, moved, water, air=air))
        found = device.finish(device.start(his, nu, moved, pose=water.plane, sea=water, air=air))
        assert isinstance(found, DeviceStepOutput) and expected.part_wrench is not None
        force, moment = _errors(found.part_wrench, expected.part_wrench)
        print(f"{lift} step {k}: force {force:.1e}, moment {moment:.1e}")
        assert max(force, moment) <= RUN_BAND, k
        assert found.air_margin is not None and expected.air_margin is not None
        assert _strips(found.air_margin, expected.air_margin) <= CL_BAND
        assert expected.strip_wet is not None
        partly += int(np.sum((expected.strip_wet > 0.0) & (expected.strip_wet < 1.0)))
    assert partly > 0


@pytest.mark.gpu
def test_air_needs_a_lift_record(gpu):
    device = _engine()
    with pytest.raises(ValueError, match="lift"):
        device.start(device.new_state(), _nu(), {}, pose=_pose(), air=_air((1.0,)))


@pytest.mark.gpu
@pytest.mark.parametrize("lift", ["factors", "coupled"])
def test_twin_of_strips_that_keep_a_part_of_the_wet_lift(gpu, lift):
    """`AirInput.keep`: the two engines agree, a strip gets its part of the wet lift, `keep` is not
    read on a strip with air, and a last step with `keep` 1 puts the corrections back to 0."""
    device, engine = _engine(lift=lift), _reference(lift=lift)
    mine, his = engine.new_state(), device.new_state()
    lay = craft("minipoc")[2]
    parts = len(lay.part_names)
    air = _air((1.0,) + (0.0,) * (parts - 1))
    keep = np.where(lay.strip_part % 2 == 0, 0.6, 1.0)
    pose, nu = _pose(), _nu(sway_ms=0.5)
    held = replace(air, keep=keep)
    last = expected = None
    for given in (*[held] * STEPS, _air((0.0,) * parts), None):
        expected = engine.finish(engine.start(mine, nu, {}, Calm(pose), air=given))
        found = device.finish(device.start(his, nu, {}, pose=pose, air=given))
        assert isinstance(found, DeviceStepOutput) and expected.part_wrench is not None
        assert max(_errors(found.part_wrench, expected.part_wrench)) <= RUN_BAND
        if given is None:
            continue
        assert found.lift_incidence is not None and expected.lift_incidence is not None
        assert _strips(found.lift_incidence, expected.lift_incidence) <= CL_BAND
        if given is held:
            last = expected
    if lift == "factors":
        assert expected is not None and last is not None and last.strip_wet is not None
        assert expected.lift_incidence is not None and not expected.lift_incidence.any()
        # The wet lift of the line: the lattice lift with no correction at the same incidence.
        assert last.drag is not None and last.lift_incidence is not None
        record = engine._settings.lift
        assert record is not None
        factors = read_factors(record, last.drag.strip_speed_ms,
                               lay.strip_chord_m)
        wet = last.drag.strip_cl - 2.0 * np.pi * factors.f_s * last.lift_incidence
        at = (keep < 1.0) & (air.air == 0.0) & (last.strip_wet > 0.0)
        assert at.sum() > 5
        assert np.abs(last.drag.strip_cl - keep * wet)[at].max() <= 0.02 * np.abs(wet[at]).max()
