"""The update tool of the baseline file `typed_crafts.json` (stage 2 of the craft in Python,
Task 1). The file changes only through `apply`, which `record.py` calls with `--add` or
`--update PREFIX ...`, `--remove` or `--change`.

A key is the path of a value below its craft name, for example `describe/parts/3/name`. A prefix
matches whole path segments: `describe/parts` matches `describe/parts` and
`describe/parts/3/name`, not `describe/parts_of`. A segment `*` matches exactly one segment:
`describe/*/id` matches `describe/parts/id`, not `describe/id` and not `describe/parts/3/id`.
Only the crafts of the run are compared; a craft of the file that the run did not record does
not change.

The update mode refuses a prefix that can match a key of a frozen family (`FROZEN`): no task
of the plan writes them again. (The one exception of before, the gate `source_position`, went
with the import report in stage 3, Task 9.)

- Add mode (`prefixes` None): the new keys are written. An old key that differs or is gone is a
  fault. The add mode writes no record; a section `- kind: add` in `rulings.md`, written by hand,
  records the new keys (`Ruled`).
- Update mode (`prefixes` given): a key below a prefix is written again (changed or new) or
  deleted (gone). A key outside the prefixes that differs, is new or is gone is a fault.
- Remove mode (`remove=(craft, prefixes)` with a `ruling` text; alone or with the update
  mode): the keys of the one named craft below these prefixes are deleted. Frozen families are
  allowed here only. Each of these prefixes must match a key of the craft in the file, the run
  must record the craft, and the run must not give a key below them (a kept, changed or new key
  there is a fault). No value changes. Any other key of any craft of the run that differs, is
  new or is gone (outside the update prefixes) is a fault. With no fault the tool appends a
  record to `rulings.md` (next to the file): the date, the craft, the prefixes, the count of
  keys removed and the ruling text. A remove with no ruling text is refused.
- Change mode (`change=prefixes` with a `ruling` text; alone, with `prefixes=[]`): the new
  values of the keys below these prefixes are written, for each craft of the run. Frozen families
  are allowed here only (the ruled change of a frozen key, route a of the step time design). A
  key below a prefix that is new or gone is a fault: a change keeps the names. A key outside the
  prefixes that differs, is new or is gone is a fault. The mode refuses a run with no changed key
  below the prefixes. With no fault the tool appends a record to `rulings.md` with the line
  `- kind: change`: the date, the crafts that changed, the prefixes, the count of keys changed
  and the ruling text, and one line `- digest <craft>: <hex>` for each craft that changed: the
  digest of the craft below the prefixes after the change (`digest`). A change with no ruling
  text is refused. A change cannot be used with the update mode or the remove mode. The digest
  closes the change: `test_frozen_keys.lost_keys` excuses a changed frozen value only while the
  keys of its craft below the prefixes of the latest change that covers it have that digest. So
  a later edit of one of these keys by hand, or a later `--add`, `--remove` or change with
  other prefixes below them, makes the older digest fail; that run needs a new change section.
- Remove mode for a craft that the list of crafts no longer has (`known` does not name it: its
  source is deleted, stage 3, Task 9): no run can record it, so its keys below the prefixes are
  deleted with no compare (the prefix `*` takes each key). A craft with no key left goes from
  the file. The other rules of the remove mode hold.

With a fault, `apply` gives the list and writes nothing. The tool never deletes a key outside
the prefixes. A run can skip some keys (`skipped`, the slow keys of `--no-flight`): those
keys are not compared and do not change. A new key goes in front of the old keys of its craft: the lines of the old keys do
not change (with `indent=1` a key after the last old key adds a comma to its line). A new craft
goes in front of the old crafts. A key that is written again keeps its place.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

type Record = Mapping[str, Mapping[str, object]]


FROZEN = ("sim", "mesh", "captive", "shape", "layout", "loft_default", "points", "plan",
          "strip", "appendages", "tables", "bends")
"""The key families (the first segment of a key) that no `--update` writes again. The free
families are `ids` and `describe` (and `import` before stage 3, Task 9). No key starts with
`strip` today."""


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
    """True when `prefix` can match a key of a frozen family (`FROZEN`)."""
    stem = _segments(prefix)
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
          skipped: Sequence[str] = (), remove: tuple[str, Sequence[str]] | None = None,
          change: Sequence[str] | None = None) -> Merge:
    """The record `old` with the values of `found` (module docstring). An old key below a
    prefix of `skipped` was not recorded by the run: it is not compared and does not change. A
    key of `found` below a prefix of `skipped` is an error (`ValueError`): the old value would
    win with no fault. `remove` is `(craft, prefixes)` of the remove mode: a gone key of that
    craft below these prefixes is deleted. `change` is the prefix list of the change mode: a
    changed value below it is written, a new or gone key below it is a fault."""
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

        def changeable(key: str) -> bool:
            return change is not None and under(key, change)

        def removed(key: str, craft: str = name) -> bool:
            return remove is not None and craft == remove[0] and under(key, remove[1])

        changed = [key for key in before if key in values and not _same(before[key], values[key])]
        new = [key for key in values if key not in before]
        gone = [key for key in before if key not in values]
        for kind, keys in (("value changed", changed), ("key new", new), ("key gone", gone)):
            for key in keys:
                if kind == "key new" and prefixes is None and not removed(key):
                    continue
                if kind == "key gone" and removed(key):
                    continue
                if changeable(key):
                    if kind != "value changed":
                        out.faults.append(f"{kind} (a change keeps the names): {name}: {key}")
                    continue
                if not allowed(key) or removed(key):
                    out.faults.append(f"{kind}: {name}: {key}")
        kept_removed = [key for key in before if removed(key) and key in values]
        out.faults += [f"key kept (the run still gives it): {name}: {key}"
                       for key in kept_removed if key not in changed]
        out.changed += [(name, key) for key in changed]
        out.new += [(name, key) for key in new]
        out.gone += [(name, key) for key in gone]
        written = [key for key in new if prefixes is None or allowed(key)]
        kept = {key: (values[key] if key in changed and (allowed(key) or changeable(key))
                                  else whole[key])
                for key in whole if not (key in gone and (allowed(key) or removed(key)))}
        record[name] = {**{key: values[key] for key in written}, **kept}
    if remove is not None and remove[0] not in found and remove[0] in old:
        # A craft that no run records (`apply`, `known`): its keys below the prefixes go.
        craft, gone_prefixes = remove
        out.gone += [(craft, key) for key in old[craft] if under(key, gone_prefixes)]
        record[craft] = {key: value for key, value in old[craft].items()
                         if not under(key, gone_prefixes)}
        if not record[craft]:
            del record[craft]
    # A new craft goes in front of the old crafts, for the same reason as a new key.
    new_crafts = [name for name in found if name not in old]
    out.record = {name: record[name] for name in [*new_crafts, *old] if name in record}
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
          dry_run: bool = False, skipped: Sequence[str] = (),
          remove: tuple[str, Sequence[str]] | None = None, ruling: str | None = None,
          change: Sequence[str] | None = None, today: str | None = None,
          known: Collection[str] | None = None) -> int:
    """Merge `found` into the file `path` (add mode with `prefixes` None, else update mode;
    `skipped`, `remove` and `change` as in `merge`), print the counts and the faults, and write
    the file when there is no fault and `dry_run` is False. With `remove` or `change`, append the
    record of the ruling to `rulings.md` next to `path` (`today`: the date of the record, None:
    the date of today). `known`: the names of the crafts of the list (`crafts.crafts()`), or
    None. Give 0,
    or 1 when there is a fault, when a prefix of the update mode can match a key of a frozen
    family (`frozen`), when a remove has no ruling text, when the run did not record the craft
    of the remove and `known` names it (or is None), when a remove prefix matches no key of
    that craft in the file, or when a remove prefix is below or above a prefix of `skipped`
    (nothing is written). A change is refused with no ruling text, with `remove` or with
    `prefixes` that are not empty, below or above a prefix of `skipped`, or when no key below
    its prefixes changes."""
    refused = [prefix for prefix in prefixes or () if frozen(prefix)]
    if refused:
        print(f"{path.name}: the prefixes {', '.join(refused)} can match a key of a frozen "
              f"family ({', '.join(FROZEN)}); nothing written")
        return 1
    if remove is not None and not (ruling and ruling.strip()):
        print(f"{path.name}: a remove needs the text of its ruling (--ruling); nothing written")
        return 1
    if change is not None:
        if not (ruling and ruling.strip()):
            print(f"{path.name}: a change needs the text of its ruling (--ruling); "
                  "nothing written")
            return 1
        if remove is not None or prefixes is None or prefixes:
            print(f"{path.name}: a change cannot be used with --add, --update or --remove; "
                  "nothing written")
            return 1
    if remove is not None or change is not None:
        gone_prefixes_all = remove[1] if remove is not None else change or ()
        mixed = [prefix for prefix in gone_prefixes_all
                 if any(_overlaps(_segments(prefix), _segments(skip)) for skip in skipped)]
        if mixed:
            what = "remove" if remove is not None else "change"
            print(f"{path.name}: the {what} prefixes {', '.join(mixed)} are below or above a "
                  f"skipped prefix ({', '.join(skipped)}): the run did not record all their "
                  "keys; remove with a run that records them; nothing written")
            return 1
    old = json.loads(path.read_text())
    if remove is not None:
        craft, gone_prefixes = remove
        if craft not in found and (known is None or craft in known):
            print(f"{path.name}: the run did not record {craft}, the craft of the remove; "
                  "nothing written")
            return 1
        empty = [prefix for prefix in gone_prefixes
                 if not any(under(key, [prefix]) for key in old.get(craft, {}))]
        if empty:
            print(f"{path.name}: the remove prefixes {', '.join(empty)} match no key of {craft}; "
                  "nothing written")
            return 1
    result = merge(old, found, prefixes, skipped, remove, change)
    mode = "add" if prefixes is None else f"update {' '.join(prefixes)}"
    if change is not None:
        mode = f"change {' '.join(change)}"
    if remove is not None:
        mode += f", remove {remove[0]} {' '.join(remove[1])}"
    print(f"{path.name}, {mode}, crafts {', '.join(found)}:")
    for line in _counts(result, change if change is not None else prefixes):
        print(line)
    if result.faults:
        print(f"{len(result.faults)} faults; nothing written:")
        for fault in result.faults:
            print(f"  {fault}")
        return 1
    count = 0
    changed = sorted({name for name, _ in result.changed})
    if change is not None:
        count = len(result.changed)
        if not count:
            print(f"{path.name}: no key below {' '.join(change)} changes; nothing written")
            return 1
        print(f"  changed: {count} keys of {', '.join(changed)}")
    if remove is not None:
        count = sum(1 for name, key in result.gone
                    if name == remove[0] and under(key, remove[1]))
        print(f"  removed from {remove[0]}: {count} keys")
    if dry_run:
        print("dry run: nothing written")
        return 0
    path.write_text(json.dumps(result.record, indent=1) + "\n")
    print(f"written: {path}")
    if remove is not None and ruling is not None:
        _ruling_record(path.parent / "rulings.md", "remove", [remove[0]], remove[1], count,
                       ruling, today)
    if change is not None and ruling is not None:
        digests = {name: digest(result.record[name], change) for name in changed}
        _ruling_record(path.parent / "rulings.md", "change", changed, change, count, ruling,
                       today, digests)
    return 0


def digest(values: Mapping[str, object], prefixes: Sequence[str]) -> str:
    """The digest of the keys of one craft (`values`) below `prefixes`: the sha256 (hex) of the
    lines `key=value`, sorted and joined by a line break. The value has the text form that the
    baseline file stores (`json.dumps`), so its type is part of it (`1`, `1.0`, `"1"` and
    `true` differ)."""
    lines = sorted(f"{key}={json.dumps(value)}" for key, value in values.items()
                   if under(key, prefixes))
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


@dataclass(frozen=True)
class Ruled:
    """One section of `rulings.md` (`_ruling_record`): its heading `<day>: <crafts>`, the
    crafts, the prefixes, the line `- ruling: ...`, the kind (`"remove"`, `"change"` with the
    line `- kind: change`, or `"add"` with the line `- kind: add`) and the digests of a change
    (`(craft, hex)` of each line `- digest <craft>: <hex>`; `digest`). An add section is the
    record of new keys of the add mode, written by hand (the add mode writes no section): it
    excuses no key (`test_frozen_keys.lost_keys` reads the remove and the change sections
    only)."""

    heading: str
    crafts: tuple[str, ...]
    prefixes: tuple[str, ...]
    ruling: str
    kind: str = "remove"
    digests: tuple[tuple[str, str], ...] = ()

    def digest_of(self, craft: str) -> str | None:
        """The digest of `craft` in this section, or None."""
        return dict(self.digests).get(craft)


def ruled_sections(text: str) -> list[Ruled]:
    """The sections of the text of `rulings.md`, in order. A section that gives no craft, no
    prefix or no `- ruling: ` line gives empty fields: the caller checks them."""
    found: list[Ruled] = []
    for section in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        heading, *lines = section.splitlines()
        crafts = tuple(name.strip() for name in heading.partition(": ")[2].split(",")
                       if name.strip())
        listed = next((x for x in lines if x.startswith("- prefixes:")), "")
        ruling = next((x for x in lines if x.startswith("- ruling: ")), "")
        kinds = [x[len("- kind:"):].strip() for x in lines if x.startswith("- kind:")]
        kind = kinds[0] if kinds else "remove"
        if kind not in ("remove", "change", "add"):
            raise ValueError(f"rulings: the section `{heading}` has the kind `{kind}`; "
                             "the kinds are `remove`, `change` and `add`")
        digests = tuple((match[1], match[2]) for x in lines
                        if (match := re.fullmatch(r"- digest (\S+): ([0-9a-f]{64})", x.strip())))
        found.append(Ruled(heading, crafts, tuple(re.findall(r"`([^`]+)`", listed)), ruling,
                           kind, digests))
    return found


def _ruling_record(path: Path, kind: str, crafts: Sequence[str], prefixes: Sequence[str],
                   count: int, ruling: str, today: str | None,
                   digests: Mapping[str, str] | None = None) -> None:
    """Append the record of a remove or a change (`kind`) to `path` (made with a title when it
    is not there). Only a change has the line `- kind: change` and the lines
    `- digest <craft>: <hex>` (`digests`)."""
    day = today if today is not None else datetime.date.today().isoformat()
    head = "" if path.exists() else (
        "# Rulings of the baseline\n\nThe keys that `--remove` deleted from or `--change` wrote "
        "again in `typed_crafts.json`, with the ruling of each run (`tests/baseline/update.py`). "
        "A change section has one line `- digest <craft>: <hex>` for each craft that changed "
        "(`update.digest`).\n"
    )
    listed = ", ".join(f"`{p}`" for p in prefixes)
    marks = "".join(f"- digest {craft}: {hex_}\n" for craft, hex_ in (digests or {}).items())
    lines = (f"- prefixes: {listed}\n- keys removed: {count}\n" if kind == "remove" else
             f"- kind: change\n- prefixes: {listed}\n- keys changed: {count}\n{marks}")
    entry = f"\n## {day}: {', '.join(crafts)}\n\n{lines}- ruling: {ruling.strip()}\n"
    with path.open("a") as out:
        out.write(head + entry)
    print(f"ruling written: {path}")
