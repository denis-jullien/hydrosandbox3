"""`hs studio <top> [--port N] [--no-open]`: start the studio server as a child process.

The core does not import the server package: this module names it only as a text, for
`find_spec` and `python -m`. The server package is in the environment `studio` of pixi only.
"""

from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys

from hydrosandbox.cli.output import ERROR, SUCCESS

SERVER = "hydrosandbox_studio"
"""The module of the studio server."""


def run_studio(args: argparse.Namespace) -> int:
    """Run the server module with the same Python, with its output on the output of `hs`. Wait
    for it and give its exit code. On Ctrl-C, end it and give 0."""
    if importlib.util.find_spec(SERVER) is None:
        print("hs studio: the server package is not in this environment. Use the environment "
              "studio: pixi run -e studio hs studio <top file>", file=sys.stderr)
        return ERROR
    command = [sys.executable, "-m", SERVER, str(args.top), "--port", str(args.port)]
    if args.no_open:
        command.append("--no-open")
    child = subprocess.Popen(command)
    try:
        return child.wait()
    except KeyboardInterrupt:
        child.terminate()
        child.wait()
        return SUCCESS
