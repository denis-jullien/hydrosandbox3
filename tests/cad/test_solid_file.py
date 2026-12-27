"""The solid kind (stage 3, Task 8): `hs.SolidFile`, the exact shape `SolidShape`, the blend
`SolidBlend`, the kept results, on the made wings of `conftest.solid_files`.

The bounds come from measured numbers (the report of Task 8 gives them):

- a cut against the made section: largest distance 2.67e-6 m at the root chord 0.12 m (four
  places). The cut has about 200 points and the airfoil is linear between them; the made wire
  is an interpolating spline through 201 points of the formula. Bound 5e-6 m: about two times
  the measured value.
"""

import dataclasses
import math
import pickle
import shutil

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.axes import has_mark
from hydrosandbox.cad import open_step, solid_file
from hydrosandbox.cad.session import CadSession
from hydrosandbox.cad.solid_file import SolidBlend, SolidShape, SolidSource
from hydrosandbox.definition.parts import flap_range
from hydrosandbox.definition.source import is_turned
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.store import Store
from tests.cad.conftest import (
    AXES,
    DROOP_DEG,
    DROOP_Y,
    KINK_Y,
    NACA_4412,
    NOTCH_Y,
    SOLID_CODE,
    TAPERED,
    V_HALF,
)

CUT_BOUND_M = 5e-6
"""The largest distance of a cut point from the made section (module docstring)."""

# "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
SOLVE = hs.Solve(dt_s=0.005, reference_speed_ms=4.0, speed_range_ms=(3.0, 5.0),
                 engine="reference", free_surface="none")
BODY = hs.Body(10.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)))


def _wing(files, name="tapered", placement=AXES, part="wing"):
    return hs.SolidFile(files[name], placement).foil(part, f"{name} wing")


def _delta(before):
    after = solid_file.kernel_counts()
    return {key: after[key] - before[key] for key in after}


def _made_section(y):
    """The dense made section of the "tapered" wing at body y: the leading edge and the chord
    linear in y, the NACA formula with 2001 points a side (x, z)."""
    (e0, c0), (e1, c1) = TAPERED
    t = (y - e0[1]) / (e1[1] - e0[1])
    le = (1 - t) * np.array(e0) + t * np.array(e1)
    chord = (1 - t) * c0 + t * c1
    airfoil = hs.Airfoil.naca4(SOLID_CODE, n=2001)
    loop = np.vstack([np.array(airfoil.upper)[::-1], np.array(airfoil.lower)[1:]])
    return le[[0, 2]] + chord * np.column_stack([-loop[:, 0], -loop[:, 1]])


def _to_polyline(points, line):
    """The distance of each 2-D point to the polyline `line`."""
    p, d = line[:-1], np.diff(line, axis=0)
    w = np.clip(np.einsum("ijk,jk->ij", points[:, None, :] - p[None], d) / np.sum(d * d, axis=1),
                0.0, 1.0)
    near = p[None] + w[:, :, None] * d[None]
    return np.min(np.linalg.norm(near - points[:, None, :], axis=2), axis=1)


@pytest.fixture(scope="module")
def tapered(solid_files):
    return _wing(solid_files)


# The exact shape


def test_a_cut_at_an_eta_is_the_made_section_within_the_kernel_tolerance(tapered):
    shape = tapered.shape
    assert isinstance(shape, SolidShape) and not shape.ruled
    s = np.linspace(0.0, 1.0, 101)
    for eta in (0.0, 0.37, 0.81, 1.0):
        upper, lower = shape.surface([eta], s)
        points = np.vstack([upper[0], lower[0]])
        # the plane of the cut is normal to the span axis (body y)
        assert np.ptp(points[:, 1]) == 0.0
        distance = _to_polyline(points[:, [0, 2]], _made_section(float(points[0, 1])))
        assert distance.max() < CUT_BOUND_M, (eta, distance.max())
        station = shape.station(eta)
        assert station.lateral.tolist() == [0.0, 1.0, 0.0] and station.eta == eta
    # the airfoil of a cut is the cut of the formula: the thickness within 1e-4 of the chord
    x = np.linspace(0.02, 0.98, 200)
    made = hs.Airfoil.naca4(SOLID_CODE, n=401)
    assert np.max(np.abs(shape.airfoil(0.5).thickness(x) - made.thickness(x))) < 1e-4


def test_eta_is_the_arc_length_of_the_leading_edge_line_of_the_first_set(tapered):
    shape = tapered.shape
    assert shape.stations.size == solid_file.FIRST_CUTS
    edges = np.array([shape.station(float(eta)).le_m for eta in shape.stations])
    lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
    assert shape.length_m == pytest.approx(float(np.sum(lengths)), rel=1e-15)
    np.testing.assert_allclose(shape.stations[1:], np.cumsum(lengths) / np.sum(lengths),
                               rtol=0, atol=1e-15)
    # The made leading-edge line is straight: each leading edge is on the line of the two end
    # leading edges, at its eta (the cut finds its leading edge among the points of the kernel:
    # within 1e-6 m).
    for eta in (0.1, 0.37, 0.5, 0.93):
        expected = (1 - eta) * edges[0] + eta * edges[-1]
        np.testing.assert_allclose(shape.station(eta).le_m, expected, rtol=0, atol=1e-6)
    # the end cuts are END_INSET of the span inside the ends of the box
    span = 2 * 0.2
    assert edges[0][1] == pytest.approx(-0.2 + solid_file.END_INSET * span, abs=1e-6)
    assert edges[-1][1] == pytest.approx(0.2 - solid_file.END_INSET * span, abs=1e-6)
    assert shape.eta_at(float(edges[3][1])) == pytest.approx(float(shape.stations[3]), abs=1e-15)
    assert shape.coordinate_at(0.0) == edges[0][1]


def test_the_exact_shape_has_one_element_no_break_no_corner_and_runs_of_the_first_set(tapered):
    shape = tapered.shape
    assert shape.elements == (hs.Element("wing", 0.0, 1.0),) and shape.breaks == ()
    assert shape.corners == ()
    runs = shape.airfoils
    assert len(runs) == solid_file.FIRST_CUTS - 1
    assert runs[0].eta_from == 0.0 and runs[-1].eta_to == 1.0 and not runs[0].step


# Kept results


def test_a_kept_cut_is_not_made_again_in_one_process_and_from_a_store(solid_files, tmp_path):
    solid_file.forget()
    before = solid_file.kernel_counts()
    one = _wing(solid_files)
    one.shape.station(0.37)
    made = _delta(before)
    assert made == {"open": 1, "read": 1, "cut": solid_file.FIRST_CUTS + 1, "blend": 0}
    # a second file object and part: nothing is made again
    before = solid_file.kernel_counts()
    two = _wing(solid_files)
    two.shape.station(0.37)
    assert two.shape is not one.shape
    assert _delta(before) == {"open": 0, "read": 0, "cut": 0, "blend": 0}
    # a mesh with a store keeps the read, the cuts and the blend on disk; a second store object
    # on the same folder with an empty memory (a second process) opens nothing
    craft = hs.Craft("c", [one], body=BODY)
    hs.mesh(craft, SOLVE, store=Store(tmp_path))
    solid_file.forget()
    before = solid_file.kernel_counts()
    again = _wing(solid_files)
    first = hs.mesh(hs.Craft("c", [again], body=BODY), SOLVE, store=Store(tmp_path))
    assert _delta(before) == {"open": 0, "read": 0, "cut": 0, "blend": 0}
    assert isinstance(first.shape_of(again), SolidBlend)
    for kind in ("solid_read", "solid_cut", "solid_blend"):
        assert list((tmp_path / kind).glob("*.npz")), kind


_CRAFT_FILE = '''import hydrosandbox as hs


def craft(p):
    del p
    # the file axes: x forward, y to port, z up; the craft file uses them
    file = hs.SolidFile("assets/wing.step", hs.Placement((0.0, -0.2, 0.0), unit="mm"))
    body = hs.Body(10.0, (0.0, 0.0, 0.0), inertia_cg_kgm2=((1.0, 0, 0), (0, 1.0, 0), (0, 0, 1.0)))
    return hs.Craft("w", [file.foil("wing", "tapered wing")], body=body,
                    axes=hs.Axes(forward="+x", starboard="-y", down="-z"))


def solve(p):
    del p
    return hs.Solve(dt_s=0.005, reference_speed_ms=4.0, speed_range_ms=(3.0, 5.0))
'''


def test_a_saved_solid_project_meshes_from_a_full_store_with_no_step_file(solid_files, tmp_path):
    # Case (a) of ruling X27: the read, the cuts, the strip sections and the blend are kept by
    # the SHA-256 of the file (in the saved craft), so a full store needs no STEP file. With no
    # store the first cut needs the file: the refusal names the folder that it tried.
    folder = tmp_path / "craft"
    (folder / "assets").mkdir(parents=True)
    shutil.copy(solid_files["tapered"], folder / "assets" / "wing.step")
    (folder / "wing.py").write_text(_CRAFT_FILE)
    loaded = hs.load(folder / "wing.py")
    assert loaded.solve is not None
    hs.Project(loaded.craft, loaded.solve).save(folder / "project")
    store = Store(tmp_path / "kept")
    project = hs.Project.load(folder / "project")
    first = hs.mesh(project.craft, project.solve, store=store)
    (folder / "assets" / "wing.step").unlink()
    solid_file.forget()
    before = solid_file.kernel_counts()
    again = hs.Project.load(folder / "project")
    assert again.craft.id == loaded.craft.id
    # A new store object on the same folder (a second process): the store of the first mesh
    # holds that mesh in its memory (stage 4, Task 2) and gives it back with no read of a cut.
    made = hs.mesh(again.craft, again.solve, store=Store(tmp_path / "kept"))
    assert made is not first
    assert _delta(before) == {"open": 0, "read": 0, "cut": 0, "blend": 0}
    assert made.report.passed
    np.testing.assert_array_equal(made.of(again.craft.part("wing", hs.Foil)).nodes,
                                  first.of(project.craft.part("wing", hs.Foil)).nodes)
    solid_file.forget()
    with pytest.raises(hs.InvalidDefinition, match="there is no file") as caught:
        hs.mesh(again.craft, again.solve)
    text = caught.value.message
    assert f"'assets/wing.step' of the craft was read from {folder}." in text
    assert "files_from=" in text


def test_lattice_cuts_with_a_span_m_flap_and_a_store_cut_nothing_the_second_time(solid_files,
                                                                                  tmp_path):
    # Case (b) of ruling X27: the flap range of `span_m` reads the first set of the exact shape;
    # in the "lattice" mode with a store, a second mesh after `forget` does no kernel work.
    flap = hs.Flap("f", 0.7, span_m={"wing": (0.0, 0.1)}, limits_deg=(-10.0, 10.0))
    solve = SOLVE.with_(solid_cuts="lattice")

    def craft():
        file = hs.SolidFile(solid_files["tapered"], AXES)
        return hs.Craft("c", [file.foil("wing", "tapered wing", flaps=(flap,))], body=BODY)

    solid_file.forget()
    first = hs.mesh(craft(), solve, store=Store(tmp_path))
    assert first.report.passed
    solid_file.forget()
    before = solid_file.kernel_counts()
    second = craft()
    made = hs.mesh(second, solve, store=Store(tmp_path))
    assert _delta(before) == {"open": 0, "read": 0, "cut": 0, "blend": 0}
    assert type(made.shape_of(second.part("wing", hs.Foil))) is SolidShape
    np.testing.assert_array_equal(made.of(second.part("wing", hs.Foil)).nodes,
                                  first.of(second.part("wing", hs.Foil)).nodes)


def test_a_changed_byte_of_the_file_makes_new_cuts(solid_files, tmp_path):
    copy = tmp_path / "tapered.step"
    shutil.copy(solid_files["tapered"], copy)
    text = copy.read_text()
    assert "FILE_DESCRIPTION(('Open CASCADE Model'" in text
    copy.write_text(text.replace("Open CASCADE Model", "Open CASCADE Model2", 1))
    _wing(solid_files).shape.station(0.37)  # kept
    before = solid_file.kernel_counts()
    changed = hs.SolidFile(copy, AXES).foil("wing", "tapered wing")
    assert changed.source is not None and changed.source.sha256 != hs.SolidFile(
        solid_files["tapered"], AXES).sha256
    changed.shape.station(0.37)
    assert _delta(before) == {"open": 1, "read": 1, "cut": solid_file.FIRST_CUTS + 1, "blend": 0}


def test_a_moved_placement_makes_no_new_cut_and_moves_the_shape(solid_files):
    one = _wing(solid_files)
    blend_one = one.shape.sampled(SOLVE.sampling)
    # The cuts that this test reads, made here: the test does not use the cuts that another test
    # left in the memory of the process (it passes alone and in each order).
    for eta in (0.0, 0.37, 1.0):
        one.shape.station(eta)
    move = (0.125, -0.0625, 0.03125)
    at = AXES.at_m
    moved = hs.Placement((at[0] + move[0], at[1] + move[1], at[2] + move[2]), AXES.axes,
                         AXES.unit)
    before = solid_file.kernel_counts()
    two = _wing(solid_files, placement=moved)
    blend_two = two.shape.sampled(SOLVE.sampling)
    for eta in (0.0, 0.37, 1.0):
        np.testing.assert_allclose(two.shape.station(eta).le_m - one.shape.station(eta).le_m,
                                   move, rtol=0, atol=1e-16)
    np.testing.assert_array_equal(blend_two.stations, blend_one.stations)
    np.testing.assert_allclose(blend_two.surface([0.3], [0.5])[0] - blend_one.surface([0.3],
                               [0.5])[0], [[move]], rtol=0, atol=1e-15)
    assert _delta(before) == {"open": 0, "read": 0, "cut": 0, "blend": 0}


def test_a_blend_made_with_no_store_reaches_a_store_given_later_in_the_process(solid_files,
                                                                               tmp_path):
    # M1: hs.mesh with no store, then with a store, in one process: the store gets the read, the
    # cuts, the strip sections and the blend, so a new process (an empty memory) opens nothing.
    path = _copy(solid_files["curved"], tmp_path / "curved.step", "m1")
    craft = hs.Craft("c", [hs.SolidFile(path, AXES).foil("wing", "curved wing")], body=BODY)
    hs.mesh(craft, SOLVE)
    hs.mesh(craft, SOLVE, store=Store(tmp_path / "store"))
    solid_file.forget()
    before = solid_file.kernel_counts()
    again = hs.Craft("c", [hs.SolidFile(path, AXES).foil("wing", "curved wing")], body=BODY)
    hs.mesh(again, SOLVE, store=Store(tmp_path / "store"))
    assert _delta(before) == {"open": 0, "read": 0, "cut": 0, "blend": 0}


def test_the_parts_of_one_file_share_one_open_of_the_file(solid_files, tmp_path):
    # M6: a first build of a craft with two parts of one file opens the file one time.
    path = _copy(solid_files["pair"], tmp_path / "pair.step", "m6")
    file = hs.SolidFile(path, AXES)
    craft = hs.Craft("c", [file.foil("wing", "tapered wing"), file.strut("strut", "strut")],
                     body=BODY)
    before = solid_file.kernel_counts()
    hs.mesh(craft, SOLVE)
    made = _delta(before)
    assert made["open"] == 1 and made["read"] == 1 and made["blend"] == 2


def test_a_turned_placement_makes_new_cuts_and_turns_the_shape(solid_files):
    # M8: the files are in CAD axes (x forward, y to port, z up); AXES reads them in body axes.
    # This placement reads the file as if it were in body axes (a turn of pi about x from AXES)
    # at (0, -0.2, 0): a body point is M p, M = diag(1, -1, -1), of the point p of AXES. The
    # key of a cut holds the axes, so the cuts are new; the shape is the mirror: its eta runs
    # from the other end, and it is upside down.
    one = _wing(solid_files).shape
    one.sampled(SOLVE.sampling)
    turned = hs.Placement((0.0, -0.2, 0.0), hs.Axes.BODY, "mm")
    before = solid_file.kernel_counts()
    two = _wing(solid_files, placement=turned).shape
    assert isinstance(one, SolidShape) and isinstance(two, SolidShape)
    mirror = np.array([1.0, -1.0, -1.0])
    edges_one = np.array([one.station(float(eta)).le_m for eta in one.stations])
    edges_two = np.array([two.station(float(eta)).le_m for eta in two.stations])
    made = _delta(before)
    assert made["open"] == 1 and made["read"] == 1 and made["cut"] == solid_file.FIRST_CUTS
    # The leading edge is the point of the kernel farthest from the trailing edge: on the turned
    # cut it is found within 1e-6 m (the kernel point spacing, as the eta test).
    np.testing.assert_allclose(edges_two, (mirror * edges_one)[::-1], rtol=0, atol=1e-6)
    np.testing.assert_allclose(two.stations, 1.0 - one.stations[::-1], rtol=0, atol=1e-6)
    chords = [one.station(float(eta)).chord_m for eta in one.stations]
    np.testing.assert_allclose([two.station(float(eta)).chord_m for eta in two.stations],
                               chords[::-1], rtol=0, atol=1e-6)
    # upside down: the cambered NACA 2412 has its camber toward the lower side now
    assert one.airfoil(0.5).camber(np.array([0.4]))[0] > 0.0
    assert two.airfoil(0.5).camber(np.array([0.4]))[0] < 0.0


# The rule of W5


def test_with_lattice_cuts_the_mesh_lines_sit_on_exact_cuts(solid_files):
    part = _wing(solid_files)
    solve = SOLVE.with_(solid_cuts="lattice")
    made = hs.mesh(hs.Craft("c", [part], body=BODY), solve)
    shape = made.shape_of(part)
    assert type(shape) is SolidShape and shape is part.shape
    lattice = made.of(part)
    fresh = _wing(solid_files).shape  # a new shape: the kept cuts of the memory
    nodes, _ = fresh.mean_surface(lattice.eta, lattice.x_over_c)
    np.testing.assert_array_equal(lattice.nodes, nodes)
    # each lattice line is a cut normal to body y
    assert np.all(np.ptp(lattice.nodes[:, :, 1], axis=1) == 0.0)


def _dense_distance(blend, exact, count):
    """The largest distance (m) of the points of the blend at `count` places from the exact cut
    at each place: the two are in one plane normal to the span axis (within round-off), so the
    distance is in body x and z, to the polyline of 1601 points of the cut."""
    eta = np.linspace(0.0, 1.0, count)
    s = np.linspace(0.0, 1.0, 41)
    b_upper, b_lower = blend.surface(eta, s)
    e_upper, e_lower = exact.surface(eta, np.linspace(0.0, 1.0, 801))
    worst = 0.0
    for k in range(count):
        points = np.vstack([b_upper[k], b_lower[k]])
        line = np.vstack([e_upper[k][::-1], e_lower[k][1:]])
        # one plane: the blend of the y of two cuts is the y of the cut within round-off
        assert np.max(np.abs(points[:, 1] - line[0, 1])) < 1e-15
        worst = max(worst, float(_to_polyline(points[:, [0, 2]], line[:, [0, 2]]).max()))
    return worst


def test_with_tolerance_cuts_the_blend_is_within_the_tolerance_of_dense_exact_cuts(solid_files):
    straight = _wing(solid_files).shape
    curved = hs.SolidFile(solid_files["curved"], AXES).foil("wing", "curved wing").shape
    counts = {}
    for tolerance in (0.01, 0.003):
        sampling = SOLVE.with_(solid_tolerance=tolerance).sampling
        for name, exact in (("straight", straight), ("curved", curved)):
            blend = exact.sampled(sampling)
            assert isinstance(blend, SolidBlend) and blend.ruled
            counts[name, tolerance] = blend.stations.size
            distance = _dense_distance(blend, exact, 200 if name == "curved" else 50)
            assert distance <= tolerance * exact.mean_chord_m, (name, tolerance, distance)
    # the straight tapered wing: the first set is enough; the curved one needs more cuts, and
    # more for a tighter tolerance
    assert counts["straight", 0.01] == counts["straight", 0.003] == solid_file.FIRST_CUTS
    assert counts["curved", 0.01] > solid_file.FIRST_CUTS
    assert counts["curved", 0.003] > counts["curved", 0.01]


def _kernel_distance(path, solid, shape, count):
    """The largest exact distance of the kernel (m) from the surface of `shape` to the solid, at
    `count` equal steps of `eta` and 21 cosine-spaced places a side (42 points a place)."""
    eta = np.linspace(0.0, 1.0, count)
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(21) / 20))
    upper, lower = shape.surface(eta, s)
    with open_step(path, AXES) as session:
        index = session.solid_names().index(solid)
        return float(session.distance_m(index, np.concatenate((upper, lower), 1).reshape(-1, 3))
                     .max())


def test_a_kink_off_the_middle_of_an_interval_is_within_the_tolerance(solid_files):
    # The chord law of the "kinked" wing has one kink at 0.3 of interval 4 of the first set. The
    # rule measures the distance of the blend to the solid at three places of each interval
    # (the quarter, the middle, the three-quarter) and splits each interval that misses.
    exact = hs.SolidFile(solid_files["kinked"], AXES).foil("wing", "kinked wing").shape
    assert isinstance(exact, SolidShape)
    c = [exact.coordinate_at(float(eta)) for eta in exact.stations]
    assert (KINK_Y - c[4]) / (c[5] - c[4]) == pytest.approx(0.3, abs=1e-3)
    blend = exact.sampled(SOLVE.sampling)
    assert isinstance(blend, SolidBlend)
    limit = 0.01 * exact.mean_chord_m
    # the dense measure: 400 places (the gate measures at 200), the exact distance of the kernel
    distance = _kernel_distance(solid_files["kinked"], "kinked wing", blend, 400)
    assert distance <= limit, (distance, limit)
    # the rule added cuts in interval 4 only: the other intervals are ruled, as the blend
    added = [eta for eta in blend.stations if eta not in exact.stations]
    assert added and all(exact.stations[4] < eta < exact.stations[5] for eta in added)
    # the gate measure (200 places) is within the limit too
    assert blend.source_distance_m <= limit


def test_the_gate_source_distance_reports_the_blend_and_fails_against_a_tighter_tolerance(
        solid_files):
    from hydrosandbox.mesh.gates import source_distance

    part = hs.SolidFile(solid_files["curved"], AXES).foil("wing", "curved wing")
    made = hs.mesh(hs.Craft("c", [part], body=BODY), SOLVE)
    blend = made.shape_of(part)
    assert isinstance(blend, SolidBlend)
    rows = [row for row in made.report.results if row.name == "source_distance"]
    assert len(rows) == 1 and rows[0].part == "wing" and rows[0].passed
    assert rows[0].value == blend.source_distance_m / part.shape.mean_chord_m <= 0.01
    assert blend.source_distance_m > 0.0
    # The gate of a blend made at 0.01, read against a solve with solid_tolerance 0.001: it
    # fails. A direct call of the gate: a mesh makes the blend of its own solve, so it always
    # reads the blend of the tolerance that it checks.
    tight = source_distance(part, blend, SOLVE.with_(solid_tolerance=0.001))
    assert tight is not None and not tight.passed and tight.value == rows[0].value
    # a shape that is its source has no gate: the exact solid shape (lattice), a typed shape
    assert part.shape.source_distance_m is None
    assert source_distance(part, part.shape, SOLVE) is None
    typed = hs.Foil("t", (hs.Section((0.0, -0.1, 0.0), 0.1, hs.Airfoil.naca4("0012")),
                          hs.Section((0.0, 0.1, 0.0), 0.1, hs.Airfoil.naca4("0012"))))
    assert source_distance(typed, typed.shape, SOLVE) is None


def _edge_distance(blend, exact, count):
    """The largest distance (m) of the leading-edge point and of the trailing-edge point of the
    blend (the ends of its chord line) from those of the exact cut at `count` equal steps of
    `eta` (a dense set of exact cuts)."""
    eta = np.linspace(0.0, 1.0, count)
    return max(float(np.max(np.linalg.norm(blend.chord_line(eta, end) - exact.chord_line(eta, end),
                                           axis=1))) for end in (0.0, 1.0))


def test_a_chord_longer_than_the_blend_at_a_kink_is_caught_by_the_edges_of_the_middle_cut(
        solid_files):
    # The review of fix round 1, I3: the "kinked_long" wing has a chord LONGER at the kink (0.3 of
    # interval 4) than the blend of cuts 4 and 5, so the solid is outside the blend at the
    # trailing edge. The one-sided distance from the blend to the solid sees the local half
    # thickness there: the code of fix round 1 (339ca2f) added no cut, its gate read 0.267 mm,
    # and the trailing edge of its blend missed the exact cuts by 1.276 mm at 400 places (1.20 x
    # the limit 1.062 mm; probe_round1_rule.out of fix round 2). The rule now compares the two
    # chord ends of the middle cut with the blend: 10 stations, edge miss 0.718 mm (0.68 x).
    exact = hs.SolidFile(solid_files["kinked_long"], AXES).foil("wing", "kinked wing").shape
    blend = exact.sampled(SOLVE.sampling)
    assert isinstance(exact, SolidShape) and isinstance(blend, SolidBlend)
    limit = 0.01 * exact.mean_chord_m
    edges = _edge_distance(blend, exact, 400)
    assert edges <= limit, (edges, limit)
    added = [eta for eta in blend.stations if eta not in exact.stations]
    assert added and all(exact.stations[4] < eta < exact.stations[5] for eta in added)
    assert blend.rule_edge_m <= solid_file.RULE_SEEN * limit


def test_hs_mesh_raises_gate_failed_for_a_notch_between_the_places_of_the_rule(solid_files):
    # M11 of the re-review: the real path. The "notched" wing has a notch of the trailing edge
    # (4 mm deep, 6 mm wide) at 1/8 of interval 4 of the first set: the rule measures at 1/4, 1/2
    # and 3/4 of each interval and cuts the middle, so it sees nothing there; the gate (200 equal
    # steps of eta, 2 mm apart) sees the blend outside the solid by the notch.
    part = hs.SolidFile(solid_files["notched"], AXES).foil("wing", "notched wing")
    craft = hs.Craft("c", [part], body=BODY)
    with pytest.raises(hs.GateFailed, match=r"source_distance on wing: .* at eta 0\.5[0-9]* *;"):
        hs.mesh(craft, SOLVE)
    made = hs.mesh_unchecked(craft, SOLVE)
    blend = made.shape_of(part)
    assert isinstance(blend, SolidBlend) and blend.stations.size == solid_file.FIRST_CUTS
    row = next(row for row in made.report.results if row.name == "source_distance")
    assert not row.passed and row.value > 0.01
    # the eta of the largest distance is at the notch (body y NOTCH_Y, within one gate step)
    where = blend.source_distance_eta
    exact = part.shape
    assert isinstance(exact, SolidShape)
    assert abs(exact.coordinate_at(where) - NOTCH_Y) <= 0.4 / 199


def _largest_difference(one, two):
    """The largest difference of the upper and of the lower surface of two airfoils (over the
    chord) at 197 places from x/c 0.01 to 0.99."""
    x = np.linspace(0.01, 0.99, 197)
    return max(float(np.max(np.abs(one.surface(x, side) - two.surface(x, side))))
               for side in ("upper", "lower"))


def test_the_strip_airfoil_is_the_section_normal_to_the_local_span(solid_files):
    # Ruling X18: the drag readers read the strip airfoil of each station of the blend (the
    # section in the plane of the station rule of the stations); the geometry stays the cut
    # normal to the span axis. The "drooped" wing: each tip panel is the prism of NACA 4412 normal
    # to its own lateral direction, bent down by DROOP_DEG.
    part = hs.SolidFile(solid_files["drooped"], AXES).foil("wing", "drooped wing",
                                                           inset_m=(0.01, 0.01))
    exact = part.shape
    blend = exact.sampled(SOLVE.sampling)
    assert isinstance(exact, SolidShape) and isinstance(blend, SolidBlend)
    known = NACA_4412.thickness_ratio
    slant = 1.0 / math.cos(math.radians(DROOP_DEG))
    # At the tips the cut normal to body y is thicker by 1 / cos(30 deg) (measured 0.138731
    # against 0.138733); the strip airfoil is the made section (measured 0.120142 against
    # 0.120146: 3.5e-5 relative). Bound 1e-4 relative: about 3 times the measured values.
    for end in (0.0, 1.0):
        assert exact.airfoil(end).thickness_ratio == pytest.approx(known * slant, rel=1e-4)
        assert blend.airfoil(end).thickness_ratio == pytest.approx(known, rel=1e-4)
        # the geometry of the station is the cut: the same leading edge and surface
        np.testing.assert_array_equal(blend.surface([end], [0.5])[0], exact.surface([end], [0.5])[0])
    # On the flat part the two planes are one plane (the leading-edge line is along y): the
    # strip airfoil is the airfoil of the cut, exactly (measured 0).
    flat = [float(eta) for eta in blend.stations
            if abs(exact.coordinate_at(float(eta))) < DROOP_Y - 0.005]
    assert len(flat) >= 3
    for eta in flat:
        assert _largest_difference(blend.airfoil(eta), exact.airfoil(eta)) == 0.0
    # the drag runs hold the strip airfoils, named "<part> <k>"
    runs = blend.airfoils
    assert runs[0].airfoil_from is blend.airfoil(0.0) and runs[-1].airfoil_to is blend.airfoil(1.0)
    assert [run.airfoil_from.name for run in runs] == [f"wing {k}" for k in range(len(runs))]
    # The straight "tapered" wing: its leading-edge line rises 2.4e-4 m in z for each m of y
    # (the leading edge of a cambered section of a tapered chord), so the plane of the station
    # rule turns by 2.4e-4 rad from the plane normal to y: the two airfoils differ by 5.17e-7 of
    # the chord at most (measured). Bound 1e-6: about 2 times.
    tapered = _wing(solid_files).shape
    straight = tapered.sampled(SOLVE.sampling)
    for eta in straight.stations:
        assert _largest_difference(straight.airfoil(float(eta)),
                                   tapered.airfoil(float(eta))) < 1e-6


@pytest.mark.cad_slow  # about 40 s each
@pytest.mark.parametrize("name", ["v_swept", "v_twisted"])
def test_the_strip_airfoil_takes_the_slope_and_the_shear_out_on_a_v_foil(step_files, name):
    # The successor of `test_the_binding_is_the_inverse_of_the_station_rule` of the deleted
    # tests/cad/test_binding.py: `_inverse` (the code of the CAD binding of stage 2, copied in
    # `solid_file`) on the made V foils of that test. Each half is the ruled loft of NACA 4412
    # sections, 20 degrees of dihedral, twist 0.03 rad, swept by 0.1 m ("v_swept") or not
    # ("v_twisted"): the plane of a strip section has a slope (`sigma`) and, on the swept foil, a
    # shear (`kappa`) against the plane normal to y. Measured at the stations of the blend inside
    # 0.9 of the half span (the stations of that test): the strip airfoil is NACA 4412 within
    # 2.5e-5 to 3.1e-5 of the chord, the cut normal to y is 4.5e-3 to 6.2e-3 from it (the
    # surfaces at 197 places, `_largest_difference`). The bound 1e-4 is about 3 times the
    # largest measured, and 45 times below the cut: the test fails when the strip airfoil is
    # the cut. Nearer the tips the planes reach the end of the ruled loft.
    part = hs.SolidFile(step_files[name], AXES).foil(name, "shape_1")
    exact = part.shape
    blend = exact.sampled(SOLVE.sampling)
    assert isinstance(exact, SolidShape) and isinstance(blend, SolidBlend)
    inside = [float(eta) for eta in blend.stations
              if abs(exact.coordinate_at(float(eta))) <= 0.9 * V_HALF]
    assert len(inside) >= 9
    for eta in inside:
        assert _largest_difference(blend.airfoil(eta), NACA_4412) < 1e-4, eta
        assert _largest_difference(exact.airfoil(eta), NACA_4412) > 4e-3, eta


def test_the_blend_keeps_the_owner_site_elements_breaks_and_eta_of_the_exact_shape(solid_files):
    part = hs.SolidFile(solid_files["curved"], AXES).foil("wing", "curved wing")
    exact = part.shape
    blend = exact.sampled(SOLVE.sampling)
    assert isinstance(blend, SolidBlend)
    assert (blend.owner, blend.declared_at) == (exact.owner, exact.declared_at)
    assert blend.elements == exact.elements and blend.breaks == exact.breaks
    assert blend.length_m == exact.length_m
    # the stations of the blend are cuts at the eta of the exact shape, the first set in them; at
    # a station the blend is the exact cut, bit for bit
    assert set(exact.stations.tolist()) <= set(blend.stations.tolist())
    s = np.linspace(0.0, 1.0, 21)
    for eta in blend.stations[[0, 3, 10, -1]]:
        np.testing.assert_array_equal(blend.surface([eta], s)[0], exact.surface([eta], s)[0])
        np.testing.assert_array_equal(blend.station(float(eta)).le_m,
                                      exact.station(float(eta)).le_m)
        assert blend.station(float(eta)).eta == eta
    assert blend.mean_chord_m == pytest.approx(exact.mean_chord_m, rel=1e-2)
    runs = blend.airfoils
    assert runs[0].eta_from == 0.0 and runs[-1].eta_to == 1.0
    assert [run.eta_from for run in runs] == blend.stations[:-1].tolist()
    assert blend.sampled(SOLVE.sampling) is blend
    assert exact.sampled(SOLVE.sampling) is blend  # kept on the shape


# A craft with a solid part


@pytest.fixture(scope="module")
def solid_craft(solid_files):
    wing = _wing(solid_files)
    strut_file = hs.SolidFile(solid_files["strut"], AXES)
    strut = strut_file.strut("strut", "strut")
    return hs.Craft("solid", [wing, strut], body=BODY)


def test_a_craft_with_solid_parts_meshes_builds_and_solves_a_captive_case(solid_craft):
    made = hs.mesh(solid_craft, SOLVE)
    built = hs.build(solid_craft, made, SOLVE)
    result = built.captive(hs.Captive({hs.flight.surge: 4.0}))
    force = np.asarray(result.total_wrench_body)[:3]
    assert np.all(np.isfinite(result.total_wrench_body))
    # body axes: the drag opposes the motion (x < 0); the cambered wing (upper side -z) lifts
    # toward -z at no angle of attack
    assert force[0] < 0.0 and force[2] < 0.0
    # a positive angle of attack (the craft moves down: heave > 0) lifts more toward -z (the
    # inviscid x force can turn forward at an angle: not checked)
    angled = built.captive(hs.Captive({hs.flight.surge: 4.0, hs.flight.heave: 0.2}))
    assert np.all(np.isfinite(angled.total_wrench_body))
    assert np.asarray(angled.total_wrench_body)[2] < force[2] < 0.0
    strut = solid_craft.part("strut", hs.Strut)
    assert made.shape_of(strut).elements == (hs.Element("strut", 0.0, 1.0),)
    assert made.shape_of(strut).station(0.0).lateral.tolist() == [0.0, 0.0, 1.0]


def test_the_tables_needed_list_each_cut_airfoil_that_a_strip_reads(solid_craft, tmp_path):
    solve = SOLVE.with_(tables="kept")
    store = Store(tmp_path)
    jobs = hs.tables_needed(solid_craft, solve, store=store)
    made = hs.mesh(solid_craft, solve, store=store)
    wing = solid_craft.part("wing", hs.Foil)
    blend = made.shape_of(wing)
    runs = blend.airfoils
    bounds = np.array([run.eta_from for run in runs] + [1.0])
    strips = made.of(wing).eta
    middle = 0.5 * (strips[:-1] + strips[1:])
    run_of = np.clip(np.searchsorted(bounds, middle, side="right") - 1, 0, len(runs) - 1)
    read = {runs[k].airfoil_from.name for k in set(run_of.tolist())} | {
        runs[k].airfoil_to.name for k in set(run_of.tolist())}
    listed = {job.airfoil.name for job in jobs if "wing" in job.parts}
    assert read <= listed
    assert all(name.startswith("wing ") for name in listed)
    assert len(listed) == len(read)


def test_a_craft_its_blend_and_a_result_go_through_pickle(solid_craft):
    # A `Mesh` does not go through pickle (a mapping proxy in it; a typed craft too, before this
    # task): the shapes that it keeps and the result do.
    made = hs.mesh(solid_craft, SOLVE)
    craft = pickle.loads(pickle.dumps(solid_craft))
    assert craft.id == solid_craft.id  # a craft compares by identity; its id by value
    assert craft.part("wing") == solid_craft.part("wing")
    wing = craft.part("wing", hs.Foil)
    assert "_first" in vars(wing.shape)  # the first set goes with the shape, no kernel
    np.testing.assert_array_equal(wing.shape.stations, solid_craft.part("wing").shape.stations)
    blend = pickle.loads(pickle.dumps(made.shape_of(solid_craft.part("wing"))))
    assert isinstance(blend, SolidBlend)
    np.testing.assert_array_equal(blend.surface([0.3], [0.5])[0],
                                  made.shape_of(wing).surface([0.3], [0.5])[0])
    result = hs.build(solid_craft, made, SOLVE).captive(hs.Captive({hs.flight.surge: 4.0}))
    back = pickle.loads(pickle.dumps(result))
    np.testing.assert_array_equal(back.total_wrench_body, result.total_wrench_body)


# The axes of a craft file (ruling X11; re-review of Task 7)


def test_a_craft_in_other_axes_gives_the_shape_of_the_craft_in_body_axes(solid_files):
    craft_axes = hs.Axes(forward="+x", starboard="-y", down="-z")
    # the files are in the craft-file axes (x forward, y to port, z up): in the craft file the
    # placement has the axes of the craft file and its origin at craft-file y -0.2
    in_file = hs.Placement((0.0, -0.2, 0.0), hs.Axes.BODY, "mm")
    assert in_file.turned(craft_axes) == AXES
    other = hs.Craft("c", [_wing(solid_files, placement=in_file)], body=BODY, axes=craft_axes)
    body = hs.Craft("c", [_wing(solid_files)], body=BODY)
    wing, plain = other.part("wing", hs.Foil), body.part("wing", hs.Foil)
    source = wing.source
    assert isinstance(source, SolidSource)
    assert is_turned(source) and has_mark(source.placement.declared_at)
    assert source.placement == AXES
    np.testing.assert_array_equal(wing.shape.stations, plain.shape.stations)
    np.testing.assert_array_equal(wing.shape.surface([0.4], [0.5])[0],
                                  plain.shape.surface([0.4], [0.5])[0])
    # the round trip of the craft document: the source comes back turned, its placement marked
    back = from_document(to_document(other))
    source = back.part("wing", hs.Foil).source
    assert isinstance(source, SolidSource)
    assert source == wing.source and is_turned(source)
    assert has_mark(source.placement.declared_at)
    np.testing.assert_array_equal(back.part("wing").shape.stations, plain.shape.stations)


# Refusals and the flap


def test_names_and_axes_are_checked_at_the_first_shape(solid_files):
    unknown = hs.SolidFile(solid_files["pair"], AXES).foil("wing", "taperd wing")
    with pytest.raises(hs.UnknownKeys, match="did you mean tapered wing"):
        _ = unknown.shape.length_m
    twice = hs.SolidFile(solid_files["twice"], AXES).foil("wing", "wing")
    with pytest.raises(hs.InvalidDefinition, match="2 solids named 'wing'"):
        _ = twice.shape.length_m
    wrong = hs.SolidFile(solid_files["tapered"], AXES).strut("strut", "tapered wing")
    with pytest.raises(hs.InvalidDefinition, match="a strut along"):
        _ = wrong.shape.length_m
    # a pair of solids: each part is cut from its own solid
    pair = hs.SolidFile(solid_files["pair"], AXES)
    assert pair.strut("s", "strut").shape.station(0.5).lateral.tolist() == [0.0, 0.0, 1.0]


def test_a_stated_end_gap_reaches_the_parts_of_a_solid_file(solid_files):
    # Rule 3 of the POC craft design (6.3): `end_gap_m` of `SolidFile.foil` and `SolidFile.strut`
    # is the field of the part, as for `hs.Foil` and `hs.Strut`. No cut is made.
    pair = hs.SolidFile(solid_files["pair"], AXES)
    wing = pair.foil("wing", "tapered wing")
    strut = pair.strut("strut", "strut", ends_on={"last": wing}, end_gap_m={"last": 0.05})
    tip = pair.foil("tip", "tapered wing", ends_on={"first": strut}, end_gap_m={"first": 0.02})
    assert strut.end_gap_m == (("last", 0.05),)
    assert tip.end_gap_m == (("first", 0.02),)
    assert wing.end_gap_m is None
    assert pair.strut("mast", "strut", faired_ends=("last",)).faired_ends == ("last",)


def test_a_solid_placed_with_its_forward_axis_reversed_is_refused(solid_files):
    # The round-nose guard of the CAD binding of stage 2, moved into the cut (ROUND_NOSE_AT).
    # The file placed with its x aft: a turn by pi about z (determinant +1), so hs.Axes takes it.
    # Each cut is then read from its trailing edge: measured 0.0141 of the chord thick at 0.05
    # and 0.0713 at 0.95 (the right placement: 0.0713 and 0.0141).
    reversed_axes = hs.Placement((0.0, -0.2, 0.0), hs.Axes("-x", "+y", "-z"), "mm")
    before = solid_file.kernel_counts()
    with pytest.raises(hs.InvalidGeometry, match="its round, thick end is aft") as caught:
        _ = _wing(solid_files, placement=reversed_axes).shape.length_m
    text = caught.value.message
    assert "'tapered wing'" in text and "at body y = " in text
    assert "forward='-x', starboard='+y', down='-z'" in text
    assert "Check the axes of the hs.Placement" in text
    assert "vertex" not in caught.value.data  # not a seam: the seam rule does not retry it
    assert caught.value.data["axes"] == {"forward": "-x", "starboard": "+y", "down": "-z",
                                         "at_m": [0.0, -0.2, 0.0]}
    assert _delta(before)["cut"] == 1  # one cut, no retry
    # The refused cut is not kept: a second ask cuts again and is refused again.
    before = solid_file.kernel_counts()
    with pytest.raises(hs.InvalidGeometry, match="its round, thick end is aft"):
        _ = _wing(solid_files, placement=reversed_axes).shape.length_m
    assert _delta(before)["cut"] == 1
    # The same solid placed right passes.
    assert _wing(solid_files).shape.length_m > 0.0


def test_the_round_nose_guard_refuses_a_cut_read_from_a_store(solid_files, tmp_path, monkeypatch):
    # Review N2 of the Task 9b re-review: a store of before the guard can keep a cut whose round
    # end is aft. The read of a kept cut runs the guard too. Here the guard is off while the
    # cuts of the reversed placement are made and kept, then on for a new process (forget).
    reversed_axes = hs.Placement((0.0, -0.2, 0.0), hs.Axes("-x", "+y", "-z"), "mm")
    store = Store(tmp_path / "store")
    with monkeypatch.context() as off:
        off.setattr(SolidShape, "_round_nose", lambda self, airfoil, c: None)
        shape = _wing(solid_files, placement=reversed_axes).shape
        assert isinstance(shape, SolidShape)
        shape.coordinate_at(0.5, store=store)  # the first set, kept in the store
    solid_file.forget()
    before = solid_file.kernel_counts()
    shape = _wing(solid_files, placement=reversed_axes).shape
    assert isinstance(shape, SolidShape)
    with pytest.raises(hs.InvalidGeometry, match="its round, thick end is aft"):
        shape.coordinate_at(0.5, store=store)
    assert _delta(before)["cut"] == 0  # read from the store: no cut


def test_a_flap_must_give_its_hinge_and_can_be_given_by_span_m(solid_files):
    file = hs.SolidFile(solid_files["tapered"], AXES)
    with pytest.raises(hs.InvalidDefinition, match="a solid has no hinge to give"):
        file.foil("wing", "tapered wing", flaps=(hs.Flap("f", eta=(0.2, 0.6), limits_deg=(-10.0, 10.0)),))
    flap = hs.Flap("f", 0.7, span_m={"wing": (0.0, 0.1)}, limits_deg=(-10.0, 10.0))
    wing = file.foil("wing", "tapered wing", flaps=(flap,))
    low, high = flap_range(wing, flap)
    # the two end cuts are at one distance from y = 0 (each END_INSET of the span inside its
    # end of the box), so span_m is from the first end (ruling W10)
    assert low == 0.0 and high == pytest.approx(0.1 / wing.shape.length_m, rel=1e-15)


def test_the_inset_moves_the_end_cuts_and_is_in_the_document(solid_files):
    file = hs.SolidFile(solid_files["tapered"], AXES)
    wing = file.foil("wing", "tapered wing", inset_m=(0.01, 0.02))
    shape = wing.shape
    assert isinstance(shape, SolidShape)
    assert shape.coordinate_at(0.0) == pytest.approx(-0.2 + 0.01, abs=1e-6)
    assert shape.coordinate_at(1.0) == pytest.approx(0.2 - 0.02, abs=1e-6)
    doc = to_document(wing)
    assert from_document(doc) == wing
    assert from_document(to_document(_wing(solid_files))).source.inset_m is None
    with pytest.raises(hs.InvalidDefinition, match="inset_m"):
        file.foil("wing", "tapered wing", inset_m=(0.01,))  # pyright: ignore[reportArgumentType]
    # M9: the order is the order of eta (the port end first), also in a craft file whose axes put
    # starboard toward its -y: there the first end of the file is its +y end, and inset_m[0] is
    # still at the port end of the body
    craft_axes = hs.Axes(forward="+x", starboard="-y", down="-z")
    in_file = hs.Placement((0.0, -0.2, 0.0), hs.Axes.BODY, "mm")
    other = hs.Craft("c", [hs.SolidFile(solid_files["tapered"], in_file).foil(
        "wing", "tapered wing", inset_m=(0.01, 0.02))], body=BODY, axes=craft_axes)
    turned = other.part("wing", hs.Foil).shape
    assert isinstance(turned, SolidShape)
    assert turned.coordinate_at(0.0) == pytest.approx(-0.2 + 0.01, abs=1e-6)
    assert turned.coordinate_at(1.0) == pytest.approx(0.2 - 0.02, abs=1e-6)


# The seam rule (ruling X17 of the fix round of Task 8)


def _copy(path, to, tag):
    """A copy of the STEP file `path` with one changed byte of its header: a new SHA-256, so no
    kept cut of the memory is found."""
    text = path.read_text()
    assert "FILE_DESCRIPTION(('Open CASCADE Model'" in text
    to.write_text(text.replace("Open CASCADE Model", f"Open CASCADE Model {tag}", 1))
    return to


def _seam_at(monkeypatch, body_y, width_m=5e-5):
    """A fake seam: the cut of the session is made, and its points are not an airfoil (two
    points of the upper side change place) when its plane is within `width_m` of a body y of
    `body_y`. The made solids show no seam failure: two ruled halves of the "tapered" wing fused
    at y = 0 give an airfoil at each place from 0 to 1e-5 m off the seam, in a new and in a used
    session (probe of the fix round, in the report). The planes are in the turned frame of the
    file: c = body y - 0.2 for AXES."""
    original = CadSession.cut
    places = [y - AXES.at_m[1] for y in body_y]

    def cut(self, solid, point_m, normal, *, upper, samples=200):
        made = original(self, solid, point_m, normal, upper=upper, samples=samples)
        if any(abs(point_m[1] - c) < width_m for c in places):
            xy = np.array(made.xy)
            xy[[10, 11]] = xy[[11, 10]]
            return dataclasses.replace(made, xy=xy)
        return made

    monkeypatch.setattr(CadSession, "cut", cut)


def test_the_seam_rule_moves_a_cut_of_the_first_set_and_refuses_a_place_that_a_reader_asks(
        solid_files, tmp_path, monkeypatch):
    path = _copy(solid_files["tapered"], tmp_path / "tapered.step", "seam")
    _seam_at(monkeypatch, [0.0])  # the middle cut of the first set
    store = Store(tmp_path / "store")
    before = solid_file.kernel_counts()
    shape = hs.SolidFile(path, AXES).foil("wing", "tapered wing").shape
    assert isinstance(shape, SolidShape)
    # the first set: 9 cuts and one more for the middle (c + d passes)
    middle = shape.coordinate_at(float(shape.stations[4]), store=store)
    assert _delta(before)["cut"] == solid_file.FIRST_CUTS + 1
    step = solid_file.SEAM_STEP * 0.4  # the extent of the box along y: 0.4 m (+ its gap)
    assert middle == pytest.approx(step, rel=1e-3)
    # The key holds the asked place, the record the place that was cut; the eta of the station
    # is the arc length to the leading edge of the plane that was cut.
    first = shape._first
    asked, cut = float(first.asked[4]), float(first.c[4])
    assert cut - asked == pytest.approx(step, rel=1e-6) and abs(asked - (0.0 - 0.2)) < 1e-6
    kept = store.get("solid_cut", shape._cut_key(asked))
    assert kept is not None and kept.record["cut_m"] == cut
    edges = np.array([shape.station(float(eta)).le_m for eta in shape.stations])
    lengths = np.linalg.norm(np.diff(edges, axis=0), axis=1)
    np.testing.assert_allclose(shape.stations[1:], np.cumsum(lengths) / np.sum(lengths),
                               rtol=0, atol=1e-15)
    assert edges[4][1] == middle
    # a place that a reader asks is not moved: refused with the place; nothing is kept for it
    eta = shape.eta_at(1e-6)
    with pytest.raises(hs.InvalidGeometry, match=r"at body y = 1e-06 m is not an airfoil .*is "
                       r"not moved: the line is at its eta"):
        shape.station(eta)
    assert store.get("solid_cut", shape._cut_key(float(shape._c_of(np.array([eta]))[0]))) is None
    # the blend (the first set is enough on this ruled wing) has the moved station
    blend = shape.sampled(SOLVE.sampling, store=store)
    np.testing.assert_array_equal(blend.stations, shape.stations)
    assert blend.station(float(shape.stations[4])).le_m[1] == middle


def test_the_seam_rule_moves_a_middle_of_the_tolerance_rule(solid_files, tmp_path, monkeypatch):
    path = _copy(solid_files["kinked"], tmp_path / "kinked.step", "seam")
    exact = hs.SolidFile(path, AXES).foil("wing", "kinked wing").shape
    assert isinstance(exact, SolidShape)
    middle_y = 0.5 * (exact.coordinate_at(float(exact.stations[4]))
                      + exact.coordinate_at(float(exact.stations[5])))
    _seam_at(monkeypatch, [middle_y])  # the first middle that the rule cuts (interval 4)
    blend = exact.sampled(SOLVE.sampling)
    assert isinstance(blend, SolidBlend)
    step = solid_file.SEAM_STEP * 0.4
    inside = [float(eta) for eta in blend.stations if exact.stations[4] < eta < exact.stations[5]]
    places = [exact.coordinate_at(eta) for eta in inside]
    # no station at the middle; one at the plane that was cut, its eta from that plane
    assert all(abs(y - middle_y) > 0.5 * step for y in places)
    moved = [y for y in places if abs(y - (middle_y + step)) < 1e-9]
    assert len(moved) == 1
    # the blend is within the tolerance on the dense set, as with no seam
    distance = _kernel_distance(path, "kinked wing", blend, 400)
    assert distance <= 0.01 * exact.mean_chord_m


def test_only_a_middle_of_the_tolerance_rule_gets_the_advice_of_a_smaller_tolerance(
        solid_files, tmp_path, monkeypatch):
    # A seam wider than the steps of the seam rule: the three places of a chosen cut are not an
    # airfoil. A smaller solid_tolerance moves the middles of the tolerance rule, not the cuts
    # of the first set: only the refusal of a middle gives that advice.
    step = solid_file.SEAM_STEP * 0.4
    path = _copy(solid_files["tapered"], tmp_path / "tapered.step", "wide")
    _seam_at(monkeypatch, [0.0], width_m=2.0 * step)            # the middle of the first set
    with pytest.raises(hs.InvalidGeometry, match="is not an airfoil") as first:
        _ = hs.SolidFile(path, AXES).foil("wing", "tapered wing").shape.length_m
    assert first.value.message.endswith("Look at the solid at this place")
    assert "solid_tolerance" not in first.value.message
    path = _copy(solid_files["kinked"], tmp_path / "kinked.step", "wide")
    monkeypatch.undo()
    exact = hs.SolidFile(path, AXES).foil("wing", "kinked wing").shape
    assert isinstance(exact, SolidShape)
    middle_y = 0.5 * (exact.coordinate_at(float(exact.stations[4]))
                      + exact.coordinate_at(float(exact.stations[5])))
    _seam_at(monkeypatch, [middle_y], width_m=2.0 * step)      # a middle of the rule
    with pytest.raises(hs.InvalidGeometry, match="is not an airfoil") as middle:
        exact.sampled(SOLVE.sampling)
    assert middle.value.message.endswith(
        'a smaller solid_tolerance or solid_cuts="lattice" cuts at other places')


def _refused_at(monkeypatch, body_y, data, text):
    """A fake refusal of the session (`InvalidGeometry` with `data`) when the plane is within
    5e-5 m of a body y of `body_y` (the turned frame as `_seam_at`)."""
    original = CadSession.cut
    places = [y - AXES.at_m[1] for y in body_y]

    def cut(self, solid, point_m, normal, *, upper, samples=200):
        if any(abs(point_m[1] - c) < 5e-5 for c in places):
            raise hs.InvalidGeometry(f"CAD session: the plane through {point_m} {text}",
                                     data={"owner": "CAD session", **data})
        return original(self, solid, point_m, normal, upper=upper, samples=samples)

    monkeypatch.setattr(CadSession, "cut", cut)


def test_the_seam_rule_retries_a_loop_that_is_not_closed_and_never_a_plane_with_no_loop(
        solid_files, tmp_path, monkeypatch):
    # Ruling X22, I4: at a chosen place the seam rule also retries the refusal "a loop that is
    # not closed" (`session._chain`, data "vertex"), the other kind that the kitefoil seam gives
    # (probe_history.out of fix round 1). A plane that finds no loop (data "loops" 0) is not
    # retried: it could hide a wrong inset.
    path = _copy(solid_files["tapered"], tmp_path / "tapered.step", "open")
    _refused_at(monkeypatch, [0.0], {"vertex": 33},
                "gives a loop that is not closed (at vertex 33)")
    shape = hs.SolidFile(path, AXES).foil("wing", "tapered wing").shape
    assert isinstance(shape, SolidShape)
    step = solid_file.SEAM_STEP * 0.4
    assert shape.coordinate_at(float(shape.stations[4])) == pytest.approx(step, rel=1e-3)
    # a reader place there is not moved
    with pytest.raises(hs.InvalidGeometry, match="loop that is not closed"):
        shape.station(shape.eta_at(1e-6))
    # no loop at a chosen place: refused, no retry
    other = _copy(solid_files["tapered"], tmp_path / "tapered2.step", "none")
    _refused_at(monkeypatch, [0.0], {"loops": 0}, "misses the solid: no loop")
    before = solid_file.kernel_counts()
    with pytest.raises(hs.InvalidGeometry, match="no loop"):
        _ = hs.SolidFile(other, AXES).foil("wing", "tapered wing").shape.length_m
    assert _delta(before)["cut"] == 5  # cuts 0 to 3, then the middle (no retry)
