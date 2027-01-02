"""Copy a store of section tables and make the lift of each flap weaker.

    pixi run python scripts/weak_flap_store.py --store <folder> --out <new folder> --factor 0.8

The section tables are for a sealed flap. A hinge gap takes lift from the flap. This tool makes the
tables of such a flap in the simplest way: at each setting, Reynolds number and incidence

    cl(flap) = cl(0) + factor * (cl(flap) - cl(0))

`cl(0)` is linear between the two flap nodes around 0, as the solver reads a table. So the lift at
flap 0 does not change. A table with no flap does not change. With factor 1 each array has the same
bits.

What does not change: `cd`, `cm`, the hinge moment `ch` and its lift `ch_cl` at each node. A real
gap changes them too. Two results of this:

- The solver reads `cd` by the lift of the strip, with the changed `cl`. So at one lift and one flap
  angle the drag can change a little.
- The solver reads `ch` by the lift of the strip, with `ch_cl`, which does not change. So at one
  lift and one flap angle the hinge moment stays, but at one incidence and one flap angle it
  changes, as the lift there is another one.

`ch_cl_gap` is copied and is out of date in a changed table: it is the largest difference between
`ch_cl` and the `cl` before the change. The solver uses it only for a note of the build.

The new folder has `drag_table/` (the same keys and records: the solver finds a table by its key,
and the key does not hold the lift), `section_ends/` (the highest lift of each section at flap 0, as
it is: the flap does not change it) and `weak_flap.json`: the factor, the store that was read, and
the digest of each table before and after. The folder `trim` is not copied: a trim of the full flap
is false for the weaker one. Never copy the new tables into a normal store: only `weak_flap.json`
says that they are changed. It is written before the tables. After a stop the folder can be
incomplete: compare its tables with those that `weak_flap.json` names, or delete it.

It refuses a factor outside 0 to 1, an output folder that exists or is inside the repository, a
store with no section tables, and a table with a hinge and only one flap angle.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import shutil
from pathlib import Path

import numpy as np

from hydrosandbox.definition.section_table import SectionTable
from hydrosandbox.solver.table_jobs import ENDS_KIND, KIND

ROOT = Path(__file__).resolve().parents[1]
RECORD = "weak_flap.json"
"""The file of the new folder that says what was changed."""


def weaker(table: SectionTable, factor: float) -> SectionTable:
    """`table` with `factor` times the lift of its flap (module docstring). A table with no hinge
    comes back as it is."""
    if table.hinge_x_over_c is None:
        return table
    flap = table.flap_rad
    if flap.size < 2:
        raise ValueError(f"the table of {table.name} has a hinge but only one flap angle: there is "
                         "no flap lift to change")
    if not flap[0] <= 0.0 <= flap[-1]:
        raise ValueError(f"the flap axis of {table.name} does not hold 0: {flap.tolist()} rad")
    high = min(int(np.searchsorted(flap, 0.0, side="right")), flap.size - 1)
    part = (0.0 - flap[high - 1]) / (flap[high] - flap[high - 1])
    zero = (1.0 - part) * table.cl[:, high - 1] + part * table.cl[:, high]
    # This form of the equation keeps the bits of `cl` with factor 1.
    return dataclasses.replace(
        table, cl=table.cl - (1.0 - factor) * (table.cl - zero[:, None]))


def write_store(store: Path, out: Path, factor: float) -> dict[str, object]:
    """Write the new folder `out` and give its record. All tables are calculated first, so a table
    that is refused leaves no folder. The record is written before the tables, so a stop leaves no
    changed table without its mark."""
    tables: dict[str, object] = {}
    changed: dict[Path, SectionTable | None] = {}   # None: a table with no flap, copied as it is
    for file in sorted((store / KIND).glob("*.npz")):
        old = SectionTable.read(file)
        new = weaker(old, factor)
        changed[file] = None if new is old else new
        tables[file.stem] = {"name": old.name, "flap": old.hinge_x_over_c is not None,
                             "digest_before": old.digest, "digest": new.digest}
    record: dict[str, object] = {"factor": factor, "store": str(store), "tables": tables}
    (out / KIND).mkdir(parents=True)
    (out / RECORD).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    for file, table in changed.items():
        if table is None:
            shutil.copyfile(file, out / KIND / file.name)
        else:
            np.savez(out / KIND / file.name, **table.file_arrays())
        shutil.copyfile(file.with_suffix(".json"), out / KIND / f"{file.stem}.json")
    if (store / ENDS_KIND).is_dir():
        shutil.copytree(store / ENDS_KIND, out / ENDS_KIND)
    return record


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--store", type=Path, required=True, help="the store that is read")
    ap.add_argument("--out", type=Path, required=True, help="the new folder")
    ap.add_argument("--factor", type=float, required=True, help="0 to 1; 1 is the full flap")
    a = ap.parse_args(argv)
    store, out = a.store.resolve(), a.out.resolve()
    if not 0.0 <= a.factor <= 1.0:
        ap.error(f"the factor must be 0 to 1, got {a.factor}")
    if out.is_relative_to(ROOT):
        ap.error(f"the new folder must be outside the repository, got {out}")
    if out.exists():
        ap.error(f"the new folder exists: {out}")
    if not any((store / KIND).glob("*.npz")):
        ap.error(f"{store} has no section tables ({KIND}/*.npz)")
    print(json.dumps(write_store(store, out, a.factor), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
