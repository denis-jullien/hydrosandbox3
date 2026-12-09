# tests/export/test_result_export.py
import dataclasses
import json
import shutil
import subprocess

import numpy as np
import pytest
from helpers import read_vtp

import hydrosandbox as hs
from hydrosandbox.export.vtk import to_display


def _result():
    """A `prescribed` run of the reference boat: 6 steps, surge 6 m/s, heave 0.2 m/s."""
    vessel = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    plan = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), free_surface="none")
    sim = hs.build(vessel, hs.mesh(vessel, plan), dataclasses.replace(plan, engine="reference"))
    case = hs.Prescribed({hs.flight.surge: 6.0, hs.flight.heave: 0.2}, duration_s=5 * plan.dt_s)
    return sim.prescribed(case)


@pytest.fixture(scope="module")
def result():
    return _result()


def test_result_export_writes_two_files_and_an_index(result, tmp_path):
    files = hs.export.result(result, tmp_path)
    assert [f.name for f in files] == ["lattice.vtp", "wake.vtp", "index.json"]
    assert all(f.parent == tmp_path and f.is_file() for f in files)
    index = json.loads((tmp_path / "index.json").read_text())
    assert index == {"frame": "display, z up", "files": ["lattice.vtp", "wake.vtp"]}


@pytest.mark.skipif(shutil.which("pvpython") is None, reason="ParaView is not installed")
def test_paraview_reads_the_result(result, tmp_path):
    hs.export.result(result, tmp_path)
    code = ("from paraview.simple import XMLPolyDataReader; "
            "from paraview import servermanager as sm; "
            "import math; "
            f"r = XMLPolyDataReader(FileName=[r'{tmp_path / 'lattice.vtp'}']); "
            "r.UpdatePipeline(); d = sm.Fetch(r); g = d.GetCellData().GetArray('gamma'); "
            "print(d.GetNumberOfCells(), "
            "sum(math.isnan(g.GetValue(i)) for i in range(g.GetNumberOfTuples())))")
    out = subprocess.run(["pvpython", "-c", code], capture_output=True, text=True, timeout=120)  # noqa: PLW1510
    assert out.returncode == 0, out.stderr
    cells, nans = out.stdout.strip().splitlines()[-1].split()
    assert int(cells) == result.fields.gamma.size
    assert int(nans) == 0


# Tests added after the brief: the content of the two files.


def test_lattice_file_holds_the_rings_in_display_axes(result, tmp_path):
    hs.export.result(result, tmp_path)
    fields = result.fields
    data = read_vtp(tmp_path / "lattice.vtp")
    rings = fields.gamma.size
    assert data["points"].shape == (4 * rings, 3)
    np.testing.assert_array_equal(data["points"], to_display(fields.corners).reshape(-1, 3))
    assert data["polys"] == [[4 * r, 4 * r + 1, 4 * r + 2, 4 * r + 3] for r in range(rings)]
    np.testing.assert_array_equal(data["cells"]["gamma"], fields.gamma)
    np.testing.assert_array_equal(data["cells"]["part"], fields.ring_part)
    assert data["types"]["part"] == "Int64"


def test_wake_file_holds_the_wake_rings(result, tmp_path):
    hs.export.result(result, tmp_path)
    fields = result.fields
    data = read_vtp(tmp_path / "wake.vtp")
    count = fields.wake_gamma.size
    assert count > 0
    np.testing.assert_array_equal(data["points"], to_display(fields.wake_corners).reshape(-1, 3))
    assert len(data["polys"]) == count
    np.testing.assert_array_equal(data["cells"]["gamma"], fields.wake_gamma)


def test_result_export_refuses_a_file_as_folder(result, tmp_path):
    path = tmp_path / "file"
    path.write_text("")
    with pytest.raises(hs.InvalidDefinition, match="is not a folder"):
        hs.export.result(result, path)
