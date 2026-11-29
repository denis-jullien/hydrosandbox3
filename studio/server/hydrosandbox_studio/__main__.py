"""`python -m hydrosandbox_studio <top.yaml> [--port N] [--no-open] [--kept FOLDER]`: serve one
session.

The server binds `127.0.0.1` only. Port 0 (the default) is a free port. After the bind it
prints one line `hs studio: http://127.0.0.1:<port>`, then it opens the page in the browser
(not with `--no-open`). `--kept` is the folder of the kept results (default `build/<stem>/kept/`
beside the top file). Ctrl-C stops it with exit code 0. A top file that does not exist ends
it with exit code 2 and one line that names the file.
"""

from __future__ import annotations

import argparse
import socket
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from hydrosandbox_studio.app import app

HOST = "127.0.0.1"
"""The only address that the server binds (P14)."""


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
    args = parser.parse_args(argv)
    if not args.top.is_file():
        print(f"hs studio: the top file {args.top} does not exist", file=sys.stderr)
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
    server = uvicorn.Server(uvicorn.Config(app(args.top, kept=kept), log_level="warning"))
    try:
        server.run(sockets=[listener])
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
