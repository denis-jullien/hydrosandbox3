# tests/export/test_paraview.py
import json
import shutil
import subprocess

import numpy as np
import pytest
from helpers import read_vtp

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.export.vtk import to_display
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.mesh import Mesh


def _mesh():
    v = hs.reference_boat()
    return hs.mesh(v, hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)))

def test_export_writes_one_set_of_files_per_part(tmp_path):
    files = hs.export.paraview(_mesh(), tmp_path)
    names = {f.name for f in files}
    assert {"lattice_front_foil.vtp", "collocation_front_foil.vtp", "loft_front_foil.vtp", "index.json"} <= names
    assert json.loads((tmp_path / "index.json").read_text())["frame"] == "display, z up"

@pytest.mark.skipif(shutil.which("pvpython") is None, reason="ParaView is not installed")
def test_paraview_reads_the_lattice(tmp_path):
    m = _mesh()
    hs.export.paraview(m, tmp_path)
    lat = m.lattices["front_foil"]
    cells = (lat.nodes.shape[0] - 1) * (lat.nodes.shape[1] - 1)
    code = ("from paraview.simple import XMLPolyDataReader; "
            f"r = XMLPolyDataReader(FileName=[r'{tmp_path / 'lattice_front_foil.vtp'}']); "
            "r.UpdatePipeline(); print(r.GetDataInformation().GetNumberOfCells())")
    out = subprocess.run(["pvpython", "-c", code], capture_output=True, text=True, timeout=120)  # noqa: PLW1510
    assert out.stdout.strip().splitlines()[-1] == str(cells)


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.


PARTS = ("front_foil", "front_strut", "elevator", "rudder")


def test_files_are_in_vessel_order_and_the_index_lists_them(tmp_path):
    folder = tmp_path / "new" / "run"  # does not exist yet
    files = hs.export.paraview(_mesh(), folder)
    expected = [f"{kind}_{part}.vtp" for part in PARTS
                for kind in ("lattice", "rings", "collocation", "loft")]
    assert [f.name for f in files] == expected + ["index.json"]
    assert all(f.parent == folder and f.is_file() for f in files)
    index = json.loads((folder / "index.json").read_text())
    assert index == {"frame": "display, z up", "files": expected}


def test_lattice_file_is_in_display_axes(tmp_path):
    m = _mesh()
    hs.export.paraview(m, tmp_path)
    lat = m.lattices["front_foil"]
    n_span, n_chord = lat.flap.shape
    back = read_vtp(tmp_path / "lattice_front_foil.vtp")
    assert np.allclose(back["points"], to_display(lat.nodes).reshape(-1, 3), rtol=0, atol=1e-12)
    assert set(back["cells"]) == {"flap", "strip", "chord_index", "normal"}
    assert back["cells"]["flap"].tolist() == lat.flap.ravel().tolist()
    assert sorted(set(back["cells"]["flap"].tolist())) == [-1, 0, 1]
    assert back["cells"]["strip"].tolist() == np.repeat(np.arange(n_span), n_chord).tolist()
    assert back["cells"]["chord_index"].tolist() == np.tile(np.arange(n_chord), n_span).tolist()
    normal = back["cells"]["normal"]
    assert np.allclose(normal, to_display(lat.normals).reshape(-1, 3), rtol=0, atol=1e-12)
    assert np.all(normal[:, 2] > 0.9)  # the upper side of the front foil is up in display axes
    # Each quad turns about its normal by the right-hand rule.
    p = back["points"]
    quads = np.array(back["polys"])
    turn = np.cross(p[quads[:, 2]] - p[quads[:, 0]], p[quads[:, 3]] - p[quads[:, 1]])
    assert np.all(np.sum(turn * normal, axis=1) > 0.0)


def test_rings_and_collocation_files(tmp_path):
    m = _mesh()
    hs.export.paraview(m, tmp_path)
    lat = m.lattices["front_strut"]
    count = lat.flap.size
    rings = read_vtp(tmp_path / "rings_front_strut.vtp")
    assert np.allclose(rings["points"], to_display(lat.ring_nodes).reshape(-1, 3), rtol=0,
                       atol=1e-12)
    assert len(rings["polys"]) == count and set(rings["cells"]) == {"flap", "strip", "chord_index"}
    points = read_vtp(tmp_path / "collocation_front_strut.vtp")
    assert points["piece"]["NumberOfVerts"] == str(count) and points["polys"] == []
    assert np.allclose(points["points"], to_display(lat.collocation).reshape(-1, 3), rtol=0,
                       atol=1e-12)
    normal = points["point"]["normal"]
    assert np.allclose(normal, to_display(lat.normals).reshape(-1, 3), rtol=0, atol=1e-12)
    assert np.allclose(normal, [0.0, -1.0, 0.0])  # body starboard is display -y


def test_loft_file_has_quads_and_triangles(tmp_path):
    m = _mesh()
    hs.export.paraview(m, tmp_path)
    lo = m.lofts["front_foil"]
    back = read_vtp(tmp_path / "loft_front_foil.vtp")
    sizes = [len(face) for face in back["polys"]]
    assert sizes.count(4) == lo.quads.shape[0] > 0 and sizes.count(3) == lo.tris.shape[0] > 0
    assert np.allclose(back["points"], to_display(lo.points), rtol=0, atol=1e-12)
    # The volume by the divergence theorem stays positive: the faces still point out.
    p = back["points"] - back["points"].mean(axis=0)
    tris = [f for f in back["polys"] if len(f) == 3]
    tris += [[f[0], f[1], f[2]] for f in back["polys"] if len(f) == 4]
    tris += [[f[0], f[2], f[3]] for f in back["polys"] if len(f) == 4]
    t = np.array(tris)
    volume = np.sum(p[t[:, 0]] * np.cross(p[t[:, 1]], p[t[:, 2]])) / 6.0
    assert volume > 0.0 and np.isclose(volume, lo.volume_m3(), rtol=1e-9)


def test_part_with_a_loft_only(tmp_path):
    m = _mesh()
    pod = hs.Pod("pod", nose_m=(0.1, 0.0, 0.45), stations=((0.0, 0.0), (0.05, 0.02), (0.3, 0.0)))
    hand = Mesh(m.shape_id, m.code_id, m.solve, m.part_meshes, {"elevator": m.lattices["elevator"]},
                {"pod": loft(pod), "elevator": m.lofts["elevator"]}, m.report, None, (), (), ())
    files = hs.export.paraview(hand, tmp_path)
    assert [f.name for f in files] == ["loft_pod.vtp", "lattice_elevator.vtp", "rings_elevator.vtp",
                                       "collocation_elevator.vtp", "loft_elevator.vtp",
                                       "index.json"]


def test_export_refuses_a_bad_folder_or_part_name(tmp_path):
    m = _mesh()
    afile = tmp_path / "a_file"
    afile.write_text("")
    with pytest.raises(InvalidDefinition, match="not a folder"):
        hs.export.paraview(m, afile)
    hand = Mesh(m.shape_id, m.code_id, m.solve, m.part_meshes, {}, {"../up": m.lofts["rudder"]}, m.report,
                None, (), (), ())
    with pytest.raises(InvalidDefinition, match="file name"):
        hs.export.paraview(hand, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_export_functions_need_only_the_package_import():
    import sys
    code = ("import hydrosandbox as hs, inspect; "
            "print(inspect.isfunction(hs.export.paraview), inspect.isfunction(hs.export.pictures))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["True", "True"]
