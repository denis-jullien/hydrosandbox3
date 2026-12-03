"""The declaration site of an object: the line of user code that made it.

Error messages use the site to point at the declaration. The folder of the calling file is
the folder against which a relative path of an outside file is read (`absolute_path`).
"""

from __future__ import annotations

import sys
from pathlib import Path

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


def caller_folder() -> str | None:
    """The folder of the Python file of `caller_file` (an absolute path), or None when there is
    no such file."""
    file = caller_file()
    return None if file is None else str(Path(file).resolve().parent)


def absolute_path(path: str, folder: str | None) -> str:
    """`path` as an absolute path. A relative path is from `folder`, else (None) from the
    current folder. This is the one rule of the package for the path of an outside file that a
    craft file gives (`hs.FoilFile`, `hs.Reference`): the folder is `caller_folder()`, the
    folder of the craft file."""
    given = Path(path).expanduser()
    if not given.is_absolute() and folder is not None:
        given = Path(folder) / given
    return str(given.resolve())


def files_from_hint(path: str, located: str) -> str:
    """The end of the refusal of an outside file of a craft that has no file at `located` (the
    path `path` of the craft, read from a folder). For a relative path: the folder that it was
    read from, and the rule of `hs.Project.load` (`files_from`). For an absolute path: empty.

    A path that starts with `..` (`"../shared/wing.step"`) names the folder that the `..` reach
    and the count of levels: `located` is resolved, so the names of the folders below it are not
    known."""
    given = Path(path).expanduser()
    if given.is_absolute():
        return ""
    parts, found = given.parts, Path(located).parts
    up = next((k for k, part in enumerate(parts) if part != ".."), len(parts))
    rest = parts[up:]
    if rest and ".." not in rest and len(found) > len(rest) and found[-len(rest):] == rest:
        base = str(Path(*found[:-len(rest)]))
        folder = base if up == 0 else f"a folder {up} level(s) below {base}"
    else:
        folder = "a folder"
    return (f"; the relative path {path!r} of the craft was read from {folder}. A saved project "
            "reads the relative paths of its craft from the parent of the project folder (the "
            "default of hs.Project.load); give the folder of the craft file: "
            "hs.Project.load(folder, files_from=...)")
