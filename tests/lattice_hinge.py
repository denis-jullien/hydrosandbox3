# tests/lattice_hinge.py  (shared by the tests of the check value of the lattice)
"""The check of the lattice hinge moment against a 2-D lumped-vortex solution (design "Checks
and exit", check 4).

The 3-D side: a rectangular flat wing of aspect ratio 20 and chord 0.1 m with a flap of 25 % of
the chord on the whole span, `chordwise` rings along the chord (the hinge on a panel edge),
`STRIPS` strips, a steady solve with a straight wake. The value is the moment of the rings of
the middle strip about the hinge axis (the rule of `Loads.flap_moment_nm`), divided by the
width of the strip. The sum of that value over all strips is `Loads.flap_moment_nm` of the same
solve (checked in `lattice_slopes`), so the ratios are ratios of the output itself.

The 2-D side: the lumped-vortex element of `katz1991` §9.8 (a vortex at the quarter chord of
each panel, a collocation point at the three-quarter chord, the velocity of Eq. 9.31) on a flat
plate of `PANELS` panels. The flap is a turn of the normals behind the hinge (as the lattice
turns its kinematic normals); the incidence is a turn of the onset. The force of each vortex is
`rho U Gamma` (`katz1991` §9.8, Kutta-Joukowski) normal to the onset; the hinge moment is the
sum over the vortices behind the hinge of that force times its arm, positive toward a positive
flap angle (the trailing edge down).

Each slope is the moment at `EPSILON_RAD` over `EPSILON_RAD`: the flat plate gives 0 at 0, and
the moment is odd in the angle, so the error is of the order of the angle squared.
"""

from __future__ import annotations

import numpy as np

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import solve_steady, straight_wake
from hydrosandbox.solver.reference.loads import loads, segment_middles
from hydrosandbox.solver.reference.wake import StepWake

ASPECT = 20.0
CHORD_M = 0.1
HINGE = 0.75
STRIPS = 41
"""An odd count: one strip is at the middle of the span."""
PANELS = 400
SPEED_MS = 6.0
RHO = 1025.0
EPSILON_RAD = 0.01

AF = hs.Airfoil.naca4("0012")
BODY = hs.Body(mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
               inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))


def flap_wing(chordwise: int):
    """`(layout, flap signal)` of the flat wing with `chordwise` rings along the chord."""
    craft, made, signal = flap_wing_mesh(chordwise)
    lay = layout(craft, made)
    assert len(lay.te_ring) == STRIPS and len(lay.ring_part) == STRIPS * chordwise
    return lay, signal


def flap_wing_mesh(chordwise: int):
    """`(craft, mesh, flap signal)` of the flat wing with `chordwise` rings along the chord."""
    half = 0.5 * ASPECT * CHORD_M
    flap = hs.Flap("flap", HINGE, limits_rad=(-0.35, 0.35))
    foil = hs.Foil("wing", sections=(hs.Section((0.25 * CHORD_M, -half, 0.0), CHORD_M, AF),
                                     hs.Section((0.25 * CHORD_M, half, 0.0), CHORD_M, AF)),
                   flaps=(flap,))
    craft = hs.Craft("wing", [foil], body=BODY,
                     actuators=[hs.FirstOrder("flap", flap, 0.05)])
    aspect = 2.0 * half / STRIPS / (CHORD_M / chordwise) * (1.0 + 1e-9)
    part = hs.PartMesh(chordwise=chordwise, max_ring_aspect=aspect, tip_inset=0.0,
                       least_strips=1)
    solve = hs.Solve(dt_s=CHORD_M / (chordwise * SPEED_MS), reference_speed_ms=SPEED_MS,
                     speed_range_ms=(SPEED_MS * (1.0 - 1e-6), SPEED_MS * (1.0 + 1e-6)),
                     parts={"wing": part})
    return craft, hs.mesh_unchecked(craft, solve), flap.angle


def strip_hinge_moment(lay, geo, out, strip: int) -> float:
    """The moment about the hinge of flap 0 of the rings of strip `strip` (the rule of
    `Loads.flap_moment_nm`: the shares of the strip rule, the segment middles, the collocation
    points), N m."""
    a, e = geo.hinge_point[0], geo.hinge_axis[0]
    middle = segment_middles(geo)
    shared = lay.seg_strip_other >= 0
    share = np.where(shared, 0.5, 1.0)
    rings = lay.ring_strip == strip
    plus = rings[lay.seg_plus] & (lay.ring_flap[lay.seg_plus] == 0)
    minus = shared & rings[np.maximum(lay.seg_minus, 0)] & (
        lay.ring_flap[np.maximum(lay.seg_minus, 0)] == 0)
    weight = share * (plus.astype(float) + minus.astype(float))
    segments = np.einsum("mx,x->m", np.cross(middle - a, out.segment_force_n), e)
    own = rings & (lay.ring_flap == 0)
    unsteady = np.einsum("rx,x->r", np.cross(geo.collocation - a, out.ring_unsteady_n), e)
    return float(weight @ segments + unsteady[own].sum())


def lattice_slopes(chordwise: int) -> tuple[float, float]:
    """`(incidence slope, flap slope)` of the hinge moment of the middle strip of the lattice
    for each metre of span, N m / m / rad."""
    lay, signal = flap_wing(chordwise)
    middle_strip = STRIPS // 2
    slopes = []
    for alpha, flap in ((EPSILON_RAD, 0.0), (0.0, EPSILON_RAD)):
        geo = lay.geometry({signal: flap})
        onset = -SPEED_MS * np.array([np.cos(alpha), 0.0, np.sin(alpha)])

        def onset_at(points, onset=onset):
            return np.tile(onset, (len(points), 1))

        wake = StepWake(straight_wake(geo.corners[lay.te_ring][:, [3, 2]], onset / SPEED_MS,
                                      1e4))
        gamma = solve_steady(geo, lay.te_ring, onset_at(geo.collocation), wake)
        out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at(segment_middles(geo)),
                    wake, gamma[lay.te_ring], RHO)
        # The helper is the rule of the output: its sum over the strips is the flap value.
        total = sum(strip_hinge_moment(lay, geo, out, s) for s in range(STRIPS))
        assert np.isclose(total, out.flap_moment_nm[0], rtol=1e-12, atol=0.0)
        moment = strip_hinge_moment(lay, geo, out, middle_strip)
        slopes.append(moment / lay.strip_width_m[middle_strip] / EPSILON_RAD)
    return slopes[0], slopes[1]


def lumped_vortex_slopes(panels: int = PANELS) -> tuple[float, float]:
    """`(incidence slope, flap slope)` of the 2-D hinge moment for each metre of span, N m / m /
    rad (module docstring). x along the chord from the leading edge, z up; a vortex `Gamma`
    gives `w = -Gamma / (2 pi (x - x0))` on the plate (`katz1991` Eq. 9.31)."""
    edges = np.linspace(0.0, CHORD_M, panels + 1)
    length = np.diff(edges)
    vortex = edges[:-1] + 0.25 * length
    point = edges[:-1] + 0.75 * length
    hinge = HINGE * CHORD_M
    behind = edges[:-1] >= hinge - 1e-12
    assert behind.sum() == round(panels * (1.0 - HINGE))
    influence = -1.0 / (2.0 * np.pi * (point[:, None] - vortex[None, :]))
    slopes = []
    for alpha, flap in ((EPSILON_RAD, 0.0), (0.0, EPSILON_RAD)):
        turn = np.where(behind, flap, 0.0)
        # The normal of a panel turned by the flap (trailing edge down): (sin d, cos d).
        normal_x, normal_z = np.sin(turn), np.cos(turn)
        onset_x, onset_z = SPEED_MS * np.cos(alpha), SPEED_MS * np.sin(alpha)
        # (onset + w) . n = 0 at each collocation point.
        right = -(onset_x * normal_x + onset_z * normal_z)
        gamma = np.linalg.solve(influence * normal_z[:, None], right)
        lift = RHO * SPEED_MS * gamma
        moment = -float(np.sum(lift[behind] * (vortex[behind] - hinge)))
        slopes.append(moment / EPSILON_RAD)
    return slopes[0], slopes[1]
