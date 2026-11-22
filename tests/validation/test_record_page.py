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
