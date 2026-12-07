"""The bands B1 to B6 of the RANS section record on the kept results (plan Task 8, spec section 6).

The kept results are in `data/rans_section/`: `cases.json` (the key, the values and the groups
of each case of `scripts/rans_section_cases.RECORD_CASES`), one `<key>.json` for each case
(`result.json` of the case), and `record.json` (the rows of the record, made by
`scripts/rans_section_record.py`). This test reads them with numpy, json and the standard
library only: `tests/` does not import the CFD package (`tests/test_import_boundary.py`).

The bands are those of the plan, approved by Denis on 2026-12-07. They are hard: a miss fails
here and is reported, never tuned. This test computes each band again from the kept results; it
does not read the pass flags of `record.json`.

The skip rule: the band tests skip only when `cases.json` lists keys that have no kept result
(the full run of the cases is not done yet). A kept result with no value (a case "not settled")
or with no second hinge moment is a miss, not a skip.
"""

import json
import math
from pathlib import Path
from typing import Any, NamedTuple

import pytest

DATA = Path(__file__).parent / "data" / "rans_section"
CASES = "cases.json"
RECORD = "record.json"

NACA = "naca0009"
RE_TOLL = 1.43e6
HINGE_TOLL = 0.80
# Toll (`grumman1965`, tables 3.3.4.2-II and 3.3.4.3-II, the rows of the true contour), as in
# `tests/solver/test_xfoil_hinge.py`: hinge -> (incidence slope, flap slope) of `ch_f`, per degree.
TOLL = {0.85: (-0.00350, -0.0101), 0.80: (-0.00450, -0.0112), 0.70: (-0.00700, -0.0127),
        0.60: (-0.00950, -0.0140)}
GRIDS_FINE = (1.0, 0.70710678, 0.5)
RADIUS_FAR = 60.0

B1_FLAP = 0.10          # within 10 % of Toll
B2_INCIDENCE = 0.15     # within 15 % of Toll
B3_SPREAD = 0.01        # at most 1 % of the medium value
B4_RADIUS = 0.02        # within 2 %
B5_HINGE = 1e-3         # within 0.1 %
B6_MIRROR = 1e-5        # absolute, in cl and ch_f


class Item(NamedTuple):
    """One check of a band: `value` is None when a case has no value."""

    band: str
    name: str
    value: float | None
    limit: float

    @property
    def passes(self) -> bool:
        return self.value is not None and self.value <= self.limit


def read(data: Path) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """The cases of `cases.json`, the kept result of each key that has one, and the keys with
    no kept result."""
    cases = json.loads((data / CASES).read_text())["cases"]
    kept, missing = {}, []
    for entry in cases:
        path = data / f"{entry['key']}.json"
        if path.is_file():
            kept[entry["key"]] = json.loads(path.read_text())
        else:
            missing.append(entry["key"])
    return cases, kept, missing


def _select(cases: list[dict[str, Any]], kept: dict[str, dict[str, Any]],
            **want: float | str) -> dict[str, Any] | None:
    """The kept result of the case with the values `want` (defaults: f 1, radius 30 c)."""
    want = {"f": 1.0, "radius_c": 30.0, **want}
    for entry in cases:
        c = entry["case"]
        if all(c[k] == v if isinstance(v, str) else math.isclose(c[k], v, abs_tol=1e-12)
               for k, v in want.items()):
            return kept.get(entry["key"])
    raise AssertionError(f"cases.json has no case {want}")


def _v(result: dict[str, Any] | None, name: str) -> float | None:
    if result is None or result.get("value") is None:
        return None
    return float(result["value"][name])


def _naca(cases, kept, hinge: float, alpha: float, flap: float, **more: float):
    return _select(cases, kept, airfoil=NACA, hinge=hinge, re=RE_TOLL, alpha_deg=alpha,
                   flap_deg=flap, **more)


def bands(cases: list[dict[str, Any]], kept: dict[str, dict[str, Any]]) -> list[Item]:
    """Every check of B1 to B6 on the kept results."""
    items = []
    for hinge, (toll_a, toll_d) in TOLL.items():
        chord = f"flap chord {1.0 - hinge:.2f}"
        pts = {(a, d): _naca(cases, kept, hinge, a, d)
               for a, d in ((-2.0, 0.0), (2.0, 0.0), (0.0, -2.0), (0.0, 2.0))}
        lo_a, hi_a = _v(pts[(-2.0, 0.0)], "ch_f"), _v(pts[(2.0, 0.0)], "ch_f")
        lo_d, hi_d = _v(pts[(0.0, -2.0)], "ch_f"), _v(pts[(0.0, 2.0)], "ch_f")
        slope_d = None if lo_d is None or hi_d is None else (hi_d - lo_d) / 4.0
        slope_a = None if lo_a is None or hi_a is None else (hi_a - lo_a) / 4.0
        items.append(Item("B1", f"{chord}: flap slope {slope_d} against Toll {toll_d}",
                          None if slope_d is None else abs(slope_d / toll_d - 1.0), B1_FLAP))
        items.append(Item("B2", f"{chord}: incidence slope {slope_a} against Toll {toll_a}",
                          None if slope_a is None else abs(slope_a / toll_a - 1.0),
                          B2_INCIDENCE))
        for plus, minus, word in (((2.0, 0.0), (-2.0, 0.0), "incidence +-2"),
                                  ((0.0, 2.0), (0.0, -2.0), "flap +-2")):
            for name in ("cl", "ch_f"):
                a, b = _v(pts[plus], name), _v(pts[minus], name)
                items.append(Item("B6", f"{chord}, {word}: {name}(+) {a}, {name}(-) {b}",
                                  None if a is None or b is None else abs(a + b), B6_MIRROR))
    grid = [_v(_naca(cases, kept, HINGE_TOLL, 2.0, 0.0, f=f), "ch_f") for f in GRIDS_FINE]
    spread = None
    if None not in grid:
        values = [float(v) for v in grid if v is not None]
        spread = (max(values) - min(values)) / abs(values[0])
    items.append(Item("B3", f"ch_f of f = 1, 0.71, 0.5: {grid}", spread, B3_SPREAD))
    for alpha, flap, word in ((2.0, 0.0, "incidence"), (0.0, 2.0, "flap")):
        near = _v(_naca(cases, kept, HINGE_TOLL, alpha, flap), "ch_f")
        far = _v(_naca(cases, kept, HINGE_TOLL, alpha, flap, radius_c=RADIUS_FAR), "ch_f")
        # Only +2 is run at 60 c; the section is symmetric, so ch_f(0, 0) = 0 and the slope is
        # ch_f / 2 at both radii: the ratio of the slopes is the ratio of the values.
        items.append(Item("B4", f"{word} slope: ch_f 30 c {near}, 60 c {far}",
                          None if near is None or far is None else abs(far / near - 1.0),
                          B4_RADIUS))
    for entry in cases:
        result = kept.get(entry["key"])
        if result is None:
            continue
        error = result.get("health", {}).get("wall", {}).get("ch_error")
        items.append(Item("B5", f"case {entry['key']} {entry['case']}",
                          None if error is None else float(error), B5_HINGE))
    return items


def misses(items: list[Item], band: str) -> list[str]:
    """The text of each check of `band` that does not pass (a miss or no value)."""
    return [f"{i.band} {i.name}: " + ("no value" if i.value is None else
                                       f"{i.value:.4g} above the limit {i.limit:g}")
            for i in items if i.band == band and not i.passes]


# ---------------------------------------------------------------- the kept results


def test_the_kept_results_are_the_cases_of_the_record():
    cases, kept, _ = read(DATA)
    keys = [entry["key"] for entry in cases]
    assert len(keys) == len(set(keys)), "a key is two times in cases.json"
    files = {p.stem for p in DATA.glob("*.json")} - {Path(CASES).stem, Path(RECORD).stem}
    assert files <= set(keys), f"kept results of no case of cases.json: {sorted(files - set(keys))}"
    for entry in cases:
        result = kept.get(entry["key"])
        if result is not None:
            assert result["key"] == entry["key"]
            assert result["case"] == entry["case"]


def test_every_case_of_the_record_has_a_kept_result():
    cases, _, missing = read(DATA)
    if missing:
        pytest.skip(f"{len(missing)} of {len(cases)} cases of cases.json have no kept result: "
                    "run scripts/rans_section_cases.py (the full run)")


@pytest.mark.parametrize("band", ["B1", "B2", "B3", "B4", "B5", "B6"])
def test_the_band(band):
    cases, kept, missing = read(DATA)
    if missing:
        pytest.skip(f"{len(missing)} of {len(cases)} cases have no kept result: the bands need "
                    "the full run")
    found = misses(bands(cases, kept), band)
    assert not found, f"{len(found)} checks of {band} miss (report them; never tune):\n" + \
        "\n".join(found)


def test_the_record_is_made_from_the_kept_results():
    cases, kept, _ = read(DATA)
    record = json.loads((DATA / RECORD).read_text())
    assert record["made_from"]["keys"] == [entry["key"] for entry in cases], \
        "record.json is of another cases.json: run scripts/rans_section_record.py"
    assert record["made_from"]["kept"] == sorted(kept), \
        "record.json is of other kept results: run scripts/rans_section_record.py"
    assert [row["key"] for row in record["rows"]] == [entry["key"] for entry in cases]


def test_a_table_reading_outside_the_axes_of_its_table_has_the_cause_outside():
    """Review Focus 2: a check point outside the Reynolds or the flap axis of its XFOIL table
    shows the cause "outside", not a value clipped with no word."""
    record = json.loads((DATA / RECORD).read_text())
    for row in record["rows"]:
        table, case = row["table"], row["case"]
        if "re_axis" not in table:
            continue  # no reading: no table, or no RANS cl
        (re_low, re_high), (flap_low, flap_high) = table["re_axis"], table["flap_axis_deg"]
        on_re = re_low * (1 - 1e-9) <= case["re"] <= re_high * (1 + 1e-9)
        on_flap = flap_low - 1e-9 <= case["flap_deg"] <= flap_high + 1e-9
        assert ("reynolds" in table["outside"]) == (not on_re), row["key"]
        assert ("flap" in table["outside"]) == (not on_flap), row["key"]
        assert ("outside" in table["causes"]) == (not (on_re and on_flap)), row["key"]


# ---------------------------------------------------------------- the rule on made-up data


def _made_up(slope_scale: float = 1.0, drop: str | None = None) -> tuple[list, dict]:
    """Cases and results that meet each band (made up, not CFD): the values of a linear section
    with the Toll slopes times `slope_scale`. `drop` is a key whose value is None."""
    cases, kept = [], {}
    rows = [(h, a, d, 1.0, 30.0) for h in TOLL for a, d in
            ((-2.0, 0.0), (0.0, 0.0), (2.0, 0.0), (0.0, -2.0), (0.0, 2.0))]
    rows += [(HINGE_TOLL, 2.0, 0.0, f, 30.0) for f in GRIDS_FINE[1:]]
    rows += [(HINGE_TOLL, 2.0, 0.0, 1.0, RADIUS_FAR), (HINGE_TOLL, 0.0, 2.0, 1.0, RADIUS_FAR)]
    for i, (h, a, d, f, r) in enumerate(rows):
        key = f"k{i:02d}"
        toll_a, toll_d = TOLL[h]
        value = {"cl": 0.11 * a + 0.05 * d, "ch_f": slope_scale * (toll_a * a + toll_d * d)}
        case = {"airfoil": NACA, "hinge": h, "alpha_deg": a, "flap_deg": d, "re": RE_TOLL,
                "f": f, "radius_c": r}
        cases.append({"key": key, "case": case})
        kept[key] = {"key": key, "case": case, "value": None if key == drop else value,
                     "health": {"wall": {"ch_error": 2e-4}}}
    return cases, kept


def test_made_up_results_that_meet_the_bands_pass():
    cases, kept = _made_up()
    items = bands(cases, kept)
    assert {i.band for i in items} == {"B1", "B2", "B3", "B4", "B5", "B6"}
    assert all(i.passes for i in items), [i for i in items if not i.passes]


def test_a_slope_out_of_its_band_is_a_miss():
    cases, kept = _made_up(slope_scale=1.12)  # 12 %: out of B1 (10 %), in B2 (15 %)
    items = bands(cases, kept)
    assert len(misses(items, "B1")) == 4
    assert not misses(items, "B2")


def test_a_case_with_no_value_is_a_miss_not_a_skip():
    cases, kept = _made_up(drop="k02")  # flap chord 0.15, incidence +2
    items = bands(cases, kept)
    assert misses(items, "B2") and "no value" in misses(items, "B2")[0]
    assert len(misses(items, "B6")) == 2  # the cl and ch_f pair of incidence +-2


def test_a_case_with_no_second_hinge_moment_is_a_miss():
    cases, kept = _made_up()
    del kept["k00"]["health"]["wall"]["ch_error"]
    assert misses(bands(cases, kept), "B5")


def test_the_skip_is_only_for_cases_with_no_kept_result(tmp_path):
    cases, kept = _made_up(drop="k02")
    (tmp_path / CASES).write_text(json.dumps({"cases": cases}))
    for key, result in kept.items():
        (tmp_path / f"{key}.json").write_text(json.dumps(result))
    _, found, missing = read(tmp_path)
    assert not missing and found["k02"]["value"] is None  # a kept case with no value is read
    (tmp_path / "k03.json").unlink()
    assert read(tmp_path)[2] == ["k03"]
