"""The link of the tap to the studio server and its record (design 6.2, 6.4, 13 of the live
desk). A real app of the studio server on a free port (uvicorn in a thread, the light worker
entry), its entry in the run folder of the test; a page client as a witness. No ROS."""

import base64
import contextlib
import hashlib
import json
import logging
import socket
import struct
import threading
import time
from typing import cast

import pytest
import uvicorn
from hydrosandbox_studio import registry
from hydrosandbox_studio.app import app
from hydrosandbox_studio.protocol import PROTOCOL, TAP_LINKED
from hydrosandbox_studio.tap.link import FOLLOW_S, RETRY_S, ServerLink
from hydrosandbox_studio.tap.record import Recorder
from hydrosandbox_studio.testing import SMALL, copied
from test_live_session import first
from websockets.sync.client import connect

LIGHT = "hydrosandbox_studio.testing:serve_script"
FAST_S = 0.1
"""The retry of the links of the tests."""
LOG = "hs.studio.tap"


def wait(condition, what, limit_s=15.0):
    """Poll `condition` until it is true; fail with `what` after `limit_s`."""
    end = time.monotonic() + limit_s
    while not condition():
        assert time.monotonic() < end, f"no end in {limit_s:g} s: {what}"
        time.sleep(0.01)


class Studio:
    """A studio server on a free port with its entry in the run folder."""

    def __init__(self, craft, tmp_path):
        self.craft = craft
        listener = socket.socket()
        listener.bind((registry.HOST, 0))
        self.port = listener.getsockname()[1]
        config = uvicorn.Config(app(craft, page=tmp_path / "no page", entry=LIGHT),
                                log_level="warning", ws_per_message_deflate=False,
                                timeout_graceful_shutdown=1)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [listener]},
                                       daemon=True)
        self.thread.start()
        wait(lambda: self.server.started, "the server starts")
        self.entry = registry.write(craft, self.port)

    def page(self):
        """A page client with its `open` sent."""
        ws = connect(f"ws://{registry.HOST}:{self.port}/ws", max_size=None, legacy=True)
        ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
        return ws

    def stop(self):
        registry.remove(self.entry)
        self.server.should_exit = True
        self.thread.join(15)
        assert not self.thread.is_alive()


@pytest.fixture
def craft(tmp_path):
    return copied(SMALL, tmp_path)


@contextlib.contextmanager
def studio(craft, tmp_path):
    one = Studio(craft, tmp_path)
    try:
        yield one
    finally:
        if one.thread.is_alive():
            one.stop()


@contextlib.contextmanager
def tapped(craft, **options):
    """A started link and the list of the messages that it got."""
    got = []
    link = ServerLink(craft, options.pop("port", 0), options.pop("follow", False), got.append,
                      retry_s=FAST_S, **options)
    link.start()
    try:
        yield link, got
    finally:
        link.close()


def received(ws, kind):
    """The message of the type `kind` that comes next on the page `ws`, and its frames."""
    while True:
        header = json.loads(ws.recv(timeout=10))
        frames = [ws.recv(timeout=10) for _ in header.get("arrays", ())]
        if header["type"] == kind:
            return header, frames


def test_defaults_are_the_design_numbers():
    assert (RETRY_S, FOLLOW_S) == (1.0, 5.0)


def test_waits_with_one_line_then_links(craft, tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=LOG)
    with tapped(craft) as (link, got):
        time.sleep(0.6)  # six tries with no server
        assert not link.linked and got == []
        waits = [r for r in caplog.records if "waits for a studio server" in r.message]
        assert len(waits) == 1 and str(craft) in waits[0].message
        with studio(craft, tmp_path) as one:
            wait(lambda: any(m["type"] == "session" for m in got), "the session message")
            assert link.linked and not link.ended.is_set()
            linked = [r.message for r in caplog.records if "is linked" in r.message]
            assert len(linked) == 1 and str(one.port) in linked[0]
        wait(lambda: not link.linked, "the link ends with the server")
        assert any("ended" in r.message for r in caplog.records)


def test_follow_ends_after_its_server_ends(craft, tmp_path):
    with tapped(craft, follow=True, follow_s=0.5) as (link, _got):
        with studio(craft, tmp_path) as one:
            wait(lambda: link.linked, "the link")
            gone = time.monotonic()  # before the stop: the link is lost inside it
            one.stop()
        wait(link.ended.is_set, "the link ends by itself")
        assert time.monotonic() - gone >= 0.5 and link.code == 0


def test_follow_with_a_port_ends_too(craft, tmp_path):
    with (studio(craft, tmp_path) as one,
          tapped(craft, port=one.port, follow=True, follow_s=0.3) as (link, _got)):
        wait(lambda: link.linked, "the link")
        one.stop()
        wait(link.ended.is_set, "the link ends by itself")
        assert link.code == 0


def test_no_follow_links_again_to_a_new_server(craft, tmp_path):
    with tapped(craft) as (link, got):
        with studio(craft, tmp_path) as first_one:
            wait(lambda: link.linked, "the first link")
            first_one.stop()
        wait(lambda: not link.linked, "the first link ends")
        got.clear()
        with studio(craft, tmp_path):
            wait(lambda: any(m["type"] == "session" for m in got), "the session message again")
            assert link.linked


def test_second_tap_ends_with_code_0(craft, tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=LOG)
    with studio(craft, tmp_path), tapped(craft) as (one, _):
        wait(lambda: one.linked, "the first tap")
        with tapped(craft) as (second, _got):
            wait(second.ended.is_set, "the second tap ends")
            assert second.code == 0 and not second.linked
            assert any(TAP_LINKED in r.message for r in caplog.records)
        assert one.linked and not one.ended.is_set()


def test_other_refusal_gives_code_1(craft, tmp_path, monkeypatch):
    monkeypatch.setattr("hydrosandbox_studio.tap.link.PROTOCOL", PROTOCOL - 1)
    with studio(craft, tmp_path), tapped(craft) as (link, _got):
        wait(link.ended.is_set, "the refusal")
        assert link.code == 1


def test_messages_and_frames_arrive_as_units(craft, tmp_path):
    with studio(craft, tmp_path) as one, tapped(craft) as (link, _):
        wait(lambda: link.linked, "the link")
        page = one.page()
        with contextlib.closing(page):
            assert link.send(*first("live_link")) is True
            link.send(*first("live_run"))
            for step in (10, 20, 30):  # a page gets the newest pose only: one at a time
                pose, frames = first("live_pose")
                link.send({**pose, "step": step}, frames)
                header, got = received(page, "live_pose")
                assert header["step"] == step and header["arrays"] == pose["arrays"]
                assert got == frames
        assert link.dropped == 0


def test_send_from_many_threads_does_not_mix_frames(craft, tmp_path):
    each = 10  # the page keeps at most 50 waiting batches (`MOST_WAITING`)
    with studio(craft, tmp_path) as one, tapped(craft) as (link, _):
        wait(lambda: link.linked, "the link")
        page = one.page()
        with contextlib.closing(page):
            link.send(*first("live_link"))
            link.send(*first("live_run"))

            def many(number):
                for k in range(each):
                    value = number + k / 100
                    link.send({"type": "live_samples", "epoch": 0,
                               "channels": [{"name": "/fcs/plant/truth:roll_rad", "unit": "rad",
                                             "first": 0, "count": 4, "thinned_by": 1,
                                             "lost": 0}],
                               "arrays": [{"name": "time_s", "dtype": "f8", "shape": [4]},
                                          {"name": "value", "dtype": "f4", "shape": [4]}]},
                              [struct.pack("<4d", *[value] * 4), struct.pack("<4f", *[value] * 4)])

            workers = [threading.Thread(target=many, args=(n,)) for n in (1, 2, 3, 4)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()
            for _ in range(4 * each):
                _, (times, values) = received(page, "live_samples")
                one_time = set(struct.unpack("<4d", cast(bytes, times)))
                one_value = set(struct.unpack("<4f", cast(bytes, values)))
                assert len(one_time) == 1 and len(one_value) == 1


def _stalled_server(release):
    """A raw server: it does the handshake of a websocket, then never reads (the buffers of
    the sender fill). Give its listener."""
    listener = socket.socket()
    listener.bind((registry.HOST, 0))
    listener.listen()

    def run():
        connection, _ = listener.accept()
        request = b""
        while b"\r\n\r\n" not in request:
            request += connection.recv(4096)
        key = next(line.split(b":", 1)[1].strip() for line in request.split(b"\r\n")
                   if line.lower().startswith(b"sec-websocket-key"))
        accept = base64.b64encode(hashlib.sha1(
            key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
        connection.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                           b"Connection: Upgrade\r\nSec-WebSocket-Accept: " + accept
                           + b"\r\n\r\n")
        release.wait(30)
        connection.close()

    threading.Thread(target=run, daemon=True).start()
    return listener


def test_a_server_that_does_not_read_does_not_block_close(tmp_path):
    release = threading.Event()
    listener = _stalled_server(release)
    craft = tmp_path / "craft.py"
    craft.write_text("")
    link = ServerLink(craft, listener.getsockname()[1], False, lambda message: None,
                      retry_s=FAST_S)
    link.start()
    try:
        wait(lambda: link.linked, "the link")
        frames = [bytes(4_000_000)]
        sender = threading.Thread(target=lambda: [link.send({"type": "live_link"}, frames)
                                                  for _ in range(500)], daemon=True)
        sender.start()
        time.sleep(0.5)  # the buffers fill and a send waits
        assert sender.is_alive()
        assert link.dropped == 0 and link.linked  # the state is not behind the send
        began = time.monotonic()
        link.close()
        assert time.monotonic() - began < 2.0
        sender.join(2.0)
        assert not sender.is_alive() and link.dropped > 0
    finally:
        release.set()
        link.close()
        listener.close()


def test_a_message_that_is_not_json_is_dropped_with_one_line(craft, tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=LOG)
    with tapped(craft) as (link, _got):
        for _ in range(3):
            assert link.send({"type": "live_link", "x": float("nan")}, []) is False
        assert link.dropped == 3
        assert len([r for r in caplog.records if "not JSON" in r.message]) == 1


def test_a_dead_registry_entry_gives_the_wait_line(craft, tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=LOG)
    registry.write(craft, 1)  # a port that no server listens on
    with tapped(craft):
        time.sleep(0.4)  # several tries; the registry drops the entry of the dead port
    assert len([r for r in caplog.records if "waits for a studio server" in r.message]) == 1


def test_send_with_no_server_drops_and_counts(craft):
    with tapped(craft) as (link, _):
        assert link.send({"type": "live_link"}, []) is False
        assert link.send(*first("live_pose")) is False
        assert link.dropped == 2 and not link.linked


def test_record_reads_back_with_the_rules_of_record_ts(tmp_path):
    folder = tmp_path / "live_record"
    recorder = Recorder(folder)
    items = [first("live_link"), first("live_pose"), first("live_run"),
             first("live_samples"), first("live_pose", 1)]
    for message, frames in items:
        recorder.write(message, frames)
    recorder.close()
    steps = json.loads((folder / "session.json").read_text())
    assert len(steps) == 1  # the rules of record.ts: steps of messages
    number, back = 0, []
    for message in steps[0]:
        frames = []
        for _ in message.get("arrays", ()):
            frames.append((folder / f"frame-{number:03d}.bin").read_bytes())
            number += 1
        back.append((message, frames))
    assert back == items
    assert sorted(path.name for path in folder.glob("frame-*.bin")) == [
        f"frame-{k:03d}.bin" for k in range(number)]
    with pytest.raises(ValueError):
        recorder.write(first("live_pose")[0], [])
    assert len(json.loads((folder / "session.json").read_text())[0]) == 5


def test_record_keeps_a_zero_byte_array_and_starts_clean(tmp_path):
    folder = tmp_path / "record"
    folder.mkdir()
    (folder / "frame-007.bin").write_bytes(b"old")
    message = {"type": "live_samples", "epoch": 0, "channels": [],
               "arrays": [{"name": "time_s", "dtype": "f8", "shape": [0]}]}
    recorder = Recorder(folder)
    recorder.write(message, [b""])
    recorder.close()
    assert [p.name for p in folder.glob("frame-*.bin")] == ["frame-000.bin"]
    assert (folder / "frame-000.bin").read_bytes() == b""
