"""The record of the sea checks P2 and P3 (plan B of stage 6, task 10; spec 8),
`docs/validation/sea.json`. No case runs: the test reads the file.

P2: a shallow foil in a regular head sea against the measured points of Fig. 5.33 of
`walree1999` (Wilson 1983). Exit band (D2): the lift amplitude within 10 % of each measured point
at the chord Froude number 3.66, for the run with the default surfaces (`sea_surface="plane"`,
`free_surface="wave"`). The other values are a record. P3: the sea moves the wake or not
(reference engine); a record. `scripts/validate_sea.py` makes the file and the page
`docs/validation/sea.md`.
"""

import json
import math

import pytest

from hydrosandbox.sim.simulator import SEA_HOST_LOADS
from hydrosandbox.solver import wave_table
from scripts.validate_sea import (
    DATA_FILE,
    P2_BAND,
    P2_BANDED_FROUDE,
    P2_DEFAULT_RUN,
    P2_RUNS,
    PAGE,
    PARTS,
    RECORD,
    page,
)


def _record() -> dict:
    return json.loads(RECORD.read_text())


def _finite(*values) -> bool:
    return all(isinstance(v, float | int) and math.isfinite(v) for v in values)


def test_the_record_has_each_part_and_the_commit():
    record = _record()
    missing = set(PARTS) - set(record)
    assert not missing, f"no {sorted(missing)}: run scripts/validate_sea.py"
    for part in PARTS:
        version = record[part]["version"]
        assert version["commit"] and version["date"] and version["warp"], part
        assert version["gpu"], part
        assert record[part]["probe"] is False, f"{part} is a probe run"


def test_the_page_is_made_from_the_record():
    assert PAGE.read_text() == page(_record())


def test_p2_band_of_the_record_is_ten_percent():
    assert P2_BAND == 0.10
    assert _record()["p2"]["band"] == 0.10


def test_p2_has_the_four_runs_at_each_measured_point():
    p2 = _record()["p2"]
    data = json.loads((RECORD.parents[2] / "tests" / "validation" / "data"
                       / "walree1999_fig533.json").read_text())
    for froude in data["chord_froude"]:
        rows = [r for r in p2["points"] if r["chord_froude"] == froude]
        assert [r["k_e"] for r in rows] == data["k_e"][str(froude)]
        for row in rows:
            assert set(row["runs"]) == set(P2_RUNS)
            for run in row["runs"].values():
                assert _finite(run["lift"], run["drag"], run["phase_deg"], run["lift_error"])


def test_p2_record_agrees_with_the_data_file_and_the_constants():
    # The derived values of the record, computed again from the record: the measured values are
    # those of the data file, `lift_error` and `drag_error` are `value / measured - 1` (the
    # record keeps 12 digits: abs 1e-9, designer), and the banded Froude number and run are the
    # constants of the script.
    p2 = _record()["p2"]
    assert p2["banded_froude"] == P2_BANDED_FROUDE
    assert p2["banded_run"] == P2_DEFAULT_RUN
    data = json.loads(DATA_FILE.read_text())
    for row in p2["points"]:
        key = f"{row['chord_froude']:g}"
        i = data["k_e"][key].index(row["k_e"])
        assert row["measured_lift"] == data["lift_amplitude"][key][i]
        assert row["measured_drag"] == data["drag_amplitude"][key][i]
        assert row["measured_phase_deg"] == data["lift_phase_deg"][key][i]
        for run in row["runs"].values():
            assert run["lift_error"] == pytest.approx(
                run["lift"] / row["measured_lift"] - 1.0, abs=1e-9)
            assert run["drag_error"] == pytest.approx(
                run["drag"] / row["measured_drag"] - 1.0, abs=1e-9)


def test_p2_exit_band():
    p2 = _record()["p2"]
    banded = [r for r in p2["points"] if r["chord_froude"] == P2_BANDED_FROUDE]
    misses = [f"k_e {r['k_e']}: {r['runs'][P2_DEFAULT_RUN]['lift']:.4f} against "
              f"{r['measured_lift']:.4f} ({100 * r['runs'][P2_DEFAULT_RUN]['lift_error']:+.2f} %)"
              for r in banded if abs(r["runs"][P2_DEFAULT_RUN]["lift_error"]) > P2_BAND]
    assert len(banded) == 5
    assert p2["pass"] is (not misses)
    assert p2["pass"], f"band {100 * P2_BAND:g} %: {misses}"


def test_p2_worst_is_the_signed_error_of_largest_magnitude():
    # Computed again from the points of the record: the banded run at the banded Froude number.
    p2 = _record()["p2"]
    banded = [(r["runs"][P2_DEFAULT_RUN]["lift_error"], r["k_e"]) for r in p2["points"]
              if r["chord_froude"] == P2_BANDED_FROUDE]
    worst, k_e = max(banded, key=lambda pair: abs(pair[0]))
    assert p2["worst_lift_error"] == worst
    assert p2["worst_k_e"] == k_e
    assert p2["pass"] is (abs(worst) <= P2_BAND)


def test_p3_has_the_two_runs_and_the_relative_changes():
    p3 = _record()["p3"]
    assert set(p3["runs"]) == {"sea_moves_wake", "wake_not_moved"}
    for run in p3["runs"].values():
        assert _finite(run["lift_n"], run["drag_n"])
    assert _finite(p3["lift_change"], p3["drag_change"])
    assert p3["source_change"] == 0.0003


def test_the_record_names_the_wave_table_of_p2_and_none_for_p3():
    # P2: the full table that a run of the script today reads (its file name holds the key of
    # `wave_table.FULL_GRID`; the tests use the coarse table as `DEFAULT_FILE`), and the key
    # that the file holds. P3 reads no table.
    record = _record()
    table = record["p2"]["wave_table"]
    key = wave_table.key_of(wave_table.FULL_GRID)
    assert table["key"] == key and table["file"] == f"wave-{key}.npz", (
        "the full wave table changed: make it (`pixi run python scripts/make_wave_table.py "
        "--grid full`), then run `pixi run python scripts/validate_sea.py --parts p2` and "
        "commit the record and the page")
    assert table["key_read_at"] == "march"
    assert record["p3"]["wave_table"] is None


def test_the_record_has_the_health_texts_of_today():
    # No old text of the line of the host loads (its text up to the bracket, then another end)
    # is in the record or the page; each run of P2 and P3 has `SEA_HOST_LOADS`.
    stem = SEA_HOST_LOADS.partition("(")[0]
    text = RECORD.read_text() + PAGE.read_text()
    again = ("the text of SEA_HOST_LOADS changed: run `pixi run python scripts/validate_sea.py "
             "--parts p2 p3` again (P3 is about 700 s) and commit the record and the page")
    assert text.count(stem) == text.count(SEA_HOST_LOADS) > 0, again
    record = _record()
    runs = [*(run for row in record["p2"]["points"] for run in row["runs"].values()),
            *record["p3"]["runs"].values()]
    for run in runs:
        assert SEA_HOST_LOADS in run["health"], again
