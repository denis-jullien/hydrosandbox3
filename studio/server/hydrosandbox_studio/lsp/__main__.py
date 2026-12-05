"""`python -m hydrosandbox_studio.lsp [--kept FOLDER] [--editor COMMAND] [--alone-s N]`: the
language server of a craft file, on its standard streams (`hs lsp` of the core starts it).

The protocol goes to a copy of the file descriptor 1, and the descriptor 1 goes to stderr: a
library or a command that writes to the standard output cannot write into the protocol. Each log
line goes to stderr. The main thread reads the editor and gives each message to the server; the
thread of each link reads its studio server. A message that is not a JSON object is dropped
with one log line. At the end of the stream, at a head with no `Content-Length` (the frames
cannot be found) or at `exit` each link closes. The exit code is 0 after `shutdown`, else 1. An option that is not valid ends it with
the exit code 2 and one line.

`--kept` is the store folder of the kept results of a studio server that the language server
starts. `--editor` is a command that shows a line in the editor (it gets `FILE:LINE:COLUMN`, as
`zed -e`); with no `--editor` the editor is asked by `window/showDocument`. `--alone-s` is the
time after which a studio server that the language server started ends when no page and no
editor is open (default 10 s).
"""

from __future__ import annotations

import argparse
import math
import os
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from hydrosandbox_studio.lsp import wire
from hydrosandbox_studio.lsp.link import ALONE_S, Link
from hydrosandbox_studio.lsp.server import Server


def main(argv: Sequence[str] | None = None) -> int:
    """Run the language server with `argv` (default: `sys.argv[1:]`). Give the exit code."""
    parser = argparse.ArgumentParser(prog="hs lsp",
                                     description="The language server of a craft file.")
    parser.add_argument("--kept", default=None, metavar="FOLDER",
                        help="the store folder of the kept results of a studio server that "
                             "this server starts")
    parser.add_argument("--editor", default=None, metavar="COMMAND",
                        help="the command that shows a line in the editor; it gets "
                             "FILE:LINE:COLUMN (for example 'zed -e')")
    parser.add_argument("--alone-s", default=None, metavar="N",
                        help=f"end a studio server that this server started when no page and "
                             f"no editor was open for N seconds (default {ALONE_S:g})")
    args = parser.parse_args(argv)
    alone = ALONE_S if args.alone_s is None else _positive(args.alone_s)
    if alone is None:
        print(f"hs lsp: --alone-s {args.alone_s} is not a positive number", file=sys.stderr)
        return 2
    editor = None if args.editor is None else shlex.split(args.editor)
    if editor == []:
        print("hs lsp: --editor is empty: give a command, for example 'zed -e'", file=sys.stderr)
        return 2
    kept = None if args.kept is None else Path(args.kept).expanduser().resolve()

    out = os.fdopen(os.dup(1), "wb", buffering=0)  # the protocol
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    source = sys.stdin.buffer

    def write(message: dict[str, Any]) -> None:
        wire.write_message(out, message)

    def attach(file: Path) -> Link:
        made: list[Link] = []  # the link, when its constructor returned

        def lost() -> None:
            server.lost(file, made[0] if made else None)

        made.append(Link(file, lambda message: server.studio(file, message), lost, kept=kept,
                         alone_s=alone))
        return made[0]

    server = Server(write, attach, editor=editor)
    shut_down = False
    try:
        while True:
            try:
                message = wire.read_message(source)
            except wire.BadBody as error:  # one bad message: the next one is read
                print(f"hs lsp: a message of the editor is dropped: {error}", file=sys.stderr)
                continue
            except ValueError as error:
                print(f"hs lsp: the stream of the editor is broken: {error}", file=sys.stderr)
                break
            if message is None:
                break
            if message.get("method") == "shutdown":
                shut_down = True
            if not server.handle(message):
                break
    except OSError as error:  # the editor closed its end of a pipe
        print(f"hs lsp: the link to the editor is lost: {error}", file=sys.stderr)
    finally:
        server.handle({"jsonrpc": "2.0", "method": "exit"})  # each link closes
    return 0 if shut_down else 1


def _positive(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


if __name__ == "__main__":
    sys.exit(main())
