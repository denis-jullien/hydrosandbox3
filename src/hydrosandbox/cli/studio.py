"""`hs studio <top> [--port N] [--no-open] [--kept FOLDER] [--memory-gb N]`: start the studio
server as a child process.

The core does not import the server package: this module names it only as a text, for
`find_spec` and `python -m`. The server package is in the environment `studio` of pixi only.
"""

from __future__ import annotations

import argparse
import signal
import subprocess
import sys
from importlib.util import find_spec
from types import FrameType

from hydrosandbox.cli.output import ERROR, SUCCESS

SERVER = "hydrosandbox_studio"
"""The module of the studio server."""

END_WAIT_S = 12.0
"""The time that the child gets to stop after SIGTERM. After it, the child is killed. It is
more than two times the 5 s that the server gives its worker process to end (SIGTERM, then a
kill), so that the server ends its worker before it is killed."""

STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)
"""The signals to `hs studio` that also end the child (Ctrl-C is SIGINT)."""


class Stopped(Exception):
    """`hs studio` received a signal of `STOP_SIGNALS`."""

    def __init__(self, number: int) -> None:
        super().__init__(signal.Signals(number).name)
        self.number = number


def run_studio(args: argparse.Namespace) -> int:
    """Run the server module with the same Python, with its output on the output of `hs`. Wait
    for it and give its exit code. Ctrl-C gives 0; SIGTERM or SIGHUP gives 128 + the signal
    number. In each case the child ends with `hs studio`: SIGTERM, then a kill after
    `END_WAIT_S`."""
    if find_spec(SERVER) is None:
        print("hs studio: the server package is not in this environment. Use the environment "
              "studio: pixi run -e studio hs studio <top file>", file=sys.stderr)
        return ERROR
    command = [sys.executable, "-m", SERVER, str(args.top), "--port", str(args.port)]
    if args.no_open:
        command.append("--no-open")
    if args.kept is not None:
        command += ["--kept", str(args.kept)]
    if args.memory_gb is not None:
        command += ["--memory-gb", args.memory_gb]
    before = {number: signal.signal(number, stop) for number in STOP_SIGNALS}
    try:
        child = subprocess.Popen(command)
        try:
            return child.wait()
        except KeyboardInterrupt:
            return SUCCESS
        except Stopped as signalled:
            return 128 + signalled.number
        finally:
            end(child)
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def stop(number: int, frame: FrameType | None) -> None:
    """The handler of `STOP_SIGNALS`: raise `Stopped`."""
    raise Stopped(number)


def end(child: subprocess.Popen[bytes]) -> None:
    """End `child` if it runs: SIGTERM, a wait of `END_WAIT_S`, then a kill. Ctrl-C and the
    stop signals are ignored during this time, so that a second Ctrl-C does not leave it."""
    if child.poll() is not None:
        return
    numbers = (signal.SIGINT, *STOP_SIGNALS)
    before = {number: signal.signal(number, signal.SIG_IGN) for number in numbers}
    try:
        child.terminate()
        try:
            child.wait(timeout=END_WAIT_S)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
