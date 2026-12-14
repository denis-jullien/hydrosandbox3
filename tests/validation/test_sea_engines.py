"""Check E1 of the sea design (plan B of stage 6, task 8): a march in a sea through the
simulator on the reference engine (NumPy fp64, the oracle) and on the Warp GPU engine. The loads
agree in the twin band, the record of the sea is the same, and the health lines are the same
but those of the preconditioner and of the residual (ruling R22).

The five reference marches are kept in the store of `tests/oracle.py`. The whole file is in the
slow tier; the tests that run the GPU engine have the marker `gpu`."""

import copy
import dataclasses
import re
from functools import cache

import numpy as np
import pytest
from oracle import stored

import hydrosandbox as hs
from hydrosandbox.solver.device.step import RESIDUAL_LINE
from hydrosandbox.solver.surface import PRECONDITIONER_LINE

pytestmark = pytest.mark.validation_slow

FL = hs.flight
DT = 0.005
BAND = 1e-4        # RUN_BAND of solver/device/compare.py: the present twin band (spec 8, E1)
STEPS = 200
WAVE_STEPS = 40
SEAS = {
    "regular": lambda: hs.Sea.regular(height_m=0.1, period_s=2.5, from_deg=0.0),
    "sixteen": lambda: hs.Sea.of(
        hs.WindSea(0.2, 2.5, from_deg=30.0, frequencies=4, directions=4), seed=2),
}
LOOSE = (PRECONDITIONER_LINE.partition("{")[0], RESIDUAL_LINE.partition("{")[0])
"""The lines that R22 leaves out of the comparison: a line whose text after the step number
starts with the text of `PRECONDITIONER_LINE` or of `RESIDUAL_LINE` up to its first format
field. Another line with the word "residual" (the line of the lift coupling) is compared. The
Warp-only line `simulator.FP32_LINE` (the test solve of the build is above its band) is not in
`LOOSE` on purpose: the reference engine has no such line, so a Warp march that gives it fails
the comparison."""
STEP_NUMBER = re.compile(r"^(?:steps? \d+(?: to \d+)?|\d+ steps from \d+ to \d+)"
                         r"(?:, (?:worst at|values of) step \d+)?: ")
"""The step words at the start of a line of the march (`hydrosandbox.health.texts`: `"step n: "`,
`"steps a to b: "`, `"N steps from a to b: "`, each with `", worst at step k"` or `", values of
step k"` or neither)."""


@cache
def _boat():
    """The reference boat as `_boat` of `tests/sim/test_engine.py`."""
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                    free_surface="none")
    return vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, free_wake_m=None)


@cache
def _sim(engine: str, free_surface: str, sea_surface: str) -> hs.Simulator:
    vessel, mesh, config = _boat()
    solve = dataclasses.replace(config, free_surface=free_surface, sea_surface=sea_surface)
    if engine == "reference":
        solve = dataclasses.replace(solve, engine="reference")
    return hs.build(vessel, mesh, solve)


def _case(sea: str, steps: int) -> hs.Prescribed:
    return hs.Prescribed({FL.surge: 6.0, FL.sway: 0.3}, duration_s=(steps - 1) * DT,
                         sea=SEAS[sea](), heading_deg=0.0, pose={FL.height: -0.3})


def _stored(result: hs.Result) -> hs.Result:
    """`result` as the store keeps it (`_stored` of `tests/sim/test_engine.py`)."""
    kept = copy.deepcopy(result)
    return dataclasses.replace(kept, step_time_s=0.0, made_by={**kept.made_by, "code": "stored"})


@stored
def _reference_march(sea: str, surface: str, free_surface: str, steps: int) -> hs.Result:
    """The march on the reference engine (kept in the store)."""
    return _stored(_sim("reference", free_surface, surface).prescribed(_case(sea, steps)))


def _warp_march(gpu, sea: str, surface: str, free_surface: str, steps: int) -> hs.Result:
    return _sim("warp", free_surface, surface).prescribed(_case(sea, steps))


def _same_lines(health: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(line for line in health
                 if not STEP_NUMBER.sub("", line, count=1).startswith(LOOSE))


def _errors(reference: hs.Result, device: hs.Result) -> tuple[float, float]:
    """The largest force and moment error as a fraction of the scale of the reference."""
    r, d = reference.total_wrench_body, device.total_wrench_body
    force = np.max(np.abs(d[:, :3] - r[:, :3])) / np.max(np.abs(r[:, :3]))
    moment = np.max(np.abs(d[:, 3:] - r[:, 3:])) / np.max(np.abs(r[:, 3:]))
    return float(force), float(moment)


def _check(reference: hs.Result, device: hs.Result, label: str) -> None:
    assert reference.sea is not None and device.sea is not None
    force, moment = _errors(reference, device)
    miss = float(np.max(np.abs(device.sea.plane_miss_m)))
    print(f"E1 {label}: force {force:.3e} moment {moment:.3e} plane_miss_m {miss:.3e}")
    for engine, result in (("reference", reference), ("warp", device)):
        print(f"E1 {label}: {engine} health:")
        for line in result.health:
            print(f"    {line}")
    assert force <= BAND
    assert moment <= BAND
    assert device.sea.height_m == pytest.approx(reference.sea.height_m, abs=1e-12)
    assert device.sea.plane_miss_m == pytest.approx(reference.sea.plane_miss_m, abs=1e-12)
    assert _same_lines(device.health) == _same_lines(reference.health)


@pytest.mark.gpu
@pytest.mark.parametrize("sea", ["regular", "sixteen"])
@pytest.mark.parametrize("surface", ["plane", "calm"])
def test_e1_the_two_engines_in_a_march_in_a_sea(gpu, sea, surface):
    reference = _reference_march(sea, surface, "image", STEPS)
    device = _warp_march(gpu, sea, surface, "image", STEPS)
    _check(reference, device, f"{sea} {surface}")


@pytest.mark.gpu
def test_e1_the_two_engines_with_the_wave_part(gpu):
    reference = _reference_march("sixteen", "plane", "wave", WAVE_STEPS)
    device = _warp_march(gpu, "sixteen", "plane", "wave", WAVE_STEPS)
    _check(reference, device, "sixteen plane wave")
