"""The update tool of the baseline file `typed_crafts.json` (stage 2 of the craft in Python,
Task 1). The file changes only through `apply`, which `record.py` calls with `--add` or
`--update PREFIX ...`.

A key is the path of a value below its craft name, for example `describe/parts/3/name`. A prefix
matches whole path segments: `describe/parts` matches `describe/parts` and
`describe/parts/3/name`, not `describe/parts_of`. A segment `*` matches exactly one segment:
`describe/*/id` matches `describe/parts/id`, not `describe/id` and not `describe/parts/3/id`.
Only the crafts of the run are compared; a craft of the file that the run did not record does
not change.

The update mode refuses a prefix that can match a key of a frozen family (`FROZEN`): no task
of the plan writes them again. The one exception is `mesh/gate/source_position` and the keys
below it (`FROZEN_EXCEPTIONS`): a saved project that is not saved again changes it.

- Add mode (`prefixes` None): the new keys are written. An old key that differs or is gone is a
  fault.
- Update mode (`prefixes` given): a key below a prefix is written again (changed or new) or
  deleted (gone). A key outside the prefixes that differs, is new or is gone is a fault.

With a fault, `apply` gives the list and writes nothing. The tool never deletes a key outside
the prefixes. A run can skip some keys (`skipped`, the slow keys of `--no-flight`): those
keys are not compared and do not change. A new key goes in front of the old keys of its craft: the lines of the old keys do
not change (with `indent=1` a key after the last old key adds a comma to its line). A new craft
goes in front of the old crafts. A key that is written again keeps its place.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

type Record = Mapping[str, Mapping[str, object]]


FROZEN = ("sim", "mesh", "captive", "shape", "layout", "loft_default", "points", "plan",
          "strip", "appendages", "tables", "bends")
"""The key families (the first segment of a key) that no `--update` writes again. The free
families are `ids`, `describe` and `import`. No key starts with `strip` today."""

FROZEN_EXCEPTIONS = ("mesh/gate/source_position",)
"""Prefixes in a frozen family that `--update` can write again: the gate `source_position`
changes when a task changes a part document and does not save a project again."""


def _segments(path: str) -> list[str]:
    return path.rstrip("/").split("/")


def under(key: str, prefixes: Sequence[str]) -> bool:
    """True when `key` is below one of `prefixes`, on whole path segments; a segment `*` of a
    prefix matches exactly one segment of `key`."""
    parts = key.split("/")
    for prefix in prefixes:
        stem = _segments(prefix)
        if len(parts) >= len(stem) and all(
                s == "*" or s == p for s, p in zip(stem, parts, strict=False)):
            return True
    return False


def _overlaps(a: list[str], b: list[str]) -> bool:
    """True when a key can be below both of the segment lists `a` and `b`."""
    return all(x == y or "*" in (x, y) for x, y in zip(a, b, strict=False))


def frozen(prefix: str) -> bool:
    """True when `prefix` can match a key of a frozen family (`FROZEN`) and is not at or below
    one of `FROZEN_EXCEPTIONS` with literal segments."""
    stem = _segments(prefix)
    for allowed in FROZEN_EXCEPTIONS:
        head = _segments(allowed)
        if len(stem) >= len(head) and stem[:len(head)] == head:
            return False
    return any(_overlaps(stem, [family]) for family in FROZEN)


def _same(a: object, b: object) -> bool:
    """The type is part of the value: in Python `True == 1`."""
    return (type(a), a) == (type(b), b)


@dataclass
class Merge:
    """The result of `merge`: the new record, the faults (`"<kind>: <craft>: <key>"`) and the
    keys that change, by kind (`changed`, `new`, `gone`) as `(craft, key)`."""

    record: dict[str, dict[str, object]]
    faults: list[str] = field(default_factory=list[str])
    changed: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    new: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    gone: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])


def merge(old: Record, found: Record, prefixes: Sequence[str] | None,
          skipped: Sequence[str] = ()) -> Merge:
    """The record `old` with the values of `found` (module docstring). An old key below a
    prefix of `skipped` was not recorded by the run: it is not compared and does not change. A
    key of `found` below a prefix of `skipped` is an error (`ValueError`): the old value would
    win with no fault."""
    for name, values in found.items():
        hidden = [key for key in values if under(key, skipped)]
        if hidden:
            raise ValueError(f"update: the run recorded {len(hidden)} keys of {name} below the "
                             f"skipped prefixes, for example {hidden[0]}")
    record = {name: dict(values) for name, values in old.items()}
    out = Merge(record)
    for name, values in found.items():
        whole = old.get(name, {})
        before = {key: value for key, value in whole.items() if not under(key, skipped)}

        def allowed(key: str) -> bool:
            return prefixes is not None and under(key, prefixes)

        changed = [key for key in before if key in values and not _same(before[key], values[key])]
        new = [key for key in values if key not in before]
        gone = [key for key in before if key not in values]
        for kind, keys in (("value changed", changed), ("key new", new), ("key gone", gone)):
            for key in keys:
                if kind == "key new" and prefixes is None:
                    continue
                if not allowed(key):
                    out.faults.append(f"{kind}: {name}: {key}")
        out.changed += [(name, key) for key in changed]
        out.new += [(name, key) for key in new]
        out.gone += [(name, key) for key in gone]
        written = [key for key in new if prefixes is None or allowed(key)]
        kept = {key: (values[key] if key in changed and allowed(key) else whole[key])
                for key in whole if not (key in gone and allowed(key))}
        record[name] = {**{key: values[key] for key in written}, **kept}
    # A new craft goes in front of the old crafts, for the same reason as a new key.
    new_crafts = [name for name in found if name not in old]
    out.record = {name: record[name] for name in [*new_crafts, *old]}
    return out


def _counts(result: Merge, prefixes: Sequence[str] | None) -> list[str]:
    """One line for each prefix (and one for the keys outside the prefixes) with the counts of
    the changed, the new and the gone keys."""
    rows = list(prefixes) if prefixes is not None else []
    lines: list[str] = []

    def count(test: Callable[[str], bool]) -> str:
        n = [sum(1 for _, key in keys if test(key))
             for keys in (result.changed, result.new, result.gone)]
        return f"changed {n[0]}, new {n[1]}, gone {n[2]}"

    for prefix in rows:
        lines.append(f"  {prefix}: " + count(lambda key, p=prefix: under(key, [p])))
    label = "outside the prefixes" if prefixes is not None else "all keys"
    lines.append(f"  {label}: " + count(lambda key: prefixes is None or not under(key, prefixes)))
    return lines


def apply(path: Path, found: Record, *, prefixes: Sequence[str] | None,
          dry_run: bool = False, skipped: Sequence[str] = ()) -> int:
    """Merge `found` into the file `path` (add mode with `prefixes` None, else update mode;
    `skipped` as in `merge`), print the counts and the faults, and write the file when there is
    no fault and `dry_run` is False. Give 0, or 1 when there is a fault or when a prefix can
    match a key of a frozen family (`frozen`; nothing is read or written)."""
    refused = [prefix for prefix in prefixes or () if frozen(prefix)]
    if refused:
        print(f"{path.name}: the prefixes {', '.join(refused)} can match a key of a frozen "
              f"family ({', '.join(FROZEN)}; allowed: {', '.join(FROZEN_EXCEPTIONS)}); "
              "nothing written")
        return 1
    old = json.loads(path.read_text())
    result = merge(old, found, prefixes, skipped)
    mode = "add" if prefixes is None else f"update {' '.join(prefixes)}"
    print(f"{path.name}, {mode}, crafts {', '.join(found)}:")
    for line in _counts(result, prefixes):
        print(line)
    if result.faults:
        print(f"{len(result.faults)} faults; nothing written:")
        for fault in result.faults:
            print(f"  {fault}")
        return 1
    if dry_run:
        print("dry run: nothing written")
        return 0
    path.write_text(json.dumps(result.record, indent=1) + "\n")
    print(f"written: {path}")
    return 0
