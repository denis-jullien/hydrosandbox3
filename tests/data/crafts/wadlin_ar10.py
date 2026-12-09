"""The rectangular hydrofoil of aspect ratio 10 of `wadlin1955` (NACA Report 1232): the test craft
of check C10 of the lift-corrections design (6.4). `scripts/validate_lift.py` (part `c10`) loads
it with `hs.load`. It is not a boat: it is for captive cases only.

Axes of this file: the body axes. x forward, y to starboard, z down, metres.

The numbers and their source (`wadlin1955`, DESCRIPTION OF MODELS, and Table I; the data file
`tests/validation/data/wadlin1955_ar10.json` keeps the same values):
- The chord is 8 inches (0.2032 m) and the aspect ratio is 10: the span is 80 inches (2.032 m).
  Rectangular, no twist.
- The section is NACA 64A412 (the 64A-412 section with no trailing-edge cusp), with the ordinates
  of Table I (inches). The leading-edge point (0, 0) is added: it is the origin of the stations
  (the table gives the leading-edge radius 0.083 in, not the point). The trailing edge is open,
  0.004 in, as the table gives it.
- The strut of the model is not in the craft (spec 6.4): the report takes the strut tares out of
  its data.
- The foil is 3.84 chords (0.78029 m) below the origin, the depth of the points of C10. With
  `free_surface` not "none" the depth has an effect: the depth is that of the pose of each case.
  Part `c10` gives the incidence with the pitch and sets the height so that the quarter-chord
  point is 3.84 chords deep at each pitch (`height = DEPTH_M cos(pitch) - 3.84 c`). Check M1
  (`scripts/validate_free_surface.py`) puts it at 0.84 chords the same way.
- The body is not of the model: a captive case does not read it. Its numbers are plain values.
"""

import hydrosandbox as hs

INCH = 0.0254
CHORD_M = 8.0 * INCH
SPAN_M = 10.0 * CHORD_M
DEPTH_M = 3.84 * CHORD_M          # the quarter-chord point, wadlin1955 (APPARATUS AND PROCEDURE)

# wadlin1955 Table I, hydrofoil NACA 64A412, inches (read from the image of report page 22).
UPPER_IN = (
    (0.026, 0.084), (0.044, 0.104), (0.082, 0.135), (0.179, 0.194), (0.376, 0.279),
    (0.575, 0.346), (0.775, 0.401), (1.176, 0.490), (1.578, 0.559), (1.981, 0.611),
    (2.384, 0.648), (2.788, 0.673), (3.191, 0.684), (3.595, 0.679), (3.999, 0.661),
    (4.402, 0.632), (4.805, 0.592), (5.208, 0.544), (5.610, 0.487), (6.012, 0.422),
    (6.414, 0.349), (6.814, 0.265), (7.210, 0.179), (7.605, 0.090), (8.000, 0.002),
)
LOWER_IN = (
    (0.054, -0.067), (0.076, -0.079), (0.118, -0.096), (0.221, -0.126), (0.424, -0.164),
    (0.625, -0.190), (0.825, -0.211), (1.224, -0.241), (1.622, -0.261), (2.019, -0.274),
    (2.416, -0.281), (2.812, -0.281), (3.209, -0.275), (3.605, -0.259), (4.001, -0.236),
    (4.398, -0.207), (4.795, -0.176), (5.192, -0.142), (5.590, -0.108), (5.988, -0.076),
    (6.386, -0.050), (6.786, -0.034), (7.190, -0.022), (7.595, -0.012), (8.000, -0.002),
)

CHORDWISE = 6
"""Rings along the chord. No source: a first setting; the record gives the lattice slope with
other counts (C10 `mesh`). Cost if wrong: an error of the lattice slope of the size of that
difference."""
LEAST_STRIPS = 40
"""Strips along the span. No source: about 2.5 times the default 16 of `walree1999` §3.2 for a
foil of aspect ratio 10; the record gives the lattice slope with 80 strips."""


def airfoil() -> hs.Airfoil:
    """NACA 64A412 of Table I as a Selig loop: the upper surface from the trailing edge to the
    leading edge (0, 0), then the lower surface to the trailing edge."""
    loop = [*reversed(UPPER_IN), (0.0, 0.0), *LOWER_IN]
    return hs.Airfoil.from_points("NACA 64A412 (wadlin1955 Table I)", loop)


def craft(p: hs.Params) -> hs.Craft:
    """The foil: two sections, leading edge 0.25 chord ahead of the quarter-chord point."""
    del p
    section = airfoil()
    x_le = 0.25 * CHORD_M
    foil = hs.Foil("hydrofoil", sections=(
        hs.Section((x_le, -0.5 * SPAN_M, DEPTH_M), CHORD_M, section),
        hs.Section((x_le, 0.5 * SPAN_M, DEPTH_M), CHORD_M, section)))
    return hs.Craft("wadlin_ar10", axes=hs.Axes.BODY, parts=[foil],
                    body=hs.Body(10.0, cg_m=(0.0, 0.0, DEPTH_M), gyradius_m=(0.5, 0.1, 0.5)))


def solve(p: hs.Params) -> hs.Solve:
    """The solve at 20 fps (6.096 m/s, a speed of Fig. 7(b)) with the water of tank no. 1 at
    44 F (wadlin1955: rho 1.966 slugs/cu ft, nu 1.73e-5 ft2/s). The time step gives one ring
    chord of travel in one step at the reference speed; part `c10` sets the reference speed and
    the time step again for each speed, so the mesh is the same at each speed. `tables="kept"`:
    the section table of the store."""
    del p
    speed = 20.0 * 0.3048
    return hs.Solve(
        dt_s=CHORD_M / (CHORDWISE * speed), reference_speed_ms=speed,
        speed_range_ms=(0.95 * speed, 1.05 * speed),
        parts={"hydrofoil": hs.PartMesh(CHORDWISE, least_strips=LEAST_STRIPS)},
        density_kgm3=1.966 * 515.378818, viscosity_m2s=1.73e-5 * 0.3048 ** 2,
        tables="kept")
