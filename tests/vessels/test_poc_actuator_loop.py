"""The position loop of the POC actuators (`vessels/poc/hydraulics/`; design
`docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md`, section 4), with the FMU alone.

Each rod follows a reference that is a first-order lag of the command with the time `t_ref`. So a
small step takes `t_ref` to 63 %, at each surface, in each direction and at each load."""

import math
from pathlib import Path

import pytest

from hydrosandbox.plant import DriveStep
from hydrosandbox.plant.fmu_drive import FmuDrive, RodLink
from scripts.poc_actuator_bench import hold_loads, hold_point, rate_10_90, rms, time_to

ROOT = Path(__file__).resolve().parents[2]
FMU = ROOT / "vessels/poc/hydraulics/poc_fmu.fmu"

T_REF_MS = 100.0
"""`t_ref` of the actuator sheets."""

V_MAX_DEG_S = {"flap": 17.8, "rake": 5.75, "yaw": 22.1}
"""`v_max` of the actuator sheets at 0 deg."""

V_MAX_M_S = {"flap": 0.0436, "rake": 0.0983, "yaw": 0.0966}
"""`v_max` of the actuator sheets, at the rod."""

STROKE_M = {"flap": 58.2e-3, "rake": 240e-3, "yaw": 287e-3}
"""`stroke` of the actuator sheets: the rod goes from 0 to it. It is 10.09 deg for the rake, a
little more than the 10 deg of the README."""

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
    # The rake needs 1.4 of the 2 s for its 8 deg at `v_max`. The rest goes down with `kv`: 0.023 deg
    # is left with 4 1/s (0.008 with 5), and 0.005 at 2.25 s. The limits are a choice.
    for name, off in off_deg_after_start().items():
        assert abs(off) < (0.03 if name.startswith("rake") else 0.02), name


def moved_deg(thing: str, legs: list[tuple[float, float, float]], loads: dict[str, float]
              ) -> list[float]:
    """The angle in deg of one surface at each step, from 0 deg. A leg is a time in s, a reference
    in deg and a load in N m of that surface; the other five hold 0 deg with `loads`."""
    drive = FmuDrive(FMU, SIX, internal_step_s=5e-5, settle_s=2.0)
    zero, angles = _six({"flap": 0.0, "rake": 0.0, "yaw": 0.0}), []
    try:
        drive.start(zero, loads)
        for time_s, reference_deg, load_nm in legs:
            references = zero | {thing: math.radians(reference_deg)}
            for _ in range(round(time_s / EXCHANGE_S)):
                step = drive.step(references, loads | {thing: load_nm}, EXCHANGE_S)
                angles.append(math.degrees(step.angles[thing]))
    finally:
        drive.close()
    return angles


def test_a_step_is_not_faster_than_v_max():
    no_load = _six({"flap": 0.0, "rake": 0.0, "yaw": 0.0})
    angles = moved_deg("rake_port", [(2.0, 5.0, 0.0)], no_load)
    rate = rate_10_90([0.0, *(a / 5.0 for a in angles)], 5.0, EXCHANGE_S)
    # The lower limit finds a rake that does not follow at all.
    assert 0.9 * V_MAX_DEG_S["rake"] <= rate <= 1.05 * V_MAX_DEG_S["rake"]


@pytest.mark.parametrize(("thing", "outside_deg", "end"), [
    ("yaw_port", 60.0, "stroke"), ("yaw_port", -60.0, "zero"), ("flap_port", 40.0, "zero"),
    ("rake_port", 20.0, "stroke")])
def test_the_rod_comes_back_from_a_reference_outside_the_travel(thing, outside_deg, end):
    # The sheets clip the reference to the travel, so the shaped reference stops with the rod.
    # Without the clip it goes on to `outside_deg`, and the rod comes back 0.7 to 1.7 s later.
    #
    # The accepted time is that of the shaped reference alone, from the end of the travel to 0.1 deg
    # from 0 deg: the travel at `v_max`, then the lag `t_ref`. Nothing is added for the rod: the
    # speed feedforward keeps it with the shaped reference. The yaw is the exception: the restrictor
    # in its return line makes it slower (1.97 s from +35 deg, the reference 1.70 s), and its limit
    # is 2.0 s (Denis, 2027-01-01).
    kind = thing.partition("_")[0]
    link = next(link for link in SIX if link.thing == thing)
    middle_m, v_max, t_ref_s = link.rod_m(0.0), V_MAX_M_S[kind], 1e-3 * T_REF_MS
    end_m = STROKE_M[kind] if end == "stroke" else 0.0
    travel_m = abs(end_m - middle_m)
    near_m = abs(link.rod_m(math.radians(0.1)) - middle_m)
    back_s = travel_m / v_max + t_ref_s * (math.log(v_max * t_ref_s / near_m) - 1.0)
    if kind == "yaw":
        back_s = 2.0
    load = LOADS_NM[kind]
    held = round(4.0 / EXCHANGE_S)
    angles = moved_deg(thing, [(4.0, outside_deg, load), (back_s, 0.0, load)], _six(LOADS_NM))
    stop_deg = math.degrees(link.angle_rad(end_m))
    assert angles[held - 1] == pytest.approx(stop_deg, abs=0.1)
    assert abs(angles[-1]) < 0.1


@pytest.mark.parametrize(("thing", "load_nm"), [
    ("flap_port", 30e3), ("flap_port", -30e3), ("rake_port", 60e3), ("rake_port", -60e3),
    ("yaw_port", 20e3), ("yaw_port", -20e3)])
def test_a_load_above_the_stall_load_gives_finite_values(thing, load_nm):
    # The net force in the valve gain is then below zero without its limit `n_min`.
    trim = LOADS_NM[thing.partition("_")[0]]
    angles = moved_deg(thing, [(1.0, 0.0, load_nm), (2.0, 0.0, trim)], _six(LOADS_NM))
    assert all(math.isfinite(a) for a in angles)
    # The load moves the surface: it is above the stall. The smallest move is 0.28 deg (rake, -60
    # kN m); the limit is a choice.
    assert max(map(abs, angles[:1000])) > 0.2
    assert abs(angles[-1]) < 0.02


@pytest.mark.parametrize(("angle_deg", "load"), [(3.0, "trim"), (-3.6, "trim"), (-4.0, "zero")])
def test_a_rake_at_rest_has_no_cycle(angle_deg, load):
    # At 3 deg the loop before 2026-12-23 has a cycle of 19 kN at 76 Hz. At -3.6 deg, near the
    # retracted end, the rake gains before 2026-12-24 (`kv` 7, `kpf` 3e-12) have one of 10 kN at
    # 160 Hz. At -4.0 deg, the end of the travel, `kv` 5 with `kpf` 1.5e-12 has one of 20 kN at
    # 187 Hz. The limit of 20 N is a choice.
    rows = hold_point(FMU, "rake", math.radians(angle_deg), load, hold_loads("rake")[load],
                      "unloaded")
    assert {row["surface"] for row in rows} == {"rake_port", "rake_stbd"}
    for row in rows:
        assert row["force_ripple_n"] < 20.0, row


@pytest.mark.parametrize("thing", ["flap_port", "rake_port", "yaw_port"])
def test_a_reference_that_changes_side_each_period_moves_the_surface_little(thing):
    # The old oscillation of `lqi`: a new command each 0.05 s, with the other sign. The limit of
    # 0.3 of the reference is a choice: this loop gives 0.15 to 0.18, the loop before 2026-12-23
    # 0.34 to 0.71.
    load = _six(LOADS_NM)[thing]
    legs = [(0.05, 0.5 * (-1) ** k, load) for k in range(60)]
    assert rms(moved_deg(thing, legs, _six(LOADS_NM))) < 0.3 * 0.5
