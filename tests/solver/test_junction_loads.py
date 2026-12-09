"""Rule E in the captive solve and in the loads (design 19.23): the wake of the part that ends
ahead starts at the common point of the junction line, its patch is in the matrix and in the
induced velocity, and the path counts in the net circulation of the bound segments it covers."""

import dataclasses
import inspect

import numpy as np
import pytest
from helpers import AF, BODY_PART, lone_wing, tee, tip_plates

import hydrosandbox as hs
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver.reference.kernels import patch_core, solve_steady, straight_wake_core
from hydrosandbox.solver.reference.loads import free_stream_force, loads, segment_middles
from hydrosandbox.solver.reference.step import onset_of_body
from hydrosandbox.solver.reference.wake import StepWake

STILL = np.array([6.0, 0.0, 0.2, 0.0, 0.0, 0.0])
SWAY = np.array([6.0, 0.5, 0.2, 0.0, 0.0, 0.0])
MIRROR_SWAY = np.array([6.0, -0.5, 0.2, 0.0, 0.0, 0.0])
MIRROR = np.array([1.0, -1.0, 1.0, -1.0, 1.0, -1.0])
"""The mirror image in the plane y = 0 of a wrench: Fy, Mx and Mz change sign."""
MIRROR_TOL = 1e-10
"""Measured on the shapes of the mirror tests: 3e-14 to 2.3e-13 N (round-off)."""
CONTROL_TOL_N = 5e-3
"""The struts of 0.13 m and of 0.1 m chord are not the same shape: with the fix the total Fz
differs from the control by 5.9e-4 N (Fx 5.6e-4 N). The limit is about 10 times that, and 1/3600
of the error at 52f8c26 (17.955 N)."""
NO_CORE_LINE = ("wake_core 0 with a junction (strut on foil): the loads at the junction have no "
                "core and are not valid (design 19.23)")

# Total wrench of `captive_solve` at `SWAY`, default configuration, at the commit before rule E
# (cad40fc): the lone wing of 16 strips and the flat T with equal chords, 16/8 x 4.
WING_WRENCH = [3.994831628830902, -0.02343038792648655, -155.00877540948144,
               -0.734694932508991, -1.9222233942138092, 0.007201052457659136]
TEE_WRENCH = [26.764770252590182, -307.3594850672361, -231.46207415148407,
              85.39550821314282, 2.3942019198031694, 7.924928356300832]


def _solve(vessel, mesh, nu, config=None, angles=None):
    """`captive_solve` of `(vessel, mesh)` at `nu`, the simulator and the solve (None: the solve
    of the mesh)."""
    config = dataclasses.replace(mesh.solve if config is None else config, engine="reference")
    sim = hs.build(vessel, mesh, config)
    lay = sim.layout
    return captive_solve(lay, config, nu, angles or {}, largest_span_m(lay)), sim


def test_no_junction_is_unchanged():
    for (vessel, mesh), pinned in ((lone_wing(16), WING_WRENCH),
                                   (tee(0.0, foil_strips=16, strut_strips=8), TEE_WRENCH)):
        solved, _ = _solve(vessel, mesh, SWAY)
        assert len(solved.junction.patch_strip) == 0
        np.testing.assert_allclose(solved.loads.total_wrench, pinned, rtol=1e-12, atol=1e-12)


def _far_field_fz(solved, sim, nu, config):
    onset = -nu[:3]
    force = free_stream_force(sim.layout, solved.geometry, solved.gamma, onset,
                              config.density_kgm3, lead=solved.junction.lead)
    return float(force[:, 2].sum())


def test_wake_core_zero_is_finite_on_the_flat_tee():
    # Strut 30 mm ahead of the foil trailing edge, flat foil, 32/16 x 4, no wake core and so no
    # path core. Prototype (design 19.23): far-field dFz -3.87 N with the core, -4.07 N with no
    # wake core. The simulator gives the health line of ruling R11 and no other line.
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=32,
                       strut_strips=16)
    config = dataclasses.replace(mesh.solve, wake_core=0.0)
    far = []
    for nu in (STILL, SWAY):
        solved, sim = _solve(vessel, mesh, nu, config)
        assert len(solved.junction.patch_strip) > 0
        assert np.all(np.isfinite(solved.loads.segment_force_n))
        assert np.all(np.isfinite(solved.loads.part_wrench))
        far.append(_far_field_fz(solved, sim, nu, config))
        result = sim.captive({hs.flight.surge: nu[0], hs.flight.sway: nu[1],
                              hs.flight.heave: nu[2]})
        assert result.health == (NO_CORE_LINE,)
    assert far[1] - far[0] == pytest.approx(-3.87, abs=0.6)


def test_joint_angle_on_the_shared_frame():
    # Reference boat, default plan: the rudder on the elevator, both on the joint `yaw`,
    # equal chordwise counts (3 and 3) and so equal aft corners: no patch there. The front strut
    # ends 30 mm ahead of the front foil and gets the patch.
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    mesh = hs.mesh(vessel, plan)
    solved, sim = _solve(vessel, mesh, SWAY, angles={vessel.thing("yaw", hs.Joint).angle: 0.1})
    lay = sim.layout
    patched = {lay.part_names[part] for part in lay.strip_part[solved.junction.patch_strip]}
    assert patched == {"front_strut"}
    assert np.all(np.isfinite(solved.loads.part_wrench))
    result = sim.captive(hs.Captive({hs.flight.surge: 6.0, hs.flight.sway: 0.5,
                                     hs.flight.heave: 0.2}, angles={vessel.thing("yaw", hs.Joint).angle: 0.1}))
    assert result.health == ()
    assert np.all(np.isfinite(result.total_wrench_body))


def test_the_patch_is_in_the_fields_after_the_wake():
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=16, strut_strips=8)
    solved, sim = _solve(vessel, mesh, SWAY)
    result = sim.captive({hs.flight.surge: 6.0, hs.flight.sway: 0.5, hs.flight.heave: 0.2})
    lay, junction = sim.layout, solved.junction
    strips = len(lay.te_ring)
    fields = result.fields
    assert len(fields.wake_corners) == strips + len(junction.patch_strip)
    np.testing.assert_array_equal(fields.wake_corners[strips:], junction.patch_corners)
    np.testing.assert_array_equal(fields.wake_gamma[strips:],
                                  solved.gamma[lay.te_ring[junction.patch_strip]])
    np.testing.assert_array_equal(fields.wake_corners[:strips, :2], junction.lead)


def test_free_stream_force_reads_the_lead():
    # The span vector of a strip is `lead[s, 1] - lead[s, 0]`. `lead` has no default: the
    # trailing-edge nodes give another force on this patched T.
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=16, strut_strips=8)
    solved, sim = _solve(vessel, mesh, SWAY)
    lay, geo = sim.layout, solved.geometry
    onset = -SWAY[:3]
    assert inspect.signature(free_stream_force).parameters["lead"].default is (
        inspect.Parameter.empty)
    nodes = free_stream_force(lay, geo, solved.gamma, onset, 1025.0, lead=geo.te_nodes)
    lead = solved.junction.lead
    shed = solved.gamma[lay.te_ring][:, None] * (lead[:, 1] - lead[:, 0])
    expected = 1025.0 * np.cross(onset, shed[lay.strip_part == 1].sum(axis=0))
    with_lead = free_stream_force(lay, geo, solved.gamma, onset, 1025.0, lead=lead)
    np.testing.assert_allclose(with_lead[1], expected, rtol=1e-12)
    # The lead changes the force by 2.0089 N at most (measured); the least difference is 2 N.
    assert np.max(np.abs(nodes - with_lead)) > 2.0


def _patched():
    """The patched flat T of 16/8 x 4 at `SWAY`: `(solved, sim, args)`, `args` the first
    arguments of `solve_steady` before the wake."""
    vessel, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=16, strut_strips=8)
    solved, sim = _solve(vessel, mesh, SWAY)
    lay, geo = sim.layout, solved.geometry
    assert len(solved.junction.patch_strip) > 0
    return solved, sim, (geo, lay.te_ring, onset_of_body(SWAY, geo.collocation))


def test_the_captive_solve_gives_one_wake_to_the_solve_and_the_loads():
    # Design 19.25, decision 4: the wake of the captive solve holds the straight wake, its core
    # (core 1.0), the junction and the core of its patch; the solve and the loads of that one
    # record are those of `captive_solve`.
    solved, sim, args = _patched()
    lay, geo, wake = sim.layout, solved.geometry, solved.wake
    assert wake.junction is solved.junction and wake.patched
    np.testing.assert_array_equal(wake.core_m, straight_wake_core(wake.corners, lay.strip_part, 1.0))
    np.testing.assert_array_equal(wake.part, lay.strip_part)
    np.testing.assert_array_equal(wake.patch_core_m, patch_core(solved.junction, geo.te_nodes, 1.0))
    np.testing.assert_array_equal(wake.patch_part, lay.strip_part[solved.junction.patch_strip])
    gamma = solve_steady(*args, wake, point_part=lay.ring_part)
    np.testing.assert_array_equal(gamma, solved.gamma)
    out = loads(lay, geo, gamma, np.zeros_like(gamma),
                onset_of_body(SWAY, segment_middles(geo)), wake, gamma[lay.te_ring], 1025.0,
                junction_core=1.0)
    np.testing.assert_array_equal(out.part_wrench, solved.loads.part_wrench)
    # The same patch with no core at all is legal for the loads too.
    plain = StepWake(wake.corners, junction=solved.junction)
    out = loads(lay, geo, gamma, np.zeros_like(gamma),
                onset_of_body(SWAY, segment_middles(geo)), plain, gamma[lay.te_ring], 1025.0)
    assert np.all(np.isfinite(out.part_wrench))


def test_the_solve_takes_an_empty_patch_or_a_patch_with_no_core():
    # Legal: a wake core and no patch (no junction); a patch, no wake core and no patch core.
    vessel, mesh = lone_wing(16)
    wing, wing_sim = _solve(vessel, mesh, SWAY)
    lay, geo = wing_sim.layout, wing.geometry
    assert len(wing.junction.patch_strip) == 0
    core = straight_wake_core(wing.wake.corners, lay.strip_part, 1.0)
    wake = StepWake(wing.wake.corners, core_m=core, part=lay.strip_part, junction=wing.junction)
    gamma = solve_steady(geo, lay.te_ring, onset_of_body(SWAY, geo.collocation), wake,
                         point_part=lay.ring_part)
    assert np.all(np.isfinite(gamma))
    solved, _, args = _patched()
    gamma = solve_steady(*args, StepWake(solved.wake.corners, junction=solved.junction))
    assert np.all(np.isfinite(gamma))


def _pi_foil(strut_chord_m):
    """A foil of span 0.8 m and chord 0.1 m at z = 0.45 m (NACA 0012, leading edges at x = 0,
    sections at y = -0.4, -0.025, 0.025 and 0.4 m) with two struts "port" and "stbd" (NACA
    0012, chord `strut_chord_m`, leading edges at x = 0) at y = -0.025 and 0.025 m, from z = 0
    to 0.45 m, their feet declared on the foil. `least_strips` 16 on the foil and 8 on each
    strut, `chordwise` 4: one foil strip between the two strut lines (final review of the branch,
    `probe_double`, a)."""
    foil = hs.Foil("foil", sections=tuple(hs.Section((0.0, y_m, 0.45), 0.1, AF)
                                          for y_m in (-0.4, -0.025, 0.025, 0.4)))
    struts = tuple(hs.Strut(name, sections=(hs.Section((0.0, y_m, 0.0), strut_chord_m, AF),
                                            hs.Section((0.0, y_m, 0.45), strut_chord_m, AF)),
                            ends_on={"last": foil})
                   for name, y_m in (("port", -0.025), ("stbd", 0.025)))
    vessel = hs.Craft("pi", [foil, *struts], body=BODY_PART)
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    plan = plan.with_part(foil.name, chordwise=4, least_strips=16)
    for strut in struts:
        plan = plan.with_part(strut.name, chordwise=4, least_strips=8)
    return vessel, hs.mesh_unchecked(vessel, plan)


def test_a_strip_with_a_patch_on_its_two_sides_keeps_the_lift():
    # Ruling R17: the two struts end 30 mm behind the foil, so the one foil strip between the
    # two strut lines gets a patch on its two sides. The fan of the second side starts at the
    # start corner of the first side as it is then (its common point), so the two fans tile the
    # gap one time. With no sway the struts give no lift and the total Fz is that of the struts
    # of equal chord (no patch): -225.0109 N against -225.0115 N. At 52f8c26 (each fan from the
    # aft corner as built) -242.967 N, +8.0 %.
    behind, sim = _solve(*_pi_foil(0.13), STILL)
    equal, _ = _solve(*_pi_foil(0.1), STILL)
    lay, wake = sim.layout, behind.junction
    assert len(equal.junction.patch_strip) == 0
    (between,) = [s for s in set(wake.patch_strip.tolist())
                  if set(wake.patch_edge[wake.patch_strip == s].tolist()) == {1, 3}]
    assert lay.part_names[lay.strip_part[between]] == "foil"
    assert all(lay.strip_line[between, side] in lay.junction_line for side in (0, 1))
    # The apex of each fan of the strip: the start corner of the other side at that time.
    edge_of_side = {0: 3, 1: 1}
    apex = {side: wake.patch_corners[(wake.patch_strip == between)
                                     & (wake.patch_edge == edge_of_side[side])][:, 0 if side
                                                                               else 1]
            for side in (0, 1)}
    built = behind.geometry.corners[lay.te_ring[between]][[3, 2]]
    one_built = [side for side in (0, 1) if np.array_equal(apex[side][0], built[1 - side])]
    assert len(one_built) == 1                                # the first fan: as built
    later = 1 - one_built[0]
    np.testing.assert_array_equal(apex[later], np.broadcast_to(wake.lead[between, 1 - later],
                                                               apex[later].shape))
    assert behind.loads.total_wrench[2] == pytest.approx(-225.011, abs=1e-3)
    assert behind.loads.total_wrench[2] == pytest.approx(equal.loads.total_wrench[2],
                                                       abs=CONTROL_TOL_N)


@pytest.mark.parametrize(("shape", "keywords"), [
    ("ahead", {"foil_chord_m": 0.14, "strut_x_m": -0.01}),
    ("behind", {"strut_chord_m": 0.13}),
])
def test_the_mirror_l_gives_the_mirror_loads(shape, keywords):
    # The strut at the +y tip of the foil with sway +0.5 m/s, and its mirror image in y = 0: the
    # strut at the -y tip (the junction end 0 of the foil) with sway -0.5 m/s. Final review of
    # the branch, `probe_mirror`: 1e-13 to 4e-12 N.
    plus = tee(0.0, strut_y_m=0.4, foil_strips=16, strut_strips=8, **keywords)
    minus = tee(0.0, strut_y_m=-0.4, foil_strips=16, strut_strips=8, **keywords)
    ends = [{(j.part, j.end) for j in mesh.junctions} for _, mesh in (plus, minus)]
    assert ends == [{("strut", 1), ("foil", 1)}, {("strut", 1), ("foil", 0)}]
    _mirrored(plus, minus)


def test_the_mirror_tip_plates_give_the_mirror_loads():
    # A part with two junction ends: the wing between two tip plates of chords 0.13 m (port: the
    # plate ends behind, the wing end 0 gets the patch) and 0.08 m (starboard: the plate ends
    # ahead, its two strips on the line get the patch), and its mirror image.
    plus = tip_plates(16, 8, plate_chords_m=(0.13, 0.08))
    minus = tip_plates(16, 8, plate_chords_m=(0.08, 0.13))
    for _, mesh in (plus, minus):
        assert {(j.part, j.end) for j in mesh.junctions} == {("wing", 0), ("wing", 1)}
    solved = _mirrored(plus, minus)
    lay, wake = solved[0][1].layout, solved[0][0].junction
    patched = sorted({(lay.part_names[lay.strip_part[s]], int(e))
                      for s, e in zip(wake.patch_strip, wake.patch_edge, strict=True)})
    assert patched == [("plate_stbd", 1), ("plate_stbd", 3), ("wing", 3)]


def _mirrored(plus, minus):
    """Solve `plus` at `SWAY` and `minus` at `MIRROR_SWAY`: the loads and the far field are
    mirror images. Return the two `(solved, sim)`."""
    solved = [_solve(plus[0], plus[1], SWAY), _solve(minus[0], minus[1], MIRROR_SWAY)]
    assert all(len(s.junction.patch_strip) > 0 for s, _ in solved)
    wrench = [s.loads.total_wrench for s, _ in solved]
    np.testing.assert_allclose(wrench[0], MIRROR * wrench[1], rtol=0.0, atol=MIRROR_TOL)
    far = [free_stream_force(sim.layout, s.geometry, s.gamma, -nu[:3], 1025.0,
                             lead=s.junction.lead).sum(axis=0)
           for (s, sim), nu in zip(solved, (SWAY, MIRROR_SWAY), strict=True)]
    np.testing.assert_allclose(far[0], MIRROR[:3] * far[1], rtol=0.0, atol=MIRROR_TOL)
    return solved
