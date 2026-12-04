# tests/validation/test_device_runs.py
"""The device engine against the fp64 reference over long runs (plan
2026-11-24-stage2b-warp-engine, tasks 5 and 7; design 19.27, the bands; ruling P16: the long
comparisons are validation tests, run by `pixi run test-all`; they need the GPU). The two harsh
runs march the reference in the test (marker `reference_slow`, 44 and 90 s on one process): they
are in the reference tier, `pixi run test-reference`.

- The twelve marches of the proof probe of design 19.25 (`solver.device.runs.PROBE_RUNS`), 200
  steps each: the run band (`RUN_BAND`) of the part forces and moments, the residual band at each step,
  the steps and the health lines of the reference. The run with no core ("boat short wake",
  `wake_core` 0 on the boat with its welded strut foot) is not a supported state (ruling of
  Denis, 2026-11-27): it has no run band, only a guard on the size of its known difference;
  its other checks hold.
- The run `"boat free"` of the free wake (design 19.31, test 8) at 200 steps: the run band. The
  six free runs at their own step counts are in the default run (`test_step.py`), not here.
- The harsh run of the solve (task 5): 160 steps of the systems of a reference march with a rest,
  a ramp to 10 m/s, a stop and a restart, each solved on the device from the circulation of the
  step before.

The short forms that stay in the default run are in `tests/solver/device/test_step.py`.
"""

import numpy as np
import pytest
import warp as wp
from solver.device.cases import NO_CORE_GUARD, craft, harsh_run
from solver.device.runs import (
    NO_CORE_ERRORS,
    NO_CORE_RUN,
    PROBE_RUNS,
    check_run_band,
    check_steps_and_health,
    device_run,
    run_errors,
)

from hydrosandbox.solver.device.compare import KERNEL_BAND, RESIDUAL_BAND, band_error
from hydrosandbox.solver.device.solve import group_inverse, launch_solve, make_solver

pytestmark = [pytest.mark.validation_slow, pytest.mark.gpu]


FREE_LONG_STEPS = 200
"""The steps of the long form of the run `"boat free"`."""


def _group(name: str) -> pytest.MarkDecorator:
    """The worker group of the run `name` (pytest-xdist, `--dist loadgroup`): the tests of one
    run read the marches of `reference_run` and `device_run`, which a process keeps in memory.
    On one worker each run is marched one time."""
    return pytest.mark.xdist_group(f"device-run-{name}")


def _by_run(names: list[str]) -> list[object]:
    return [pytest.param(name, marks=_group(name)) for name in names]


@pytest.mark.parametrize("name", _by_run([name for name in PROBE_RUNS if name != NO_CORE_RUN]))
def test_a_march_on_the_device_is_in_the_run_band_of_the_reference(gpu, name):
    check_run_band(name)


@_group(NO_CORE_RUN)
def test_the_no_core_march_is_finite_and_near_its_known_error(gpu):
    # Ruling P28 and the ruling of Denis (2026-11-27): "boat short wake" (`wake_core` 0 on the
    # boat) is not a supported state and has no run band. Its part wrenches are finite, and its
    # force and moment differences are at most `NO_CORE_GUARD` times their known values.
    assert np.all(np.isfinite(device_run(NO_CORE_RUN).part_wrench))
    force, moment = run_errors(NO_CORE_RUN)
    print(f"\n{NO_CORE_RUN}: force {force:.3e}, moment {moment:.3e} (known {NO_CORE_ERRORS})")
    assert force <= NO_CORE_GUARD * NO_CORE_ERRORS[0], force
    assert moment <= NO_CORE_GUARD * NO_CORE_ERRORS[1], moment


@pytest.mark.parametrize("name", _by_run(list(PROBE_RUNS)))
def test_a_march_on_the_device_has_the_steps_and_the_health_of_the_reference(gpu, name):
    check_steps_and_health(name)


def test_a_long_free_march_on_the_device_is_in_the_run_band_of_the_reference(gpu):
    check_run_band("boat free", FREE_LONG_STEPS)


@pytest.mark.reference_slow
@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_solve_holds_the_band_over_the_harsh_run(gpu, name):
    # Each step starts from the circulation of the step before on the device (`solver.x`: the
    # warm start of a march).
    _, mesh, lay, settings = craft(name)
    systems = harsh_run(name)
    solver = make_solver(group_inverse(lay, settings, mesh.solve.reference_speed_ms), gpu)
    rings = solver.rings
    matrix = wp.zeros((rings, rings), dtype=wp.float32, device=gpu)
    right = wp.zeros(rings, dtype=wp.float32, device=gpu)
    errors, residuals = [], []
    for system in systems:
        matrix.assign(np.asarray(system.matrix, dtype=np.float32))
        right.assign(np.asarray(system.right, dtype=np.float32))
        launch_solve(solver, matrix, right, solver.x, gpu)
        errors.append(band_error(solver.x, system.gamma))
        residuals.append(float(solver.residual.numpy()[0]))
    worst_error, worst_residual = int(np.argmax(errors)), int(np.argmax(residuals))
    assert errors[worst_error] <= KERNEL_BAND, (worst_error, errors[worst_error])
    assert residuals[worst_residual] <= RESIDUAL_BAND, (worst_residual, residuals[worst_residual])
    # The run has the stop of design 19.27 (nu[0] = 0 after 10 m/s and 6 m/s).
    assert any(s.surge == 0.0 for s in systems[90:96])
