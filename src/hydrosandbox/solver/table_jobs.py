"""The drag tables as a kept step (design 6.5; ruling W8 of the stage 3 plan).

A solve with section drag needs the table of each airfoil of the runs of the shapes of the
lifting parts (design 6.2, `Shape.airfoils` of the shape that the mesh read). `table_jobs` lists
them for a craft, its layout and a solve: one `TableJob` for each table, with all that the
maker needs. A made table is a kept result of the kind `KIND` in the store on disk that the
caller gives (`hydrosandbox.store.Store`, the store of the other kept results; ruling X10):
`<folder>/drag_table/<key>.npz` holds the arrays of the table file of today
(`SectionTable.file_arrays`, so `hs.SectionTable.read` reads it), and `<key>.json` holds the job.

The key of a table (`TableJob.key`) is the hash of: the kind, the version of the maker
(`TABLE_MAKER_VERSION`, raised by hand; not the code id: design 6.6), `section_id` of the
airfoil, the hinge (None: no flap), the flap range (the travel of the flaps; None: no flap), the
Reynolds range (the two integers `k` of the grid below) and the two transition settings
(`TABLE_N_CRIT`, `TABLE_TRIP`). A job with a hinge has the version of the hinge value
(`HINGE_MAKER_VERSION`) at the end of the key; a job with no hinge has nothing there, so its key
is the key of the form with no hinge value. The viscosity and the speed range enter through the
Reynolds range only. `Solve.transition` is not in the key: a table holds the two settings. The
name of the airfoil is not in the key: the build gives a kept table the name of the airfoil of
its craft.

The Reynolds range of a table: from `0.8 U_low c_min / nu` to `1.25 U_high c_max / nu` (the
margins of the maker of today), `U` the speed range of the solve, `c` the chords of the strips
that read the table (`Layout.strip_chord_m`), `nu` the viscosity of the solve. Then each end is
rounded outward on a fixed grid, `Re = 2 ** (k / 4)` for each integer `k` (a grid of factor
`2 ** 0.25` anchored at `Re = 1`; ruling W8): the low end down to the grid, the high end up. So a
small change of a speed or a chord that stays inside one cell of the grid makes no new table. The
key holds the two integers `k`, not the floats (`re_grid`).

One table for each airfoil (the rule of the maker of today): the hinge of an airfoil is the hinge
of the flaps of the parts that read it, and the flap range is the union of the travels of those
flaps. An airfoil with two hinge places is refused (as the maker of today refused it). A strip
reads the table of its airfoil: a strip with no flap reads the hinged table at flap angle 0 (ruling
F11 of the plan `2026-11-27-force-balance`). So `drag_tables._table_for` takes, from the kept
tables, the table whose Reynolds range holds the chords of the strip.

A kept table is checked whole when it is read and when it is kept (ruling X9, `kept_table`,
`keep_table`): it must be the table that the maker makes for its key.

A stated limit: the points of an airfoil enter the key through `section_id`, which rounds them
to 9 significant digits. Two crafts whose points differ below that share one key and one table,
made from the points of the job that made it first. No drag is wrong, but the viscous id of the
second craft then depends on which craft made the table first (a miss of a kept result of stage 4
only).

The highest and the lowest lift of the section of each table (`SectionTable.lift_ends`) are kept
on their own, under the kind `ENDS_KIND` and a key made from that of the table. So a table that
was made before this value stays, and the maker adds the value in a moment. A table is missing
when one of the two is missing.

`kept_solve` gives the solve with the kept tables in place of `"kept"`, or refuses with the jobs
that are missing and the one command that makes them: `scripts/make_tables.py` in the pixi
environment `tables` (NeuralFoil is not a dependency of the package). The jobs are written to a
file in the folder of the store (`write_jobs`); the command names it.
"""

from __future__ import annotations

import dataclasses
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Foil, flap_hinge, travel_of
from hydrosandbox.definition.section_stall import HOLD_RE
from hydrosandbox.definition.section_table import (
    ENDS_ALPHA_DEG,
    HINGE_MAKER_VERSION,
    HINGE_TOOL,
    TABLE_ALPHA_DEG,
    TABLE_MAKER_VERSION,
    TABLE_N_CRIT,
    TABLE_TOOL,
    TABLE_TRIP,
    SectionTable,
    make_command,
    same_hinge,
    section_id,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.errors import InvalidDefinition, MissingKeys
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.mesh.solve import KEPT, Solve
from hydrosandbox.solver.drag_tables import strip_runs
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.store import Store, key_of

KIND: Final = "drag_table"
"""The kind of a kept drag table in the store."""

ENDS_KIND: Final = "section_ends"
"""The kind of the kept highest and lowest lift of a section at `HOLD_RE` in the store."""

RE_MARGINS: Final = (0.8, 1.25)
"""The margins of the Reynolds range on the low and the high end (the maker of today)."""

RE_GRID_STEPS: Final = 4
"""The steps of the Reynolds grid in one factor 2: `Re = 2 ** (k / RE_GRID_STEPS)` (ruling W8:
a grid of factor `2 ** 0.25`)."""

JOBS_FOLDER: Final = "jobs"
"""The folder of the job files in the store folder."""


def re_grid(low: float, high: float) -> tuple[int, int]:
    """The grid lines `(k_low, k_high)` of the Reynolds range from `low` to `high` rounded
    outward on the grid `2 ** (k / 4)`: the low end down, the high end up. An end on a grid line
    stays on it.

    Stable: a value at a relative distance `d` from a grid line moves `4 log2` by about
    `5.8 d`; the error of `log2` here (Re 1e3 to 1e8, `log2` 10 to 27) is about 1e-14. So a
    value more than about 1e-14 (relative) from a line goes to the side where it is, and a value
    nearer counts as on the line. The range can then miss an end by 1e-14 (relative): far inside
    the margins `RE_MARGINS`."""
    return (math.floor(RE_GRID_STEPS * math.log2(low)),
            math.ceil(RE_GRID_STEPS * math.log2(high)))


def grid_re_range(grid: tuple[int, int]) -> tuple[float, float]:
    """The Reynolds range of the grid lines `grid` (`re_grid`): `2 ** (k / 4)` for each end."""
    return 2.0 ** (grid[0] / RE_GRID_STEPS), 2.0 ** (grid[1] / RE_GRID_STEPS)


def _range(owner: str, name: str, value: object) -> tuple[float, float]:
    items = tuple(cast(Sequence[object], value)) if isinstance(value, list | tuple) else ()
    if len(items) != 2 or not all(isinstance(v, int | float) and math.isfinite(v)
                                  for v in items):
        raise InvalidDefinition(f"{owner}: {name} must be two finite numbers, low < high",
                                data={"field": name, "value": repr(value)})
    low, high = float(cast(float, items[0])), float(cast(float, items[1]))
    if not low < high:
        raise InvalidDefinition(f"{owner}: {name} must be low < high, got ({low:g}, {high:g})",
                                data={"field": name, "value": [low, high]})
    return low, high


@dataclass(frozen=True)
class TableJob:
    """The job of one drag table: all that the maker needs (`scripts/make_tables.py`).

    - `airfoil`: the airfoil of the table.
    - `hinge_x_over_c`: the hinge of the flap, a fraction of the chord; None: no flap.
    - `flap_range_rad`: the ends of the flap axis, rad (the travel of the flaps); None when the
      hinge is None, and a range when it is not.
    - `re_range`: the ends of the Reynolds axis.
    - `re_grid`: the grid lines `(k_low, k_high)` of `re_range` (`re_grid`); `re_range` must
      then be `grid_re_range(re_grid)`, and the key holds the two integers. `table_jobs` always
      gives it. None: the key holds the two floats of `re_range` (a range that is not on the
      grid, for example the range of the maker of today in its test).
    - `parts`: the names of the parts that read the table (for a person; not in the key).
    - `n_crit`, `trip_x_over_c`: the two transition settings of the maker.
    - `maker_version`: the version of the maker.
    - `hinge_version`: the version of the hinge value (`HINGE_MAKER_VERSION`). None when the
      hinge is None. A job with a hinge and no version takes `HINGE_MAKER_VERSION`.
    - `key`: the key of the table in the store (module docstring), made from the other fields
      but `parts`.

    The axes of the table come from `table_re_axis` and `table_flap_axis`.
    """

    airfoil: Airfoil
    hinge_x_over_c: float | None
    flap_range_rad: tuple[float, float] | None
    re_range: tuple[float, float]
    re_grid: tuple[int, int] | None = None
    parts: tuple[str, ...] = ()
    n_crit: float = TABLE_N_CRIT
    trip_x_over_c: float = TABLE_TRIP
    maker_version: int = TABLE_MAKER_VERSION
    hinge_version: int | None = None
    key: str = field(init=False)

    def __post_init__(self) -> None:
        owner = "table job"
        if not isinstance(self.airfoil, Airfoil):
            raise InvalidDefinition(f"{owner}: airfoil must be an Airfoil",
                                    data={"field": "airfoil"})
        if (self.hinge_x_over_c is None) != (self.flap_range_rad is None):
            raise InvalidDefinition(
                f"{owner}: give a hinge and a flap range, or neither (no flap)",
                data={"hinge": self.hinge_x_over_c, "flap_range_rad": self.flap_range_rad},
            )
        if self.hinge_x_over_c is not None:
            object.__setattr__(self, "hinge_x_over_c", float(self.hinge_x_over_c))
        if self.flap_range_rad is not None:
            object.__setattr__(self, "flap_range_rad",
                               _range(owner, "flap_range_rad", self.flap_range_rad))
        re_range = _range(owner, "re_range", self.re_range)
        if re_range[0] <= 0.0:
            raise InvalidDefinition(f"{owner}: re_range must be above 0",
                                    data={"field": "re_range", "value": list(re_range)})
        object.__setattr__(self, "re_range", re_range)
        if self.re_grid is not None:
            grid = tuple(cast(Sequence[object], self.re_grid)) if isinstance(
                self.re_grid, list | tuple) else ()
            if (len(grid) != 2 or not all(isinstance(k, int) and not isinstance(k, bool)
                                          for k in grid)
                    or grid_re_range(cast(tuple[int, int], grid)) != re_range):
                raise InvalidDefinition(
                    f"{owner}: re_grid must be two integers k whose lines 2 ** (k / 4) are the "
                    f"ends of re_range, got {self.re_grid!r} and {re_range!r}",
                    data={"field": "re_grid", "value": repr(self.re_grid)},
                )
            object.__setattr__(self, "re_grid", cast(tuple[int, int], grid))
        if self.hinge_x_over_c is None and self.hinge_version is not None:
            raise InvalidDefinition(f"{owner}: a job with no hinge has no hinge_version",
                                    data={"hinge_version": self.hinge_version})
        if self.hinge_x_over_c is not None:
            object.__setattr__(self, "hinge_version", int(
                HINGE_MAKER_VERSION if self.hinge_version is None else self.hinge_version))
        object.__setattr__(self, "parts", tuple(self.parts))
        object.__setattr__(self, "n_crit", float(self.n_crit))
        object.__setattr__(self, "trip_x_over_c", float(self.trip_x_over_c))
        reynolds = (list(self.re_range) if self.re_grid is None
                    else {"grid": list(self.re_grid)})
        parts = [
            KIND, int(self.maker_version), self.section, self.hinge_x_over_c,
            None if self.flap_range_rad is None else list(self.flap_range_rad),
            reynolds, self.n_crit, self.trip_x_over_c,
        ]
        if self.hinge_version is not None:
            parts.append(self.hinge_version)
        object.__setattr__(self, "key", key_of(*parts))

    @property
    def section(self) -> str:
        """`section_id` of the airfoil."""
        return section_id(self.airfoil)

    def __str__(self) -> str:
        """The job as one line for a person."""
        flap = "no flap" if self.flap_range_rad is None else (
            f"hinge {self.hinge_x_over_c:g}, flap {math.degrees(self.flap_range_rad[0]):.4g} to "
            f"{math.degrees(self.flap_range_rad[1]):.4g} deg"
        )
        return (
            f"{self.airfoil.name} (section {self.section}, key {self.key}): {flap}, Re "
            f"{self.re_range[0]:.4g} to {self.re_range[1]:.4g}, parts {', '.join(self.parts)}"
        )


def job_document(job: TableJob) -> dict[str, Any]:
    """The job as JSON data (`job_from_document` reads it back). A job with no hinge has no
    `hinge_version` in it."""
    doc: dict[str, Any] = {
        "key": job.key,
        "section": job.section,
        "name": job.airfoil.name,
        "upper": [list(point) for point in job.airfoil.upper],
        "lower": [list(point) for point in job.airfoil.lower],
        "hinge_x_over_c": job.hinge_x_over_c,
        "flap_range_rad": None if job.flap_range_rad is None else list(job.flap_range_rad),
        "re_range": list(job.re_range),
        "re_grid": None if job.re_grid is None else list(job.re_grid),
        "parts": list(job.parts),
        "n_crit": job.n_crit,
        "trip_x_over_c": job.trip_x_over_c,
        "maker_version": job.maker_version,
    }
    if job.hinge_version is not None:
        doc["hinge_version"] = job.hinge_version
    return doc


def job_from_document(doc: Mapping[str, Any], where: str) -> TableJob:
    """The job of `job_document`. Refuse (`InvalidDefinition`, naming `where`) a document whose
    `key` or `section` is not the key or the section made from its other fields."""
    if doc.get("hinge_x_over_c") is not None and "hinge_version" not in doc:
        raise InvalidDefinition(
            f"table job {where}: the job has a hinge and no hinge_version (a jobs file of the old "
            "form); write the jobs file again (hs.tables_needed, then write_jobs)",
            data={"where": where},
        )
    try:
        flap, grid = doc["flap_range_rad"], doc["re_grid"]
        job = TableJob(
            airfoil=Airfoil(doc["name"], doc["upper"], doc["lower"]),
            hinge_x_over_c=doc["hinge_x_over_c"],
            flap_range_rad=None if flap is None else (flap[0], flap[1]),
            re_range=(doc["re_range"][0], doc["re_range"][1]),
            re_grid=None if grid is None else (grid[0], grid[1]),
            parts=tuple(doc["parts"]),
            n_crit=doc["n_crit"],
            trip_x_over_c=doc["trip_x_over_c"],
            maker_version=doc["maker_version"],
            hinge_version=doc.get("hinge_version"),
        )
    except (KeyError, IndexError, TypeError) as error:
        raise InvalidDefinition(f"table job {where}: a field is missing or wrong ({error!r})",
                                data={"where": where}) from error
    if (doc.get("key"), doc.get("section")) != (job.key, job.section):
        raise InvalidDefinition(
            f"table job {where}: the key {doc.get('key')} and section {doc.get('section')} are "
            f"not those of its fields (key {job.key}, section {job.section})",
            data={"where": where, "key": doc.get("key"), "made": job.key},
        )
    return job


def table_jobs(craft: Craft, lay: Layout, solve: Solve) -> tuple[TableJob, ...]:
    """The job of each drag table that a solve of `craft` with the layout `lay` and the settings
    `solve` reads (kept or not), one for each airfoil, in the order of the section id. The rule
    of the module docstring. Refuse (`InvalidDefinition`) an airfoil with two hinge places."""
    parts = craft.lifting_parts()
    airfoils: dict[str, Airfoil] = {}
    # The airfoils that each strip reads: (strip, part, section ids).
    reads: list[tuple[int, int, tuple[str, ...]]] = []
    users: dict[str, list[int]] = {}
    for p in range(len(parts)):
        for s, run, _ in strip_runs(lay, p):
            read = (run.airfoil_from,) if run.step else (run.airfoil_from, run.airfoil_to)
            sids = tuple(dict.fromkeys(section_id(airfoil) for airfoil in read))
            for airfoil in read:
                airfoils.setdefault(section_id(airfoil), airfoil)
            for sid in sids:
                if p not in users.setdefault(sid, []):
                    users[sid].append(p)
            reads.append((s, p, sids))
    # The hinge of each airfoil (the flaps of the parts that read it), the travels of those
    # flaps and the parts that have them.
    hinges: dict[str, tuple[float, list[tuple[float, float]], list[str]]] = {}
    for sid, user_parts in users.items():
        for p in user_parts:
            part = parts[p]
            for flap in part.flaps if isinstance(part, Foil) else ():
                hinge = flap_hinge(part, flap)
                have = hinges.setdefault(sid, (hinge, [], []))
                if not same_hinge(have[0], hinge):
                    raise _two_hinges(airfoils[sid], have, hinge, part.name)
                have[1].append(travel_of(flap))
                if part.name not in have[2]:
                    have[2].append(part.name)
    chords: dict[str, list[float]] = {}
    readers: dict[str, list[int]] = {}
    for s, p, sids in reads:
        for sid in sids:
            chords.setdefault(sid, []).append(float(lay.strip_chord_m[s]))
            if p not in readers.setdefault(sid, []):
                readers[sid].append(p)
    low_speed, high_speed = solve.speed_range_ms
    nu = solve.viscosity_m2s
    jobs: list[TableJob] = []
    for sid, values in chords.items():
        hinge: float | None = None
        flap_range = None
        if sid in hinges:
            hinge, ranges, _ = hinges[sid]
            flap_range = (min(r[0] for r in ranges), max(r[1] for r in ranges))
        grid = re_grid(RE_MARGINS[0] * low_speed * min(values) / nu,
                       RE_MARGINS[1] * high_speed * max(values) / nu)
        jobs.append(TableJob(
            airfoil=airfoils[sid], hinge_x_over_c=hinge, flap_range_rad=flap_range,
            re_range=grid_re_range(grid), re_grid=grid,
            parts=tuple(parts[p].name for p in sorted(readers[sid])),
        ))
    jobs.sort(key=lambda job: job.section)
    return tuple(jobs)


def _two_hinges(airfoil: Airfoil, have: tuple[float, list[tuple[float, float]], list[str]],
                hinge: float, part: str) -> InvalidDefinition:
    """The refusal of an airfoil with two hinge places (the words of the maker of today)."""
    return InvalidDefinition(
        f"viscous: the section {airfoil.name} ({section_id(airfoil)}) has two hinge places, "
        f"{have[0]!r} (parts {', '.join(have[2])}) and {hinge!r} (part {part}). The kept "
        'tables (tables="kept") have one table for each section: give the flaps of the foils '
        "with this section one hinge place, give one of the foils a section of another shape, "
        "or give the tables by hand, one for each hinge (tables=...)",
        data={"section": section_id(airfoil), "name": airfoil.name,
              "hinges": [have[0], hinge], "parts": [*have[2], part]},
    )


def _axis_fault(have: NDArray[np.float64], want: NDArray[np.float64]) -> str | None:
    """How the axis `have` differs from `want`, or None when they are equal (exactly)."""
    if np.array_equal(have, want):
        return None
    if have.shape != want.shape:
        return (f"{have.size} values from {float(have[0])!r} to {float(have[-1])!r}, the key "
                f"gives {want.size} values from {float(want[0])!r} to {float(want[-1])!r}")
    at = int(np.flatnonzero(have != want)[0])
    return f"value {at} is {float(have[at])!r}, the key gives {float(want[at])!r}"


def _mismatch(job: TableJob, table: SectionTable) -> str | None:
    """What differs between `table` and the table that the maker makes for `job`, or None
    (ruling X9: the whole table is checked). Compared exactly: the section (the hash of the
    airfoil points), the hinge, `n_crit` and the trip, the tool text (`TABLE_TOOL`), the
    incidence axis (`TABLE_ALPHA_DEG`), the Reynolds axis (`table_re_axis` of the Reynolds range
    of the job) and the flap axis (`table_flap_axis` of the flap range of the job; the one value
    0.0 for a job with no hinge) and, for a job with a hinge, the hinge tool (`HINGE_TOOL`). The
    name of the airfoil is not compared: it is not in the key
    (`kept_solve` gives a kept table the name of the airfoil of the craft)."""
    if table.section != job.section:
        return f"the section is {table.section}, the key is of the section {job.section}"
    if table.hinge_x_over_c != job.hinge_x_over_c:
        return f"the hinge is {table.hinge_x_over_c}, the key is of the hinge {job.hinge_x_over_c}"
    if (table.n_crit, table.trip_x_over_c) != (job.n_crit, job.trip_x_over_c):
        return (f"n_crit {table.n_crit:g} and trip {table.trip_x_over_c:g}, the key is of "
                f"n_crit {job.n_crit:g} and trip {job.trip_x_over_c:g}")
    if table.tool != TABLE_TOOL:
        return f"the tool is {table.tool!r}, the maker of the key is {TABLE_TOOL!r}"
    if job.hinge_version is not None and not (table.hinge_tool or "").startswith(HINGE_TOOL):
        return f"the hinge tool is {table.hinge_tool!r}, the maker of the key is {HINGE_TOOL!r}"
    flaps = (np.zeros(1) if job.flap_range_rad is None
             else table_flap_axis(job.flap_range_rad))
    for word, have, want in (("incidence axis alpha_deg", table.alpha_deg, TABLE_ALPHA_DEG),
                             ("Reynolds axis re", table.re, table_re_axis(*job.re_range)),
                             ("flap axis flap_rad", table.flap_rad, flaps)):
        fault = _axis_fault(have, want)
        if fault is not None:
            return f"the {word}: {fault}"
    return None


def _ends_key(job: TableJob) -> str:
    """The key of `SectionTable.lift_ends` of the table of `job`."""
    return key_of(ENDS_KIND, job.key, HOLD_RE, float(ENDS_ALPHA_DEG[0]), float(ENDS_ALPHA_DEG[-1]))


def kept_ends(store: Store, job: TableJob) -> NDArray[np.float64] | None:
    """`SectionTable.lift_ends` of the table of `job` that `store` keeps, or None. Refuse
    (`InvalidDefinition`) a file of another section or of another tool."""
    key = _ends_key(job)
    kept = store.get(ENDS_KIND, key)
    if kept is None:
        return None
    if (kept.record.get("section"), kept.record.get("tool")) != (job.section, TABLE_TOOL):
        raise InvalidDefinition(
            f"highest lift {ENDS_KIND}/{key}.npz of the store: the file does not match its key; "
            "delete the two files of the key and make the table again",
            data={"key": key, "kind": ENDS_KIND})
    return np.asarray(kept.arrays["lift_ends"], dtype=np.float64)


def keep_ends(store: Store, job: TableJob, ends: NDArray[np.float64]) -> None:
    """Keep `ends`, the `SectionTable.lift_ends` of the table of `job`, in `store`."""
    store.put(ENDS_KIND, _ends_key(job), {"lift_ends": ends},
              {"section": job.section, "name": job.airfoil.name, "tool": TABLE_TOOL})


def kept_sweeps(store: Store, job: TableJob) -> SectionTable | None:
    """The table of `job` that `store` keeps, with no `lift_ends`, or None when it keeps none (a
    missing or cut file is not kept). Refuse (`InvalidDefinition`) a kept table whose content is
    not that of its key: the job in its record does not give the key, or the table is not the
    table that the maker makes for the job (`_mismatch`: the whole table, ruling X9). The message
    names what differs."""
    kept = store.get(KIND, job.key)
    if kept is None:
        return None
    where = f"{KIND}/{job.key}"
    fault: str | None
    try:
        recorded = job_from_document(kept.record, where)
        table = SectionTable.from_arrays(kept.arrays, where)
    except (InvalidDefinition, KeyError, ValueError, TypeError) as error:
        recorded, table, fault = None, None, str(error)
    else:
        fault = (f"the record is of the key {recorded.key}" if recorded.key != job.key
                 else _mismatch(job, table))
    if fault is None and table is not None:
        return table
    raise InvalidDefinition(
        f"drag table {where}.npz of the store: the file does not match its key ({fault}); "
        "delete the two files of the key and make the table again",
        data={"key": job.key, "kind": KIND, "fault": fault},
    )


def kept_table(store: Store, job: TableJob) -> SectionTable | None:
    """The table of `job` with its `lift_ends`, or None when `store` does not keep the two
    (`kept_sweeps`, `kept_ends`)."""
    table, ends = kept_sweeps(store, job), kept_ends(store, job)
    if table is None or ends is None:
        return None
    return dataclasses.replace(table, lift_ends=ends)


def kept_with_no_ends(store: Store) -> tuple[TableJob, ...]:
    """The jobs of the tables in the folder of `store` that have no `lift_ends` there, in the order
    of their keys. A file that is not the table of its key is passed over: the build that reads it
    refuses it."""
    if store.folder is None:
        return ()
    out = []
    for path in sorted((store.folder / KIND).glob("*.json")):
        try:
            job = job_from_document(json.loads(path.read_text(encoding="utf-8")), path.name)
            if kept_sweeps(store, job) is not None and kept_ends(store, job) is None:
                out.append(job)
        except (InvalidDefinition, KeyError, TypeError, ValueError):
            continue
    return tuple(out)


def keep_table(store: Store, job: TableJob, table: SectionTable) -> None:
    """Keep `table` in `store` under the key of `job`, and its `lift_ends` under their own key. A
    table with no `lift_ends` is kept, and `kept_table` does not give it. Refuse
    (`InvalidDefinition`) a table that is not the table that the maker makes for the job
    (`_mismatch`, the check of `kept_table`); the message names what differs."""
    fault = _mismatch(job, table)
    if fault is not None:
        raise InvalidDefinition(f"drag table of {job.airfoil.name}: {fault}",
                                data={"key": job.key, "fault": fault})
    store.put(KIND, job.key, table.file_arrays(), job_document(job))
    if table.lift_ends is not None:
        keep_ends(store, job, table.lift_ends)


def write_jobs(jobs: Iterable[TableJob], folder: Path, *, kind: str = KIND) -> Path:
    """Write `jobs` to a file in `<folder>/jobs/`, with the store folder `folder` and the kind of
    the tables to make (`KIND`, or that of `cavitation_tables`; `jobs_kind` reads it), and give its
    path. The name of the file comes from the keys of the jobs. A relative `folder` is made
    absolute (from the working folder, as `Store` does): the maker runs in the folder of the pixi
    manifest, so the file names the folder in full."""
    items = list(jobs)
    path = jobs_path(items, folder, kind=kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"store": str(path.parents[1]), "kind": kind,
           "jobs": [job_document(job) for job in items]}
    path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return path


def jobs_path(jobs: Iterable[TableJob], folder: Path, *, kind: str = KIND) -> Path:
    """The path of the file that `write_jobs` writes for `jobs` and the store folder `folder`
    (made absolute from the working folder). It writes nothing."""
    keys = (job.key for job in jobs)
    return Path(folder).expanduser().absolute() / JOBS_FOLDER / f"{kind}-{key_of(*keys)}.json"


def jobs_kind(path: Path) -> str:
    """The kind of the tables that a file of `write_jobs` asks for. A file with no kind asks for
    section tables (`KIND`)."""
    return str(json.loads(Path(path).read_text(encoding="utf-8")).get("kind", KIND))


def read_jobs(path: Path) -> tuple[Path, tuple[TableJob, ...]]:
    """The store folder and the jobs of a file of `write_jobs`. Refuse a job whose key is not
    made from its fields (`job_from_document`)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    jobs = tuple(job_from_document(item, f"{path} job {number}")
                 for number, item in enumerate(doc["jobs"]))
    return Path(doc["store"]), jobs


def tables_needed(craft: Craft, solve: Solve, *, store: Store) -> tuple[TableJob, ...]:
    """The jobs of the drag tables that a solve of `craft` with the settings `solve` reads and
    that `store` does not keep, in the order of `table_jobs`. The layout is the layout of the
    mesh of `craft` and `solve` (`hs.mesh_unchecked`, with `store`: a solid part keeps its cuts
    there). It does not read `solve.tables`: it lists the tables that `tables="kept"` reads. A
    kept file that does not match its key is refused (`kept_table`). Write the jobs to a file
    with `write_jobs`; `scripts/make_tables.py` makes them. Refuses a `store` that is not a
    `Store`."""
    if not isinstance(store, Store):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise InvalidDefinition(
            f"tables_needed: store is {type(store).__name__}; give the store of the kept "
            "results, hs.store.Store(folder)",
            data={"field": "store", "type": type(store).__name__},
        )
    lay = layout(craft, mesh_unchecked(craft, solve, store=store))
    return tuple(job for job in table_jobs(craft, lay, solve) if kept_table(store, job) is None)


def check_kept_store(store: Store | None) -> tuple[Store, Path]:
    """`store` and its folder, for a solve that takes the kept drag tables. Refuse
    (`InvalidDefinition`) no store, a store with no folder and a store that does not keep the
    kind `KIND` on disk (`kept_solve`)."""
    folder = None if store is None else store.folder
    if store is None or folder is None:
        raise InvalidDefinition(
            'viscous: the solve takes the kept drag tables (tables="kept"), but the build has no '
            "store with a folder; give one: hs.build(craft, mesh, solve, "
            "store=hs.store.Store(folder))",
            data={"field": "store"},
        )
    lost = [kind for kind in (KIND, ENDS_KIND) if kind not in store.on_disk]
    if lost:
        raise InvalidDefinition(
            'viscous: the solve takes the kept drag tables (tables="kept"), but the store keeps '
            f"the kinds {lost} in memory only (on_disk={sorted(store.on_disk)}): the maker "
            "writes the tables to the folder and this store would not read them; give a store "
            f"that keeps them on disk, hs.store.Store(folder)",
            data={"field": "store", "on_disk": sorted(store.on_disk)},
        )
    return store, folder


def kept_solve(craft: Craft, lay: Layout, solve: Solve, store: Store | None) -> Solve:
    """`solve` with the kept drag tables of `store` in place of `tables="kept"` (the order of
    `table_jobs`), with its declaration site. Each kept table takes the name of the airfoil of
    its job in this craft: the name is not in the key, so the table does not keep the name of
    the craft that made it first, and the viscous id is a function of this craft and the key.

    Refuse (`InvalidDefinition`) a kept solve with no store, with a store that has no folder
    (the jobs file goes in the folder), or with a store that does not keep the kind `KIND` on
    disk (`Store.on_disk`: the maker writes the tables to the folder, and such a store would not
    read them). Refuse (`MissingKeys`) when a table is not kept: the
    message lists each missing table (the airfoil, the hinge, the flap range, the Reynolds
    range, the parts that read it) and the one command that makes them all; the jobs are
    written to a file of the folder of the store (`write_jobs`). A solve with no `"kept"` is
    given back as it is."""
    if solve.tables != KEPT:
        return solve
    store, folder = check_kept_store(store)
    jobs = table_jobs(craft, lay, solve)
    found = {job.key: kept_table(store, job) for job in jobs}
    missing = [job for job in jobs if found[job.key] is None]
    if missing:
        path = write_jobs(missing, folder)
        command = make_command(path)
        head = (
            f'viscous: the solve takes the kept drag tables (tables="kept"); {len(missing)} of '
            f"the {len(jobs)} tables that the craft {craft.name!r} needs are not in the store "
            f"{folder}:"
        )
        whole = [job for job in missing if kept_sweeps(store, job) is None]
        hinged = any(job.hinge_x_over_c is not None for job in whole)
        short = len(missing) - len(whole)
        programs = ("; a table with a hinge also needs the programs `xfoil` and `cc` of the "
                    "system" if hinged else "")
        tail = ("Make them with this command (NeuralFoil, in the pixi environment `tables`"
                f"{programs}; the jobs are in {path}), then build again:")
        old = [] if not short else [
            (f"{short} of them are kept, but with no highest lift of the section "
             "(lift_ends): the command adds it and does not make them again.")]
        lines = [head, *(f"  - {job}" for job in missing), *old, tail, f"  {command}"]
        raise MissingKeys(
            "\n".join(lines),
            data={"missing": [job_document(job) | {"upper": None, "lower": None}
                              for job in missing],
                  "jobs_file": str(path), "command": command, "store": str(folder)},
        )
    tables = tuple(dataclasses.replace(table, name=job.airfoil.name)
                   for job in jobs if (table := found[job.key]) is not None)
    return dataclasses.replace(solve, tables=tables, declared_at=solve.declared_at)
