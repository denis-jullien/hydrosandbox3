"""The version of hydrosandbox and the code id. A module of its own, so that a module of the
package can read them.

- `__version__`: the version of the package, set by hand.
- `code_id()`: the identity of the source code (design 6.6). Each `made_by` holds it: the mesh,
  each trim (and the linear models and states made from it) and each result of a case. A kept
  result whose maker changes seldom (a cut of a solid, a reference read, a distance, a drag
  table) keeps the version by hand of its maker in its key, not the code id.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

__version__ = "0.1.0"


def code_id() -> str:
    """16 hex digits of the SHA-256 of the source files of the package: the relative path and
    the bytes of each `.py` file of the package folder, in the order of the relative paths. It
    is made one time for a process, when the package is imported: so it is the id of the code
    that runs, also when a source file changes later in a long process."""
    return _CODE_ID


def _code_id_of(folder: Path) -> str:
    """The code id of the `.py` files below `folder` (`code_id`). A file in `__pycache__` is not
    read."""
    files = sorted(
        (path.relative_to(folder).as_posix(), path)
        for path in folder.rglob("*.py")
        if "__pycache__" not in path.relative_to(folder).parts
    )
    digest = hashlib.sha256()
    for name, path in files:
        data = path.read_bytes()
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()[:16]


_CODE_ID = _code_id_of(Path(__file__).resolve().parent)
"""The code id of the package, made at import (`code_id`)."""
