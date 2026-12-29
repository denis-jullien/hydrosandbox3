"""The kept cavitation tables: the cavitation number at which a section starts to cavitate, and the
one at which its lift may start to fall, by lift coefficient (design 2026-12-28, section 17).

    K = (p - p_v) / (1/2 rho V^2)

- `K_start`: the highest `-Cp` of the two sides (`kermeen1956`, `godo2023` 2.7). The table holds the
  highest value of four zones, the front and the rear part of each side, and the reader takes the
  highest of the four: the place of the lowest pressure jumps from the nose to the hinge when the
  flap turns, and a line between two flap angles through this corner was wrong by up to 0.19.
- `fall_up`, `fall_low`: `K_fall`, the highest `-Cp` of fixed places on the upper and on the lower
  side: the rule of the Navy (Hydrofoil Hydrodynamic Design, Volume II, 3.3.8 and 3.8) for the upper
  side. The lower side is the same rule turned over (choice). The rule did not pass its limit in the
  test of section 15.5: it is an estimate for a warning.

`scripts/make_tables.py` makes a table from the viscous pressure of XFOIL
(`scripts/section_pressure.py`), one for each job of the section tables (`table_jobs.table_jobs`),
and keeps it in the store under the kind `KIND`. No force reads it: `sim.cavitation` does.

`strip_cavitation` puts the tables of a craft on `CL_NODES` values of the lift, and `read_limits`
reads all the limits in one pass with the rule of the section drag (`drag_tables.read_strip_drag`):
linear in the flap angle, in `log10` of the Reynolds number and in the lift, and the end value
outside the axes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.section_table import (
    TABLE_ALPHA_DEG,
    make_command,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.errors import InvalidDefinition, MissingKeys
from hydrosandbox.health import HealthLine, Kind, build_notes
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.solver.drag_tables import (
    CL_NODES,
    StripTables,
    match_strips,
    pad_cells,
    uniform_axis,
)
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.table_jobs import TableJob, job_document, table_jobs, write_jobs
from hydrosandbox.store import Store, key_of

KIND: Final = "cavitation_table"
"""The kind of a kept cavitation table in the store."""

CAVITATION_MAKER_VERSION: Final = 1
"""The version of the maker, a number raised by hand and a part of each key. Raise it by 1 when a
change can change a value of a table: `scripts/section_pressure.py`, the shape of the flap, the
settings of XFOIL or an axis."""

FLAP_STEP_DEG: Final = 2.5
"""The largest step of the flap axis, deg (choice: section 17, limit 1)."""

CAVITATION_TABLE_HOLES_KIND = Kind("cavitation_table_holes")
"""The kind of the build note of a table with empty cells. Its subject: the name and the section of
the table. Its number: the count of the empty cells."""

_ARRAYS = ("re", "flap_rad", "cl", "limits")
LIMITS: Final = ("front_up", "rear_up", "front_low", "rear_low", "fall_up", "fall_low")
"""The rows of `CavitationTable.limits`: the four zones of `K_start`, then `K_fall` of each side."""

Array = NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class CavitationTable:
    """The cavitation limits of one section, transition forced (`TableJob.trip_x_over_c`).

    `section`, `name`, `hinge_x_over_c`: as in `SectionTable`. `tool`: the maker. `re` (R,),
    `flap_rad` (F,): the axes. `cl` (F, R, A) and `limits` (6, F, R, A), in the order of `LIMITS`:
    the lift coefficient and the limits, from the lowest to the highest lift, at most one for each
    incidence of `TABLE_ALPHA_DEG`; the places after the last one are NaN."""

    section: str
    name: str
    hinge_x_over_c: float | None
    tool: str
    re: Array
    flap_rad: Array
    cl: Array
    limits: Array

    def __post_init__(self) -> None:
        shape = (self.flap_rad.size, self.re.size, TABLE_ALPHA_DEG.size)
        if self.cl.shape != shape or self.limits.shape != (len(LIMITS), *shape):
            raise InvalidDefinition(
                f"cavitation table {self.name}: cl has the shape {self.cl.shape} and limits "
                f"{self.limits.shape}, the axes need {shape} and {(len(LIMITS), *shape)}",
                data={"section": self.section})


def cavitation_axes(job: TableJob) -> tuple[Array, Array]:
    """The flap axis (rad) and the Reynolds axis of the table of `job`."""
    flaps = (np.zeros(1) if job.flap_range_rad is None
             else table_flap_axis(job.flap_range_rad, FLAP_STEP_DEG))
    return flaps, table_re_axis(*job.re_range)


def cavitation_key(job: TableJob) -> str:
    """The key of the cavitation table of `job` in the store."""
    return key_of(KIND, CAVITATION_MAKER_VERSION, job.section, job.hinge_x_over_c,
                  None if job.flap_range_rad is None else list(job.flap_range_rad),
                  list(job.re_range), job.n_crit, job.trip_x_over_c)


def keep_cavitation(store: Store, job: TableJob, table: CavitationTable) -> None:
    """Keep `table` in `store` under the key of `job`."""
    fault = _mismatch(job, table)
    if fault:
        raise InvalidDefinition(f"cavitation table of {job.airfoil.name}: {fault} of the table is "
                                "not that of the job", data={"fault": fault})
    arrays: dict[str, Any] = {name: getattr(table, name) for name in _ARRAYS}
    store.put(KIND, cavitation_key(job), arrays | {"tool": np.asarray(table.tool)},
              job_document(job))


def kept_cavitation(store: Store, job: TableJob) -> CavitationTable | None:
    """The cavitation table of `job` that `store` keeps, with the name of the airfoil of `job`, or
    None. A file that is not the table of its key is refused (`InvalidDefinition`)."""
    key = cavitation_key(job)
    kept = store.get(KIND, key)
    if kept is None:
        return None
    try:
        table = CavitationTable(
            job.section, job.airfoil.name, job.hinge_x_over_c, str(kept.arrays["tool"]),
            **{name: np.asarray(kept.arrays[name], float) for name in _ARRAYS})
        fault = ("section" if kept.record["section"] != job.section else _mismatch(job, table))
    except (InvalidDefinition, KeyError) as error:
        fault = str(error)
    else:
        if not fault:
            return table
    raise InvalidDefinition(
        f"cavitation table {KIND}/{key}.npz of the store does not match its key ({fault}); delete "
        "the two files of the key and make the table again", data={"key": key, "fault": fault})


def _mismatch(job: TableJob, table: CavitationTable) -> str:
    """What of `table` is not that of `job`, or an empty text."""
    flaps, re = cavitation_axes(job)
    for name, same in (("section", table.section == job.section),
                       ("hinge", table.hinge_x_over_c == job.hinge_x_over_c),
                       ("flap axis", np.array_equal(table.flap_rad, flaps)),
                       ("Reynolds axis", np.array_equal(table.re, re))):
        if not same:
            return name
    return ""


def by_lift(table: CavitationTable) -> tuple[Array, Array, Array, list[tuple[int, int]]]:
    """The limits of `table` on `CL_NODES` values of the lift, uniform between the lowest and the
    highest lift of each cell: `(limits (6, F, R, CL_NODES), cl_low (F, R), cl_high (F, R), empty
    cells)`. An empty cell gets the values of the nearest flap angle that has some at its Reynolds
    number, else those of the nearest cell."""
    flaps, res = table.flap_rad.size, table.re.size
    values = np.full((len(LIMITS), flaps, res, CL_NODES), np.nan)
    low, high = np.full((flaps, res), np.nan), np.full((flaps, res), np.nan)
    empty: list[tuple[int, int]] = []
    for f in range(flaps):
        for r in range(res):
            rows = np.flatnonzero(np.isfinite(table.cl[f, r]))
            if rows.size < 2:
                empty.append((f, r))
                continue
            lift = table.cl[f, r, rows]
            low[f, r], high[f, r] = lift[0], lift[-1]
            grid = np.linspace(lift[0], lift[-1], CL_NODES)
            for out, limit in zip(values, table.limits, strict=True):
                out[f, r] = np.interp(grid, lift, limit[f, r, rows])
    if len(empty) == flaps * res:
        raise InvalidDefinition(f"cavitation table {table.name}: it has no value",
                                data={"section": table.section})
    full = np.argwhere(np.isfinite(low))
    for f, r in empty:
        away = np.abs(full[:, 0] - f) + flaps * np.abs(full[:, 1] - r)
        f1, r1 = full[int(np.argmin(away))]
        low[f, r], high[f, r] = low[f1, r1], high[f1, r1]
        values[:, f, r] = values[:, f1, r1]
    return values, low, high, empty


@dataclass(frozen=True, eq=False)
class StripLimits:
    """The limits of the strips of a craft. `tables`: the axes, the lift range of each cell and the
    match of the strips to the tables, as for the section drag, with the first limit in the place of
    the drag coefficient. `values` (T, Fmax, Rmax, CL_NODES, 6): all the limits, in the order of
    `LIMITS`."""

    tables: StripTables
    values: Array


def read_limits(limits: StripLimits, cl: Array, speed_ms: Array, chord_m: Array, flap: Array
                ) -> tuple[Array, Array, Array]:
    """The limits (6, S) of each strip and the ends (S,), (S,) of the lift of its table. The
    arguments and the rule are those of `drag_tables.read_strip_drag`, in one pass for all the
    limits: a read for each limit takes 1.1 ms for each step of the POC. A lift that is not a number
    gives limits that are not numbers."""
    t = limits.tables
    log_re = np.log10(np.maximum(np.abs(speed_ms) * chord_m / t.viscosity_m2s, 1e-300))
    table = t.strip_table.T
    flaps, res = t.n_flap[table], t.n_re[table]
    x = np.clip((flap - t.flap0[table]) / t.dflap[table], 0.0, flaps - 1)
    y = np.clip((log_re - t.log_re0[table]) / t.dlog_re[table], 0.0, res - 1)
    f0, r0 = x.astype(np.intp), y.astype(np.intp)
    f = np.stack([f0, f0, np.minimum(f0 + 1, flaps - 1), np.minimum(f0 + 1, flaps - 1)])
    r1 = np.minimum(r0 + 1, res - 1)
    r = np.stack([r0, r1, r0, r1])
    wf, wr = x - f0, y - r0
    weight = np.stack([(1.0 - wf) * (1.0 - wr), (1.0 - wf) * wr, wf * (1.0 - wr), wf * wr])
    weight *= np.stack([1.0 - t.strip_mix, t.strip_mix])  # (4 cells, 2 tables, S)
    low, high = t.cl_low[table, f, r], t.cl_high[table, f, r]
    good = np.isfinite(cl)
    z = np.clip((np.where(good, cl, 0.0) - low) / (high - low), 0.0, 1.0) * (CL_NODES - 1)
    j = np.minimum(z.astype(np.intp), CL_NODES - 2)
    wz = z - j
    _, nf, nr, nz, count = limits.values.shape
    flat = limits.values.reshape(-1, count)
    at = ((table * nf + f) * nr + r) * nz + j
    found = (np.einsum("cts,ctsl->ls", weight * (1.0 - wz), flat[at])
             + np.einsum("cts,ctsl->ls", weight * wz, flat[at + 1]))
    return (np.where(good, found, np.nan), (weight * low).sum(axis=(0, 1)),
            (weight * high).sum(axis=(0, 1)))


def strip_cavitation(craft: Craft, lay: Layout, solve: Solve, store: Store | None
                     ) -> tuple[StripLimits, tuple[HealthLine, ...]]:
    """The limits of the strips of `lay` from the kept tables of `store`, and a note for each table
    with empty cells. Refused: a store with no folder (`InvalidDefinition`) and a missing table
    (`MissingKeys`): the message gives the command that makes the tables that miss."""
    if store is None or store.folder is None or KIND not in store.on_disk:
        raise InvalidDefinition(
            "cavitation: the warning reads the kept cavitation tables; give a store with a folder "
            f"that keeps {KIND!r} on disk: hs.build(craft, mesh, solve, store=hs.Store(folder), "
            "cavitation=True)", data={"field": "store"})
    jobs = table_jobs(craft, lay, solve)
    found = [kept_cavitation(store, job) for job in jobs]
    missing = [job for job, table in zip(jobs, found, strict=True) if table is None]
    if missing:
        path = write_jobs(missing, store.folder, kind=KIND)
        command = make_command(path)
        head = (f"cavitation: {len(missing)} of the {len(jobs)} cavitation tables that the craft "
                f"{craft.name!r} needs are not in the store {store.folder}:")
        tail = ("Make them with this command (it needs the programs `xfoil` and `cc` of the "
                "system), then build again, or build with cavitation=False:")
        raise MissingKeys(
            "\n".join((head, *(f"  - {job}" for job in missing), tail, f"  {command}")),
            data={"missing": [cavitation_key(job) for job in missing], "jobs_file": str(path),
                  "command": command, "store": str(store.folder)})
    tables = tuple(table for table in found if table is not None)
    strip_table, strip_mix, _ = match_strips(craft, lay, tables)
    cells = [by_lift(table) for table in tables]
    notes = build_notes(
        CAVITATION_TABLE_HOLES_KIND.line(
            f"cavitation: section {table.name!r} ({table.section}): XFOIL has no solution in "
            f"{len(empty)} of {table.cl.shape[0] * table.cl.shape[1]} cells; the warning takes the "
            "nearest flap angle there", subject=(table.name, table.section), number=len(empty))
        for table, (_, _, _, empty) in zip(tables, cells, strict=True) if empty)
    axes_re = [uniform_axis(np.log10(t.re), "re", "cavitation table") for t in tables]
    axes_flap = [uniform_axis(t.flap_rad, "flap_rad", "cavitation table") for t in tables]
    flaps = max(t.flap_rad.size for t in tables)
    res = max(t.re.size for t in tables)

    def stacked(arrays: list[Array]) -> Array:
        return np.stack([pad_cells(array, flaps, res) for array in arrays])

    first = StripTables(
        log_re0=np.array([a[0] for a in axes_re]), dlog_re=np.array([a[1] for a in axes_re]),
        flap0=np.array([a[0] for a in axes_flap]), dflap=np.array([a[1] for a in axes_flap]),
        n_re=np.array([t.re.size for t in tables], dtype=np.int64),
        n_flap=np.array([t.flap_rad.size for t in tables], dtype=np.int64),
        cl_low=stacked([c[1] for c in cells]), cl_high=stacked([c[2] for c in cells]),
        cd=stacked([c[0][0] for c in cells]), strip_table=strip_table, strip_mix=strip_mix,
        viscosity_m2s=solve.viscosity_m2s)
    values = np.stack([stacked([c[0][k] for c in cells]) for k in range(len(LIMITS))], axis=-1)
    return StripLimits(first, values), notes
