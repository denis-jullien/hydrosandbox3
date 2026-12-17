"""The tap node `hs_studio_tap` (studio live design 6.2): it reads the topics of a running plant
and gives each message, as a plain record, to the `Tap` of the studio package; the `Tap` sends
thinned, posed messages to the studio server of one craft file through a `ServerLink`.

    ros2 run hs_studio tap --ros-args -p craft:=<craft file> [-p port:=N] [-p follow:=true]
        [-p record:=<folder>]

Parameters: `craft` (the craft file; necessary; it names the studio server), `port` (0: find the
server of `craft` in the registry), `follow` (end when the server is gone for 5 s), `record` (a
folder where each sent message is written, in the form of `record.ts`).

This node has the ROS part only: the subscriptions of `PlantSource.TOPICS` with their QoS, the
service clients of `PlantSource.SERVICES`, the read of the graph each `PlantSource.GRAPH_S`, and
the conversion of each message to a record (`rosidl_runtime_py.message_to_ordereddict`). The
logic is in `hydrosandbox_studio.tap` (no ROS there).

Threads:

- The ROS thread (one `SingleThreadedExecutor`, the main thread) runs each `rclpy` call: the
  records of the topics, the graph, the messages of the server and the service calls.
- The thread of the link gives each message of the server to a queue and wakes the ROS thread
  (a guard condition). So `Tap.on_server`, and the `call` of a command in it, run in the ROS
  thread.
- The tick thread calls `Tap.tick` each `thin.POSE_WALL_S`. A load of the craft file runs in
  `tick` and can take seconds: the ROS thread reads the topics during the load.

A fault of the tap in a callback (an exception) does not end the tap: the first fault of each
source goes to the log with its traceback, and the end line gives the count of all.

`Tap` is safe from each thread (one lock). `send` goes to the link (and to the record) with the
lock of `Tap` held.

The start: the node writes `sys.prefix` to the log. When the prefix is not the folder of a pixi
environment `ros` (`ENVIRONMENT`), it ends with exit code 2 and one line (design 6.2 and 6.4: a
leak of the environment of the studio into the child). This check comes before the import of
`rclpy`, of the core and of the studio package: in the wrong environment those imports fail. So
the imports of ROS are inside the functions of this module.

The end: SIGINT and SIGTERM are a normal end. A small thread closes the link at once (`watch`):
this also ends a send that waits for a server that does not read. The spin loop sees the stop
within `SPIN_S`. Then `close` writes the record (its index is written at its close) and waits
at most `CLOSE_S` for the tick thread. So the record is whole about `SPIN_S` after the signal
(plus the end of the thread of the link, at most `link.JOIN_S`, a few ms when its socket is
shut), inside the 5 s of the group stop of `hs studio` (design 6.4). The record gets only the
messages that the link sent. A service call with no answer in `CALL_S` is dropped.

Exit code: 0; the code of the link when the link ended by itself (`follow`, or a refusal: a
second tap gives 0); 1 when a parameter is not valid; 2 for the prefix.
"""

from __future__ import annotations

import logging
import queue
import signal
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from hydrosandbox_studio.tap.core import Reply, Tap
    from hydrosandbox_studio.tap.link import ServerLink
    from hydrosandbox_studio.tap.record import Recorder
    from rclpy.client import Client
    from rclpy.node import Node
    from rclpy.task import Future

__all__ = ["ENVIRONMENT", "NODE", "StartFailure", "TapNode", "main", "prefix_fault"]

NODE = "hs_studio_tap"
"""The name of the node (design 6.2)."""
ENVIRONMENT = (".pixi", "envs", "ros")
"""The end of the folder of the pixi environment `ros` (`<root>/.pixi/envs/ros`, design 6.4)."""
SPIN_S = 0.1
"""The longest wait of one spin of the ROS thread: the time to see a signal or the end of the
link (no source)."""
CLOSE_S = 2.0
"""The longest wait for the tick thread at the end, after the link and the record are closed (a
load of the craft file can run; no source). The stop of `hs studio` kills the process group 5 s
after its SIGTERM (design 6.4): the record is written before this wait."""

CALL_S = 10.0
"""The time after which a service call with no answer is dropped: the reply time limit of the
server (`live.REPLY_S`, design 8.4), which then fails the command itself."""

LOG = logging.getLogger("hs.studio.tap")
"""The log of the tap (the same log as the link)."""


class StartFailure(Exception):
    """A parameter of the node that is not valid: the node stops at start with this reason."""


def prefix_fault(prefix: Path) -> str | None:
    """The line of the start check (module docstring) when `prefix` (`sys.prefix`) is not the
    folder of a pixi environment `ros`; None when it is."""
    if Path(prefix).resolve().parts[-len(ENVIRONMENT):] == ENVIRONMENT:
        return None
    return (f"hs_studio tap: the Python of the tap is {prefix}, not the pixi environment ros "
            f"(<root>/{'/'.join(ENVIRONMENT)}). Start it with: pixi run -e ros ros2 run "
            "hs_studio tap --ros-args -p craft:=<craft file>")


class TapNode:
    """The ROS part of the tap (module docstring) on `node`: its parameters, subscriptions,
    service clients and timers, the `Tap`, its link and its record. `start` starts the link and
    the tick thread; `close` stops them and writes the record."""

    def __init__(self, node: Node) -> None:
        from hydrosandbox_studio.tap.core import PlantSource, Tap
        from hydrosandbox_studio.tap.link import ServerLink
        from hydrosandbox_studio.tap.record import Recorder
        from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
        from rosidl_runtime_py.utilities import get_message, get_service

        import hydrosandbox as hs

        self.node = node
        craft = str(node.declare_parameter("craft", "").value)
        port = int(node.declare_parameter("port", 0).value)
        follow = bool(node.declare_parameter("follow", False).value)
        record = str(node.declare_parameter("record", "").value)
        if not craft:
            raise StartFailure("give the parameter craft: the path of a craft file")
        file = Path(craft).expanduser().resolve()
        if not file.is_file():
            raise StartFailure(f"craft={craft!r}: there is no file {file}")
        if port < 0:
            raise StartFailure(f"port={port}; give 0 (find the server) or a port")

        self._source = PlantSource
        self._recorder: Recorder | None = Recorder(Path(record).expanduser()) if record else None
        self.tap: Tap = Tap(self._send, lambda path: hs.load(path).craft, call=self._call)
        self._sent = 0
        self._faults = 0  # in the callbacks of the ROS thread
        self._faulted: set[str] = set()
        self._tick_faults = 0  # in the tick thread
        self._record_lock = threading.Lock()  # the record and its close
        self._recording = self._recorder is not None
        self._calls: dict[Future[Any], tuple[float, str]] = {}  # deadline (monotonic), service
        self._inbox: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
        self.link: ServerLink = ServerLink(file, port, follow, self._from_server)
        self._wake = node.create_guard_condition(self._read_inbox)

        reliability = {"best_effort": ReliabilityPolicy.BEST_EFFORT,
                       "reliable": ReliabilityPolicy.RELIABLE}
        durability = {"volatile": DurabilityPolicy.VOLATILE,
                      "transient_local": DurabilityPolicy.TRANSIENT_LOCAL}
        for topic in PlantSource.TOPICS:
            qos = QoSProfile(depth=topic.depth, reliability=reliability[topic.reliability],
                             durability=durability[topic.durability])
            node.create_subscription(get_message(topic.type), topic.name,
                                     self._reader(topic.name, getattr(self.tap, topic.record)),
                                     qos)
        self._types: dict[str, Any] = {service.name: get_service(service.type)
                                       for service in PlantSource.SERVICES}
        self._clients: dict[str, Client[Any, Any]] = {
            name: node.create_client(kind, name) for name, kind in self._types.items()}
        node.create_timer(PlantSource.GRAPH_S, self._graph)
        self._graph()  # at once: with no read the state is "no plant" for the first period

        self._stop = threading.Event()
        self._ticks = threading.Thread(target=self._tick_loop, daemon=True, name="tap tick")
        LOG.info("the tap reads the plant for the craft file %s", file)

    def start(self) -> None:
        """Start the link to the server and the tick thread."""
        self.link.start()
        self._ticks.start()

    def watch(self, stopped: threading.Event) -> None:
        """Close the link from a small thread as soon as `stopped` is set (a signal). A send
        that waits for a server that does not read then ends at once, so the ROS thread and the
        tick thread do not hold the stop."""
        def close_when_stopped() -> None:
            stopped.wait()
            self.link.close()

        threading.Thread(target=close_when_stopped, daemon=True, name="tap stop").start()

    def close(self) -> None:
        """Close the link, then write the record, then stop the tick thread (at most
        `CLOSE_S`). Each send after the close of the link is dropped, so the record gets no
        message after its close."""
        self._stop.set()
        self.link.close()
        with self._record_lock:
            self._recording = False
            if self._recorder is not None:
                self._recorder.close()
        if self._ticks.is_alive():
            self._ticks.join(CLOSE_S)
        LOG.info("the tap ends: %d messages sent, %d of them dropped by the link; %d faults "
                 "in callbacks, %d in ticks", self._sent, self.link.dropped, self._faults,
                 self._tick_faults)

    # The plant

    def _reader(self, name: str, method: Callable[[Mapping[str, Any], float], None]
                ) -> Callable[[Any], None]:
        from rosidl_runtime_py.convert import message_to_ordereddict

        def read(message: Any) -> None:
            with self._guard(name):
                method(message_to_ordereddict(message), time.monotonic())

        return read

    def _graph(self) -> None:
        self._drop_old_calls()
        with self._guard("the graph"):
            names = {name for name, _ in self.node.get_service_names_and_types()}
            self.tap.on_graph(self.node.count_publishers(self._source.PLANT_TOPIC),
                              {service.name: service.name in names
                               for service in self._source.SERVICES}, time.monotonic())

    @contextmanager
    def _guard(self, source: str) -> Iterator[None]:
        """A fault of the tap in a callback: the first one of each source goes to the log with
        its traceback, the others are counted (the end line gives the count). The tap goes
        on, as the link does with a fault on a message of the server."""
        try:
            yield
        except Exception:  # noqa: BLE001 (one bad record must not end the tap)
            self._faults += 1
            if source not in self._faulted:
                self._faulted.add(source)
                LOG.error("the tap fails on %s (later faults of it are counted only):\n%s",
                          source, traceback.format_exc())

    def _call(self, action: str, steps: int | None, reply: Reply) -> None:
        """`Tap.call`: the service call of a command (in the ROS thread: `on_server` runs
        there). The reply goes when the future is done."""
        name, fields = self._source.request(action, steps)
        future = self._clients[name].call_async(self._types[name].Request(**fields))
        self._calls[future] = (time.monotonic() + CALL_S, name)
        future.add_done_callback(lambda done: self._answer(done, reply))

    def _answer(self, done: Future[Any], reply: Reply) -> None:
        """Give the response of a service call (or its error) to `reply`. A call that was
        dropped (`_drop_old_calls`) gives no reply: the server failed it already."""
        self._calls.pop(done, None)
        if done.cancelled():
            return
        with self._guard("the answer of a service"):
            error = done.exception()
            if error is not None:
                reply(False, str(error))
                return
            response = done.result()
            if response is None:
                reply(False, "the call ended with no response")
                return
            reply(bool(response.success), str(response.message))

    def _drop_old_calls(self) -> None:
        """Drop each call with no answer after `CALL_S`: its future goes from the client, and a
        late answer is not sent."""
        now = time.monotonic()
        for future, (deadline, name) in list(self._calls.items()):
            if now >= deadline:
                del self._calls[future]
                self._clients[name].remove_pending_request(future)
                future.cancel()

    # The server

    def _from_server(self, message: dict[str, Any]) -> None:
        """A message of the server, in the thread of the link: to the ROS thread."""
        self._inbox.put(message)
        self._wake.trigger()

    def _read_inbox(self) -> None:
        while True:
            try:
                message = self._inbox.get_nowait()
            except queue.Empty:
                return
            with self._guard("a message of the server"):
                self.tap.on_server(message)

    def _send(self, message: dict[str, Any], frames: list[bytes]) -> None:
        """`Tap.send`: to the link; to the record only when the link sent it (the record holds
        what the server got)."""
        self._sent += 1  # `Tap` calls `send` with its lock held: one thread at a time
        if self.link.send(message, frames):
            with self._record_lock:
                if self._recording and self._recorder is not None:
                    self._recorder.write(message, frames)

    # The tick thread

    def _tick_loop(self) -> None:
        from hydrosandbox_studio.tap.thin import POSE_WALL_S

        said: str | None = None
        due = time.monotonic()
        while not self._stop.is_set():
            try:
                self.tap.tick(time.monotonic())
            except Exception:  # noqa: BLE001 (a fault of the tap: the ticks go on)
                self._tick_faults += 1
                if self._tick_faults == 1:  # as `_guard`: one line, the others are counted
                    LOG.error("the tap fails in a tick (later faults are counted only):\n%s",
                              traceback.format_exc())
            error = self.tap.load_error
            if error != said:
                if error is not None:
                    LOG.error("the tap cannot load the craft file: %s", error)
                said = error
            due = max(due + POSE_WALL_S, time.monotonic())  # no burst after a long tick
            self._stop.wait(max(0.0, due - time.monotonic()))


def main(args: list[str] | None = None) -> int:
    """The entry point `tap` (module docstring): the exit code."""
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format=f"[{NODE}] %(levelname)s: %(message)s")
    LOG.info("sys.prefix: %s", sys.prefix)
    fault = prefix_fault(Path(sys.prefix))
    if fault is not None:
        print(fault, file=sys.stderr)
        return 2

    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.signals import SignalHandlerOptions

    # The node handles SIGINT and SIGTERM: each sets `stopped`, and the spin loop ends.
    stopped = threading.Event()
    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stopped.set())
    node = rclpy.create_node(NODE)
    tap: TapNode | None = None
    executor = SingleThreadedExecutor()
    try:
        try:
            tap = TapNode(node)
        except StartFailure as error:
            LOG.critical("the tap stops at start: %s", error)
            return 1
        executor.add_node(node)
        tap.start()
        tap.watch(stopped)
        while not stopped.is_set() and not tap.link.ended.is_set():
            executor.spin_once(timeout_sec=SPIN_S)
        return tap.link.code if tap.link.ended.is_set() else 0
    finally:
        if tap is not None:
            tap.close()
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()
