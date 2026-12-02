# tests/mesh/test_position.py
import numpy as np
import pytest
from flight_craft import with_parts

import hydrosandbox as hs
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.position import distance_to_triangles, loft_triangles, position_limit_m


def test_distance_to_one_triangle_by_region():
    tri = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]])
    pts = np.array([[0.2, 0.2, 0.5], [-1.0, -1.0, 0.0], [2.0, 0.0, 0.0], [0.5, -0.3, 0.0], [1.0, 1.0, 0.0]])
    want = [0.5, np.sqrt(2.0), 1.0, 0.3, np.sqrt(0.5)]  # face, corner, corner, edge, hypotenuse
    assert distance_to_triangles(pts, tri) == pytest.approx(want, abs=1e-12)


def test_points_of_a_loft_are_on_its_triangles():
    part = hs.reference_boat().part("front_foil", hs.Foil)
    surface = loft(part)
    assert distance_to_triangles(surface.points, loft_triangles(surface)).max() < 1e-12
    assert position_limit_m(part) == pytest.approx(0.01 * 0.12)


# Tests added after the brief's tests: the behaviours that the brief and the dispatch mandate.

import dataclasses
from functools import cache
from pathlib import Path

from hydrosandbox.errors import GateFailed, InvalidDefinition, InvalidGeometry
from hydrosandbox.mesh.gates import GATES
from hydrosandbox.mesh.position import POSITION_LIMIT
from hydrosandbox.project.document import part_shape_id

PLAN = {"dt_s": 0.005, "reference_speed_ms": 6.0, "speed_range_ms": (4.0, 10.0)}
SHA = "0" * 64


def _boat():
    v = hs.reference_boat()
    return v, hs.Solve(**PLAN)


def _deviation(part, source_points, source_triangles):
    """The deviation of `part` from a source surface, as an importer measures it."""
    surface = loft(part)
    on_surface = distance_to_triangles(surface.points, source_triangles)
    coverage = distance_to_triangles(source_points, loft_triangles(surface))
    both = np.concatenate((on_surface, coverage))
    return hs.PartDeviation(
        part.name,
        part_shape_id(part),
        on_surface_max_m=float(on_surface.max()),
        coverage_max_m=float(coverage.max()),
        mean_m=float(both.mean()),
        p95_m=float(np.percentile(both, 95.0)),
        points=int(both.size),
        reference="loft of the part, made in the test",
    )


def _report(*deviations):
    return hs.ImportReport("test", (hs.SourceFile("source.step", SHA),), tuple(deviations))


def _own_report(part):
    surface = loft(part)
    return _report(_deviation(part, surface.points, loft_triangles(surface)))


def _rows(m, name="source_position"):
    return [r for r in m.report.results if r.name == name]


def test_the_gate_passes_a_part_that_is_on_its_source():
    v, plan = _boat()
    report = _own_report(v.part("front_foil", hs.Foil))
    assert report.deviations[0].on_surface_max_m < 1e-12
    assert report.deviations[0].coverage_max_m < 1e-12
    m = hs.mesh(v, plan, import_report=report)
    (row,) = _rows(m)
    assert row.passed and row.part == "front_foil" and row.value < 1e-10
    assert m.import_report is report
    table = m.report.table().splitlines()
    assert any(line.startswith("source_position") and "front_foil" in line for line in table)
    assert GATES[-1] == "source_position" and len(GATES) == 9


def test_a_shifted_source_fails_by_name():
    v, plan = _boat()
    own = _own_report(v.part("front_foil", hs.Foil))
    shifted = dataclasses.replace(own.deviations[0], on_surface_max_m=0.003)
    report = _report(shifted)
    (row,) = _rows(hs.mesh_unchecked(v, plan, import_report=report))
    assert not row.passed and row.value == pytest.approx(0.003 / 0.12)
    assert "front_foil" in row.message and "3 mm" in row.message and "1.2 mm" in row.message
    assert "1.2 mm" in row.limit
    with pytest.raises(GateFailed, match="source_position on front_foil"):
        hs.mesh(v, plan, import_report=report)


def test_a_mirrored_source_fails():
    v, plan = _boat()
    part = v.part("front_foil", hs.Foil)  # NACA 4412, root chord 0.14 m, all sections at z = 0.45 m
    surface = loft(part)
    mirrored = surface.points.copy()
    mirrored[:, 2] = 2.0 * 0.45 - mirrored[:, 2]  # z negated about the plane of the foil
    triangles = loft_triangles(surface)
    triangles_mirrored = triangles.copy()
    triangles_mirrored[..., 2] = 2.0 * 0.45 - triangles_mirrored[..., 2]
    deviation = _deviation(part, mirrored, triangles_mirrored)
    assert deviation.coverage_max_m > 2e-3
    assert deviation.coverage_max_m > position_limit_m(part)
    (row,) = _rows(hs.mesh_unchecked(v, plan, import_report=_report(deviation)))
    assert not row.passed and "front_foil" in row.message


def test_a_stale_report_fails_with_the_word_stale():
    v, _ = _boat()
    report = _own_report(v.part("front_foil", hs.Foil))
    old = v.part("front_foil", hs.Foil)
    tip = dataclasses.replace(old.sections[0], chord_m=0.11)
    changed = dataclasses.replace(old, sections=(tip, *old.sections[1:]))
    v2 = with_parts(v, front_foil=changed)
    (row,) = _rows(hs.mesh_unchecked(v2, hs.Solve(**PLAN), import_report=report))
    assert not row.passed
    assert "stale" in row.message and "front_foil" in row.message
    assert part_shape_id(changed) in row.message


# The report keys on the shape (Task 7 fix round 1, ruling U9; design 6.6, rule K0 of 6.7): an
# edit of the mechanism keeps the gate row of a kept mesh and of a new mesh equal.

MINIPOC = Path(__file__).resolve().parents[2] / "vessels" / "minipoc" / "project"


@cache
def _minipoc():
    """The saved MiniPOC and its mesh with its import report."""
    saved = hs.Project.load(MINIPOC)
    return saved, hs.mesh(saved.craft, saved.solve, import_report=saved.import_report)


def _edited(craft, edit):
    """`craft` made again from its document after `edit(doc)`."""
    doc = hs.to_document(craft)
    edit(doc)
    return hs.from_document(doc)


def _set_records(doc, kind, name, **fields):
    """Set `fields` in each record of the type `kind` and the name `name` of `doc`, at each
    depth: a joint is in the chain of each part on it."""
    if isinstance(doc, dict):
        if doc.get("type") == kind and doc.get("name") == name:
            doc.update(fields)
        for value in doc.values():
            _set_records(value, kind, name, **fields)
    elif isinstance(doc, list):
        for value in doc:
            _set_records(value, kind, name, **fields)


_MECHANISM_EDITS = {
    # yaw_port is the parent of rake_port: it is in the `on` chain of rudder_port and
    # elevator_port, two parts that the report names.
    "a joint travel": (lambda doc: _set_records(doc, "Joint", "yaw_port", limits_rad=[-0.6, 0.6]),
                       ("rudder_port", "elevator_port")),
    "a flap travel": (lambda doc: _set_records(doc, "Flap", "flap_port", limits_rad=[-0.3, 0.3]),
                      ("front_foil",)),
}


@pytest.mark.parametrize("edit", list(_MECHANISM_EDITS))
def test_an_edit_of_the_mechanism_keeps_one_verdict_of_the_report(edit):
    saved, old = _minipoc()
    change, parts = _MECHANISM_EDITS[edit]
    edited = _edited(saved.craft, change)
    assert edited.ids.shape == saved.craft.ids.shape
    assert edited.ids.mechanism != saved.craft.ids.mechanism
    report = saved.import_report
    assert report is not None
    for name in parts:
        before, after = saved.craft.part(name), edited.part(name)
        # The whole part document moved (the old part id); the shape id did not.
        assert hs.identity(hs.to_document(after)) != hs.identity(hs.to_document(before))
        deviation = report.of(after)
        assert deviation is not None
        assert part_shape_id(after) == part_shape_id(before) == deviation.part_id
    # The kept mesh: the build accepts it.
    sim = hs.build(edited, old, dataclasses.replace(saved.solve, engine="reference"))
    assert sim.mesh is old
    # A new mesh: all gates pass (no GateFailed), and the rows of `source_position` are the rows
    # of the kept mesh.
    new = hs.mesh(edited, saved.solve, import_report=report)
    assert all(row.passed for row in _rows(new)) and len(_rows(new)) == len(report.deviations)
    assert _rows(new) == _rows(old)
    assert new.report.document() == old.report.document()


def test_an_edit_of_a_section_makes_the_report_stale():
    saved, _ = _minipoc()
    report = saved.import_report
    assert report is not None

    def wider(doc):
        (rudder,) = [part for part in doc["parts"] if part["name"] == "rudder_port"]
        rudder["sections"][0]["chord_m"] *= 1.01

    edited = _edited(saved.craft, wider)
    assert edited.ids.shape != saved.craft.ids.shape
    part = edited.part("rudder_port")
    deviation = report.of(part)
    assert deviation is not None
    old_id = deviation.part_id
    assert part_shape_id(part) != old_id
    m = hs.mesh_unchecked(edited, saved.solve, import_report=report)
    rows = {row.part: row for row in _rows(m)}
    assert not rows["rudder_port"].passed
    assert rows["rudder_port"].message.startswith(
        f"stale report: the deviation of rudder_port was measured on the part with id {old_id}, "
        f"the part is now {part_shape_id(part)}; import or measure rudder_port again. The stale "
        "measure: rudder_port is "
    )
    assert all(row.passed for name, row in rows.items() if name != "rudder_port")


def test_no_report_means_no_row():
    v, plan = _boat()
    m = hs.mesh(v, plan)
    assert _rows(m) == [] and m.import_report is None
    assert "source_position" not in m.report.table()


def test_a_part_not_in_the_report_gets_no_row():
    v, plan = _boat()
    m = hs.mesh(v, plan, import_report=_own_report(v.part("front_foil", hs.Foil)))
    assert [r.part for r in _rows(m)] == ["front_foil"]
    assert {r.part for r in m.report.results if r.name == "step_ratio"} == {
        "front_foil", "front_strut", "elevator", "rudder"
    }


def test_the_gate_row_comes_after_the_other_gates_of_its_part():
    v, plan = _boat()
    m = hs.mesh(v, plan, import_report=_own_report(v.part("front_foil", hs.Foil)))
    names = [r.name for r in m.report.results if r.part == "front_foil"]
    assert names == list(GATES)


def test_a_report_that_names_an_unknown_or_a_non_lifting_part_is_refused():
    v, plan = _boat()
    good = _own_report(v.part("front_foil", hs.Foil)).deviations[0]
    ghost = dataclasses.replace(good, part="front_fiol")
    prop = dataclasses.replace(good, part="prop")              # a part, not a lifting part
    with pytest.raises(InvalidDefinition, match="front_fiol") as caught:
        hs.mesh_unchecked(v, plan, import_report=_report(good, ghost, prop))
    assert caught.value.data["unknown"] == ["front_fiol"]
    assert caught.value.data["not_lifting"] == ["prop"]
    assert "prop" in caught.value.message
    with pytest.raises(InvalidDefinition, match="ImportReport"):
        hs.mesh(v, plan, import_report="report.json")  # type: ignore[arg-type]


def test_the_limit_is_one_percent_of_the_mean_chord():
    v, _ = _boat()
    assert POSITION_LIMIT == 0.01
    # The elevator of the reference boat has the chord 0.08 m at each of its three sections.
    assert position_limit_m(v.part("elevator", hs.Foil)) == pytest.approx(0.01 * 0.08)


def test_a_degenerate_triangle_is_its_longest_edge():
    line = np.array([[[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [1.0, 0.0, 0.0]]])  # zero area
    point = np.array([[0.0, 0.0, 0.0]])
    dot = np.array([[[1.0, 1.0, 1.0], [1.0, 1.0, 1.0], [1.0, 1.0, 1.0]]])  # one point
    pts = np.array([[1.5, 0.0, 3.0], [-1.0, 0.0, 0.0], [3.0, 4.0, 0.0], [0.5, 0.0, 0.0]])
    got = distance_to_triangles(pts, line)
    assert not np.isnan(got).any()
    assert got == pytest.approx([3.0, 1.0, np.hypot(1.0, 4.0), 0.0], abs=1e-12)
    assert distance_to_triangles(point, dot) == pytest.approx([np.sqrt(3.0)], abs=1e-12)


def _brute(points, triangles):
    """The distance by sampling each triangle densely: an upper bound within the sample step."""
    s = np.linspace(0.0, 1.0, 81)
    u, w = np.meshgrid(s, s)
    keep = u + w <= 1.0
    u, w = u[keep], w[keep]
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    samples = (a[:, None] + u[None, :, None] * (b - a)[:, None] + w[None, :, None] * (c - a)[:, None])
    samples = samples.reshape(-1, 3)
    return np.array([np.min(np.linalg.norm(samples - p, axis=1)) for p in points])


def test_the_distance_matches_a_dense_sample_of_random_triangles():
    rng = np.random.default_rng(3)
    triangles = rng.uniform(-1.0, 1.0, (40, 3, 3))
    points = rng.uniform(-1.5, 1.5, (30, 3))
    exact = distance_to_triangles(points, triangles)
    sampled = _brute(points, triangles)
    assert np.all(exact <= sampled + 1e-12)          # the exact distance is never larger
    assert np.all(sampled - exact < 0.05)            # and the sample step bounds the gap


def _closest_by_regions(p, triangles):
    """An independent reference: the distance from one point to each triangle, by the Voronoi
    regions of the triangle (Ericson, Real-Time Collision Detection, 5.1.5). Non-degenerate
    triangles only."""
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    ab, ac, ap, bp, cp = b - a, c - a, p - a, p - b, p - c
    d1, d2 = np.sum(ab * ap, 1), np.sum(ac * ap, 1)
    d3, d4 = np.sum(ab * bp, 1), np.sum(ac * bp, 1)
    d5, d6 = np.sum(ab * cp, 1), np.sum(ac * cp, 1)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    with np.errstate(divide="ignore", invalid="ignore"):
        face = a + ab * (vb / (va + vb + vc))[:, None] + ac * (vc / (va + vb + vc))[:, None]
        on_ab = a + ab * (d1 / (d1 - d3))[:, None]
        on_ac = a + ac * (d2 / (d2 - d6))[:, None]
        on_bc = b + (c - b) * ((d4 - d3) / ((d4 - d3) + (d5 - d6)))[:, None]
    q = face
    q = np.where(((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0))[:, None], on_bc, q)
    q = np.where(((vb <= 0) & (d2 >= 0) & (d6 <= 0))[:, None], on_ac, q)
    q = np.where(((d6 >= 0) & (d5 <= d6))[:, None], c, q)
    q = np.where(((vc <= 0) & (d1 >= 0) & (d3 <= 0))[:, None], on_ab, q)
    q = np.where(((d3 >= 0) & (d4 <= d3))[:, None], b, q)
    q = np.where(((d1 <= 0) & (d2 <= 0))[:, None], a, q)
    return np.linalg.norm(p - q, axis=1)


def test_the_bounding_pass_keeps_the_nearest_triangle():
    # 6000 small triangles: many blocks of points, and the bounding-sphere pass drops most
    # (point, triangle) pairs. The reference is a dense computation by another method.
    rng = np.random.default_rng(5)
    centres = rng.uniform(-5.0, 5.0, (6000, 1, 3))
    triangles = centres + rng.uniform(-0.05, 0.05, (6000, 3, 3))
    points = rng.uniform(-5.0, 5.0, (700, 3))
    got = distance_to_triangles(points, triangles)
    for k in rng.choice(points.shape[0], 40, replace=False):
        assert got[k] == pytest.approx(_closest_by_regions(points[k], triangles).min(), abs=1e-14)


def test_the_distance_matches_the_regions_of_random_triangles():
    rng = np.random.default_rng(8)
    triangles = rng.uniform(-1.0, 1.0, (300, 3, 3))
    points = rng.uniform(-1.5, 1.5, (200, 3))
    got = distance_to_triangles(points, triangles)
    want = [_closest_by_regions(p, triangles).min() for p in points]
    assert got == pytest.approx(want, abs=1e-12)


def test_the_inputs_are_checked():
    tri = np.zeros((1, 3, 3))
    with pytest.raises(InvalidGeometry, match="triangles"):
        distance_to_triangles(np.zeros((2, 3)), np.zeros((2, 3)))
    with pytest.raises(InvalidGeometry, match="points"):
        distance_to_triangles(np.zeros((2, 2)), tri)
    with pytest.raises(InvalidGeometry, match="no triangle"):
        distance_to_triangles(np.zeros((2, 3)), np.zeros((0, 3, 3)))
    with pytest.raises(InvalidGeometry, match="finite"):
        distance_to_triangles(np.array([[np.nan, 0.0, 0.0]]), tri)
    assert distance_to_triangles(np.zeros((0, 3)), tri).shape == (0,)


def test_loft_triangles_split_each_quad_from_its_first_corner():
    surface = loft(hs.reference_boat().part("front_foil", hs.Foil))
    triangles = loft_triangles(surface)
    assert triangles.shape == (2 * surface.quads.shape[0] + surface.tris.shape[0], 3, 3)
    q = surface.quads[0]
    p = surface.points
    assert np.array_equal(triangles[0], p[[q[0], q[1], q[2]]])
    assert np.array_equal(triangles[1], p[[q[0], q[2], q[3]]])
    assert np.array_equal(triangles[-1], p[surface.tris[-1]])
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    volume = np.sum((a - p.mean(0)) * np.cross(b - p.mean(0), c - p.mean(0))) / 6.0
    assert volume == pytest.approx(surface.volume_m3(), rel=1e-12)


def test_the_import_report_keyword_and_field_have_one_name():
    """The import report is `import_report` where it is passed or held; `report` is the gate
    report of a mesh only."""
    v, plan = _boat()
    report = _own_report(v.part("front_foil", hs.Foil))
    for make in (hs.mesh, hs.mesh_unchecked):
        with pytest.raises(TypeError):
            make(v, plan, report=report)  # type: ignore[call-arg]
        made = make(v, plan, import_report=report)
        assert made.import_report is report and isinstance(made.report, hs.GateReport)
    project = hs.Project(v, plan, import_report=report)
    assert project.import_report is report and not hasattr(project, "report")
    shown = hs.describe(v, plan, import_report=report).document()["import_report"]
    assert shown["parts"][0]["part"] == "front_foil"


def test_the_gate_does_not_judge_the_uncovered_part():
    """`uncovered_max_m` (source points outside the end section planes) is a number for a person:
    a part cut short by 1 m still passes `source_position`."""
    v, plan = _boat()
    own = _own_report(v.part("front_foil", hs.Foil)).deviations[0]
    assert own.uncovered_max_m == 0.0
    short = dataclasses.replace(own, uncovered_max_m=1.0)
    (row,) = _rows(hs.mesh_unchecked(v, plan, import_report=_report(short)))
    assert row.passed
    with pytest.raises(InvalidDefinition, match="uncovered_max_m"):
        dataclasses.replace(own, uncovered_max_m=-1e-3)
    with pytest.raises(InvalidDefinition, match="uncovered_max_m"):
        dataclasses.replace(own, uncovered_max_m=float("inf"))
