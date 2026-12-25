"""A hull body of a craft: one closed mesh that the water can touch (hull contact design, 3).

`hs.Hull(name, path, placement, stern_edge_x_m=None, wave_drag=False)`:

- `name`: the name of the hull. Two hulls of one craft cannot have one name.
- `path`: the path of an STL file: one closed surface, with its triangles outward. A relative
  path is from the folder of the Python file that makes the hull (as `hs.Reference`).
- `placement`: where the file is (`hs.Placement`): its unit, its axes and the place of its
  origin, against the axes of the craft file.
- `stern_edge_x_m`: the sharp edge where the flat bottom ends and the water leaves the hull, in m
  forward of the origin of the file. The hull of the tables ends there: what is behind it (a
  bevel) has no water load. A bottom that goes up behind the edge would read as a strong false
  suction. The static pressure on the bottom then has its backward part too
  (`hydrosandbox.hull.forces`). None (the default): the hull ends where its mesh ends, and there
  is no backward part.
- `wave_drag`: True for a slender hull that is upright and does not plane (a hull of a catamaran):
  its load then has the drag of the waves that it makes in steady motion (`hydrosandbox.hull.wave`).
  Not with a `stern_edge_x_m`.

A craft with two hulls gives two `hs.Hull`; the two can have one file. A hull is fixed to the
body. It is not a part: it has no lattice, and the mass of the body has its mass.

The hull reads its file one time for its SHA-256, as a reference does. The path is in the whole id
of the craft only; the other fields are in the layer `hull` (`hs.CraftIds`). A craft with no hull
has the document and the ids that it had before the hulls came.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from hydrosandbox._checks import check_name, check_type, is_real, refused
from hydrosandbox._site import caller_folder, caller_site
from hydrosandbox.axes import Axes
from hydrosandbox.definition.reference_file import hashed_file
from hydrosandbox.placement import Placement

__all__ = ["Hull"]

_AT_ORIGIN = Placement(declared_at="hs.Hull")


@dataclass(frozen=True, init=False)
class Hull:
    """A hull body of a craft (module docstring). `sha256`, `located` and `declared_at` are as
    for `hs.Reference`."""

    name: str
    path: str
    placement: Placement
    sha256: str
    located: str = field(compare=False, repr=False)
    declared_at: str = field(compare=False, repr=False)
    stern_edge_x_m: float | None = None  # a default: a document of before has no such field
    wave_drag: bool = False  # as above

    def __init__(
        self,
        name: str,
        path: str | os.PathLike[str],
        placement: Placement = _AT_ORIGIN,
        *,
        stern_edge_x_m: float | None = None,
        wave_drag: bool = False,
        sha256: str = "",
        located: str = "",
        declared_at: str | None = None,
    ) -> None:
        site = caller_site() if declared_at is None else declared_at
        check_name("hull", name, site)
        owner = f"hull {name!r}"
        if not isinstance(path, str | os.PathLike) or not os.fspath(path):
            raise refused(owner, f"path={path!r} is not a path", site, field="path")
        written = os.fspath(path)
        if not written.lower().endswith(".stl"):
            raise refused(owner, f"path={written!r} must end with .stl", site, field="path")
        if placement is _AT_ORIGIN:
            placement = Placement(declared_at=site)
        check_type(owner, "placement", placement, Placement, site)
        if stern_edge_x_m is not None:
            if not is_real(stern_edge_x_m) or not math.isfinite(stern_edge_x_m):
                raise refused(owner, f"stern_edge_x_m={stern_edge_x_m!r} is not a finite number or "
                              "None", site, field="stern_edge_x_m")
            stern_edge_x_m = float(stern_edge_x_m)
        check_type(owner, "wave_drag", wave_drag, bool, site)
        if wave_drag and stern_edge_x_m is not None:
            raise refused(owner, "wave_drag=True is for a slender hull; with a stern_edge_x_m the "
                          "hull is a planing surface, which has its own backward force", site,
                          field="wave_drag")
        sha256, located = hashed_file(owner, "hull", written, sha256, located, caller_folder(),
                                      site)
        for key, value in (("name", name), ("path", written), ("placement", placement),
                           ("stern_edge_x_m", stern_edge_x_m), ("wave_drag", wave_drag),
                           ("sha256", sha256), ("located", located), ("declared_at", site)):
            object.__setattr__(self, key, value)

    @property
    def file(self) -> Path:
        """The file to read: where the bytes were read, else `path` from the current folder."""
        return Path(self.located or self.path)

    def turned(self, axes: Axes, site: str) -> Hull:
        """This hull written in a craft file in the axes `axes`: its placement against the body
        axes (`Placement.turned`), with the site `site` (the caller marks it)."""
        return replace(self, placement=self.placement.turned(axes), declared_at=site)
