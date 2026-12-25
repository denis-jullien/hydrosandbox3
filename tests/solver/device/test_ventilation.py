# tests/solver/device/test_ventilation.py
"""The ventilated strips on the device against the reference step (ventilation design, check 8),
and a step with no air after a ventilated one. The MiniPOC of `test_wave_twin`."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from numpy.typing import NDArray

from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.device.compare import RUN_BAND
from hydrosandbox.solver.ventilation import AirInput, strip_faces

from .cases import craft
from .test_wave_twin import _engine, _errors, _nu, _pose, _reference

STEPS = 6
CL_BAND = 2e-4
"""The band of a lift coefficient: `cl` from the fp32 circulation of an iterative solve."""


def _air(amounts: tuple[float, ...]) -> AirInput:
    """Air on one strut (part 0 of the lifting parts with a strip above the plane, all of it) and
    on one half of a foil: the strips of each part in the order of `amounts`."""
    vessel, _, lay, _ = craft("minipoc")
    air = np.zeros(len(lay.strip_part))
    for part, amount in enumerate(amounts):
        air[lay.strip_part == part] = amount
    return AirInput(air, strip_faces(vessel, lay))


def _strips(found: NDArray[np.float64], expected: NDArray[np.float64]) -> float:
    return float(np.abs(found - expected).max())


@pytest.mark.gpu
@pytest.mark.parametrize("lift", ["factors", "coupled"])
def test_twin_of_a_ventilated_march(gpu, lift):
    """Full air, a part of the change and air on the lower side, then steps with no air: the
    loads within `RUN_BAND`, the wet load, the margin and the corrections within their bands."""
    device = _engine(lift=lift)
    engine = _reference(lift=lift)
    mine, his = engine.new_state(), device.new_state()
    parts = len(craft("minipoc")[2].part_names)
    amounts = tuple((1.0, -1.0, 0.4, 0.0)[k % 4] for k in range(parts))
    pose = _pose()
    for k in range(STEPS):
        air = _air(amounts) if k < STEPS - 2 else _air((0.0,) * parts) if k == STEPS - 2 else None
        nu = _nu(sway_ms=0.5)
        expected = engine.finish(engine.start(mine, nu, {}, Calm(pose), air=air))
        found = device.finish(device.start(his, nu, {}, pose=pose, air=air))
        assert expected.part_wrench is not None
        force, moment = _errors(found.part_wrench, expected.part_wrench)
        print(f"{lift} step {k}: force {force:.1e}, moment {moment:.1e}")
        assert max(force, moment) <= RUN_BAND
        if air is None:
            assert found.wet_cl is None and expected.wet_cl is None
            continue
        assert found.lift_incidence is not None and expected.lift_incidence is not None
        assert _strips(found.wet_cl, expected.wet_cl) <= CL_BAND
        assert _strips(found.air_margin, expected.air_margin) <= CL_BAND
        assert _strips(found.lift_incidence, expected.lift_incidence) <= CL_BAND
        if lift == "factors" and k == STEPS - 2:
            assert not found.lift_incidence.any() and not expected.lift_incidence.any()


@pytest.mark.gpu
def test_air_needs_a_lift_record(gpu):
    device = _engine()
    with pytest.raises(ValueError, match="lift"):
        device.start(device.new_state(), _nu(), {}, pose=_pose(), air=_air((1.0,)))
    record = dataclasses.replace(_air((1.0,)))
    assert record.air.any()
