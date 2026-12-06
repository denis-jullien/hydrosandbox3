"""The XFOIL runner `scripts/xfoil_hinge.py` (mark `tables`).

Run: `pixi run -e tables pytest -q -m tables tests/solver/test_xfoil_hinge.py`.
The values come from the probe of 2026-12-06 (XFOIL 6.99, NACA 0009, `VISC 1.43e6`).
"""

import importlib.util
from pathlib import Path

import aerosandbox as asb
import numpy as np
import pytest

pytestmark = pytest.mark.tables

SCRIPT = Path(__file__).parents[2] / "scripts" / "xfoil_hinge.py"
_spec = importlib.util.spec_from_file_location("xfoil_hinge", SCRIPT)
assert _spec is not None and _spec.loader is not None
xfoil_hinge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(xfoil_hinge)

RE = 1.43e6
FREE = (9.0, 1.0)
TRIPPED = (9.0, 0.05)

# flap deg, incidence deg, free, tripped (the print of FMOM; the sweep gives minus these)
TABLE = [
    (0.0, -2.0, "-0.000048", "-0.000417"),
    (0.0, 0.0, "0.000000", "-0.000000"),
    (0.0, 2.0, "0.000049", "0.000417"),
    (2.0, 0.0, "0.001134", "0.000990"),
    (-2.0, 0.0, "-0.001134", "-0.000989"),
    (10.0, 0.0, "0.005186", "0.004817"),
]


def section(name: str, hinge_x: float, flap_deg: float):
    """Coordinates (Selig order) and the hinge point of a section with a flap."""
    foil = asb.Airfoil(name).repanel(n_points_per_side=120)
    if flap_deg != 0.0:
        foil = foil.add_control_surface(deflection=flap_deg, hinge_point_x=hinge_x)
    hinge_y = float(asb.Airfoil(name).local_camber(hinge_x))
    return foil.coordinates, (hinge_x, hinge_y)


def sweep(name, hinge_x, flap_deg, alphas, setting):
    xy, hinge = section(name, hinge_x, flap_deg)
    return xfoil_hinge.hinge_sweep(xy, hinge, np.array(alphas), RE, *setting)


def table_values(setting_index: int) -> tuple[list[float], list[float]]:
    """The sweeps of the table: (values of the runner, values of the table), each in table order."""
    got, want = [], []
    for flap in (0.0, 2.0, -2.0, 10.0):
        rows = [r for r in TABLE if r[0] == flap]
        result = sweep("naca0009", 0.8, flap, [r[1] for r in rows], (FREE, TRIPPED)[setting_index])
        got += [-float(v) for v in result.ch]
        want += [float(r[2 + setting_index]) for r in rows]
    return got, want


def assert_values_equal(setting_index: int, count: int | None = None) -> None:
    """Equal at 6 decimals: the difference is under half of the last printed digit.

    The sign of a zero is not compared. The point at incidence 0 and flap 0 is solved here from
    a cold boundary layer, and in the probe after -2 degrees; both print zero.
    """
    got, want = table_values(setting_index)
    for g, w in zip(got[:count], want[:count], strict=True):
        assert abs(g - w) < 5e-7, (g, w)


def test_the_runner_gives_the_values_of_the_spike():
    assert_values_equal(0)
    assert_values_equal(1)


# section, flap chord ratio, Toll incidence slope, Toll flap slope (grumman1965 3.3.4.2-II, 3.3.4.3-II)
TOLL = [
    ("naca0009", 0.15, -0.00350, -0.0101),
    ("naca0009", 0.20, -0.00450, -0.0112),
    ("naca0009", 0.30, -0.00700, -0.0127),
    ("naca0009", 0.40, -0.00950, -0.0140),
]


@pytest.mark.parametrize(("name", "ratio", "toll_alpha", "toll_delta"), TOLL)
def test_the_tripped_slopes_are_near_toll(name, ratio, toll_alpha, toll_delta):
    hinge_x = 1.0 - ratio
    a = sweep(name, hinge_x, 0.0, [-2.0, 0.0, 2.0], TRIPPED).ch
    p = sweep(name, hinge_x, 2.0, [0.0], TRIPPED).ch
    m = sweep(name, hinge_x, -2.0, [0.0], TRIPPED).ch
    slope_alpha = (a[2] - a[0]) / 4.0 / ratio**2
    slope_delta = (p[0] - m[0]) / 4.0 / ratio**2
    assert abs(slope_delta / toll_delta - 1.0) <= 0.20
    assert abs(slope_alpha / toll_alpha - 1.0) <= 0.25


def test_a_point_that_does_not_converge_is_a_hole():
    result = sweep("naca0009", 0.8, 0.0, [0.0, 2.0, 60.0, 4.0], FREE)
    assert np.isnan(result.ch[2]) and np.isnan(result.cl[2])
    assert np.isfinite(result.ch[[0, 1]]).all() and np.isfinite(result.cl[[0, 1]]).all()
    assert result.version.startswith("XFOIL Version")


def test_the_time_limit_makes_holes_not_an_error():
    xy, hinge = section("naca0009", 0.8, 0.0)
    result = xfoil_hinge.hinge_sweep(xy, hinge, np.array([0.0, 2.0]), RE, *FREE, time_limit_s=0.01)
    assert np.isnan(result.ch).all() and np.isnan(result.cl).all()


def test_no_display_reaches_xfoil(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":99999")
    monkeypatch.setenv("WAYLAND_DISPLAY", "no-such-socket")
    assert_values_equal(0, 3)


def test_a_missing_program_is_named(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(SystemExit) as stop:
        xfoil_hinge.programs()
    assert "xfoil" in str(stop.value)


def _block(alpha: float, moment: str, *, failed: bool = False) -> str:
    """The text that XFOIL prints for one point: a CL line, an optional failure, one FMOM print."""
    return (
        f"       a = {alpha:6.3f}      CL =  0.2096\n"
        + ("\n VISCAL:  Convergence failed\n" if failed else "")
        + f" Hinge moment/span = {moment}  x  1/2 rho V  c \n\n"
    )


def _read(text: str, alphas: list[float]):
    marks = list(range(len(alphas)))
    return xfoil_hinge._assign(marks, np.array(alphas), xfoil_hinge._points(text))


def test_a_cut_text_gives_a_hole_not_a_number():
    whole = _block(0.0, "0.000049") + _block(2.0, "-0.001234")
    cut = whole[: whole.rindex("-0.001234") + 5]  # "-0.00" and no more
    ch, cl = _read(cut, [0.0, 2.0])
    assert np.isfinite(ch[0]) and np.isnan(ch[1]) and np.isnan(cl[1])
    cut_failure = (
        _block(0.0, "0.000049") + "       a =  2.000      CL =  0.2096\n VISCAL:  Convergence fai"
    )
    ch, _ = _read(cut_failure, [0.0, 2.0])
    assert np.isfinite(ch[0]) and np.isnan(ch[1])


def test_a_lost_print_does_not_move_the_values_to_other_incidences():
    text = _block(0.0, "0.000010") + _block(4.0, "0.000040") + _block(6.0, "0.000060")
    ch, _ = _read(text, [0.0, 2.0, 4.0, 6.0])
    assert -ch[0] == pytest.approx(0.00001)
    assert np.isnan(ch[1])
    assert -ch[2] == pytest.approx(0.00004)
    assert -ch[3] == pytest.approx(0.00006)


def test_a_failed_point_does_not_mark_the_next_one():
    text = _block(0.0, "0.000010", failed=True) + _block(2.0, "0.000020")
    ch, _ = _read(text, [0.0, 2.0])
    assert np.isnan(ch[0]) and -ch[1] == pytest.approx(0.00002)
