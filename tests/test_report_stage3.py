"""The tooling of the report of stage 3 (`scripts/report_stage3.py`, rulings W3 and W12 of the
stage 3 plan): one physical motion on two crafts with two body origins and two sets of axes.

A typed craft (the small reference boat) and the same craft moved by a known offset, written in
other axes and with its yaw joint turned the other way (its axis negated) give the same wrench of
the craft and of each part about one point, in body axes, to round-off, in each captive case of
the baseline (plain, moved, with tables), when the motion has no rotation rate. With rotation
rates the straight wake of a captive solve runs along the velocity of the body origin
(`hydrosandbox.sim.simulator`): two origins give two wakes, so the test gives the moved craft the
wake of the old origin (`wake_along`), and the wrenches agree to round-off again.

Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.axes import turn_of
from hydrosandbox.definition.axes import turn_matrix, turn_vector
from scripts.report_stage3 import compared, same_bits
from scripts.report_tools import (
    Change,
    Variant,
    about_old_origin,
    captive_case,
    matrix_to_file,
    moved_craft,
    moved_nu,
    negated,
    rebuilt,
    to_file,
)
from tests.baseline.crafts import MOVED, TEST_TABLES, small_reference_boat
from tests.baseline.record import NU

AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
DR = (-0.85, 0.0, 0.135)
"""The offset of the MiniPOC: its craft file has its origin at this point of the typed body."""

BOUND = 1e-11
"""The largest relative difference that is round-off: the force over the total force, the moment
over the total force times the span of the front foil. The moved craft has each place one
rounding of `p - dr` from the old place (at most 1.1e-16 x 1 m) and the turn by index and sign
adds none; the solve gives that to the loads times its conditioning. Measured: at most 7.6e-15
(force) and 1.7e-15 (moment) on the small reference boat, 2.0e-13 on the MiniPOC (step 0 of
`docs/validation/stage3.md`). The bound is 50 times the MiniPOC value. With the wake of the new
origin (the model) the difference is 2.5e-3 to 4.2e-3: eight orders above the bound."""


def test_the_velocity_of_the_new_origin_and_the_moment_about_the_old_one():
    nu = np.array([6.0, 0.3, 0.2, 0.02, 0.03, 0.04])
    # omega x dr by hand: (0.03 * 0.135 - 0.04 * 0, 0.04 * -0.85 - 0.02 * 0.135,
    # 0.02 * 0 - 0.03 * -0.85)
    assert np.allclose(moved_nu(nu, DR), [6.00405, 0.3 - 0.0367, 0.2 + 0.0255, 0.02, 0.03, 0.04],
                       rtol=0, atol=1e-15)
    # A force of 10 N down at the new origin has the moment dr x F about the old origin.
    wrench = about_old_origin([0.0, 0.0, 10.0, 0.0, 0.0, 0.0], DR)
    assert np.allclose(wrench, [0.0, 0.0, 10.0, 0.0, 8.5, 0.0], rtol=0, atol=1e-15)
    assert negated({"yaw": 0.03, "rake": 0.04}, ("yaw",)) == {"yaw": -0.03, "rake": 0.04}


@pytest.mark.parametrize("words", [("+x", "-y", "-z"), ("-x", "+y", "-z"), ("+y", "+z", "+x")])
def test_the_file_axes_are_the_inverse_of_the_turn_of_the_craft(words):
    turn = turn_of(words)
    vector = (0.25, -1.5, 3.0)
    assert turn_vector(turn, to_file(words, vector)) == vector
    matrix = ((1.0, 0.2, -0.3), (0.2, 2.0, 0.4), (-0.3, 0.4, 3.0))
    assert turn_matrix(turn, matrix_to_file(words, matrix)) == matrix


def _variants():
    craft, solve = small_reference_boat()
    # "none": the check of stage 3 is in unbounded water (free-surface design D1).
    solve = solve.with_(free_surface="none")
    tables = hs.read_section_tables(TEST_TABLES / "boat")
    moved = moved_craft(craft, DR, AXES, ("yaw",))
    return (Variant(craft, solve, tables, (0.0, 0.0, 0.0), ()),
            Variant(moved, solve, tables, DR, ("yaw",)))


@pytest.mark.parametrize("case", ["plain", "moved", "tables"])
def test_a_moved_craft_gives_the_same_wrenches_to_round_off(case):
    today, moved = _variants()
    assert moved.craft.axes == AXES
    assert moved.craft.thing("yaw", hs.Joint).axis == tuple(
        -v for v in today.craft.thing("yaw", hs.Joint).axis)
    angles = MOVED["small_reference_boat"] if case == "moved" else {}
    nu = np.array(NU)
    still = np.concatenate((nu[:3], np.zeros(3)))
    scale = 0.8  # the span of the front foil of the reference boat, m
    for label, base, other in (
        ("no rate", captive_case(today, still, angles, case == "tables"),
         captive_case(moved, still, angles, case == "tables")),
        ("wake of the old origin", captive_case(today, nu, angles, case == "tables"),
         captive_case(moved, nu, angles, case == "tables", wake=nu)),
    ):
        force = np.linalg.norm(base["total"][:3])
        assert force > 10.0
        pairs = [(base["total"], other["total"])]
        pairs += [(base["parts"][name], other["parts"][name]) for name in base["parts"]]
        for a, b in pairs:
            d = np.asarray(b) - np.asarray(a)
            assert np.linalg.norm(d[:3]) / force < BOUND, (label, d)
            assert np.linalg.norm(d[3:]) / (force * scale) < BOUND, (label, d)
        assert np.allclose(other["cg_m"], base["cg_m"], rtol=0, atol=1e-15)


def test_a_craft_made_again_with_no_change_has_the_same_ids():
    craft, _ = small_reference_boat()
    assert rebuilt(craft, Change()).ids == craft.ids


def test_a_vn300_is_made_again_and_moved_with_its_place_and_axes():
    craft, _ = small_reference_boat()
    ins = hs.Vn300("ins", (0.2, 0.0, -0.15), x_axis=(0.0, 1.0, 0.0))
    craft = hs.Craft(craft.name, [*craft.parts, ins], body=craft.body,
                     actuators=list(craft.actuators))
    assert rebuilt(craft, Change()).ids == craft.ids
    moved = next(part for part in moved_craft(craft, DR, AXES).parts if part.name == "ins")
    assert isinstance(moved, hs.Vn300)
    assert moved.position_m == pytest.approx((0.2 - DR[0], 0.0, -0.15 - DR[2]), abs=1e-15)
    assert (moved.x_axis, moved.z_axis) == ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def test_compared_is_a_bit_compare_and_gives_the_paths_of_one_run(tmp_path):
    # Task 11 re-review N9: +0.0 and -0.0 differ; a NaN equals a NaN; a number path that only
    # one run has inside a common record is reported, not dropped.
    before = {"_code": {"commit": "a"}, "case": {"x": 0.0, "y": [1.0, float("nan")], "gone": 2.0},
              "old": {"z": 1.0}}
    now = {"_code": {"commit": "b"}, "case": {"x": -0.0, "y": [1.0, float("nan")], "new": 3.0},
           "fresh": {"w": 1.0}}
    path = tmp_path / "report_cache.json"
    path.write_text(json.dumps(before))
    found = compared(now, path)
    assert (found["records"], found["numbers"], found["equal"]) == (1, 3, 2)
    assert found["moved_count"] == 1 and found["moved"][0]["path"] == "case/x"
    assert found["paths_only_now"] == ["case/new"] and found["paths_only_before"] == ["case/gone"]
    assert found["only_now"] == ["fresh"] and found["only_before"] == ["old"]
    assert same_bits(float("nan"), float("nan")) and not same_bits(0.0, -0.0)
