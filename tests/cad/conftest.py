# tests/cad/conftest.py
# STEP files made by the kernel, so that the tests know the exact answer. Each file is written in
# millimetres in CAD axes; the placement AXES puts them in body axes (x forward, y starboard, z
# down).
#
# CAD axes of the files: x forward, y port, z up. So the placement turns by pi about x, and the
# origin of the file at body (0, 0.2, 0) m puts the middle of the 400 mm extrusion at body y = 0:
# body y = 0.2 - 1e-3 file y.
import contextlib
import ctypes
import importlib
import math
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs

try:
    importlib.import_module("OCP")
    ocp: Any = SimpleNamespace(**{name: importlib.import_module(f"OCP.{name}") for name in (
        "BRep", "BRepAlgoAPI", "BRepBuilderAPI", "BRepExtrema", "BRepOffsetAPI", "BRepPrimAPI", "GC",
        "Geom", "GeomAPI",
        "IFSelect", "STEPControl", "TopoDS", "collections", "gp")})
except ImportError:  # the tests of this folder skip; see pytest_collection_modifyitems
    ocp = None

HERE = Path(__file__).resolve().parent
SKIP_REASON = ("the CAD kernel is not installed: no module 'OCP' (pixi: cadquery-ocp-novtk under "
               "[pypi-dependencies])")

AXES = hs.Placement((0.0, 0.2, 0.0), hs.Axes("+x", "-y", "-z"), "mm")
CHORD = 0.1          # m, the extruded foil
SPAN = 0.4           # m, the extruded foil, from body y = -0.2 to 0.2
NACA = hs.Airfoil.naca4("0012", n=101)  # 101 stations per side: a loop of 201 points

# The tapered, swept, twisted foil: three sections by the station rule, lateral direction +y.
# (leading edge in body axes, chord, twist)
TWISTED = (
    ((0.0, 0.0, 0.0), 0.12, 0.04),
    ((-0.02, 0.15, 0.0), 0.10, 0.0),
    ((-0.05, 0.30, 0.0), 0.07, -0.05),
)
TORUS_CENTRE = (-0.05, 0.0, 0.0)  # body axes, m; the axis of the torus is body z
TORUS_RADII = (0.05, 0.01)        # m

# The V foils (Task 7): both halves DIHEDRAL down, chord V_CHORD, half span V_HALF along y, the
# tips V_SWEEPS[name] m aft and the same twist V_TWISTS[name] on the three sections. "v" is the
# V foil of the brief (no sweep, no twist); "v_swept" and "v_twisted" test the inverse of the
# station rule with a normalised NACA 4412 (its leading edge is the point farthest from the
# trailing edge, as in a cut).
DIHEDRAL = math.radians(20.0)
V_CHORD = 0.12
V_HALF = 0.3
V_SWEEPS = {"v": 0.0, "v_swept": 0.1, "v_twisted": 0.0}
V_TWISTS = {"v": 0.0, "v_swept": 0.03, "v_twisted": 0.03}
V_POINTS = 400       # chordwise intervals of each side of a section wire
NACA_4412 = hs.Airfoil.from_points(
    "NACA 4412", np.vstack([np.array(hs.Airfoil.naca4("4412", n=401).upper)[::-1],
                            np.array(hs.Airfoil.naca4("4412", n=401).lower)[1:]]))
REAR_LE = (-0.5, 0.2, 0.0)  # body axes, m: the leading edge of the extruded foil of the pair
POD_NOSE = (0.1, 0.01, 0.02)  # body axes, m: the centre of the front face of the cone
POD_LENGTH = 0.3              # m, along -x
POD_RADII = (0.01, 0.03)      # m, at the front and at the back
SCALE = 1.01                  # the scaled copy of the pair

# Solids with trimmed analytic faces, in CAD axes (the files are in mm; IDENTITY places them in
# body axes with no turn). SPHERES: two spheres of radius SPHERE_RADIUS, centres SPHERE_GAP
# apart on x, joined: each sphere loses the cap inside the other, and the two faces meet on a
# circle of radius 0.04 m in the plane x = 0.03 m. BODY: a round body along +x (radius
# BODY_RADIUS, length BODY_LENGTH, from x = 0); STRUT: a round strut along +z joined to it, axis
# at (x, y) = STRUT_AXIS, radius STRUT_RADIUS, from z = 0 to STRUT_HEIGHT; HOLE: the round body
# with a round hole along z cut through it, axis at (x, y) = HOLE_AXIS, radius HOLE_RADIUS.
IDENTITY = hs.Placement((0.0, 0.0, 0.0), hs.Axes.BODY, "mm")
SPHERE_RADIUS = 0.05
SPHERE_GAP = 0.06
BODY_RADIUS = 0.03
BODY_LENGTH = 0.3
STRUT_AXIS = (0.15, 0.014)
STRUT_RADIUS = 0.012
STRUT_HEIGHT = 0.15
HOLE_AXIS = (0.15, 0.008)
HOLE_RADIUS = 0.012


def pytest_collection_modifyitems(config, items):
    """Skip each test of this folder when OCP cannot be imported."""
    if ocp is not None:
        return
    skip = pytest.mark.skip(reason=SKIP_REASON)
    for item in items:
        if HERE in Path(str(item.path)).resolve().parents:
            item.add_marker(skip)


def naca_loop():
    """The NACA 0012 loop of 201 points, unit chord, in Selig order (TE, upper, LE, lower, TE)."""
    upper = np.array(NACA.upper)
    lower = np.array(NACA.lower)
    return np.vstack([upper[::-1], lower[1:]])


def section_points(le, chord, twist):
    """The 201 points of a section in body axes by the station rule, with m = +y:
    P = E + ch (x c + y u), c = (-cos tw, 0, sin tw), u = c x m = (-sin tw, 0, -cos tw)."""
    xy = naca_loop()
    c = np.array([-math.cos(twist), 0.0, math.sin(twist)])
    u = np.array([-math.sin(twist), 0.0, -math.cos(twist)])
    return np.asarray(le) + chord * (xy[:, :1] * c + xy[:, 1:] * u)


def to_cad_mm(points_body_m):
    """Body axes, m -> CAD axes of the files, mm (the inverse of AXES)."""
    p = np.asarray(points_body_m, dtype=float) * 1000.0
    return np.column_stack([p[..., 0], 200.0 - p[..., 1], -p[..., 2]])


def v_foil(name):
    """The nominal V foil `name` (a key of V_SWEEPS): three sections from port to starboard."""
    drop = V_HALF * math.tan(DIHEDRAL)
    sweep, twist = V_SWEEPS[name], V_TWISTS[name]
    edges = ((-sweep, -V_HALF, drop), (0.0, 0.0, 0.0), (-sweep, V_HALF, drop))
    return hs.Foil(name, tuple(hs.Section(edge, V_CHORD, NACA_4412, twist) for edge in edges))


def _point(p):
    return ocp.gp.gp_Pnt(*(float(v) for v in p))


def _vertex(p):
    return ocp.BRepBuilderAPI.BRepBuilderAPI_MakeVertex(_point(p)).Vertex()


def _edge(curve, first, last):
    """An edge on `curve` from the vertex `first` to the vertex `last`. Two edges that are given
    the same vertex share it."""
    return ocp.BRepBuilderAPI.BRepBuilderAPI_MakeEdge(curve, first, last).Edge()


def _spline(points):
    """The C2 cubic B-spline through the points (`GeomAPI_Interpolate`, the interpolation of
    the fixtures of stage 1b)."""
    array = ocp.collections.HArray1_gp_Pnt(1, len(points))
    for k, p in enumerate(points, start=1):
        array.SetValue(k, _point(p))
    interpolate = ocp.GeomAPI.GeomAPI_Interpolate(array, False, 1e-9)
    interpolate.Perform()
    assert interpolate.IsDone()
    return interpolate.Curve()


def _bspline(points, degree):
    """The B-spline with the points as control points: uniform knots, the two ends clamped (the
    curve starts at the first point and ends at the last)."""
    poles = ocp.collections.Array1_gp_Pnt(1, len(points))
    for k, p in enumerate(points, start=1):
        poles.SetValue(k, _point(p))
    count = len(points) - degree + 1
    knots = ocp.collections.Array1_double(1, count)
    multiplicities = ocp.collections.Array1_int(1, count)
    for k in range(count):
        knots.SetValue(k + 1, float(k))
        multiplicities.SetValue(k + 1, degree + 1 if k in (0, count - 1) else 1)
    return ocp.Geom.Geom_BSplineCurve(poles, knots, multiplicities, degree)


def _wire(edges):
    make = ocp.BRepBuilderAPI.BRepBuilderAPI_MakeWire()
    for edge in edges:
        make.Add(edge)
    assert make.IsDone()
    return make.Wire()


def _prism(wire):
    """The plane face in `wire` extruded SPAN along CAD +y (mm)."""
    face = ocp.BRepBuilderAPI.BRepBuilderAPI_MakeFace(wire, True).Face()
    vector = ocp.gp.gp_Vec(0.0, SPAN * 1000.0, 0.0)
    return ocp.BRepPrimAPI.BRepPrimAPI_MakePrism(face, vector).Shape()


def _ruled_loft(wires):
    """The ruled loft through the wires, a solid."""
    loft = ocp.BRepOffsetAPI.BRepOffsetAPI_ThruSections(True, True)
    for wire in wires:
        loft.AddWire(wire)
    loft.Build()
    assert loft.IsDone()
    return loft.Shape()


def _foil_wires(foil):
    """One closed wire per section of `foil`: its station curves by the station rule
    (`Shape.surface`), V_POINTS intervals per side, as two B-splines of degree 2 that meet at
    the leading edge and at the trailing edge. The points are the control points.

    A B-spline is in the convex hull of its control points, and it starts and ends at its
    first and last control point. So the leading edge of the airfoil (the point farthest from
    the trailing edge) stays the farthest point of the wire, and the chord and the twist are
    those of the station curve. An interpolating spline moves the farthest point by 2.5e-5 m
    along the nose (chord 0.12). A polyline (degree 1) keeps it too, but the kernel does not
    project a point on its faces, which have a kink at each point (0.35 mm wrong). The knots
    are uniform, so the same parameter is the same `s` on each wire, and the ruled loft joins
    the points of the same `s`, as the station rule does. The wire is within 4e-6 of the chord
    of the station curve."""

    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(V_POINTS + 1) / V_POINTS))
    s[-1] = 1.0
    upper, lower = foil.shape.surface(foil.shape.stations, s)
    wires = []
    for k in range(len(foil.sections)):
        assert np.linalg.norm(upper[k, -1] - lower[k, -1]) < 1e-12  # a closed trailing edge
        on_upper = to_cad_mm(upper[k])
        on_lower = np.vstack([on_upper[:1], to_cad_mm(lower[k][1:-1]), on_upper[-1:]])
        le, te = _vertex(on_upper[0]), _vertex(on_upper[-1])
        wires.append(_wire([_edge(_bspline(on_upper, 2), le, te),
                            _edge(_bspline(on_lower[::-1], 2), te, le)]))
    return wires


def _v_solid(name):
    """The ruled loft through the wires of the nominal V foil `name`."""
    return _ruled_loft(_foil_wires(v_foil(name)))


def _rear_solid():
    """A straight NACA 0012 foil, chord 0.1, extruded 0.4 m from REAR_LE toward -y."""
    return _prism(_section_wire(to_cad_mm(section_points(REAR_LE, CHORD, 0.0))))


def _section_wire(points_cad_mm):
    """A closed wire of two splines through a 201-point section: upper LE -> TE, lower TE -> LE.
    The leading edge and the trailing edge are vertices of the wire."""
    points = points_cad_mm[:-1]  # the last point is the first one
    te, le = _vertex(points[0]), _vertex(points[100])
    upper = _edge(_spline(points[100::-1]), le, te)                          # LE -> upper -> TE
    lower = _edge(_spline(np.vstack([points[:1], points[:100:-1], points[100:101]])), te, le)
    return _wire([upper, lower])


def _extruded_foil(path, upper, lower, base):
    """Write a foil extruded like the NACA 0012 one: unit-chord surfaces `upper` and `lower`
    (each from the leading edge to the trailing edge, (x/c, y/c)), chord CHORD, leading edge at
    body (0, 0.2, 0). `base`: None (the two surfaces end at one point), "line" or "arc" (a half
    circle through the two ends and a point aft of their middle)."""

    def body(xy):
        return to_cad_mm(np.column_stack([-CHORD * xy[:, 0], np.full(len(xy), 0.2),
                                          -CHORD * xy[:, 1]]))

    up = body(upper)
    down = np.vstack([up[:1], body(lower)[1:-1], up[-1:] if base is None else body(lower)[-1:]])
    le, te_upper = _vertex(up[0]), _vertex(up[-1])
    te_lower = te_upper if base is None else _vertex(down[-1])
    edges = [_edge(_spline(up), le, te_upper)]
    if base == "line":
        line = ocp.GC.GC_MakeSegment(_point(up[-1]), _point(down[-1])).Value()
        edges.append(_edge(line, te_upper, te_lower))
    elif base == "arc":
        middle = 0.5 * (np.asarray(upper[-1]) + np.asarray(lower[-1]))
        radius = 0.5 * float(np.linalg.norm(np.asarray(upper[-1]) - np.asarray(lower[-1])))
        aft = body(np.array([middle + (radius, 0.0)]))[0]
        arc = ocp.GC.GC_MakeArcOfCircle(_point(up[-1]), _point(aft), _point(down[-1])).Value()
        edges.append(_edge(arc, te_upper, te_lower))
    edges.append(_edge(_spline(down[::-1]), te_lower, le))
    _write(path, _prism(_wire(edges)))


@contextlib.contextmanager
def _quiet_stdout():
    """The STEP writer of OpenCASCADE prints its statistics to the C stdout: send file
    descriptor 1 to /dev/null, and flush the C buffer before it comes back."""
    sys.stdout.flush()
    saved = os.dup(1)
    with open(os.devnull, "wb") as null:
        os.dup2(null.fileno(), 1)
        try:
            yield
        finally:
            ctypes.CDLL(None).fflush(None)
            os.dup2(saved, 1)
            os.close(saved)


def _boolean(kind, first, second):
    """The boolean operation `kind` of OCP (`BRepAlgoAPI_Fuse` or `BRepAlgoAPI_Cut`)."""
    operation = getattr(ocp.BRepAlgoAPI, kind)(first, second)
    operation.Build()
    assert operation.IsDone()
    return operation.Shape()


def _cylinder(origin_m, direction, radius_m, length_m):
    """A round cylinder (mm) from `origin_m` along `direction`."""
    axis = ocp.gp.gp_Ax2(_point(np.asarray(origin_m) * 1000.0), ocp.gp.gp_Dir(*direction))
    return ocp.BRepPrimAPI.BRepPrimAPI_MakeCylinder(axis, radius_m * 1000.0,
                                                   length_m * 1000.0).Shape()


def _sphere(centre_m, radius_m):
    return ocp.BRepPrimAPI.BRepPrimAPI_MakeSphere(_point(np.asarray(centre_m) * 1000.0),
                                                 radius_m * 1000.0).Shape()


def _write(path, *solids):
    """Write the solids to a STEP file, in this order. The shapes are in millimetres, the unit
    that the STEP writer of OpenCASCADE writes when it is not told another."""
    shape = solids[0]
    if len(solids) > 1:
        shape = ocp.TopoDS.TopoDS_Compound()
        builder = ocp.BRep.BRep_Builder()
        builder.MakeCompound(shape)
        for solid in solids:
            builder.Add(shape, solid)
    writer = ocp.STEPControl.STEPControl_Writer()
    with _quiet_stdout():
        assert writer.Transfer(shape, ocp.STEPControl.STEPControl_AsIs) == (
            ocp.IFSelect.IFSelect_RetDone)
        assert writer.Write(str(path)) == ocp.IFSelect.IFSelect_RetDone


@pytest.fixture(scope="session")
def step_files(tmp_path_factory):
    """The STEP files of the tests (paths): extruded, blunt, rounded, cambered, twisted, torus,
    inch, mixed, no_unit, metre; and for the binding: v, v_swept, v_twisted, pair, pair_swapped,
    pair_scaled, pod; with trimmed analytic faces: spheres, body_strut, body_hole."""
    return _step_files(tmp_path_factory.mktemp("cad"))


def _step_files(folder):
    files = {}

    # A straight extruded foil: NACA 0012, chord 100 mm along -x, extruded 400 mm (body y from
    # 0.2 to -0.2, CAD y from 0 to 400 mm).
    root = section_points((0.0, 0.2, 0.0), CHORD, 0.0)
    files["extruded"] = folder / "extruded.step"
    _write(files["extruded"], _prism(_section_wire(to_cad_mm(root))))

    # The same foil with a blunt trailing edge: the open NACA 0012 (-0.1015), whose base is a
    # straight edge of 0.252 mm between two corners.
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, 101)))
    half = 0.6 * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3
                  - 0.1015 * x**4)
    open_upper, open_lower = np.column_stack([x, half]), np.column_stack([x, -half])
    files["blunt"] = folder / "blunt.step"
    _extruded_foil(files["blunt"], open_upper, open_lower, "line")
    # The same with a rounded base: a half circle through the two corners and a point aft.
    files["rounded"] = folder / "rounded.step"
    _extruded_foil(files["rounded"], open_upper, open_lower, "arc")
    # A thin cambered foil: NACA 4406, closed trailing edge.
    cambered = hs.Airfoil.naca4("4406", n=101)
    files["cambered"] = folder / "cambered.step"
    _extruded_foil(files["cambered"], np.array(cambered.upper), np.array(cambered.lower), None)

    # A tapered, swept, twisted foil: a ruled loft through three sections.
    files["twisted"] = folder / "twisted.step"
    _write(files["twisted"],
           _ruled_loft([_section_wire(to_cad_mm(section_points(*row))) for row in TWISTED]))

    # A torus with its axis along body z: a plane through the axis cuts two loops.
    centre = to_cad_mm(np.array([TORUS_CENTRE]))[0]
    axis = ocp.gp.gp_Ax2(_point(centre), ocp.gp.gp_Dir(0.0, 0.0, 1.0))
    files["torus"] = folder / "torus.step"
    _write(files["torus"], ocp.BRepPrimAPI.BRepPrimAPI_MakeTorus(
        axis, TORUS_RADII[0] * 1000.0, TORUS_RADII[1] * 1000.0).Shape())

    # The extruded foil with its unit declared in inches. The fixtures are written in millimetres,
    # so the unit statements of a copy are replaced by the conversion-based inch of ISO 10303-41.
    text = files["extruded"].read_text()
    millimetre = re.compile(r"\(\s*LENGTH_UNIT\(\)\s*NAMED_UNIT\(\*\)\s*"
                            r"SI_UNIT\(\.MILLI\.,\.METRE\.\)\s*\)")
    assert len(millimetre.findall(text)) == 1, "the writer wrote no millimetre unit statement"
    inch = "( CONVERSION_BASED_UNIT('INCH',#990001) LENGTH_UNIT() NAMED_UNIT(#990002) )"
    extra = ("#990001 = LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#990003);\n"
             "#990002 = DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.);\n"
             "#990003 = ( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n")
    files["inch"] = folder / "extruded_inch.step"
    files["inch"].write_text(millimetre.sub(inch, text).replace("ENDSEC;\nEND-ISO", extra + "ENDSEC;\nEND-ISO"))
    # The unit of one context in inches, of another in millimetres: the file has no one unit.
    # The STEP writer of OpenCASCADE writes one context, so a second context with the
    # millimetre unit (#990003) is added.
    second = ("#990004 = ( GEOMETRIC_REPRESENTATION_CONTEXT(3) "
              "GLOBAL_UNIT_ASSIGNED_CONTEXT((#990003)) REPRESENTATION_CONTEXT('','') );\n")
    assert len(re.findall("GLOBAL_UNIT_ASSIGNED_CONTEXT", text)) == 1
    files["mixed"] = folder / "extruded_mixed.step"
    files["mixed"].write_text(millimetre.sub(inch, text).replace("ENDSEC;\nEND-ISO", extra + second + "ENDSEC;\nEND-ISO"))
    # No length unit: the statements are emptied.
    files["no_unit"] = folder / "extruded_no_unit.step"
    files["no_unit"].write_text(millimetre.sub("( NAMED_UNIT(*) )", text))

    # The V foils of Task 7.
    for name in V_SWEEPS:
        files[name] = folder / f"{name}.step"
        _write(files[name], _v_solid(name))

    # Two solids, the V foil and a straight foil behind it, in the two orders; and the same
    # with the V foil scaled by SCALE about the origin.
    files["pair"] = folder / "pair.step"
    _write(files["pair"], _v_solid("v"), _rear_solid())
    files["pair_swapped"] = folder / "pair_swapped.step"
    _write(files["pair_swapped"], _rear_solid(), _v_solid("v"))
    scale = ocp.gp.gp_Trsf()
    scale.SetScale(ocp.gp.gp_Pnt(0.0, 0.0, 0.0), SCALE)
    scaled = ocp.BRepBuilderAPI.BRepBuilderAPI_Transform(_v_solid("v"), scale, True).Shape()
    files["pair_scaled"] = folder / "pair_scaled.step"
    _write(files["pair_scaled"], scaled, _rear_solid())

    # A cone about body x: radius POD_RADII[0] at POD_NOSE, POD_RADII[1] POD_LENGTH aft.
    nose = to_cad_mm(np.array([POD_NOSE]))[0]
    axis = ocp.gp.gp_Ax2(_point(nose), ocp.gp.gp_Dir(-1.0, 0.0, 0.0))
    files["pod"] = folder / "pod.step"
    _write(files["pod"], ocp.BRepPrimAPI.BRepPrimAPI_MakeCone(
        axis, POD_RADII[0] * 1000.0, POD_RADII[1] * 1000.0, POD_LENGTH * 1000.0).Shape())

    # Solids with trimmed analytic faces (see SPHERES, BODY, STRUT, HOLE above).
    files["spheres"] = folder / "spheres.step"
    _write(files["spheres"], _boolean("BRepAlgoAPI_Fuse", _sphere((0.0, 0.0, 0.0), SPHERE_RADIUS),
                                      _sphere((SPHERE_GAP, 0.0, 0.0), SPHERE_RADIUS)))
    body = _cylinder((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), BODY_RADIUS, BODY_LENGTH)
    files["body_strut"] = folder / "body_strut.step"
    _write(files["body_strut"], _boolean(
        "BRepAlgoAPI_Fuse", body,
        _cylinder((*STRUT_AXIS, 0.0), (0.0, 0.0, 1.0), STRUT_RADIUS, STRUT_HEIGHT)))
    files["body_hole"] = folder / "body_hole.step"
    _write(files["body_hole"], _boolean(
        "BRepAlgoAPI_Cut", _cylinder((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), BODY_RADIUS, BODY_LENGTH),
        _cylinder((*HOLE_AXIS, -2.0 * BODY_RADIUS), (0.0, 0.0, 1.0), HOLE_RADIUS,
                  4.0 * BODY_RADIUS)))

    # The extruded foil with its unit declared in metres: the same numbers, read as metres.
    files["metre"] = folder / "extruded_metre.step"
    files["metre"].write_text(millimetre.sub("( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT($,.METRE.) )",
                                             text))
    return files


# The made wings of the solid kind (stage 3, Task 8). Each is a solid with a NACA 2412 section
# (by formula, `hs.Airfoil.naca4`), no twist, from port (body y -SOLID_HALF) to starboard (+SOLID
# HALF), in the CAD axes of the files above (placement AXES). A section of a foil along +y is
# P = E + c (x (-X) + y (-Z)) (station rule, m = +y, no twist). The STEP writer of OpenCASCADE
# writes no solid name: `_named` writes one in the text of the file.
SOLID_CODE = "2412"
SOLID_HALF = 0.2
# "tapered": the ruled loft of two sections: (leading edge, chord) at port and at starboard. The
# two section wires are interpolating splines through the same unit loop moved and scaled, so the
# ruled loft is that loop at each y: the straight blend of the two (a straight leading edge).
TAPERED = (((0.0, -SOLID_HALF, 0.0), 0.12), ((-0.05, SOLID_HALF, 0.0), 0.06))
# "curved": a smooth loft (not ruled) through CURVED_COUNT sections: leading edge
# x = -CURVED_SWEEP (y / SOLID_HALF)^2, chord 0.12 (1 - 0.5 (y / SOLID_HALF)^2).
CURVED_COUNT = 9
CURVED_SWEEP = 0.12
# "strut": the ruled loft of two NACA 0012 sections along +z (station rule, m = +z: the upper
# side is +y), from body z STRUT_Z[0] (top) to STRUT_Z[1] (foot), 0.3 m aft of the wings.
STRUT_Z = (-0.3, 0.0)
STRUT_SECTIONS = (((-0.3, 0.0, STRUT_Z[0]), 0.10), ((-0.32, 0.0, STRUT_Z[1]), 0.08))
# "kinked": the ruled loft of three sections with a straight leading edge (x = 0, z = 0) and a
# kink of the chord law at KINK_Y: 0.3 of interval 4 of the first set (the end cuts are 0.002 m
# inside the box, so interval 4 is y 0 to 0.0495 m). The chord is shorter at the kink than the
# straight blend of the two neighbour cuts, so the blend is outside the solid at the trailing
# edge: 1.3 x the limit of solid_tolerance 0.01 at the kink (the chords below; the middle of the
# interval sees 0.71 of it).
KINK_Y = 0.3 * 0.0495
KINKED = (((0.0, -SOLID_HALF, 0.0), 0.10), ((0.0, KINK_Y, 0.0), 0.0876),
          ((0.0, SOLID_HALF, 0.0), 0.10))
# "kinked_long": KINKED with the chord LONGER at the kink than the blend of the two neighbour cuts
# (the review of fix round 1, I3): the solid is outside the blend at the trailing edge, where the
# one-sided distance from the blend to the solid sees only the local half thickness.
KINKED_LONG = (((0.0, -SOLID_HALF, 0.0), 0.10), ((0.0, KINK_Y, 0.0), 0.1124),
               ((0.0, SOLID_HALF, 0.0), 0.10))
# "notched": chord 0.1, straight leading edge, with a notch of the trailing edge NOTCH_DEPTH deep
# and 2 x NOTCH_HALF wide at NOTCH_Y: 1/8 of interval 4 of the first set, between the places of
# the rule (1/4, 1/2, 3/4 of the interval) and at the places of the gate (steps of 2 mm). The rule
# does not see it; the gate does (M11 of the re-review: the real path of a failed gate).
NOTCH_Y = 0.0495 / 8
NOTCH_HALF = 0.003
NOTCH_DEPTH = 0.004
NOTCHED = (((0.0, -SOLID_HALF, 0.0), 0.10), ((0.0, NOTCH_Y - NOTCH_HALF, 0.0), 0.10),
           ((0.0, NOTCH_Y, 0.0), 0.10 - NOTCH_DEPTH), ((0.0, NOTCH_Y + NOTCH_HALF, 0.0), 0.10),
           ((0.0, SOLID_HALF, 0.0), 0.10))
# "drooped": NACA 4412 (NACA_4412), chord 0.1, no sweep, no twist; flat from body y -DROOP_Y to
# DROOP_Y, each tip panel bent down (toward +z) by DROOP_DEG out to y = +-SOLID_HALF. The ruled loft
# through the station curves of the four sections by the station rule (`_foil_wires`: the kink
# sections in the mitre plane): with no sweep each panel is the prism of the NACA 4412 section
# normal to its own lateral direction (`hydrosandbox.definition.typed_shape`). A cut normal to body
# y in a tip panel is that section with its thickness over cos(DROOP_DEG).
DROOP_DEG = 30.0
DROOP_Y = 0.08


def drooped_foil():
    """The typed foil of the "drooped" wing: four sections from port to starboard."""
    drop = (SOLID_HALF - DROOP_Y) * math.tan(math.radians(DROOP_DEG))
    edges = ((0.0, -SOLID_HALF, drop), (0.0, -DROOP_Y, 0.0), (0.0, DROOP_Y, 0.0),
             (0.0, SOLID_HALF, drop))
    return hs.Foil("drooped", tuple(hs.Section(edge, 0.1, NACA_4412) for edge in edges))


def solid_loop(code):
    """The unit loop of a NACA 4-digit section by formula, Selig order, 201 points with the
    trailing edge two times (the loop of `naca_loop`)."""
    airfoil = hs.Airfoil.naca4(code, n=101)
    return np.vstack([np.array(airfoil.upper)[::-1], np.array(airfoil.lower)[1:]])


def solid_section(le, chord, code=SOLID_CODE, lateral="+y"):
    """The 201 body points of a section with no twist: P = E + c (x (-X) + y u), u = -Z for a
    foil along +y, +Y for a strut along +z."""
    xy = solid_loop(code)
    up = np.array([0.0, 0.0, -1.0]) if lateral == "+y" else np.array([0.0, 1.0, 0.0])
    return np.asarray(le) + chord * (xy[:, :1] * np.array([-1.0, 0.0, 0.0]) + xy[:, 1:] * up)


def curved_rows():
    """(leading edge, chord) of the sections of the "curved" wing."""
    rows = []
    for y in np.linspace(-SOLID_HALF, SOLID_HALF, CURVED_COUNT):
        f = (y / SOLID_HALF) ** 2
        rows.append(((-CURVED_SWEEP * f, float(y), 0.0), 0.12 * (1.0 - 0.5 * f)))
    return rows


def _smooth_loft(wires):
    """The smooth (not ruled) loft through the wires, a solid."""
    loft = ocp.BRepOffsetAPI.BRepOffsetAPI_ThruSections(True, False)
    for wire in wires:
        loft.AddWire(wire)
    loft.Build()
    assert loft.IsDone()
    return loft.Shape()


def _named(path, *names):
    """Write the names of the solids of the STEP file, in the order of the text."""
    text = path.read_text()
    blank = "MANIFOLD_SOLID_BREP('',"
    assert text.count(blank) == len(names), text.count(blank)
    for name in names:
        text = text.replace(blank, f"MANIFOLD_SOLID_BREP('{name}',", 1)
    path.write_text(text)


@pytest.fixture(scope="session")
def solid_files(tmp_path_factory):
    """The STEP files of the solid kind (paths): "tapered" (solid "tapered wing"), "curved"
    (solid "curved wing"), "kinked" and "kinked_long" (solid "kinked wing"), "notched" (solid
    "notched wing"), "drooped" (solid "drooped wing"),
    "strut" (solid "strut"), "pair"
    (solids "tapered wing" and "strut"), "twice" (two solids named "wing")."""
    folder = tmp_path_factory.mktemp("solid")
    files = {}

    def wire(le, chord, code=SOLID_CODE, lateral="+y"):
        return _section_wire(to_cad_mm(solid_section(le, chord, code, lateral)))

    tapered = _ruled_loft([wire(*row) for row in TAPERED])
    curved = _smooth_loft([wire(*row) for row in curved_rows()])
    strut = _ruled_loft([wire(le, chord, "0012", "+z") for le, chord in STRUT_SECTIONS])
    kinked = _ruled_loft([wire(*row) for row in KINKED])
    kinked_long = _ruled_loft([wire(*row) for row in KINKED_LONG])
    notched = _ruled_loft([wire(*row) for row in NOTCHED])
    drooped = _ruled_loft(_foil_wires(drooped_foil()))
    for name, solids, names in (("tapered", (tapered,), ("tapered wing",)),
                                ("curved", (curved,), ("curved wing",)),
                                ("kinked", (kinked,), ("kinked wing",)),
                                ("kinked_long", (kinked_long,), ("kinked wing",)),
                                ("notched", (notched,), ("notched wing",)),
                                ("drooped", (drooped,), ("drooped wing",)),
                                ("strut", (strut,), ("strut",)),
                                ("pair", (tapered, strut), ("tapered wing", "strut")),
                                ("twice", (tapered, strut), ("wing", "wing"))):
        files[name] = folder / f"{name}.step"
        _write(files[name], *solids)
        _named(files[name], *names)
    return files
