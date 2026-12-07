"""`python -m hydrosandbox_studio <craft.py> [--port N] [--no-open] [--kept FOLDER | --no-kept]
[--kept-default FOLDER] [--memory-gb N] [--load-limit-s N] [--alone-s N]`: serve one session
of a craft file.

With the port 0 and none of `--kept`, `--no-kept`, `--memory-gb`, `--load-limit-s` and
`--alone-s`, it first looks for a server of the craft file that runs (`registry.find`). When it
finds one, it prints one line
`hs studio: http://127.0.0.1:<port> (the server that runs already)`, opens that page in the
browser (not with `--no-open`) and ends with exit code 0.

The server binds `127.0.0.1` only. Port 0 (the default) is a free port. After the bind it
writes its entry into the run folder (`registry.write`; it removes it at its end), prints one
line `hs studio: http://127.0.0.1:<port>`, then it opens the page in the browser (not with
`--no-open`). With `--alone-s N` the server ends itself when no page and no editor was open
for N seconds (default: it never ends alone). `--kept` is the store folder of the kept results
(no default: with no `--kept` the worker has a store in memory); `--no-kept` says the store in
memory on purpose. `--kept-default` is the folder that `hs studio` gives as the default: the
server uses it only when it starts (it does not stop the reuse of a server that runs, and it is
not used with `--kept` or `--no-kept`). `--memory-gb` is the memory
limit of the worker process in GB of address space (default 8, at least `MEMORY_FLOOR_GB`).
`--load-limit-s` is the time limit of a load of the craft file (default 10 s). Ctrl-C stops it
with exit code 0; SIGTERM or SIGHUP stops it, and then it ends by the signal (a server that
starts with SIGHUP ignored, as `nohup` starts it, keeps it ignored). The graceful end has a
time limit of `GRACEFUL_S`. The entry of the
server goes also then, and when it fails; a server that is killed leaves its entry, and the
next look removes it. When the entry cannot be written, a server with `--alone-s` ends with
exit code 2 and one line (no editor could find it); another server runs with no entry. A path
that is not a file or not a craft file (`.py`), a `--kept` that is not a folder or cannot be
written, a limit or a time that is not a positive number, or a port that cannot be bound ends
it with exit code 2 and one line.
"""

from __future__ import annotations

import argparse
import math
import os
import signal
import socket
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from types import FrameType
from typing import Any

import uvicorn

from hydrosandbox_studio import registry
from hydrosandbox_studio.app import app
from hydrosandbox_studio.worker import DEFAULT_LIMIT, LOAD_LIMIT_S

HOST = "127.0.0.1"
"""The only address that the server binds: the page and its files are for this machine only."""
GRACEFUL_S = 5
"""The longest graceful end of uvicorn: then the links that are still open (a client that does
not read) are ended, so the end of the server has a time limit."""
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
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--kept", type=Path, default=None,
                       help="the store folder of the kept results (default: none, a store in "
                            "memory)")
    group.add_argument("--no-kept", action="store_true",
                       help="a store in memory on purpose (a server of its own)")
    parser.add_argument("--kept-default", type=Path, default=None,
                        help="the store folder when none of --kept and --no-kept is given and "
                             "this server starts; it does not stop the reuse of a server that "
                             "runs")
    parser.add_argument("--memory-gb", default=None, metavar="N",
                        help=f"the memory limit of the worker process, GB of address space "
                             f"(default {DEFAULT_LIMIT / 2**30:g}, at least "
                             f"{MEMORY_FLOOR_GB:g})")
    parser.add_argument("--load-limit-s", default=None, metavar="N",
                        help=f"the time limit of a load of the craft file in seconds "
                             f"(default {LOAD_LIMIT_S:g})")
    parser.add_argument("--alone-s", default=None, metavar="N",
                        help="end the server when no page and no editor was open for N "
                             "seconds (default: it never ends alone)")
    args = parser.parse_args(argv)
    chosen: Path | None = args.kept
    if chosen is None and not args.no_kept:
        chosen = args.kept_default
    # the folder of `--kept-default` is checked only when a server starts (below): a default
    # that cannot be written does not stop the reuse of a server that runs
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
    alone = None if args.alone_s is None else positive(args.alone_s)
    if fault is None and args.alone_s is not None and alone is None:
        fault = f"--alone-s {args.alone_s} is not a positive number"
    if fault is not None or limit is None or load is None:
        print(f"hs studio: {fault}", file=sys.stderr)
        return 2
    craft = args.craft.expanduser().resolve()
    own = (args.port != 0 or args.kept is not None or args.no_kept
           or args.memory_gb is not None
           or args.load_limit_s is not None or args.alone_s is not None)
    running = None if own else running_server(craft)
    if running is not None:
        url = f"http://{HOST}:{running.port}"
        print(f"hs studio: {url} (the server that runs already)", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        return 0
    fault = None if chosen is None or chosen is args.kept else kept_fault(chosen)
    if fault is not None:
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
    port = listener.getsockname()[1]
    server: uvicorn.Server | None = None
    terminated = hung_up = False

    def end() -> None:  # the end alone, and SIGHUP: the graceful end of uvicorn
        if server is not None:
            server.should_exit = True

    def hang_up(number: int, frame: FrameType | None) -> None:
        nonlocal hung_up
        hung_up = True
        end()

    # the handlers come before the entry: a signal cannot leave the entry behind
    before = signal.signal(signal.SIGTERM, _terminate)
    # a server that starts with SIGHUP ignored (nohup) keeps it ignored
    hang_up_ignored = signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
    before_hang_up = None if hang_up_ignored else signal.signal(signal.SIGHUP, hang_up)
    entry = None
    try:
        entry = written_entry(craft, port, alone is not None)
        if entry is None and alone is not None:
            listener.close()
            return 2
        url = f"http://{HOST}:{port}"
        print(f"hs studio: {url}", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        kept = None if chosen is None else chosen.resolve()
        where = ("in memory (--no-kept)" if args.no_kept else "in memory") if kept is None \
            else f"in {kept}"
        print(f"hs: kept results {where}", file=sys.stderr, flush=True)
        # No compression of the websocket: the link is local, and the compression of the
        # arrays took 0.8 s on the loop of the server for each open of the MiniPOC.
        server = uvicorn.Server(uvicorn.Config(
            app(craft, kept=kept, memory_limit_bytes=limit, load_limit_s=load,
                alone_s=alone, on_alone=end),
            log_level="warning", ws_per_message_deflate=False,
            timeout_graceful_shutdown=GRACEFUL_S))
        server.should_exit = hung_up  # a SIGHUP before now: start and end at once
        try:
            server.run(sockets=[listener])
        except KeyboardInterrupt:
            pass
    except Terminated:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # a second SIGTERM in the end
        terminated = True
    finally:
        if entry is not None:  # first: a signal after the handlers are back cannot keep it
            registry.remove(entry)
        if not hang_up_ignored:
            signal.signal(signal.SIGHUP, _handler(before_hang_up))
        signal.signal(signal.SIGTERM, _handler(before))
    # end by the signal, as a process with no handler of it
    if terminated:
        signal.raise_signal(signal.SIGTERM)
    elif hung_up:
        signal.raise_signal(signal.SIGHUP)
    return 0


class Terminated(Exception):
    """The server got SIGTERM. uvicorn ends the server first: after its end it gives the signal
    again to the handler of before (`_terminate`)."""


def _terminate(number: int, frame: FrameType | None) -> None:
    raise Terminated


def _handler(handler: Any) -> Any:
    """A handler that `signal.signal` gave, to put it back (None: the default)."""
    return signal.SIG_DFL if handler is None else handler


def running_server(craft: Path) -> registry.Entry | None:
    """The entry of a server of `craft` that runs, or None (also when the run folder cannot be
    read)."""
    try:
        return registry.find(craft)
    except OSError as error:
        print(f"hs studio: cannot look for a server that runs ({error}): this server starts",
              file=sys.stderr)
        return None


def written_entry(craft: Path, port: int, needed: bool) -> Path | None:
    """Write the entry of this server into the run folder; give its path. When the write fails,
    one line says so and it gives None. With `needed` (a server with `--alone-s`, as an editor
    starts it) the server then does not start: no one could find it. Else it runs with no
    entry: an editor does not find it."""
    try:
        return registry.write(craft, port)
    except OSError as error:
        then = ("with --alone-s an editor must find this server, so it does not start" if needed
                else "an editor does not find this server")
        print(f"hs studio: cannot write the entry of this server into the run folder ({error}): "
              f"{then}", file=sys.stderr)
        return None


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
