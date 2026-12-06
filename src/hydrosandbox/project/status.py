"""The state of the kept results of a craft: `hs.status` (design 6.7).

`hs.status(craft, solve, *, store, device=None, platform=None, no_device=None)` lists each
kept result of the craft in `store`
with its state: `"current"`, or `"out of date"` with the names of the ids that changed. It reads
the entries of the store (`Store.records`) of the kinds
`NEW_KINDS`: a mesh, a trim, a linear model and the result of a prescribed case. An entry is of
the craft when its craft name is `craft.name`.

The ids of now. A kept result is current when its `made_by` is equal, name for name, to the ids
that a maker of today gives to `craft` and `solve`:

- a mesh: `MESH_IDS` (`Mesh.made_by`): the shape id of the craft, the mesh id of the solve and
  the code id;
- a trim and a linear model: `TRIM_IDS` (`hydrosandbox.sim.simulator`): the layers
  `TRIM_LAYERS` of `craft.ids`, the mesh, flow and viscous ids of the solve, the engine
  (`ENGINES[solve.engine]`), the platform (`platform_of(solve.engine, device)`, or the given
  text `platform`) and the code id;
- the result of a case: `RESULT_IDS` but `"case"`. The case id names the problem, as the label
  does: it is not compared.

An id that the entry does not hold, or that it holds and the kind does not, is a change too.

The viscous id of now is the id that `hs.build` gives (`Simulator.solve.viscous_id`). With
section tables given by hand (or none) it is `solve.viscous_id`. With `tables="kept"` it is the
viscous id of the solve with the kept tables (`kept_solve`): status makes the mesh of `craft` and
`solve` with `store` (`hs.mesh_unchecked`; a kept mesh costs 0), lists the tables that the store
does not keep (`hs.tables_needed`) and, when it keeps all, reads them. When a table is missing,
`Status.tables_missing` lists the jobs, the viscous id of now is not known, and each result that
holds a viscous id is out of date with `"solve viscous"`. Status makes the viscous id of now
(and with it the mesh) only when a kept result of the craft holds a viscous id: the missing
tables are listed when a kept result reads them.

With no CUDA device, the platform of the engine `"warp"` is not known: each result that holds a
platform is out of date with `"platform"`, and `Status.no_device` says why. A caller that has
the platform text of the engine `"warp"` gives it (`platform`): then status does not import Warp
and does not start the device. A short process can read the text one time
(`platform_of("warp")`) and give it to a status in a process that must hold no GPU memory.
When that process found no CUDA device, the caller gives its message (`no_device`): then status
does not ask for the platform either (no import of Warp), and each result that holds a platform
is out of date with `"platform"`, as with no device.

The names of `StatusLine.changed`, in this order (`CHANGED`): `"shape"`, `"mechanism"`, `"mass"`,
`"propulsion"`, `"solve mesh"`, `"solve flow"`, `"solve viscous"`, `"engine"`, `"platform"`,
`"code"`. A name of a `made_by` that is not one of them (a result of other code) comes after
them, as it is.

One line for each kind and label (`lines_of`). The entries of the craft with one kind and one
label are one group. When one entry of the group or more is current, the line shows the newest
current entry: an older entry can be current after an undo (a switch from one parameter set to
another and back), and a solve reads it. Else the line shows the newest entry, out of date.
`older` is the count of the other entries of the group. Two cases that differ below the 9th
significant digit have one label (a label holds 9 digits, a key all of them): they are one
group. The lines come in the order of `NEW_KINDS`, then of the newest entry of each group.

Stated limits:

- A mesh is kept in the memory of the store only: a status in another process (the command
  `hs status`) lists no mesh.
- A kept mesh has the entry of its first maker only: a mesh of another craft with the same shape
  and the same mesh settings is a hit, and adds no entry. So the craft name of a mesh entry is
  the name of the first craft that made it, and a craft of another name that gets this mesh
  has no mesh line.
- The code id `"no-source"` (a package with no readable source): the store keeps nothing and
  lists nothing. `Status.text()` says so; `Status.code` holds the code id.

`hs.status` changes nothing: it keeps no result and writes no file, with one exception. With
`tables="kept"` the mesh that it makes is held in the memory of the store (as `hs.mesh` does),
and a solid part from a STEP file keeps its cuts in the store (on disk with a folder). The scan
of the entries comes before that mesh: so this status does not list the mesh that it made. A
new mesh runs its gates, as each mesh does. With tables given by hand (or none) status makes no
mesh, runs no gate, builds no simulator and makes no step of an engine.

The cost of one status (measured 2026-12-04 on one RTX 5060 Ti, the MiniPOC craft file):

- the scan: one JSON read for each kept file of the kinds on disk (200 files: 9 ms);
- the layer ids of the craft and the ids of the solve: made one time for each object
  (`craft.ids`: 3 ms);
- the platform: the numpy version (0 s) for the engine `"reference"`. For `"warp"`, only when
  a kept result of the craft holds a platform: the import of Warp, the start of the device and
  one `nvidia-smi` run (0.19 s), one time in a process; 0 s with the text `platform`;
- with `tables="kept"`: the mesh, the jobs and the read of the tables (0.34 s with a new mesh;
  0 s for a kept mesh, but a solid part cut from its STEP file can take a minute when its cuts
  are not kept), then the viscous id of the solve with the tables (0.11 s: the digests of the
  tables). A second status with the same store: 0.24 s.

The command `hs status vessels/minipoc/minipoc.py --kept FOLDER` takes 1.3 s of wall time
(the start of Python and pixi, the import, the load of the craft file and the status).

This module does no physics.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Literal

from hydrosandbox._checks import check_type
from hydrosandbox._site import caller_site
from hydrosandbox._version import NO_SOURCE, code_id
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.section_table import make_command
from hydrosandbox.errors import InvalidDefinition, NoDevice
from hydrosandbox.mesh.mesh import MESH_IDS, mesh_unchecked
from hydrosandbox.mesh.solve import ENGINES, KEPT, Solve
from hydrosandbox.sim.engines import platform_of
from hydrosandbox.sim.simulator import RESULT_IDS, RESULT_LAYERS, TRIM_IDS, TRIM_LAYERS
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.table_jobs import (
    TableJob,
    check_kept_store,
    jobs_path,
    kept_solve,
    tables_needed,
)
from hydrosandbox.store import NEW_KINDS, Entry, Store

__all__ = ["CHANGED", "CURRENT", "LABEL_CHARS", "OUT_OF_DATE", "Status", "StatusLine",
           "changed_of", "lines_of", "status"]

CURRENT: Final = "current"
OUT_OF_DATE: Final = "out of date"

LABEL_CHARS: Final = 60
"""The most characters of a label in `Status.text()`: a longer label is cut, with `"..."` at its
end (the start holds the motion and the first pins). `Status.document()` keeps the whole
label."""

_NAMES: Final[Mapping[str, str]] = MappingProxyType({
    "shape": "shape", "mechanism": "mechanism", "mass": "mass", "propulsion": "propulsion",
    "mesh": "solve mesh", "flow": "solve flow", "viscous": "solve viscous", "engine": "engine",
    "platform": "platform", "code": "code"})
"""The name in `StatusLine.changed` of each id of a `made_by`. The id `"mesh"` is the mesh id of
the solve settings (not the kind of a kept mesh). The keys are the ids of the makers: `MESH_IDS`
(`Mesh.made_by`), `TRIM_IDS` and `RESULT_IDS` but `"case"` (`hydrosandbox.sim.simulator`). An id
that is not a key here has its own name in `StatusLine.changed`."""

CHANGED: Final = tuple(_NAMES.values())
"""The names of `StatusLine.changed`, in their order."""

_IDS: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType({
    "mesh": MESH_IDS,
    "trim": TRIM_IDS,
    "linear_model": TRIM_IDS,
    "case_result": tuple(name for name in RESULT_IDS if name != "case"),
})
"""The ids that a kept result of each kind holds and that `status` compares."""

_PROBLEM: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType({"case_result": ("case",)})
"""The ids of a `made_by` that name the problem, as the label does: not compared."""

@dataclass(frozen=True)
class StatusLine:
    """One kept result of a craft (`hs.status`).

    - `kind`: the kind in the store (`"mesh"`, `"trim"`, `"linear_model"`, `"case_result"`).
    - `label`: the label of its entry (the problem: a trim case, a prescribed case).
    - `key`: the key of the result in the store.
    - `state`: `"current"`, or `"out of date"`.
    - `changed`: the names of the ids that differ from the ids of now, in the order of
      `CHANGED` (empty when current).
    - `older`: the count of the other kept results of this kind and label.
    - `made_at`: the time when the store kept the result, UTC, `"YYYY-MM-DDTHH:MM:SSZ"`."""

    kind: str
    label: str
    key: str
    state: Literal["current", "out of date"]
    changed: tuple[str, ...]
    older: int
    made_at: str

    def document(self) -> dict[str, Any]:
        """The line as plain JSON data."""
        return {"kind": self.kind, "label": self.label, "key": self.key, "state": self.state,
                "changed": list(self.changed), "older": self.older, "made_at": self.made_at}


@dataclass(frozen=True)
class Status:
    """The kept results of a craft in a store, each with its state (`hs.status`).

    - `craft`: the name of the craft.
    - `store`: the folder of the store as a text (None: a store in memory only). The command
      `hs status` puts the folder as the person gave it.
    - `lines`: one `StatusLine` for each kind and label (module docstring).
    - `tables_missing`: the jobs of the drag tables that a solve with `tables="kept"` reads and
      that the store does not keep (`hs.tables_needed`); empty with no missing table.
    - `code`: the code id that runs (`hs.code_id()`). With `"no-source"` nothing can be kept.
    - `no_device`: None, or the message of `NoDevice` when the platform of the engine `"warp"`
      cannot be read on this machine (no CUDA device). Then the platform of now is not known,
      and each result that holds a platform is out of date with `"platform"`."""

    craft: str
    store: str | None
    lines: tuple[StatusLine, ...]
    tables_missing: tuple[TableJob, ...]
    code: str
    no_device: str | None

    def text(self) -> str:
        """The status for a person: a first line with the craft, the store and the counts, then
        one row for each line (the state first), then the missing drag tables."""
        where = "a store in memory" if self.store is None else f"the store {self.store}"
        out: list[str] = []
        if self.code == NO_SOURCE:
            out += [f"kept results of the craft {self.craft!r} in {where}: none",
                    ("  no kept result can exist with this install: the package has no readable "
                    "source (code id no-source), so nothing is kept and nothing is read")]
        elif not self.lines:
            out.append(f"kept results of the craft {self.craft!r} in {where}: none")
        else:
            current = sum(line.state == CURRENT for line in self.lines)
            count = len(self.lines)
            out.append(f"kept results of the craft {self.craft!r} in {where}: {count} "
                       f"(current {current}, out of date {count - current})")
            out += _rows(self.lines)
        if self.no_device is not None:
            out.append("this machine has no device for the engine warp: each result that holds a "
                       f"platform is out of date (platform). {self.no_device}")
        if self.tables_missing:
            out += self._tables_text()
        return "\n".join(out)

    def _tables_text(self) -> list[str]:
        """The missing drag tables and how to make them: a build with this store refuses and
        writes the jobs file (`write_jobs`), then the command of `make_command` makes them.
        With no store folder (a `Status` made by hand: `hs.status` refuses such a store first)
        there is no jobs file: the text lists the jobs and says to give a store with a folder."""
        count = len(self.tables_missing)
        out = [(f"{count} drag table{'s are' if count > 1 else ' is'} not in the store; each "
                "result that reads the viscous settings is out of date (solve viscous):"),
               *(f"  - {job}" for job in self.tables_missing)]
        if self.store is None:
            return [*out,
                    "give a store with a folder (hs.Store(folder), or --kept FOLDER) to make them"]
        path = jobs_path(self.tables_missing, Path(self.store))
        return [*out,
                ("to make them: in Python, hs.build(craft, hs.mesh(craft, solve, store=store), "
                 "solve, store=store) with this store refuses and writes the jobs file "
                 f"{path}; then run:"),
                f"  {make_command(path)}"]

    def document(self) -> dict[str, Any]:
        """The status as plain JSON data: the craft name, the store folder as a text (or None),
        the code id, the lines (`StatusLine.document`) and the missing drag tables (for each:
        the key, the airfoil name, the section id, the parts that read it and the job as one
        line of text), and `no_device`."""
        return {
            "craft": self.craft,
            "store": self.store,
            "code": self.code,
            "no_device": self.no_device,
            "lines": [line.document() for line in self.lines],
            "tables_missing": [{"key": job.key, "airfoil": job.airfoil.name,
                                "section": job.section, "parts": list(job.parts),
                                "text": str(job)} for job in self.tables_missing],
        }


def _rows(lines: Sequence[StatusLine]) -> list[str]:
    """The table of the lines: the state (with the names that changed), the kind, the time
    and the label (cut at `LABEL_CHARS`, with the count of older results)."""
    table = [("state", "kind", "made (UTC)", "label")]
    for line in lines:
        state = line.state if not line.changed else f"{line.state}: {', '.join(line.changed)}"
        label = (line.label if len(line.label) <= LABEL_CHARS
                 else line.label[:LABEL_CHARS - 3] + "...")
        label = label if not line.older else f"{label} ({line.older} older)"
        table.append((state, line.kind.replace("_", " "),
                      line.made_at.replace("T", " ").removesuffix("Z"), label))
    widths = [max(len(row[k]) for row in table) for k in range(3)]
    return ["  " + "  ".join([*(row[k].ljust(widths[k]) for k in range(3)), row[3]]).rstrip()
            for row in table]


def changed_of(entry: Entry, now: Mapping[str, str | None]) -> tuple[str, ...]:
    """The names of the ids of `entry` that differ from `now` (the ids of now by name of
    `made_by`; None: not known), in the order of `CHANGED`, then each other name of its
    `made_by` (module docstring)."""
    names = _IDS[entry.kind]
    problem = _PROBLEM.get(entry.kind, ())
    differ = {_NAMES.get(name, name) for name in names
              if now.get(name) is None or entry.made_by.get(name) != now.get(name)}
    extra = [name for name in entry.made_by if name not in names and name not in problem]
    return (tuple(name for name in CHANGED if name in differ)
            + tuple(sorted(differ - set(CHANGED))) + tuple(extra))


def lines_of(entries: Sequence[Entry], now: Mapping[str, str | None]) -> tuple[StatusLine, ...]:
    """One line for each kind and label of `entries` (newest first, as `Store.records` gives
    them) against the ids of now `now` (module docstring)."""
    groups: dict[tuple[str, str], list[Entry]] = {}
    for entry in entries:
        groups.setdefault((entry.kind, entry.label), []).append(entry)
    order = {kind: index for index, kind in enumerate(NEW_KINDS)}
    lines: list[StatusLine] = []
    for (kind, label), group in sorted(groups.items(), key=lambda item: order[item[0][0]]):
        found = [(entry, changed_of(entry, now)) for entry in group]
        shown, changed = next(((e, c) for e, c in found if not c), found[0])
        lines.append(StatusLine(kind, label, shown.key, OUT_OF_DATE if changed else CURRENT,
                                changed, len(group) - 1, shown.made_at))
    return tuple(lines)


def _viscous_now(craft: Craft, solve: Solve, store: Store) -> tuple[tuple[TableJob, ...],
                                                                      str | None]:
    """The missing drag tables and the viscous id of now (None when a table is missing): the
    viscous id that `hs.build` gives (module docstring). It writes no jobs file: `kept_solve`
    runs only when the store keeps each table."""
    if solve.tables != KEPT:
        return (), solve.viscous_id
    if store.folder is None:
        raise InvalidDefinition(
            'hs.status: the solve takes the kept drag tables (tables="kept") and a kept result '
            f"of the craft {craft.name!r} reads them, but the store has no folder: the drag "
            "tables are kept on disk only. Give a store with a folder: hs.status(craft, solve, "
            "store=hs.store.Store(folder))", data={"field": "store"})
    check_kept_store(store)  # a store that keeps the tables in memory only: as `hs.build`
    missing = tables_needed(craft, solve, store=store)
    if missing:
        return missing, None
    lay = layout(craft, mesh_unchecked(craft, solve, store=store))  # the kept mesh: no cost
    return (), kept_solve(craft, lay, solve, store).viscous_id


def status(craft: Craft, solve: Solve, *, store: Store, device: str | None = None,
           platform: str | None = None, no_device: str | None = None) -> Status:
    """The kept results of `craft` in `store`, each current or out of date with the ids that
    changed, for the solve settings `solve` (module docstring). `device`: the CUDA device of the
    platform text of the engine `"warp"` (None: `"cuda:0"`), as `hs.build` takes it; read only
    when a kept result of the craft holds a platform. With no CUDA device, the platform of now
    is not known: status does not stop, each result that holds a platform is out of date with
    `"platform"`, and `Status.no_device` holds the message of `NoDevice`. `platform`: the
    platform text of the engine `"warp"` (`platform_of("warp", device)`, read by the caller);
    with it, status uses that text, reads no device and does not import Warp (`device` is not
    read). `no_device`: the message of the `NoDevice` that the caller got when it read that
    text; with it, status reads no device, does not import Warp, the platform of now is not
    known and `Status.no_device` is that message.

    The viscous id of now (and with `tables="kept"` the mesh, the tables and `tables_missing`)
    is made only when a kept result of the craft holds a viscous id: with none, status makes no
    mesh and `tables_missing` is empty.

    Refused (`InvalidDefinition`): a `craft`, a `solve` or a `store` of another type; a `device`
    with the engine `"reference"` (`platform_of`). With `tables="kept"` and a kept result of the
    craft that holds a viscous id, a store that cannot hold the tables: a store with no folder
    (the message names `hs.status`), or a store with `drag_table` not in `on_disk` (the refusal
    of `hs.build`, `check_kept_store`). A `platform` that is not a text, and a `platform` with
    the engine `"reference"` (its platform is the numpy version). A `no_device` that is not a
    text, given with `platform` or `device`, or with the engine `"reference"`."""
    site = caller_site()
    check_type("status", "craft", craft, Craft, site)
    check_type("status", "solve", solve, Solve, site)
    check_type("status", "store", store, Store, site)
    if platform is not None:
        check_type("status", "platform", platform, str, site)
        if solve.engine != "warp":
            raise InvalidDefinition(
                f"status: platform={platform!r} is the platform text of the engine \"warp\"; "
                f"the engine {solve.engine!r} gives its own platform: give no platform",
                data={"field": "platform", "engine": solve.engine, "site": site})
    if no_device is not None:
        check_type("status", "no_device", no_device, str, site)
        given = [name for name, value in (("platform", platform), ("device", device))
                 if value is not None]
        if given:
            raise InvalidDefinition(
                f"status: no_device={no_device!r} says that the platform cannot be read; it "
                f"cannot come with {given[0]}=: give one of them",
                data={"field": "no_device", "site": site})
        if solve.engine != "warp":
            raise InvalidDefinition(
                f"status: no_device={no_device!r} is about the device of the engine \"warp\"; "
                f"the engine {solve.engine!r} needs no device: give no no_device",
                data={"field": "no_device", "engine": solve.engine, "site": site})
    # The scan comes first: the mesh of a kept solve below is held in the store.
    entries = [entry for kind in NEW_KINDS for entry in store.records(kind)
               if entry.craft == craft.name]
    ids = craft.ids
    now: dict[str, str | None] = {
        **{name: getattr(ids, name) for name in (*TRIM_LAYERS, *RESULT_LAYERS)},
        "mesh": solve.mesh_id, "flow": solve.flow_id, "engine": ENGINES[solve.engine],
        "code": code_id(),
    }
    missing: tuple[TableJob, ...] = ()
    if any("viscous" in entry.made_by for entry in entries):
        missing, now["viscous"] = _viscous_now(craft, solve, store)
    if platform is not None:
        now["platform"] = platform
    elif no_device is None and (solve.engine == "reference"
                                or any("platform" in entry.made_by for entry in entries)):
        try:
            now["platform"] = platform_of(solve.engine, device)
        except NoDevice as error:
            no_device = error.message
    return Status(craft.name, None if store.folder is None else str(store.folder),
                  lines_of(entries, now), missing, code_id(), no_device)
