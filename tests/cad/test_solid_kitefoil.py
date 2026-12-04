"""The kitefoil as solid parts (stage 3, Task 8; ruling W5): its front wing, stabiliser and mast cut
from `vessels/kitefoil/assets/` with the placement of `vessels/kitefoil/define.py`, against the 40
stations by hand of today (the frozen typed kitefoil, `tests/built_crafts.py`).

The measure script and its output are in the report of Task 8 (fix round 1). The numbers here are
the measured ones (one run, 2026-12-03): the counts of the cuts of the tolerance rule at the
default `solid_tolerance` 0.01. The dense measure of this test: the exact distance of the kernel
from the blend (and from today's parts) to the solid at DENSE places, 42 points each. The gate of
the mesh (`source_distance`) measures at 200 other places (`solid_file.GATE_PLACES`; the measure
script gives the 200-place numbers).
"""

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.cad import open_step, solid_file
from hydrosandbox.cad.solid_file import SolidBlend, SolidShape
from hydrosandbox.store import Store
from tests.built_crafts import ROOT, typed_kitefoil

# One worker of pytest-xdist (`--dist loadgroup`) for the module: its tests share the cuts of the
# module fixture `kitefoil` (one first build, about 70 s).
pytestmark = [pytest.mark.cad_slow, pytest.mark.xdist_group("kitefoil-solid")]

STEP = ROOT / "vessels/kitefoil/assets/V05_final_view_003_clean2.STEP"
PLACEMENT = hs.Placement((0.0, -0.088, 0.0), hs.Axes("-x", "+y", "-z"), "mm")  # define.py
SOLIDS = {"front_wing": "Skin mit Leitprofilen[1]", "stabiliser": "Skin mit Leitprofilen[2]",
          "mast": "Sweep-Körper[1]"}
# The mast: the box of its solid is from body z -0.9086245438745101 (the board plate) to
# -0.0024990358833160632 (the flat foot face). The end cuts of define.py: 0.5 mm below the plate
# face (z -0.8995) and 0.5 mm above the foot face (z -0.0030).
MAST_INSET = (-0.8995 - -0.9086245438745101, -0.0024990358833160632 - -0.0030)
# The stabiliser: with the default inset its middle cut of the first set is asked 1.37726e-6 m
# from the seam of its two halves (the plane of symmetry, file y 88 mm, body y 0), and that cut is
# not an airfoil. The seam rule (solid_file.SEAM_STEP) cuts it at c + d: d = SEAM_STEP x the extent
# of its box along y (0.342258 m).
SEAM_ASKED_Y = 1.37726267e-06
STABILISER_EXTENT_M = 0.342258
FLAP_END_Y = 0.08471  # define.py
COUNTS = {"front_wing": 37, "stabiliser": 25, "mast": 11}
"""The cuts that the tolerance rule chose (measured; the kernel gives the same cuts on each
run). An exact pin, so a change detector, not a bound: the counts move with the rule of the cuts
(`RULE_PLACES`, `RULE_SEEN`, the tolerance), the seam step and the version of the OCC kernel
(final review of the gate, stage 3, M3)."""
DENSE = 400
"""The places of the dense measure of this test: equal steps of `eta`, not the 200 of the gate."""


def _craft(typed, store):
    file = hs.SolidFile(STEP, PLACEMENT)
    wing = file.foil("front_wing", SOLIDS["front_wing"])
    bare = file.foil("stabiliser", SOLIDS["stabiliser"]).shape
    assert isinstance(bare, SolidShape)
    old = typed.part("stabiliser", hs.Foil).flaps[0]
    flap = hs.Flap("elevator", old.hinge_x_over_c, limits_rad=old.limits_rad,
                   eta=(bare.eta_at(-FLAP_END_Y, store=store),
                        bare.eta_at(FLAP_END_Y, store=store)))
    stabiliser = file.foil("stabiliser", SOLIDS["stabiliser"], flaps=(flap,))
    mast = file.strut("mast", SOLIDS["mast"], inset_m=MAST_INSET)
    return hs.Craft("kitefoil_solid", [wing, stabiliser, mast, typed.part("fuselage")],
                    body=typed.body,
                    actuators=[hs.FirstOrder("elevator", flap,
                                             typed.actuators[0].time_constant_s)])


@pytest.fixture(scope="module")
def kitefoil(tmp_path_factory):
    typed, solve = typed_kitefoil()
    folder = tmp_path_factory.mktemp("kitefoil_store")
    solid_file.forget()
    craft = _craft(typed, Store(folder))
    made = hs.mesh(craft, solve.with_(engine="reference"), store=Store(folder))
    return typed, solve.with_(engine="reference"), craft, made, folder


def test_the_stabiliser_builds_with_the_default_inset_and_its_seam_cut_moves(kitefoil):
    _, _, craft, made, _ = kitefoil
    shape = craft.part("stabiliser").shape
    assert isinstance(shape, SolidShape) and shape.source.inset_m is None
    step = solid_file.SEAM_STEP * STABILISER_EXTENT_M
    assert shape.coordinate_at(float(shape.stations[4])) == pytest.approx(SEAM_ASKED_Y + step,
                                                                          rel=1e-5)
    assert float(shape._first.asked[4]) + PLACEMENT.at_m[1] == pytest.approx(SEAM_ASKED_Y,
                                                                             rel=1e-8)
    blend = made.shape_of(craft.part("stabiliser"))
    assert float(shape.stations[4]) in blend.stations.tolist()


def test_the_kitefoil_solid_parts_mesh_with_the_measured_cuts_and_are_kept(kitefoil):
    typed, solve, craft, made, folder = kitefoil
    assert not made.report.failed()
    gates = {row.part: row for row in made.report.results if row.name == "source_distance"}
    assert set(gates) == set(COUNTS)
    for name, count in COUNTS.items():
        blend = made.shape_of(craft.part(name))
        assert isinstance(blend, SolidBlend) and blend.stations.size == count, name
        assert gates[name].passed and gates[name].value <= 0.01
    # kept in the process, and on disk (an empty memory, a new store object): nothing is made
    before = solid_file.kernel_counts()
    hs.mesh(_craft(typed, Store(folder)), solve, store=Store(folder))
    solid_file.forget()
    store = Store(folder)
    hs.mesh(_craft(typed, store), solve, store=store)
    assert solid_file.kernel_counts() == before


def test_the_blend_and_the_stations_of_today_against_the_solid(kitefoil):
    typed, _, craft, made, _ = kitefoil
    eta = np.linspace(0.0, 1.0, DENSE)
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(21) / 20))
    found = {}
    with open_step(STEP, PLACEMENT) as session:
        names = session.solid_names()
        for name, solid in SOLIDS.items():
            mean = craft.part(name).shape.mean_chord_m
            for label, shape in (("blend", made.shape_of(craft.part(name))),
                                 ("today", typed.part(name).shape)):
                upper, lower = shape.surface(eta, s)
                points = np.concatenate((upper, lower), axis=1).reshape(-1, 3)
                found[name, label] = float(session.distance_m(names.index(solid),
                                                              points).max()) / mean
    # Each blend is within solid_tolerance 0.01 of the mean chord on the dense set (rulings X16,
    # X22; measured at 400 places: 0.004002, 0.005329 and 0.003167; the gate at 200 places:
    # 0.003991, 0.005326 and 0.003095).
    for name in SOLIDS:
        assert found[name, "blend"] <= 0.01, (name, found[name, "blend"])
    # The 40 stations by hand of today meet 0.01 of the mean chord (ruling W5; measured at 200
    # places: 0.0077, 0.0087 and 0.00033).
    for name in SOLIDS:
        assert found[name, "today"] <= 0.01, name


def test_the_tip_airfoils_are_the_strip_sections_not_the_slanted_cuts(kitefoil):
    # Ruling X18: the drag readers read the strip section of each station (normal to the
    # lateral direction of the station rule); the cut normal to body y is slanted at the tips
    # (17.6 deg on the wing, 34.7 deg on the stabiliser). Measured thickness ratios (eta 0, eta
    # 1; fix round 2): wing cut 0.106507 / 0.106514, strip 0.101098 / 0.101086, today 0.101109 /
    # 0.101095; stabiliser cut 0.104409 / 0.104421, strip 0.090478 / 0.090463, today 0.090398 /
    # 0.090382. The plane of a strip section turns with the neighbour stations of the blend
    # (m_k of the station rule), so the strip airfoil moves when the rule chooses other cuts: at
    # the stations of fix round 1 the stabiliser tip was 0.090388 (1.0e-5 from today), now
    # 0.090478 (8.1e-5). Bound 2.4e-4 on strip against today: 3 times the largest measured, a
    # margin on a measure, not a derived bound (final review of the gate, stage 3, M3). The
    # slant makes the cut thicker by 0.00541 (wing) and 0.01394 (stabiliser) measured: the
    # bound is half of each, so the test fails when the strip airfoil is the slanted cut.
    typed, _, craft, made, _ = kitefoil
    slant = {"front_wing": 0.5 * 0.00541, "stabiliser": 0.5 * 0.01394}
    for name in ("front_wing", "stabiliser"):
        part = craft.part(name)
        blend = made.shape_of(part)
        sections = typed.part(name).sections
        for end, today in ((0.0, sections[0]), (1.0, sections[-1])):
            strip = blend.airfoil(end).thickness_ratio
            slanted = part.shape.airfoil(end).thickness_ratio
            assert abs(strip - today.airfoil.thickness_ratio) <= 2.4e-4, (name, end, strip)
            assert slanted - strip > slant[name], (name, end, slanted, strip)


def test_the_edges_of_the_blend_are_within_the_tolerance_of_exact_cuts(kitefoil):
    # Ruling X22: the leading-edge and the trailing-edge point of the blend (the ends of its
    # chord line) against exact cuts at 100 equal steps of eta, over the mean chord of the first
    # set. Measured (fix round 2): leading 0.004241 / 0.006905 / 5.4e-8, trailing 0.003685 /
    # 0.003939 / 0.003075 (front wing, stabiliser, mast). The bound is the tolerance itself.
    _, _, craft, made, _ = kitefoil
    eta = np.linspace(0.0, 1.0, 100)
    for name in SOLIDS:
        part = craft.part(name)
        blend = made.shape_of(part)
        for end in (0.0, 1.0):
            gap = np.linalg.norm(blend.chord_line(eta, end) - part.shape.chord_line(eta, end),
                                 axis=1)
            assert float(gap.max()) / part.shape.mean_chord_m <= 0.01, (name, end, gap.max())
