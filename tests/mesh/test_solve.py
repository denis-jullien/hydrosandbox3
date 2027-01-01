"""`hs.Solve`: the solve settings of a craft (design 6.8; stage 2 of the craft in Python, Task 3).

One object holds the mesh settings (the time step, the speeds, the counts of each lifting part),
the flow settings, the viscous settings and the engine. It gives three ids (design 6.6; ruling
T11). The defaults are those of `MeshPlan`, `PartPlan`, `Config`, `Lattice` and `Viscous` of
before (inventory A.2): none changes. The tests of the time step against the chordwise panel
(`walree1999` §5.2) and of the counts of a part are those of the mesh plan of before.
"""

import copy
import dataclasses
import json
import math
import pickle
import sys
from typing import Any, cast

import numpy as np
import pytest
from table_fixture import make_table

import hydrosandbox as hs
from hydrosandbox.errors import DuplicateName, InvalidDefinition, UnknownKeys
from hydrosandbox.mesh.solve import (
    _KEPT_IDS,
    LEAST_STRIPS,
    STRUT_LEAST_STRIPS,
    TIP_INSET,
    WAKE_CORE,
)

V = hs.reference_boat()
P = V
SOLVE = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
AF = hs.Airfoil.naca4("0012")


def _solve(**fields: Any) -> hs.Solve:
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), **fields)


def _site_below(lines: int = 1) -> str:
    """`path:line` of the line `lines` below the line of this call: the site that a call on that
    line gives (`caller_site`)."""
    frame = sys._getframe(1)
    return f"{frame.f_code.co_filename}:{frame.f_lineno + lines}"


def _other_table():
    table = make_table()
    cd = table.cd.copy()
    cd[0, 0, 0, 0] += 1e-3
    return dataclasses.replace(table, cd=cd)


# The defaults (inventory A.2: no default changes).

def test_each_default_is_that_of_the_objects_of_before():
    assert (SOLVE.parts, SOLVE.step_ratio_limits) == (None, (0.5, 2.0))       # MeshPlan
    assert (SOLVE.te_fraction, SOLVE.wake_length_m, SOLVE.wake_core, SOLVE.free_wake_m) == (
        0.2, None, WAKE_CORE, 0.0)                                             # Lattice
    assert WAKE_CORE == 1.0
    assert SOLVE.density_kgm3 == 1025.0                                        # Config
    assert (SOLVE.tables, SOLVE.transition, SOLVE.viscosity_m2s) == (None, "tripped", 1.189e-6)
    assert SOLVE.engine == "warp"                                              # hs.build
    part = hs.PartMesh(chordwise=4)                                            # PartPlan
    assert (part.max_ring_aspect, part.tip_inset, part.least_strips) == (4.0, 0.25, 16)
    assert (TIP_INSET, LEAST_STRIPS, STRUT_LEAST_STRIPS) == (0.25, 16, 8)
    assert "device" not in {field.name for field in dataclasses.fields(hs.Solve)}


def test_the_first_three_fields_are_positional_and_the_others_by_keyword():
    assert hs.Solve(0.005, 6.0, (4.0, 10.0)) == SOLVE
    with pytest.raises(TypeError):
        hs.Solve(0.005, 6.0, (4.0, 10.0), None)  # type: ignore[misc]


# The counts of a part: the rule of `MeshPlan.for_vessel` of before, or the given counts.

def test_the_rule_ties_the_chordwise_count_to_the_time_step():
    assert SOLVE.part(V, "front_foil").chordwise == 4    # mean chord 0.12 m over 0.03 m per step
    assert SOLVE.part(V, "front_strut").chordwise == 3   # 0.10 / 0.03
    assert SOLVE.part(V, "elevator").chordwise == 3 and SOLVE.part(V, "rudder").chordwise == 3
    for part in V.lifting_parts():
        counts = SOLVE.part(V, part.name)
        expected = 16 if isinstance(part, hs.Foil) else 8   # design 19.17, rule B
        assert (counts.max_ring_aspect, counts.tip_inset, counts.least_strips) == (
            4.0, 0.25, expected), part.name
        assert type(counts.chordwise) is int and type(counts.least_strips) is int
        assert type(counts.max_ring_aspect) is float and type(counts.tip_inset) is float


def test_the_chordwise_count_of_the_rule_stays_in_2_to_12():
    fine = hs.Solve(dt_s=0.0001, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    coarse = hs.Solve(dt_s=0.1, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    assert {fine.part(V, p.name).chordwise for p in V.lifting_parts()} == {12}
    assert {coarse.part(V, p.name).chordwise for p in V.lifting_parts()} == {2}


def test_a_given_part_mesh_is_the_counts_of_its_part():
    given = hs.PartMesh(chordwise=6, max_ring_aspect=2.0, tip_inset=0.0, least_strips=4)
    solve = _solve(parts={"elevator": given})
    assert solve.part(V, "elevator") is given
    assert solve.part(V, "front_foil") == SOLVE.part(V, "front_foil")
    assert dict(solve.parts or {}) == {"elevator": given}
    with pytest.raises(TypeError):
        cast(Any, solve.parts)["rudder"] = given                            # read-only
    assert _solve(parts={}).parts is None


def test_with_part_changes_only_the_given_counts_and_keeps_the_rule_for_the_others():
    changed = SOLVE.with_part("rudder", tip_inset=0.0)                     # a strut: 8 strips
    assert changed.part(V, "rudder") == hs.PartMesh(chordwise=3, tip_inset=0.0, least_strips=8)
    assert SOLVE.part(V, "rudder") == hs.PartMesh(chordwise=3, least_strips=8)
    assert changed.parts is None  # `parts` holds `PartMesh` records only (review I4)
    again = changed.with_part("rudder", chordwise=5)
    assert again.part(V, "rudder") == hs.PartMesh(chordwise=5, tip_inset=0.0, least_strips=8)
    for part in ("front_foil", "front_strut", "elevator"):
        assert again.part(V, part) == SOLVE.part(V, part)
    given = _solve(parts={"elevator": hs.PartMesh(chordwise=4, least_strips=8)})
    assert given.with_part("elevator", tip_inset=0.1).part(V, "elevator") == hs.PartMesh(
        chordwise=4, tip_inset=0.1, least_strips=8)
    assert changed.dt_s == SOLVE.dt_s and changed.speed_range_ms == SOLVE.speed_range_ms


def test_with_part_needs_a_count_and_names_the_line_of_its_call():
    site = _site_below(2)
    with pytest.raises(InvalidDefinition, match="gives no count") as caught:
        SOLVE.with_part("rudder")
    assert caught.value.data["site"] == site
    site = _site_below(2)
    with pytest.raises(InvalidDefinition, match="least_strips") as caught:
        SOLVE.with_part("rudder", least_strips=0)
    assert caught.value.data["site"] == site
    site = _site_below()
    changed = SOLVE.with_part("rudder", chordwise=4)
    assert changed.declared_at == site and SOLVE.declared_at != site


def test_with_changes_the_given_fields_and_its_errors_name_the_line_of_its_call():
    site = _site_below()
    changed = SOLVE.with_(wake_core=0.5, engine="reference")
    assert changed.declared_at == site
    assert (changed.wake_core, changed.engine) == (0.5, "reference")
    assert changed == _solve(wake_core=0.5, engine="reference")
    assert (SOLVE.wake_core, SOLVE.engine) == (WAKE_CORE, "warp")                # not changed
    for bad in ({"wake_core": -1.0}, {"te_fraction": 0.5}, {"engine": "numpy"},
                {"transition": "laminar"}, {"tables": ("not a table",)}, {"dt_s": -0.005}):
        site = _site_below(2)
        with pytest.raises(InvalidDefinition) as caught:
            SOLVE.with_(**bad)
        assert caught.value.data["site"] == site, bad
        assert site in str(caught.value), bad
    site = _site_below(2)
    with pytest.raises(UnknownKeys, match="wake_cor; did you mean wake_core") as unknown:
        SOLVE.with_(wake_cor=0.5)
    assert unknown.value.data["site"] == site
    with pytest.raises(UnknownKeys, match="declared_at"):
        SOLVE.with_(declared_at="elsewhere")


def test_part_refuses_an_object_that_is_not_a_craft_or_a_name_that_is_not_a_text():
    with pytest.raises(InvalidDefinition, match="craft.*test_solve.py") as caught:
        SOLVE.part(cast(Any, "reference boat"), "rudder")
    assert caught.value.data["field"] == "craft"
    with pytest.raises(InvalidDefinition, match="part name.*test_solve.py") as caught:
        SOLVE.part(V, cast(Any, P.part("rudder", hs.Strut)))
    assert caught.value.data["field"] == "name"


def test_part_names_the_nearest_lifting_part_and_the_mesh_refuses_an_unknown_name():
    with pytest.raises(UnknownKeys, match=r"front_foyl; did you mean front_foil\?") as caught:
        SOLVE.part(V, "front_foyl")
    assert caught.value.data["nearest"] == "front_foil"
    assert "test_solve.py" in str(caught.value)                  # the solve was made in this file
    with pytest.raises(UnknownKeys, match="prop"):
        SOLVE.part(V, "prop")                                    # not a lifting part
    stranger = SOLVE.with_part("front_foyl", chordwise=6)
    with pytest.raises(UnknownKeys, match="front_foyl; did you mean front_foil"):
        hs.mesh(V, stranger)


# The three ids (design 6.6; ruling T11).

def test_each_setting_changes_the_ids_of_its_layers_only():
    base = (SOLVE.mesh_id, SOLVE.flow_id, SOLVE.viscous_id)
    assert len(set(base)) == 3 and all(len(i) == 16 for i in base)
    tables = (make_table(),)

    def changed(solve: hs.Solve) -> tuple[bool, bool, bool]:
        return (solve.mesh_id != base[0], solve.flow_id != base[1], solve.viscous_id != base[2])

    assert changed(_solve(wake_core=0.5)) == (False, True, False)
    assert changed(_solve(transition="free")) == (False, False, True)
    assert changed(SOLVE.with_part("front_foil", chordwise=6)) == (True, False, False)
    assert changed(hs.Solve(dt_s=0.004, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))) == (
        True, True, False)
    assert changed(hs.Solve(dt_s=0.005, reference_speed_ms=5.0, speed_range_ms=(4.0, 10.0))) == (
        True, True, False)
    assert changed(hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(3.0, 10.0))) == (
        True, True, False)
    assert changed(_solve(step_ratio_limits=(0.4, 2.0))) == (True, False, False)
    for flow in ({"te_fraction": 0.25}, {"wake_length_m": 3.0}, {"free_wake_m": None},
                 {"density_kgm3": 1000.0}, {"engine": "reference"}):
        assert changed(_solve(**flow)) == (False, True, False), flow
    for viscous in ({"tables": tables}, {"viscosity_m2s": 1.3e-6}):
        assert changed(_solve(**viscous)) == (False, False, True), viscous
    assert _solve(tables=(_other_table(),)).viscous_id != _solve(tables=tables).viscous_id
    assert _solve(tables=(make_table(),)).viscous_id == _solve(tables=tables).viscous_id


def test_the_rule_and_the_same_counts_given_by_hand_are_two_mesh_ids_and_one_mesh():
    # The mesh id holds the settings, not the counts that the rule gives: a mesh of each has
    # the same lattices.
    by_hand = _solve(parts={p.name: SOLVE.part(V, p.name) for p in V.lifting_parts()})
    assert by_hand.mesh_id != SOLVE.mesh_id
    a, b = hs.mesh(V, SOLVE), hs.mesh(V, by_hand)
    for part in V.lifting_parts():
        assert np.array_equal(a.of(part).nodes, b.of(part).nodes), part.name
    assert dict(a.part_meshes) == dict(b.part_meshes)
    # The order of the craft (the baseline reads it), not the order of the names of `parts`.
    order = ("front_foil", "front_strut", "elevator", "rudder")
    assert tuple(a.part_meshes) == order and tuple(b.part_meshes) == order
    with pytest.raises(TypeError):
        cast(Any, a.part_meshes)["rudder"] = hs.PartMesh(chordwise=2)          # read-only
    assert a.made_by["mesh"] == SOLVE.mesh_id and b.made_by["mesh"] == by_hand.mesh_id


def test_the_mesh_id_does_not_depend_on_the_order_of_the_given_parts():
    a = hs.PartMesh(chordwise=4)
    b = hs.PartMesh(chordwise=3, least_strips=8)
    first = _solve(parts={"rudder": b, "elevator": a})
    second = _solve(parts={"elevator": a, "rudder": b})
    assert first.mesh_id == second.mesh_id and first == second
    assert tuple(first.parts or ()) == ("elevator", "rudder")               # by part name
    by_part = SOLVE.with_part("rudder", chordwise=4).with_part("elevator", chordwise=5)
    other_order = SOLVE.with_part("elevator", chordwise=5).with_part("rudder", chordwise=4)
    assert by_part.mesh_id == other_order.mesh_id


def test_the_flow_id_and_the_viscous_id_of_one_solve():
    # A change of these literals is a change of the canonical text of the ids (a new field that
    # is not left out at its default, another `layer` key, another field order): each saved id
    # of a flow or of a viscous record then changes. Make them again only for such a change.
    # "none" and `wake_merge` 0: the literals are of before the defaults "wave" and 0.2.
    solve = _solve(wake_core=0.5, density_kgm3=1000.0, engine="reference", transition="free",
                   viscosity_m2s=1.3e-6, free_surface="none", wake_merge=0.0)
    assert (solve.flow_id, solve.viscous_id) == ("5fe61f73d625f4d2", "8ad65ea0fa5c7485")


def test_a_solve_with_given_parts_goes_through_pickle_and_deepcopy():
    solve = _solve(parts={"elevator": hs.PartMesh(chordwise=5)}, wake_core=0.5).with_part(
        "rudder", tip_inset=0.0)
    for back in (pickle.loads(pickle.dumps(solve)), copy.deepcopy(solve), copy.copy(solve)):
        assert back == solve
        assert (back.mesh_id, back.flow_id, back.viscous_id) == (
            solve.mesh_id, solve.flow_id, solve.viscous_id)
        assert back.declared_at == solve.declared_at
        assert back.part(V, "rudder") == solve.part(V, "rudder")
        assert set(back.parts or {}) == {"elevator"}
        with pytest.raises(TypeError):
            cast(Any, back.parts)["rudder"] = hs.PartMesh(chordwise=2)       # read-only
    assert pickle.loads(pickle.dumps(SOLVE)) == SOLVE


def test_parts_holds_part_meshes_only_and_the_counts_of_with_part_stay_in_each_copy():
    # Review I4 of the final review: `parts` is typed `Mapping[str, PartMesh]`, so a reader of
    # `solve.parts[name].least_strips` never gets None. The counts of `with_part` for a part with
    # no `PartMesh` are in a private field: `part`, the document and the mesh id read them.
    given = hs.PartMesh(chordwise=5)
    solve = _solve(parts={"elevator": given}).with_part("rudder", tip_inset=0.0).with_part(
        "front_strut", chordwise=3)
    assert dict(solve.parts or {}) == {"elevator": given}
    assert all(isinstance(mesh, hs.PartMesh) for mesh in (solve.parts or {}).values())
    assert solve.part(V, "rudder") == hs.PartMesh(chordwise=3, tip_inset=0.0, least_strips=8)
    assert [name for name, _ in hs.to_document(solve)["parts"]] == [
        "elevator", "front_strut", "rudder"]
    other = solve.with_(engine="reference")
    assert other.part(V, "rudder") == solve.part(V, "rudder")
    assert other.part(V, "front_strut") == solve.part(V, "front_strut")
    assert hs.to_document(other)["parts"] == hs.to_document(solve)["parts"]
    assert other.mesh_id == solve.mesh_id and other.flow_id != solve.flow_id
    assert other != solve.with_(parts={"elevator": given})       # the counts of with_part go
    assert solve.with_(parts={"elevator": given}).part(V, "rudder") == SOLVE.part(V, "rudder")
    with pytest.raises(UnknownKeys, match="no lifting part rudderr"):
        hs.mesh(V, _solve().with_part("rudderr", chordwise=3))


def test_the_text_of_a_solve_gives_the_step_the_speeds_the_changed_settings_and_the_parts():
    # Review M5 of the final review of the gate: the text of the mesh settings of before
    # (`MeshPlan.__str__`) has a successor.
    assert str(SOLVE).splitlines() == [
        "solve: dt_s 0.005 s, reference speed 6 m/s, speed range 4 to 10 m/s, engine warp",
        "  part counts: the rule of Solve.part for each lifting part"]
    solve = _solve(parts={"elevator": hs.PartMesh(chordwise=5)}, wake_core=0.5,
                   free_wake_m=math.inf, engine="reference", transition="free",
                   tables=(make_table(),)).with_part("rudder", tip_inset=0.0)
    assert str(solve).splitlines() == [
        "solve: dt_s 0.005 s, reference speed 6 m/s, speed range 4 to 10 m/s, engine reference",
        "  wake_core: 0.5",
        "  free_wake_m: inf",
        "  transition: free",
        f"  tables: 1 ({make_table().name})",
        "  lift: coupled, 2 passes",
        "  part elevator: chordwise 5, max_ring_aspect 4, tip_inset 0.25, least_strips 16",
        "  part rudder: tip_inset 0 (the others from the rule)"]


def test_a_copy_made_after_the_ids_were_read_holds_no_id():
    # The solve keeps its three ids and the wave table key (that the flow id reads with "wave")
    # after their first ask. A pickle and a copy do not hold them: the code that loads a pickle
    # makes them again with its own rules and its own table.
    solve = _solve(parts={"elevator": hs.PartMesh(chordwise=5)}, wake_core=0.5).with_part(
        "rudder", tip_inset=0.0)
    ids = (solve.mesh_id, solve.flow_id, solve.viscous_id, solve.wave_table_key)
    assert set(_KEPT_IDS) <= set(vars(solve))
    for back in (pickle.loads(pickle.dumps(solve)), copy.deepcopy(solve), copy.copy(solve)):
        assert not set(_KEPT_IDS) & set(vars(back))
        assert (back.mesh_id, back.flow_id, back.viscous_id, back.wave_table_key) == ids


def test_equal_solves_have_one_hash():
    assert hash(_solve()) == hash(SOLVE) and _solve() == SOLVE
    assert len({_solve(), SOLVE, _solve(wake_core=0.5)}) == 2


# The checks (the sites name the line that made the solve or the part mesh).

def test_part_meshes_refuse_bad_values_and_name_this_file():
    for bad in ({"chordwise": 0}, {"chordwise": 2.5}, {"chordwise": True},
                {"chordwise": 4, "max_ring_aspect": 0.0}):
        with pytest.raises(InvalidDefinition, match="test_solve.py"):
            hs.PartMesh(**bad)  # type: ignore[arg-type]
    for bad in (-0.1, 1.0, True, float("nan")):
        with pytest.raises(InvalidDefinition, match="tip_inset.*test_solve.py") as caught:
            hs.PartMesh(chordwise=4, tip_inset=bad)
        assert caught.value.data["field"] == "tip_inset"
    for bad in (True, 0, -1, 2.5, "8"):
        with pytest.raises(InvalidDefinition, match="least_strips.*test_solve.py") as caught:
            hs.PartMesh(chordwise=4, least_strips=bad)  # type: ignore[arg-type]
        assert caught.value.data["field"] == "least_strips"
    numpy_count = hs.PartMesh(chordwise=4, least_strips=np.int64(8)).least_strips  # pyright: ignore[reportArgumentType]
    assert numpy_count == 8 and type(numpy_count) is int
    with pytest.raises(InvalidDefinition, match="least_strips"):
        SOLVE.with_part("rudder", least_strips=0)


def test_the_solve_refuses_bad_values_and_names_this_file():
    for dt_s in (0.0, -0.005):
        with pytest.raises(InvalidDefinition, match="dt_s.*test_solve.py"):
            hs.Solve(dt_s=dt_s, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
    with pytest.raises(InvalidDefinition, match="speed_range_ms.*low < high"):
        hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(10.0, 4.0))
    with pytest.raises(InvalidDefinition, match="katz1991"):
        _solve(te_fraction=0.5)
    with pytest.raises(InvalidDefinition, match="wake_length_m"):
        _solve(wake_length_m=0.0)
    with pytest.raises(InvalidDefinition, match="density_kgm3"):
        _solve(density_kgm3=-1.0)
    with pytest.raises(InvalidDefinition, match="give a PartMesh"):
        _solve(parts={"rudder": 3})
    with pytest.raises(InvalidDefinition, match="'numpy'") as caught:
        _solve(engine="numpy")
    assert caught.value.data["field"] == "engine"


def test_a_part_named_two_times_raises_duplicate_name():
    # As `MeshPlan` before Task 3 (DuplicateName, with the names and the site).
    pairs = (("front_foil", hs.PartMesh(chordwise=4)),) * 2
    site = _site_below(2)
    with pytest.raises(DuplicateName, match="two part meshes for the part 'front_foil'") as caught:
        hs.Solve(0.005, 6.0, (4.0, 10.0), parts=cast(Any, pairs))
    assert caught.value.data["names"] == ["front_foil"] and caught.value.data["site"] == site
    doc = hs.to_document(_solve(parts={"front_foil": hs.PartMesh(chordwise=4)}))
    doc["parts"] = doc["parts"] * 2                               # a solve.json edited by hand
    with pytest.raises(DuplicateName, match="two part meshes for the part 'front_foil'"):
        hs.from_document(json.loads(json.dumps(doc)))


def test_the_solve_refuses_a_wrong_setting_and_two_tables_of_one_section():
    table = make_table()
    for setting in ("laminar", "", None, 1):
        with pytest.raises(hs.InvalidDefinition, match="transition"):
            _solve(tables=(table,), transition=cast(Any, setting))
    for nu in (0.0, -1e-6, float("nan"), True, "x"):
        with pytest.raises(hs.InvalidDefinition, match="viscosity_m2s"):
            _solve(tables=(table,), viscosity_m2s=cast(Any, nu))
    with pytest.raises(hs.InvalidDefinition, match="one section and one hinge"):
        _solve(tables=(table, _other_table()))
    with pytest.raises(hs.InvalidDefinition, match="tables"):
        _solve(tables=cast(Any, ("not a table",)))
    # one section with two hinges is allowed
    plain = dataclasses.replace(make_table(hinge=None), section=table.section)
    assert len(_solve(tables=(table, plain)).tables or ()) == 2
    assert _solve(tables=[table]).tables == (table,)


# The document.

def test_the_document_of_a_solve_with_tables_has_the_digests_and_is_not_read_back():
    table = make_table()
    doc = hs.to_document(_solve(tables=(table,)))
    assert doc["transition"] == "tripped" and doc["viscosity_m2s"] == 1.189e-6
    assert doc["tables"] == [
        {
            "section": table.section,
            "name": table.name,
            "hinge_x_over_c": 0.7,
            "tool": "formula",
            "n_crit": 9.0,
            "trip_x_over_c": 0.05,
            "digest": table.digest,
        }
    ]
    assert hs.to_document(table) == doc["tables"][0]
    assert len(json.dumps(doc)) < 3000
    with pytest.raises(hs.InvalidDefinition) as error:
        hs.from_document(doc)
    text = str(error.value)
    assert "digests" in text and "read_section_tables" in text and "hs.Solve" in text


def test_a_solve_goes_through_a_document():
    solve = _solve(parts={"elevator": hs.PartMesh(chordwise=5)}, wake_core=0.5,
                   free_wake_m=math.inf, engine="reference").with_part("rudder", tip_inset=0.0)
    doc = json.loads(json.dumps(hs.to_document(solve), allow_nan=False))
    back = hs.from_document(doc)
    assert back == solve and hs.to_document(back) == doc
    assert (back.mesh_id, back.flow_id, back.viscous_id) == (
        solve.mesh_id, solve.flow_id, solve.viscous_id)
    assert doc["parts"][1] == ["rudder", {"type": "PartChange", "chordwise": None,
                                          "max_ring_aspect": None, "tip_inset": 0.0,
                                          "least_strips": None,
                                          "declared_at": doc["parts"][1][1]["declared_at"]}]


def test_a_document_of_before_keeps_its_strut_values():
    by_hand = _solve(parts={p.name: SOLVE.part(V, p.name) for p in V.lifting_parts()})
    doc = hs.to_document(by_hand)
    for name, counts in doc["parts"]:
        if name in ("front_strut", "rudder"):                    # the strut values of before
            counts["tip_inset"], counts["least_strips"] = 0.0, 1
    loaded = hs.from_document(json.loads(json.dumps(doc)))
    for strut in ("front_strut", "rudder"):
        assert loaded.part(V, strut).tip_inset == 0.0 and loaded.part(V, strut).least_strips == 1
    assert loaded.part(V, "front_foil") == SOLVE.part(V, "front_foil")
    mesh = hs.mesh(V, loaded)
    for strut, strips in ((P.part("front_strut", hs.Strut), 4), (P.part("rudder", hs.Strut), 5)):   # the counts of max_ring_aspect only
        eta = mesh.of(strut).eta
        assert eta[0] == 0.0 and eta[-1] == 1.0 and eta.size == strips + 1, strut.name
        assert np.allclose(np.diff(eta), 1.0 / strips, rtol=0.0, atol=1e-12), strut.name


def test_mean_chord_is_the_mean_over_the_span_length():
    foil = hs.Foil("f", sections=(hs.Section((0.0, -0.1, 0.4), 0.10, AF),
                                  hs.Section((0.0, 0.0, 0.4), 0.20, AF),
                                  hs.Section((0.0, 0.3, 0.4), 0.20, AF)))
    assert np.isclose(foil.shape.mean_chord_m, (0.1 * 0.15 + 0.3 * 0.20) / 0.4)
    assert np.isclose(P.part("front_foil", hs.Foil).shape.mean_chord_m, 0.12)


def test_the_tip_cosine_field_is_gone():
    with pytest.raises(TypeError, match="tip_cosine"):
        hs.PartMesh(chordwise=4, tip_cosine=False)  # type: ignore[call-arg]


# The lift settings (lift-corrections design 6.5, 7).

KNOWN_ID_OF_TODAY = "27aebdfc665980d3"
"""`SOLVE.viscous_id` of the commit before the lift fields (7462494)."""


def test_viscous_id_with_no_tables_does_not_change():
    assert SOLVE.viscous_id == KNOWN_ID_OF_TODAY
    # With no tables no lift field is in the id, whatever its value.
    assert _solve(lift="lattice").viscous_id == KNOWN_ID_OF_TODAY
    assert _solve(lift="coupled", lift_passes=5).viscous_id == KNOWN_ID_OF_TODAY


def test_lift_fields_change_the_id_with_tables():
    tables = (make_table(),)
    ids = {_solve(tables=tables, lift=m).viscous_id for m in ("lattice", "factors", "coupled")}
    assert len(ids) == 3
    assert _solve(tables=tables, lift="coupled", lift_passes=3).viscous_id != _solve(
        tables=tables, lift="coupled").viscous_id
    assert _solve(tables=tables).viscous_id != "67eb499e3419bd55"  # the id before the fields


def test_the_lift_defaults_and_the_flow_and_mesh_ids_do_not_move():
    assert (SOLVE.lift, SOLVE.lift_passes) == ("coupled", 2)
    assert _solve(lift="coupled", lift_passes=4).flow_id == SOLVE.flow_id
    assert _solve(lift="coupled", lift_passes=4).mesh_id == SOLVE.mesh_id


def test_lift_passes_of_zero_is_refused():
    for passes in (0, -1, 1.5, True):
        with pytest.raises(InvalidDefinition, match="lift_passes") as caught:
            _solve(lift_passes=passes)
        assert caught.value.data["field"] == "lift_passes"
    with pytest.raises(InvalidDefinition, match="'numpy'|lift") as caught:
        _solve(lift="numpy")
    assert caught.value.data["field"] == "lift"


def test_the_text_of_a_solve_gives_the_lift_only_with_tables():
    assert "  lift:" not in str(_solve(lift="coupled"))
    assert "  lift: coupled, 2 passes" in str(_solve(tables=(make_table(),))).splitlines()
    assert "  lift: factors" in str(
        _solve(tables=(make_table(),), lift="factors")).splitlines()
    assert "  lift: coupled, 1 pass" in str(
        _solve(tables=(make_table(),), lift="coupled", lift_passes=1)).splitlines()
    assert "  lift: lattice" in str(_solve(tables=(make_table(),), lift="lattice")).splitlines()


def test_a_document_with_no_lift_field_keeps_the_lift_of_before():
    """A saved solve of before the default `"coupled"` has no lift field: it reads as
    `"factors"`, and a solve with `"factors"` writes no field."""
    old = _solve(lift="factors")
    doc = hs.to_document(old)
    assert "lift" not in doc and "lift_passes" not in doc
    assert hs.from_document(doc) == old
    doc = hs.to_document(SOLVE)
    assert doc["lift"] == "coupled" and "lift_passes" not in doc
    assert hs.from_document(doc) == SOLVE
    doc = hs.to_document(_solve(lift="coupled", lift_passes=3))
    assert (doc["lift"], doc["lift_passes"]) == ("coupled", 3)


# The default free surface (free-surface design D1; carry C4 of the stage 5 plan).

NONE_FLOW_ID = "eb3e7b2ff1b7df8e"
"""The flow id of `_solve()` at commit 725c3bf, when the default of `free_surface` was "none"."""


def test_the_far_wake_is_merged_by_default_and_a_document_of_before_reads_each_row():
    assert SOLVE.wake_merge == 0.2 and hs.to_document(SOLVE)["wake_merge"] == 0.2
    full = _solve(wake_merge=0)
    doc = hs.to_document(full)
    assert "wake_merge" not in doc
    back = hs.from_document(json.loads(json.dumps(doc)))
    assert back == full and back.wake_merge == 0.0 and back.flow_id == full.flow_id
    assert full.flow_id != SOLVE.flow_id and full.mesh_id == SOLVE.mesh_id


@pytest.mark.parametrize("value", [-0.1, 1.5, float("nan"), "0.2", None])
def test_a_wake_merge_that_is_not_a_share_is_refused(value):
    with pytest.raises(hs.InvalidDefinition) as info:
        _solve(wake_merge=value)
    assert info.value.data["field"] == "wake_merge"


def test_the_default_free_surface_is_wave_and_its_document_says_so():
    assert SOLVE.free_surface == "wave"
    doc = hs.to_document(SOLVE)
    assert doc["free_surface"] == "wave"
    back = hs.from_document(json.loads(json.dumps(doc)))
    assert back == SOLVE and back.flow_id == SOLVE.flow_id
    assert SOLVE.flow_id != _solve(free_surface="none").flow_id
    assert hs.to_document(_solve(free_surface="image"))["free_surface"] == "image"


def test_a_solve_document_of_before_reads_as_no_free_surface_and_keeps_its_ids():
    # A document with no `free_surface` field is a document of before stage 5: it means
    # unbounded water ("none", `_ABSENT` of `hydrosandbox.project.document`), not the default.
    # So a saved result of before keeps its flow id, and a solve with "none" writes no field.
    unbounded = _solve(free_surface="none", wake_merge=0.0)
    doc = hs.to_document(unbounded)
    assert "free_surface" not in doc
    back = hs.from_document(json.loads(json.dumps(doc)))
    assert back.free_surface == "none" and back == unbounded
    assert (back.flow_id, unbounded.flow_id) == (NONE_FLOW_ID, NONE_FLOW_ID)
    assert (back.mesh_id, back.viscous_id) == (SOLVE.mesh_id, SOLVE.viscous_id)
