"""The live desk on the server side (design 12.5 of the live desk): the messages of a tap held
and relayed to each page, the queue of each page, the commands of a page relayed to the tap, and
the rows of the section LIVE. A fake tap client: no ROS. The apps run the light worker entry
`testing.serve_script` (no core)."""

import contextlib
import json
import struct
import threading
import time
from collections import deque

import anyio
import pytest
from hydrosandbox_studio import documents
from hydrosandbox_studio import session as session_module
from hydrosandbox_studio.app import app
from hydrosandbox_studio.live import (
    HELD_SIM_S,
    MOST_HELD,
    MOST_OPEN,
    MOST_STATUSES,
    MOST_WAITING,
    NO_REPLY,
    REPLY_S,
    TOO_MANY,
    Live,
    PageQueue,
)
from hydrosandbox_studio.protocol import PROTOCOL, TAP_TYPES, TapFrames
from hydrosandbox_studio.testing import SMALL, copied, deadline, during, until
from session_helpers import served
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

STREAM = SMALL.parents[1] / "live" / "small_stream.json"
"""A short tap stream, written by hand: each item is `{"message": <a message of a tap>,
"frames": [[numbers], ...]}`, one list of numbers for each array entry of the message, in the
dtype of the entry (little-endian)."""
RECORDED = STREAM.parent / "minipoc.json"
"""The cut tap stream of a real tap that read the MiniPOC loop (`scripts/record_live_stream.py`;
the run and the cut: `docs/validation/studio_live.md` section 4), in the form of `STREAM`."""
LIGHT = "hydrosandbox_studio.testing:serve_script"
"""The worker entry with no core: it is ready at once and answers a picture with `loading`."""
TAP_OPEN = {"type": "open", "protocol": PROTOCOL, "role": "tap", "source": "plant"}
FORMS = {"f4": "<f", "f8": "<d", "u4": "<I"}


def packed(message, numbers):
    """The binary frames of `message` from the lists `numbers` (one for each array entry)."""
    return [b"".join(struct.pack(FORMS[entry["dtype"]], value) for value in values)
            for entry, values in zip(message.get("arrays", []), numbers, strict=True)]


def stream(path=STREAM):
    """The items of `path` (`STREAM` or `RECORDED`), each as (message, frames)."""
    return [(item["message"], packed(item["message"], item["frames"]))
            for item in json.loads(path.read_text())]


def first(kind, index=0):
    """The item `index` of the type `kind` of the stream."""
    return [item for item in stream() if item[0]["type"] == kind][index]


def batch(epoch=0, times=(0.1, 0.2), name="/fcs/plant/truth:roll_rad"):
    """A `live_samples` of one channel with the sim times `times`."""
    n = len(times)
    message = {"type": "live_samples", "epoch": epoch,
               "channels": [{"name": name, "unit": "rad", "first": 0, "count": n,
                             "thinned_by": 1, "lost": 0}],
               "arrays": [{"name": "time_s", "dtype": "f8", "shape": [n]},
                          {"name": "value", "dtype": "f4", "shape": [n]}]}
    return message, packed(message, [list(times), [0.0] * n])


def pose(step, epoch=0, time_s=None):
    """The first pose of the stream with the step `step` (and the epoch and time)."""
    message, frames = first("live_pose")
    return {**message, "step": step, "epoch": epoch,
            "time_s": step * 0.005 if time_s is None else time_s}, frames


def link(state, note=None):
    return {"type": "live_link", "state": state, "note": note, "source": "plant"}, []


def run(epoch=0, run_file="vessels/minipoc/plant.py", paused=False):
    message, _ = first("live_run")
    return {**message, "epoch": epoch, "run_file": run_file, "paused": paused}, []


def diagnostics(*statuses):
    return {"type": "live_diagnostics", "statuses": [
        {"name": name, "hardware_id": "", "level": level, "message": text, "values": [],
         "stamp_s": 1.0} for name, level, text in statuses]}, []


def reply(number, action="pause", success=True, text="paused"):
    return {"type": "live_reply", "id": number, "action": action, "success": success,
            "message": text}


def send_tap(tap, message, frames=()):
    tap.send_json(message)
    for frame in frames:
        tap.send_bytes(frame)


def lives(messages):
    """The live messages of `messages` (each with its frames)."""
    return [(header, frames) for header, frames in messages
            if header["type"].startswith("live_")]


def kinds(messages):
    return [header["type"] for header, _ in messages]


def a_live(**options):
    """A `Live` with a clock that starts at 0."""
    start = time.monotonic()
    return Live(lambda: time.monotonic() - start, **options)


def rows(nodes):
    """Each row of a tree by its id: (label, state, note, count, thing, icon, mark)."""
    found = {}

    def add(node):
        found[node["id"]] = (node["label"], node["state"], node["note"], node["count"],
                             node["thing"], node["icon"], node["mark"])
        for child in node["children"]:
            add(child)

    for node in nodes:
        add(node)
    return found


@contextlib.contextmanager
def linked(tmp_path, **options):
    """A running app with the light worker on a copy of the small craft."""
    with TestClient(app(copied(SMALL, tmp_path), page=tmp_path / "no page", entry=LIGHT,
                        **options)) as client:
        yield client, client.app.state.session  # type: ignore[attr-defined]


@contextlib.contextmanager
def opened(client, role="page", headers=None):
    """An open client of the role `role`; for a page and a tap, its first messages are read up
    to the live tree (a page) or the first picture (a tap)."""
    with client.websocket_connect("/ws", headers=dict(headers or {})) as ws:
        if role == "tap":
            ws.send_json(TAP_OPEN)
            until(ws, lambda m: m["type"] == "picture")
        elif role == "editor":
            ws.send_json({"type": "open", "protocol": PROTOCOL, "role": "editor"})
            until(ws, lambda m: m["type"] == "picture")
        else:
            ws.send_json({"type": "open", "protocol": PROTOCOL})
            until(ws, lambda m: m["type"] == "live_tree")
        yield ws


def wait_for(condition, limit_s=5.0):
    end = time.monotonic() + limit_s
    while not condition():
        assert time.monotonic() < end, "the condition did not come"
        time.sleep(0.02)


# The fixture and the shape of a row


def test_the_small_stream_passes_the_check_of_a_tap_message_by_message():
    joined = TapFrames()
    items = json.loads(STREAM.read_text())
    whole = []
    for message, frames in stream():
        found = joined.take(json.dumps(message))
        for frame in frames:
            found = joined.take(None, frame)
        whole.append(found)
    assert [found for found in whole] == [(message, frames) for message, frames in stream()]
    assert [item["message"]["type"] for item in items] == [
        "live_link", "live_run", "live_link", "live_pose", "live_link", "live_samples",
        "live_diagnostics", "live_pose", "live_run", "live_pose", "live_samples",
        "live_diagnostics", "live_link"]
    # the record of a real tap has no fault (docs/validation/studio_live.md section 4): this
    # stream gives the state faulted, with the first health line of the fault as its note
    assert [item["message"]["state"] for item in items if item["message"]["type"] == "live_link"
            ] == ["no plant", "waiting", "running", "faulted"]
    assert sorted({item["message"]["epoch"] for item in items if "epoch" in item["message"]}) == [
        0, 1]
    assert [status["level"] for status in first("live_diagnostics")[0]["statuses"]] == [
        "ok", "warn"]


def test_the_recorded_stream_of_a_real_tap_passes_each_check():
    items = stream(RECORDED)
    # each message passes `tap_message`, and each frame the size of its entry (`TapFrames`)
    joined = TapFrames()
    for message, frames in items:
        found = joined.take(json.dumps(message))
        for frame in frames:
            found = joined.take(None, frame)
        assert found == (message, frames), message["type"]
    # the states of 8.2 that the run gave, in their order (each change of the state)
    states = [message["state"] for message, _ in items if message["type"] == "live_link"]
    assert [state for k, state in enumerate(states) if k == 0 or state != states[k - 1]] == [
        "no plant", "waiting", "running", "paused", "waiting", "running", "waiting", "running",
        "stale"]
    assert [(message["id"], message["action"], message["success"])
            for message, _ in items if message["type"] == "live_reply"] == [
        (1, "pause", True), (2, "step", True), (3, "resume", True), (4, "reset", True)]
    assert {message["match"] for message, _ in items if message["type"] == "live_run"} == {
        "same"}
    poses = [message for message, _ in items if message["type"] == "live_pose"]
    assert sorted({pose["epoch"] for pose in poses}) == [0, 1]
    # the held set after the whole stream (12.5): the state stale of the last link, the run
    # and the newest pose of epoch 1, the statuses and the batches of epoch 1 only
    live = a_live()
    assert live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    for message, frames in items:
        live.take(message, frames)
    held = live.held()
    assert kinds(held) == ["live_link", "live_run", "live_tree", "live_diagnostics",
                           "live_pose", *["live_samples"] * (len(held) - 5)]
    by_kind = {header["type"]: (header, frames) for header, frames in held[:5]}
    last_link = [message for message, _ in items if message["type"] == "live_link"][-1]
    assert last_link["state"] == "stale"
    assert {key: by_kind["live_link"][0][key] for key in ("state", "note", "source")} == {
        "state": "stale", "note": last_link["note"], "source": "plant"}
    assert (by_kind["live_run"][0]["epoch"], by_kind["live_run"][0]["paused"]) == (1, False)
    assert by_kind["live_pose"] == [item for item in items if item[0]["type"] == "live_pose"][-1]
    assert by_kind["live_pose"][0]["epoch"] == 1
    first_of_1 = next(k for k, (message, _) in enumerate(items) if message.get("epoch") == 1)
    batches = [({**message, "dropped": 0}, frames) for message, frames in items[first_of_1:]
               if message["type"] == "live_samples"]
    assert batches and held[5:] == batches
    names = [status["name"] for message, _ in items[first_of_1:]
             if message["type"] == "live_diagnostics" for status in message["statuses"]]
    assert [status["name"] for status in by_kind["live_diagnostics"][0]["statuses"]] == list(
        dict.fromkeys(names))
    found = rows(by_kind["live_tree"][0]["nodes"])
    assert found["s/live"][2] == last_link["note"] and found["s/live"][6] == "fault"
    assert found["live/plant"][1] == "old"


def test_a_live_row_has_the_keys_of_a_row_of_the_tree_of_the_worker():
    keys = set(documents.node("x", "x", icon="section"))
    assert len(keys) == 14
    live = a_live()
    assert live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    for message, frames in stream()[:8]:  # the diagnostics and the plots are rows
        live.take(message, frames)
    found = []

    def walk(node):
        found.append(node)
        for child in node["children"]:
            walk(child)

    for node in live.tree():
        walk(node)
    assert len(found) >= 6
    assert all(set(node) == keys for node in found)


async def _noop_send(message, frames):
    return None


# No tap


def test_with_no_tap_a_page_gets_no_tap_and_a_tree_of_one_row(tmp_path):
    with linked(tmp_path) as (client, _), client.websocket_connect("/ws") as page:
        page.send_json({"type": "open", "protocol": PROTOCOL})
        got = until(page, lambda m: m["type"] == "live_tree")
        assert kinds(got)[0] == "session"
        assert kinds(lives(got)) == ["live_link", "live_tree"]
        live_link, tree = lives(got)[0][0], lives(got)[1][0]
        assert {key: live_link[key] for key in ("state", "note", "since_s", "source")} == {
            "state": "no tap", "note": None, "since_s": 0.0, "source": None}
        assert rows(tree["nodes"]) == {
            "s/live": ("LIVE", "good", "No link to a plant", None, None, "section", None),
            "live/plant": ("No link to a plant", "missing", None, None, "live.plant", "plant",
                           None)}
        assert [node["id"] for node in tree["nodes"]] == ["s/live"]


def test_the_note_of_no_tap_goes_to_each_page_with_the_same_since(tmp_path):
    with linked(tmp_path) as (client, session), opened(client) as page:
        assert client.portal is not None
        client.portal.call(session.live.note, "The tap starts (log: /run/tap-1.log)")
        live_link = until(page, lambda m: m["type"] == "live_link")[-1][0]
        assert (live_link["state"], live_link["note"], live_link["since_s"]) == (
            "no tap", "The tap starts (log: /run/tap-1.log)", 0.0)
        with client.websocket_connect("/ws") as late:
            late.send_json({"type": "open", "protocol": PROTOCOL})
            held = until(late, lambda m: m["type"] == "live_link")[-1][0]
        assert held["note"] == "The tap starts (log: /run/tap-1.log)"


# The two orders of a tap and a page (Review Focus 1)


def _play(tap, items):
    for message, frames in items:
        send_tap(tap, message, frames)


def test_a_page_that_is_open_gets_each_message_of_a_tap_that_links_later(tmp_path):
    with linked(tmp_path) as (client, _), opened(client) as page, opened(client, "tap") as tap:
        trees = []
        for message, frames in stream():  # one at a time: a newer link does not replace it
            send_tap(tap, message, frames)
            got = until(page, lambda m, kind=message["type"]: m["type"] == kind)
            trees += [header for header, _ in got if header["type"] == "live_tree"]
            header, relayed = got[-1]
            # the message of the tap with the fields of the server, and its frames
            more = set(header) - set(message)
            assert more == {"t_s", *(("since_s",) if message["type"] == "live_link"
                                     else ("dropped",) if message["type"] == "live_samples"
                                     else ())}, header["type"]
            assert {key: header[key] for key in message} == message
            assert relayed == frames
            assert header.get("dropped", 0) == 0
        # the tree of the last link comes after it
        trees += [header for header, _ in until(page, lambda m: m["type"] == "live_tree")]
        # a tree when its rows change: the state, the rows of the diagnostics, the new epoch
        # (its statuses go), the statuses of the fault, and the state faulted
        assert [rows(tree["nodes"])["s/live"][2] for tree in trees] == [
            "Waits for a plant", "waits for the first command", "running", "running",
            "running", "running", "faulted"]
        assert "live/diagnostics/hs_plant: timing" in rows(trees[3]["nodes"])
        assert "live/diagnostics" not in rows(trees[4]["nodes"])
        assert rows(trees[6]["nodes"])["live/diagnostics/hs_plant: not_a_number"][6] == "fault"
        assert rows(trees[6]["nodes"])["live/plant"][1:3] == ("error", "faulted")


def test_a_page_that_opens_after_the_tap_gets_the_newest_of_each_and_the_held_samples(tmp_path):
    with linked(tmp_path) as (client, session), opened(client, "tap") as tap:
        items = stream()
        _play(tap, items[:8])  # epoch 0: two poses, one batch, the diagnostics
        portal = client.portal
        assert portal is not None
        wait_for(lambda: any(header["type"] == "live_pose" and header["step"] == 200
                             for header, _ in portal.call(session.live.held)))
        with client.websocket_connect("/ws") as page:
            page.send_json({"type": "open", "protocol": PROTOCOL})
            got = lives(until(page, lambda m: m["type"] == "live_samples"))
    assert kinds(got) == ["live_link", "live_run", "live_tree", "live_diagnostics", "live_pose",
                          "live_samples"]
    by_kind = {header["type"]: (header, frames) for header, frames in got}
    assert by_kind["live_link"][0]["state"] == "running"
    assert by_kind["live_pose"][0]["step"] == 200 and by_kind["live_pose"][1] == items[7][1]
    assert by_kind["live_samples"][1] == items[5][1]
    assert by_kind["live_samples"][0]["dropped"] == 0
    assert [status["name"] for status in by_kind["live_diagnostics"][0]["statuses"]] == [
        "hs_plant: notes", "hs_plant: timing"]


def test_since_moves_only_when_the_state_of_the_link_changes():
    now = [5.0]
    live = Live(lambda: now[0])
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)

    def since():
        [(held, _)] = [item for item in live.held() if item[0]["type"] == "live_link"]
        return held["state"], held["note"], held["since_s"]

    assert since() == ("no tap", None, 0.0)  # the state of the start
    live.take(*link("waiting", "waits for the first command"))
    now[0] = 7.0
    live.take(*link("waiting", "waits for the answer of step 4"))  # the same state
    assert since() == ("waiting", "waits for the answer of step 4", 5.0)
    now[0] = 9.0
    live.take(*link("running"))
    assert since() == ("running", None, 9.0)
    now[0] = 11.0
    live.close_tap()
    assert since() == ("no tap", None, 11.0)


def test_the_held_pose_is_the_newest():
    live = a_live()
    assert live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    for step in (10, 30, 20):  # the newest that came, not the largest step
        live.take(*pose(step))
    [(held, _)] = [item for item in live.held() if item[0]["type"] == "live_pose"]
    assert held["step"] == 20


# The held samples


def test_samples_are_held_for_60_s_of_sim_time_of_the_epoch():
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    for k in range(80):  # one batch each second of sim time
        live.take(*batch(times=(float(k), k + 0.5)))
    held = [(header, struct.unpack("<2d", frames[0])) for header, frames in live.held()
            if header["type"] == "live_samples"]
    # a batch is held while its newest time is in the last 60 s of the newest time (79.5 s)
    assert HELD_SIM_S == 60.0
    assert [times for _, times in held] == [(float(k), k + 0.5) for k in range(19, 80)]
    assert all(header["dropped"] == 0 for header, _ in held)


def test_at_most_600_batches_are_held():
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    for k in range(MOST_HELD + 25):  # 10 batches each second: 62.5 s, all in 60 s of sim time
        live.take(*batch(times=(k * 0.01,)))
    times = [struct.unpack("<d", frames[0])[0] for header, frames in live.held()
             if header["type"] == "live_samples"]
    assert len(times) == MOST_HELD == 600
    assert times[0] == pytest.approx(25 * 0.01) and times[-1] == pytest.approx(624 * 0.01)


def test_a_new_epoch_or_a_new_run_file_drops_the_held_samples():
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)

    def held():
        return [(header["epoch"], struct.unpack(f"<{len(frames[0]) // 8}d", frames[0]))
                for header, frames in live.held() if header["type"] == "live_samples"]

    live.take(*run(epoch=0))
    live.take(*batch(0, (0.1,)))
    live.take(*batch(0, (0.2,)))
    live.take(*run(epoch=0, paused=True))  # the same epoch: no change
    assert held() == [(0, (0.1,)), (0, (0.2,))]
    live.take(*run(epoch=1))  # a reset
    assert held() == []
    live.take(*batch(1, (0.1,)))
    live.take(*pose(4, epoch=2))  # a pose of a new epoch before its run
    assert held() == []
    live.take(*batch(2, (0.1,)))
    live.take(*batch(3, (0.1,)))  # a batch of a new epoch
    assert held() == [(3, (0.1,))]
    live.take(*run(epoch=3, run_file="vessels/sifly/plant.py"))  # a new plant process
    assert held() == []
    live.take(*batch(0, (0.1,)))  # its epoch 0
    assert held() == [(0, (0.1,))]


# The queue of a page


@pytest.fixture
def anyio_backend():
    return "asyncio"


class Gate:
    """A fake send of a client: each send waits while the gate is closed."""

    def __init__(self):
        self.got = []
        self.open = anyio.Event()

    async def __call__(self, message, frames):
        await self.open.wait()
        self.got.append((message, frames))


@pytest.mark.anyio
async def test_a_slow_page_gets_the_newest_pose_and_at_most_50_waiting_batches():
    gate = Gate()
    failed = []
    queue = PageQueue(gate, clock=lambda: 1.0, limit_s=60.0, failed=failed.append)
    async with anyio.create_task_group() as group:
        group.start_soon(queue.run)
        queue.put(*pose(1))
        await anyio.sleep(0.05)  # the send task took the first pose: its send waits
        for k in range(70):
            queue.put(*batch(times=(float(k),)))
            if k in (10, 40):
                queue.put(*pose(k))
        queue.put(*link("paused"))
        assert queue.waiting == MOST_WAITING == 50
        gate.open.set()
        with anyio.fail_after(5.0):
            while len(gate.got) < 1 + 1 + 50 + 1:
                await anyio.sleep(0.01)
        group.cancel_scope.cancel()
    got = [message for message, _ in gate.got]
    assert failed == []
    # the first pose was in the send; the second pose of the queue is the newest (step 40),
    # at the place of the first one that waited (step 10)
    assert [m["step"] for m in got if m["type"] == "live_pose"] == [1, 40]
    times = [struct.unpack("<d", frames[0])[0] for m, frames in gate.got
             if m["type"] == "live_samples"]
    assert times == [float(k) for k in range(20, 70)]  # the oldest 20 were dropped
    assert [m["dropped"] for m in got if m["type"] == "live_samples"] == [20] + [0] * 49
    assert all(m["t_s"] == 1.0 for m in got)
    assert got[-1]["type"] == "live_link"


@pytest.mark.anyio
async def test_a_reply_and_the_messages_of_a_tap_are_never_dropped():
    gate = Gate()
    queue = PageQueue(gate, clock=lambda: 0.0, limit_s=60.0, failed=print,
                      latest=("picture", "craft", "params"))
    async with anyio.create_task_group() as group:
        group.start_soon(queue.run)
        for k in range(3):
            queue.put({"type": "live_command", "id": k, "action": "pause", "steps": None}, [])
            queue.put({"type": "picture", "picture": k}, [])
        queue.put({"type": "live_reply", "id": 9}, [])
        gate.open.set()
        with anyio.fail_after(5.0):
            while len(gate.got) < 5:
                await anyio.sleep(0.01)
        await anyio.sleep(0.05)
        group.cancel_scope.cancel()
    got = [(m["type"], m.get("id", m.get("picture"))) for m, _ in gate.got]
    assert got == [("live_command", 0), ("picture", 2), ("live_command", 1),
                   ("live_command", 2), ("live_reply", 9)]


@pytest.mark.anyio
async def test_a_send_that_does_not_end_in_its_limit_fails_the_queue_one_time():
    gate = Gate()
    failed = []
    queue = PageQueue(gate, clock=lambda: 0.0, limit_s=0.1, failed=failed.append)
    queue.put(*pose(1))
    with anyio.fail_after(5.0):
        await queue.run()  # it ends when the send failed
    assert len(failed) == 1 and isinstance(failed[0], TimeoutError)
    queue.put(*pose(2))  # a closed queue takes nothing
    assert queue.closed and queue.waiting == 0


@pytest.fixture
def slow(monkeypatch):
    """Each live message to a websocket with the header `x-test: slow` takes 0.05 s to send,
    and each binary frame 0.02 s (a page that reads slowly); a websocket with the header
    `x-test: stuck` does not read while `stuck["on"]` (each send waits)."""
    switch = {"on": False}
    real, real_bytes = WebSocket.send_text, WebSocket.send_bytes

    async def send_bytes(self, data):
        if self.headers.get("x-test") == "slow":
            await anyio.sleep(0.02)
        await real_bytes(self, data)

    async def send_text(self, data):
        if self.headers.get("x-test") == "slow" and '"type": "live_' in data:
            await anyio.sleep(0.05)
        if self.headers.get("x-test") == "stuck" and switch["on"]:
            await anyio.sleep_forever()
        await real(self, data)

    monkeypatch.setattr(WebSocket, "send_text", send_text)
    monkeypatch.setattr(WebSocket, "send_bytes", send_bytes)
    return switch


def test_a_slow_page_does_not_delay_a_second_page_or_the_craft_messages(tmp_path, slow):
    count = 80
    with linked(tmp_path) as (client, session), opened(client, "tap") as tap, \
            opened(client, headers={"x-test": "slow"}) as slow_page, opened(client) as page:
        assert client.portal is not None
        start = time.monotonic()
        for k in range(count):
            send_tap(tap, *batch(times=(float(k),)))
            if k % 20 == 0:
                send_tap(tap, *pose(k))
        send_tap(tap, *pose(1000))
        send_tap(tap, *link("running"))  # the last message: no link waits, so it goes last
        # the second page gets each batch and the newest pose at once
        got = until(page, lambda m: m["type"] == "live_pose" and m["step"] == 1000, 5.0)
        assert time.monotonic() - start < 2.0
        assert len([1 for header, _ in got if header["type"] == "live_samples"]) == count
        # a craft message goes to both pages (the slow page first: `_pages` is in the order of
        # the opens); it waits for the message in the send (its frames come first, under the
        # lock of the link), not for the queue of live messages
        assert session._pages[0] is session.live._pages[0].send
        start = time.monotonic()
        client.portal.call(session._take, {"type": "results", "marker": 1}, [])
        # normal: one live send of the slow page, about 0.07 to 0.09 s; with no own queue: 7 s
        assert time.monotonic() - start < 1.5
        assert until(page, lambda m: m["type"] == "results", 1.0)[-1][0]["marker"] == 1
        late = until(slow_page, lambda m: m["type"] == "results", 1.0)
        rest = until(slow_page, lambda m: m["type"] == "live_link", 10.0)
    batches = [header for header, _ in late + rest if header["type"] == "live_samples"]
    # the slow page got the results before the end of its queue of live messages, fewer
    # batches and the count of the dropped ones; each batch was sent or counted
    assert any(header["type"] == "live_samples" for header, _ in rest)
    assert len(batches) < count
    assert len(batches) + sum(header["dropped"] for header in batches) == count
    poses = [header["step"] for header, _ in late + rest if header["type"] == "live_pose"]
    assert poses[-1] == 1000 and len(poses) < 5  # the test sends 5 poses


def test_a_tap_that_does_not_read_does_not_delay_the_pages(tmp_path, slow, monkeypatch):
    monkeypatch.setattr(session_module, "EDITOR_SEND_S", 2.0)
    with linked(tmp_path) as (client, session), opened(client) as page, \
            client.websocket_connect("/ws", headers={"x-test": "stuck"}) as tap:
        assert client.portal is not None
        slow["on"] = True
        tap.send_json(TAP_OPEN)
        send_tap(tap, *link("running"))
        assert until(page, lambda m: m["type"] == "live_link")[-1][0]["state"] == "running"
        start = time.monotonic()
        client.portal.call(session._take, {"type": "picture", "picture": 7, "state": "loading",
                                           "cause": "file", "files": []}, [])
        # with no own queue of the tap: the patched EDITOR_SEND_S, 2.0 s
        assert time.monotonic() - start < 1.5
        assert until(page, lambda m: m["type"] == "picture", 1.0)[-1][0]["picture"] == 7
        # the tap did not read its link for 2 s: the session forgets it and closes its link
        with pytest.raises(WebSocketDisconnect) as closed, deadline(10.0, "a close"):
            while True:
                tap.receive_json()
        assert closed.value.code == 1011
        assert until(page, lambda m: m["type"] == "live_link")[-1][0]["state"] == "no tap"


# The commands


def test_a_command_goes_to_the_tap_with_an_id_of_the_server_and_the_reply_to_its_page(
        tmp_path):
    with linked(tmp_path) as (client, _), opened(client, "tap") as tap, \
            opened(client) as one, opened(client) as two:
        one.send_json({"type": "live_command", "id": 41, "action": "step", "steps": 4})
        two.send_json({"type": "live_command", "id": 41, "action": "pause", "steps": None})
        first_command = until(tap, lambda m: m["type"] == "live_command")[-1][0]
        second_command = until(tap, lambda m: m["type"] == "live_command")[-1][0]
        assert {key: first_command[key] for key in ("action", "steps")} == {
            "action": "step", "steps": 4}
        assert {key: second_command[key] for key in ("action", "steps")} == {
            "action": "pause", "steps": None}
        assert first_command["id"] != second_command["id"]
        assert set(first_command) == {"type", "id", "action", "steps", "t_s"}
        # a reply of an id that is not open is dropped; a reply goes to the page of its id only
        tap.send_json(reply(first_command["id"] + second_command["id"] + 100))
        tap.send_json(reply(second_command["id"], "pause", True, "paused at step 12"))
        got = until(two, lambda m: m["type"] == "live_reply")[-1][0]
        assert {key: got[key] for key in ("id", "action", "success", "message")} == {
            "id": 41, "action": "pause", "success": True, "message": "paused at step 12"}
        tap.send_json(reply(first_command["id"], "step", False, "the plant is not paused"))
        got = until(one, lambda m: m["type"] == "live_reply")[-1][0]
        assert (got["id"], got["action"], got["success"]) == (41, "step", False)
        # the reply has the action of the command of the page, not the action of the tap
        two.send_json({"type": "live_command", "id": 42, "action": "resume", "steps": None})
        third = until(tap, lambda m: m["type"] == "live_command")[-1][0]
        tap.send_json(reply(third["id"], "reset", True, "resumed"))
        got = until(two, lambda m: m["type"] == "live_reply")[-1][0]
        assert (got["id"], got["action"]) == (42, "resume")
        # a second reply of the same id is dropped
        tap.send_json(reply(first_command["id"], "step", True, "again"))
        assert lives(during(one, 0.2)) == [] and lives(during(two, 0)) == []


def test_a_command_with_no_reply_in_the_limit_fails(tmp_path):
    with linked(tmp_path) as (client, session), opened(client, "tap") as tap, \
            opened(client) as page:
        session.live.reply_s = 0.2
        start = time.monotonic()
        page.send_json({"type": "live_command", "id": 3, "action": "reset", "steps": None})
        command = until(tap, lambda m: m["type"] == "live_command")[-1][0]
        got = until(page, lambda m: m["type"] == "live_reply", 5.0)[-1][0]
        assert 0.2 <= time.monotonic() - start < 2.0
        assert {key: got[key] for key in ("id", "action", "success", "message")} == {
            "id": 3, "action": "reset", "success": False, "message": "no reply in 0.2 s"}
        tap.send_json(reply(command["id"], "reset"))  # too late: dropped
        assert lives(during(page, 0.2)) == []
    assert REPLY_S == 10.0
    assert a_live().reply_s == 10.0
    assert NO_REPLY.format(seconds=REPLY_S) == "no reply in 10 s"  # design 8.4, verbatim


def test_a_command_with_no_tap_fails_at_once(tmp_path):
    with linked(tmp_path) as (client, _), opened(client) as page:
        page.send_json({"type": "live_command", "id": 5, "action": "pause", "steps": None})
        got = until(page, lambda m: m["type"] == "live_reply", 2.0)[-1][0]
        assert (got["id"], got["success"]) == (5, False)
        assert got["message"] == "no tap is linked: the command did not go to a plant"


def test_the_end_of_the_tap_link_gives_no_tap_keeps_the_pose_and_fails_each_open_command(
        tmp_path):
    with linked(tmp_path) as (client, session), opened(client) as page:
        with opened(client, "tap") as tap:
            _play(tap, stream()[:8])
            until(page, lambda m: m["type"] == "live_pose" and m["step"] == 200)
            page.send_json({"type": "live_command", "id": 1, "action": "pause", "steps": None})
            page.send_json({"type": "live_command", "id": 2, "action": "reset", "steps": None})
            until(tap, lambda m: m["type"] == "live_command")
            until(tap, lambda m: m["type"] == "live_command")
        got = until(page, lambda m: m["type"] == "live_tree" and m["nodes"][0]["note"]
                    == "No link to a plant", 5.0)
        replies = sorted((header["id"], header["success"], header["message"])
                         for header, _ in got if header["type"] == "live_reply")
        assert replies == [(1, False, "the link to the plant ended"),
                           (2, False, "the link to the plant ended")]
        live_link = [header for header, _ in got if header["type"] == "live_link"][-1]
        assert (live_link["state"], live_link["source"]) == ("no tap", None)
        assert live_link["since_s"] > 0.0
        with client.websocket_connect("/ws") as late:
            late.send_json({"type": "open", "protocol": PROTOCOL})
            held = lives(until(late, lambda m: m["type"] == "live_samples"))
        # the last pose stays held as an old pose; the link says no tap
        by_kind = {header["type"]: header for header, _ in held}
        assert by_kind["live_pose"]["step"] == 200
        assert by_kind["live_link"]["state"] == "no tap"
        assert by_kind["live_link"]["since_s"] == live_link["since_s"]
        # a new tap links: the place is free
        with opened(client, "tap"):
            wait_for(lambda: session.live.linked)


def test_the_commands_of_a_page_that_closes_get_no_reply(tmp_path):
    with linked(tmp_path) as (client, session), opened(client, "tap") as tap:
        with opened(client) as page:
            page.send_json({"type": "live_command", "id": 1, "action": "pause", "steps": None})
            command = until(tap, lambda m: m["type"] == "live_command")[-1][0]
        wait_for(lambda: not session._pages)
        tap.send_json(reply(command["id"]))
        with opened(client) as other:
            assert lives(during(other, 0.2)) == []


def test_an_editor_gets_no_live_message(tmp_path):
    with linked(tmp_path) as (client, _), opened(client, "editor") as editor, \
            opened(client, "tap") as tap, opened(client) as page:
        _play(tap, stream())
        until(page, lambda m: m["type"] == "live_samples" and m["epoch"] == 1)
        assert during(editor, 0.2) == []


def test_a_live_command_of_an_editor_or_of_a_tap_is_dropped(tmp_path):
    command = {"type": "live_command", "id": 1, "action": "pause", "steps": None}
    with linked(tmp_path) as (client, _), opened(client, "tap") as tap, \
            opened(client, "editor") as editor, opened(client) as page:
        editor.send_json(command)
        tap.send_json(command)
        tap.send_json({**command, "id": 2})
        assert during(tap, 0.3) == []
        assert during(editor, 0) == [] and lives(during(page, 0)) == []


def test_a_tap_gets_only_its_types_through_its_queue(tmp_path):
    with linked(tmp_path) as (client, session), client.websocket_connect("/ws") as tap:
        tap.send_json(TAP_OPEN)
        got = until(tap, lambda m: m["type"] == "picture")
        assert kinds(got) == ["session", "picture"]
        assert client.portal is not None
        for message in ({"type": "picture", "picture": 2, "state": "loading", "cause": "file",
                         "files": []}, {"type": "results", "marker": 1},
                        {"type": "params", "picture": 2, "marker": 2}):
            client.portal.call(session._take, message, [])
        got = until(tap, lambda m: m["type"] == "params")
        assert kinds(got) == ["picture", "params"]
        assert {header["type"] for header, _ in got} <= set(TAP_TYPES)


def test_a_server_with_only_a_tap_linked_is_alone(tmp_path):
    calls = []
    with served(tmp_path, alone_s=0.3, on_alone=lambda: calls.append(time.monotonic())) as (
            client, _), client.websocket_connect("/ws") as tap:
        tap.send_json(TAP_OPEN)
        until(tap, lambda m: m["type"] == "session")
        start = time.monotonic()
        wait_for(lambda: calls, 3.0)
    assert len(calls) == 1 and calls[0] - start < 1.5


# The rows of LIVE


def test_the_rows_of_live_for_each_state_of_the_link():
    live = a_live()
    assert rows(live.tree())["s/live"][2] == "No link to a plant"
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    expected = {
        # state: the note of LIVE and of Plant, the state of Plant, the mark
        "no plant": ("Waits for a plant", "waiting", None),
        "waiting": ("waits for the first command", "waiting", "busy"),
        "running": ("running", "good", None),
        "paused": ("paused at t = 1.000 s", "good", None),
        "faulted": ("faulted", "error", "fault"),
        "stale": ("no message for 4 s", "old", "fault"),
    }
    notes = {"waiting": "waits for the first command", "stale": "no message for 4 s"}
    live.take(*pose(200, time_s=1.0))
    for state, (words, row_state, mark) in expected.items():
        live.take(*link(state, notes.get(state)))
        found = rows(live.tree())
        assert found["s/live"] == ("LIVE", "good", words, None, None, "section", mark), state
        assert found["live/plant"] == ("Plant", row_state, words, None, "live.plant", "plant",
                                       mark), state
    # the plots after a run, and the order of the rows
    live.take(*run())
    live.take(*link("running"))
    nodes = live.tree()
    assert [node["id"] for node in nodes[0]["children"]] == ["live/plant", "live/plots"]
    assert rows(nodes)["live/plots/flight"] == ("Flight", "good", None, None,
                                                "live.plots.flight", "plot", None)
    assert rows(nodes)["live/plots"] == ("Plots", "good", None, None, None, "plot", None)
    # a waiting link with no note: the state word, not a reason that the tap did not give
    live.take(*link("waiting"))
    assert rows(live.tree())["s/live"][2] == "waiting"


def test_an_error_status_marks_its_row_diagnostics_and_live_as_a_fault():
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    live.take(*link("running"))
    live.take(*run())
    live.take(*diagnostics(("hs_plant: notes", "ok", ""), ("hs_plant: timing", "warn", "late")))
    found = rows(live.tree())
    # a warn status has no mark (design 8.1) and does not count
    assert found["live/diagnostics"] == ("Diagnostics", "good", None, None, None, "diagnostic",
                                         None)
    assert found["live/diagnostics/hs_plant: timing"] == (
        "hs_plant: timing", "good", "late", None, "live.diagnostics.hs_plant: timing",
        "diagnostic", None)
    assert found["s/live"][6] is None
    # a status that comes later: one row for each name, the newest status of each
    live.take(*diagnostics(("hs_plant: notes", "error", "faulted at step 4"),
                           ("hs_m7_standin: mode", "ok", "")))
    nodes = live.tree()
    found = rows(nodes)
    assert [node["id"] for node in nodes[0]["children"]] == [
        "live/plant", "live/diagnostics", "live/plots"]
    assert [node["label"] for node in nodes[0]["children"][1]["children"]] == [
        "hs_plant: notes", "hs_plant: timing", "hs_m7_standin: mode"]
    assert found["live/diagnostics/hs_plant: notes"] == (
        "hs_plant: notes", "error", "faulted at step 4", None,
        "live.diagnostics.hs_plant: notes", "diagnostic", "fault")
    assert found["live/diagnostics"][3] == 1 and found["live/diagnostics"][6] == "fault"
    assert found["s/live"][6] == "fault"
    [(held, _)] = [item for item in live.held() if item[0]["type"] == "live_diagnostics"]
    assert [status["name"] for status in held["statuses"]] == [
        "hs_plant: notes", "hs_plant: timing", "hs_m7_standin: mode"]
    # a new run file: the statuses of the old plant go
    live.take(*run(run_file="vessels/sifly/plant.py"))
    assert "live/diagnostics" not in rows(live.tree())


def test_the_tree_goes_to_each_page_only_when_it_changes(tmp_path):
    with linked(tmp_path) as (client, _), opened(client, "tap") as tap, opened(client) as page:
        send_tap(tap, *link("running"))
        until(page, lambda m: m["type"] == "live_tree")
        for step in (1, 2, 3):
            send_tap(tap, *pose(step))
        got = until(page, lambda m: m["type"] == "live_pose" and m["step"] == 3)
        assert "live_tree" not in kinds(got)


# Fix round 1 of the review


def held_times(live):
    return [struct.unpack(f"<{len(frames[0]) // 8}d", frames[0]) for header, frames
            in live.held() if header["type"] == "live_samples"]


def test_a_plant_that_starts_again_with_the_same_run_file_and_epoch_drops_the_held_samples():
    # a ruling of the run (not in design 12.5): sim time never goes back inside one epoch
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    live.take(*run(epoch=0))
    for k in range(100):
        live.take(*batch(times=(k + 200.0, k + 200.5)))
    live.take(*run(epoch=0))  # the new plant process: the same run file, epoch 0
    live.take(*batch(times=(0.1, 0.2)))
    assert held_times(live) == [(0.1, 0.2)]
    # a channel that comes late against another one is not a new start
    live.take(*batch(times=(0.3, 0.4), name="/fcs/plant/truth:position_ned_m[2]"))
    live.take(*batch(times=(0.25,)))  # roll: below the newest time of the other channel
    assert len(held_times(live)) == 3
    live.take(*batch(times=(0.35,), name="/fcs/plant/truth:position_ned_m[2]"))  # back
    assert held_times(live) == [(0.35,)]


def test_a_batch_with_a_time_that_is_not_finite_is_dropped(tmp_path):
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    for k in range(30):
        live.take(*batch(times=(float(k),)))
    for bad in (float("inf"), float("nan"), float("-inf")):
        live.take(*batch(times=(30.0, bad)))
    assert held_times(live) == [(float(k),) for k in range(30)]
    for k in range(30, 95):  # the 60 s rule still works
        live.take(*batch(times=(float(k),)))
    assert held_times(live)[0] == (34.0,)
    with linked(tmp_path) as (client, _), opened(client, "tap") as tap, opened(client) as page:
        send_tap(tap, *batch(times=(1.0, float("nan"))))
        send_tap(tap, *link("running"))
        got = until(page, lambda m: m["type"] == "live_link")
        assert "live_samples" not in kinds(got)


def test_the_statuses_have_a_most_count_and_go_at_a_new_epoch():
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=lambda error: None)
    live.take(*link("running"))
    live.take(*run(epoch=0))
    live.take(*diagnostics(*((f"node {k}: x", "ok", "") for k in range(MOST_STATUSES + 5))))
    live.take(*diagnostics(("node 0: x", "error", "now bad")))  # a known name still changes
    [(held, _)] = [item for item in live.held() if item[0]["type"] == "live_diagnostics"]
    assert len(held["statuses"]) == MOST_STATUSES == 64
    assert held["statuses"][0]["level"] == "error"
    live.take(*run(epoch=1))  # a reset
    [(held, _)] = [item for item in live.held() if item[0]["type"] == "live_diagnostics"]
    assert held["statuses"] == []
    assert "live/diagnostics" not in rows(live.tree())


def test_a_page_with_too_many_open_commands_gets_a_failure_at_once(tmp_path):
    with linked(tmp_path) as (client, _), opened(client, "tap") as tap, opened(client) as page:
        for k in range(MOST_OPEN + 1):
            page.send_json({"type": "live_command", "id": k, "action": "pause", "steps": None})
        got = until(page, lambda m: m["type"] == "live_reply", 2.0)[-1][0]
        assert (got["id"], got["success"], got["message"]) == (MOST_OPEN, False, TOO_MANY)
        commands = [header for header, _ in during(tap, 0.2)]
        assert len(commands) == MOST_OPEN == 4
        tap.send_json(reply(commands[0]["id"]))  # one reply: a place is free again
        until(page, lambda m: m["type"] == "live_reply" and m["success"])
        page.send_json({"type": "live_command", "id": 9, "action": "pause", "steps": None})
        assert until(tap, lambda m: m["type"] == "live_command")[-1][0]["action"] == "pause"


def test_the_link_of_a_tap_takes_the_note_of_no_tap_away():
    live = a_live()
    queue = live.open_page(_noop_send, limit_s=1.0, failed=print)
    live.note("The tap starts (log: /run/tap-1.log)")
    live.open_tap(_noop_send, limit_s=1.0, failed=print)
    [(held, _)] = live.held(small=True)[:1]
    assert (held["state"], held["note"], held["since_s"]) == ("no tap", None, 0.0)
    assert queue._slots["live_link"][1]["note"] is None


@pytest.mark.anyio
async def test_a_command_before_the_first_messages_of_the_tap_goes_after_them():
    gate = Gate()
    gate.open.set()
    live = a_live()
    page = live.open_page(_noop_send, limit_s=1.0, failed=print)
    assert live.open_tap(gate, limit_s=1.0, failed=print)
    live.command(page, {"type": "live_command", "id": 7, "action": "reset", "steps": None})
    live.start_tap(gate, [{"type": "session"}, {"type": "picture"}])
    async with anyio.create_task_group() as group:
        assert live._tap is not None
        group.start_soon(live._tap.run)
        with anyio.fail_after(5.0):
            while len(gate.got) < 3:
                await anyio.sleep(0.01)
        group.cancel_scope.cancel()
    assert [message["type"] for message, _ in gate.got] == ["session", "picture", "live_command"]


@pytest.mark.anyio
async def test_the_held_pose_and_batches_go_first_into_the_queue_of_a_new_page():
    live = a_live()
    live.open_tap(_noop_send, limit_s=1.0, failed=print)
    live.take(*pose(1))
    for k in range(MOST_WAITING + 30):  # 10 batches each second: all in the 60 s
        live.take(*batch(times=(k * 0.1,)))
    gate = Gate()
    queue = live.open_page(gate, limit_s=60.0, failed=print)
    assert queue.waiting == 0  # the held batches do not count
    live.take(*pose(2))  # a newer pose takes the place of the held one
    for k in range(MOST_WAITING + 30, MOST_WAITING + 40):
        live.take(*batch(times=(k * 0.1,)))
    async with anyio.create_task_group() as group:
        group.start_soon(queue.run)
        gate.open.set()
        with anyio.fail_after(5.0):
            while len(gate.got) < 1 + MOST_WAITING + 40:
                await anyio.sleep(0.01)
        group.cancel_scope.cancel()
    got = [message for message, _ in gate.got]
    assert got[0]["type"] == "live_pose" and got[0]["step"] == 2
    times = [struct.unpack("<d", frames[0])[0] for message, frames in gate.got
             if message["type"] == "live_samples"]
    assert times == [k * 0.1 for k in range(MOST_WAITING + 40)]  # none dropped, in order
    assert all(message.get("dropped", 0) == 0 for message in got)


def test_a_slow_page_that_opens_with_many_held_batches_does_not_delay_the_craft_messages(
        tmp_path, slow):
    with linked(tmp_path) as (client, session), opened(client, "tap") as tap, \
            opened(client) as page:
        assert client.portal is not None
        for k in range(MOST_HELD):
            send_tap(tap, *batch(times=(k * 0.05,)))
        wait_for(lambda: len(held_times(session.live)) == MOST_HELD, 20.0)
        # at about 0.09 s for each batch, the held batches of the slow page take about 54 s
        start = time.monotonic()
        with opened(client, headers={"x-test": "slow"}) as slow_page:
            assert time.monotonic() - start < 2.0  # its open sends the small held set only
            start = time.monotonic()
            client.portal.call(session._take, {"type": "results", "marker": 1}, [])
            # normal: one live send of the slow page; with the held batches on the craft path:
            # about 54 s
            assert time.monotonic() - start < 1.5
            assert until(page, lambda m: m["type"] == "results", 1.0)[-1][0]["marker"] == 1
            got = until(slow_page, lambda m: m["type"] == "results", 2.0)
            assert 0 < len([1 for header, _ in got if header["type"] == "live_samples"]) < 100


def test_a_page_that_opens_while_the_tap_sends_gets_each_batch_one_time_in_order(tmp_path):
    count = 300
    with linked(tmp_path) as (client, _), opened(client, "tap") as tap:
        def play():
            for k in range(count):
                send_tap(tap, *batch(times=(k * 0.05,)))
            send_tap(tap, *link("running"))  # the end

        sender = threading.Thread(target=play)
        sender.start()
        time.sleep(0.05)
        with client.websocket_connect("/ws") as page:
            page.send_json({"type": "open", "protocol": PROTOCOL})
            got = until(page, lambda m: m["type"] == "live_link" and m["state"] == "running",
                        20.0)
        sender.join()
    times = [struct.unpack("<d", frames[0])[0] for header, frames in got
             if header["type"] == "live_samples"]
    assert times == [k * 0.05 for k in range(count)]


# The final fix wave


@pytest.mark.anyio
async def test_a_command_fails_at_the_reply_limit_also_while_the_tap_opens():
    """B3 of the final review: the `open` of a tap can wait up to `READY_WAIT_S` (20 s) for the
    worker, and the send task of its queue runs only after it. The timer of a command must not
    wait for it."""
    gate = Gate()
    gate.open.set()
    live = a_live(reply_s=0.2)
    page = live.open_page(gate, limit_s=1.0, failed=print)
    assert live.open_tap(_noop_send, limit_s=1.0, failed=print)  # its queue does not run
    async with anyio.create_task_group() as group:
        group.start_soon(page.run)
        live.command(page, {"type": "live_command", "id": 7, "action": "reset", "steps": None})
        with anyio.fail_after(2.0):
            while not any(message["type"] == "live_reply" for message, _ in gate.got):
                await anyio.sleep(0.01)
        group.cancel_scope.cancel()
    [answer] = [message for message, _ in gate.got if message["type"] == "live_reply"]
    assert (answer["id"], answer["success"], answer["message"]) == (
        7, False, NO_REPLY.format(seconds=0.2))


def test_a_new_tap_link_drops_the_run_the_statuses_and_the_samples_and_keeps_the_pose():
    """B4 of the final review: a late page of a new tap gets no run, no status and no sample of
    the earlier link; the last pose stays as an old pose (design 12.5)."""
    live = a_live()
    assert live.open_tap(_noop_send, limit_s=1.0, failed=print)
    live.take(*link("running"))
    live.take(*run(epoch=3))
    live.take(*pose(7, epoch=3))
    live.take(*batch(epoch=3))
    live.take(*diagnostics(("hs_plant: timing", "ok", "in time")))
    live.close_tap()
    assert {header["type"] for header, _ in live.held()} == {
        "live_link", "live_run", "live_tree", "live_diagnostics", "live_pose", "live_samples"}
    queue = live.open_page(_noop_send, limit_s=1.0, failed=print)
    assert live.open_tap(_noop_send, limit_s=1.0, failed=print)
    held = {header["type"]: header for header, _ in live.held()}
    assert set(held) == {"live_link", "live_tree", "live_diagnostics", "live_pose"}
    assert held["live_diagnostics"]["statuses"] == []
    assert held["live_pose"]["step"] == 7
    assert queue._slots["live_diagnostics"][1]["statuses"] == []  # an open page gets it too
    # the new tap waits with no run of its own: no row Plots
    live.take(*link("waiting"))
    assert "live/plots" not in rows(live.tree())
    # its first batch of epoch 0 is held with no drop of a lower epoch
    live.take(*batch(epoch=0, times=(0.5,)))
    assert held_times(live) == [(0.5,)]


def test_the_first_tap_link_gives_no_message():
    """B4: with nothing held, the link of a tap sends nothing to a page (the record stays)."""
    live = a_live()
    queue = live.open_page(_noop_send, limit_s=1.0, failed=print)
    assert live.open_tap(_noop_send, limit_s=1.0, failed=print)
    assert queue._items == deque()
