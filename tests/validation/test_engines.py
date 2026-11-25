"""Record item 14, the two engines (design 19.27, "Record" and "Bands"; plan
2026-11-24-stage2b-warp-engine, task 10): the bands on the values of the record
`docs/validation/stage2a.json` (`pixi run validate-2a --record --items engines`), and one live
march and one live captive case on the two engines through `hs.build`.

- Each march of the record (the twelve marches of the proof probe of design 19.25, 200 steps)
  and each captive case of the band (the captive cases of that probe, the hard case of design
  19.27, the MiniPOC and the five T shapes): each force (moment) component of each part within
  `RUN_BAND` of the largest part force (moment) magnitude of the reference, the largest residual
  of the solve within `RESIDUAL_BAND`, no line of the device engine, and the other health lines
  of the reference. The march with no core is a strict expected failure of its run band
  (rulings P6 and P13); its other checks hold.
- The cases of the limit (rulings P25 and P27): a captive case or a prescribed march in which the
  flow is more than about 90 degrees from the straight run of a part, with the joint angle of
  the part counted with its sign, is not solved by either engine. The record has captive cases
  only. Inside the limit (a signed angle below 91.5 degrees) the two engines agree in the bands.
  Past it (above 95 degrees) the GPU result has the residual line, and the reference gives loads
  far above those of a normal case with NO health line: a known gap of the reference, which the
  test records as a gap. A march past the limit has loads that grow step by step and no line on
  either engine (the GPU engine gives a line only when the fp32 overflow gives a fault): design
  19.28 and `tests/sim/test_engine.py`.
- The test solve of each GPU build (`Simulator.fp32_difference`) within `KERNEL_BAND`.
- The step times are a measurement of the machine with no pass value: the test asserts only that
  they are in the record.

The tests that read the record need no GPU; the live test has the marker `gpu`.
"""

import functools
import json
from pathlib import Path

import pytest

from hydrosandbox.solver.device.compare import KERNEL_BAND, RESIDUAL_BAND, RUN_BAND

pytestmark = pytest.mark.validation_slow

RECORD = Path(__file__).parents[2] / "docs" / "validation" / "stage2a.json"

MARCHES = ("boat sway heave flap", "boat rake held", "boat gust", "boat stop and go",
           "boat short wake", "boat no wake", "minipoc", "t_equal", "t_ahead_flat",
           "t_ahead_4412", "t_behind_flat", "t_behind_4412")
"""The marches of `tests/solver/device/runs.py` (`RUNS`)."""
NO_CORE_RUN = "boat short wake"
NO_CORE_REASON = (
    "rulings P6 and P13: wake_core 0 on the boat (a welded strut foot on a cambered foil, "
    "4.2e-6 m from the foil line; a load point 2.3e-4 m from a path piece of the patch): force "
    "1.70e-3 and moment 1.66e-3 of the largest part force and moment magnitude (task 7, 200 "
    "steps); the reference says that this state is not valid (junction_without_core)")
CAPTIVE = ("boat sway flap", "boat pitch rate", "boat leeway 10 deg joints 15 deg", "minipoc",
           "minipoc leeway 10 deg joints 15 deg", "t_equal", "t_ahead_flat", "t_ahead_4412",
           "t_behind_flat", "t_behind_4412")
"""The captive cases of `tests/solver/device/test_captive.py` (`CAPTIVE`)."""
LIMIT = ("leeway 70 deg yaw +0.35 rad", "leeway 71 deg yaw +0.35 rad",
         "leeway 75 deg yaw +0.35 rad", "leeway 80 deg yaw +0.35 rad",
         "leeway 85 deg yaw +0.35 rad", "leeway 75 deg yaw -0.35 rad",
         "leeway 80 deg yaw -0.35 rad", "leeway 85 deg yaw -0.35 rad",
         "leeway 85 deg no joint angle")
"""The cases of the limit of ruling P25: the reference boat at 6 m/s with a leeway (sway to
port) and the aft yaw joint at +/-0.35 rad (its servo limit) or at 0."""
INSIDE_DEG = 91.5
PAST_DEG = 95.0
"""Ruling P25 (`controller/limit_probe.log`): in band at a signed angle of 91.5 degrees, not at
95.1 degrees."""
INSIDE = ("leeway 70 deg yaw +0.35 rad", "leeway 71 deg yaw +0.35 rad",
          "leeway 75 deg yaw -0.35 rad", "leeway 80 deg yaw -0.35 rad",
          "leeway 85 deg yaw -0.35 rad", "leeway 85 deg no joint angle")
PAST = ("leeway 75 deg yaw +0.35 rad", "leeway 80 deg yaw +0.35 rad",
        "leeway 85 deg yaw +0.35 rad")
GAP_RATIO = 10.0
"""Past the limit the largest part force of the reference is more than this factor above the
normal force (measured: 15 to 5e4)."""
CRAFT = ("boat", "minipoc", "t_equal", "t_ahead_flat", "t_ahead_4412", "t_behind_flat",
         "t_behind_4412")
TIMED = ("minipoc", "boat")
SPEEDS = ("4", "6", "10")
PHASES = ("geometry", "patch", "wake", "matrix", "right side", "solve", "loads", "commit")
HOST = ("write inputs", "poses", "read output")

LIVE_FACTOR = 10.0
"""Ruling P24: a live difference is within this factor of the recorded one (the plan said 2).
The recorded differences are fp32 round-off sizes (1e-7 to 1e-5): one GPU gives the same bits
on each run, another GPU or driver can give other last bits. The bands stay hard."""


@functools.cache
def _item():
    return json.loads(RECORD.read_text())["engines"]


def test_item_14_has_each_case_of_the_device_tests():
    item = _item()
    assert set(item["march"]) == set(MARCHES)
    assert set(item["captive"]) == set(CAPTIVE) | set(LIMIT)
    assert set(item["crafts"]) == set(CRAFT)
    for name in MARCHES:
        expected = "no_core" if name == NO_CORE_RUN else "run"
        assert item["march"][name]["band"] == expected, name
    for name in CAPTIVE:
        assert item["captive"][name]["band"] == "run", name
    for name in LIMIT:
        assert item["captive"][name]["band"] == "limit", name


MARCH_PARAMS = [
    pytest.param(name, marks=pytest.mark.xfail(strict=True, raises=AssertionError,
                                               reason=NO_CORE_REASON))
    if name == NO_CORE_RUN else name
    for name in MARCHES
]


@pytest.mark.parametrize("name", MARCH_PARAMS)
def test_item_14_a_march_is_in_the_run_band(name):
    case = _item()["march"][name]
    assert case["force"] <= RUN_BAND, case["force"]
    assert case["moment"] <= RUN_BAND, case["moment"]


@pytest.mark.parametrize("name", MARCHES)
def test_item_14_a_march_has_the_residual_band_and_the_health_of_the_reference(name):
    case = _item()["march"][name]
    assert case["steps"] == 200
    assert case["residual"] <= RESIDUAL_BAND, case["residual"]
    assert case["device_lines"] == []
    assert case["other_lines_equal"]


@pytest.mark.parametrize("name", CAPTIVE)
def test_item_14_a_captive_case_is_in_the_run_band(name):
    case = _item()["captive"][name]
    assert case["force"] <= RUN_BAND, case["force"]
    assert case["moment"] <= RUN_BAND, case["moment"]
    assert case["residual"] <= RESIDUAL_BAND, case["residual"]
    assert case["solve_runs"] == 1
    assert case["device_lines"] == []
    assert case["other_lines_equal"]


def test_item_14_has_limit_cases_on_both_sides_of_the_limit():
    assert sorted(INSIDE + PAST) == sorted(LIMIT)
    for name in INSIDE:
        assert _item()["captive"][name]["signed_deg"] < INSIDE_DEG, name
    for name in PAST:
        assert _item()["captive"][name]["signed_deg"] > PAST_DEG, name


@pytest.mark.parametrize("name", INSIDE)
def test_item_14_a_case_inside_the_limit_is_in_the_bands(name):
    # Ruling P25: below a signed angle of 91.5 degrees the two engines agree.
    case = _item()["captive"][name]
    assert case["limit"] == "inside"
    assert case["force"] <= RUN_BAND, case["force"]
    assert case["moment"] <= RUN_BAND, case["moment"]
    assert case["residual"] <= RESIDUAL_BAND, case["residual"]
    assert case["device_lines"] == [] and case["other_lines_equal"]
    assert case["warp_health"] == case["reference_health"] == []


@pytest.mark.parametrize("name", PAST)
def test_item_14_a_case_past_the_limit_has_the_residual_line_and_the_reference_gap(name):
    # Ruling P25: above 95 degrees neither engine solves the case. The GPU result has the
    # residual line. The reference loads are far above those of a normal case and the reference
    # gives no health line: a known gap of the reference (no health line for this state); a
    # change of the reference is a decision of Denis. Past the limit the record has no
    # difference of the two results (they are not valid).
    case = _item()["captive"][name]
    assert case["limit"] == "past"
    assert any(line.startswith("solve residual ") for line in case["warp_health"])
    assert case["residual"] > RESIDUAL_BAND
    assert case["reference_force_ratio"] > GAP_RATIO, case["reference_force_ratio"]
    assert case["reference_health"] == []
    assert "force" not in case and "moment" not in case


@pytest.mark.parametrize("craft", CRAFT)
def test_item_14_the_test_solve_of_each_build_is_in_the_kernel_band(craft):
    # Design 19.27, decision 14 (the case of ruling P22): above `KERNEL_BAND` each result of the
    # simulator gets a health line.
    difference = _item()["crafts"][craft]["fp32_difference"]
    assert 0.0 < difference <= KERNEL_BAND, difference


def test_item_14_has_the_step_times_with_no_pass_value():
    timing = _item()["timing"]
    assert timing["gpu_before"]
    for craft in TIMED:
        for speed in SPEEDS:
            case = timing["step"][craft][speed]
            assert 0.0 < case["p50_ms"] <= case["p99_ms"], (craft, speed, case)
            assert set(case["phases_ms"]) == {*PHASES, *HOST, "graph"}, (craft, speed)
            assert all(value > 0.0 for value in case["phases_ms"].values()), (craft, speed)
        assert set(timing["captive"][craft]) == {"one_run", "two_runs"}
        assert timing["captive"][craft]["one_run"]["solve_runs"] == 1
        assert timing["captive"][craft]["two_runs"]["solve_runs"] == 2
        assert set(timing["build"][craft]) == {"warp_ms", "reference_ms"}


@pytest.mark.gpu
@pytest.mark.parametrize("group, name", [("march", "boat rake held"),
                                         ("captive", "boat sway flap")])
def test_a_live_case_on_the_two_engines_gives_the_recorded_differences(gpu, group, name):
    # The worst march of task 7 and a captive case inside the servo limits, again through
    # `hs.build`, `Simulator.prescribed` and `Simulator.captive` with each engine (the functions
    # of the record script; ruling P26). The bands are hard; the tie to the record is
    # `LIVE_FACTOR` (ruling P24).
    from scripts import validate_stage2a as script

    live = script.engine_differences(script.engine_values(group, name, "reference"),
                                     script.engine_values(group, name, "warp"))
    assert live["force"] <= RUN_BAND, live["force"]
    assert live["moment"] <= RUN_BAND, live["moment"]
    assert live["residual"] <= RESIDUAL_BAND, live["residual"]
    assert live["device_lines"] == [] and live["other_lines_equal"]
    recorded = _item()[group][name]
    for key in ("force", "moment", "residual"):
        assert recorded[key] / LIVE_FACTOR <= live[key] <= recorded[key] * LIVE_FACTOR, (
            key, live[key], recorded[key])
