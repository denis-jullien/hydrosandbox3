"""The record of the free surface, `docs/validation/free_surface.json` (free-surface design
section 8: checks W3 to W5, M1 to M4, S1, S2, B1 to B3). No case runs: the test reads the file.

The bands (the global constraints of the stage 5 plan): W5, 1 % on C_Zr (walree1999 Table 5.2);
M1, 3 % on the slope ratio at h/c >= 1 (wadlin1955 Fig. 15(e)); W4 part 1, the settled
difference of "image" plus 1e-3; S1, 4 ms (the owner ruling of 2026-12-09 keeps the miss: a
strict expected failure). The other checks are records: the test checks that they are finite.
A band that fails is a strict expected failure with the ruling of the controller (W5 at Fn_c
1.6, stage 5 decisions task 4, `W5_RULING`; M1 at 15 fps, task 12 fix round 1, `M1_RULING`):
the band is not changed, and a later run that passes makes the tier fail, so the record is read
again. `scripts/validate_free_surface.py` makes the file and the page
`docs/validation/free_surface.md`.
"""

import json
import math

import pytest

from scripts.validate_free_surface import (
    DATA,
    M1_BAND,
    M1_FAILED,
    M1_RULING,
    PAGE,
    PARTS,
    RECORD,
    S1_GATE_MS,
    S1_RULING,
    W2_RECORD,
    W4_ADD,
    W5_BAND,
    W5_RULING,
    page,
)


def _record() -> dict:
    return json.loads(RECORD.read_text())


def _finite(*values) -> bool:
    return all(isinstance(v, float | int) and math.isfinite(v) for v in values)


def test_the_record_has_each_part_of_a_full_run():
    record = _record()
    missing = set(PARTS) - set(record)
    assert not missing, f"no {sorted(missing)}: run scripts/validate_free_surface.py"
    for part in PARTS:
        assert record[part]["version"]["commit"] and record[part]["version"]["date"], part
        assert record[part]["coarse"] is False, f"{part} is a coarse run"


def test_the_page_is_made_from_the_record():
    assert PAGE.read_text() == page(_record())


def _w5_rows():
    return [r for r in _record()["w5"]["rows"] if r["banded"]]


@pytest.mark.parametrize("froude", [
    pytest.param(1.6, marks=pytest.mark.xfail(strict=True, raises=AssertionError,
                                              reason=W5_RULING)),
    3.2, 6.4])
def test_w5_c_zr_against_walree_table_5_2(froude):
    (row,) = [r for r in _w5_rows() if r["chord_froude"] == froude]
    assert _finite(row["c_zr"], row["c_xr"])
    assert abs(row["c_zr_error"]) <= W5_BAND, (
        f"Fn_c {froude}: C_Zr {row['c_zr']:.4f} against {row['walree_c_zr']} "
        f"({100 * row['c_zr_error']:+.2f} %, band {100 * W5_BAND:g} %); health "
        f"{row['cases']['wave']['health']}")


def _m1_misses(rows: list[dict]) -> list[str]:
    return [f"{r['speed_fps']:g} fps: {r['ratio_to_4_09']:.4f} against {r['measured']:.4f} "
            f"({100 * r['error']:+.2f} %, read '{r['how']}')"
            for r in rows if abs(r["error"]) > M1_BAND]


@pytest.mark.parametrize("depth", [1.09, 2.09, 3.09])
def test_m1_slope_ratio_against_wadlin_fig_15e(depth):
    """Each banded point but those of `M1_FAILED` (they have their own strict xfail)."""
    rows = [r for r in _record()["m1"]["ar4"] if r["depth_c"] == depth]
    assert len(rows) == 5 and all(r["banded"] for r in rows)
    kept = [r for r in rows if (r["speed_fps"], depth) not in M1_FAILED]
    misses = _m1_misses(kept)
    assert not misses, f"h/c {depth}, band {100 * M1_BAND:g} %: " + "; ".join(misses)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=M1_RULING)
@pytest.mark.parametrize("speed_depth", sorted(M1_FAILED))
def test_m1_at_15_fps_against_wadlin_fig_15e(speed_depth):
    speed, depth = speed_depth
    (row,) = [r for r in _record()["m1"]["ar4"]
              if r["depth_c"] == depth and r["speed_fps"] == speed]
    misses = _m1_misses([row])
    assert not misses, f"h/c {depth}, band {100 * M1_BAND:g} %: " + "; ".join(misses)


def test_m1_records_are_finite():
    m1 = _record()["m1"]
    assert all(_finite(r["ratio_to_4_09"], r["slope_per_deg"]) for r in m1["ar4"])
    assert m1["ar10"] and all(_finite(r["ratio"]) for r in m1["ar10"])


def test_w4_the_march_settles_to_the_steady_solve_at_a_trim():
    p1 = _record()["w4"]["part_1"]
    image, wave = p1["image"]["difference"], p1["wave"]["difference"]
    assert p1["band"] == pytest.approx(image + W4_ADD)
    assert wave <= image + W4_ADD, f"wave {wave:.3e} against image {image:.3e} + {W4_ADD:g}"


def test_w4_heave_and_w3_records_are_finite():
    record = _record()
    p2 = record["w4"]["part_2"]
    assert _finite(p2["largest_difference_over_range"], p2["phase_lag_deg"],
                   p2["amplitude_ratio"])
    w3 = record["w3"]
    assert all(_finite(r["kj_wave_drag_n"], r["wu_d4_n"], r["wu_d4_plus_2_d23_n"]) for r in w3["rows"])
    # The self-test of the wu1953 integrals: the elliptic loading against eq. (63) and the limit
    # kappa -> 0 against -2 (D2 + D3).
    assert abs(w3["self_test"]["elliptic_ratio"] - 1.0) < 1e-3
    assert abs(w3["self_test"]["limit_ratio"] - 1.0) < 1e-2


def test_m2_m3_m4_records_are_finite():
    record = _record()
    for panel in record["m2"]["panels"].values():
        for run in panel["runs"].values():
            assert all(_finite(r["c_lr"], r["c_dr"]) for r in run["rows"])
    for row in record["m3"]["rows"]:
        assert _finite(row["flap increment ratio"]["model"])
    w3 = record["w3"]["rows"]
    assert all(_finite(r["code_total_over_wu_total"]) for r in w3)
    assert record["m4"]["rows"] and all(_finite(r["ratio"]) for r in record["m4"]["rows"])


def test_s2_and_b_records_are_finite():
    record = _record()
    s2 = record["s2"]
    assert s2["iterations"] > 0
    for march in ("heave", "roll"):
        assert s2[march]["steps"] > 0 and _finite(s2[march]["largest"])
    b = record["b"]
    assert set(b["b1"]) == {"none", "wave"}
    assert all(_finite(v["roll_pole"]["real"]) for v in b["b1"].values())
    assert set(b["b3"]) == {"image", "wave"}
    assert set(b["b1_boat"]) == {"none", "wave"}
    for value in b["b3"].values():
        by_part = value["captive_dfz_dheight_n_per_m_by_part"]
        assert by_part["sum"] == pytest.approx(value["captive_total_dfz_dheight_n_per_m"],
                                               rel=1e-6)
        assert {"front_strut_port", "front_strut_stbd"} <= set(by_part)
    split = b["b3"]["wave"]["jacobian_height_split"]
    for i in range(6):
        assert split["column"][i] == pytest.approx(
            split["held_statics"][i] + split["terms"][i] + split["flow"][i], abs=1e-9)
    for value in b["b2"].values():
        if "error" in value:
            assert value["iterates"] and all("health" in it for it in value["iterates"])


def test_w2_record_of_the_table_check():
    w2 = _record()["w2"]
    assert w2["table_at_craft_pairs"]["worst"] <= w2["band"] == 1e-3
    assert w2["near_track_corner"]["stated_limit"]


def test_w2_record_is_the_text_of_the_script():
    # The w2 part copies `W2_RECORD` (no case runs): a change of that text needs a run of
    # `--parts w2` on the committed tree, so that the stamp of the part names the commit of the
    # text (final review of stage 5 decisions, minor 1).
    w2 = dict(_record()["w2"])
    for run_field in ("version", "wall_s", "coarse"):
        del w2[run_field]
    assert w2.pop("pass") is (W2_RECORD["table_at_craft_pairs"]["worst"] <= W2_RECORD["band"])
    assert w2 == W2_RECORD


def test_s1_records_the_tree_and_the_load():
    s1 = _record()["s1"]
    for case in ("none factors", "image factors", "wave factors", "wave coupled"):
        assert _finite(s1[case]["median_ms"], s1[case]["load_average_before"][0]), case
        assert s1[case]["commit"] and isinstance(s1[case]["changed"], list), case


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=S1_RULING)
def test_s1_wave_step_time_gate():
    """The MiniPOC step with "wave" and "factors" at 6 m/s, ride height 0.15 m: under 4 ms. A
    strict expected failure (the owner ruling); a run that passes fails the tier, so the record
    is read again."""
    median = _record()["s1"]["wave factors"]["median_ms"]
    assert median <= S1_GATE_MS, f"{median:.3f} ms against {S1_GATE_MS} ms"


@pytest.mark.parametrize("name", ["wadlin1955_ar4", "morch1992_tandem", "day2019_moth",
                                  "martinezbarbera2025_shallow", "walree1999_table52"])
def test_each_data_file_names_its_source_and_method(name):
    data = json.loads((DATA / f"{name}.json").read_text())
    text = json.dumps(data["source"])
    assert any(key in text for key in ("wadlin1955", "walree1999", "day2019",
                                       "martinezbarbera2025", "morch1992"))
    method = data["source"].get("method")
    assert isinstance(method, str) and len(method.split()) >= 15, (
        f"{name}: source.method must say how the values were read (a sentence or more)")
