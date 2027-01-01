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
from hydrosandbox.health import texts
from hydrosandbox.sim.simulator import captive_solve, default_wake_length_m, largest_span_m
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.cut import (
    FOIL_CUTS_SURFACE,
    FOIL_CUTS_SURFACE_KIND,
    PART_SHALLOW_KIND,
    SHALLOW_CHORDS,
    SHALLOW_PART,
    STRUT_CUTS_SURFACE,
    STRUT_CUTS_SURFACE_KIND,
    WET_SPAN_FLOOR,
    cut,
    strut_wet_span,
    wet_geometry,
)
from hydrosandbox.solver.reference.drag import section_drag
from hydrosandbox.solver.reference.kernels import induced_velocity, segment_velocity
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    step,
)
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


def _strut_rings(lay, geometry, part):
    """The ring nodes (n_span + 1, n_chord + 1, 3) of the part `part` at `geometry`."""
    rows = np.flatnonzero(lay.ring_part == part)
    n_chord = int(lay.ring_chord_index[rows].max()) + 1
    corners = geometry.corners[rows].reshape(-1, n_chord, 4, 3)
    ring = np.empty((corners.shape[0] + 1, n_chord + 1, 3))
    ring[:-1, :-1] = corners[:, :, 0]
    ring[-1, :-1] = corners[-1, :, 1]
    ring[:-1, -1] = corners[:, -1, 3]
    ring[-1, -1] = corners[-1, -1, 2]
    return ring


def _nearest_middle(lay, wet, part):
    """The smallest distance, over the length of a leading (spanwise) bound segment of the part
    `part` at `wet`, from the middle of another of its leading segments that lies between the
    ends of the first. On a lattice that does not fold, the leading segments of one station
    follow each other along a line (no middle between the ends of another) and the stations are
    a panel chord apart."""
    segments = np.flatnonzero((lay.ring_part[lay.seg_plus] == part) & ~lay.seg_chordwise)
    start, end = wet.seg_start[segments], wet.seg_end[segments]
    middle = 0.5 * (start + end)
    along = end - start
    size = np.linalg.norm(along, axis=-1)
    nearest = np.inf
    for k in range(len(segments)):
        at = np.sum((middle - start[k]) * along[k], axis=-1) / size[k] ** 2
        gap = np.linalg.norm(middle - start[k] - at[:, None] * along[k], axis=-1)
        between = (at > 0.0) & (at < 1.0) & (np.arange(len(segments)) != k)
        if np.any(between):
            nearest = min(nearest, float(np.min(gap[between])) / size[k])
    return nearest


NEAREST_MIDDLE = 1e-3
"""The bound of `_nearest_middle` in `test_a_laid_strut_near_its_root_does_not_fold`. Measured:
the layout from the lattice grid (before ruling (i) of fix round 3 of task 5) gave 5.0e-5 to
5.7e-5 at the three poses at pitch 2 degrees (the leading segment of a folded root ring on that
of its neighbour; `probe_middle6.py`); the layout of rule 2 gives 43 or more at the poses of the
test."""


def _level_switch(lay, part):
    """The height of the plane 1e-6 m below the switch of R3 of the strut `part` (level), on the
    laid-out side. At the switch the snapped root corner of station 0 is at the plane, so the
    rings of that station have no height."""
    root = float(np.asarray(lay.lattice_of(part).nodes)[-1, :, 2].max())
    return _between(lambda h: _laid_out(lay, lay.geometry(), part, h), root - 0.05, root)[0] - 1e-6


@pytest.mark.parametrize(("pitch_deg", "deep_m"), [
    (2.0, 1e-3), (2.0, 1e-4), (2.0, 2e-5), (0.0, 4.60e-4), (0.0, 4.98e-4), (0.0, 5.45e-4),
    (0.0, None)])
def test_a_laid_strut_near_its_root_does_not_fold(minipoc, pitch_deg, deep_m):
    # Ruling (i) of fix round 3 of task 5: the node lines are laid out between the snapped root
    # corners and the waterline (rule 2 of the cut docstring). Pitch 2 degrees: the shallowest
    # panel node of the root line of the front port strut `deep_m` deep. With the node lines laid
    # out from the lattice grid, the root ring line was up to 0.18 mm shallower than the next
    # line (measured at 2e-5 m) and the leading segments of the root rings overlapped. Level
    # (ruling of fix round 4): the deepest panel node of the root line `deep_m` deep (largest wet
    # spans from the grid 0.49, 0.53 and 0.58 mm); before that ruling the strut was laid out
    # there with a snapped root corner up to 0.10 mm above the plane, and each ring of station 0
    # folded. Now the root-line decision reads the snapped ring nodes: the strut takes the zero
    # form. `None`: the laid-out side of the new switch. A laid-out strut keeps the chordwise
    # order of the corners of each ring, the depth of the ring nodes of each station falls from
    # the root to the top, and `_nearest_middle` is above `NEAREST_MIDDLE`.
    lay = minipoc[0]
    part = lay.part_names.index(STRUT)
    pitch = math.radians(pitch_deg)
    nodes = np.asarray(lay.lattice_of(part).nodes)
    root_depth = depth(pose_of(0.0, 0.0, pitch), nodes[-1])
    if deep_m is None:
        pose = pose_of(_level_switch(lay, part), 0.0, 0.0)
    elif pitch_deg:
        pose = pose_of(float(np.min(root_depth)) - deep_m, 0.0, pitch)
    else:
        pose = pose_of(float(np.max(root_depth)) - deep_m, 0.0, pitch)
    geometry = lay.geometry()
    made = cut(lay, geometry, pose)
    if pitch_deg == 0.0 and deep_m is not None:
        assert part not in [span.part for span in made.spans]
        assert np.all(made.dry[lay.ring_part == part])
        return
    assert part in [span.part for span in made.spans]
    wet = wet_geometry(lay, geometry, made)
    ring, rest = _strut_rings(lay, wet, part), _strut_rings(lay, geometry, part)
    chord = rest[:, 1:] - rest[:, :-1]
    assert np.all(np.sum((ring[:, 1:] - ring[:, :-1]) * chord, axis=-1) > 0.0)
    ring_depth = depth(pose, ring)
    assert np.all(ring_depth[1:] > ring_depth[:-1]), ring_depth
    nearest = _nearest_middle(lay, wet, part)
    print(f"pitch {pitch_deg} deep {deep_m}: nearest middle {nearest:.3e}")
    assert nearest > NEAREST_MIDDLE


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


def test_i3_top_strip_circulation_goes_to_zero_with_the_strip_count(minipoc):
    # Ruling R8 (b), navalhydro1990: with the negative image the spanwise lift distribution (the
    # circulation) is 0 at the surface, with a slope that is not 0. The circulation of the top
    # wet strip falls by a factor above 1.3 for each doubling of the strut strip count (8, 16,
    # 32). Measured: 0.0185, 0.0112, 0.0066 (factors 1.65, 1.69).
    _, solve, _ = minipoc
    craft, _ = typed_minipoc()
    circulation = []
    for least in (8, 16, 32):
        part_mesh = hs.PartMesh(chordwise=3, least_strips=least)
        dense = solve.with_(parts={"front_strut_port": part_mesh, "front_strut_stbd": part_mesh})
        lay = layout(craft, hs.mesh(craft, dense))
        solved = captive_solve(lay, dense, NU, {}, largest_span_m(lay),
                               pose=pose_of(0.25, 0.0, 0.0))
        assert solved.cut is not None
        top = int(np.flatnonzero(lay.strip_part == lay.part_names.index(STRUT))[0])
        circulation.append(abs(float(solved.gamma[lay.te_ring[top]])))
    factors = [a / b for a, b in itertools.pairwise(circulation)]
    print("I3 top strip circulation:", np.round(circulation, 5), "factors", np.round(factors, 3))
    assert all(factor > 1.3 for factor in factors)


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
        assert not isinstance(out, StepFault), out.health_lines
        assert line in texts(out.health_lines, steps=False)
        assert np.all(out.gamma[made.dry] == 0.0)
        assert np.all(np.isfinite(out.loads.part_wrench))
    assert state.steps_done == 5
    # The march gives the line of the 5 steps one time (final fix wave, item 8).
    run = march(lay, MarchInput(np.tile(NU, (5, 1)), ({},) * 5, None, (pose,) * 5), settings)
    cuts = (FOIL_CUTS_SURFACE_KIND, STRUT_CUTS_SURFACE_KIND)
    assert texts([found for found in run.health_lines if found.kind in cuts]) == (
        f"steps 0 to 4: {line}",)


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
        assert not isinstance(out, StepFault), out.health_lines
        assert line in texts(out.health_lines, steps=False)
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
    # The health line of the strut comes from one march step at the same pose.
    line = STRUT_CUTS_SURFACE.format(names=", ".join(made.struts_cut))
    assert "strut front_strut_port" in line
    out = step(lay, _settings(lay, solve), FlowState.start(lay),
               StepInput(NU, {}, None, pose_of(height, 0.0, pitch)))
    assert not isinstance(out, StepFault), out.health_lines
    assert line in texts(out.health_lines, steps=False)


@pytest.fixture(scope="module")
def minipoc_sim():
    """The MiniPOC on the reference engine with the image and the section tables (the flap
    tables too): the simulator and its layout."""
    craft, solve = typed_minipoc()
    solve = solve.with_(engine="reference", free_surface="image",
                        tables=typed_tables("minipoc"), transition="tripped")
    sim = hs.build(craft, hs.mesh(craft, solve), solve)
    return sim, sim.layout


def test_the_engine_captive_gives_the_cut_health_lines(minipoc_sim):
    # Review item 1: `ReferenceEngine.captive` adds the lines of the cut. At h 0.42 the
    # elevators are dry and the front foil is about 5 mm deep (shallow); at the pose of ruling
    # R3 the front port strut is in the zero form.
    sim, lay = minipoc_sim
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    run = engine.captive(NU, {}, pose=pose_of(0.42, 0.0, 0.0))
    made = cut(lay, lay.geometry(), pose_of(0.42, 0.0, 0.0))
    assert "front_foil" in made.shallow
    health = texts(run.health_lines, steps=False)
    assert FOIL_CUTS_SURFACE.format(names=", ".join(made.foils_cut)) in health
    assert SHALLOW_PART.format(names=", ".join(made.shallow)) in health
    part = lay.part_names.index(STRUT)
    pitch = math.radians(5.0)
    height = _height_on(np.asarray(lay.lattice_of(part).nodes)[-1].mean(axis=0), pitch)
    run = engine.captive(NU, {}, pose=pose_of(height, 0.0, pitch))
    made = cut(lay, lay.geometry(), pose_of(height, 0.0, pitch))
    assert STRUT in made.struts_cut
    assert STRUT_CUTS_SURFACE.format(names=", ".join(made.struts_cut)) in texts(
        run.health_lines, steps=False)
    deep = engine.captive(NU, {}, pose=pose_of(-1.0, 0.0, 0.0))
    assert not [line for line in deep.health_lines if line.kind in (
        FOIL_CUTS_SURFACE_KIND, STRUT_CUTS_SURFACE_KIND, PART_SHALLOW_KIND)]


def test_a_dry_flap_has_no_section_hinge_moment(minipoc_sim):
    # Review item 2 (controller ruling, zero form of 5.3): the front foil with its flaps fully
    # above the plane gives a section hinge moment of 0 (the rest width with c_l 0 gives a moment
    # that is not 0). Deep, the strip fractions are 1 and the moment keeps its bits.
    sim, lay = minipoc_sim
    engine = sim._engine  # pyright: ignore[reportPrivateUsage]
    angles = {signal: 0.05 for signal in lay.flap_signals}
    foil = lay.ring_part == lay.part_names.index("front_foil")
    high = float(lay.geometry().corners[foil, :, 2].max()) + 0.01
    out = engine.step(engine.new_state(), NU, angles, Calm(pose_of(high, 0.0, 0.0)))
    assert out.drag is not None and out.strip_wet is not None
    flap_strips = lay.strip_flap >= 0
    assert np.all(out.strip_wet[flap_strips] == 0.0)
    dry, _ = sim._trim_flap_section(out.drag, angles, out.strip_wet)  # pyright: ignore[reportPrivateUsage]
    rest, _ = sim._trim_flap_section(out.drag, angles)  # pyright: ignore[reportPrivateUsage]
    assert dry is not None and rest is not None
    assert np.all(dry == 0.0) and np.all(rest != 0.0)
    out = engine.step(engine.new_state(), NU, angles, Calm(pose_of(-1.0, 0.0, 0.0)))
    assert out.drag is not None and out.strip_wet is not None
    assert np.all(out.strip_wet == 1.0)
    deep, _ = sim._trim_flap_section(out.drag, angles, out.strip_wet)  # pyright: ignore[reportPrivateUsage]
    same, _ = sim._trim_flap_section(out.drag, angles)  # pyright: ignore[reportPrivateUsage]
    assert deep is not None and np.array_equal(deep, same) and np.all(deep != 0.0)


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


def test_a_foil_shallower_than_a_quarter_chord_gives_the_health_line(minipoc):
    # walree1999 chapter 4: the linear model holds down to h/c = 0.25. The plane at 0.3 and at
    # 0.2 mean chords above the shallowest collocation point of the front foil, level: the front
    # foil is in the line at 0.2 only (the elevators, higher, are in it too); the solve goes on (a
    # health line, no clamp).
    lay, solve, _ = minipoc
    part = lay.part_names.index("front_foil")
    strips = lay.strip_part == part
    chord = float(np.average(lay.strip_chord_m[strips], weights=lay.strip_width_m[strips]))
    top = float(lay.geometry().collocation[lay.ring_part == part, 2].min())
    deep = cut(lay, lay.geometry(), pose_of(top - 0.3 * chord, 0.0, 0.0))
    assert "front_foil" not in deep.shallow
    pose = pose_of(top - 0.2 * chord, 0.0, 0.0)
    made = cut(lay, lay.geometry(), pose)
    assert "front_foil" in made.shallow and 0.2 < SHALLOW_CHORDS < 0.3
    assert not made.dry.any()
    out = step(lay, _settings(lay, solve), FlowState.start(lay), StepInput(NU, {}, None, pose))
    assert not isinstance(out, StepFault), out.health_lines
    assert SHALLOW_PART.format(names=", ".join(made.shallow)) in texts(out.health_lines,
                                                                       steps=False)
    assert PART_SHALLOW_KIND not in [line.kind for line in step(
        lay, _settings(lay, solve), FlowState.start(lay),
        StepInput(NU, {}, None, pose_of(0.25, 0.0, 0.0))).health_lines]


@pytest.mark.parametrize("offset_m", [1e-15, 1e-12])
def test_the_switch_at_the_strut_top_is_continuous(minipoc, offset_m):
    # Concern 4: the plane `offset_m` below and above the highest top node of the front port
    # strut (level). Below: the strut is not laid out; above: it is, with the waterline of each
    # station within `offset_m` of its top. The laid-out geometry of the strut is the uncut
    # geometry within offset_m plus the round-off of the identity layout (1.1e-16 m measured);
    # the forces are finite and continuous. Near its top the strut force changes by about 2.1e7
    # N/m of height (measured: the top nodes of the stations aft of the leading edge are 1.4e-5 m
    # deeper than the highest one, so their top segments are near their image), so the bound is
    # the larger of 1e-9 of the largest load and 1e8 N/m times the 2 offsets.
    lay, _, _ = minipoc
    part = lay.part_names.index(STRUT)
    top = float(np.asarray(lay.lattice_of(part).nodes)[0, :, 2].min())
    geometry = lay.geometry()
    rows = lay.ring_part == part
    solved = []
    for height in (top - offset_m, top + offset_m):
        made = cut(lay, geometry, pose_of(height, 0.0, 0.0))
        wet = wet_geometry(lay, geometry, made)
        for name in ("corners", "collocation", "normals"):
            gap = np.max(np.abs(getattr(wet, name)[rows] - getattr(geometry, name)[rows]))
            assert gap <= offset_m + 2.2e-16, name
        solved.append(_captive(minipoc, height))
        assert np.all(np.isfinite(solved[-1].loads.part_wrench))
    laid = [[span.part for span in item.cut.spans] for item in solved]
    assert part not in laid[0] and part in laid[1]
    change = np.max(np.abs(solved[1].loads.part_wrench - solved[0].loads.part_wrench))
    scale = max(1.0, float(np.max(np.abs(solved[0].loads.part_wrench))))
    assert change <= max(1e-9 * scale, 1e8 * 2.0 * offset_m)


def _mast():
    craft, solve = typed_kitefoil()
    solve = solve.with_(engine="reference", free_surface="image")
    lay = layout(craft, hs.mesh(craft, solve))
    part = lay.part_names.index("mast")
    root = float(np.asarray(lay.lattice_of(part).nodes)[-1, :, 2].min())
    return lay, solve, part, root


def test_the_switch_at_the_strut_root_gives_finite_forces():
    # Concern 4, R3 and R10: the kitefoil mast with the plane 1e-6 m and 1e-9 m above its root
    # line and with a wet span of 1e-5 m (below the floor of R10, 7.8e-5 m): each ring dry, force
    # 0. With a wet span of 1e-4 m: laid out, finite, below 0.2 N (measured 3.3e-4 N).
    lay, solve, part, root = _mast()
    for wet_m, laid in ((-1e-6, False), (-1e-9, False), (1e-5, False), (1e-4, True)):
        solved = captive_solve(lay, solve, NU, {}, largest_span_m(lay),
                               pose=pose_of(root - wet_m, 0.0, 0.0))
        assert solved.cut is not None
        assert (part in [span.part for span in solved.cut.spans]) == laid
        assert np.all(np.isfinite(solved.loads.part_wrench))
        size = float(np.linalg.norm(solved.loads.part_wrench[part, :3]))
        assert size < 0.2 if laid else size == 0.0


def _laid_out(lay, geometry, part, height):
    return part in [span.part for span in cut(lay, geometry, pose_of(height, 0.0, 0.0)).spans]


def _between(test, deep, high):
    """Bisection: two heights (deep, high) next to each other with `test(deep)` True and
    `test(high)` False."""
    for _ in range(80):
        middle = 0.5 * (deep + high)
        if test(middle):
            deep = middle
        else:
            high = middle
    return deep, high


def _switch(lay, solve, part, margin_m=0.0):
    """The two sides of the switch from the layout to the zero form of `part` (level), the wet
    span at the laid-out side, the force jump and the strut force at 10 times that wet span. The
    laid-out side is `margin_m` below the switch."""
    geometry = lay.geometry()
    root = float(np.asarray(lay.lattice_of(part).nodes)[-1, :, 2].max())
    laid, dry = _between(lambda h: _laid_out(lay, geometry, part, h), root - 0.05, root)
    laid -= margin_m
    wet = strut_wet_span(lay, geometry, part, pose_of(laid, 0.0, 0.0))
    ten = _between(lambda h: strut_wet_span(lay, geometry, part, pose_of(h, 0.0, 0.0))
                   > 10.0 * wet, root - 0.05, laid)[0]
    span = largest_span_m(lay)
    sides = [captive_solve(lay, solve, NU, {}, span, pose=pose_of(h, 0.0, 0.0))
             for h in (laid, dry, ten)]
    for solved in sides:
        assert solved.cut is not None
        assert np.all(np.isfinite(solved.loads.part_wrench))
    force = [solved.loads.part_wrench[part, :3] for solved in sides]
    return sides, wet, float(np.linalg.norm(force[0] - force[1])), float(np.linalg.norm(force[2]))


def test_the_wet_span_floor_of_the_mast_gives_a_small_jump():
    # Ruling R10 (rule 9 of the cut docstring, no source): the kitefoil mast takes the zero form
    # below a wet span of 1e-3 of its smallest strip width (7.8e-5 m), or when a ring node of its
    # root line is less deep than that floor (ruling of fix round 5 of task 5). The second rule
    # comes first: switch at a wet span of 7.807e-5 m, 1.1e-7 m above the floor. Measured: jump
    # 2.65e-4 N, the mast force at 10 times that wet span 2.60e-3 N. Both sides finite; the jump
    # is below the force at 10 times the switch value.
    lay, solve, part, _ = _mast()
    sides, wet, jump, ten = _switch(lay, solve, part)
    floor = WET_SPAN_FLOOR * float(np.min(lay.strip_width_m[lay.strip_part == part]))
    print(f"mast switch: wet span {wet:.3e} m (floor {floor:.3e} m), jump {jump:.3e} N, "
          f"force at 10 x {ten:.3e} N")
    assert 0.0 <= wet - floor <= 2e-7
    made = sides[1].cut
    assert made is not None and np.all(made.dry[lay.ring_part == part])
    assert jump < ten


def test_the_minipoc_front_strut_at_its_switch_has_finite_forces(minipoc):
    # Ruling of fix round 5 of task 5 (rule 9 of the cut docstring): the floor of R10 also on
    # the snapped root ring nodes. Before it, at the switch a snapped root corner was 5.6e-17 m
    # deep and the craft force 4.2e4 N. Level, the plane at the switch and 1e-12, 1e-9 and 1e-6 m
    # from it on each side. Measured (`probe_switch7.py`): strut 0.157 to 0.158 N laid out and
    # 0.075 N in the zero form, craft 192 to 203 N. Each force is finite and at most 2 times the
    # larger value of the two sides 1e-6 m from the switch.
    lay, solve, span = minipoc
    part = lay.part_names.index(STRUT)
    geometry = lay.geometry()
    root = float(np.asarray(lay.lattice_of(part).nodes)[-1, :, 2].max())
    laid = _between(lambda h: _laid_out(lay, geometry, part, h), root - 0.05, root)[0]
    strut, craft = {}, {}
    for offset in (-1e-6, -1e-9, -1e-12, 0.0, 1e-12, 1e-9, 1e-6):
        solved = captive_solve(lay, solve, NU, {}, span, pose=pose_of(laid + offset, 0.0, 0.0))
        assert np.all(np.isfinite(solved.loads.part_wrench))
        strut[offset] = float(np.linalg.norm(solved.loads.part_wrench[part, :3]))
        craft[offset] = float(np.linalg.norm(solved.loads.part_wrench[:, :3].sum(axis=0)))
    print(f"strut |F| {strut}, craft |F| {craft}")
    assert max(strut.values()) <= 2.0 * max(strut[-1e-6], strut[1e-6])
    assert max(craft.values()) <= 2.0 * max(craft[-1e-6], craft[1e-6])


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "waits for a ruling of Denis (2027-01-01): with the collocation points in their rings the jump "
    "is 0.154 N (0.177 N before) and the force at 10 times the wet span 0.125 N (0.190 N before)"))
def test_the_switch_of_the_minipoc_front_strut_gives_a_small_jump(minipoc):
    # The root line leaves the water (the zero form) when a snapped root ring node comes within
    # the floor of R10 of the plane (4.4e-5 m; rules 2 and 9 of the cut docstring, rulings of fix
    # rounds 4 and 5 of task 5), at a largest wet span of 6.5e-4 m. Measured: jump 0.177 N, the
    # strut force at 10 times that wet span 0.190 N. The front foil is then at the plane
    # (SHALLOW_PART on, outside the model). Before: with the decision on the snapped nodes and
    # no floor on them, 0.153 N against 0.123 N (a strict xfail; at the switch itself a corner
    # 5.6e-17 m deep gave 1.6e3 N); with the decision on the grid nodes, 5.6e-3 N against 0.34
    # N; before ruling (i) of fix round 3, 0.053 N against 0.040 N (a strict xfail).
    lay, solve, _ = minipoc
    part = lay.part_names.index(STRUT)
    sides, wet, jump, ten = _switch(lay, solve, part)
    laid, dry = sides[0].cut, sides[1].cut
    assert laid is not None and dry is not None
    print(f"front strut switch: wet span {wet:.3e} m, jump {jump:.3e} N, force at 10 x "
          f"{ten:.3e} N, shallow {laid.shallow}")
    assert "front_foil" in laid.shallow and "front_foil" in dry.shallow
    assert jump < ten


def _place_across(lay, wet, part):
    """For each ring of the part `part` at `wet`, the place of its collocation point between its
    two chordwise sides: 0 on the side of corners 0 and 3, 1 on the side of corners 1 and 2."""
    rows = np.flatnonzero(lay.ring_part == part)
    corners, point = wet.corners[rows], wet.collocation[rows]
    chord = corners[:, 3] - corners[:, 0]
    along = np.sum((point - corners[:, 0]) * chord, axis=-1) / np.sum(chord * chord, axis=-1)
    one = corners[:, 0] + along[:, None] * chord
    across = corners[:, 1] + along[:, None] * (corners[:, 2] - corners[:, 1]) - one
    return np.sum((point - one) * across, axis=-1) / np.sum(across * across, axis=-1)


@pytest.mark.parametrize("deep_m", [5e-2, 1e-2, 5e-3, 2e-3, 1e-3])
@pytest.mark.parametrize("pitch_deg", [-2.0, 2.0])
def test_a_laid_collocation_point_keeps_its_place_in_its_ring(minipoc, pitch_deg, deep_m):
    # katz1991 §12.3: the collocation point is at the centre of its panel. A bend of the root line
    # of a strut moved the points of a thin laid-out strip out of their rings (POC front strut,
    # place 1.27 at a wet span of 5 mm: circulation 48 m2/s and a strut force of 1.14 MN).
    lay = minipoc[0]
    part = lay.part_names.index(STRUT)
    pitch = math.radians(pitch_deg)
    nodes = np.asarray(lay.lattice_of(part).nodes)
    shallow = float(np.min(depth(pose_of(0.0, 0.0, pitch), nodes[-1])))
    geometry = lay.geometry()
    made = cut(lay, geometry, pose_of(shallow - deep_m, 0.0, pitch))
    assert part in [span.part for span in made.spans]
    place = _place_across(lay, wet_geometry(lay, geometry, made), part)
    np.testing.assert_allclose(place, _place_across(lay, geometry, part), rtol=0.0, atol=0.02)


@pytest.mark.parametrize("below_m", [3e-6, 1e-4, 1e-3])
def test_the_top_end_of_a_strut_near_the_surface_has_no_force_from_its_own_image(minipoc, below_m):
    # Level. The top end line is on the plane, then just below it: the load of a strut goes to zero at
    # the surface (navalhydro1990; hydrofoilhandbook1954vol2 ch. 7, half of an anti-symmetric
    # wing), so the force cannot jump. With the image of the own segment it grew as 1 / depth.
    lay = minipoc[0]
    part = lay.part_names.index(STRUT)
    top = float(np.min(np.asarray(lay.lattice_of(part).nodes)[0, :, 2]))

    def force(height_m):
        return _captive(minipoc, height_m).loads.part_wrench[part, :3]

    on_plane, below = force(top + 1e-6), force(top - below_m)
    print(f"{below_m:.0e} m: on the plane {on_plane} N, below {below} N")
    assert np.linalg.norm(below - on_plane) <= 0.02 * np.linalg.norm(on_plane)
