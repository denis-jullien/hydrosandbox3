"""The session: from a top file to the messages of the picture, on the websocket."""

import importlib.util
import json
import shutil
from pathlib import Path

import anyio
import pytest
from hydrosandbox_studio import session as session_module
from hydrosandbox_studio.app import app
from hydrosandbox_studio.craft import MARK_OF_STATE, WAITING_GATE
from hydrosandbox_studio.jobs import NO_CUT_NOTE
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.session import Session
from hydrosandbox_studio.testing import LIMIT_S, deadline, received, settled, until_running
from hydrosandbox_studio.tree import DISPLAY_NOTE, find, waits
from starlette.testclient import TestClient

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
TWIN = ROOT / "tests" / "craft" / "data" / "twin" / "twin.yaml"
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
COSTLY = ROOT / "tests" / "craft" / "test_costly.py"
TESTING = ROOT / "studio" / "web" / "src" / "lib" / "testing"
SCRIPT = ROOT / "scripts" / "record_studio_session.py"


def scene_of(top):
    craft = hs.craft.load(top, costly="kept", store=hs.store.Store(None))
    plan = hs.export.display_plan(craft.vessel) if craft.plan is None else craft.plan
    return hs.export.scene(craft.vessel, hs.mesh_unchecked(craft.vessel, plan))


def opened(client):
    """The messages and frames of one new connection."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        return received(ws)


def test_open_gives_the_session_the_craft_the_scene_and_each_part_one_time(tmp_path):
    built = (CAT.parent / "build").exists()
    got = opened(TestClient(app(CAT, kept=tmp_path)))
    kinds = [message["type"] for message, _ in got]
    assert kinds[:3] == ["session", "craft", "scene"]
    parts = [part.name for part in scene_of(CAT).parts]
    assert [m["name"] for m, _ in got if m["type"] == "part"] == parts
    assert all(len(frames) == len(m.get("arrays", ())) for m, frames in got)
    craft = got[1][0]
    assert craft["generation"] == got[2][0]["generation"] == 1 and craft["old"] is False
    assert craft["vessel"]["name"] == "cat" and craft["errors"] == []
    assert all(m["t_s"] >= 0 for m, _ in got)
    assert (CAT.parent / "build").exists() == built  # the session wrote nothing there


def test_a_second_open_gets_the_whole_picture_again(tmp_path):
    client = TestClient(app(CAT, kept=tmp_path))
    first, second = opened(client), opened(client)
    assert [m["type"] for m, _ in second] == [m["type"] for m, _ in first]
    strip = [({k: v for k, v in m.items() if k != "t_s"}, f) for m, f in first]
    assert [({k: v for k, v in m.items() if k != "t_s"}, f) for m, f in second] == strip


def test_a_top_file_with_a_syntax_error_opens_with_its_error(tmp_path):
    folder = tmp_path / "guide"
    shutil.copytree(CAT.parent, folder)
    top = folder / "cat.yaml"
    lines = top.read_text().splitlines(keepends=True)
    lines[2] = "a: b: c\n"  # line 3
    top.write_text("".join(lines))
    got = opened(TestClient(app(top, kept=tmp_path / "kept")))
    kinds = [message["type"] for message, _ in got]
    assert kinds == ["session", "craft"] and "scene" not in kinds
    craft = got[1][0]
    assert craft["vessel"] is None and craft["old"] is False
    assert craft["errors"][0]["line"] == 3 and craft["errors"][0]["file"] == "cat.yaml"
    assert craft["errors"][0]["kind"] == "YamlSyntax"
    assert step(craft, "values")["error"] == 0  # a whole file: each group but Mesh has it
    assert [section["id"] for section in craft["tree"]] == ["s/sources", "s/craft"]
    assert (step(craft, "mesh")["state"], step(craft, "mesh")["mark"]) == ("missing", "unchecked")
    # it is in each group but Mesh (ruling S9)
    assert all(group["mark"] == "fault" for section in craft["tree"]
               for group in section["children"] if group["id"] != "mesh")
    assert got[0][0]["files"][0]["path"] == "cat.yaml"


@pytest.mark.anyio
async def test_two_opens_at_one_time_share_one_load_and_each_gets_each_part(tmp_path):
    session = Session(CAT, kept=tmp_path)
    got: dict[str, list[tuple[str, int | None]]] = {"a": [], "b": []}

    def sender(name):
        async def send(message, frames):
            got[name].append((message["type"], message.get("generation")))
        return send

    async with anyio.create_task_group() as group:
        group.start_soon(session.open, sender("a"))
        group.start_soon(session.open, sender("b"))
    assert got["a"] == got["b"]
    assert got["a"].count(("part", None)) == len(scene_of(CAT).parts)
    assert ("craft", 1) in got["a"] and ("scene", 1) in got["a"]  # one load: generation 1


def test_the_recorded_sessions_of_the_page_are_current(tmp_path):
    spec = importlib.util.spec_from_file_location("record_studio_session", SCRIPT)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert list(script.SESSIONS) == ["cat", "cat_mass"]
    for name, top in script.SESSIONS.items():
        files = script.record(top, tmp_path / name, tmp_path / "kept" / name)
        kept = TESTING / name
        # a folder of a craft of `CRAFTS` also holds its `craft.json`
        made = [file.name for file in files] + (
            [script.CRAFT_FILE] if name in script.CRAFTS else [])
        assert sorted(path.name for path in kept.iterdir()) == sorted(made), (
            "run: pixi run -e studio python scripts/record_studio_session.py")
        for file in files:
            assert (kept / file.name).read_bytes() == file.read_bytes(), (
                f"{name}/{file.name} differs: run pixi run -e studio python "
                "scripts/record_studio_session.py")
        assert str(ROOT) not in (tmp_path / name / "session.json").read_text()


def test_the_recorded_crafts_of_the_text_panel_are_current(tmp_path):
    spec = importlib.util.spec_from_file_location("record_studio_session", SCRIPT)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    for name, top in script.CRAFTS.items():
        file = script.record_craft(top, tmp_path / name, tmp_path / "kept" / name)
        kept = TESTING / name / file.name
        assert kept.exists() and kept.read_bytes() == file.read_bytes(), (
            f"{name}/{file.name} differs: run pixi run -e studio python "
            "scripts/record_studio_session.py")
        text = file.read_text()
        assert str(ROOT) not in text
        assert all(m["type"] in ("session", "craft") for m in json.loads(text).values())


def step(craft, id):
    """The node `id` of the tree of the `craft` message `craft`."""
    found = find(craft["tree"], id)
    assert found is not None, id
    return found


def settled_open(client):
    """The messages and frames of one new connection, until each job of the session ended."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        return settled(ws)


def types(got):
    return [message["type"] for message, _ in got]


def job_states(got):
    """The states of each job, in the order of its messages, by job id."""
    states: dict[int, list[str]] = {}
    for message, _ in got:
        if message["type"] == "job":
            states.setdefault(message["id"], []).append(message["state"])
    return states


def test_a_reference_comes_as_float32_points_and_uint32_triangles(tmp_path):
    with TestClient(app(CAT, kept=tmp_path)) as client:
        got = settled_open(client)
    (header, frames), = [(m, f) for m, f in got if m["type"] == "reference"]
    assert [a["dtype"] for a in header["arrays"]] == ["f4", "u4"]
    assert [a["name"] for a in header["arrays"]] == ["points", "triangles"]
    (points_shape, triangles_shape) = (a["shape"] for a in header["arrays"])
    assert triangles_shape == [4, 3] and points_shape[1] == 3
    assert [len(frame) for frame in frames] == [points_shape[0] * 12, 4 * 12]
    assert header["name"] == "planform" and header["file"] == "planform.stl"
    assert header["groups"] == [{"name": "front_foil_planform", "layer": [], "colour": None,
                                 "visible": True, "first": 0, "count": 4}]
    jobs = {m["id"]: m["name"] for m, _ in got if m["type"] == "job"}
    assert jobs[1] == "read the reference planform"
    things = {m["id"]: (m["thing"], m["things"]) for m, _ in got if m["type"] == "job"}
    assert things[1] == ("references.planform", ["references.planform"])
    assert things[2] == ("rudder_stbd", ["rudder_stbd", "rudder_port"])
    assert all(name.startswith("measure ") for job, name in jobs.items() if job > 1)
    assert job_states(got)[1] == ["waiting", "running", "done"]
    assert all(states[-1] == "done" for states in job_states(got).values())
    last = [m for m, _ in got if m["type"] == "craft"][-1]
    reference = step(last, "references")["children"][0]
    assert (reference["state"], reference["count"]) == ("good", 1)


def guide_copy(folder):
    """A copy of the guide catamaran in `folder` (its `.foil` source by its absolute path) and
    the line of the key `file: planform.stl` of its top file."""
    shutil.copytree(CAT.parent, folder, ignore=shutil.ignore_patterns("build"))
    aft = folder / "aft.yaml"  # its source is a path from the folder of the guide
    aft.write_text(aft.read_text().replace("../../../../vessels", str(ROOT / "vessels")))
    lines = (folder / "cat.yaml").read_text().splitlines()
    (line,) = [k + 1 for k, text in enumerate(lines) if "file: planform.stl" in text]
    return folder / "cat.yaml", line


def test_a_reference_file_that_cannot_be_read_gives_its_error_and_the_craft_stays(tmp_path):
    # The error is placed at the `file` key of the reference in the top file.
    top, line = guide_copy(tmp_path / "guide")
    (top.parent / "planform.stl").write_text("solid broken\n  facet normal 0 0 1\n")
    with TestClient(app(top, kept=tmp_path / "kept")) as client:
        got = settled_open(client)
    kinds = types(got)
    ref = next(m for m, _ in got if m["type"] == "reference")
    assert ref["error"]["line"] == line and "part" in kinds
    assert ref["error"]["file"] == "cat.yaml" and ref["error"]["kind"] == "InvalidDefinition"
    assert ref["error"]["message"].startswith("references.planform.file: STL file ")
    assert "arrays" not in ref and ref["file"] == "planform.stl"
    assert job_states(got)[1][-1] == "failed"
    last = [m for m, _ in got if m["type"] == "craft"][-1]
    assert step(last, "references")["children"][0]["state"] == "error"
    assert last["vessel"] is not None


def test_a_missing_reference_file_is_an_error_of_the_text_at_its_file_key(tmp_path):
    # The text pass of the core refuses a reference file that does not exist: the craft does
    # not build, and no reference job runs.
    top, line = guide_copy(tmp_path / "guide")
    (top.parent / "planform.stl").unlink()
    with TestClient(app(top, kept=tmp_path / "kept")) as client:
        got = settled_open(client)
    assert types(got) == ["session", "craft"]
    (error,) = got[1][0]["errors"]
    assert (error["file"], error["line"], error["path"]) == (
        "cat.yaml", line, ["references", "planform", "file"])


def test_the_checks_stop_waiting_when_the_measures_are_done(tmp_path):
    with TestClient(app(MINIPOC, kept=tmp_path)) as client:
        got = settled_open(client)
    kinds = types(got)
    first = next(m for m, _ in got if m["type"] == "craft")
    assert any(row["state"] == "waiting" for row in first["checks"])
    last = [m for m, _ in got if m["type"] == "craft"][-1]
    assert all(r["state"] != "waiting" for r in last["checks"])
    assert any(r["name"] == "source_position" for r in last["checks"])
    parts = [part.name for part in scene_of(MINIPOC).parts]
    assert kinds.count("part") == len(parts)  # no part sent twice
    assert kinds.count("scene") == 1
    names = [m["name"] for m, _ in got if m["type"] == "job" and m["state"] == "waiting"]
    assert names[0] == "read the reference lifting_surfaces"
    assert "measure front_foil against its source" in names
    ended = {m["name"]: (m["state"], m["message"]) for m, _ in got
             if m["type"] == "job" and m["state"] not in ("waiting", "running")}
    assert all(state == "done" for name, (state, _) in ended.items()
               if name.startswith("measure ")), ended


def test_stop_of_a_reference_job_gives_stopped_and_the_server_answers(tmp_path, monkeypatch):
    monkeypatch.setitem(session_module.STEPS, "reference", "hydrosandbox_studio.testing:sleep_long")
    with TestClient(app(CAT, kept=tmp_path)) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "open", "protocol": PROTOCOL})
            got = until_running(ws)
            assert got[-1][0]["id"] == 1
            ws.send_json({"type": "stop", "job": 1})
            got += settled(ws, got)
        assert job_states(got)[1] == ["waiting", "running", "stopped"]
        assert all(states[-1] == "done" for job, states in job_states(got).items() if job > 1)
        again = opened(client)  # the server answers a new connection
        assert types(again)[:3] == ["session", "craft", "scene"]
        assert step(again[1][0], "references")["children"][0]["state"] == "missing"


def test_a_reload_during_the_jobs_gets_the_current_state_and_no_job_runs_twice(
        tmp_path, monkeypatch):
    monkeypatch.setitem(session_module.STEPS, "reference", "hydrosandbox_studio.testing:sleep_long")
    with (TestClient(app(CAT, kept=tmp_path)) as client, client.websocket_connect("/ws") as a,
          client.websocket_connect("/ws") as b):
        a.send_json({"type": "open", "protocol": PROTOCOL})
        got_a = until_running(a)
        b.send_json({"type": "open", "protocol": PROTOCOL})
        got_b = until_running(b)
        b.send_json({"type": "stop", "job": 1})
        got_a += settled(a, got_a)
        got_b += settled(b, got_b)
    assert job_states(got_b)[1] == ["running", "stopped"]  # the current state, then the change
    assert job_states(got_a)[1] == ["waiting", "running", "stopped"]
    assert set(job_states(got_a)) == set(job_states(got_b))
    assert all(states.count("running") == 1 for states in job_states(got_a).values())
    assert types(got_b)[:3] == ["session", "craft", "scene"]


def test_a_craft_that_needs_a_kept_cut_waits_for_its_load_job_then_opens(tmp_path):
    costly = importlib.util.spec_from_file_location("test_costly", COSTLY)
    assert costly is not None and costly.loader is not None
    module = importlib.util.module_from_spec(costly)
    costly.loader.exec_module(module)
    top = module._small_wing(tmp_path / "craft")
    with TestClient(app(top, kept=tmp_path / "kept")) as client:
        got = settled_open(client)
    crafts = [m for m, _ in got if m["type"] == "craft"]
    assert crafts[0]["vessel"] is None and crafts[0]["errors"] == []
    (row,) = crafts[0]["checks"]
    assert (row["name"], row["state"]) == ("step_cut", "waiting")
    assert step(crafts[0], "mesh")["mark"] == "busy"  # it waits for the cut
    # with no scene, Mass has the row of the body and the thing has its keys
    body, mass = step(crafts[0], "mass/body"), step(crafts[0], "mass")
    assert (body["thing"], body["mark"], mass["mark"]) == ("top.body", None, None)
    assert {key["key"] for key in crafts[0]["things"]["top.body"]["keys"]} >= {"mass_kg"}
    jobs = [m for m, _ in got if m["type"] == "job"]
    assert jobs[0]["name"] == "build the CAD parts" and jobs[-1]["state"] == "done"
    assert crafts[-1]["vessel"] is not None and crafts[-1]["generation"] == 2
    assert types(got).count("part") == 1 and "scene" in types(got)
    assert any(path.suffix == ".npz" for path in (tmp_path / "kept").rglob("*"))


def test_a_craft_with_no_mesh_key_comes_with_the_display_plan_and_its_failed_gate(tmp_path):
    # A craft with no `mesh` key: the session says that its mesh is the display plan.
    got = opened(TestClient(app(TWIN, kept=tmp_path)))
    kinds = [message["type"] for message, _ in got]
    parts = [part.name for part in scene_of(TWIN).parts]
    assert kinds == ["session", "craft", "scene", *["part"] * len(parts)]
    craft, scene = got[1][0], got[2][0]
    assert scene["plan_is_display"] is True
    assert step(craft, "mesh")["note"] == DISPLAY_NOTE
    assert any(row["name"] == "step_ratio" and row["state"] == "error"
               for row in craft["checks"])
    assert step(craft, "mesh/step_ratio")["mark"] == step(craft, "mesh")["mark"] == "fault"


def test_a_mesh_that_raises_keeps_the_craft_and_sends_no_scene(tmp_path, monkeypatch):
    def fails(*args, **kwargs):
        raise hs.InvalidGeometry("the mesh of a test fails")
    monkeypatch.setattr(hs, "mesh_unchecked", fails)
    got = opened(TestClient(app(TWIN, kept=tmp_path)))
    assert [message["type"] for message, _ in got] == ["session", "craft"]
    craft = got[1][0]
    assert craft["vessel"] is not None and craft["things"]
    assert (step(craft, "mesh")["state"], step(craft, "mesh")["mark"]) == ("error", "fault")
    assert step(craft, "mesh")["children"] == []  # no gate ran
    assert craft["errors"][0]["kind"] == "InvalidGeometry"
    assert step(craft, "mesh")["error"] == 0  # the craft builds and its mesh fails


def test_a_fault_of_the_studio_in_the_scene_is_an_error_of_the_craft_and_is_kept(
        tmp_path, monkeypatch, caplog):
    calls = []

    def fails(*args, **kwargs):
        calls.append(1)
        raise ValueError("a fault of a test")
    monkeypatch.setattr(hs.export, "scene", fails)
    client = TestClient(app(CAT, kept=tmp_path))
    got = opened(client)
    message = got[-1][0]
    assert message["type"] == "craft" and [m["type"] for m, _ in got] == ["session", "craft"]
    (error,) = message["errors"]
    assert error["kind"] == "InternalError"
    assert "fault of the studio" in error["message"] and "ValueError: a fault of a test" in (
        error["message"])
    assert message["vessel"] is not None and step(message, "mesh")["state"] == "error"
    assert step(message, "mesh")["children"] == []  # no gate ran
    assert any(record.exc_info is not None for record in caplog.records)  # the traceback
    again = opened(client)  # a reload of the page: the same picture, no new load
    assert again[-1][0]["errors"] == message["errors"] and calls == [1]


def test_a_fault_of_the_studio_in_the_load_gives_a_craft_with_no_vessel(tmp_path, monkeypatch):
    def fails(*args, **kwargs):
        raise RuntimeError("a fault of a test")
    monkeypatch.setattr(hs.craft, "load", fails)
    got = opened(TestClient(app(CAT, kept=tmp_path)))
    craft = got[-1][0]
    assert craft["type"] == "craft" and craft["vessel"] is None
    assert [error["kind"] for error in craft["errors"]] == ["InternalError"]
    assert (step(craft, "mesh")["state"], step(craft, "mesh")["mark"]) == ("missing", "unchecked")
    assert step(craft, "mesh")["children"] == []


def test_a_top_file_that_goes_away_after_session_gives_the_craft_of_the_text_of_session(
        tmp_path, monkeypatch):
    # The load reads the texts of the `session` message: the text and the picture agree.
    folder = tmp_path / "twin"
    shutil.copytree(TWIN.parent, folder)
    top = folder / "twin.yaml"
    first = session_module.session_message

    def then_removed(path):
        message = first(path)
        top.unlink()
        return message
    monkeypatch.setattr(session_module, "session_message", then_removed)
    got = opened(TestClient(app(top, kept=tmp_path / "kept")))
    assert types(got)[:3] == ["session", "craft", "scene"]
    craft = got[1][0]
    assert craft["vessel"]["name"] == "twin" and craft["errors"] == []
    assert not top.exists()


def last_craft(got):
    return [m for m, _ in got if m["type"] == "craft"][-1]


def nothing_waits(craft):
    """No row and no node of a `craft` message waits, and no node has the mark `busy`."""
    nodes = list(craft["tree"])
    while nodes:
        node = nodes.pop()
        assert node["state"] != "waiting" and node["mark"] != "busy", node
        nodes.extend(node["children"])
    assert all(row["state"] != "waiting" for row in craft["checks"]), craft["checks"]
    # each row that a job ended has the mark of its new state (ruling S21)
    assert all(row["mark"] == MARK_OF_STATE[row["state"]] for row in craft["checks"])


def test_a_measure_that_fails_makes_its_rows_errors_and_nothing_waits(tmp_path, monkeypatch):
    monkeypatch.setitem(session_module.STEPS, "measure", "hydrosandbox_studio.testing:fails")
    with TestClient(app(CAT, kept=tmp_path)) as client:
        got = settled_open(client)
    states = job_states(got)
    assert states[1][-1] == "done" and [states[2][-1], states[3][-1]] == ["failed", "failed"]
    last = last_craft(got)
    nothing_waits(last)
    rows = [row for row in last["checks"] if row["name"] == "source_position"]
    assert {row["thing"] for row in rows} == {"rudder_stbd", "rudder_port", "elevator_stbd",
                                              "elevator_port"}
    assert all((row["state"], row["message"], row["mark"]) == ("error", "a fault of a test",
                                                               "fault") for row in rows)
    assert {part: step(last, f"parts/aft/{part}")["mark"] for part in (
        "rudder_stbd", "rudder_port", "elevator_stbd", "elevator_port")} == dict.fromkeys(
        ("rudder_stbd", "rudder_port", "elevator_stbd", "elevator_port"), "fault")
    assert step(last, "parts")["mark"] == "fault" and step(last, "mesh")["mark"] == "checked"
    assert step(last, "references")["children"][0]["state"] == "good"
    assert types(got).count("craft") == 2


def test_a_stopped_reference_with_no_measure_gives_its_error_and_a_final_craft(
        tmp_path, monkeypatch):
    with TestClient(app(CAT, kept=tmp_path)) as client:  # the measures are kept
        settled_open(client)
    shutil.rmtree(tmp_path / "reference")
    monkeypatch.setitem(session_module.STEPS, "reference", "hydrosandbox_studio.testing:sleep_long")
    with TestClient(app(CAT, kept=tmp_path)) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        got = until_running(ws)
        ws.send_json({"type": "stop", "job": 1})
        got += settled(ws, got)
    assert job_states(got) == {1: ["waiting", "running", "stopped"]}  # no measure job
    (ref,) = [m for m, _ in got if m["type"] == "reference"]
    assert ref["error"]["kind"] == "Stopped" and "stopped" in ref["error"]["message"]
    last = last_craft(got)
    nothing_waits(last)
    assert step(last, "references")["children"][0]["state"] == "missing"
    assert types(got)[-1] == "job" and types(got)[-2] == "craft"  # the effects first


def test_a_kept_reference_comes_with_no_job(tmp_path):
    with TestClient(app(CAT, kept=tmp_path)) as client:
        first = settled_open(client)
    with TestClient(app(CAT, kept=tmp_path)) as client:
        again = settled_open(client)
    assert "job" not in types(again)  # the reference and the measures are kept
    (ref,) = [(m, f) for m, f in again if m["type"] == "reference"]
    (old,) = [(m, f) for m, f in first if m["type"] == "reference"]
    assert {k: v for k, v in ref[0].items() if k != "t_s"} == {
        k: v for k, v in old[0].items() if k != "t_s"} and ref[1] == old[1]
    nothing_waits(last_craft(again))


def test_a_failed_load_job_gives_an_error_row_and_no_new_job(tmp_path, monkeypatch):
    costly = importlib.util.spec_from_file_location("test_costly", COSTLY)
    assert costly is not None and costly.loader is not None
    module = importlib.util.module_from_spec(costly)
    costly.loader.exec_module(module)
    top = module._small_wing(tmp_path / "craft")
    monkeypatch.setitem(session_module.STEPS, "load", "hydrosandbox_studio.testing:fails")
    with TestClient(app(top, kept=tmp_path / "kept")) as client:
        got = settled_open(client)
    assert job_states(got) == {1: ["waiting", "running", "failed"]}
    last = last_craft(got)
    nothing_waits(last)
    (row,) = last["checks"]
    assert (row["name"], row["state"], row["message"]) == ("step_cut", "error",
                                                           "a fault of a test")
    # the row of the load is on no thing: it is not a gate, and its fault is the mark of Mesh
    assert step(last, "mesh")["mark"] == "fault" and step(last, "mesh")["children"] == []
    assert step(last, "mesh")["note"] == NO_CUT_NOTE and last["vessel"] is None


def test_a_fault_after_a_job_fails_that_job_and_the_others_go_on(tmp_path, monkeypatch):
    def fails(*args, **kwargs):
        raise ValueError("a fault of a test")
    monkeypatch.setattr(session_module, "kept_reference", fails)
    with TestClient(app(CAT, kept=tmp_path)) as client:
        got = settled_open(client)
    jobs = {m["id"]: m for m, _ in got if m["type"] == "job"}
    assert jobs[1]["state"] == "failed" and "a fault of the studio" in jobs[1]["message"]
    assert "ValueError: a fault of a test" in jobs[1]["message"]
    assert jobs[2]["state"] == jobs[3]["state"] == "done"
    (ref,) = [m for m, _ in got if m["type"] == "reference"]
    assert ref["error"]["kind"] == "InternalError"
    last = last_craft(got)
    nothing_waits(last)
    assert step(last, "references")["children"][0]["state"] == "error"
    assert all(row["state"] == "good" for row in last["checks"])  # the measures are in


def test_a_reference_over_the_budget_gives_its_error_at_its_entry(tmp_path, monkeypatch):
    # With no `deflection_mm`, the core places `OverBudget` at the entry of the reference
    # (`references.planform`), not at its `file` key (hs.craft.reference).
    monkeypatch.setattr(hs.reference, "BUDGET", 1)
    lines = CAT.read_text().splitlines()
    (line,) = [k + 1 for k, text in enumerate(lines) if text.startswith("  planform:")]
    with TestClient(app(CAT, kept=tmp_path)) as client:
        got = settled_open(client)
    (ref,) = [m for m, _ in got if m["type"] == "reference"]
    error = ref["error"]
    assert (error["kind"], error["file"], error["line"]) == ("OverBudget", "cat.yaml", line)
    assert "more than the budget of 1" in error["message"]
    assert error["message"].startswith("references.planform: ")
    nothing_waits(last_craft(got))


def test_a_broken_reference_does_not_stop_the_other_reference(tmp_path):
    top, _ = guide_copy(tmp_path / "guide")
    (top.parent / "broken.stl").write_text("solid broken\n  facet normal 0 0 1\n")
    top.write_text(top.read_text() + "  broken:\n    file: broken.stl\n    unit: mm\n"
                   "    axes: planform_cad\n")
    with TestClient(app(top, kept=tmp_path / "kept")) as client:
        got = settled_open(client)
    references = {m["name"]: (m, f) for m, f in got if m["type"] == "reference"}
    assert set(references) == {"planform", "broken"}
    assert "error" in references["broken"][0] and "arrays" not in references["broken"][0]
    assert "error" not in references["planform"][0] and len(references["planform"][1]) == 2
    children = {c["label"]: c["state"] for c in step(last_craft(got), "references")["children"]}
    assert children == {"planform": "good", "broken": "error"}
    assert step(last_craft(got), "references")["state"] == "error"
    # the marks of each message, as the session knows the references then (ruling S10)
    assert references["planform"][0]["marks"] == {"references/planform": None,
                                                  "references": "busy"}  # broken waits
    assert references["broken"][0]["marks"] == {"references/broken": "fault",
                                                "references": "fault"}
    assert step(last_craft(got), "references")["mark"] == "fault"


def test_a_reference_message_gives_the_marks_of_its_row_and_of_references(tmp_path):
    with TestClient(app(CAT, kept=tmp_path)) as client:
        got = settled_open(client)
    (ref,) = [m for m, _ in got if m["type"] == "reference"]
    assert ref["marks"] == {"references/planform": None, "references": None}
    # a second reference: the group waits in the message of the first, not of the second
    top, _ = guide_copy(tmp_path / "guide")
    top.write_text(top.read_text() + "  second:\n    file: planform.stl\n    unit: mm\n"
                   "    axes: planform_cad\n")
    with TestClient(app(top, kept=tmp_path / "kept")) as client:
        got = settled_open(client)
    assert [m["marks"] for m, _ in got if m["type"] == "reference"] == [
        {"references/planform": None, "references": "busy"},
        {"references/second": None, "references": None}]


def places_of(craft, file):
    """The line of each value of `file` in a `craft` message, by its path."""
    return {tuple(p["path"]): p["line"] for p in craft["places"] if p["file"] == file}


def test_an_edit_then_a_new_open_loads_the_new_text_under_a_new_generation(tmp_path):
    top, _ = guide_copy(tmp_path / "guide")
    client = TestClient(app(top, kept=tmp_path / "kept"))
    first = opened(client)
    top.write_text("# one\n# two\n" + top.read_text().replace("mass_kg: 71.1", "mass_kg: 81.1"))
    second = opened(client)
    before, after = first[1][0], second[1][0]
    assert after["generation"] == before["generation"] + 1
    assert after["vessel"]["id"] != before["vessel"]["id"]
    assert hs.craft.load(top, costly="kept", store=hs.store.Store(None)).vessel.id == (
        after["vessel"]["id"])
    files = {f["path"]: f["text"] for f in second[0][0]["files"]}
    assert files["cat.yaml"] == top.read_text()
    old, new = places_of(before, "cat.yaml"), places_of(after, "cat.yaml")
    assert old.keys() == new.keys() and all(new[k] == old[k] + 2 for k in old)
    assert types(second)[:3] == ["session", "craft", "scene"]
    assert after["generation"] == second[2][0]["generation"]


def test_a_new_open_with_no_change_of_files_keeps_the_generation_and_does_not_load(
        tmp_path, monkeypatch):
    loads = []
    first_load = session_module.load_picture

    def counted(*args):
        loads.append(args)
        return first_load(*args)
    monkeypatch.setattr(session_module, "load_picture", counted)
    client = TestClient(app(CAT, kept=tmp_path))
    first, second = opened(client), opened(client)
    assert len(loads) == 1
    assert first[1][0]["generation"] == second[1][0]["generation"] == 1


def test_an_edit_that_makes_an_error_goes_to_each_connection_with_no_vessel(tmp_path):
    top, _ = guide_copy(tmp_path / "guide")
    client = TestClient(app(top, kept=tmp_path / "kept"))
    with client.websocket_connect("/ws") as a:
        a.send_json({"type": "open", "protocol": PROTOCOL})
        received(a)
        top.write_text(top.read_text().replace("mass_kg: 71.1", "mass_kgg: 71.1"))
        second = opened(client)
        pushed = received(a)  # the open of the other page loads again: this page gets it too
    for got in (second, pushed):
        assert types(got) == ["session", "craft"]
        session, craft = got[0][0], got[1][0]
        assert "mass_kgg" in {f["path"]: f["text"] for f in session["files"]}["cat.yaml"]
        assert craft["generation"] == 2 and craft["vessel"] is None and craft["old"] is False
        assert craft["errors"] and craft["errors"][0]["file"] == "cat.yaml"
        assert step(craft, "mesh")["state"] == "missing"


def test_an_edit_during_the_jobs_stops_the_jobs_of_the_old_picture(tmp_path, monkeypatch):
    monkeypatch.setitem(session_module.STEPS, "reference", "hydrosandbox_studio.testing:sleep_long")
    top, _ = guide_copy(tmp_path / "guide")
    with (TestClient(app(top, kept=tmp_path / "kept")) as client,
          client.websocket_connect("/ws") as a):
        a.send_json({"type": "open", "protocol": PROTOCOL})
        got = until_running(a)
        top.write_text(top.read_text().replace("mass_kg: 71.1", "mass_kg: 81.1"))
        first = got[-1][0]["id"]
        with client.websocket_connect("/ws") as b:
            b.send_json({"type": "open", "protocol": PROTOCOL})
            got_b = received(b)
            with deadline(LIMIT_S, "the job of the new picture runs"):
                while not (got_b[-1][0]["type"] == "job" and got_b[-1][0]["id"] != first
                           and got_b[-1][0]["state"] == "running"):
                    message = b.receive_json()
                    got_b.append((message, [b.receive_bytes() for _ in message.get("arrays", ())]))
            b.send_json({"type": "stop", "job": got_b[-1][0]["id"]})
            got_b += settled(b, got_b)
    states = job_states(got_b)
    assert states[first][-1] == "stopped"  # the job of the old picture
    stale = [m for m, _ in got_b if m["type"] == "job" and m["id"] == first][-1]
    assert "files changed" in stale["message"]
    crafts = [m for m, _ in got_b if m["type"] == "craft"]
    assert {craft["generation"] for craft in crafts} == {2}
    assert job_states(got)[first][:2] == ["waiting", "running"]


class Closed(Exception):
    """The send of a page that closed."""


async def fails_at_craft(message, frames):
    """The send of a page that closes at the `craft` message (after the load)."""
    if message["type"] == "craft":
        raise Closed("the page closed")


async def until(test, what):
    """Wait until `test()` is true, with a deadline."""
    with anyio.fail_after(LIMIT_S):
        while not test():
            await anyio.sleep(0.05)
    assert test(), what


def ended(session, generation):
    """Each job of `generation` that the session submitted ended."""
    jobs = [job for job in session._jobs.values() if job.generation == generation]
    return bool(jobs) and all(job.message["state"] in session_module.FINAL for job in jobs)


@pytest.mark.anyio
async def test_a_reload_whose_page_fails_gives_the_true_end_of_the_new_generation(
        tmp_path, monkeypatch):
    # Page B opens after an edit and closes during the load: the jobs of generation 1, which
    # the load stops, do not finish generation 2, and the jobs of generation 2 run with no
    # other open.
    monkeypatch.setitem(session_module.STEPS, "reference", "hydrosandbox_studio.testing:sleep_long")
    top, _ = guide_copy(tmp_path / "guide")
    session = Session(top, tmp_path / "kept")
    got_a: list[dict] = []

    async def send_a(message, frames):
        got_a.append(message)

    def job_of(state, generation):
        return next((m["id"] for m in got_a if m["type"] == "job" and m["state"] == state
                     and session._jobs[m["id"]].generation == generation), None)

    async with anyio.create_task_group() as group:
        group.start_soon(session.run)
        await session.open(send_a)
        await until(lambda: job_of("running", 1) is not None, "a job of generation 1 runs")
        old = job_of("running", 1)
        assert old is not None
        top.write_text(top.read_text().replace("mass_kg: 71.1", "mass_kg: 81.1"))
        with pytest.raises(Closed):
            await session.open(fails_at_craft)
        # The jobs that waited can give `stopped` before the job that ran: wait for this job.
        await until(lambda: session._jobs[old].message["state"] == "stopped",
                    "the job of generation 1 that ran stopped")
        assert 2 not in session._finished
        assert all(waits(m) for m in got_a if m["type"] == "craft" and m["generation"] == 2)
        assert session._started == 2 and {session._jobs[n].generation
                                          for n in session._planned} == {2}
        await until(lambda: job_of("running", 2) is not None, "a job of generation 2 runs")
        new = job_of("running", 2)
        assert new is not None
        session.stop(new)  # the reference job: then the measures run
        await until(lambda: any(m["type"] == "craft" and m["generation"] == 2 and not waits(m)
                                for m in got_a), "the final craft of generation 2")
        assert ended(session, 2) and 2 in session._finished
        group.cancel_scope.cancel()
    final = [m for m in got_a if m["type"] == "craft" and m["generation"] == 2 and not waits(m)]
    assert len(final) == 1
    rows = [row for row in final[0]["checks"] if row["name"] == "source_position"]
    assert len(rows) == 4 and all(row["state"] == "good" for row in rows), rows
    nothing_waits(final[0])


@pytest.mark.anyio
async def test_a_first_open_whose_page_fails_after_the_load_still_submits_its_jobs(tmp_path):
    session = Session(CAT, kept=tmp_path)
    async with anyio.create_task_group() as group:
        group.start_soon(session.run)
        await until(lambda: session._worker is not None, "the worker of the session")
        with pytest.raises(Closed):
            await session.open(fails_at_craft)
        assert session._started == 1 and session._planned  # with no later open
        await until(lambda: ended(session, 1) and 1 in session._finished,
                    "the end of the jobs of generation 1")
        group.cancel_scope.cancel()
    assert session._picture is not None
    nothing_waits(session._picture.craft)
    states = {job.kind: job.message["state"] for job in session._jobs.values()}
    assert states == {"reference": "done", "measure": "done"}


@pytest.mark.parametrize("top", [MINIPOC, TWIN], ids=["minipoc", "twin"])
def test_mesh_has_a_row_for_each_gate_with_its_count_its_note_and_its_mark(tmp_path, top):
    craft = opened(TestClient(app(top, kept=tmp_path)))[1][0]
    rows = [row for row in craft["checks"] if row["thing"] is not None
            and row["name"] != WAITING_GATE]
    gates = step(craft, "mesh")["children"]
    assert [gate["gate"] for gate in gates] == list(dict.fromkeys(row["name"] for row in rows))
    assert sum(gate["count"] for gate in gates) == len(rows) > 0
    marks = {"error": "fault", "waiting": "busy", "missing": "unchecked", "good": "checked"}
    for gate in gates:
        states = [row["state"] for row in rows if row["name"] == gate["gate"]]
        assert gate["id"] == f"mesh/{gate['gate']}" and gate["label"] == gate["gate"]
        assert gate["note"] == f"{states.count('good')} of {len(states)} good"
        worst = next(state for state in ("error", "waiting", "missing", "good")
                     if state in states)
        assert (gate["state"], gate["mark"]) == (worst, marks[worst])
    if top == TWIN:
        assert step(craft, "mesh/step_ratio")["mark"] == "fault"
