"""E-1 of the SiFly design (section 12): the reference engine against the Warp engine on the SiFly
craft file, way C, both panels at 0, +10 and -20 deg, captive at the pose of the trim of the run
file `vessels/sifly/plant.py` (6 m/s, height 0.20 m, roll 0, the pitch of the trim).

The two simulators have the solve of the craft file (T1, the kept drag tables, the default lift
and the free surface "wave"; in a test process the coarse wave table, `tests/conftest.py`). The
Warp simulator and the trim are those of the run file; the reference simulator is built from the
same craft, mesh settings and store with `engine="reference"`.

The bands are those of the moving panel pairs of Task 4 (`tests/sim/test_panel_engines.py`, the
bands of the existing engine-pair tests; no new number):

- Part forces and moments: `RUN_BAND` (1e-4, `solver/device/compare.py:17`) by the rule of
  `_same_form` (`tests/sim/test_engine.py:157-159`): the largest difference of a force (moment)
  component of a part over the largest force (moment) magnitude of a part in the case.
- Panel moments (`flap_moment_nm`, the check value of the lattice): `ENGINE_BAND` (2e-4,
  `tests/sim/test_advance_flap_load.py:39`) by the rule of `tests/sim/test_advance_flap_load.py:256-257`.

A captive case gives no flap moment on either engine, so the panel moments come from two seam
steps of a new state at the same velocities, angles and pose on each engine (the steps of
`tests/sim/test_panel_engines.py`, ruling T4-b).

The tests need the kept drag tables of the SiFly: mark `plant_run`, skipped unless
`HS_STORE_SIFLY` names the folder of a store that has them (as `tests/plant/test_run.py`). Body
axes: +x forward, +y starboard, +z down."""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import pytest
from sim.test_advance_flap_load import ENGINE_BAND

import hydrosandbox as hs
from hydrosandbox.handles import Signal
from hydrosandbox.plant import Run, load_run
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.device.compare import RUN_BAND
from hydrosandbox.solver.surface import pose_of
from hydrosandbox.store import Store

pytestmark = [
    pytest.mark.gpu,
    pytest.mark.plant_run,
    pytest.mark.skipif(
        "HS_STORE_SIFLY" not in os.environ,
        reason="needs HS_STORE_SIFLY: the folder of a store with the kept drag tables of the SiFly"),
]

ROOT = Path(__file__).parents[2]
RUN_FILE = ROOT / "vessels" / "sifly" / "plant.py"
FL = hs.flight
VELOCITIES = (FL.surge, FL.sway, FL.heave, FL.roll_rate, FL.pitch_rate, FL.yaw_rate)
CASES_DEG = (0.0, 10.0, -20.0)
"""The angle of both panels in each case, deg (design E-1)."""


@pytest.fixture(scope="module")
def made() -> tuple[Run, hs.Simulator]:
    """The run of the run file (loaded with `HS_STORE` set to `HS_STORE_SIFLY`) and the
    reference simulator of the same craft, solve and store."""
    store = os.environ["HS_STORE_SIFLY"]
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HS_STORE", store)
        run = load_run(RUN_FILE)
    craft = run.simulator.craft
    solve = run.simulator.solve.with_(engine="reference")
    reference = hs.build(craft, hs.mesh(craft, solve), solve, store=Store(Path(store)))
    return run, reference


def _angles(craft: hs.Craft, value_rad: float) -> dict[Signal, float]:
    return {craft.thing(name, hs.MovingPanel).angle: value_rad
            for name in ("elevator_p", "elevator_s")}


def _part_errors(device: np.ndarray, reference: np.ndarray) -> tuple[float, float]:
    """The errors of the rule of `_same_form` (`tests/sim/test_engine.py:157-159`) of the part
    wrenches (..., parts, 6) of the two engines: (force, moment)."""
    out = []
    for cut in (slice(0, 3), slice(3, 6)):
        a, b = device[..., cut], reference[..., cut]
        out.append(float(np.abs(a - b).max()) / float(np.linalg.norm(b, axis=-1).max()))
    return out[0], out[1]


def _seam_moments(sim: hs.Simulator, nu: np.ndarray, angles: dict[Signal, float],
                  pose: object) -> np.ndarray:
    """The panel moments (F,) of the second of two seam steps of a new state at `nu`, `angles`
    and `pose` against calm water."""
    seam = sim._engine  # pyright: ignore[reportPrivateUsage]
    state = seam.new_state()
    step = None
    for _ in range(2):
        step = seam.step(state, nu, angles, Calm(pose))  # pyright: ignore[reportArgumentType]
        assert isinstance(step, EngineStep)
        assert step.flap_moment_nm is not None
    assert step is not None and step.flap_moment_nm is not None
    return np.array(step.flap_moment_nm)


@pytest.mark.parametrize("panels_deg", CASES_DEG)
def test_reference_against_warp_sifly(made, panels_deg):
    run, reference = made
    device, trim = run.simulator, run.trim
    craft = device.craft
    pitch, height = trim[FL.pitch], trim[FL.height]
    nu = np.asarray(trim.nu, dtype=np.float64)
    angles = _angles(craft, math.radians(panels_deg))
    case = hs.Captive(dict(zip(VELOCITIES, nu.tolist(), strict=True)), angles,
                      pose={FL.height: height, FL.pitch: pitch})
    results = [sim.captive(case) for sim in (device, reference)]
    wrenches = [np.stack([result.loads.of(part).wrench_body for part in craft.lifting_parts()])
                for result in results]
    force, moment = _part_errors(*wrenches)
    pose = pose_of(height, 0.0, pitch)
    found = _seam_moments(device, nu, angles, pose)
    expected = _seam_moments(reference, nu, angles, pose)
    assert np.all(np.isfinite(found)) and np.all(expected != 0.0)
    error = float(np.abs(found - expected).max()) / float(np.abs(expected).max())
    print(f"\npanels {panels_deg:+.0f} deg: force {force:.2e}, moment {moment:.2e}; panel "
          f"moments warp {found.tolist()}, reference {expected.tolist()}, error {error:.2e}")
    assert results[0].health == results[1].health
    assert force <= RUN_BAND and moment <= RUN_BAND
    assert error <= ENGINE_BAND
