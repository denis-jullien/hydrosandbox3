"""The params file of a craft file: named sets of parameter values (design 7.4; stage 4, Task 6;
ruling Y12 of the stage 4 plan).

The file is `<stem>.params.json` beside the craft file `<stem>.py` (`SUFFIX`). Its form:

    {
      "use": "ballast",
      "sets": {
        "ballast": {"mass_kg": 70.0},
        "light": {"incidence_deg": 2.5, "mass_kg": 60.0}
      }
    }

- `"sets"`: each set is a load case: a name and the values of some parameters of the craft file
  (`p.number`). A parameter that a set does not name takes its written value.
- `"use"`: the name of the set in use, or null (the values written in the craft file).

`hs.ParamSets(sets, use=None)` is the file in memory: frozen, with each value a float.
`hs.read_params(craft_path)` reads the file (None when there is no file). `hs.write_params(
craft_path, sets)` writes it through a temporary file and a rename, with the sets and the names
in text order, an indent of 2 and a final newline, so that the file is easy to read and to diff.

The checks (`InvalidDefinition`; each message names the source: the file, `hs.ParamSets` or the
`params=` of `hs.load`):

- the file is JSON (a key given two times is refused) and is an object with the two keys `use`
  and `sets` and no other key;
- `sets` is an object of objects; a set name is a non-empty text; a parameter name is a text of
  the rule of `p.number` (not empty, no `.`);
- each value is a finite real number: not a bool, not a text, not NaN or an infinity;
- `use` is null or the name of a set (the message lists the sets).

The whole file is checked when it is read, also the sets that are not in use. Which names a craft
file asks is known only when it runs: `hs.load` checks the set that it uses against the asks.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, cast

from hydrosandbox._checks import is_real
from hydrosandbox.errors import InvalidDefinition

__all__ = ["SUFFIX", "ParamSets", "params_path", "read_params", "write_params"]

SUFFIX = ".params.json"
"""The end of the name of a params file: `<stem>.params.json` beside the craft file `<stem>.py`."""

_KEYS = ("use", "sets")
"""The keys of the object of a params file, in the order of the written file."""


@dataclass(frozen=True, eq=True)
class ParamSets:
    """Named sets of parameter values and the name of the set in use (None: the values written
    in the craft file). Frozen: `sets` is a read-only mapping of read-only mappings, with the
    set names and the parameter names in text order and each value a float. Two `ParamSets`
    are equal when their sets and their `use` are equal (module docstring for the checks)."""

    sets: Mapping[str, Mapping[str, float]]
    use: str | None = None

    def __post_init__(self) -> None:
        sets, use = checked_sets(self.sets, self.use, "hs.ParamSets")
        object.__setattr__(self, "sets", sets)
        object.__setattr__(self, "use", use)

    def __hash__(self) -> int:
        return hash((self.use, tuple((name, tuple(values.items()))
                                     for name, values in self.sets.items())))

    def document(self) -> dict[str, Any]:
        """The plain JSON form of the file: `{"use": ..., "sets": {...}}`, in text order."""
        return {"use": self.use,
                "sets": {name: dict(values) for name, values in self.sets.items()}}


def checked_values(values: object, where: str, label: str) -> dict[str, float]:
    """`values` (a mapping of parameter names to numbers) as a dict of floats, in text order of
    the names. Refuse a mapping that is not a mapping, a name that is not a text of the rule of
    `p.number`, and a value that is not a finite real number (a bool too). `where` names the
    source in the message (a file, `hs.ParamSets`, `params= of hs.load`); `label` names the
    mapping (`set 'ballast'`, `params`)."""
    if not isinstance(values, Mapping):
        raise _refused(where, f"{label} is a {type(values).__name__}, give a mapping of parameter "
                       "names to numbers", field=label)
    pairs = cast(Mapping[object, object], values)
    for name in pairs:
        if not isinstance(name, str) or not name or "." in name:
            raise _refused(where, f"{label}: the parameter name {name!r} is not a non-empty text "
                           "with no '.'", field=label, name=repr(name))
    out: dict[str, float] = {}
    for name in sorted(cast(Mapping[str, object], pairs)):
        value = pairs[name]
        if not is_real(value):
            raise _refused(where, f"{label}: {name}={value!r} is a {type(value).__name__}, give "
                           "a finite real number", field=label, name=name)
        try:
            number = float(cast(float, value))
        except OverflowError:  # an int too large for a float
            number = math.inf
        if not math.isfinite(number):
            raise _refused(where, f"{label}: {name}={value!r} is not a finite number",
                           field=label, name=name)
        out[name] = number
    return out


def checked_sets(sets: object, use: object, where: str
                 ) -> tuple[Mapping[str, Mapping[str, float]], str | None]:
    """`sets` and `use` checked (module docstring), as read-only mappings in text order."""
    if not isinstance(sets, Mapping):
        raise _refused(where, f"sets is a {type(sets).__name__}, give a mapping of set names to "
                       "mappings of parameter values", field="sets")
    given = cast(Mapping[object, object], sets)
    for name in given:
        if not isinstance(name, str) or not name:
            raise _refused(where, f"the set name {name!r} is not a non-empty text", field="sets",
                           name=repr(name))
    made = {name: MappingProxyType(checked_values(given[name], where, f"set {name!r}"))
            for name in sorted(cast(Mapping[str, object], given))}
    if use is not None and (not isinstance(use, str) or use not in made):
        raise _refused(where, f"use={use!r} is not a set; {_sets_text(made)}; give one of them "
                       "or null", field="use", use=repr(use), sets=list(made))
    return MappingProxyType(made), use


def params_path(craft_path: str | os.PathLike[str]) -> Path:
    """The params file of the craft file `craft_path`: `<stem>.params.json` in its folder, with
    the path resolved as `hs.load` resolves it. Refuse the path of a params file."""
    file = Path(os.fspath(craft_path)).expanduser().resolve()
    if file.name.endswith(SUFFIX):
        raise InvalidDefinition(f"{file} is a params file; give the path of its craft file",
                                data={"file": str(file)})
    return file.with_name(f"{file.stem}{SUFFIX}")


def read_params(craft_path: str | os.PathLike[str]) -> ParamSets | None:
    """The params file of the craft file `craft_path` (`params_path`), checked as a whole
    (module docstring); None when there is no file."""
    path = params_path(craft_path)
    if not path.exists():
        return None
    where = f"params file {path}"
    try:
        found = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_twice)
    except _TwiceError as error:
        raise _refused(where, f"the key {error.key!r} is given two times in one object",
                       key=error.key) from None
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise _refused(where, f"it is not JSON: {error}") from error
    if not isinstance(found, dict):
        raise _refused(where, f"it is a JSON {type(found).__name__}, give an object with the "
                       "keys \"use\" and \"sets\"")
    record = cast(dict[str, object], found)
    unknown = sorted(set(record) - set(_KEYS))
    missing = [key for key in _KEYS if key not in record]
    if unknown or missing:
        raise _refused(where, f"its keys are {sorted(record)}; give the keys \"use\" and \"sets\" "
                       "and no other", unknown=unknown, missing=missing)
    sets, use = checked_sets(record["sets"], record["use"], where)
    return ParamSets(sets, use)


def write_params(craft_path: str | os.PathLike[str], sets: ParamSets) -> Path:
    """Write `sets` to the params file of the craft file `craft_path` (`params_path`) and give
    its path. The text: `{"use": ..., "sets": ...}` with the sets and the names in text order,
    an indent of 2 and a final newline. It goes to a temporary file in the same folder, then a
    rename replaces the file in one step: a reader opens the old file or the new file, never a
    part of one."""
    if not isinstance(sets, ParamSets):
        raise InvalidDefinition(f"write_params: sets is a {type(sets).__name__}, give an "
                                "hs.ParamSets", data={"owner": "write_params"})
    path = params_path(craft_path)
    checked_sets(sets.sets, sets.use, f"params file {path}")  # the writer checks what it writes
    text = json.dumps(sets.document(), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return path


class _TwiceError(ValueError):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def _no_twice(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """The object of `pairs`; refuse a key given two times (the JSON reader keeps the last)."""
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise _TwiceError(key)
        out[key] = value
    return out


def _sets_text(names: Mapping[str, object]) -> str:
    return ("the sets are " + ", ".join(repr(name) for name in names)) if names else \
        "there are no sets"


def _refused(where: str, problem: str, **data: object) -> InvalidDefinition:
    return InvalidDefinition(f"{where}: {problem}", data={"where": where, **data})
