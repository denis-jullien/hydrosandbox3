"""The POC front-foil craft file `vessels/poc/poc.py` (check points of the section CFD, Task 2).
The expected values are written by hand from the sources that the comments of the craft file name
(`FrontFoil2Flap.bic`, `Parameters.bic`, `APTargets.bic` of the POC Gomboc project)."""

import math
from pathlib import Path

import pytest

import hydrosandbox as hs
from hydrosandbox.store import Store

ROOT = Path(__file__).resolve().parents[2]
CRAFT_FILE = ROOT / "vessels" / "poc" / "poc.py"
DEG = math.pi / 180.0
KNOT_MS = 1852.0 / 3600.0


@pytest.fixture(scope="module")
def loaded() -> hs.Loaded:
    return hs.load(CRAFT_FILE, params={})


def test_the_craft_has_the_front_foil_only(loaded):
    craft = loaded.craft
    assert craft.name == "poc"
    assert craft.part_names() == ("front_foil",)
    front = craft.part("front_foil")
    assert isinstance(front, hs.Foil)
    assert [flap.name for flap in front.flaps] == ["flap_port", "flap_stbd"]
    for flap in front.flaps:
        assert flap.limits_rad == pytest.approx((-10 * DEG, 15 * DEG))
    # Each flap covers the whole of its two elements (the stops of the file are no flap span).
    for flap in front.flaps:
        side = flap.name.removeprefix("flap_").capitalize()
        spans = dict(flap.span_m or ())
        assert sorted(spans) == [f"WingIB{side}", f"WingOB{side}"]
        assert all(start == 0 for start, _ in spans.values())
    assert dict(front.flaps[0].span_m or ())["WingIBPort"][1] == pytest.approx(1.44486)


def test_the_foil_is_placed_as_in_the_gomboc_project(loaded):
    source = loaded.craft.part("front_foil").source
    assert source.path == "assets/260617_lowermain_front_B.foil"
    # CAD axes of the file: (6.285, 5.057625 / 2 - 0.237, 0.075), then turned to body axes.
    assert tuple(source.at_m) == pytest.approx((6.285, -2.2918125, -0.075))


def test_the_solve_has_the_speed_range_of_the_gomboc_project(loaded):
    solve = loaded.solve
    assert solve is not None
    assert solve.speed_range_ms == pytest.approx((4 * KNOT_MS, 35 * KNOT_MS))
    assert solve.reference_speed_ms == pytest.approx(20 * KNOT_MS)


def test_one_table_job_with_the_hinge_of_the_file(loaded, tmp_path):
    assert loaded.solve is not None
    jobs = hs.tables_needed(loaded.craft, loaded.solve, store=Store(tmp_path / "kept"))
    assert len(jobs) == 1
    job = jobs[0]
    assert job.hinge_x_over_c is not None
    assert abs(job.hinge_x_over_c - 0.6486) < 1e-4
    assert job.flap_range_rad == pytest.approx((-10 * DEG, 15 * DEG))
    assert job.parts == ("front_foil",)
    airfoil = job.airfoil
    assert abs(airfoil.thickness_ratio - 0.160) < 0.002
    gap = math.hypot(airfoil.upper[-1][0] - airfoil.lower[-1][0],
                     airfoil.upper[-1][1] - airfoil.lower[-1][1])
    assert abs(gap - 0.0040) < 2e-4
