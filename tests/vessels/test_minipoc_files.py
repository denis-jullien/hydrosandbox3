"""The MiniPOC in the vessel files (`vessels/minipoc/minipoc.yaml`) against the MiniPOC of
`vessels/minipoc/define.py` (design 7.1 of the studio workbench).

The two crafts do not have one identity: `define.py` mirrors the port front strut and the port
rudder with the rows in the order of the starboard ones, and the mirror of the files puts the
rows of a port copy in the opposite order (guide, section 6). So the test compares the sections
(those two parts in the opposite order), the other records, the mesh plan (each part by its
name), and the loads of one captive case. The loads are compared with define.py with those two
parts in the order of the files: with the rows of define.py the port strut and the port rudder
are not the mirror image of the starboard ones, and the side force differs by 3.2e-4 N.
"""

import dataclasses
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from vessels.minipoc.define import import_report, mesh_plan, minipoc
from vessels.minipoc.make_tables import tables

ROOT = Path(__file__).parents[2]
TOP = ROOT / "vessels" / "minipoc" / "minipoc.yaml"
REVERSED_ROWS = {"front_strut_port", "rudder_port"}  # design 7.1: the mirror of the files
SECTION_TOLERANCE = 1e-12
"""Round-off of the cut, in metres (leading edge, chord), radians (twist) and chord fractions
(the points of the section): the stations of the files are the cut values of define.py, in the
axes of a piece (an offset in y), placed by `at_y_m` or `at_z_m`."""
BOUND_N = 9.09e-11
"""The loads of the captive case (N and N m): 10 times the measured difference (the test)."""
SYMMETRY_N = 1.12e-11
"""The side loads of a straight run (N and N m): 10 times the measured value (the test)."""


@pytest.fixture(scope="module")
def craft() -> Any:
    return hs.craft.load(TOP)


@pytest.fixture(scope="module")
def theirs() -> Any:
    return minipoc()


def _part(vessel: Any, name: str) -> Any:
    return getattr(vessel.parts, name)


def _plain(document: Any, drop: frozenset[str] = frozenset()) -> Any:
    """`document` with no `declared_at` at any depth and no key of `drop` at the top."""
    if isinstance(document, dict):
        return {k: _plain(v) for k, v in document.items()
                if k != "declared_at" and k not in drop}
    if isinstance(document, list):
        return [_plain(v) for v in document]
    return document


def _record(part: Any) -> Any:
    """The document of `part` with no `sections` and no `declared_at`."""
    return _plain(hs.to_document(part), frozenset({"sections"}))


def _same_sections(mine: Any, rows: Any, tolerance: float) -> None:
    assert len(mine) == len(rows)
    for a, b in zip(mine, rows, strict=True):
        np.testing.assert_allclose(a.le_m, b.le_m, rtol=0, atol=tolerance)
        assert abs(a.chord_m - b.chord_m) <= tolerance
        assert abs(a.twist_rad - b.twist_rad) <= tolerance
        assert a.airfoil.name == b.airfoil.name
        for side in ("upper", "lower"):
            ours, other = np.array(getattr(a.airfoil, side)), np.array(getattr(b.airfoil, side))
            assert ours.shape == other.shape
            np.testing.assert_allclose(ours, other, rtol=0, atol=tolerance)


def test_each_part_has_the_sections_of_define_py(craft, theirs):
    ours = craft.vessel
    assert sorted(ours.parts._fields) == sorted(theirs.parts._fields)
    for part in theirs.parts:
        mine = _part(ours, part.name)
        if hasattr(part, "sections"):
            rows = part.sections[::-1] if part.name in REVERSED_ROWS else part.sections
            _same_sections(mine.sections, rows, tolerance=SECTION_TOLERANCE)
        assert _record(mine) == _record(part), part.name


def test_the_station_tables_are_those_of_define_py():
    # The origin of the five tables: vessels/minipoc/make_tables.py, from the steps of define.py.
    made = tables()
    assert len(made) == 5
    for name, text in made.items():
        assert (TOP.parent / name).read_text() == text, name


def test_the_rows_of_two_port_parts_are_in_the_opposite_order(craft, theirs):
    # The reason why the two crafts have two identities (design 7.1).
    for name in REVERSED_ROWS:
        mine, other = _part(craft.vessel, name), _part(theirs, name)
        assert mine.sections[0].le_m[2] == pytest.approx(other.sections[-1].le_m[2], abs=1e-12)
        assert mine.sections[0].le_m[2] != pytest.approx(other.sections[0].le_m[2], abs=1e-3)
    assert hs.identity(hs.to_document(craft.vessel)) != hs.identity(hs.to_document(theirs))


def _frames(vessel: Any) -> dict[str, Any]:
    document = _plain(hs.to_document(vessel))["frames"]
    return {joint["frame"]["name"]: joint for joint in document["joints"]}


def test_the_frames_servos_shafts_and_body_are_those_of_define_py(craft, theirs):
    ours = craft.vessel
    frames = _frames(ours)
    assert frames == _frames(theirs)
    assert sorted(frames) == ["aft_rake_port", "aft_rake_stbd", "aft_yaw_port", "aft_yaw_stbd"]
    kinds = (hs.RigidBody, hs.Servo, hs.Shaft)
    names = [part.name for part in theirs.parts if isinstance(part, kinds)]
    assert len(names) == 9
    for name in names:
        assert _record(_part(ours, name)) == _record(_part(theirs, name)), name


def _plan(plan: hs.MeshPlan) -> Any:
    """The document of `plan` with the plan of each part by its name: the files and define.py
    list the parts in two orders (a mirrored piece gives its `_stbd` copy, then its `_port`
    copy), and the order is in the identity of the plan."""
    document = _plain(hs.to_document(plan))
    document["plans"] = dict(document["plans"])
    return document


def test_the_mesh_key_gives_the_plan_of_define_py(craft, theirs):
    assert craft.plan is not None
    ours, other = _plan(craft.plan), _plan(mesh_plan(theirs))
    assert ours == other
    assert len(ours["plans"]) == 7


def _captive(vessel: Any, plan: hs.MeshPlan, report: hs.ImportReport | None) -> Any:
    # The case and the configuration of the MiniPOC captive case of
    # tests/sim/test_viscous_results.py::test_a_pod_with_no_viscous_record_has_zeros: the
    # reference engine (no GPU), `hs.Config(dt_s=plan.dt_s)`, a surge of 6 m/s.
    mesh = hs.mesh(vessel, plan, import_report=report)
    sim = hs.build(vessel, mesh, hs.Config(dt_s=plan.dt_s), engine="reference")
    return sim.captive({hs.flight.surge: 6.0})


def _with_the_rows_of_the_files(vessel: Any) -> Any:
    """The craft of define.py with the rows of `front_strut_port` and `rudder_port` in the
    opposite order: the order that the mirror of the files gives (design 7.1)."""
    parts = vessel.parts
    turned = {name: dataclasses.replace(getattr(parts, name),
                                        sections=getattr(parts, name).sections[::-1])
              for name in REVERSED_ROWS}
    return hs.Vessel(vessel.name, parts._replace(**turned), frames=vessel.frames)


@pytest.fixture(scope="module")
def result(craft) -> Any:
    return _captive(craft.vessel, craft.plan, craft.import_report)


def test_one_captive_case_gives_the_same_loads(result, theirs):
    # Against define.py with the rows of its port front strut and port rudder in the order of
    # the files (define.py as it is: the test of the side force below). Measured (step 4 of
    # the plan): 9.095e-12 N (8.0e-15 of the largest load, 1136 N). The bound is 10 times that
    # value.
    other = _with_the_rows_of_the_files(theirs)
    found = _captive(other, mesh_plan(other), None)
    assert np.max(np.abs(result.total_wrench_body - found.total_wrench_body)) <= BOUND_N


def test_the_craft_of_the_files_is_mirror_symmetric(craft, result):
    # A straight run: no side force, no roll and no yaw moment, and each port part has the
    # mirror image of the loads of its starboard twin. Measured: 1.12e-12 (total), 9.6e-13
    # (a part); the bound is 10 times the larger.
    assert np.max(np.abs(result.total_wrench_body[[1, 3, 5]])) <= SYMMETRY_N
    mirror = np.array([1.0, -1.0, 1.0, -1.0, 1.0, -1.0])
    parts = craft.vessel.parts
    for stem in ("front_strut", "rudder", "elevator"):
        stbd = result.loads.of(getattr(parts, f"{stem}_stbd")).wrench_body
        port = result.loads.of(getattr(parts, f"{stem}_port")).wrench_body
        assert np.max(np.abs(stbd - mirror * port)) <= SYMMETRY_N, stem


def test_define_py_as_it_is_gives_a_side_force_on_a_straight_run_and_the_files_none(result,
                                                                                     theirs):
    # A finding for the owner (ruling W4). define.py mirrors its port front strut and port
    # rudder with the rows of the starboard ones, so its lattice is not mirror-symmetric.
    # Measured on this case: side force Fy 3.165e-4 N (2.8e-7 of the largest load), roll -8.3e-5
    # N m, yaw 1.33e-4 N m. The window 1e-4 to 1e-3 N holds the measured value with a margin; a
    # change of either craft moves it out. The files: 1.12e-12 N (the symmetry test above).
    found = _captive(theirs, mesh_plan(theirs), import_report(theirs))
    side_n = abs(float(found.total_wrench_body[1]))
    assert 1e-4 <= side_n <= 1e-3
    assert abs(float(result.total_wrench_body[1])) <= SYMMETRY_N


def test_the_hull_reference_is_in_metres_in_the_gomboc_root_frame(craft):
    # Ruling W20: MINIPOC_2m_cut.stl is in metres, x forward from the transom, y to port, z up
    # from the base line; the point (x_ref_lcb_m, 0, z_datum_m) = (0.85, 0, 0.135) m is the body
    # origin. So its box in body axes is x -0.85 to 1.15, y +-0.135, z 0.135 - 0.409 to
    # 0.135 - 0.0024 (measured 2026-11-29).
    spec = next(spec for spec in craft.references if spec.name == "hull")
    hull = hs.reference.read(spec)
    np.testing.assert_allclose(hull.points.min(axis=0), [-0.85, -0.135, -0.274], atol=1e-3)
    np.testing.assert_allclose(hull.points.max(axis=0), [1.15, 0.135, 0.1326], atol=1e-3)
