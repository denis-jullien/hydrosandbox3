"""The mesher: the structured 13-block C-grid of the spike, as a plan of `blockMeshDict`.
No test here runs OpenFOAM."""

import hashlib
import json
import re
from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
import pytest
from hydrosandbox_cfd.mesh import (
    CAVITY_CELL,
    CAVITY_HEIGHT,
    Channel,
    MeshRefused,
    first_cell,
    plan_mesh,
)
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
def poc(tmp_path_factory) -> tuple[hs.Airfoil, float]:
    return _front(ROOT / "tests/data/crafts/poc_front_b/poc_front_b.py", tmp_path_factory)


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


# ------------------------------------------------------------------ the channel (cavitation trial)


def _section(code: str) -> np.ndarray:
    shape = asb.Airfoil(f"naca{code}").repanel(n_points_per_side=120)
    airfoil = hs.Airfoil.from_points(f"n{code}", np.asarray(shape.coordinates, float))
    return section_points(airfoil, 0.75, 0.0)


@pytest.fixture(scope="module")
def naca4412() -> np.ndarray:
    return _section("4412")


def _channel_plan(points: np.ndarray, alpha_deg: float, f: float = 2.0):
    return plan_mesh(points, (0.75, 0.0), 8e5, f=f, channel=Channel(14 / 3, alpha_deg))


@pytest.mark.parametrize(("code", "flap", "f", "re", "digest"), [
    ("0009", 0.0, 1.41, 1.43e6, "611def18a693df30feaa"),
    ("0012", 5.0, 1.0, 1e6, "b8276e1fa5a35846bd15"),
    ("4412", -3.0, 2.0, 8e5, "888a982bea119aafceda"),
])
def test_the_channel_does_not_change_the_open_mesh(code, flap, f, re, digest):
    """The digests are those of the mesher before the channel existed (commit a267eaf0): the
    stored wet results stay valid."""
    shape = asb.Airfoil(f"naca{code}").repanel(n_points_per_side=120)
    airfoil = hs.Airfoil.from_points(f"n{code}", np.asarray(shape.coordinates, float))
    hinge = 0.7 if code == "0009" else 0.75
    plan = plan_mesh(section_points(airfoil, hinge, np.radians(flap)),
                     hinge_point(airfoil, hinge), re, f=f)
    text = json.dumps(plan.block_mesh_dict)
    assert hashlib.sha256(text.encode()).hexdigest()[:20] == digest


def _patch_edges(plan, patch: str) -> list[tuple[np.ndarray, np.ndarray]]:
    """The two end points of each block face of a patch (at z = 0)."""
    d = plan.block_mesh_dict
    v = np.asarray(d["vertices"], float)
    faces = dict(d["boundary"])[patch]["faces"]
    out = []
    for face in faces:
        a, b = (v[i][:2] for i in face if v[i][2] == 0.0)
        out.append((a, b))
    return out


@pytest.mark.parametrize("alpha", [-8.0, 0.0, 4.0, 8.0, 12.0])
def test_the_channel_walls_are_straight_and_at_the_incidence(naca4412, alpha):
    channel = Channel(14 / 3, alpha)
    plan = _channel_plan(naca4412, alpha)
    for a, b in _patch_edges(plan, "channel"):
        for p in (a, b):
            assert abs(channel.local(p)[1]) == pytest.approx(7 / 3, abs=1e-9)
    (a, b), *_ = _patch_edges(plan, "outlet")
    assert channel.local(a)[0] == pytest.approx(channel.downstream)
    assert channel.local(b)[0] == pytest.approx(channel.downstream)
    # The inlet is the half circle ahead of the straight walls, with its radius half the height.
    d = plan.block_mesh_dict
    pts = channel.local(_mesh_points(plan))
    front = pts[pts[:, 0] < -channel.upstream - 1.0]
    assert len(front) > 3
    assert pts[:, 0].min() == pytest.approx(-channel.upstream - 7 / 3, abs=1e-9)
    assert np.abs(pts[:, 1]).max() == pytest.approx(7 / 3, abs=1e-9)
    assert [name for name, _ in d["boundary"]] == [
        "foil_main", "foil_flap", "inlet", "outlet", "channel", "frontAndBack"]


@pytest.mark.parametrize("alpha", [-8.0, 4.0, 8.0, 12.0])
def test_each_half_of_the_inlet_has_cells_of_a_useful_size(naca4412, alpha):
    plan = _channel_plan(naca4412, alpha, f=1.41)
    d = plan.block_mesh_dict
    lines = [np.asarray(e, float)[:, :2] for e in d["edges"] if isinstance(e, list)]
    channel = Channel(14 / 3, alpha)
    halves = [q for q in map(channel.local, lines) if (q[:, 0] < -channel.upstream).all()]
    assert len(halves) == 4  # the upper and the lower half, each at two z
    for q in halves:
        assert len(q) >= 8
        assert np.hypot(*np.diff(q, axis=0).T).max() < 0.8


def test_the_channel_mesh_resolves_the_cavity(naca4412):
    """Above the foil the cells stay below the cap up to the height of the cavity zone."""
    plan = _channel_plan(naca4412, 4.0, f=1.0)
    y = np.asarray(plan.layer["heights"])
    step = np.diff(y)
    inside = y[1:] <= CAVITY_HEIGHT
    assert step[inside].max() <= CAVITY_CELL * 1.02
    assert plan.layer["first_cell"] == pytest.approx(first_cell(8e5), rel=0.1)


def test_the_channel_cell_count_scales_with_f(naca4412):
    coarse, fine = (_channel_plan(naca4412, 4.0, f).n_cells for f in (2.0, 2.0 / 1.41))
    assert fine / coarse == pytest.approx(1.41**2, rel=0.08)


def test_a_channel_smaller_than_its_foil_is_refused(naca4412):
    with pytest.raises(MeshRefused, match="channel"):
        plan_mesh(naca4412, (0.75, 0.0), 8e5, f=2.0, channel=Channel(0.1, 4.0))


def test_a_thinner_wall_cell_adds_few_cells_and_keeps_the_growth(naca0009):
    """`wall_cell` scales only the first cell: for y+ below 1 the whole grid need not be finer."""
    points = section_points(naca0009, 0.8, 0.0)
    usual = plan_mesh(points, (0.8, 0.0), 1.43e6)
    thin = plan_mesh(points, (0.8, 0.0), 1.43e6, wall_cell=0.4)
    assert thin.layer["first_cell"] / usual.layer["first_cell"] == pytest.approx(0.4, rel=0.01)
    assert thin.layer["growth"] == pytest.approx(usual.layer["growth"], rel=0.01)
    assert usual.n_cells < thin.n_cells < 1.12 * usual.n_cells
    np.testing.assert_array_equal(thin.wall_points, usual.wall_points)
