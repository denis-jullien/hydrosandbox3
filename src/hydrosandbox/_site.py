"""The declaration site of an object: the line of user code that made it.

Error messages use the site to point at the declaration.
"""

from __future__ import annotations

import sys

_PACKAGE = __name__.partition(".")[0]


def caller_site() -> str:
    """`path:line` of the first frame outside the hydrosandbox package.

    A dataclass's generated `__init__` runs in the module of its class, so it counts as inside
    the package. The result is `"<unknown>"` if all frames are inside the package.
    """
    frame = sys._getframe(1)
    while frame is not None:
        module = frame.f_globals.get("__name__", "")
        if module != _PACKAGE and not module.startswith(f"{_PACKAGE}."):
            return f"{frame.f_code.co_filename}:{frame.f_lineno}"
        frame = frame.f_back
    return "<unknown>"


def caller_file() -> str | None:
    """The path of the Python file of the first frame outside the hydrosandbox package (the frame
    of `caller_site`), or None when that frame has no file (an interactive line, `<stdin>`,
    `<string>`) or when all frames are inside the package."""
    frame = sys._getframe(1)
    while frame is not None:
        module = frame.f_globals.get("__name__", "")
        if module != _PACKAGE and not module.startswith(f"{_PACKAGE}."):
            name = frame.f_code.co_filename
            return None if name.startswith("<") else name
        frame = frame.f_back
    return None
