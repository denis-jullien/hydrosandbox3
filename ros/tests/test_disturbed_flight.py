"""The analysis of `ros/scripts/disturbed_flight.py` on made data (no flight, no FS2): when a boat
is lost, the seas of the cases, and the report of a flight that did not end."""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import disturbed_flight as disturbed

TARGET = 2.0


def _rows(end_s: float = 20.0) -> np.ndarray:
    """A calm flight: t, height, pitch deg, roll deg, speed, each 0.5 s."""
    t = np.arange(0.0, end_s + 0.25, 0.5)
    return np.column_stack([t, np.full_like(t, TARGET), np.zeros_like(t), np.zeros_like(t),
                            np.full_like(t, 12.9)])


def test_a_calm_flight_is_not_lost():
    assert disturbed.lost_at(_rows(), TARGET, 20.0) is None


@pytest.mark.parametrize(("column", "value", "cause"), [
    (3, 31.0, "roll"), (3, -31.0, "roll"), (2, -10.5, "pitch"), (1, TARGET + 1.01, "height"),
    (1, TARGET - 1.01, "height"), (1, math.nan, "not finite"), (4, math.inf, "not finite")])
def test_a_flight_is_lost_at_the_first_value_outside(column, value, cause):
    rows = _rows()
    rows[14, column] = value
    rows[20, 3] = 90.0
    assert disturbed.lost_at(rows, TARGET, 20.0) == (7.0, cause)


@pytest.mark.parametrize(("column", "value"), [(3, 29.0), (2, 9.5), (1, TARGET - 0.99)])
def test_a_flight_inside_the_limits_is_not_lost(column, value):
    rows = _rows()
    rows[14, column] = value
    assert disturbed.lost_at(rows, TARGET, 20.0) is None


def test_a_flight_that_ends_early_is_lost_at_its_last_row():
    assert disturbed.lost_at(_rows(18.0), TARGET, 20.0) == (18.0, "ended early")


def test_the_seas_of_the_poc_are_in_the_range_of_jonswap():
    cases = disturbed.VESSELS["poc"].cases
    assert cases["h15_2"].sea == (1.5, 6.12, 2)
    seas = [case.sea for case in cases.values() if case.sea]
    assert len(seas) == 22
    assert {sea[2] for name, case in cases.items() if name.startswith("h10_")
            and (sea := case.sea)} == {1, 2, 3, 4, 5, 6}
    assert all(3.6 <= period / math.sqrt(height) <= 5.0 for height, period, _ in seas)


def test_the_speed_cases_start_their_span_after_the_change_of_speed():
    case = disturbed.VESSELS["poc"].cases["kt29_1"]
    assert case.sets == (("speed", pytest.approx(29 * 1852 / 3600), 6.0),)
    assert (case.seconds, case.from_s) == (60.0, 30.0)


def _log(folder: Path, label: str, end_s: float) -> None:
    """A made plant log with an epoch 0, then an epoch 1 to `end_s`, rolling over at the end."""
    def lines_at(t: float) -> dict[str, float]:
        """A point above the sea from 8.0 s, then from 9.0 s the foil above the plane."""
        if t > 8.95:
            return {"foil_cuts_surface": 0.0, "section_flap": 1.0}
        return {"points_above_sea": 3.0} if t > 7.95 else {"section_flap": 1.0}

    lines = []
    for t in (0.0, 0.1, *np.arange(0.0, end_s, 0.1)):
        half = math.radians(40.0 if t > end_s - 1.0 else 0.0) / 2.0
        lines.append(json.dumps([
            float(t), 0.0, 0.0, lines_at(float(t)),
            {"flap_port": [14.98 if t > 8.95 else 1.0, 0.02 if t > 8.95 else 10.0]},
            [0.0, 0.0, -TARGET], [math.cos(half), math.sin(half), 0.0, 0.0], 12.9]))
    (folder / f"hull_{label}.jsonl").write_text("\n".join(lines) + "\n")
    (folder / f"case_{label}.json").write_text(json.dumps({"controller_point_m": [0, 0, 0]}))


def test_the_report_has_the_row_of_a_flight_with_no_result_file(tmp_path, capsys):
    _log(tmp_path, "h20_1", 12.0)
    disturbed.report("poc", ["h20_1"], [True], tmp_path)
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if line.startswith("| h20_1 | 11.1 s, roll"))
    cells = [cell.strip() for cell in line.split("|")[1:-1]]
    assert cells[2] == "8.0 s, 33 %"      # 40 of 120 steps, of the two kinds of lines
    assert cells[3] == "flap_port 25 %"   # 30 of 120 steps
    assert cells[4:] == ["no result", "no result"]


def test_a_flight_with_no_file_at_all_is_named(tmp_path, capsys):
    disturbed.report("poc", ["h20_1"], [True], tmp_path)
    assert "| h20_1 | no flight |" in capsys.readouterr().out


def test_a_store_with_no_hull_tables_stops_the_flights(tmp_path, monkeypatch):
    # The other cases would stop at the same place, with "no flight" as the only word about it.
    def gate(command, stdout, **_):
        stdout.write("[plant-1] MissingHullTables: " + disturbed.NO_HULL_TABLES + "\n")
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(disturbed.subprocess, "run", gate)
    with pytest.raises(SystemExit, match="no tables of the hulls"):
        disturbed.fly("poc", "push", "push", tmp_path, "lqi")


SLOW = ("tuning.observer.time_constant", 10.0, 0.5)


def test_a_set_goes_to_the_gate_after_those_of_the_case(tmp_path, monkeypatch):
    commands = []

    def gate(command, **_):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(disturbed.subprocess, "run", gate)
    assert disturbed.fly("poc", "push", "push", tmp_path, "mpc", (SLOW,))
    given = [commands[0][i + 1] for i, word in enumerate(commands[0]) if word == "--set"]
    assert given == ["height=2.32875@6", "tuning.observer.time_constant=10.0@0.5"]


def test_a_set_of_a_name_that_the_case_sets_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="push sets height itself"):
        disturbed.fly("poc", "push", "push", tmp_path, "mpc", (("height", 2.5, 7.0),))


@pytest.mark.parametrize("answer", ["refused: no tunable 'x'", "no answer"])
def test_a_set_that_the_node_does_not_take_stops_the_flights(answer, tmp_path, monkeypatch):
    # Else the flight is one of the built value with the name of another.
    def gate(command, stdout, **_):
        stdout.write(f"set tuning.x=1@0.5: {answer}\nholds True, sets_done False\n")
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(disturbed.subprocess, "run", gate)
    with pytest.raises(SystemExit, match=answer):
        disturbed.fly("poc", "start", "start", tmp_path, "mpc", (("tuning.x", 1.0, 0.5),))


def test_the_calm_cases_of_the_poc():
    cases = disturbed.VESSELS["poc"].cases
    assert (cases["start"].sets, cases["start"].seconds) == ((), 60.0)
    assert cases["speed"].sets == (("speed", pytest.approx(27 * 1852 / 3600), 20.0),)
    assert (cases["speed"].sea, cases["speed"].seconds) == (None, 60.0)


@pytest.mark.parametrize(("done", "shown"), [(True, "| start |"),
                                             (False, "| start (a set was not taken) |")])
def test_the_report_marks_a_flight_with_a_set_that_was_not_taken(done, shown):
    result = {"sets_done": done, "commands": {"instants_with_no_command_count": 0},
              "ticks": {"no_command_count": 0, "not_accepted": 0}}
    flight = disturbed.Flight(result, _rows(), np.zeros((4, 4)), {})
    assert disturbed._kept_row("start", flight, TARGET, 20.0).startswith(shown)


def test_the_boat_with_sensors_flies_the_cases_of_the_poc(tmp_path, monkeypatch):
    sent = {}

    def ran(command, **_):
        sent["command"] = command
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", ran)
    assert disturbed.VESSELS["poc_sensors"].cases is disturbed.VESSELS["poc"].cases
    assert disturbed.VESSELS["poc_sensors"].run != disturbed.VESSELS["poc"].run
    disturbed.fly("poc_sensors", "beam_1", "beam_1", tmp_path, "mpc_waves")
    command = sent["command"]
    assert command[command.index("--vessel") + 1] == "poc_sensors"


def test_the_seas_from_the_side_and_from_behind():
    cases = disturbed.VESSELS["poc"].cases
    assert [cases[name].from_deg for name in ("h05_1", "beam_1", "follow_1")] == [0.0, 90.0, 180.0]
    assert cases["beam_1"].sea == cases["follow_1"].sea == cases["h05_1"].sea
