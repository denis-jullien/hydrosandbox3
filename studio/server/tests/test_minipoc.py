"""The picture of the reference boat (the MiniPOC), with a real worker process on a copy of its
folder: the two reference reads are stopped while they wait (their arrays are about 15 MB)."""

from pathlib import Path

from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.testing import copied, until
from starlette.testclient import TestClient

MINIPOC = Path(__file__).resolve().parents[3] / "vessels" / "minipoc" / "minipoc.py"


def lines_of(craft_file, name):
    """The lines of the function `name` of `craft_file`: from its `def` to the line before the
    next `def` at the start of a line."""
    lines = craft_file.read_text().splitlines()
    first = next(k for k, line in enumerate(lines, 1) if line.startswith(f"def {name}("))
    end = next((k for k, line in enumerate(lines, 1) if k > first and line.startswith("def ")),
               len(lines) + 1)
    return range(first, end)


def test_the_minipoc_with_its_reads_stopped(tmp_path):
    craft = copied(MINIPOC, tmp_path)
    got = []
    with TestClient(app(craft, page=tmp_path / "no page")) as client, \
            client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        stopped = set()

        def done(message):
            if (message["type"] == "job" and message["name"].startswith("reference ")
                    and message["state"] == "waiting" and message["id"] not in stopped):
                stopped.add(message["id"])
                ws.send_json({"type": "stop", "job": message["id"]})
            return message["type"] == "picture" and message["state"] == "complete"

        got = until(ws, done, limit_s=30.0)
    headers = [header for header, _ in got]
    jobs = {header["name"]: header["state"] for header in headers if header["type"] == "job"}
    # a stop that comes too late gives a read and its 15 MB: the test must say so
    assert jobs == {"mesh": "done", "reference minipoc_surfaces_and_points": "stopped",
                    "reference MINIPOC_2m_cut": "stopped", "sources": "done"}
    assert len(stopped) == 2
    assert [header["error"]["kind"] for header in headers if header["type"] == "reference"] == [
        "Stopped", "Stopped"]
    assert len([header for header in headers if header["type"] == "part"]) == 9
    solve = [header for header in headers if header["type"] == "solve"][-1]
    assert solve["mesh"]["state"] == "current"
    assert solve["tables"]["state"] == "no store"
    things = next(header for header in headers if header["type"] == "craft")["things"]
    assert things["front_foil"]["line"] in lines_of(craft, "front_parts")
    assert things["elevator_stbd"]["line"] in lines_of(craft, "aft_unit")
    assert len(next(header for header in headers if header["type"] == "craft")["files"]) == 4
    assert len([header for header in headers if header["type"] == "source"]) == 4
