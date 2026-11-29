"""Rhino files (`.3dm`) through the library rhino3dm, for display and for a measure. No physics.

rhino3dm (PyPI, MIT) is the Python face of openNURBS. The pixi line is `RHINO_PIXI_LINE`, the
pip extra is `hydrosandbox[rhino]`. Only this module imports it, and only inside its functions:
so `import hydrosandbox` does not import it, and a function that needs it raises
`InvalidDefinition` with the name of the package when it is not installed. No other module sees
a type of rhino3dm: the records of this module give texts, numbers and numpy arrays. Each
length and each array is in the unit and in the axes of the file.

Read: `open_file(path, site)` gives a `RhinoFile`.

- `RhinoFile.unit`: the unit of the model (`mm`, `m`, `inch`; another unit by its openNURBS
  name in lower case, such as `centimeters`; an empty text when the file gives no unit).
- `RhinoFile.layers`: the full path of each layer, in the order of the layer table;
  `RhinoFile.layers_visible`: for each layer, true when it and each parent layer are visible.
- `RhinoFile.texts`: the texts of the document (Rhino: document user text), by key.
- `RhinoFile.objects()` gives the objects of the model in the order of the file. An object of a
  block definition is not given alone. A block instance gives the objects of its definition,
  with the transform of the instance (and of each instance that holds it) applied to their
  points; `RhinoObject.blocks` gives the names of the block definitions, outer first. An
  instance whose definition is not in the file, a member that is not in the file, or blocks
  nested deeper than `BLOCK_DEPTH` give a `RhinoObject` of the kind `InstanceReference` with
  its `problem`.
- `RhinoObject.layer`: the layer of the object; for an object of a block, the layer of the
  outer instance (where the person put the block). `visible` is false when the object, its
  layer or a parent layer is hidden, or for an object of a block, when its instance is not
  visible. `colour`: the colour of the object, of its layer, or of its instance (by the colour
  source of the object; the colour of a material is not read: the layer colour is used).
- `RhinoObject.kind`: the openNURBS object type (`Mesh`, `Brep`, `Extrusion`, `Surface`,
  `Curve`, `SubD`, `Annotation`, ...).
- Faces: `RhinoObject.faces()` gives the faces of a `Brep`, of a `Surface` (one face), and of
  an `Extrusion` (the faces of the Brep that rhino3dm makes from it). A `Mesh` and an
  `Extrusion` have one stored mesh for the whole object (`RhinoObject.stored_mesh`; its count
  of quads and triangles as stored: `RhinoObject.stored_face_counts`); a face of a Brep has its
  own (`RhinoFace.stored_mesh`). Rhino stores the meshes in the file when it saves it; a file
  saved with the option that leaves them out has none.
- Points: `RhinoObject.points()` gives the place of a point object, and the points of a
  polyline or a line (a closed polyline gives its first point again at its end).
- A stored mesh as arrays: one call `ToPoint3dArray` for the points, then `np.fromiter` over
  their coordinates; the faces one at a time (`Faces[i]`, four indices, the last two equal for
  a triangle). rhino3dm 8.35 has no array access that is faster (measured 2026-11-29 on a mesh
  of 160 000 quads: 0.64 s for the 160 801 points, 0.25 s for the faces). A quad gives two
  triangles; the counts come first (`stored_size`), with no array.
- A whole surface (`RhinoFace.is_whole_surface`): the face has one loop, and that loop runs on
  the sides of the parameter rectangle of its surface. rhino3dm gives no trim curve and no iso
  flag of a trim; the test is `Brep.IsSurface` of a copy of the face, the rule of openNURBS
  (`ON_Brep::FaceIsSurface`: one loop, and each trim of it has the iso flag of a side W, S, E
  or N; a side can be cut in more than one trim). Measured on `EFoil_V1.3dm`: faces of one
  loop with 4 to 9 trims are whole; 1 899 faces of one loop with 4 trims are not. So the count
  of trims does not decide. A face of a sphere (two sides at a pole) is whole.
- `RhinoFace.evaluate(deflection_in_file_unit, largest_count)`: points of the exact surface
  (`PointAt`) on a grid in its two parameters, as two triangles for each grid cell. The grid
  starts with `START_CELLS` cells, or two cells for each span of the surface, in each
  direction. Then the sag is measured: the distance from the surface point at the middle of
  each grid edge to the middle of the straight edge, and from the surface point at each cell
  centre to the middle of the diagonal of the two triangles. A direction whose edges have a
  sag over the deflection gets two times its cells; when only a centre is over, both do. This
  repeats until no sag is over the deflection. Each grid count (`2 nu nv` triangles) is known
  before its triangles are made: a grid over `largest_count` raises `OverBudget`, and its
  triangles and arrays are never made. The sag middles of the grid before it are the points of
  that grid, so they were evaluated: the refusal comes after the sag was measured on a grid of
  at most `largest_count` triangles. So the time and the memory stay bounded: about 3 times the
  points of that grid (at 500 000 triangles, about 0.75 million points, 18 MB; measured 1.6 s
  for a sphere refused at 1024 x 256 cells). The points of a singular side (a pole) are one
  point; a triangle with a repeated point is dropped. With a block transform, the deflection is
  divided by the largest scale of the transform.

Write: `new_file(unit)` gives a `RhinoWriter` with layers, meshes, polylines, points, lines
and texts of the document; `write(path)` writes a file of version `FILE_VERSION`. The points of
a mesh are written in double precision (`AddPoint3d`; `Add` keeps float32).

Limits of rhino3dm 8.35 (measured 2026-11-29): no mesher, no closest point, no intersection,
no 2-D trim curve. `SetMesh` of a face or an extrusion takes the mesh that it is given and
frees it: a mesh made in Python and given to it is freed two times (the process stops). This
module does not call it.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator, Sequence
from functools import cached_property
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.errors import InvalidDefinition, OverBudget

__all__ = ["BLOCK_DEPTH", "FILE_VERSION", "RHINO_PIXI_LINE", "START_CELLS", "RhinoFace",
           "RhinoFile", "RhinoObject", "RhinoWriter", "new_file", "open_file"]

RHINO_PIXI_LINE = 'rhino3dm = ">=8.35"'
"""The line of `[pypi-dependencies]` in `pixi.toml` that installs rhino3dm."""

UNIT_NAMES = MappingProxyType({"Millimeters": "mm", "Meters": "m", "Inches": "inch"})
"""The openNURBS unit systems that have a name of hydrosandbox."""

FILE_VERSION = 8
"""The version of the `.3dm` files that `RhinoWriter.write` writes (Rhino 8)."""

START_CELLS = 2
"""The fewest cells of the first grid of `RhinoFace.evaluate` in each direction. A sampling
setting, not physics."""

BLOCK_DEPTH = 32
"""The deepest nesting of blocks that `RhinoFile.objects` reads (a guard against a block that
holds itself)."""

LAYER_SEPARATOR = "::"
"""The separator of the full path of a layer in openNURBS."""

_SOUTH, _EAST, _NORTH, _WEST = 0, 1, 2, 3
"""The sides of a surface in openNURBS: v = v0, u = u1, v = v1, u = u0."""

Matrix = NDArray[np.float64]
"""A 4 x 4 transform of points (openNURBS `Transform`, rows M00..M33)."""


def _rhino3dm(site: str) -> ModuleType:
    """The package rhino3dm, or `InvalidDefinition` that names the package and the pixi line."""
    try:
        import rhino3dm
    except ImportError as error:
        raise refused(
            "Rhino file",
            f"the Python package 'rhino3dm' cannot be imported ({error}); install it: add "
            f"{RHINO_PIXI_LINE} to [pypi-dependencies] in pixi.toml (or pip install "
            "'hydrosandbox[rhino]')",
            site,
            package="rhino3dm",
            pixi_line=RHINO_PIXI_LINE,
        ) from None
    return rhino3dm


def open_file(path: str | Path, site: str) -> RhinoFile:
    """The Rhino file at `path` (module docstring). An error names the file; `site` is the
    place of the caller for the error of a missing library."""
    library = _rhino3dm(site)
    file = Path(path)
    if not file.is_file():
        raise InvalidDefinition(f"Rhino file {file}: there is no file", data={"file": str(file)})
    model = library.File3dm.Read(str(file))
    if model is None:
        raise InvalidDefinition(
            f"Rhino file {file}: rhino3dm {library.__version__} cannot read it (it is not a .3dm "
            "file, or it is cut short)", data={"file": str(file)})
    return RhinoFile(file, model, library)


class RhinoFile:
    """A Rhino file that is read (module docstring). Made by `open_file`."""

    def __init__(self, path: Path, model: Any, library: ModuleType) -> None:
        self.path = path
        self._model = model
        self._library = library
        table = model.Layers
        layers = [table[k] for k in range(len(table))]
        self.layers: tuple[tuple[str, ...], ...] = tuple(
            tuple(str(layer.FullPath).split(LAYER_SEPARATOR)) for layer in layers)
        index_of = {str(layer.Id): k for k, layer in enumerate(layers)}
        parent = [index_of.get(str(layer.ParentLayerId), -1) for layer in layers]
        shown: list[bool] = []
        for k in range(len(layers)):
            seen, at, on = 0, k, True
            while at >= 0 and seen <= len(layers):  # `seen`: a guard against a loop of parents
                on = on and bool(layers[at].Visible)
                at, seen = parent[at], seen + 1
            shown.append(on)
        self.layers_visible: tuple[bool, ...] = tuple(shown)
        self._layer_colour = tuple(_rgb(layer.Color) for layer in layers)
        unit = model.Settings.ModelUnitSystem
        name = str(unit.name)
        self.unit: str = UNIT_NAMES.get(name, "" if name in ("None", "Unset") else name.lower())
        strings = model.Strings
        self.texts: MappingProxyType[str, str] = MappingProxyType(
            {str(key): str(value) for key, value in (strings[k] for k in range(len(strings)))})

    def objects(self) -> Iterator[RhinoObject]:
        """The objects of the model (module docstring), in the order of the file."""
        for item in self._model.Objects:
            if item.Attributes.IsInstanceDefinitionObject:
                continue
            yield from self._placed(item, None, (), True, None, None)

    def _placed(self, item: Any, matrix: Matrix | None, blocks: tuple[str, ...],
                outer_visible: bool, outer_colour: tuple[int, int, int] | None,
                outer_layer: int | None) -> Iterator[RhinoObject]:
        geometry, attributes = item.Geometry, item.Attributes
        library = self._library
        layer = int(attributes.LayerIndex)
        if not 0 <= layer < len(self.layers):
            layer = -1
        visible = (outer_visible and bool(attributes.Visible)
                   and attributes.Mode != library.ObjectMode.Hidden
                   and (layer < 0 or self.layers_visible[layer]))
        colour = self._colour(attributes, layer, outer_colour)
        place = layer if outer_layer is None else outer_layer
        kind = str(geometry.ObjectType.name)
        made = {"name": str(attributes.Name or ""), "layer": self.layers[place] if place >= 0
                else (), "colour": colour, "visible": visible, "blocks": blocks}
        if kind != "InstanceReference":
            yield RhinoObject(kind=kind, geometry=geometry, matrix=matrix, library=library,
                              owner=self._model, **made)
            return
        definition = self._model.InstanceDefinitions.FindId(geometry.ParentIdefId)
        problem = ("its block definition is not in the file" if definition is None else
                   f"blocks nested deeper than {BLOCK_DEPTH}" if len(blocks) >= BLOCK_DEPTH
                   else "")
        if definition is None or problem:
            yield RhinoObject(kind=kind, geometry=None, matrix=None, library=library,
                              owner=self._model, problem=problem, **made)
            return
        placed = _matrix(geometry.Xform)
        if matrix is not None:
            placed = matrix @ placed
        inner = (*blocks, str(definition.Name))
        for member_id in definition.GetObjectIds():
            member = self._model.Objects.FindId(member_id)
            if member is None:
                yield RhinoObject(kind=kind, geometry=None, matrix=None, library=library,
                                  owner=self._model, problem=f"an object of the block "
                                  f"{definition.Name} is not in the file",
                                  **{**made, "blocks": inner})
                continue
            yield from self._placed(member, placed, inner, visible, colour, place)

    def _colour(self, attributes: Any, layer: int,
                outer: tuple[int, int, int] | None) -> tuple[int, int, int] | None:
        source = str(attributes.ColorSource.name)
        if source == "ColorFromObject":
            return _rgb(attributes.ObjectColor)
        if source == "ColorFromParent" and outer is not None:
            return outer
        return self._layer_colour[layer] if layer >= 0 else None


class RhinoObject:
    """One object of a Rhino file (module docstring). `name` is empty when the object has no
    name. `problem` is not empty for a block instance that is not read."""

    def __init__(self, *, kind: str, name: str, layer: tuple[str, ...],
                 colour: tuple[int, int, int] | None, visible: bool, blocks: tuple[str, ...],
                 geometry: Any, matrix: Matrix | None, library: ModuleType, owner: Any,
                 problem: str = "") -> None:
        self.kind = kind
        self.name = name
        self.layer = layer
        self.colour = colour
        self.visible = visible
        self.blocks = blocks
        self.problem = problem
        self._geometry = geometry
        self._matrix = matrix
        self._library = library
        self._owner = owner  # the model: its objects live while this record lives

    @cached_property
    def _brep(self) -> Any:
        """The Brep of a Brep, a Surface or an Extrusion; None for other kinds."""
        library, geometry = self._library, self._geometry
        if self.kind == "Brep":
            return geometry
        if self.kind == "Surface":
            return library.Brep.CreateFromSurface(geometry)
        if self.kind == "Extrusion":
            return geometry.ToBrep(False)
        return None

    @property
    def face_count(self) -> int:
        """The count of faces of a Brep, a Surface or an Extrusion (0 for a mesh)."""
        brep = self._brep
        return 0 if brep is None else len(brep.Faces)

    def faces(self) -> Iterator[RhinoFace]:
        """The faces of a Brep, a Surface or an Extrusion (none for other kinds)."""
        brep = self._brep
        if brep is None:
            return
        for index in range(len(brep.Faces)):
            yield RhinoFace(brep.Faces[index], index, brep, self._matrix, self._library)

    def _mesh(self) -> Any:
        if self.kind == "Mesh":
            return self._geometry
        if self.kind == "Extrusion":
            return self._geometry.GetMesh(self._library.MeshType.Any)
        return None

    def stored_size(self) -> tuple[int, int] | None:
        """(points, triangles) of the stored mesh of a Mesh or an Extrusion (a quad counts as
        two), with no array; None when the object has none."""
        return _size(self._mesh())

    def stored_mesh(self) -> tuple[NDArray[np.float64], NDArray[np.int64]] | None:
        """The points (n, 3) and triangles (m, 3) of the stored mesh of a Mesh or an Extrusion;
        None when the object has none."""
        mesh = self._mesh()
        return None if mesh is None else _arrays(mesh, self._matrix)

    def stored_face_counts(self) -> tuple[int, int] | None:
        """(quads, triangles) of the stored mesh of a Mesh or an Extrusion, as stored (a quad
        is one face); None when the object has none."""
        mesh = self._mesh()
        if mesh is None:
            return None
        quads = int(mesh.Faces.QuadCount)
        return quads, len(mesh.Faces) - quads

    def points(self) -> NDArray[np.float64] | None:
        """The place (1, 3) of a point object, or the points (n, 3) of a polyline or a line (a
        closed polyline gives its first point again at its end); None for another object."""
        geometry = self._geometry
        if self.kind == "Point":
            location = geometry.Location
            corners = [(location.X, location.Y, location.Z)]
        elif self.kind == "Curve" and (line := geometry.TryGetPolyline()) is not None:
            corners = [(point.X, point.Y, point.Z) for point in line]
        else:
            return None
        return _moved(np.array(corners, dtype=np.float64).reshape(-1, 3), self._matrix)

    def box(self) -> tuple[NDArray[np.float64], NDArray[np.float64]] | None:
        """The lower and upper corner of a box that holds the object: the box that rhino3dm
        gives, with its 8 corners moved by the block transform. Under a rotation it is larger
        than the tight box of the object (2 to 5 mm on a nested part of `EFoil_V1.3dm`);
        None when rhino3dm gives no valid box."""
        if self._geometry is None:
            return None
        found = self._geometry.GetBoundingBox()
        if not found.IsValid:
            return None
        low, high = found.Min, found.Max
        corners = np.array([[x, y, z] for x in (low.X, high.X) for y in (low.Y, high.Y)
                            for z in (low.Z, high.Z)])
        corners = _moved(corners, self._matrix)
        return corners.min(axis=0), corners.max(axis=0)


class RhinoFace:
    """One face of a Brep (module docstring). `index` is its index in the Brep."""

    def __init__(self, face: Any, index: int, brep: Any, matrix: Matrix | None,
                 library: ModuleType) -> None:
        self.index = index
        self._face = face
        self._brep = brep  # the face lives while its Brep lives
        self._matrix = matrix
        self._library = library

    def _mesh(self) -> Any:
        return self._face.GetMesh(self._library.MeshType.Any)

    def stored_size(self) -> tuple[int, int] | None:
        """(points, triangles) of the mesh that Rhino stored for the face (a quad counts as
        two), with no array; None when the file has none."""
        return _size(self._mesh())

    def stored_mesh(self) -> tuple[NDArray[np.float64], NDArray[np.int64]] | None:
        """The points (n, 3) and triangles (m, 3) of the mesh that Rhino stored for the face;
        None when the file has none."""
        mesh = self._mesh()
        return None if mesh is None else _arrays(mesh, self._matrix)

    @cached_property
    def is_whole_surface(self) -> bool:
        """The face is its whole surface: its only loop is the boundary of the surface (module
        docstring)."""
        face = self._face
        return len(face.Loops) == 1 and bool(face.DuplicateFace(False).IsSurface)

    def evaluate(self, deflection_in_file_unit: float,
                 largest_count: int) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
        """Points (n, 3) of the exact surface on a grid and its triangles (m, 3), with a sag
        under `deflection_in_file_unit` (module docstring). A grid of more than
        `largest_count` triangles raises `OverBudget` before its triangles are made (its points
        were evaluated as the sag middles of the grid before it; module docstring): data
        `count`, `budget` (= `largest_count`), `face`, `cells`."""
        if not self.is_whole_surface:
            raise InvalidDefinition(f"face {self.index} is not its whole surface: it cannot be "
                                    "evaluated on a grid", data={"face": self.index})
        if not (math.isfinite(deflection_in_file_unit) and deflection_in_file_unit > 0.0):
            raise InvalidDefinition(f"deflection {deflection_in_file_unit!r} must be a finite "
                                    "number > 0", data={"face": self.index})
        face = self._face
        tolerance_file_unit = deflection_in_file_unit / _largest_scale(self._matrix)
        domains = [face.Domain(0), face.Domain(1)]
        lows = [float(domain.T0) for domain in domains]
        highs = [float(domain.T1) for domain in domains]
        cells = [max(START_CELLS, 2 * int(face.SpanCount(k))) for k in (0, 1)]
        self._check(cells, largest_count)
        us, vs = (np.linspace(lows[k], highs[k], cells[k] + 1) for k in (0, 1))
        grid = _surface_points(face, us, vs)
        while True:
            mu, mv = 0.5 * (us[:-1] + us[1:]), 0.5 * (vs[:-1] + vs[1:])
            mid_u = _surface_points(face, mu, vs)
            mid_v = _surface_points(face, us, mv)
            centre = _surface_points(face, mu, mv)
            sag_u_file_unit = _largest(mid_u - 0.5 * (grid[:-1] + grid[1:]))
            sag_v_file_unit = _largest(mid_v - 0.5 * (grid[:, :-1] + grid[:, 1:]))
            sag_c_file_unit = _largest(centre - 0.5 * (grid[:-1, :-1] + grid[1:, 1:]))
            finer_u = sag_u_file_unit > tolerance_file_unit
            finer_v = sag_v_file_unit > tolerance_file_unit
            if sag_c_file_unit > tolerance_file_unit and not (finer_u or finer_v):
                finer_u = finer_v = True
            if not (finer_u or finer_v):
                break
            cells = [cells[0] * (2 if finer_u else 1), cells[1] * (2 if finer_v else 1)]
            self._check(cells, largest_count)
            grid, us, vs = _finer(grid, mid_u, mid_v, centre, us, vs, mu, mv, finer_u, finer_v)
        points, triangles = _cell_triangles(grid, [bool(face.IsSingular(side)) for side in
                                                   (_SOUTH, _EAST, _NORTH, _WEST)])
        if bool(face.OrientationIsReversed):
            triangles = triangles[:, [0, 2, 1]]
        if self._matrix is not None:
            points = _moved(points, self._matrix)
            if np.linalg.det(self._matrix[:3, :3]) < 0.0:  # a mirror turns the faces over
                triangles = triangles[:, [0, 2, 1]]
        return points, np.ascontiguousarray(triangles)

    def _check(self, cells: Sequence[int], largest_count: int) -> None:
        count = 2 * cells[0] * cells[1]
        if count > largest_count:
            raise OverBudget(
                f"face {self.index}: a grid of {cells[0]} x {cells[1]} cells would give {count} "
                f"triangles, more than {largest_count}",
                data={"count": count, "budget": largest_count, "face": self.index,
                      "cells": list(cells)})


def _surface_points(face: Any, us: NDArray[np.float64],
                    vs: NDArray[np.float64]) -> NDArray[np.float64]:
    """The points of the surface of `face` at each (u, v), as (len(us), len(vs), 3)."""
    def coordinates() -> Iterator[float]:
        for u in us.tolist():
            for v in vs.tolist():
                point = face.PointAt(u, v)
                yield point.X
                yield point.Y
                yield point.Z

    values = np.fromiter(coordinates(), np.float64, count=3 * len(us) * len(vs))
    if not np.isfinite(values).all():
        raise InvalidDefinition("the surface gives a point that is not finite",
                                data={"points": len(values) // 3})
    return values.reshape(len(us), len(vs), 3)


def _largest(differences: NDArray[np.float64]) -> float:
    return float(np.sqrt((differences ** 2).sum(axis=-1)).max(initial=0.0))


def _finer(grid: NDArray[np.float64], mid_u: NDArray[np.float64], mid_v: NDArray[np.float64],
           centre: NDArray[np.float64], us: NDArray[np.float64], vs: NDArray[np.float64],
           mu: NDArray[np.float64], mv: NDArray[np.float64], finer_u: bool,
           finer_v: bool) -> tuple[NDArray[np.float64], NDArray[np.float64],
                                   NDArray[np.float64]]:
    """The grid with two times the cells in each direction that is finer: the points of the
    middles that the sag measured are its new points (no point is evaluated again)."""
    nu = 2 * len(mu) + 1 if finer_u else len(us)
    nv = 2 * len(mv) + 1 if finer_v else len(vs)
    out = np.empty((nu, nv, 3))
    su = slice(None, None, 2) if finer_u else slice(None)
    sv = slice(None, None, 2) if finer_v else slice(None)
    out[su, sv] = grid
    if finer_u:
        out[1::2, sv] = mid_u
    if finer_v:
        out[su, 1::2] = mid_v
    if finer_u and finer_v:
        out[1::2, 1::2] = centre
    new_us = np.empty(nu)
    new_us[su] = us
    if finer_u:
        new_us[1::2] = mu
    new_vs = np.empty(nv)
    new_vs[sv] = vs
    if finer_v:
        new_vs[1::2] = mv
    return out, new_us, new_vs


def _cell_triangles(grid: NDArray[np.float64],
                    singular: Sequence[bool]) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """Two triangles for each grid cell, (p00, p10, p11) and (p00, p11, p01); the points of a
    singular side are one point, and a triangle with a repeated point is dropped."""
    nu, nv = grid.shape[0], grid.shape[1]
    index = np.arange(nu * nv, dtype=np.int64).reshape(nu, nv)
    if singular[_SOUTH]:
        index[:, 0] = index[0, 0]
    if singular[_NORTH]:
        index[:, -1] = index[0, -1]
    if singular[_WEST]:
        index[0, :] = index[0, 0]
    if singular[_EAST]:
        index[-1, :] = index[-1, 0]
    p00, p10 = index[:-1, :-1].ravel(), index[1:, :-1].ravel()
    p11, p01 = index[1:, 1:].ravel(), index[:-1, 1:].ravel()
    triangles = np.concatenate([np.stack([p00, p10, p11], axis=1),
                                np.stack([p00, p11, p01], axis=1)])
    keep = ((triangles[:, 0] != triangles[:, 1]) & (triangles[:, 1] != triangles[:, 2])
            & (triangles[:, 0] != triangles[:, 2]))
    triangles = triangles[keep]
    used, triangles = np.unique(triangles, return_inverse=True)
    return grid.reshape(-1, 3)[used], triangles.reshape(-1, 3).astype(np.int64)


def _size(mesh: Any) -> tuple[int, int] | None:
    if mesh is None:
        return None
    faces = mesh.Faces
    return len(mesh.Vertices), len(faces) + int(faces.QuadCount)


def _arrays(mesh: Any, matrix: Matrix | None) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """The points and the triangles of a mesh (module docstring: the fast way)."""
    vertices = mesh.Vertices.ToPoint3dArray()
    points = np.fromiter((value for point in vertices for value in (point.X, point.Y, point.Z)),
                         np.float64, count=3 * len(vertices)).reshape(-1, 3)
    faces = mesh.Faces
    count = len(faces)
    quads = np.fromiter(itertools.chain.from_iterable(map(faces.__getitem__, range(count))),
                        np.int64, count=4 * count).reshape(-1, 4)
    is_quad = quads[:, 2] != quads[:, 3]
    triangles = np.empty((count + int(is_quad.sum()), 3), dtype=np.int64)
    triangles[:count] = quads[:, :3]
    triangles[count:] = quads[is_quad][:, [0, 2, 3]]
    del quads
    if matrix is not None:
        points = _moved(points, matrix)
        if np.linalg.det(matrix[:3, :3]) < 0.0:  # a mirror turns the faces over
            triangles = triangles[:, [0, 2, 1]]
    return points, np.ascontiguousarray(triangles)


def _matrix(transform: Any) -> Matrix:
    return np.array([[float(getattr(transform, f"M{i}{j}")) for j in range(4)]
                     for i in range(4)])


def _moved(points: NDArray[np.float64], matrix: Matrix | None) -> NDArray[np.float64]:
    """`points` with the transform applied (a projective transform divides by w)."""
    if matrix is None:
        return points
    moved = points @ matrix[:3, :3].T + matrix[:3, 3]
    if not np.array_equal(matrix[3], [0.0, 0.0, 0.0, 1.0]):
        moved /= (points @ matrix[3, :3] + matrix[3, 3])[:, None]
    return moved


def _largest_scale(matrix: Matrix | None) -> float:
    if matrix is None:
        return 1.0
    scale = float(np.linalg.norm(matrix[:3, :3], ord=2))
    return scale if scale > 0.0 else 1.0


def _rgb(colour: Sequence[int]) -> tuple[int, int, int]:
    return int(colour[0]), int(colour[1]), int(colour[2])


# Write


def new_file(unit: str) -> RhinoWriter:
    """A new Rhino file in `unit` (`mm`, `m` or `inch`), to fill and write."""
    library = _rhino3dm(caller_site())
    systems = {ours: theirs for theirs, ours in UNIT_NAMES.items()}
    if unit not in systems:
        raise InvalidDefinition(f"Rhino file: unit={unit!r} is not one of "
                                f"{', '.join(map(repr, systems))}", data={"unit": unit})
    return RhinoWriter(unit, getattr(library.UnitSystem, systems[unit]), library)


class RhinoWriter:
    """A Rhino file to fill and write (made by `new_file`). Each length is in its `unit`. A
    layer is a path (`("built", "front_foil")` is `built::front_foil` in Rhino); an `add_*`
    call makes the layers of its path when they are not there."""

    def __init__(self, unit: str, system: Any, library: ModuleType) -> None:
        self.unit = unit
        self._library = library
        self._model = library.File3dm()
        self._model.Settings.ModelUnitSystem = system
        self._layers: dict[tuple[str, ...], int] = {}

    def layer(self, path: Sequence[str], colour: tuple[int, int, int] | None = None) -> int:
        """The index of the layer `path`, made with its parents when it is not there; a
        `colour` (RGB, 0 to 255) is set on the last layer of the path."""
        key = _layer_path(path, "path")
        if colour is not None:
            shade = np.asarray(colour)
            if (shade.shape != (3,) or not np.issubdtype(shade.dtype, np.integer)
                    or shade.min() < 0 or shade.max() > 255):
                raise InvalidDefinition(f"Rhino file: the argument colour {colour!r} must be 3 "
                                        "integers from 0 to 255", data={"argument": "colour"})
        for depth in range(1, len(key) + 1):
            if key[:depth] in self._layers:
                continue
            layer = self._library.Layer()
            layer.Name = key[depth - 1]
            if depth > 1:
                parent = self._model.Layers[self._layers[key[:depth - 1]]]
                layer.ParentLayerId = parent.Id
            self._layers[key[:depth]] = int(self._model.Layers.Add(layer))
        index = self._layers[key]
        if colour is not None:
            self._model.Layers[index].Color = (*_rgb(colour), 255)
        return index

    def _attributes(self, name: str, layer: Sequence[str]) -> Any:
        attributes = self._library.ObjectAttributes()
        attributes.Name = _text(name, "name", empty=True)
        attributes.LayerIndex = self.layer(_layer_path(layer, "layer"))
        return attributes

    def add_mesh(self, points: ArrayLike, triangles: ArrayLike, *, name: str,
                 layer: Sequence[str], quads: ArrayLike | None = None) -> None:
        """A mesh of `points` (n, 3), `triangles` (m, 3) and `quads` (q, 4): integer indices
        of `points`. A quad is one face of the mesh; the quads come first."""
        attributes = self._attributes(name, layer)
        corners = _rows(points, "points")
        faces = _faces(triangles, 3, "triangles", name, len(corners))
        fours = _faces(np.empty((0, 4), dtype=np.int64) if quads is None else quads, 4, "quads",
                       name, len(corners))
        mesh = self._library.Mesh()
        for x, y, z in corners.tolist():
            mesh.Vertices.AddPoint3d(x, y, z)
        for a, b, c, d in fours.tolist():
            mesh.Faces.AddFace(a, b, c, d)
        for a, b, c in faces.tolist():
            mesh.Faces.AddFace(a, b, c)
        mesh.Normals.ComputeNormals()
        self._model.Objects.AddMesh(mesh, attributes)

    def add_curve(self, points: ArrayLike, *, name: str, layer: Sequence[str],
                  closed: bool = False) -> None:
        """A polyline through `points` (n, 3), n >= 2; `closed` joins the last point to the
        first."""
        attributes = self._attributes(name, layer)
        corners = _rows(points, "points")
        if len(corners) < 2:
            raise InvalidDefinition(f"Rhino file: the argument points of the curve {name!r} "
                                    "needs 2 points or more",
                                    data={"argument": "points", "name": name})
        if not isinstance(closed, bool):
            raise InvalidDefinition(f"Rhino file: the argument closed must be True or False; "
                                    f"got {closed!r}", data={"argument": "closed"})
        if closed:
            corners = np.vstack([corners, corners[:1]])
        line = self._library.Point3dList(len(corners))
        for x, y, z in corners.tolist():
            line.Add(x, y, z)
        self._model.Objects.AddCurve(self._library.PolylineCurve(line), attributes)

    def add_point(self, point: ArrayLike, *, name: str, layer: Sequence[str]) -> None:
        """A point object at `point` (3 values)."""
        attributes = self._attributes(name, layer)
        (x, y, z), = _rows([point], "point").tolist()
        self._model.Objects.AddPoint(self._library.Point3d(x, y, z), attributes)

    def add_line(self, start: ArrayLike, end: ArrayLike, *, name: str,
                 layer: Sequence[str]) -> None:
        """A line from `start` to `end` (3 values each)."""
        attributes = self._attributes(name, layer)
        (a, b, c), = _rows([start], "start").tolist()
        (d, e, f), = _rows([end], "end").tolist()
        point = self._library.Point3d
        self._model.Objects.AddLine(point(a, b, c), point(d, e, f), attributes)

    def set_text(self, key: str, value: str) -> None:
        """A text of the document (Rhino: document user text)."""
        self._model.Strings[_text(key, "key")] = _text(value, "value", empty=True)

    def write(self, path: str | Path) -> Path:
        """Write the file at `path` (`FILE_VERSION`); its folder must exist."""
        file = Path(path)
        if not self._model.Write(str(file), FILE_VERSION):
            raise InvalidDefinition(f"Rhino file {file}: rhino3dm cannot write it",
                                    data={"file": str(file)})
        return file


def _rows(values: ArrayLike | Sequence[ArrayLike], argument: str) -> NDArray[np.float64]:
    """`values` as finite (n, 3) floats, or `InvalidDefinition` that names the argument."""
    try:
        rows = np.asarray(values, dtype=float)
    except (TypeError, ValueError):  # not numbers, or rows of more than one length
        rows = np.empty((0, 0))
    if rows.ndim != 2 or rows.shape[1] != 3 or not np.isfinite(rows).all():
        raise InvalidDefinition(f"Rhino file: the argument {argument} must be finite numbers, "
                                "3 for each point", data={"argument": argument})
    return rows


def _faces(values: ArrayLike, width: int, argument: str, name: str,
           count: int) -> NDArray[np.int64]:
    """`values` as (m, `width`) integer indices of `count` points, or `InvalidDefinition`
    that names the argument."""
    faces = np.asarray(values)
    if (faces.ndim != 2 or faces.shape[1] != width or not (
            faces.size == 0 or np.issubdtype(faces.dtype, np.integer))
            or (faces.size and (faces.min() < 0 or faces.max() >= count))):
        raise InvalidDefinition(f"Rhino file: the argument {argument} of the mesh {name!r} must "
                                f"be (m, {width}) integer indices of its {count} points; got "
                                f"{faces.dtype} {list(faces.shape)}",
                                data={"argument": argument, "name": name})
    return faces.astype(np.int64)


def _text(value: object, argument: str, *, empty: bool = False) -> str:
    """`value` if it is a text (not empty unless `empty`), else `InvalidDefinition`."""
    if not isinstance(value, str) or not (value or empty):
        raise InvalidDefinition(f"Rhino file: the argument {argument} must be a text"
                                + ("" if empty else " that is not empty") + f"; got {value!r}",
                                data={"argument": argument})
    return value


def _layer_path(path: object, argument: str) -> tuple[str, ...]:
    """A layer path: a tuple of names that are texts, not empty, with no `::`."""
    names = tuple(path) if isinstance(path, Sequence) and not isinstance(path, str) else ()
    if not names or any(not isinstance(name, str) or not name or LAYER_SEPARATOR in name
                        for name in names):
        raise InvalidDefinition(f"Rhino file: the argument {argument} {path!r} must be a "
                                f"layer path: one or more names that are texts, not empty, "
                                f"with no {LAYER_SEPARATOR!r}", data={"argument": argument})
    return names
