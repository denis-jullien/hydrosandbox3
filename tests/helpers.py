# tests/helpers.py  (shared by later tests; `tests` is on the pytest path)

import numpy as np

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import solve_steady, straight_wake
from hydrosandbox.solver.reference.loads import loads, segment_middles
from hydrosandbox.solver.reference.march import MarchInput
from hydrosandbox.solver.reference.wake import StepWake

AF = hs.Airfoil.naca4("0012")
SEC = (hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF))
BODY_PART = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                    inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
FLAP_LIMITS_RAD = (-0.35, 0.35)
FLAP_TAU_S = 0.05


def flap(name="flap", hinge=0.75, eta=(0.0, 1.0)):
    """A flap with the travel of the test flap (+-0.35 rad)."""
    return hs.Flap(name, hinge, limits_rad=FLAP_LIMITS_RAD, eta=eta)


FLAP = flap()
"""The flap of `small`: full span, hinge 0.75, travel +-0.35 rad."""


def actuated(*things, tau=FLAP_TAU_S):
    """A first-order actuator (time constant 0.05 s) for each thing, named as the thing."""
    return [hs.FirstOrder(thing.name, thing, tau) for thing in things]


def small(foil=None):
    """The foil `foil` (None: a foil with the flap `FLAP`) on the body, with an actuator for each
    flap."""
    foil = foil or hs.Foil("foil", sections=SEC, flaps=(FLAP,))
    return hs.Craft("small", [foil], body=BODY_PART, actuators=actuated(*foil.flaps))


def read_vtp(path):
    """A VTK XML PolyData file (ASCII) as plain arrays: `points`, `polys` (lists of indices),
    `verts`, `cells` and `point` (data arrays by name), `types` (by name) and the `piece`
    attributes."""
    import xml.etree.ElementTree as ET

    import numpy as np

    def find(element, path):
        found = element.find(path)
        assert found is not None, f"{path} is not in the file"
        return found

    piece = find(ET.parse(path).getroot(), "PolyData/Piece")

    def values(element):
        kind = np.int64 if element.get("type") == "Int64" else np.float64
        flat = np.array((element.text or "").split(), dtype=kind)
        size = int(element.get("NumberOfComponents", "1"))
        return flat.reshape(-1, size) if size > 1 else flat

    def cells(tag):
        if piece.find(tag) is None:
            return []
        block = {a.get("Name"): values(a) for a in find(piece, tag)}
        starts = np.concatenate(([0], block["offsets"][:-1]))
        return [block["connectivity"][s:e].tolist() for s, e in zip(starts, block["offsets"])]

    return {
        "piece": dict(piece.attrib),
        "points": values(find(piece, "Points/DataArray")),
        "polys": cells("Polys"),
        "verts": cells("Verts"),
        "cells": {a.get("Name"): values(a) for a in find(piece, "CellData")},
        "point": {a.get("Name"): values(a) for a in find(piece, "PointData")},
        "types": {a.get("Name"): a.get("type") for a in piece.iter("DataArray")},
    }


# Added in the fix wave: a second fixture, a craft as a user writes it (review recommendation).
# A tapered, swept and twisted main foil (NACA 4412) with two flaps on part of the span, a raked
# mast that stands on the root of the foil, a pod and a point mass on a turned mount, and an aft
# elevator and rudder on a revolute pitch joint. One airfoil per part and no dihedral. Its gates
# pass at dt 0.005 s, 6 m/s, 4 to 10 m/s.

USER_PLAN = {"dt_s": 0.005, "reference_speed_ms": 6.0, "speed_range_ms": (4.0, 10.0)}


def user_boat():
    naca4412 = hs.Airfoil.naca4("4412")
    naca0012 = hs.Airfoil.naca4("0012")
    body = hs.Body(mass_kg=85.0, cg_m=(-0.2, 0.0, -0.1),
                   inertia_cg_kgm2=((12.0, 0.0, 0.5), (0.0, 30.0, 0.0), (0.5, 0.0, 32.0)))
    flap_port = hs.Flap("flap_port", 0.7, limits_rad=(-0.3, 0.3), eta=(0.1, 0.4))
    flap_stbd = hs.Flap("flap_stbd", 0.7, limits_rad=(-0.3, 0.3), eta=(0.6, 0.9))
    fuselage = hs.Mount("fuselage", (0.0, 0.0, 0.6),
                        ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))
    pitch = hs.Joint("pitch", (-0.9, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.2, 0.2))

    main_foil = hs.Foil(
        "main_foil",
        sections=(
            hs.Section((-0.10, -0.45, 0.6), 0.08, naca4412, twist_rad=-0.02),
            hs.Section((0.0, 0.0, 0.6), 0.16, naca4412, twist_rad=0.02),
            hs.Section((-0.10, 0.45, 0.6), 0.08, naca4412, twist_rad=-0.02),
        ),
        flaps=(flap_port, flap_stbd),
    )
    # The mast is raked 4 cm forward at the top. Its foot ends about 3 mm above the highest
    # point of the twisted camber line of the foil root under it (z = 0.5948 at x/c 0.3 to 0.4).
    # The foot of the mast and of the rudder is the last end, declared on its foil.
    mast = hs.Strut("mast", sections=(hs.Section((0.03, 0.0, 0.0), 0.10, naca0012),
                                      hs.Section((-0.01, 0.0, 0.592), 0.10, naca0012)),
                    ends_on={"last": main_foil})
    elevator = hs.Foil("elevator", sections=(
        hs.Section((-0.9, -0.2, 0.6), 0.07, naca0012),
        hs.Section((-0.9, 0.0, 0.6), 0.07, naca0012),
        hs.Section((-0.9, 0.2, 0.6), 0.07, naca0012),
    ), on=pitch)
    rudder = hs.Strut("rudder", sections=(hs.Section((-0.9, 0.0, 0.0), 0.07, naca0012),
                                          hs.Section((-0.9, 0.0, 0.6), 0.07, naca0012)), on=pitch,
                      ends_on={"last": elevator})
    nacelle = hs.Pod("nacelle", nose_m=(0.12, 0.0, 0.62),
                     stations=((0.0, 0.0), (0.04, 0.025), (0.25, 0.025), (0.32, 0.0)), on=fuselage)
    battery = hs.PointMass("battery", mass_kg=4.0, position_m=(0.0, 0.0, 0.62), on=fuselage)
    parts = [main_foil, mast, elevator, rudder, nacelle, battery]
    actuators = [hs.FirstOrder("flap_port", flap_port, 0.04),
                 hs.FirstOrder("flap_stbd", flap_stbd, 0.04),
                 hs.FirstOrder("pitch", pitch, 0.06)]
    return hs.Craft("user", parts, body=body, actuators=actuators)


# Stage 2a: a flat rectangular foil for the solver tests, made through the public path.


def plate(aspect_ratio, chord_m, chordwise, spanwise, speed_ms=6.0, offset_x_m=0.0):
    """A flat rectangular foil (NACA 0012: no camber) in the plane z = 0, quarter-chord line on
    the body y axis moved by `offset_x_m` along x, sections at the two tips: `(geometry,
    layout)` at zero angles.

    Exactly `chordwise` by `spanwise` uniform rings (no tip cosine): `max_ring_aspect` is the
    span of one strip over the ring chord, plus 1e-9 for round-off, and `least_strips` is 1. `hs.mesh_unchecked`: the
    ring aspect gate cannot pass for the 2-D stand-in. `dt_s = chord / (chordwise * speed)`
    (walree1999 §5.2). `hs.Solve` refuses a speed range with equal ends: the range is
    `speed * (1 -+ 1e-6)`.
    """
    half_m = 0.5 * aspect_ratio * chord_m
    le_x_m = 0.25 * chord_m + offset_x_m
    foil = hs.Foil("plate", sections=(hs.Section((le_x_m, -half_m, 0.0), chord_m, AF),
                                      hs.Section((le_x_m, half_m, 0.0), chord_m, AF)))
    craft = hs.Craft("plate", [foil], body=BODY_PART)
    aspect = 2.0 * half_m / spanwise / (chord_m / chordwise) * (1.0 + 1e-9)
    part_mesh = hs.PartMesh(chordwise=chordwise, max_ring_aspect=aspect, tip_inset=0.0, least_strips=1)
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=chord_m / (chordwise * speed_ms), reference_speed_ms=speed_ms,
                     speed_range_ms=(speed_ms * (1.0 - 1e-6), speed_ms * (1.0 + 1e-6)),
                     parts={"plate": part_mesh}, free_surface="none")
    mesh = hs.mesh_unchecked(craft, solve)
    assert mesh.of(foil).collocation.shape[:2] == (spanwise, chordwise)
    lay = layout(craft, mesh)
    return lay.geometry(), lay


def steady_plate(aspect_ratio, chord_m, chordwise, spanwise, speed_ms, alpha_rad,
                 offset_x_m=0.0, wake_length_m=1e4):
    """The plate of `plate` in the steady onset flow of speed `speed_ms` at incidence
    `alpha_rad` (the fluid comes from ahead and from below: positive lift toward -z), with a
    straight wake along the onset flow: `(layout, geometry, gamma, wake, onset_at)`, `wake` a
    `StepWake` with no core. `onset_at(points) -> (P, 3)` is the uniform onset velocity."""
    geo, lay = plate(aspect_ratio, chord_m, chordwise, spanwise, speed_ms, offset_x_m)
    onset = -speed_ms * np.array([np.cos(alpha_rad), 0.0, np.sin(alpha_rad)])

    def onset_at(points):
        return np.tile(onset, (len(points), 1))

    wake = StepWake(straight_wake(geo.corners[lay.te_ring][:, [3, 2]], onset / speed_ms,
                                  wake_length_m))
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake)
    return lay, geo, gamma, wake, onset_at


def wrench_of_plate(offset_x_m):
    """The total wrench (6,) of the finite plate (aspect ratio 6, chord 0.1 m, 4 x 12 rings,
    6 m/s, 4 degrees) with its quarter-chord line at x = `offset_x_m`."""
    lay, geo, gamma, wake, onset_at = steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0),
                                                   offset_x_m=offset_x_m)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], 1025.0)
    return out.total_wrench


# Stage 2a, Task 4: inputs of the time march.


def wing_layout(aspect_ratio, chord_m, chordwise, spanwise):
    """The layout of the flat foil of `plate` (6 m/s solve)."""
    return plate(aspect_ratio, chord_m, chordwise, spanwise)[1]


def straight(steps, speed, alpha):
    """A `MarchInput` of `steps` steps at constant `nu = (speed cos(alpha), 0, speed sin(alpha),
    0, 0, 0)`, no angle and no gust: the onset flow comes from ahead and from below."""
    nu = np.tile([speed * np.cos(alpha), 0.0, speed * np.sin(alpha), 0.0, 0.0, 0.0], (steps, 1))
    return MarchInput(nu, ({},) * steps, None)


def steps_for(chords):
    """The step count for `chords` chords of travel with 4 rings at dt = c / (4 U)."""
    return 4 * chords


def steady_wrench(lay, speed, alpha, wake_length_m=1e4):
    """The total wrench (6,) of the steady solve of `lay` at zero angles in the onset flow of
    `straight` (straight wake along the onset flow), density 1025 kg/m^3."""
    geo = lay.geometry()
    onset = -speed * np.array([np.cos(alpha), 0.0, np.sin(alpha)])

    def onset_at(points):
        return np.tile(onset, (len(points), 1))

    wake = StepWake(straight_wake(geo.corners[lay.te_ring][:, [3, 2]], onset / speed,
                                  wake_length_m))
    gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)), wake,
                gamma[lay.te_ring], 1025.0)
    return out.total_wrench


def reference():
    """`hs.reference_boat()` and its mesh (`hs.mesh`, solve dt 5 ms, 6 m/s, range 4 to 10)."""
    craft = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    return craft, hs.mesh(craft, solve)


def tee(gap_m, *, foil_chord_m=0.1, strut_chord_m=0.1, strut_x_m=0.0, middle_section=True,
        foil_airfoil="0012", strut_end_z_m=None, strut_y_m=0.0, foil_strips=None,
        strut_strips=None, chordwise=4, joined=True):
    """A T-foil (with the defaults the flat T of design 19.17, measure 2): `(craft, mesh)`.
    Foil "foil": span 0.8 m at z = 0.45 m, chord `foil_chord_m`, leading edges at x = 0, NACA
    `foil_airfoil`, sections at y = -0.4, 0 and 0.4 m (with `middle_section` False, the two end
    sections only). Strut "strut": NACA 0012, chord `strut_chord_m`, leading edges at x =
    `strut_x_m`, at y = `strut_y_m`, from z = 0 to z = `strut_end_z_m` (None: 0.45 m -
    `gap_m`). With `joined` the foot of the strut (its last end) is declared on the foil
    (`ends_on`, design 6.3); with `joined` False it is not declared (a free tip). The solve dt 5
    ms, 6 m/s, range 4 to 10 m/s, the counts of the rule with
    `chordwise` on the two parts and `least_strips` `foil_strips` and `strut_strips` (None:
    the rule); `hs.mesh_unchecked`. The record script makes the same T
    (`scripts/validate_stage2a.py::tee`)."""
    y = (-0.4, 0.0, 0.4) if middle_section else (-0.4, 0.4)
    foil_af = hs.Airfoil.naca4(foil_airfoil)
    end_z_m = 0.45 - gap_m if strut_end_z_m is None else strut_end_z_m
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), foil_chord_m, foil_af)
                                          for y_m in y))
    strut = hs.Strut("strut", sections=(
        hs.Section((strut_x_m, strut_y_m, 0.0), strut_chord_m, AF),
        hs.Section((strut_x_m, strut_y_m, end_z_m), strut_chord_m, AF)),
        ends_on={"last": foil} if joined else None)
    craft = hs.Craft("tee", [foil, strut], body=BODY_PART)
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    for part, strips in ((foil, foil_strips), (strut, strut_strips)):
        solve = solve.with_part(part.name, chordwise=chordwise)
        if strips is not None:
            solve = solve.with_part(part.name, least_strips=strips)
    return craft, hs.mesh_unchecked(craft, solve)


def small_reference_boat():
    """The reference boat with its four lifting parts (front foil, front strut, elevator,
    rudder) and `least_strips` 4 on the front foil and on the elevator: 8 + 8 + 4 + 8 strips,
    92 rings (design 19.17, rules A and B), and its layout. The elevator is in the wake of the
    front foil."""
    craft = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    solve = solve.with_part("front_foil", least_strips=4)
    solve = solve.with_part("elevator", least_strips=4)
    return craft, layout(craft, hs.mesh(craft, solve))


# Design 19.19, measure 1: a wing between two tip plates.


def _wing_foil(ends_on=None):
    """The wing of design 19.19, measure 1: span 0.6 m at z = 0.45 m, chord 0.1 m, leading
    edges at x = 0, NACA 0012, sections at y = -0.3 and 0.3 m, with `ends_on`."""
    return hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.3, 0.3)), ends_on=ends_on)


def _unchecked(craft, strips):
    """`hs.mesh_unchecked` of `craft` with the solve dt 5 ms, 6 m/s, range 4 to 10 m/s, the
    counts of the rule with `chordwise` 4 and `least_strips` of `strips` (by part) on each
    part."""
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    for part, count in strips.items():
        solve = solve.with_part(part.name, chordwise=4, least_strips=count)
    return hs.mesh_unchecked(craft, solve)


def lone_wing(wing_strips):
    """The wing of `tip_plates` with no plates: `(craft, mesh)`, `least_strips` `wing_strips`
    and `chordwise` 4."""
    wing = _wing_foil()
    craft = hs.Craft("wing", [wing], body=BODY_PART)
    return craft, _unchecked(craft, {wing: wing_strips})


def tip_plates(wing_strips, plate_strips, plate_chords_m=(0.1, 0.1)):
    """The wing of design 19.19, measure 1, between two tip plates: `(craft, mesh)`. Wing
    "wing" as `lone_wing`; plates "plate_port" and "plate_stbd": struts of chord
    `plate_chords_m` (port, starboard), NACA 0012, leading edges at x = 0, at y = -0.3 and
    0.3 m, sections at z = 0.35, 0.45 and 0.55 m (0.2 m high, the wing at the middle).
    `least_strips` `wing_strips` on the wing and `plate_strips` on each plate, `chordwise` 4. The
    first end of the wing is declared on the port plate and the last end on the starboard plate
    (`ends_on`, design 6.3)."""
    plates = tuple(hs.Strut(name, sections=tuple(hs.Section((0.0, y_m, z_m), chord_m, AF)
                                                 for z_m in (0.35, 0.45, 0.55)))
                   for name, y_m, chord_m in (("plate_port", -0.3, plate_chords_m[0]),
                                              ("plate_stbd", 0.3, plate_chords_m[1])))
    wing = _wing_foil(ends_on={"first": plates[0], "last": plates[1]})
    craft = hs.Craft("tip_plates", [wing, *plates], body=BODY_PART)
    return craft, _unchecked(craft, {wing: wing_strips, plates[0]: plate_strips,
                                       plates[1]: plate_strips})
