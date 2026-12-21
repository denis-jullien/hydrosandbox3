"""A lifting part with a shape source (stage 3, Task 2; ruling W6 of the stage 3 plan): the holder.

A `Foil` or a `Strut` takes its shape from its sections (a typed part) or from a `ShapeSource`.
`tests/made_source.MadeSource` gives the typed shape of the sections that it holds, so a part
with it must mesh and solve as the typed part, bit for bit. The flap of a foil with a source can
take its hinge and its `eta` range from the source; the readers ask `flap_hinge` and
`flap_range`. The document holds the source document (no sections); the shape id holds the hash
and the values, not the path. The turn of a craft in other axes turns the source.
"""

from __future__ import annotations

import copy
import dataclasses
import gc
import json
import pickle
import re
from pathlib import Path

import numpy as np
import pytest
from foil_files import DATA
from made_source import (
    FAKE_SHA,
    SAMPLED,
    TURNS,
    MadeSource,
    RunsSource,
    SampledSource,
    made,
    source_craft,
    spanned_craft,
)

import hydrosandbox as hs
from hydrosandbox.definition.parts import flap_hinge, flap_range
from hydrosandbox.definition.reflection import reflect
from hydrosandbox.definition.shape import AirfoilRun, Sampling, checked_runs
from hydrosandbox.definition.source import (
    DOCUMENT_KEYS,
    ShapeSource,
    is_turned,
    source_document,
    source_kinds,
    source_of_document,
)
from hydrosandbox.export.scene import scene
from hydrosandbox.importers.foil_file import JOINT_M, FoilSource
from hydrosandbox.mesh import solve as solve_module
from hydrosandbox.mesh.lattice import lattice
from hydrosandbox.project import document as document_module
from hydrosandbox.project.document import from_document, layer_ids, to_document
from hydrosandbox.sim.appendages import appendages
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import layout

ROOT = Path(__file__).resolve().parents[2]
AF = hs.Airfoil.naca4("0012")
SECTIONS = (hs.Section((0.0, -0.4, 0.5), 0.1, AF), hs.Section((0.0, 0.4, 0.5), 0.1, AF))
# "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
PLAN = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                engine="reference", free_surface="none")


def _flap(name="flap", hinge=None, **place):
    return hs.Flap(name, hinge, limits_rad=(-0.3, 0.3), **place)


# Sections or a source


def test_a_part_takes_sections_or_a_source_not_both_and_not_neither():
    source = MadeSource(SECTIONS)
    for kind in (hs.Foil, hs.Strut):
        with pytest.raises(hs.InvalidDefinition, match="no sections and no source"):
            kind("wing")
        with pytest.raises(hs.InvalidDefinition, match="no sections and no source"):
            kind("wing", sections=())
        with pytest.raises(hs.InvalidDefinition, match="2 section.s. and a source are given"):
            kind("wing", SECTIONS, source=source)
        with pytest.raises(hs.InvalidDefinition, match="source"):
            kind("wing", source=SECTIONS)  # pyright: ignore[reportArgumentType]
        part = kind("wing", source=source)
        assert part.sections == () and part.source is source
        assert kind("wing", SECTIONS).source is None  # the second positional parameter
    # The checks and the texts of a typed part stay.
    with pytest.raises(hs.InvalidDefinition, match=r"1 section\(s\), give 2 or more"):
        hs.Foil("wing", SECTIONS[:1])
    # The source, the flaps, `on` and `ends_on` are keywords only (design names of Task 2).
    with pytest.raises(TypeError):
        hs.Foil("wing", SECTIONS, ())  # pyright: ignore[reportCallIssue]


def test_the_shape_of_a_part_with_a_source_is_made_by_the_source_at_the_first_ask():
    foil = hs.Foil("wing", source=MadeSource(SECTIONS))
    typed = hs.Foil("wing", SECTIONS)
    assert foil.shape is foil.shape
    assert foil.shape.owner == "foil 'wing'" and foil.shape.declared_at == foil.declared_at
    assert [e.name for e in foil.shape.elements] == ["wing"]
    np.testing.assert_array_equal(foil.shape.stations, typed.shape.stations)
    assert foil.shape.airfoils == typed.shape.airfoils


def test_a_source_kind_has_one_class():
    assert source_kinds()["made_for_tests"] is MadeSource
    with pytest.raises(hs.InvalidDefinition, match="'made_for_tests' is the class"):
        class Other(MadeSource, kind="made_for_tests"):  # pyright: ignore[reportUnusedClass]
            pass


# The flaps


def test_a_flap_gives_eta_or_span_m_or_neither():
    with pytest.raises(hs.InvalidDefinition, match="eta and span_m are both given"):
        _flap(hinge=0.7, eta=(0.0, 0.5), span_m={"wing": (0.0, 0.2)})
    assert _flap(hinge=0.7).eta == (0.0, 1.0) and _flap(hinge=0.7).span_m is None
    spans = _flap(span_m={"b": (0.0, 0.2), "a": (0.1, 0.3)})
    assert spans.eta is None and spans.span_m == (("a", (0.1, 0.3)), ("b", (0.0, 0.2)))
    assert spans == _flap(span_m=(("b", (0.0, 0.2)), ("a", (0.1, 0.3))))
    for bad, text in (({}, "no element"), ({"a": (0.2, 0.1)}, r"give 0 <= from_m < to_m"),
                      ({"a": (-0.1, 0.1)}, r"give 0 <= from_m < to_m"),
                      ((("a", (0.0, 0.1)), ("a", (0.1, 0.2))), "comes two times")):
        with pytest.raises(hs.InvalidDefinition, match=text):
            _flap(span_m=bad)
    assert _flap().hinge_x_over_c is None


def test_a_typed_foil_refuses_a_flap_with_no_hinge_or_with_span_m():
    with pytest.raises(hs.InvalidDefinition, match="has no hinge_x_over_c; a foil with sections"):
        hs.Foil("wing", SECTIONS, flaps=(_flap(),))
    with pytest.raises(hs.InvalidDefinition, match="is given by span_m; a foil with sections"):
        hs.Foil("wing", SECTIONS, flaps=(_flap(hinge=0.7, span_m={"wing": (0.0, 0.2)}),))


def test_the_resolver_of_a_typed_foil_gives_the_values_of_the_flap():
    flap = _flap(hinge=0.7, eta=(0.25, 0.5))
    foil = hs.Foil("wing", SECTIONS, flaps=(flap,))
    assert flap_range(foil, flap) is flap.eta  # the same objects: no operation
    assert flap_hinge(foil, flap) is flap.hinge_x_over_c
    # An equal flap made again finds its place; a flap of another foil is refused.
    assert flap_range(foil, _flap(hinge=0.7, eta=(0.25, 0.5))) == (0.25, 0.5)
    with pytest.raises(hs.InvalidDefinition, match="is not a flap of this foil"):
        flap_range(foil, _flap("other", hinge=0.7))
    with pytest.raises(hs.InvalidDefinition, match="a strut has no flap"):
        flap_hinge(hs.Strut("mast", SECTIONS), flap)


def test_a_flap_of_a_foil_with_a_source_takes_the_hinge_and_the_range_of_the_source():
    given = _flap("given", 0.6, eta=(0.0, 0.25))
    hinge = _flap("hinge", eta=(0.25, 0.5))
    spans = _flap("spans", span_m={"wing": (0.4, 0.6)})
    foil = hs.Foil("wing", source=MadeSource(SECTIONS, hinge=0.6), flaps=(given, hinge, spans))
    assert foil.flaps == (given, hinge, spans)  # the objects of the person, not copies
    assert [flap_hinge(foil, f) for f in foil.flaps] == [0.6, 0.6, 0.6]
    assert flap_range(foil, given) is given.eta
    assert flap_range(foil, hinge) is hinge.eta
    assert flap_range(foil, spans) == pytest.approx((0.5, 0.75), rel=0.0, abs=1e-15)  # 0.8 m


def test_the_flap_rule_of_a_foil_with_a_source_is_checked_at_the_first_ask():
    # One hinge for the flaps of a foil: the hinge of the source and a given one differ.
    foil = hs.Foil("wing", source=MadeSource(SECTIONS, hinge=0.75),
                   flaps=(_flap("a", 0.6, eta=(0.0, 0.5)), _flap("b", eta=(0.5, 1.0))))
    with pytest.raises(hs.InvalidDefinition, match="the flaps have hinge_x_over_c 0.6, 0.75"):
        flap_hinge(foil, foil.flaps[0])
    # No overlap in eta: a range of the source overlaps a given range.
    foil = hs.Foil("wing", source=MadeSource(SECTIONS),
                   flaps=(_flap("a", eta=(0.0, 0.5)), _flap("b", span_m={"wing": (0.2, 0.6)})))
    with pytest.raises(hs.InvalidDefinition, match=r"the flaps at eta \(0, 0.5\) and \(0.25, 0.75\) overlap"):
        flap_range(foil, foil.flaps[1])
    # A range of the source outside [0, 1] names the flap.
    foil = hs.Foil("wing", source=MadeSource(SECTIONS), flaps=(_flap("a", span_m={"wing": (0.2, 0.9)}),))
    with pytest.raises(hs.InvalidDefinition, match=r"the flap 'a' \(span_m\).*give 0 <= from < to <= 1"):
        flap_range(foil, foil.flaps[0])


def test_a_flap_with_no_hinge_meshes_as_the_typed_flap_with_the_hinge_of_the_source():
    plan_mesh = hs.PartMesh(chordwise=6)
    # The source gives (0.2 / 0.8, 0.6 / 0.8): the length of the leading-edge line is 0.8 m.
    typed = hs.Foil("wing", SECTIONS, flaps=(_flap(hinge=0.75, eta=(0.2 / 0.8, 0.6 / 0.8)),))
    source = hs.Foil("wing", source=MadeSource(SECTIONS, hinge=0.75),
                     flaps=(_flap(span_m={"wing": (0.2, 0.6)}),))
    one, two = lattice(typed, plan_mesh), lattice(source, plan_mesh)
    for name in ("nodes", "ring_nodes", "collocation", "normals", "flap", "eta", "x_over_c"):
        np.testing.assert_array_equal(getattr(one, name), getattr(two, name), err_msg=name)
    assert one.hinge_index == two.hinge_index


# The mesh and the solve: bit for bit with the typed parts


@pytest.fixture(scope="module")
def two_crafts():
    typed = hs.reference_boat()
    return typed, source_craft(typed)


def test_a_craft_with_source_parts_meshes_as_the_typed_craft(two_crafts):
    typed, source = two_crafts
    one, two = hs.mesh(typed, PLAN), hs.mesh(source, PLAN)
    for part in typed.lifting_parts():
        other = source.part(part.name)
        assert isinstance(other, hs.Foil | hs.Strut) and other.source is not None
        for name in ("nodes", "ring_nodes", "collocation", "normals", "flap", "eta"):
            np.testing.assert_array_equal(getattr(one.of(part), name), getattr(two.of(other), name),
                                          err_msg=f"{part.name} {name}")
        for name in ("points", "quads", "tris", "loops"):
            np.testing.assert_array_equal(getattr(one.loft_of(part), name),
                                          getattr(two.loft_of(other), name),
                                          err_msg=f"{part.name} {name}")


def test_a_craft_with_source_parts_solves_one_captive_case_to_the_same_loads(two_crafts):
    typed, source = two_crafts
    tables = hs.read_section_tables(ROOT / "tests/data/tables/boat")
    plan = PLAN.with_(tables=tables)
    case = hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2},
                      {typed.thing("flap_port", hs.Flap).angle: 0.05})
    results = [hs.build(craft, hs.mesh(craft, plan), plan).captive(case) for craft in (typed, source)]
    np.testing.assert_array_equal(results[0].total_wrench_body, results[1].total_wrench_body)
    for part in typed.lifting_parts():
        one, two = results[0].loads.of(part), results[1].loads.of(source.part(part.name))
        for name in ("wrench_body", "strip_force_n", "viscous_wrench_body", "strip_drag_n"):
            np.testing.assert_array_equal(getattr(one, name), getattr(two, name), err_msg=name)
    # The drag tables of each strip: the same tables and the same mix.
    found = []
    for craft in (typed, source):
        lay = layout(craft, hs.mesh(craft, plan))
        found.append(strip_tables(craft, lay, plan)[0])
    np.testing.assert_array_equal(found[0].strip_table, found[1].strip_table)
    np.testing.assert_array_equal(found[0].strip_mix, found[1].strip_mix)


def test_a_strip_in_a_step_run_takes_one_table_with_a_mix_of_exactly_zero():
    # Ruling W14. `RunsSource` gives the runs of the typed shape, each one a step.
    typed = hs.reference_boat()
    stepped = source_craft(typed, source_class=RunsSource)
    plan = PLAN.with_(tables=hs.read_section_tables(ROOT / "tests/data/tables/boat"))
    lay, typed_lay = layout(stepped, hs.mesh(stepped, plan)), layout(typed, hs.mesh(typed, plan))
    assert all(run.step for k in range(len(lay.part_names)) for run in lay.shape_of(k).airfoils)
    assert not any(run.step for part in typed.lifting_parts() for run in part.shape.airfoils)
    one, two = strip_tables(stepped, lay, plan)[0], strip_tables(typed, typed_lay, plan)[0]
    np.testing.assert_array_equal(one.strip_table[:, 0], two.strip_table[:, 0])  # airfoil_from
    np.testing.assert_array_equal(one.strip_table[:, 1], one.strip_table[:, 0])
    assert np.all(one.strip_mix == 0.0) and np.any(two.strip_mix > 0.0)


@pytest.mark.parametrize(("edit", "text"), [
    ("gap", r"the airfoil run 1 starts at eta .*, and the run before it ends at .*: a gap"),
    ("late", r"the first airfoil run starts at eta 1e-09, not at 0.0"),
    ("short", r"the last airfoil run ends at eta 0.999, not at 1.0"),
    ("none", r"the shape gives no airfoil run"),
])
def test_the_drag_tables_refuse_runs_with_a_gap_or_that_do_not_cover_the_span(edit, text):
    craft = source_craft(hs.reference_boat(), source_class=RunsSource, edit=edit)
    plan = PLAN.with_(tables=hs.read_section_tables(ROOT / "tests/data/tables/boat"))
    lay = layout(craft, hs.mesh(craft, plan))
    with pytest.raises(hs.InvalidDefinition, match=rf"foil 'front_foil': {text}"):
        strip_tables(craft, lay, plan)


def test_checked_runs_refuses_a_run_that_does_not_go_forward():
    run = AirfoilRun(0.0, 1.0, AF, AF)
    assert checked_runs("foil 'wing'", [run], "here") == (run,)
    for runs, text in (([AirfoilRun(0.0, 0.5, AF, AF), AirfoilRun(0.4, 1.0, AF, AF)],
                        "run 1 starts at eta 0.4, and the run before it ends at 0.5"),
                       ([AirfoilRun(0.0, 0.0, AF, AF), AirfoilRun(0.0, 1.0, AF, AF)],
                        "run 0 goes from eta 0.0 to 0.0; give eta_from < eta_to")):
        with pytest.raises(hs.InvalidDefinition, match=rf"foil 'wing': the airfoil {text}"):
            checked_runs("foil 'wing'", runs, "here")


# The documents and the ids


def test_the_document_of_a_part_with_a_source_holds_the_source_and_no_sections():
    flap = _flap(span_m={"wing": (0.0, 0.2)})
    foil = hs.Foil("wing", source=MadeSource(SECTIONS), flaps=(flap,))
    doc = to_document(foil)
    assert "sections" not in doc
    assert doc["source"] == source_document(foil.source)  # pyright: ignore[reportArgumentType]
    assert doc["source"]["kind"] == "made_for_tests"
    assert doc["source"]["path"] == "made/wing.made" and doc["source"]["sha256"] == FAKE_SHA
    assert doc["flaps"][0]["eta"] is None and doc["flaps"][0]["hinge_x_over_c"] is None
    assert doc["flaps"][0]["span_m"] == [["wing", [0.0, 0.2]]]
    back = from_document(doc)
    assert back == foil and back.source == foil.source and back.flaps == foil.flaps
    strut = hs.Strut("mast", source=MadeSource(SECTIONS))
    assert from_document(to_document(strut)) == strut


def test_the_document_of_a_typed_part_and_of_its_flaps_has_no_new_field():
    craft = hs.reference_boat()
    for part in craft.lifting_parts():
        doc = to_document(part)
        assert "source" not in doc and doc["sections"]
        for flap in doc.get("flaps", []):
            assert set(flap) == {"type", "name", "hinge_x_over_c", "limits_rad", "eta", "declared_at"}
    whole = to_document(_flap(hinge=0.7))
    assert whole["eta"] == [0.0, 1.0] and "span_m" not in whole


def test_a_source_document_with_an_unknown_kind_is_refused():
    doc = to_document(hs.Foil("wing", source=MadeSource(SECTIONS)))
    doc["source"]["kind"] = "made_for_test"
    with pytest.raises(hs.UnknownKeys, match="source.kind: unknown shape source kind 'made_for_test'; did you mean made_for_tests"):
        from_document(doc)
    del doc["source"]["sha256"]
    with pytest.raises(hs.InvalidDefinition, match="the shape source has no sha256"):
        from_document(doc)


def test_a_craft_with_source_parts_comes_back_from_its_document(two_crafts):
    _, source = two_crafts
    back = from_document(to_document(source))
    assert back.ids == source.ids
    assert all(back.part(part.name) == part for part in source.parts)


def test_the_hash_of_a_source_is_in_the_shape_id_and_its_path_in_the_whole_id_only(two_crafts):
    _, source = two_crafts
    doc = to_document(source)
    before, whole = layer_ids(doc)
    foil = source.part("front_foil", hs.Foil)
    for key, value, layers in (("sha256", "1" * 64, {"shape"}), ("path", "moved/wing.made", set())):
        edited = to_document(source)
        edited["parts"][0]["source"][key] = value
        after, changed = layer_ids(edited)
        assert changed != whole, key
        assert {name for name in before if after[name] != before[name]} == layers, key
    # The shape id of one part: the hash moves it, the path does not.
    moved = dataclasses.replace(foil, source=dataclasses.replace(foil.source, path="moved/w"))
    rehashed = dataclasses.replace(foil, source=dataclasses.replace(foil.source, sha256="1" * 64))
    assert hs.part_shape_id(moved) == hs.part_shape_id(foil)
    assert hs.part_shape_id(rehashed) != hs.part_shape_id(foil)


def test_a_mesh_takes_a_source_part_with_the_same_shape_entry(two_crafts):
    # `Mesh._name_of` compares the shape entry (`part_shape_id`) of a part that is not the part
    # of the mesh: a source part with another path and the same hash is the same shape.
    _, source = two_crafts
    made_mesh = hs.mesh(source, PLAN)
    foil = source.part("front_foil", hs.Foil)
    moved = dataclasses.replace(foil, source=dataclasses.replace(foil.source, path="moved/w"))
    assert made_mesh.of(moved) is made_mesh.of(foil)
    rehashed = dataclasses.replace(foil, source=dataclasses.replace(foil.source, sha256="1" * 64))
    with pytest.raises(hs.UnknownKeys, match="same name, other shape"):
        made_mesh.of(rehashed)


# The turn of a craft in other axes, and the reflection


def test_the_turn_of_a_craft_in_other_axes_turns_the_source():
    axes = hs.Axes("+x", "-y", "-z")
    file_sections = tuple(dataclasses.replace(s, le_m=(s.le_m[0], -s.le_m[1], -s.le_m[2]))
                          for s in SECTIONS)
    body = hs.Body(70.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)))
    TURNS.clear()
    source = hs.Craft("c", [hs.Foil("wing", source=MadeSource(file_sections))], body=body, axes=axes)
    typed = hs.Craft("c", [hs.Foil("wing", file_sections)], body=body, axes=axes)
    assert TURNS == [axes]
    turned = source.part("wing", hs.Foil)
    assert isinstance(turned.source, MadeSource)
    assert turned.source.sections == typed.part("wing", hs.Foil).sections == SECTIONS
    assert "turned to body axes" in turned.declared_at
    assert source.ids.shape != typed.ids.shape  # a source and sections are two documents


def test_the_reflection_refuses_a_part_with_a_source():
    part = made(hs.Foil("wing", SECTIONS))
    with pytest.raises(hs.InvalidDefinition, match="a part with a shape source has no sections"):
        reflect(part.sections)


# The sampling settings of the solve (design 6.8)


def test_the_sampling_settings_are_in_the_mesh_id_only_when_not_at_their_default():
    base = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert (base.loft_tolerance, base.solid_cuts, base.solid_tolerance) == (1e-3, "tolerance", 0.01)
    assert base.sampling == Sampling(1e-3, "tolerance", 0.01)
    doc = to_document(base)
    assert not {"loft_tolerance", "solid_cuts", "solid_tolerance"} & set(doc)
    assert "loft_tolerance" not in str(base) and "solid_cuts" not in str(base)
    for name, value in (("loft_tolerance", 2e-3), ("solid_cuts", "lattice"), ("solid_tolerance", 0.02)):
        other = base.with_(**{name: value})
        assert other.mesh_id != base.mesh_id, name
        assert (other.flow_id, other.viscous_id) == (base.flow_id, base.viscous_id), name
        assert other.sampling != base.sampling and getattr(other.sampling, name) == value, name
        assert to_document(other)[name] == value
        assert from_document(to_document(other)).mesh_id == other.mesh_id
        shown = value if isinstance(value, str) else f"{value:g}"
        assert f"  {name}: {shown}" in str(other)
        assert base.with_(**{name: getattr(base, name)}).mesh_id == base.mesh_id
    for name, value, text in (("loft_tolerance", 0.0, "loft_tolerance"),
                              ("solid_tolerance", -1.0, "solid_tolerance"),
                              ("solid_cuts", "cuts", "solid_cuts='cuts' is not a rule")):
        with pytest.raises(hs.InvalidDefinition, match=text):
            base.with_(**{name: value})
    with pytest.raises(hs.UnknownKeys, match="solid_cut_limit_s"):  # the field of Task 2 is gone
        base.with_(solid_cut_limit_s=0.05)


def test_the_sampling_record_is_a_value_and_a_typed_shape_gives_itself():
    one = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)).sampling
    two = Sampling(1e-3, "tolerance", 0.01)
    assert one == two and hash(one) == hash(two) and one is not two
    with pytest.raises(dataclasses.FrozenInstanceError):
        one.solid_cuts = "lattice"  # pyright: ignore[reportAttributeAccessIssue]
    for part in hs.reference_boat().lifting_parts():
        assert part.shape.sampled(one) is part.shape
        assert part.shape.sampled(Sampling(2e-3, "lattice", 0.02)) is part.shape


def test_the_mesh_and_its_readers_read_the_sampled_shape_and_not_the_exact_shape():
    # Ruling W13. `SampledSource` gives an exact shape that raises at each geometry call; its
    # sampled shape is the typed shape of the sections. So each number below is the number of the
    # typed boat only when the mesh asks `sampled` and each reader reads `mesh.shape_of(part)`.
    typed = hs.reference_boat()
    craft = source_craft(typed, source_class=SampledSource)
    tables = hs.read_section_tables(ROOT / "tests/data/tables/boat")
    plan = PLAN.with_(tables=tables)
    SAMPLED.clear()
    made_mesh = hs.mesh(craft, plan)
    names = [part.name for part in craft.lifting_parts()]
    assert [owner for owner, _ in SAMPLED] == [part.shape.owner for part in craft.lifting_parts()]
    assert all(sampling == plan.sampling for _, sampling in SAMPLED)  # one call for each part
    typed_mesh = hs.mesh(typed, plan)
    for part, other in zip(craft.lifting_parts(), typed.lifting_parts(), strict=True):
        shape = made_mesh.shape_of(part)
        assert shape is made_mesh.shape_of(part) and shape is not part.shape
        for array in ("nodes", "ring_nodes", "collocation", "normals", "flap", "eta"):
            np.testing.assert_array_equal(getattr(made_mesh.of(part), array),
                                          getattr(typed_mesh.of(other), array))
        np.testing.assert_array_equal(made_mesh.loft_of(part).points,
                                      typed_mesh.loft_of(other).points)
    assert made_mesh.part_meshes == typed_mesh.part_meshes
    # The mesh rows of `describe` (stage 3, Task 4): one `sampled` for each part, and the rows
    # of the typed boat.
    SAMPLED.clear()
    rows = hs.describe(craft, plan).document()["part_mesh"]
    assert [owner for owner, _ in SAMPLED] == [part.shape.owner for part in craft.lifting_parts()]
    assert rows == hs.describe(typed, plan).document()["part_mesh"]
    with pytest.raises(hs.UnknownKeys, match="mesh has no shape for the part"):
        made_mesh.shape_of(hs.Strut("nope", SECTIONS))
    # The layout, the drag tables of the strips and the junction items read the kept shapes.
    lay, typed_lay = layout(craft, made_mesh), layout(typed, typed_mesh)
    assert [lay.shape_of(k) for k in range(len(names))] == [
        made_mesh.shape_of(part) for part in craft.lifting_parts()]
    one, two = strip_tables(craft, lay, plan)[0], strip_tables(typed, typed_lay, plan)[0]
    np.testing.assert_array_equal(one.strip_table, two.strip_table)
    np.testing.assert_array_equal(one.strip_mix, two.strip_mix)
    items = appendages(craft, made_mesh, lay).junctions
    assert [(i.t_over_c, tuple(i.point_m)) for i in items] == [
        (i.t_over_c, tuple(i.point_m)) for i in appendages(typed, typed_mesh, typed_lay).junctions]
    # One captive case on the reference engine: the same loads, and `sampled` is not asked again.
    count = len(SAMPLED)
    case = hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2})
    found = hs.build(craft, made_mesh, plan).captive(case)
    np.testing.assert_array_equal(found.total_wrench_body,
                                  hs.build(typed, typed_mesh, plan).captive(case).total_wrench_body)
    # The element loads read the elements of the kept shapes (stage 3, Task 5; finding R2 of
    # the re-review of Task 2): the one element of each part gives the record of the part.
    for part in craft.lifting_parts():
        assert found.loads.element(part, part.name) is found.loads.of(part)
    assert len(SAMPLED) == count


def test_a_craft_with_a_flap_given_by_span_m_meshes_and_comes_back_from_its_document():
    craft = spanned_craft()
    wing = craft.part("wing", hs.Foil)
    made_mesh = hs.mesh(craft, PLAN)
    lat = made_mesh.of(wing)
    # The flap of span_m: eta 0 to 0.25 (0.2 m of 0.8 m), the hinge of the source (0.75).
    assert flap_range(wing, wing.flaps[0]) == (0.0, 0.25)
    assert lat.x_over_c[lat.hinge_index] == 0.75
    middle = 0.5 * (lat.eta[:-1] + lat.eta[1:])
    np.testing.assert_array_equal((lat.flap[:, -1] == 0), (middle > 0.0) & (middle < 0.25))
    picture = scene(craft, made_mesh)
    assert [flap.eta for flap in picture.parts[0].flaps] == [(0.0, 0.25), (0.5, 1.0)]
    back = from_document(to_document(craft))
    assert back.ids == craft.ids and back.part("wing") == wing
    assert flap_range(back.part("wing", hs.Foil), back.part("wing", hs.Foil).flaps[0]) == (0.0, 0.25)


# Fix round 1 of Task 2: the source as a value, its kinds, its documents and its turn


def test_a_source_is_a_frozen_value_of_plain_values():
    one, two = MadeSource(SECTIONS), MadeSource(SECTIONS)
    assert one == two and hash(one) == hash(two) and one is not two
    assert MadeSource(SECTIONS, hinge=0.5) != one
    with pytest.raises(dataclasses.FrozenInstanceError):
        one.hinge = 0.5  # pyright: ignore[reportAttributeAccessIssue]
    assert pickle.loads(pickle.dumps(one)) == one and copy.deepcopy(one) == one
    assert json.loads(json.dumps(source_document(one))) == source_document(one)


def test_a_kind_class_with_no_kind_name_of_its_own_or_two_classes_of_one_kind_are_refused_at_read():
    # The walk of the subclasses covers the whole test session: each class made here is deleted
    # and freed at the end, and the kinds read well again.
    doc = to_document(hs.Foil("wing", source=MadeSource(SECTIONS)))

    def faults() -> list[str]:
        class Child(MadeSource):  # no kind name of its own: it takes "made_for_tests"
            pass

        found: list[str] = []
        try:
            from_document(doc)
        except hs.InvalidDefinition as error:
            found.append(error.message)
        try:
            source_document(Child(SECTIONS))
        except hs.InvalidDefinition as error:
            found.append(error.message)
        del Child
        gc.collect()

        class Twin(MadeSource, kind="made_twin_for_tests"):
            pass

        Twin.kind = "made_for_tests"
        try:
            from_document(doc)
        except hs.InvalidDefinition as error:
            found.append(error.message)
        del Twin
        return found

    found = faults()
    gc.collect()
    assert len(found) == 3, found
    assert re.search(r"class \S+Child has no kind name of its own and takes the kind name "
                     r"'made_for_tests' of the class made_source\.MadeSource", found[0])
    assert re.search(r"class \S+Child has no kind name of its own; give it one", found[1])
    assert re.search(r"classes made_source\.MadeSource and \S+Twin have one kind name "
                     r"'made_for_tests'", found[2])
    assert source_kinds()["made_for_tests"] is MadeSource
    assert from_document(doc) == from_document(doc)


def test_a_kind_class_that_does_not_compare_and_hash_by_value_is_refused():
    # The craft compares parts with == and a part hashes its source: a kind class with the
    # __eq__ of object, or with no hash, is refused at the read and at the write of a document.
    # Each class made here is deleted and freed at the end (the walk covers the whole session).
    def faults() -> list[str]:
        found: list[str] = []

        class Plain(ShapeSource, kind="made_plain_for_tests"):  # pyright: ignore[reportUnusedClass]
            pass

        try:
            source_kinds()
        except hs.InvalidDefinition as error:
            found.append(error.message)
        del Plain
        gc.collect()

        class Unhashable(MadeSource, kind="made_unhashable_for_tests"):
            __hash__ = None  # pyright: ignore[reportAssignmentType]

        try:
            source_document(Unhashable(SECTIONS))
        except hs.InvalidDefinition as error:
            found.append(error.message)
        try:
            source_kinds()
        except hs.InvalidDefinition as error:
            found.append(error.message)
        del Unhashable
        return found

    found = faults()
    gc.collect()
    assert len(found) == 3, found
    assert re.search(r"class \S+Plain does not compare and hash by value; make it a frozen "
                     r"dataclass", found[0])
    for message in found[1:]:
        assert re.search(r"class \S+Unhashable does not compare and hash by value", message)
    assert set(source_kinds()) >= {"made_for_tests", "foil_file"}
    assert "made_plain_for_tests" not in source_kinds()


def test_a_source_document_may_not_hold_a_key_of_the_document_layer(monkeypatch):
    assert set(DOCUMENT_KEYS) == set(vars(document_module)["_NOT_A_FIELD"])
    foil = hs.Foil("wing", source=MadeSource(SECTIONS))
    for key in DOCUMENT_KEYS:
        doc = to_document(foil)
        doc["source"][key] = "Foil"
        with pytest.raises(hs.InvalidDefinition, match=rf"source: the shape source has the key\(s\) {key}"):
            from_document(doc)
    monkeypatch.setattr(MadeSource, "values", lambda self: {"type": "Foil"})
    with pytest.raises(hs.InvalidDefinition, match="gives the value.s. type; .* are for the document"):
        to_document(foil)


def test_an_error_of_a_kind_while_it_reads_its_document_is_an_hs_error_with_the_path():
    doc = to_document(source_craft())
    del doc["parts"][0]["source"]["sections"]  # MadeSource.from_document: KeyError
    with pytest.raises(hs.InvalidDefinition, match=r"parts\[front_foil\]\.source: the shape source "
                       r"kind 'made_for_tests' cannot read its document: KeyError") as info:
        from_document(doc)
    assert info.value.data["path"] == "parts[front_foil].source"
    doc = to_document(source_craft())
    doc["parts"][0]["source"]["sections"][0]["chord_m"] = -1.0  # a check of a Section
    with pytest.raises(hs.InvalidDefinition, match=r"^parts\[front_foil\]\.source: .*chord_m"):
        from_document(doc)


def test_a_flap_document_with_eta_null_and_no_span_m_is_refused():
    doc = to_document(_flap(hinge=0.7))
    assert doc["eta"] == [0.0, 1.0]  # the one spelling of the whole span
    doc["eta"] = None
    with pytest.raises(hs.InvalidDefinition, match="eta: eta is null and the flap has no span_m"):
        from_document(doc)
    spans = to_document(_flap(span_m={"wing": (0.0, 0.2)}))
    assert spans["eta"] is None and from_document(spans) == _flap(span_m={"wing": (0.0, 0.2)})


def test_the_flap_rule_of_a_source_foil_whose_flaps_give_all_values_is_checked_when_it_is_made():
    source = MadeSource(SECTIONS)
    with pytest.raises(hs.InvalidDefinition, match="the flaps have hinge_x_over_c 0.6, 0.7"):
        hs.Foil("wing", source=source, flaps=(_flap("a", 0.6, eta=(0.0, 0.5)),
                                              _flap("b", 0.7, eta=(0.5, 1.0))))
    with pytest.raises(hs.InvalidDefinition, match=r"the flaps at eta \(0, 0.6\) and \(0.5, 1\) overlap"):
        hs.Foil("wing", source=source, flaps=(_flap("a", 0.6, eta=(0.0, 0.6)),
                                              _flap("b", 0.6, eta=(0.5, 1.0))))
    # A flap that asks the source: the rule waits for the first ask (the shape of the source).
    late = hs.Foil("wing", source=source, flaps=(_flap("a", 0.6, eta=(0.0, 0.5)),
                                                 _flap("b", eta=(0.5, 1.0))))
    with pytest.raises(hs.InvalidDefinition, match="the flaps have hinge_x_over_c 0.6, 0.75"):
        flap_hinge(late, late.flaps[0])


def test_the_flaps_of_a_source_foil_that_give_all_values_are_checked_when_it_is_made_beside_a_flap_that_asks():
    # The rule is checked at once on the flaps that give their hinge and their eta, also when
    # another flap asks the source (it waits for the first ask of that flap).
    source = MadeSource(SECTIONS)
    asks = _flap("c", eta=(0.8, 1.0))
    with pytest.raises(hs.InvalidDefinition, match="the flaps have hinge_x_over_c 0.6, 0.7"):
        hs.Foil("wing", source=source, flaps=(_flap("a", 0.6, eta=(0.0, 0.5)),
                                              _flap("b", 0.7, eta=(0.5, 0.8)), asks))
    with pytest.raises(hs.InvalidDefinition, match=r"the flaps at eta \(0, 0.6\) and \(0.5, 0.8\) overlap"):
        hs.Foil("wing", source=source, flaps=(_flap("a", 0.6, eta=(0.0, 0.6)),
                                              _flap("b", 0.6, eta=(0.5, 0.8)), asks))
    made = hs.Foil("wing", source=source, flaps=(_flap("a", 0.75, eta=(0.0, 0.5)),
                                                 _flap("b", 0.75, eta=(0.5, 0.8)), asks))
    assert [flap_hinge(made, f) for f in made.flaps] == [0.75, 0.75, 0.75]


def test_an_error_of_the_source_for_a_flap_names_the_foil_and_the_flap(monkeypatch):
    foil = hs.Foil("wing", source=MadeSource(SECTIONS, hinge="x"),  # pyright: ignore[reportArgumentType]
                   flaps=(_flap("a", eta=(0.0, 0.5)),))
    with pytest.raises(hs.InvalidDefinition, match=r"^foil 'wing', the flap 'a': hinge_x_over_c"):
        flap_hinge(foil, foil.flaps[0])

    def unknown(self, shape, span_m):
        raise hs.InvalidDefinition("the file has no element 'tip'", data={"element": "tip"})

    monkeypatch.setattr(MadeSource, "flap_range", unknown)
    foil = hs.Foil("wing", source=MadeSource(SECTIONS), flaps=(_flap("b", span_m={"tip": (0.0, 0.1)}),))
    with pytest.raises(hs.InvalidDefinition, match=r"^foil 'wing', the flap 'b': the file has no element 'tip'") as info:
        flap_range(foil, foil.flaps[0])
    assert info.value.data == {"element": "tip", "flap": "b"}


# The turn: one time only (M9), and the parts of a craft in other axes


def _file_craft(axes: hs.Axes, source: ShapeSource, name: str = "c") -> hs.Craft:
    body = hs.Body(70.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)))
    return hs.Craft(name, [hs.Foil("wing", source=source)], body=body, axes=axes)


def test_a_turned_source_is_marked_and_is_not_turned_a_second_time():
    axes = hs.Axes("+x", "-y", "-z")
    file_source = MadeSource(tuple(dataclasses.replace(s, le_m=(s.le_m[0], -s.le_m[1], -s.le_m[2]))
                                   for s in SECTIONS))
    craft = _file_craft(axes, file_source)
    turned = craft.part("wing", hs.Foil).source
    assert isinstance(turned, MadeSource) and is_turned(turned) and not is_turned(file_source)
    assert turned == MadeSource(SECTIONS)  # the mark is not in the value, nor in the ids
    assert hs.part_shape_id(craft.part("wing")) == hs.part_shape_id(hs.Foil("wing", source=MadeSource(SECTIONS)))
    with pytest.raises(hs.InvalidDefinition, match="is in body axes already"):
        turned.turned(axes)
    # A new part with the turned source, in a craft in other axes: refused as a turned part is.
    with pytest.raises(hs.InvalidDefinition, match=r"the shape source 'made_for_tests' \(made/wing.made\) "
                       r"of the foil 'wing' .*: already in body axes"):
        _file_craft(axes, turned, "again")
    assert _file_craft(hs.Axes.BODY, turned, "body").part("wing", hs.Foil).source is turned
    # A copy and `dataclasses.replace` keep the mark (it is in the site, as for a part, ruling
    # X2); a craft in other axes refuses a replaced turned source.
    assert is_turned(pickle.loads(pickle.dumps(turned))) and is_turned(copy.deepcopy(turned))
    replaced = dataclasses.replace(turned, hinge=0.5)
    assert is_turned(replaced) and turned.declared_at.endswith(", turned to body axes")
    with pytest.raises(hs.InvalidDefinition, match="already in body axes"):
        _file_craft(axes, replaced, "replaced")
    # The reader of a craft document in other axes marks each source: it is in body axes.
    back = from_document(to_document(craft))
    loaded = back.part("wing", hs.Foil).source
    assert back.ids == craft.ids and loaded is not None and is_turned(loaded)
    with pytest.raises(hs.InvalidDefinition, match="already in body axes"):
        _file_craft(axes, loaded, "loaded")


def test_craft_own_takes_the_part_with_a_source_as_the_file_writes_it():
    axes = hs.Axes("+x", "-y", "-z")
    file_source = MadeSource(tuple(dataclasses.replace(s, le_m=(s.le_m[0], -s.le_m[1], -s.le_m[2]))
                                   for s in SECTIONS))
    wing = hs.Foil("wing", source=file_source)
    body = hs.Body(70.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)))
    craft = hs.Craft("c", [wing], body=body, axes=axes)
    assert craft.own(wing) is craft.part("wing")
    assert craft.own(craft.part("wing")) is craft.part("wing")
    other = hs.Foil("wing", source=dataclasses.replace(file_source, hinge=0.5))
    with pytest.raises(hs.UnknownKeys, match="same name, other definition"):
        craft.own(other)


def test_a_part_with_a_source_goes_through_pickle_and_deepcopy():
    # The kept shape of a part goes with it: a TypedShape keeps its sections only
    # (`TypedShape.__getstate__`), and the copy computes each value again.
    for craft in (source_craft(), spanned_craft()):
        for part in craft.lifting_parts():
            _ = part.shape.stations  # the kept shape and its kept stations
            for copied in (pickle.loads(pickle.dumps(part)), copy.deepcopy(part)):
                assert copied == part and hash(copied) == hash(part)
                assert hs.part_shape_id(copied) == hs.part_shape_id(part)
                np.testing.assert_array_equal(copied.shape.stations, part.shape.stations)
        copied_craft = copy.deepcopy(craft)
        assert copied_craft.ids == craft.ids
        one, two = hs.mesh(craft, PLAN), hs.mesh(copied_craft, PLAN)
        for part, other in zip(craft.lifting_parts(), copied_craft.lifting_parts(), strict=True):
            np.testing.assert_array_equal(one.of(part).nodes, two.of(other).nodes)
    wing = spanned_craft().part("wing", hs.Foil)
    assert flap_range(pickle.loads(pickle.dumps(wing)), wing.flaps[0]) == (0.0, 0.25)


def test_a_missing_field_of_a_solve_id_is_an_error_but_a_sampling_setting_at_its_default(monkeypatch):
    base = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert base.mesh_id  # the three sampling settings are at their default: not in the document
    monkeypatch.setattr(solve_module, "_MESH_FIELDS", (*vars(solve_module)["_MESH_FIELDS"], "no_such"))
    with pytest.raises(KeyError, match="no_such"):
        _ = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)).mesh_id


# A declared tolerance at the joints of a `.foil` part (rule 2 of the POC craft design, 6.2)


def _jump_wing(joint_gap_m: float = JOINT_M, joint_angle_deg: float = 0.0) -> hs.Foil:
    return hs.FoilFile(DATA / "chord_jump.foil", at_m=(0.3, -0.1, 0.25)).foil(
        "wing", ("Inner", "Outer"), joint_gap_m=joint_gap_m, joint_angle_deg=joint_angle_deg)


def _foil_source(part: hs.Foil) -> FoilSource:
    source = part.source
    assert isinstance(source, FoilSource)
    return source


def test_a_source_with_tolerances_goes_through_the_document():
    source = _foil_source(_jump_wing(joint_gap_m=0.03, joint_angle_deg=0.05))
    doc = source_document(source)
    assert doc["joint_gap_m"] == 0.03 and doc["joint_angle_deg"] == 0.05
    back = source_of_document(json.loads(json.dumps(doc)), "parts[0].source")
    assert back == source and hash(back) == hash(source)
    # A value at its default is not in the document: the other key only.
    only = source_document(_foil_source(_jump_wing(joint_gap_m=0.03)))
    assert set(only) == {"kind", "path", "sha256", "elements", "at_m", "incidence_deg",
                         "joint_gap_m"}
    plain = _foil_source(_jump_wing())
    assert source_of_document(source_document(plain), "x") == plain


def test_a_tolerance_changes_the_shape_id_and_the_default_does_not():
    plain = _jump_wing()
    assert hs.part_shape_id(_jump_wing(joint_gap_m=JOINT_M, joint_angle_deg=0.0)) == (
        hs.part_shape_id(plain))
    assert hs.part_shape_id(_jump_wing(joint_gap_m=0.03)) != hs.part_shape_id(plain)
    assert hs.part_shape_id(_jump_wing(joint_angle_deg=0.05)) != hs.part_shape_id(plain)
    assert hs.part_shape_id(_jump_wing(joint_gap_m=0.03)) != hs.part_shape_id(
        _jump_wing(joint_gap_m=0.04))
