# tests/test_user_boat.py
# Added in the fix wave: the second fixture, a vessel as a user writes it (review recommendation).
import json

import numpy as np
from helpers import USER_PLAN, read_vtp, user_boat

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import frame_of

V = user_boat()
PLAN = hs.Solve(**USER_PLAN)
M = hs.mesh(V, PLAN)


def test_the_user_boat_passes_all_gates_at_dt_5_ms():
    assert M.report.passed, M.report.table()
    assert set(M.lattices) == {"main_foil", "mast", "elevator", "rudder"}
    assert set(M.lofts) == {"main_foil", "mast", "elevator", "rudder", "nacelle"}
    assert len(M.report.results) == 4 * 8 + 1


def test_the_user_boat_document_round_trip_is_exact():
    doc = hs.to_document(V)
    back = hs.from_document(json.loads(json.dumps(doc)))
    assert hs.to_document(back) == doc and back.id == V.id
    assert back.parts == V.parts and hs.compare(back, V) == []
    plan_doc = hs.to_document(PLAN)
    assert hs.to_document(hs.from_document(json.loads(json.dumps(plan_doc)))) == plan_doc


def test_the_user_boat_export_writes_the_files(tmp_path):
    files = hs.export.paraview(M, tmp_path)
    names = [path.name for path in files]
    assert names[-1] == "index.json" and len(names) == 4 * 4 + 1 + 1
    assert "loft_nacelle.vtp" in names and all(path.is_file() for path in files)
    lattice = read_vtp(tmp_path / "lattice_main_foil.vtp")
    assert set(np.unique(lattice["cells"]["flap"])) == {-1, 0, 1}


def test_the_user_boat_lattices_have_the_stated_winding():
    for name, lat in M.lattices.items():
        r = lat.ring_nodes
        a, b, c, d = r[:-1, :-1], r[:-1, 1:], r[1:, 1:], r[1:, :-1]   # [i,j], [i,j+1], [i+1,j+1], [i+1,j]
        normal = np.cross(c - a, d - b)
        normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
        assert (np.sum(normal * lat.normals, axis=-1) > 0.99).all(), name


def test_the_fixed_frame_gives_no_motion_and_the_pitch_joint_moves_the_tail():
    angles = {V.thing("pitch", hs.Joint).angle: 0.1}
    fixed = frame_tree_of(V).motion(frame_of(V.part("nacelle", hs.Pod)), angles)
    assert np.allclose(fixed.apply(V.part("battery", hs.PointMass).position_m), V.part("battery", hs.PointMass).position_m, atol=1e-15)
    tail = frame_tree_of(V).motion(frame_of(V.part("elevator", hs.Foil)), angles)
    moved = tail.apply(M.of(V.part("elevator", hs.Foil)).nodes[0, 0])           # (-0.9, y, 0.6), joint at x = -0.9
    y = -0.2 + 0.25 * 0.2 / 8.25                                       # 8 strips in each half (least_strips 16), free tip width 0.25
    assert np.allclose(moved, [-0.9 + 0.6 * np.sin(0.1), y, 0.6 * np.cos(0.1)], atol=1e-12)
