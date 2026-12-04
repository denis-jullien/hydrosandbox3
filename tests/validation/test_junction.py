"""The junction of a strut and a foil (design 19.17), through the public interface: the flat T
with a gap of 2 mm against no gap (rule C), the side force of the front strut of the reference
boat with sway against the strip count of the struts (rule B), the sum of the "unequal" T
with a gap of 2 mm against no gap (rule C), and a wing between two tip plates against the
end-plate value of `hoerner1965` (rule C in the narrow form, design 19.19). Record item 12 gives
the same cases with more values. The wakes at a junction (design 19.23, rules D, E and F): the
march against the captive solve and the far field on the T with unequal trailing edges, and the
three bands of record item 13 on the values of the record.

The three tests of the march end march the reference (marker `reference_slow`, about 82 s each on
one process): they are in the reference tier, `pixi run test-reference`."""

import dataclasses
import functools
import json
from pathlib import Path

import numpy as np
import pytest
from helpers import lone_wing, tee, tip_plates

import hydrosandbox as hs
from hydrosandbox.case.cases import BODY_VELOCITIES
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver.reference.loads import free_stream_force

# One worker of pytest-xdist (`--dist loadgroup`) for the module: its tests share the captive
# solves and marches of `_unequal` and `_item_13`, which a process keeps in memory.
pytestmark = [pytest.mark.validation_slow, pytest.mark.xdist_group("junction")]

TEE_STILL = {hs.flight.surge: 6.0, hs.flight.heave: 0.2}
TEE_SWAY = {**TEE_STILL, hs.flight.sway: 0.5}


def _tee_fz(gap_m):
    """Foil Fz with no sway, foil Fz and strut Fz with a sway of 0.5 m/s (N), default `hs.Solve`."""
    vessel, mesh = tee(gap_m)
    sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    still = sim.captive(TEE_STILL).loads
    sway = sim.captive(TEE_SWAY).loads
    return (still.of(vessel.part("foil", hs.Foil)).wrench_body[2], sway.of(vessel.part("foil", hs.Foil)).wrench_body[2],
            sway.of(vessel.part("strut", hs.Strut)).wrench_body[2])


def test_a_gap_of_2_mm_at_the_strut_foot_gives_the_loads_of_no_gap():
    """Flat T of design 19.17, measure 2, surge 6 m/s and heave 0.2 m/s. With a sway of 0.5 m/s
    and a gap of 2 mm, rule C (the junction core) gives about the loads of no gap: the strut Fz
    is below 1.0 N in size, and the change of the foil Fz with the sway differs from that of no
    gap by less than 0.5 N. Record item 12a: strut Fz +0.290 N; change -6.692 N against -6.549 N.
    With no junction core the strut Fz is +49.963 N. The limits 1.0 N and 0.5 N are limits of the
    plan; they have no source."""
    still, sway, _ = _tee_fz(0.0)
    still_gap, sway_gap, strut_gap = _tee_fz(0.002)
    assert abs(strut_gap) < 1.0, strut_gap
    change, change_gap = sway - still, sway_gap - still_gap
    assert abs(change_gap - change) < 0.5, (change_gap, change)


def _sway_dfz(foil_strips, strut_strips, shape=None):
    """The flat T at `foil_strips` / `strut_strips` x 4, with equal chords (`shape` None,
    `tee(0.0)` and `hs.mesh`) or the shape of `UNEQUAL` (`hs.mesh_unchecked`): the change of
    the total Fz with a sway of 0.5 m/s (N), `(march end, captive)`, both from the loads.
    The solve with a wake of 3 m, `dt_s` 0.005, a march of 0.7 s from rest (design 19.23)."""
    if shape is None:
        vessel, _ = tee(0.0)
        plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
        plan = (plan.with_part("foil", chordwise=4, least_strips=foil_strips)
                .with_part("strut", chordwise=4, least_strips=strut_strips))
        mesh = hs.mesh(vessel, plan)
    else:
        foil_chord_m, strut_chord_m, strut_x_m = UNEQUAL[shape]
        vessel, mesh = tee(0.0, foil_chord_m=foil_chord_m, strut_chord_m=strut_chord_m,
                           strut_x_m=strut_x_m, foil_strips=foil_strips,
                           strut_strips=strut_strips)
    sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, wake_length_m=3.0, engine="reference"))
    march, captive = [], []
    for motion in (TEE_STILL, TEE_SWAY):
        march.append(sim.prescribed(hs.Prescribed(motion, duration_s=0.7)).total_wrench_body[-1, 2])
        captive.append(sim.captive(hs.Captive(motion)).total_wrench_body[2])
    return march[1] - march[0], captive[1] - captive[0]


@pytest.mark.reference_slow
def test_march_end_agrees_with_captive_equal_chords():
    """Design 19.23, rule D (the aft corners of the march on their node lines), band 2 of record
    item 13: the flat T with equal chords, surge 6 m/s and heave 0.2 m/s, at 16/8 x 4 and 32/16
    x 4. The change of the total Fz with a sway of 0.5 m/s at the end of a march of 0.7 s is
    within 1.5 N of that of the captive solve. Main at 7ca881a: 0.5 N and 1.5 N (the aft corners
    along the path of the trailing edge); the prototype of rule D: 0.1 N and 0.2 N; this code:
    -6.587 against -6.574 N and -6.841 against -6.810 N (0.013 N and 0.031 N). The limit of
    1.5 N has no source (design 19.23)."""
    for foil_strips, strut_strips in ((16, 8), (32, 16)):
        march, captive = _sway_dfz(foil_strips, strut_strips)
        assert abs(march - captive) <= 1.5, (foil_strips, strut_strips, march, captive)


# Design 19.23, rule E: the T with unequal trailing edges, flat foil, captive, surge 6 m/s and
# heave 0.2 m/s, with and without a sway of 0.5 m/s.
# Shape: (foil chord, strut chord, strut leading-edge x), m.
UNEQUAL = {"strut ahead": (0.14, 0.1, -0.01), "strut behind": (0.1, 0.13, 0.0)}
UNEQUAL_MESHES = ((16, 8), (32, 16), (64, 32))


@functools.cache
def _unequal(shape, foil_strips, strut_strips):
    """`(far-field dFz, dFz from the loads, strut Fy at the sway)` in N of the T `shape` of
    `UNEQUAL` at `foil_strips` / `strut_strips` x 4, `captive_solve` with the default
    configuration. The far field is the sum over the parts of `free_stream_force` with the start
    corners of the wake (`junction.lead`)."""
    foil_chord_m, strut_chord_m, strut_x_m = UNEQUAL[shape]
    vessel, mesh = tee(0.0, foil_chord_m=foil_chord_m, strut_chord_m=strut_chord_m,
                       strut_x_m=strut_x_m, foil_strips=foil_strips, strut_strips=strut_strips)
    config = dataclasses.replace(mesh.solve, engine="reference")
    lay = hs.build(vessel, mesh, config).layout
    strut = lay.part_names.index("strut")
    far, near = [], []
    for motion in (TEE_STILL, TEE_SWAY):
        nu = np.array([motion.get(quantity, 0.0) for quantity in BODY_VELOCITIES])
        solved = captive_solve(lay, config, nu, {}, largest_span_m(lay))
        force = free_stream_force(lay, solved.geometry, solved.gamma, -nu[:3],
                                  config.density_kgm3, lead=solved.junction.lead)
        far.append(float(force[:, 2].sum()))
        near.append(float(solved.loads.total_wrench[2]))
    return far[1] - far[0], near[1] - near[0], float(solved.loads.part_wrench[strut, 1])


@pytest.mark.parametrize("shape", list(UNEQUAL))
def test_far_field_converges(shape):
    """Design 19.23, rule E, band 1 of record item 13 on three meshes: the largest minus the
    smallest captive far-field dFz over 16/8, 32/16 and 64/32 x 4 is not more than 1.5 N.
    Prototype: strut ahead -4.03, -3.87, -3.95 N; strut behind -7.61, -7.96, -8.21 N. Main at
    7ca881a, strut ahead: -5.3, -2.6, -2.3 N. The limit of 1.5 N has no source (design 19.23)."""
    far = [_unequal(shape, *mesh)[0] for mesh in UNEQUAL_MESHES]
    assert max(far) - min(far) <= 1.5, far


def test_loads_agree_with_far_field():
    """Design 19.23, rule E: for the six cases of `test_far_field_converges` the dFz from the
    loads is within 2.5 N of the far-field dFz (prototype: up to 1.6 N). The limit has no
    source."""
    for shape in UNEQUAL:
        for mesh in UNEQUAL_MESHES:
            far, near, _ = _unequal(shape, *mesh)
            assert abs(near - far) <= 2.5, (shape, mesh, near, far)


def test_strut_behind_strut_loads_are_steady():
    """Design 19.23, cause 4 and rule E: the strut 30 mm behind the foil, the strut Fy at the
    sway on the three meshes: the largest minus the smallest is not more than 1 % of the mean.
    Prototype: -364.6, -365.6, -366.7 N; main at 7ca881a: -365.9, -368.1, -370.5 N (1.3 %). The
    limit of 1 % has no source."""
    fy = [_unequal("strut behind", *mesh)[2] for mesh in UNEQUAL_MESHES]
    assert max(fy) - min(fy) <= 0.01 * abs(np.mean(fy)), fy


@pytest.mark.reference_slow
@pytest.mark.parametrize("shape", list(UNEQUAL))
def test_march_end_agrees_with_captive_unequal_chords(shape):
    """Design 19.23, rule E in the march, band 2 of record item 13: the T with unequal trailing
    edges, flat foil, at 16/8 x 4 and 32/16 x 4. The change of the total Fz with a sway of
    0.5 m/s at the end of a march of 0.7 s is within 1.5 N of that of the captive solve, both
    from the loads. Prototype (`te_fraction` 0.25): strut ahead -5.80 against -5.59 N and -5.73
    against -5.52 N; strut behind -7.92 against -8.04 N and -8.06 against -8.24 N. The limit of
    1.5 N has no source (design 19.23).

    This test marches the default free wake (`hs.Solve.free_wake_m`, design 19.31; 32 and 64
    nodes are free), but record item 13 is made with `free_wake_m=None`: the march values of
    this test are not those of the record (task 7 of plan 2026-11-25-free-ring-wake: march
    minus captive 0.1876 / 0.2016 N strut ahead, 0.1404 / 0.2631 N strut behind, against
    0.2263 / 0.2490 N and 0.0997 / 0.0529 N with None)."""
    for foil_strips, strut_strips in ((16, 8), (32, 16)):
        march, captive = _sway_dfz(foil_strips, strut_strips, shape)
        assert abs(march - captive) <= 1.5, (shape, foil_strips, strut_strips, march, captive)


# Record item 13 (design 19.23): the three hard bands on the values of the record
# `docs/validation/stage2a.json` (`pixi run validate-2a --record --items junction_wake`). The
# limit of 1.5 N has no source (design 19.23). The record has five shapes and four meshes.
ITEM_13_SHAPES = ("equal", "ahead_flat", "ahead_4412", "behind_flat", "behind_4412")
ITEM_13_MESHES = ("16_8_4", "32_16_4", "64_32_4", "64_32_8")
ITEM_13_BAND_N = 1.5


@functools.cache
def _item_13():
    """For each shape of record item 13: the captive far-field dFz, the captive dFz from the
    loads and the march-end dFz from the loads (N), one value for each mesh of
    `ITEM_13_MESHES`."""
    record = Path(__file__).parents[2] / "docs" / "validation" / "stage2a.json"
    item = json.loads(record.read_text())["junction_wake"]
    assert set(item) == set(ITEM_13_SHAPES)
    values = {}
    for shape in ITEM_13_SHAPES:
        assert set(item[shape]) == set(ITEM_13_MESHES), shape
        far, near, march = [], [], []
        for mesh in ITEM_13_MESHES:
            captive, marched = item[shape][mesh]["captive"], item[shape][mesh]["march"]
            far.append(captive["0.5"]["far_field_fz_n"] - captive["0"]["far_field_fz_n"])
            near.append(captive["0.5"]["total"][2] - captive["0"]["total"][2])
            march.append(marched["0.5"]["total"][2] - marched["0"]["total"][2])
        values[shape] = {"far": far, "loads": near, "march": march}
    return values


@pytest.mark.parametrize("shape", ITEM_13_SHAPES)
def test_item_13_band_1_captive_far_field_converges(shape):
    """Design 19.23, band 1: the largest minus the smallest captive far-field dFz over the four
    meshes is not more than 1.5 N."""
    far = _item_13()[shape]["far"]
    assert max(far) - min(far) <= ITEM_13_BAND_N, far


@pytest.mark.parametrize("shape", ITEM_13_SHAPES)
def test_item_13_band_2_march_end_agrees_with_captive(shape):
    """Design 19.23, band 2: on each mesh the march-end dFz is within 1.5 N of the captive dFz,
    both from the loads."""
    values = _item_13()[shape]
    for mesh, near, march in zip(ITEM_13_MESHES, values["loads"], values["march"], strict=True):
        assert abs(march - near) <= ITEM_13_BAND_N, (mesh, march, near)


@pytest.mark.parametrize("shape", ITEM_13_SHAPES)
def test_item_13_band_3_march_end_converges(shape):
    """Design 19.23, band 3: the largest minus the smallest march-end dFz over the four meshes
    is not more than 1.5 N."""
    march = _item_13()[shape]["march"]
    assert max(march) - min(march) <= ITEM_13_BAND_N, march


def _front_strut_fy(least_strips=None):
    vessel = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    if least_strips is not None:
        for strut in (vessel.part("front_strut", hs.Strut), vessel.part("rudder", hs.Strut)):
            plan = plan.with_part(strut.name, least_strips=least_strips)
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    out = sim.captive({hs.flight.surge: 6.0, hs.flight.sway: 0.5})
    return out.loads.of(vessel.part("front_strut", hs.Strut)).wrench_body[1]


def test_the_strut_side_force_of_the_default_plan_is_near_the_fine_plan():
    """Reference boat, surge 6 m/s and sway 0.5 m/s: the front strut Fy of the default plan
    (`least_strips` 8 on a strut, rule B) differs from that with `least_strips` 32 on the two
    struts by less than 2 %. Record item 12c: -305.264 N against -301.273 N (32 strips), 1.32 %
    (design 19.20: with the narrow rule C the side force at 32 strips is that of no junction
    core). The limit of 2 % is a limit of the plan; it has no source."""
    default, fine = _front_strut_fy(), _front_strut_fy(32)
    assert abs(default - fine) < 0.02 * abs(fine), (default, fine)


def _sum_change(gap_m):
    """The change of the foil Fz plus the strut Fz with the sway (N) of the "unequal" T: foil
    chord 0.14 m, strut chord 0.10 m with its leading edge 10 mm aft."""
    vessel, mesh = tee(gap_m, foil_chord_m=0.14, strut_chord_m=0.1, strut_x_m=-0.01)
    sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    return sim.captive(TEE_SWAY).total_wrench_body[2] - sim.captive(TEE_STILL).total_wrench_body[2]


def test_rule_c_keeps_the_sum_when_the_junction_segments_do_not_face_each_other():
    """The "unequal" T of record item 12a (design 19.18, correction 7): the chords of the front
    junction of the reference boat, so the nodes of the two junction lines are not in line. With
    rule C the change of the foil Fz plus the strut Fz with a sway of 0.5 m/s at a gap of 2 mm
    differs from that of no gap by less than 0.5 N (record item 12a: 0.007 N; with no junction
    core the two differ by 3.722 N). The limit of 0.5 N is a limit of the plan; it has no
    source."""
    no_gap, gap = _sum_change(0.0), _sum_change(0.002)
    assert abs(gap - no_gap) < 0.5, (gap, no_gap)


PLATE_MOTION = {hs.flight.surge: 6.0, hs.flight.heave: 0.42}
HOERNER_K = 1.9
PLATE_HEIGHT_OVER_SPAN = 0.2 / 0.6


def _drag_over_lift_squared(vessel, mesh):
    """The drag over the lift squared (1/N) of `vessel` captive at `PLATE_MOTION`, default
    `hs.Solve`: the drag is the force against the body velocity, the lift is the size of the force
    across the body velocity."""
    sim = hs.build(vessel, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    force = sim.captive(PLATE_MOTION).total_wrench_body[:3]
    velocity = np.array([PLATE_MOTION[hs.flight.surge], 0.0, PLATE_MOTION[hs.flight.heave]])
    along = velocity / np.linalg.norm(velocity)
    drag = -float(force @ along)
    lift = float(np.linalg.norm(force + drag * along))
    return drag / lift**2


def test_a_wing_between_tip_plates_has_the_end_plate_drag():
    """Design 19.19, measure 1: a wing (span 0.6 m, chord 0.1 m, NACA 0012) between two tip
    plates of 0.2 m, surge 6 m/s and heave 0.42 m/s, at 16 / 8 and 32 / 16 strips (wing / each
    plate). The drag over the lift squared, against that of the wing alone (32 strips), is
    within 3 % of `1 / (1 + k h / b)` = 0.6122 (`hoerner1965` chapter VII, equation 18, `k`
    about 1.9, `h / b` = 1 / 3). Prototype (design 19.19): 0.6113 and 0.6148. Rule C of design
    19.17 removed the thrust of the plates (drag +39 % at 32 / 16). The source gives `k` as
    "about 1.9": the width of 3 % has no source. The comparison is a reading of the source: the
    equation takes the effective aspect ratio of the wing alone as `A`; with the span efficiency
    of the lattice wing alone (0.983) the same equation gives 0.608 (design 19.20; not in the
    record). The two are inside the width."""
    expected = 1.0 / (1.0 + HOERNER_K * PLATE_HEIGHT_OVER_SPAN)
    alone = _drag_over_lift_squared(*lone_wing(32))
    for wing_strips, plate_strips in ((16, 8), (32, 16)):
        ratio = _drag_over_lift_squared(*tip_plates(wing_strips, plate_strips)) / alone
        assert abs(ratio / expected - 1.0) < 0.03, (wing_strips, plate_strips, ratio, expected)
