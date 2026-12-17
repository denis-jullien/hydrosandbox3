"""The tap node `hs_studio_tap` (studio live design 6.2, 6.3, 8.2, 8.4, 13): the plant of
`ros_minipoc.py` in lockstep, the real studio app of the small craft of the studio tests, and
the tap as a process between them.

One test process holds the zenoh router of the session (conftest), the plant node and a test
node that answers each controller instant (on one `SingleThreadedExecutor`), and the studio
app (uvicorn in a thread, the real worker of the core) with a page client on its `/ws`. The tap
is a child process: the entry point `tap` of the colcon overlay (`build-ros` first). The plant
flies the typed MiniPOC, not the small craft, so the match is `other` (design 13).
"""

import base64
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
import rclpy
import uvicorn
from ament_index_python.packages import get_package_prefix
from hs_interfaces.msg import ActuatorCommand, PlantTruth
from hs_plant.convert import seconds, stamp
from hs_plant.plant_node import RELIABLE_QOS, PlantNode
from hs_studio import tap_node
from hs_studio.tap_node import CALL_S, ENVIRONMENT, NODE, TapNode, prefix_fault
from hydrosandbox_studio import registry
from hydrosandbox_studio.app import app
from hydrosandbox_studio.live import REPLY_S
from hydrosandbox_studio.protocol import PROTOCOL
from hydrosandbox_studio.testing import SMALL, copied
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import QoSProfile
from ros_minipoc import TEST_PERIOD_S, made, run_file, trim_command
from websockets.sync.client import ClientConnection, connect

pytestmark = pytest.mark.usefixtures("ros_context")

TIMEOUT_S = 60.0
"""The longest wait for a condition (no source: a test setting; the tap process imports the
core and loads the craft file, and the plant waits for its trim)."""
PERIOD_STEPS = round(TEST_PERIOD_S / 0.005)
"""The steps of one controller period of the test run (5 ms steps)."""


class Page:
    """A page client of the studio server: a thread reads each message and its frames."""

    def __init__(self, port: int) -> None:
        self.ws: ClientConnection = connect(f"ws://{registry.HOST}:{port}/ws", max_size=None,
                                            legacy=True)
        self.ws.send(json.dumps({"type": "open", "protocol": PROTOCOL}))
        self.got: list[tuple[dict[str, Any], list[bytes]]] = []
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        try:
            while True:
                header = json.loads(self.ws.recv())
                frames = [cast(bytes, self.ws.recv()) for _ in header.get("arrays", ())]
                with self._lock:
                    self.got.append((header, frames))
        except Exception:  # noqa: BLE001 (the socket closes at the end of the test)
            return

    def messages(self, kind: str) -> list[dict[str, Any]]:
        with self._lock:
            return [message for message, _ in self.got if message["type"] == kind]

    def states(self) -> list[str]:
        return [message["state"] for message in self.messages("live_link")]

    def command(self, number: int, action: str, steps: int | None = None) -> None:
        self.ws.send(json.dumps({"type": "live_command", "id": number, "action": action,
                                 "steps": steps}))

    def reply(self, number: int) -> dict[str, Any] | None:
        return next((m for m in self.messages("live_reply") if m["id"] == number), None)

    def close(self) -> None:
        self.ws.close()
        self._thread.join(5)


class Studio:
    """The studio app of a copy of the small craft on a free port, with the real worker."""

    def __init__(self, craft: Path, tmp_path: Path) -> None:
        listener = socket.socket()
        listener.bind((registry.HOST, 0))
        self.port = listener.getsockname()[1]
        config = uvicorn.Config(app(craft, page=tmp_path / "no page", kept=tmp_path / "kept"),
                                log_level="warning", ws_per_message_deflate=False,
                                timeout_graceful_shutdown=1)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [listener]},
                                       daemon=True)
        self.thread.start()
        end = time.monotonic() + TIMEOUT_S
        while not self.server.started:
            assert time.monotonic() < end, "the studio server did not start"
            time.sleep(0.01)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(15)


class Controller:
    """A test node that answers each controller instant of the plant with the command of the
    trim (`answers_step` = the step of the truth), while `answering` is set."""

    def __init__(self) -> None:
        self.node = Node("hs_studio_tap_test")
        self.truths: list[PlantTruth] = []
        self.answering = False
        self._answered: set[tuple[int, int]] = set()
        self._sequence = 0
        self._names, self._values = trim_command()
        self._commands = self.node.create_publisher(ActuatorCommand, "/fcs/actuators/command",
                                                    QoSProfile(depth=10))
        self.node.create_subscription(PlantTruth, "/fcs/plant/truth", self._on_truth,
                                      RELIABLE_QOS)

    def _on_truth(self, truth: PlantTruth) -> None:
        self.truths.append(truth)
        key = (truth.epoch, truth.step)
        if self.answering and truth.step % PERIOD_STEPS == 0 and key not in self._answered:
            self._answered.add(key)
            self._commands.publish(ActuatorCommand(
                stamp=stamp(seconds(truth.stamp)), epoch=truth.epoch, sequence=self._sequence,
                answers_step=truth.step, names=list(self._names), values=list(self._values)))
            self._sequence += 1


def replied(page: Page, number: int) -> tuple[str, bool, str]:
    """The action, the success and the message of the reply of the command `number`."""
    reply = page.reply(number)
    assert reply is not None
    return reply["action"], reply["success"], reply["message"]


def tap_command(craft: Path, port: int, record: Path) -> list[str]:
    """The entry point `tap` of the overlay with its parameters (the Python process itself, so
    a signal of the test reaches it)."""
    entry = Path(get_package_prefix("hs_studio")) / "lib" / "hs_studio" / "tap"
    return [str(entry), "--ros-args", "-p", f"craft:={craft}", "-p", f"port:={port}", "-p",
            f"record:={record}"]


@pytest.fixture(scope="module", autouse=True)
def simulator() -> None:
    """Make the simulator and its trim before the test (some seconds on the GPU)."""
    made()


def test_the_prefix_check_gives_one_line_for_an_environment_that_is_not_ros(tmp_path):
    assert ENVIRONMENT == (".pixi", "envs", "ros")
    good = tmp_path / "hs" / ".pixi" / "envs" / "ros"
    good.mkdir(parents=True)
    assert prefix_fault(good) is None
    studio = tmp_path / "hs" / ".pixi" / "envs" / "studio"
    studio.mkdir(parents=True)
    line = prefix_fault(studio)
    assert line is not None and "\n" not in line
    assert str(studio) in line and "pixi run -e ros" in line
    assert prefix_fault(tmp_path / "usr") is not None


def test_main_ends_with_exit_code_2_and_one_line_before_ros_in_another_environment(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "prefix", str(tmp_path / ".pixi" / "envs" / "studio"))
    assert tap_node.main([]) == 2
    # the log line of the prefix aside (it goes to the log of pytest here), one line
    lines = [line for line in capsys.readouterr().err.splitlines()
             if line.strip() and not line.startswith(f"[{NODE}]")]
    assert lines == [prefix_fault(Path(sys.prefix))]


def test_a_call_with_no_answer_is_dropped_at_the_reply_limit_of_the_server(tmp_path):
    assert CALL_S == REPLY_S  # design 8.4: the server fails the command after 10 s
    node = rclpy.create_node(NODE, parameter_overrides=[
        Parameter("craft", value=str(copied(SMALL, tmp_path)))])
    tap = TapNode(node)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    replies: list[tuple[bool, str]] = []
    try:
        tap._call("reset", None, lambda success, text: replies.append((success, text)))
        (future, (deadline, name)), = tap._calls.items()  # no plant: no answer comes
        assert name == "/fcs/plant/reset" and deadline > time.monotonic() + CALL_S - 1.0
        tap._drop_old_calls()
        assert not future.cancelled()  # not yet at its limit
        tap._calls[future] = (time.monotonic(), name)
        tap._drop_old_calls()
        assert future.cancelled() and tap._calls == {}
        for _ in range(20):
            executor.spin_once(timeout_sec=0.01)
        assert replies == []  # the server failed the command already: no late reply
    finally:
        tap.close()
        executor.shutdown()
        node.destroy_node()


def _stalled_server(release: threading.Event) -> socket.socket:
    """A raw server: the handshake of a websocket, then it never reads (the buffers of the
    sender fill). Gives its listener."""
    listener = socket.socket()
    listener.bind((registry.HOST, 0))
    listener.listen()

    def run() -> None:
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
        release.wait(60)
        connection.close()

    threading.Thread(target=run, daemon=True).start()
    return listener


def test_a_stop_ends_a_send_that_waits_for_a_server_that_does_not_read(tmp_path):
    release = threading.Event()
    listener = _stalled_server(release)
    record = tmp_path / "record"
    node = rclpy.create_node(NODE, parameter_overrides=[
        Parameter("craft", value=str(copied(SMALL, tmp_path))),
        Parameter("port", value=listener.getsockname()[1]),
        Parameter("record", value=str(record))])
    tap = TapNode(node)
    stopped = threading.Event()
    try:
        tap.start()
        tap.watch(stopped)
        end = time.monotonic() + TIMEOUT_S
        while not tap.link.linked:
            assert time.monotonic() < end, "no link to the raw server"
            time.sleep(0.01)
        message = {"type": "live_samples", "arrays": [{"name": "time_s"}]}
        tap._send(message, [bytes(8)])  # a small one goes on the socket: it is recorded
        sender = threading.Thread(
            target=lambda: [tap._send(message, [bytes(4_000_000)]) for _ in range(500)],
            daemon=True)
        sender.start()
        time.sleep(0.5)  # the buffers fill and a send waits
        assert sender.is_alive()
        began = time.monotonic()
        stopped.set()  # what the handler of SIGTERM does
        sender.join(2.0)
        assert not sender.is_alive(), "the stop did not end the send that waits"
        tap.close()
        assert time.monotonic() - began < 3.0  # inside the 5 s group stop of hs studio
        recorded = json.loads((record / "session.json").read_text())[0]
        frames = sum(len(each.get("arrays", ())) for each in recorded)
        assert len(list(record.glob("frame-*.bin"))) == frames
        sent = [each for each in recorded if each["type"] == "live_samples"]
        assert 1 <= len(sent) < 501 and tap.link.dropped > 0  # only the sent ones
    finally:
        release.set()
        tap.close()
        node.destroy_node()
        listener.close()


def test_the_tap_stops_at_start_with_the_reason_when_the_craft_is_wrong(tmp_path):
    for parameters, reason in (([], "give the parameter craft"),
                               (["--ros-args", "-p", f"craft:={tmp_path / 'none.py'}"],
                                f"there is no file {tmp_path / 'none.py'}")):
        done = subprocess.run([tap_command(tmp_path, 0, tmp_path)[0], *parameters], check=False,
                              capture_output=True, text=True, timeout=120, env=os.environ)
        assert done.returncode == 1, done.stderr
        assert "the tap stops at start: " in done.stderr and reason in done.stderr


def test_the_tap_shows_the_plant_on_a_page_and_relays_its_commands(tmp_path, monkeypatch):
    monkeypatch.setenv(registry.RUN_VARIABLE, str(tmp_path / "run"))
    craft = copied(SMALL, tmp_path)
    studio = Studio(craft, tmp_path)
    pages: list[Page] = []
    tap: subprocess.Popen[bytes] | None = None
    log = tmp_path / "tap.log"
    record = tmp_path / "record"
    controller = Controller()
    executor = SingleThreadedExecutor()
    executor.add_node(controller.node)
    plant: PlantNode | None = None

    def spin_until(condition: Callable[[], Any], what: str) -> None:
        end = time.monotonic() + TIMEOUT_S
        while not condition():
            assert time.monotonic() < end, f"no {what} in {TIMEOUT_S:g} s; tap log:\n" + (
                log.read_text() if log.exists() else "")
            assert tap is None or tap.poll() is None, "the tap ended:\n" + log.read_text()
            executor.spin_once(timeout_sec=0.01)

    def states_in_order(page: Page, *wanted: str) -> Callable[[], bool]:
        def seen() -> bool:
            states = iter(page.states())
            return all(state in states for state in wanted)
        return seen

    try:
        page = Page(studio.port)
        pages.append(page)
        with log.open("wb") as out:
            tap = subprocess.Popen(tap_command(craft, studio.port, record), stdout=out,
                                   stderr=subprocess.STDOUT, env=os.environ,
                                   start_new_session=True)
        spin_until(states_in_order(page, "no plant"), "state no plant")

        plant = PlantNode(parameter_overrides=[
            Parameter("run", value=str(run_file(tmp_path))), Parameter("mode", value="lockstep")])
        executor.add_node(plant)
        spin_until(states_in_order(page, "no plant", "waiting"), "state waiting")
        spin_until(lambda: any(run["services"] == {"reset": True, "pause": True, "step": True}
                               for run in page.messages("live_run")), "services on the graph")
        run = page.messages("live_run")[-1]
        assert (run["match"], run["mode"], run["epoch"], run["paused"]) == (
            "other", "lockstep", 0, False)
        assert run["run_file"] == str(run_file(tmp_path).resolve())

        controller.answering = True  # the first command: the answer of step 0
        spin_until(states_in_order(page, "no plant", "waiting", "running"), "state running")
        spin_until(lambda: any(pose["step"] > 0 for pose in page.messages("live_pose")),
                   "a pose after the first command")
        pose = page.messages("live_pose")[-1]
        assert pose["epoch"] == 0 and pose["frames"] == []  # match other: no part moves

        page.command(1, "pause")
        spin_until(lambda: page.reply(1), "the reply of the pause")
        assert replied(page, 1) == ("pause", True, "paused")
        spin_until(states_in_order(page, "running", "paused"), "state paused")
        # Lockstep: the pause stops the plant at a controller instant. When the answer of that
        # instant has come, the plant is ready, and a paused plant makes no step by itself.
        spin_until(plant.plant.ready, "the answer of the instant where the pause stopped")
        before = plant.plant.record.step
        page.command(2, "step", 4)
        spin_until(lambda: page.reply(2), "the reply of the step")
        assert replied(page, 2) == ("step", True, "4 of 4 steps")
        assert plant.plant.record.step == before + 4
        spin_until(lambda: page.messages("live_pose")[-1]["step"] == before + 4,
                   "the pose of the step")
        controller.answering = False

        early = Page(studio.port)  # a page that opens late gets the held samples of epoch 0
        pages.append(early)
        spin_until(lambda: early.messages("live_samples"), "the held samples of epoch 0")
        assert {batch["epoch"] for batch in early.messages("live_samples")} == {0}

        page.command(3, "reset")
        spin_until(lambda: page.reply(3), "the reply of the reset")
        action, success, text = replied(page, 3)
        assert (action, success) == ("reset", True) and "epoch 1" in text
        spin_until(lambda: any(run["epoch"] == 1 for run in page.messages("live_run")),
                   "a live_run of epoch 1")
        page.command(4, "resume")
        spin_until(lambda: page.reply(4), "the reply of the resume")
        assert replied(page, 4) == ("resume", True, "running")
        controller.answering = True  # the plant flies epoch 1
        spin_until(lambda: any(pose["epoch"] == 1 and pose["step"] >= PERIOD_STEPS
                               for pose in page.messages("live_pose")), "a pose of epoch 1")
        spin_until(lambda: sum(channel["count"] for batch in page.messages("live_samples")
                               if batch["epoch"] == 1 for channel in batch["channels"][:1]) > 1,
                   "samples of epoch 1 after step 0")
        controller.answering = False
        late = Page(studio.port)  # the held samples of epoch 0 are gone
        pages.append(late)
        spin_until(lambda: late.messages("live_pose") and late.messages("live_samples"),
                   "the held pose and samples")
        assert {batch["epoch"] for batch in late.messages("live_samples")} == {1}
        assert all(pose["epoch"] == 1 for pose in late.messages("live_pose"))
        assert late.messages("live_run")[-1]["epoch"] == 1

        # A second tap of the same server is refused: it ends with exit code 0 and one line
        second = subprocess.run(tap_command(craft, studio.port, tmp_path / "second"),
                                check=False, capture_output=True, text=True, timeout=120,
                                env=os.environ)
        assert second.returncode == 0, second.stderr
        assert "refused this tap" in second.stderr
        assert tap.poll() is None  # the first tap goes on

        # SIGTERM is a normal end: exit code 0, and the record is whole
        tap.send_signal(signal.SIGTERM)
        assert tap.wait(timeout=20) == 0, log.read_text()
        messages = json.loads((record / "session.json").read_text())[0]
        kinds = {message["type"] for message in messages}
        assert {"live_link", "live_run", "live_pose", "live_samples", "live_reply"} <= kinds
        frames = sum(len(message.get("arrays", ())) for message in messages)
        assert len(list(record.glob("frame-*.bin"))) == frames
        assert "ERROR" not in log.read_text() and "Traceback" not in log.read_text()
        # the record holds what the server got: the first "no plant" (sent before the link was
        # up, so dropped) is not in it; the one sent again at the `session` message is
        assert [m["state"] for m in messages if m["type"] == "live_link"].count("no plant") == 1

        # A tap that starts after the plant gets the latched /fcs/plant/run
        seen = len(page.got)
        with log.open("ab") as out:
            tap = subprocess.Popen(tap_command(craft, studio.port, tmp_path / "third"),
                                   stdout=out, stderr=subprocess.STDOUT, env=os.environ,
                                   start_new_session=True)
        def late_runs() -> list[dict[str, Any]]:  # "unknown" first: the craft is not loaded
            return [message for message, _ in page.got[seen:]
                    if message["type"] == "live_run" and message["match"] == "other"]

        spin_until(late_runs, "the run of a late tap")
        late_run = late_runs()[0]
        assert (late_run["epoch"], late_run["match"], late_run["run_file"]) == (
            1, "other", str(run_file(tmp_path).resolve()))
        tap.send_signal(signal.SIGTERM)
        assert tap.wait(timeout=20) == 0, log.read_text()
    finally:
        if tap is not None and tap.poll() is None:
            os.killpg(tap.pid, signal.SIGKILL)
            tap.wait()
        for each in pages:
            each.close()
        executor.shutdown()
        if plant is not None:
            plant.destroy_node()
        controller.node.destroy_node()
        studio.stop()
