"""Kept results: a small store under a key made from the inputs.

A result that costs seconds to make (a CAD file turned into triangles, a distance of a part to its
source) is kept here. The key comes from `key_of`. A result is some arrays and a record. It stays
in memory. A kind in `on_disk` is also written to `<folder>/<kind>/<key>.npz` and `<key>.json`.
This module does no physics.
"""

import hashlib
import json
import os
import tempfile
import zipfile
from collections.abc import Collection, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

ON_DISK = ("reference", "gomboc_distance", "step_cut")
"""The kinds that a `Store` with a folder writes to disk when `on_disk` is not given."""

_BLOCK = 1 << 20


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
        flat = np.ascontiguousarray(part)
        return {"array": [str(flat.dtype), list(flat.shape),
                          hashlib.sha256(flat.tobytes()).hexdigest()]}
    if isinstance(part, Mapping):
        return {"map": {str(k): _canonical(v) for k, v in part.items()}}
    if isinstance(part, (list, tuple)):
        return {"list": [_canonical(v) for v in part]}
    raise TypeError(f"key_of: a part of type {type(part).__name__} has no canonical form")


def key_of(*parts: object) -> str:
    """16 hex digits that name the parts. Equal parts give the same key on each run.

    A part is a document (dict, list, str, number), `bytes`, a `Path` (its text) or a numpy
    array (its dtype, shape and bytes). The order of the keys of a dict does not count.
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
        self._folder = folder
        self._on_disk = frozenset(ON_DISK if on_disk is None else on_disk)
        self._memory: dict[tuple[str, str], Kept] = {}

    def _paths(self, kind: str, key: str) -> tuple[Path, Path] | None:
        if self._folder is None or kind not in self._on_disk:
            return None
        base = self._folder / kind
        return base / f"{key}.npz", base / f"{key}.json"

    def get(self, kind: str, key: str) -> Kept | None:
        """The kept result, or `None`. A broken or missing file on disk gives `None`."""
        kept = self._memory.get((kind, key))
        if kept is not None:
            return kept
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
        return kept

    def put(self, kind: str, key: str, arrays: Mapping[str, NDArray[Any]],
            record: Mapping[str, Any]) -> Kept:
        """Keep a copy of the arrays and the record; write them if the kind is on disk."""
        kept = Kept(_frozen(arrays), dict(record))
        paths = self._paths(kind, key)
        if paths is not None:
            paths[0].parent.mkdir(parents=True, exist_ok=True)
            _write(paths[0], lambda out: np.savez(out, **dict[str, Any](kept.arrays)))
            _write(paths[1], lambda out: out.write(
                json.dumps(kept.record, sort_keys=True).encode("utf-8")))
        self._memory[(kind, key)] = kept
        return kept
