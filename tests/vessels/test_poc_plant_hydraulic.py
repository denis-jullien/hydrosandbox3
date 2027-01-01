"""The run file of the POC with the hydraulics, `vessels/poc/plant_hydraulic.py` (design
`2026-12-22-poc-hydraulics-design.md`, sections 5.3 to 6).

The tests load the run file with `HS_STORE` set to the folder of `HS_STORE_POC`, as
`tests/vessels/test_poc_plant.py`, and they are skipped when `HS_STORE_POC` is not set (mark
`plant_run`). The test `test_the_first_step_does_not_move_the_surfaces` and those after it fly the
FMU `vessels/poc/hydraulics/poc_fmu.fmu` beside the craft. No controller flies the boat: the
commands are those of the trim, with a step of the flaps in some tests."""

from __future__ import annotations

import math
import os
from collections.abc import Iterator, Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.plant import CommandMessage, Plant, Run, StepRecord, findings_of, load_run
from hydrosandbox.plant.fmu_drive import FmuDrive, RodLink
from scripts.poc_actuator_bench import Bench

FOLDER = Path(__file__).parents[2] / "vessels" / "poc"

pytestmark = [
    pytest.mark.gpu,
    pytest.mark.plant_run,
    pytest.mark.skipif(
        "HS_STORE_POC" not in os.environ,
        reason="needs HS_STORE_POC: the folder of a store with the kept section tables of the POC"),
]

DRIVEN = ("flap_port", "flap_stbd", "rake_port", "rake_stbd", "yaw_port", "yaw_stbd")
PROPELLERS = ("prop_port", "prop_stbd")

SETTLED_DEG = 0.02
"""The largest distance of a surface from its reference (design 6, check "Start")."""

STEP_AT = 20
"""The step of the flap step: 0.25 s at 0.0125 s."""


@pytest.fixture(scope="module")
def lag_run() -> Run:
    """The run with the six lags, `vessels/poc/plant.py`."""
    return _loaded("plant.py")


@pytest.fixture(scope="module")
def run() -> Run:
    """The run with the hydraulics."""
    return _loaded("plant_hydraulic.py")


def _loaded(name: str) -> Run:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HS_STORE", os.environ["HS_STORE_POC"])
        return load_run(FOLDER / name)


@pytest.fixture
def plant(run: Run) -> Iterator[Plant]:
    made = Plant(run)
    yield made
    made.close()


def _trim_values(run: Run) -> dict[str, float]:
    """The command of the trim by control name: rad, and rev/s for a propeller."""
    return {c.name: float(v) for c, v in run.simulator.command(run.trim).values.items()}


def _fly(plant: Plant, run: Run, steps: int, flap_step_deg: float = 0.0) -> list[StepRecord]:
    """`steps` steps with the trim command, one command for each controller period. From step
    `STEP_AT` on, both flaps have `flap_step_deg` more."""
    trim = _trim_values(run)
    moved = {**trim, **{f"flap_{side}_cmd": trim[f"flap_{side}_cmd"] + math.radians(flap_step_deg)
                        for side in ("port", "stbd")}}
    period = round(run.controller_period_s / plant.dt_s)
    records = []
    for number in range(steps):
        if number % period == 0:
            values = trim if number < STEP_AT else moved
            message = CommandMessage(plant.record.time_s, plant.record.epoch, -1, tuple(values),
                                     tuple(values.values()))
            assert plant.offer(message) is None
        record = plant.step()
        assert record.step == number + 1, record.notes
        assert "faulted" not in record.notes
        records.append(record)
    return records


def _degrees(record: StepRecord, thing: str) -> float:
    return math.degrees(record.actuators[f"{thing}.angle"])


def _command_tolerances(run: Run) -> dict[str, float]:
    """How far the commands of two trims of `run` can be apart, by control name (rad, rev/s).

    The solver stops when each solved row is within `Trim.tolerance_of` (`TOLERANCE_FRACTION` of
    `sim/trim.py`: 1e-5 of the weight, and for the moment times the largest span). So the rows of
    two trims differ by two tolerances at most, and the inverse of the Jacobian over the three free
    commands makes a command of that. A command that is pinned has the tolerance 0."""
    solved = (hs.rows.force_x, hs.rows.force_z, hs.rows.moment_y)
    controls = {c.name: c for c in run.simulator.command(run.trim).values}
    free = ("flap", "rake", "prop")   # the starboard command is tied to the port command
    jacobian = run.simulator.linearize(run.trim)
    matrix = np.array([[sum(jacobian.of(row, controls[f"{kind}_{side}_cmd"])
                            for side in ("port", "stbd")) for kind in free] for row in solved])
    rows = np.array([2.0 * run.trim.tolerance_of(row) for row in solved])
    found: dict[str, float] = {}
    for kind, bound in zip(free, np.abs(np.linalg.inv(matrix)) @ rows, strict=True):
        found[kind] = float(bound)
    return {name: found.get(name.partition("_")[0], 0.0) for name in controls}


def test_the_trim_is_that_of_the_lag_run(run: Run, lag_run: Run):
    # The trim is a steady state, and an actuator is at its command there. So the two trims solve
    # the same rows, and their values agree within the tolerance of the solver.
    trim, lag_trim = _trim_values(run), _trim_values(lag_run)
    assert set(trim) == set(lag_trim)
    tolerances = _command_tolerances(run)
    for name, tolerance in tolerances.items():
        assert abs(trim[name] - lag_trim[name]) <= tolerance, (name, tolerance)
    for handle in (hs.flight.speed, hs.flight.height, hs.flight.pitch):
        assert run.trim[handle] == lag_run.trim[handle]
    # The solved rows are within the tolerance of `trim_problem`.
    assert findings_of(run.trim).stops == ()
    assert (run.controller_period_s, run.controller_point_m, run.sea) == (
        lag_run.controller_period_s, lag_run.controller_point_m, lag_run.sea)
    # The drive is the one difference of the two runs; the propellers keep their lags.
    assert lag_run.drive is None
    kept = {act.name: act for act in lag_run.simulator.craft.actuators}
    assert set(kept) == {*DRIVEN, *PROPELLERS}
    left = {act.name: act for act in run.simulator.craft.actuators}
    assert set(left) == set(PROPELLERS)
    assert all(left[name].time_constant_s == kept[name].time_constant_s for name in left)


def test_the_six_links(run: Run, monkeypatch: pytest.MonkeyPatch):
    # The values are the table of the design, section 5.3, written here a second time. The
    # flights below do not show each fault of a link: with a swap of port and starboard, a wrong
    # sense or a small error of a lever, each angle still follows its reference.
    asked: list[tuple[Any, tuple[RodLink, ...], dict[str, float]]] = []

    def recorder(fmu: Any, links: Sequence[RodLink], **settings: Any) -> FmuDrive:
        asked.append((fmu, tuple(links), settings))
        return FmuDrive(fmu, links, **settings)

    monkeypatch.setattr("hydrosandbox.plant.fmu_drive.FmuDrive", recorder)
    assert run.drive is not None
    drive = run.drive()
    drive.close()
    assert set(drive.things) == set(DRIVEN)

    [(fmu, links, settings)] = asked
    assert Path(fmu) == FOLDER / "hydraulics" / "poc_fmu.fmu"
    failures = settings.pop("failures")
    assert settings == {"internal_step_s": 5e-5, "settle_s": 2.0}
    # +1 is P to A: the rod extends, which is - flap and + rake.
    assert {(name, mode): (one.input, one.value)
            for name, modes in failures.items() for mode, one in modes.items()} == {
        ("pump", "off"): ("pump_off_in", 1.0),
        ("flap_port_enable", "off"): ("flap_P_off_in", 1.0),
        ("flap_stbd_enable", "off"): ("flap_S_off_in", 1.0),
        ("rake_port_enable", "off"): ("rake_P_off_in", 1.0),
        ("rake_stbd_enable", "off"): ("rake_S_off_in", 1.0),
        ("yaw_port_enable", "off"): ("yaw_P_off_in", 1.0),
        ("yaw_stbd_enable", "off"): ("yaw_S_off_in", 1.0),
        ("flap_port", "valve_low"): ("flap_P_stuck_in", 1.0),
        ("flap_port", "valve_high"): ("flap_P_stuck_in", -1.0),
        ("flap_stbd", "valve_low"): ("flap_S_stuck_in", 1.0),
        ("flap_stbd", "valve_high"): ("flap_S_stuck_in", -1.0),
        ("rake_port", "valve_low"): ("rake_P_stuck_in", -1.0),
        ("rake_port", "valve_high"): ("rake_P_stuck_in", 1.0),
        ("rake_stbd", "valve_low"): ("rake_S_stuck_in", -1.0),
        ("rake_stbd", "valve_high"): ("rake_S_stuck_in", 1.0),
        ("yaw_port", "valve_low"): ("yaw_P_stuck_in", -1.0),
        ("yaw_port", "valve_high"): ("yaw_P_stuck_in", 1.0),
        ("yaw_stbd", "valve_low"): ("yaw_S_stuck_in", -1.0),
        ("yaw_stbd", "valve_high"): ("yaw_S_stuck_in", 1.0)}
    found = {link.thing: (link.prefix, link.lever_m, round(math.degrees(link.end_rad), 9),
                          link.retract_is_plus) for link in links}
    assert found == {
        "flap_port": ("flap_P", 0.14, 15.0, True),
        "flap_stbd": ("flap_S", 0.14, 15.0, True),
        "rake_port": ("rake_P", 0.98, 4.0, False),
        "rake_stbd": ("rake_S", 0.98, 4.0, False),
        "yaw_port": ("yaw_P", 0.25, 35.0, False),
        "yaw_stbd": ("yaw_S", 0.25, 35.0, False),
    }
    # The bench has a copy of the links, because this run file makes a trim when it loads.
    assert Bench(Path(fmu)).links == links


def test_the_first_step_does_not_move_the_surfaces(run: Run, plant: Plant):
    trim = _trim_values(run)
    records = _fly(plant, run, 100)
    for record in records:
        moved = {name: _degrees(record, name) - math.degrees(trim[f"{name}_cmd"])
                 for name in DRIVEN}
        assert max(map(abs, moved.values())) < SETTLED_DEG, (record.step, moved)


def test_a_flap_step_reaches_its_reference(run: Run, plant: Plant):
    # This takes the place of the check "Held steps" of the design, section 6: `Plant` cannot hold
    # the body velocities as the spike did.
    trim = _trim_values(run)
    records = _fly(plant, run, 100, flap_step_deg=5.0)
    for name in ("flap_port", "flap_stbd"):
        angles = [math.degrees(trim[f"{name}_cmd"]), *(_degrees(r, name) for r in records)]
        assert angles[-1] - angles[0] == pytest.approx(5.0, abs=SETTLED_DEG)
        rates = [(b - a) / plant.dt_s for a, b in pairwise(angles)]
        # `v_max` of the flap in the actuator sheets, 17.8 deg/s, sets the largest rate.
        assert 15.0 < max(rates) < 25.0


def test_the_flight_after_a_reset_is_bit_equal(run: Run, plant: Plant):
    def flight() -> list[tuple[Any, ...]]:
        records = [plant.record, *_fly(plant, run, 100, flap_step_deg=5.0)]
        return [(r.step, r.truth, dict(r.actuators), dict(r.drive)) for r in records]

    first = flight()
    assert first[-1][3], "the record has no signals of the drive"
    assert plant.reset().epoch == 1
    assert flight() == first


def test_the_run_with_sensors_reads_the_water_below_its_six_radars_and_the_attitude():
    run = _loaded("plant_sensors.py")
    plant = Plant(run)
    try:
        records = _fly(plant, run, 12)
    finally:
        plant.close()
    radars = {f"radar_{end}_{side}" for end in ("bow", "mid", "aft") for side in ("port", "stbd")}
    last = {sample.sensor: sample for record in records for sample in record.samples}
    assert set(last) == {*radars, "imu"}
    # 1.0 m from calm water to the body origin at pitch 0, and the radars 0.10 m above it. The
    # first five frames of an A212 have no value: it searches.
    for name in radars:
        found = [s.value for r in records for s in r.samples
                 if s.sensor == name and s.value is not None]
        assert len(found) == round(12 * plant.dt_s * 100) - 5
        assert np.mean([v.range_m for v in found]) == pytest.approx(1.10, abs=0.005), name
        assert np.mean([v.closing_ms for v in found]) == pytest.approx(0.0, abs=0.05), name
    assert last["imu"].value.vel_body_ms[0] == pytest.approx(12.86, abs=0.2)


def test_with_no_enable_the_flaps_go_to_their_low_ends_and_the_yaws_stay(
        plant: Plant, run: Run) -> None:
    """The six servo valves lose their enable in flight (hydraulic safe state design, 2027-01-01,
    section 11): their springs, and not the commands, set the spools. The end of the flaps: -9 deg,
    the low limit of the craft file. The flaps go together, so the boat does not roll."""
    _fly(plant, run, 4)
    before = plant.record
    for name in DRIVEN:
        assert plant.fail(f"{name}_enable", "off") is None
    records = _fly_on(plant, run, 160)   # 2 s
    for side in ("port", "stbd"):
        assert all(_degrees(r, f"flap_{side}") == pytest.approx(-9.0, abs=0.1)
                   for r in records[140:])
        assert _degrees(records[-1], f"rake_{side}") < _degrees(before, f"rake_{side}") - 1.0
        assert abs(_degrees(records[-1], f"yaw_{side}") - _degrees(before, f"yaw_{side}")) < 1.0
    apart = [abs(_degrees(r, "flap_port") - _degrees(r, "flap_stbd")) for r in records]
    assert max(apart) < 0.5
    w, x, y, z = records[-1].truth.quaternion_wxyz
    assert abs(math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))) < 1.0


def _fly_on(plant: Plant, run: Run, steps: int) -> list[StepRecord]:
    """`steps` more steps with the trim command."""
    values = _trim_values(run)
    records = []
    for _ in range(steps):
        record = plant.record
        if plant.dt_s * record.step % run.controller_period_s < 0.5 * plant.dt_s:
            assert plant.offer(CommandMessage(record.time_s, record.epoch, -1, tuple(values),
                                              tuple(values.values()))) is None
        records.append(plant.step())
        assert "faulted" not in records[-1].notes
    return records
