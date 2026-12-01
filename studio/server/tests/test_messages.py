"""The messages of the picture: plain functions from the results of the core to documents."""

import json
from pathlib import Path

import numpy as np
import pytest
from hydrosandbox_studio.craft import (
    MARK_OF_STATE,
    WAITING_GATE,
    checks,
    names_of,
    places,
    things,
)
from hydrosandbox_studio.jobs import Outcome, final_craft
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.picture import text_names
from hydrosandbox_studio.scene import frames_of, part_message, scene_message
from hydrosandbox_studio.tree import (
    DISPLAY_NOTE,
    GROUPS,
    PLAN_NOTE,
    SECTIONS,
    error_groups,
    find,
    reference_marks,
    tree,
    with_checks,
    with_references,
)

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
CAT_MASS = ROOT / "tests" / "craft" / "data" / "guide" / "cat_mass.yaml"
MISTAKE_KEY = ROOT / "tests" / "craft" / "data" / "guide" / "mistake_key.yaml"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
TWIN = ROOT / "tests" / "craft" / "data" / "twin" / "twin.yaml"
SMALLEST = ROOT / "tests" / "craft" / "data" / "guide" / "smallest.yaml"


class Loaded:
    """A craft loaded with `costly="kept"` and an empty store, its mesh report and its scene."""

    def __init__(self, top: Path, kept: Path) -> None:
        self.craft = hs.craft.load(top, store=hs.store.Store(kept), costly="kept")
        self.text = self.craft.text
        vessel = self.craft.vessel
        plan = hs.export.display_plan(vessel) if self.craft.plan is None else self.craft.plan
        mesh = hs.mesh_unchecked(vessel, plan, import_report=self.craft.import_report)
        self.report = mesh.report
        self.scene = hs.export.scene(vessel, mesh, plan_is_display=self.craft.plan is None)


@pytest.fixture(scope="module")
def cat(tmp_path_factory):
    return Loaded(CAT, tmp_path_factory.mktemp("kept"))


@pytest.fixture(scope="module")
def cat_mass(tmp_path_factory):
    return Loaded(CAT_MASS, tmp_path_factory.mktemp("kept"))


@pytest.fixture(scope="module")
def minipoc(tmp_path_factory):
    return Loaded(MINIPOC, tmp_path_factory.mktemp("kept"))


@pytest.fixture(scope="module")
def twin(tmp_path_factory):
    return Loaded(TWIN, tmp_path_factory.mktemp("kept"))


def at(nodes, id):
    """The node `id` of the tree `nodes` (it must be there)."""
    found = find(nodes, id)
    assert found is not None, id
    return found


def walk(nodes):
    """Each node of `nodes` and below them, depth first."""
    for each in nodes:
        yield each
        yield from walk(each["children"])


def row(name, state, thing):
    """A made row of `checks`."""
    return {"name": name, "state": state, "value": None, "limit": None, "thing": thing,
            "message": f"{name} is {state}"}


def no_reference(top):
    """The text of `top` (the guide catamaran) with no `references` key: it is the last key."""
    return {top: top.read_text().split("\nreferences:")[0] + "\n"}


def test_the_tree_has_two_sections_and_the_groups_in_the_order_of_the_work(cat):
    nodes = tree(cat.text, cat.craft, cat.report)
    assert [section["id"] for section in nodes] == ["s/sources", "s/craft"]
    assert [section["label"] for section in nodes] == ["SOURCES", "CRAFT"]
    order = [id for id, _ in GROUPS]
    shown = [group["id"] for section in nodes for group in section["children"]]
    assert shown == [id for id in order if id in shown]
    assert shown == ["references", "sources", "values", "parts", "joints", "servos", "mass",
                     "mesh"]
    assert shown[-1] == "mesh"
    for section, (id, label, groups) in zip(nodes, SECTIONS, strict=True):
        assert (section["icon"], section["mark"], section["thing"], section["inside"],
                section["group"], section["gate"]) == ("section", None, None, None, None, None)
        assert {group["id"] for group in section["children"]} <= set(groups)
    labels = dict(GROUPS)
    for group in (group for section in nodes for group in section["children"]):
        assert (group["icon"], group["group"], group["label"]) == (
            "group", group["id"], labels[group["id"]])
        # only the group Values is a thing: the server gives it on the node
        thing = "top.values" if group["id"] == "values" else None
        assert group["thing"] == thing and group["inside"] is None


def test_a_part_is_in_the_group_of_its_kind(minipoc):
    nodes = tree(minipoc.text, minipoc.craft, minipoc.report)
    propulsion, sensors = at(nodes, "propulsion"), at(nodes, "sensors")
    assert propulsion is not None and sensors is not None
    assert {each["thing"]: each["icon"] for each in propulsion["children"]} == {
        "prop_port": "propeller", "prop_stbd": "propeller", "shaft_port": "shaft",
        "shaft_stbd": "shaft"}
    assert {each["thing"]: each["icon"] for each in sensors["children"]} == {
        "radar_port": "radar", "radar_stbd": "radar"}
    assert at(nodes, "propulsion/prop_port")["thing"] == "prop_port"
    parts = at(nodes, "parts")
    under = {each["thing"]: each["icon"] for each in walk(parts["children"])
             if each["icon"] not in ("piece", "flap")}
    assert under == {"front_foil": "foil", "pod_port": "pod", "pod_stbd": "pod",
                     "front_strut_stbd": "strut", "front_strut_port": "strut",
                     "rudder_stbd": "strut", "rudder_port": "strut",
                     "elevator_stbd": "foil", "elevator_port": "foil"}
    servos = at(nodes, "servos")
    assert {each["thing"]: each["icon"] for each in servos["children"]} == {
        name: "servo" for name in ("flap_port", "flap_stbd", "yaw_stbd", "rake_stbd",
                                   "yaw_port", "rake_port")}
    # the count of a group is the count of its things
    assert [at(nodes, id)["count"] for id in ("parts", "propulsion", "sensors", "servos")] == [
        9, 4, 2, 6]
    # the MiniPOC has no point mass: Mass has the body only
    assert [each["id"] for each in at(nodes, "mass")["children"]] == ["mass/body"]


def test_a_group_with_no_thing_is_not_in_the_tree(twin):
    texts = no_reference(CAT)
    text = hs.craft.read(CAT, texts)
    assert not text.errors
    nodes = tree(text, None, None, names=text_names(CAT, texts))
    assert find(nodes, "references") is None and find(nodes, "parts") is not None
    assert find(tree(twin.text, twin.craft, twin.report), "references") is None
    smallest = hs.craft.read(SMALLEST)
    nodes = tree(smallest, None, None, names=text_names(SMALLEST, {}))
    assert find(nodes, "values") is None and find(nodes, "sources") is None
    assert [section["id"] for section in nodes] == ["s/sources", "s/craft"]
    assert at(nodes, "s/sources")["children"] == []
    assert find(nodes, "mesh") is not None  # Mesh is always in the tree


def test_a_flap_is_a_row_below_its_foil(minipoc):
    nodes = tree(minipoc.text, minipoc.craft, minipoc.report)
    found = things(minipoc.text, names_of(minipoc.craft))
    foil = at(nodes, "parts/front_foil")
    assert [each["id"] for each in foil["children"]] == [
        "parts/front_foil/flaps/port_half", "parts/front_foil/flaps/stbd_half"]
    flaps = [each for each in walk(nodes) if each["icon"] == "flap"]
    assert flaps and all(flap in foil["children"] or flap["thing"] != "front_foil"
                         for flap in flaps)
    for flap in flaps:
        parent = flap["id"].rsplit("/flaps/", 1)[0]
        assert at(nodes, parent)["thing"] == flap["thing"]
        assert flap["inside"] == f"flaps.{flap['label']}" and flap["mark"] is None
        assert any(key["key"].startswith(flap["inside"] + ".")
                   for key in found[flap["thing"]]["keys"])


def test_the_gates_are_one_row_for_each_gate_name(minipoc):
    rows = checks(minipoc.craft, minipoc.report)
    mesh = at(tree(minipoc.text, minipoc.craft, minipoc.report), "mesh")
    gated = [each for each in rows if each["thing"] is not None
             and each["name"] != WAITING_GATE]
    names = list(dict.fromkeys(each["name"] for each in gated))
    assert len(names) == 8  # design 7.1: 8 gate names
    assert [gate["id"] for gate in mesh["children"]] == [f"mesh/{name}" for name in names]
    assert WAITING_GATE not in [gate["gate"] for gate in mesh["children"]]
    assert sum(gate["count"] for gate in mesh["children"]) == len(gated)
    for gate in mesh["children"]:
        states = [each["state"] for each in gated if each["name"] == gate["gate"]]
        assert (gate["icon"], gate["label"], gate["thing"]) == ("gate", gate["gate"], None)
        assert gate["note"] == f"{states.count('good')} of {len(states)} good"
        assert gate["mark"] == "checked" and gate["children"] == []


def test_the_mark_of_a_thing_is_the_worst_state_of_its_checks(cat):
    made = [row("normals", "good", "front_foil"),
            row("source_position", "waiting", "rudder_stbd"),
            row("normals", "good", "rudder_stbd"), row("normals", "error", "elevator_stbd"),
            row("ring_aspect", "good", "elevator_stbd"),
            row("ring_aspect", "missing", "rudder_port")]
    nodes = with_checks(tree(cat.text, cat.craft, cat.report), made)
    marks = {each["thing"]: each["mark"] for each in walk(at(nodes, "parts")["children"])
             if each["icon"] not in ("piece", "flap")}
    assert marks == {"front_foil": "checked", "rudder_stbd": "busy", "elevator_stbd": "fault",
                     "rudder_port": "unchecked", "elevator_port": None,
                     "front_strut_stbd": None, "front_strut_port": None}
    assert at(nodes, "parts")["mark"] == "fault"
    assert at(nodes, "parts/aft")["mark"] == "fault"  # a piece: the worst of its rows
    assert at(nodes, "parts/front_strut")["mark"] is None
    assert all(each["mark"] is None for each in walk(nodes) if each["icon"] == "flap")
    assert at(nodes, "servos")["mark"] is None and at(nodes, "joints")["mark"] is None
    # a gate: the worst state of its rows; Mesh: the worst mark of its gates
    normals, aspect = at(nodes, "mesh/normals"), at(nodes, "mesh/ring_aspect")
    assert (normals["state"], normals["mark"], normals["count"], normals["note"]) == (
        "error", "fault", 3, "2 of 3 good")
    assert (aspect["mark"], aspect["note"]) == ("unchecked", "1 of 2 good")
    assert at(nodes, "mesh")["mark"] == "fault"
    assert find(nodes, "mesh/source_position") is None
    assert [section["mark"] for section in nodes] == [None, None]


def test_the_note_of_a_fault_is_the_message_of_the_core(cat):
    # ruling S13: the hover text of the mark fault is the message of the core
    made = [row("normals", "good", "elevator_stbd"), row("normals", "error", "elevator_stbd"),
            row("ring_aspect", "error", "elevator_stbd")]
    nodes = with_checks(tree(cat.text, cat.craft, cat.report), made)
    elevator = at(nodes, "parts/aft/elevator_stbd")
    assert (elevator["mark"], elevator["note"]) == ("fault", "normals is error")
    assert at(nodes, "parts/aft/rudder_stbd")["note"] is None
    gate = at(nodes, "mesh/normals")
    assert (gate["mark"], gate["note"]) == ("fault", "1 of 2 good")  # a gate keeps its note
    assert at(nodes, "mesh")["note"] == PLAN_NOTE  # a note of step 1 stays
    assert at(nodes, "parts")["note"] is None  # a fault of checks: no error of the group
    # the check is good again: the message goes
    again = with_checks(nodes, [row("normals", "good", "elevator_stbd")])
    assert at(again, "parts/aft/elevator_stbd")["note"] is None
    # a text error under `parts`: the note of the group is the message of the error
    text = hs.craft.read(ROOT / "tests" / "craft" / "data" / "guide" / "mistake_key.yaml")
    message = craft_message(1, text, None, None, old=False)
    parts = at(message["tree"], "parts")
    assert (parts["mark"], parts["note"]) == ("fault", message["errors"][0]["message"])
    assert at(with_checks(message["tree"], []), "parts")["note"] == parts["note"]


def test_a_reference_row_has_the_mark_of_its_state(cat):
    nodes = tree(cat.text, cat.craft, cat.report)
    reference = at(nodes, "references/planform")
    assert (reference["icon"], reference["thing"]) == ("reference", "references.planform")
    assert (reference["state"], reference["mark"]) == ("waiting", "busy")
    assert at(nodes, "references")["mark"] == "busy"
    for state, mark in (("good", None), ("error", "fault"), ("missing", "unchecked")):
        read = with_references(nodes, {"planform": (state, None)})
        assert at(read, "references/planform")["mark"] == mark, state
        assert at(read, "references")["mark"] == mark, state
    assert at(nodes, "references/planform")["mark"] == "busy"  # a copy
    # the marks of a `reference` message: the marks of the tree (ruling S10)
    assert reference_marks(with_references(nodes, {"planform": ("error", None)}),
                           "planform") == {"references/planform": "fault", "references": "fault"}
    assert reference_marks(nodes, "planform") == {"references/planform": "busy",
                                                  "references": "busy"}
    unbuilt = tree(cat.text, None, None, names=names_of(cat.craft))
    assert at(unbuilt, "references/planform")["mark"] == "unchecked"
    assert with_references(tree(cat.text, None, None), {}) == tree(cat.text, None, None)


def test_a_failed_reference_after_a_stopped_one_gives_references_the_state_error(cat):
    # the server applies each `reference` message to the tree of the one before: a reference
    # that failed after one that stopped makes the state of References agree with its mark
    nodes = tree(cat.text, cat.craft, cat.report)
    stopped = with_references(nodes, {"planform": ("missing", None)})
    assert (at(stopped, "references")["state"], at(stopped, "references")["mark"]) == (
        "missing", "unchecked")
    failed = with_references(stopped, {"planform": ("error", None)})
    assert (at(failed, "references")["state"], at(failed, "references")["mark"]) == (
        "error", "fault")
    read = with_references(failed, {"planform": ("good", 1)})
    assert (at(read, "references")["state"], at(read, "references")["mark"]) == ("good", None)


def test_the_mark_of_mesh(cat, twin):
    built = tree(cat.text, cat.craft, cat.report)
    assert at(built, "mesh")["mark"] == "checked"
    unbuilt = tree(cat.text, None, None, names=names_of(cat.craft))
    assert (at(unbuilt, "mesh")["state"], at(unbuilt, "mesh")["mark"]) == (
        "missing", "unchecked")
    # a craft that waits for a kept cut: one row on no thing that waits
    waiting = with_checks(unbuilt, [row("step_cut", "waiting", None)])
    assert at(waiting, "mesh")["mark"] == "busy" and at(waiting, "mesh")["children"] == []
    assert at(with_checks(unbuilt, [row("step_cut", "error", None)]), "mesh")["mark"] == (
        "fault")
    failed = tree(twin.text, twin.craft, None, failure=hs.InvalidGeometry("a test fault"))
    assert (at(failed, "mesh")["state"], at(failed, "mesh")["mark"]) == ("error", "fault")


def test_mesh_takes_the_rows_on_no_thing_as_the_jobs_end_them(cat):
    # ruling S8: the row of a load job that failed or stopped has a mark in the tree
    unbuilt = tree(cat.text, None, None, names=names_of(cat.craft))
    rows = [row("step_cut", "waiting", None)]
    craft = {"type": "craft", "tree": with_checks(unbuilt, rows), "checks": rows,
             "pieces": []}
    for state, mark in (("failed", "fault"), ("stopped", "unchecked"), ("done", "fault")):
        out = final_craft(craft, [], [Outcome("load", "", state, "a test fault")])
        assert at(out["tree"], "mesh")["mark"] == mark, state
    # the worst of the state of Mesh, its gates and the rows on no thing
    built = tree(cat.text, cat.craft, cat.report)
    gates = [*checks(cat.craft, cat.report), row("step_cut", "missing", None)]
    assert at(with_checks(built, gates), "mesh")["mark"] == "unchecked"


def test_an_error_of_no_group_marks_each_group_but_mesh():
    # ruling S9: a fault of a whole file is in each group, as step 1 put it in each text step
    lines = CAT.read_text().splitlines(keepends=True)
    lines[2] = "a: b: c\n"  # a YAML syntax error in the top file
    texts = {CAT: "".join(lines)}
    message = craft_message(1, hs.craft.read(CAT, texts), None, None, old=False,
                            names=text_names(CAT, texts))
    assert len(message["errors"]) == 1
    groups = [group for section in message["tree"] for group in section["children"]]
    assert [group["id"] for group in groups] == [id for id, _ in GROUPS]
    assert all(group["mark"] == "fault" and group["state"] == "error" and group["error"] == 0
               for group in groups if group["id"] != "mesh")
    assert at(message["tree"], "mesh")["error"] is None
    assert (at(message["tree"], "mesh")["state"], at(message["tree"], "mesh")["mark"]) == (
        "missing", "unchecked")
    # a syntax error in a piece: the groups with rows also have the fault
    aft = CAT.parent / "aft.yaml"
    texts = {aft: aft.read_text().replace("servos:\n", "servos:\n a: b: c\n", 1)}
    message = craft_message(1, hs.craft.read(CAT, texts), None, None, old=False,
                            names=text_names(CAT, texts))
    assert at(message["tree"], "values")["children"]
    # Values has no error of its own: its error is the fault of the whole file (no path)
    assert message["errors"][at(message["tree"], "values")["error"]]["path"] == []
    assert all(group["mark"] == "fault" for section in message["tree"]
               for group in section["children"] if group["id"] != "mesh")


def test_the_rows_of_sources_and_values_select_a_place_in_their_group(minipoc):
    nodes = tree(minipoc.text, minipoc.craft, minipoc.report)
    source = at(nodes, "sources/aft/aft")
    assert (source["label"], source["icon"], source["group"], source["inside"],
            source["thing"], source["note"], source["mark"]) == (
        "aft (piece aft)", "source", "sources", "aft/aft", None,
        "assets/aft_251017_v5_5cm.foil", None)
    # ruling S12: the key of a source row is unique; `inside` is the tail of its id
    sources = at(nodes, "sources")["children"]
    assert [each["inside"] for each in sources] == ["/front", "front_strut/front", "aft/aft"]
    assert len({(each["group"], each["inside"]) for each in sources}) == len(sources)
    assert all(each["id"] == f"sources/{each['inside']}" for each in sources)
    value = at(nodes, "values/x_front_m")
    assert (value["icon"], value["group"], value["inside"], value["thing"], value["note"],
            value["mark"]) == ("value", "values", "x_front_m", None, "0.86759 - x_ref_lcb_m",
                               None)
    assert at(nodes, "values")["count"] == 21 and at(nodes, "sources")["count"] == 3


def test_each_thing_of_the_tree_is_a_thing_and_each_id_is_unique(minipoc):
    found = things(minipoc.text, names_of(minipoc.craft))
    ids = [each["id"] for each in walk(tree(minipoc.text, minipoc.craft, minipoc.report))]
    for each in walk(tree(minipoc.text, minipoc.craft, minipoc.report)):
        assert each["thing"] is None or each["thing"] in found, each
    assert len(ids) == len(set(ids))


def test_a_placed_piece_is_a_row_with_its_copies(minipoc):
    aft = at(tree(minipoc.text, minipoc.craft, minipoc.report), "parts/aft")
    assert {child["thing"] for child in aft["children"]} == {
        "rudder_stbd", "rudder_port", "elevator_stbd", "elevator_port"}
    assert (aft["thing"], aft["count"], aft["icon"], aft["note"]) == (
        None, 4, "piece", "piece aft.yaml")
    assert (aft["inside"], aft["group"], aft["gate"]) == (None, None, None)  # no selection


def test_under_joints_each_frame_has_its_child_frames_and_no_part(minipoc):
    nodes = tree(minipoc.text, minipoc.craft, minipoc.report)
    body = at(nodes, "joints/body")
    assert (body["icon"], body["thing"]) == ("frame", None)
    assert find(body["children"], "joints/aft_rake_port") is not None
    rake = at(nodes, "joints/aft_rake_port")
    assert rake["children"] == []  # no part row below a frame
    assert (rake["thing"], rake["note"], rake["icon"]) == (
        "frames.aft_rake_port", "revolute", "joint")
    assert at(at(nodes, "joints/aft_yaw_port")["children"], "joints/aft_rake_port") == rake
    assert at(nodes, "joints")["count"] == 5
    assert {each["icon"] for each in walk(at(nodes, "joints")["children"])} == {"frame", "joint"}
    # with no craft: a flat list under body, with the same ids; a joint from its text
    flat = at(tree(minipoc.text, None, None, names=names_of(minipoc.craft)), "joints/body")
    assert {child["id"]: child["icon"] for child in flat["children"]} == {
        f"joints/{name}": "joint" for name in ("aft_yaw_stbd", "aft_rake_stbd", "aft_yaw_port",
                                               "aft_rake_port")}


def test_a_copy_says_which_copy_it_is_and_where_its_line_is(minipoc):
    port = things(minipoc.text, names_of(minipoc.craft))["rudder_port"]
    assert port["copy"] == "port" and port["piece"] == "aft"
    assert port["note"] == "port copy of the piece 'aft' (aft.yaml)"
    assert (port["file"], port["key"]) == ("aft.yaml", ["parts", "rudder"])


def test_the_keys_of_a_thing_have_the_typed_values_and_the_defaults(minipoc):
    found = things(minipoc.text, names_of(minipoc.craft))
    keys = {k["key"]: k for k in found["front_foil"]["keys"]}
    assert keys["from.incidence_deg"]["origin"] == "typed"
    assert keys["from.incidence_deg"]["result"] == 2.0
    assert any(k["origin"] == "default" for k in keys.values())
    assert keys["frame"] == {"key": "frame", "text": "body", "origin": "default", "result": None}
    assert keys["flaps.port_half.eta.0"]["origin"] == "formula"
    assert keys["flaps.port_half.eta.0"]["text"] == "1 - flap_eta"
    assert "flaps" not in keys and "from" not in keys  # a map is not a row: its values are


def test_a_frame_and_a_servo_of_one_name_are_two_things(cat):
    found = things(cat.text, names_of(cat.craft))
    assert found["rake_stbd"]["kind"] == "servo"
    assert found["frames.rake_stbd"]["kind"] == "frame"
    assert found["references.planform"]["key"] == ["references", "planform"]


def test_each_place_is_a_span_of_the_text_pass(minipoc):
    found = places(minipoc.text)
    assert {place["piece"] for place in found} == {None, "front_strut", "aft"}
    for place in found:
        span = minipoc.text.span(tuple(place["path"]), place["piece"])
        assert (place["line"], place["column"]) == (span.line, span.column)
        assert (place["end_line"], place["end_column"]) == (span.end_line, span.end_column)
        assert place["file"] == Path(span.file).relative_to(MINIPOC.parent).as_posix()


def test_a_part_message_holds_the_loft_as_triangles_in_float32(cat):
    part = cat.scene.parts[0]
    header, frames = part_message(part)
    shapes = {a["name"]: a["shape"] for a in header["arrays"]}
    assert shapes["loft_points"] == [len(part.loft_points), 3]
    assert shapes["loft_triangles"] == [len(part.loft_tris) + 2 * len(part.loft_quads), 3]
    assert len(frames[0]) == 4 * 3 * len(part.loft_points)
    assert [a["dtype"] for a in header["arrays"]] == ["f4", "u4", "u4", "f4", "f4", "u4"]
    arrays = {a["name"]: np.frombuffer(f, dtype="<" + a["dtype"]).reshape(a["shape"])
              for a, f in zip(header["arrays"], frames, strict=True)}
    np.testing.assert_allclose(arrays["loft_points"], part.loft_points, atol=1e-6)
    # each triangle of each quad has the winding of the quad (the same normal sign)
    points = part.loft_points
    quads = part.loft_quads
    normal = np.cross(points[quads[:, 2]] - points[quads[:, 0]],
                      points[quads[:, 3]] - points[quads[:, 1]])
    halves = arrays["loft_triangles"][len(part.loft_tris):].reshape(-1, 2, 3)
    for k in range(2):
        a, b, c = (points[halves[:, k, j]] for j in range(3))
        assert np.all(np.einsum("ij,ij->i", np.cross(b - a, c - a), normal) > 0)
    starts = arrays["outline_starts"]
    assert len(starts) == len(part.outlines) + 1 and starts[-1] == len(arrays["outline_points"])
    assert header["hash"] == part_message(part)[0]["hash"] and len(header["hash"]) == 16


def test_a_pod_has_no_lattice(minipoc):
    pod = next(part for part in minipoc.scene.parts if part.kind == "pod")
    header, frames = part_message(pod)
    assert "lattice_corners" not in [a["name"] for a in header["arrays"]]
    assert len(frames) == len(header["arrays"])


def test_the_frames_are_little_endian_bytes_in_c_order():
    frames = frames_of({"a": np.array([[1.0, 2.0]], dtype=">f4"), "b": np.arange(3, dtype="<u4")})
    assert frames[0] == np.array([1.0, 2.0], dtype="<f4").tobytes()
    assert frames[1] == bytes([0, 0, 0, 0, 1, 0, 0, 0, 2, 0, 0, 0])


def test_the_scene_message_has_the_hash_of_each_part_and_is_json(cat):
    hashes = {part.name: part_message(part)[0]["hash"] for part in cat.scene.parts}
    message = scene_message(1, cat.scene, hashes, cat.craft)
    assert [p["hash"] for p in message["parts"]] == [hashes[p.name] for p in cat.scene.parts]
    assert message["frames"][0]["name"] == "body" and message["frames"][0]["parent"] is None
    json.dumps(message, allow_nan=False)
    foil = next(p for p in message["parts"] if p["name"] == "front_foil")
    assert len(foil["end_faces"]) == 2 and all(foil["end_faces"])


def test_scene_message_has_the_mass_the_point_masses_and_the_radars(cat_mass):
    message = scene_message(1, cat_mass.scene, {p.name: "" for p in cat_mass.scene.parts},
                            cat_mass.craft)
    json.dumps(message, allow_nan=False)
    body, total = message["mass"]["body"], message["mass"]["total"]
    assert set(body) == {"mass_kg", "cg_m", "inertia_cg_kgm2"}
    assert set(total) == {"mass_kg", "cg_m", "inertia_cg_kgm2", "axes", "gyration_m"}
    assert body["mass_kg"] == pytest.approx(70.3)
    assert total["mass_kg"] == pytest.approx(71.1)
    for vector in (body["cg_m"], total["cg_m"], total["gyration_m"]):
        assert len(vector) == 3 and all(isinstance(each, float) for each in vector)
    for matrix in (body["inertia_cg_kgm2"], total["inertia_cg_kgm2"], total["axes"]):
        assert [len(row) for row in matrix] == [3, 3, 3]
        assert all(isinstance(each, float) for row in matrix for each in row)
    # the totals are those of the core at zero angles
    totals = hs.export.mass_totals(cat_mass.scene)
    np.testing.assert_allclose(total["inertia_cg_kgm2"], totals.inertia_cg_kgm2)
    np.testing.assert_allclose(total["axes"], totals.axes)
    masses = {each["name"]: each for each in message["point_masses"]}
    assert list(masses) == ["rudder_mass_stbd", "rudder_mass_port"]
    stbd, port = masses["rudder_mass_stbd"], masses["rudder_mass_port"]
    assert (stbd["mass_kg"], stbd["frame"], port["frame"]) == (
        pytest.approx(0.4), "rake_stbd", "rake_port")
    assert set(stbd) == {"name", "mass_kg", "position_m", "frame"}
    assert len(stbd["position_m"]) == 3 and stbd["position_m"][1] > 0
    # a mirrored piece: the two places mirror in y, and the total is on the centre plane
    assert port["position_m"] == pytest.approx([stbd["position_m"][0], -stbd["position_m"][1],
                                                stbd["position_m"][2]])
    assert total["cg_m"][1] == pytest.approx(0.0, abs=1e-12)
    (radar,) = message["radars"]
    assert radar == {"name": "radar", "position_m": pytest.approx([0.9, 0.0, -0.07]),
                     "boresight": pytest.approx([0.0, 0.0, 1.0]), "frame": "body"}
    assert all(isinstance(each["signal"], str) for each in message["propellers"])


def test_scene_message_of_a_craft_with_no_point_mass(cat, minipoc):
    message = scene_message(1, cat.scene, {p.name: "" for p in cat.scene.parts}, cat.craft)
    assert message["point_masses"] == [] and message["radars"] == []
    body, total = message["mass"]["body"], message["mass"]["total"]
    for key in ("mass_kg", "cg_m", "inertia_cg_kgm2"):
        np.testing.assert_allclose(total[key], body[key], rtol=1e-12, atol=1e-12, err_msg=key)
    assert body["mass_kg"] == pytest.approx(71.1)
    # each propeller has the name of its shaft speed signal
    propellers = scene_message(1, minipoc.scene, {p.name: "" for p in minipoc.scene.parts},
                               minipoc.craft)[
        "propellers"]
    assert {each["name"]: each["signal"] for each in propellers} == {
        each.name: each.signal for each in minipoc.scene.propellers}
    assert propellers and all(each["signal"].endswith(".speed") for each in propellers)


def test_the_body_is_a_thing_and_the_first_row_of_mass(cat_mass):
    found = things(cat_mass.text, names_of(cat_mass.craft))
    body = found["top.body"]
    assert (body["kind"], body["key"], body["file"], body["piece"], body["copy"]) == (
        "body", ["body"], "cat_mass.yaml", None, None)
    keys = {key["key"]: key for key in body["keys"]}
    assert (keys["mass_kg"]["origin"], keys["mass_kg"]["text"]) == ("formula", "71.1 - 2 * 0.4")
    assert keys["mass_kg"]["result"] == pytest.approx(70.3)
    assert keys["cg_m.0"]["origin"] == "typed"  # from cat.yaml, the include
    nodes = tree(cat_mass.text, cat_mass.craft, cat_mass.report)
    mass = at(nodes, "mass")
    assert [each["id"] for each in mass["children"]] == [
        "mass/body", "mass/rudder_mass_stbd", "mass/rudder_mass_port"]
    assert mass["count"] == 3
    row = at(nodes, "mass/body")
    assert (row["label"], row["icon"], row["thing"], row["mark"], row["inside"],
            row["group"], row["children"]) == ("body", "body", "top.body", None, None, None, [])
    assert at(nodes, "mass/rudder_mass_port")["icon"] == "point_mass"
    assert [each["thing"] for each in at(nodes, "sensors")["children"]] == ["radar"]
    ids = [each["id"] for each in walk(nodes)]
    assert len(ids) == len(set(ids))
    assert all(each["thing"] is None or each["thing"] in found for each in walk(nodes))


def test_a_part_with_the_name_values_or_body_keeps_its_own_thing():
    # a name of the core has no dot: `top.values` and `top.body` are not the name of a part
    texts = {SMALLEST: SMALLEST.read_text() + (
        "  values:\n    kind: radar\n    position_m: [0.1, 0.0, 0.0]\n"
        "  body:\n    kind: point_mass\n    mass_kg: 1.0\n    position_m: [0.2, 0.0, 0.0]\n"
        "values:\n  a: 1.0\n")}
    text = hs.craft.read(SMALLEST, texts)
    # the core refuses a part with the name of the rigid body; the text pass keeps its names
    assert [error["kind"] for error in text.errors] == ["DuplicateName"]
    names = text_names(SMALLEST, texts)
    found = things(text, names)
    assert {name: each["kind"] for name, each in found.items() if name != "wing"} == {
        "top.values": "values", "top.body": "body", "values": "part", "body": "part"}
    assert found["values"]["key"] == ["parts", "values"]
    assert found["body"]["key"] == ["parts", "body"]
    message = craft_message(1, text, None, None, old=False, names=names)
    ids = [each["id"] for each in walk(message["tree"])]
    assert len(ids) == len(set(ids))  # the point mass `body` has no row of the id `mass/body`
    assert at(message["tree"], "mass/body")["thing"] == "top.body"
    assert at(message["tree"], "sensors/values")["thing"] == "values"
    assert at(message["tree"], "mass")["mark"] == "fault"  # the error of the name


def test_mass_has_the_body_row_with_no_craft():
    # the session gives a craft that does not build the names of its text pass (`text_names`)
    text = hs.craft.read(MISTAKE_KEY)
    message = craft_message(1, text, None, None, old=False, names=text_names(MISTAKE_KEY, {}))
    mass = at(message["tree"], "mass")
    assert [each["id"] for each in mass["children"]] == ["mass/body"]
    assert (mass["state"], mass["mark"]) == ("good", None)
    body = message["things"][at(message["tree"], "mass/body")["thing"]]
    assert (body["kind"], body["file"]) == ("body", "cat.yaml")
    keys = {key["key"]: key for key in body["keys"]}
    assert (keys["mass_kg"]["origin"], keys["mass_kg"]["result"]) == ("typed", 71.1)
    assert set(keys) >= {"mass_kg", "cg_m.0", "cg_m.1", "cg_m.2", "gyration_m.0"}


def test_a_measure_that_waits_is_a_check_that_waits(minipoc):
    rows = checks(minipoc.craft, minipoc.report)
    n = len(minipoc.craft.waiting)
    assert n == 7
    assert [r["state"] for r in rows if r["name"] == "source_position"] == ["waiting"] * n
    nodes = tree(minipoc.text, minipoc.craft, minipoc.report)
    assert {waiting.part for waiting in minipoc.craft.waiting} == {
        each["thing"] for each in walk(at(nodes, "s/craft")["children"])
        if each["mark"] == "busy" and each["thing"]}
    assert at(nodes, "parts")["mark"] == "busy"


def test_each_row_of_checks_has_the_mark_of_its_state(minipoc, twin):
    # ruling S21: the page reads the mark of a row of `checks`; it has no copy of the table
    assert MARK_OF_STATE == {"error": "fault", "waiting": "busy", "missing": "unchecked",
                             "good": "checked"}
    made = [*checks(minipoc.craft, minipoc.report), *checks(twin.craft, twin.report)]
    assert {row["state"] for row in made} == {"good", "waiting", "error"}
    assert all(row["mark"] == MARK_OF_STATE[row["state"]] for row in made), made
    needs = hs.NeedsKept("a test needs a kept cut", data={"kind": "step_cut"})
    assert [row["mark"] for row in checks(None, None, needs)] == ["busy"]


def test_a_row_that_a_job_ends_has_the_mark_of_its_new_state(minipoc):
    # the measure of a part failed, of another part was stopped, the others did not end
    waiting = minipoc.craft.waiting
    craft = craft_message(1, minipoc.text, minipoc.craft, minipoc.report, old=False)
    outcomes = [Outcome("measure", waiting[0].key, "failed", "a test fault"),
                Outcome("measure", waiting[1].key, "stopped", None)]
    out = final_craft(craft, waiting, outcomes)
    rows = {row["thing"]: row for row in out["checks"] if row["name"] == WAITING_GATE}
    assert (rows[waiting[0].part]["state"], rows[waiting[0].part]["mark"]) == ("error", "fault")
    assert (rows[waiting[1].part]["state"], rows[waiting[1].part]["mark"]) == (
        "missing", "unchecked")
    assert all(row["mark"] == MARK_OF_STATE[row["state"]] for row in out["checks"])
    # the marks of the pieces follow the rows too: a failed measure of a part of a piece
    of_piece = {name: (each, id) for each in craft["pieces"]
                for id, thing in each["things"].items() for name in thing["in_craft"]}
    part = next(item for item in waiting if item.part in of_piece)
    ended = final_craft(craft, waiting, [Outcome("measure", part.key, "failed", "a test fault")])
    owner, id = of_piece[part.part]
    (owner,) = [each for each in ended["pieces"] if each["use"] == owner["use"]]
    node = next(each for each in walk(owner["tree"]) if each["thing"] == id)
    assert node["mark"] == "fault" and node["note"] == "a test fault"
    assert node["id"] not in owner["marks"]  # the two copies share the measure: none is worse
    # the row of a load job on no thing: failed, stopped
    for state, mark in (("failed", "fault"), ("stopped", "unchecked")):
        load = {"type": "craft", "tree": [], "checks": [row("step_cut", "waiting", None)],
                "pieces": []}
        (ended,) = final_craft(load, [], [Outcome("load", "", state, "a test fault")])["checks"]
        assert ended["mark"] == mark, state


def test_a_craft_with_no_mesh_key_says_display_plan(twin):
    assert at(tree(twin.text, twin.craft, twin.report), "mesh")["note"] == DISPLAY_NOTE
    assert DISPLAY_NOTE == "display plan: the file has no `mesh` key"


def test_a_failed_gate_is_a_check_with_its_value(twin):
    rows = checks(twin.craft, twin.report)
    failed = [r for r in rows if r["state"] == "error"]
    assert {r["name"] for r in failed} == {"step_ratio"}
    assert {r["thing"] for r in failed} == {"elevator_stbd", "elevator_port"}
    assert all(r["value"] == pytest.approx(2.7248, abs=1e-4) for r in failed)
    nodes = tree(twin.text, twin.craft, twin.report)
    gate = at(nodes, "mesh/step_ratio")
    assert (gate["state"], gate["mark"]) == ("error", "fault")
    assert at(nodes, "mesh")["mark"] == "fault"
    assert {each["thing"] for each in walk(nodes) if each["mark"] == "fault" and each["thing"]
            } == {"elevator_stbd", "elevator_port"}


def test_a_craft_message_is_valid_json_with_no_absolute_path(minipoc):
    message = craft_message(3, minipoc.text, minipoc.craft, minipoc.report, old=False)
    text = json.dumps(message, allow_nan=False)
    assert str(ROOT) not in text
    assert message["vessel"]["id"] == minipoc.craft.vessel.id and message["errors"] == []


def test_the_values_are_a_thing(minipoc):
    found = things(minipoc.text, names_of(minipoc.craft))["top.values"]
    assert (found["kind"], found["key"], found["file"], found["piece"], found["copy"]) == (
        "values", ["values"], "minipoc.yaml", None, None)
    written = minipoc.text.description.data["values"]
    assert [key["key"] for key in found["keys"]] == list(written)
    keys = {key["key"]: key for key in found["keys"]}
    assert (keys["x_ref_lcb_m"]["origin"], keys["x_ref_lcb_m"]["result"]) == ("typed", 0.85)
    assert keys["x_front_m"]["origin"] == "formula"
    assert keys["x_front_m"]["result"] == pytest.approx(0.86759 - 0.85)
    nodes = tree(minipoc.text, minipoc.craft, minipoc.report)
    # the one node of the thing is the node of the group Values (the page reads its table there)
    assert [each["id"] for each in walk(nodes) if each["thing"] == "top.values"] == ["values"]
    assert all(each["group"] == "values" and each["inside"] == each["label"]
               for each in at(nodes, "values")["children"])
    # a craft with no value has no thing `top.values`
    found = things(hs.craft.read(SMALLEST), text_names(SMALLEST, {}))
    assert "top.values" not in found and "values" not in found


def test_a_text_error_marks_its_group_and_keeps_the_tree():
    text = hs.craft.read(ROOT / "tests" / "craft" / "data" / "guide" / "mistake_key.yaml")
    message = craft_message(1, text, None, None, old=False)
    assert message["vessel"] is None
    assert message["errors"] == [{
        "kind": "UnknownKey", "message": text.errors[0]["message"], "file": "mistake_key.yaml",
        "line": 8, "column": 5, "path": ["parts", "front_foil", "symetric"]}]
    assert all("step" not in error for error in message["errors"])
    assert [section["id"] for section in message["tree"]] == ["s/sources", "s/craft"]
    parts = at(message["tree"], "parts")
    assert (parts["state"], parts["mark"], parts["error"], parts["children"]) == (
        "error", "fault", 0, [])
    assert at(message["tree"], "mesh")["mark"] == "unchecked"
    assert message["things"] == {} and message["checks"] == []


def test_an_error_under_body_shows_the_mass_group(cat):
    texts = {CAT: CAT.read_text().replace("  mass_kg: 71.1", "  mass_kgg: 71.1")}
    text = hs.craft.read(CAT, texts)
    message = craft_message(1, text, None, None, old=False, names=text_names(CAT, texts))
    assert len(message["errors"]) == 1
    mass = at(message["tree"], "mass")
    assert (mass["state"], mass["mark"], mass["error"]) == ("error", "fault", 0)
    # a text error marks the group, not the row: the mark of a row comes from `checks`
    body = at(message["tree"], "mass/body")
    assert [each["id"] for each in mass["children"]] == ["mass/body"]
    assert (body["thing"], body["mark"]) == ("top.body", None)
    assert message["things"]["top.body"]["kind"] == "body"
    assert at(message["tree"], "parts")["mark"] is None
    built = at(tree(cat.text, cat.craft, cat.report), "mass")
    assert (built["state"], built["mark"]) == ("good", None)


def test_an_error_under_a_radar_goes_to_sensors(minipoc):
    texts = {MINIPOC: MINIPOC.read_text().replace(
        "  radar_port:\n    kind: radar\n", "  radar_port:\n    kind: radar\n    colour: red\n")}
    text = hs.craft.read(MINIPOC, texts)
    message = craft_message(1, text, None, None, old=False, names=text_names(MINIPOC, texts))
    assert [error["path"] for error in message["errors"]] == [["parts", "radar_port", "colour"]]
    assert (at(message["tree"], "sensors")["mark"], at(message["tree"], "sensors")["error"]) == (
        "fault", 0)
    assert (at(message["tree"], "parts")["state"], at(message["tree"], "parts")["error"]) == (
        "good", None)
    # a radar of a piece: its kind is in the file of the piece, not in the top file
    aft = CAT.parent / "aft.yaml"
    texts = {aft: aft.read_text().replace("parts:\n", "parts:\n  radar_aft:\n    kind: radar\n"
                                          "    position_m: [0.0, 0.0, 0.0]\n    colour: red\n",
                                          1)}
    text = hs.craft.read(CAT, texts)
    assert [(error["file"], error["path"]) for error in text.errors] == [
        (str(aft), ["parts", "radar_aft", "colour"])]
    assert error_groups(text, None, None) == ["sensors"]


def test_an_error_of_the_build_has_its_place_without_the_path_of_the_machine():
    top = ROOT / "tests" / "craft" / "data" / "guide" / "mistake_upper.yaml"
    with pytest.raises(hs.HsError) as raised:
        hs.craft.load(top)
    message = craft_message(1, raised.value.text, None, None, old=False, failure=raised.value)
    (error,) = message["errors"]
    assert (error["kind"], error["file"], error["line"]) == ("InvalidGeometry",
                                                            "mistake_upper.yaml", 7)
    assert error["message"].startswith("the foil `wing`")
    # an error of the build is of Parts
    assert (at(message["tree"], "parts")["state"], at(message["tree"], "parts")["error"]) == (
        "error", 0)
    assert "group" not in error  # the page reads the index on the node (P25)


def _ids(nodes):
    """The id and the note of each node under `nodes`, by id."""
    return {each["id"]: each["note"] for each in walk(nodes)}


def test_a_text_error_keeps_the_ids_and_the_notes_of_the_parts_and_the_frames(cat):
    # The page keeps its open nodes by id across a text error (an unsaved text with a typo).
    texts = {CAT: CAT.read_text().replace("    symmetric: true", "    symetric: true")}
    text = hs.craft.read(CAT, texts)
    assert [error["kind"] for error in text.errors] == ["UnknownKey"]
    message = craft_message(1, text, None, None, old=False, names=text_names(CAT, texts))
    good = tree(cat.text, cat.craft, cat.report)
    for group in ("parts", "joints", "servos"):
        broken, built = _ids(at(message["tree"], group)["children"]), _ids(
            at(good, group)["children"])
        assert broken and set(broken) <= set(built), group
        if group == "parts":
            assert broken == {key: built[key] for key in broken}  # the same notes
    assert at(message["tree"], "parts/aft")["note"] == "piece aft.yaml"
    assert set(message["things"]) == set(things(cat.text, names_of(cat.craft)))


def test_with_no_mesh_report_the_measures_that_wait_are_busy_and_mesh_has_no_gate(minipoc):
    assert minipoc.craft.waiting
    nodes = tree(minipoc.text, minipoc.craft, None)
    assert at(nodes, "mesh")["children"] == [] and at(nodes, "mesh")["mark"] is None
    assert at(nodes, "parts/aft/rudder_port")["mark"] == "busy"
