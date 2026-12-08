"""The cut of the lifting parts at the calm-water plane in the reference engine (free-surface
design 5.3, amended: the wetted-span layout of a crossed strut, the zero form of a crossed foil):
`solver.reference.cut`, the dry rows, the area fraction of the section drag, check I3, the march
with a foil out of the water, and the own-segment skip of the loads (ruling P9 of stage 2b).
MiniPOC and kitefoil: the frozen typed crafts (`built_crafts`); one captive solve of the MiniPOC
on the reference is about 0.2 s."""

import itertools
import math

import numpy as np
import pytest
from built_crafts import typed_kitefoil, typed_minipoc, typed_tables

import hydrosandbox as hs
from hydrosandbox.sim.simulator import captive_solve, default_wake_length_m, largest_span_m
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.cut import (
    FOIL_CUTS_SURFACE,
    STRUT_CUTS_SURFACE,
    cut,
    wet_geometry,
)
from hydrosandbox.solver.reference.drag import section_drag
from hydrosandbox.solver.reference.kernels import induced_velocity, segment_velocity
from hydrosandbox.solver.reference.step import FlowSettings, FlowState, StepFault, StepInput, step
from hydrosandbox.solver.surface import depth, pose_of

NU = np.array([6.0, 0.3, 0.0, 0.0, 0.0, 0.0])
"""Level, with a sway (a leeway of about 3 degrees) for a strut side force (decision D3: no
vertical velocity in the earth frame)."""

STRUT = "front_strut_port"
EDGE_LINE = 5
"""A node line of the rest lattice of the front port strut (0 at the top): the plane on it is the
centre of check I3. No other part has a ring edge within 2 mm of it."""


@pytest.fixture(scope="module")
def minipoc():
    craft, solve = typed_minipoc()
    solve = solve.with_(engine="reference", free_surface="image")
    lay = layout(craft, hs.mesh(craft, solve))
    return lay, solve, largest_span_m(lay)


def _captive(minipoc, height_m, nu=NU, pitch_rad=0.0, roll_rad=0.0):
    lay, solve, span = minipoc
    return captive_solve(lay, solve, nu, {}, span, pose=pose_of(height_m, roll_rad, pitch_rad))


def _settings(lay, solve):
    return FlowSettings(dt_s=solve.dt_s, te_fraction=solve.te_fraction,
                        wake_length_m=default_wake_length_m(lay),
                        density_kgm3=solve.density_kgm3, wake_core=solve.wake_core,
                        free_wake_m=solve.free_wake_m, free_surface="image")


def _height_on(point, pitch_rad=0.0, roll_rad=0.0):
    """The height that puts the plane on the body point `point` (3,): its depth at the height 0."""
    return float(depth(pose_of(0.0, roll_rad, pitch_rad), point))


def test_a_deep_craft_is_not_cut_and_keeps_its_bits(minipoc):
    lay = minipoc[0]
    geometry = lay.geometry()
    made = cut(lay, geometry, pose_of(-1.0, 0.0, 0.0))
    assert not made.dry.any() and made.foils_cut == () and made.spans == ()
    assert np.array_equal(made.strip_wet, np.ones(len(lay.te_ring)))
    assert np.array_equal(made.ring_wet, np.ones(len(lay.ring_part)))
    assert wet_geometry(lay, geometry, made) is geometry
    assert np.array_equal(made.corners, geometry.corners)


@pytest.mark.parametrize("pitch_deg", [0.0, 2.0])
def test_a_crossed_strut_keeps_its_strips_and_its_top_line_is_on_the_plane(minipoc, pitch_deg):
    # Ruling R1: the strip count stays, no strut ring is dry, the top node line lies on the plane,
    # the root (junction) line keeps its bits.
    lay = minipoc[0]
    pose = pose_of(0.25, 0.0, math.radians(pitch_deg))
    geometry = lay.geometry()
    made = cut(lay, geometry, pose)
    wet = wet_geometry(lay, geometry, made)
    struts = [i for i, strut in enumerate(lay.strut_parts) if strut]
    assert sorted(span.part for span in made.spans) == struts
    assert not made.dry.any()
    for span in made.spans:
        rows = np.flatnonzero(lay.ring_part == span.part)
        n_chord = int(lay.ring_chord_index[rows].max()) + 1
        corners = wet.corners[rows].reshape(-1, n_chord, 4, 3)
        top = corners[0, :, [0, 3]] if span.root else corners[-1, :, [1, 2]]
        assert np.max(np.abs(depth(pose, top))) <= 1e-15
        root = corners[-1, :, [1, 2]] if span.root else corners[0, :, [0, 3]]
        uncut = geometry.corners[rows].reshape(-1, n_chord, 4, 3)
        assert np.array_equal(root, uncut[-1, :, [1, 2]] if span.root else uncut[0, :, [0, 3]])
        strips = lay.strip_part == span.part
        assert np.all((made.strip_wet[strips] > 0.0) & (made.strip_wet[strips] < 1.0))


def test_laid_out_points_follow_the_joints_as_lattice_points(minipoc):
    # Ruling R4: the same (eta', j) on two uncut geometries. A joint turns a strut as a rigid
    # body, so the distances between its laid-out points stay and the points move.
    lay = minipoc[0]
    first = lay.geometry({})
    second = lay.geometry({signal: 0.02 for signal in lay.joint_signals})
    made = cut(lay, first, pose_of(0.25, 0.0, 0.0))
    one, two = wet_geometry(lay, first, made), wet_geometry(lay, second, made)
    for span in made.spans:
        rows = lay.ring_part == span.part
        a, b = one.collocation[rows], two.collocation[rows]
        gap_a = np.linalg.norm(a[:, None] - a[None], axis=-1)
        gap_b = np.linalg.norm(b[:, None] - b[None], axis=-1)
        assert np.max(np.abs(gap_a - gap_b)) <= 1e-14
    moved = np.max(np.abs(two.collocation - one.collocation), axis=1)
    assert moved.max() > 1e-4


def test_dry_rings_have_zero_circulation(minipoc):
    # The plane 6 mm below the elevators: each elevator ring and each rudder ring is dry.
    solved = _captive(minipoc, 0.42)
    made = solved.cut
    assert made is not None and made.dry.any()
    assert made.foils_cut == ("elevator_port", "elevator_stbd")
    assert np.all(solved.gamma[made.dry] == 0.0)
    assert np.all(solved.gamma[~made.dry] != 0.0)
    assert np.all(np.isfinite(solved.loads.part_wrench))


@pytest.mark.parametrize("pitch_deg", [0.0, 2.0])
def test_i3_strut_force_is_continuous_across_a_node_line(minipoc, pitch_deg):
    # Ruling R8 (a): heights h_e - 2 mm .. h_e + 2 mm in 0.25 mm steps, h_e = the height that
    # puts the plane on a node line of the rest lattice of the strut. Each step of the strut side
    # force, the strut vertical force and the craft vertical force <= 3 times the smaller 1 mm
    # change at the ends of the range. The 2 degree pitch has the D3 velocity (surge 6 cos 2 deg,
    # heave 6 sin 2 deg) with the sway.
    lay = minipoc[0]
    part = lay.part_names.index(STRUT)
    pitch = math.radians(pitch_deg)
    nu = np.array([6.0 * math.cos(pitch), 0.3, 6.0 * math.sin(pitch), 0.0, 0.0, 0.0])
    h_e = _height_on(np.asarray(lay.lattice_of(part).nodes)[EDGE_LINE].mean(axis=0), pitch)
    heights = h_e + 0.25e-3 * np.arange(-8, 9)
    values = []
    for height in heights:
        solved = _captive(minipoc, height, nu, pitch)
        assert solved.cut is not None and part in [span.part for span in solved.cut.spans]
        wrench = solved.loads
        values.append((wrench.part_wrench[part, 1], wrench.part_wrench[part, 2],
                       wrench.total_wrench[2]))
    table = np.array(values)
    for column, name in enumerate(("strut Fy", "strut Fz", "craft Fz")):
        series = table[:, column]
        band = 3.0 * min(abs(series[4] - series[0]), abs(series[16] - series[12]))
        steps = np.abs(np.diff(series))
        print(f"I3 {pitch_deg} deg {name}: largest step {steps.max():.5f} N, band {band:.5f} N")
        assert steps.max() <= band


def test_i3_top_strip_loading_goes_down_with_the_strip_count(minipoc):
    # Ruling R8 (b), navalhydro1990: the spanwise load is 0 at the plane. The load per unit span
    # of the top wet strip goes down as the strut strip count grows (x1, x2, x4). A trend, no band.
    _, solve, _ = minipoc
    craft, _ = typed_minipoc()
    loading = []
    for least in (8, 16, 32):
        part_mesh = hs.PartMesh(chordwise=3, least_strips=least)
        dense = solve.with_(parts={"front_strut_port": part_mesh, "front_strut_stbd": part_mesh})
        lay = layout(craft, hs.mesh(craft, dense))
        solved = captive_solve(lay, dense, NU, {}, largest_span_m(lay),
                               pose=pose_of(0.25, 0.0, 0.0))
        assert solved.cut is not None
        top = int(np.flatnonzero(lay.strip_part == lay.part_names.index(STRUT))[0])
        width = lay.strip_width_m[top] * solved.cut.strip_wet[top]
        loading.append(abs(float(solved.loads.strip_force_n[top, 1])) / width)
    print("I3 top strip side load per unit span (N/m):", np.round(loading, 2))
    assert all(b < a for a, b in itertools.pairwise(loading))


def test_a_thin_wet_span_gives_small_finite_forces():
    # Ruling R8 (c), review focus 1: the kitefoil mast (a free root end, the wings 3 cm deeper)
    # with a wet span of 10, 1 and 0.1 mm: finite forces that go to 0 with the wet span.
    craft, solve = typed_kitefoil()
    solve = solve.with_(engine="reference", free_surface="image")
    lay = layout(craft, hs.mesh(craft, solve))
    part = lay.part_names.index("mast")
    root = float(np.asarray(lay.lattice_of(part).nodes)[-1, :, 2].min())
    sizes = []
    for wet_m in (10e-3, 1e-3, 0.1e-3):
        solved = captive_solve(lay, solve, NU, {}, largest_span_m(lay),
                               pose=pose_of(root - wet_m, 0.0, 0.0))
        assert solved.cut is not None and [span.part for span in solved.cut.spans] == [part]
        assert np.all(np.isfinite(solved.loads.part_wrench))
        sizes.append(float(np.linalg.norm(solved.loads.part_wrench[part, :3])))
    print("mast force (N) at 10, 1, 0.1 mm:", sizes)
    assert sizes[0] < 1.0
    assert all(b < a for a, b in itertools.pairwise(sizes))


def test_whole_foil_above_the_plane_is_dry_and_goes_on(minipoc):
    # Review focus 2: the plane 6 mm below the elevator (each elevator ring dry, the rudders dry,
    # the front foil in the water), 5 march steps: no fault, the health line each step.
    lay, solve, _ = minipoc
    pose = pose_of(0.42, 0.0, 0.0)
    made = cut(lay, lay.geometry(), pose)
    elevator = np.isin(lay.ring_part, [lay.part_names.index("elevator_port"),
                                       lay.part_names.index("elevator_stbd")])
    assert np.all(made.dry[elevator])
    assert not made.dry[lay.ring_part == lay.part_names.index("front_foil")].any()
    line = FOIL_CUTS_SURFACE.format(names="elevator_port, elevator_stbd")
    state = FlowState.start(lay)
    settings = _settings(lay, solve)
    for _ in range(5):
        out = step(lay, settings, state, StepInput(NU, {}, None, pose))
        assert not isinstance(out, StepFault), out.health
        assert line in out.health
        assert np.all(out.gamma[made.dry] == 0.0)
        assert np.all(np.isfinite(out.loads.part_wrench))
    assert state.steps_done == 5


def test_a_foil_crossed_at_a_roll_takes_the_zero_form(minipoc):
    # Ruling R2: the front foil crossed at 5 degrees of roll. Each ring with a corner above the
    # plane is dry, the other rings keep their corners; the health line; 3 steps with no fault.
    lay, solve, _ = minipoc
    pose = pose_of(0.41, math.radians(5.0), 0.0)
    geometry = lay.geometry()
    made = cut(lay, geometry, pose)
    foil = lay.ring_part == lay.part_names.index("front_foil")
    above = np.any(depth(pose, geometry.corners) < 0.0, axis=1)
    assert np.array_equal(made.dry[foil], above[foil])
    assert 0 < made.dry[foil].sum() < foil.sum()
    assert np.array_equal(made.corners[foil], geometry.corners[foil])
    assert "front_foil" in made.foils_cut
    line = FOIL_CUTS_SURFACE.format(names=", ".join(made.foils_cut))
    state = FlowState.start(lay)
    settings = _settings(lay, solve)
    for _ in range(3):
        out = step(lay, settings, state, StepInput(NU, {}, None, pose))
        assert not isinstance(out, StepFault), out.health
        assert line in out.health
        assert np.all(out.gamma[made.dry] == 0.0)


def test_a_strut_with_its_root_line_cut_takes_the_zero_form(minipoc):
    # Ruling R3: at 5 degrees of pitch the plane on the middle of the root line of the front port
    # strut: no end line is in the water, so the zero form and the strut health line. Each ring of
    # the strut has a corner above the plane, so each is dry.
    lay, solve, span = minipoc
    part = lay.part_names.index(STRUT)
    pitch = math.radians(5.0)
    height = _height_on(np.asarray(lay.lattice_of(part).nodes)[-1].mean(axis=0), pitch)
    solved = captive_solve(lay, solve, NU, {}, span, pose=pose_of(height, 0.0, pitch))
    made = solved.cut
    assert made is not None and STRUT in made.struts_cut
    assert part not in [item.part for item in made.spans]
    assert np.all(made.dry[lay.ring_part == part])
    assert np.all(solved.gamma[made.dry] == 0.0)
    assert np.all(np.isfinite(solved.loads.part_wrench))
    assert "strut front_strut_port" in STRUT_CUTS_SURFACE.format(names=", ".join(made.struts_cut))


def test_strip_drag_uses_the_area_fraction(minipoc):
    # Section drag of a strip at half its rest area is 0.5 of the whole strip, within 1e-12 (one
    # fixed gamma).
    lay, solve, span = minipoc
    craft, _ = typed_minipoc()
    with_tables = solve.with_(tables=typed_tables("minipoc"), transition="tripped")
    sim = hs.build(craft, hs.mesh(craft, with_tables), with_tables)
    tables = sim._engine._settings.tables  # pyright: ignore[reportPrivateUsage, reportAttributeAccessIssue]
    assert tables is not None
    solved = captive_solve(lay, solve.with_(free_surface="none"), NU, {}, span)
    onset = -np.tile(NU[:3], (len(lay.te_ring), 1))
    flap = np.zeros(len(lay.flap_signals))
    strip = int(np.flatnonzero(lay.strip_part == lay.part_names.index(STRUT))[EDGE_LINE])
    wet = np.ones(len(lay.te_ring))
    wet[strip] = 0.5
    full = section_drag(lay, solved.geometry, solved.gamma, onset, tables, flap, 1025.0)
    half = section_drag(lay, solved.geometry, solved.gamma, onset, tables, flap, 1025.0, wet=wet)
    expected = 0.5 * full.strip_drag_n[strip]
    assert np.max(np.abs(half.strip_drag_n[strip] - expected)) <= 1e-12 * np.max(
        np.abs(expected))
    others = np.arange(len(lay.te_ring)) != strip
    assert np.array_equal(half.strip_drag_n[others], full.strip_drag_n[others])


def test_coupled_gives_no_correction_to_a_dry_strip(minipoc):
    # Part B with the elevators out of the water: a dry strip has no correction and no residual;
    # its section drag is 0.
    lay, solve, span = minipoc
    craft, _ = typed_minipoc()
    coupled = solve.with_(tables=typed_tables("minipoc"), transition="tripped", lift="coupled")
    sim = hs.build(craft, hs.mesh(craft, coupled), coupled)
    settings = sim._engine._settings  # pyright: ignore[reportPrivateUsage, reportAttributeAccessIssue]
    solved = captive_solve(lay, coupled, NU, {}, span, tables=settings.tables,
                           lift=settings.lift, pose=pose_of(0.42, 0.0, 0.0))
    assert solved.cut is not None and solved.drag is not None
    dry_strip = solved.cut.strip_wet == 0.0
    assert dry_strip.any()
    assert np.all(solved.lift_incidence[dry_strip] == 0.0)
    assert np.all(solved.gamma[solved.cut.dry] == 0.0)
    assert np.all(solved.drag.strip_drag_n[dry_strip] == 0.0)


def test_the_own_segment_of_a_load_point_is_skipped_by_its_index():
    # Ruling R6 (P9 of stage 2b): at the middle of a side of 1e-6 m the cut-off fails (round-off
    # of the middle); the skip leaves the side out. A side of 0.1 m is in the cut-off: the skip
    # keeps the bits.
    for length, offset in ((1e-6, 0.3), (0.1, 0.3)):
        ring = np.array([[[offset, 0.0, 0.0], [offset, length, 0.0], [offset - 0.2, length, 0.0],
                          [offset - 0.2, 0.0, 0.0]]]) + np.array([0.0, 0.1234567, 0.2345678])
        middle = 0.5 * (ring[:, 0] + ring[:, 1])
        skipped = induced_velocity(middle, ring, np.ones(1), skip=np.array([[0]]))
        others = segment_velocity(middle, ring[0, 1:], ring[0, [2, 3, 0]]).sum(axis=1)
        np.testing.assert_allclose(skipped, others, rtol=1e-12, atol=0.0)
        if length > 1e-3:
            assert np.array_equal(skipped, induced_velocity(middle, ring, np.ones(1)))
