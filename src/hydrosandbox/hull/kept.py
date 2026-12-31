"""The station tables of an `hs.Hull`, made one time and kept in a store.

`make_tables(hull, store)` makes them (about 15 s for the MiniPOC with 8 workers) and
keeps them; `kept_tables(hull, store)` reads them, and gives None when the store does not have
them. A time march never makes them: `hs hull <path>` does.

The tables are in the axes of the body with the origin at the origin of the FILE (its unit and
its axes are applied, its place `at_m` is not). So two hulls with one file share their tables,
and a hull that moves keeps them. The key holds the SHA-256 of the file, its unit, its axes, its
`stern_edge_x_m` when it has one, the grids and `VERSION`. The mass, the centre of gravity and
the water density are not in it.

A hull with `wave_drag` has the tables of its wave drag too (`hydrosandbox.hull.wave`): `make_wave`
and `kept_wave`, with a key of their own. They are divided by the density and hold the standard
gravity. It has the tables of the waves that it makes by its motion (`hydrosandbox.hull.radiation`)
too: `make_radiation` and `kept_radiation`; they read the distance to the other hull of a pair
(`apart_m`). `kept_strips` reads all that a hull needs and gives it ready for a load.
"""

from collections.abc import Iterable
from dataclasses import fields

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._site import files_from_hint
from hydrosandbox.definition.hull import Hull
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.hull import radiation, wave
from hydrosandbox.hull.forces import Fluid, HullStrips
from hydrosandbox.hull.tables import PANELS, StationTables, station_tables
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.stl import read as read_stl
from hydrosandbox.store import Store, file_hash, key_of

__all__ = ["BUDGET", "HEEL_DEG", "IMMERSIONS", "KIND", "RADIATION_KIND", "RADIATION_VERSION",
           "STATIONS", "VERSION", "WAVE_KIND", "WAVE_VERSION", "apart_m", "kept_radiation",
           "kept_strips", "kept_tables", "kept_wave", "make_radiation", "make_tables", "make_wave",
           "radiation_key", "tables_key", "triangles", "wave_key"]

KIND = "hull_tables"
VERSION = 1  # raise it when a change of the code changes a table
WAVE_KIND = "hull_wave_tables"
WAVE_VERSION = 2  # as VERSION, for the wave tables: also for a change of the strip method
RADIATION_KIND = "hull_radiation_tables"
RADIATION_VERSION = 1  # as VERSION, for the tables of the waves that the hull makes by its motion
STATIONS = 60
HEEL_DEG = tuple(float(h) for h in range(-30, 31, 5))
IMMERSIONS = 32
BUDGET = 1_000_000  # triangles


def tables_key(hull: Hull) -> str:
    """The key of the tables of `hull` in a store (module docstring)."""
    edge = [] if hull.stern_edge_x_m is None else [hull.stern_edge_x_m]
    return key_of(VERSION, hull.sha256, hull.placement.unit, list(hull.placement.axes),
                  STATIONS, list(HEEL_DEG), IMMERSIONS, PANELS, *edge)


def wave_key(hull: Hull) -> str:
    """The key of the wave tables of `hull` in a store: the key of its tables and the grids."""
    return key_of(WAVE_VERSION, tables_key(hull), list(wave.FROUDE), list(wave.SLOPE), wave.DEPTHS,
                  wave.PLACES, wave.LEVELS, wave.ANGLES, G_MS2)


def apart_m(hull: Hull, hulls: Iterable[Hull]) -> float:
    """The distance of `hull` to the middle plane when one of `hulls` makes a pair with it: the same
    file at the same place on the other side, with `wave_drag` too. Else 0: the hull is alone."""
    x, y, z = hull.placement.at_m
    paired = y != 0.0 and any(
        other.wave_drag and other.placement.at_m == (x, -y, z)
        and tables_key(other) == tables_key(hull) for other in hulls)
    return abs(y) if paired else 0.0


def radiation_key(hull: Hull, apart: float) -> str:
    """The key of the tables of the waves that `hull` makes in a store. `apart`: `apart_m`."""
    return key_of(RADIATION_VERSION, tables_key(hull), apart, radiation.WAVES, radiation.REACH,
                  radiation.RANK, radiation.DECAY, radiation.LID, radiation.BEACH)


def triangles(hull: Hull) -> NDArray[np.float64]:
    """The triangles (T, 3, 3) of the file of `hull`: metres, body axes, the origin of the file.
    Refused (`InvalidDefinition`): no file, a file that changed after the hull was made, and a
    mesh whose volume is not positive (its triangles are not outward)."""
    if not hull.file.is_file():
        raise InvalidDefinition(
            f"hull {hull.name!r}: there is no file at {hull.file}"
            f"{files_from_hint(hull.path, str(hull.file))}", data={"file": str(hull.file)})
    if file_hash(hull.file) != hull.sha256:
        raise InvalidDefinition(
            f"hull {hull.name!r}: the file {hull.file} changed after the hull was made; load the "
            "craft again", data={"file": str(hull.file), "sha256": hull.sha256})
    points, corners, _ = read_stl(hull.file, BUDGET)
    body = hull.placement.to_body(points * hull.placement.unit_m) - hull.placement.at_m
    found = body[corners]
    volume = float(np.einsum("ij,ij->", found[:, 0], np.cross(found[:, 1], found[:, 2]))) / 6.0
    if volume <= 0.0:
        raise InvalidDefinition(
            f"hull {hull.name!r}: the mesh {hull.file} has the volume {volume:g} m3; give one "
            "closed surface with its triangles outward",
            data={"file": str(hull.file), "volume_m3": volume})
    return found


def kept_tables(hull: Hull, store: Store) -> StationTables | None:
    """The tables of `hull` in `store`, or None."""
    found = store.get(KIND, tables_key(hull))
    if found is None:
        return None
    return StationTables(length_m=float(found.record["length_m"]), **found.arrays)


def make_tables(hull: Hull, store: Store | None = None, *, workers: int = 1) -> StationTables:
    """The tables of `hull`: those that `store` keeps, else new ones, kept in `store`. `workers` >
    1 needs a `__main__` guard in the caller."""
    found = None if store is None else kept_tables(hull, store)
    if found is not None:
        return found
    try:
        made = station_tables(triangles(hull), stations=STATIONS, heel_rad=np.radians(HEEL_DEG),
                              immersions=IMMERSIONS, from_x_m=hull.stern_edge_x_m,
                              workers=workers)
    except ValueError as error:  # a mesh that is not closed, an edge outside it
        raise InvalidDefinition(f"hull {hull.name!r}: {error} ({hull.file})",
                                data={"file": str(hull.file)}) from error
    if store is not None:
        store.put(KIND, tables_key(hull),
                  {each.name: getattr(made, each.name) for each in fields(made)
                   if each.name != "length_m"},
                  {"length_m": made.length_m, "hull": hull.name, "file": hull.path})
    return made


def kept_wave(hull: Hull, store: Store) -> wave.WaveTables | None:
    """The wave tables of `hull` in `store`, or None."""
    found = store.get(WAVE_KIND, wave_key(hull))
    return None if found is None else wave.WaveTables(**found.arrays)


def make_wave(hull: Hull, tables: StationTables, store: Store | None = None) -> wave.WaveTables:
    """The wave tables of `hull` with its station `tables`: those that `store` keeps, else new
    ones, kept in `store`."""
    found = None if store is None else kept_wave(hull, store)
    if found is not None:
        return found
    # The drag divided by the density does not read the density or the viscosity.
    strips = HullStrips(tables, (0.0, 0.0, 0.0), Fluid(1.0, 1e-6, G_MS2))
    made = wave.wave_tables(triangles(hull), deepest_m=float(tables.immersion_m[-1]),
                            gravity_ms2=G_MS2, strips=strips.steady_pressure_drag)
    if store is not None:
        store.put(WAVE_KIND, wave_key(hull),
                  {each.name: getattr(made, each.name) for each in fields(made)},
                  {"hull": hull.name, "file": hull.path})
    return made


def kept_radiation(hull: Hull, apart: float, store: Store) -> radiation.RadiationTables | None:
    """The tables of the waves that `hull` makes in `store`, or None. `apart`: `apart_m`."""
    found = store.get(RADIATION_KIND, radiation_key(hull, apart))
    return None if found is None else radiation.RadiationTables(
        beam_m=float(found.record["beam_m"]), apart_m=apart, **found.arrays)


def make_radiation(hull: Hull, apart: float, tables: StationTables, store: Store | None = None, *,
                   workers: int = 1) -> radiation.RadiationTables:
    """The tables of the waves that `hull` makes, with its station `tables`: those that `store`
    keeps, else new ones, kept in `store`. `apart`: `apart_m`; `workers`: `make_tables`."""
    found = None if store is None else kept_radiation(hull, apart, store)
    if found is not None:
        return found
    made = radiation.radiation_tables(triangles(hull), tables, apart_m=apart, workers=workers)
    if store is not None:
        store.put(RADIATION_KIND, radiation_key(hull, apart),
                  {each.name: getattr(made, each.name) for each in fields(made)
                   if each.name not in ("beam_m", "apart_m")},
                  {"beam_m": made.beam_m, "hull": hull.name, "file": hull.path})
    return made


def kept_strips(hull: Hull, store: Store, fluid: Fluid, apart: float = 0.0) -> HullStrips | None:
    """`hull` ready for its load, from the tables in `store`; None when one of them is not there.
    `apart`: `apart_m`."""
    tables = kept_tables(hull, store)
    waves = kept_wave(hull, store) if hull.wave_drag else None
    made = kept_radiation(hull, apart, store) if hull.wave_drag else None
    if tables is None or (hull.wave_drag and (waves is None or made is None)):
        return None
    return HullStrips(tables, hull.placement.at_m, fluid,
                      sharp_stern=hull.stern_edge_x_m is not None, wave=waves, radiation=made)
