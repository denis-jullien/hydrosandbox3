"""The acceptance of the POC craft file `vessels/poc/poc.py` at 25 kt (design
`2026-12-21-poc-craft-design.md`, section 6.9, items 3 to 6), with the kept section tables of
the POC.

The craft and the solve of the file (`tables="kept"`, free surface "wave"; in a test process the
coarse wave table, `tests/conftest.py`), the Warp engine, the store of `HS_STORE_POC`. The
captive cases are at 25 kt (12.861 m/s), pitch 0, the body origin 1.0 m above calm water, rake
0. The trim is that of item 5: 25 kt, pitch 0, height 1.0 m, the two sides tied, yaw 0; flaps,
rakes and shafts free.

Each tolerance is the next round value above the value measured on this tree (in the comment).
A test that fails for a physical reason (a strip that lifts down, a row outside its tolerance)
is a stop of the plan (S2, S3), not a tolerance to widen. `scripts/poc_craft_record.py` writes
the same values, the loads of each part and the band trims for `docs/validation/poc_craft.md`.

The tests need the kept tables of the POC: marks `gpu` and `plant_run`, skipped unless
`HS_STORE_POC` names the folder of a store that has them (as `tests/vessels/test_sifly_engines.py`).
Body axes: +x forward, +y starboard, +z down; N and N m about the body origin."""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.sim.trim import rows
from hydrosandbox.store import Store

pytestmark = [
    pytest.mark.gpu,
    pytest.mark.plant_run,
    pytest.mark.skipif(
        "HS_STORE_POC" not in os.environ,
        reason="needs HS_STORE_POC: the folder of a store with the kept section tables of the POC"),
]

ROOT = Path(__file__).parents[2]
CRAFT_FILE = ROOT / "vessels" / "poc" / "poc.py"
KNOT_MS = 1852.0 / 3600.0
SPEED_MS = 25 * KNOT_MS
"""Decision 5 of Denis, 2026-12-20: the first flight at 25 kt and 1.0 m."""
HEIGHT_M = 1.0
FLAP_RAD = math.radians(5.0)
"""Spec 6.9 item 4."""
ROLL_ONE_FLAP_FLOOR_NM = 1e4
"""The smallest size of the roll moment with one flap at +5 deg, N m (no source; the test
comment gives the measured value)."""
SHAFT_LIMIT_REVPS = 29.17
"""The shaft limit of the craft file (3500 rpm, gear ratio 2.0: `Propeller01.bic:13-28`)."""

OTHER_SIDE_LIFT_SHARE = 0.2
"""The largest share of the lift change of the flapped side that the other side may show with
one flap at +5 deg (no source). Measured in the record of Task 9 (`poc_craft_record.json`): the
other side changes by +7200.2 N (port flap) and +7200.2 N (starboard flap) against +67148.4 N
and +67147.4 N on the flapped side, a share of 0.107 (the two halves are one lifting part with
one lattice; the cause of the share was not measured apart). The limit is about twice the
measured share: a flap command that moves both flaps gives a share of 1."""

ROLL_GUARD_NM = 12.0
"""The guard limit of the roll row of the 25 kt trim, N m (no source; see the trim test)."""

MIRROR_N = 1.0
"""The largest difference of a strip force of the front foil and that of its mirror strip, N.
Measured: 0.53 N with the flaps at 0 and 0.87 N with both flaps at +5 deg. Before the node line
rule at a joint (spec 6.2, "The node line of the lattice at a joint") it was 3.41 and 5.50 N."""


class Poc:
    """The craft of the file, its simulator with the store of `HS_STORE_POC`, and the trim
    problem of item 5 (the two sides tied)."""

    def __init__(self) -> None:
        loaded = hs.load(CRAFT_FILE, params={})
        assert loaded.solve is not None
        self.craft, self.solve = loaded.craft, loaded.solve
        self.made = hs.mesh(self.craft, self.solve)
        self.sim = hs.build(self.craft, self.made, self.solve,
                            store=Store(Path(os.environ["HS_STORE_POC"])))
        thing = self.craft.thing
        self.flaps = (thing("flap_port", hs.Flap), thing("flap_stbd", hs.Flap))
        self.yaw = (thing("yaw_port", hs.Joint), thing("yaw_stbd", hs.Joint))
        rake = (thing("rake_port", hs.Joint), thing("rake_stbd", hs.Joint))
        self.prop = (thing("prop_port", hs.Propeller), thing("prop_stbd", hs.Propeller))
        ties = {s.command: p.command for p, s in (self.flaps, self.yaw, rake, self.prop)}
        self.problem = self.sim.trim_problem(motion=hs.STRAIGHT, ties=ties)
        # The y of each strip of the front foil: the mean of its collocation points.
        lattice = self.made.lattices["front_foil"]
        self.strip_y = np.asarray(lattice.collocation, dtype=float)[..., 1].mean(axis=1)

    def captive(self, port_rad: float, stbd_rad: float) -> hs.Result:
        angles = {self.flaps[0].angle: port_rad, self.flaps[1].angle: stbd_rad}
        return self.sim.captive(hs.Captive({hs.flight.surge: SPEED_MS}, angles,
                                           pose={hs.flight.height: HEIGHT_M,
                                                 hs.flight.pitch: 0.0}))

    def front_strips(self, result: hs.Result) -> np.ndarray:
        """The force of each strip of the front foil (S, 3): the lattice force and the section
        drag of the strip."""
        load = result.loads.of(self.craft.part("front_foil", hs.Foil))
        return np.asarray(load.strip_force_n, dtype=float) + np.asarray(load.strip_drag_n,
                                                                        dtype=float)


@pytest.fixture(scope="module")
def poc() -> Poc:
    return Poc()


@pytest.fixture(scope="module")
def level(poc):
    return poc.captive(0.0, 0.0)


@pytest.fixture(scope="module")
def trim(poc):
    pins = {hs.flight.speed: SPEED_MS, hs.flight.height: HEIGHT_M, poc.yaw[0].command: 0.0,
            hs.flight.pitch: 0.0}
    return poc.problem.solve(pins)


def _mirror_error(poc: Poc, strips: np.ndarray) -> float:
    """The largest difference of a strip force and the force of its mirror strip (x and z
    equal, y opposite), N. The strips of the lattice go from port to starboard."""
    # The strip places are mirror images within 1e-4 m (measured 4.6e-5 m before and after the
    # joint rule of spec 6.2; the file is symmetric to 0.057 mm at the wing leading edge, the
    # comment of `front_parts` of the craft file).
    np.testing.assert_allclose(poc.strip_y, -poc.strip_y[::-1], atol=1e-4)
    mirror = strips[::-1] * np.array([1.0, -1.0, 1.0])
    return float(np.abs(strips - mirror).max())


def _side_lift(poc: Poc, strips: np.ndarray) -> tuple[float, float]:
    """The lift (-z force) of the port and the starboard strips of the front foil, N."""
    port = poc.strip_y < 0.0
    return float(-strips[port, 2].sum()), float(-strips[~port, 2].sum())


def test_each_strip_of_the_front_foil_lifts_up(poc, level):
    strips = poc.front_strips(level)
    # Measured: the force z of each strip is from -17539.4 N (the strips beside the centre
    # plane) to -7131.5 N (the narrow strip 4 beside the strut junction).
    print("front strip fz", strips[:, 2].round(1).tolist())
    assert (strips[:, 2] < 0.0).all()


def test_the_port_and_starboard_strips_are_mirror_images(poc, level):
    error = _mirror_error(poc, poc.front_strips(level))
    print("mirror error", error)
    assert error < MIRROR_N


def test_each_elevator_lifts_up_at_rake_zero(poc, level):
    # Measured: -3375.5 N (port) and -3375.8 N (starboard); the draft had -3025 and -2903 N.
    for name in ("elevator_port", "elevator_stbd"):
        load = level.loads.of(poc.craft.part(name))
        fz = float(load.wrench_body[2] + load.viscous_wrench_body[2])
        print(name, "fz", fz)
        assert fz < 0.0


def test_both_flaps_at_5_degrees_add_lift_on_each_side(poc, level, trim):
    flapped = poc.captive(FLAP_RAD, FLAP_RAD)
    strips = poc.front_strips(flapped)
    before, after = _side_lift(poc, poc.front_strips(level)), _side_lift(poc, strips)
    roll = float(flapped.total_wrench_body[3])
    # Measured: the lift of each side 121930 and 121928 N at flaps 0, 196099 and 196096 N at +5
    # deg; mirror 0.87 N; roll moment +7.99 N m against the tolerance of the trim row, 22.04 N m
    # (+28.66 N m before the node line rule at a joint, spec 6.2: the stop of Task 9).
    print("side lift", before, after, "mirror", _mirror_error(poc, strips), "roll", roll)
    assert after[0] > before[0] and after[1] > before[1]
    assert _mirror_error(poc, strips) < MIRROR_N
    assert abs(roll) <= trim.tolerance_of(rows.moment_x)


def test_one_flap_at_5_degrees_rolls_away_from_its_side(poc, level):
    # More lift on the port side (y < 0, force toward -z) gives a roll moment y Fz > 0 about +x:
    # the starboard side goes down. On the starboard side the sign is opposite.
    port = float(poc.captive(FLAP_RAD, 0.0).total_wrench_body[3])
    stbd = float(poc.captive(0.0, FLAP_RAD).total_wrench_body[3])
    # Measured: +98613.3 N m (port flap) and -98600.4 N m (starboard flap). The floor of 1e4 N m
    # has no source: it is about 10 % of the measured size and far above the round-off (the roll
    # of the symmetric case is +7.99 N m), so a flap that does not move the lift fails.
    print("roll port flap", port, "starboard flap", stbd)
    assert port > ROLL_ONE_FLAP_FLOOR_NM and stbd < -ROLL_ONE_FLAP_FLOOR_NM
    # The other flap stays at 0: its side lift changes by a small share of the flapped side.
    before = np.array(_side_lift(poc, poc.front_strips(level)))
    port_side = np.array(_side_lift(poc, poc.front_strips(poc.captive(FLAP_RAD, 0.0)))) - before
    stbd_side = np.array(_side_lift(poc, poc.front_strips(poc.captive(0.0, FLAP_RAD)))) - before
    print("side lift change, port flap", port_side, "starboard flap", stbd_side)
    assert abs(port_side[1]) < OTHER_SIDE_LIFT_SHARE * port_side[0]
    assert abs(stbd_side[0]) < OTHER_SIDE_LIFT_SHARE * stbd_side[1]


def test_the_trim_at_25_kt_holds_its_six_rows(trim):
    # Measured (N, N m): force_x +0.039, force_y -0.232, force_z +0.035 (tolerance 2.942);
    # moment_x +5.857, moment_y +1.118, moment_z -2.022 (tolerance 22.04). The tolerances are
    # those of the trim. Before the node line rule at a joint (spec 6.2) the roll row was +18.55
    # and the yaw row -20.43.
    print(trim)
    for name in ("force_x", "force_y", "force_z", "moment_x", "moment_y", "moment_z"):
        row = getattr(rows, name)
        assert abs(trim.row_left(row)) <= trim.tolerance_of(row), name
    # A test limit with no source, between the measured +5.84 N m and the +18.55 N m of the tree
    # before the node line rule (design 6.2), so the loss of the rule fails this test.
    assert abs(trim.row_left(rows.moment_x)) < ROLL_GUARD_NM


def test_the_propeller_at_the_trim_is_inside_its_curve(poc, trim):
    prop = poc.prop[0]
    shaft = poc.sim.command(trim).values[prop.command]
    assert prop.open_water is not None
    low, high = prop.open_water.j_range
    advance_ratio = (1.0 - prop.open_water.wake_fraction) * SPEED_MS / (shaft * prop.diameter_m)
    # Measured: shaft 23.2467 rev/s, J 0.98578.
    print("shaft", shaft, "J", advance_ratio)
    assert (low, high) == (pytest.approx(0.5), pytest.approx(1.35))
    assert low < advance_ratio < high
    assert shaft < SHAFT_LIMIT_REVPS
