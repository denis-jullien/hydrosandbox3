"""The trim and `linearize` on the two engines (design 19.32, "Tests and bands", items 4 and 9).

The boat is trimmed and linearized on the GPU engine. The fp64 reference engine, through the same
engine seam, is the oracle: it marches at the point of the GPU trim and at points near it.

- Item 4: the two solved rows of the GPU trim are in the tolerance on a settled march of the
  reference (measured in the probe: 0.0004 N and 0.0001 N m for a tolerance of 0.007 N).
- Item 9: the heave and rake columns of `linearize` (GPU) against central differences on the
  reference with a step of 0.001 deg (heave: `U tan(0.001 deg)`), each of the four entries of the
  rows `force_z` and `moment_y` within 0.1 % of the largest entry of its row (the probe: 0.012 %).
  Each copy of the reference marches a fixed count of 150 steps after the settled state, and the
  wrench is the mean of the last 20 steps: a fixed count is exact to compare, and the design
  oracle did the same. No settle rule is used.

A step of the reference on the boat takes about 0.5 s: the two tests take about 15 minutes.
"""

import math
from typing import NamedTuple

import numpy as np
import pytest
from trim_craft import Solved, TrimSetup, boat_craft, values
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim.statics import buoyancy_wrench, masses, volumes, weight_wrench
from hydrosandbox.sim.trim import TrimProblem, context_of, settle
from hydrosandbox.sim.water import Calm

# One worker of pytest-xdist (`--dist loadgroup`) for the module: the two tests share the module
# fixtures (the GPU trim and the settled march of the reference, about 76 s).
pytestmark = [pytest.mark.validation_slow, pytest.mark.reference_slow, pytest.mark.gpu,
              pytest.mark.xdist_group("trim-engines")]

BAND = 1e-3  # 0.1 % of the largest entry of the row (design 19.32)
STEP_DEG = 0.001
MARCH_STEPS = 150
MEAN_STEPS = 20


class OnReference(NamedTuple):
    problem: TrimProblem
    state: object
    rows_left: np.ndarray


@pytest.fixture(scope="module")
def gpu() -> TrimSetup:
    return boat_craft()


@pytest.fixture(scope="module")
def gpu_solved(gpu: TrimSetup) -> Solved:
    return _solve(gpu)


@pytest.fixture(scope="module")
def reference() -> TrimSetup:
    return boat_craft(engine="reference")


@pytest.fixture(scope="module")
def on_reference(reference: TrimSetup, gpu_solved: Solved) -> OnReference:
    """A settled march of the reference at the point of the GPU trim."""
    trim = gpu_solved.trim
    problem = reference.sim.trim_problem(motion=hs.STRAIGHT, ties=reference.ties)
    state = context_of(problem).engine.new_state()
    settled = settle(problem, state, trim.nu, trim.angles)
    print(f"reference: settled after {settled.steps} steps")
    return OnReference(problem, state, problem.residual(settled.wrench, values(trim)))


def test_the_gpu_trim_holds_on_the_reference(gpu_solved: Solved, on_reference: OnReference) -> None:
    """Design test 4: the solved rows of the GPU trim, on a settled march of the reference, are in
    the tolerance."""
    tolerance = on_reference.problem.tolerance
    solved = [2, 4]  # force_z, moment_y
    rows = on_reference.rows_left
    print(f"reference rows {rows.tolist()}; tolerance {tolerance[solved].tolist()}")
    print(f"GPU rows {[gpu_solved.trim.row_left(row) for row in hs.rows]}")
    assert np.all(np.abs(rows[solved]) <= tolerance[solved])


def _wrench(problem: TrimProblem, state: object, nu: np.ndarray, angles: dict) -> np.ndarray:
    """A fixed march of `MARCH_STEPS` steps; the mean wrench of the last `MEAN_STEPS`."""
    engine = context_of(problem).engine
    wired = {s: v for s, v in angles.items() if s in problem.wired}
    sums = []
    for _ in range(MARCH_STEPS):
        out = engine.step(state, nu, wired, Calm(None))
        assert out.part_wrench is not None, out.health_lines
        sums.append(np.asarray(out.part_wrench).sum(axis=0))
    return np.mean(sums[-MEAN_STEPS:], axis=0)


def _statics(craft: TrimSetup, problem: TrimProblem, trim: hs.Trim, angles: dict) -> np.ndarray:
    """The weight and buoyancy wrench at the trim attitude and the servo `angles`."""
    context, pitch = context_of(problem), trim[hs.flight.pitch]
    return weight_wrench(masses(craft.craft, angles), 0.0, pitch) + buoyancy_wrench(
        volumes(craft.craft, context.mesh, angles), 0.0, pitch, context.density_kgm3
    )


def test_the_heave_and_rake_columns_against_the_reference(
    gpu: TrimSetup, gpu_solved: Solved, reference: TrimSetup, on_reference: OnReference
) -> None:
    """Design test 9: the heave and rake columns of the GPU `linearize` against central
    differences on the reference with a step of 0.001 deg. A command column is the flow part
    plus the statics part, on both sides (the same definition)."""
    trim = gpu_solved.trim
    jac = gpu.sim.linearize(trim)
    problem, engine = on_reference.problem, context_of(on_reference.problem).engine
    angle = math.radians(STEP_DEG)
    speed = float(np.linalg.norm(trim.nu[:3]))
    rake_signal = gpu.craft.thing("rake", hs.Joint).angle
    columns = {}
    for handle, size in ((hs.flight.heave, speed * math.tan(angle)), (gpu.rake, angle)):
        wrench = []
        held: list[np.ndarray] = []
        for sign in (1.0, -1.0):
            nu, angles = trim.nu.copy(), dict(trim.angles)
            if handle == hs.flight.heave:
                nu[2] += sign * size
            else:
                angles[rake_signal] += sign * size
            wrench.append(_wrench(problem, engine.copy_state(on_reference.state), nu, angles))
            if handle != hs.flight.heave:
                held.append(_statics(gpu, problem, trim, angles))
        columns[handle] = (wrench[0] - wrench[1]) / (2.0 * size)
        if held:  # a command column: the flow part plus the statics part, as `linearize`
            columns[handle] += (held[0] - held[1]) / (2.0 * size)
    worst = 0.0
    for row in (hs.rows.force_z, hs.rows.moment_y):
        i = jac.rows.index(row)
        largest = float(np.max(np.abs(jac.matrix[i])))
        for handle, ref in columns.items():
            on_gpu = jac.of(row, handle)
            percent = 100.0 * abs(on_gpu - ref[i]) / largest
            worst = max(worst, percent)
            print(f"{row} over {handle}: GPU {on_gpu:.4f}, reference {ref[i]:.4f}, "
                  f"difference {percent:.4f} % of the largest entry {largest:.2f}")
    assert worst <= 100.0 * BAND
