"""Every call to the CAD kernel: gmsh with OpenCASCADE.

gmsh is GPL-2.0-or-later. It is an optional dependency: the pixi line is `KERNEL_PIXI_LINE`, the
pip extra is `hydrosandbox[cad]`. Only this file imports gmsh, and only inside its functions. So
`import hydrosandbox` and `import hydrosandbox.cad` work in an environment with no gmsh; a
function that needs the kernel then raises `InvalidDefinition` with the name of the package.

The functions take and give values in the axes of the CAD file, in metres. The session
(`hydrosandbox.cad.session`) does the axes, the checks and the geometry with numpy.

gmsh has one global model per process. `start` opens it and `stop` closes it; `running` asks gmsh.
This module keeps no state of its own. The settings come from the CAD spike of 2026-11-20
(`~/claude-scratch/2026-11-20/cad-spike/SPIKE-REPORT.md`, section 6):

- `initialize(readConfigFiles=False, interruptible=False)`: no `~/.gmshrc`, and the SIGINT
  handler of Python stays.
- `General.Terminal = 0`: nothing on stdout or stderr.
- `Geometry.OCCTargetUnit = "M"`: the kernel reads the unit of the file and gives metres.
- A cut is the boolean intersection of the volume with a plane face. The new entities are removed
  after each cut.
- A distance is `occ.getDistance` to each face. `model.getClosestPoint` projects on the
  untrimmed surface and was wrong by up to 7.5 mm on the kitefoil wing.
"""

from __future__ import annotations

import math
from types import ModuleType

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox.errors import InvalidGeometry

KERNEL_PIXI_LINE = 'python-gmsh = ">=4.15.2,<5"'
"""The line of `[dependencies]` in `pixi.toml` that installs the kernel (conda-forge)."""

Curve = tuple[int, int, NDArray[np.float64]]
"""One curve of a cut: its start vertex tag, its end vertex tag, and points along it from the
start to the end (CAD axes, metres). A closed curve has the same tag at its two ends."""

_PLANE_MARGIN = 1.1
"""The half side of the cutting square over the diagonal of the box of the solid: the square
covers the solid in each position of the plane."""

_MIN_CURVE_POINTS = 3
"""The fewest points along one curve of a cut (its two ends and one point between)."""


def _gmsh(site: str) -> ModuleType:
    """The gmsh module, or `InvalidDefinition` that names the package and the pixi line."""
    try:
        import gmsh
    except ImportError as error:
        raise refused(
            "CAD kernel",
            f"the Python package 'gmsh' cannot be imported ({error}); install it: add "
            f"{KERNEL_PIXI_LINE} to [dependencies] in pixi.toml (or pip install "
            "'hydrosandbox[cad]')",
            site,
            package="gmsh",
            pixi_line=KERNEL_PIXI_LINE,
        ) from None
    return gmsh


def running() -> bool:
    """True when gmsh is open in this process (a session, or another user of gmsh)."""
    try:
        import gmsh
    except ImportError:
        return False
    return bool(gmsh.isInitialized())


def start(site: str) -> None:
    """Open gmsh with the settings of the spike. Refused when gmsh is open already."""
    gmsh = _gmsh(site)
    if gmsh.isInitialized():
        raise refused(
            "CAD kernel",
            "one CAD session at a time: gmsh is open in this process (close the other session "
            "first)",
            site,
        )
    gmsh.initialize(readConfigFiles=False, interruptible=False)
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setString("Geometry.OCCTargetUnit", "M")


def stop() -> None:
    """Close gmsh, if it is open. Its model and its options are gone."""
    if running():
        import gmsh

        gmsh.finalize()


def load(path: str, site: str) -> tuple[int, ...]:
    """Read a STEP file into the model. Return the tags of its volumes, in increasing order."""
    gmsh = _gmsh(site)
    try:
        gmsh.model.occ.importShapes(path)
    except Exception as error:  # noqa: BLE001 (gmsh raises a bare Exception with its log text)
        raise refused("CAD kernel", f"cannot read {path}: {error}", site, path=path) from None
    gmsh.model.occ.synchronize()
    return tuple(sorted(tag for _, tag in gmsh.model.getEntities(3)))


def _faces(gmsh: ModuleType, volume: int) -> list[int]:
    boundary = gmsh.model.getBoundary([(3, volume)], combined=False, oriented=False)
    return sorted({abs(tag) for _, tag in boundary})


def volume_info(volume: int, site: str) -> tuple[NDArray[np.float64], float, int]:
    """The box (6 values: min x, y, z, max x, y, z) of a volume, its volume in m3 and its
    number of faces. The box of OpenCASCADE can be a little larger than the solid."""
    gmsh = _gmsh(site)
    box = np.array(gmsh.model.getBoundingBox(3, volume), dtype=float)
    return box, float(gmsh.model.occ.getMass(3, volume)), len(_faces(gmsh, volume))


def section(
    volume: int, point: NDArray[np.float64], normal: NDArray[np.float64], points: int, site: str
) -> list[Curve]:
    """The curves of the section of a volume by the plane through `point` normal to `normal`.

    Each curve is sampled at equal steps of its parameter, with about `points` points on all the
    curves together (the share of a curve is its share of the length). The curves come in no
    order; the vertex tags tell which curves meet. No curve: the plane misses the volume.
    """
    gmsh = _gmsh(site)
    occ = gmsh.model.occ
    box = np.array(gmsh.model.getBoundingBox(3, volume), dtype=float)
    lo, hi = box[:3], box[3:]
    unit = normal / np.linalg.norm(normal)
    along = np.eye(3)[int(np.argmin(np.abs(unit)))]
    a = np.cross(unit, along)
    a /= np.linalg.norm(a)
    b = np.cross(unit, a)
    centre = 0.5 * (lo + hi)
    centre = centre - float(np.dot(centre - point, unit)) * unit
    half = _PLANE_MARGIN * float(np.linalg.norm(hi - lo))
    corners = [centre + half * (sa * a + sb * b) for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    tags = [occ.addPoint(*(float(v) for v in corner)) for corner in corners]
    lines = [occ.addLine(tags[k], tags[(k + 1) % 4]) for k in range(4)]
    square = occ.addPlaneSurface([occ.addCurveLoop(lines)])
    try:
        out, _ = occ.intersect([(3, volume)], [(2, square)], removeObject=False, removeTool=True)
    except Exception:
        occ.remove([(2, square)], recursive=True)
        occ.synchronize()
        raise
    occ.synchronize()
    try:
        faces = [(2, tag) for dim, tag in out if dim == 2]
        found = sorted({abs(tag) for _, tag in
                        gmsh.model.getBoundary(faces, combined=False, oriented=False)})
        lengths = [float(occ.getMass(1, tag)) for tag in found]
        total = sum(lengths)
        curves: list[Curve] = []
        for tag, length in zip(found, lengths, strict=True):
            count = max(_MIN_CURVE_POINTS, math.ceil(points * length / total) + 1)
            low, high = gmsh.model.getParametrizationBounds(1, tag)
            u = np.linspace(low[0], high[0], count)
            xyz = np.array(gmsh.model.getValue(1, tag, u), dtype=float).reshape(-1, 3)
            ends = [int(v) for v in gmsh.model.getAdjacencies(1, tag)[1]]
            if len(ends) == 2:
                first = np.array(gmsh.model.getValue(0, ends[0], []), dtype=float)
                second = np.array(gmsh.model.getValue(0, ends[1], []), dtype=float)
                if np.linalg.norm(xyz[0] - first) > np.linalg.norm(xyz[0] - second):
                    ends.reverse()
                curves.append((ends[0], ends[1], xyz))
            else:  # a closed curve: one vertex or none
                vertex = ends[0] if ends else -tag
                curves.append((vertex, vertex, xyz))
    finally:
        occ.remove(out, recursive=True)
        occ.synchronize()
    return curves


def distances(volume: int, points: NDArray[np.float64], site: str) -> NDArray[np.float64]:
    """The exact distance of each point to the faces of a volume (OpenCASCADE BRepExtrema, on
    the trimmed faces). A point inside the volume gets its distance to the surface, not 0. A
    failed computation (gmsh gives a negative distance) raises `InvalidGeometry`.

    The faces are tried nearest box first; a face whose box is farther than the best distance
    found is skipped (the box holds the face, so its distance is a lower bound)."""
    gmsh = _gmsh(site)
    occ = gmsh.model.occ
    faces = _faces(gmsh, volume)
    boxes = np.array([gmsh.model.getBoundingBox(2, face) for face in faces], dtype=float)
    out = np.empty(len(points))
    for k, p in enumerate(points):
        gap = np.maximum(0.0, np.maximum(boxes[:, :3] - p, p - boxes[:, 3:]))
        bound = np.linalg.norm(gap, axis=1)
        vertex = occ.addPoint(float(p[0]), float(p[1]), float(p[2]))
        best = math.inf
        for j in np.argsort(bound):
            if bound[j] >= best:
                break
            found = float(occ.getDistance(0, vertex, 2, faces[j])[0])
            if found < 0.0:  # gmsh: a negative distance means that the computation failed
                occ.remove([(0, vertex)])
                where = tuple(float(v) for v in p)
                raise InvalidGeometry(
                    f"CAD kernel: the distance of point {where} (CAD axes, m) to face "
                    f"{faces[j]} of volume {volume} failed (getDistance gave {found:g}), called "
                    f"at {site}",
                    data={"volume": volume, "face": faces[j], "point_cad_m": where,
                          "point": k, "site": site},
                )
            best = min(best, found)
        occ.remove([(0, vertex)])
        out[k] = best
    return out


def surface_nodes(volume: int, spacing: float, site: str) -> NDArray[np.float64]:
    """The nodes of a surface mesh of the faces of a volume, with elements of about `spacing`.
    The nodes are on the faces. The mesh is removed afterwards; the options come back."""
    gmsh = _gmsh(site)
    model = gmsh.model
    names = ("Mesh.MeshOnlyVisible", "Mesh.MeshSizeMax", "Mesh.MeshSizeMin",
             "Mesh.MeshSizeFromPoints", "Mesh.MeshSizeFromCurvature")
    saved = [gmsh.option.getNumber(name) for name in names]
    everything = model.getEntities()
    faces = _faces(gmsh, volume)
    try:
        model.setVisibility(everything, 0)
        model.setVisibility([(3, volume)], 1, recursive=True)
        for name, value in zip(names, (1.0, spacing, 0.0, 0.0, 0.0), strict=True):
            gmsh.option.setNumber(name, value)
        model.mesh.generate(2)
        found: dict[int, NDArray[np.float64]] = {}
        for face in faces:
            tags, coords, _ = model.mesh.getNodes(2, face, includeBoundary=True)
            xyz = np.asarray(coords, dtype=float).reshape(-1, 3)
            found.update(zip((int(t) for t in tags), xyz, strict=True))
    finally:
        model.mesh.clear()
        model.setVisibility(everything, 1)
        for name, value in zip(names, saved, strict=True):
            gmsh.option.setNumber(name, value)
    return np.array([found[tag] for tag in sorted(found)], dtype=float).reshape(-1, 3)
