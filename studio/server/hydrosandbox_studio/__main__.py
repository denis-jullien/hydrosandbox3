"""`python -m hydrosandbox_studio <craft.py> [--port N] [--no-open] [--kept FOLDER]
[--memory-gb N] [--load-limit-s N]`: serve one session of a craft file.

The server binds `127.0.0.1` only. Port 0 (the default) is a free port. After the bind it
prints one line `hs studio: http://127.0.0.1:<port>`, then it opens the page in the browser
(not with `--no-open`). `--kept` is the store folder of the kept results (no default: with no
`--kept` the worker has a store in memory). `--memory-gb` is the memory limit of the worker
process in GB of address space (default 8, at least `MEMORY_FLOOR_GB`). `--load-limit-s` is the
time limit of a load of the craft file (default 10 s). Ctrl-C stops it with exit code 0. A path
that is not a file or not a craft file (`.py`), a `--kept` that is not a folder or cannot be
written, a limit that is not a positive number, or a port that cannot be bound ends it with exit
code 2 and one line.
"""

from __future__ import annotations

import argparse
import math
import os
import socket
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from hydrosandbox_studio.app import app
from hydrosandbox_studio.worker import DEFAULT_LIMIT, LOAD_LIMIT_S

HOST = "127.0.0.1"
"""The only address that the server binds: the page and its files are for this machine only."""
MEMORY_FLOOR_GB = 4.0
"""The smallest memory limit of the worker process. The import of the core in the worker needs
about 3.3 GB of address space on a machine with 24 processors (the threads of numpy), and the
first picture of a small craft about 3.5 GB."""


def main(argv: Sequence[str] | None = None) -> int:
    """Run the server with `argv` (default: `sys.argv[1:]`). Return the exit code."""
    parser = argparse.ArgumentParser(prog="hs studio",
                                     description="Serve the studio page of one craft file.")
    parser.add_argument("craft", type=Path)
    parser.add_argument("--port", type=int, default=0, help="the port (default 0: a free port)")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    parser.add_argument("--kept", type=Path, default=None,
                        help="the store folder of the kept results (default: none, a store in "
                             "memory)")
    parser.add_argument("--memory-gb", default=None, metavar="N",
                        help=f"the memory limit of the worker process, GB of address space "
                             f"(default {DEFAULT_LIMIT / 2**30:g}, at least "
                             f"{MEMORY_FLOOR_GB:g})")
    parser.add_argument("--load-limit-s", default=None, metavar="N",
                        help=f"the time limit of a load of the craft file in seconds "
                             f"(default {LOAD_LIMIT_S:g})")
    args = parser.parse_args(argv)
    fault = craft_fault(args.craft) or (None if args.kept is None else kept_fault(args.kept))
    limit = DEFAULT_LIMIT if args.memory_gb is None else memory_limit(args.memory_gb)
    load = LOAD_LIMIT_S if args.load_limit_s is None else positive(args.load_limit_s)
    if fault is None and limit is None:
        fault = f"--memory-gb {args.memory_gb} is not a positive number"
    elif fault is None and limit is not None and limit < MEMORY_FLOOR_GB * 2**30:
        fault = (f"--memory-gb {args.memory_gb} is below the floor of {MEMORY_FLOOR_GB:g} GB: "
                 "the worker process cannot import the core with less; give "
                 f"--memory-gb {MEMORY_FLOOR_GB:g} or more")
    if fault is None and load is None:
        fault = f"--load-limit-s {args.load_limit_s} is not a positive number"
    if fault is not None or limit is None or load is None:
        print(f"hs studio: {fault}", file=sys.stderr)
        return 2
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # a port of a server that just ended can be bound again (its closed links wait in
    # TIME_WAIT); on Linux this does not let two servers listen on one port
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((HOST, args.port))
    except OSError as error:
        listener.close()
        print(f"hs studio: cannot bind {HOST}:{args.port}: {error.strerror}", file=sys.stderr)
        return 2
    listener.listen()  # a request that comes before the loop starts waits in the queue
    url = f"http://{HOST}:{listener.getsockname()[1]}"
    print(f"hs studio: {url}", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    kept = None if args.kept is None else args.kept.resolve()
    # No compression of the websocket: the link is local, and the compression of the arrays
    # took 0.8 s on the loop of the server for each open of the MiniPOC.
    server = uvicorn.Server(uvicorn.Config(
        app(args.craft.expanduser().resolve(), kept=kept, memory_limit_bytes=limit,
            load_limit_s=load),
        log_level="warning", ws_per_message_deflate=False))
    try:
        server.run(sockets=[listener])
    except KeyboardInterrupt:
        pass
    return 0


def craft_fault(path: Path) -> str | None:
    """Why `path` is not a craft file that the server can show (the words of `hs.load`), or
    None."""
    file = path.expanduser().resolve()
    if not file.is_file():
        return f"there is no file at {os.fspath(path)!r} ({file}): give the path of a craft file"
    if file.suffix != ".py":
        return (f"{os.fspath(path)!r} ({file}) is not a craft file: a craft file is a Python "
                "file: its name ends with .py")
    return None


def positive(text: str) -> float | None:
    """The number of `text`; None when it is not a positive finite number."""
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def memory_limit(text: str) -> int | None:
    """The bytes of a limit of `text` GB; None when `text` is not a positive finite number."""
    value = positive(text)
    return None if value is None else int(value * 2**30)


def kept_fault(kept: Path) -> str | None:
    """Why the server cannot keep results in the folder `kept`, or None. The folder is not
    made here: the store makes it at the first result. So the nearest folder that exists must
    let the server write."""
    if kept.exists() and not kept.is_dir():
        return f"the kept folder {kept} is not a folder"
    found = kept.resolve()
    while not found.exists():
        found = found.parent
    if not found.is_dir():
        return f"the kept folder {kept} cannot be made: {found} is not a folder"
    if not os.access(found, os.W_OK | os.X_OK):
        return f"the kept folder {kept} cannot be written: no write permission on {found}"
    return None


if __name__ == "__main__":
    sys.exit(main())
