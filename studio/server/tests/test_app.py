"""The app of the studio server: the page, the websocket, the messages of the page and the module
`python -m hydrosandbox_studio`."""

import array
import fcntl
import json
import logging
import os
import re
import select
import signal
import socket
import subprocess
import sys
import termios
import time
import webbrowser
from pathlib import Path

import anyio
import httpx2
import numpy as np
import pytest
import uvicorn
from hydrosandbox_studio import registry
from hydrosandbox_studio import session as session_module
from hydrosandbox_studio.__main__ import GRACEFUL_S, main
from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import (
    EDITOR_TYPES,
    LIVE_TYPES,
    MOST_LINES,
    PROTOCOL,
    ROLES,
    TAP_TYPES,
    TapFrames,
    frame_bytes,
    page_message,
    refusal,
    role,
    tap_message,
)
from hydrosandbox_studio.registry import Entry
from hydrosandbox_studio.testing import SMALL, copied, deadline, during, until
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.sync.client import connect

ADDRESS = re.compile(r"hs studio: http://127\.0\.0\.1:(\d+)$")


@pytest.fixture
def configs(monkeypatch):
    """The configs of the servers of uvicorn, which run no loop here."""
    found = []

    class Server:
        def __init__(self, config):
            found.append(config)

        def run(self, sockets):
            sockets[0].close()

    monkeypatch.setattr(uvicorn, "Server", Server)
    return found


def test_the_page_is_served_and_an_old_protocol_is_refused(tmp_path):
    (tmp_path / "index.html").write_text("<title>studio</title>")
    client = TestClient(app(SMALL, page=tmp_path))
    assert "studio" in client.get("/").text
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": 5})  # a page of the studio with no live desk
        refused = ws.receive_json()
    assert refused["type"] == "refused" and PROTOCOL == 6
    # both numbers, then the three remedies in the order of their cost
    message = refused["message"]
    assert "the page uses protocol 5 and the server uses protocol 6" in message
    remedies = ["load the page again", "start the server again",
                "build the page again (pixi run -e studio build-page)"]
    assert [message.index(remedy) for remedy in remedies] == sorted(
        message.index(remedy) for remedy in remedies)


def test_no_built_page_gives_a_page_that_says_how_to_build_it(tmp_path, monkeypatch):
    # A folder with no index.html is "no built page".
    monkeypatch.setenv("HYDROSANDBOX_STUDIO_PAGE", str(tmp_path))
    assert "pixi run -e studio build-page" in TestClient(app(SMALL, page=None)).get("/").text


def test_a_binary_first_frame_is_refused(tmp_path):
    with TestClient(app(SMALL, page=tmp_path)).websocket_connect("/ws") as ws:
        ws.send_bytes(b'{"type": "open", "protocol": 6}')
        refused = ws.receive_json()
    assert refused["type"] == "refused" and "binary" in refused["message"]


def _origin_closes(client, origin, url="ws://127.0.0.1:8123/ws"):
    """The close code when a websocket with `origin` opens, or None when it is accepted (an
    old protocol then gets `refused`: no worker is needed)."""
    headers = {} if origin is None else {"origin": origin}
    try:
        with client.websocket_connect(url, headers=headers) as ws:
            ws.send_json({"type": "open", "protocol": 4})
            assert ws.receive_json()["type"] == "refused"
    except WebSocketDisconnect as closed:
        return closed.code
    return None


def test_a_websocket_from_another_origin_is_closed_before_any_message(monkeypatch, tmp_path):
    monkeypatch.setenv("HYDROSANDBOX_STUDIO_ORIGINS", "http://127.0.0.1:5173, http://localhost:5174/")
    client = TestClient(app(SMALL, page=tmp_path))
    assert _origin_closes(client, "http://127.0.0.1:8123") is None
    assert _origin_closes(client, "http://localhost:8123", "ws://localhost:8123/ws") is None
    assert _origin_closes(client, None) is None
    assert _origin_closes(client, "http://evil.example") == 1008
    assert _origin_closes(client, "http://127.0.0.1:9999") == 1008
    assert _origin_closes(client, "http://evil.example", "ws://evil.example/ws") == 1008
    assert _origin_closes(client, "null") == 1008
    assert _origin_closes(client, "http://127.0.0.1:5173") is None
    assert _origin_closes(client, "http://localhost:5174") is None


def test_no_more_origins_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("HYDROSANDBOX_STUDIO_ORIGINS", raising=False)
    assert _origin_closes(TestClient(app(SMALL, page=tmp_path)), "http://127.0.0.1:5173") == 1008


def test_a_message_of_the_page_is_read_only_when_it_is_whole():
    assert page_message('{"type": "stop", "job": 3}') == {"type": "stop", "job": 3}
    assert page_message(
        '{"type": "set_param", "name": "mass_kg", "value": 13, "set": "ballast"}') == {
        "type": "set_param", "name": "mass_kg", "value": 13.0, "set": "ballast"}
    assert page_message('{"type": "set_param", "name": "mass_kg", "value": 13, "set": null}') == {
        "type": "set_param", "name": "mass_kg", "value": 13.0, "set": None}
    assert page_message('{"type": "use_set", "set": "ballast"}') == {
        "type": "use_set", "set": "ballast"}
    assert page_message('{"type": "use_set", "set": null}') == {"type": "use_set", "set": None}
    longest = "m" * 256
    assert page_message(json.dumps({"type": "set_param", "name": longest, "value": 1,
                                    "set": longest})) == {
        "type": "set_param", "name": longest, "value": 1.0, "set": longest}
    assert page_message(json.dumps({"type": "use_set", "set": longest})) == {
        "type": "use_set", "set": longest}
    assert page_message('{"type": "reveal", "file": "small.py", "line": 18, "code": "ab"}') == {
        "type": "reveal", "file": "small.py", "line": 18, "code": "ab"}
    assert page_message(json.dumps({"type": "reveal", "file": "small.py", "line": MOST_LINES,
                                    "code": "ab"})) is not None
    assert page_message('{"type": "select", "things": ["wing", "flaps.flap"]}') == {
        "type": "select", "things": ["wing", "flaps.flap"]}
    assert page_message(json.dumps({"type": "select", "things": ["t"] * 64})) == {
        "type": "select", "things": ["t"] * 64}
    for text in (None, "not json", "[1]", '{"type": "buffer", "job": 3}',
                 '{"type": "reveal", "file": "small.py", "line": 0, "code": "ab"}',
                 '{"type": "reveal", "file": "small.py", "line": "18", "code": "ab"}',
                 '{"type": "reveal", "file": "small.py", "line": true, "code": "ab"}',
                 '{"type": "reveal", "file": "small.py", "line": 18.0, "code": "ab"}',
                 json.dumps({"type": "reveal", "file": "small.py", "line": MOST_LINES + 1,
                             "code": "ab"}),
                 '{"type": "reveal", "file": "small.py", "line": 18}',
                 '{"type": "reveal", "file": "", "line": 18, "code": "ab"}',
                 '{"type": "select", "things": []}', '{"type": "select"}',
                 '{"type": "select", "things": [3]}', '{"type": "select", "things": [""]}',
                 json.dumps({"type": "select", "things": ["t"] * 65}),
                 json.dumps({"type": "select", "things": ["t" * 257]}),
                 json.dumps({"type": "reveal", "file": "f" * 257, "line": 1, "code": "ab"}),
                 '{"type": "stop", "job": "3"}', '{"type": "stop", "job": true}',
                 '{"type": "stop"}', '{"type": "open", "protocol": 6}',
                 '{"type": "set_param", "name": "mass_kg", "value": "13", "set": null}',
                 '{"type": "set_param", "name": "mass_kg", "value": true, "set": null}',
                 '{"type": "set_param", "name": "mass_kg", "value": NaN, "set": null}',
                 '{"type": "set_param", "name": "mass_kg", "value": Infinity, "set": null}',
                 '{"type": "set_param", "name": "mass_kg", "value": 1e999, "set": null}',
                 '{"type": "set_param", "name": "mass_kg", "value": 1' + "0" * 400
                 + ', "set": null}',
                 '{"type": "set_param", "name": "", "value": 13, "set": null}',
                 '{"type": "set_param", "name": 3, "value": 13, "set": null}',
                 '{"type": "set_param", "value": 13, "set": null}',
                 # the old form, with no set: not whole
                 '{"type": "set_param", "name": "mass_kg", "value": 13}',
                 '{"type": "set_param", "name": "mass_kg", "value": 13, "set": ""}',
                 '{"type": "set_param", "name": "mass_kg", "value": 13, "set": 3}',
                 json.dumps({"type": "set_param", "name": "m" * 257, "value": 1, "set": None}),
                 json.dumps({"type": "set_param", "name": "m", "value": 1, "set": "s" * 257}),
                 json.dumps({"type": "use_set", "set": "s" * 257}),
                 '{"type": "use_set", "set": 3}', '{"type": "use_set", "set": ""}',
                 '{"type": "use_set"}'):
        assert page_message(text) is None, text


def test_the_role_of_a_client():
    assert role(json.dumps({"type": "open", "protocol": PROTOCOL})) == "page"
    assert role(json.dumps({"type": "open", "protocol": PROTOCOL, "role": "page"})) == "page"
    assert role(json.dumps({"type": "open", "protocol": PROTOCOL, "role": "editor"})) == "editor"
    for known in ("page", "editor"):
        assert refusal(json.dumps({"type": "open", "protocol": PROTOCOL, "role": known})) is None
    assert ROLES == ("page", "editor", "tap")
    tap = {"type": "open", "protocol": PROTOCOL, "role": "tap", "source": "plant"}
    assert refusal(json.dumps(tap)) is None and role(json.dumps(tap)) == "tap"
    assert refusal(json.dumps({"type": "open", "protocol": PROTOCOL, "role": "robot"})) == (
        "the role 'robot' is not known: a client is a page, an editor or a tap")
    # a tap gives its source, and the server knows only "plant"
    no_source = {key: value for key, value in tap.items() if key != "source"}
    for opened in (no_source, {**tap, "source": "boat"}, {**tap, "source": None},
                   {**tap, "source": 3}):
        message = refusal(json.dumps(opened))
        assert message is not None and "source" in message and "'plant'" in message, opened


def test_a_tap_of_another_protocol_gets_words_for_a_tap():
    message = refusal(json.dumps({"type": "open", "protocol": 5, "role": "tap",
                                  "source": "plant"}))
    assert message is not None
    assert "the tap uses protocol 5 and the server uses protocol 6" in message
    # the remedies in the order of their cost
    remedies = ["start the tap again", "build the ROS packages again (pixi run -e ros build-ros)"]
    assert [message.index(remedy) for remedy in remedies] == sorted(
        message.index(remedy) for remedy in remedies)
    assert "page" not in message and "editor" not in message


def test_the_types_of_protocol_6():
    assert TAP_TYPES == ("session", "picture", "craft", "params")
    assert LIVE_TYPES == ("live_link", "live_run", "live_pose", "live_samples",
                          "live_diagnostics", "live_reply")
    assert EDITOR_TYPES == ("picture", "error", "craft", "solve")  # no live message


def test_a_live_command_is_a_message_of_a_page_only():
    for action, steps in (("reset", None), ("pause", None), ("resume", None), ("step", 1),
                          ("step", 2000)):
        command = {"type": "live_command", "id": 7, "action": action, "steps": steps}
        assert page_message(json.dumps(command)) == command
        assert page_message(json.dumps(command), "page") == command
        # an editor and a tap do not send commands
        assert page_message(json.dumps(command), "editor") is None
        assert page_message(json.dumps(command), "tap") is None
    good = {"type": "live_command", "id": 7, "action": "step", "steps": 4}
    for bad in ({"steps": 0}, {"steps": 2001}, {"steps": None}, {"steps": 4.0},
                {"steps": True}, {"action": "pause", "steps": 4}, {"action": "stop"},
                {"action": None}, {"id": "7"}, {"id": 7.0}, {"id": True}, {"id": None}):
        assert page_message(json.dumps({**good, **bad})) is None, bad
    for missing in ("id", "action", "steps"):
        assert page_message(json.dumps({key: value for key, value in good.items()
                                        if key != missing})) is None, missing


def _pose(names=("hull", "flap"), **more):
    """A `live_pose` of a tap with the frames `names`, with each field of design 12.4."""
    n = len(names)
    return {"type": "live_pose", "epoch": 0, "step": 120, "time_s": 0.6, "frames": list(names),
            "water": {"normal": [0.0, 0.01, 1.0], "offset_m": 0.152},
            "truth": {"position_ned_m": [3.6, 0.0, -0.152],
                      "quaternion_wxyz": [1.0, 0.0, 0.005, 0.0],
                      "velocity_body_ms": [6.0, 0.0, 0.01], "rate_body_rads": [0.0, 0.0, 0.0],
                      "roll_rad": 0.0, "pitch_rad": 0.01},
            "angles": {"flap.angle": 0.05}, "speeds": {"propeller.speed": 40.0},
            "outside": [], "lost": 0, "realtime_measured": None,
            "arrays": [{"name": "frame_rotations", "dtype": "f4", "shape": [n, 3, 3]},
                       {"name": "frame_positions", "dtype": "f4", "shape": [n, 3]},
                       {"name": "body_rotation", "dtype": "f4", "shape": [3, 3]}], **more}


def _samples(rows=3):
    """A `live_samples` of a tap with two channels in `rows` rows."""
    return {"type": "live_samples", "epoch": 0,
            "channels": [{"name": "/fcs/plant/truth:position_ned_m[2]", "unit": "m",
                          "first": 0, "count": 2, "thinned_by": 1, "lost": 0},
                         {"name": "/fcs/plant/truth:roll_rad", "unit": None, "first": 2,
                          "count": rows - 2, "thinned_by": 5, "lost": None}],
            "arrays": [{"name": "time_s", "dtype": "f8", "shape": [rows]},
                       {"name": "value", "dtype": "f4", "shape": [rows]}]}


TAP_GOOD = {
    "live_link": {"type": "live_link", "state": "running", "note": None, "source": "plant"},
    "live_run": {"type": "live_run", "run_file": "/runs/minipoc.yaml", "craft_name": "minipoc",
                 "match": "same", "match_reason": None, "mode": "realtime",
                 "realtime_factor": 1.0, "dt_s": 0.005, "controller_period_s": 0.02,
                 "epoch": 0, "paused": False,
                 "sensors": [{"name": "imu", "period_s": 0.01}], "controls": ["flap.angle"],
                 "services": {"reset": True, "pause": True, "step": False},
                 "rows": [{"label": "run file", "text": "minipoc.yaml"}]},
    "live_pose": _pose(),
    "live_samples": _samples(),
    "live_diagnostics": {"type": "live_diagnostics", "statuses": [
        {"name": "hs_plant: health", "hardware_id": "", "level": "ok", "message": "",
         "values": [{"key": "steps", "value": "120"}], "stamp_s": 0.6},
        {"name": "hs_plant: late", "hardware_id": "sim", "level": "warn",
         "message": "late steps", "values": [], "stamp_s": 0.6}]},
    "live_reply": {"type": "live_reply", "id": 3, "action": "reset", "success": True,
                   "message": "reset to epoch 1"},
}
"""One good message of each type of `LIVE_TYPES`, as a tap sends it (no `t_s`: the server adds
it)."""


def test_a_good_message_of_a_tap_is_read_field_by_field():
    for kind, message in TAP_GOOD.items():
        assert tap_message(json.dumps(message)) == message, kind
    # each link state that a tap gives, and a pose of no frame
    for state in ("no plant", "waiting", "running", "paused", "faulted", "stale"):
        link = {**TAP_GOOD["live_link"], "state": state, "note": "waits for the first command"}
        assert tap_message(json.dumps(link)) == link
    assert tap_message(json.dumps(_pose(names=()))) == _pose(names=())
    # a field that the protocol does not have is not passed; t_s, since_s and dropped are
    # fields of the server
    more = {"t_s": 3.0, "since_s": 1.0, "dropped": 4, "extra": "x"}
    for kind, message in TAP_GOOD.items():
        assert tap_message(json.dumps({**message, **more})) == message, kind


def _without(message, *path):
    """A copy of `message` with no item at `path` (keys and list positions)."""
    copy = json.loads(json.dumps(message))
    inner = copy
    for key in path[:-1]:
        inner = inner[key]
    del inner[path[-1]]
    return copy


def _with(message, value, *path):
    """A copy of `message` with `value` at `path`."""
    copy = json.loads(json.dumps(message))
    inner = copy
    for key in path[:-1]:
        inner = inner[key]
    inner[path[-1]] = value
    return copy


def test_a_message_of_a_tap_that_is_not_whole_is_dropped():
    nan = float("nan")
    bad = [
        # a missing field of each type
        _without(TAP_GOOD["live_link"], "note"),
        _without(TAP_GOOD["live_run"], "services", "step"),
        _without(TAP_GOOD["live_pose"], "truth", "roll_rad"),
        _without(TAP_GOOD["live_samples"], "channels", 1, "thinned_by"),
        _without(TAP_GOOD["live_diagnostics"], "statuses", 0, "stamp_s"),
        _without(TAP_GOOD["live_reply"], "success"),
        # a wrong word
        _with(TAP_GOOD["live_link"], "flying", "state"),
        _with(TAP_GOOD["live_link"], "no tap", "state"),  # the server says it, not a tap
        _with(TAP_GOOD["live_link"], "boat", "source"),
        _with(TAP_GOOD["live_link"], None, "source"),
        _with(TAP_GOOD["live_run"], "maybe", "match"),
        _with(TAP_GOOD["live_run"], "fast", "mode"),
        _with(TAP_GOOD["live_diagnostics"], "fatal", "statuses", 1, "level"),
        _with(TAP_GOOD["live_diagnostics"], "", "statuses", 0, "name"),  # row id live/diagnostics/
        _with(TAP_GOOD["live_reply"], "stop", "action"),
        # a number that is not finite, at each depth
        _with(TAP_GOOD["live_run"], nan, "dt_s"),
        _with(TAP_GOOD["live_run"], float("inf"), "sensors", 0, "period_s"),
        _with(TAP_GOOD["live_pose"], nan, "time_s"),
        _with(TAP_GOOD["live_pose"], nan, "truth", "pitch_rad"),
        _with(TAP_GOOD["live_pose"], nan, "truth", "quaternion_wxyz", 3),
        _with(TAP_GOOD["live_pose"], nan, "water", "offset_m"),
        _with(TAP_GOOD["live_pose"], nan, "angles", "flap.angle"),
        _with(TAP_GOOD["live_pose"], nan, "realtime_measured"),
        _with(TAP_GOOD["live_diagnostics"], nan, "statuses", 0, "stamp_s"),
        # a wrong type or a wrong length
        _with(TAP_GOOD["live_pose"], [1.0, 0.0], "truth", "position_ned_m"),
        _with(TAP_GOOD["live_pose"], [1.0, 0.0, 0.0], "truth", "quaternion_wxyz"),
        _with(TAP_GOOD["live_pose"], 1.5, "step"),
        _with(TAP_GOOD["live_pose"], -1, "lost"),
        _with(TAP_GOOD["live_pose"], ["hull", ""], "frames"),
        _with(TAP_GOOD["live_run"], "no", "paused"),
        _with(TAP_GOOD["live_reply"], 1, "success"),
        _with(TAP_GOOD["live_reply"], 3.0, "id"),
        _with(TAP_GOOD["live_samples"], 0, "channels", 0, "thinned_by"),
        # the arrays: the frames length differs from the shape, a wrong dtype, name or order
        _pose(names=("hull", "flap", "strut"), arrays=_pose()["arrays"]),
        _with(TAP_GOOD["live_pose"], [2, 3], "arrays", 0, "shape"),
        _with(TAP_GOOD["live_pose"], "f8", "arrays", 2, "dtype"),
        _with(TAP_GOOD["live_pose"], "rotations", "arrays", 0, "name"),
        _with(TAP_GOOD["live_pose"], _pose()["arrays"][::-1], "arrays"),
        _without(TAP_GOOD["live_pose"], "arrays", 2),
        _with(TAP_GOOD["live_samples"], "f4", "arrays", 0, "dtype"),
        _with(TAP_GOOD["live_samples"], [2], "arrays", 1, "shape"),
        _with(TAP_GOOD["live_samples"], 2, "channels", 1, "count"),  # rows 2 + 2 > 3
        # the tree is made by the server; a command goes from the server to the tap
        {"type": "live_tree", "nodes": []},
        {"type": "live_command", "id": 1, "action": "reset", "steps": None},
        {"type": "set_param", "name": "mass_kg", "value": 13.0, "set": None},
    ]
    for message in bad:
        assert tap_message(json.dumps(message)) is None, message
    for text in (None, "not json", "[1]", '{"type": "live_reply"}',
                 '{"type": "live_pose", "time_s": NaN}'):
        assert tap_message(text) is None, text


def _frames(message):
    """Frames of the right size for each array entry of `message`."""
    return [np.zeros(entry["shape"], dtype="<" + entry["dtype"]).tobytes()
            for entry in message["arrays"]]


def test_the_frames_of_a_tap_message_are_joined_and_a_wrong_size_drops_it():
    joined = TapFrames()
    pose, frames = TAP_GOOD["live_pose"], _frames(TAP_GOOD["live_pose"])
    assert [len(frame) for frame in frames] == [72, 24, 36]
    assert frame_bytes({"name": "time_s", "dtype": "f8", "shape": [3]}) == 24
    # a message with no arrays is whole at once; a message with arrays after its last frame
    assert joined.take(json.dumps(TAP_GOOD["live_link"])) == (TAP_GOOD["live_link"], [])
    assert joined.take(json.dumps(pose)) is None
    assert joined.take(None, frames[0]) is None and joined.take(None, frames[1]) is None
    assert joined.take(None, frames[2]) == (pose, frames)
    samples = TAP_GOOD["live_samples"]
    assert joined.take(json.dumps(samples)) is None
    assert joined.take(None, _frames(samples)[0]) is None
    assert joined.take(None, _frames(samples)[1]) == (samples, _frames(samples))
    # a frame of a wrong size drops the message; its other frames are dropped too
    assert joined.take(json.dumps(pose)) is None
    assert joined.take(None, frames[0][:-4]) is None
    assert joined.take(None, frames[1]) is None and joined.take(None, frames[2]) is None
    # a text before the last frame drops the message that waits; the text is read
    assert joined.take(json.dumps(pose)) is None and joined.take(None, frames[0]) is None
    assert joined.take(json.dumps(TAP_GOOD["live_reply"])) == (TAP_GOOD["live_reply"], [])
    assert joined.take(None, frames[1]) is None
    # a frame that no message waits for, and a message that is not whole, are dropped
    assert joined.take(None, b"1234") is None
    assert joined.take("not json") is None and joined.take(None, frames[0]) is None
    # after each drop the next message is read
    assert joined.take(json.dumps(pose)) is None
    assert [joined.take(None, frame) for frame in frames] == [None, None, (pose, frames)]


def test_a_tap_opens_gets_its_types_only_and_a_second_tap_is_refused(tmp_path, monkeypatch):
    taken = []
    monkeypatch.setattr(session_module.Session, "live_take",
                        lambda self, message, frames: taken.append((message, frames)))
    craft = copied(SMALL, tmp_path)
    tap_open = {"type": "open", "protocol": PROTOCOL, "role": "tap", "source": "plant"}
    with TestClient(app(craft, page=tmp_path)) as client, \
            client.websocket_connect("/ws") as page, client.websocket_connect("/ws") as tap:
        page.send_json({"type": "open", "protocol": PROTOCOL})
        number = until(page, lambda m: m["type"] == "picture" and m["state"] == "complete")[
            -1][0]["picture"]
        tap.send_json(tap_open)
        # session, then the held messages of TAP_TYPES, with no binary frame
        got = until(tap, lambda m: m["type"] == "params")
        assert [header["type"] for header, _ in got] == ["session", "picture", "craft", "params"]
        assert got[0][0]["protocol"] == 6
        assert all("arrays" not in header for header, _ in got)
        with client.websocket_connect("/ws") as second:
            second.send_json(tap_open)
            refused = second.receive_json()
            assert (refused["type"], refused["message"]) == (
                "refused", "a tap is linked already")
            with pytest.raises(WebSocketDisconnect):
                second.receive_json()
        # the first tap stays linked. The server does not read a set_param of a tap; a command
        # of a page goes to the tap with an id of the server (test_live_session.py)
        tap.send_json({"type": "set_param", "name": "mass_kg", "value": 13.0, "set": None})
        page.send_json({"type": "live_command", "id": 1, "action": "pause", "steps": None})
        command = until(tap, lambda m: m["type"] == "live_command")
        assert [header["action"] for header, _ in command] == ["pause"]
        assert during(page, 0.3) == [] and during(tap, 0.1) == []
        assert not craft.with_name("small.params.json").exists()
        # a new picture gives the tap the messages of its types only
        page.send_json({"type": "set_param", "name": "mass_kg", "value": 13.0, "set": None})
        got = until(tap, lambda m: (m["type"] == "picture" and m["state"] == "complete"
                                    and m["picture"] > number))
        assert {header["type"] for header, _ in got} <= set(TAP_TYPES)
        assert {"picture", "craft", "params"} <= {header["type"] for header, _ in got}
        # each checked message of the tap, with its frames, goes to live_take
        pose, frames = TAP_GOOD["live_pose"], _frames(TAP_GOOD["live_pose"])
        tap.send_json(TAP_GOOD["live_link"])
        tap.send_json(pose)
        for frame in frames:
            tap.send_bytes(frame)
        tap.send_json(_with(TAP_GOOD["live_reply"], "stop", "action"))  # dropped
        tap.send_json(pose)
        tap.send_bytes(frames[0][:-4])  # a wrong size: dropped with its frames
        tap.send_bytes(frames[1])
        tap.send_bytes(frames[2])
        tap.send_json(TAP_GOOD["live_reply"])
        end = time.monotonic() + 5.0
        while len(taken) < 3 and time.monotonic() < end:
            time.sleep(0.02)
        assert taken == [(TAP_GOOD["live_link"], []), (pose, frames),
                         (TAP_GOOD["live_reply"], [])]
        # when the tap closes, a tap links again (for example after a restart of the tap)
        tap.close()
        session = client.app.state.session  # type: ignore[attr-defined]
        end = time.monotonic() + 5.0
        while session.live.linked and time.monotonic() < end:
            time.sleep(0.02)
        with client.websocket_connect("/ws") as again:
            again.send_json(tap_open)
            got = until(again, lambda m: m["type"] == "params")
            assert [header["type"] for header, _ in got] == [
                "session", "picture", "craft", "params"]


def test_an_editor_of_another_protocol_gets_words_for_an_editor():
    message = refusal(json.dumps({"type": "open", "protocol": 5, "role": "editor"}))
    assert message is not None
    assert "the editor uses protocol 5 and the server uses protocol 6" in message
    # the remedies in the order of their cost
    remedies = ["start the language server of the editor again (hs lsp)",
                "stop the studio server of this craft file"]
    assert [message.index(remedy) for remedy in remedies] == sorted(
        message.index(remedy) for remedy in remedies)
    assert "page" not in message


def test_a_text_that_is_nested_too_deep_is_refused_and_raises_nothing():
    deep = "[" * 200_000 + "]" * 200_000  # json.loads raises RecursionError, not ValueError
    for text in ('{"type": "stop", "job": ' + deep + "}",
                 '{"type": "live_link", "note": ' + deep + "}", deep):
        assert page_message(text) is None
        assert tap_message(text) is None
        assert refusal(text) == "the first message is not JSON text"


def test_a_number_of_too_many_digits_is_refused_and_raises_nothing():
    many = "1" * 5000  # more digits than Python reads as an int
    for text in ('{"type": "stop", "job": ' + many + "}",
                 '{"type": "reveal", "file": "small.py", "line": ' + many + ', "code": "ab"}'):
        assert page_message(text) is None
    assert refusal('{"type": "open", "protocol": ' + many + "}") == (
        "the first message is not JSON text")


def test_a_send_that_fails_closes_the_websocket(tmp_path, monkeypatch):
    real = WebSocket.send_text

    async def send_text(self, data):
        if '"marker"' in data:
            raise RuntimeError("a send that fails")
        await real(self, data)

    monkeypatch.setattr(WebSocket, "send_text", send_text)
    with TestClient(app(copied(SMALL, tmp_path), page=tmp_path)) as client, \
            client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "open", "protocol": PROTOCOL})
        until(ws, lambda m: m["type"] == "picture" and m["state"] == "shape")
        session = client.app.state.session  # type: ignore[attr-defined]
        assert client.portal is not None
        client.portal.call(session._take, {"type": "results", "marker": 1}, [])
        with pytest.raises(WebSocketDisconnect) as closed, deadline(10.0, "a close"):
            while True:
                ws.receive_json()
    assert closed.value.code == 1011


@pytest.fixture
def stuck(monkeypatch):
    """A switch: while it is on, each send to a websocket with the header `x-test: stuck` does
    not end (a client that does not read). The time limit of a send to an editor is 0.1 s."""
    monkeypatch.setattr(session_module, "EDITOR_SEND_S", 0.1)
    switch = {"on": False}
    real = WebSocket.send_text

    async def send_text(self, data):
        if switch["on"] and self.headers.get("x-test") == "stuck":
            await anyio.sleep_forever()
        await real(self, data)

    monkeypatch.setattr(WebSocket, "send_text", send_text)
    return switch


def open_editor(ws):
    ws.send_json({"type": "open", "protocol": PROTOCOL, "role": "editor"})
    assert ws.receive_json()["type"] == "session"
    return until(ws, lambda m: m["type"] == "solve")


def test_an_editor_that_does_not_read_is_closed_and_the_pages_go_on(tmp_path, stuck):
    picture = {"type": "picture", "picture": 9, "state": "loading", "cause": "file", "files": []}
    with TestClient(app(copied(SMALL, tmp_path), page=tmp_path)) as client, \
            client.websocket_connect("/ws") as page:
        page.send_json({"type": "open", "protocol": PROTOCOL})
        until(page, lambda m: m["type"] == "picture" and m["state"] == "complete")
        session = client.app.state.session  # type: ignore[attr-defined]
        assert client.portal is not None
        with client.websocket_connect("/ws", headers={"x-test": "stuck"}) as editor:
            open_editor(editor)
            stuck["on"] = True
            client.portal.call(session._take, picture, [])
            with pytest.raises(WebSocketDisconnect) as closed, deadline(10.0, "a close"):
                while True:
                    editor.receive_json()
        assert closed.value.code == 1011
        assert until(page, lambda m: m["type"] == "picture")[-1][0]["picture"] == 9
        with client.websocket_connect("/ws") as late:  # a new editor opens
            assert open_editor(late)[0][0]["picture"] == 9


def test_an_editor_that_does_not_read_at_its_open_is_closed_with_one_line(tmp_path, stuck,
                                                                          caplog):
    stuck["on"] = True
    with TestClient(app(copied(SMALL, tmp_path), page=tmp_path)) as client, \
            client.websocket_connect("/ws", headers={"x-test": "stuck"}) as editor:
        editor.send_json({"type": "open", "protocol": PROTOCOL, "role": "editor"})
        with pytest.raises(WebSocketDisconnect), deadline(10.0, "a close"):
            editor.receive_json()
    lines = [record for record in caplog.records
             if record.name.startswith("hydrosandbox_studio") and record.levelno >= logging.WARNING]
    assert len(lines) == 1 and lines[0].exc_info is None, lines
    assert "editor" in lines[0].getMessage()


def test_the_module_refuses_a_wrong_command_with_one_line(tmp_path, capsys, configs):
    yaml = tmp_path / "cat.yaml"
    yaml.write_text("name: cat\n")
    file = tmp_path / "file"
    file.write_text("x")
    wrong = [
        ([str(tmp_path / "none.py")], "there is no file at"),
        ([str(tmp_path)], "there is no file at"),
        ([str(yaml)], (f"'{yaml}' ({yaml}) is not a craft file: a craft file is a Python "
                       "file: its name ends with .py")),
        ([str(SMALL), "--kept", str(file)], f"the kept folder {file} is not a folder"),
        ([str(SMALL), "--kept", str(file / "under")], "cannot be made"),
        ([str(SMALL), "--memory-gb", "x"], "--memory-gb x is not a positive number"),
        ([str(SMALL), "--memory-gb", "3"], "--memory-gb 3 is below the floor of 4 GB"),
        ([str(SMALL), "--load-limit-s", "0"], "--load-limit-s 0 is not a positive number"),
        ([str(SMALL), "--load-limit-s", "inf"], "--load-limit-s inf is not a positive number"),
    ]
    for argv, words in wrong:
        assert main([*argv, "--no-open"]) == 2, argv
        err = capsys.readouterr().err
        assert len(err.splitlines()) == 1 and err.startswith("hs studio: "), err
        assert words in err, (words, err)
    assert configs == []


def test_a_kept_folder_that_cannot_be_written_is_refused(tmp_path, capsys, configs):
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o500)
    try:
        assert main([str(SMALL), "--no-open", "--kept", str(locked / "kept")]) == 2
        err = capsys.readouterr().err
        assert len(err.splitlines()) == 1 and "cannot be written" in err
    finally:
        locked.chmod(0o700)


def test_the_options_of_the_module_go_to_the_session(tmp_path, monkeypatch, capsys, configs):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(SMALL.parent.parent))
    assert main(["~/small/small.py", "--no-open", "--kept", "kept", "--memory-gb", "12.5",
                 "--load-limit-s", "20"]) == 0
    session = configs[0].app.state.session
    assert session.craft_file == SMALL
    assert session.kept == tmp_path / "kept"  # a relative folder from the current folder
    assert (session.memory_limit_bytes, session.load_limit_s) == (int(12.5 * 2**30), 20.0)
    assert not (tmp_path / "kept").exists()  # the folder is made only when a result is kept
    assert main([str(SMALL), "--no-open"]) == 0
    session = configs[1].app.state.session
    assert (session.kept, session.memory_limit_bytes, session.load_limit_s) == (
        None, 8 * 2**30, 10.0)
    assert capsys.readouterr().out.count("hs studio: http://127.0.0.1:") == 2
    assert configs[0].ws_per_message_deflate is False
    assert configs[0].timeout_graceful_shutdown == GRACEFUL_S


def entries(folder):
    """The entries of the run folder `folder`."""
    return [json.loads(path.read_text()) for path in sorted(folder.glob("studio-*.json"))]


def test_the_server_has_its_entry_in_the_run_folder_while_it_runs(capsys, monkeypatch,
                                                                 run_folder):
    seen = []

    class Server:
        def __init__(self, config):
            pass

        def run(self, sockets):
            seen.append(entries(run_folder))
            sockets[0].close()
            if len(seen) == 2:
                raise RuntimeError("a server that fails")

    monkeypatch.setattr(uvicorn, "Server", Server)
    assert main([str(SMALL), "--no-open"]) == 0
    found = ADDRESS.match(capsys.readouterr().out.strip())
    assert found
    assert seen == [[{"craft": str(SMALL), "port": int(found[1]), "pid": os.getpid()}]]
    assert entries(run_folder) == []
    with pytest.raises(RuntimeError):  # the entry goes also when the server fails
        main([str(SMALL), "--no-open"])
    assert len(seen[1]) == 1 and entries(run_folder) == []


def test_a_server_that_runs_already_gets_the_page_and_no_second_server(tmp_path, monkeypatch,
                                                                       capsys, configs):
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    monkeypatch.setattr(registry, "find", lambda craft_file: Entry(
        SMALL, 4321, 1, tmp_path / "studio-1.json"))
    assert main([str(SMALL)]) == 0
    assert capsys.readouterr().out == (
        "hs studio: http://127.0.0.1:4321 (the server that runs already)\n")
    assert opened == ["http://127.0.0.1:4321"] and configs == []
    assert main([str(SMALL), "--no-open"]) == 0
    assert "(the server that runs already)" in capsys.readouterr().out
    assert opened == ["http://127.0.0.1:4321"] and configs == []
    # an option of the server makes a server of its own
    assert main([str(SMALL), "--kept", str(tmp_path / "kept")]) == 0
    assert len(configs) == 1 and opened[1] != "http://127.0.0.1:4321"
    # the default folder of `hs studio` is not an option of the server: the reuse stays
    assert main([str(SMALL), "--no-open", "--kept-default", str(tmp_path / "default")]) == 0
    assert "(the server that runs already)" in capsys.readouterr().out
    assert len(configs) == 1
    # `--no-kept` is an option of its own
    assert main([str(SMALL), "--no-open", "--no-kept"]) == 0
    assert len(configs) == 2
    for option in (["--memory-gb", "8"], ["--load-limit-s", "10"], ["--alone-s", "10"]):
        assert main([str(SMALL), "--no-open", *option]) == 0
    assert len(configs) == 5
    assert "already" not in capsys.readouterr().out


def test_an_unwritable_default_folder_does_not_stop_the_reuse(tmp_path, monkeypatch, capsys,
                                                              configs):
    blocked = tmp_path / "a file"
    blocked.write_text("")
    monkeypatch.setattr(webbrowser, "open", lambda url: None)
    monkeypatch.setattr(registry, "find", lambda craft_file: Entry(
        SMALL, 4321, 1, tmp_path / "studio-1.json"))
    assert main([str(SMALL), "--kept-default", str(blocked / "kept")]) == 0
    assert "(the server that runs already)" in capsys.readouterr().out and configs == []
    # an explicit folder that cannot be made is refused, as before
    assert main([str(SMALL), "--kept", str(blocked / "kept")]) == 2
    monkeypatch.setattr(registry, "find", lambda craft_file: None)
    capsys.readouterr()
    # with no server that runs, the default folder is checked, and the server does not start
    assert main([str(SMALL), "--no-open", "--kept-default", str(blocked / "kept")]) == 2
    assert "cannot be made" in capsys.readouterr().err and configs == []
    # the line of the folder: "(--no-kept)" only when the option was given
    assert main([str(SMALL), "--no-open"]) == 0
    assert capsys.readouterr().err == "hs: kept results in memory\n"
    assert main([str(SMALL), "--no-open", "--no-kept"]) == 0
    assert capsys.readouterr().err == "hs: kept results in memory (--no-kept)\n"


def test_the_alone_time_goes_to_the_session_and_its_call_ends_the_server(capsys, monkeypatch,
                                                                          configs):
    for value in ("0", "x", "nan"):
        assert main([str(SMALL), "--no-open", "--alone-s", value]) == 2
        assert capsys.readouterr().err == (
            f"hs studio: --alone-s {value} is not a positive number\n")
    assert configs == []
    assert main([str(SMALL), "--no-open"]) == 0
    assert configs[0].app.state.session.alone_s is None
    made = []

    class Server:
        def __init__(self, config):
            self.config, self.should_exit = config, False
            made.append(self)

        def run(self, sockets):
            sockets[0].close()

    monkeypatch.setattr(uvicorn, "Server", Server)
    assert main([str(SMALL), "--no-open", "--alone-s", "2"]) == 0
    session = made[0].config.app.state.session
    assert session.alone_s == 2.0
    session.on_alone()
    assert made[0].should_exit is True


def _children(pid):
    """The process ids of the children of `pid` (Linux)."""
    return [int(each) for each in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]


def _parent(pid):
    """The parent process id of `pid`, or None when it does not exist (Linux)."""
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    except (FileNotFoundError, ProcessLookupError):
        return None


def _gone(pid, limit_s):
    """True when the process `pid` does not exist (it was reaped) within `limit_s`."""
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_the_module_serves_the_loop_address_with_no_compression_and_ctrl_c_ends_it(tmp_path,
                                                                                   run_folder):
    craft = copied(SMALL, tmp_path)
    child = subprocess.Popen([sys.executable, "-m", "hydrosandbox_studio", str(craft),
                              "--no-open"], stdout=subprocess.PIPE, text=True)
    children = []
    try:
        assert child.stdout is not None
        ready, _, _ = select.select([child.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        found = ADDRESS.match(child.stdout.readline().rstrip("\n"))
        assert found, "the first line is not the address"
        port = int(found[1])
        assert httpx2.get(f"http://127.0.0.1:{port}/", timeout=10.0).status_code == 200
        with socket.socket() as other:  # another address of the loop device
            assert other.connect_ex(("127.0.0.2", port)) != 0
        with socket.create_connection(("127.0.0.1", port), timeout=10.0) as raw:
            raw.sendall(b"GET /ws HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
                        b"Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                        b"Sec-WebSocket-Version: 13\r\n"
                        b"Sec-WebSocket-Extensions: permessage-deflate; client_max_window_bits\r\n"
                        b"\r\n")
            answer = b""
            while b"\r\n\r\n" not in answer:
                answer += raw.recv(4096)
        head = answer.split(b"\r\n\r\n")[0].decode().lower()
        assert head.startswith("http/1.1 101") and "permessage-deflate" not in head
        with connect(f"ws://127.0.0.1:{port}/ws", open_timeout=10.0) as ws:
            ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
            while True:
                message = ws.recv(timeout=10.0)
                if isinstance(message, str) and json.loads(message).get("state") == "shape":
                    break
        children = _children(child.pid)
        assert children, "no worker process"
        assert len(entries(run_folder)) == 1
        child.send_signal(signal.SIGINT)
        assert child.wait(timeout=20.0) == 0
        alive = [pid for pid in children if not _gone(pid, 10.0)]
        assert alive == [], "a child of the server is alive"
        assert entries(run_folder) == []
    finally:
        # only a process that is alive and whose parent is the server of this test: a pid can
        # go to another process after its reap
        for pid in children:
            if _parent(pid) == child.pid:
                os.kill(pid, signal.SIGKILL)
        child.kill()
        child.wait(timeout=10.0)


def ended_by(number, tmp_path, run_folder):
    """Start a server, wait until its worker is ready, send it the signal `number`: it ends by
    that signal, its entry goes and its worker process ends."""
    craft = copied(SMALL, tmp_path)
    child = subprocess.Popen([sys.executable, "-m", "hydrosandbox_studio", str(craft),
                              "--no-open"], stdout=subprocess.PIPE, text=True)
    children = []
    try:
        assert child.stdout is not None
        ready, _, _ = select.select([child.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        found = ADDRESS.match(child.stdout.readline().rstrip("\n"))
        assert found, "the first line is not the address"
        assert entries(run_folder) == [{"craft": str(craft), "port": int(found[1]),
                                        "pid": child.pid}]
        # the session message comes after the first ready of the worker: uvicorn runs
        with connect(f"ws://127.0.0.1:{found[1]}/ws", open_timeout=10.0) as ws:
            ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
            assert json.loads(ws.recv(timeout=10.0))["type"] == "session"
        children = _children(child.pid)
        assert children, "no worker process"
        child.send_signal(number)
        assert child.wait(timeout=20.0) == -number  # as a process with no handler
        assert entries(run_folder) == []
        alive = [pid for pid in children if not _gone(pid, 10.0)]
        assert alive == [], "a child of the server is alive"
    finally:
        for pid in children:
            if _parent(pid) == child.pid:
                os.kill(pid, signal.SIGKILL)
        child.kill()
        child.wait(timeout=10.0)


def test_sigterm_ends_the_server_by_the_signal_and_its_entry_goes(tmp_path, run_folder):
    ended_by(signal.SIGTERM, tmp_path, run_folder)


def test_sighup_ends_the_server_by_the_signal_and_its_entry_goes(tmp_path, run_folder):
    ended_by(signal.SIGHUP, tmp_path, run_folder)


def test_a_server_for_an_editor_with_no_entry_does_not_start(tmp_path, capsys, configs,
                                                            monkeypatch):
    blocked = tmp_path / "a file"
    blocked.write_text("")
    monkeypatch.setenv("HYDROSANDBOX_STUDIO_RUN", str(blocked / "run"))
    assert main([str(SMALL), "--no-open", "--alone-s", "5"]) == 2
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1, err
    assert "cannot write the entry" in err and "--alone-s" in err
    assert configs == []
    # with no --alone-s the server runs all the same (the look and the write say so)
    assert main([str(SMALL), "--no-open"]) == 0
    lines = [each for each in capsys.readouterr().err.splitlines()
             if not each.startswith("hs: kept results ")]  # the line of the kept folder
    assert len(lines) == 2 and len(configs) == 1


def started(craft, ignore_hang_up=False):
    """A server of `craft` in a child process and its port. With `ignore_hang_up` the child
    starts with SIGHUP ignored, as `nohup` starts it."""
    command = [sys.executable, "-m", "hydrosandbox_studio", str(craft), "--no-open"]
    if ignore_hang_up:
        command = [sys.executable, "-c",
                   ("import os, signal, sys\n"
                    "signal.signal(signal.SIGHUP, signal.SIG_IGN)\n"
                    "os.execv(sys.executable, sys.argv[1:])"), *command]
    child = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    assert child.stdout is not None
    ready, _, _ = select.select([child.stdout], [], [], 10.0)
    assert ready, "no output in 10 s"
    found = ADDRESS.match(child.stdout.readline().rstrip("\n"))
    assert found, "the first line is not the address"
    return child, int(found[1])


def ended(child, children):
    for pid in children:
        if _parent(pid) == child.pid:
            os.kill(pid, signal.SIGKILL)
    child.kill()
    child.wait(timeout=10.0)


def test_a_server_that_starts_with_sighup_ignored_does_not_end_by_sighup(tmp_path, run_folder):
    child, port = started(copied(SMALL, tmp_path), ignore_hang_up=True)
    children = []
    try:
        with connect(f"ws://127.0.0.1:{port}/ws", open_timeout=10.0) as ws:
            ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
            assert json.loads(ws.recv(timeout=10.0))["type"] == "session"
        children = _children(child.pid)
        child.send_signal(signal.SIGHUP)
        time.sleep(0.3)
        assert child.poll() is None
        assert httpx2.get(f"http://127.0.0.1:{port}/", timeout=10.0).status_code == 200
        child.send_signal(signal.SIGTERM)
        assert child.wait(timeout=20.0) == -signal.SIGTERM
        assert entries(run_folder) == []
    finally:
        ended(child, children)


def _client_frame(text):
    """A masked text frame of a websocket client (a short text)."""
    data = text.encode()
    mask = b"\x01\x02\x03\x04"
    return (bytes([0x81, 0x80 | len(data)]) + mask
            + bytes(byte ^ mask[k % 4] for k, byte in enumerate(data)))


def big_stl(path, triangles):
    """Write a binary STL of `triangles` small triangles in a box of 1 m (a large reference:
    its arrays go to each page)."""
    rows = np.zeros(triangles, dtype=[("normal", "<f4", 3), ("corners", "<f4", (3, 3)),
                                      ("flags", "<u2")])
    corners = np.random.default_rng(1).random((triangles, 3, 3), dtype=np.float32)
    rows["corners"] = corners
    path.write_bytes(b"\0" * 80 + np.uint32(triangles).tobytes() + rows.tobytes())


def queued(raw):
    """The bytes that wait in the receive queue of the socket `raw`."""
    found = array.array("i", [0])
    fcntl.ioctl(raw, termios.FIONREAD, found)
    return found[0]


def test_a_page_that_does_not_read_does_not_hold_the_end_of_the_server(tmp_path, run_folder):
    craft = copied(SMALL, tmp_path)
    big_stl(craft.with_name("hull.stl"), 200_000)  # about 10 MB of arrays for each page
    child, port = started(craft)
    children = []
    try:
        with socket.socket() as raw:
            raw.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)  # it fills at once
            raw.connect(("127.0.0.1", port))
            raw.sendall(b"GET /ws HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
                        b"Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                        b"Sec-WebSocket-Version: 13\r\n\r\n")
            head = b""
            while b"\r\n\r\n" not in head:
                head += raw.recv(1)
            raw.sendall(_client_frame(json.dumps({"type": "open", "protocol": PROTOCOL})))
            end = time.monotonic() + 10.0  # the page reads no more: its queue fills
            while queued(raw) < 4096 and time.monotonic() < end:
                time.sleep(0.05)
            assert queued(raw) >= 4096, "the server sent the page too little"
            children = _children(child.pid)
            start = time.monotonic()
            child.send_signal(signal.SIGTERM)
            assert child.wait(timeout=10.0) == -signal.SIGTERM
            assert time.monotonic() - start < 8.0
        assert entries(run_folder) == []
    finally:
        ended(child, children)
