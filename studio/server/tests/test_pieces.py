"""The pieces of a craft in the messages (protocol 4): `pieces` of the `craft` message (the
tree, the things, the placement, the values and the marks of each piece, as its file writes
it) and `pieces` of the `scene` message (the small records of the copy as written, in the axes
of the piece)."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from hydrosandbox_studio.craft import names_of, things
from hydrosandbox_studio.jobs import NO_CUT_NOTE, Outcome, final_craft
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.picture import session_message, text_names
from hydrosandbox_studio.pieces import with_checks
from hydrosandbox_studio.scene import scene_message
from hydrosandbox_studio.tree import NEEDS_NOTE, find

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[3]
GUIDE = ROOT / "tests" / "craft" / "data" / "guide"
CAT = GUIDE / "cat.yaml"
CAT_MASS = GUIDE / "cat_mass.yaml"
MISTAKE_KEY = GUIDE / "mistake_key.yaml"
SMALLEST = GUIDE / "smallest.yaml"
PIECE_CRAFT = ROOT / "tests" / "piece_craft.py"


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

    def message(self):
        return craft_message(1, self.text, self.craft, self.report, old=False)

    def scene_message(self):
        return scene_message(1, self.scene, {p.name: "" for p in self.scene.parts}, self.craft)


@pytest.fixture(scope="module")
def cat(tmp_path_factory):
    return Loaded(CAT, tmp_path_factory.mktemp("kept"))


@pytest.fixture(scope="module")
def cat_mass(tmp_path_factory):
    return Loaded(CAT_MASS, tmp_path_factory.mktemp("kept"))


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    """The small craft of `tests/piece_craft.py` (pieces `aft`; `fin` on `rake_stbd`, with a
    radar and a propeller; `keel` with no mirror; `vals` with no frame and no part), loaded by
    its path: the tests of the server do not import the tests of the core."""
    spec = importlib.util.spec_from_file_location("piece_craft", PIECE_CRAFT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    top = module.write(tmp_path_factory.mktemp("small"))
    return Loaded(top, tmp_path_factory.mktemp("kept"))


def walk(nodes):
    for each in nodes:
        yield each
        yield from walk(each["children"])


def at(nodes, id):
    found = find(nodes, id)
    assert found is not None, id
    return found


def piece(message, use):
    (found,) = [each for each in message["pieces"] if each["use"] == use]
    return found


def groups(nodes):
    """The ids of the groups of each section of a tree."""
    return {section["id"]: [group["id"] for group in section["children"]] for section in nodes}


def test_the_pieces_of_the_catamaran_with_masses_are_in_the_order_of_use(cat_mass):
    message = cat_mass.message()
    assert [each["use"] for each in message["pieces"]] == ["front_strut", "aft"]
    aft = piece(message, "aft")
    assert aft["file"] == "aft_mass.yaml"
    # the piece file first, then its include and its tables; each a file of the session
    assert aft["files"] == ["aft_mass.yaml", "aft.yaml", "rudder.stations.csv",
                            "elevator.stations.csv"]
    session = {each["path"] for each in session_message(CAT_MASS)["files"]}
    assert all(set(each["files"]) <= session for each in message["pieces"])
    assert piece(message, "front_strut")["files"] == ["front_strut.yaml",
                                                      "front_strut.stations.csv"]
    json.dumps(message, allow_nan=False)


def test_the_tree_of_a_piece_has_its_written_names_and_the_groups_of_the_tab(cat_mass):
    aft = piece(cat_mass.message(), "aft")
    nodes = aft["tree"]
    assert [(section["id"], section["label"]) for section in nodes] == [
        ("piece/aft/s/sources", "SOURCES"), ("piece/aft/s/piece", "PIECE aft")]
    assert groups(nodes) == {
        "piece/aft/s/sources": ["piece/aft/sources"],
        "piece/aft/s/piece": ["piece/aft/placement", "piece/aft/parts", "piece/aft/joints",
                              "piece/aft/servos", "piece/aft/mass", "piece/aft/mesh"]}
    labels = {group["id"]: group["label"] for section in nodes for group in section["children"]}
    assert labels["piece/aft/placement"] == "Placement"
    assert at(nodes, "piece/aft/placement")["children"] == []
    parts = at(nodes, "piece/aft/parts")
    assert [(row["id"], row["label"], row["thing"]) for row in parts["children"]] == [
        ("piece/aft/parts/rudder", "rudder", "piece.aft.rudder"),
        ("piece/aft/parts/elevator", "elevator", "piece.aft.elevator")]
    # the frame tree of the piece: `body` (the frame that carries it), yaw, rake below yaw
    body = at(nodes, "piece/aft/joints/body")
    assert (body["label"], body["icon"], body["thing"], body["note"]) == (
        "body", "frame", None, None)
    assert [child["id"] for child in body["children"]] == ["piece/aft/joints/yaw"]
    assert [child["id"] for child in at(nodes, "piece/aft/joints/yaw")["children"]] == [
        "piece/aft/joints/rake"]
    rake = at(nodes, "piece/aft/joints/rake")
    assert (rake["thing"], rake["icon"], rake["note"]) == (
        "piece.aft.frames.rake", "joint", "revolute")
    assert [row["thing"] for row in at(nodes, "piece/aft/servos")["children"]] == [
        "piece.aft.yaw", "piece.aft.rake"]
    # Mass has the point mass of the piece and no rigid body
    assert [row["label"] for row in at(nodes, "piece/aft/mass")["children"]] == ["rudder_mass"]
    assert at(nodes, "piece/aft/sources/aft/aft")["label"] == "aft"
    assert at(nodes, "piece/aft/mesh")["children"]  # the gates of the copy as written
    # no final name and no thing of the craft in the tree of a piece
    ids = [each["id"] for each in walk(nodes)]
    assert len(ids) == len(set(ids)) and all(id.startswith("piece/aft/") for id in ids)
    for each in walk(nodes):
        assert not each["label"].endswith(("_stbd", "_port")), each["label"]
        assert each["thing"] is None or each["thing"] in aft["things"], each


def test_a_thing_of_a_piece_has_its_final_names_and_a_thing_of_the_craft_its_written_name(
        cat_mass):
    message = cat_mass.message()
    aft = piece(message, "aft")
    rudder = aft["things"]["piece.aft.rudder"]
    assert rudder["names"] == ["rudder_stbd", "rudder_port"]
    assert rudder["in_craft"] == ["rudder_stbd", "rudder_port"]
    assert (rudder["kind"], rudder["file"], rudder["key"]) == ("part", "aft.yaml",
                                                              ["parts", "rudder"])
    # no keys: the keys as written are those of the thing of the craft `in_craft[0]`
    assert "keys" not in rudder and message["things"]["rudder_stbd"]["keys"]
    yaw = aft["things"]["piece.aft.frames.yaw"]
    assert (yaw["kind"], yaw["names"], yaw["in_craft"]) == (
        "frame", ["yaw_stbd", "yaw_port"], ["frames.yaw_stbd", "frames.yaw_port"])
    assert aft["things"]["piece.aft.yaw"]["kind"] == "servo"
    assert aft["things"]["piece.aft.rudder_mass"]["names"] == ["rudder_mass_stbd",
                                                               "rudder_mass_port"]
    assert "piece.aft.top.values" not in aft["things"]  # aft reads no value
    # each thing of the craft from a piece goes back to the thing of its piece
    craft = message["things"]
    assert (craft["rudder_port"]["written"], craft["rudder_port"]["in_piece"]) == (
        "rudder", "piece.aft.rudder")
    assert (craft["frames.yaw_port"]["written"], craft["frames.yaw_port"]["in_piece"]) == (
        "yaw", "piece.aft.frames.yaw")
    assert (craft["front_foil"]["written"], craft["front_foil"]["in_piece"]) == (None, None)
    assert (craft["top.body"]["written"], craft["top.body"]["in_piece"]) == (None, None)
    for each in message["pieces"]:
        for id, thing in each["things"].items():
            assert all(craft[name]["in_piece"] == id for name in thing["in_craft"]
                       if name != "top.values"), id


def test_the_placement_gives_each_key_of_the_use_entry_with_its_file_and_line(cat_mass):
    aft = piece(cat_mass.message(), "aft")
    placement = aft["placement"]
    offset = cat_mass.craft.placements["aft"].offset_m
    assert placement["at_m"] == {"text": "[x_rudder_m, y_rudder_m, z_rudder_m]",
                                 "origin": "formula", "result": list(offset),
                                 "file": "cat.yaml", "line": 41}
    assert placement["file"] == {"text": "aft_mass.yaml", "origin": "typed",
                                 "result": "aft_mass.yaml", "file": "cat_mass.yaml", "line": 12}
    assert placement["mirror"] == {"text": "true", "origin": "typed", "result": True,
                                   "file": "cat.yaml", "line": 42}
    assert placement["frame"] == {"text": "body", "origin": "default", "result": "body",
                                  "file": None, "line": None}
    assert placement["offset_m"] == pytest.approx([-0.765, 0.94 / 2 - 0.088459, 0.069],
                                                  abs=1e-12)
    assert placement["copies"] == ["stbd", "port"]


def test_the_values_of_a_piece_give_the_value_in_effect_and_its_file(cat_mass):
    message = cat_mass.message()
    strut = piece(message, "front_strut")
    assert [row["id"] for row in at(strut["tree"], "piece/front_strut/values")["children"]] == [
        "piece/front_strut/values/z_foil_m"]
    values = strut["things"]["piece.front_strut.top.values"]
    (row,) = values["keys"]
    assert row == {"key": "z_foil_m", "text": "0.4", "origin": "typed", "result": 0.4,
                   "file": "cat.yaml", "line": 12, "replaces": None}
    # front_strut writes no `values` key: no file holds the thing of its values
    assert (values["kind"], values["file"], values["names"], values["in_craft"]) == (
        "values", None, [], ["top.values"])
    # the node of the group Values has the thing (the page reads it from the node)
    assert at(strut["tree"], "piece/front_strut/values")["thing"] == (
        "piece.front_strut.top.values")
    # the node of the Values of the craft has its thing too (the page makes no id of a group)
    assert at(message["tree"], "values")["thing"] == "top.values"
    assert find(piece(message, "aft")["tree"], "piece/aft/values") is None


def test_a_value_that_the_top_file_replaces_says_what_the_piece_wrote(small):
    aft = piece(small.message(), "aft")
    rows = {row["key"]: row for row in aft["things"]["piece.aft.top.values"]["keys"]}
    assert list(rows) == ["tip_z_m", "spare_m", "depth_m", "base_m", "ballast_kg", "drop_m"]
    assert (rows["tip_z_m"]["text"], rows["tip_z_m"]["result"], rows["tip_z_m"]["file"],
            rows["tip_z_m"]["replaces"]) == ("0.12", 0.12, "top.yaml", "0.15")
    assert (rows["spare_m"]["file"], rows["spare_m"]["replaces"]) == ("aft.yaml", None)
    assert aft["things"]["piece.aft.top.values"]["file"] == "aft.yaml"
    assert (rows["depth_m"]["text"], rows["depth_m"]["origin"], rows["depth_m"]["result"],
            rows["depth_m"]["replaces"]) == ("base_m + 0.2", "formula",
                                             pytest.approx(0.3), None)


def test_a_piece_on_a_frame_of_another_piece_has_the_frames_of_its_own_copy(small):
    message = small.message()
    fin = piece(message, "fin")
    body = at(fin["tree"], "piece/fin/joints/body")
    assert [child["id"] for child in body["children"]] == ["piece/fin/joints/tab"]
    assert fin["placement"]["frame"]["result"] == "rake_stbd"
    assert fin["placement"]["frame"]["text"] == "rake_stbd"
    # the frame of fin on rake_stbd is not in the tree of aft
    assert find(piece(message, "aft")["tree"], "piece/aft/joints/tab") is None
    assert [row["thing"] for row in at(fin["tree"], "piece/fin/sensors")["children"]] == [
        "piece.fin.sensor"]
    keel = piece(message, "keel")
    assert (keel["placement"]["copies"], keel["things"]["piece.keel.keel"]["names"]) == (
        [], ["keel"])
    assert keel["placement"]["mirror"]["origin"] == "default"


def test_the_scene_of_a_piece_has_the_records_of_the_copy_as_written(cat_mass):
    scene = cat_mass.scene_message()
    aft = scene["pieces"]["aft"]
    offset = np.array(cat_mass.craft.placements["aft"].offset_m)
    assert aft["offset_m"] == pytest.approx(list(offset), abs=1e-12)
    assert aft["parts"] == {"rudder": "rudder_stbd", "elevator": "elevator_stbd"}
    frames = {frame["name"]: frame for frame in aft["frames"]}
    assert list(frames) == ["body", "yaw", "rake"]
    assert (frames["rake"]["parent"], frames["rake"]["signal"]) == ("yaw", "rake.angle")
    craft = {frame["name"]: frame for frame in scene["frames"]}
    assert frames["yaw"]["pivot"] == pytest.approx(
        list(np.array(craft["yaw_stbd"]["pivot"]) - offset), abs=1e-12)
    assert frames["rake"]["pivot"] == pytest.approx(
        list(np.array(frames["yaw"]["pivot"]) + [0.0, 0.0, 0.05]), abs=1e-12)
    assert frames["rake"]["axis"] == craft["rake_stbd"]["axis"]
    # one form of record for the craft and for a piece
    assert set(frames["rake"]) == set(craft["rake_stbd"])
    assert [mass["name"] for mass in aft["point_masses"]] == ["rudder_mass"]
    assert set(aft["point_masses"][0]) == set(scene["point_masses"][0])
    assert aft["point_masses"][0]["frame"] == "rake"
    assert (aft["radars"], aft["propellers"]) == ([], [])
    assert set(scene["pieces"]) == {"front_strut", "aft"}
    json.dumps(scene, allow_nan=False)


def test_the_scene_of_a_piece_gives_its_radar_in_the_axes_of_the_piece(small):
    fin = small.scene_message()["pieces"]["fin"]
    assert [(each["name"], each["signal"]) for each in fin["propellers"]] == [
        ("prop", "drive.speed")]
    (radar,) = fin["radars"]
    assert (radar["name"], radar["frame"]) == ("sensor", "body")
    assert radar["position_m"] == pytest.approx([0.0, 0.05, 0.0], abs=1e-12)
    assert fin["parts"] == {"fin": "fin_stbd"}


def test_a_craft_with_no_piece_has_no_piece(tmp_path):
    smallest = Loaded(SMALLEST, tmp_path)
    assert smallest.message()["pieces"] == []
    assert smallest.scene_message()["pieces"] == {}


def test_a_piece_with_no_part_and_no_frame_is_a_piece_with_its_placement(tmp_path):
    # ruling P11: the `+` of the tab strip lists each piece of `craft.pieces`, also a piece
    # with no thing in any tree (`empty`) and a piece with only values (`trim`)
    folder = tmp_path / "craft"
    folder.mkdir()
    (folder / "wing.stations.csv").write_text((GUIDE / "wing.stations.csv").read_text())
    (folder / "trim.yaml").write_text("header:\n  format: 1\n\nvalues:\n  trim_m: 0.1\n")
    (folder / "empty.yaml").write_text("header:\n  format: 1\n")
    top = folder / "top.yaml"
    top.write_text(SMALLEST.read_text()
                   + "\nuse:\n  trim:\n    file: trim.yaml\n    at_m: [0.0, 0.0, 0.0]\n"
                   + "  empty:\n    file: empty.yaml\n    at_m: [0.1, 0.0, 0.0]\n")
    loaded = Loaded(top, tmp_path / "kept")
    message = loaded.message()
    assert [each["use"] for each in message["pieces"]] == ["trim", "empty"]
    empty = piece(message, "empty")
    assert groups(empty["tree"]) == {"piece/empty/s/sources": [],
                                     "piece/empty/s/piece": ["piece/empty/placement"]}
    assert (empty["things"], empty["files"], empty["marks"]) == ({}, ["empty.yaml"], {})
    assert empty["placement"]["offset_m"] == [0.1, 0.0, 0.0]
    scene = loaded.scene_message()["pieces"]["empty"]
    assert (scene["parts"], [frame["name"] for frame in scene["frames"]]) == ({}, ["body"])
    # a piece with only values: its Values group lists the values that it writes
    trim = piece(message, "trim")
    assert groups(trim["tree"]) == {"piece/trim/s/sources": [],
                                    "piece/trim/s/piece": ["piece/trim/placement",
                                                           "piece/trim/values"]}
    assert list(trim["things"]) == ["piece.trim.top.values"]
    assert (trim["placement"]["copies"], trim["placement"]["offset_m"]) == ([], [0.0, 0.0, 0.0])
    assert trim["files"] == ["trim.yaml"]
    scene = loaded.scene_message()["pieces"]["trim"]
    assert (scene["parts"], [frame["name"] for frame in scene["frames"]]) == ({}, ["body"])


def test_a_craft_that_does_not_build_has_each_piece_from_the_text(cat):
    # Review Focus 2: the record `mistake_key` (it includes cat.yaml and its two pieces)
    text = hs.craft.read(MISTAKE_KEY)
    message = craft_message(1, text, None, None, old=False, names=text_names(MISTAKE_KEY, {}))
    assert [each["use"] for each in message["pieces"]] == ["front_strut", "aft"]
    aft = piece(message, "aft")
    built = piece(cat.message(), "aft")
    assert (aft["file"], aft["files"]) == (built["file"], built["files"])
    # the same ids with a craft and without one (the gates of Mesh aside)
    def ids(nodes):
        return {each["id"] for each in walk(nodes) if not each["id"].startswith(
            "piece/aft/mesh/")}
    assert ids(aft["tree"]) == ids(built["tree"])
    assert at(aft["tree"], "piece/aft/mesh")["state"] == "missing"
    assert aft["things"]["piece.aft.rudder"]["names"] == ["rudder_stbd", "rudder_port"]
    assert set(aft["things"]) == set(built["things"])
    # no number: each result of the placement is null
    placement = aft["placement"]
    assert (placement["offset_m"], placement["copies"]) == (None, None)
    for key in ("file", "at_m", "frame", "mirror"):
        assert placement[key]["result"] is None, key
        assert placement[key]["text"] == built["placement"][key]["text"], key
    # front_strut reads z_foil_m: with no craft there is no list of the values that it reads
    assert find(piece(message, "front_strut")["tree"], "piece/front_strut/values") is None
    assert "piece.front_strut.top.values" not in piece(message, "front_strut")["things"]


def test_the_mark_of_a_piece_is_the_copy_as_written_and_a_worse_copy_says_so(cat_mass):
    message = cat_mass.message()
    rows = [dict(row) for row in message["checks"]]
    gate = next(row for row in rows if row["thing"] == "rudder_port")
    gate.update(state="error", mark="fault", message="a test fault")
    # the measures of the parts from a .foil source wait: the craft marks them `busy`
    mark = at(message["tree"], "parts/aft/rudder_stbd")["mark"]
    assert mark == "busy"
    pieces = with_checks(message["pieces"], rows)
    aft = piece({"pieces": pieces}, "aft")
    assert at(aft["tree"], "piece/aft/parts/rudder")["mark"] == mark
    assert aft["marks"]["piece/aft/parts/rudder"] == {
        "mark": mark, "worse": {"copy": "port", "mark": "fault"}}
    assert aft["marks"]["piece/aft/parts"]["worse"] == {"copy": "port", "mark": "fault"}
    # `marks` holds only the nodes with a worse copy; the mark is on the node
    assert "piece/aft/parts/elevator" not in aft["marks"]
    assert at(aft["tree"], "piece/aft/parts/elevator")["mark"] == mark
    assert piece(message, "aft")["marks"] == {}
    assert aft["marks"]["piece/aft/mesh/" + gate["name"]]["worse"] == {
        "copy": "port", "mark": "fault"}
    # a fault of the copy as written is the mark itself
    stbd = next(row for row in rows if row["thing"] == "rudder_stbd")
    stbd.update(state="error", mark="fault", message="a test fault")
    aft = piece({"pieces": with_checks(message["pieces"], rows)}, "aft")
    rudder = at(aft["tree"], "piece/aft/parts/rudder")
    assert (rudder["mark"], rudder["note"]) == ("fault", "a test fault")
    assert "piece/aft/parts/rudder" not in aft["marks"]
    # the marks of the other piece do not change
    assert piece({"pieces": pieces}, "front_strut")["marks"] == {}


def test_a_copy_as_written_with_no_mark_has_a_worse_copy_only_for_a_fault(cat_mass):
    message = cat_mass.message()
    for state, worse in (("good", None), ("waiting", None),
                         ("error", {"copy": "port", "mark": "fault"})):
        rows = [{"name": "normals", "state": state, "mark": None, "value": None,
                 "limit": None, "thing": "rudder_port", "message": "a test row"}]
        aft = piece({"pieces": with_checks(message["pieces"], rows)}, "aft")
        assert at(aft["tree"], "piece/aft/parts/rudder")["mark"] is None, state
        assert aft["marks"].get("piece/aft/parts/rudder", {}).get("worse") == worse, state


def test_an_error_of_the_use_entry_marks_the_placement_of_its_piece():
    texts = {CAT: CAT.read_text().replace("    file: aft.yaml\n",
                                          "    file: aft.yaml\n    colour: red\n")}
    text = hs.craft.read(CAT, texts)
    (error,) = text.errors
    assert error["path"][:2] == ["use", "aft"]
    message = craft_message(1, text, None, None, old=False, names=text_names(CAT, texts))
    placement = at(piece(message, "aft")["tree"], "piece/aft/placement")
    assert (placement["state"], placement["mark"], placement["note"]) == (
        "error", "fault", error["message"])
    assert at(piece(message, "front_strut")["tree"], "piece/front_strut/placement")[
        "state"] == "good"


def test_a_group_in_error_gives_the_index_of_its_first_error_in_the_craft_and_in_each_piece():
    # I1 of the final review (ruling P25): the page reads the error of a group from its node
    aft_file, strut_file = GUIDE / "aft.yaml", GUIDE / "front_strut.yaml"
    texts = {CAT: CAT.read_text().replace("    file: aft.yaml\n",
                                          "    file: aft.yaml\n    colour: red\n"),
             aft_file: aft_file.read_text().replace("    kind: strut\n",
                                                    "    kind: strut\n    colour: blue\n"),
             strut_file: strut_file.read_text() + "colour: green\n"}
    text = hs.craft.read(CAT, texts)
    message = craft_message(1, text, None, None, old=False, names=text_names(CAT, texts))
    errors = message["errors"]

    def index(test):
        (found,) = [k for k, error in enumerate(errors) if test(error)]
        return found

    use = index(lambda error: error["path"][:2] == ["use", "aft"])
    parts = index(lambda error: error["file"] == "aft.yaml")
    strut = index(lambda error: error["file"] == "front_strut.yaml")
    aft = piece(message, "aft")["tree"]
    assert at(aft, "piece/aft/placement")["error"] == use
    assert at(aft, "piece/aft/parts")["error"] == parts
    # no group of aft has the error of the whole file of front_strut
    assert at(aft, "piece/aft/joints")["error"] is None
    assert at(aft, "piece/aft/parts/rudder")["error"] is None  # a group only
    assert at(aft, "piece/aft/mesh")["error"] is None
    # a fault of the whole file of front_strut: each group of its tree but Mesh has it
    assert errors[strut]["path"] == ["colour"]  # a top key: of no one group
    assert strut != 0  # an index in `craft.errors`, not in the errors of the piece
    front = piece(message, "front_strut")["tree"]
    for group in ("placement", "parts", "servos"):
        assert at(front, f"piece/front_strut/{group}")["error"] == strut, group
    assert at(front, "piece/front_strut/mesh")["error"] is None
    # the tree of the craft: the first error of each group
    assert at(message["tree"], "parts")["error"] == min(use, parts)
    assert at(message["tree"], "mesh")["error"] is None


def test_an_error_of_no_one_group_gives_its_index_to_each_group_but_mesh_after_their_own():
    texts = {GUIDE / "aft.yaml": (GUIDE / "aft.yaml").read_text() + "\n  : [\n"}
    text = hs.craft.read(CAT, texts)
    message = craft_message(1, text, None, None, old=False, names=text_names(CAT, texts))
    heads = [error["path"][:1] for error in message["errors"]]
    whole, own = heads.index([]), heads.index(["references"])  # the YAML error has no path
    assert whole < own
    tree = message["tree"]
    assert at(tree, "references")["error"] == own
    assert at(tree, "parts")["error"] == whole
    assert at(tree, "values")["error"] == whole
    assert at(tree, "mesh")["error"] is None
    # the record mistake_key: the one error is of Parts
    mistake = hs.craft.read(MISTAKE_KEY)
    tree = craft_message(1, mistake, None, None, old=False,
                         names=text_names(MISTAKE_KEY, {}))["tree"]
    assert (at(tree, "parts")["error"], at(tree, "values")["error"]) == (0, None)


def test_after_a_failed_load_the_mesh_of_a_piece_says_what_the_mesh_of_the_craft_says():
    needs = hs.NeedsKept("a test needs a kept cut", data={"kind": "step_cut"})
    message = craft_message(1, hs.craft.read(CAT), None, None, old=False,
                            names=text_names(CAT, {}), needs=needs)
    assert at(piece(message, "aft")["tree"], "piece/aft/mesh")["note"] == NEEDS_NOTE
    out = final_craft(message, [], [Outcome("load", "", "failed", "a test fault")])
    assert at(out["tree"], "mesh")["note"] == NO_CUT_NOTE
    for each in out["pieces"]:
        assert at(each["tree"], f"piece/{each['use']}/mesh")["note"] == NO_CUT_NOTE


def test_the_things_of_the_craft_and_of_a_text_pass_agree(cat):
    # the written names of the craft things come from the names of the build or of the text
    built = things(cat.text, names_of(cat.craft))
    text = things(cat.text, text_names(CAT, {}))
    assert {k: (v["written"], v["in_piece"]) for k, v in built.items()} == {
        k: (v["written"], v["in_piece"]) for k, v in text.items()}
