"""The record page `docs/validation/stage2a.md` is current with the record file
`docs/validation/stage2a.json` (no case runs: the page is made from the file)."""

import json

from scripts.validate_stage2a import RECORD_FILE, RECORD_ITEMS, RECORD_PAGE, page


def test_record_page_is_made_from_the_record_file():
    record = json.loads(RECORD_FILE.read_text())
    assert RECORD_PAGE.read_text() == page(record), (
        "docs/validation/stage2a.md is not current: run "
        "`pixi run python scripts/validate_stage2a.py --page`")


def test_record_file_has_all_items():
    record = json.loads(RECORD_FILE.read_text())
    missing = {*RECORD_ITEMS, "crosscheck", "settings", "version"} - set(record)
    assert not missing, f"the record file has no {sorted(missing)}: run `pixi run validate-2a`"


def test_record_item_15_has_each_case_of_the_free_wake():
    # Item 15 (design 19.31, plan 2026-11-25-free-ring-wake, task 8): records with no pass
    # value. Each case is there with None and with the default; only the default has free
    # nodes; the straight marches have no health line; the step times are in the record.
    from scripts.validate_stage2a import FREE_CRAFT, FREE_HEAVES, FREE_TIMING_CRAFT

    item = json.loads(RECORD_FILE.read_text())["free_wake"]
    assert set(item) == {"settings", "wing", "craft", "heave", "test_5", "test_6", "timing"}
    assert set(item["wing"]) == {"4", "8"}
    assert len(item["wing"]["4"]["test_1"]) == 5
    assert set(item["craft"]) == set(FREE_CRAFT)
    for name, cases in item["craft"].items():
        assert set(cases) == {"none", "0"}, name
        assert cases["none"]["node_speed_ms"] is None, name
        assert cases["0"]["node_speed_ms"] > 0.0, name
        assert cases["none"]["health"] == cases["0"]["health"] == [], name
    assert set(item["heave"]) == {f"{hertz:g}" for _, hertz in FREE_HEAVES}
    assert set(item["test_5"]["elevator_fz_n"]) == {"0", "0.4", "inf"}
    assert item["test_5"]["long"]["steps"] == 800 and item["test_5"]["long"]["health"] == []
    assert len(item["test_6"]["effects_n"]) == 13
    for craft in FREE_TIMING_CRAFT:
        times = item["timing"]["step"][craft]
        assert set(times) == {"none", "0", "inf"}, craft
        assert all(case["p50_ms"] > 0.0 for case in times.values()), craft


def test_the_page_says_what_amendment_1_of_design_19_31_says_of_tests_3_and_5():
    # Test 3b is a record with no band; test 5 compares 0.4 with `inf`, and the value at 0 is
    # a record and a limit.
    text = RECORD_PAGE.read_text()
    assert "Test 3b, a record with no band (amendment 1: the interval form is test 3)" in text
    assert "0.4 against `inf`: +0.04 % (the test, band 0.1 %)" in text
    assert "The value at 0 is a record and a limit: +0.27 % from `inf`" in text
    assert "strict expected failure, ruling R5" not in text
