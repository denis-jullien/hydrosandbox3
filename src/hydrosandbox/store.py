"""Kept results: a small store under a key made from the inputs.

A result that costs seconds to make (a CAD file turned into triangles, a distance of a part to its
source, a drag table) is kept here. The key comes from `key_of`. A result is some arrays and a
record. It stays in memory. A kind in `on_disk` is also written to `<folder>/<kind>/<key>.npz`
and `<key>.json`. The caller gives the folder (`Store(folder)`); one store holds all the kinds (a
read of a reference file, a drag table of design 6.5). A relative folder is made absolute when
the store is made. This module does no physics.

`SourceFile(path, sha256)` names a file that a reader read and the SHA-256 of its bytes (the CAD
session, the reader of a `.foil` file); `file_hash` makes the SHA-256.
"""

import copy
import hashlib
import json
import os
import re
import tempfile
import zipfile
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.errors import HsError

ON_DISK = ("reference", "drag_table", "solid_read", "solid_cut", "solid_blend")
"""The kinds that a `Store` with a folder writes to disk when `on_disk` is not given: a read of a
reference file, a drag table (design 6.5), and the read of a STEP file of a solid part, a cut of a
solid and the chosen cuts of a solid blend (`hydrosandbox.cad.solid_file`, design 6.7)."""

_BLOCK = 1 << 20
_KIND = re.compile(r"[a-z_]+")
_KEY = re.compile(r"[0-9a-zA-Z_-]+")


def _check_name(kind: str, key: str) -> None:
    """A kind holds `a-z` and `_`. A key holds digits, letters, `_` and `-`. So a name is never
    a path out of the folder."""
    if not isinstance(kind, str) or _KIND.fullmatch(kind) is None:
        raise HsError(f"a kind may hold only the letters a to z and _; got {kind!r}",
                      data={"kind": kind, "key": key})
    if not isinstance(key, str) or _KEY.fullmatch(key) is None:
        raise HsError(f"a key may hold only digits, letters, _ and -; got {key!r}",
                      data={"kind": kind, "key": key})


def _check_arrays(kind: str, key: str, arrays: Mapping[str, NDArray[Any]]) -> None:
    for name, array in arrays.items():
        if np.asarray(array).dtype.hasobject:
            raise HsError(f"the array {name!r} has dtype object; a kept array must be numeric",
                          data={"kind": kind, "key": key, "array": name})


def _canonical(part: object) -> Any:
    """A JSON-able form of a part. Each type has its own tag, so that `1` and `1.0` differ."""
    if part is None or isinstance(part, bool):
        return part
    if isinstance(part, (int, np.integer)):
        return {"int": int(part)}
    if isinstance(part, (float, np.floating)):
        return {"float": repr(float(part))}
    if isinstance(part, str):
        return part
    if isinstance(part, Path):
        return {"path": str(part)}
    if isinstance(part, (bytes, bytearray)):
        return {"bytes": hashlib.sha256(bytes(part)).hexdigest()}
    if isinstance(part, np.ndarray):
        if part.dtype.hasobject:
            raise HsError("key_of: an array of dtype object has no canonical form",
                          data={"dtype": str(part.dtype)})
        flat = np.ascontiguousarray(part)
        return {"array": [str(flat.dtype), list(flat.shape),
                          hashlib.sha256(flat.tobytes()).hexdigest()]}
    if isinstance(part, Mapping):
        for k in part:
            if not isinstance(k, str):
                raise HsError(f"key_of: a key of a map must be text; got {k!r}",
                              data={"key": repr(k)})
        return {"map": {str(k): _canonical(v) for k, v in part.items()}}
    if isinstance(part, (list, tuple)):
        return {"list": [_canonical(v) for v in part]}
    raise TypeError(f"key_of: a part of type {type(part).__name__} has no canonical form")


def key_of(*parts: object) -> str:
    """16 hex digits that name the parts. Equal parts give the same key on each run.

    A part is a document (dict, list, str, number), `bytes`, a `Path` (its text) or a numpy
    array (its dtype, shape and bytes). The order of the keys of a dict does not count. A key of a
    dict must be text. A tuple and a list with equal items give the same key. An array of dtype
    object is refused.
    """
    text = json.dumps([_canonical(p) for p in parts], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def file_hash(path: Path) -> str:
    """The SHA-256 of the bytes of a file, as 64 hex digits."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(_BLOCK):
            digest.update(block)
    return digest.hexdigest()


_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class SourceFile:
    """A file that a reader read: its path as the reader was given it, and the SHA-256 of its
    bytes (64 lowercase hex digits). (In `hydrosandbox.mesh.import_report` before stage 3, Task 9,
    which deleted the import report.)"""

    path: str
    sha256: str
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        owner, site = "source file", self.declared_at
        if not isinstance(self.path, str) or not self.path:
            raise refused(owner, f"path={self.path!r} must be a text that is not empty", site,
                          field="path")
        if not isinstance(self.sha256, str) or not _SHA256.fullmatch(self.sha256):
            raise refused(owner, f"sha256={self.sha256!r} must be 64 lowercase hex digits", site,
                          field="sha256")


class Kept:
    """A kept result: read-only arrays and a record."""

    def __init__(self, arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any]) -> None:
        self.arrays: Mapping[str, NDArray[Any]] = MappingProxyType(dict(arrays))
        self.record: Mapping[str, Any] = record


def _frozen(arrays: Mapping[str, NDArray[Any]]) -> dict[str, NDArray[Any]]:
    out: dict[str, NDArray[Any]] = {}
    for name, array in arrays.items():
        copy = np.array(array, copy=True)
        copy.setflags(write=False)
        out[name] = copy
    return out


def _write(path: Path, write: Any) -> None:
    """Write through a temporary file in the same folder, then rename it."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            write(out)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


class Store:
    """Kept results by kind and key. With no folder, all stay in memory."""

    def __init__(self, folder: Path | None = None, on_disk: Collection[str] | None = None) -> None:
        # Absolute here: a path that the store gives out (a jobs file, a command) names the same
        # folder from each working folder.
        self._folder = None if folder is None else Path(folder).expanduser().absolute()
        self._on_disk = frozenset(ON_DISK if on_disk is None else on_disk)
        self._memory: dict[tuple[str, str], Kept] = {}  # the record in it is plain JSON data

    @property
    def folder(self) -> Path | None:
        """The folder of the store, absolute; None for a store in memory only."""
        return self._folder

    @property
    def on_disk(self) -> frozenset[str]:
        """The kinds that the store writes to its folder and reads from it (`ON_DISK` by
        default). A kind that is not in it stays in memory."""
        return self._on_disk

    def _paths(self, kind: str, key: str) -> tuple[Path, Path] | None:
        _check_name(kind, key)
        if self._folder is None or kind not in self._on_disk:
            return None
        base = self._folder / kind
        return base / f"{key}.npz", base / f"{key}.json"

    def get(self, kind: str, key: str) -> Kept | None:
        """The kept result, or `None`. A broken or missing file on disk gives `None`. A result read
        from disk stays in memory, so the files are read one time. The record is a new copy at each
        call: a change of it does not change the kept result."""
        _check_name(kind, key)
        kept = self._memory.get((kind, key))
        if kept is not None:
            return Kept(kept.arrays, copy.deepcopy(kept.record))
        paths = self._paths(kind, key)
        if paths is None:
            return None
        try:
            with np.load(paths[0], allow_pickle=False) as data:
                arrays = _frozen({name: data[name] for name in data.files})
            record = json.loads(paths[1].read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
            # a cut, missing or wrong file counts as not kept
            return None
        if not isinstance(record, dict):
            return None
        kept = Kept(arrays, record)
        self._memory[(kind, key)] = kept
        return Kept(kept.arrays, copy.deepcopy(kept.record))

    def put(self, kind: str, key: str, arrays: Mapping[str, NDArray[Any]],
            record: Mapping[str, Any]) -> Kept:
        """Keep a copy of the arrays and the record; write them if the kind is on disk.

        A record is JSON data: a tuple comes back as a list and a key of a map as text. A record
        that is not JSON, or an array of dtype object, raises `HsError` and nothing is written.
        """
        _check_name(kind, key)
        _check_arrays(kind, key, arrays)
        try:
            plain = json.loads(json.dumps(record))
        except (TypeError, ValueError) as error:
            raise HsError(f"the record is not JSON data: {error}",
                          data={"kind": kind, "key": key}) from error
        kept = Kept(_frozen(arrays), plain)
        paths = self._paths(kind, key)
        if paths is not None:
            paths[0].parent.mkdir(parents=True, exist_ok=True)
            _write(paths[0], lambda out: np.savez(out, **dict[str, Any](kept.arrays)))
            _write(paths[1], lambda out: out.write(
                json.dumps(kept.record, sort_keys=True).encode("utf-8")))
        self._memory[(kind, key)] = kept
        return Kept(kept.arrays, copy.deepcopy(kept.record))
