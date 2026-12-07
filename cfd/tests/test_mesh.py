"""The mesher: the structured 13-block C-grid of the spike, as a plan of `blockMeshDict`.
No test here runs OpenFOAM."""

import re
from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
import pytest
from hydrosandbox_cfd.mesh import MeshRefused, first_cell, plan_mesh
from hydrosandbox_cfd.shape import hinge_point, section_points, trailing_edge_gap

import hydrosandbox as hs

ROOT = Path(__file__).resolve().parents[2]
RE_TOLL = 1.43e6


def _front(path: Path, tmp_path_factory) -> tuple[hs.Airfoil, float]:
    """The airfoil and the hinge of the flapped table job of a craft file."""
    loaded = hs.load(str(path))
    assert loaded.solve is not None
    store = hs.store.Store(tmp_path_factory.mktemp("store"))
    job = next(j for j in hs.tables_needed(loaded.craft, loaded.solve, store=store)
               if j.hinge_x_over_c is not None)
    assert job.hinge_x_over_c is not None
    return job.airfoil, job.hinge_x_over_c


@pytest.fixture(scope="module")
def naca0009() -> hs.Airfoil:
    """The NACA 0009 of the Toll check: blunt trailing edge, gap 0.00189 c."""
    shape = asb.Airfoil("naca0009").repanel(n_points_per_side=120)
    return hs.Airfoil.from_points("naca0009", np.asarray(shape.coordinates, float))


@pytest.fixture(scope="module")
def poc(tmp_path_factory) -> tuple[hs.Airfoil, float]:
    return _front(ROOT / "vessels/poc/poc.py", tmp_path_factory)


@pytest.fixture(scope="module")
def minipoc(tmp_path_factory) -> tuple[hs.Airfoil, float]:
    return _front(ROOT / "vessels/minipoc/minipoc.py", tmp_path_factory)


@pytest.fixture(scope="module")
def naca_medium(naca0009):
    points = section_points(naca0009, 0.8, 0.0)
    return plan_mesh(points, hinge_point(naca0009, 0.8), RE_TOLL)


def _plan(airfoil: hs.Airfoil, hinge: float, flap_deg: float, re: float = 1e6, f: float = 1.0):
    points = section_points(airfoil, hinge, np.radians(flap_deg))
    return plan_mesh(points, hinge_point(airfoil, hinge), re, f=f)


def _mesh_points(plan) -> np.ndarray:
    """The x, y of each vertex, of each polyLine point and of each wall mesh point of the plan."""
    d = plan.block_mesh_dict
    pts = [np.asarray(d["vertices"], float)[:, :2], plan.wall_points]
    edges = d["edges"]
    for i, item in enumerate(edges):
        if item == "polyLine":
            pts.append(np.asarray(edges[i + 3], float)[:, :2])
    return np.vstack(pts)


def test_first_cell():
    assert first_cell(1.43e6) == 2.16e-5
    # 2.16e-5 * (Re / 1.43e6) ** -0.9 (spec 5.2).
    assert abs(first_cell(1e6) - 2.98e-5) < 1e-7
    assert abs(first_cell(3e6) - 1.11e-5) < 1e-7
    assert abs(first_cell(6e5) - 4.72e-5) < 1e-7


def test_the_wall_layer_of_the_medium_grid(naca_medium):
    """The layer values of spec 5.2 at Re 1.43e6: first cell 2.16e-5 c, growth 1.162, 82 cells,
    43 of them to 0.085 c."""
    layer = naca_medium.layer
    assert layer["n_normal"] == 82
    assert layer["n_inner"] == 43
    assert abs(layer["first_cell"] - 2.16e-5) < 0.01 * 2.16e-5
    assert abs(layer["growth"] - 1.162) < 5e-4
    assert abs(layer["inner_height"] - 0.085) < 0.002


@pytest.mark.parametrize("re", [6e5, 1e6, 3e6])
def test_the_first_cell_follows_the_reynolds_number(naca0009, re):
    """The first cell of the plan is `first_cell(re)` within 1 % (the cell count normal to the
    wall is a whole number, so the value moves a little: -0.6 % at Re 3e6)."""
    plan = _plan(naca0009, 0.8, 0.0, re=re)
    assert abs(plan.layer["first_cell"] / first_cell(re) - 1) < 0.01


def test_a_vertex_is_at_the_hinge_on_each_side(naca0009):
    plan = _plan(naca0009, 0.8, 0.0, re=RE_TOLL)
    w = plan.wall_points
    ile = int(np.argmin(w[:, 0]))
    assert np.any(w[:ile, 0] == 0.8)
    assert np.any(w[ile:, 0] == 0.8)


def test_the_mesh_of_a_mirror_section_is_a_mirror(naca0009):
    """The aerosandbox points of the NACA 0009 are a mirror within 7e-16 only; the far points
    (30 c out) make that about 2e-12. So the section here is the exact mirror of their upper
    side (it moves no point by more than 7e-16)."""
    points = section_points(naca0009, 0.8, 0.0)
    ile = int(np.argmin(points[:, 0]))
    upper = points[: ile + 1]
    mirror_section = np.vstack([upper, upper[::-1][1:] * np.array([1.0, -1.0])])
    mirror_section[ile, 1] = 0.0
    assert np.abs(mirror_section - points).max() < 1e-15
    pts = _mesh_points(plan_mesh(mirror_section, (0.8, 0.0), RE_TOLL))
    mirror = pts * np.array([1.0, -1.0])
    worst = 0.0
    for chunk in np.array_split(pts, max(1, len(pts) // 500)):
        dist = np.hypot(chunk[:, None, 0] - mirror[None, :, 0],
                        chunk[:, None, 1] - mirror[None, :, 1])
        worst = max(worst, float(dist.min(axis=1).max()))
    assert worst < 1e-12


def test_the_cell_count_scales_with_f(naca0009, naca_medium):
    fine = _plan(naca0009, 0.8, 0.0, re=RE_TOLL, f=0.70710678)
    ratio = fine.n_cells / naca_medium.n_cells
    assert 1.9 <= ratio <= 2.1
    # The spike grid with hTE = 9.45e-5 (= base / 20) had 66 734 cells (ruling R7, 2026-12-07).
    assert abs(naca_medium.n_cells - 66734) < 0.05 * 66734


@pytest.mark.parametrize("which", ["poc", "minipoc"])
def test_the_base_is_resolved(which, request):
    airfoil, hinge = request.getfixturevalue(which)
    plan = _plan(airfoil, hinge, 0.0)
    gap = trailing_edge_gap(section_points(airfoil, hinge, 0.0))
    assert plan.hte == min(6e-4, gap / 20)
    assert plan.base_cells >= 20


def test_a_closed_trailing_edge_is_refused():
    airfoil = hs.Airfoil.naca4("0009")
    with pytest.raises(MeshRefused, match="trailing edge"):
        _plan(airfoil, 0.8, 0.0)


@pytest.mark.parametrize("which", ["poc", "minipoc"])
@pytest.mark.parametrize("flap_deg", [-10.0, 0.0, 5.0, 10.0])
def test_flaps_up_to_10_deg_mesh_with_no_fold(which, flap_deg, request):
    airfoil, hinge = request.getfixturevalue(which)
    plan = _plan(airfoil, hinge, flap_deg)
    assert plan.n_cells > 0


def test_the_poc_at_flap_15_meshes_or_names_the_fold(poc):
    """Review focus 4: the POC at its flap stop meshes with no fold, or the refusal names the
    fold and its place."""
    airfoil, hinge = poc
    try:
        plan = _plan(airfoil, hinge, 15.0)
    except MeshRefused as refused:
        assert "fold" in str(refused)
        assert re.search(r"x = [0-9.]+", str(refused))
    else:
        assert plan.n_cells > 0


def test_a_fold_is_refused_before_blockmesh(naca0009):
    points = section_points(naca0009, 0.8, 0.0)
    ile = int(np.argmin(points[:, 0]))
    upper = points[: ile + 1]               # trailing edge to leading edge, x goes down
    k = int(np.argmax(upper[:, 0] < 0.71))  # first upper point forward of x = 0.71
    xs = np.array([0.70, 0.72, 0.69])       # the wall goes forward, back, then forward again
    order = np.argsort(upper[:, 0])
    ys = np.interp(xs, upper[order, 0], upper[order, 1])
    zigzag = np.vstack([points[:k], np.column_stack([xs, ys]), points[k + 1:]])
    with pytest.raises(MeshRefused, match="fold") as refused:
        plan_mesh(zigzag, (0.8, 0.0), RE_TOLL)
    found = re.search(r"x = ([0-9.]+)", str(refused.value))
    assert found is not None
    assert abs(float(found.group(1)) - 0.70) < 0.03
