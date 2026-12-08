"""The record of the lift corrections, `docs/validation/lift.json` (lift-corrections design 6.4,
checks C4 to C9; decision D5 for the bands). No case runs: the test reads the file.

The bands that exist: C6 (the twins of the two engines) `RUN_BAND`, 1e-4; C8 (the MiniPOC
`sim.advance` median at 6 m/s, with part A and with part B) 4 ms. C4, C5 and C9 are records
with no band. C7 records the residual of part B of each flight and its faults.
`scripts/validate_lift.py` makes the file and the page `docs/validation/lift.md`.
"""

import json
import math

from scripts.validate_lift import PAGE, PARTS, RECORD, STEP_GATE_MS, TWIN_BAND, page


def _record() -> dict:
    return json.loads(RECORD.read_text())


def test_the_record_has_each_part():
    record = _record()
    missing = {*PARTS, "version"} - set(record)
    assert not missing, f"the record has no {sorted(missing)}: run scripts/validate_lift.py"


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
