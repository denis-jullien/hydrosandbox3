"""The view files (spec 5.10): the PyVista code on a synthetic slab. No OpenFOAM."""

import math
import os
import subprocess
import sys
import textwrap

import numpy as np
import pytest
from hydrosandbox_cfd import views

pv = pytest.importorskip("pyvista")


def slab(angle_deg: float = 2.0):
    """A slab: x from -2 to 4, y from -2 to 2, one cell in z, a uniform flow in cell data."""
    grid = pv.ImageData(dimensions=(61, 41, 2), spacing=(0.1, 0.1, 0.2), origin=(-2.0, -2.0, -0.1))
    a = math.radians(angle_deg)
    n = grid.n_cells
    grid.cell_data["U"] = np.tile([math.cos(a), math.sin(a), 0.0], (n, 1))
    for name in ("p", "k", "omega", "nut", "extra"):
        grid.cell_data[name] = np.linspace(0.0, 1.0, n)
    return grid


def test_streamlines_of_a_uniform_flow_are_straight():
    lines = views.streamlines(slab())
    assert lines.n_cells == 31
    slope = math.tan(math.radians(2.0))
    offset = 0
    raw = lines.lines
    while offset < len(raw):
        n = int(raw[offset])
        pts = lines.points[raw[offset + 1: offset + 1 + n]]
        assert n > 5
        # The points are float32: the slope of the whole line, not of a short step.
        assert (pts[-1, 1] - pts[0, 1]) / (pts[-1, 0] - pts[0, 0]) == pytest.approx(slope, abs=1e-6)
        offset += n + 1


def test_the_near_field_is_clipped_and_keeps_the_fields():
    field = views.near_field(slab())
    x0, x1, y0, y1 = views.NEAR_BOX
    b = field.bounds
    cell = 0.1
    assert b[0] >= x0 - cell and b[1] <= x1 + cell
    assert b[2] >= y0 - cell and b[3] <= y1 + cell
    assert sorted(field.point_data.keys()) == sorted(views.FIELDS)
    assert all(field.point_data[n].dtype == np.float32 for n in views.FIELDS)
    assert not field.cell_data.keys()
    assert np.allclose(field.points[:, 2], 0.0)


def test_thin_keeps_the_last_sample():
    idx = views.thin(5818)
    assert len(idx) <= 500
    assert np.all(np.diff(idx) > 0)
    assert idx[0] == 0 and idx[-1] == 5817
    assert np.array_equal(views.thin(300), np.arange(300))


def test_views_need_no_display(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    code = textwrap.dedent("""
        import sys, numpy as np, pyvista as pv
        assert "vtkmodules" in sys.modules
        from hydrosandbox_cfd import views
        g = pv.ImageData(dimensions=(61, 41, 2), spacing=(0.1, 0.1, 0.2), origin=(-2, -2, -0.1))
        for n in views.FIELDS:
            g.cell_data[n] = np.zeros((g.n_cells, 3)) if n == "U" else np.zeros(g.n_cells)
        assert views.near_field(g).n_points > 0
    """)
    run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                         check=False, timeout=60)
    assert run.returncode == 0, run.stderr
    light = subprocess.run(
        [sys.executable, "-c",
         ("import sys, hydrosandbox_cfd\n"
          "assert not any(m.startswith('vtkmodules') for m in sys.modules)")],
        check=False, env=env, capture_output=True, text=True, timeout=60)
    assert light.returncode == 0, light.stderr


def _case(naca0009):
    from hydrosandbox_cfd.case import SectionCase

    return SectionCase(naca0009, hinge=0.8, flap_deg=0.0, alpha_deg=2.0, re=1.43e6)


@pytest.mark.parametrize(
    ("child", "reason"),
    [
        (["-c", "import sys; sys.exit(3)"], "exit code 3"),
        (["-c", "import os, signal; os.kill(os.getpid(), signal.SIGSEGV)"], "signal 11"),
        (["-c", "import time; time.sleep(30)"], "timeout"),
    ],
)
def test_a_failed_view_child_gives_no_views_and_a_reason(naca0009, tmp_path, monkeypatch,
                                                         child, reason):
    monkeypatch.setattr(views, "CHILD", [sys.executable, *child])
    names, flag = views.run_views(tmp_path, tmp_path, _case(naca0009), timeout=2.0)
    assert names == {}
    assert flag is not None
    assert flag.startswith("views not written: ")
    assert reason in flag


@pytest.mark.parametrize("code", [
    "pass",  # exit 0 and no output
    "print('noise at exit')",  # a last line that is not JSON
    "print('[1, 2]')",  # JSON, but not a dict
])
def test_a_view_child_with_bad_output_gives_no_views_and_a_reason(naca0009, tmp_path,
                                                                    monkeypatch, code):
    monkeypatch.setattr(views, "CHILD", [sys.executable, "-c", code])
    assert views.run_views(tmp_path, tmp_path, _case(naca0009), timeout=10.0) == (
        {}, "views not written: bad output")


def test_the_reason_of_a_failed_view_child_holds_no_path(naca0009, tmp_path, monkeypatch):
    code = ("import sys; print('Traceback ...', file=sys.stderr); "
            "print('FileNotFoundError: /home/someone/case/views/field.vtp', file=sys.stderr); "
            "sys.exit(1)")
    monkeypatch.setattr(views, "CHILD", [sys.executable, "-c", code])
    names, flag = views.run_views(tmp_path, tmp_path, _case(naca0009), timeout=10.0)
    assert (names, flag) == ({}, "views not written: exit code 1 (FileNotFoundError)")
    assert "/home/someone" in (tmp_path / "views" / "child.log").read_text()


def test_a_good_view_child_gives_its_names(naca0009, tmp_path, monkeypatch):
    code = "import json; print('noise'); print(json.dumps({'field': 'views/field.vtp'}))"
    monkeypatch.setattr(views, "CHILD", [sys.executable, "-c", code])
    assert views.run_views(tmp_path, tmp_path, _case(naca0009)) == (
        {"field": "views/field.vtp"}, None)


def test_the_history_has_a_urans_block_only_for_a_urans_run_folder(tmp_path, monkeypatch):
    def fake(folder, alpha_deg, hinge):
        n = 5818 if folder.name != "urans" else 1400
        it = np.arange(n, dtype=float) * (1.0 if folder.name != "urans" else 2e-4)
        return {k: np.full(n, 0.5) for k in ("cl", "cd", "cm", "ch", "ch_f")} | {"it": it}

    monkeypatch.setattr(views.post, "history", fake)
    steady = views._history_file(tmp_path, tmp_path, 2.0, 0.8)
    assert steady["urans"] is None
    assert len(steady["steady"]["samples"]["it"]) == 500
    both = views._history_file(tmp_path, tmp_path / "urans", 2.0, 0.8)
    assert both["urans"]["steps"] == 1400
    assert len(both["urans"]["samples"]["it"]) <= 500
    assert both["urans"]["window"]["last"] == pytest.approx(1399 * 2e-4)
    assert both["urans"]["window"]["first"] > 0.0


def test_the_view_child_starts_in_its_own_session(naca0009, tmp_path, monkeypatch):
    seen = {}

    def run(argv, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 1, "", "")

    monkeypatch.setattr(views.subprocess, "run", run)
    views.run_views(tmp_path, tmp_path, _case(naca0009), timeout=2.0)
    assert seen["start_new_session"] is True
