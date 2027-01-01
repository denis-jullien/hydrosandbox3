"""The record of the POC hydraulics, `scripts/poc_hydraulics_record.py` (POC hydraulics design 6,
`docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`; plan task 6).

The craft is the frozen typed MiniPOC of `test_drive.py`, with a test drive that has the names of
the supply signals of the POC FMU. The gate file is made here from a `Plant` in lockstep, with 20
commands, in the form of `series` of `ros/scripts/vessel_loop_gate.py` (`first-loop`). The script
is loaded as a module, as `test_identification_record.py` does."""

import copy
import importlib.util
import json
import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

import numpy as np
import pytest
import test_drive
from built_crafts import typed_project
from lag_drive import DriveMaker, LagDrive

import hydrosandbox as hs
from hydrosandbox.plant import CommandMessage, DriveStep, Plant, Run, StepRecord
from hydrosandbox.plant.drive import NO_LAWS, LoadLaw

pytestmark = pytest.mark.gpu

SCRIPT = Path(__file__).parents[2] / "scripts" / "poc_hydraulics_record.py"
SIX = test_drive.SIX
COMMANDS = 20
PERIOD_S = 0.02
SETTLE_S = 0.1
SET_AT_S = 0.3
YIELD = 1e-6
"""The angle in rad that a load of 1 N m adds in a step of the test drive (a test value)."""


class SupplyDrive(LagDrive):
    """`LagDrive` whose angles move with the loads, with the supply signals of the POC FMU. The
    signals are a function of the count of steps (test values)."""

    def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
        return DriveStep(super().start(angles, loads).angles, self._signals())

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float,
             laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
        super().step(references, loads, dt_s)
        self.angles = {n: a + YIELD * dt_s * loads[n] for n, a in self.angles.items()}
        return DriveStep(self.angles, self._signals())

    def _signals(self) -> dict[str, float]:
        n = len(self.steps)
        return {"p_junction": 250e5 - 1e5 * (7 * n % 37), "p_pump": 251e5, "p_acc": 249e5 + n,
                "q_pump": 1e-5 * (n % 31), "q_relief": 0.0}


class Flown(NamedTuple):
    """A flight of the test: its run, the maker of its drives, the records of its steps from step
    0, and its gate file."""

    run: Run
    maker: DriveMaker[SupplyDrive] | None
    records: list[StepRecord]
    gate: dict[str, Any]


@pytest.fixture(scope="module")
def script() -> Any:
    spec = importlib.util.spec_from_file_location("poc_hydraulics_record", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _flown(run: Run, maker: DriveMaker[SupplyDrive] | None, path: str) -> Flown:
    """Fly epoch 1 of `run` in lockstep with 20 commands and one that does not fly."""
    dt_s = run.simulator.solve.dt_s
    period = round(run.controller_period_s / dt_s)
    base = {c.name: float(v) for c, v in run.simulator.command(run.trim).values.items()}
    plant = Plant(run, lockstep=True)
    plant.reset()
    records, commands = [plant.record], []
    for i in range(COMMANDS + 1):
        record = plant.record
        # The order of the names is not that of the craft: the script must read by name.
        values = dict(reversed(base.items())) | {
            "flap_port_cmd": base["flap_port_cmd"] + 0.05 * math.sin(1.3 * i),
            "rake_stbd_cmd": base["rake_stbd_cmd"] + (0.01 if i == 7 else 0.0)}
        commands.append([record.step, list(values), list(values.values())])
        if i == COMMANDS:
            break
        assert plant.offer(CommandMessage(record.time_s, 1, record.step, tuple(values),
                                          tuple(values.values()))) is None
        records += [plant.step() for _ in range(period)]
    plant.close()
    truth = [[r.step, list(r.truth.position_ned_m), list(r.truth.quaternion_wxyz),
              list(r.truth.velocity_body_ms), list(r.truth.rate_body_rads),
              list(r.command.values()), round(r.time_s * 1e9), r.epoch, int(r.command_active),
              list(r.command)] for r in records]
    gate = {"vessel": "test", "strategy": "test", "label": "made", "run": path, "holds": True,
            "dt_s": dt_s, "period_s": run.controller_period_s, "steps": len(records) - 1,
            "settle_s": SETTLE_S, "setpoint": {},
            "sets": [{"name": "height", "value": 1.0, "at_s": SET_AT_S}],
            "series": {"truth": truth, "command": commands}}
    return Flown(run, maker, records, json.loads(json.dumps(gate)))


@pytest.fixture(scope="module")
def run_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The path of the run file in the gate file; the tests give the run in place of it."""
    path = tmp_path_factory.mktemp("run") / "run.py"
    path.write_text("")
    return path


@pytest.fixture(scope="module")
def driven(run_path: Path) -> Flown:
    made = test_drive._made(typed_project("minipoc").craft.without_actuators(*SIX))
    maker = DriveMaker(lambda: SupplyDrive(SIX))
    return _flown(Run(*made, controller_period_s=PERIOD_S, drive=maker), maker, str(run_path))


@pytest.fixture(scope="module")
def lagged(run_path: Path) -> Flown:
    made = test_drive._made(typed_project("minipoc").craft)
    return _flown(Run(*made, controller_period_s=PERIOD_S), None, str(run_path))


def _main(script: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flown: Flown,
          *more: str, gate: dict[str, Any] | None = None, run: str | None = None) -> int:
    """The exit code of the script for the gate file (`gate`: a changed one), in `tmp_path`."""
    monkeypatch.setattr(script, "load_run", lambda _path: flown.run)
    file = tmp_path / "gate.json"
    file.write_text(json.dumps(flown.gate if gate is None else gate))
    return script.main([str(file), "--run", run or flown.gate["run"], "--out",
                        str(tmp_path / "out"), *more])


def _table(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "out" / "table.json").read_text())


def _angles(flown: Flown, thing: str) -> np.ndarray:
    return np.degrees([r.actuators[f"{thing}.angle"] for r in flown.records])


@pytest.mark.parametrize("kind", ["driven", "lagged"])
def test_the_table_has_the_largest_rates_of_the_records(script, monkeypatch, tmp_path, request,
                                                        kind):
    flown = request.getfixturevalue(kind)
    assert _main(script, monkeypatch, tmp_path, flown) == 0
    table = _table(tmp_path)
    assert set(table["things"]) == set(SIX) | {
        n.removesuffix(".angle") for n in flown.records[0].actuators if n.endswith(".angle")}
    for thing in SIX:
        angle, row = _angles(flown, thing), table["things"][thing]
        for key, n in (("one_step", 1), ("one_period", 4)):
            rates = (angle[n:] - angle[:-n]) / (n * 0.005)
            for sign, rate in (("plus", rates.max()), ("minus", rates.min())):
                got = row["largest_rate_reached"][key][sign]
                if rate * (1 if sign == "plus" else -1) <= 0.0:
                    assert got is None
                    continue
                assert got["rate_deg_s"] == pytest.approx(rate, rel=1e-9), (thing, key, sign)
                assert got["to_step"] - got["from_step"] == n
                at = got["to_step"]
                assert (angle[at] - angle[at - n]) / (n * 0.005) == pytest.approx(rate, rel=1e-9)
    fast = table["things"]["flap_port"]["largest_rate_reached"]["one_step"]["plus"]
    assert fast["rate_deg_s"] > 1.0


def test_a_largest_rate_has_its_load_its_command_step_and_its_pressure(script, monkeypatch,
                                                                       tmp_path, driven):
    assert _main(script, monkeypatch, tmp_path, driven) == 0
    row = _table(tmp_path)["things"]["flap_port"]
    records = driven.records
    for key in ("one_step", "one_period"):
        got = row["largest_rate_reached"][key]["plus"]
        first, last = got["from_step"], got["to_step"]
        loads = [r.drive["load.flap_port"] for r in records[first + 1:last + 1]]
        assert got["load_nm"] == pytest.approx(np.mean(loads))
        assert got["load_range_nm"] == [min(loads), max(loads)]
        assert got["load_direction"] == ("with the motion" if np.mean(loads) > 0
                                         else "against the motion")
        assert got["lowest_junction_pressure_bar"] == pytest.approx(
            min(r.drive["p_junction"] for r in records[first:last + 1]) / 1e5)
        command = [math.degrees(r.command["flap_port_cmd"]) for r in records]
        instants = sorted({(k - 1) // 4 * 4 for k in range(first + 1, last + 1)})
        assert [c["at_step"] for c in got["command_steps"]] == instants
        for c in got["command_steps"]:
            assert c["change_deg"] == pytest.approx(
                command[c["at_step"] + 1] - command[c["at_step"]])
        assert got["before_settle"] is (last < 20)
    given = [r.drive["load.flap_port"] for r in records[1:]]
    assert row["load_range_nm"] == [min(given), max(given)]
    off = [math.degrees(r.actuators["flap_port.angle"] - r.command["flap_port_cmd"])
           for r in records[1:]]
    worst = row["largest_difference_to_reference"]
    assert abs(worst["difference_deg"]) == pytest.approx(max(abs(v) for v in off))
    assert worst["difference_deg"] == pytest.approx(off[worst["step"] - 1])


def test_the_load_of_a_rate_is_the_load_of_its_own_step(script):
    """A flight made by hand: periods of 2 steps of 0.1 s. The surface moves 1 deg in step 3 (from
    the end of step 2) and 0.5 deg back in step 6."""
    angle = np.array([0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.5])
    reference = np.array([0.0, 0.0, 0.0, 2.0, 2.0, 0.25, 0.25])
    loads = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0]   # record k: the load in step k
    pressures = [200e5, 199e5, 198e5, 150e5, 197e5, 190e5, 196e5]
    records = [SimpleNamespace(drive={"load.x": n, "p_junction": p})
               for n, p in zip(loads, pressures, strict=True)]
    flight = script.Flight(records, 2, 0.1)
    up = script._reached("x", angle, reference, 1, 1, flight, 0.4)
    assert (up["from_step"], up["to_step"], up["load_nm"]) == (2, 3, 13.0)
    assert up["rate_deg_s"] == pytest.approx(10.0) and up["before_settle"] is True
    assert up["load_direction"] == "with the motion"
    assert up["lowest_junction_pressure_bar"] == pytest.approx(150.0)
    assert up["command_steps"] == [{"at_step": 2, "change_deg": 2.0}]
    down = script._reached("x", angle, reference, 2, -1, flight, 0.4)
    assert (down["from_step"], down["to_step"], down["load_nm"]) == (4, 6, 15.5)
    assert down["load_range_nm"] == [15.0, 16.0] and down["before_settle"] is False
    assert down["load_direction"] == "against the motion"
    assert down["lowest_junction_pressure_bar"] == pytest.approx(190.0)
    assert down["command_steps"] == [{"at_step": 4, "change_deg": -1.75}]
    assert down["difference_at_the_start_deg"] == -0.75


def test_the_load_in_a_record_is_the_load_that_its_step_flew(driven):
    drive = driven.maker.made[2]   # `Run` makes one, the start of the plant one, its reset one
    assert len(drive.steps) == len(driven.records) - 1
    for record, (_, loads, _) in zip(driven.records[1:], drive.steps, strict=True):
        assert {n: record.drive[f"load.{n}"] for n in SIX} == loads


def test_the_settled_part_ends_at_the_first_set(script, monkeypatch, tmp_path, driven):
    assert _main(script, monkeypatch, tmp_path, driven) == 0
    table = _table(tmp_path)
    assert table["settled_part"]["steps"] == [20, 60]
    angle = _angles(driven, "flap_port")[20:61]
    ripple = np.array([angle[k] - np.mean(angle[k - 2:k + 3]) for k in range(2, len(angle) - 2)])
    # A period of 4 steps: the mean of 5 samples is the first odd count that is not below it.
    got = table["things"]["flap_port"]["settled_part"]
    assert got["ripple_peak_to_peak_deg"] == pytest.approx(np.ptp(ripple))
    assert got["largest_rate_one_step_deg_s"] == pytest.approx(
        np.abs(np.diff(angle)).max() / 0.005)
    # The commands of the instants 16 to 56 fly in the steps 17 to 60.
    command = np.degrees([driven.records[k].command["flap_port_cmd"] for k in range(20, 61, 4)])
    assert got["command_change_rms_deg"] == pytest.approx(
        np.sqrt(np.mean(np.diff(command) ** 2)))
    assert got["largest_command_change_deg"] == pytest.approx(np.abs(np.diff(command)).max())
    early = copy.deepcopy(driven.gate)
    early["sets"][0]["at_s"] = 0.05
    assert _main(script, monkeypatch, tmp_path, driven, gate=early) == 0
    table = _table(tmp_path)
    assert table["settled_part"]["steps"] is None and table["settled_part"]["reason"]
    assert table["things"]["flap_port"]["settled_part"] is None


def test_the_supply_has_its_lowest_pressure_and_its_largest_flow(script, monkeypatch, tmp_path,
                                                                 driven, capsys):
    assert _main(script, monkeypatch, tmp_path, driven) == 0
    supply = _table(tmp_path)["supply"]
    pressures = [r.drive["p_junction"] for r in driven.records]
    assert supply["lowest_pressure"]["p_junction"] == {
        "bar": pytest.approx(min(pressures) / 1e5), "step": int(np.argmin(pressures)),
        "time_s": pytest.approx(int(np.argmin(pressures)) * 0.005)}
    part = pressures[20:61]
    assert supply["settled_part"]["p_junction"] == {
        "lowest_bar": pytest.approx(min(part) / 1e5), "mean_bar": pytest.approx(np.mean(part) / 1e5)}
    flows = [r.drive["q_pump"] for r in driven.records]
    assert supply["settled_part"]["q_pump"] == {
        "largest_l_min": pytest.approx(max(flows[20:61]) * 6e4),
        "mean_l_min": pytest.approx(np.mean(flows[20:61]) * 6e4)}
    assert supply["largest_flow"]["q_pump"]["l_min"] == pytest.approx(max(flows) * 6e4)
    assert supply["largest_flow"]["q_relief"] == {"l_min": 0.0, "step": None, "time_s": None}
    assert "largest q_relief: 0.00 l/min in all steps" in capsys.readouterr().out


def test_a_run_with_no_drive_has_no_loads_and_no_supply(script, monkeypatch, tmp_path, lagged,
                                                        capsys):
    assert _main(script, monkeypatch, tmp_path, lagged) == 0
    table = _table(tmp_path)
    assert table["drive"] is False
    assert "supply" not in table and "no drive" in table["absent"]
    text = json.dumps(table["things"])
    assert "load" not in text and "pressure" not in text
    assert table["things"]["flap_port"]["largest_rate_reached"]["one_step"]["plus"]
    assert "absent" in capsys.readouterr().out


@pytest.mark.parametrize(("field", "name"), [(1, "position_ned_m[2]"), (4, "rate_body_rads[2]")])
def test_one_changed_bit_of_a_true_state_stops_the_script(script, monkeypatch, tmp_path, driven,
                                                          capsys, field, name):
    gate = copy.deepcopy(driven.gate)
    value = gate["series"]["truth"][33][field][2]
    gate["series"]["truth"][33][field][2] = math.nextafter(value, math.inf)
    assert _main(script, monkeypatch, tmp_path, driven, gate=gate) == 1
    error = capsys.readouterr().err
    assert "step 33" in error and name in error
    assert not (tmp_path / "out" / "table.json").exists()


def test_a_command_that_did_not_fly_stops_the_script(script, monkeypatch, tmp_path, driven,
                                                     capsys):
    gate = copy.deepcopy(driven.gate)
    at = gate["series"]["truth"][33][9].index("flap_port_cmd")
    gate["series"]["truth"][33][5][at] += 1e-3
    assert _main(script, monkeypatch, tmp_path, driven, gate=gate) == 1
    error = capsys.readouterr().err
    assert "step 33" in error and "flap_port_cmd" in error


def test_a_file_that_the_script_cannot_fly_is_refused(script, monkeypatch, tmp_path, driven,
                                                      lagged, capsys):
    other = tmp_path / "other.py"
    other.write_text("")

    def refused(words: str, *more: str, flown: Flown = driven, gate: Any = None,
                run: str | None = None) -> None:
        assert _main(script, monkeypatch, tmp_path, flown, *more, gate=gate, run=run) == 2
        assert words in capsys.readouterr().err
        assert not (tmp_path / "out" / "table.json").exists()

    refused("run file", run=str(other))
    gate = copy.deepcopy(driven.gate)
    del gate["series"]["truth"][12]
    refused("step 12", gate=gate)
    gate = copy.deepcopy(driven.gate)
    del gate["series"]["command"][3]
    refused("step 12", gate=gate)
    gate = copy.deepcopy(driven.gate)
    gate["series"] = {"command": [[0, 0.1]]}
    refused("first-loop", gate=gate)
    gate = copy.deepcopy(driven.gate)
    for key in ("run", "dt_s", "period_s", "settle_s", "sets", "series"):
        refused(key, gate={k: v for k, v in driven.gate.items() if k != key}, run=str(other))
    gate |= {"dt_s": 0.01, "period_s": 0.04}
    refused("dt_s", gate=gate)
    refused("no drive", "--load-hold", flown=lagged)


def test_the_load_hold_replays_the_flight(script, monkeypatch, tmp_path, driven):
    assert driven.maker is not None
    before = len(driven.maker.made)
    assert _main(script, monkeypatch, tmp_path, driven, "--load-hold") == 0
    hold = _table(tmp_path)["load_hold"]
    # The drives of the plant (its start and its reset), then the three replays.
    held, exact, linear = driven.maker.made[before + 2:]
    records = driven.records
    steps = len(records) - 2  # the load at the end of the last step is not in a record
    assert hold["steps"] == steps and hold["replay_is_the_flight"] is True
    assert [len(d.steps) for d in (held, exact, linear)] == [steps, 5 * steps, 5 * steps]
    assert all(d.closed == 1 for d in (held, exact, linear))
    for d in (held, exact, linear):
        assert d.starts[0][1] == {n: records[0].drive[f"load.{n}"] for n in SIX}
    k = 9  # the step from record 8 to record 9
    a, b = (records[i].drive["load.flap_port"] for i in (k, k + 1))
    assert a != b
    got = [loads["flap_port"] for _, loads, _ in linear.steps[5 * (k - 1):5 * k]]
    assert got == pytest.approx([a + (b - a) * (j + 0.5) / 5 for j in range(5)])
    assert [r["flap_port"] for r, _, _ in linear.steps[5 * (k - 1):5 * k]] == [
        records[k].command["flap_port_cmd"]] * 5
    assert {loads["flap_port"] for _, loads, _ in exact.steps[5 * (k - 1):5 * k]} == {a}
    assert all(dt_s == pytest.approx(0.001) for _, _, dt_s in linear.steps)
    row = hold["things"]["flap_port"]
    assert row["linear_loads"]["largest_difference_deg"] > 0.0
    assert row["linear_loads"]["largest_difference_of_the_period_mean_deg"] <= row[
        "linear_loads"]["largest_difference_deg"]
    assert "phase" in hold["what"]


class PortDrive(LagDrive):
    """`LagDrive` with the port pressures of the POC FMU (test values). pB of the port flap is
    0.5 bar for 30 successive steps of 1 ms. pA of the port rake has 2 bar peak to peak at 100 Hz."""

    def start(self, angles: Mapping[str, float], loads: Mapping[str, float]) -> DriveStep:
        return DriveStep(super().start(angles, loads).angles, self._ports())

    def step(self, references: Mapping[str, float], loads: Mapping[str, float],
             dt_s: float,
             laws: Mapping[str, LoadLaw] = NO_LAWS) -> DriveStep:
        return DriveStep(super().step(references, loads, dt_s).angles, self._ports())

    def _ports(self) -> dict[str, float]:
        n = len(self.steps)
        ports = {f"{kind}_{side}_{port}": 100e5 for kind in ("flap", "rake", "yaw")
                 for side in "PS" for port in ("pA", "pB")}
        ports["rake_P_pA"] += 1e5 * math.sin(2.0 * math.pi * 0.1 * n)
        if 600 < n <= 630:
            ports["flap_P_pB"] = 0.5e5
        return ports


def test_the_cylinders_show_a_low_pressure_and_a_fast_ripple(script, driven):
    names = ("flap_port", "rake_port")
    maker = DriveMaker(lambda: PortDrive(names))
    # 1.1 s of constant loads and commands. At the last 50 steps the rake is asked for -3.9 deg.
    base = driven.records[1]
    ports = PortDrive(names)._ports()
    loads = {"load.flap_port": -1000.0, "load.rake_port": 0.0}
    low = dict(base.command) | {"rake_port_cmd": math.radians(-3.9)}
    records = [replace(base, step=k, command=low if k > 170 else base.command, actuators={
        "flap_port.angle": 0.0, "rake_port.angle": 0.0}, drive=ports | loads)
        for k in range(221)]
    craft = SimpleNamespace(thing=lambda name: SimpleNamespace(
        command=SimpleNamespace(name=f"{name}_cmd"), limits_rad=(-1.0, 1.0)))
    run = SimpleNamespace(simulator=SimpleNamespace(craft=craft), drive=maker)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(script, "travel_of", lambda thing: thing.limits_rad)
        table = script.cylinders(run, script.Flight(records, 4, 0.005))
    drive = maker.made[-1]
    assert len(drive.steps) == 1100 and drive.closed == 1
    flap, rake = table["things"]["flap_port"], table["things"]["rake_port"]
    assert flap["pb"]["lowest_bar"] == pytest.approx(0.5)
    assert flap["pb"]["time_s"] == pytest.approx(0.601)
    assert flap["pb"]["longest_below_s"] == pytest.approx(0.030)
    assert flap["pa"]["longest_below_s"] == 0.0
    # The records have 100 bar at each step.
    assert flap["largest_pressure_difference_to_flight_bar"] == pytest.approx([0.0, 99.5])
    assert rake["ripple"]["cycle_hz"] == pytest.approx(100.0, abs=3.0)
    assert rake["ripple"]["cycle_n"] == pytest.approx(2e5 * math.pi / 4 * 44e-3**2, rel=0.1)
    # The force of the load is not in the test pressures, so the off balance shows it.
    area_a, area_b = (math.pi / 4 * d for d in (74e-3**2, 74e-3**2 - 25.4e-3**2))
    # The last second has the 30 steps of the low pB.
    assert flap["last_off_balance_n"] == pytest.approx(
        100e5 * (area_a - area_b) + 0.030 * 99.5e5 * area_b + 1000.0 / 0.14)
    assert rake["near_end_s"][0] > 0.0 and flap["near_end_s"] == [0.0, 0.0]


def test_the_cylinders_need_the_port_pressures(script, monkeypatch, tmp_path, driven, capsys):
    assert _main(script, monkeypatch, tmp_path, driven, "--cylinders") == script.REFUSED
    assert "--cylinders" in capsys.readouterr().err


def test_the_references_of_the_replay_are_limited_to_the_travel(script, driven):
    things = {n: driven.run.simulator.craft.thing(n) for n in SIX}
    low, high = things["flap_port"].limits_rad
    command = dict(driven.records[1].command) | {"flap_port_cmd": high + 1.0}
    assert script.references_of(things, command)["flap_port"] == high
    command["flap_port_cmd"] = low - 1.0
    assert script.references_of(things, command)["flap_port"] == low
    assert isinstance(things["flap_port"], hs.Flap)


def test_a_run_file_of_another_checkout_is_the_same_run_file(script):
    here = script.ROOT / "vessels" / "poc" / "plant.py"
    assert script._named(Path("/other/hs/vessels/poc/plant.py")) == script._named(here)
    assert script._named(here.with_name("plant_hydraulic.py")) != script._named(here)


def test_the_exchange_is_a_whole_part_of_the_plant_step(script):
    assert script.exchange_of(0.01, "--cylinders") == (1e-3, 10)
    assert script.exchange_of(0.0125, "--cylinders") == (5e-4, 25)   # 12 parts of 1 ms lose time
    with pytest.raises(script.Stop, match="whole count"):
        script.exchange_of(0.0123, "--cylinders")
