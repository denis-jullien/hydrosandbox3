"""`python -m hydrosandbox_studio <top.yaml> [--port N] [--no-open] [--kept FOLDER]
[--memory-gb N]`: serve one session.

The server binds `127.0.0.1` only. Port 0 (the default) is a free port. After the bind it
prints one line `hs studio: http://127.0.0.1:<port>`, then it opens the page in the browser
(not with `--no-open`). `--kept` is the folder of the kept results (default `build/<stem>/kept/`
beside the top file). `--memory-gb` is the memory limit of the worker process in GB (default
8; the limit counts address space, `worker.Worker`). Ctrl-C stops it with exit code 0. A top
file that does not exist, a `--kept` that is not a folder or cannot be written, a
`--memory-gb` that is not a positive number, or a port that cannot be bound ends it with exit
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
from hydrosandbox_studio.worker import DEFAULT_LIMIT

HOST = "127.0.0.1"
"""The only address that the server binds: the page and its files are for this machine only."""


def main(argv: Sequence[str] | None = None) -> int:
    """Run the server with `argv` (default: `sys.argv[1:]`). Return the exit code."""
    parser = argparse.ArgumentParser(prog="hs studio",
                                     description="Serve the studio page of one top file.")
    parser.add_argument("top", type=Path)
    parser.add_argument("--port", type=int, default=0, help="the port (default 0: a free port)")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    parser.add_argument("--kept", type=Path, default=None,
                        help="the folder of the kept results (default: build/<stem>/kept/ beside "
                             "the top file)")
    parser.add_argument("--memory-gb", default=None, metavar="N",
                        help=f"the memory limit of the worker process, GB of address space "
                             f"(default {DEFAULT_LIMIT / 2**30:g})")
    args = parser.parse_args(argv)
    if not args.top.is_file():
        print(f"hs studio: the top file {args.top} does not exist", file=sys.stderr)
        return 2
    fault = None if args.kept is None else kept_fault(args.kept)
    limit = DEFAULT_LIMIT if args.memory_gb is None else memory_limit(args.memory_gb)
    if fault is not None or limit is None:
        print(f"hs studio: {fault or f'--memory-gb {args.memory_gb} is not a positive number'}",
              file=sys.stderr)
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
    server = uvicorn.Server(uvicorn.Config(app(args.top, kept=kept, memory_limit_bytes=limit),
                                           log_level="warning", ws_per_message_deflate=False))
    try:
        server.run(sockets=[listener])
    except KeyboardInterrupt:
        pass
    return 0


def memory_limit(text: str) -> int | None:
    """The bytes of a limit of `text` GB; None when `text` is not a positive finite number."""
    try:
        value = float(text)
    except ValueError:
        return None
    return int(value * 2**30) if math.isfinite(value) and value > 0 else None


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
