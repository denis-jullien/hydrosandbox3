"""The cavitating case: its key, its means and (with OpenFOAM) the viscosity correction."""

import dataclasses
import math
from typing import cast

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
import pytest
from hydrosandbox_cfd import cavitation, foam
from hydrosandbox_cfd.cavitation import CavitatingCase, CavitatingResult, means, viscosity_factor

import hydrosandbox as hs


@pytest.fixture(scope="module")
def case() -> CavitatingCase:
    shape = asb.Airfoil("naca4412").repanel(n_points_per_side=120)
    airfoil = hs.Airfoil.from_points("naca4412", np.asarray(shape.coordinates, float))
    return CavitatingCase(airfoil, 4.0, 0.661, height=14 / 3, re=8e5, chord=0.0762, speed=9.144,
                          f=4.0)


def _factor(n: float, water: float) -> float:
    text = viscosity_factor(n).replace("alpha.water", repr(water))
    return eval(text, {"pow": pow, "max": max})


def test_the_correction_is_that_of_the_source():
    """akcabay2014 eq. 3: 1 in water, 1 in vapour, and near (1 - phi)^(n - 1) between."""
    assert _factor(3.0, 1.0) == pytest.approx(1.0)
    assert _factor(3.0, 0.0) == pytest.approx(1.0)
    assert _factor(3.0, 0.5) == pytest.approx(0.25, rel=1e-3)
    assert _factor(1.0, 0.3) == pytest.approx(1.0)


def test_each_value_has_its_key(case, monkeypatch):
    monkeypatch.setattr(foam, "openfoam_version", lambda: "x")
    changed = [dataclasses.replace(case, **{k: v}) for k, v in (
        ("alpha_deg", 8.0), ("k", 0.5), ("height", 6.0), ("f", 2.0), ("viscosity_power", None),
        ("chord", 0.1), ("speed", 5.0), ("end", 20.0), ("re", 1e6), ("downstream", 5.0))]
    assert len({c.key for c in (case, *changed)}) == len(changed) + 1


def test_the_mean_is_over_time_not_over_rows():
    h = {"t": np.array([0.0, 1.0, 2.0, 2.1, 2.2, 3.0]), "cl": np.array([1.0, 1, 1, 1, 3, 3])}
    assert means(h, 1.0, 3.0)["cl"] == pytest.approx((1.1 * 1 + 0.1 * 2 + 0.8 * 3) / 2.0)
    with pytest.raises(ValueError, match="no output"):
        means(h, 5.0, 6.0)


@pytest.mark.openfoam
def test_a_short_run_starts_wet_and_the_solver_uses_the_correction(case, tmp_path, monkeypatch):
    """The two-phase solver at K = 5 must give the wet forces of the steady run. A factor of 1000
    on `nut` must change the drag: the solver reads the changed field."""
    monkeypatch.setattr(cavitation, "MEAN_FROM", 0.2)
    short = dataclasses.replace(case, end=2.0)
    with foam.Scope() as scope:
        r = cavitation.run_cavitating(short, tmp_path / "a", scope, limit_s=600)
        monkeypatch.setattr(cavitation, "viscosity_factor", lambda n: "1000")
        wrong = cavitation.run_cavitating(dataclasses.replace(short, end=1.0), tmp_path / "b",
                                          scope, limit_s=600)
    wet = r.wet["means"]
    two = r.wet_two_phase or cast(list, r.halves)[1]
    assert two["cl"] == pytest.approx(wet["cl"], rel=0.02)
    assert two["cm"] == pytest.approx(wet["cm"], abs=0.004)
    assert two["k"] == pytest.approx(5.0, abs=0.05)
    assert not math.isclose(wrong.halves[1]["cd"] if wrong.halves else 0.0, two["cd"],
                            rel_tol=0.2)
    assert CavitatingResult.from_json((tmp_path / "a/result.json").read_text()) == r
    rows = np.loadtxt(tmp_path / "a/views/history.csv", delimiter=",", skiprows=1)
    assert rows[-1, 0] == pytest.approx(r.t_end) and rows.shape[1] == 6
