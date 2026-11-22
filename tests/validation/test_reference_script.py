import json
from typing import Any

import pytest

from scripts.validate_stage2a import rounded


def test_rounded_keeps_12_digits_in_dicts_lists_and_tuples():
    value = 0.1234567890123456
    found = rounded({"a": value, "b": [value, (value, 2)], "c": "text"})
    short = 0.123456789012
    assert found == {"a": short, "b": [short, [short, 2]], "c": "text"}


def test_a_failed_record_case_keeps_the_other_items_and_the_old_value_of_its_item(
        monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from scripts import validate_stage2a as script

    def good(value):
        return value

    def bad():
        raise RuntimeError("a failed case")

    jobs = [(("a", "1"), good, (1.0,)), (("a", "2"), good, (2.0,)),
            (("b", "1"), good, (3.0,)), (("b", "2"), bad, ())]
    record_file = tmp_path / "record.json"
    record_file.write_text(json.dumps({"b": {"old": 1.0}, "c": {"kept": 2.0}}))
    monkeypatch.setattr(script, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(script, "record_jobs", lambda items: jobs)
    monkeypatch.setattr(script, "RECORD_FILE", record_file)
    monkeypatch.setattr(script, "RECORD_PAGE", tmp_path / "record.md")
    monkeypatch.setattr(script, "page", lambda record: "page\n")
    monkeypatch.setattr(script, "ROOT", tmp_path)
    failed = script.run_record(["a", "b"], workers=2)
    assert failed == ["b/2"]
    record = json.loads(record_file.read_text())
    assert record["a"] == {"1": 1.0, "2": 2.0} and record["b"] == {"old": 1.0}
    assert record["c"] == {"kept": 2.0}
    monkeypatch.setattr(script, "run_record", lambda items, workers: ["b/2"])
    with pytest.raises(SystemExit) as stop:
        script.main(["--record"])
    assert stop.value.code == 1


def test_the_halving_counts_come_from_the_record():
    from scripts.validate_stage2a import _halving, _halvings

    assert _halvings({"2": 0, "3": 0, "4": 0, "8": 0, "16": 0}) == ["2", "4", "8", "16"]
    assert _halvings({"3": 0, "6": 0, "12": 0, "5": 0}) == ["3", "6", "12"]
    item = {case: {n: {"amplitude_n": a} for n, a in (("4", 1.4), ("8", 1.2), ("16", 1.1))}
            for case in ("heave", "pitch")}
    assert "from N = 4 to 8 and 8 to 16 is: heave 0.2000, 0.1000 N (ratios 2.00)" in _halving(item)


def test_a_part_writes_its_values_rounded_and_keeps_the_other_parts(monkeypatch, tmp_path):
    from scripts import validate_stage2a as script

    assert list(script.PARTS) == ["unsteady"]
    output = tmp_path / "reference.json"
    output.write_text(json.dumps({"other": {"kept": 2.0}, "unsteady": {"old": 1.0}}))
    monkeypatch.setattr(script, "OUTPUT", output)
    monkeypatch.setattr(script, "ROOT", tmp_path)
    monkeypatch.setattr(script, "PARTS", {"unsteady": lambda: {"case": [0.1234567890123456]}})
    script.main(["--unsteady"])
    assert json.loads(output.read_text()) == {"other": {"kept": 2.0},
                                              "unsteady": {"case": [0.123456789012]}}


def test_an_unknown_motion_of_the_oscillating_wing_is_refused():
    from scripts.validate_stage2a import oscillating_harmonics

    motion: Any = "roll"
    with pytest.raises(ValueError, match="motion 'roll' is not one of heave, pitch"):
        oscillating_harmonics(motion, 2)


@pytest.mark.parametrize("flap, step_ratio", [(False, 1.0), (True, 1.0), (False, 0.5)])
def test_the_stand_in_keeps_one_strip(flap, step_ratio):
    # Design 19.13, item 6: the part plan of the rectangular wing has least_strips 1, so the
    # 2-D stand-in keeps one strip from tip to tip (no free tip width).
    import hydrosandbox as hs
    from scripts.validate_stage2a import stand_in

    vessel, plan = stand_in(8, flap=flap, step_ratio=step_ratio)
    assert plan.of(vessel.parts.wing).least_strips == 1
    lattice = hs.mesh_unchecked(vessel, plan).of(vessel.parts.wing)
    assert lattice.collocation.shape[:2] == (1, 8)
    assert lattice.eta.tolist() == [0.0, 1.0]


def test_the_layout_item_takes_the_second_order_value_of_the_two_finest():
    # Item 11: v8 + (v8 - v4) / 3 for Fx, Fz, My (wrench indices 0, 2, 4); the page says that a
    # moment is not well converged when the two finest differ by more than LAYOUT_SPREAD.
    from scripts.validate_stage2a import LAYOUT_SPREAD, _layout_section, _second_order

    def case(fx, fz, my, rings):
        return {"rings": rings, "total_wrench_body": [fx, 0.0, fz, 0.0, my, 0.0],
                "failed_gates": []}

    steady = {"1": case(4.0, -110.0, 20.0, 10), "2": case(3.0, -104.0, 10.0, 20),
              "4": case(2.0, -101.0, 9.0, 40), "8": case(1.0, -100.0, 9.0, 80)}
    assert _second_order(steady) == pytest.approx({"Fx": 2.0 / 3.0, "Fz": -99.0 - 2.0 / 3.0,
                                                   "My": 9.0})
    loose = {**steady, "8": case(1.0, -100.0, 9.0 * (1.0 + 2.0 * LAYOUT_SPREAD), 80)}
    boat = {m: {"front_foil_strips": int(m), "elevator_strips": int(m), "rings": 1,
                "front_foil_fz_n": -1.0, "elevator_fz_n": 1.0, "total_fz_n": 0.0,
                "total_my_nm": 0.0} for m in ("8", "16")}
    text = "\n".join(_layout_section({"layout": {"a": steady, "b": loose,
                                                  "reference_boat": boat}}))
    assert "My +0.00 %" in text and "not well converged on b." in text
    text = "\n".join(_layout_section({"layout": {"a": steady, "reference_boat": boat}}))
    assert "well converged on each craft" in text
