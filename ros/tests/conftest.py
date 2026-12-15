# ros/tests/conftest.py
"""Settings and fixtures of the ROS tests (`pixi run -e ros test-ros`).

`zenoh_router`: one zenoh router (`rmw_zenohd`) for the test session, on a free TCP port of
127.0.0.1 that the system gives, not the default port 7447: a router of another session on this
machine stays apart. The router listens only on that port; this process (and each process that it
starts) connects only to it (`ZENOH_CONFIG_OVERRIDE`). At the end the router is stopped (SIGTERM,
then SIGKILL after 5 s). `ros_context`: `rclpy.init` and `rclpy.shutdown` around the session, with
the router.
"""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

ROUTER_START_S = 10.0
"""The longest wait for the router to accept a connection (no source: a test setting)."""


def pytest_configure(config):
    # The generated message modules import rosidl_parser, which imports lark; lark imports the
    # modules sre_parse and sre_constants, which Python 3.14 marks as deprecated. Not our code.
    config.addinivalue_line(
        "filterwarnings",
        r"ignore:module 'sre_(parse|constants)' is deprecated:DeprecationWarning:lark\.utils")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _accepts(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def zenoh_router(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The endpoint of the zenoh router of the session (module docstring)."""
    port = _free_port()
    endpoint = f"tcp/127.0.0.1:{port}"
    binary = Path(sys.prefix) / "lib" / "rmw_zenoh_cpp" / "rmw_zenohd"
    log = tmp_path_factory.mktemp("zenoh") / "rmw_zenohd.log"
    env = dict(os.environ, ZENOH_CONFIG_OVERRIDE=f'listen/endpoints=["{endpoint}"]')
    with log.open("w") as out:
        router = subprocess.Popen([str(binary)], env=env, stdout=out, stderr=subprocess.STDOUT)
    old = os.environ.get("ZENOH_CONFIG_OVERRIDE")
    try:
        end = time.monotonic() + ROUTER_START_S
        while not _accepts(port):
            if router.poll() is not None or time.monotonic() > end:
                pytest.fail(f"the zenoh router did not start on {endpoint}:\n{log.read_text()}")
            time.sleep(0.05)
        os.environ["ZENOH_CONFIG_OVERRIDE"] = f'connect/endpoints=["{endpoint}"]'
        yield endpoint
    finally:
        if old is None:
            os.environ.pop("ZENOH_CONFIG_OVERRIDE", None)
        else:
            os.environ["ZENOH_CONFIG_OVERRIDE"] = old
        router.terminate()
        try:
            router.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            router.kill()
            router.wait()


@pytest.fixture(scope="session")
def ros_context(zenoh_router: str) -> Iterator[None]:
    """`rclpy` with the router of the session."""
    import rclpy

    rclpy.init()
    try:
        yield
    finally:
        rclpy.try_shutdown()
