"""`hs hull`: make the station tables of each hull of a craft (`hs.Craft(hulls=...)`) and keep
them. A time march reads the kept tables and never makes them (`hydrosandbox.hull.kept`)."""

from __future__ import annotations

import argparse
import os
import time
from typing import Any

from hydrosandbox.cli.output import SUCCESS, emit
from hydrosandbox.cli.project import store_of
from hydrosandbox.cli.target import head_line, load_target
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.hull.kept import (
    apart_m,
    kept_radiation,
    kept_tables,
    kept_wave,
    make_radiation,
    make_tables,
    make_wave,
    tables_key,
)

NO_HULL_NOTE = "the craft has no hull (hs.Craft(hulls=...) is empty)"

KEPT = "the folder of the kept results: the station tables of each hull"

HULL_HELP = (
    "Make the station tables of each hull of the craft (hs.Craft(hulls=...)): the wet area, the "
    "centroid, the beam, the wet girth and the added mass of 60 stations against heel (-30 to 30 "
    "deg) and immersion, and the waves and the wave drag of a hull with "
    "wave_drag=True. They are made one time "
    "for each file, unit and axes, and kept. The "
    "volume of the tables is printed: compare it with that of the CAD model.")


def run_hull(args: argparse.Namespace) -> int:
    if args.workers < 1:
        raise InvalidDefinition(f"--workers {args.workers}: give a count of 1 or more",
                                data={"field": "--workers", "value": args.workers})
    target = load_target(args.path)
    craft = target.craft
    store = store_of(args)
    rows: list[dict[str, Any]] = []
    for hull in craft.hulls:
        start, apart = time.monotonic(), apart_m(hull, craft.hulls)
        read = store is not None and kept_tables(hull, store) is not None and (
            not hull.wave_drag or (kept_wave(hull, store) is not None
                                   and kept_radiation(hull, apart, store) is not None))
        tables = make_tables(hull, store, workers=args.workers)
        if hull.wave_drag:
            make_wave(hull, tables, store)
            make_radiation(hull, apart, tables, store, workers=args.workers)
        upright = int(abs(tables.heel_rad).argmin())
        rows.append({
            "name": hull.name, "file": hull.path, "at_m": list(hull.placement.at_m),
            "key": tables_key(hull), "read": read, "time_s": time.monotonic() - start,
            "wave_drag": hull.wave_drag,
            "volume_m3": float(tables.area_m2[:, upright, -1].sum()) * tables.length_m})
    note = None if craft.hulls else NO_HULL_NOTE
    if args.json:
        emit({"craft": {"name": craft.name, "id": craft.id}, "set": target.set_name,
              "hulls": rows, **({} if note is None else {"note": note})})
        return SUCCESS
    print(head_line(target))
    if note is not None:
        print(note)
    for row in rows:
        place = ", ".join(f"{value:g}" for value in row["at_m"])
        print(f"hull {row['name']}")
        print(f"  file: {row['file']}, its origin at body ({place}) m")
        print(f"  volume of the tables: {row['volume_m3'] * 1e3:.3f} l")
        print(f"  tables{' with the waves' if row['wave_drag'] else ''}: {row['key']}, "
              + ("read from the store" if row["read"] else f"made in {row['time_s']:.0f} s"))
    return SUCCESS


def default_workers() -> int:
    """Half of the logical processors, 8 at most: one for each fast core of a laptop."""
    return max(1, min(8, (os.cpu_count() or 1) // 2))
