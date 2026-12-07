"""The bands B1 to B6 of the RANS section record on the kept results (plan Task 8, spec section 6).

The kept results are in `data/rans_section/`: `cases.json` (the key, the values and the groups
of each case of `scripts/rans_section_cases.RECORD_CASES`), one `<key>.json` for each case
(`result.json` of the case), and `record.json` (the rows of the record, made by
`scripts/rans_section_record.py`). This test reads them with numpy, json and the standard
library only: `tests/` does not import the CFD package (`tests/test_import_boundary.py`).

The bands are those of the plan, approved by Denis on 2026-12-07. They are hard: a miss is
reported, never tuned. This test computes each band again from the kept results; it does not read
the pass flags of `record.json`.

A measured miss is a strict expected failure, one for each missed check (ruling R16): the list
`REPORTED_MISSES` names each check and its measured value, and the reason of the expected failure
gives the band, the check, the value and the limit. A check of the list that starts to pass fails
the tier (strict), so the record is read again. A miss that is not in the list fails the tier.

The skip rule: a band test first asserts each check whose cases all have a kept result. Then it
skips, and names them, only when checks remain that read a case with no kept result that is not
in `failed.json` (the full run of the cases is not done yet). A kept result with no value (a
case "not settled"), a case in `failed.json` (its runner stopped with an error) and a kept
result with no second hinge moment are misses, not skips. B5 reads only the kept results, so it
never skips.
"""

import json
import math
import re
from collections.abc import Collection
from pathlib import Path
from typing import Any, NamedTuple

import pytest

DATA = Path(__file__).parent / "data" / "rans_section"
ROOT = Path(__file__).resolve().parents[2]
PACKAGE_INIT = ROOT / "cfd" / "hydrosandbox_cfd" / "__init__.py"
"""The file that holds `MAKER_VERSION`; read as text (`tests/` does not import the package)."""
RECORD_DOC = ROOT / "docs" / "validation" / "rans_section.md"
CASES = "cases.json"
RECORD = "record.json"
FAILED = "failed.json"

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
    """One check of a band: `check` is its fixed name (no number in it), `name` its text with
    the values. `value` is None when a case has no value. `waiting` is True when a case that the
    check reads has not run yet."""

    band: str
    check: str
    name: str
    value: float | None
    limit: float
    waiting: bool = False

    @property
    def passes(self) -> bool:
        return self.value is not None and self.value <= self.limit


class Kept(NamedTuple):
    """What the folder of the kept results holds."""

    cases: list[dict[str, Any]]
    results: dict[str, dict[str, Any]]
    failed: dict[str, str]
    """The cases whose runner stopped with an error: key -> reason."""
    waiting: list[str]
    """The keys with no kept result that are not in `failed`: not run yet."""


def read(data: Path) -> Kept:
    """The cases of `cases.json`, the kept result of each key that has one, `failed.json`, and
    the keys that did not run yet."""
    cases = json.loads((data / CASES).read_text())["cases"]
    path = data / FAILED
    failed = json.loads(path.read_text()) if path.is_file() else {}
    results, waiting = {}, []
    for entry in cases:
        file = data / f"{entry['key']}.json"
        if file.is_file():
            results[entry["key"]] = json.loads(file.read_text())
        elif entry["key"] not in failed:
            waiting.append(entry["key"])
    return Kept(cases, results, failed, waiting)


def bands(kept: Kept) -> list[Item]:
    """Every check of B1 to B6 on the kept results."""
    used: list[str] = []

    def get(**want: float | str) -> dict[str, Any] | None:
        """The kept result of the case with the values `want` (defaults: f 1, radius 30 c)."""
        want = {"f": 1.0, "radius_c": 30.0, **want}
        for entry in kept.cases:
            c = entry["case"]
            if all(c[k] == v if isinstance(v, str) else math.isclose(c[k], v, abs_tol=1e-12)
                   for k, v in want.items()):
                used.append(entry["key"])
                return kept.results.get(entry["key"])
        raise AssertionError(f"cases.json has no case {want}")

    def naca(hinge: float, alpha: float, flap: float, **more: float) -> dict[str, Any] | None:
        return get(airfoil=NACA, hinge=hinge, re=RE_TOLL, alpha_deg=alpha, flap_deg=flap,
                   **more)

    def item(band: str, check: str, name: str, value: float | None, limit: float) -> Item:
        waiting = any(k in kept.waiting for k in used)
        used.clear()
        return Item(band, f"{band} {check}", name, value, limit, waiting)

    items = []
    for hinge, (toll_a, toll_d) in TOLL.items():
        chord = f"flap chord {1.0 - hinge:.2f}"
        lo_a, hi_a = _v(naca(hinge, -2.0, 0.0), "ch_f"), _v(naca(hinge, 2.0, 0.0), "ch_f")
        slope_a = None if lo_a is None or hi_a is None else (hi_a - lo_a) / 4.0
        items.append(item("B2", f"{chord}, incidence slope",
                          f"{chord}: incidence slope {slope_a} against Toll {toll_a}",
                          None if slope_a is None else abs(slope_a / toll_a - 1.0),
                          B2_INCIDENCE))
        lo_d, hi_d = _v(naca(hinge, 0.0, -2.0), "ch_f"), _v(naca(hinge, 0.0, 2.0), "ch_f")
        slope_d = None if lo_d is None or hi_d is None else (hi_d - lo_d) / 4.0
        items.append(item("B1", f"{chord}, flap slope",
                          f"{chord}: flap slope {slope_d} against Toll {toll_d}",
                          None if slope_d is None else abs(slope_d / toll_d - 1.0), B1_FLAP))
        for plus, minus, word in (((2.0, 0.0), (-2.0, 0.0), "incidence +-2"),
                                  ((0.0, 2.0), (0.0, -2.0), "flap +-2")):
            for name in ("cl", "ch_f"):
                a, b = _v(naca(hinge, *plus), name), _v(naca(hinge, *minus), name)
                items.append(item("B6", f"{chord}, {word}, {name}",
                                  f"{chord}, {word}: {name}(+) {a}, {name}(-) {b}",
                                  None if a is None or b is None else abs(a + b), B6_MIRROR))
    grid = [_v(naca(HINGE_TOLL, 2.0, 0.0, f=f), "ch_f") for f in GRIDS_FINE]
    spread = None
    if None not in grid:
        values = [float(v) for v in grid if v is not None]
        spread = (max(values) - min(values)) / abs(values[0])
    items.append(item("B3", "spread of ch_f over f = 1, 0.71, 0.5",
                      f"ch_f of f = 1, 0.71, 0.5: {grid}", spread, B3_SPREAD))
    for alpha, flap, word in ((2.0, 0.0, "incidence"), (0.0, 2.0, "flap")):
        near = _v(naca(HINGE_TOLL, alpha, flap), "ch_f")
        far = _v(naca(HINGE_TOLL, alpha, flap, radius_c=RADIUS_FAR), "ch_f")
        # Only +2 is run at 60 c; the section is symmetric, so ch_f(0, 0) = 0 and the slope is
        # ch_f / 2 at both radii: the ratio of the slopes is the ratio of the values.
        items.append(item("B4", f"{word} slope", f"{word} slope: ch_f 30 c {near}, 60 c {far}",
                          None if near is None or far is None else abs(far / near - 1.0),
                          B4_RADIUS))
    for entry in kept.cases:
        key = entry["key"]
        if key in kept.failed:
            items.append(Item("B5", f"B5 case {key}", f"case {key} failed: {kept.failed[key]}",
                              None, B5_HINGE))
        elif key in kept.results:
            # The band value is the relative error of `run.py`; the two moments and their
            # absolute difference are in the text, because the relative error is large where
            # ch is near 0 (measured: the NACA 0009 at incidence 0 and flap 0, and at hinge 0.85
            # also at incidence +-2).
            wall = kept.results[key].get("health", {}).get("wall", {})
            error, own, forces = wall.get("ch_error"), wall.get("ch_own"), wall.get("ch_forces")
            diff = None if own is None or forces is None else abs(own - forces)
            items.append(Item("B5", f"B5 case {key}",
                              f"case {key} {entry['case']}: ch_own {own}, ch_forces "
                              f"{forces}, absolute difference {diff}, relative error {error}",
                              None if error is None else float(error), B5_HINGE))
    return items


def _v(result: dict[str, Any] | None, name: str) -> float | None:
    if result is None or result.get("value") is None:
        return None
    return float(result["value"][name])


def misses(items: list[Item], band: str, reported: Collection[str] = ()) -> list[str]:
    """The text of each check of `band` that does not pass (a miss or no value) and is not in
    `reported`."""
    return [f"{i.band} {i.name}: " + ("no value" if i.value is None else
                                       f"{i.value:.4g} above the limit {i.limit:g}")
            for i in items if i.band == band and not i.passes and i.check not in reported]


# ---------------------------------------------------------------- the reported misses (R16)


class Miss(NamedTuple):
    """A measured miss: the band value of the full record run and a note."""

    value: float
    note: str


LIMITS = {"B1": B1_FLAP, "B2": B2_INCIDENCE, "B3": B3_SPREAD, "B4": B4_RADIUS, "B5": B5_HINGE,
          "B6": B6_MIRROR}
SPREAD_NOTE = ("above the start-state spread of the URANS level (1.40 % in ch_f, measured on "
               "the f 1.41421356 case, ruling R14); f = 1 is settled by URANS, f = 0.71 and 0.5 "
               "converged steady; no cause given (docs/validation/rans_section.md)")
MIRROR_NOTE = ("absolute; smaller than the start-state spread of the URANS level measured on "
               "one case (ruling R14; docs/validation/rans_section.md)")


def _ch_near_0(where: str, forces: str, diff: str) -> str:
    return (f"NACA 0009, {where}: ch_forces {forces}, absolute difference {diff}; ch is near 0, "
            "so the relative error has a small denominator")


REPORTED_MISSES: dict[str, Miss] = {
    "B3 spread of ch_f over f = 1, 0.71, 0.5": Miss(0.02468, SPREAD_NOTE),
    "B5 case 54045104305bebd1": Miss(0.001208, _ch_near_0(
        "hinge 0.85, incidence -2, flap 0", "1.27e-4", "1.5e-7")),
    "B5 case a42e4db920776c34": Miss(0.001462, _ch_near_0(
        "hinge 0.85, incidence 0, flap 0", "-4.58e-5", "6.7e-8")),
    "B5 case fb0eaa4a67e563d5": Miss(0.001064, _ch_near_0(
        "hinge 0.85, incidence 2, flap 0", "-1.31e-4", "1.4e-7")),
    "B5 case e42336dce70348d3": Miss(0.02518, _ch_near_0(
        "hinge 0.80, incidence 0, flap 0", "1.33e-6", "3.3e-8")),
    "B5 case 11983d87a2ba3a9a": Miss(0.003310, _ch_near_0(
        "hinge 0.60, incidence 0, flap 0", "2.55e-5", "8.4e-8")),
    "B6 flap chord 0.15, incidence +-2, cl": Miss(1.968e-05, MIRROR_NOTE),
    "B6 flap chord 0.15, incidence +-2, ch_f": Miss(2.129e-05, MIRROR_NOTE),
    "B6 flap chord 0.15, flap +-2, cl": Miss(1.726e-05, MIRROR_NOTE),
    "B6 flap chord 0.15, flap +-2, ch_f": Miss(8.870e-05, MIRROR_NOTE),
    "B6 flap chord 0.20, incidence +-2, cl": Miss(4.065e-05, MIRROR_NOTE),
    "B6 flap chord 0.20, flap +-2, cl": Miss(3.984e-05, MIRROR_NOTE),
    "B6 flap chord 0.30, incidence +-2, cl": Miss(2.302e-05, MIRROR_NOTE),
    "B6 flap chord 0.30, flap +-2, cl": Miss(1.496e-05, MIRROR_NOTE),
    "B6 flap chord 0.40, incidence +-2, cl": Miss(2.524e-05, MIRROR_NOTE),
    "B6 flap chord 0.40, flap +-2, cl": Miss(2.528e-05, MIRROR_NOTE),
}
"""Each check that misses its band on the full record run of 2026-12-07 (44 of 44 cases kept),
with its measured band value. Reported, never tuned (ruling R16)."""


def _reason(check: str) -> str:
    band, miss = check.split()[0], REPORTED_MISSES[check]
    return (f"band {band}, check '{check}': measured {miss.value:.4g} above the limit "
            f"{LIMITS[band]:g}; {miss.note}. Reported, not tuned (ruling R16)")


# ---------------------------------------------------------------- the kept results


def test_the_kept_results_are_the_cases_of_the_record():
    kept = read(DATA)
    keys = [entry["key"] for entry in kept.cases]
    assert len(keys) == len(set(keys)), "a key is two times in cases.json"
    files = {p.stem for p in DATA.glob("*.json")} - {Path(n).stem for n in (CASES, RECORD, FAILED)}
    assert files <= set(keys), f"kept results of no case of cases.json: {sorted(files - set(keys))}"
    assert set(kept.failed) <= set(keys) - set(kept.results)
    for entry in kept.cases:
        result = kept.results.get(entry["key"])
        if result is not None:
            assert result["key"] == entry["key"]
            assert result["case"] == entry["case"]


def test_the_kept_results_are_of_the_maker_version_of_the_package():
    """`cases.json` (and so each key) is of the `MAKER_VERSION` of the CFD package now."""
    found = re.findall(r"^MAKER_VERSION\s*:\s*int\s*=\s*(\d+)", PACKAGE_INIT.read_text(),
                       re.MULTILINE)
    assert len(found) == 1, f"{PACKAGE_INIT} has no one line 'MAKER_VERSION: int = N'"
    maker = json.loads((DATA / CASES).read_text())["maker"]
    assert maker == int(found[0]), (
        f"cases.json is of maker {maker}, the package is of maker {found[0]}: run "
        "scripts/rans_section_cases.py (the cases of the new keys), then the record script")


def test_the_kept_data_and_the_record_hold_no_machine_path():
    files = [*sorted(DATA.glob("*.json")), RECORD_DOC]
    bad = [f.name for f in files if "/home/" in f.read_text()]
    assert not bad, f"a path of this machine is in: {bad} (use a path from the home folder)"


def test_the_record_carries_the_start_state_measurement():
    """Ruling R14: the three measured runs of one key, and the value of that key in this
    record."""
    kept = read(DATA)
    block = json.loads((DATA / RECORD).read_text())["start_state"]
    assert [r["urans_ch_f"] for r in block["runs"]] == [-0.0094344, -0.0093158, -0.0093368]
    assert block["spread_ch_f_1_to_2"] == pytest.approx(0.01396, rel=1e-3)
    now = block["this_record"]
    assert now["ch_f"] == kept.results[now["key"]]["value"]["ch_f"]
    assert kept.results[now["key"]]["case"]["f"] == block["case"]["f"]


def test_every_case_of_the_record_has_a_kept_result():
    kept = read(DATA)
    assert not kept.failed, "cases that failed (report them):\n" + "\n".join(
        f"{k}: {v}" for k, v in kept.failed.items())
    if kept.waiting:
        pytest.skip(f"{len(kept.waiting)} of {len(kept.cases)} cases of cases.json did not run "
                    "yet: run scripts/rans_section_cases.py (the full run)")


@pytest.mark.parametrize("band", ["B1", "B2", "B3", "B4", "B5", "B6"])
def test_the_band(band):
    """Each check of the band passes, except the reported misses (each has its own test)."""
    waiting = check_band(bands(read(DATA)), band, REPORTED_MISSES)
    if waiting:
        pytest.skip(waiting)


@pytest.mark.parametrize("check", [
    pytest.param(check, id=check, marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason=_reason(check)))
    for check in REPORTED_MISSES])
def test_a_reported_miss(check):
    """The check passes its band: a strict expected failure. A check that starts to pass fails
    the tier, so the record is read again (ruling R16)."""
    (item,) = [i for i in bands(read(DATA)) if i.check == check] or [None]
    if item is None:
        pytest.fail(f"no check '{check}' in the bands: remove it from REPORTED_MISSES")
    if item.waiting:
        pytest.skip(f"'{check}' reads a case that did not run yet")
    if item.value is None:
        pytest.fail(f"{item.band} {item.name}: no value")
    assert item.value <= item.limit, f"{item.band} {item.name}: {item.value:.4g}"


def test_the_reported_misses_give_their_measured_values():
    """The value in the reason of each reported miss is the value of the kept results (to the
    four digits of the text), so the reason does not go old."""
    found = {i.check: i for i in bands(read(DATA))}
    for check, miss in REPORTED_MISSES.items():
        item = found.get(check)
        assert item is not None, f"no check '{check}' in the bands"
        if item.waiting:
            continue
        assert item.value == pytest.approx(miss.value, rel=1e-3), (check, item.value)


def check_band(items: list[Item], band: str, reported: Collection[str] = ()) -> str:
    """Assert each check of `band` whose cases all have a result and that is not in `reported`
    (so a known miss is never hidden by a check that waits). Give the skip reason that names the
    checks that wait, or "" when none waits."""
    items = [i for i in items if i.band == band]
    found = misses([i for i in items if not i.waiting], band, reported)
    assert not found, f"{len(found)} checks of {band} miss (report them; never tune):\n" + \
        "\n".join(found)
    waiting = [i.name for i in items if i.waiting]
    if not waiting:
        return ""
    return f"{len(waiting)} checks of {band} read cases that did not run yet: " + "; ".join(waiting)


def test_the_record_is_made_from_the_kept_results():
    kept = read(DATA)
    record = json.loads((DATA / RECORD).read_text())
    keys = [entry["key"] for entry in kept.cases]
    assert record["made_from"]["keys"] == keys, \
        "record.json is of another cases.json: run scripts/rans_section_record.py"
    assert record["made_from"]["kept"] == sorted(kept.results), \
        "record.json is of other kept results: run scripts/rans_section_record.py"
    assert record["made_from"]["failed"] == kept.failed
    assert [row["key"] for row in record["rows"]] == keys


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


def _made_up(slope_scale: float = 1.0, drop: str | None = None) -> Kept:
    """Cases and results that meet each band (made up, not CFD): the values of a linear section
    with the Toll slopes times `slope_scale`, and one POC case. `drop` is a key whose value is
    None."""
    cases, results = [], {}
    rows = [(NACA, h, a, d, 1.0, 30.0) for h in TOLL for a, d in
            ((-2.0, 0.0), (0.0, 0.0), (2.0, 0.0), (0.0, -2.0), (0.0, 2.0))]
    rows += [(NACA, HINGE_TOLL, 2.0, 0.0, f, 30.0) for f in GRIDS_FINE[1:]]
    rows += [(NACA, HINGE_TOLL, 2.0, 0.0, 1.0, RADIUS_FAR),
             (NACA, HINGE_TOLL, 0.0, 2.0, 1.0, RADIUS_FAR), ("poc", 0.6486, 0.0, 10.0, 1.0, 30.0)]
    for i, (airfoil, h, a, d, f, r) in enumerate(rows):
        key = f"k{i:02d}"
        toll_a, toll_d = TOLL.get(h, (-0.004, -0.011))
        value = {"cl": 0.11 * a + 0.05 * d, "ch_f": slope_scale * (toll_a * a + toll_d * d)}
        case = {"airfoil": airfoil, "hinge": h, "alpha_deg": a, "flap_deg": d, "re": RE_TOLL,
                "f": f, "radius_c": r}
        cases.append({"key": key, "case": case})
        results[key] = {"key": key, "case": case, "value": None if key == drop else value,
                        "health": {"wall": {"ch_error": 2e-4}}}
    return Kept(cases, results, {}, [])


def _without(kept: Kept, key: str, *, failed: bool) -> Kept:
    """`kept` with no result for `key`: the case failed, or it did not run yet."""
    results = {k: v for k, v in kept.results.items() if k != key}
    if failed:
        return kept._replace(results=results, failed={key: "MeshRefused: made up"})
    return kept._replace(results=results, waiting=[key])


def test_made_up_results_that_meet_the_bands_pass():
    items = bands(_made_up())
    assert {i.band for i in items} == {"B1", "B2", "B3", "B4", "B5", "B6"}
    assert all(i.passes and not i.waiting for i in items), [i for i in items if not i.passes]


def test_a_slope_out_of_its_band_is_a_miss():
    items = bands(_made_up(slope_scale=1.12))  # 12 %: out of B1 (10 %), in B2 (15 %)
    assert len(misses(items, "B1")) == 4
    assert not misses(items, "B2")


def test_a_case_with_no_value_is_a_miss_not_a_skip():
    items = bands(_made_up(drop="k02"))  # flap chord 0.15, incidence +2
    assert not any(i.waiting for i in items)
    assert misses(items, "B2") and "no value" in misses(items, "B2")[0]
    assert len(misses(items, "B6")) == 2  # the cl and ch_f pair of incidence +-2


def test_a_case_with_no_second_hinge_moment_is_a_miss():
    kept = _made_up()
    del kept.results["k00"]["health"]["wall"]["ch_error"]
    assert misses(bands(kept), "B5")


def test_a_failed_case_is_a_miss_not_a_skip():
    items = bands(_without(_made_up(), "k02", failed=True))
    assert not any(i.waiting for i in items)
    assert misses(items, "B2") and misses(items, "B5")


def test_a_case_not_run_yet_skips_only_the_checks_that_read_it():
    items = bands(_without(_made_up(), "k02", failed=False))
    assert {i.band for i in items if i.waiting} == {"B2", "B6"}
    assert not [i for i in items if i.band in ("B1", "B3", "B4", "B5") and i.waiting]
    poc = bands(_without(_made_up(), "k24", failed=False))  # the POC case: no band reads it
    assert not any(i.waiting for i in poc)


def test_a_check_that_waits_does_not_hide_a_miss_of_another_check():
    # Slopes 12 % off Toll (out of B1); the flap -2 case of flap chord 0.15 did not run yet.
    items = bands(_without(_made_up(slope_scale=1.12), "k03", failed=False))
    with pytest.raises(AssertionError, match="3 checks of B1 miss"):
        check_band(items, "B1")
    reason = check_band(bands(_without(_made_up(), "k03", failed=False)), "B1")
    assert reason.startswith("1 checks of B1") and "flap chord 0.15" in reason


def test_a_reported_miss_leaves_its_band_and_no_other_check():
    items = bands(_made_up(slope_scale=1.12))  # 12 %: the 4 checks of B1 miss
    with pytest.raises(AssertionError, match="3 checks of B1 miss"):
        check_band(items, "B1", ["B1 flap chord 0.15, flap slope"])
    assert check_band(items, "B1", [i.check for i in items if i.band == "B1"]) == ""


def test_the_read_rule(tmp_path):
    kept = _made_up(drop="k02")
    (tmp_path / CASES).write_text(json.dumps({"cases": kept.cases}))
    for key, result in kept.results.items():
        (tmp_path / f"{key}.json").write_text(json.dumps(result))
    found = read(tmp_path)
    assert not found.waiting and found.results["k02"]["value"] is None  # kept with no value
    (tmp_path / "k03.json").unlink()
    assert read(tmp_path).waiting == ["k03"]
    (tmp_path / FAILED).write_text(json.dumps({"k03": "MeshRefused: made up"}))
    assert read(tmp_path).waiting == [] and read(tmp_path).failed == {"k03": "MeshRefused: made up"}


def test_the_notes_of_the_reported_misses_hold_the_kept_values():
    """The numbers and words written by hand in the notes of the reported misses are those of
    the kept results, so a note does not go old."""
    kept = read(DATA)
    for check, miss in REPORTED_MISSES.items():
        if not check.startswith("B5 case "):
            continue
        result = kept.results[check.removeprefix("B5 case ")]
        found = re.search(r"hinge ([\d.]+), incidence (-?[\d.]+), flap (-?[\d.]+): ch_forces "
                          r"(\S+), absolute difference (\S+);", miss.note)
        assert found, f"{check}: the note does not read: {miss.note}"
        hinge, alpha, flap, forces, diff = (float(v) for v in found.groups())
        case, wall = result["case"], result["health"]["wall"]
        assert (hinge, alpha, flap) == (case["hinge"], case["alpha_deg"], case["flap_deg"])
        assert forces == pytest.approx(wall["ch_forces"], rel=5e-3), check
        assert diff == pytest.approx(abs(wall["ch_own"] - wall["ch_forces"]), rel=5e-2), check
    spread = json.loads((DATA / RECORD).read_text())["start_state"]["spread_ch_f_1_to_2"]
    assert f"({100 * spread:.2f} % in ch_f" in SPREAD_NOTE
    grid = [next(r for r in kept.results.values()
                 if r["case"]["name"] == NACA and r["case"]["hinge"] == HINGE_TOLL
                 and r["case"]["alpha_deg"] == 2.0 and r["case"]["flap_deg"] == 0.0
                 and r["case"]["f"] == f and r["case"]["radius_c"] == 30.0)
            for f in GRIDS_FINE]
    assert [r["steady"]["class"] for r in grid] == [
        "settled by URANS", "converged", "converged"], "the classes that SPREAD_NOTE gives"
