"""`hs studio <craft.py> [--port N] [--no-open] [--kept FOLDER | --no-kept] [--memory-gb N]
[--load-limit-s N] [--live]`: start the studio server of a craft file as a child process. With
`--live` the server also starts the tap of the live desk (environment `ros`).
`hs lsp [--kept FOLDER | --no-kept] [--editor COMMAND] [--alone-s N]`: replace this process
with the language server of the studio package.

The core does not import the server package: this module names it only as a text, for
`find_spec` and `python -m`. The server package is in the environment `studio` of pixi only.
This module reads no file: it gives the path to the server as text, and the server reads it.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from types import FrameType

from hydrosandbox.cli.kept import kept_folder
from hydrosandbox.cli.output import ERROR, SUCCESS

SERVER = "hydrosandbox_studio"
"""The module of the studio server."""
LANGUAGE_SERVER = "hydrosandbox_studio.lsp"
"""The module of the language server, in the package of the studio server."""

END_WAIT_S = 20.0
"""The time that the child gets to stop after SIGTERM. After it, the child is killed. The worst
case of the close of the server is three waits of 5 s (`STOP_S` of the studio worker: after the
SIGTERM of its worker process, after the kill, and for the reap); this is more, so that the
server ends its worker before it is killed."""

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
    fault = craft_fault(args.craft)
    if fault is not None:
        print(f"hs studio: {fault}", file=sys.stderr)
        return ERROR
    if find_spec(SERVER) is None:
        print("hs studio: the server package is not in this environment. Use the environment "
              "studio: pixi run -e studio hs studio <craft file>", file=sys.stderr)
        return ERROR
    command = [sys.executable, "-m", SERVER, str(args.craft), "--port", str(args.port)]
    if args.no_open:
        command.append("--no-open")
    # An explicit option makes a server of its own. The default folder does not: with no
    # option, a server of the craft that runs already is used (the server prints the folder
    # when it starts).
    if args.no_kept:
        command.append("--no-kept")
    elif args.kept is not None:
        command += ["--kept", str(args.kept)]
    else:
        default = kept_folder(args)
        assert default is not None
        make_default_folder(default)
        command += ["--kept-default", str(default)]
    if args.memory_gb is not None:
        command += ["--memory-gb", args.memory_gb]
    if args.load_limit_s is not None:
        command += ["--load-limit-s", args.load_limit_s]
    if args.live:
        command.append("--live")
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


def run_lsp(args: argparse.Namespace) -> int:
    """Replace this process with the language server (`os.execv`, the same Python), with the
    options as they were given. An editor starts `hs lsp` and talks to it on stdin and stdout:
    the replace keeps these streams and the process id. Outside the environment `studio` it
    says so and gives 2."""
    if find_spec(SERVER) is None:
        print("hs lsp: the studio package is not in this environment. Use the environment "
              "studio: pixi run -e studio hs lsp", file=sys.stderr)
        return ERROR
    command = [sys.executable, "-m", LANGUAGE_SERVER]
    kept = kept_folder(args)
    if kept is not None:
        if args.kept is None:
            make_default_folder(kept)
        command += ["--kept", str(kept)]
    if args.editor is not None:
        command += ["--editor", args.editor]
    if args.alone_s is not None:
        command += ["--alone-s", args.alone_s]
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, command)


def make_default_folder(folder: Path) -> None:
    """Make the default folder of the kept results (ruling R7), so that the first start on a
    new machine does not say that the folder does not exist. If it cannot be made, the server
    reports it (`kept_fault`)."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass


def craft_fault(path: Path) -> str | None:
    """Why `path` is not a craft file by its name (the rule and the words of `hs.load`: the
    name of the resolved file ends with `.py`), or None. Only the name is checked: the server
    refuses a path where there is no file."""
    file = path.expanduser().resolve()
    if file.suffix == ".py":
        return None
    return (f"{os.fspath(path)!r} ({file}) is not a craft file: a craft file is a Python file: "
            "its name ends with .py")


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
