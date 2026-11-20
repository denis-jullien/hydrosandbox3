# tests/cad/conftest.py
# STEP files made by the kernel, so that the tests know the exact answer. Each file is written in
# millimetres in CAD axes; AXES maps them to body axes (x forward, y starboard, z down).
#
# CAD axes of the files: x forward, y port, z up. So the map turns by pi about x, and the origin
# (0, 200, 0) mm puts the middle of the 400 mm extrusion at body y = 0.
import contextlib
import ctypes
import importlib
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.cad import AxesMap

try:
    gmsh: Any = importlib.import_module("gmsh")
except ImportError:  # the tests of this folder skip; see pytest_collection_modifyitems
    gmsh = None

HERE = Path(__file__).resolve().parent
SKIP_REASON = "the CAD kernel is not installed: no module 'gmsh' (pixi: python-gmsh)"

AXES = AxesMap(forward="+x", starboard="-y", down="-z", origin=(0.0, 200.0, 0.0))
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


def pytest_collection_modifyitems(config, items):
    """Skip each test of this folder when gmsh cannot be imported."""
    if gmsh is not None:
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


def _start():
    gmsh.initialize(readConfigFiles=False, interruptible=False)
    gmsh.option.setNumber("General.Terminal", 0)


def _section_wire(points_cad_mm):
    """A closed wire of two splines through a 201-point section: upper LE -> TE, lower TE -> LE.
    The leading edge and the trailing edge are vertices of the wire."""
    occ = gmsh.model.occ
    tags = [occ.addPoint(*(float(v) for v in p)) for p in points_cad_mm[:-1]]  # the last point is the first one
    te, le = tags[0], tags[100]
    upper = occ.addSpline(tags[100::-1])           # LE -> upper -> TE
    lower = occ.addSpline([te, *tags[:100:-1], le])  # TE -> lower -> LE
    return occ.addWire([upper, lower])


def _extruded_foil(path, upper, lower, base):
    """Write a foil extruded like the NACA 0012 one: unit-chord surfaces `upper` and `lower`
    (each from the leading edge to the trailing edge, (x/c, y/c)), chord CHORD, leading edge at
    body (0, 0.2, 0). `base`: None (the two surfaces end at one point), "line" or "arc" (a half
    circle through the two ends and a point aft of their middle)."""
    _start()
    occ = gmsh.model.occ

    def body(xy):
        return to_cad_mm(np.column_stack([-CHORD * xy[:, 0], np.full(len(xy), 0.2),
                                          -CHORD * xy[:, 1]]))

    up = [occ.addPoint(*(float(v) for v in p)) for p in body(upper)]
    last = up[-1] if base is None else None
    down = [up[0]] + [occ.addPoint(*(float(v) for v in p)) for p in body(lower)[1:-1]]
    down.append(last if last is not None else occ.addPoint(*(float(v) for v in body(lower)[-1])))
    curves = [occ.addSpline(up)]
    if base == "line":
        curves.append(occ.addLine(up[-1], down[-1]))
    elif base == "arc":
        middle = 0.5 * (np.asarray(upper[-1]) + np.asarray(lower[-1]))
        radius = 0.5 * float(np.linalg.norm(np.asarray(upper[-1]) - np.asarray(lower[-1])))
        aft = occ.addPoint(*(float(v) for v in body(np.array([middle + (radius, 0.0)]))[0]))
        curves.append(occ.addCircleArc(up[-1], aft, down[-1], center=False))
    curves.append(occ.addSpline(down[::-1]))
    surface = occ.addPlaneSurface([occ.addCurveLoop(curves)])
    occ.extrude([(2, surface)], 0.0, SPAN * 1000.0, 0.0)
    _write(path)


@contextlib.contextmanager
def _quiet_stdout():
    """The STEP writer of OpenCASCADE prints its statistics to the C stdout, whatever the gmsh
    options: send file descriptor 1 to /dev/null, and flush the C buffer before it comes back."""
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


def _write(path):
    gmsh.model.occ.synchronize()
    with _quiet_stdout():
        gmsh.write(str(path))
    gmsh.finalize()


@pytest.fixture(scope="session")
def step_files(tmp_path_factory):
    """The STEP files of the tests (paths): extruded, blunt, rounded, cambered, twisted, torus,
    inch, mixed, no_unit."""
    try:
        return _step_files(tmp_path_factory.mktemp("cad"))
    finally:
        if gmsh.isInitialized():  # an error while writing: close gmsh for the next tests
            gmsh.finalize()


def _step_files(folder):
    files = {}

    # A straight extruded foil: NACA 0012, chord 100 mm along -x, extruded 400 mm (body y from
    # 0.2 to -0.2, CAD y from 0 to 400 mm).
    _start()
    root = section_points((0.0, 0.2, 0.0), CHORD, 0.0)
    wire = _section_wire(to_cad_mm(root))
    surface = gmsh.model.occ.addPlaneSurface([wire])
    gmsh.model.occ.extrude([(2, surface)], 0.0, SPAN * 1000.0, 0.0)
    files["extruded"] = folder / "extruded.step"
    _write(files["extruded"])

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
    _start()
    wires = [_section_wire(to_cad_mm(section_points(*row))) for row in TWISTED]
    gmsh.model.occ.addThruSections(wires, makeSolid=True, makeRuled=True)
    files["twisted"] = folder / "twisted.step"
    _write(files["twisted"])

    # A torus with its axis along body z: a plane through the axis cuts two loops.
    _start()
    centre = to_cad_mm(np.array([TORUS_CENTRE]))[0]
    gmsh.model.occ.addTorus(*(float(v) for v in centre), TORUS_RADII[0] * 1000.0,
                            TORUS_RADII[1] * 1000.0)
    files["torus"] = folder / "torus.step"
    _write(files["torus"])

    # The extruded foil with its unit declared in inches. The kernel writes millimetres only, so
    # the unit statements of a copy are replaced by the conversion-based inch of ISO 10303-41.
    text = files["extruded"].read_text()
    millimetre = re.compile(r"\(\s*LENGTH_UNIT\(\)\s*NAMED_UNIT\(\*\)\s*"
                            r"SI_UNIT\(\.MILLI\.,\.METRE\.\)\s*\)")
    assert len(millimetre.findall(text)) >= 1, "the kernel wrote no millimetre unit statement"
    inch = "( CONVERSION_BASED_UNIT('INCH',#990001) LENGTH_UNIT() NAMED_UNIT(#990002) )"
    extra = ("#990001 = LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#990003);\n"
             "#990002 = DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.);\n"
             "#990003 = ( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n")
    files["inch"] = folder / "extruded_inch.step"
    files["inch"].write_text(millimetre.sub(inch, text).replace("ENDSEC;\nEND-ISO", extra + "ENDSEC;\nEND-ISO"))
    # The unit of one context in inches, the others in millimetres: the file has no one unit.
    files["mixed"] = folder / "extruded_mixed.step"
    files["mixed"].write_text(millimetre.sub(inch, text, count=1).replace("ENDSEC;\nEND-ISO", extra + "ENDSEC;\nEND-ISO"))
    # No length unit: the statements are emptied.
    files["no_unit"] = folder / "extruded_no_unit.step"
    files["no_unit"].write_text(millimetre.sub("( NAMED_UNIT(*) )", text))
    return files
