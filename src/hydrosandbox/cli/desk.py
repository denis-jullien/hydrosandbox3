"""`hs desk <craft.py> [--port N] [--bridge-port N] [--bridge-address A]
[--no-open]`: the live desk of a craft file
(live desk design 6.6). It loads the craft file (`hs.load`), then replaces this process with the
module `desk` of the studio server package (`python -m`), which serves the page `desk/web`
and starts the scene node and `foxglove_bridge` in the environment `ros`.

The core does not import the server package: this module takes its name as a text from
`cli/studio.py` (`SERVER`), for `find_spec` and `python -m`. The server package is in the
environment `studio` of pixi only.
"""

from __future__ import annotations

import argparse
import os
import sys
from importlib.util import find_spec

from hydrosandbox.cli.output import ERROR
from hydrosandbox.cli.studio import SERVER, craft_fault
from hydrosandbox.errors import HsError
from hydrosandbox.project.load import load

DESK = f"{SERVER}.desk"
"""The module of the desk, in the package of the studio server."""
BRIDGE_PORT = 8865
"""The default port of the bridge: the default of `desk.launch.py` and of the page (fcs-webgui
`url.ts:6`). The desk module has the same default."""
BRIDGE_ADDRESS = "127.0.0.1"
"""The default address of the bridge: this machine only (the default of `desk.launch.py`)."""


def run_desk(args: argparse.Namespace) -> int:
    """Refuse a craft file that does not load (exit 2, one line, no child), else replace this
    process with the desk module (`os.execv`, the same Python) and the absolute craft file.
    Outside the environment `studio` it says so and gives 2."""
    fault = craft_fault(args.craft)
    if fault is not None:
        print(f"hs desk: {fault}", file=sys.stderr)
        return ERROR
    if find_spec(SERVER) is None:
        print("hs desk: the studio package is not in this environment. Use the environment "
              "studio: pixi run -e studio hs desk <craft file>", file=sys.stderr)
        return ERROR
    craft = args.craft.expanduser().resolve()
    try:
        load(craft)
    except HsError as error:
        print(f"hs desk: {error}", file=sys.stderr)
        return ERROR
    command = [sys.executable, "-m", DESK, str(craft), "--port", str(args.port),
               "--bridge-port", str(args.bridge_port),
               "--bridge-address", args.bridge_address]
    if args.no_open:
        command.append("--no-open")
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, command)
