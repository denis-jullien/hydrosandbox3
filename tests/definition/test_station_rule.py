# tests/definition/test_station_rule.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.shape import BEND_LIMIT_RAD
from hydrosandbox.definition.typed_shape import typed_shape
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.mesh.lattice import lattice
from hydrosandbox.mesh.loft import loft

V = hs.reference_boat(); P = V
X = np.array([1.0, 0.0, 0.0])
N4412 = hs.Airfoil.naca4("4412")
N0012 = hs.Airfoil.naca4("0012")
XC = np.linspace(0.0, 1.0, 11)


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def stage_1a_frame(part, twist):
    """The chord and upper directions of stage 1a: -X turned by the twist about the one span
    direction s of the part, and u = unit(c x s)."""
    edges = np.array([section.le_m for section in part.sections])
    s = unit(edges[-1] - edges[0])
    aft = -X
    c = aft * np.cos(twist) + np.cross(s, aft) * np.sin(twist) + s * (s @ aft) * (1.0 - np.cos(twist))
    return c, unit(np.cross(c, s))


def v_foil(h=0.4, a_deg=30.0):
    a = np.radians(a_deg)
    return hs.Foil("v_foil", sections=(
        hs.Section((0.0, -h * np.cos(a), h * np.sin(a)), 0.12, N4412),
        hs.Section((0.0, 0.0, 0.0), 0.12, N4412),
        hs.Section((0.0, h * np.cos(a), h * np.sin(a)), 0.12, N4412),
    ))


def test_a_straight_part_keeps_its_stage_1a_nodes():
    for part in (P.part("front_foil", hs.Foil), P.part("rudder", hs.Strut)):
        nodes, _ = part.shape.mean_surface(part.shape.stations, XC)
        for k, section in enumerate(part.sections):
            c, u = stage_1a_frame(part, section.twist_rad)
            camber = section.airfoil.camber(XC)
            old = np.array(section.le_m) + section.chord_m * (XC[:, None] * c + camber[:, None] * u)
            assert np.allclose(nodes[k], old, rtol=0.0, atol=1e-9), (part.name, k)


def test_the_four_lattices_of_the_reference_boat_keep_their_stage_1a_nodes():
    # The rule of stage 1a: E + ch (x c + camber u), with E, ch and the twist linear in eta and
    # the airfoil of the nearer section. Each part of the reference boat has one airfoil.
    for part in V.lifting_parts():
        lat = lattice(part, hs.PartMesh(chordwise=4))
        stations = part.shape.stations
        edges = np.array([section.le_m for section in part.sections])
        chords = np.array([section.chord_m for section in part.sections])
        twists = np.array([section.twist_rad for section in part.sections])
        edge = np.stack([np.interp(lat.eta, stations, edges[:, i]) for i in range(3)], axis=1)
        chord = np.interp(lat.eta, stations, chords)
        twist = np.interp(lat.eta, stations, twists)
        camber = part.sections[0].airfoil.camber(lat.x_over_c)
        for i in range(lat.eta.size):
            c, u = stage_1a_frame(part, twist[i])
            old = edge[i] + chord[i] * (lat.x_over_c[:, None] * c + camber[:, None] * u)
            assert np.allclose(lat.nodes[i], old, rtol=0.0, atol=1e-12), (part.name, i)


def test_a_v_foil_has_its_camber_normal_to_each_half():
    a = np.radians(30.0)
    foil = v_foil()
    frames = typed_shape(foil).frames
    assert np.allclose(frames.sigma, [1.0, 1.0 / np.cos(a), 1.0], rtol=0.0, atol=1e-12)
    nodes, _ = foil.shape.mean_surface(np.array([0.25, 0.5, 0.75]), XC)
    assert np.allclose(nodes[1, :, 1], 0.0, rtol=0.0, atol=1e-9)
    edges = np.array([section.le_m for section in foil.sections])
    for row, half in ((0, 0), (2, 1)):                          # eta 0.25 and 0.75
        lateral = unit((edges[half + 1] - edges[half]) * np.array([0.0, 1.0, 1.0]))
        n = unit(np.cross(-X, lateral))
        edge = 0.5 * (edges[half] + edges[half + 1])             # eta 0.25 and 0.75: mid segment
        height = (nodes[row] - (edge + 0.12 * XC[:, None] * -X)) @ n
        assert np.allclose(height, 0.12 * N4412.camber(XC), rtol=0.0, atol=1e-9), half


def test_two_airfoils_blend_along_the_segment():
    part = hs.Foil("blend", sections=(hs.Section((0.0, 0.0, 0.0), 0.12, N4412),
                                      hs.Section((0.0, 0.5, 0.0), 0.12, N0012)))
    nodes, upper = part.shape.mean_surface(np.array([0.25, 0.5]), XC)
    assert np.allclose(upper, [[0.0, 0.0, -1.0], [0.0, 0.0, -1.0]], rtol=0.0, atol=1e-12)
    camber = 0.12 * N4412.camber(XC)
    assert np.allclose(-nodes[1, :, 2], 0.5 * camber, rtol=0.0, atol=1e-9)     # upper side is -z
    assert np.allclose(-nodes[0, :, 2], 0.75 * camber, rtol=0.0, atol=1e-9)
    L = loft(part, eta=[0.0, 0.5 - 1e-6, 0.5 + 1e-6, 1.0])
    loops = L.points.reshape(4, -1, 3)
    # The two loops are 2e-6 x 0.5 m = 1e-6 m apart along y by construction: the step is the
    # distance in the section plane (x, z).
    assert np.allclose(loops[2, :, 1] - loops[1, :, 1], 1e-6, rtol=0.0, atol=1e-12)
    assert np.max(np.linalg.norm(loops[2][:, [0, 2]] - loops[1][:, [0, 2]], axis=-1)) < 1e-6


def test_twist_is_an_angle_in_the_section_plane():
    a = np.radians(30.0)
    strut = hs.Strut("raked", sections=(hs.Section((0.0, 0.0, 0.0), 0.10, N0012, twist_rad=0.05),
                                        hs.Section((-0.45 * np.tan(a), 0.0, 0.45), 0.10, N0012,
                                                   twist_rad=0.05)))
    frames = typed_shape(strut).frames
    for k in range(2):
        assert np.allclose(frames.c()[k], [-np.cos(0.05), -np.sin(0.05), 0.0], rtol=0.0, atol=1e-12)


def test_a_swept_foil_has_streamwise_sections():
    frames = typed_shape(P.part("front_foil", hs.Foil)).frames
    assert np.allclose(frames.u(), [[0.0, 0.0, -1.0]] * 3, rtol=0.0, atol=1e-12)
    assert np.allclose(frames.sigma, 1.0, rtol=0.0, atol=1e-12)


def test_a_winglet_corner_is_a_mitre():
    winglet = hs.Foil("winglet", sections=(hs.Section((0.0, 0.0, 0.0), 0.10, N0012),
                                           hs.Section((0.0, 0.4, 0.0), 0.10, N0012),
                                           hs.Section((0.0, 0.4, -0.1), 0.10, N0012)))
    frames = typed_shape(winglet).frames
    assert np.isclose(frames.sigma[1], np.sqrt(2.0), rtol=0.0, atol=1e-12)
    assert np.allclose(frames.u()[1], np.array([0.0, -1.0, -1.0]) / np.sqrt(2.0), rtol=0.0, atol=1e-12)


def test_a_fold_and_a_segment_along_x_are_refused():
    folded = hs.Foil("folded", sections=tuple(hs.Section((0.0, y, 0.45), 0.10, N0012)
                                              for y in (-0.4, 0.4, 0.0)))
    with pytest.raises(InvalidDefinition, match=r"bend.*test_station_rule.py") as caught:
        _ = typed_shape(folded).frames
    assert caught.value.data["section"] == 1
    along = hs.Strut("along", sections=(hs.Section((0.0, 0.0, 0.45), 0.10, N0012),
                                        hs.Section((-0.2, 0.0, 0.45), 0.10, N0012)))
    with pytest.raises(InvalidDefinition, match=r"sections 0 and 1: .*along x.*test_station_rule.py"):
        _ = typed_shape(along).frames


def test_the_loft_of_a_v_foil_is_closed_and_meets_at_the_root():
    L = loft(v_foil())
    assert L.volume_m3() > 0.0
    edges = {}
    for face in list(L.quads) + list(L.tris):
        for p, q in zip(face, np.roll(face, -1)):
            edges[(min(p, q), max(p, q))] = edges.get((min(p, q), max(p, q)), 0) + 1
    assert set(edges.values()) == {2}
    loops = L.points.reshape(3, -1, 3)
    assert np.allclose(loops[1, :, 1], 0.0, rtol=0.0, atol=1e-12)


def test_the_surface_joins_the_two_sides_at_the_leading_edge():
    upper, lower = v_foil().shape.surface(np.array([0.0, 0.3, 0.5]), np.linspace(0.0, 1.0, 21))
    assert upper.shape == lower.shape == (3, 21, 3)
    assert np.array_equal(upper[:, 0], lower[:, 0])
    assert (np.sum((upper[:, 1:-1] - lower[:, 1:-1]) ** 2, axis=-1) > 0.0).all()


def test_the_frames_are_read_only():
    frames = typed_shape(v_foil()).frames
    assert frames.lateral.shape == (2, 3) and frames.m.shape == (3, 3)
    for name in ("edge", "chord_m", "twist_rad", "m", "u0", "sigma", "kappa", "lateral"):
        with pytest.raises(ValueError, match="read-only"):
            getattr(frames, name)[...] = 0


def bent(degrees):
    b = np.radians(degrees)
    return hs.Foil("bent", sections=(hs.Section((0.0, 0.0, 0.0), 0.10, N0012),
                                     hs.Section((0.0, 0.4, 0.0), 0.10, N0012),
                                     hs.Section((0.0, 0.4 + 0.2 * np.cos(b), -0.2 * np.sin(b)), 0.10, N0012)))


def test_the_bend_limit_is_135_degrees():
    assert np.isclose(BEND_LIMIT_RAD, np.radians(135.0), rtol=0.0, atol=1e-15)
    frames = typed_shape(bent(130.0)).frames
    assert np.isclose(frames.sigma[1], 1.0 / np.cos(np.radians(65.0)), rtol=0.0, atol=1e-12)
    with pytest.raises(InvalidDefinition, match=r"section 1: the part bends by 140 degrees.*bend limit of 135 degrees") as caught:
        lattice(bent(140.0), hs.PartMesh(chordwise=4))
    assert caught.value.data["bend_rad"] == pytest.approx(np.radians(140.0), rel=0.0, abs=1e-12)
    with pytest.raises(InvalidDefinition, match="bends by 140 degrees"):
        loft(bent(140.0))


def test_eta_and_the_chordwise_parameter_out_of_0_1_are_refused():
    foil = v_foil()
    with pytest.raises(InvalidDefinition, match=r"eta must be .* in \[0, 1\].*test_station_rule.py"):
        foil.shape.mean_surface(np.array([0.0, 1.5]), XC)
    with pytest.raises(InvalidDefinition, match=r"x_over_c must be"):
        foil.shape.mean_surface(np.array([0.0, 1.0]), np.array([-0.1, 0.5]))
    with pytest.raises(InvalidDefinition, match=r"s must be"):
        foil.shape.surface(np.array([0.0, 1.0]), np.array([[0.0, 1.0]]))



# Added in fix round 1: twist before the mitre and x shear at a swept bend. Each half of a V is
# the prism of its own section: the vector from the root curve to the tip curve is along the
# segment, for each point of the two surfaces.

def v_part(sweep_m=0.0, twist=0.0, h=0.4, a_deg=30.0):
    a = np.radians(a_deg)
    return hs.Foil("v", sections=(
        hs.Section((-sweep_m, -h * np.cos(a), h * np.sin(a)), 0.12, N4412, twist_rad=twist),
        hs.Section((0.0, 0.0, 0.0), 0.12, N4412, twist_rad=twist),
        hs.Section((-sweep_m, h * np.cos(a), h * np.sin(a)), 0.12, N4412, twist_rad=twist),
    ))


def prism_departure(part):
    """The largest distance, over the chord, of a station-to-station vector of the upper and the
    lower surface (41 chordwise stations) from the direction of its segment."""
    upper, lower = part.shape.surface(part.shape.stations, np.linspace(0.0, 1.0, 41))
    edges = np.array([section.le_m for section in part.sections])
    worst = 0.0
    for k in range(len(edges) - 1):
        along = unit(edges[k + 1] - edges[k])
        chord = part.sections[k].chord_m
        for surface in (upper, lower):
            off = np.linalg.norm(np.cross(surface[k + 1] - surface[k], along), axis=-1) / chord
            worst = max(worst, float(off.max()))
    return worst


def test_each_half_of_a_swept_v_is_the_prism_of_its_section():
    part = v_part(sweep_m=0.15)
    frames = typed_shape(part).frames
    assert np.isclose(frames.kappa[1], -0.216506, rtol=0.0, atol=1e-6)
    assert frames.kappa[0] == 0.0 and frames.kappa[2] == 0.0
    assert prism_departure(part) < 1e-12


def test_each_half_of_a_swept_twisted_v_is_the_prism_of_its_section():
    assert prism_departure(v_part(sweep_m=0.15, twist=0.05)) < 1e-12


def test_each_half_of_a_twisted_v_is_the_prism_of_its_section():
    assert prism_departure(v_part(twist=0.05)) < 1e-12


def test_a_straight_twisted_part_is_e_plus_ch_x_c_plus_y_u():
    part = hs.Foil("twisted", sections=(
        hs.Section((-0.05, -0.4, 0.45), 0.10, N4412, twist_rad=0.02),
        hs.Section((0.0, 0.0, 0.45), 0.14, N4412, twist_rad=0.03),
        hs.Section((-0.05, 0.4, 0.45), 0.10, N4412, twist_rad=-0.01),
    ))
    frames = typed_shape(part).frames
    assert np.allclose(frames.kappa, 0.0, rtol=0.0, atol=1e-15)
    s = np.linspace(0.0, 1.0, 21)
    nodes, _ = part.shape.mean_surface(part.shape.stations, XC)
    upper, lower = part.shape.surface(part.shape.stations, s)
    for k, section in enumerate(part.sections):
        c, u = stage_1a_frame(part, section.twist_rad)
        assert np.allclose(frames.c()[k], c, rtol=0.0, atol=1e-15)
        assert np.allclose(frames.u()[k], u, rtol=0.0, atol=1e-15)
        edge, chord, airfoil = np.array(section.le_m), section.chord_m, section.airfoil
        camber = airfoil.camber(XC)
        assert np.allclose(nodes[k], edge + chord * (XC[:, None] * c + camber[:, None] * u),
                           rtol=0.0, atol=1e-12)
        x = s + airfoil.upper[0][0] * (1.0 - s)
        for points, y in ((upper, airfoil.surface(x, "upper")), (lower, airfoil.surface(x, "lower"))):
            assert np.allclose(points[k], edge + chord * (x[:, None] * c + y[:, None] * u),
                               rtol=0.0, atol=1e-12)


def test_a_swept_winglet_corner_is_off_a_prism_by_the_stated_limit():
    # Wing and winglet both swept aft (tan 0.125): the two sides do not mirror in the section
    # plane of the corner, so one flat station curve cannot be the section of both sides. The
    # rule states the limit: each point moves along x by up to
    # 0.5 tan(bend / 2) |tan(sweep_in) + tan(sweep_out)| |b|max chord, and its distance from the
    # prism, normal to the side, is that times cos(sweep). Here 0.5 x 1 x 0.25 x 0.0988 x 0.992
    # = 1.225e-2 chord. Mirrored sweeps give 0. An imported part has no such error at its
    # stations: the importer stores each cut with the inverse of the rule.
    winglet = hs.Foil("winglet", sections=(hs.Section((0.05, 0.0, 0.0), 0.12, N4412),
                                           hs.Section((0.0, 0.4, 0.0), 0.12, N4412),
                                           hs.Section((-0.05, 0.4, -0.4), 0.12, N4412)))
    frames = typed_shape(winglet).frames
    assert np.isclose(frames.kappa[1], 0.0, rtol=0.0, atol=1e-15)
    assert 1.0e-2 < prism_departure(winglet) < 1.5e-2


# The module-level objects that change, each with its reason. Any other one fails the test below.
STATED_HOLDERS = {
    # The two memory holders of design 6.7 ("the holder in memory"):
    "hydrosandbox.cad.solid_file._MEMORY": "the kept reads and cuts of the solid kind, for at "
    "most KEPT_FILES STEP files, and its one open kernel session",
    "hydrosandbox.importers.foil_file._parsed": "the read of a .foil file, kept by the SHA-256 "
    "of its bytes, for at most KEPT_FILES files (functools.lru_cache)",
    # Six caches of a function that reads no craft:
    "hydrosandbox._blas._controller": "the handle of the BLAS library of NumPy, looked for one "
    "time (functools.cache; no argument: one value; it sets a thread count, it is not a result)",
    "hydrosandbox.axes.turn_of": "the index and the sign of each body axis of three axis words "
    "(functools.cache; 24 rotations at most: a refusal is not kept)",
    "hydrosandbox.solver.device.runtime._warp": "the Warp module, started one time "
    "(functools.cache)",
    "hydrosandbox.solver.device.runtime._driver": "the release of the NVIDIA driver, read one "
    "time in a process (functools.cache; no argument: one value; it enters the platform text "
    "of a key, not a result)",
    "hydrosandbox.solver.bodies.body_of": "the solved panels of a pod of the given stations, "
    "read-only (functools.lru_cache, 16 at most; the two pods of a boat are one body)",
    "hydrosandbox.solver.wave_kernel._graded": "the Gauss-Legendre nodes and weights of the "
    "graded panel for each count n (functools.cache; a few counts; stage 5 task 8; not changed "
    "here: wave_kernel.py is in the table key)",
    # Two weak holders of the wave table (final fix wave of stage 5, items 3 and 4):
    "hydrosandbox.solver.wave_table._SHARED": "the read-only host wave table of each file, by "
    "path, mtime and size; weak so a table that no simulator holds goes (626 MB); no craft state",
    "hydrosandbox.solver.device.surface._TABLES": "the device wave table of each table key and "
    "device; weak so a table that no engine holds goes from the GPU (626 MB); no craft state",
}


def test_no_module_of_the_package_holds_a_writable_array_or_container():
    # No global state: no module-level object that can change. Widened in the fix wave of 1b
    # from arrays to dict, list, set and bytearray objects, and in the studio plan (task 4, fix
    # 1) to each mutable mapping, sequence and set of `collections.abc` and the weak containers
    # of `weakref`. The names of Python (`__all__`, `__builtins__`) are not state of the package.
    # Widened in the final wave of stage 3 (design review m5): an instance of a class of the
    # package whose fields hold a container, and a function with a cache (`cache_info`), are
    # state too; only the nine of `STATED_HOLDERS` are allowed.
    import importlib
    import pkgutil
    import types
    import weakref
    from collections.abc import MutableMapping, MutableSequence, MutableSet

    import hydrosandbox
    containers = (dict, list, set, bytearray, MutableMapping, MutableSequence, MutableSet,
                  weakref.WeakValueDictionary, weakref.WeakKeyDictionary, weakref.WeakSet)

    def fields(value: object) -> list[object]:
        held = list(getattr(value, "__dict__", {}).values())
        return held + [getattr(value, slot) for slot in getattr(type(value), "__slots__", ())
                       if isinstance(slot, str) and hasattr(value, slot)]

    writable = []
    holders = []
    for info in pkgutil.walk_packages(hydrosandbox.__path__, "hydrosandbox."):
        module = importlib.import_module(info.name)
        writable += [f"{info.name}.{name}" for name, value in vars(module).items()
                     if isinstance(value, np.ndarray) and value.flags.writeable]
        writable += [f"{info.name}.{name}" for name, value in vars(module).items()
                     if not name.startswith("__") and isinstance(value, containers)]
        for name, value in vars(module).items():
            cached = (hasattr(value, "cache_info")
                      and getattr(value, "__module__", None) == info.name)
            instance = (not isinstance(value, type | types.ModuleType | types.FunctionType)
                        and type(value).__module__.startswith("hydrosandbox")
                        and any(isinstance(item, containers) for item in fields(value)))
            if not name.startswith("__") and (cached or instance):
                holders.append(f"{info.name}.{name}")
    assert writable == []
    assert sorted(holders) == sorted(STATED_HOLDERS)



def x_shift(part):
    """The largest move along x, over the chord, that puts a point of the upper or the lower
    surface (41 chordwise stations) of the tip curve of a segment on the line from the point of
    the root curve along the segment."""
    upper, lower = part.shape.surface(part.shape.stations, np.linspace(0.0, 1.0, 41))
    edges = np.array([section.le_m for section in part.sections])
    worst = 0.0
    for k in range(len(edges) - 1):
        d = edges[k + 1] - edges[k]
        across = d * np.array([0.0, 1.0, 1.0])
        for surface in (upper, lower):
            v = surface[k + 1] - surface[k]
            ratio = (v @ across) / (across @ across)
            assert np.allclose(np.cross(v * np.array([0.0, 1.0, 1.0]), across), 0.0, atol=1e-15)
            shift = v[:, 0] - ratio * d[0]
            worst = max(worst, float(np.abs(shift).max()) / part.sections[k].chord_m)
    return worst


def test_the_limit_of_the_rule_at_a_swept_corner_is_the_stated_formula():
    # A 90 degree winglet, wing and winglet both swept 30 degrees aft, NACA 4412, same chord, no
    # twist. |b|max is the largest |y| of the upper and the lower surface at the 41 chordwise
    # stations of the check (with no twist b = y).
    tan30 = np.tan(np.radians(30.0))
    winglet = hs.Foil("winglet", sections=(
        hs.Section((0.0, 0.0, 0.0), 0.12, N4412),
        hs.Section((-0.4 * tan30, 0.4, 0.0), 0.12, N4412),
        hs.Section((-0.8 * tan30, 0.4, -0.4), 0.12, N4412),
    ))
    s = np.linspace(0.0, 1.0, 41)
    x = s + N4412.upper[0][0] * (1.0 - s)
    b_max = max(np.abs(N4412.surface(x, "upper")).max(), np.abs(N4412.surface(x, "lower")).max())
    formula = 0.5 * np.tan(np.radians(45.0)) * (tan30 + tan30) * b_max
    assert abs(x_shift(winglet) / formula - 1.0) < 0.05
    departure = prism_departure(winglet)
    assert abs(departure / (formula * np.cos(np.radians(30.0))) - 1.0) < 0.05
    assert 4.5e-2 < departure < 5.3e-2


def test_station_frames_at_leading_edges_are_the_frames_of_a_part_with_those_edges():
    # Ruling X22 of the fix rounds of Task 8: the frames of the station rule depend on the
    # leading edges only (`station_frames`, read by the strip sections of the solid kind).
    from hydrosandbox.definition.typed_shape import station_frames

    swept = hs.Foil("swept", (hs.Section((0.0, -0.3, 0.05), 0.12, N4412, 0.02),
                              hs.Section((0.02, 0.0, 0.0), 0.15, N0012),
                              hs.Section((-0.1, 0.3, 0.05), 0.09, N4412, -0.03)))
    edges = np.array([section.le_m for section in swept.sections])
    made = station_frames(edges, kind="foil", name="swept", declared_at="test")
    frames = typed_shape(swept).frames
    for name in ("m", "u0", "sigma", "kappa", "lateral"):
        np.testing.assert_array_equal(getattr(made, name), getattr(frames, name), err_msg=name)
    with pytest.raises(InvalidDefinition, match="kind="):
        station_frames(edges, kind="pod", name="swept", declared_at="test")
