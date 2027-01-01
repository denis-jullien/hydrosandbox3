"""The report of `scripts/failure_flights.py`, on flights made by hand."""

import importlib.util
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/failure_flights.py"


@pytest.fixture(scope="module")
def script() -> Any:
    spec = importlib.util.spec_from_file_location("failure_flights", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def flight(script: Any) -> np.ndarray:
    """20 s at 12 m/s, a row each 0.1 s, height 1 m."""
    rows = np.zeros((200, len(script.FIELDS)))
    rows[:, 0] = np.arange(200) * 0.1
    rows[:, 1], rows[:, 2] = 12.0, 1.0
    return rows


def line(script: Any, rows: np.ndarray, folder: Path, capsys: Any) -> list[str]:
    (folder / "one.json").write_text(json.dumps({
        "strategy": "lqi", "motion": "straight", "failure": "prop_port:off",
        "rows": rows.tolist(), "ended": None}))
    script.report(folder)
    return [cell.strip() for cell in capsys.readouterr().out.splitlines()[-1].split("|")[1:-1]]


@pytest.mark.parametrize(("accel", "level"), [(0.20, "1"), (0.21, "2"), (0.35, "2"),
                                              (0.36, "above 2")])
def test_level_of_the_code(script: Any, accel: float, level: str) -> None:
    assert script.level_of(accel) == level


def test_values_before_the_failure_do_not_count(script: Any, tmp_path: Path, capsys: Any) -> None:
    rows = flight(script)
    rows[50:53, 6], rows[150:153, 7], rows[150, 4] = 0.9, 0.3, -5.0
    cells = line(script, rows, tmp_path, capsys)
    assert cells[2:6] == ["prop_port-off", "0.00, 0.30", "2", "-5.0 to +0.0"]
    assert cells[9] == "no"


@pytest.mark.parametrize(("column", "value", "why"), [(9, 1.0, "foil out"),
                                                      (1, 7.0, "below 7.7 m/s")])
def test_nothing_counts_after_the_boat_leaves_the_model(
        script: Any, tmp_path: Path, capsys: Any, column: int, value: float, why: str) -> None:
    rows = flight(script)
    rows[150:, column] = value
    rows[160, 6], rows[165:, 8] = 9.9, 0.1
    cells = line(script, rows, tmp_path, capsys)
    assert cells[3:5] == ["0.00, 0.00", "1"]
    assert cells[8:10] == ["6.5*", f"5.0 ({why})"]


def test_an_acceleration_of_one_step_is_named_and_not_counted(
        script: Any, tmp_path: Path, capsys: Any) -> None:
    rows = flight(script)
    rows[:, 6], rows[150, 6] = 0.1, 5.0
    assert line(script, rows, tmp_path, capsys)[3:5] == ["0.10, 0.00 + 5.00 in one step", "1"]


def test_an_impact_of_some_steps_counts(script: Any, tmp_path: Path, capsys: Any) -> None:
    rows = flight(script)
    rows[150:154, 6] = 0.2, 0.5, 0.4, 0.3
    assert line(script, rows, tmp_path, capsys)[3:5] == ["0.50, 0.00", "above 2"]


def test_the_cases_of_the_safe_state(script):
    """The engines and the safety valve follow a stuck servo valve after 0.2 s."""
    case = script.SAFE_CASES["flap_port-valve_high-safe"]
    assert script.starts(case) == [
        (10.0, ("flap_port", "valve_high")), (10.2, ("safety_valve", "open")),
        (10.2, ("prop_port", "off")), (10.2, ("prop_stbd", "off"))]
    assert script.short(case) == "flap_port-valve_high-safe"
    assert script.starts("none") == []
    assert script.starts("imu:silent") == [(10.0, ("imu", "silent"))]
    assert script.starts(script.SAFE_CASES["yaw_port-valve_low-safe"])[0] == (
        10.0, ("yaw_port", "valve_low"))
    names = [script.short(one) for one in script.SAFE["straight"]]
    assert len(set(names)) == len(names) == 10
    assert not any("stbd" in name for name in names)
