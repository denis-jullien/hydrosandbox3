"""The foxglove bridge of the live desk (design: a web page reads ROS through a websocket).

Integration check of the installed package: a zenoh router (conftest), the bridge on a free port,
a publisher of `/tf`, and a websocket client of the Foxglove protocol. The bridge advertises
`/tf` with the schema name `tf2_msgs/msg/TFMessage`. Each process that the test starts ends with
the test.
"""

import asyncio
import json
import os
import signal
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import websockets
from rclpy.node import Node
from tf2_msgs.msg import TFMessage
from websockets.typing import Subprotocol

pytestmark = pytest.mark.usefixtures("ros_context")

ADVERTISE_WAIT_S = 10.0
"""The longest wait for the advertise message (no source: a start limit for a test)."""
STOP_WAIT_S = 5.0
"""The longest wait for the bridge to end after SIGINT (no source: a test setting)."""
SUBPROTOCOL = Subprotocol("foxglove.sdk.v1")
"""The subprotocol of the bridge 3.6 (3.5 used foxglove.websocket.v1)."""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def bridge(tmp_path: Path) -> Iterator[int]:
    """The bridge on a free port; its process group ends with the test."""
    port = _free_port()
    log = tmp_path / "foxglove_bridge.log"
    out = log.open("w")
    process = subprocess.Popen(
        ["ros2", "run", "foxglove_bridge", "foxglove_bridge",
         "--ros-args", "-p", f"port:={port}", "-p", "address:=127.0.0.1"],
        env=os.environ.copy(), start_new_session=True,
        stdout=out, stderr=subprocess.STDOUT)
    try:
        end = time.monotonic() + ADVERTISE_WAIT_S
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                if process.poll() is not None or time.monotonic() > end:
                    pytest.fail(f"the bridge did not listen:\n{log.read_text()[-2000:]}")
                time.sleep(0.05)
        yield port
    finally:
        try:
            os.killpg(process.pid, signal.SIGINT)
            process.wait(timeout=STOP_WAIT_S)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        try:  # the group leader can end before its child: kill the whole group
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        out.close()


async def _advertised(port: int) -> dict[str, str]:
    """Topic -> schema name of the channels of the first `advertise` message with `/tf`."""
    end = time.monotonic() + ADVERTISE_WAIT_S
    async with websockets.connect(f"ws://127.0.0.1:{port}", subprotocols=[SUBPROTOCOL],
                                  open_timeout=ADVERTISE_WAIT_S) as socket_:
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError("no advertise message with /tf")
            message = await asyncio.wait_for(socket_.recv(), timeout=left)
            if isinstance(message, bytes):
                continue
            data = json.loads(message)
            if data.get("op") == "advertise":
                found = {c["topic"]: c["schemaName"] for c in data["channels"]}
                if "/tf" in found:
                    return found


def test_bridge_lists_the_plant_topics(bridge: int) -> None:
    node = Node("hs_bridge_test")
    try:
        node.create_publisher(TFMessage, "/tf", 10)
        found = asyncio.run(_advertised(bridge))
    finally:
        node.destroy_node()
    assert found["/tf"] == "tf2_msgs/msg/TFMessage"
