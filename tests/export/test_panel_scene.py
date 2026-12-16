# tests/export/test_panel_scene.py
"""The drawn moving panel (SiFly design 8.6, ruling PR8 of the plan): the scene gives one
`FlapScene` for each panel of a foil, after the flaps of the foil. Its hinge line is the pivot
line of the panel and its rings are all the rings of the panel strips. `pose` turns them about
the pivot line by the panel angle. The crafts: the panel wing (`tests/panel_wing.py`) and the
frozen typed MiniPOC (`tests/baseline/crafts.saved_minipoc`)."""

import dataclasses
import hashlib
from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest
from panel_wing import AF, BODY, CHORD_M, LIMITS_DEG, PIVOT, WING_Y_M, panel_craft, panel_solve

import hydrosandbox as hs
from hydrosandbox import rhino
from hydrosandbox.export import rhino as built
from hydrosandbox.export.scene import mass_totals, pose, scene, shape_scene
from hydrosandbox.solver.layout import layout
from tests.baseline.crafts import saved_minipoc
from tests.baseline.record import digest

MINIPOC_SCENE = "8532e042deb7ae96f2150b116f1f6f797d45565d3915669240b4eaaa7546e9ea"
"""The SHA-256 of `_document` of the scene, the poses and the shape scene of `saved_minipoc`
(`_minipoc_document`), made on the tree before the drawn panel (commit 7720056c)."""


@pytest.fixture(scope="module")
def wing():
    craft = panel_craft()
    mesh = hs.mesh_unchecked(craft, panel_solve())
    return craft, mesh, scene(craft, mesh)


def _document(value: object, found: Any) -> None:
    """Add `value` to the hash `found`: each array by its digest (`tests/baseline/record.digest`:
    the dtype, the shape and the bytes), each record field by field in the order of its fields,
    each mapping in the order of its sorted keys, each other value by its `repr`."""
    if isinstance(value, np.ndarray):
        found.update(digest(value).encode())
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        for item in dataclasses.fields(value):
            if item.name in ("craft", "layout"):
                continue
            found.update(item.name.encode())
            _document(getattr(value, item.name), found)
    elif isinstance(value, Mapping):
        for key in sorted(value):
            found.update(repr(key).encode())
            _document(value[key], found)
    elif isinstance(value, tuple | list):
        found.update(f"{type(value).__name__}{len(value)}".encode())
        for item in value:
            _document(item, found)
    else:
        found.update(repr(value).encode())


def _minipoc_document() -> str:
    """The digest of the scene of `saved_minipoc` (its parts with their flaps), of its poses at
    0.1 rad on each flap and at 0.05 rad on each joint, and of its shape scene (the parts and
    `part_ids`)."""
    craft, solve = saved_minipoc()
    picture = scene(craft, hs.mesh_unchecked(craft, solve))
    angles = {str(thing.angle): 0.1 if isinstance(thing, hs.Flap) else 0.05
              for thing in craft.things() if isinstance(thing, hs.Flap | hs.Joint)}
    drawn = shape_scene(craft, solve)
    found = hashlib.sha256()
    for value in (picture.parts, pose(picture, angles), drawn.parts, drawn.part_ids):
        _document(value, found)
    return found.hexdigest()


def test_a_flap_scene_is_unchanged():
    assert _minipoc_document() == MINIPOC_SCENE


def _wing_parts(craft, mesh):
    """The foil `wing`, its lattice, the layout of `mesh` and the layout row of each panel."""
    lay = layout(craft, mesh)
    foil = craft.lifting_parts()[0]
    assert foil.name == "wing"
    rows = [lay.flap_signals.index(panel.angle) for panel in foil.panels]
    return foil, mesh.lattices["wing"], lay, rows


def test_the_scene_has_one_turning_piece_for_each_panel(wing):
    craft, mesh, picture = wing
    foil, lattice, lay, rows = _wing_parts(craft, mesh)
    part = picture.parts[0]
    assert [piece.signal for piece in part.flaps] == ["panel_p.angle", "panel_s.angle"]
    stations = mesh.shape_of(foil).stations
    assert [piece.eta for piece in part.flaps] == [(stations[0], stations[1]),
                                                   (stations[2], stations[3])]
    for k, (piece, row) in enumerate(zip(part.flaps, rows, strict=True)):
        np.testing.assert_allclose(np.stack((piece.hinge_a, piece.hinge_b)), lattice.pivot[k],
                                   rtol=0.0, atol=1e-12)
        np.testing.assert_allclose(piece.hinge_a, lay.hinge_point[row], rtol=0.0, atol=1e-12)
        along = (piece.hinge_b - piece.hinge_a) / np.linalg.norm(piece.hinge_b - piece.hinge_a)
        # The bound of `tests/export/test_scene.py` (the hinge axis of a flap).
        assert abs(along @ lay.hinge_axis[row]) == pytest.approx(1.0, abs=1e-15)


def test_the_piece_holds_the_whole_chord(wing):
    # The piece of a panel holds each ring of each strip of the panel, from the ring row at the
    # leading edge (row 0) to the ring row at the trailing edge (row N - 1). The fixed part of
    # the foil (the rings of no piece) has no ring on these strips.
    craft, mesh, picture = wing
    _, lattice, _, _ = _wing_parts(craft, mesh)
    part = picture.parts[0]
    chordwise = lattice.flap.shape[1]
    marked = set()
    for k, piece in enumerate(part.flaps):
        strips = np.flatnonzero(np.all(lattice.flap == k, axis=1))
        assert strips.size > 0
        whole = (strips[:, None] * chordwise + np.arange(chordwise)).reshape(-1)
        np.testing.assert_array_equal(piece.rings, whole)
        np.testing.assert_array_equal(piece.trailing_edge,
                                      lattice.nodes[strips[0]:strips[-1] + 2, -1])
        assert lattice.eta[strips[0]] == piece.eta[0] and lattice.eta[strips[-1] + 1] == piece.eta[1]
        marked.update(strips.tolist())
    fixed = np.setdiff1d(np.arange(lattice.flap.size),
                         np.concatenate([piece.rings for piece in part.flaps]))
    assert fixed.size > 0                                   # the centre of the wing, sections 1 to 2
    assert not np.isin(fixed // chordwise, sorted(marked)).any()


def test_the_drawn_surface_has_the_pivot_line_of_each_panel(wing):
    craft, mesh, picture = wing
    _, lattice, _, _ = _wing_parts(craft, mesh)
    drawn = shape_scene(craft, panel_solve()).parts[0]
    assert [piece.signal for piece in drawn.flaps] == ["panel_p.angle", "panel_s.angle"]
    for k, (piece, full) in enumerate(zip(drawn.flaps, picture.parts[0].flaps, strict=True)):
        assert piece.eta == full.eta
        assert piece.rings.size == 0 and piece.rings.dtype == np.int64
        # The same pivot as the lattice (`Shape.chord_line` at the panel ends).
        np.testing.assert_allclose(np.stack((piece.hinge_a, piece.hinge_b)), lattice.pivot[k],
                                   rtol=0.0, atol=1e-12)
        # No tip inset: the ends of the drawn trailing edge are the lattice nodes. The bound of
        # `tests/export/test_shape_scene.py` (a flap of the drawn surface).
        np.testing.assert_allclose(piece.trailing_edge, full.trailing_edge[[0, -1]],
                                   rtol=0.0, atol=1e-9)


def test_the_pose_turns_the_whole_panel_about_its_pivot_line(wing):
    craft, mesh, picture = wing
    foil, _, lay, rows = _wing_parts(craft, mesh)
    beta = 0.1
    moved = pose(picture, {"panel_p.angle": beta})
    assert list(moved.flaps) == ["wing.flaps[0]", "wing.flaps[1]"]
    angles = {foil.panels[0].angle: beta}
    kinematic = lay.geometry(angles).normals_kinematic
    for k, row in enumerate(rows):
        piece, turned = picture.parts[0].flaps[k], moved.flaps[f"wing.flaps[{k}]"]
        rings = np.flatnonzero(lay.ring_flap == row)
        np.testing.assert_array_equal(rings, piece.rings)       # the wing is the first part
        assert turned.corners.shape == (len(rings), 4, 3)
        # The bound of `tests/export/test_scene.py` (the turned normals of a flap).
        assert np.abs(turned.normals - kinematic[rings]).max() <= 1.1e-15
        axis, pivot = lay.hinge_axis[row], lay.hinge_point[row]
        arm, rest = turned.corners - pivot, lay.corners[rings] - pivot
        np.testing.assert_allclose(np.linalg.norm(arm - (arm @ axis)[..., None] * axis, axis=-1),
                                   np.linalg.norm(rest - (rest @ axis)[..., None] * axis, axis=-1),
                                   atol=1e-15)
    still = moved.flaps["wing.flaps[1]"]
    np.testing.assert_allclose(still.corners, lay.corners[rows[1] == lay.ring_flap],
                               rtol=0.0, atol=1e-15)
    # A positive panel angle moves the trailing edge to the lower side (+z, body axes) and the
    # rings ahead of the pivot (ring row 0: its centre is at 3/16 of the chord, the pivot at 1/4)
    # to the upper side: the whole chord turns.
    piece, turned = picture.parts[0].flaps[0], moved.flaps["wing.flaps[0]"]
    assert np.all(turned.trailing_edge[:, 2] > piece.trailing_edge[:, 2] + 1e-3)
    chordwise = mesh.lattices["wing"].flap.shape[1]
    front = np.arange(0, len(piece.rings), chordwise)
    rest = picture.parts[0].lattice_corners[piece.rings[front]]
    assert np.all(turned.corners[front, :, 2].mean(axis=1) < rest[:, :, 2].mean(axis=1) - 1e-4)


def test_a_panel_angle_moves_no_mass(wing):
    # `mass_totals` takes the angles with the rules of `pose`: a panel angle is known; a panel
    # has no mass of its own.
    _, _, picture = wing
    at_zero, turned = mass_totals(picture), mass_totals(picture, {"panel_s.angle": -0.2})
    assert turned.mass_kg == at_zero.mass_kg
    np.testing.assert_array_equal(turned.cg_m, at_zero.cg_m)


def test_the_rhino_file_has_the_pivot_line_of_each_panel(wing, tmp_path):
    craft, mesh, picture = wing
    opened = rhino.open_file(built.write(craft, mesh, tmp_path / "wing.3dm"), "test")
    found = {item.name: item for item in opened.objects()}
    assert len(picture.parts[0].flaps) == 2
    for k, piece in enumerate(picture.parts[0].flaps, start=1):
        assert f"wing flap {k} hinge" not in found
        line = found[f"wing panel {k} pivot"].points()
        assert line is not None
        np.testing.assert_allclose(line,
                                   np.stack((piece.hinge_a, piece.hinge_b)), rtol=0.0, atol=1e-12)


def _named_wing(first: str, second: str) -> hs.Craft:
    """The wing of `panel_craft()` with the panels `first` and `second`, made from its sections
    (`tests/panel_wing.py`), with no actuator."""
    panels = (hs.MovingPanel(first, PIVOT, sections=(0, 1), limits_deg=LIMITS_DEG),
              hs.MovingPanel(second, PIVOT, sections=(2, 3), limits_deg=LIMITS_DEG))
    wing = hs.Foil("wing", sections=tuple(hs.Section((PIVOT * CHORD_M, y, 0.0), CHORD_M, AF)
                                          for y in WING_Y_M), panels=panels)
    return hs.Craft("panel_wing", [wing], body=BODY, axes=hs.Axes.BODY)


def test_the_id_of_a_drawn_part_holds_the_panel_names():
    # The id of a drawn part holds the signal of each piece (`FlapScene.signal`): a new panel
    # name gives a new id and a new picture; the same names keep the picture.
    first = shape_scene(_named_wing("panel_p", "panel_s"), panel_solve())
    kept = {first.part_ids[p.name]: p for p in first.parts}
    again = shape_scene(_named_wing("panel_p", "panel_s"), panel_solve(), kept=kept)
    assert again.parts[0] is first.parts[0]
    renamed = shape_scene(_named_wing("left", "right"), panel_solve(), kept=kept)
    assert renamed.part_ids["wing"] != first.part_ids["wing"]
    assert renamed.parts[0] is not first.parts[0]
    assert [piece.signal for piece in renamed.parts[0].flaps] == ["left.angle", "right.angle"]
