"""The record of the sea checks P2 and P3 (plan B of stage 6, task 10; spec 8),
`docs/validation/sea.json`. No case runs: the test reads the file.

P2: a shallow foil in a regular head sea against the measured points of Fig. 5.33 of
`walree1999` (Wilson 1983). Exit band (D2): the lift amplitude within 10 % of each measured point
at the chord Froude number 3.66, for the run with the default surfaces (`sea_surface="plane"`,
`free_surface="wave"`). The other values are a record. P3: the sea moves the wake or not
(reference engine); a record. F1 (plan C of stage 6, task 6): the MiniPOC held at its calm trim in
a wind sea at four headings; it passes when no march has a fault, and the columns of S2 are a
record. `scripts/validate_sea.py` makes the file and the page `docs/validation/sea.md`.
"""

import json
import math
from types import SimpleNamespace

import pytest

from hydrosandbox.health import (
    START_STATE_WORDS,
    HealthLine,
    Kind,
    at_step,
    build_notes,
    grouped,
    of_start_state,
)
from hydrosandbox.sim.sea_report import POINTS_ABOVE_SEA_KIND
from hydrosandbox.sim.simulator import FP32_DIFFERS_KIND
from hydrosandbox.solver import wave_table
from hydrosandbox.solver.reference.waves import WAVE_PART_UNSTEADY_KIND
from hydrosandbox.solver.surface import PRECONDITIONER_MADE_AGAIN_KIND, WAKE_ON_PLANE_KIND
from scripts.validate_sea import (
    DATA_FILE,
    P2_BAND,
    P2_BANDED_FROUDE,
    P2_DEFAULT_RUN,
    P2_RUNS,
    PAGE,
    PARTS,
    RECORD,
    _above_sea,
    _f1_other_lines,
    _load_words,
    _new_lines,
    _preconditioner,
    _wake_on_plane,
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


def test_f1_the_minipoc_marches_in_a_sea_at_four_headings():
    runs = _record()["f1"]["runs"]
    assert [run["heading_deg"] for run in runs] == [0.0, 45.0, 90.0, 180.0]
    for run in runs:
        assert run["steps"] == 4001 and run["fault"] is False
        assert len(run["mean"]) == len(run["rms"]) == 6
        assert run["ran_again"]["steps"] >= 0 and run["wake_on_plane"]["steps"] >= 0


def _at(kind: Kind, step: int, number: float | None = None) -> HealthLine:
    """One step line of `kind` at `step` (the values of a test, not of a run)."""
    (line,) = at_step((kind.line("a line of the test", number=number),), step)
    return line


def test_the_wake_on_plane_count_is_one_group_with_its_steps_and_largest():
    lines = (_at(WAKE_ON_PLANE_KIND, 2, 4.0), _at(WAKE_ON_PLANE_KIND, 3, 9.0),
             _at(WAKE_ON_PLANE_KIND, 7, 1.0))
    assert _wake_on_plane(grouped(lines)) == {"lines": 1, "steps": 3, "largest": 9}
    assert _wake_on_plane(()) == {"lines": 0, "steps": 0, "largest": 0}


def test_the_preconditioner_count_is_the_groups_and_their_steps():
    lines = (_at(PRECONDITIONER_MADE_AGAIN_KIND, 3), _at(PRECONDITIONER_MADE_AGAIN_KIND, 4),
             _at(WAKE_ON_PLANE_KIND, 2, 1.0))
    assert _preconditioner(grouped(lines)) == (1, 2)
    assert _preconditioner(()) == (0, 0)


def test_the_above_sea_count_is_the_steps_and_the_largest_count():
    lines = (_at(POINTS_ABOVE_SEA_KIND, 2, 2.0), _at(POINTS_ABOVE_SEA_KIND, 3, 3.0),
             _at(POINTS_ABOVE_SEA_KIND, 7, 1.0))
    assert _above_sea(grouped(lines)) == {"steps": 3, "largest": 3}
    assert _above_sea(()) == {"steps": 0, "largest": 0}


def test_new_lines_takes_the_build_notes_off_by_origin_but_keeps_the_two_run_limits():
    # Rulings H18 and H19: the two lines of origin "build" that are stated limits of a run (the
    # steady wave part in unsteady motion, the fp32 band of the engine) stay in the record.
    note, wave, fp32 = build_notes((Kind("a_note").line("a note of the test"),
                                    WAVE_PART_UNSTEADY_KIND.line("a wave limit of the test"),
                                    FP32_DIFFERS_KIND.line("an fp32 limit of the test")))
    run_line = Kind("a_run").line("a run line of the test")
    result = SimpleNamespace(health_lines=(note, run_line, wave, fp32))
    assert _new_lines(result) == (run_line, wave, fp32)


def test_the_above_sea_count_refuses_two_conditions():
    lines = (_at(POINTS_ABOVE_SEA_KIND, 2, 2.0),
             *of_start_state((_at(POINTS_ABOVE_SEA_KIND, 0, 1.0),)))
    with pytest.raises(ValueError, match="2 groups of points above the sea"):
        _above_sea(grouped(lines))


def test_the_wake_on_plane_count_of_two_conditions_sums_the_steps():
    lines = (_at(WAKE_ON_PLANE_KIND, 2, 4.0), _at(WAKE_ON_PLANE_KIND, 3, 9.0),
             *of_start_state((_at(WAKE_ON_PLANE_KIND, 0, 12.0),)))
    assert _wake_on_plane(grouped(lines)) == {"lines": 2, "steps": 3, "largest": 12}


def test_the_other_lines_of_f1_keep_the_start_state_words():
    (line,) = of_start_state((_at(Kind("a_test_kind"), 0, 1.0),))
    (counted,) = grouped((_at(WAKE_ON_PLANE_KIND, 1, 3.0),))
    run = {"heading_deg": 45.0,
           "health_lines": [group.document() for group in grouped((line,))]
           + [counted.document()]}
    assert _f1_other_lines([run]) == [
        f"- `{START_STATE_WORDS}a line of the test` (headings 45)"]


def test_the_page_gives_the_load_of_the_f1_run_and_the_worst_step_words():
    assert _load_words({"load_average": [1.0, 2.5, 12.25]}) == (
        " The load average of the machine at the start of the run (1, 5 and 15 minutes): "
        "1.00 / 2.50 / 12.25; the times of this section are measured under this load.")
    assert _load_words({}) == ""
    text = " ".join(page(_record()).split())
    words = _load_words(_record()["f1"]["version"]).strip()
    assert words and words in text
    assert ("each text one time, with no step text; a number in a text is that of the worst "
            "step of its condition") in text

