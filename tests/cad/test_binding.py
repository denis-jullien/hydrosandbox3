# tests/cad/test_binding.py
# The binding: the solids of a STEP file to parts by the station rule, and the deviation of a
# part from the CAD surface. The files are those of tests/cad/conftest.py.
import dataclasses
import json
import math
from typing import Any, cast

import numpy as np
import pytest

import hydrosandbox as hs
from cad.conftest import (
    AXES,
    CHORD,
    DIHEDRAL,
    NACA,
    NACA_4412,
    POD_LENGTH,
    POD_NOSE,
    POD_RADII,
    TWISTED,
    V_CHORD,
    V_HALF,
    V_TWISTS,
    v_foil,
)
from cad.test_kernel import distance_to_polyline
from hydrosandbox.cad import (
    AxesMap,
    Binding,
    LiftingBinding,
    PodBinding,
    apply,
    deviation,
    find_solid,
    open_step,
    section_of,
)
from hydrosandbox.cli import main
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.definition.typed_shape import typed_shape
from hydrosandbox.errors import DuplicateName, InvalidDefinition, InvalidGeometry, UnknownKeys
from hydrosandbox.handles import BODY
from hydrosandbox.mesh.position import position_limit_m

NEAR_TIP = 0.9 * V_HALF  # the stations near the tips of the V foils


def lifting(session, name, stations, solid=0, kind="foil", lateral="+y", upper="-z"):
    return LiftingBinding(name, kind, session.solids()[solid], tuple(stations), lateral, upper)


def lifting_part(bound, name) -> hs.Foil | hs.Strut:
    part = bound.parts[name]
    assert isinstance(part, hs.Foil | hs.Strut)
    return part


def binding(session, *parts):
    return Binding(session.source, session.unit, session.axes, parts)


def selig(airfoil):
    """The points of an airfoil as one loop: trailing edge, upper side, leading edge, lower."""
    return np.vstack([np.array(airfoil.upper)[::-1], np.array(airfoil.lower)[1:]])


def test_a_straight_foil_comes_back(step_files):
    stations = (-0.19, -0.095, 0.0, 0.095, 0.19)
    with open_step(step_files["extruded"], unit="mm", axes=AXES) as session:
        wing = lifting(session, "wing", stations)
        bound = apply(binding(session, wing), session)
        part = lifting_part(bound, "wing")
        found = deviation(part, binding(session, wing), session)
    assert isinstance(part, hs.Foil) and part.flaps == () and frame_of(part) == BODY
    assert len(part.sections) == 5 and len(bound.cuts["wing"]) == 5
    for section, y in zip(part.sections, stations, strict=True):
        assert section.chord_m == pytest.approx(CHORD, abs=1e-6)
        assert section.twist_rad == pytest.approx(0.0, abs=1e-6)
        assert section.le_m == pytest.approx((0.0, y, 0.0), abs=1e-6)
    assert found.on_surface_max_m < 1e-5 and found.coverage_max_m < 1e-5
    assert found.part == "wing" and found.part_id == hs.identity(hs.to_document(part))
    assert found.mean_m <= found.p95_m <= found.on_surface_max_m
    assert found.reference.startswith("exact distance to the CAD faces; CAD surface points at ")
    assert found.reference.endswith(f"{0.02 * CHORD:.3g} m")


def test_a_tapered_twisted_foil_comes_back(step_files):
    stations = tuple(row[0][1] for row in TWISTED)  # the three input sections: y 0, 0.15, 0.3
    with open_step(step_files["twisted"], unit="mm", axes=AXES) as session:
        wing = lifting(session, "wing", stations)
        part = lifting_part(apply(binding(session, wing), session), "wing")
        found = deviation(part, binding(session, wing), session)
    for section, (le, chord, twist) in zip(part.sections, TWISTED, strict=True):
        assert section.chord_m == pytest.approx(chord, abs=1e-5)
        assert section.twist_rad == pytest.approx(twist, abs=1e-5)
        assert section.le_m == pytest.approx(le, abs=1e-5)
    assert found.on_surface_max_m < 2e-5 and found.coverage_max_m < 2e-5


@pytest.mark.cad_slow  # four deviations: 13 s
def test_a_v_foil_comes_back(step_files):
    with open_step(step_files["v"], unit="mm", axes=AXES) as session:
        full = lifting(session, "v", (-NEAR_TIP, 0.0, NEAR_TIP))
        part = lifting_part(apply(binding(session, full), session), "v")
        found = deviation(part, binding(session, full), session)
        # with no station at the root the loft cuts the corner: the gate sees it
        tips = lifting(session, "v", (-NEAR_TIP, NEAR_TIP))
        cornerless = lifting_part(apply(binding(session, tips), session), "v")
        cut_corner = deviation(cornerless, binding(session, tips), session)
    assert found.on_surface_max_m < 5e-5 and found.coverage_max_m < 5e-5
    assert typed_shape(part).frames.sigma[1] == pytest.approx(1.0 / math.cos(DIHEDRAL), abs=1e-6)
    assert cut_corner.coverage_max_m > position_limit_m(cornerless)


@pytest.mark.cad_slow  # 7 to 10 s each
@pytest.mark.parametrize("name", ["v_swept", "v_twisted"])
def test_the_binding_is_the_inverse_of_the_station_rule(step_files, name):
    # The CAD solid is the ruled loft through the station curves of a nominal part (swept V and
    # unswept V, twist 0.03 rad, NACA 4412). Bound at the root and near each tip, the sections
    # come back: so the inverse in the binding is the inverse of the rule in the mesh.
    nominal = v_foil(name)
    with open_step(step_files[name], unit="mm", axes=AXES) as session:
        wing = lifting(session, name, (-NEAR_TIP, 0.0, NEAR_TIP))
        part = lifting_part(apply(binding(session, wing), session), name)
        found = deviation(part, binding(session, wing), session)
    # The leading edge of each section is on the leading edge of the nominal part. Near a tip
    # of the swept V it is not at y = 0.27: the first pass cuts normal to y, and the leading
    # edge of that cut (the point farthest from its trailing edge) is not on the leading edge
    # of the half; the second pass, normal to the half through that point, finds the leading
    # edge of the half a little nearer the root.
    edges = np.array([section.le_m for section in nominal.sections])
    shape = selig(NACA_4412)
    for k, section in enumerate(part.sections):
        assert section.chord_m == pytest.approx(V_CHORD, abs=1e-6)
        assert section.twist_rad == pytest.approx(V_TWISTS[name], abs=1e-5)
        root, tip = edges[1], edges[2 * (k // 2)]  # the root, and the tip of the same half
        along = (tip - root) / np.linalg.norm(tip - root)
        off = np.asarray(section.le_m) - root
        assert np.linalg.norm(off - (off @ along) * along) < 1e-6  # on the leading edge
        assert section.le_m[1] == pytest.approx((k - 1) * NEAR_TIP, abs=2e-4)
        assert distance_to_polyline(selig(section.airfoil), shape).max() < 1e-5
    frames, expected = typed_shape(part).frames, typed_shape(nominal).frames
    assert frames.sigma[1] == pytest.approx(expected.sigma[1], abs=1e-6)
    assert frames.kappa[1] == pytest.approx(expected.kappa[1], abs=1e-6)
    assert found.on_surface_max_m < 5e-5 and found.coverage_max_m < 5e-5


def _pair(session):
    """The bindings of the two solids of the pair files, chosen by their size."""
    table = session.solids()
    front = next(row for row in table if row.extent_m[1] > 0.5)  # the V foil, span 0.6 m
    rear = next(row for row in table if row.extent_m[1] < 0.5)   # the straight foil, 0.4 m
    return (
        LiftingBinding("front", "foil", front, (-NEAR_TIP, 0.0, NEAR_TIP), "+y", "-z"),
        LiftingBinding("rear", "strut", rear, (-0.15, 0.0, 0.15), "+y", "-z"),
    )


def test_a_solid_is_found_by_its_size(step_files):
    with open_step(step_files["pair"], unit="mm", axes=AXES) as session:
        parts = _pair(session)
        the_binding = binding(session, *parts)
        assert [find_solid(session, part.solid) for part in parts] == [0, 1]
        first = apply(the_binding, session)
    with open_step(step_files["pair_swapped"], unit="mm", axes=AXES) as session:
        assert [find_solid(session, part.solid) for part in parts] == [1, 0]
        # A binding is for one file (fix wave of 1b): the same parts, bound to this file.
        second = apply(binding(session, *parts), session)
    assert isinstance(first.parts["rear"], hs.Strut)
    assert isinstance(first.parts["front"], hs.Foil)
    for name in ("front", "rear"):
        pairs = zip(lifting_part(first, name).sections, lifting_part(second, name).sections,
                    strict=True)
        for a, b in pairs:
            assert a.le_m == pytest.approx(b.le_m, abs=1e-9)
            assert a.chord_m == pytest.approx(b.chord_m, abs=1e-9)
            assert a.twist_rad == pytest.approx(b.twist_rad, abs=1e-9)
            assert np.abs(selig(a.airfoil) - selig(b.airfoil)).max() < 1e-9
    # the V foil scaled by 1.01: no solid of the file matches it
    with open_step(step_files["pair_scaled"], unit="mm", axes=AXES) as session:
        assert find_solid(session, parts[1].solid) == 1
        with pytest.raises(UnknownKeys) as error:
            apply(binding(session, *parts), session)
    assert "front" in error.value.message and "no solid" in error.value.message
    rows = cast(list[dict[str, Any]], error.value.data["table"])
    assert [row["index"] for row in rows] == [0, 1]
    assert rows[0]["extent_m"][1] == pytest.approx(1.01 * parts[0].solid.extent_m[1], rel=1e-4)
    assert error.value.data["matches"] == []
    json.dumps(error.value.document(), allow_nan=False)


class _Table:
    """A stand-in for a session: `find_solid` reads only the solid table."""

    def __init__(self, rows):
        self.rows = rows
        self.source = hs.SourceFile("table.step", "0" * 64)

    def solids(self):
        return self.rows


def test_two_solids_that_match_are_refused():
    row = hs.cad.SolidInfo(0, (-0.1, -0.2, -0.01), (0.0, 0.2, 0.01), 3e-4, 4)
    copy = hs.cad.SolidInfo(1, (-0.1, -0.2, -0.01), (0.0, 0.2, 0.01), 3e-4, 4)
    other = hs.cad.SolidInfo(2, (-0.1, -0.2, -0.01), (0.0, 0.2, 0.01), 3e-4, 5)
    with pytest.raises(UnknownKeys) as error:
        find_solid(_Table((row, copy)), row)  # pyright: ignore[reportArgumentType]
    assert error.value.data["matches"] == [0, 1] and "2 solids" in error.value.message
    # the face count is compared too
    assert find_solid(_Table((row, other)), row) == 0  # pyright: ignore[reportArgumentType]


def test_binding_document_round_trip(step_files, tmp_path):
    with open_step(step_files["pair"], unit="mm", axes=AXES) as session:
        parts = (*_pair(session), PodBinding("pod", session.solids()[1], (0.01, 0.05)))
        the_binding = binding(session, *parts)
    doc = hs.to_document(the_binding)
    assert doc["type"] == "Binding" and doc["format"] == 1
    back = hs.from_document(json.loads(json.dumps(doc)))
    assert back == the_binding and back.parts[2] == parts[2]
    # in a project folder: cad_binding.json, written when there is a binding, removed when not
    v = hs.reference_boat()
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    hs.Project(v, plan, binding=the_binding).save(tmp_path)
    assert (tmp_path / "cad_binding.json").is_file()
    assert hs.Project.load(tmp_path).binding == the_binding
    hs.Project(v, plan).save(tmp_path)
    assert not (tmp_path / "cad_binding.json").exists()
    assert hs.Project.load(tmp_path).binding is None
    with pytest.raises(InvalidDefinition, match="binding"):
        hs.Project(v, plan, binding=doc)  # pyright: ignore[reportArgumentType]


def test_a_station_that_gives_no_loop_names_the_part_and_the_station(step_files):
    with open_step(step_files["extruded"], unit="mm", axes=AXES) as session:
        wing = lifting(session, "wing", (0.0, 0.25))
        with pytest.raises(InvalidGeometry) as error:
            apply(binding(session, wing), session)
    assert "foil 'wing'" in error.value.message and "0.25" in error.value.message
    assert error.value.data["part"] == "wing" and error.value.data["station_m"] == 0.25
    assert error.value.data["loops"] == 0


def test_a_station_that_gives_two_loops_names_the_part_and_the_station(step_files):
    # The torus has its axis along body z: the plane y = 0 cuts it in two loops.
    with open_step(step_files["torus"], unit="mm", axes=AXES) as session:
        ring = lifting(session, "ring", (0.0, 0.05))
        with pytest.raises(InvalidGeometry) as error:
            apply(binding(session, ring), session)
    assert "foil 'ring'" in error.value.message and "station 0" in error.value.message
    assert "2 loops" in error.value.message
    assert error.value.data["part"] == "ring" and error.value.data["station"] == 0
    assert error.value.data["station_m"] == 0.0 and error.value.data["loops"] == 2


def test_hs_cad_solids(step_files, capsys):
    path = str(step_files["pair"])
    code = main(["cad", "solids", path, "--unit", "mm", "--axes", "+x,-y,-z",
                 "--origin", "0,200,0", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["unit"] == "mm" and len(out["solids"]) == 2
    front = out["solids"][0]
    assert front["index"] == 0 and front["faces"] > 0 and front["volume_m3"] > 0.0
    # the tips lean 20 degrees: their thickness reaches past y = +-0.3 by about 4 mm
    assert front["extent_m"][:2] == pytest.approx((V_CHORD, 2 * V_HALF), abs=0.01)
    assert front["extent_m"][2] > V_HALF * math.tan(DIHEDRAL)
    assert front["bbox_min_m"][1] == pytest.approx(-V_HALF, abs=0.01)
    # a value that starts with "-" after its option, as a separate argument
    code = main(["cad", "solids", path, "--unit", "mm", "--axes", "-x,-y,+z", "--origin",
                 "-10,200,0", "--json"])
    turned = json.loads(capsys.readouterr().out)
    assert code == 0 and turned["axes"]["forward"] == "-x"
    assert turned["axes"]["origin"] == [-10.0, 200.0, 0.0]
    # the default map: CAD axes are body axes, origin 0
    code = main(["cad", "solids", path, "--unit", "mm"])
    text = capsys.readouterr().out
    assert code == 0 and "volume" in text and len(text.strip().splitlines()) == 3
    # wrong unit, no file, a reflection, a bad axes text: exit 2, one line, no traceback
    for args in (["--unit", "m"], ["--unit", "mm", "--axes", "+x,+y,-z"],
                 ["--unit", "mm", "--axes", "x,y"], ["--unit", "mm", "--origin", "0,1"]):
        assert main(["cad", "solids", path, *args]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and len(captured.err.strip().splitlines()) == 1
        assert "Traceback" not in captured.err
    assert main(["cad", "solids", path + ".none", "--unit", "mm"]) == 2
    assert "no file" in capsys.readouterr().err


def test_a_pod_is_bound_by_the_area_of_its_cuts(step_files):
    with open_step(step_files["pod"], unit="mm", axes=AXES) as session:
        cone = PodBinding("pod", session.solids()[0], (0.05, 0.15, 0.25))
        bound = apply(binding(session, cone), session)
        outside = PodBinding("pod", session.solids()[0], (0.05, 0.35))
        with pytest.raises(InvalidGeometry) as error:
            apply(binding(session, outside), session)
    pod = bound.parts["pod"]
    assert isinstance(pod, hs.Pod) and "pod" not in bound.cuts
    assert pod.nose_m == pytest.approx(POD_NOSE, abs=1e-6)
    x = np.array([x for x, _ in pod.stations])
    radius = np.array([r for _, r in pod.stations])
    assert x == pytest.approx([0.0, 0.05, 0.15, 0.25, POD_LENGTH], abs=1e-6)
    cone_radius = POD_RADII[0] + (POD_RADII[1] - POD_RADII[0]) * x[1:-1] / POD_LENGTH
    assert radius[1:-1] == pytest.approx(cone_radius, abs=1e-6)
    assert radius[0] == 0.0 and radius[-1] == 0.0
    assert "pod 'pod'" in error.value.message and error.value.data["station_m"] == 0.35


def test_section_of_a_loop_is_the_cut(step_files):
    with open_step(step_files["twisted"], unit="mm", axes=AXES) as session:
        cut = session.cut(0, (0.0, 0.1, 0.0), (0.0, 1.0, 0.0), upper=(0.0, 0.0, -1.0))
        loop = session.section_loop(0, (0.0, 0.1, 0.0), (0.0, 1.0, 0.0))
        # a loop across the span has no chord line along x, but it is a loop
        across = session.section_loop(0, (-0.05, 0.0, 0.0), (1.0, 0.0, 0.0))
    again = section_of(loop, upper=(0.0, 0.0, -1.0))
    assert np.array_equal(again.loop_m, cut.loop_m) and again.twist_rad == cut.twist_rad
    assert len(loop.loop_m) > 10 * len(cut.loop_m) and not loop.loop_m.flags.writeable
    assert set(loop.joints) <= set(range(len(loop.loop_m)))
    assert np.ptp(across.loop_m[:, 1]) > 0.1


def test_the_records_check_their_values(step_files):
    with open_step(step_files["extruded"], unit="mm", axes=AXES) as session:
        row = session.solids()[0]
        good = lifting(session, "wing", (0.0, 0.1))
        with pytest.raises(InvalidDefinition, match="axes"):
            other = AxesMap("+x", "-y", "-z", (0.0, 0.0, 0.0))
            apply(Binding(session.source, "mm", other, (good,)), session)
    for kwargs, text in (
        ({"kind": "wing"}, "kind"),
        ({"lateral": "+x"}, "lateral"),
        ({"upper": "+y"}, "upper"),
        ({"upper": "+z"}, "station rule"),  # the lower side of a foil listed along +y
        ({"lateral": "-y"}, "station rule"),
    ):
        args = {"name": "wing", "kind": "foil", "solid": row, "stations_m": (0.0, 0.1),
                "lateral": "+y", "upper": "-z", **kwargs}
        with pytest.raises(InvalidDefinition, match=text):
            LiftingBinding(**args)
    # a strut listed from root (up) to tip (down) has its upper side to starboard
    LiftingBinding("mast", "strut", row, (-0.5, 0.0), "+z", "+y")
    for stations in ((0.0,), (0.1, 0.0), (0.0, float("nan"))):
        with pytest.raises(InvalidDefinition, match="stations_m"):
            LiftingBinding("wing", "foil", row, stations, "+y", "-z")
    with pytest.raises(InvalidDefinition, match="stations_m"):
        PodBinding("pod", row, (0.1, 0.0))
    with pytest.raises(InvalidDefinition, match="stations_m"):
        PodBinding("pod", row, (-0.1, 0.1))
    with pytest.raises(DuplicateName):
        Binding(session.source, "mm", AXES, (good, good))
    with pytest.raises(InvalidDefinition, match="unit"):
        Binding(session.source, "furlong", AXES, (good,))


# Added in the fix wave of stage 1b.


def test_a_part_cut_short_gives_its_uncovered_distance(step_files):
    # The solid goes from y = -0.2 to 0.2; the part from -0.1 to 0.1. The end faces of the solid
    # are 0.1 m from the end loops of the loft; the gate does not judge this number.
    with open_step(step_files["extruded"], unit="mm", axes=AXES) as session:
        short = lifting(session, "wing", (-0.1, 0.0, 0.1))
        part = lifting_part(apply(binding(session, short), session), "wing")
        found = deviation(part, binding(session, short), session)
        full = lifting(session, "wing", (-0.19, 0.0, 0.19))
        whole_binding = binding(session, full)
        whole = deviation(lifting_part(apply(whole_binding, session), "wing"), whole_binding,
                          session)
    assert found.coverage_max_m < 1e-5 and found.on_surface_max_m < 1e-5
    assert found.uncovered_max_m == pytest.approx(0.1, abs=1e-3)
    assert whole.uncovered_max_m == pytest.approx(0.01, abs=1e-3)


def test_a_binding_is_for_the_file_of_its_sha256(step_files):
    """`apply` and `deviation` refuse a session whose file has another SHA-256 than the binding:
    a binding of one file cuts no other file."""
    with open_step(step_files["extruded"], unit="mm", axes=AXES) as session:
        wing = lifting(session, "wing", (-0.19, 0.0, 0.19))
        right = binding(session, wing)
        part = lifting_part(apply(right, session), "wing")
        other = Binding(hs.SourceFile("some/other/file.step", "0" * 64), "mm", AXES, (wing,))
        for call in (lambda: apply(other, session), lambda: deviation(part, other, session)):
            with pytest.raises(InvalidDefinition, match="SHA-256") as error:
                call()
            assert error.value.data["binding_sha256"] == "0" * 64
            assert error.value.data["session_sha256"] == session.source.sha256
            assert error.value.data["binding_file"] == "some/other/file.step"
        with pytest.raises(UnknownKeys, match="no lifting part named 'tail'"):
            deviation(dataclasses.replace(part, name="tail"), right, session)


def test_a_leading_edge_that_does_not_settle_in_the_repeat_pass_is_refused(step_files,
                                                                          monkeypatch):
    """The repeat pass of the swept V foil moves a leading edge by about 6e-16 of the chord
    (round-off). With `LE_MOVE` set below that, `apply` raises with the part, the station and
    the move.

    Why the limit is patched: no fixture has a leading edge that truly does not settle. On the
    straight and the twisted fixtures the repeat pass moves the leading edge by exactly 0, and a
    real solid that does not settle (a cut through a corner that the two passes see on
    different sides) is not known. Setting the limit below the round-off move is the one way to
    reach the error path with a real cut."""
    from hydrosandbox.cad import binding as binding_module

    monkeypatch.setattr(binding_module, "LE_MOVE", 1e-17)
    with open_step(step_files["v_swept"], unit="mm", axes=AXES) as session:
        wing = lifting(session, "v_swept", (-NEAR_TIP, 0.0, NEAR_TIP))
        with pytest.raises(InvalidGeometry, match="still moves") as error:
            apply(binding(session, wing), session)
    data = cast(dict[str, Any], error.value.data)
    assert data["part"] == "v_swept" and data["limit"] == 1e-17
    assert data["move"] > 1e-17 and data["station"] in (0, 1, 2)
    assert data["station_m"] == (-NEAR_TIP, 0.0, NEAR_TIP)[data["station"]]
    assert f"station {data['station']}" in error.value.message


def test_a_foil_opened_with_its_forward_axis_reversed_is_refused(step_files):
    """The straight NACA 0012 foil with the forward axis of the map reversed (a turn of 180
    degrees about z: a rotation, so the map is accepted): the trailing edge of each cut is the
    aft end, which is now the round nose. The section is thin at 0.05 of the chord and thick at
    0.95: refused, with the part, the station, the two thicknesses and the axes map."""
    backwards = AxesMap("-x", "+y", "-z", (0.0, 200.0, 0.0))
    with open_step(step_files["extruded"], unit="mm", axes=backwards) as session:
        wing = lifting(session, "wing", (-0.19, 0.0, 0.19))
        with pytest.raises(InvalidGeometry, match="round, thick end is aft") as error:
            apply(binding(session, wing), session)
    data = cast(dict[str, Any], error.value.data)
    assert data["part"] == "wing" and data["station"] == 0 and data["station_m"] == -0.19
    assert data["thickness_fore"] < data["thickness_aft"]
    assert data["thickness_aft"] == pytest.approx(NACA.thickness([0.05])[0], abs=2e-3)
    assert data["axes"]["forward"] == "-x" and data["chord_fractions"] == [0.05, 0.95]
    assert "forward axis of the axes map" in error.value.message
    # the right map passes, and its sections have the round end forward
    with open_step(step_files["extruded"], unit="mm", axes=AXES) as session:
        wing = lifting(session, "wing", (-0.19, 0.0, 0.19))
        part = lifting_part(apply(binding(session, wing), session), "wing")
    for section in part.sections:
        fore, aft = section.airfoil.thickness([0.05, 0.95])
        assert fore > 2.0 * aft
