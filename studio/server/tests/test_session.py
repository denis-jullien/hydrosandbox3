"""The session: from a top file to the messages of the picture, on the websocket."""

import importlib.util
import shutil
from pathlib import Path

import anyio
import pytest
from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.session import Session
from hydrosandbox_studio.testing import received
from starlette.testclient import TestClient

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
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
