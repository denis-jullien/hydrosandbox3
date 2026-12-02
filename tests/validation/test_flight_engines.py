"""The two engines fly the same (design 19.34, "Tests and bands", test 11).

The boat: each engine makes its own trim and its own state (24 flow steps for `K` and `Ma`). A
kick of +0.05 m/s in heave, then 100 steps of `advance` with the command and the thrust of the
own trim. Each of the six body velocities of the fp64 reference engine is within 1e-4 of the
speed (0.0006 m/s, 0.0006 rad/s) of that of the GPU engine at each step.

The trim of the reference marches about 325 steps at 0.5 s each: the test takes several minutes.
"""

from typing import NamedTuple

import numpy as np
import pytest
from trim_craft import Solved, TrimSetup, boat_craft
from trim_craft import solve as _solve

import hydrosandbox as hs

pytestmark = [pytest.mark.validation_slow, pytest.mark.reference_slow, pytest.mark.gpu]

F = hs.flight
VELOCITIES = (F.surge, F.sway, F.heave, F.roll_rate, F.pitch_rate, F.yaw_rate)
KICK_MS = 0.05
STEPS = 100
BAND_OF_SPEED = 1e-4


class Flown(NamedTuple):
    trim: hs.Trim
    start: np.ndarray  # the six velocities of the state before the first step
    march: np.ndarray  # (STEPS, 6)
    heave_k: float
    heave_ma: float


def _fly(craft: TrimSetup, solved: Solved) -> Flown:
    sim, trim = craft.sim, solved.trim
    state = sim.state(trim)
    state[F.heave] = state[F.heave] + KICK_MS
    start = np.array([state[h] for h in VELOCITIES])
    command, push = sim.command(trim), sim.thrust_of(trim)
    rows = []
    for _ in range(STEPS):
        out = sim.advance(state, command, outside=push)
        assert not out.health
        rows.append([out[h] for h in VELOCITIES])
    return Flown(
        trim,
        start,
        np.array(rows),
        state.step_inertia.of(hs.rows.force_z, F.heave),
        state.mass_added.of(hs.rows.force_z, F.heave),
    )


def test_the_two_engines_fly_the_same() -> None:
    gpu_craft, ref_craft = boat_craft(), boat_craft(engine="reference")
    assert (gpu_craft.sim.engine, ref_craft.sim.engine) == ("warp", "reference")
    gpu = _fly(gpu_craft, _solve(gpu_craft))
    ref = _fly(ref_craft, _solve(ref_craft))
    speed = float(np.linalg.norm(gpu.trim.nu[:3]))
    band = BAND_OF_SPEED * speed
    rake = gpu_craft.vessel.thing("rake", hs.Joint)
    for name, run in (("GPU", gpu), ("reference", ref)):
        print(
            f"{name} trim: pitch {np.degrees(run.trim[F.pitch]):.5f} deg, rake "
            f"{np.degrees(run.trim.angles[rake.angle]):.5f} deg, thrust "
            f"{run.trim.thrust_needed_n:.5f} N; K heave {run.heave_k:.4f} kg, Ma heave "
            f"{run.heave_ma:.4f} kg"
        )
    print(
        f"difference of the trims (reference - GPU): pitch "
        f"{np.degrees(ref.trim[F.pitch] - gpu.trim[F.pitch]):+.6f} deg, rake "
        f"{np.degrees(ref.trim.angles[rake.angle] - gpu.trim.angles[rake.angle]):+.6f} deg, "
        f"thrust {ref.trim.thrust_needed_n - gpu.trim.thrust_needed_n:+.6f} N; K heave "
        f"{ref.heave_k - gpu.heave_k:+.5f} kg, Ma heave {ref.heave_ma - gpu.heave_ma:+.5f} kg"
    )
    diff = np.abs(ref.march - gpu.march)
    print(f"band {band:.6f}; difference of the velocities before the first step: "
          f"{np.abs(ref.start - gpu.start).tolist()}")
    for k, handle in enumerate(VELOCITIES):
        step = int(diff[:, k].argmax()) + 1
        print(f"{handle}: largest difference {diff[:, k].max():.3e} at step "
              f"{step} (GPU {gpu.march[step - 1, k]:.6f}, reference {ref.march[step - 1, k]:.6f})")
    assert np.all(np.isfinite(diff))
    assert diff.max() <= band
