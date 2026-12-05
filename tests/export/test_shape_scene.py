# tests/export/test_shape_scene.py
"""The drawn surface of a craft with no lattice and no mesh (`hs.export.shape_scene`): the shape
for the eye only. The crafts: the reference boat (typed parts) and the MiniPOC craft file (parts of
two `.foil` files; no CAD file is read)."""

import dataclasses
import importlib
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.parts import flap_hinge, flap_range
from hydrosandbox.export import ShapeScene, mass_totals, scene, shape_scene
from hydrosandbox.mesh.loft import JUMP_ETA, loft, loop_points, tolerance_eta

ROOT = Path(__file__).resolve().parents[2]
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.py"
# The modules: `hs.export.scene` and `hs.mesh` are functions that hide them.
scene_module = importlib.import_module("hydrosandbox.export.scene")
mesh_module = importlib.import_module("hydrosandbox.mesh.mesh")


@pytest.fixture(scope="module")
def boat():
    return hs.reference_boat()


@pytest.fixture(scope="module")
def minipoc():
    return hs.load(MINIPOC, params={})


def _raise(*args, **kwargs):
    raise AssertionError("the drawn surface makes no lattice and no mesh")


def test_shape_scene_makes_no_lattice_and_no_mesh(boat, minipoc, monkeypatch):
    monkeypatch.setattr(mesh_module, "mesh_unchecked", _raise)
    monkeypatch.setattr(mesh_module, "lattice", _raise)
    monkeypatch.setattr(scene_module, "layout", _raise)
    for craft in (boat, minipoc.craft):
        drawn = shape_scene(craft)
        assert isinstance(drawn, ShapeScene)
        assert drawn.solve_is_display is True
        assert [p.name for p in drawn.parts] == [
            p.name for p in craft.parts if isinstance(p, hs.Foil | hs.Strut | hs.Pod)]
        assert all(p.lattice_corners is None for p in drawn.parts)
        assert list(drawn.part_ids) == [p.name for p in drawn.parts]
        assert len(set(drawn.part_ids.values())) == len(drawn.parts)
    assert shape_scene(minipoc.craft, minipoc.solve).solve_is_display is False


def test_a_typed_part_has_the_loft_of_its_own_stations(boat):
    drawn = {p.name: p for p in shape_scene(boat).parts}
    for part in boat.lifting_parts():
        made = loft(part)
        assert np.array_equal(drawn[part.name].loft_points, made.points), part.name
        assert np.array_equal(drawn[part.name].loft_quads, made.quads), part.name
        assert len(drawn[part.name].outlines) == len(made.loops) - 1


def test_a_spline_part_is_within_the_loft_tolerance(minipoc):
    craft, solve = minipoc.craft, minipoc.solve
    drawn = {p.name: p for p in shape_scene(craft, solve).parts}
    for part in craft.lifting_parts():
        shape = part.shape
        assert not shape.ruled
        points = loop_points(shape, 40)
        eta = tolerance_eta(shape, shape.stations, points, solve.loft_tolerance,
                            surface="the drawn surface")
        outlines = drawn[part.name].outlines
        assert len(outlines) == eta.size, part.name
        # Each outline is the loop at its station: its leading-edge point (index 20 of 40) is
        # the point s = 0 of the upper surface.
        at = points(eta)
        for j, outline in enumerate(outlines):
            np.testing.assert_allclose(outline[20], at[j, 0], rtol=0.0, atol=1e-12)
        limit_m = solve.loft_tolerance * shape.mean_chord_m
        wide = np.flatnonzero(np.diff(eta) >= 2 * JUMP_ETA)
        middle = points(0.5 * (eta[wide] + eta[wide + 1]))
        blend = 0.5 * (at[wide] + at[wide + 1])
        assert np.max(np.linalg.norm(middle - blend, axis=-1)) <= limit_m, part.name


def _same(a, b):
    """Two records of a scene (or tuples of them) are equal: field by field, the arrays by
    `np.array_equal`."""
    if isinstance(a, tuple):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    if dataclasses.is_dataclass(a):
        return type(a) is type(b) and all(
            _same(getattr(a, f.name), getattr(b, f.name)) for f in dataclasses.fields(a))
    if a is None or b is None:
        return a is b
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return np.array_equal(a, b)
    return a == b


def test_the_other_records_are_those_of_scene(boat, minipoc):
    for craft, solve in ((boat, hs.export.display_solve()), (minipoc.craft, minipoc.solve)):
        drawn = shape_scene(craft, solve)
        full = scene(craft, hs.mesh_unchecked(craft, solve))
        for name in ("frames", "propellers", "body", "point_masses", "radars"):
            assert _same(getattr(drawn, name), getattr(full, name)), name
        assert _same(mass_totals(drawn), mass_totals(full))
        angles = {"yaw.angle": 0.1} if craft is boat else {"yaw_port.angle": 0.1}
        assert _same(mass_totals(drawn, angles), mass_totals(full, angles))


def _free_tip(part, eta):
    """True when `eta` is an end of `part` (0.0 or 1.0) that stands on no other part."""
    ends = {} if part.ends_on is None else dict(part.ends_on.items())
    return (eta == 0.0 and "first" not in ends) or (eta == 1.0 and "last" not in ends)


def test_a_flap_has_its_hinge_line_and_no_rings(boat, minipoc):
    # The hinge line of the drawn surface goes to the end of the flap on the shape. The lattice
    # of a mesh starts inside a free tip (the tip inset), so there the hinge of `scene` is
    # nearer to mid-span; at each other end of a flap the two are one point.
    full = {p.name: p for p in scene(boat, hs.mesh_unchecked(boat, hs.export.display_solve()))
            .parts}
    tips = 0
    for craft, solve in ((boat, None), (minipoc.craft, minipoc.solve)):
        drawn = {p.name: p for p in shape_scene(craft, solve).parts}
        flapped = [p for p in craft.lifting_parts() if isinstance(p, hs.Foil) and p.flaps]
        assert flapped
        for part in flapped:
            shape = part.shape
            for k, flap in enumerate(part.flaps):
                made = drawn[part.name].flaps[k]
                assert made.signal == str(flap.angle)
                assert made.eta == flap_range(part, flap)
                assert made.rings.size == 0 and made.rings.dtype == np.int64
                assert made.hinge_a.shape == made.hinge_b.shape == (3,)
                assert made.trailing_edge.shape == (2, 3)
                ends = np.array(made.eta)
                hinge = shape.mean_surface(ends, [flap_hinge(part, flap)])[0][:, 0]
                edge = shape.mean_surface(ends, [1.0])[0][:, 0]
                np.testing.assert_allclose(np.stack((made.hinge_a, made.hinge_b)), hinge,
                                           rtol=0.0, atol=1e-9)
                np.testing.assert_allclose(made.trailing_edge, edge, rtol=0.0, atol=1e-9)
                if craft is not boat:
                    continue
                other = full[part.name].flaps[k]
                middle = shape.mean_surface([0.5], [flap_hinge(part, flap)])[0][0, 0]
                for end, mine, theirs in ((0, made.hinge_a, other.hinge_a),
                                          (1, made.hinge_b, other.hinge_b)):
                    if _free_tip(part, made.eta[end]):
                        tips += 1
                        assert (np.linalg.norm(theirs - middle)
                                < np.linalg.norm(mine - middle) - 1e-6)
                    else:
                        np.testing.assert_allclose(mine, theirs, rtol=0.0, atol=1e-9)
    assert tips == 2  # the two tips of the front foil of the reference boat


def test_kept_parts_are_not_made_again(boat, minipoc):
    for craft, solve in ((boat, None), (minipoc.craft, minipoc.solve)):
        first = shape_scene(craft, solve)
        kept = {first.part_ids[p.name]: p for p in first.parts}
        again = shape_scene(craft, solve, kept=kept)
        assert all(a is b for a, b in zip(again.parts, first.parts, strict=True))
    first = shape_scene(minipoc.craft, minipoc.solve)
    kept = {first.part_ids[p.name]: p for p in first.parts}
    heavier = hs.load(MINIPOC, params={"mass_kg": 56.0})
    drawn = shape_scene(heavier.craft, heavier.solve, kept=kept)
    assert all(a is b for a, b in zip(drawn.parts, first.parts, strict=True))
    assert drawn.body.mass_kg == 56.0
    turned = hs.load(MINIPOC, params={"incidence_deg": 2.5})
    drawn = shape_scene(turned.craft, turned.solve, kept=kept)
    new = [a.name for a, b in zip(drawn.parts, first.parts, strict=True) if a is not b]
    assert new == ["front_foil"]


def test_the_id_of_a_drawn_part_holds_the_sampling_of_the_solve(minipoc):
    craft, solve = minipoc.craft, minipoc.solve
    first = shape_scene(craft, solve)
    kept = {first.part_ids[p.name]: p for p in first.parts}
    finer = solve.with_(loft_tolerance=solve.loft_tolerance / 2)
    drawn = shape_scene(craft, finer, kept=kept)
    lifting = {p.name for p in craft.lifting_parts()}
    for new, old in zip(drawn.parts, first.parts, strict=True):
        assert (new is not old) == (new.name in lifting), new.name
        assert (drawn.part_ids[new.name] != first.part_ids[new.name]) == (new.name in lifting)


def test_the_id_of_a_drawn_part_does_not_change_with_the_time_step(minipoc):
    craft, solve = minipoc.craft, minipoc.solve
    first = shape_scene(craft, solve)
    kept = {first.part_ids[p.name]: p for p in first.parts}
    other = shape_scene(craft, solve.with_(dt_s=solve.dt_s / 2), kept=kept)
    assert dict(other.part_ids) == dict(first.part_ids)
    assert all(a is b for a, b in zip(other.parts, first.parts, strict=True))


def test_a_renamed_flap_gives_a_new_picture(boat):
    # The signal of a flap is in the picture, and the shape id does not hold the flap name.
    first = shape_scene(boat)
    kept = {first.part_ids[p.name]: p for p in first.parts}
    foil = boat.part("front_foil", hs.Foil)
    renamed = dataclasses.replace(foil, flaps=(dataclasses.replace(foil.flaps[0], name="left"),
                                               *foil.flaps[1:]))
    assert hs.part_shape_id(renamed) == hs.part_shape_id(foil)
    strut = dataclasses.replace(boat.part("front_strut", hs.Strut), ends_on={"last": renamed})
    swap = {"front_foil": renamed, "front_strut": strut}
    parts = [swap.get(p.name, p) for p in boat.parts]
    # The actuator of the old flap is left out: it drives a flap that is not in the craft.
    actuators = [a for a in boat.actuators if foil.flaps[0] not in a.drives]
    craft = hs.Craft(boat.name, parts, body=boat.body, actuators=actuators)
    drawn = shape_scene(craft, kept=kept)
    new = [p.name for p, q in zip(drawn.parts, first.parts, strict=True) if p is not q]
    assert new == ["front_foil"]
    assert drawn.parts[0].flaps[0].signal == "left.angle"
