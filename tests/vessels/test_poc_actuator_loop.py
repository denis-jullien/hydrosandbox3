"""The position loop of the POC actuators (`vessels/poc/hydraulics/`; design
`docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md`, section 4), with the FMU alone.

Each rod follows a reference that is a first-order lag of the command with the time `t_ref`. So a
small step takes `t_ref` to 63 %, at each surface, in each direction and at each load."""

import math
from pathlib import Path

import pytest

from hydrosandbox.plant import DriveStep
from hydrosandbox.plant.fmu_drive import FmuDrive, RodLink
from scripts.poc_actuator_bench import time_to

ROOT = Path(__file__).resolve().parents[2]
FMU = ROOT / "vessels/poc/hydraulics/poc_fmu.fmu"

T_REF_MS = 100.0
"""`t_ref` of the actuator sheets."""

EXCHANGE_S = 1e-3

SIX = tuple(
    RodLink(f"{kind}_{side}", f"{kind}_{letter}", lever_m, math.radians(end_deg), retract)
    for kind, lever_m, end_deg, retract in (
        ("flap", 0.14, 15.0, True), ("rake", 0.98, 4.0, False), ("yaw", 0.25, 35.0, False))
    for side, letter in (("port", "P"), ("stbd", "S")))
"""The rods of the README of the sheets, as in `tests/plant/test_fmu_drive.py`."""

LOADS_NM = {"flap": -6239.0, "rake": -4310.0, "yaw": 0.0}
"""The loads of the POC at the trim of 25 kt, as in `tests/plant/test_fmu_drive.py`."""


def _six(values: dict[str, float], scale: float = 1.0) -> dict[str, float]:
    return {link.thing: scale * values[link.thing.partition("_")[0]] for link in SIX}


def _started(start_deg: dict[str, float]) -> tuple[FmuDrive, DriveStep]:
    drive = FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=2.0)
    return drive, drive.start(_six(start_deg, math.radians(1.0)), _six(LOADS_NM))


def t63_ms(thing: str, step_deg: float) -> float:
    """The time to 63 % of a step from 0 deg of one surface; the other five stay at 0 deg."""
    drive, step = _started({"flap": 0.0, "rake": 0.0, "yaw": 0.0})
    try:
        first = math.degrees(step.angles[thing])
        references = {link.thing: 0.0 for link in SIX} | {thing: math.radians(step_deg)}
        part = [0.0]
        for _ in range(500):
            step = drive.step(references, _six(LOADS_NM), EXCHANGE_S)
            part.append((math.degrees(step.angles[thing]) - first) / (step_deg - first))
    finally:
        drive.close()
    return 1e3 * time_to(part, 1.0 - math.exp(-1.0), EXCHANGE_S)


def off_deg_after_start() -> dict[str, float]:
    """The distance of each surface from its reference after the 2 s of the start."""
    start = {"flap": -8.0, "rake": 8.0, "yaw": 30.0}
    drive, step = _started(start)
    drive.close()
    return {name: math.degrees(step.angles[name]) - deg for name, deg in _six(start).items()}


@pytest.mark.parametrize("thing", ["flap_port", "rake_port", "yaw_port"])
@pytest.mark.parametrize("step_deg", [0.5, -0.5])
def test_a_small_step_takes_the_time_of_the_reference(thing, step_deg):
    assert t63_ms(thing, step_deg) == pytest.approx(T_REF_MS, abs=15.0)


def test_the_two_directions_take_the_same_time():
    # The load of the flap moves with the rod in one direction and against it in the other.
    assert abs(t63_ms("flap_port", 0.5) - t63_ms("flap_port", -0.5)) < 5.0


def test_the_start_far_from_the_middle():
    # The shaped reference starts at 0 deg, so the start moves each surface to its reference.
    assert all(abs(off) < 0.02 for off in off_deg_after_start().values())
