"""The record of the lift corrections, `docs/validation/lift.json` (lift-corrections design 6.4,
checks C4 to C11; decision D5 for the bands). No case runs: the test reads the file.

The bands that exist: C6 (the twins of the two engines) `RUN_BAND`, 1e-4; C8 (the MiniPOC
`sim.advance` median at 6 m/s, with part A and with part B) 4 ms. C4, C5, C9, C10 and C11 are
records with no band. C7 records the residual of part B of each flight and its faults. C10
(`wadlin1955`, the foil of aspect ratio 10) and C11 (`grumman1965`, the 64A309 section with a
25 % flap) compare with data read again from the corpus figures: the test checks that the data
files have their calibration and points, and that the record blocks are finite. Each part keeps
the run (commit, date) that made it. `scripts/validate_lift.py` makes the file and the page
`docs/validation/lift.md`.
"""

import json
import math

import pytest

from scripts.validate_lift import (
    PAGE,
    PARTS,
    RECORD,
    STALL_TEXTS,
    STEP_GATE_MS,
    TWIN_BAND,
    page,
)


def _record() -> dict:
    return json.loads(RECORD.read_text())


def test_the_record_has_each_part():
    record = _record()
    missing = set(PARTS) - set(record)
    assert not missing, f"the record has no {sorted(missing)}: run scripts/validate_lift.py"
    assert "version" not in record, "the run is kept in each part, not for the whole file"
    for part in PARTS:
        assert record[part]["version"]["commit"] and record[part]["version"]["date"], part


def test_the_page_is_made_from_the_record():
    assert PAGE.read_text() == page(_record()), (
        "docs/validation/lift.md is not current: run "
        "`pixi run python scripts/validate_lift.py --page`")


def test_c6_the_twins_are_inside_the_run_band():
    c6 = _record()["c6"]
    assert c6["exit_code"] == 0
    assert len(c6["cases"]) == 8, sorted(c6["cases"])
    for name, case in c6["cases"].items():
        assert case["force"] <= TWIN_BAND and case["moment"] <= TWIN_BAND, (name, case)


def test_c8_the_minipoc_step_is_under_the_gate_with_each_mode():
    c8 = _record()["c8"]
    for mode in ("factors", "coupled"):
        p50 = c8[mode]["cases"]["minipoc 6 m/s"]["percentiles"]["p50"]
        assert p50 < STEP_GATE_MS, (mode, p50)
        assert set(c8[mode]["cases"]) == {"minipoc 6 m/s", "boat 6 m/s", "kitefoil 4 m/s"}


def test_c7_the_flights_have_no_fault_and_their_residuals_are_recorded():
    c7 = _record()["c7"]
    flights = c7["flights"]
    assert set(flights) == {"boat release", "boat kick", "boat controller", "minipoc release",
                            "minipoc kick"}
    for name, trim in c7["trims"].items():
        assert "controller_error" not in trim, name
    for name, flight in flights.items():
        assert flight["faults"] == 0, name
        assert flight["steps_done"] == flight["steps"], name
        residual = flight["residual"]
        assert len(residual) == flight["steps"], name
        assert all(math.isfinite(value) for value in residual), name
        assert flight["residual_max"] == max(residual), name


def test_c4_the_coupled_cases_have_their_residual():
    for craft, cases in _record()["c4"]["crafts"].items():
        assert cases, craft
        for label, case in cases.items():
            assert math.isfinite(case["coupled"]["residual"]), (craft, label)


def test_r22_the_coupled_kitefoil_trims_from_zero_are_recorded():
    trims = _record()["axis"]["trims"]
    assert {"coupled 4 m/s", "coupled 5 m/s", "factors 4 m/s", "factors 5 m/s"} <= set(trims)
    for trim in trims.values():
        assert 0.0 < trim["elevator_deg"] < 20.0


def test_c9_the_coupled_residuals_are_recorded_and_finite():
    c9 = _record()["c9"]
    for transition in ("tripped", "free"):
        rows = c9[transition]["coupled"]
        assert len(rows) == len(c9["tank"]), transition
        for row in rows:
            assert math.isfinite(row["residual"]), transition


def test_the_limit_of_part_b_past_stall_is_recorded_and_the_coupled_runs_stay_attached():
    """Design 6.3: B is shown in attached flow only and the record states the limit (the
    `stall` part, task 6 probe with `omega` 1). The coupled runs of C7 (each line of each step
    of a flight, `_fly`) and of C9 have no stall line of `DragCheck`."""
    record = _record()
    probe = record["stall"]["probe"]
    assert probe["omega"] == 1.0 and probe["converged"] is False
    assert 0.0 < probe["march_residual_low"] < probe["march_residual_high"]
    assert "not kept for ever" in probe["source"]
    lines = [line for flight in record["c7"]["flights"].values() for line in flight["health"]]
    lines += [line for trim in record["c7"]["trims"].values() for line in trim["health"]]
    lines += [line for setting in ("tripped", "free")
              for row in record["c9"][setting]["coupled"] for line in row["health"]]
    assert not [line for line in lines if any(text in line for text in STALL_TEXTS)]


WADLIN = RECORD.parents[2] / "tests" / "validation" / "data" / "wadlin1955_ar10.json"
GRUMMAN = RECORD.parents[2] / "tests" / "validation" / "data" / "grumman1965_64a309_flap.json"
WADLIN_CRAFT = RECORD.parents[2] / "tests" / "data" / "crafts" / "wadlin_ar10.py"


def _finite(values) -> bool:
    return all(isinstance(v, float | int) and math.isfinite(v) for v in values)


def test_c10_the_three_modes_give_a_finite_slope_and_zero_lift_angle_at_each_speed():
    c10 = _record()["c10"]
    assert c10["table"]["key"] and c10["table"]["digest"]
    for run in ("lattice", "factors tripped", "factors free", "coupled tripped", "coupled free"):
        speeds = c10["runs"][run]["speeds"]
        assert len(speeds) == len(c10["speeds_fps"]), run
        for speed in speeds:
            assert _finite([speed["re"], speed["slope_per_deg"], speed["alpha0_deg"],
                            *speed["cl"]]), (run, speed["speed_fps"])
            assert isinstance(speed["notes"], list), (run, speed["speed_fps"])
        if run.startswith("coupled"):
            assert _finite([s["residual_max"] for s in speeds]), run
    assert set(c10["fig_10"]) == set(c10["runs"])
    assert set(c10["fig_7b"]) == set(c10["runs"])
    # Stage 5 (free-surface plan task 12): the runs have the wave part at 3.84 chords; the
    # estimate of wadlin1955 eq. (9) is not in the record.
    assert c10["free_surface"]["setting"] == "wave"
    assert c10["free_surface"]["depth_c"] == 3.84
    assert c10["free_surface"]["wave_table_key"]
    assert all("difference_with_a2_over_a1" not in run["slope"] for run in c10["fig_10"].values())


def test_c10_c11_the_data_files_have_two_ticks_per_axis_and_their_points():
    wadlin = json.loads(WADLIN.read_text())
    assert len(wadlin["table_i"]["upper"]) == len(wadlin["table_i"]["lower"]) == 25
    for panel in ("slope", "zero_lift"):
        ticks = wadlin["fig_10"][panel]["ticks"]
        assert len(ticks) == 3, panel  # the origin and one more tick on each axis
        assert wadlin["fig_10"][panel]["points"], panel
    assert len(wadlin["fig_7b"]["calibration"]["ticks"]["x"]) == 2
    assert len(wadlin["fig_7b"]["calibration"]["ticks"]["y"]) == 2
    grumman = json.loads(GRUMMAN.read_text())
    for figure in ("fig_3_3_5_1", "fig_3_3_5_2"):
        block = grumman[figure]
        assert len(block["calibration"]["ticks"]["x_deg"]) == 2, figure
        assert len(block["calibration"]["ticks"]["y_cl"]) == 2, figure
        assert block["points"] and block["page"] and block["figure"], figure
        assert _finite([p["cl"] for p in block["points"]]), figure


def test_c10_the_craft_has_the_ordinates_of_the_data_file():
    import importlib.util

    spec = importlib.util.spec_from_file_location("wadlin_ar10", WADLIN_CRAFT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    table = json.loads(WADLIN.read_text())["table_i"]
    assert [list(p) for p in module.UPPER_IN] == table["upper"]
    assert [list(p) for p in module.LOWER_IN] == table["lower"]


def test_c11_the_64a309_has_nine_percent_thickness_and_three_quarters_of_the_camber():
    from scripts.validate_lift import c11_ordinates, c11_split

    upper, lower = c11_ordinates()
    assert len(upper) == len(lower) == 25
    _, camber, thickness, _ = c11_split(upper, lower)
    wadlin_upper, wadlin_lower = c11_ordinates(scale=1.0)
    _, wadlin_camber, wadlin_thickness, _ = c11_split(wadlin_upper, wadlin_lower)
    assert 2 * max(wadlin_thickness) == pytest.approx(0.12, abs=0.0005)
    assert 2 * max(thickness) == pytest.approx(0.09, abs=0.0005)
    assert max(camber) == pytest.approx(0.75 * max(wadlin_camber), rel=1e-9)


def test_c11_the_data_file_gives_the_route_of_the_geometry():
    geometry = json.loads(GRUMMAN.read_text())["geometry"]
    assert "wadlin1955" in geometry["route"] and "no source" in geometry["thickness"]
    assert geometry["sources"] and geometry["cost"]


def test_c11_the_table_gives_a_finite_slope_zero_lift_angle_and_flap_efficiency():
    c11 = _record()["c11"]
    assert c11["table"]["key"] and c11["table"]["digest"]
    for setting in ("tripped", "free"):
        row = c11["settings"][setting]
        assert _finite([row["slope_per_deg"], row["alpha0_deg"], row["tau"],
                        row["dcl_ddelta_per_deg"], row["cl0"]]), setting
        assert _finite([p["difference"] for p in row["fig_3_3_5_1"]["points"]]), setting
        assert _finite([p["difference"] for p in row["fig_3_3_5_2"]["points"]]), setting
        for key in ("fig_3_3_5_1", "fig_3_3_5_2"):  # cavitation not known: kept apart
            assert all(p["note"] for p in row[key]["unknown"]), (setting, key)
    data = json.loads(GRUMMAN.read_text())
    for key in ("fig_3_3_5_1", "fig_3_3_5_2"):
        known = [p for p in data[key]["points"] if p["cavitating"] is False
                 and p.get("alpha_deg", 0) <= 8]
        assert len(c11["settings"]["tripped"][key]["points"]) == len(known), key
    assert c11["re"] == json.loads(GRUMMAN.read_text())["fig_3_3_5_1"]["reynolds"]
