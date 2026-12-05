"""The maker: the first part of a picture of a craft file (the load, the documents, the drawn
surface), in the test process on a copy of the small craft."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import anyio
import numpy as np
import pytest
from hydrosandbox_studio import worker as worker_module
from hydrosandbox_studio.maker import Maker
from hydrosandbox_studio.testing import SMALL, copied
from hydrosandbox_studio.worker import Worker

import hydrosandbox as hs
import hydrosandbox.cad.solid_file

PART_1 = ["picture", "code", "craft", "tree", "params", "scene"]
KEYS = {"body", "wing", "strut", "stay", "pod", "prop", "ballast", "radar", "flaps.flap",
        "frames.rake", "actuators.rake", "references.hull", "files.hull.stl", "solve"}
ARRAYS = [("loft_points", "f4"), ("loft_triangles", "u4"), ("loft_station", "u4"),
          ("outline_points", "f4"), ("outline_starts", "u4")]


@pytest.fixture
def small(tmp_path):
    return copied(SMALL, tmp_path)


def made(craft_file):
    """A maker on `craft_file` with a store in memory, and the list of what it sends."""
    sent = []
    return Maker(craft_file, hs.Store(), lambda header, frames: sent.append((header, frames))), \
        sent


def picture(maker, sent, number, cause="file", **options):
    """The messages of the picture `number` (`sent` is emptied first)."""
    sent.clear()
    maker.picture(number, cause=cause, **options)
    return list(sent)


def types(messages):
    return [header["type"] for header, _ in messages]


def one(messages, kind):
    found = [header for header, _ in messages if header["type"] == kind]
    assert len(found) == 1, (kind, types(messages))
    return found[0]


def line_of(craft_file, text):
    """The first line of `craft_file` that holds `text`."""
    lines = craft_file.read_text().splitlines()
    return next(k for k, line in enumerate(lines, 1) if text in line)


def plain(value):
    """True when `value` holds plain JSON values only (no numpy scalar, no tuple)."""
    if isinstance(value, dict):
        return all(isinstance(k, str) and plain(v) for k, v in value.items())
    if isinstance(value, list):
        return all(plain(each) for each in value)
    return value is None or type(value) in (str, int, float, bool)


def rows(thing):
    return {row["label"]: row["text"] for row in thing["rows"]}


def walk(nodes):
    for each in nodes:
        yield each
        yield from walk(each["children"])


def node(nodes, id):
    """The node `id` of `nodes` or below them."""
    found = [each for each in walk(nodes) if each["id"] == id]
    assert len(found) == 1, id
    return found[0]


def test_the_first_picture_sends_part_1_in_order(small):
    maker, sent = made(small)
    messages = picture(maker, sent, 1, cause="open", files=["hull.stl"])
    scene = one(messages, "scene")
    names = [part["name"] for part in scene["parts"]]
    assert names == ["wing", "strut", "stay", "pod"]
    assert types(messages) == [*PART_1, *["part"] * 4, "picture"]
    assert [header["name"] for header, _ in messages if header["type"] == "part"] == names
    first, last = messages[0][0], messages[-1][0]
    assert first == {"type": "picture", "picture": 1, "state": "loading", "cause": "open",
                     "files": ["hull.stl"]}
    assert last == {**first, "state": "shape"}
    for header, frames in messages:
        assert plain(header) and json.dumps(header, allow_nan=False)
        assert all(type(frame) is bytes for frame in frames)
    code = one(messages, "code")
    assert code == {"type": "code", "file": "small.py", "text": small.read_text(),
                    "digest": hashlib.sha256(small.read_bytes()).hexdigest()}
    assert [part["digest"] for part in scene["parts"]] == [
        header["digest"] for header, _ in messages if header["type"] == "part"]
    assert scene["solve_is_display"] is False
    assert scene["mass"]["body"]["mass_kg"] == 12.0
    assert scene["mass"]["total"]["mass_kg"] == 14.0  # the body and the ballast


def test_the_things_have_their_keys_lines_and_rows(small):
    maker, sent = made(small)
    craft = one(picture(maker, sent, 1), "craft")
    assert (craft["picture"], craft["name"], craft["set"]) == (1, "small", None)
    things = craft["things"]
    assert set(things) == KEYS
    for key, constructor in (("wing", "hs.Foil("), ("flaps.flap", "hs.Flap("),
                             ("frames.rake", "hs.Joint("), ("actuators.rake", "hs.FirstOrder("),
                             ("references.hull", "hs.Reference("), ("body", "hs.Body("),
                             ("solve", "hs.Solve(")):
        assert things[key]["line"] == line_of(small, constructor), key
    assert "12 kg" in rows(things["body"]).values()
    # a flap given by eta: the row "span" says its place; "place on the span" is only for a flap
    # given in metres (the records of the MiniPOC have it)
    assert rows(things["flaps.flap"])["span"] == "eta 0.6 to 1"
    assert "place on the span" not in rows(things["flaps.flap"])
    for thing in things.values():
        assert set(thing) == {"kind", "label", "line", "rows"}
        assert thing["rows"] and all(set(row) == {"label", "text"} for row in thing["rows"])
    assert [(each["shown"], each["kind"]) for each in craft["files"]] == [
        ("hull.stl", "reference")]
    entry = craft["files"][0]
    assert entry["path"] == str(small.with_name("hull.stl"))
    assert entry["sha256"] == hashlib.sha256(small.with_name("hull.stl").read_bytes()).hexdigest()
    assert (entry["parts"], entry["references"]) == ([], ["hull"])


def test_the_tree_has_its_sections_and_groups(small):
    maker, sent = made(small)
    nodes = one(picture(maker, sent, 1), "tree")["nodes"]
    assert [(each["id"], each["label"]) for each in nodes] == [
        ("s/sources", "SOURCES"), ("s/craft", "CRAFT"), ("s/solve", "SOLVE"),
        ("s/results", "RESULTS")]
    sources, craft, solve, results = nodes
    assert [each["id"] for each in sources["children"]] == ["files/hull.stl"]
    hull = sources["children"][0]
    assert (hull["thing"], hull["built"], hull["shows"]) == (
        "files.hull.stl", False, ["references.hull"])
    assert [each["id"] for each in craft["children"]] == [
        "mass", "foils", "struts", "pods", "propulsion", "sensors", "joints", "actuators"]
    assert [each["thing"] for each in node(nodes, "mass")["children"]] == ["body", "ballast"]
    wing = node(node(nodes, "foils")["children"], "foils/wing")
    assert [(each["thing"], each["inside"]) for each in wing["children"]] == [
        ("flaps.flap", "flaps.flap")]
    assert [each["thing"] for each in node(nodes, "struts")["children"]] == ["strut", "stay"]
    assert [each["thing"] for each in node(nodes, "joints")["children"]] == ["frames.rake"]
    assert [each["thing"] for each in node(nodes, "actuators")["children"]] == [
        "actuators.rake"]
    assert [each["id"] for each in solve["children"]] == ["settings", "mesh", "checks",
                                                          "tables"]
    assert node(nodes, "settings")["thing"] == "solve"
    assert node(nodes, "mesh")["state"] == node(nodes, "checks")["state"] == "waiting"
    found = node(nodes, "results")
    assert [each["id"] for each in results["children"]] == ["results"]
    assert found["state"] == "missing" and found["note"].startswith("no store folder")
    fields = {"id", "label", "state", "note", "count", "thing", "icon", "mark", "inside",
              "group", "gate", "built", "shows", "children"}

    def check(each):
        assert set(each) == fields, each["id"]
        for child in each["children"]:
            check(child)

    for each in nodes:
        check(each)


def test_each_part_has_five_arrays_and_the_points_of_the_core(small):
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    loaded = hs.load(small)
    expected = hs.export.shape_scene(loaded.craft, loaded.solve)
    for (header, frames), part in zip(
            [m for m in messages if m[0]["type"] == "part"], expected.parts, strict=True):
        assert [(each["name"], each["dtype"]) for each in header["arrays"]] == ARRAYS
        assert header["digest"] == expected.part_ids[part.name]
        assert [len(frame) for frame in frames] == [
            4 * int(np.prod(each["shape"])) for each in header["arrays"]]
        points = np.frombuffer(frames[0], "<f4").reshape(header["arrays"][0]["shape"])
        np.testing.assert_array_equal(points, part.loft_points.astype("<f4"))


def test_the_params_of_a_craft_file_with_no_params_file(small):
    maker, sent = made(small)
    params = one(picture(maker, sent, 1), "params")
    assert params == {
        "type": "params", "picture": 1, "file": "small.params.json", "exists": False,
        "digest": None, "use": None, "sets": [], "refused": None,
        "parameters": [
            {"name": "mass_kg", "value": 12.0, "low": 8.0, "high": 20.0, "written": 12.0,
             "line": line_of(small, '"mass_kg"')},
            {"name": "twist_deg", "value": 0.0, "low": -3.0, "high": 3.0, "written": 0.0,
             "line": line_of(small, '"twist_deg"')}]}


def test_a_second_picture_sends_only_what_changed(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    assert types(picture(maker, sent, 2)) == ["picture", "craft", "tree", "params", "scene",
                                              "picture"]
    hs.write_params(small, hs.ParamSets({"heavy": {"mass_kg": 13.0}}, use="heavy"))
    messages = picture(maker, sent, 3, cause="param")
    assert "part" not in types(messages) and "code" not in types(messages)
    craft = one(messages, "craft")
    assert craft["set"] == "heavy" and "13 kg" in rows(craft["things"]["body"]).values()
    params = one(messages, "params")
    assert (params["exists"], params["use"], params["sets"]) == (True, "heavy", ["heavy"])
    assert params["digest"] == hashlib.sha256(
        small.with_name("small.params.json").read_bytes()).hexdigest()
    small.write_text(small.read_text().replace('"twist_deg", 0.0', '"twist_deg", 1.0'))
    messages = picture(maker, sent, 4)
    assert [header["name"] for header, _ in messages if header["type"] == "part"] == ["wing"]
    assert one(messages, "code")["text"] == small.read_text()
    assert messages[-1][0]["state"] == "shape"


def test_a_syntax_error_gives_its_line_and_the_good_text_gives_the_shape(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    good = small.read_text()
    line = line_of(small, "ballast = ")
    lines = good.splitlines(keepends=True)
    small.write_text("".join([*lines[:line - 1], "    ballast = = 2\n", *lines[line:]]))
    messages = picture(maker, sent, 2)
    assert types(messages) == ["picture", "code", "error", "params", "picture"]
    error = one(messages, "error")
    assert (error["picture"], error["kind"], error["file"], error["line"]) == (
        2, "InvalidDefinition", "small.py", line)
    assert messages[-1][0]["state"] == "failed"
    assert [each["name"] for each in one(messages, "params")["parameters"]] == [
        "mass_kg", "twist_deg"]  # those of the last good picture
    small.write_text(good)
    messages = picture(maker, sent, 3)
    assert types(messages) == [*PART_1, "picture"] and messages[-1][0]["state"] == "shape"


@pytest.mark.anyio
async def test_a_craft_over_the_memory_limit_gives_its_error_and_ends_the_process(small):
    text = small.read_text()
    small.write_text(text.replace("    mass_kg = p.number(",
                                  "    bytearray(16 * 2**30)\n    mass_kg = p.number("))
    worker = Worker(small)
    try:
        events = []
        with anyio.fail_after(20.0):
            async for event in worker.events():
                events.append(event)
                if event[0] == "ready" and len(events) == 1:
                    worker.picture(1, cause="open")
                elif event[0] == "ready":
                    break
        assert [kind for kind, _ in events] == ["ready", "message", "message", "message",
                                                "ended", "ready"]
        headers = [value[0] for kind, value in events if kind == "message"]
        assert [header["type"] for header in headers] == ["picture", "code", "error"]
        assert headers[2]["kind"] == "MemoryError" and "--memory-gb" in headers[2]["message"]
        assert headers[2]["line"] == line_of(small, "bytearray(")
        assert events[4][1]["cause"] == "memory"
    finally:
        worker.close()


def test_a_change_of_the_solid_files_forgets_the_cuts_and_a_solid_part_has_a_cut_job(
        small, monkeypatch):
    digest = {"sha256": "a" * 64}
    step = small.with_name("wing.step")

    def outside_files(craft):
        return (hs.OutsideFile(step, digest["sha256"], "solid_file", ("wing",), ()),)

    forgotten = []
    monkeypatch.setattr(hs, "outside_files", outside_files)
    monkeypatch.setattr(hydrosandbox.cad.solid_file, "forget", lambda: forgotten.append(1))
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    jobs = [header for header, _ in messages if header["type"] == "job"]
    assert [(job["id"], job["name"], job["state"], job["thing"]) for job in jobs] == [
        (1001, "cut wing", "running", "wing"), (1001, "cut wing", "done", "wing")]
    assert re.match(r"no store folder: the cuts are made again at each start", jobs[0]["message"])
    # the cut runs before each document of the picture: a failed cut leaves the picture before
    assert types(messages) == ["picture", "code", "job", "craft", "tree", "params", "scene",
                               *["part"] * 4, "job", "picture"]
    messages = picture(maker, sent, 2)
    assert "job" not in types(messages) and forgotten == []
    digest["sha256"] = "b" * 64
    messages = picture(maker, sent, 3)
    assert forgotten == [1] and [header["id"] for header, _ in messages
                                 if header["type"] == "job"] == [3001, 3001]
    # another sampling of the solve cuts the same file again: the job shows it
    small.write_text(small.read_text().replace("hs.Solve(dt_s=0.005,",
                                               "hs.Solve(solid_tolerance=0.002, dt_s=0.005,"))
    messages = picture(maker, sent, 4)
    assert [header["id"] for header, _ in messages if header["type"] == "job"] == [4001, 4001]
    maker.close()
    assert forgotten == [1, 1]


def test_a_craft_file_that_changes_the_folder_or_the_path_changes_nothing_after(
        small, tmp_path, monkeypatch):
    monkeypatch.chdir(small.parent)
    maker, sent = made(Path(small.name))  # a relative path
    folder, path = os.getcwd(), list(sys.path)
    text = small.read_text()
    small.write_text(text.replace(
        "    mass_kg = p.number(",
        f"    import os, sys\n    os.chdir({str(tmp_path)!r})\n"
        "    sys.path.insert(0, 'nowhere')\n    mass_kg = p.number(", 1))
    assert picture(maker, sent, 1)[-1][0]["state"] == "shape"
    assert (os.getcwd(), sys.path) == (folder, path)
    assert picture(maker, sent, 2)[-1][0]["state"] == "shape"
    assert (os.getcwd(), sys.path) == (folder, path)


@pytest.mark.parametrize(("statement", "name"), [("sys.exit(3)", "SystemExit"),
                                               ("raise KeyboardInterrupt", "KeyboardInterrupt")])
def test_a_craft_file_that_ends_the_process_gives_an_error_and_the_process_stays(
        small, statement, name):
    maker, sent = made(small)
    good = small.read_text()
    small.write_text(good.replace("    mass_kg = p.number(",
                                  f"    import sys\n    {statement}\n    mass_kg = p.number(", 1))
    messages = picture(maker, sent, 1)
    assert types(messages) == ["picture", "code", "error", "params", "picture"]
    error = one(messages, "error")
    assert error["line"] == line_of(small, statement) and error["file"] == "small.py"
    assert error["kind"] == "InvalidDefinition"
    assert name in error["message"] and "a craft file must not end the process" in error["message"]
    small.write_text(good)
    assert picture(maker, sent, 2)[-1][0]["state"] == "shape"


def test_a_sigterm_of_the_server_still_ends_the_picture(small, monkeypatch):
    monkeypatch.setattr(worker_module, "STOPPING", True)
    text = small.read_text()
    small.write_text(text.replace("    mass_kg = p.number(",
                                  "    raise SystemExit(143)\n    mass_kg = p.number(", 1))
    maker, _ = made(small)
    with pytest.raises(SystemExit):
        maker.picture(1, cause="open")


def test_a_fault_of_the_studio_says_what_to_do(small, monkeypatch):
    from hydrosandbox_studio import documents

    def fault(*args):
        raise ValueError("a fault")

    monkeypatch.setattr(documents, "things", fault)
    maker, sent = made(small)
    error = one(picture(maker, sent, 1), "error")
    assert error["kind"] == "InternalError"
    assert error["message"].endswith("the log of the server has the traceback; report it")


def test_the_rows_of_a_pod_and_of_an_actuator_have_their_units(small):
    small.write_text(small.read_text().replace("stations=((0.0, 0.01), (0.1, 0.03)",
                                               "stations=((0.05, 0.01), (0.1, 0.03)"))
    maker, sent = made(small)
    things = one(picture(maker, sent, 1), "craft")["things"]
    assert rows(things["pod"])["length"] == "0.35 m"
    assert rows(things["actuators.rake"])["command limits"] == "-5 to 5 deg"


def test_a_failure_of_the_drawn_surface_sends_no_document_of_the_failed_picture(
        small, monkeypatch):
    maker, sent = made(small)
    picture(maker, sent, 1)
    real = hs.export.shape_scene

    def shape_scene(*args, **options):
        raise hs.InvalidDefinition("a test fault of the drawn surface")

    monkeypatch.setattr(hs.export, "shape_scene", shape_scene)
    good = small.read_text()
    small.write_text(good.replace('"mass_kg", 12.0', '"mass_kg", 13.0'))
    messages = picture(maker, sent, 2)
    # the code that failed, the error, the parameters of the file of now (so that the card
    # can change the value or the set that broke the shape), and no other document
    assert types(messages) == ["picture", "code", "error", "params", "picture"]
    assert one(messages, "error")["message"] == "a test fault of the drawn surface"
    assert [each["value"] for each in one(messages, "params")["parameters"]] == [13.0, 0.0]
    assert messages[-1][0]["state"] == "failed"
    monkeypatch.setattr(hs.export, "shape_scene", real)
    messages = picture(maker, sent, 3)
    assert types(messages) == ["picture", "craft", "tree", "params", "scene", "picture"]


def test_a_load_error_after_a_failed_shape_keeps_the_values_of_the_last_load(
        small, monkeypatch):
    # the value that broke the shape stays in the parameters card after a syntax error
    maker, sent = made(small)
    picture(maker, sent, 1)

    def shape_scene(*args, **options):
        raise hs.InvalidDefinition("a test fault of the drawn surface")

    monkeypatch.setattr(hs.export, "shape_scene", shape_scene)
    hs.write_params(small, hs.ParamSets({"heavy": {"mass_kg": 13.0}}, use="heavy"))
    values = [each["value"] for each in one(picture(maker, sent, 2), "params")["parameters"]]
    assert values == [13.0, 0.0]
    small.write_text(small.read_text() + "\nx = (\n")
    messages = picture(maker, sent, 3)
    assert one(messages, "error")["kind"] == "InvalidDefinition"
    assert [each["value"] for each in one(messages, "params")["parameters"]] == [13.0, 0.0]


def test_a_failed_picture_does_not_change_the_set_of_the_solid_files(small, monkeypatch):
    digest = {"sha256": "a" * 64}
    step = small.with_name("wing.step")

    def outside_files(craft):
        return (hs.OutsideFile(step, digest["sha256"], "solid_file", ("wing",), ()),)

    forgotten = []
    real = hs.export.shape_scene
    monkeypatch.setattr(hs, "outside_files", outside_files)
    monkeypatch.setattr(hydrosandbox.cad.solid_file, "forget", lambda: forgotten.append(1))
    maker, sent = made(small)
    picture(maker, sent, 1)

    def shape_scene(*args, **options):
        raise hs.InvalidDefinition("a test fault of the drawn surface")

    monkeypatch.setattr(hs.export, "shape_scene", shape_scene)
    digest["sha256"] = "b" * 64
    assert picture(maker, sent, 2)[-1][0]["state"] == "failed"
    assert forgotten == [1]
    monkeypatch.setattr(hs.export, "shape_scene", real)
    digest["sha256"] = "a" * 64  # the files of the last good picture again
    assert picture(maker, sent, 3)[-1][0]["state"] == "shape"
    assert forgotten == [1]
