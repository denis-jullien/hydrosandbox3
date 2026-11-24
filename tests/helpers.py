# tests/helpers.py  (shared by later tests; `tests` is on the pytest path)
from typing import NamedTuple

import numpy as np

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import solve_steady, straight_wake
from hydrosandbox.solver.reference.loads import loads, segment_middles
from hydrosandbox.solver.reference.march import MarchInput
from hydrosandbox.solver.reference.wake import StepWake

AF = hs.Airfoil.naca4("0012")
SEC = (hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF))
BODY_PART = hs.RigidBody("body", mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                         inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
SERVO = hs.Servo("flap", time_constant_s=0.05, limits_rad=(-0.35, 0.35))

class Small(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    flap: hs.Servo

def small(foil=None, servo=SERVO, frames=None):
    foil = foil or hs.Foil("foil", sections=SEC, flaps=(hs.Flap(servo.angle, hinge_x_over_c=0.75),))
    return hs.Vessel("small", Small(BODY_PART, foil, servo), frames=frames)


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


# Added in the fix wave: a second fixture, a vessel as a user writes it (review recommendation).
# A tapered, swept and twisted main foil (NACA 4412) with two flaps on part of the span, a raked
# mast that stands on the root of the foil, a pod and a point mass on a fixed frame, and an aft
# elevator and rudder on a revolute pitch joint. One airfoil per part and no dihedral. Its gates
# pass at dt 0.005 s, 6 m/s, 4 to 10 m/s.

USER_PLAN = {"dt_s": 0.005, "reference_speed_ms": 6.0, "speed_range_ms": (4.0, 10.0)}


class UserParts(NamedTuple):
    body: hs.RigidBody
    main_foil: hs.Foil
    mast: hs.Strut
    elevator: hs.Foil
    rudder: hs.Strut
    nacelle: hs.Pod
    battery: hs.PointMass
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    pitch: hs.Servo


def user_boat():
    naca4412 = hs.Airfoil.naca4("4412")
    naca0012 = hs.Airfoil.naca4("0012")
    body = hs.RigidBody("body", mass_kg=85.0, cg_m=(-0.2, 0.0, -0.1),
                        inertia_cg_kgm2=((12.0, 0.0, 0.5), (0.0, 30.0, 0.0), (0.5, 0.0, 32.0)))
    flap_port = hs.Servo("flap_port", time_constant_s=0.04, limits_rad=(-0.3, 0.3))
    flap_stbd = hs.Servo("flap_stbd", time_constant_s=0.04, limits_rad=(-0.3, 0.3))
    pitch = hs.Servo("pitch", time_constant_s=0.06, limits_rad=(-0.2, 0.2))

    frames = hs.FrameTree()
    fuselage = frames.fixed("fuselage", at_m=(0.0, 0.0, 0.6),
                            rotation=((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))
    tail = frames.revolute("tail", at_m=(-0.9, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=pitch.angle)

    main_foil = hs.Foil(
        "main_foil",
        sections=(
            hs.Section((-0.10, -0.45, 0.6), 0.08, naca4412, twist_rad=-0.02),
            hs.Section((0.0, 0.0, 0.6), 0.16, naca4412, twist_rad=0.02),
            hs.Section((-0.10, 0.45, 0.6), 0.08, naca4412, twist_rad=-0.02),
        ),
        flaps=(
            hs.Flap(flap_port.angle, hinge_x_over_c=0.7, eta_from=0.1, eta_to=0.4),
            hs.Flap(flap_stbd.angle, hinge_x_over_c=0.7, eta_from=0.6, eta_to=0.9),
        ),
    )
    # The mast is raked 4 cm forward at the top. Its foot ends about 3 mm above the highest
    # point of the twisted camber line of the foil root under it (z = 0.5948 at x/c 0.3 to 0.4).
    mast = hs.Strut("mast", sections=(hs.Section((0.03, 0.0, 0.0), 0.10, naca0012),
                                      hs.Section((-0.01, 0.0, 0.592), 0.10, naca0012)))
    elevator = hs.Foil("elevator", sections=(
        hs.Section((-0.9, -0.2, 0.6), 0.07, naca0012),
        hs.Section((-0.9, 0.0, 0.6), 0.07, naca0012),
        hs.Section((-0.9, 0.2, 0.6), 0.07, naca0012),
    ), frame=tail)
    rudder = hs.Strut("rudder", sections=(hs.Section((-0.9, 0.0, 0.0), 0.07, naca0012),
                                          hs.Section((-0.9, 0.0, 0.6), 0.07, naca0012)), frame=tail)
    nacelle = hs.Pod("nacelle", nose_m=(0.12, 0.0, 0.62),
                     stations=((0.0, 0.0), (0.04, 0.025), (0.25, 0.025), (0.32, 0.0)), frame=fuselage)
    battery = hs.PointMass("battery", mass_kg=4.0, position_m=(0.0, 0.0, 0.62), frame=fuselage)
    parts = UserParts(body, main_foil, mast, elevator, rudder, nacelle, battery,
                      flap_port, flap_stbd, pitch)
    return hs.Vessel("user", parts, frames=frames)


# Stage 2a: a flat rectangular foil for the solver tests, made through the public path.


class PlateParts(NamedTuple):
    body: hs.RigidBody
    plate: hs.Foil


def plate(aspect_ratio, chord_m, chordwise, spanwise, speed_ms=6.0, offset_x_m=0.0):
    """A flat rectangular foil (NACA 0012: no camber) in the plane z = 0, quarter-chord line on
    the body y axis moved by `offset_x_m` along x, sections at the two tips: `(geometry,
    layout)` at zero angles.

    Exactly `chordwise` by `spanwise` uniform rings (no tip cosine): `max_ring_aspect` is the
    span of one strip over the ring chord, plus 1e-9 for round-off, and `least_strips` is 1. `hs.mesh_unchecked`: the
    ring aspect gate cannot pass for the 2-D stand-in. `dt_s = chord / (chordwise * speed)`
    (walree1999 §5.2). `MeshPlan` refuses a speed range with equal ends: the range is
    `speed * (1 -+ 1e-6)`.
    """
    half_m = 0.5 * aspect_ratio * chord_m
    le_x_m = 0.25 * chord_m + offset_x_m
    foil = hs.Foil("plate", sections=(hs.Section((le_x_m, -half_m, 0.0), chord_m, AF),
                                      hs.Section((le_x_m, half_m, 0.0), chord_m, AF)))
    vessel = hs.Vessel("plate", PlateParts(BODY_PART, foil))
    aspect = 2.0 * half_m / spanwise / (chord_m / chordwise) * (1.0 + 1e-9)
    part_plan = hs.PartPlan(chordwise=chordwise, max_ring_aspect=aspect, tip_inset=0.0, least_strips=1)
    plan = hs.MeshPlan(dt_s=chord_m / (chordwise * speed_ms), reference_speed_ms=speed_ms,
                       speed_range_ms=(speed_ms * (1.0 - 1e-6), speed_ms * (1.0 + 1e-6)),
                       plans=(("plate", part_plan),))
    mesh = hs.mesh_unchecked(vessel, plan)
    assert mesh.of(foil).collocation.shape[:2] == (spanwise, chordwise)
    lay = layout(vessel, mesh)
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
    """The layout of the flat foil of `plate` (6 m/s plan)."""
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
    """`hs.reference_boat()` and its mesh (`hs.mesh`, plan dt 5 ms, 6 m/s, range 4 to 10)."""
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    return vessel, hs.mesh(vessel, plan)


class TeeParts(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    strut: hs.Strut


def tee(gap_m, *, foil_chord_m=0.1, strut_chord_m=0.1, strut_x_m=0.0, middle_section=True,
        foil_airfoil="0012", strut_end_z_m=None, strut_y_m=0.0, foil_strips=None,
        strut_strips=None, chordwise=4):
    """A T-foil (with the defaults the flat T of design 19.17, measure 2): `(vessel, mesh)`.
    Foil "foil": span 0.8 m at z = 0.45 m, chord `foil_chord_m`, leading edges at x = 0, NACA
    `foil_airfoil`, sections at y = -0.4, 0 and 0.4 m (with `middle_section` False, the two end
    sections only). Strut "strut": NACA 0012, chord `strut_chord_m`, leading edges at x =
    `strut_x_m`, at y = `strut_y_m`, from z = 0 to z = `strut_end_z_m` (None: 0.45 m -
    `gap_m`). Plan of `MeshPlan.for_vessel` (dt 5 ms, 6 m/s, range 4 to 10 m/s) with
    `chordwise` on the two parts and `least_strips` `foil_strips` and `strut_strips` (None:
    the plan default); `hs.mesh_unchecked`. The record script makes the same T
    (`scripts/validate_stage2a.py::tee`)."""
    y = (-0.4, 0.0, 0.4) if middle_section else (-0.4, 0.4)
    foil_af = hs.Airfoil.naca4(foil_airfoil)
    end_z_m = 0.45 - gap_m if strut_end_z_m is None else strut_end_z_m
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), foil_chord_m, foil_af)
                                          for y_m in y))
    strut = hs.Strut("strut", sections=(
        hs.Section((strut_x_m, strut_y_m, 0.0), strut_chord_m, AF),
        hs.Section((strut_x_m, strut_y_m, end_z_m), strut_chord_m, AF)))
    vessel = hs.Vessel("tee", TeeParts(BODY_PART, foil, strut))
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    for part, strips in ((foil, foil_strips), (strut, strut_strips)):
        plan = plan.with_(part, chordwise=chordwise)
        if strips is not None:
            plan = plan.with_(part, least_strips=strips)
    return vessel, hs.mesh_unchecked(vessel, plan)


def small_reference_boat():
    """The reference boat with its four lifting parts (front foil, front strut, elevator,
    rudder) and `least_strips` 4 on the front foil and on the elevator: 8 + 8 + 4 + 8 strips,
    92 rings (design 19.17, rules A and B), and its layout. The elevator is in the wake of the
    front foil."""
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    plan = plan.with_(vessel.parts.front_foil, least_strips=4)
    plan = plan.with_(vessel.parts.elevator, least_strips=4)
    return vessel, layout(vessel, hs.mesh(vessel, plan))


# Design 19.19, measure 1: a wing between two tip plates.


class WingParts(NamedTuple):
    body: hs.RigidBody
    wing: hs.Foil


class TipPlateParts(NamedTuple):
    body: hs.RigidBody
    wing: hs.Foil
    plate_port: hs.Strut
    plate_stbd: hs.Strut


def _wing_foil():
    """The wing of design 19.19, measure 1: span 0.6 m at z = 0.45 m, chord 0.1 m, leading
    edges at x = 0, NACA 0012, sections at y = -0.3 and 0.3 m."""
    return hs.Foil("wing", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.3, 0.3)))


def _unchecked(vessel, strips):
    """`hs.mesh_unchecked` of `vessel` with the plan of `MeshPlan.for_vessel` (dt 5 ms, 6 m/s,
    range 4 to 10 m/s), `chordwise` 4 and `least_strips` of `strips` (by part) on each part."""
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    for part, count in strips.items():
        plan = plan.with_(part, chordwise=4, least_strips=count)
    return hs.mesh_unchecked(vessel, plan)


def lone_wing(wing_strips):
    """The wing of `tip_plates` with no plates: `(vessel, mesh)`, `least_strips` `wing_strips`
    and `chordwise` 4."""
    wing = _wing_foil()
    vessel = hs.Vessel("wing", WingParts(BODY_PART, wing))
    return vessel, _unchecked(vessel, {wing: wing_strips})


def tip_plates(wing_strips, plate_strips, plate_chords_m=(0.1, 0.1)):
    """The wing of design 19.19, measure 1, between two tip plates: `(vessel, mesh)`. Wing
    "wing" as `lone_wing`; plates "plate_port" and "plate_stbd": struts of chord
    `plate_chords_m` (port, starboard), NACA 0012, leading edges at x = 0, at y = -0.3 and
    0.3 m, sections at z = 0.35, 0.45 and 0.55 m (0.2 m high, the wing at the middle).
    `least_strips` `wing_strips` on the wing and `plate_strips` on each plate, `chordwise` 4."""
    wing = _wing_foil()
    plates = tuple(hs.Strut(name, sections=tuple(hs.Section((0.0, y_m, z_m), chord_m, AF)
                                                 for z_m in (0.35, 0.45, 0.55)))
                   for name, y_m, chord_m in (("plate_port", -0.3, plate_chords_m[0]),
                                              ("plate_stbd", 0.3, plate_chords_m[1])))
    vessel = hs.Vessel("tip_plates", TipPlateParts(BODY_PART, wing, *plates))
    return vessel, _unchecked(vessel, {wing: wing_strips, plates[0]: plate_strips,
                                       plates[1]: plate_strips})
