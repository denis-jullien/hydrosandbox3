"""The messages of the picture: plain functions from the results of the core to documents."""

import json
from pathlib import Path

import numpy as np
import pytest
from hydrosandbox_studio.craft import checks, names_of, places, things
from hydrosandbox_studio.messages import craft_message
from hydrosandbox_studio.picture import text_names
from hydrosandbox_studio.scene import frames_of, part_message, scene_message
from hydrosandbox_studio.tree import DISPLAY_NOTE, tree

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
TWIN = ROOT / "tests" / "craft" / "data" / "twin" / "twin.yaml"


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
def minipoc(tmp_path_factory):
    return Loaded(MINIPOC, tmp_path_factory.mktemp("kept"))


@pytest.fixture(scope="module")
def twin(tmp_path_factory):
    return Loaded(TWIN, tmp_path_factory.mktemp("kept"))


def node(nodes, *labels):
    """The node at the path of labels."""
    current = {"children": nodes}
    for label in labels:
        found = [each for each in current["children"] if each["label"] == label]
        assert found, f"no node {label!r} in {[each['label'] for each in current['children']]}"
        current = found[0]
    return current


def test_the_tree_has_the_seven_steps_in_the_order_of_the_work(cat):
    labels = [each["label"] for each in tree(cat.text, cat.craft, cat.report)]
    assert labels == ["Sources", "References", "Values", "Parts", "Frames", "Mesh", "Checks"]


def test_a_placed_piece_is_a_group_with_its_copies(minipoc):
    aft = node(tree(minipoc.text, minipoc.craft, minipoc.report), "Parts", "aft")
    assert {child["thing"] for child in aft["children"]} >= {"rudder_stbd", "rudder_port"}
    assert aft["thing"] is None and aft["count"] == 4


def test_each_thing_of_the_tree_is_a_thing_and_each_id_is_unique(minipoc):
    found = things(minipoc.text, names_of(minipoc.craft))
    ids = []

    def walk(nodes):
        for each in nodes:
            ids.append(each["id"])
            assert each["thing"] is None or each["thing"] in found, each
            walk(each["children"])

    walk(tree(minipoc.text, minipoc.craft, minipoc.report))
    assert len(ids) == len(set(ids))


def test_under_frames_each_frame_has_its_child_frames_and_its_parts(minipoc):
    nodes = tree(minipoc.text, minipoc.craft, minipoc.report)
    rake = node(nodes, "Frames", "body", "aft_yaw_port", "aft_rake_port")
    assert [c["thing"] for c in rake["children"]] == ["rudder_port", "elevator_port"]
    assert rake["thing"] == "frames.aft_rake_port" and rake["note"] == "revolute"
    assert node(nodes, "Frames")["count"] == 5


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
    message = scene_message(1, cat.scene, hashes)
    assert [p["hash"] for p in message["parts"]] == [hashes[p.name] for p in cat.scene.parts]
    assert message["frames"][0]["name"] == "body" and message["frames"][0]["parent"] is None
    json.dumps(message, allow_nan=False)
    foil = next(p for p in message["parts"] if p["name"] == "front_foil")
    assert len(foil["end_faces"]) == 2 and all(foil["end_faces"])


def test_a_measure_that_waits_is_a_check_that_waits(minipoc):
    rows = checks(minipoc.craft, minipoc.report)
    n = len(minipoc.craft.waiting)
    assert n == 7
    assert [r["state"] for r in rows if r["name"] == "source_position"] == ["waiting"] * n
    assert node(tree(minipoc.text, minipoc.craft, minipoc.report), "Checks")["state"] == "waiting"


def test_a_craft_with_no_mesh_key_says_display_plan(twin):
    assert node(tree(twin.text, twin.craft, twin.report), "Mesh")["note"] == DISPLAY_NOTE
    assert DISPLAY_NOTE == "display plan: the file has no `mesh` key"


def test_a_failed_gate_is_a_check_with_its_value(twin):
    rows = checks(twin.craft, twin.report)
    failed = [r for r in rows if r["state"] == "error"]
    assert {r["name"] for r in failed} == {"step_ratio"}
    assert {r["thing"] for r in failed} == {"elevator_stbd", "elevator_port"}
    assert all(r["value"] == pytest.approx(2.7248, abs=1e-4) for r in failed)
    checks_node = node(tree(twin.text, twin.craft, twin.report), "Checks")
    assert checks_node["state"] == "error"
    children = checks_node["children"]
    assert len(children) == len(rows)  # a child for each row, the failed rows first
    assert [c["thing"] for c in children[:2]] == ["elevator_stbd", "elevator_port"]
    assert [c["state"] for c in children[:3]] == ["error", "error", "good"]
    assert children[0]["note"].startswith(f"value {failed[0]['value']!r}, limit ")


def test_a_craft_message_is_valid_json_with_no_absolute_path(minipoc):
    message = craft_message(3, minipoc.text, minipoc.craft, minipoc.report, old=False)
    text = json.dumps(message, allow_nan=False)
    assert str(ROOT) not in text
    assert message["vessel"]["id"] == minipoc.craft.vessel.id and message["errors"] == []


def test_a_text_error_gives_its_place_and_marks_its_step():
    text = hs.craft.read(ROOT / "tests" / "craft" / "data" / "guide" / "mistake_key.yaml")
    message = craft_message(1, text, None, None, old=False)
    assert message["errors"] == [{
        "kind": "UnknownKey", "message": text.errors[0]["message"], "file": "mistake_key.yaml",
        "line": 8, "column": 5, "path": ["parts", "front_foil", "symetric"],
        "step": "Parts"}]
    states = {each["label"]: each["state"] for each in message["tree"]}
    assert states == {"Sources": "good", "References": "missing", "Values": "good",
                      "Parts": "error", "Frames": "good", "Mesh": "missing",
                      "Checks": "missing"}
    assert message["things"] == {} and message["checks"] == []


def test_an_error_of_the_build_has_its_place_without_the_path_of_the_machine():
    top = ROOT / "tests" / "craft" / "data" / "guide" / "mistake_upper.yaml"
    with pytest.raises(hs.HsError) as raised:
        hs.craft.load(top)
    message = craft_message(1, raised.value.text, None, None, old=False, failure=raised.value)
    (error,) = message["errors"]
    assert (error["kind"], error["file"], error["line"]) == ("InvalidGeometry",
                                                            "mistake_upper.yaml", 7)
    assert error["message"].startswith("the foil `wing`")
    assert node(message["tree"], "Parts")["state"] == "error"
    assert error["step"] == "Parts"  # an error of the build is of Parts


def _ids(nodes):
    """The id and the note of each node under `nodes`, by id."""
    found = {}
    for each in nodes:
        found[each["id"]] = each["note"]
        found.update(_ids(each["children"]))
    return found


def test_a_text_error_keeps_the_ids_and_the_notes_of_the_parts_and_the_frames(cat):
    # The page keeps its open nodes by id across a text error (an unsaved text with a typo).
    texts = {CAT: CAT.read_text().replace("    symmetric: true", "    symetric: true")}
    text = hs.craft.read(CAT, texts)
    assert [error["kind"] for error in text.errors] == ["UnknownKey"]
    message = craft_message(1, text, None, None, old=False, names=text_names(CAT, texts))
    good = tree(cat.text, cat.craft, cat.report)
    for step in ("Parts", "Frames"):
        broken, built = _ids(node(message["tree"], step)["children"]), _ids(
            node(good, step)["children"])
        assert broken and set(broken) <= set(built), step
        if step == "Parts":
            assert broken == {key: built[key] for key in broken}  # the same notes
    assert node(message["tree"], "Parts", "aft")["note"] == "piece aft.yaml"
    assert set(message["things"]) == set(things(cat.text, names_of(cat.craft)))


def test_checks_are_missing_when_the_mesh_did_not_run_also_when_measures_wait(minipoc):
    assert minipoc.craft.waiting
    assert node(tree(minipoc.text, minipoc.craft, None), "Checks")["state"] == "missing"
