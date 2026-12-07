"""One OpenFOAM run of a coarse NACA 0009 case (marker `openfoam`, tier `test-cfd-run`, by hand).

The case is the Toll section with the hinge at 0.8, alpha 2 deg, Re 1.43e6, f = sqrt(2). The
spike ran this case on 2026-12-07 with its own chain (`runs/pf_naca_f141_te`, ruling R2): 33 434
cells; the steady run is a limit cycle (period 12.5 iterations). Since ruling R13 the watcher
stops it at the fixed checkpoint of 4 000 iterations (measured), in 5 to 6 min on one core; cycle
means cl 0.217735, ch_f -0.0089863. The test
runs no URANS (`urans_limit=0`), so the class is "not settled" and the case gives no value.
"""

import json

import pytest
from hydrosandbox_cfd import views
from hydrosandbox_cfd.case import CaseResult, SectionCase
from hydrosandbox_cfd.foam import Scope
from hydrosandbox_cfd.run import run_case

pytestmark = pytest.mark.openfoam


def test_a_coarse_naca_0009_case_runs(naca0009, tmp_path):
    case = SectionCase(naca0009, hinge=0.8, flap_deg=0.0, alpha_deg=2.0, re=1.43e6,
                       f=1.41421356, urans_limit=0.0)
    folder = tmp_path / "case"
    with Scope() as scope:
        result = run_case(case, folder, scope)

    assert result.mesh["n_cells"] == 33434
    assert result.convergence == "not settled"
    assert result.steady["stop"] == "limit cycle"
    assert result.value is None
    assert result.urans is None
    means = result.steady["means"]
    assert means["cl"] == pytest.approx(0.217735, rel=5e-3)
    assert means["ch_f"] == pytest.approx(-0.0089863, rel=1e-2)
    # The flags of the spec rules on this grid (measured 2026-12-07): the resolved base gives
    # high aspect ratio cells (ruling R3), and the coarse first cell (3.2e-5 c) gives y+ 2.19 on
    # 2 faces at the leading-edge suction peak (x < 0.003), above the limit 2 of spec 5.6.
    # The second hinge moment is near its limit (0.085 % with 6-digit samples): its flag may
    # come or not; the record gives the number.
    flags = result.health["flags"]
    expected = ("checkMesh: high aspect ratio", "y+ max ", "cd not verified")
    for prefix in expected:
        assert sum(f.startswith(prefix) for f in flags) == 1, prefix
    others = [f for f in flags if not f.startswith(expected)]
    assert all(f.startswith("second hinge moment") for f in others), others
    assert 0.0 <= result.health["wall"]["ch_error"] < 0.01
    assert result.key == case.key

    # The four view files (spec 5.10).
    assert set(result.views) == {"field", "streamlines", "wall", "history"}
    for name in result.views.values():
        assert (folder / name).is_file()
    import pyvista as pv  # pyright: ignore[reportMissingImports]

    field = pv.read(folder / result.views["field"])
    assert sorted(field.point_data.keys()) == sorted(views.FIELDS)
    wall = json.loads((folder / result.views["wall"]).read_text())
    assert {"x", "y", "side", "cp", "cf"} <= set(wall)
    assert {"reversed_x", "near_separation_x"} <= set(wall)
    history = json.loads((folder / result.views["history"]).read_text())
    samples = history["steady"]["samples"]
    assert len(samples["it"]) <= 500
    assert samples["it"][-1] == result.steady["iterations"]
    assert history["urans"] is None

    # result.json is the last file written, and it reads back.
    record = folder / "result.json"
    newest = max((p for p in folder.rglob("*") if p.is_file()), key=lambda p: p.stat().st_mtime)
    assert newest == record
    assert CaseResult.from_json(record.read_text()) == result
    print(json.dumps({"steady": result.steady, "mesh": result.mesh["check_mesh"],
                      "health": result.health, "wall_s": result.wall_s}, indent=1))
