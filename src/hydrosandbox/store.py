"""Kept results: a small store under a key made from the inputs.

A result that costs seconds to make (a CAD file turned into triangles, a distance of a part to its
source, a drag table) is kept here. The key comes from `key_of`. A result is some arrays and a
record. It stays in memory. A kind in `on_disk` is also written to `<folder>/<kind>/<key>.npz`
and `<key>.json`. The caller gives the folder (`Store(folder)`); one store holds all the kinds (a
read of a reference file, a drag table of design 6.5). A relative folder is made absolute when
the store is made. This module does no physics.

A `put` writes the `.npz` first, then the `.json`. When the write of the `.json` fails after a
good write of the `.npz`, the `.npz` stays alone. A `.npz` with no `.json` is a miss: `get`
gives None and `records` does not list it. The next `put` of its key writes the two files.

The kinds of the solver (`NEW_KINDS`: a mesh, a trim, a linear model, the result of a case) have
three more rules:

- Each kept result of such a kind has an `Entry`: the name of the craft, a short label of its
  problem, the ids of its inputs (`made_by`, with the code id under `"code"`) and the time
  it was made. The time is in no key. On disk, the entry is in the JSON record under the
  reserved name `"entry"`; `Kept.record` does not hold it, `Kept.entry` gives it.
  `Store.records(kind)` lists the entries of a kind, from memory and from disk.
- The memory holds at most `MEMORY_KEYS` (16) keys of each such kind: the key used least
  recently goes out first. The bound is a count of keys, not of bytes. A result on disk stays
  on disk. The kinds of before keep all their keys in memory.
- `Store.hold(kind, key, value, ...)` keeps an object that is not arrays (a mesh) in memory only;
  `Store.held(kind, key)` gives it back.
- On disk, the arrays of such a kind are written compressed (`np.savez_compressed`): a kept
  MiniPOC trim is 162 kB in place of about 760 kB, and its read takes about 3 ms in place of
  2 ms.
  The arrays of a kind of before are written as before (`np.savez`), so no file of before
  changes. `get` reads the two forms.

A result made by code with no readable source (code id `NO_SOURCE` of
`hydrosandbox._version`) is never kept and never read: its code id does not name the code that
made it.

`SourceFile(path, sha256)` names a file that a reader read and the SHA-256 of its bytes (the CAD
session, the reader of a `.foil` file); `file_hash` makes the SHA-256.
"""

import copy
import hashlib
import json
import os
import re
import tempfile
import time
import zipfile
import zlib
from collections import OrderedDict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox._version import NO_SOURCE, code_id
from hydrosandbox.errors import HsError

ON_DISK = ("reference", "reference_distance", "drag_table", "section_ends", "cavitation_table",
           "solid_read", "solid_cut", "solid_blend", "trim", "linear_model", "case_result",
           "hull_tables", "hull_wave_tables", "hull_radiation_tables")
"""The kinds that a `Store` with a folder writes to disk when `on_disk` is not given: a read of a
reference file, a distance of a part to its references (`hydrosandbox.reference.measure`), a
drag table (design 6.5), the highest lift of a section (`hydrosandbox.solver.table_jobs`), a
cavitation table (`hydrosandbox.solver.cavitation_tables`), the read of a
STEP file of a solid part, a cut of a solid and the chosen
cuts of a solid blend (`hydrosandbox.cad.solid_file`, design 6.7), a trim, a linear model and the
result of a prescribed case (design 6.7), the station and the wave tables of a hull
(`hydrosandbox.hull.kept`). A mesh is not in it: it stays in memory (it takes a
fraction of a second to make)."""

NEW_KINDS = ("mesh", "trim", "linear_model", "case_result")
"""The kinds that keep an `Entry` and that have a bound of `MEMORY_KEYS` keys in memory."""

MEMORY_KEYS = 16
"""The largest count of keys of one kind of `NEW_KINDS` in the memory of a `Store`. The key used
least recently goes out first. The bound is a count of keys, not of bytes."""

_BLOCK = 1 << 20
_KIND = re.compile(r"[a-z_]+")
_KEY = re.compile(r"[0-9a-zA-Z_-]+")
_ENTRY = "entry"
"""The reserved name of the entry in the JSON record of a kind of `NEW_KINDS`."""
_MADE_AT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _now() -> str:
    """The time now, UTC, to the second: `YYYY-MM-DDTHH:MM:SSZ`. The tests replace it."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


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


@dataclass(frozen=True)
class Entry:
    """Who made a kept result of a kind of `NEW_KINDS` (`hs.status` reads it).

    - `kind`, `key`: where the result is in the store.
    - `craft`: the name of the craft.
    - `label`: a short text that names the problem (a trim case, a solve).
    - `made_by`: the ids of the inputs, name to text. It holds the code id under `"code"`.
      A read-only mapping.
    - `made_at`: the time when the store kept the result, UTC, to the second:
      `"YYYY-MM-DDTHH:MM:SSZ"`. It is in no key.

    The store makes an entry at each `Store.put` and `Store.hold` of such a kind. An entry can be
    hashed: the hash uses all fields but `made_by` (equal entries have one hash)."""

    kind: str
    key: str
    craft: str
    label: str
    made_by: Mapping[str, str] = field(hash=False)
    made_at: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))

    def document(self) -> dict[str, Any]:
        """The entry as it is in the JSON record (`"entry"`): craft, label, made_by and made_at.
        The kind and the key are the folder and the name of the file."""
        return {"craft": self.craft, "label": self.label, "made_by": dict(self.made_by),
                "made_at": self.made_at}


def _text_map(value: object) -> dict[str, str] | None:
    """`value` as a dict of text to text, or None when it is not one."""
    if not isinstance(value, Mapping):
        return None
    out: dict[str, str] = {}
    for name, text in value.items():
        if not isinstance(name, str) or not isinstance(text, str):
            return None
        out[name] = text
    return out


def _new_entry(kind: str, key: str, craft: str | None, label: str | None,
               made_by: Mapping[str, str] | None) -> Entry | None:
    """The entry of a `put` or a `hold` with the time now. None for a kind that is not in
    `NEW_KINDS`. Refuses an entry that is missing, given in part or not well formed, and an
    entry for a kind of before."""
    given = {"craft": craft, "label": label, "made_by": made_by}
    missing = [name for name, value in given.items() if value is None]
    data: dict[str, object] = {"kind": kind, "key": key}
    if kind not in NEW_KINDS:
        if len(missing) < 3:
            raise HsError(f"the kind {kind!r} keeps no entry: it is not in NEW_KINDS "
                          f"{NEW_KINDS}; give no craft, label or made_by", data=data)
        return None
    if missing:
        what = ("no entry" if len(missing) == 3
                else f"an entry with no {' and no '.join(missing)}")
        raise HsError(f"the kind {kind!r} keeps an entry, and got {what}; give craft "
                      "(the name of the craft), label (a short name of the problem) and made_by "
                      "(the ids of the inputs, with the code id under 'code')",
                      data={**data, "missing": missing})
    if not isinstance(craft, str) or not craft:
        raise HsError(f"the craft of an entry must be a text that is not empty; got {craft!r}",
                      data={**data, "field": "craft"})
    if not isinstance(label, str) or not label:
        raise HsError(f"the label of an entry must be a text that is not empty; got {label!r}",
                      data={**data, "field": "label"})
    plain = _text_map(made_by)
    if plain is None or "code" not in plain:
        raise HsError(f"the made_by of an entry must be a map of text to text with the code id "
                      f"under 'code' (hs.code_id()); got {made_by!r}",
                      data={**data, "field": "made_by"})
    return Entry(kind, key, craft, label, plain, _now())


def _entry_from(kind: str, key: str, document: object) -> Entry | None:
    """The entry of a JSON record read from disk, or None: no entry, an entry that is not well
    formed, or an entry made by code with no readable source."""
    if not isinstance(document, dict):
        return None
    craft, label, made_at = (document.get(name) for name in ("craft", "label", "made_at"))
    made_by = _text_map(document.get("made_by"))
    if (not isinstance(craft, str) or not craft or not isinstance(label, str) or not label
            or not isinstance(made_at, str) or _MADE_AT.fullmatch(made_at) is None
            or made_by is None or made_by.get("code") in (None, NO_SOURCE)):
        return None
    return Entry(kind, key, craft, label, made_by, made_at)


def _may_keep(entry: Entry) -> bool:
    """False when the result or the code that runs has the code id `NO_SOURCE`:
    such a result is never kept and never read."""
    return code_id() != NO_SOURCE and entry.made_by["code"] != NO_SOURCE


class Kept:
    """A kept result: read-only arrays, a record and, for a kind of `NEW_KINDS`, its entry
    (`entry`; None for a kind of before)."""

    def __init__(self, arrays: Mapping[str, NDArray[Any]], record: Mapping[str, Any],
                 entry: Entry | None = None) -> None:
        self.arrays: Mapping[str, NDArray[Any]] = MappingProxyType(dict(arrays))
        self.record: Mapping[str, Any] = record
        self.entry: Entry | None = entry


def _copy_of(kept: Kept) -> Kept:
    """A new `Kept` with the same arrays (read-only), a deep copy of the record and the entry."""
    return Kept(kept.arrays, copy.deepcopy(kept.record), kept.entry)


@dataclass(frozen=True)
class _Held:
    """An object in the memory of a store (`Store.hold`) and its entry."""

    value: object
    entry: Entry


def _frozen(arrays: Mapping[str, NDArray[Any]]) -> dict[str, NDArray[Any]]:
    out: dict[str, NDArray[Any]] = {}
    for name, array in arrays.items():
        copy = np.array(array, copy=True)
        copy.setflags(write=False)
        out[name] = copy
    return out


def _write(path: Path, write: Any) -> None:
    """Write through a temporary file in the same folder, then rename it.

    The rename replaces the file in one step: a reader opens the old file or the new file, never
    a part of one. When two processes write one file at one time, the last rename wins, and the
    `.npz` of one and the `.json` of the other can stay. A key names the inputs of a result, so
    the two writers made the same result: equal arrays for a trim, a linear model and a kind of
    before. A mesh is never written: it is held in memory only. The result of a case holds a
    measured time (`step_time_s`): its two `.npz` files differ in that array. The entry in the
    `.json` gives the `made_at` of its writer."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            write(out)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _check_new(kind: str, call: str) -> None:
    """Refuse a kind that is not in `NEW_KINDS` for a call that only those kinds have."""
    if kind not in NEW_KINDS:
        raise HsError(f"Store.{call} takes a kind of NEW_KINDS {NEW_KINDS}; got {kind!r}",
                      data={"kind": kind})


class Store:
    """Kept results by kind and key. With no folder, all stay in memory (a kind of `NEW_KINDS`:
    the last `MEMORY_KEYS` keys)."""

    def __init__(self, folder: Path | None = None, on_disk: Collection[str] | None = None) -> None:
        # Absolute here: a path that the store gives out (a jobs file, a command) names the same
        # folder from each working folder.
        self._folder = None if folder is None else Path(folder).expanduser().absolute()
        self._on_disk = frozenset(ON_DISK if on_disk is None else on_disk)
        self._memory: dict[tuple[str, str], Kept] = {}  # the record in it is plain JSON data
        # One ordered map for each kind of NEW_KINDS: the key used most recently is last.
        self._recent: dict[str, OrderedDict[str, Kept | _Held]] = {
            kind: OrderedDict() for kind in NEW_KINDS}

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

    def _remember(self, kind: str, key: str, item: Kept | _Held) -> None:
        """Put `item` last in the memory of a kind of `NEW_KINDS`; the first key goes out when
        there are more than `MEMORY_KEYS`."""
        recent = self._recent[kind]
        recent[key] = item
        recent.move_to_end(key)
        while len(recent) > MEMORY_KEYS:
            recent.popitem(last=False)

    def get(self, kind: str, key: str) -> Kept | None:
        """The kept result, or `None`. A broken or missing file on disk gives `None`. A result read
        from disk stays in memory, so the files are read one time. The record is a new copy at each
        call: a change of it does not change the kept result.

        A kind of `NEW_KINDS`: `Kept.entry` gives its entry, and `Kept.record` does not hold it.
        A `get` makes the key the most recent of its kind in memory. A file with no entry, or an
        entry made by code with no readable source, gives `None`; so does each key when the code
        that runs has no readable source. A key kept with `hold` gives `None`."""
        _check_name(kind, key)
        new = kind in NEW_KINDS
        if new:
            if code_id() == NO_SOURCE:
                return None
            item = self._recent[kind].get(key)
            if isinstance(item, Kept):
                self._recent[kind].move_to_end(key)
                return _copy_of(item)
        else:
            kept = self._memory.get((kind, key))
            if kept is not None:
                return _copy_of(kept)
        paths = self._paths(kind, key)
        if paths is None:
            return None
        try:
            with np.load(paths[0], allow_pickle=False) as data:
                arrays = _frozen({name: data[name] for name in data.files})
            record = json.loads(paths[1].read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile, zlib.error):
            # a cut, missing or wrong file counts as not kept (zlib.error: damaged compressed
            # data of a kind of NEW_KINDS)
            return None
        if not isinstance(record, dict):
            return None
        if not new:
            kept = Kept(arrays, record)
            self._memory[(kind, key)] = kept
            return _copy_of(kept)
        entry = _entry_from(kind, key, record.pop(_ENTRY, None))
        if entry is None:
            return None
        kept = Kept(arrays, record, entry)
        self._remember(kind, key, kept)
        return _copy_of(kept)

    def put(self, kind: str, key: str, arrays: Mapping[str, NDArray[Any]],
            record: Mapping[str, Any], *, craft: str | None = None, label: str | None = None,
            made_by: Mapping[str, str] | None = None) -> Kept:
        """Keep a copy of the arrays and the record; write them if the kind is on disk. The
        arrays of a kind of `NEW_KINDS` are written compressed; those of a kind of before are not.

        A record is JSON data: a tuple comes back as a list and a key of a map as text. A record
        that is not JSON, or an array of dtype object, raises `HsError` and nothing is written.
        A folder that the store cannot write (a full disk, no right to write) raises `HsError`
        with the folder: the result is not kept, and the caller does not get it.

        A kind of `NEW_KINDS` needs its entry: `craft` (the name of the craft), `label` (a short
        name of the problem) and `made_by` (the ids of the inputs, text to text, with the code id
        under `"code"`); the store adds the time (`Entry.made_at`). Its record must not hold the
        name `"entry"`. A put of a key that is kept already replaces the result and its entry. A
        result whose `made_by["code"]` is `NO_SOURCE`, or a put by code with no readable
        source, is not kept: the call gives the result and keeps nothing. A kind of
        before takes no entry: its files are as before."""
        _check_name(kind, key)
        _check_arrays(kind, key, arrays)
        entry = _new_entry(kind, key, craft, label, made_by)
        try:
            plain = json.loads(json.dumps(record))
        except (TypeError, ValueError) as error:
            raise HsError(f"the record is not JSON data: {error}",
                          data={"kind": kind, "key": key}) from error
        if entry is not None and not isinstance(plain, dict):
            raise HsError(f"the record of a kind of NEW_KINDS must be a map of text to JSON data; "
                          f"got {type(record).__name__}", data={"kind": kind, "key": key})
        if entry is not None and _ENTRY in plain:
            raise HsError(f"the record of a kind of NEW_KINDS must not hold the name "
                          f"{_ENTRY!r}: the store keeps the entry there; give the entry as craft, "
                          "label and made_by", data={"kind": kind, "key": key})
        kept = Kept(_frozen(arrays), plain, entry)
        if entry is not None and not _may_keep(entry):
            return _copy_of(kept)
        paths = self._paths(kind, key)
        if paths is not None:
            written = plain if entry is None else {**plain, _ENTRY: entry.document()}
            save = np.savez if entry is None else np.savez_compressed
            try:
                paths[0].parent.mkdir(parents=True, exist_ok=True)
                _write(paths[0], lambda out: save(out, **dict[str, Any](kept.arrays)))
                _write(paths[1], lambda out: out.write(
                    json.dumps(written, sort_keys=True).encode("utf-8")))
            except OSError as error:
                raise HsError(
                    f"the store cannot write to the folder {paths[0].parent}: {error}. The "
                    f"result of the kind {kind!r} was made, but it is NOT kept, and the call "
                    "stops. Make space on the disk, give this process the right to write to "
                    "the folder, or give a store with another folder (hs.Store(folder)); then "
                    "run again", data={"kind": kind, "key": key,
                                       "folder": str(paths[0].parent)}) from error
        if entry is None:
            self._memory[(kind, key)] = kept
        else:
            self._remember(kind, key, kept)
        return _copy_of(kept)

    def hold(self, kind: str, key: str, value: object, *, craft: str, label: str,
             made_by: Mapping[str, str]) -> None:
        """Keep `value`, an object that is not arrays (a mesh), in memory only, with its entry
        (as `put`). The kind must be in `NEW_KINDS` and not in `on_disk` (with the default
        `on_disk`: `"mesh"` only): a `get` of a kind on disk reads the file and replaces the held
        object. The memory of the kind holds the last `MEMORY_KEYS` keys of `put` and `hold`
        together. The store does not copy `value`: the caller must not change it. A value made by
        code with no readable source is not kept."""
        _check_name(kind, key)
        _check_new(kind, "hold")
        if kind in self._on_disk:
            may = tuple(k for k in NEW_KINDS if k not in self._on_disk)
            raise HsError(f"Store.hold takes a kind that the store does not keep on disk; "
                          f"{kind!r} is a kind of its on_disk (a get of it reads the file and "
                          f"replaces the held object); the kinds that this store can hold: {may}",
                          data={"kind": kind, "key": key, "may_hold": list(may)})
        entry = _new_entry(kind, key, craft, label, made_by)
        if entry is not None and _may_keep(entry):
            self._remember(kind, key, _Held(value, entry))

    def held(self, kind: str, key: str) -> object | None:
        """The object of `hold` (the same object), or None. A `held` makes the key the most
        recent of its kind. A key kept with `put` gives None. With code that has no readable
        source, None."""
        _check_name(kind, key)
        _check_new(kind, "held")
        if code_id() == NO_SOURCE:
            return None
        item = self._recent[kind].get(key)
        if not isinstance(item, _Held):
            return None
        self._recent[kind].move_to_end(key)
        return item.value

    def records(self, kind: str) -> tuple[Entry, ...]:
        """The entries of the results of a kind of `NEW_KINDS`: those in memory (of `put` and
        `hold`) and, for a kind on disk, those of the files `<folder>/<kind>/<key>.json`. Each
        key is there one time; for a key in memory, the entry in memory. Newest first by
        `made_at`; two entries with one `made_at` in the order of their keys (text order). Two
        stores on one folder with no key of the kind in memory give the same list. When a key is
        in memory, its entry of memory wins: after two stores put one key, each gives its own
        `made_at` for it.

        This call reads only the JSON records. It skips a `.json` with no `.npz` beside it, a file
        whose name is not a key (a temporary `*.tmp` file of a write does not end in `.json`), a
        broken JSON, a JSON with no entry and an entry made by code with no readable source. It
        gives no count of the files that it skips. It does not open the `.npz`: an entry whose
        `.npz` is broken is listed, and `get` gives None for it (the result is then made again).
        It does not change the memory. With code that has no readable source it gives `()`."""
        if not isinstance(kind, str) or _KIND.fullmatch(kind) is None:
            raise HsError(f"a kind may hold only the letters a to z and _; got {kind!r}",
                          data={"kind": kind})
        _check_new(kind, "records")
        if code_id() == NO_SOURCE:
            return ()
        found = {key: item.entry for key, item in self._recent[kind].items()
                 if item.entry is not None}
        if self._folder is not None and kind in self._on_disk:
            for path in sorted((self._folder / kind).glob("*.json")):
                key = path.name.removesuffix(".json")
                if key in found or _KEY.fullmatch(key) is None:
                    continue
                if not path.with_name(f"{key}.npz").is_file():
                    continue
                try:
                    record = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(record, dict):
                    entry = _entry_from(kind, key, record.get(_ENTRY))
                    if entry is not None:
                        found[key] = entry
        ordered = sorted(found.values(), key=lambda entry: entry.key)
        ordered.sort(key=lambda entry: entry.made_at, reverse=True)
        return tuple(ordered)
