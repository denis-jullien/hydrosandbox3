"""Every call to the CAD kernel: OpenCascade 8 through the Python package `OCP`.

`OCP` comes from the pip wheel `cadquery-ocp-novtk` (its metadata says Apache-2.0; OpenCascade
is LGPL-2.1 with its exception; the wheel carries other libraries under their own licences, not
checked one by one). It is an optional dependency: the pixi line is `KERNEL_PIXI_LINE`, the
pip extra is `hydrosandbox[cad]`. Only this file imports OCP, and only inside its functions. So
`import hydrosandbox` and `import hydrosandbox.cad` work in an environment with no OCP; a
function that needs the kernel then raises `InvalidDefinition` with the name of the package.

The functions take and give values in the axes of the CAD file, in metres. The session
(`hydrosandbox.cad.session`) does the axes, the checks and the geometry with numpy.

State. `load` reads a file into a `Model`: the solids of the file and the face tables that
`distances` makes. The session keeps its model and gives it to each function with the index of
a solid. This module keeps no state: two sessions can be open at one time.

- Units: the STEP reader converts the unit of the file to metres (`SetSystemLengthUnit`, a
  setting of each reader).
- A cut is `BRepAlgoAPI_Section` of the solid with the plane, with the approximation of the
  intersection curves on and the curves on the surfaces of the two shapes made (the settings
  of the boolean operations of OpenCascade, which stage 1b used). These settings change the
  parameters of the curves: with them the sections of the kitefoil are those of stage 1b within
  1e-15 m; without the curves on the surfaces they move by up to 2.1e-6 m, and the leading edge
  of one wing station does not settle (it moves by one step of the dense loop, 2e-4 of the
  chord, in the repeat pass of `hydrosandbox.cad.binding`). Without the approximation the cut
  points are up to 15 times farther from the faces (6.6e-6 m on the V test foil).
- A distance to a face is the smallest of these candidates: the distance to each projection of
  the point on the surface of the face (`GeomAPI_ProjectPointOnSurf` in the parameter range of
  the face) that is in the trimmed face (`BRepClass_FaceClassifier`), and the distance to the
  projection on each edge of the face and to its two end vertices. The edges are always
  candidates, for each face that the prune by box keeps: the nearest point of a trimmed face is
  a projection in the face or a point of its border. With no candidate, it is
  `BRepExtrema_DistShapeShape` of the point and the face. The projectors are made one time for
  each face and edge, then given each point (1 ms for each projection on the faces of the V
  test foil; 3 ms when made again for each point).
- Why the edges always. Commit f358cc6 tried the edges only when no projection was in the face
  or the nearest projection was on the border of the parameter range. On a sphere or a cylinder
  the projection has a near and a far solution: when the near one is outside the trimmed face
  and the far one inside, it gave the far one. Two spheres of radius 50 mm, centres 60 mm
  apart, joined: 99.92 mm for a point 0.100 mm from the edge where they meet, 80.0 mm for a
  point 40.0 mm from it; a round body with a round strut or a hole: 23.81 mm against 0.241 mm,
  24.00 mm against 0.375 mm, 21.87 mm against 2.310 mm (`tests/cad/test_kernel.py`). With the
  edges always, the five values are right; a distance on the kitefoil wing takes 1.66 ms for
  each point, against 1.57 ms.
- Why the candidates. The projection on the surface alone is on the untrimmed surface: 7.5 mm
  wrong on the kitefoil wing with the kernel of stage 1b. `BRepExtrema_DistShapeShape` alone,
  with the point and the shell of the solid (OCP 8.0.1, 2026-11-21), is wrong on the test
  foils: up to 0.99 mm for points of the tip outline of the twisted test foil, and up to 61 mm
  for points 2.6e-6 m or less from the root wire of the V test foil, where two ruled faces meet
  (with one face at a time, and with the algorithm `Extrema_ExtAlgo_Tree`, the same). On the
  kitefoil wing it agrees with the candidates within 2.3e-9 m and takes 6.5 ms for each point,
  against 2.7 ms.
- Limit. On the faces of degree 2 of the V test foils the projector can give a solution that
  is not the nearest: the distance is then high by up to 2.6e-6 m (the kernel of stage 1b gave
  the same values).
- Triangles of a file (`triangles`, for display and for a measure; no physics). The shapes of a
  file are each solid, then each shell that is in no solid, then each face that is in no shell,
  each in the order of the kernel. `BRepMesh_IncrementalMesh` makes the triangles of one shape
  at a time, with a linear deflection in metres (the reader gives metres) and an angular
  deflection. The count of a shape is known only after its tessellation: the counts are added
  shape by shape, and `OverBudget` stops the read at the first shape that passes the budget,
  before its arrays are made. The points of a face are not welded to the points of the next
  face. On 2026-11-28 a deflection of 2e-5 given in the wrong unit made a mesh of 50 GB: so a
  deflection under `SMALLEST_DEFLECTION_OF_SIZE` of the size of the shapes is refused.
- Names of the shapes (`shape_names`): the reader loses the names of shells (the XCAF reader
  gives no named label for them, measured 2026-11-28). The names come from the text of the file.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from types import ModuleType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox.errors import InvalidGeometry, OverBudget

KERNEL_PIXI_LINE = 'cadquery-ocp-novtk = ">=8.0.1,<9"'
"""The line of `[pypi-dependencies]` in `pixi.toml` that installs the kernel (the pip wheel)."""

Curve = tuple[int, int, NDArray[np.float64]]
"""One curve of a cut: its start vertex id, its end vertex id, and points along it from the
start to the end (CAD axes, metres). A closed curve has the same id at its two ends. Two curves
that meet have the same vertex id at the point where they meet."""

_MILLIMETRES_PER_METRE = 1000.0
"""The system length unit of the STEP reader, in millimetres: the reader gives metres."""

_MIN_CURVE_POINTS = 3
"""The fewest points along one curve of a cut (its two ends and one point between)."""

_ISO_CURVES = 5
"""Iso-curves of each direction (the two borders of the parameter range and three lines between)
whose length sets the first count of the grid of `surface_nodes`. The counts are then made
larger until the measured step is `spacing` or less, so this value changes the time, not the
rule. A sampling setting, not physics."""

_ISO_STEPS = 32
"""Steps of the polyline that measures one iso-curve in `surface_nodes`. A sampling setting,
not physics."""

DEFLECTION_OF_SIZE = 5e-4
"""The default linear deflection of `triangles`, as a fraction of the size of the shapes (the
longest side of their box): 1.0 mm for the MiniPOC (design 7.3 of the studio workbench). A
display setting, not physics."""

SMALLEST_DEFLECTION_OF_SIZE = 1e-6
"""A linear deflection under this fraction of the size of the shapes is refused: a tolerance
that small is a unit fault (a guard on the memory, not physics)."""

ANGULAR_DEFLECTION_RAD = 0.1
"""The angular deflection of the triangles of a reference (design 7.3). A display setting."""

_STEP_TOKEN = re.compile(r"'|/\*|;")
_NAMED_HEAD = re.compile(r"#\d+=(MANIFOLD_SOLID_BREP|SHELL_BASED_SURFACE_MODEL)\(")
_NAMED_ITEM = re.compile(
    r"#\d+\s*=\s*(MANIFOLD_SOLID_BREP|SHELL_BASED_SURFACE_MODEL)\s*\(\s*'((?:[^']|'')*)'\s*,"
    r"(.*)\)\s*\Z", re.DOTALL)
_HEAD_CHARACTERS = 48
"""The characters (not white space) at the start of a statement that tell whether it is a named
item: more than `#<id>=SHELL_BASED_SURFACE_MODEL(` with an id of 20 digits."""


def _ocp(site: str) -> ModuleType:
    """The package OCP with its modules, or `InvalidDefinition` that names the package and the
    pixi line."""
    try:
        import OCP
        import OCP.Bnd
        import OCP.BRep
        import OCP.BRepAdaptor
        import OCP.BRepAlgoAPI
        import OCP.BRepBndLib
        import OCP.BRepBuilderAPI
        import OCP.BRepClass
        import OCP.BRepExtrema
        import OCP.BRepGProp
        import OCP.BRepMesh
        import OCP.BRepTools
        import OCP.collections
        import OCP.GCPnts
        import OCP.GeomAPI
        import OCP.gp
        import OCP.GProp
        import OCP.IFSelect
        import OCP.STEPControl
        import OCP.TopAbs
        import OCP.TopExp
        import OCP.TopLoc
        import OCP.TopoDS
    except ImportError as error:
        raise refused(
            "CAD kernel",
            f"the Python package 'OCP' cannot be imported ({error}); install it: add "
            f"{KERNEL_PIXI_LINE} to [pypi-dependencies] in pixi.toml (or pip install "
            "'hydrosandbox[cad]')",
            site,
            package="cadquery-ocp-novtk",
            pixi_line=KERNEL_PIXI_LINE,
        ) from None
    return OCP


@dataclass(frozen=True)
class _Faces:
    """The faces of one solid, as `distances` uses them. For each face: the face, its box (6
    values), its tolerance, the projector on its surface in the parameter range of the face
    (`GeomAPI_ProjectPointOnSurf`, made one time for the face, then given each point) and the
    indices of its edges. For each edge: the projector on its curve in the range of the edge
    (`GeomAPI_ProjectPointOnCurve`) and its end vertices. A projector is None when the kernel
    cannot make it (and None for a degenerated edge, a point of no length)."""

    faces: tuple[Any, ...]
    boxes: NDArray[np.float64]
    tolerances: tuple[float, ...]
    on_face: tuple[Any, ...]
    face_edges: tuple[tuple[int, ...], ...]
    on_edge: tuple[Any, ...]
    ends: tuple[tuple[NDArray[np.float64], ...], ...]


class Model:
    """The solids of one STEP file in the kernel. Make it with `load`.

    `solids` holds the solids (shapes of OCP), in the order of the file. The results of
    `volume_info` and the face tables of `distances` are kept here when they are made, one per
    solid: the session asks for the box of a solid at each cut."""

    __slots__ = ("_faces", "_info", "path", "solids")

    def __init__(self, path: str, solids: tuple[Any, ...]) -> None:
        self.path: str = path
        self.solids: tuple[Any, ...] = solids
        self._faces: dict[int, _Faces] = {}
        self._info: dict[int, tuple[NDArray[np.float64], float, int]] = {}

    def __repr__(self) -> str:
        return f"Model({self.path!r}, {len(self.solids)} solids)"


def _each(ocp: ModuleType, shape: Any, kind: Any) -> list[Any]:
    """The distinct sub-shapes of one kind of a shape (each one time), in the order of the
    shape, cast to their type."""
    found = ocp.collections.IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    ocp.TopExp.TopExp.MapShapes_s(shape, kind, found)
    cast = {
        ocp.TopAbs.TopAbs_SOLID: ocp.TopoDS.TopoDS.Solid,
        ocp.TopAbs.TopAbs_FACE: ocp.TopoDS.TopoDS.Face,
        ocp.TopAbs.TopAbs_EDGE: ocp.TopoDS.TopoDS.Edge,
        ocp.TopAbs.TopAbs_VERTEX: ocp.TopoDS.TopoDS.Vertex,
    }[kind]
    return [cast(found.FindKey(k)) for k in range(1, found.Extent() + 1)]


def _xyz(point: Any) -> NDArray[np.float64]:
    return np.array([point.X(), point.Y(), point.Z()], dtype=float)


def load(path: str, site: str) -> Model:
    """Read a STEP file. Its solids are in the order of the file."""
    ocp = _ocp(site)
    shape = _read(ocp, path, site)
    return Model(path, tuple(_each(ocp, shape, ocp.TopAbs.TopAbs_SOLID)))


def _read(ocp: ModuleType, path: str, site: str) -> Any:
    """The shape of all the roots of a STEP file, in metres."""
    reader = ocp.STEPControl.STEPControl_Reader()
    try:
        status = reader.ReadFile(path)
    except Exception as error:  # noqa: BLE001 (OCP raises Standard_Failure with its text)
        raise refused("CAD kernel", f"cannot read {path}: {error}", site, path=path) from None
    if status != ocp.IFSelect.IFSelect_RetDone:
        raise refused("CAD kernel", f"cannot read {path}: the STEP reader gives {status.name}",
                      site, path=path)
    reader.SetSystemLengthUnit(_MILLIMETRES_PER_METRE)
    try:
        reader.TransferRoots()
    except Exception as error:  # noqa: BLE001 (OCP raises Standard_Failure with its text)
        raise refused("CAD kernel", f"cannot read {path}: {error}", site, path=path) from None
    return reader.OneShape()


# Triangles of the shapes of a file


def _shapes(ocp: ModuleType, shape: Any) -> list[Any]:
    """Each solid, then each shell that is in no solid, then each face that is in no shell; each
    one time, in the order of the kernel."""
    found = _each(ocp, shape, ocp.TopAbs.TopAbs_SOLID)
    for kind, avoid, cast in ((ocp.TopAbs.TopAbs_SHELL, ocp.TopAbs.TopAbs_SOLID,
                               ocp.TopoDS.TopoDS.Shell),
                              (ocp.TopAbs.TopAbs_FACE, ocp.TopAbs.TopAbs_SHELL,
                               ocp.TopoDS.TopoDS.Face)):
        seen = ocp.collections.IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        explorer = ocp.TopExp.TopExp_Explorer(shape, kind, avoid)
        while explorer.More():
            seen.Add(explorer.Current())
            explorer.Next()
        found += [cast(seen.FindKey(k)) for k in range(1, seen.Extent() + 1)]
    return found


def _size_m(ocp: ModuleType, shapes: list[Any]) -> float:
    """The longest side of the box of the shapes (from their geometry), in metres; 0 for no
    shape. The curves and points of a file are not in it (a file can hold a line with no end)."""
    box = ocp.Bnd.Bnd_Box()
    for shape in shapes:
        ocp.BRepBndLib.BRepBndLib.Add_s(shape, box, False)
    if box.IsVoid():
        return 0.0
    return float(np.max(_xyz(box.CornerMax()) - _xyz(box.CornerMin())))


def _no_shape(path: str, site: str) -> Exception:
    return refused("CAD kernel", f"{path} has no solid, no shell and no face", site, file=path)


def default_deflection_m(path: str, site: str) -> float:
    """The linear deflection that `triangles` uses when it gets None: `DEFLECTION_OF_SIZE` of
    the longest side of the box of the shapes of the STEP file, in metres. It reads the file
    (no triangles). A file with no shape raises `InvalidDefinition`."""
    ocp = _ocp(site)
    size_m = _size_m(ocp, _shapes(ocp, _read(ocp, path, site)))
    if size_m <= 0.0:
        raise _no_shape(path, site)
    return DEFLECTION_OF_SIZE * size_m


def triangles(path: str, deflection_m: float | None, angular_rad: float, budget: int,
              site: str) -> list[tuple[NDArray[np.float64], NDArray[np.int64]]]:
    """The triangles of each shape of a STEP file (module docstring), for display and for a
    measure: for each shape, `points (n, 3)` in metres in the axes of the file and
    `triangles (m, 3)` (indices of `points`; a face that the kernel reverses has its triangles
    turned). A face with no triangles from the kernel gives none. No shape: an empty list.

    `deflection_m` is the largest distance of the triangles from the surface, in metres; None:
    `default_deflection_m`. A value under `SMALLEST_DEFLECTION_OF_SIZE` of the size of the shapes
    raises `InvalidDefinition`. `angular_rad` is the angular deflection. `budget` is the largest
    count of triangles: `OverBudget` stops the read at the first shape that passes it, before its
    arrays are made."""
    ocp = _ocp(site)
    owner = "CAD kernel"
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise refused(owner, f"budget={budget!r} must be an integer >= 1", site, file=path,
                      budget=budget)
    if not (math.isfinite(angular_rad) and 0.0 < angular_rad < math.pi):
        raise refused(owner, f"angular_rad={angular_rad!r} must be over 0 and under pi", site,
                      file=path, angular_rad=angular_rad)
    shapes = _shapes(ocp, _read(ocp, path, site))
    if not shapes:
        return []
    size_m = _size_m(ocp, shapes)
    if size_m <= 0.0:
        raise _no_shape(path, site)
    if deflection_m is None:
        deflection_m = DEFLECTION_OF_SIZE * size_m
    smallest_m = SMALLEST_DEFLECTION_OF_SIZE * size_m
    if not (math.isfinite(deflection_m) and deflection_m >= smallest_m):
        raise refused(
            owner,
            f"the deflection {deflection_m!r} m of {path} is under {smallest_m:.3g} m "
            f"({SMALLEST_DEFLECTION_OF_SIZE:g} of the size of its shapes, {size_m:.4g} m): a "
            "tolerance that small is a unit fault (the deflection is in metres; give "
            "deflection_mm in millimetres)",
            site, file=path, deflection_m=deflection_m, size_m=size_m)
    found: list[tuple[NDArray[np.float64], NDArray[np.int64]]] = []
    total = 0
    for shape in shapes:
        ocp.BRepMesh.BRepMesh_IncrementalMesh(shape, float(deflection_m), False,
                                              float(angular_rad), True)
        faces: list[tuple[Any, Any, Any]] = []
        explorer = ocp.TopExp.TopExp_Explorer(shape, ocp.TopAbs.TopAbs_FACE)
        while explorer.More():
            face = ocp.TopoDS.TopoDS.Face(explorer.Current())
            location = ocp.TopLoc.TopLoc_Location()
            mesh = ocp.BRep.BRep_Tool.Triangulation_s(face, location)
            if mesh is not None:
                total += mesh.NbTriangles()
                faces.append((face, mesh, location))
            explorer.Next()
        if total > budget:
            raise OverBudget(
                f"{path}: at least {total} triangles with a deflection of "
                f"{deflection_m * 1000.0:.3g} mm, more than the budget of {budget}. Make the "
                "reference smaller: give a larger deflection_mm, or take shapes out of the file",
                data={"count": total, "budget": budget, "file": path})
        found.append(_face_arrays(ocp, faces))
    return found


def _face_arrays(ocp: ModuleType, faces: list[tuple[Any, Any, Any]]
                 ) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """The points and triangles of the triangulations of some faces, in one pair of arrays."""
    points: list[NDArray[np.float64]] = []
    indices: list[NDArray[np.int64]] = []
    offset = 0
    for face, mesh, location in faces:
        count = mesh.NbNodes()
        xyz = np.array([(p.X(), p.Y(), p.Z()) for p in map(mesh.Node, range(1, count + 1))],
                       dtype=float).reshape(-1, 3)
        if not location.IsIdentity():
            move = location.Transformation()
            matrix = np.array([[move.Value(r, c) for c in range(1, 5)] for r in range(1, 4)])
            xyz = xyz @ matrix[:, :3].T + matrix[:, 3]
        corners = np.array([mesh.Triangle(k).Get() for k in range(1, mesh.NbTriangles() + 1)],
                           dtype=np.int64).reshape(-1, 3) - 1
        if face.Orientation() == ocp.TopAbs.TopAbs_REVERSED:
            corners = corners[:, [0, 2, 1]]
        points.append(xyz)
        indices.append(corners + offset)
        offset += count
    if not points:
        return np.empty((0, 3)), np.empty((0, 3), dtype=np.int64)
    return np.concatenate(points), np.concatenate(indices)


def shape_names(path: str) -> list[str]:
    """The names of the shapes of a STEP file, in the order of `triangles`, read from the text of
    the file (no kernel): the name argument of each `MANIFOLD_SOLID_BREP` item, then of each
    `SHELL_BASED_SURFACE_MODEL` item, each in the order of the file. A name is as the file gives
    it (`''` is one `'`; an empty name stays empty). An empty list when the count cannot agree
    with the shapes: a surface model of more than one shell. The caller checks the count against
    the shapes of `triangles`: an item that the reader does not transfer, a solid placed two
    times or a free face also make the counts differ.

    The file is read line by line (a statement can span lines); only the named items are kept."""
    solids: list[str] = []
    shells: list[str] = []
    for kind, name, rest in _named_items(path):
        if kind == "MANIFOLD_SOLID_BREP":
            solids.append(name)
        elif len(re.findall(r"#\d+", rest)) != 1:
            return []
        else:
            shells.append(name)
    return solids + shells


def _named_items(path: str) -> Iterator[tuple[str, str, str]]:
    """(kind, name, the rest of the arguments) of each `MANIFOLD_SOLID_BREP` and
    `SHELL_BASED_SURFACE_MODEL` statement of a STEP file. A `;` ends a statement when it is not
    in a text (`'...'`) or a comment (`/* ... */`)."""
    in_text = in_comment = False
    pieces: list[str] = []
    keep: bool | None = None  # None: not known yet from the start of the statement
    with open(path, encoding="latin-1", newline="") as handle:
        for line in handle:
            at = 0
            while at < len(line):
                if in_comment:
                    end = line.find("*/", at)
                    at, in_comment = (len(line), True) if end < 0 else (end + 2, False)
                    continue
                if in_text:
                    end = line.find("'", at)
                    stop = len(line) if end < 0 else end + 1
                    if keep is not False:
                        pieces.append(line[at:stop])
                    at, in_text = stop, end < 0
                    continue
                token = _STEP_TOKEN.search(line, at)
                stop = len(line) if token is None else token.start()
                if keep is not False:
                    pieces.append(line[at:stop])
                if token is None:
                    at = len(line)
                elif token.group() == "/*":
                    at, in_comment = token.end(), True
                elif token.group() == "'":
                    if keep is not False:
                        pieces.append("'")
                    at, in_text = token.end(), True
                else:  # ";": the end of a statement
                    if keep is not False:
                        item = _NAMED_ITEM.match("".join(pieces).strip())
                        if item is not None:
                            yield item.group(1), item.group(2).replace("''", "'"), item.group(3)
                    pieces, keep, at = [], None, token.end()
                    continue
                if keep is None:
                    head = "".join("".join(pieces).split())
                    if len(head) >= _HEAD_CHARACTERS:
                        keep = _NAMED_HEAD.match(head) is not None
                        if not keep:
                            pieces = []


def _box(ocp: ModuleType, shape: Any) -> NDArray[np.float64]:
    """The box of a shape from its geometry (not from a mesh): min x, y, z, max x, y, z. The
    box of OpenCascade can be a little larger than the shape."""
    box = ocp.Bnd.Bnd_Box()
    ocp.BRepBndLib.BRepBndLib.Add_s(shape, box, False)
    return np.concatenate([_xyz(box.CornerMin()), _xyz(box.CornerMax())])


def volume_info(model: Model, solid: int, site: str) -> tuple[NDArray[np.float64], float, int]:
    """The box (6 values: min x, y, z, max x, y, z) of a solid, its volume in m3 and its number
    of faces. The box of OpenCascade can be a little larger than the solid. Made one time, then
    kept in the model (a copy of the box is given)."""
    ocp = _ocp(site)
    if solid not in model._info:
        shape = model.solids[solid]
        properties = ocp.GProp.GProp_GProps()
        ocp.BRepGProp.BRepGProp.VolumeProperties_s(shape, properties)
        faces = len(_each(ocp, shape, ocp.TopAbs.TopAbs_FACE))
        model._info[solid] = (_box(ocp, shape), float(properties.Mass()), faces)
    box, volume, faces = model._info[solid]
    return box.copy(), volume, faces


def section(
    model: Model,
    solid: int,
    point: NDArray[np.float64],
    normal: NDArray[np.float64],
    points: int,
    site: str,
) -> list[Curve]:
    """The curves of the section of a solid by the plane through `point` normal to `normal`.

    Each curve is sampled at equal steps of its parameter, with about `points` points on all the
    curves together (the share of a curve is its share of the length). The curves come in no
    order; the vertex ids tell which curves meet (the index of the vertex in the vertices of the
    section). No curve: the plane misses the solid.
    """
    ocp = _ocp(site)
    gp = ocp.gp
    unit = normal / np.linalg.norm(normal)
    plane = gp.gp_Pln(gp.gp_Pnt(*(float(v) for v in point)), gp.gp_Dir(*(float(v) for v in unit)))
    cut = ocp.BRepAlgoAPI.BRepAlgoAPI_Section(model.solids[solid], plane, False)
    cut.Approximation(True)
    cut.ComputePCurveOn1(True)
    cut.ComputePCurveOn2(True)
    cut.Build()
    if not cut.IsDone():
        where = tuple(float(v) for v in point), tuple(float(v) for v in unit)
        raise InvalidGeometry(
            f"CAD kernel: the section of solid {solid} by the plane through {where[0]} normal to "
            f"{where[1]} (CAD axes, m) failed, called at {site}",
            data={"volume": solid, "point_cad_m": where[0], "normal_cad": where[1],
                  "site": site},
        )
    result = cut.Shape()
    vertices = ocp.collections.IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    ocp.TopExp.TopExp.MapShapes_s(result, ocp.TopAbs.TopAbs_VERTEX, vertices)
    edges = _each(ocp, result, ocp.TopAbs.TopAbs_EDGE)
    lengths = [_length(ocp, edge) for edge in edges]
    total = sum(lengths)
    curves: list[Curve] = []
    for k, (edge, length) in enumerate(zip(edges, lengths, strict=True)):
        count = max(_MIN_CURVE_POINTS, math.ceil(points * length / total) + 1)
        low, high = ocp.BRep.BRep_Tool.Range_s(edge)
        adaptor = ocp.BRepAdaptor.BRepAdaptor_Curve(edge)
        xyz = np.array([_xyz(adaptor.Value(float(u))) for u in np.linspace(low, high, count)])
        found = [vertex for vertex in (ocp.TopExp.TopExp.FirstVertex_s(edge),
                                       ocp.TopExp.TopExp.LastVertex_s(edge))
                 if not vertex.IsNull()]
        ends = [int(vertices.FindIndex(vertex)) for vertex in found]
        if len(ends) == 2 and ends[0] != ends[1]:
            first, second = (_xyz(ocp.BRep.BRep_Tool.Pnt_s(vertex)) for vertex in found)
            if np.linalg.norm(xyz[0] - first) > np.linalg.norm(xyz[0] - second):
                ends.reverse()
            curves.append((ends[0], ends[1], xyz))
        else:  # a closed curve: one vertex or none
            vertex_id = ends[0] if ends else -(k + 1)
            curves.append((vertex_id, vertex_id, xyz))
    return curves


def _length(ocp: ModuleType, edge: Any) -> float:
    properties = ocp.GProp.GProp_GProps()
    ocp.BRepGProp.BRepGProp.LinearProperties_s(edge, properties)
    return float(properties.Mass())


def _face_table(ocp: ModuleType, model: Model, solid: int) -> _Faces:
    """The face table of a solid (made one time, then kept in the model)."""
    if solid in model._faces:
        return model._faces[solid]
    tool = ocp.BRep.BRep_Tool
    faces = _each(ocp, model.solids[solid], ocp.TopAbs.TopAbs_FACE)
    edge_map = ocp.collections.IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    ocp.TopExp.TopExp.MapShapes_s(model.solids[solid], ocp.TopAbs.TopAbs_EDGE, edge_map)
    on_edge: list[Any] = []
    ends: list[tuple[NDArray[np.float64], ...]] = []
    for k in range(1, edge_map.Extent() + 1):
        edge = ocp.TopoDS.TopoDS.Edge(edge_map.FindKey(k))
        degenerated = bool(tool.Degenerated_s(edge))
        on_edge.append(None if degenerated else _projector(
            ocp.GeomAPI.GeomAPI_ProjectPointOnCurve, tool.Curve_s(edge, 0.0, 0.0),
            *tool.Range_s(edge)))
        ends.append(() if degenerated else tuple(_xyz(tool.Pnt_s(vertex)) for vertex in _each(
            ocp, edge, ocp.TopAbs.TopAbs_VERTEX)))
    face_edges = []
    for face in faces:
        found = ocp.collections.IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        ocp.TopExp.TopExp.MapShapes_s(face, ocp.TopAbs.TopAbs_EDGE, found)
        face_edges.append(tuple(edge_map.FindIndex(found.FindKey(j)) - 1
                                for j in range(1, found.Extent() + 1)))
    ranges = tuple(ocp.BRepTools.BRepTools.UVBounds_s(face) for face in faces)
    table = _Faces(
        faces=tuple(faces),
        boxes=np.array([_box(ocp, face) for face in faces], dtype=float).reshape(-1, 6),
        tolerances=tuple(float(tool.Tolerance_s(face)) for face in faces),
        on_face=tuple(_projector(ocp.GeomAPI.GeomAPI_ProjectPointOnSurf, tool.Surface_s(face),
                                 *bounds) for face, bounds in zip(faces, ranges, strict=True)),
        face_edges=tuple(face_edges),
        on_edge=tuple(on_edge),
        ends=tuple(ends),
    )
    model._faces[solid] = table
    return table


def _projector(kind: Any, geometry: Any, *bounds: float) -> Any:
    """A projector of OCP (`kind`) on a curve or a surface in its parameter range, or None when
    the kernel cannot make it."""
    try:
        projector = kind()
        projector.Init(geometry, *(float(b) for b in bounds))
    except Exception:  # noqa: BLE001 (OCP raises Standard_Failure with its text)
        return None
    return projector


def distances(
    model: Model, solid: int, points: NDArray[np.float64], site: str
) -> NDArray[np.float64]:
    """The exact distance of each point to the faces of a solid, on the trimmed faces. A point
    inside the solid gets its distance to the surface, not 0.

    For each face: the projections on the face that are in the trimmed face, and the
    projections on its edges and their end vertices, else `BRepExtrema_DistShapeShape`; see the
    module docstring. A failed `BRepExtrema_DistShapeShape`
    raises `InvalidGeometry`.

    The faces are tried nearest box first; a face whose box is farther than the best distance
    found is skipped (the box holds the face, so its distance is a lower bound)."""
    ocp = _ocp(site)
    table = _face_table(ocp, model, solid)
    out = np.empty(len(points))
    for k, p in enumerate(points):
        gap = np.maximum(0.0, np.maximum(table.boxes[:, :3] - p, p - table.boxes[:, 3:]))
        bound = np.linalg.norm(gap, axis=1)
        point = ocp.gp.gp_Pnt(float(p[0]), float(p[1]), float(p[2]))
        on_edge: dict[int, float | None] = {}
        best = math.inf
        for j in np.argsort(bound):
            if bound[j] >= best:
                break
            found = _projected(ocp, table, int(j), point)
            for edge in table.face_edges[j]:
                if edge not in on_edge:
                    on_edge[edge] = _on_edge(table, edge, point, p)
                value = on_edge[edge]
                if value is not None and (found is None or value < found):
                    found = value
            if found is None:
                found = _extrema(ocp, table.faces[j], point)
            if found is None:
                where = (float(p[0]), float(p[1]), float(p[2]))
                raise InvalidGeometry(
                    f"CAD kernel: the distance of point {where} (CAD axes, m) to face {int(j)} "
                    f"of solid {solid} failed (BRepExtrema_DistShapeShape is not done), called "
                    f"at {site}",
                    data={"volume": solid, "face": int(j), "point_cad_m": where, "point": k,
                          "site": site},
                )
            best = min(best, found)
        out[k] = best
    return out


def _projected(ocp: ModuleType, table: _Faces, face: int, point: Any) -> float | None:
    """The distance from a point to its nearest projection on the surface of a face that is in
    the trimmed face; None when there is none."""
    projection = table.on_face[face]
    if projection is None:
        return None
    try:
        projection.Perform(point)
        count = projection.NbPoints()
    except Exception:  # noqa: BLE001 (OCP raises Standard_Failure with its text)
        return None
    found: float | None = None
    for n in range(1, count + 1):
        distance = float(projection.Distance(n))
        if found is not None and distance >= found:
            continue
        u, v = projection.Parameters(n)
        classifier = ocp.BRepClass.BRepClass_FaceClassifier(
            table.faces[face], ocp.gp.gp_Pnt2d(u, v), table.tolerances[face])
        if classifier.State() in (ocp.TopAbs.TopAbs_IN, ocp.TopAbs.TopAbs_ON):
            found = distance
    return found


def _on_edge(table: _Faces, edge: int, point: Any, p: NDArray[np.float64]) -> float | None:
    """The distance from a point to an edge: the nearest of its projections on the curve in the
    range of the edge and of its end vertices. None for a degenerated edge (a point of no
    length) and when the projection fails."""
    projection = table.on_edge[edge]
    if projection is None:
        return None
    found = min((float(np.linalg.norm(p - end)) for end in table.ends[edge]), default=math.inf)
    try:
        projection.Perform(point)
        if projection.NbPoints() > 0:
            found = min(found, float(projection.LowerDistance()))
    except Exception:  # noqa: BLE001 (OCP raises Standard_Failure with its text)
        return None
    return found if math.isfinite(found) else None


def _extrema(ocp: ModuleType, face: Any, point: Any) -> float | None:
    """`BRepExtrema_DistShapeShape` of a point and a face; None when it is not done."""
    vertex = ocp.BRepBuilderAPI.BRepBuilderAPI_MakeVertex(point).Vertex()
    try:
        extrema = ocp.BRepExtrema.BRepExtrema_DistShapeShape(vertex, face)
        if not extrema.IsDone():
            return None
        return float(extrema.Value())
    except Exception:  # noqa: BLE001 (OCP raises Standard_Failure with its text)
        return None


def surface_nodes(model: Model, solid: int, spacing: float, site: str) -> NDArray[np.float64]:
    """Points on the faces of a solid: two neighbour points of a face grid or of an edge are
    `spacing` or less apart (no mesher).

    The rule. For each face: a grid of equal steps in the parameter range of its surface. A
    first count of steps in u is the length of the longest of `_ISO_CURVES` iso-curves of
    constant v over `spacing`, rounded up (the length of an iso-curve: the longest step of the
    polyline of `_ISO_STEPS` equal parameter steps, times `_ISO_STEPS`); the same in v. Then the
    surface is evaluated at all grid points, and while the longest distance between two
    neighbour grid points along u (or v) is more than `spacing`, the count in u (or v) is made
    larger by that ratio. A grid point is kept when it is in the trimmed face or on its border
    (`BRepClass_FaceClassifier`). Then, along each edge of the solid, points at about equal
    steps of length, its two ends included (`GCPnts_QuasiUniformAbscissa`), with the count made
    larger in the same way until two neighbour points are `spacing` or less apart. The steps are
    distances between points (chords): an arc between two points is a little longer."""
    ocp = _ocp(site)
    tool = ocp.BRep.BRep_Tool
    shape = model.solids[solid]
    found: list[NDArray[np.float64]] = []
    inside = (ocp.TopAbs.TopAbs_IN, ocp.TopAbs.TopAbs_ON)
    for face in _each(ocp, shape, ocp.TopAbs.TopAbs_FACE):
        surface = ocp.BRepAdaptor.BRepAdaptor_Surface(face)
        u0, u1, v0, v1 = ocp.BRepTools.BRepTools.UVBounds_s(face)
        steps = np.linspace(0.0, 1.0, _ISO_STEPS + 1)
        across = np.linspace(0.0, 1.0, _ISO_CURVES)
        speed_u = max(_longest_step(surface, u0 + steps * (u1 - u0), np.full(len(steps), v))
                      for v in v0 + across * (v1 - v0))
        speed_v = max(_longest_step(surface, np.full(len(steps), u), v0 + steps * (v1 - v0))
                      for u in u0 + across * (u1 - u0))
        count_u = max(1, math.ceil(_ISO_STEPS * speed_u / spacing))
        count_v = max(1, math.ceil(_ISO_STEPS * speed_v / spacing))
        while True:
            u_values, v_values = np.linspace(u0, u1, count_u + 1), np.linspace(v0, v1, count_v + 1)
            grid = np.array([[_xyz(surface.Value(float(u), float(v))) for v in v_values]
                             for u in u_values])
            step_u = float(np.linalg.norm(np.diff(grid, axis=0), axis=2).max())
            step_v = float(np.linalg.norm(np.diff(grid, axis=1), axis=2).max())
            if step_u <= spacing and step_v <= spacing:
                break
            count_u = _more(count_u, step_u, spacing)
            count_v = _more(count_v, step_v, spacing)
        # The tolerance of the classifier in the (u, v) plane is the tolerance of the face (a
        # length in metres), as OpenCascade gives it to this classifier in its own code: a
        # band of round-off at the border. A grid point in the band is ON and kept, so the
        # band can only add points on the border of the face.
        tolerance = float(tool.Tolerance_s(face))
        for i, u in enumerate(u_values):
            for j, v in enumerate(v_values):
                classifier = ocp.BRepClass.BRepClass_FaceClassifier(
                    face, ocp.gp.gp_Pnt2d(float(u), float(v)), tolerance)
                if classifier.State() in inside:
                    found.append(grid[i, j])
    for k, edge in enumerate(_each(ocp, shape, ocp.TopAbs.TopAbs_EDGE)):
        if tool.Degenerated_s(edge):
            continue
        curve = ocp.BRepAdaptor.BRepAdaptor_Curve(edge)
        count = max(2, math.ceil(_length(ocp, edge) / spacing) + 1)
        while True:
            abscissa = ocp.GCPnts.GCPnts_QuasiUniformAbscissa(curve, count)
            if not abscissa.IsDone():
                raise InvalidGeometry(
                    f"CAD kernel: the points along edge {k} of solid {solid} failed "
                    f"(GCPnts_QuasiUniformAbscissa is not done for {count} points), called at "
                    f"{site}",
                    data={"volume": solid, "edge": k, "points": count, "site": site},
                )
            xyz = np.array([_xyz(curve.Value(abscissa.Parameter(n)))
                            for n in range(1, abscissa.NbPoints() + 1)])
            step = float(np.linalg.norm(np.diff(xyz, axis=0), axis=1).max())
            if step <= spacing:
                break
            count = _more(count - 1, step, spacing) + 1
        found.extend(xyz)
    return np.array(found, dtype=float).reshape(-1, 3)


def _more(count: int, step: float, spacing: float) -> int:
    """A count of steps made larger by the ratio of the longest step to `spacing` (at least one
    more), or the same count when the longest step is `spacing` or less."""
    if step <= spacing:
        return count
    return max(count + 1, math.ceil(count * step / spacing))


def _longest_step(surface: Any, u: NDArray[np.float64], v: NDArray[np.float64]) -> float:
    """The longest step of the polyline through the surface points at (u, v)."""
    xyz = np.array([_xyz(surface.Value(float(a), float(b))) for a, b in zip(u, v, strict=True)])
    return float(np.linalg.norm(np.diff(xyz, axis=0), axis=1).max())
