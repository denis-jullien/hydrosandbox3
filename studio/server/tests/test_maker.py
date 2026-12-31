"""The maker: the first part of a picture of a craft file (the load, the documents, the drawn
surface), in the test process on a copy of the small craft."""

import calendar
import hashlib
import json
import multiprocessing
import os
import re
import subprocess
import sys
import time
import warnings
from pathlib import Path

import anyio
import numpy as np
import pytest
from hydrosandbox_studio import documents
from hydrosandbox_studio import worker as worker_module
from hydrosandbox_studio.maker import SETTLE_S, Maker, _loop
from hydrosandbox_studio.testing import SMALL, copied
from hydrosandbox_studio.worker import Worker

import hydrosandbox as hs
import hydrosandbox.cad.solid_file
import hydrosandbox.project.status
import hydrosandbox.store
from hydrosandbox.mesh.solve import ENGINES
from hydrosandbox.solver.layout import layout
from hydrosandbox.store import key_of

PART_1 = ["picture", "craft", "tree", "params", "scene"]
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


def shape_part(messages):
    """The messages of a picture up to its `picture` `shape` (the first part)."""
    end = next(k for k, (header, _) in enumerate(messages)
               if header["type"] == "picture" and header["state"] == "shape")
    return messages[:end + 1]


def second_part(messages):
    """The messages of a picture after its `picture` `shape` (the second part)."""
    return messages[len(shape_part(messages)):]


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
    messages = shape_part(picture(maker, sent, 1, cause="open", files=["hull.stl"]))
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
    assert one(messages, "craft")["code"] == hashlib.sha256(small.read_bytes()).hexdigest()
    assert [part["digest"] for part in scene["parts"]] == [
        header["digest"] for header, _ in messages if header["type"] == "part"]
    assert scene["solve_is_display"] is False
    assert scene["mass"]["body"]["mass_kg"] == 12.0
    assert scene["mass"]["total"]["mass_kg"] == 14.0  # the body and the ballast


def test_the_craft_names_the_digest_of_the_text_that_it_was_made_from(small, monkeypatch):
    maker, sent = made(small)
    first = picture(maker, sent, 1)
    digest = hashlib.sha256(small.read_bytes()).hexdigest()
    assert one(first, "craft")["code"] == digest
    # the same bytes: the craft names the same text
    again = picture(maker, sent, 2)
    assert one(again, "craft")["code"] == digest
    # a save that lands while hs.load runs (after the read of the bytes): the maker loads
    # again, so the craft is of the text of the save
    new = small.read_text().replace('p.number("mass_kg", 12.0,', 'p.number("mass_kg", 13.0,')
    real = hs.load

    def load(path, *args, **options):
        if small.read_text() != new:
            small.write_text(new)
        return real(path, *args, **options)

    monkeypatch.setattr(hs, "load", load)
    messages = picture(maker, sent, 3)
    saved_digest = hashlib.sha256(new.encode()).hexdigest()
    assert one(messages, "craft")["code"] == saved_digest
    assert one(messages, "scene")["mass"]["body"]["mass_kg"] == 13.0


def test_a_flap_with_a_lift_effect_shows_it(small):
    maker, sent = made(small)
    assert "lift effect" not in rows(one(picture(maker, sent, 1), "craft")["things"]["flaps.flap"])
    small.write_text(small.read_text().replace("eta=(0.6, 1.0)", "eta=(0.6, 1.0), lift_effect=0.9"))
    flap = one(picture(maker, sent, 2), "craft")["things"]["flaps.flap"]
    assert rows(flap)["lift effect"] == "0.9 of a sealed flap"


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
        assert set(thing) == {"kind", "label", "line", "rows", "moves"}
        assert thing["rows"] and all(set(row) == {"label", "text"} for row in thing["rows"])
    assert [(each["shown"], each["kind"]) for each in craft["files"]] == [
        ("hull.stl", "reference")]
    entry = craft["files"][0]
    assert entry["path"] == str(small.with_name("hull.stl"))
    assert entry["sha256"] == hashlib.sha256(small.with_name("hull.stl").read_bytes()).hexdigest()
    assert (entry["parts"], entry["references"]) == ([], ["hull"])


def test_the_tree_has_its_sections_and_groups(small):
    maker, sent = made(small)
    nodes = one(shape_part(picture(maker, sent, 1)), "tree")["nodes"]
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
    # the rows of the mesh and of the checks select their group; they wait for the mesh job
    assert node(nodes, "mesh")["state"] == node(nodes, "checks")["state"] == "waiting"
    assert (node(nodes, "mesh")["group"], node(nodes, "checks")["group"]) == ("mesh", "checks")
    assert node(nodes, "checks")["children"] == []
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
    assert types(shape_part(picture(maker, sent, 2))) == ["picture", "craft", "tree", "params",
                                                          "scene", "picture"]
    hs.write_params(small, hs.ParamSets({"heavy": {"mass_kg": 13.0}}, use="heavy"))
    messages = picture(maker, sent, 3, cause="param")
    assert "part" not in types(messages)
    craft = one(messages, "craft")
    assert craft["set"] == "heavy" and "13 kg" in rows(craft["things"]["body"]).values()
    params = one(messages, "params")
    assert (params["exists"], params["use"], params["sets"]) == (True, "heavy", ["heavy"])
    assert params["digest"] == hashlib.sha256(
        small.with_name("small.params.json").read_bytes()).hexdigest()
    small.write_text(small.read_text().replace('"twist_deg", 0.0', '"twist_deg", 1.0'))
    messages = shape_part(picture(maker, sent, 4))
    assert [header["name"] for header, _ in messages if header["type"] == "part"] == ["wing"]
    assert one(messages, "craft")["code"] == hashlib.sha256(small.read_bytes()).hexdigest()
    assert messages[-1][0]["state"] == "shape"


def test_a_syntax_error_gives_its_line_and_the_good_text_gives_the_shape(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    good = small.read_text()
    line = line_of(small, "ballast = ")
    lines = good.splitlines(keepends=True)
    failed = "".join([*lines[:line - 1], "    ballast = = 2\n", *lines[line:]])
    small.write_text(failed)
    messages = picture(maker, sent, 2)
    assert types(messages) == ["picture", "error", "params", "picture"]
    error = one(messages, "error")
    assert (error["picture"], error["kind"], error["file"], error["line"]) == (
        2, "InvalidDefinition", "small.py", line)
    assert error["code"] == hashlib.sha256(failed.encode()).hexdigest()
    # the words name the file as the page shows it: no folder of the craft file
    assert error["message"].startswith(f"craft file small.py, line {line}: ")
    assert str(small.parent) not in error["message"]
    assert messages[-1][0]["state"] == "failed"
    assert [each["name"] for each in one(messages, "params")["parameters"]] == [
        "mass_kg", "twist_deg"]  # those of the last good picture
    small.write_text(good)
    messages = shape_part(picture(maker, sent, 3))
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
        assert [kind for kind, _ in events] == ["ready", "message", "message", "ended",
                                                "ready"]
        headers = [value[0] for kind, value in events if kind == "message"]
        assert [header["type"] for header in headers] == ["picture", "error"]
        assert headers[1]["kind"] == "MemoryError" and "--memory-gb" in headers[1]["message"]
        assert headers[1]["line"] == line_of(small, "bytearray(")
        assert headers[1]["code"] == hashlib.sha256(small.read_bytes()).hexdigest()
        assert events[3][1]["cause"] == "memory"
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
    messages = shape_part(picture(maker, sent, 1))
    jobs = [header for header, _ in messages if header["type"] == "job"]
    assert [(job["id"], job["name"], job["state"], job["thing"]) for job in jobs] == [
        (1001, "cut wing", "running", "wing"), (1001, "cut wing", "done", "wing")]
    assert re.match(r"no store folder: the cuts are made again at each start", jobs[0]["message"])
    # the cut runs before each document of the picture: a failed cut leaves the picture before
    assert types(messages) == ["picture", "job", "craft", "tree", "params", "scene",
                               *["part"] * 4, "job", "picture"]
    messages = shape_part(picture(maker, sent, 2))
    assert "job" not in types(messages) and forgotten == []
    digest["sha256"] = "b" * 64
    messages = shape_part(picture(maker, sent, 3))
    assert forgotten == [1] and [header["id"] for header, _ in messages
                                 if header["type"] == "job"] == [3001, 3001]
    # another sampling of the solve cuts the same file again: the job shows it
    small.write_text(small.read_text().replace("hs.Solve(dt_s=0.005,",
                                               "hs.Solve(solid_tolerance=0.002, dt_s=0.005,"))
    messages = shape_part(picture(maker, sent, 4))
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
    assert picture(maker, sent, 1)[-1][0]["state"] == "complete"
    assert (os.getcwd(), sys.path) == (folder, path)
    assert picture(maker, sent, 2)[-1][0]["state"] == "complete"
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
    assert types(messages) == ["picture", "error", "params", "picture"]
    error = one(messages, "error")
    assert error["line"] == line_of(small, statement) and error["file"] == "small.py"
    assert error["kind"] == "InvalidDefinition"
    assert error["message"].startswith(f"craft file small.py, line {error['line']}: ")
    assert str(small.parent) not in error["message"]
    assert name in error["message"] and "a craft file must not end the process" in error["message"]
    small.write_text(good)
    assert picture(maker, sent, 2)[-1][0]["state"] == "complete"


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


def test_a_vn300_is_a_sensor_with_its_place_and_axes(small):
    # a craft with a VN-300 part: its thing, its rows and its row in the group sensors
    small.write_text(small.read_text().replace(
        '    radar = hs.HeightRadar("radar", (0.5, 0.0, -0.1))\n',
        '    radar = hs.HeightRadar("radar", (0.5, 0.0, -0.1))\n'
        '    ins = hs.Vn300("ins", (0.2, 0.0, -0.15))\n').replace(
        "ballast, radar],", "ballast, radar, ins],"))
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    things = one(messages, "craft")["things"]
    assert set(things) == KEYS | {"ins"}
    assert things["ins"]["kind"] == "imu"
    assert things["ins"]["line"] == line_of(small, "hs.Vn300(")
    assert rows(things["ins"]) == {"on": "body", "place": "(0.2, 0, -0.15) m, body axes",
                                   "x axis": "(1, 0, 0), body axes",
                                   "z axis": "(0, 0, 1), body axes"}
    nodes = one(shape_part(messages), "tree")["nodes"]
    assert [(each["thing"], each["icon"]) for each in node(nodes, "sensors")["children"]] == [
        ("radar", "radar"), ("ins", "imu")]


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
    # the error, the parameters of the file of now (so that the card
    # can change the value or the set that broke the shape), and no other document
    assert types(messages) == ["picture", "error", "params", "picture"]
    assert one(messages, "error")["message"] == "a test fault of the drawn surface"
    assert [each["value"] for each in one(messages, "params")["parameters"]] == [13.0, 0.0]
    assert messages[-1][0]["state"] == "failed"
    monkeypatch.setattr(hs.export, "shape_scene", real)
    messages = shape_part(picture(maker, sent, 3))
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
    assert picture(maker, sent, 3)[-1][0]["state"] == "complete"
    assert forgotten == [1]


# The second part of a picture: the mesh with its checks and each reference read, as jobs


def jobs_of(messages):
    """(id, name, state) of each `job` message, in their order."""
    return [(header["id"], header["name"], header["state"])
            for header, _ in messages if header["type"] == "job"]


def solves(messages):
    return [header for header, _ in messages if header["type"] == "solve"]


def test_the_second_part_sends_the_mesh_its_checks_and_the_reference_then_complete(small):
    maker, sent = made(small)
    whole = picture(maker, sent, 1)
    messages = second_part(whole)
    assert types(messages) == [
        "solve", "results", "job", "job", "job", "job", *["lattice"] * 3, "tree", "solve", "job",
        "job", "reference", "job", "job", "source", "job", "picture"]
    assert jobs_of(messages) == [
        (1001, "mesh", "waiting"), (1002, "reference hull", "waiting"),
        (1003, "sources", "waiting"),
        (1001, "mesh", "running"), (1001, "mesh", "done"),
        (1002, "reference hull", "running"), (1002, "reference hull", "done"),
        (1003, "sources", "running"), (1003, "sources", "done")]
    assert one(messages, "source")["file"] == "hull.stl"
    first, last = solves(messages)
    assert (first["picture"], first["display"], first["mesh"]) == (
        1, False, {"state": "waiting", "changed": [], "message": None})
    assert first["checks"] == [] and first["tables"] == {"state": "none", "missing": []}
    loaded = hs.load(small)
    assert loaded.solve is not None
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        mesh = hs.mesh_unchecked(loaded.craft, loaded.solve)
    lay = layout(loaded.craft, mesh)
    lattices = [(header, frames) for header, frames in messages if header["type"] == "lattice"]
    assert [header["name"] for header, _ in lattices] == list(lay.part_names)
    for index, (header, frames) in enumerate(lattices):
        rings = np.flatnonzero(lay.ring_part == index)
        assert header["arrays"] == [{"name": "lattice_corners", "dtype": "f4",
                                     "shape": [len(rings), 4, 3]}]
        np.testing.assert_array_equal(np.frombuffer(frames[0], "<f4").reshape(-1, 4, 3),
                                      lay.corners[rings].astype("<f4"))
    assert last["mesh"] == {"state": "current", "changed": [], "message": None}
    assert [(row["name"], row["thing"], row["state"], row["mark"]) for row in last["checks"]] == [
        (result.name, result.part, "good" if result.passed else "error",
         "checked" if result.passed else "fault") for result in mesh.report.results]
    nodes = one(messages, "tree")["nodes"]
    assert node(nodes, "mesh")["state"] == node(nodes, "checks")["state"] == "good"
    # the words and the mark of the state of the mesh (the card of the mesh reads them)
    count = len(mesh.report.results)
    assert (node(nodes, "mesh")["mark"], node(nodes, "mesh")["note"]) == (
        "checked", f"the mesh is current: {count} of {count} checks good")
    waits = node(one(shape_part(whole), "tree")["nodes"], "mesh")
    assert (waits["mark"], waits["note"]) == ("busy", "the mesh waits for its job")
    gates = node(nodes, "checks")["children"]
    assert [each["gate"] for each in gates] == list(dict.fromkeys(
        result.name for result in mesh.report.results))
    assert all(each["state"] == "good" and each["mark"] == "checked" for each in gates)
    reference = one(messages, "reference")
    read = hs.reference.read(loaded.craft.references[0])
    assert (reference["name"], reference["file"], reference["digest"]) == (
        "hull", "hull.stl", read.key)
    points = next(frames for header, frames in messages if header["type"] == "reference")[0]
    np.testing.assert_array_equal(np.frombuffer(points, "<f4").reshape(-1, 3),
                                  read.points.astype("<f4"))
    assert messages[-1][0] == {"type": "picture", "picture": 1, "state": "complete",
                               "cause": "file", "files": []}
    for header, frames in messages:
        assert plain(header) and json.dumps(header, allow_nan=False)


def test_a_junction_warning_shows_on_its_thing_with_no_place_of_the_declaration(small):
    maker, sent = made(small)
    last = solves(picture(maker, sent, 1))[-1]
    assert len(last["warnings"]) == 1
    warning = last["warnings"][0]
    assert warning["thing"] == "stay"
    assert warning["text"].startswith("strut 'stay': the last end is")
    assert "declared at" not in warning["text"]
    # the mesh is current at the next picture: the checks and the warning of the kept mesh
    again = solves(picture(maker, sent, 2))
    assert [each["mesh"]["state"] for each in again] == ["current"]
    assert again[0]["warnings"] == last["warnings"] and again[0]["checks"] == last["checks"]


def test_the_mesh_is_current_or_waits_with_the_layers_that_changed(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    hs.write_params(small, hs.ParamSets({"heavy": {"mass_kg": 13.0}}, use="heavy"))
    messages = picture(maker, sent, 2, cause="param")
    first = solves(messages)[0]
    assert first["mesh"]["state"] == "current" and first["checks"]
    # no job: the mesh and the reference did not change
    assert jobs_of(messages) == [] and "lattice" not in types(messages)
    assert messages[-1][0]["state"] == "complete"
    small.write_text(small.read_text().replace('"twist_deg", 0.0', '"twist_deg", 1.0'))
    messages = picture(maker, sent, 3)
    first = solves(messages)[0]
    assert first["mesh"] == {"state": "waiting", "changed": ["shape"], "message": None}
    assert node(one(shape_part(messages), "tree")["nodes"], "mesh")["note"] == (
        "the mesh waits for its job (changed: shape)")
    small.write_text(small.read_text().replace("hs.Solve(dt_s=0.005,", "hs.Solve(dt_s=0.004,"))
    messages = picture(maker, sent, 4)
    assert solves(messages)[0]["mesh"]["changed"] == ["solve mesh"]
    assert solves(messages)[0]["display"] is False
    small.write_text(small.read_text().split("\ndef solve(")[0])
    assert all(each["display"] for each in solves(picture(maker, sent, 5)))


def test_a_declared_end_too_far_from_its_part_fails_the_mesh_and_the_picture_completes(small):
    maker, sent = made(small)
    small.write_text(small.read_text().replace("hs.Section((0.04, 0.0, 0.0), 0.08",
                                               "hs.Section((1.04, 0.0, 0.0), 0.08")
                     .replace("hs.Section((0.04, 0.0, 0.6), 0.08",
                              "hs.Section((1.04, 0.0, 0.6), 0.08"))
    messages = picture(maker, sent, 1)
    assert [header["name"] for header, _ in shape_part(messages)
            if header["type"] == "part"] == ["wing", "strut", "stay", "pod"]
    last = solves(messages)[-1]
    assert last["mesh"]["state"] == "failed" and last["checks"] == []
    assert last["mesh"]["message"].startswith("strut 'strut': ends_on['last']: the last end is")
    assert (1001, "mesh", "failed") in jobs_of(messages)
    assert "error" not in types(messages) and "lattice" not in types(messages)
    nodes = one(second_part(messages), "tree")["nodes"]
    assert (node(nodes, "mesh")["state"], node(nodes, "mesh")["mark"]) == ("error", "fault")
    assert node(nodes, "mesh")["note"] == f"the mesh failed: {last['mesh']['message']}"
    assert messages[-1][0]["state"] == "complete"


def test_the_drag_tables_none_no_store_and_missing(small, tmp_path):
    maker, sent = made(small)
    assert solves(picture(maker, sent, 1))[-1]["tables"] == {"state": "none", "missing": []}
    small.write_text(small.read_text().replace("hs.Solve(dt_s=0.005,",
                                               'hs.Solve(tables="kept", dt_s=0.005,'))
    messages = picture(maker, sent, 2)
    # a warning, not a fault: the row keeps its hollow ring and its note, the solve lists it
    note = "no store folder: give a store folder (--kept FOLDER) to look for the kept drag tables"
    last = solves(messages)[-1]
    assert last["tables"] == {"state": "no store", "missing": []}
    assert {"thing": "solve", "text": note} in last["warnings"]
    tables = node(one(shape_part(messages), "tree")["nodes"], "tables")
    assert (tables["state"], tables["mark"], tables["note"]) == ("good", "unchecked", note)
    store = tmp_path / "store"
    store.mkdir()
    kept = Maker(small, hs.Store(store), lambda header, frames: sent.append((header, frames)))
    messages = picture(kept, sent, 3)
    # the check of the store waits for the mesh
    assert solves(messages)[0]["tables"] == {"state": "waiting", "missing": []}
    found = solves(messages)[-1]["tables"]
    assert found["state"] == "missing" and len(found["missing"]) >= 1
    assert set(found["missing"][0]) == {"key", "airfoil", "section", "parts", "text"}
    tables = node([*(header for header, _ in messages if header["type"] == "tree")][-1]["nodes"],
                  "tables")
    assert (tables["state"], tables["mark"]) == ("good", "unchecked")
    assert tables["note"].startswith(f"{len(found['missing'])} drag tables are not in the store")
    assert {"thing": "solve", "text": tables["note"]} in solves(messages)[-1]["warnings"]
    assert "error" not in types(messages)
    # a stopped mesh: the drag tables of the store are not checked
    small.write_text(small.read_text().replace('"twist_deg", 0.0', '"twist_deg", 1.0'))
    assert solves(picture(kept, sent, 4, skip=["mesh"]))[-1]["tables"] == {
        "state": "not checked", "missing": []}


def test_a_newer_picture_at_the_settle_sends_no_job_and_after_a_job_stops_the_others(small):
    maker, sent = made(small)
    calls = []
    sent.clear()
    maker.picture(1, cause="open", newer=lambda wait_s: calls.append(wait_s) or True)
    assert calls == [SETTLE_S]
    after = second_part(list(sent))
    assert types(after) == ["solve"]  # the state of the mesh before the jobs
    answers = iter([False, False, True])
    sent.clear()
    maker.picture(2, cause="file", newer=lambda wait_s: next(answers))
    after = second_part(list(sent))
    assert jobs_of(after) == [
        (2001, "mesh", "waiting"), (2002, "reference hull", "waiting"),
        (2003, "sources", "waiting"), (2001, "mesh", "running"), (2001, "mesh", "done"),
        (2002, "reference hull", "stopped"), (2003, "sources", "stopped")]
    stopped = [header for header, _ in after if header["type"] == "job"][-2:]
    assert [each["message"] for each in stopped] == ["stopped: a newer picture came"] * 2
    assert "reference" not in types(after) and "source" not in types(after)
    assert after[-1][0]["state"] != "complete"


def test_a_reference_that_leaves_and_comes_back_inside_the_settle_is_sent_again(small):
    # the session drops each held reference and source that a `craft` does not name; a newer
    # picture at the settle leaves no time for the jobs: the next picture sends them again
    maker, sent = made(small)
    assert picture(maker, sent, 1)[-1][0]["state"] == "complete"
    text = small.read_text()
    line = '        references=[hs.Reference("hull.stl", measure=False)])'
    assert text.count(line) == 1
    small.write_text(text.replace(line, "        references=[])"))
    messages = picture(maker, sent, 2, newer=lambda wait_s: True)
    assert one(messages, "craft")["files"] == [] and jobs_of(messages) == []
    small.write_text(text)
    messages = picture(maker, sent, 3)
    done = [name for _, name, state in jobs_of(messages) if state == "done"]
    assert "reference hull" in done and "sources" in done
    assert one(messages, "reference")["name"] == "hull"
    assert one(messages, "source")["file"] == "hull.stl"


def test_a_skipped_job_ends_as_stopped_and_its_reference_says_so(small):
    maker, sent = made(small)
    messages = second_part(picture(maker, sent, 1, skip=["reference hull"]))
    assert (1002, "reference hull", "stopped") in jobs_of(messages)
    reference = one(messages, "reference")
    assert reference["error"]["kind"] == "Stopped" and reference["file"] == "hull.stl"
    assert "arrays" not in reference
    assert messages[-1][0]["state"] == "complete"
    # a stopped mesh does not wait for ever: its state says that it was stopped
    small.write_text(small.read_text().replace('"twist_deg", 0.0', '"twist_deg", 1.0'))
    messages = second_part(picture(maker, sent, 2, skip=["mesh"]))
    assert (2001, "mesh", "stopped") in jobs_of(messages)
    last = solves(messages)[-1]
    mesh = last["mesh"]
    assert mesh == {"state": "failed", "changed": [],
                    "message": "the mesh was stopped: the next change makes it again"}
    # a warning, not a fault
    assert {"thing": "solve", "text": mesh["message"]} in last["warnings"]
    nodes = [header for header, _ in messages if header["type"] == "tree"][-1]["nodes"]
    assert (node(nodes, "mesh")["state"], node(nodes, "mesh")["mark"],
            node(nodes, "mesh")["note"]) == ("missing", "unchecked", mesh["message"])
    # the job that the person stopped by its number, while the picture waits for the settle
    maker, sent = made(small)

    def newer(wait_s):
        if wait_s == SETTLE_S:
            maker.skip(1002)
        return False

    sent.clear()
    maker.picture(1, cause="open", newer=newer)
    messages = second_part(list(sent))
    assert (1001, "mesh", "done") in jobs_of(messages)
    assert (1002, "reference hull", "stopped") in jobs_of(messages)
    assert messages[-1][0]["state"] == "complete"


def test_the_pipe_joins_the_files_of_waiting_pictures_and_takes_the_last_skip():
    # the session sends each stopped name in the skip of each picture: the last skip is right
    # (an older one can hold a name that a change of a file released). A skip by number names
    # its job: the picture commands that wait get the name, and a skip is not a newer picture.
    mine, theirs = multiprocessing.Pipe()
    base = {"cause": "file", "files": [], "write": [], "skip": [], "platform": None}
    calls, skipped = [], []

    class Fake:
        def picture(self, number, *, newer, **options):
            calls.append((number, options["files"], options["skip"], options["write"]))
            if options["platform"] is not None:
                calls.append(("with", options["platform"]))
            if number != 7:  # the picture that a newer command asked for
                return
            theirs.send(("skip", 7001, "mesh"))
            # a skip is taken at once and is not a newer picture
            calls.append(("newer", newer(0.2), list(skipped)))
            theirs.send(("picture", 8, {**base, "files": ["c"]}))
            theirs.send(("skip", 7002, "reference hull"))  # sent after the command of 8
            calls.append(("newer", newer(0.0)))
            theirs.close()

        def skip(self, job):
            skipped.append(job)

        def platform(self, info):
            calls.append(("platform", info))

        def kept_absent(self):
            calls.append(("kept absent",))

    # the writes of the params file of the pictures that wait are each applied, in their order
    first = {"name": "mass_kg", "value": 13.0, "set": None}
    second = {"name": "mass_kg", "value": 14.0, "set": None}
    theirs.send(("picture", 6, {**base, "files": ["a"], "skip": ["reference hull", "mesh"],
                                "write": [first]}))
    theirs.send(("picture", 7, {**base, "files": ["b"], "skip": ["mesh"],  # hull released
                                "write": [second]}))
    theirs.send(("platform", {"warp": "x"}))
    theirs.send(("kept_absent",))
    _loop(mine, Fake())  # type: ignore[arg-type]
    # a platform that comes with picture commands goes into them, not to the maker at once
    assert calls == [("kept absent",), (7, ["a", "b"], ["mesh"], [first, second]),
                     ("with", {"warp": "x"}),
                     ("newer", False, [7001]), ("newer", True),
                     (8, ["c"], ["reference hull"], [])]


@pytest.mark.parametrize("raised", ["read", "mesh"])
def test_a_memory_error_in_a_job_sends_the_memory_error_and_ends_the_process(small, monkeypatch,
                                                                              raised):
    def out_of_memory(*args, **options):
        raise MemoryError

    monkeypatch.setattr(*{"read": (hs.reference, "read"),
                          "mesh": (hs, "mesh_unchecked")}[raised], out_of_memory)
    maker, sent = made(small)
    with pytest.raises(MemoryError):
        maker.picture(1, cause="open")
    error = sent[-1][0]
    assert (error["type"], error["kind"]) == ("error", "MemoryError")


def test_an_actuator_names_what_it_moves_and_a_scene_flap_has_its_name(small):
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    things = one(messages, "craft")["things"]
    assert things["actuators.rake"]["moves"] == ["frames.rake"]
    assert all(thing["moves"] == [] for key, thing in things.items()
               if not key.startswith("actuators."))
    wing = next(part for part in one(messages, "scene")["parts"] if part["name"] == "wing")
    assert [flap["name"] for flap in wing["flaps"]] == ["flap"]


def test_a_moving_panel_is_a_scene_flap_with_the_name_of_the_panel():
    # Ruling PR8 of the SiFly plan: the scene gives a panel as a flap piece after the flaps of
    # its foil, with the pivot line as its hinge line. The page draws that line.
    from hydrosandbox_studio.scene import scene_message
    from panel_wing import panel_craft, panel_solve

    drawn = hs.export.shape_scene(panel_craft(flapped_tail=True), panel_solve())
    parts = {part["name"]: part for part in scene_message(1, drawn)["parts"]}
    assert [flap["name"] for flap in parts["wing"]["flaps"]] == ["panel_p", "panel_s"]
    assert [flap["signal"] for flap in parts["wing"]["flaps"]] == ["panel_p.angle",
                                                                    "panel_s.angle"]
    assert [flap["name"] for flap in parts["tail"]["flaps"]] == ["tail_flap"]


PANEL = Path(__file__).resolve().parent / "data" / "panel" / "panel.py"
"""The panel wing with two moving panels (`tests/panel_wing.py` as a craft file)."""

PANEL_ROWS = [("kind", "moving panel"), ("foil", "wing"), ("pivot", "0.25 of the chord"),
              ("sections", "0 to 1"), ("travel", "-20 to 20 deg"), ("command", "panel_p_cmd")]
"""The rows of the thing `flaps.panel_p` of `PANEL` (ruling T5-a of the SiFly plan)."""


def test_a_moving_panel_is_a_flap_thing_of_the_craft_message(tmp_path):
    # Ruling T5-a: a moving panel is a thing with the key `flaps.<name>` and the kind `flap`;
    # its rows say that it is a moving panel; an actuator of a panel moves that thing.
    found = documents.things(hs.load(copied(PANEL, tmp_path), params={}), ())
    for name in ("panel_p", "panel_s"):
        assert (found[f"flaps.{name}"]["kind"], found[f"flaps.{name}"]["label"]) == ("flap", name)
        assert found[f"actuators.servo_{name[-1]}"]["moves"] == [f"flaps.{name}"]
    assert [(row["label"], row["text"]) for row in found["flaps.panel_p"]["rows"]] == PANEL_ROWS
    rows = {row["label"]: row["text"] for row in found["wing"]["rows"]}
    assert (rows["flaps"], rows["moving panels"]) == ("none", "panel_p, panel_s")


def test_a_craft_with_moving_panels_opens(tmp_path):
    # The whole picture of a craft file with moving panels: before ruling T5-a the craft
    # message raised `KeyError: 'panel_p'` (the actuator of a panel moved no known thing).
    maker, sent = made(copied(PANEL, tmp_path))
    messages = picture(maker, sent, 1)
    assert "error" not in types(messages)
    states = [header["state"] for header, _ in messages if header["type"] == "picture"]
    assert states[-1] != "failed"
    things = one(messages, "craft")["things"]
    assert things["actuators.servo_p"]["moves"] == ["flaps.panel_p"]
    nodes = one(shape_part(messages), "tree")["nodes"]
    wing = node(nodes, "foils/wing")
    assert [(each["id"], each["thing"], each["icon"], each["inside"])
            for each in wing["children"]] == [
        ("foils/wing/flaps/panel_p", "flaps.panel_p", "flap", "flaps.panel_p"),
        ("foils/wing/flaps/panel_s", "flaps.panel_s", "flap", "flaps.panel_s")]
    scene = next(part for part in one(messages, "scene")["parts"] if part["name"] == "wing")
    assert [flap["name"] for flap in scene["flaps"]] == ["panel_p", "panel_s"]


def test_a_read_that_was_stopped_runs_again_also_for_the_key_of_an_earlier_read(small):
    # the page holds the stopped read, not the earlier one: the earlier key must read again
    maker, sent = made(small)
    picture(maker, sent, 1)  # the read of the file as it is
    hull = small.with_name("hull.stl")
    text = hull.read_text()
    hull.write_text(text + "\n")
    messages = picture(maker, sent, 2, skip=["reference hull"])
    assert one(messages, "reference")["error"]["kind"] == "Stopped"
    hull.write_text(text)
    messages = picture(maker, sent, 3)
    assert (3001, "reference hull", "done") in jobs_of(messages)
    assert "points" in [each["name"] for each in one(messages, "reference")["arrays"]]


def test_a_stopped_read_is_not_read_or_said_again_while_its_name_is_skipped(small):
    maker, sent = made(small)
    messages = picture(maker, sent, 1, skip=["reference hull"])
    assert one(messages, "reference")["error"]["message"] == (
        "the read was stopped: it starts again when its file changes")
    # the session sends the name in each skip until the file changes: no job, no message
    small.write_text(small.read_text().replace('"mass_kg", 12.0', '"mass_kg", 13.0'))
    messages = picture(maker, sent, 2, skip=["reference hull"])
    assert jobs_of(messages) == [] and "reference" not in types(messages)
    assert messages[-1][0]["state"] == "complete"
    # a new place of the reference (a save of the craft file): still stopped, said again
    small.write_text(small.read_text().replace('hs.Reference("hull.stl", measure=False)',
                                               'hs.Reference("hull.stl", measure=False, '
                                               'placement=hs.Placement(at_m=(0.1, 0, 0)))'))
    messages = picture(maker, sent, 3, skip=["reference hull"])
    assert jobs_of(messages) == [(3001, "reference hull", "waiting"),
                                 (3002, "sources", "waiting"),
                                 (3001, "reference hull", "stopped"),
                                 (3002, "sources", "running"), (3002, "sources", "done")]
    # the name is not skipped (its file changed): the read runs
    assert (4001, "reference hull", "done") in jobs_of(picture(maker, sent, 4))
    # a stop by its number while the job waits lasts too
    hull = small.with_name("hull.stl")
    hull.write_text(hull.read_text() + "\n")

    def newer(wait_s):
        if wait_s == SETTLE_S:
            maker.skip(5001)
        return False

    sent.clear()
    maker.picture(5, cause="file", newer=newer)
    assert (5001, "reference hull", "stopped") in jobs_of(sent)
    assert jobs_of(picture(maker, sent, 6, skip=["reference hull"])) == []


def test_a_read_that_fails_is_not_read_again_until_its_key_changes(small, monkeypatch):
    calls = []

    def read(reference, **options):
        calls.append(reference.name)
        raise hs.InvalidDefinition("a test fault of the read")

    monkeypatch.setattr(hs.reference, "read", read)
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    assert one(messages, "reference")["error"]["message"] == "a test fault of the read"
    assert (1002, "reference hull", "failed") in jobs_of(messages)
    small.write_text(small.read_text().replace('"mass_kg", 12.0', '"mass_kg", 13.0'))
    messages = picture(maker, sent, 2)
    assert jobs_of(messages) == [] and calls == ["hull"]
    hull = small.with_name("hull.stl")
    hull.write_text(hull.read_text() + "\n")
    assert (3001, "reference hull", "failed") in jobs_of(picture(maker, sent, 3))
    assert calls == ["hull", "hull"]


def test_a_fault_in_a_job_fails_that_job_and_the_picture_completes(small, monkeypatch):
    from hydrosandbox_studio import scene

    def lattices(*args, **options):
        raise RuntimeError("a test fault of the lattices")

    monkeypatch.setattr(scene, "lattice_messages", lattices)
    monkeypatch.setattr(hs.reference, "read", lattices)
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    mesh = solves(messages)[-1]["mesh"]
    assert mesh["state"] == "failed" and mesh["message"].startswith(
        "a fault of the studio: RuntimeError: a test fault of the lattices")
    assert "the log of the server has the traceback" in mesh["message"]
    assert (1001, "mesh", "failed") in jobs_of(messages)
    reference = one(messages, "reference")
    assert reference["error"]["kind"] == "InternalError"
    assert reference["error"]["message"].startswith("a fault of the studio: RuntimeError")
    assert (1002, "reference hull", "failed") in jobs_of(messages)
    assert messages[-1][0]["state"] == "complete"


def test_an_error_of_the_check_of_the_kept_tables_is_said_on_the_tables(small, tmp_path,
                                                                       monkeypatch):
    def refused(*args, **options):
        raise hs.InvalidDefinition("a kept drag table does not match its key")

    small.write_text(small.read_text().replace("hs.Solve(dt_s=0.005,",
                                               'hs.Solve(tables="kept", dt_s=0.005,'))
    store = tmp_path / "store"
    store.mkdir()
    sent = []
    maker = Maker(small, hs.Store(store), lambda header, frames: sent.append((header, frames)))
    monkeypatch.setattr(hs, "tables_needed", refused)
    for number in (1, 2):  # in the mesh job, then before the settle (the mesh is current)
        messages = picture(maker, sent, number)
        last = solves(messages)[-1]
        assert last["mesh"]["state"] == "current"
        assert last["tables"] == {"state": "not checked", "missing": []}
        tables = node([header for header, _ in messages if header["type"] == "tree"][-1]["nodes"],
                      "tables")
        assert (tables["state"], tables["mark"], tables["note"]) == (
            "error", "fault", "a kept drag table does not match its key")
        assert messages[-1][0]["state"] == "complete"


def test_a_stopped_cut_fails_the_picture_with_no_cut_and_no_document(small, monkeypatch):
    step = small.with_name("wing.step")
    monkeypatch.setattr(hs, "outside_files", lambda craft: (
        hs.OutsideFile(step, "a" * 64, "solid_file", ("wing", "strut"), ()),))
    drawn = []
    real = hs.export.shape_scene
    monkeypatch.setattr(hs.export, "shape_scene",
                        lambda *args, **options: drawn.append(1) or real(*args, **options))
    maker, sent = made(small)
    messages = picture(maker, sent, 1, skip=["cut wing"])
    assert types(messages) == ["picture", "job", "job", "error", "params", "picture"]
    assert jobs_of(messages) == [(1001, "cut wing", "stopped"), (1002, "cut strut", "stopped")]
    jobs = [header for header, _ in messages if header["type"] == "job"]
    assert jobs[0]["message"] == "the job was stopped"
    assert jobs[1]["message"] == "not made: the cut of wing was stopped"
    error = one(messages, "error")
    assert (error["kind"], error["file"], error["line"]) == ("CutStopped", None, None)
    assert error["message"] == ("the cut of wing was stopped; change the craft file or its "
                                "solid file to cut it again")
    assert messages[-1][0]["state"] == "failed" and drawn == []
    assert picture(maker, sent, 2)[-1][0]["state"] == "complete" and drawn == [1]


def test_complete_comes_only_when_no_newer_picture_came(small):
    maker, sent = made(small)
    answers = iter([False, False, False, False, True])  # the settle, the three jobs, the end
    sent.clear()
    maker.picture(1, cause="open", newer=lambda wait_s: next(answers))
    assert jobs_of(sent)[-1] == (1003, "sources", "done")
    assert sent[-1][0]["type"] == "job"  # no `complete`: a newer picture waits


def mass(name="mass_kg", value=13.0, set=None):
    """The `write` of a change of the value of a parameter, for the set `set` that the page
    showed (None: the written values, or no params file)."""
    return {"name": name, "value": value, "set": set}


def files_of(folder):
    return sorted(path.name for path in folder.iterdir() if path.name != "__pycache__")


def test_a_write_with_no_params_file_makes_the_set_default_and_puts_it_in_use(small):
    maker, sent = made(small)
    before = files_of(small.parent)  # before the first load: it writes nothing either
    picture(maker, sent, 1)
    messages = picture(maker, sent, 2, cause="param", write=[mass()])
    assert hs.read_params(small) == hs.ParamSets({"default": {"mass_kg": 13.0}}, use="default")
    params = one(messages, "params")
    assert (params["exists"], params["use"], params["sets"], params["refused"]) == (
        True, "default", ["default"], None)
    assert [each["value"] for each in params["parameters"]] == [13.0, 0.0]
    assert "13 kg" in rows(one(messages, "craft")["things"]["body"]).values()
    assert "part" not in types(messages)
    assert {header["cause"] for header, _ in messages if header["type"] == "picture"} == {
        "param"}
    # each next write: one new file in the folder, the params file (no temporary file stays)
    picture(maker, sent, 3, cause="param", write=[mass(value=14.0), mass("twist_deg", 1.0)])
    picture(maker, sent, 4, cause="param", write=[mass(value=30.0)])
    picture(maker, sent, 5, cause="set", write=[{"use": None}])
    assert files_of(small.parent) == sorted([*before, "small.params.json"])


def test_a_write_goes_into_the_set_in_use_or_makes_the_set_default(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    hs.write_params(small, hs.ParamSets({"light": {"mass_kg": 9.0}, "heavy": {"mass_kg": 18.0}},
                                        use="heavy"))
    picture(maker, sent, 2, cause="param", write=[mass("twist_deg", 1.5, set="heavy")])
    assert hs.read_params(small) == hs.ParamSets(
        {"light": {"mass_kg": 9.0}, "heavy": {"mass_kg": 18.0, "twist_deg": 1.5}}, use="heavy")
    # a file with no set in use and no set `default`: the set `default` is made and in use
    hs.write_params(small, hs.ParamSets({"light": {"mass_kg": 9.0}}))
    picture(maker, sent, 3, cause="param", write=[mass()])
    assert hs.read_params(small) == hs.ParamSets(
        {"light": {"mass_kg": 9.0}, "default": {"mass_kg": 13.0}}, use="default")
    # a set `default` that is not in use: nothing is written
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 9.0}}))
    data = small.with_name("small.params.json").read_bytes()
    messages = picture(maker, sent, 4, cause="param", write=[mass()])
    assert small.with_name("small.params.json").read_bytes() == data
    params = one(messages, "params")
    assert params["refused"] == "choose a set first: no set is in use"
    assert (params["use"], params["sets"]) == (None, ["default"])
    assert messages[-1][0]["state"] == "complete"


def test_a_value_out_of_its_range_or_a_name_that_the_craft_does_not_ask_is_not_written(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    for write, words in ((mass(value=30.0), "mass_kg = 30 is outside its range 8 to 20"),
                         (mass("mass", 13.0), "'mass_kg', 'twist_deg'")):
        messages = picture(maker, sent, 2, cause="param", write=[write])
        assert not small.with_name("small.params.json").exists()
        assert words in one(messages, "params")["refused"]
        assert messages[-1][0]["state"] == "complete"
    # a refusal and a good write in one picture: the good one is written, the refusal is said
    messages = picture(maker, sent, 3, cause="param", write=[mass(value=30.0), mass()])
    assert hs.read_params(small) == hs.ParamSets({"default": {"mass_kg": 13.0}}, use="default")
    assert "outside its range" in one(messages, "params")["refused"]


def test_a_choice_of_a_set_writes_use(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    hs.write_params(small, hs.ParamSets({"ballast": {"mass_kg": 18.0}}))
    messages = picture(maker, sent, 2, cause="set", write=[{"use": "ballast"}])
    assert hs.read_params(small) == hs.ParamSets({"ballast": {"mass_kg": 18.0}}, use="ballast")
    assert "18 kg" in rows(one(messages, "craft")["things"]["body"]).values()
    assert one(messages, "params")["use"] == "ballast"
    messages = picture(maker, sent, 3, cause="set", write=[{"use": None}])
    assert hs.read_params(small) == hs.ParamSets({"ballast": {"mass_kg": 18.0}})
    assert "12 kg" in rows(one(messages, "craft")["things"]["body"]).values()
    data = small.with_name("small.params.json").read_bytes()
    messages = picture(maker, sent, 4, cause="set", write=[{"use": "light"}])
    assert small.with_name("small.params.json").read_bytes() == data
    assert "'ballast'" in one(messages, "params")["refused"]


def test_a_set_in_use_that_names_an_unknown_parameter_keeps_the_card_usable(small):
    # Review Focus 5: a parameter was renamed; the band names it and the file, and the card
    # can still choose another set
    maker, sent = made(small)
    picture(maker, sent, 1)
    small.with_name("small.params.json").write_text(json.dumps(
        {"use": "old", "sets": {"old": {"mass": 70}, "ok": {"mass_kg": 14}}}))
    messages = picture(maker, sent, 2)
    assert messages[-1][0]["state"] == "failed"
    error = one(messages, "error")
    assert "'mass'" in error["message"] and "small.params.json" in error["message"]
    assert (error["file"], error["line"]) == ("small.params.json", None)  # the band names it
    params = one(messages, "params")
    assert (params["sets"], params["use"], params["refused"]) == (["ok", "old"], "old", None)
    assert [each["value"] for each in params["parameters"]] == [12.0, 0.0]  # the last good
    messages = picture(maker, sent, 3, cause="set", write=[{"use": "ok"}])
    assert messages[-1][0]["state"] == "complete"
    assert "14 kg" in rows(one(messages, "craft")["things"]["body"]).values()


def test_with_a_set_in_use_a_fault_of_the_craft_file_names_the_craft_file_and_its_line(small):
    # the values of the set are legal: the fault is in the craft file, so the band names it
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 14.0}}, use="default"))
    maker, sent = made(small)
    assert picture(maker, sent, 1)[-1][0]["state"] != "failed"
    line = line_of(small, "rake = hs.Joint(")
    small.write_text(small.read_text().replace("(0.0, 0.0, 0.3), (0.0, 1.0, 0.0)",
                                               "(0.0, 0.0, 0.3), (0.0, 1.0)", 1))
    messages = picture(maker, sent, 2)
    assert messages[-1][0]["state"] == "failed"
    error = one(messages, "error")
    assert (error["file"], error["line"]) == ("small.py", line)
    assert error["message"].startswith(f"craft file small.py, line {line} ")
    assert "the set 'default' of the params file small.params.json" in error["message"]


def test_a_value_of_the_set_outside_its_range_names_the_params_file(small):
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 30.0}}, use="default"))
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    assert messages[-1][0]["state"] == "failed"
    error = one(messages, "error")
    assert (error["file"], error["line"]) == ("small.params.json", None)
    assert "value 30 from the set 'default'" in error["message"]


def test_with_a_set_in_use_a_written_value_outside_its_range_names_the_craft_file(small):
    # the set gives a legal mass; the craft file writes a twist outside its range
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 14.0}}, use="default"))
    small.write_text(small.read_text().replace('p.number("twist_deg", 0.0,',
                                               'p.number("twist_deg", 9.0,', 1))
    line = line_of(small, 'p.number("twist_deg", 9.0,')
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    assert messages[-1][0]["state"] == "failed"
    error = one(messages, "error")
    assert (error["file"], error["line"]) == ("small.py", line)
    assert "value 9 is outside its range -3 to 3" in error["message"]
    assert "the set 'default' of the params file small.params.json" in error["message"]


def test_with_a_set_in_use_a_fault_in_solve_names_the_craft_file_and_its_line(small):
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 14.0}}, use="default"))
    small.write_text(small.read_text().replace(
        "    return hs.Solve(", "    raise ValueError('no solve')\n    return hs.Solve(", 1))
    line = line_of(small, "raise ValueError('no solve')")
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    assert messages[-1][0]["state"] == "failed"
    error = one(messages, "error")
    assert (error["file"], error["line"]) == ("small.py", line)
    assert "ValueError: no solve" in error["message"]
    assert "the set 'default' of the params file small.params.json" in error["message"]


def test_a_params_file_that_is_not_json_is_not_written(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    path = small.with_name("small.params.json")
    path.write_text('{"use": ')
    messages = picture(maker, sent, 2, cause="param", write=[mass()])
    error = one(messages, "error")
    assert "small.params.json" in error["message"] and error["file"] == "small.params.json"
    assert one(messages, "params")["refused"] == ("the params file is not valid: correct it in "
                                                  "an editor")
    assert path.read_text() == '{"use": '
    picture(maker, sent, 3, cause="set", write=[{"use": None}])
    assert path.read_text() == '{"use": '


def test_after_a_load_error_the_card_has_the_values_of_the_file(small):
    # a value that makes craft(p) raise: the parameters of the last good load, with the
    # values of the set in use of the file over them (no old value under the slider)
    small.write_text(small.read_text().replace(
        "    rake = hs.Joint(", "    if mass_kg > 18:\n        raise ValueError('too heavy')\n"
        "    rake = hs.Joint(", 1))
    maker, sent = made(small)
    picture(maker, sent, 1)
    messages = picture(maker, sent, 2, cause="param", write=[mass("twist_deg", 2.0),
                                                             mass(value=19.0)])
    assert one(messages, "error")["kind"] == "InvalidDefinition"
    assert [each["value"] for each in one(messages, "params")["parameters"]] == [19.0, 2.0]


def test_a_value_for_a_set_that_is_no_longer_in_use_is_not_written(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    path = small.with_name("small.params.json")
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 9.0},
                                         "ballast": {"mass_kg": 18.0}}, use="ballast"))
    data = path.read_bytes()
    messages = picture(maker, sent, 2, cause="param", write=[mass(set="default")])
    assert path.read_bytes() == data
    assert one(messages, "params")["refused"] == (
        "the set in use changed to 'ballast': the value of 'mass_kg' was not written; choose it "
        "again")
    assert messages[-1][0]["state"] == "complete"
    # the page showed the written values; another page put the set `ballast` in use
    messages = picture(maker, sent, 3, cause="param", write=[mass()])
    assert path.read_bytes() == data
    assert "the set in use changed to 'ballast'" in one(messages, "params")["refused"]
    hs.write_params(small, hs.ParamSets({"ballast": {"mass_kg": 18.0}}))
    data = path.read_bytes()
    messages = picture(maker, sent, 4, cause="param", write=[mass(set="ballast")])
    assert path.read_bytes() == data
    assert one(messages, "params")["refused"].startswith(
        "the set in use changed to the written values: the value of 'mass_kg' was not written")


def test_the_values_of_a_drag_with_no_params_file_all_go_into_the_set_default(small):
    # the page showed the written values at each change: the first change makes the set
    # `default`, and the next ones go into it
    maker, sent = made(small)
    picture(maker, sent, 1)
    messages = picture(maker, sent, 2, cause="param", write=[mass(value=13.0)])
    assert one(messages, "params")["refused"] is None
    messages = picture(maker, sent, 3, cause="param", write=[mass(value=14.0),
                                                             mass("twist_deg", 1.0)])
    assert one(messages, "params")["refused"] is None
    assert hs.read_params(small) == hs.ParamSets(
        {"default": {"mass_kg": 14.0, "twist_deg": 1.0}}, use="default")


@pytest.mark.parametrize("raised", [PermissionError(13, "Permission denied"),
                                    OSError(28, "No space left on device"),
                                    hs.InvalidDefinition("the params file is read-only")])
def test_a_write_that_fails_is_refused_with_its_reason_and_the_picture_goes_on(
        small, monkeypatch, raised):
    maker, sent = made(small)
    picture(maker, sent, 1)

    def write_params(craft_path, sets):
        raise raised

    monkeypatch.setattr(hs, "write_params", write_params)
    messages = picture(maker, sent, 2, cause="param", write=[mass()])
    refused = one(messages, "params")["refused"]
    assert refused.startswith("the params file small.params.json cannot be written: ")
    assert str(raised) in refused or raised.args[-1] in refused
    assert refused.endswith("check the rights of the file and of its folder, and the free "
                            "disk space")
    assert messages[-1][0]["state"] == "complete"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file of the mode 000")
def test_a_params_file_that_cannot_be_read_is_said_so(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    path = small.with_name("small.params.json")
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 9.0}}, use="default"))
    path.chmod(0)
    try:
        messages = picture(maker, sent, 2, cause="param", write=[mass(set="default")])
    finally:
        path.chmod(0o644)
    refused = one(messages, "params")["refused"]
    assert refused.startswith("the params file small.params.json cannot be read: ")
    assert "Permission denied" in refused and "not valid" not in refused
    assert refused.endswith("check the rights of the file")
    assert messages[-1][0]["state"] == "failed"  # the load cannot read it too
    assert hs.read_params(small) == hs.ParamSets({"default": {"mass_kg": 9.0}}, use="default")


def test_a_save_of_the_params_file_during_the_load_loads_again(small, monkeypatch):
    # an editor saves the params file while the load runs: the load is made again, and the
    # craft, the values and the digest of the `params` message are of the bytes of that save
    maker, sent = made(small)
    picture(maker, sent, 1)
    path = small.with_name("small.params.json")
    hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 13.0}}, use="default"))
    real, loads = hs.load, []

    def load(*args, **kwargs):
        loaded = real(*args, **kwargs)
        loads.append(loaded)
        if len(loads) == 1:
            hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 15.0}}, use="default"))
        return loaded

    monkeypatch.setattr(hs, "load", load)
    messages = picture(maker, sent, 2)
    assert len(loads) == 2
    params = one(messages, "params")
    assert params["digest"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert params["parameters"][0]["value"] == 15.0
    assert "15 kg" in rows(one(messages, "craft")["things"]["body"]).values()


def test_the_params_message_reads_the_bytes_that_the_load_used(small):
    # one read: the digest, the sets and the values are of the bytes that the load used, not
    # of the file now
    from hydrosandbox_studio import documents

    used = json.dumps({"use": "a", "sets": {"a": {"mass_kg": 9.0}}}).encode()
    small.with_name("small.params.json").write_text(
        json.dumps({"use": "b", "sets": {"b": {"mass_kg": 19.0}}}))
    found = [{"name": "mass_kg", "value": 12.0, "low": 8.0, "high": 20.0, "written": 12.0,
              "line": 3}]
    message = documents.params_message(1, small, found, (used, None), over=True)
    assert (message["digest"], message["use"], message["sets"], message["exists"]) == (
        hashlib.sha256(used).hexdigest(), "a", ["a"], True)
    assert message["parameters"][0]["value"] == 9.0
    # a picture that passed: its parameters are those of its load (no values over them)
    assert documents.params_message(1, small, found, (used, None))["parameters"] == found
    message = documents.params_message(1, small, found, (None, "Permission denied"))
    assert (message["exists"], message["digest"]) == (True, None)
    assert message["refused"] == ("the params file small.params.json cannot be read: Permission "
                                  "denied; check the rights of the file")
    assert documents.params_message(1, small, found, (None, None))["exists"] is False


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write a read-only file")
def test_a_read_only_params_file_is_not_written(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    path = hs.write_params(small, hs.ParamSets({"default": {"mass_kg": 9.0}}, use="default"))
    data = path.read_bytes()
    path.chmod(0o444)
    messages = picture(maker, sent, 2, cause="param", write=[mass(set="default")])
    assert path.read_bytes() == data
    assert one(messages, "params")["refused"].startswith(
        "the params file small.params.json cannot be written: the file is read-only; make it "
        "writable to change it; ")
    assert messages[-1][0]["state"] == "complete"


def test_a_params_file_nested_too_deeply_is_not_valid_and_the_process_stays(small):
    maker, sent = made(small)
    picture(maker, sent, 1)
    path = small.with_name("small.params.json")
    path.write_text("[" * 100_000)
    messages = picture(maker, sent, 2, cause="param", write=[mass()])
    assert path.read_text() == "[" * 100_000  # the change is not written
    assert "nested too deeply" in one(messages, "error")["message"]
    assert one(messages, "params")["refused"] == ("the params file is not valid: correct it in "
                                                  "an editor")
    assert messages[-1][0]["state"] == "failed"


# The kept results


TRIM = "trim 6 m/s"


def kept_maker(craft_file, tmp_path):
    """A maker on `craft_file` with a store folder, the list of what it sends and the store."""
    folder = tmp_path / "store"
    folder.mkdir(exist_ok=True)
    store = hs.Store(folder)
    sent = []
    return Maker(craft_file, store, lambda header, frames: sent.append((header, frames))), \
        sent, store


def keep_trim(store, craft_file, platform="P"):
    """Keep an empty trim of the craft of `craft_file` with the ids of now and the platform
    `platform`, made by hand."""
    loaded = hs.load(craft_file)
    craft, solve = loaded.craft, loaded.solve
    assert solve is not None
    ids = craft.ids
    made_by = {"shape": ids.shape, "mechanism": ids.mechanism, "mass": ids.mass,
               "propulsion": ids.propulsion, "mesh": solve.mesh_id, "flow": solve.flow_id,
               "viscous": solve.viscous_id, "engine": ENGINES[solve.engine],
               "platform": platform, "code": hs.code_id()}
    store.put("trim", key_of("trim", made_by, TRIM, "small"), {}, {}, craft="small",
              label=TRIM, made_by=made_by)


def trees(messages):
    return [header["nodes"] for header, _ in messages if header["type"] == "tree"]


def results_rows(nodes):
    return node(nodes, "s/results")["children"]


def no_platform_of(*args, **options):
    raise AssertionError("the worker read the platform itself")


def row_key(kind, label):
    """The key of the row of RESULTS of the line of `kind` and `label`."""
    return "results/" + hashlib.sha256(json.dumps([kind, label]).encode()).hexdigest()[:12]


TRIM_ROW = row_key("trim", TRIM)


def test_the_kept_results_are_listed_and_a_change_puts_them_out_of_date(small, tmp_path,
                                                                        monkeypatch):
    monkeypatch.setattr(hydrosandbox.project.status, "platform_of", no_platform_of)
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    messages = picture(maker, sent, 1, platform={"platform": "P"})
    assert jobs_of(messages)[-2:] == [(1004, "results", "running"), (1004, "results", "done")]
    results = one(messages, "results")
    assert (results["picture"], results["state"], results["message"], results["store"],
            results["no_device"]) == (1, "listed", None, str(tmp_path / "store"), None)
    assert results["code"] == hs.code_id()
    # the mesh of the mesh job is in the memory of the store only: not a kept result
    assert [(each["kind"], each["label"], each["state"], each["changed"], each["older"],
             each["row"]) for each in results["lines"]] == [
        ("trim", TRIM, "current", [], 0, TRIM_ROW)]
    # the results come before their tree: the page reads the rows with their lines
    order = types(messages)
    assert order.index("results") < len(order) - 1 - order[::-1].index("tree")
    row = results_rows(trees(messages)[-1])
    assert [(each["id"], each["label"], each["state"], each["mark"], each["note"],
             each["group"]) for each in row] == [
        (TRIM_ROW, TRIM, "good", "checked", "current", TRIM_ROW)]
    assert messages[-1][0]["state"] == "complete"
    small.write_text(small.read_text().replace('p.number("mass_kg", 12.0,',
                                               'p.number("mass_kg", 13.0,'))
    messages = picture(maker, sent, 2)
    # the rows of the last list wait for the job of this picture
    waiting = results_rows(one(shape_part(messages), "tree")["nodes"])
    assert [(each["id"], each["label"], each["state"], each["mark"]) for each in waiting] == [
        (TRIM_ROW, TRIM, "waiting", "busy")]
    line = one(messages, "results")["lines"][0]
    assert (line["state"], line["changed"]) == ("out of date", ["mass"])
    row = results_rows(trees(messages)[-1])[0]
    assert (row["state"], row["mark"], row["note"]) == ("old", "unchecked", "out of date: mass")
    assert messages[-1][0]["state"] == "complete"


def test_the_kept_results_wait_for_the_platform_and_a_child_that_failed_is_said(
        small, tmp_path, monkeypatch):
    monkeypatch.setattr(hydrosandbox.project.status, "platform_of", no_platform_of)
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    messages = picture(maker, sent, 1)
    results = one(messages, "results")
    assert (results["state"], results["lines"]) == ("waiting", [])
    assert results["message"] == "the kept results wait for the platform text of the device"
    row = results_rows(trees(messages)[-1])
    assert [(each["id"], each["state"], each["note"]) for each in row] == [
        ("results", "waiting", results["message"])]
    # no job waits for ever: the picture is complete, and the platform runs the list
    assert "results" not in [name for _, name, _ in jobs_of(messages)]
    assert messages[-1][0]["state"] == "complete"
    sent.clear()
    maker.platform({"platform": "P"})
    results = one(sent, "results")
    assert (results["picture"], results["state"]) == (1, "listed")
    assert [each["state"] for each in results["lines"]] == ["current"]
    assert [each["id"] for each in results_rows(trees(sent)[-1])] == [TRIM_ROW]
    # a child that failed: the results fail with its words
    messages = picture(maker, sent, 2, platform={"failed": "f"})
    results = one(messages, "results")
    assert (results["state"], results["message"], results["lines"]) == ("failed", "f", [])
    assert [(header["state"], header["message"]) for header, _ in messages
            if header["type"] == "job" and header["name"] == "results"][-1] == ("failed", "f")
    row = results_rows(trees(messages)[-1])
    assert [(each["id"], each["state"], each["mark"], each["note"]) for each in row] == [
        ("results", "error", "fault", "f")]
    assert messages[-1][0]["state"] == "complete"


def test_with_no_device_the_lines_that_hold_a_platform_are_out_of_date(small, tmp_path,
                                                                        monkeypatch):
    # the status gets the message of the child: the worker does not read the platform itself
    monkeypatch.setattr(hydrosandbox.project.status, "platform_of", no_platform_of)
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    results = one(picture(maker, sent, 1, platform={"no_device": "m"}), "results")
    assert (results["state"], results["no_device"]) == ("listed", "m")
    assert [(each["kind"], each["state"], each["changed"]) for each in results["lines"]] == [
        ("trim", "out of date", ["platform"])]


def test_a_stopped_results_job_says_so_and_the_next_picture_lists_again(small, tmp_path):
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    messages = picture(maker, sent, 1, platform={"platform": "P"}, skip=["results"])
    assert (1004, "results", "stopped") in jobs_of(messages)
    results = one(messages, "results")
    assert (results["state"], results["lines"]) == ("failed", [])
    assert results["message"] == ("the job results was stopped: the next change lists the kept "
                                  "results again")
    row = results_rows(trees(messages)[-1])
    assert [(each["id"], each["state"], each["mark"], each["note"]) for each in row] == [
        ("results", "missing", "unchecked", results["message"])]
    assert messages[-1][0]["state"] == "complete"
    assert one(picture(maker, sent, 2), "results")["state"] == "listed"


def test_no_store_folder_no_solve_and_the_reference_engine(small, tmp_path, monkeypatch):
    maker, sent = made(small)
    messages = picture(maker, sent, 1)
    results = one(messages, "results")
    assert (results["state"], results["store"], results["lines"]) == ("no store", None, [])
    assert "results" not in [name for _, name, _ in jobs_of(messages)]
    row = results_rows(one(shape_part(messages), "tree")["nodes"])
    assert [(each["id"], each["state"], each["note"]) for each in row] == [
        ("results", "missing", "no store folder: start with --kept FOLDER")]
    # the reference engine gives its own platform: no wait for the child
    monkeypatch.setattr(hydrosandbox.project.status, "platform_of",
                        lambda engine, device=None: "numpy")
    maker, sent, store = kept_maker(small, tmp_path)
    text = small.read_text()
    small.write_text(text.replace("hs.Solve(dt_s=0.005,", 'hs.Solve(engine="reference", '
                                                          "dt_s=0.005,"))
    keep_trim(store, small, platform="numpy")
    results = one(picture(maker, sent, 1), "results")
    assert results["state"] == "listed"
    assert [each["state"] for each in results["lines"]] == ["current"]
    small.write_text(text.split("\ndef solve(")[0])
    messages = picture(maker, sent, 2)
    assert one(messages, "results")["state"] == "no solve"
    assert "results" not in [name for _, name, _ in jobs_of(messages)]
    row = results_rows(trees(messages)[-1])
    assert [(each["id"], each["state"]) for each in row] == [("results", "missing")]
    assert row[0]["note"] == "the craft file has no solve(p): the kept results are not listed"


NO_WARP = """
import sys
from pathlib import Path
import hydrosandbox as hs
from hydrosandbox_studio.maker import Maker
sent = []
maker = Maker(Path(sys.argv[1]), hs.Store(Path(sys.argv[2])),
              lambda header, frames: sent.append(header))
maker.picture(1, cause="open", platform={"platform": "P"})
maker.picture(2, cause="file", platform={"no_device": "m"})
assert sent[-1]["type"] == "picture" and sent[-1]["state"] == "complete", sent[-1]
results = [header for header in sent if header["type"] == "results"]
assert [each["state"] for each in results] == ["listed", "listed"], results
assert results[-1]["no_device"] == "m", results[-1]
assert "warp" not in sys.modules, "the worker imported warp"
"""


def test_the_worker_does_not_import_warp(small, tmp_path):
    # the kept drag tables: the status checks them (the path of the MiniPOC)
    small.write_text(small.read_text().replace("hs.Solve(dt_s=0.005,",
                                               'hs.Solve(tables="kept", dt_s=0.005,'))
    _, _, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    done = subprocess.run([sys.executable, "-c", NO_WARP, str(small), str(tmp_path / "store")],
                          check=False, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]


def test_a_stopped_mesh_with_the_kept_tables_makes_no_mesh_in_the_job_results(small, tmp_path):
    small.write_text(small.read_text().replace("hs.Solve(dt_s=0.005,",
                                               'hs.Solve(tables="kept", dt_s=0.005,'))
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    messages = picture(maker, sent, 1, platform={"platform": "P"}, skip=["mesh"])
    assert store.records("mesh") == ()
    job = [header for header, _ in messages
           if header["type"] == "job" and header["name"] == "results"][-1]
    # the person stopped the mesh, not this job: it did not run
    assert (job["state"], job["message"]) == ("failed", "not run: the mesh was stopped")
    results = one(messages, "results")
    assert (results["state"], results["lines"]) == ("failed", [])
    assert results["message"] == "the mesh was stopped: the kept results are not checked"
    row = results_rows(trees(messages)[-1])
    assert [(each["id"], each["state"], each["mark"], each["note"]) for each in row] == [
        ("results", "missing", "unchecked", results["message"])]
    assert messages[-1][0]["state"] == "complete"


def test_a_new_kept_result_does_not_move_the_key_of_a_row(small, tmp_path, monkeypatch):
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    first = one(picture(maker, sent, 1, platform={"platform": "P"}), "results")["lines"]
    assert [each["row"] for each in first] == [TRIM_ROW]
    # a script keeps a newer trim of another label: it comes first in the list. Its time is
    # one second later: the store keeps the time to the second, and two results of one second
    # come in the order of their keys (the keys change with the code id).
    loaded = hs.load(small)
    by = dict(store.records("trim")[0].made_by)
    made = time.strptime(store.records("trim")[0].made_at, "%Y-%m-%dT%H:%M:%SZ")
    later = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(calendar.timegm(made) + 1))
    monkeypatch.setattr(hydrosandbox.store, "_now", lambda: later)
    store.put("trim", key_of("trim", by, "trim 8 m/s", "small"), {}, {}, craft="small",
              label="trim 8 m/s", made_by=by)
    lines = one(picture(maker, sent, 2), "results")["lines"]
    assert [(each["label"], each["row"]) for each in lines] == [
        ("trim 8 m/s", row_key("trim", "trim 8 m/s")), (TRIM, TRIM_ROW)]
    assert [each["id"] for each in results_rows(trees(sent)[-1])] == [
        row_key("trim", "trim 8 m/s"), TRIM_ROW]
    assert loaded.craft.name == "small"


def test_a_store_folder_that_did_not_exist_at_the_start_is_said(small, tmp_path):
    folder = tmp_path / "not made"
    sent = []
    maker = Maker(small, hs.Store(folder), lambda header, frames: sent.append((header, frames)))
    maker.kept_absent()  # the server found no folder at its start
    messages = picture(maker, sent, 1, platform={"platform": "P"})
    assert folder.is_dir()  # the read of the reference made it before the job results
    results = one(messages, "results")
    words = (f"the store folder {folder} did not exist when the studio started: the studio "
             "made it for its reads and cuts; if the path is wrong, start again with the right "
             "--kept FOLDER")
    assert (results["state"], results["lines"], results["message"]) == ("listed", [], words)
    row = results_rows(trees(messages)[-1])
    assert [(each["id"], each["state"], each["note"]) for each in row] == [
        ("results", "good", words)]
    # a kept result of the craft: its line shows as usual
    keep_trim(hs.Store(folder), small)
    results = one(picture(maker, sent, 2), "results")
    assert (len(results["lines"]), results["message"]) == (1, None)


def test_the_wait_for_the_platform_holds_through_a_load_that_fails(small, tmp_path):
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    assert one(picture(maker, sent, 1), "results")["state"] == "waiting"
    text = small.read_text()
    small.write_text(text + "\n)\n")  # a syntax error: picture 2 fails, picture 1 stays
    assert picture(maker, sent, 2)[-1][0]["state"] == "failed"
    sent.clear()
    maker.platform({"platform": "P"})
    results = one(sent, "results")
    assert (results["picture"], results["state"]) == (1, "listed")


def test_a_platform_that_comes_during_a_picture_lists_its_results_after_complete(small,
                                                                                tmp_path):
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    calls = []

    def newer(wait_s):
        calls.append(wait_s)
        if len(calls) == 2:  # before the first job: the picture waits for the platform
            maker.platform({"platform": "P"})
        return False

    sent.clear()
    maker.picture(1, cause="open", newer=newer)
    found = [(header["type"], header.get("state"), header.get("picture")) for header, _ in sent
             if header["type"] == "results"
             or (header["type"] == "picture" and header["state"] == "complete")]
    assert found == [("results", "waiting", 1), ("picture", "complete", 1),
                     ("results", "listed", 1)]


def test_a_platform_and_a_picture_that_wait_start_the_picture_first(small, tmp_path):
    # the list of the waiting results does not come before the shape of the next picture
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    picture(maker, sent, 1)
    mine, theirs = multiprocessing.Pipe()
    theirs.send(("platform", {"platform": "P"}))
    theirs.send(("picture", 2, {"cause": "file", "files": [], "write": [], "skip": [],
                                "platform": None}))
    theirs.close()
    sent.clear()
    _loop(mine, maker)
    assert sent[0][0] == {"type": "picture", "picture": 2, "state": "loading", "cause": "file",
                          "files": []}
    # picture 1 is given up: picture 2 lists its own results
    assert [header for header, _ in sent
            if header["type"] == "results" and header["picture"] == 1] == []


def test_a_fault_in_the_late_list_of_the_results_fails_them_and_the_process_stays(
        small, tmp_path, monkeypatch):
    maker, sent, store = kept_maker(small, tmp_path)
    keep_trim(store, small)
    picture(maker, sent, 1)

    real, calls = documents.tree, []

    def fault(*args, **options):  # the first tree of the list fails
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("a test fault")
        return real(*args, **options)

    monkeypatch.setattr(documents, "tree", fault)
    sent.clear()
    maker.platform({"platform": "P"})
    results = [header for header, _ in sent if header["type"] == "results"][-1]
    assert results["state"] == "failed"
    assert results["message"].startswith("a fault of the studio: RuntimeError: a test fault")
    # the page shows it: the rows no longer wait for the platform
    row = results_rows(trees(sent)[-1])
    assert [(each["id"], each["state"], each["mark"], each["note"]) for each in row] == [
        ("results", "error", "fault", results["message"])]


def test_the_rows_of_a_strut_name_its_faired_ends_only_when_it_has_one():
    from hydrosandbox_studio.documents import _part_rows

    wing = hs.Airfoil.naca4("0012")
    plain = hs.Strut("leg", (hs.Section((0.0, 0.0, 0.0), 0.1, wing),
                             hs.Section((0.0, 0.0, 0.4), 0.1, wing)))
    faired = hs.Strut("leg", plain.sections, faired_ends=("last",))
    rows = [dict(_part_rows(part, {"on": None, "ends_on": None}, None))
            for part in (plain, faired)]
    assert "faired ends" not in rows[0] and rows[1]["faired ends"] == "last"
