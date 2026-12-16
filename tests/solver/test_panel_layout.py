"""The moving panel in the layout (SiFly design 8.3, part `solver/layout.py`; T-6, T-11 to T-13):
the panel rows of the flap arrays, the pivot as the hinge, the signed arm and the panel strips
with no flap. The wing is the panel wing of `tests/panel_wing.py`: flat, chord 0.2 m, the
quarter chord at x = 0, the chord along -x. Body axes: +x forward, +y starboard, +z down."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from built_crafts import typed_minipoc
from lattice_hinge import flap_wing
from panel_wing import AF, panel_craft, panel_solve
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.solver.drag_tables import read_strip_drag, strip_tables
from hydrosandbox.solver.hinge import flap_tables
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.solver.lift_tables import read_factors, strip_lift
from hydrosandbox.solver.reference.drag import section_drag
from hydrosandbox.store import Store

ANGLE_RAD = 0.1
ONSET = np.array([6.0, 0.0, 0.3])
"""The onset of T-11, m/s (a plain value of the test, no source)."""


def _rotation_y(angle: float) -> np.ndarray:
    """The right-hand turn by `angle` (rad) about body +y."""
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _panel_layout(chordwise: int = 4, **given: bool) -> tuple[hs.Craft, Layout]:
    craft = panel_craft(**given)
    return craft, layout(craft, hs.mesh_unchecked(craft, panel_solve(chordwise)))


def _panel_rows(craft: hs.Craft, lay: Layout, name: str) -> np.ndarray:
    """The rings of the panel `name` (its row in `flap_signals`)."""
    row = lay.flap_signals.index(craft.thing(name, hs.MovingPanel).angle)
    rings = lay.ring_flap == row
    assert rings.any()
    return rings


def _panel_strips(lay: Layout) -> np.ndarray:
    """The strips of the two panels: all strips of the wing with a ring of a panel row."""
    whole = np.flatnonzero(lay.flap_whole)
    return np.unique(lay.ring_strip[np.isin(lay.ring_flap, whole)])


def test_panel_sign():
    # T-6: a positive panel angle turns the kinematic normals of all rings of the panel by +0.1
    # rad about body +y: the trailing edge (aft, -x) goes toward +z, the lower side.
    craft, lay = _panel_layout()
    panel = craft.thing("panel_p", hs.MovingPanel)
    rest, turned = lay.geometry(), lay.geometry({panel.angle: ANGLE_RAD})
    rows = _panel_rows(craft, lay, "panel_p")
    want = rest.normals_kinematic[rows] @ _rotation_y(ANGLE_RAD).T
    np.testing.assert_allclose(turned.normals_kinematic[rows], want, rtol=0.0, atol=1e-12)
    # The other rings, the normals of the matrix, the corners and the collocation points stay.
    assert turned.normals_kinematic[~rows].tobytes() == rest.normals_kinematic[~rows].tobytes()
    for name in ("normals", "corners", "collocation"):
        assert getattr(turned, name).tobytes() == getattr(rest, name).tobytes(), name
    np.testing.assert_allclose(lay.hinge_axis, [[0.0, 1.0, 0.0], [0.0, 1.0, 0.0]], rtol=0.0,
                               atol=1e-15)


@pytest.mark.parametrize("delta", [0.1, 0.35])
def test_identity(delta):
    # T-11: the boundary condition of a panel turned whole is the plain section in the onset
    # turned back by the panel angle: `onset . n_kin(delta) = (R_y(-delta) onset) . n`.
    craft, lay = _panel_layout()
    rest = lay.geometry()
    for name in ("panel_p", "panel_s"):
        rows = _panel_rows(craft, lay, name)
        turned = lay.geometry({craft.thing(name, hs.MovingPanel).angle: delta})
        left = turned.normals_kinematic[rows] @ ONSET
        right = rest.normals[rows] @ (_rotation_y(-delta) @ ONSET)
        np.testing.assert_allclose(left, right, rtol=0.0, atol=1e-12)


def test_signed_arm():
    # T-12: with 4 rings along the chord the collocation point of ring 0 is at
    # (0 + 0.75) / 4 = 0.1875 of the chord, ahead of the pivot at 0.25.
    craft, lay = _panel_layout(4)
    panel = np.isin(lay.ring_flap, np.flatnonzero(lay.flap_whole))
    ahead = panel & (lay.ring_chord_index == 0)
    assert ahead.sum() == np.isin(lay.ring_strip, _panel_strips(lay)).sum() // 4
    assert np.all(lay.ring_arm_sign[ahead] == -1.0)
    assert np.all(lay.ring_arm_sign[~ahead] == 1.0)
    geo = lay.geometry({craft.thing("panel_p", hs.MovingPanel).angle: ANGLE_RAD})
    assert np.all(geo.flap_arm_m[ahead] < 0.0)
    assert geo.flap_arm_m.tobytes() == (lay.ring_arm_sign * np.abs(geo.flap_arm_m)).tobytes()
    # The size of the arm: the distance of the collocation point from the pivot line (y axis).
    np.testing.assert_allclose(np.abs(geo.flap_arm_m[panel]),
                               np.hypot(geo.collocation[panel, 0], geo.collocation[panel, 2]),
                               rtol=0.0, atol=1e-15)


def test_existing_crafts_keep_their_arm():
    # A craft with no panel: the sign is 1.0 on each ring, so the arm is `|arm|`, as before.
    wing, signal = flap_wing(4)
    craft, solve = typed_minipoc()
    minipoc = layout(craft, hs.mesh_unchecked(craft, solve))
    for lay, angles in ((wing, {signal: 0.1}),
                        (minipoc, {s: 0.1 for s in minipoc.flap_signals})):
        assert lay.ring_arm_sign.dtype == np.float64
        assert np.all(lay.ring_arm_sign == 1.0)
        assert not lay.flap_whole.any() and lay.flap_whole.shape == (len(lay.flap_signals),)
        for geo in (lay.geometry(), lay.geometry(angles)):
            assert np.all(geo.flap_arm_m >= 0.0)
            assert np.all(geo.flap_arm_m[lay.ring_flap >= 0] > 0.0)


def test_a_collocation_point_on_the_pivot():
    # With 7 rings the collocation point of ring 1 is at (1 + 0.75) / 7 = 0.25 of the chord: on
    # the pivot. Its arm is 0; its sign does not matter.
    craft, lay = _panel_layout(7)
    panel = np.isin(lay.ring_flap, np.flatnonzero(lay.flap_whole))
    on = panel & (lay.ring_chord_index == 1)
    assert on.any()
    angles = {craft.thing(name, hs.MovingPanel).angle: ANGLE_RAD
              for name in ("panel_p", "panel_s")}
    geo = lay.geometry(angles)
    assert float(np.max(np.abs(geo.flap_arm_m[on]))) < 1e-12
    for item in dataclasses.fields(geo):
        assert np.all(np.isfinite(getattr(geo, item.name))), item.name


def test_panel_strips_have_no_flap(tmp_path):
    # T-13. The lift factors: the formula table with no hinge (`tests/baseline/crafts.py`,
    # `_formula_table`).
    craft, lay = _panel_layout()
    strips = _panel_strips(lay)
    assert strips.size > 0
    assert np.all(lay.strip_flap[strips] == -1)
    assert lay.flap_whole.tolist() == [True, True]
    assert lay.flap_whole.dtype == np.bool_
    assert np.all(lay.strip_hinge_cos[strips] == 0.0)
    plain = dataclasses.replace(make_table(hinge=None), section=hs.section_id(AF), name=AF.name)
    solve = panel_solve().with_(tables=(plain,), free_surface="none")
    assert flap_tables(craft, lay, solve) is None
    jobs = hs.tables_needed(craft, panel_solve(), store=Store(tmp_path))
    assert [job.hinge_x_over_c for job in jobs] == [None]
    lift, _ = strip_lift(craft, lay, solve, strip_tables(craft, lay, solve)[0])
    assert lift is not None
    assert np.all(np.isnan(lift.tau_p[strips]))
    factors = read_factors(lift, np.full(len(lay.te_ring), 6.0), lay.strip_chord_m)
    assert np.all(factors.f_d[strips] == 1.0)
    # The drag read: a table with the flap axis (-0.2, 0, 0.2) rad (`tests/table_fixture.py`), so
    # a read at the panel angle differs from a read at flap 0 and the test can tell them apart.
    # The wing has no flap: it takes the one hinged table of its section and reads it at flap 0
    # (`drag_tables._table_for`, ruling F11).
    tables, _ = strip_tables(craft, lay, solve.with_(tables=(make_table(),)))
    # The drag read of a panel strip at panel angle +0.1 rad is the read at flap 0.
    angles = {craft.thing(name, hs.MovingPanel).angle: ANGLE_RAD
              for name in ("panel_p", "panel_s")}
    geo = lay.geometry(angles)
    gamma = np.linspace(0.05, 0.15, len(lay.ring_part))
    onset = np.tile([-6.0, 0.0, 0.0], (len(lay.te_ring), 1))
    drag = section_drag(lay, geo, gamma, onset, tables, [ANGLE_RAD, ANGLE_RAD], 1025.0)
    speed = np.full(len(lay.te_ring), 6.0)
    at_zero = read_strip_drag(tables, drag.strip_cl, speed, lay.strip_chord_m,
                              np.zeros(len(lay.te_ring)))[0]
    at_panel = read_strip_drag(tables, drag.strip_cl, speed, lay.strip_chord_m,
                               np.full(len(lay.te_ring), ANGLE_RAD))[0]
    assert np.all(at_panel[strips] != at_zero[strips])
    want = 0.5 * 1025.0 * 6.0 * lay.strip_chord_m * lay.strip_width_m * at_zero
    np.testing.assert_allclose(drag.strip_drag_n[strips, 0], -6.0 * want[strips], rtol=1e-15,
                               atol=0.0)


def test_flaps_then_panels_in_part_order():
    # The wing is the first part: its two panels come before the flap of the tail.
    craft, lay = _panel_layout(flapped_tail=True)
    assert lay.flap_signals == (craft.thing("panel_p", hs.MovingPanel).angle,
                                craft.thing("panel_s", hs.MovingPanel).angle,
                                craft.thing("tail_flap", hs.Flap).angle)
    assert lay.flap_whole.tolist() == [True, True, False]
    tail = lay.part_names.index("tail")
    assert np.all(lay.strip_flap[lay.strip_part == tail] == 2)
    # The tail flap keeps its hinge rings and a positive arm; the tail rings keep the sign 1.0.
    tail_rings = lay.ring_part == tail
    assert np.all(lay.ring_arm_sign[tail_rings] == 1.0)
    geo = lay.geometry({craft.thing("tail_flap", hs.Flap).angle: ANGLE_RAD})
    assert np.all(geo.flap_arm_m[tail_rings & (lay.ring_flap == 2)] > 0.0)


def test_a_flapped_part_before_a_panel_part():
    # The flapped tail first, then the panel wing: the row of the flap first, then the panels.
    given = panel_craft(flapped_tail=True)
    wing, tail = given.part("wing", hs.Foil), given.part("tail", hs.Foil)
    craft = hs.Craft("tail_first", [tail, wing], body=given.body, axes=hs.Axes.BODY,
                     actuators=list(given.actuators))
    mesh = hs.mesh_unchecked(craft, panel_solve())
    lay = layout(craft, mesh)
    assert lay.part_names == ("tail", "wing")
    assert lay.flap_signals == (craft.thing("tail_flap", hs.Flap).angle,
                                craft.thing("panel_p", hs.MovingPanel).angle,
                                craft.thing("panel_s", hs.MovingPanel).angle)
    assert lay.flap_whole.tolist() == [False, True, True]
    on_tail = lay.ring_part == 0
    assert set(lay.ring_flap[on_tail].tolist()) == {-1, 0}
    assert set(lay.ring_flap[~on_tail].tolist()) == {-1, 1, 2}
    assert np.all(lay.strip_flap[lay.strip_part == 0] == 0)
    assert np.all(lay.strip_flap[lay.strip_part == 1] == -1)
    np.testing.assert_allclose(lay.hinge_point[1:], mesh.of(wing).pivot[:, 0], rtol=0.0,
                               atol=1e-15)
    tables, _ = strip_tables(craft, lay, panel_solve().with_(
        tables=(dataclasses.replace(make_table(hinge=None), section=hs.section_id(AF),
                                    name=AF.name), make_table())))
    assert np.all(tables.strip_table[lay.strip_part == 0] == 1)
    assert np.all(tables.strip_table[lay.strip_part == 1] == 0)


def test_a_panel_on_a_joint():
    # The wing on the joint "tilt" (+y, at the origin) at 0.2 rad: the pivot moves with the
    # wing; the sign of each arm is that of the 0-angle case.
    craft, lay = _panel_layout(on_joint=True)
    tilt = craft.thing("tilt", hs.Joint)
    mesh = hs.mesh_unchecked(craft, panel_solve())
    pivot = mesh.of(craft.part("wing", hs.Foil)).pivot
    rest, turned = lay.geometry(), lay.geometry({tilt.angle: 0.2})
    np.testing.assert_allclose(rest.hinge_point, pivot[:, 0], rtol=0.0, atol=1e-15)
    np.testing.assert_allclose(turned.hinge_point, pivot[:, 0] @ _rotation_y(0.2).T, rtol=0.0,
                               atol=1e-12)
    np.testing.assert_allclose(turned.hinge_axis, lay.hinge_axis @ _rotation_y(0.2).T,
                               rtol=0.0, atol=1e-12)
    panel = np.isin(lay.ring_flap, np.flatnonzero(lay.flap_whole))
    assert np.array_equal(np.sign(turned.flap_arm_m[panel]), np.sign(rest.flap_arm_m[panel]))
    assert np.array_equal(np.sign(rest.flap_arm_m[panel]), lay.ring_arm_sign[panel])
    np.testing.assert_allclose(turned.flap_arm_m, rest.flap_arm_m, rtol=0.0, atol=1e-12)


def test_the_tail_flap_after_the_panels_takes_its_hinged_table():
    # The strips of the tail flap have the row 2 in `strip_flap`; the match of the tables reads
    # the hinge of that row (the hinge of `tail_flap`), not a list of the flaps only.
    craft, lay = _panel_layout(flapped_tail=True)
    plain = dataclasses.replace(make_table(hinge=None), section=hs.section_id(AF), name=AF.name)
    hinged = make_table()  # hinge 0.7: the hinge of `tail_flap`
    solve = panel_solve().with_(tables=(plain, hinged), free_surface="none")
    tables, _ = strip_tables(craft, lay, solve)
    tail = lay.strip_part == lay.part_names.index("tail")
    assert np.all(tables.strip_table[tail] == 1)
    assert np.all(tables.strip_table[~tail] == 0)
