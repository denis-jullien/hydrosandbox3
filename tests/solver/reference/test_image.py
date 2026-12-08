"""The negative image of all vorticity in the reference engine (free-surface design 5.2, 5.7):
`solver.reference.image`, the image in each reference sum, the engine seam with a pose, the
three new fields of `hs.Solve` and the refusals at build."""

import dataclasses
import math
import re

import numpy as np
import pytest
from built_crafts import typed_minipoc
from helpers import lone_wing, tee

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.project.document import from_document, identity, to_document
from hydrosandbox.sim.engines import EngineRun, ReferenceEngine
from hydrosandbox.sim.simulator import captive_solve, default_wake_length_m, largest_span_m
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.free_wake import node_velocity, wake_nodes
from hydrosandbox.solver.reference.image import image_matrix, imaged
from hydrosandbox.solver.reference.kernels import (
    assemble,
    induced_velocity,
    segment_velocity,
    steady_matrix,
)
from hydrosandbox.solver.reference.loads import (
    _bound_and_wake,
    _from_patch,
    _induced,
    segment_middles,
)
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepFault,
    StepInput,
    right_side,
    step,
)
from hydrosandbox.solver.reference.wake import StepWake
from hydrosandbox.solver.surface import WAKE_ON_PLANE, Pose, depth, mirror, pose_of, reflect

ATTITUDES = {(0, 0): pose_of(0.4, 0.0, 0.0),
             (30, 10): pose_of(0.4, math.radians(30), math.radians(10))}


def _frame(pose):
    """A point `o` on the plane and two unit vectors `e1`, `e2` along the plane."""
    n = pose.down
    e1 = np.cross(n, [0.0, 1.0, 0.0])
    e1 /= np.linalg.norm(e1)
    return -pose.z0_m * n, e1, np.cross(n, e1)


def _at(pose, along, across, deep):
    o, e1, e2 = _frame(pose)
    return o + along * e1 + across * e2 + deep * pose.down


def _elements(pose):
    """The five elements of check I1, each below the plane: (kind, corners, circulation)."""
    a = _at(pose, -0.2, 0.05, 0.3)
    return {
        "horizontal_segment": ("segment", np.array([a, _at(pose, 0.25, 0.05, 0.3)]), 1.0),
        "vertical_segment": ("segment", np.array([_at(pose, 0.1, -0.1, 0.1),
                                                  _at(pose, 0.1, -0.1, 0.5)]), 1.0),
        "ring": ("ring", np.array([_at(pose, 0.0, 0.0, 0.25), _at(pose, 0.0, 0.3, 0.3),
                                   _at(pose, -0.1, 0.3, 0.4), _at(pose, -0.1, 0.0, 0.35)]), 0.7),
        "patch_triangle": ("ring", np.array([_at(pose, 0.05, -0.2, 0.2),
                                             _at(pose, 0.05, -0.1, 0.2),
                                             _at(pose, -0.15, -0.15, 0.25),
                                             _at(pose, -0.15, -0.15, 0.25)]), -1.1),
        "wake_ring": ("wake", np.array([_at(pose, -0.1, 0.0, 0.3), _at(pose, -0.1, 0.2, 0.3),
                                        _at(pose, -0.4, 0.2, 0.35), _at(pose, -0.4, 0.0, 0.35)]),
                      1.3),
    }


def _velocity(kind, corners, gamma):
    """The velocity function `points (P, 3) -> (P, 3)` of one element with the present
    kernels. A wake ring has a core of 0.05 m at points of another part."""
    if kind == "segment":
        return lambda p: gamma * segment_velocity(p, corners[:1], corners[1:]).sum(axis=1)
    if kind == "ring":
        return lambda p: induced_velocity(p, corners[None], [gamma])
    return lambda p: induced_velocity(p, corners[None], [gamma], core_m=np.full((1, 4), 0.05),
                                      point_part=np.ones(len(p), dtype=np.int64),
                                      ring_part=[0])


def velocity_of(element, pose):
    return _velocity(*_elements(pose)[element])


def _plane_points(pose):
    grid = np.linspace(-0.6, 0.6, 7)
    return np.array([_at(pose, s, t, 0.0) for s in grid for t in grid])


@pytest.mark.parametrize("element", ["horizontal_segment", "vertical_segment", "ring",
                                     "patch_triangle", "wake_ring"])
@pytest.mark.parametrize("attitude_deg", [(0, 0), (30, 10)])
def test_i1_horizontal_velocity_is_zero_on_the_plane(element, attitude_deg):
    # young2003 eq. 19: phi = 0 on the plane, so the velocity there is along n.
    pose = ATTITUDES[attitude_deg]
    points_on_plane = _plane_points(pose)
    assert np.max(np.abs(depth(pose, points_on_plane))) < 1e-15
    v = imaged(pose, points_on_plane, velocity_of(element, pose))
    tangential = v - (v @ pose.down)[:, None] * pose.down
    assert np.max(np.abs(tangential)) < 1e-12
    real = velocity_of(element, pose)(points_on_plane)
    assert np.max(np.abs(real - (real @ pose.down)[:, None] * pose.down)) > 1e-3


@pytest.mark.parametrize("element", ["horizontal_segment", "vertical_segment", "ring",
                                     "patch_triangle", "wake_ring"])
@pytest.mark.parametrize("attitude_deg", [(0, 0), (30, 10)])
def test_the_image_is_the_mirrored_element_with_the_same_corner_order_and_circulation(
        element, attitude_deg):
    # 5.2: the image of `imaged` (mirrored target points) is the element with its corners
    # reflected about the plane, the same corner order, the same circulation (and core), at
    # points off the plane, also inside the core of the wake ring.
    pose = ATTITUDES[attitude_deg]
    kind, corners, gamma = _elements(pose)[element]
    rng = np.random.default_rng(7)
    points = np.array([_at(pose, *rng.uniform((-0.6, -0.4, -0.4), (0.6, 0.6, 0.7)))
                       for _ in range(60)])
    middle = 0.5 * (corners[0] + corners[1])
    points = np.vstack((points, middle + 0.01 * _frame(pose)[2], middle + 0.02 * pose.down))
    explicit = _velocity(kind, corners, gamma)(points) + _velocity(
        kind, mirror(pose, corners), gamma)(points)
    scale = float(np.max(np.abs(explicit)))
    np.testing.assert_allclose(imaged(pose, points, _velocity(kind, corners, gamma)), explicit,
                               rtol=0, atol=1e-12 * scale)


def test_vertical_segment_image_turns_over_horizontal_keeps_direction():
    # 5.2: same corner order, same circulation; checked against the closed-form two-line sum.
    pose = ATTITUDES[(30, 10)]
    elements = _elements(pose)
    for name, sign in (("horizontal_segment", 1.0), ("vertical_segment", -1.0)):
        _, (a, b), _ = elements[name]
        image = mirror(pose, np.array([a, b]))
        np.testing.assert_allclose(image[1] - image[0], sign * (b - a), atol=1e-15)
        np.testing.assert_allclose(reflect(pose, [b - a])[0], sign * (b - a), atol=1e-15)
    # The two-line sum of a horizontal line pair: a long horizontal segment at depth h along
    # e1 and its image at -h, same direction. At a point on the plane, a distance s to the side
    # of the line, the two velocities along the plane cancel and the two along n add:
    # |v . n| = 2 (s / r) / (2 pi r) * half / sqrt(half^2 + r^2), r = sqrt(s^2 + h^2).
    h, s, half = 0.3, 0.2, 50.0
    a, b = _at(pose, -half, 0.0, h), _at(pose, half, 0.0, h)
    point = _at(pose, 0.0, s, 0.0)[None]
    v = imaged(pose, point, lambda p: segment_velocity(p, [a], [b]).sum(axis=1))[0]
    _, e1, e2 = _frame(pose)
    r = math.hypot(s, h)
    normal = 2.0 * (s / r) / (2.0 * math.pi * r) * half / math.hypot(half, r)
    np.testing.assert_allclose([v @ e1, v @ e2, abs(v @ pose.down)], [0.0, 0.0, normal],
                               rtol=0, atol=1e-12)


def test_image_matrix_is_the_negative_matrix_seen_from_the_mirror():
    pose = ATTITUDES[(30, 10)]
    craft, mesh = lone_wing(4)
    lay = layout(craft, mesh)
    geo = lay.geometry()
    below = dataclasses.replace(geo, collocation=geo.collocation + 1.0 * pose.down)
    expected = -assemble(mirror(pose, below.collocation), reflect(pose, below.normals),
                         geo.corners)
    np.testing.assert_array_equal(
        image_matrix(pose, below.collocation, below.normals, geo.corners), expected)


def _mirrored_sources(pose, geometry, wake):
    """`geometry` with its bound rings and bound segments mirrored (the targets stay) and
    `wake` with its rings and patch triangles mirrored: the explicit image sources, with the
    same corner order, circulation, cores and parts."""
    junction = dataclasses.replace(wake.junction,
                                   patch_corners=mirror(pose, wake.junction.patch_corners))
    sources = dataclasses.replace(geometry, corners=mirror(pose, geometry.corners),
                                  seg_start=mirror(pose, geometry.seg_start),
                                  seg_end=mirror(pose, geometry.seg_end))
    image = StepWake(mirror(pose, wake.corners), core_m=wake.core_m, part=wake.part,
                     junction=junction, patch_core_m=wake.patch_core_m,
                     patch_part=wake.patch_part)
    return sources, image


def test_each_sum_with_the_image_is_the_sum_of_the_mirrored_sources():
    # 5.2 on a strut-foil T with a junction patch at a tilted pose: the matrix and the steady
    # solve (bound rings, straight wake, patch triangles), the right side (wake rings), the
    # loads (bound, wake, patch) and the free-wake velocity (wake, patch, bound) with the pose
    # equal the same sums with explicit mirrored sources added.
    craft, mesh = tee(0.0, foil_chord_m=0.14, strut_x_m=-0.01, foil_strips=16, strut_strips=8)
    lay = layout(craft, mesh)
    solve = mesh.made_with.with_(engine="reference")
    nu = np.array([6.0, 0.4, 0.3, 0.0, 0.0, 0.0])
    solved = captive_solve(lay, solve, nu, {}, largest_span_m(lay))
    geo, wake, gamma = solved.geometry, solved.wake, solved.gamma
    assert wake.patched and wake.core_m is not None
    pose = pose_of(-0.3, math.radians(10.0), math.radians(5.0))
    assert float(np.min(depth(pose, geo.corners.reshape(-1, 3)))) > 0.0
    sources, image = _mirrored_sources(pose, geo, wake)
    part, te = lay.ring_part, lay.te_ring

    def same(actual, real, image):
        assert float(np.max(np.abs(image))) > 1e-6  # the image part is not empty
        expected = real + image
        scale = max(1.0, float(np.max(np.abs(expected))))
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12 * scale)

    same(steady_matrix(geo, te, wake, point_part=part, pose=pose),
         steady_matrix(geo, te, wake, point_part=part),
         steady_matrix(sources, te, image, point_part=part))
    wake_gamma = gamma[te]
    onset = np.zeros_like(geo.collocation)
    same(right_side(geo, onset, wake, wake_gamma, point_part=part, pose=pose),
         right_side(geo, onset, wake, wake_gamma, point_part=part),
         right_side(geo, onset, image, wake_gamma, point_part=part))
    middle = segment_middles(geo)
    same(_induced(lay, geo, middle, gamma, wake, wake_gamma, 1.0, pose),
         _induced(lay, geo, middle, gamma, wake, wake_gamma, 1.0),
         # The own segments (ruling P9) are skipped at the real middles only: the explicit
         # image sources are not the own segments of a middle.
         _bound_and_wake(lay, sources, middle, gamma, image, wake_gamma, 1.0))
    assert wake.junction is not None and image.junction is not None
    same(_from_patch(lay, middle, gamma, wake.junction, wake, pose),
         _from_patch(lay, middle, gamma, wake.junction, wake),
         _from_patch(lay, middle, gamma, image.junction, image))
    nodes = np.vstack((wake.junction.lead.reshape(-1, 3), wake.corners[:, 2:].reshape(-1, 3)))
    nodes = nodes[np.linalg.norm(nodes, axis=1) < 5.0]
    same(node_velocity(nodes, lay, geo, gamma, wake, wake_gamma, 1.0, pose),
         node_velocity(nodes, lay, geo, gamma, wake, wake_gamma, 1.0),
         node_velocity(nodes, lay, sources, gamma, image, wake_gamma, 1.0))


def _wing():
    craft, mesh = lone_wing(16)
    lay = layout(craft, mesh)
    return craft, mesh, lay, mesh.made_with.with_(engine="reference")


def _lift(out, pose):
    """The lift: the force against the down vector of the pose."""
    return -float(out.loads.total_wrench[:3] @ pose.down)


def test_i2_deep_wing_tends_to_unbounded():
    # Rectangular AR 6 wing, captive, h/c = 20: lift within 0.1 % of free_surface="none". A level
    # case (decision D3): the incidence is the pitch, the earth velocity is horizontal.
    _, _, lay, solve = _wing()
    chord, speed, pitch = 0.1, 6.0, math.radians(4.0)
    nu = speed * np.array([math.cos(pitch), 0.0, math.sin(pitch), 0.0, 0.0, 0.0])
    down = pose_of(0.0, 0.0, pitch).down
    middle = lay.geometry().collocation.mean(axis=0)
    pose = Pose(20.0 * chord - float(down @ middle), down)
    assert abs(float(depth(pose, middle[None])[0]) - 20.0 * chord) < 1e-12
    span = largest_span_m(lay)
    unbounded = captive_solve(lay, solve, nu, {}, span)
    imaged_out = captive_solve(lay, solve.with_(free_surface="image"), nu, {}, span, pose=pose)
    lift, lift_image = _lift(unbounded, pose), _lift(imaged_out, pose)
    difference = abs(lift_image - lift) / abs(lift)
    print(f"I2: lift none {lift:.6f} N, image {lift_image:.6f} N, difference "
          f"{100 * difference:.4f} %")
    assert difference < 1e-3
    assert lift_image != lift


def test_a_deep_march_with_the_image_tends_to_unbounded():
    # The image in the right side, the loads and the free wake of a march: 6 steps of the wing,
    # each node free, 20 chords deep: the lift of each step within 0.1 % of "none".
    _, _, lay, _ = _wing()
    nu = np.array([6.0, 0.0, 0.4, 0.0, 0.0, 0.0])
    pose = Pose(2.0 - 0.45, np.array([0.0, 0.0, 1.0]))
    states = {name: FlowState.start(lay) for name in ("none", "image")}
    for _ in range(6):
        lifts = {}
        for name, state in states.items():
            settings = dataclasses.replace(_wing_settings(math.inf), free_surface=name)
            out = step(lay, settings, state, StepInput(nu, {}, None, pose))
            assert not isinstance(out, StepFault)
            lifts[name] = -float(out.loads.total_wrench[2])
        difference = abs(lifts["image"] - lifts["none"]) / abs(lifts["none"])
        assert 0.0 < difference < 1e-3, lifts
    assert not np.array_equal(states["none"].wake_rows, states["image"].wake_rows)


def _minipoc_engine():
    craft, solve = typed_minipoc()
    solve = solve.with_(engine="reference")
    lay = layout(craft, hs.mesh(craft, solve))
    settings = FlowSettings(dt_s=solve.dt_s, te_fraction=solve.te_fraction,
                            wake_length_m=default_wake_length_m(lay),
                            density_kgm3=solve.density_kgm3, wake_core=solve.wake_core,
                            free_wake_m=solve.free_wake_m)
    return ReferenceEngine(lay, solve, settings, largest_span_m(lay)), lay


def _same_run(first: EngineRun, second: EngineRun):
    for item in dataclasses.fields(EngineRun):
        if item.name == "step_time_s":
            continue
        a, b = getattr(first, item.name), getattr(second, item.name)
        if isinstance(a, np.ndarray):
            assert np.array_equal(a, b), item.name
        elif a is None or isinstance(a, tuple):
            assert a == b, item.name
        else:  # a StripDrag record
            for inner in dataclasses.fields(a):
                assert np.array_equal(getattr(a, inner.name), getattr(b, inner.name))


def test_none_gives_the_same_bits_with_and_without_a_pose():
    # captive_solve and 5 march steps of the MiniPOC, free_surface="none": arrays equal (==).
    engine, _ = _minipoc_engine()
    pose = pose_of(0.1, math.radians(5.0), math.radians(3.0))
    nu = np.array([6.0, 0.1, 0.3, 0.01, 0.02, 0.0])
    _same_run(engine.captive(nu, {}), engine.captive(nu, {}, pose=pose))
    steps = np.tile(nu, (5, 1))
    _same_run(engine.prescribed(steps, [{}] * 5, None, None),
              engine.prescribed(steps, [{}] * 5, None, None, poses=[pose] * 5))
    plain, posed = engine.new_state(), engine.new_state()
    for _ in range(5):
        first, second = engine.step(plain, nu, {}), engine.step(posed, nu, {}, pose=pose)
        assert first.part_wrench is not None and second.part_wrench is not None
        assert first.strip_force_n is not None and second.strip_force_n is not None
        assert np.array_equal(first.part_wrench, second.part_wrench)
        assert np.array_equal(first.strip_force_n, second.strip_force_n)
    assert plain.inverse_key is not None and len(plain.inverse_key) == 3
    assert np.array_equal(plain.gamma, posed.gamma)
    assert np.array_equal(plain.wake_rows, posed.wake_rows)


def _wing_settings(free_wake_m=0.0):
    return FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=1.0, density_kgm3=1025.0,
                        wake_core=1.0, free_wake_m=free_wake_m, free_surface="image")


def test_a_pose_is_needed_with_the_image():
    _, _, lay, solve = _wing()
    nu = np.array([6.0, 0.0, 0.3, 0.0, 0.0, 0.0])
    with pytest.raises(ValueError, match="pose"):
        step(lay, _wing_settings(), FlowState.start(lay), StepInput(nu, {}))
    with pytest.raises(ValueError, match="pose"):
        captive_solve(lay, solve.with_(free_surface="image"), nu, {}, largest_span_m(lay))


def test_the_inverse_key_holds_the_pose_with_the_image():
    _, _, lay, _ = _wing()
    settings = _wing_settings()
    nu = np.array([6.0, 0.0, 0.3, 0.0, 0.0, 0.0])
    near, far = pose_of(-0.1, 0.0, 0.0), pose_of(-0.4, 0.0, 0.0)
    state = FlowState.start(lay)
    inverses = []
    for pose in (near, far, far):
        out = step(lay, settings, state, StepInput(nu, {}, None, pose))
        assert not isinstance(out, StepFault)
        inverses.append(state.inverse)
        assert state.inverse_key is not None and len(state.inverse_key) == 4
        assert np.array_equal(state.inverse_key[3], [pose.z0_m, *pose.down])
    assert not np.array_equal(inverses[1], inverses[0])
    assert inverses[2] is inverses[1]
    key = state.inverse_key
    assert key is not None and len(key) == 4
    for other in (FlowState.from_host_form(*state.host_form()), state.copy()):
        again = other.inverse_key
        assert again is not None and len(again) == 4
        assert np.array_equal(again[3], key[3]) and not np.shares_memory(again[3], key[3])


def test_wake_node_above_the_plane_is_put_on_it_and_counted():
    # 5.7: a free node forced above the plane ends at depth 0; health line has the count. The
    # pose has the nose down by 10 degrees and the body moves along its x, so the wake behind
    # the wing rises to the plane and goes through it.
    _, _, lay, _ = _wing()
    settings = _wing_settings(free_wake_m=math.inf)
    pitch = math.radians(-10.0)
    down = pose_of(0.0, 0.0, pitch).down
    shallow = float(np.min(lay.geometry().corners.reshape(-1, 3) @ down))
    pose = Pose(0.02 - shallow, down)
    nu = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    state = FlowState.start(lay)
    lines = []
    for _ in range(10):
        out = step(lay, settings, state, StepInput(nu, {}, None, pose))
        assert not isinstance(out, StepFault), out.health
        lines.extend(out.health)
    tail = WAKE_ON_PLANE.split("{count} ")[1]
    counted = [int(line.split()[0]) for line in lines if line.endswith(tail)]
    assert counted and max(counted) > 0, lines
    assert state.lead is not None
    nodes = wake_nodes(lay.strip_line, state.wake_rows, state.lead)
    assert float(np.min(depth(pose, nodes))) > -1e-12
    on_plane = np.abs(depth(pose, nodes)) < 1e-12
    assert np.count_nonzero(on_plane) > 0
    assert np.all(np.isfinite(state.gamma))


def test_solve_identity_of_none_is_unchanged():
    # The three new fields stay out of the document and the id when they have their "off"
    # values (free_surface="none", wave_table=None, wave_min_speed_ms=None), as tables=None
    # does: the id of the MiniPOC solve equals its id at eec4ed4 (a literal in the test).
    _, solve = typed_minipoc()
    assert (solve.free_surface, solve.wave_table, solve.wave_min_speed_ms) == ("none", None, None)
    doc = to_document(solve)
    assert not {"free_surface", "wave_table", "wave_min_speed_ms"} & set(doc)
    assert (solve.mesh_id, solve.flow_id, solve.viscous_id, identity(doc)) == (
        "496d91b130bb4407", "1b7617dc16729ecd", "27aebdfc665980d3", "01dcf10a1c8f961c")
    image = solve.with_(free_surface="image", wave_table="/tables/wave.npz",
                        wave_min_speed_ms=1.5)
    assert image.mesh_id == solve.mesh_id and image.viscous_id == solve.viscous_id
    assert image.flow_id != solve.flow_id
    assert solve.with_(wave_min_speed_ms=2.0).flow_id != image.flow_id != solve.flow_id
    back = from_document(to_document(image))
    assert (back.free_surface, back.wave_table, back.wave_min_speed_ms) == (
        "image", "/tables/wave.npz", 1.5)
    assert back.flow_id == image.flow_id


@pytest.mark.parametrize(("name", "value"), [("free_surface", "waves"), ("free_surface", None),
                                             ("wave_table", 3), ("wave_table", ""),
                                             ("wave_min_speed_ms", 0.0),
                                             ("wave_min_speed_ms", "1")])
def test_the_new_solve_fields_are_checked(name, value):
    _, solve = typed_minipoc()
    with pytest.raises(InvalidDefinition, match=name):
        solve.with_(**{name: value})


def test_image_on_warp_is_refused_until_task_4():
    craft, mesh, _, solve = _wing()
    with pytest.raises(InvalidDefinition, match=re.escape(
            'free_surface="image" on the warp engine is not built yet (stage 5 plan task 4)')):
        hs.build(craft, mesh, solve.with_(free_surface="image", engine="warp"))


def test_wave_is_refused_until_built():
    craft, mesh, _, solve = _wing()
    for engine in ("reference", "warp"):
        with pytest.raises(InvalidDefinition, match=re.escape(
                'free_surface="wave" is not built yet (stage 5 plan task 10)')):
            hs.build(craft, mesh, solve.with_(free_surface="wave", engine=engine))
    hs.build(craft, mesh, solve.with_(free_surface="image"))  # the reference image builds
