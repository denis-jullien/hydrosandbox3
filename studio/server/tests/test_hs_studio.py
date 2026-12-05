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

from hydrosandbox_studio.testing import SMALL, copied

ADDRESS = re.compile(r"hs studio: http://127\.0\.0\.1:(\d+)$")
HS = "import sys; from hydrosandbox.cli import main; sys.exit(main())"


def _children(pid):
    """The process ids of the children of `pid` (Linux)."""
    text = Path(f"/proc/{pid}/task/{pid}/children").read_text()
    return [int(each) for each in text.split()]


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


def test_sigterm_to_hs_studio_ends_the_server_and_its_worker(tmp_path):
    craft = copied(SMALL, tmp_path)
    parent = subprocess.Popen([sys.executable, "-c", HS, "studio", str(craft), "--no-open"],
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
        end = time.monotonic() + 10.0
        while not _children(children[0]) and time.monotonic() < end:
            time.sleep(0.05)  # the server starts its worker process after it printed
        children += _children(children[0])  # the worker (and the resource tracker of Python)
        assert len(children) >= 2, children
        parent.send_signal(signal.SIGTERM)
        assert parent.wait(timeout=10.0) == 128 + signal.SIGTERM
        assert all(_gone(pid, 10.0) for pid in children), "a process of the server is alive"
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", port)) != 0, "the port answers"
    finally:
        # only a process that is alive and whose parent is a process of this test: a pid can
        # go to another process after its reap
        ours = {parent.pid, *children[:1]}
        for pid in reversed(children):
            if _parent(pid) in ours:
                os.kill(pid, signal.SIGKILL)
        parent.kill()
        parent.wait(timeout=10.0)


def test_hs_studio_waits_for_the_server_longer_than_the_server_waits_for_its_worker():
    # The worst case of the close of the server (`worker._halt`): STOP_S after SIGTERM, STOP_S
    # after the kill, and STOP_S for the reap.
    from hydrosandbox_studio.worker import STOP_S

    from hydrosandbox.cli.studio import END_WAIT_S

    assert END_WAIT_S > 3 * STOP_S
