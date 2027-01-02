"""Tests of the post-processing. The data are cuts of real spike outputs (OpenFOAM v2412):

- `data/n0_a2_f1`: NACA 0009, Toll flap, hinge (0.8, 0), alpha 2, Re 1.43e6, medium grid,
  converged at iteration 1607. The force and residual files hold the first 20 and the last 600
  iterations. The `wallSample` files are whole.
- `data/u_p1_d0_a2_te`: POC URANS, `forcesFlap` for t >= 0.25.
"""

import math
from pathlib import Path

import numpy as np
import pytest
from hydrosandbox_cfd import post

DATA = Path(__file__).parent / "data"
CASE = DATA / "n0_a2_f1"
URANS = DATA / "u_p1_d0_a2_te"
ALPHA, HINGE = 2.0, 0.8


@pytest.fixture(scope="module")
def spike_history():
    return post.history(CASE, ALPHA, HINGE)


def _last_row(folder: str, name: str, base: Path = CASE) -> np.ndarray:
    rows = post._read_dat(base / "postProcessing" / folder / "0" / name)
    return rows[-1, 1:4]


def test_coefficients_of_the_spike_case():
    c = post.coefficients(
        _last_row("forcesAll", "force.dat"),
        _last_row("forcesAll", "moment.dat"),
        _last_row("forcesFlap", "moment.dat"),
        ALPHA,
        HINGE,
    )
    assert c.cl == pytest.approx(0.217234, abs=5e-6)  # the brief rounds to 0.21723
    assert c.ch_f == pytest.approx(-0.00887, abs=5e-6)
    assert c.ch == pytest.approx(c.ch_f * (1 - HINGE) ** 2)


def test_history_keys_and_last_row(spike_history):
    h = spike_history
    for key in ("it", "cl", "cd", "cm", "ch", "ch_f", *post.RESIDUAL_FIELDS):
        assert key in h
    assert h["it"][-1] == 1607
    assert len(h["it"]) == 620
    assert h["cl"][-1] == pytest.approx(0.217234, abs=5e-6)
    assert h["cd"][-1] == pytest.approx(0.009495, abs=5e-6)


def test_signs():
    zero = np.zeros(3)
    c = post.coefficients(np.array([0.0, 1.0, 0.0]), zero, zero, 0.0, 0.5)
    assert c.cl == pytest.approx(2.0)
    assert c.cd == pytest.approx(0.0)
    c = post.coefficients(zero, zero, np.array([0.0, 0.0, -1.0]), 0.0, 0.5)
    assert c.ch == pytest.approx(2.0)
    assert c.ch_f == pytest.approx(8.0)
    c = post.coefficients(np.array([1.0, 0.0, 0.0]), zero, zero, 0.0, 0.5)
    assert c.cd == pytest.approx(2.0)
    c = post.coefficients(zero, np.array([0.0, 0.0, 1.0]), zero, 0.0, 0.5)
    assert c.cm == pytest.approx(-2.0)


def test_the_spike_case_is_converged(spike_history):
    s = post.classify_steady(spike_history)
    assert s.converged is True
    assert s.iterations == 1607
    assert set(s.residual_drops) == set(post.RESIDUAL_FIELDS)
    assert all(d >= 4.0 for d in s.residual_drops.values())
    assert s.means.cl == pytest.approx(0.217234, abs=5e-6)
    assert s.half_amplitudes.cl < 1e-5


def _synthetic(cl: np.ndarray, n: int):
    it = np.arange(1, n + 1, dtype=float)
    h = {
        "it": it,
        "cl": cl,
        "cd": np.full(n, 0.01),
        "cm": np.full(n, 0.0),
        "ch": np.full(n, -0.001),
    }
    h["ch_f"] = h["ch"] / 0.04
    for name in post.RESIDUAL_FIELDS:
        h[name] = 10.0 ** (-np.minimum(np.arange(n) / 100.0, 8.0))
    return h


def test_a_limit_cycle_is_not_converged():
    n = 3000
    it = np.arange(1, n + 1)
    h = _synthetic(0.2 + 1e-4 * np.sin(2 * np.pi * it / 120.0), n)
    s = post.classify_steady(h)
    assert s.converged is False
    assert s.half_amplitudes.cl == pytest.approx(1e-4, rel=0.02)
    assert s.means.cl == pytest.approx(0.2, abs=1e-6)
    assert min(s.residual_drops.values()) >= 4.0  # the residuals alone would pass


def test_a_short_history_is_not_converged():
    h = _synthetic(np.full(300, 0.2), 300)
    assert post.classify_steady(h).converged is False


def test_the_urans_window_rule():
    t = np.arange(0.0, 0.6, 2e-4)
    settling = -0.191 + 0.01 * np.exp(-t / 0.08) * np.cos(2 * np.pi * t / 0.05)
    values = {"cl": settling, "cd": np.full_like(t, 0.01), "cm": np.zeros_like(t), "ch_f": settling}
    c = post.settled_urans(t, values)
    assert c is not None
    last = t > t[-1] - 0.1
    assert c.ch_f == pytest.approx(float(np.mean(settling[last])), abs=1e-5)
    assert c.ch_f == pytest.approx(-0.191, abs=2e-4)
    assert math.isnan(c.ch)
    drifting = -0.191 * (1.0 + 0.005 * t / 0.1)
    values["ch_f"] = drifting
    assert post.settled_urans(t, values) is None


def test_the_urans_means_are_over_time_not_over_steps():
    """The steps are not equal: ten times finer where the value is 1 than where it is 0."""
    t = np.cumsum(np.tile(np.r_[np.full(50, 1e-4), np.full(5, 1e-3)], 60))  # periods of 0.01
    high = np.tile(np.r_[np.ones(50), np.zeros(5)], 60)
    values = {k: high for k in (*post.COEFFICIENT_KEYS, "ch")}
    c = post.settled_urans(t, values, tolerance=0.02)
    assert c is not None
    assert c.cl == pytest.approx(0.5, abs=0.01)  # the mean over the steps is 0.91
    assert c.ch == pytest.approx(0.5, abs=0.01)


def test_the_urans_rule_has_an_absolute_floor():
    t = np.arange(0.0, 0.6, 2e-4)
    values = {k: np.full_like(t, 1e-4 * i) for i, k in enumerate(post.COEFFICIENT_KEYS)}
    values["cm"] = 1e-7 * t  # near 0: the relative rule alone would fail
    assert post.settled_urans(t, values) is not None
    assert post.settled_urans(t[t < 0.15], {k: v[t < 0.15] for k, v in values.items()}) is None


def test_the_real_urans_series_runs_through_the_rule():
    rows = post._read_dat(URANS / "postProcessing/forcesFlap/0/moment.dat")
    t = rows[:, 0]
    ch = -rows[:, 3] / post.Q
    ch_f = ch / (1 - 0.6486) ** 2
    zeros = np.zeros_like(t)
    c = post.settled_urans(t, {"cl": zeros, "cd": zeros, "cm": zeros, "ch": ch, "ch_f": ch_f})
    assert t[0] >= 0.25 and t[-1] == pytest.approx(0.5)
    assert c is not None
    last = t > t[-1] - 0.1
    assert c.ch_f == pytest.approx(float(np.mean(ch_f[last])))


def test_the_second_hinge_moment(spike_history):
    w = post.wall_check(CASE, (0.8, 0.0), ALPHA, HINGE)
    ch_forces = float(spike_history["ch"][-1])
    assert abs(w.ch_own / ch_forces - 1.0) < 0.001


def test_wall_health_of_the_spike_case():
    w = post.wall_check(CASE, (0.8, 0.0), ALPHA, HINGE)
    assert w.yplus_mean < 1.0
    assert w.yplus_max_away < 2.0
    assert w.yplus_base_max > 0.0
    assert w.reversed_x is None
    assert w.near_separation_x is None


def test_wall_distribution():
    d = post.wall_distribution(CASE, ALPHA)
    n = len(d["x"])
    assert n == 602
    assert all(len(v) == n for v in d.values())
    assert abs(float(d["cp"].max()) - 1.0) < 0.02
    wall = d["side"] != 0
    assert wall.sum() == n - int((d["side"] == 0).sum()) and (d["side"] == 0).sum() > 0
    # At alpha 2 the stagnation point lies aft of the nose on the lower side. Toward the nose
    # the flow runs forward there, so cf < 0 for x < 0.02 is not reversed flow.
    attached = wall & (d["x"] > 0.02) & (d["x"] < 0.95)
    assert np.all(d["cf"][attached] > 0.0)
    upper, lower = d["side"] > 0, d["side"] < 0
    assert d["y"][upper].mean() > d["y"][lower].mean()


def _case_with_reversed_zone(tmp_path: Path, x_lo: float, x_hi: float) -> Path:
    """A copy of the spike wall sample with the wall shear sign flipped for x_lo < x < x_hi.
    The flip makes cf negative there."""
    dst = tmp_path / "case"
    sample = dst / "postProcessing" / "wallSample" / "1607"
    sample.mkdir(parents=True)
    src = CASE / "postProcessing" / "wallSample" / "1607"
    for f in src.glob("*.raw"):
        (sample / f.name).write_text(f.read_text())
    path = sample / "wallShearStress_walls.raw"
    lines = []
    for line in path.read_text().splitlines():
        if not line.startswith("#"):
            v = line.split()
            if x_lo < float(v[0]) < x_hi:
                v[3], v[4] = f"{-float(v[3]):.10g}", f"{-float(v[4]):.10g}"
                line = " ".join(v)
        lines.append(line)
    path.write_text("\n".join(lines) + "\n")
    return dst


def test_reversed_flow_on_the_flap_is_found(tmp_path):
    case = _case_with_reversed_zone(tmp_path, 0.85, 0.9)
    w = post.wall_check(case, (0.8, 0.0), ALPHA, HINGE)
    assert w.reversed_x is not None
    assert 0.85 < w.reversed_x < 0.9
    assert w.near_separation_x is not None
    assert w.near_separation_x <= w.reversed_x


def test_reversed_flow_on_the_main_foil_is_not_flap_separation(tmp_path):
    case = _case_with_reversed_zone(tmp_path, 0.4, 0.5)
    w = post.wall_check(case, (0.8, 0.0), ALPHA, HINGE)
    assert w.reversed_x is None
    assert w.near_separation_x is None


def test_a_steady_run_with_one_turbulence_field_can_converge():
    """Spalart-Allmaras has the residual of `nuTilda`, not those of `k` and `omega`."""
    n = 2000
    fall = np.logspace(0, -6, n)
    h = {"it": np.arange(1.0, n + 1)} | {k: np.ones(n) for k in ("cl", "cd", "cm", "ch", "ch_f")}
    h |= {k: fall for k in ("Ux", "Uy", "p")}
    assert not post.classify_steady(h).converged  # no turbulence residual at all
    assert not post.classify_steady(h | {"k": fall}).converged  # omega is not there
    assert post.classify_steady(h | {"nuTilda": fall}).converged
    assert not post.classify_steady(h | {"nuTilda": np.ones(n)}).converged
    assert post.classify_steady(h | {"k": fall, "omega": fall}).converged
