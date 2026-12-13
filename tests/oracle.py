"""The store of the reference results of the default tests (design 19.30).

The fp64 reference solver is the oracle of the GPU engine. A march of the reference costs
seconds; the default suite (`pixi run test`) keeps the results of these marches in files, so
that a run with no change of the reference does not march it again.

- `stored(function)`: the function computes its value one time; later sessions read the value
  from the store. One session keeps the value in memory (as `functools.cache`), for each
  thread count of OpenBLAS.
- A value is read only when its key is the key of the file. The key is made from `stamp()`
  (the bytes of each file that the reference result can depend on, `key_files`), the bytes of
  the source file of the function, and the arguments. A change of one of these files makes
  each value again, with no command to give.
- The stamp and the hash of a source file are made when this module and the module of the
  function are imported, and made again before a value is written: a file that changes while
  a session runs gives no file in the store (the value of that session is from code that is
  no longer on the disk).
- One file for each function and set of arguments: a new value replaces the old one. A file
  of a function or of arguments that no test uses any more stays until
  `pytest --cache-clear`.
- Modes (`use`, `pytest --oracle`): `"stored"` as above; `"live"`: no file is read or
  written, each session computes its values (the reference tier, `pixi run test-reference`);
  `"check"`: each value is computed. A value with a file of its key is compared with the file,
  field by field and bit by bit (`pixi run test-oracle`); a difference is an error: the key
  did not see a change. A value with no file of its key is written, not compared. So a check
  of a cold store checks nothing: read the count "checked" in the line `reference results` at
  the end of the output. For `pixi run test-oracle-runs` it must say 13 checked.

A stored function must read only the files of `KEY_PATHS` and its own source file. A helper
in another file must be added to `KEY_PATHS`.
A second way, for a helper file that many tests import (a place in `KEY_PATHS` would make each
stored result cold at each edit of it): the stored function takes a digest of that file as an
argument.

The files are in the cache directory of pytest (`.pytest_cache/d/hs-oracle`, not in git;
`pytest --cache-clear` removes them). They are written by this module only and read with
`pickle`: do not put a file from another source there.

Parallel workers (pytest-xdist): each worker is a process with its own memory. A worker that
does not find a value takes the lock of its key (a file in `<store>-locks`, `fcntl.flock`),
reads the file again, and computes the value only if it is still not there. So two workers do
not compute one value two times, and a worker never reads a file that another one writes (the
write is `os.replace` of a whole file).

The bits of the reference can change with the thread count of OpenBLAS, the BLAS of NumPy
(`blas_threads`, `set_blas_threads`). The key holds that count.
"""

from __future__ import annotations

import contextlib
import ctypes
import dataclasses
import fcntl
import functools
import hashlib
import inspect
import os
import pickle
import platform
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Literal

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
"""The root of the repository (this file is `tests/oracle.py`)."""

KEY_PATHS = ("src/hydrosandbox", "tests/data/crafts", "tests/built_crafts.py",
             "tests/helpers.py", "tests/oracle.py", "tests/data/tables",
             "tests/data/wave_table_coarse.npz", "tests/wave_fixture.py",
             "tests/solver/device/cases.py", "tests/solver/device/runs.py", "pixi.lock")
"""The files and the directories (each file below them) of the stamp: the package, the frozen
typed crafts of the tests (the MiniPOC and the kitefoil of `tests/data/crafts`, ruling W1 of
stage 3) and their loader (`tests/built_crafts.py`), the coarse wave table of the tests and the
module that makes it the default (plan ruling P3 of stage 5), the helpers that make the craft
and the runs, and the versions of the environment. No stored function reads `vessels/` (the craft
`"minipoc"` and `"kitefoil"` of `tests/solver/device/cases.py` are the frozen copies)."""

NOT_KEY = ("src/hydrosandbox/solver/device",)
"""Directories that no reference result depends on: the GPU engine."""

Mode = Literal["stored", "live", "check"]

_OPENBLAS = ctypes.CDLL("libopenblas.so.0")
"""The OpenBLAS of NumPy (conda-forge `libopenblas`, pthreads build), loaded by the import of
NumPy above: `CDLL` gives the library that is already in the process."""


def blas_threads() -> int:
    """The thread count of OpenBLAS in this process."""
    return int(_OPENBLAS.openblas_get_num_threads())


def set_blas_threads(count: int) -> None:
    """Sets the thread count of OpenBLAS in this process. A count that OpenBLAS does not take
    is an error: the bits of the tests must not change with no message."""
    _OPENBLAS.openblas_set_num_threads(count)
    if blas_threads() != count:
        raise RuntimeError(f"OpenBLAS did not take {count} threads: it has {blas_threads()}")


_directory: Path | None = None
"""The directory of the store; None: no store (each session computes)."""
_check = False
"""Mode "check": each value is computed; a value with a file is compared with it, a value with
no file is written."""

counts = {"read": 0, "computed": 0, "checked": 0, "not written": 0}
"""The values of the session: read from a file, computed, compared with a file (mode
"check"), and computed but not written because a key file changed in the session."""


class Mismatch(AssertionError):
    """Mode "check": a computed value is not the value of the file with the same key."""


def use(directory: Path | None, mode: Mode = "stored") -> None:
    """Sets the directory of the store and the mode. With no directory or with the mode
    `"live"`, no file is read or written."""
    global _directory, _check
    _directory = None if mode == "live" else directory
    _check = mode == "check" and directory is not None


def directory() -> Path | None:
    """The directory of the store; None: no store."""
    return _directory


def key_files(root: Path, paths: Sequence[str] = KEY_PATHS,
              skipped: Sequence[str] = NOT_KEY) -> Iterator[Path]:
    """The files of the stamp below `root`, in a fixed order: each file of `paths` and each
    file below a directory of `paths`, but those below a directory of `skipped`. A path that
    is not there is an error (a file that moved must not leave the key with no message)."""
    left_out = tuple(root / name for name in skipped)
    for name in paths:
        path = root / name
        if path.is_file():
            yield path
            continue
        if not path.is_dir():
            raise FileNotFoundError(f"the key path {name!r} of tests/oracle.py is not in {root}")
        for found in sorted(path.rglob("*")):
            if not found.is_file() or "__pycache__" in found.parts:
                continue
            if any(found.is_relative_to(directory) for directory in left_out):
                continue
            yield found


def stamp_of(root: Path, paths: Sequence[str] = KEY_PATHS,
             skipped: Sequence[str] = NOT_KEY) -> str:
    """The hash of the names and the bytes of `key_files`, with the versions of Python and
    NumPy."""
    digest = hashlib.sha256()
    digest.update(f"{platform.python_version()} {np.__version__}".encode())
    for path in key_files(root, paths, skipped):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


_START = stamp_of(ROOT)
"""The stamp at the import of this module: before the session imports the package."""


def stamp() -> str:
    """The stamp of the repository at the start of the session."""
    return _START


def stamp_now() -> str:
    """The stamp of the repository now."""
    return stamp_of(ROOT)


def _file_hash(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _plain(args: tuple[object, ...]) -> str:
    for value in args:
        if value is not None and not isinstance(value, (str, int, float, bool)):
            raise TypeError(f"the store takes plain arguments (text, number, None); "
                            f"got {type(value).__name__}")
    return repr(args)


def difference(a: object, b: object, where: str = "value") -> str | None:
    """None when `a` and `b` have the same types, shapes and bits; if not, the place of the
    first difference. Arrays compare by dtype, shape, and bytes (a not-a-number is equal to
    the same not-a-number); the fields of a data class, the attributes of an object, the items
    of a mapping (with their order) and of a sequence are compared one by one."""
    if type(a) is not type(b):
        return f"{where}: {type(a).__name__} and {type(b).__name__}"
    if isinstance(a, np.ndarray):
        assert isinstance(b, np.ndarray)
        if a.dtype != b.dtype or a.shape != b.shape:
            return f"{where}: {a.dtype}{a.shape} and {b.dtype}{b.shape}"
        if a.dtype == object:
            return difference(a.tolist(), b.tolist(), where)
        same = np.ascontiguousarray(a).tobytes() == np.ascontiguousarray(b).tobytes()
        return None if same else f"{where}: the values of the arrays"
    if isinstance(a, float):
        assert isinstance(b, float)
        same = np.float64(a).tobytes() == np.float64(b).tobytes()
        return None if same else f"{where}: {a!r} and {b!r}"
    if isinstance(a, Mapping):
        assert isinstance(b, Mapping)
        if list(a) != list(b):
            return f"{where}: the keys"
        for key in a:
            found = difference(a[key], b[key], f"{where}[{key!r}]")
            if found is not None:
                return found
        return None
    if isinstance(a, (tuple, list)):
        assert isinstance(b, (tuple, list))
        if len(a) != len(b):
            return f"{where}: {len(a)} and {len(b)} items"
        for index, (left, right) in enumerate(zip(a, b, strict=True)):
            found = difference(left, right, f"{where}[{index}]")
            if found is not None:
                return found
        return None
    if dataclasses.is_dataclass(a) and not isinstance(a, type):
        names: Sequence[str] = [field.name for field in dataclasses.fields(a)]
    elif hasattr(a, "__dict__") and not isinstance(a, type) and not callable(a):
        names = sorted(set(vars(a)) | set(vars(b)))
    else:
        return None if a == b else f"{where}: {a!r} and {b!r}"
    for name in names:
        missing = object()
        left, right = getattr(a, name, missing), getattr(b, name, missing)
        if left is missing or right is missing:
            return f"{where}.{name}: not in the two values"
        found = difference(left, right, f"{where}.{name}")
        if found is not None:
            return found
    return None


_NOT_LOADED = (OSError, EOFError, pickle.UnpicklingError, AttributeError, ImportError, TypeError,
               ValueError, IndexError)
"""What `_read` takes as "no value": no file, a file that is not text and value, a value of a
class that is gone."""


def _read(path: Path, key: str) -> tuple[bool, object]:
    """`(True, value)` when `path` holds a value with `key` and the bytes that were written;
    `(False, None)` when there is no file, another key, or bytes that changed."""
    try:
        with path.open("rb") as handle:
            said = handle.readline().decode("ascii", "replace").split()
            if len(said) != 2 or said[0] != key:
                return False, None
            payload = handle.read()
        if hashlib.sha256(payload).hexdigest() != said[1]:
            return False, None
        return True, pickle.loads(payload)
    except _NOT_LOADED:
        return False, None


def _write(path: Path, key: str, value: object) -> None:
    """Writes a line with the key and the hash of the value bytes, then the value, to `path`
    through a temporary file of the same directory (a session that stops in the middle leaves
    no cut file under the name)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".part")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(f"{key} {hashlib.sha256(payload).hexdigest()}\n".encode("ascii"))
            out.write(payload)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def _lock(path: Path) -> Iterator[None]:
    """The lock of the file `path` of the store for the processes of this machine: a file of
    the same name in the folder `<store>-locks` beside the store (not in the store: the store
    holds only values). `flock` is released when the file is closed, also on an error."""
    folder = path.parent.with_name(f"{path.parent.name}-locks")
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{path.stem}.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def stored[**P, T](function: Callable[P, T]) -> Callable[P, T]:
    """`function` with its value kept in the store (module docstring). Positional arguments
    only, each a text, a number or None."""
    source = inspect.getsourcefile(function)
    assert source is not None
    source_hash = _file_hash(source)  # at the import of the module of the function
    name = f"{function.__module__}.{function.__qualname__}".replace("<", "").replace(">", "")

    @functools.cache
    def at_threads(threads: int, *args: object) -> T:
        folder = _directory
        if folder is None:
            counts["computed"] += 1
            return function(*args)  # pyright: ignore[reportCallIssue]
        said = _plain(args)
        key = hashlib.sha256(f"{stamp()} {source_hash} {name}{said} "
                             f"blas {threads}".encode()).hexdigest()
        path = folder / f"{name}-{hashlib.sha256(said.encode()).hexdigest()[:12]}.pkl"
        found, kept = _read(path, key)
        if found and not _check:
            counts["read"] += 1
            return kept  # pyright: ignore[reportReturnType]
        with _lock(path):
            if not _check:
                # Another worker can have written the value while this one waited for the lock.
                found, kept = _read(path, key)
                if found:
                    counts["read"] += 1
                    return kept  # pyright: ignore[reportReturnType]
            value = function(*args)  # pyright: ignore[reportCallIssue]
            counts["computed"] += 1
            if found:
                counts["checked"] += 1
                place = difference(kept, value, f"{name}{said}")
                if place is not None:
                    raise Mismatch(f"the stored reference result is not the computed one at "
                                   f"{place} (file {path.name}): a file outside the key of "
                                   f"tests/oracle.py changed; add it to KEY_PATHS and run "
                                   f"`pytest --cache-clear`")
                return value
            if stamp_now() != stamp() or _file_hash(source) != source_hash:
                counts["not written"] += 1  # the value is from code no longer on the disk
                return value
            _write(path, key, value)
        return value

    def value_of(*args: object) -> T:
        # The memory of the session is for each thread count too: a value of 1 thread is not
        # given to a caller at 24 threads.
        return at_threads(blas_threads(), *args)

    return functools.wraps(function)(value_of)  # pyright: ignore[reportReturnType]
