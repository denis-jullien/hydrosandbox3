"""The cavitation margin `scripts/cavitation_margin.py` (mark `tables`).

Run: `pixi run -e tables pytest -q -m tables tests/solver/test_cavitation_margin.py`.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.solver.table_jobs import TableJob

pytestmark = pytest.mark.tables

SCRIPT = Path(__file__).parents[2] / "scripts" / "cavitation_margin.py"


@pytest.fixture(scope="module")
def margin():
    """The script as a module: it imports aerosandbox, which only the environment `tables` has."""
    pytest.importorskip("aerosandbox")
    pytest.importorskip("neuralfoil")
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("cavitation_margin", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["cavitation_margin"] = module  # a dataclass looks for its module there
    spec.loader.exec_module(module)
    return module


def test_the_speed_and_the_cavitation_number_are_one_definition(margin):
    speed = margin.start_speed(1.3, depth_m=0.5, density=1025.0)
    pressure = 101325.0 + 1025.0 * 9.81 * 0.5 - 1700.0
    assert pressure / (0.5 * 1025.0 * speed**2) == pytest.approx(1.3, rel=1e-3)
    assert margin.start_speed(1.3, depth_m=2.0, density=1025.0) > speed


def test_the_table_has_the_lowest_pressure_of_each_cell(margin):
    airfoil = hs.Airfoil.naca4("0012")
    job = TableJob(airfoil, 0.75, (0.0, np.radians(5.0)), (1e6, 1.4e6))
    table = margin.margin_table(job)
    assert table.k_start.shape == (table.flap_rad.size, table.re.size, table.alpha_deg.size)
    zero = int(np.argmin(abs(table.alpha_deg)))
    at = [int(np.argmin(abs(table.alpha_deg - a))) for a in (-4.0, 4.0)]
    no_flap, flap = table.k_start[0, 0], table.k_start[-1, 0]
    assert no_flap[at[0]] == pytest.approx(no_flap[at[1]], rel=0.01)  # a symmetric section
    assert no_flap[zero] == pytest.approx(0.41, abs=0.03)  # NACA 0012 with no lift
    assert flap[at[1]] > no_flap[at[1]]  # more flap down: more suction on the upper side
    assert table.cl[-1, 0, zero] > table.cl[0, 0, zero] + 0.2


def test_the_lift_range_free_of_cavitation(margin):
    cl = np.array([-0.4, -0.2, 0.0, 0.2, 0.4, np.nan])
    k = np.array([1.0, 0.6, 0.4, 0.5, 0.9, np.nan])
    low, high = margin.free_lift(cl, k, 0.7)
    assert low == pytest.approx(-0.25) and high == pytest.approx(0.3)
    assert margin.free_lift(cl, k, 0.3) is None  # it cavitates at each lift
    low, high = margin.free_lift(cl, k, 2.0)  # the end of the table, not of the free range
    assert np.isnan(low) and np.isnan(high)


def test_the_margin_of_the_second_section_with_no_lift(margin):
    from hydrosandbox_cfd import kermeen  # pyright: ignore[reportMissingImports]

    airfoil = hs.Airfoil.from_points("naca66-012", kermeen.points_66())
    cl, k_start, _ = margin.sweep(airfoil, None, 0.0, kermeen.RE_66, np.arange(-2.0, 2.5, 0.5))
    assert np.interp(0.0, cl, k_start) == pytest.approx(kermeen.START_66[0.0].k, abs=0.03)
