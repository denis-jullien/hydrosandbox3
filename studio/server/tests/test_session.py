"""The session: from a top file to the messages of the picture, on the websocket."""

import importlib.util
import shutil
from pathlib import Path

import anyio
import pytest
from hydrosandbox_studio import session as session_module
from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.session import Session
from hydrosandbox_studio.testing import received
from hydrosandbox_studio.tree import DISPLAY_NOTE
from starlette.testclient import TestClient

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
TWIN = ROOT / "tests" / "craft" / "data" / "twin" / "twin.yaml"
RECORD = ROOT / "studio" / "web" / "src" / "lib" / "testing" / "cat"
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
    states = {node["label"]: node["state"] for node in craft["tree"]}
    assert states["Parts"] == "error" and states["Mesh"] == "missing"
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


def test_the_recorded_session_of_the_page_is_current(tmp_path):
    spec = importlib.util.spec_from_file_location("record_studio_session", SCRIPT)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    files = script.record(tmp_path / "cat", tmp_path / "kept")
    assert sorted(path.name for path in RECORD.iterdir()) == sorted(f.name for f in files), (
        "run: pixi run -e studio python scripts/record_studio_session.py")
    for file in files:
        assert (RECORD / file.name).read_bytes() == file.read_bytes(), (
            f"{file.name} differs: run pixi run -e studio python scripts/record_studio_session.py")
    assert str(ROOT) not in (tmp_path / "cat" / "session.json").read_text()


def step(craft, label):
    return next(each for each in craft["tree"] if each["label"] == label)


def test_a_craft_with_no_mesh_key_comes_with_the_display_plan_and_its_failed_gate(tmp_path):
    # Review Focus 5, through the session: the plan choice is the one of the session.
    got = opened(TestClient(app(TWIN, kept=tmp_path)))
    kinds = [message["type"] for message, _ in got]
    parts = [part.name for part in scene_of(TWIN).parts]
    assert kinds == ["session", "craft", "scene", *["part"] * len(parts)]
    craft, scene = got[1][0], got[2][0]
    assert scene["plan_is_display"] is True
    assert step(craft, "Mesh")["note"] == DISPLAY_NOTE
    assert any(row["name"] == "step_ratio" and row["state"] == "error"
               for row in craft["checks"])
    assert step(craft, "Checks")["state"] == "error"


def test_a_mesh_that_raises_keeps_the_craft_and_sends_no_scene(tmp_path, monkeypatch):
    def fails(*args, **kwargs):
        raise hs.InvalidGeometry("the mesh of a test fails")
    monkeypatch.setattr(hs, "mesh_unchecked", fails)
    got = opened(TestClient(app(TWIN, kept=tmp_path)))
    assert [message["type"] for message, _ in got] == ["session", "craft"]
    craft = got[1][0]
    assert craft["vessel"] is not None and craft["things"]
    assert step(craft, "Mesh")["state"] == "error"
    assert step(craft, "Checks")["state"] == "missing"
    assert craft["errors"][0]["kind"] == "InvalidGeometry"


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
    assert message["vessel"] is not None and step(message, "Mesh")["state"] == "error"
    assert step(message, "Checks")["state"] == "missing"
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
    assert step(craft, "Mesh")["state"] == "missing"
    assert step(craft, "Checks")["state"] == "missing"


def test_a_top_file_that_goes_away_after_session_is_an_error_of_the_craft(
        tmp_path, monkeypatch):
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
    assert [message["type"] for message, _ in got] == ["session", "craft"]
    craft = got[1][0]
    assert craft["vessel"] is None and craft["errors"][0]["file"] == "twin.yaml"
    assert step(craft, "Mesh")["state"] == "missing"
