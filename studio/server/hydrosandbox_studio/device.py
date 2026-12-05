"""The short child process that reads the platform text of the engine warp.

`hs.status` compares the platform of each kept result that holds one with the platform of now.
For the engine `"warp"` that text comes from Warp and the CUDA device. The server and the worker
must hold no GPU memory, so they never import Warp. The server starts this child one time in
its life (`read`): the child calls `platform_of("warp")`, prints one JSON line and ends. It runs
no code of a craft file.

The line of the child is `{"platform": text}`, or `{"no_device": message}` when this machine
has no CUDA device (the message of `NoDevice`). The child prints nothing else on its stdout: a
print of Warp or of the driver goes to stderr. `read` gives that object, or `{"failed":
message}` when the child passes its time limit, ends with an exit code that is not 0, or prints
anything but one line of one of the two forms.

The top level of this module imports no module of the core: the server imports it.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
from typing import Any

import anyio

LIMIT_S = 30.0
"""The longest time of the child."""
KEYS = ("platform", "no_device")
"""The keys of the line of the child."""
COMMAND = [sys.executable, "-P", "-m", "hydrosandbox_studio.device"]
"""The command of the child. `-P`: the current folder (it can be the folder of a craft file) is
not put on `sys.path`, so no module of that folder runs in the child."""
FAILED = ("the platform of the GPU could not be read: {why}; the kept results are not listed; "
          "start the server again to read it again")
TIME_FAILED = FAILED.format(why="the read took more than {limit:g} s")


def main() -> int:
    """Print the platform text of the engine warp as one JSON line (module docstring)."""
    from hydrosandbox.errors import NoDevice
    from hydrosandbox.sim import engines

    sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)  # a print of a native library goes to stderr
    try:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                found = {"platform": engines.platform_of("warp")}
            except NoDevice as error:
                found = {"no_device": error.message}
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)
    print(json.dumps(found), flush=True)
    return 0


def answer_of(text: str) -> dict[str, str] | None:
    """The object of the line `text` of the child, or None when it is not one of the two forms
    (one key of `KEYS` with a text)."""
    try:
        found: Any = json.loads(text)
    except ValueError:
        return None
    if (not isinstance(found, dict) or len(found) != 1 or next(iter(found)) not in KEYS
            or not isinstance(next(iter(found.values())), str)):
        return None
    return found


async def read(limit_s: float = LIMIT_S) -> dict[str, str]:
    """Run the child and give its object (module docstring). A child that passes `limit_s` is
    killed."""
    done: subprocess.CompletedProcess[bytes] | None = None
    with anyio.move_on_after(limit_s):  # a cancel kills the child
        done = await anyio.run_process(COMMAND, check=False)
    if done is None:
        return {"failed": TIME_FAILED.format(limit=limit_s)}
    out = done.stdout.decode(errors="replace").strip()
    if done.returncode != 0:
        lines = done.stderr.decode(errors="replace").strip().splitlines()
        why = f"the read ended with the exit code {done.returncode}"
        return {"failed": FAILED.format(why=why + (f" ({lines[-1]})" if lines else ""))}
    lines = out.splitlines()
    found = answer_of(lines[0]) if len(lines) == 1 else None  # one line, nothing else
    if found is None:
        shown = out if out else "nothing"
        return {"failed": FAILED.format(why=f"the read gave {shown!r}, not a platform")}
    return found


if __name__ == "__main__":
    sys.exit(main())
