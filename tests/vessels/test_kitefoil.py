"""The kitefoil vessel of `vessels/kitefoil/define.py`.

The default tests read the saved project (`vessels/kitefoil/project/`): they need no CAD kernel.
The tests that open the STEP file have the marker `cad_slow` (`pixi run test-cad`)."""

import hashlib
import math
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.mesh.gates import step_ratios
from vessels.kitefoil.define import SOLIDS, TABLES, binding, project, solve, tables

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "vessels" / "kitefoil" / "project"
DEG = math.pi / 180.0
LIFTING = ("front_wing", "stabiliser", "mast")
MIRROR = np.array([1.0, -1.0, 1.0])


@pytest.fixture(scope="module")
def saved():
    return hs.Project.load(PROJECT)


@pytest.fixture(scope="module")
def made(saved):
    return hs.mesh(saved.craft, saved.solve, import_report=saved.import_report)


def test_all_gates_pass_on_the_saved_project(made):
    assert made.report.passed, made.report.table()
    rows = [r.part for r in made.report.results if r.name == "source_position"]
    assert sorted(rows) == sorted(LIFTING)


def test_the_speed_range_is_the_range_of_use_inside_the_limits_with_a_margin(saved, made):
    """3.0 to 5.0 m/s, about the tank speeds 3.5 and 4.0 m/s. At each end the step ratio of each
    lifting part is inside the limits of the `step_ratio` gate by more than 1 %."""
    plan = saved.solve
    assert plan.dt_s == 0.005 and plan.reference_speed_ms == 4.0
    assert plan.speed_range_ms == (3.0, 5.0)
    low, high = plan.step_ratio_limits
    for part in saved.craft.lifting_parts():
        for ratio in step_ratios(made.of(part), plan):   # the lattice of the mesh
            assert 1.01 * low < ratio < high / 1.01, (part.name, ratio)


def test_the_normals_gate_judges_every_spanwise_pair_of_the_wing(saved, made):
    """Each station of the wing bends a little (the tips curve down). The wing has no hard point
    inside (design 19.13, item 1: the largest turn of its leading-edge line is 15.9 degrees), so
    its 16 strips (least_strips 16) go across the bends: the gate judges every spanwise pair of
    strips (15 of 15), against 0 or, at an edge on a bent station, against cos(bend limit); no
    pair is left out."""
    lat = made.of(saved.craft.part("front_wing", hs.Foil))
    assert lat.eta.size - 2 == 15
    (row,) = [r for r in made.report.results if r.name == "normals" and r.part == "front_wing"]
    assert row.passed and "15 of 15 spanwise pair(s) of strips judged" in row.message
    assert "left out" not in row.message


def test_reference_numbers(saved):
    wing = np.array([s.le_m for s in saved.craft.part("front_wing", hs.Foil).sections])
    stab = np.array([s.le_m for s in saved.craft.part("stabiliser", hs.Foil).sections])
    # The stations stop 0.005 of the span inside each tip; the CAD span is 0.63394 m.
    assert 0.620 <= wing[-1, 1] - wing[0, 1] <= 0.634
    assert 0.335 <= stab[-1, 1] - stab[0, 1] <= 0.3423
    chords = np.array([s.chord_m for s in saved.craft.part("front_wing", hs.Foil).sections])
    # 0.1191 m, the largest front chord of hydrosandbox2, is its chord at its station
    # y = +-0.063 m. The largest chord of the CAD is 0.11986 m at y = +-0.038 m (cuts at 1 mm
    # steps); the station at the corner of the trailing edge, y = +-0.035, has 0.11985.
    assert chords.max() == pytest.approx(0.11985, abs=5e-4)
    centre = int(np.argmin(np.abs(wing[:, 1])))
    assert wing[centre, 1] == pytest.approx(0.0, abs=1e-6)
    assert chords[centre] == pytest.approx(0.1055, abs=5e-4)
    # The twist is 1.9 to 2.5 degrees where the wing is flat (1.95 to 1.97), not at every
    # station: the twist of a station is measured in its own plane, which turns with the bend of
    # the tip (17 degrees at the end stations); there it is 1.857 (port) and 1.884 degrees
    # (starboard).
    for s in saved.craft.part("front_wing", hs.Foil).sections:
        assert 1.85 * DEG <= s.twist_rad <= 2.5 * DEG, s.twist_rad / DEG
        if abs(s.le_m[1]) < 0.21:
            assert 1.9 * DEG <= s.twist_rad <= 2.5 * DEG, s.twist_rad / DEG
    assert saved.craft.part("mast", hs.Strut).sections[-1].chord_m == pytest.approx(0.105, abs=2e-3)
    # The mast is listed top to foot: the top is at the most negative z.
    assert saved.craft.part("mast", hs.Strut).sections[0].le_m[2] < saved.craft.part("mast", hs.Strut).sections[-1].le_m[2]


def test_the_craft_is_symmetric(saved, made):
    """Port and starboard halves of each foil mirror within 1e-4 m (the cuts are exact; no half
    is a mirror of the other). The CAD is centred on its plane of symmetry to 0.1 mm."""
    for row in SOLIDS.values():
        assert row.bbox_min_m[1] + row.bbox_max_m[1] == pytest.approx(0.0, abs=1e-4)
    for foil in (saved.craft.part("front_wing", hs.Foil), saved.craft.part("stabiliser", hs.Foil)):
        sections = foil.sections
        for port, stbd in zip(sections, reversed(sections), strict=True):
            assert np.allclose(np.array(port.le_m) * MIRROR, stbd.le_m, atol=1e-4, rtol=0.0)
            assert port.chord_m == pytest.approx(stbd.chord_m, abs=1e-4)
            assert port.twist_rad * port.chord_m == pytest.approx(stbd.twist_rad * stbd.chord_m,
                                                                  abs=1e-4)
        lofted = made.loft_of(foil).points
        mirrored = lofted * MIRROR
        # Each point of the loft has a mirror point on the loft within 1e-4 m.
        gaps = np.min(np.linalg.norm(mirrored[:, None, :] - lofted[None, :, :], axis=2), axis=1)
        assert gaps.max() < 1e-4, gaps.max()
        lattice = made.of(foil)
        assert np.allclose(lattice.nodes[::-1] * MIRROR, lattice.nodes, atol=1e-4, rtol=0.0)


def test_the_stabiliser_has_negative_camber(saved, made):
    """The stabiliser is cambered toward +z (down). The station rule sets its upper side to -z:
    its airfoils have a negative camber, its normals point up and its mean surface bulges down
    from the chord line."""
    stabiliser = saved.craft.part("stabiliser", hs.Foil)
    x = np.linspace(0.1, 0.9, 9)
    for section in stabiliser.sections:
        assert np.all(section.airfoil.camber(x) < 0.0), section.airfoil.name
    lattice = made.of(stabiliser)
    assert np.all(lattice.normals[..., 2] < -0.5)  # up; the tips bend down
    nodes = lattice.nodes
    chord_line = nodes[:, :1] + lattice.x_over_c[None, :, None] * (nodes[:, -1:] - nodes[:, :1])
    middle = (lattice.x_over_c > 0.0) & (lattice.x_over_c < 1.0)
    assert np.all(nodes[:, middle, 2] > chord_line[:, middle, 2])
    front = saved.craft.part("front_wing", hs.Foil)
    assert all(np.all(s.airfoil.camber(x) > 0.0) for s in front.sections)


def test_each_section_has_its_round_end_forward(saved):
    """The guard of the binding against a reversed forward axis: each section of the three
    lifting parts is thicker at 0.05 of the chord than at 0.95 (`ROUND_NOSE_AT`)."""
    from hydrosandbox.cad.binding import ROUND_NOSE_AT

    for part in saved.craft.lifting_parts():
        for section in part.sections:
            fore, aft = section.airfoil.thickness(np.array(ROUND_NOSE_AT))
            assert fore > 2.0 * aft, (part.name, fore, aft)


def test_the_saved_documents_hold_no_path_of_this_machine(saved):
    for path in sorted(PROJECT.glob("*.json")):
        text = path.read_text()
        assert str(ROOT) not in text and "/home/" not in text, path.name
        assert "vessels/kitefoil/define.py" in text, path.name
    assert saved.binding is not None and saved.import_report is not None
    for source in (saved.binding.source, *saved.import_report.sources):
        assert not Path(source.path).is_absolute()
        assert hashlib.sha256((ROOT / source.path).read_bytes()).hexdigest() == source.sha256


@pytest.mark.cad_slow  # opens the STEP file and cuts every part
def test_the_saved_project_is_current(saved):
    pytest.importorskip("OCP")
    now = project()
    assert hs.compare(saved.craft, now.craft) == []
    assert hs.compare(saved.solve, solve()) == []
    assert saved.binding is not None and now.binding is not None
    assert hs.compare(saved.binding, now.binding) == []
    assert saved.import_report is not None and now.import_report is not None
    assert saved.import_report.sources == now.import_report.sources
    for old, new in zip(saved.import_report.deviations, now.import_report.deviations, strict=True):
        assert (old.part, old.part_id, old.points) == (new.part, new.part_id, new.points)
        for name in ("on_surface_max_m", "coverage_max_m", "mean_m", "p95_m", "uncovered_max_m"):
            assert getattr(old, name) == pytest.approx(getattr(new, name), abs=1e-5), name


@pytest.mark.cad_slow  # opens the STEP file
def test_the_solids_are_found_in_the_file():
    pytest.importorskip("OCP")
    from hydrosandbox.cad import find_solid, open_step

    the_binding = binding()
    path = ROOT / the_binding.source.path
    with open_step(path, unit=the_binding.unit, axes=the_binding.axes) as session:
        assert session.source.sha256 == the_binding.source.sha256
        table = session.solids()
        assert len(table) == len(SOLIDS) == 4
        for row in SOLIDS.values():
            assert find_solid(session, row) == row.index
        for item in the_binding.parts:
            assert find_solid(session, item.solid) == SOLIDS[item.name].index


def test_the_tables_of_the_craft_belong_to_it(saved):
    """Each section of each lifting part has a table with its `section_id` and the hinge of the
    flap of its part (None with no flap); there is no other table. The Reynolds axis covers
    `U c / nu` for each chord of the section and each speed up to 10 m/s (the plan goes to 5 m/s) (design 19.36)."""
    found = {table.section: table for table in tables()}
    needed = {}
    for part in saved.craft.lifting_parts():
        hinges = {flap.hinge_x_over_c for flap in getattr(part, "flaps", ())}
        hinge = hinges.pop() if hinges else None
        for section in part.sections:
            key = hs.section_id(section.airfoil)
            assert key in found, (part.name, section.airfoil.name)
            assert found[key].name == section.airfoil.name
            assert found[key].hinge_x_over_c == hinge, (part.name, key)
            needed.setdefault(key, []).append(section.chord_m)
    assert set(found) == set(needed) and len(found) == 40
    low, high = saved.solve.speed_range_ms[0], 10.0
    for key, chords in needed.items():
        re = found[key].re
        assert re[0] <= low * min(chords) / 1.189e-6 and re[-1] >= high * max(chords) / 1.189e-6
    print(f"{len(found)} tables, {sum(p.stat().st_size for p in TABLES.glob('*.npz'))} bytes")
