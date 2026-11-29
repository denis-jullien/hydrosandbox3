# tests/rhino_files.py
"""Small Rhino files made with rhino3dm, for the tests of `hydrosandbox.rhino` and of a `.3dm`
reference. A test may import rhino3dm directly; the import rule is for `src/`.

`SetMesh` of rhino3dm takes the mesh that it is given and frees it, so a mesh made in Python and
given to it is freed two times and the process stops (measured with rhino3dm 8.35).
`add_stored_meshes` therefore sets the stored meshes in a child process that writes the file and
ends with `os._exit(0)`, before Python frees the meshes.
"""

import importlib
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

r: Any = importlib.import_module("rhino3dm")  # its stubs miss calls that it has

UNIT_SYSTEMS = {"mm": "Millimeters", "m": "Meters", "inch": "Inches", "cm": "Centimeters",
                "none": "None"}


def model(unit="mm"):
    made = r.File3dm()
    made.Settings.ModelUnitSystem = getattr(r.UnitSystem, UNIT_SYSTEMS[unit])
    return made


def layer(made, name, *, parent=None, visible=True, colour=None):
    """Add a layer; `parent` is the index of its parent layer. Returns its index."""
    item = r.Layer()
    item.Name = name
    item.Visible = visible
    if colour is not None:
        item.Color = (*colour, 255)
    if parent is not None:
        item.ParentLayerId = made.Layers[parent].Id
    return made.Layers.Add(item)


def attributes(name="", layer_index=0, *, visible=True, colour=None):
    item = r.ObjectAttributes()
    item.Name = name
    item.LayerIndex = layer_index
    item.Visible = visible
    if colour is not None:
        item.ColorSource = r.ObjectColorSource.ColorFromObject
        item.ObjectColor = (*colour, 255)
    return item


def quarter_cylinder(radius_mm=100.0, length_mm=200.0, bunch=1.0):
    """One rational NURBS surface: the quarter of a cylinder of axis x, from +y to +z (lengths
    in the unit of the file, millimetres in the tests). The weights (1, bunch sqrt(1/2),
    bunch^2) give the same arc; with bunch != 1 the parameter is uneven along it (the points of
    equal steps of v bunch at one end)."""
    surface = r.NurbsSurface.Create(3, True, 2, 3, 2, 3)
    weights = (1.0, bunch * math.sqrt(0.5), bunch * bunch)
    rows = ((0.0, radius_mm, 0.0), (0.0, radius_mm, radius_mm), (0.0, 0.0, radius_mm))
    for i, x in enumerate((0.0, length_mm)):
        for j, ((_, y, z), w) in enumerate(zip(rows, weights, strict=True)):
            surface.Points[i, j] = r.Point4d(x * w, y * w, z * w, w)
    for k, knot in enumerate((0.0, 1.0)):
        surface.KnotsU[k] = knot
    for k, knot in enumerate((0.0, 0.0, 1.0, 1.0)):
        surface.KnotsV[k] = knot
    assert surface.IsValid
    return surface


def whole_brep(surface):
    return r.Brep.CreateFromSurface(surface)


def trimmed_disc(radius_mm=50.0):
    """A plane face trimmed by a circle: one loop of one trim, not its whole surface."""
    return r.Brep.CreateTrimmedPlane(r.Plane.WorldXY(), r.Circle(radius_mm).ToNurbsCurve())


def rectangle_plane(width_mm=10.0, height_mm=5.0):
    """A plane face made from a rectangle: its plane surface is the box of the rectangle, so
    its loop is on the sides of its surface (a whole surface)."""
    points = r.Point3dList(5)
    for x, y in ((0, 0), (width_mm, 0), (width_mm, height_mm), (0, height_mm), (0, 0)):
        points.Add(float(x), float(y), 0.0)
    return r.Brep.CreateTrimmedPlane(r.Plane.WorldXY(),
                                     r.Curve.CreateControlPointCurve(points, 1))


def mesh(points, faces):
    """A mesh of `points` and `faces` (3 or 4 indices each)."""
    made = r.Mesh()
    for x, y, z in points:
        made.Vertices.Add(float(x), float(y), float(z))
    for face in faces:
        made.Faces.AddFace(*face)
    return made


def write(made, path):
    path = Path(path)
    assert made.Write(str(path), 8)
    return path


_STORED = """
import json, os, sys
import importlib
from typing import Any

r: Any = importlib.import_module("rhino3dm")  # its stubs miss calls that it has
path, names = sys.argv[1], set(json.loads(sys.argv[2]))
model = r.File3dm.Read(path)
kept = []  # the meshes that SetMesh owns: Python must not free them
def quad(points):
    made = r.Mesh()
    for p in points:
        made.Vertices.Add(p.X, p.Y, p.Z)
    made.Faces.AddFace(0, 1, 2, 3)
    kept.append(made)
    return made
for item in model.Objects:
    if item.Attributes.Name not in names:
        continue
    geometry = item.Geometry
    if isinstance(geometry, r.Brep):
        for k in range(len(geometry.Faces)):
            face = geometry.Faces[k]
            u, v = face.Domain(0), face.Domain(1)
            corners = [face.PointAt(a, b) for a, b in ((u.T0, v.T0), (u.T1, v.T0),
                                                       (u.T1, v.T1), (u.T0, v.T1))]
            assert face.SetMesh(quad(corners), r.MeshType.Render)
    elif isinstance(geometry, r.Extrusion):
        box = geometry.GetBoundingBox()
        lo, hi = box.Min, box.Max
        corners = [r.Point3d(lo.X, lo.Y, lo.Z), r.Point3d(hi.X, lo.Y, lo.Z),
                   r.Point3d(hi.X, hi.Y, hi.Z), r.Point3d(lo.X, hi.Y, hi.Z)]
        assert geometry.SetMesh(quad(corners), r.MeshType.Render)
assert model.Write(path, 8)
sys.stdout.flush()
os._exit(0)
"""


def add_stored_meshes(path, names):
    """Give each face of each Brep, and each Extrusion, named in `names` a stored mesh of one
    quad (the four corners of the parameter rectangle of the face; the box of the extrusion), in
    a child process (module docstring)."""
    subprocess.run([sys.executable, "-I", "-c", _STORED, str(path), json.dumps(sorted(names))],
                   check=True)
    return path
