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
  chord, in the repeat pass of the CAD binding of stage 2, deleted in stage 3). Without the
  approximation the cut points are up to 15 times farther from the faces (6.6e-6 m on the V test
  foil).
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
  deflection. The points of a face are not welded to the points of the next face.
- Memory of the triangles. The count of a shape is known only after the mesher has made it, and
  the mesher needs about 360 B for each triangle of a shape of many faces, but 1 to 4 kB for each
  triangle of one large face (measured 2026-11-29). So the budget has three guards: a
  deflection under `SMALLEST_DEFLECTION_OF_SIZE` of the size is refused as a unit fault (on
  2026-11-28 a deflection of 2e-5 given in the wrong unit made a mesh of 50 GB); a deflection
  finer than the default is first estimated from a mesh at the default (`estimated_count`), for
  the file and for each face (`FACE_BUDGET`), shape by shape with a running total and a clean of
  each shape after its count, before a triangle is made at it (measured: about 33 B for each
  triangle at the default while it is kept); and the real count is added shape by shape.
- Names of the shapes: from the transfer map of the reader, in the same read as the triangles.
  For a solid, the name of its entity (`MANIFOLD_SOLID_BREP`); for a shell, the name of the
  `SHELL_BASED_SURFACE_MODEL` that lists it, found by identity; never the name of the shell
  entity itself (an exporter can write `'NONE'` there): a shell that no surface model lists
  has no name (`shape_<k>` and a note in the reader); for a face, the name of its entity.
  OpenCascade decodes the names (`\\X2\\00f6\\X0\\` is `ö`). The order of the entity ids in
  the text is not the order of the shapes (the kitefoil file: ids `[2], [1], Sweep-Körper, [3]`,
  shapes `[1], [2], [3], Sweep-Körper`). The binding of OCP gives no number for an entity
  (`Number` gives 0), so a shell is found by its Python wrapper: pybind gives one wrapper for one
  object while it lives.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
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
longest side of their box): 1.02 mm for the MiniPOC (design 7.3 of the studio workbench). A
display setting, not physics."""

SMALLEST_DEFLECTION_OF_SIZE = 1e-6
"""A linear deflection under this fraction of the size of the shapes is refused: a tolerance
that small is a unit fault (a guard on the memory, not physics)."""

ANGULAR_DEFLECTION_RAD = 0.1
"""The angular deflection of the triangles of a reference (design 7.3). A display setting."""

ESTIMATE_FACTOR = 1.5
"""The count of triangles at a deflection `d` finer than the default `d0` is estimated as
`ESTIMATE_FACTOR * n0 * d0 / d` (`n0`: the count at `d0`). Measured 2026-11-29: the count
follows 1/d exactly on a made sphere and a made torus; on the MiniPOC the local exponent of the
count was at most 1.21 (one strut, from 2 to 1 mm) and 0.19 for the whole file from 1 to 0.25 mm.
A guard on the memory, not physics."""

FACE_BUDGET = 500_000
"""The largest estimated count of triangles of one face. The mesher needs 1 to 4 kB for each
triangle of one face, and more for each triangle as the face gets more (measured 2026-11-29 on a
made sphere of one face: 0.52 GB for 100 520 triangles, 1.73 GB for 335 294; the memory grows
as about N^1.5). At this cap the real count is about 330 000 by the 1/d law: about 2 GB. Many
faces need about 360 B for each triangle (the MiniPOC). A guard on the memory, not physics."""

LARGEST_SIZE_M = 1000.0
"""A shape with a box that is not finite or that has a side longer than this is geometry with
no end (a plane or a line with its natural bounds): it is refused, because the default
deflection comes from the size."""

LARGEST_STEP_FILE_MB = 150.0
"""The largest STEP file that is read (a STEP source or a reference), in megabytes (1e6 bytes).
The STEP reader of the kernel holds the whole model of the file before a shape can be counted:
about 11 bytes of memory for each byte of the file (one file measured: 24 MB for the 2.24 MB
MiniPOC file). So a file at this limit takes about 1.7 GB (an estimate). A guard on the memory,
not physics. `size_guard` checks it."""

_BYTES_PER_MB = 1e6


def size_guard(path: str | Path, largest_mb: float, kind: str, what_to_do: str) -> None:
    """Raise `OverBudget` when the file at `path` has more than `largest_mb` megabytes (1e6
    bytes). Call it before a reader opens the file. The message gives the size, the limit, the
    kind of file (`"a STEP file"`) and `what_to_do`; the data has `file`, `size_mb` and
    `largest_mb`."""
    size_mb = os.path.getsize(path) / _BYTES_PER_MB
    if size_mb > largest_mb:
        raise OverBudget(
            f"{path}: the file is {size_mb:.4g} MB, over the limit of {largest_mb:.4g} MB for "
            f"{kind}. Make the file smaller: {what_to_do}",
            data={"file": str(path), "size_mb": size_mb, "largest_mb": largest_mb})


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
        import OCP.StepRepr
        import OCP.StepShape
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

    `solids` holds the solids (shapes of OCP), in the order of the file; `names` the name of
    each solid from the transfer map of the reader (module docstring, "Names of the shapes"; `""`
    for a solid with no name). The results of `volume_info` and the face tables of `distances`
    are kept here when they are made, one per solid: the session asks for the box of a solid at
    each cut."""

    __slots__ = ("_faces", "_info", "names", "path", "solids")

    def __init__(self, path: str, solids: tuple[Any, ...], names: tuple[str, ...]) -> None:
        self.path: str = path
        self.solids: tuple[Any, ...] = solids
        self.names: tuple[str, ...] = names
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
    """Read a STEP file. Its solids are in the order of the file, with their names (`_names`,
    from the same read)."""
    ocp = _ocp(site)
    reader = _reader(ocp, path, site)
    solids = _each(ocp, reader.OneShape(), ocp.TopAbs.TopAbs_SOLID)
    return Model(path, tuple(solids), tuple(_names(ocp, reader, solids)))


def _reader(ocp: ModuleType, path: str, site: str) -> Any:
    """The STEP reader of a file after the transfer of all its roots, in metres. Its
    `OneShape()` is the shape of the file; its work session holds the transfer map."""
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
    return reader


# Triangles of the shapes of a file


@dataclass(frozen=True, eq=False)
class ShapeTriangles:
    """The triangles of one shape of a STEP file (`triangles`).

    - `name`: the name of the shape in the file (module docstring); `""` when it has none.
    - `points` (n, 3): metres, axes of the file. `triangles` (m, 3): indices of `points`.
    - `faces`: the count of faces of the shape; `faces_with_no_triangles`: the faces that the
      mesher did not make into triangles (they are not in the arrays).
    - `deflection_m`: the deflection that made the shape: the one of the file, or the default
      when a finer one was asked and a face of the shape gave no triangles at the default (the
      estimate cannot see such a face, so the shape is not made finer)."""

    name: str
    points: NDArray[np.float64]
    triangles: NDArray[np.int64]
    faces: int
    faces_with_no_triangles: int
    deflection_m: float


@dataclass(frozen=True, eq=False)
class FileTriangles:
    """The triangles of a STEP file (`triangles`): the shapes in the order of the kernel, the
    linear deflection that made them and the size of the shapes (the longest side of their box),
    both in metres."""

    shapes: tuple[ShapeTriangles, ...]
    deflection_m: float
    size_m: float


def estimated_count(count: int, counted_at_m: float, deflection_m: float) -> float:
    """The estimated count of triangles at `deflection_m` of a shape or a face that has `count`
    triangles at the coarser `counted_at_m` (`ESTIMATE_FACTOR`). A guard on the memory."""
    return ESTIMATE_FACTOR * count * counted_at_m / deflection_m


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


def _names(ocp: ModuleType, reader: Any, shapes: list[Any]) -> list[str]:
    """The name of each shape from the transfer map of the reader (module docstring); `""` for
    a shape with no entity or no name, and for a shell that no surface model lists."""
    session = reader.WS()
    transfer = session.TransferReader()
    owners: dict[int, str] = {}
    kept: list[Any] = []  # the wrappers stay alive while `owners` is used (ids are not reused)
    if any(shape.ShapeType() == ocp.TopAbs.TopAbs_SHELL for shape in shapes):
        model = session.Model()
        surface_model = ocp.StepShape.StepShape_ShellBasedSurfaceModel
        for number in range(1, model.NbEntities() + 1):
            entity = model.Value(number)
            if not isinstance(entity, surface_model):
                continue
            name = entity.Name().ToCString()
            boundary = entity.SbsmBoundary()
            for k in range(boundary.Lower(), boundary.Upper() + 1):
                select = boundary.Value(k)
                shell = select.OpenShell() or select.ClosedShell()
                if shell is not None:
                    kept.append(shell)
                    owners[id(shell)] = name
    item = ocp.StepRepr.StepRepr_RepresentationItem
    names: list[str] = []
    for shape in shapes:
        # In an assembly the shape is placed: its entity is the result of the shape with no
        # place (with its place, the map gives the occurrence in the assembly).
        bare = shape.Located(ocp.TopLoc.TopLoc_Location())
        entity = None
        for candidate, mode in ((bare, 0), (shape, 0), (bare, 1), (shape, 1)):
            try:
                entity = transfer.EntityFromShapeResult(candidate, mode)
            except Exception:  # noqa: BLE001 (OCP raises Standard_OutOfRange for no result)
                entity = None
            if isinstance(entity, item):
                break
            entity = None
        if shape.ShapeType() == ocp.TopAbs.TopAbs_SHELL:
            # Only the surface model that lists the shell by identity names it; the name of the
            # shell entity itself is never taken (an exporter can write 'NONE' there).
            names.append("" if entity is None else owners.get(id(entity), ""))
        elif entity is None:
            names.append("")
        else:
            name = getattr(entity, "Name", None)
            names.append("" if name is None else name().ToCString())
    return names


def _size_m(ocp: ModuleType, shapes: list[Any], names: list[str], path: str,
            site: str) -> float:
    """The longest side of the box of the shapes (from their geometry), in metres. The curves
    and points of a file are not in it (a file can hold a line with no end). A shape whose box
    is not finite or longer than `LARGEST_SIZE_M` raises `InvalidDefinition`."""
    total = ocp.Bnd.Bnd_Box()
    for k, shape in enumerate(shapes):
        box = ocp.Bnd.Bnd_Box()
        ocp.BRepBndLib.BRepBndLib.Add_s(shape, box, False)
        if box.IsVoid():
            continue
        corners = np.concatenate([_xyz(box.CornerMin()), _xyz(box.CornerMax())])
        if not (np.isfinite(corners).all() and np.all(corners[3:] - corners[:3]
                                                      <= LARGEST_SIZE_M)):
            label = f"shape {k + 1}" + (f" ({names[k]!r})" if names[k] else "")
            raise refused("CAD kernel", f"{path}: {label} holds geometry with no end (its box "
                          f"is not finite or longer than {LARGEST_SIZE_M:g} m), so it has no "
                          "size for a deflection; take it out of the file", site, file=path,
                          shape=k + 1, name=names[k])
        total.Add(box)
    if total.IsVoid():
        return 0.0
    return float(np.max(_xyz(total.CornerMax()) - _xyz(total.CornerMin())))


def triangles(path: str, deflection_m: float | None, angular_rad: float, budget: int,
              site: str) -> FileTriangles:
    """The triangles of each shape of a STEP file (module docstring), for display and for a
    measure, from one read of the file. A face that the kernel reverses has its triangles turned.

    `deflection_m` is the largest distance of the triangles from the surface, in metres; None:
    `DEFLECTION_OF_SIZE` of the size of the shapes (`d0`). It must be a finite number over 0,
    and not under `SMALLEST_DEFLECTION_OF_SIZE` of the size (`InvalidDefinition`, with
    `smallest_deflection_m` in its data). `angular_rad` is the angular deflection. `budget` is
    the largest count of triangles (`OverBudget`):

    - At `d0` or coarser: the shapes are made into triangles one by one, and the read stops at
      the first shape that passes the budget, before its arrays are made.
    - Finer than `d0`: first each shape is made at `d0` and its count is scaled
      (`estimated_count`). When the estimate of the file passes `budget`, or that of one face
      passes `FACE_BUDGET`, the read stops before a triangle is made at the fine deflection;
      the data has the estimate and `finest_deflection_m`, the finest deflection that the
      estimates allow. The pass is a running total: each shape is cleaned after its count, and
      the pass stops at the first shape that passes a budget (also the count at `d0` alone);
      then `complete` is False and `finest_deflection_m` is a lower bound. A shape with a face
      that gives no triangles at `d0` is made at `d0` only. Then as above, with the real
      counts.

    When `OverBudget` is raised, the triangles that the kernel holds are cleaned. No shape, or
    a shape with no end, raises `InvalidDefinition`."""
    ocp = _ocp(site)
    owner = "CAD kernel"
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise refused(owner, f"budget={budget!r} must be an integer >= 1", site, file=path,
                      budget=budget)
    if not (math.isfinite(angular_rad) and 0.0 < angular_rad < math.pi):
        raise refused(owner, f"angular_rad={angular_rad!r} must be over 0 and under pi", site,
                      file=path, angular_rad=angular_rad)
    if deflection_m is not None and not (math.isfinite(deflection_m) and deflection_m > 0.0):
        raise refused(owner, f"the deflection {deflection_m!r} m of {path} must be a finite "
                      "number over 0", site, file=path, deflection_m=deflection_m)
    reader = _reader(ocp, path, site)
    shapes = _shapes(ocp, reader.OneShape())
    if not shapes:
        raise refused(owner, f"{path} has no solid, no shell and no face", site, file=path)
    names = _names(ocp, reader, shapes)
    del reader  # the shapes do not need the model of the file
    size_m = _size_m(ocp, shapes, names, path, site)
    if size_m <= 0.0:
        raise refused(owner, f"{path}: its shapes have no size", site, file=path)
    default_m = DEFLECTION_OF_SIZE * size_m
    wanted_m = default_m if deflection_m is None else deflection_m
    smallest_m = SMALLEST_DEFLECTION_OF_SIZE * size_m
    if wanted_m < smallest_m:
        raise refused(
            owner,
            f"the deflection {_apart(wanted_m, smallest_m)} m of {path} is under "
            f"{_apart(smallest_m, wanted_m)} m "
            f"({SMALLEST_DEFLECTION_OF_SIZE:g} of the size of its shapes, {size_m:.4g} m): a "
            "tolerance that small is a unit fault",
            site, file=path, deflection_m=wanted_m, smallest_deflection_m=smallest_m,
            default_deflection_m=default_m, size_m=size_m)
    meshed: list[Any] = []
    found: list[ShapeTriangles] = []
    faces: list[tuple[Any, Any, Any]] = []
    try:
        coarse: set[int] = set()
        if wanted_m < default_m:
            coarse = _check_estimate(ocp, shapes, names, meshed, path, default_m, wanted_m,
                                     angular_rad, budget)
        total = 0
        for k, (shape, name) in enumerate(zip(shapes, names, strict=True)):
            made_m = default_m if k in coarse else wanted_m
            faces, count, empty = _mesh(ocp, shape, made_m, angular_rad)
            meshed.append(shape)
            total += count
            if total > budget:
                raise OverBudget(
                    f"{path}: at least {total} triangles at a deflection of "
                    f"{wanted_m * 1000.0:.4g} mm, more than the budget of {budget}. Make the "
                    "reference smaller: give a larger deflection, or take shapes out of the file",
                    data={"count": total, "budget": budget, "file": path, "estimated": False,
                          "deflection_m": wanted_m})
            points, corners = _face_arrays(ocp, [face for face in faces if face[1] is not None])
            found.append(ShapeTriangles(name, points, corners, len(faces), empty, made_m))
    except OverBudget:
        faces.clear()  # the handles to the triangulations go, then the clean frees them
        for shape in meshed:
            ocp.BRepTools.BRepTools.Clean_s(shape)
        meshed.clear()
        found.clear()
        shapes.clear()
        raise
    return FileTriangles(tuple(found), float(wanted_m), size_m)


def _apart(value: float, other: float) -> str:
    """`value` with 4 significant digits, or more until its text differs from that of `other`
    (so that a message never says "2e-07 is under 2e-07")."""
    for digits in range(4, 18):
        if f"{value:.{digits}g}" != f"{other:.{digits}g}":
            return f"{value:.{digits}g}"
    return repr(value)


def _mesh(ocp: ModuleType, shape: Any, deflection_m: float, angular_rad: float
          ) -> tuple[list[tuple[Any, Any, Any]], int, int]:
    """Make the triangles of one shape in the kernel: for each face (face, its triangulation or
    None, its location), the count of triangles and the count of faces with none."""
    ocp.BRepMesh.BRepMesh_IncrementalMesh(shape, float(deflection_m), False, float(angular_rad),
                                          True)
    faces: list[tuple[Any, Any, Any]] = []
    count = empty = 0
    explorer = ocp.TopExp.TopExp_Explorer(shape, ocp.TopAbs.TopAbs_FACE)
    while explorer.More():
        face = ocp.TopoDS.TopoDS.Face(explorer.Current())
        location = ocp.TopLoc.TopLoc_Location()
        mesh = ocp.BRep.BRep_Tool.Triangulation_s(face, location)
        if mesh is None or mesh.NbTriangles() == 0:
            mesh = None
            empty += 1
        else:
            count += mesh.NbTriangles()
        faces.append((face, mesh, location))
        explorer.Next()
    return faces, count, empty


def _face_counts(ocp: ModuleType, shape: Any, deflection_m: float, angular_rad: float
                 ) -> list[int]:
    """The count of triangles of each face of a shape made at `deflection_m` (no handle to a
    triangulation is kept, so that a clean of the shape frees it)."""
    faces = _mesh(ocp, shape, deflection_m, angular_rad)[0]
    return [0 if mesh is None else int(mesh.NbTriangles()) for _, mesh, _ in faces]


def _check_estimate(ocp: ModuleType, shapes: list[Any], names: list[str], meshed: list[Any],
                    path: str, default_m: float, wanted_m: float, angular_rad: float,
                    budget: int) -> set[int]:
    """The estimate pass of `triangles`, a running total: make one shape at the default
    deflection, count the triangles of each of its faces, clean its triangles at once, add its
    estimate at `wanted_m`, and raise `OverBudget` as soon as the count at the default, the
    estimate of the file or that of one face passes its budget. A refusal before the last shape
    has `complete` False in its data: the finest deflection that it gives is then a lower bound.

    Return the shapes with a face that has no triangles at the default: they are made at the
    default only (their count there, not an estimate, goes in the total)."""
    coarse: set[int] = set()
    counted = estimate = 0.0
    largest: tuple[int, int, int] = (0, 0, 0)  # count at the default, shape, face (from 1)
    for k, shape in enumerate(shapes):
        meshed.append(shape)
        each = _face_counts(ocp, shape, default_m, angular_rad)
        ocp.BRepTools.BRepTools.Clean_s(shape)
        meshed.pop()
        counted += sum(each)
        if 0 in each:
            coarse.add(k)
            estimate += sum(each)
        else:
            estimate += estimated_count(sum(each), default_m, wanted_m)
            for j, count in enumerate(each):
                if count > largest[0]:
                    largest = (count, k, j + 1)
        complete = k == len(shapes) - 1
        common = {"budget": budget, "file": path, "deflection_m": wanted_m,
                  "default_deflection_m": default_m, "complete": complete,
                  "shapes_counted": k + 1, "shapes": len(shapes)}
        read = ("" if complete else f" (the file was not read to its end: {k + 1} of "
                f"{len(shapes)} shapes counted)")
        if counted > budget:
            raise OverBudget(
                f"{path}: at least {round(counted)} triangles at the default deflection of "
                f"{default_m * 1000.0:.4g} mm{read}, more than the budget of {budget}; a finer "
                "deflection gives more. Make the reference smaller: give a deflection larger "
                "than the default, or take shapes out of the file",
                data={"count": round(counted), **common, "estimated": False,
                      "counted_at_deflection_m": default_m})
        face_estimate = estimated_count(largest[0], default_m, wanted_m)
        if face_estimate <= FACE_BUDGET and estimate <= budget:
            continue
        finest_m = max(estimated_count(round(counted), default_m, budget),
                       estimated_count(largest[0], default_m, FACE_BUDGET))
        advice = (f"The finest deflection that the estimate allows for this file is "
                  f"{finest_m * 1000.0:.4g} mm: give that or a larger deflection." if complete
                  else f"The finest deflection that the estimate can allow is at least "
                  f"{finest_m * 1000.0:.4g} mm; a deflection near it may still be refused by the "
                  "shapes that were not counted.")
        common |= {"estimated": True, "finest_deflection_m": finest_m}
        if face_estimate > FACE_BUDGET:
            label = names[largest[1]] or f"shape_{largest[1] + 1}"
            raise OverBudget(
                f"{path}: face {largest[2]} of {label} would have about {round(face_estimate)} "
                f"triangles at a deflection of {wanted_m * 1000.0:.4g} mm (an estimate from its "
                f"{largest[0]} triangles at {default_m * 1000.0:.4g} mm), more than the budget "
                f"of {FACE_BUDGET} for one face{read}. {advice}",
                data={"count": round(face_estimate), **common, "face_budget": FACE_BUDGET,
                      "group": label, "face": largest[2], "face_count": largest[0]})
        raise OverBudget(
            f"{path}: {'about' if complete else 'at least about'} {round(estimate)} triangles at "
            f"a deflection of {wanted_m * 1000.0:.4g} mm (an estimate from {round(counted)} "
            f"triangles at {default_m * 1000.0:.4g} mm){read}, more than the budget of "
            f"{budget}. {advice}",
            data={"count": round(estimate), **common})
    return coarse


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
