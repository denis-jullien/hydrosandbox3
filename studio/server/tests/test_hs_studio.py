"""`hs studio` in the environment `studio`: the child server ends with the command."""

import os
import re
import select
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CAT = ROOT / "tests" / "craft" / "data" / "guide" / "cat.yaml"
ADDRESS = re.compile(r"hs studio: http://127\.0\.0\.1:(\d+)$")
HS = "import sys; from hydrosandbox.cli import main; sys.exit(main())"


def _children(pid):
    """The process ids of the children of `pid` (Linux)."""
    text = Path(f"/proc/{pid}/task/{pid}/children").read_text()
    return [int(each) for each in text.split()]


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


def test_sigterm_to_hs_studio_ends_the_server_too():
    parent = subprocess.Popen([sys.executable, "-c", HS, "studio", str(CAT), "--no-open"],
                              stdout=subprocess.PIPE, text=True)
    children: list[int] = []
    try:
        assert parent.stdout is not None
        ready, _, _ = select.select([parent.stdout], [], [], 10.0)
        assert ready, "no output in 10 s"
        found = ADDRESS.match(parent.stdout.readline().rstrip("\n"))
        assert found, "the first line is not the address"
        port = int(found[1])
        children = _children(parent.pid)
        assert len(children) == 1, children
        parent.send_signal(signal.SIGTERM)
        assert parent.wait(timeout=10.0) == 128 + signal.SIGTERM
        assert _gone(children[0], 10.0), "the server process is alive"
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", port)) != 0, "the port answers"
    finally:
        for pid in children:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        parent.kill()
        parent.wait(timeout=10.0)


def test_hs_studio_waits_for_the_server_longer_than_the_server_waits_for_its_worker():
    # The server gives its worker STOP_S after SIGTERM, then a kill and STOP_S again.
    from hydrosandbox_studio.worker import STOP_S

    from hydrosandbox.cli.studio import END_WAIT_S

    assert END_WAIT_S > 2 * STOP_S
