"""The XFOIL runner `scripts/xfoil_hinge.py` (mark `tables`).

Run: `pixi run -e tables pytest -q -m tables tests/solver/test_xfoil_hinge.py`.
The values come from the probe of 2026-12-06 (XFOIL 6.99, NACA 0009, `VISC 1.43e6`).
"""

import importlib.util
import os
import sys
from pathlib import Path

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
    asb = pytest.importorskip("aerosandbox")  # only the environment `tables` has it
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
        assert result.killed == ""  # a normal run of the real XFOIL ends by itself
        got += [-float(v) for v in result.ch]
        want += [float(r[2 + setting_index]) for r in rows]
    return got, want


def assert_values_equal(setting_index: int) -> None:
    """Equal at 6 decimals: the difference is under half of the last printed digit.

    The sign of a zero is not compared. The point at incidence 0 and flap 0 is solved here from
    a cold boundary layer, and in the probe after -2 degrees; both print zero.
    """
    got, want = table_values(setting_index)
    for g, w in zip(got, want, strict=True):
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
    assert result.killed == "time"
    assert np.isnan(result.ch).all() and np.isnan(result.cl).all()


FAKE_XFOIL = """#!{python}
import sys
runs = open({log!r}, "a"); runs.write("run\\n"); runs.close()
text = sys.stdin.read()
flood_after = {flood_after!r}
print(" XFOIL Version 6.99")
seen_init = False
for line in text.splitlines():
    if line == "INIT":
        seen_init = True
    if line.startswith("ALFA"):
        alpha = float(line.split()[1])
        print(f"       a = {{alpha:6.3f}}      CL =  0.2096")
        print(" Hinge moment/span = 0.000100  x  1/2 rho V  c ")
        sys.stdout.flush()
        if alpha == flood_after and ("INIT" in text) == {first_run}:
            while True:
                print(" TRCHEK2: N2 convergence failed")  # no NaN: only the cap ends it
"""


FAKE_PLAN = """#!{python}
import sys, time
plan = {plan!r}
runs = open({log!r}, "a"); runs.write("run\\n"); runs.close()
text = sys.stdin.read()
seen = {{}}
print(" XFOIL Version 6.99")
for line in text.splitlines():
    if line.startswith("ALFA"):
        alpha = float(line.split()[1])
        what = plan.get(alpha, "ok")
        if isinstance(what, list):  # one plan for each time the incidence is asked
            what = what[seen.get(alpha, 0)]
        seen[alpha] = seen.get(alpha, 0) + 1
        if what == "stall":
            time.sleep(60)
        print(f"       a = {{alpha:6.3f}}      CL =  0.2096")
        if what == "nan":
            print(" rms: NaN")
            sys.stdout.flush()
            time.sleep(60)
        if what == "fail":
            print(" VISCAL:  Convergence failed")
        if what == "march":
            print(" MRCHDU: Convergence failed at  45  side 1    Res =  0.123E+00")
            print(" MRCHUE: Convergence failed at  46  side 2    Res =  0.456E+00")
        print(" Hinge moment/span = 0.000100  x  1/2 rho V  c ")
        sys.stdout.flush()
        if what.startswith("exit") and "INIT" in text:
            sys.exit(int(what[4:] or 0))
"""
"""A fake `xfoil` with a plan for each incidence: "ok", "fail" (a point that did not converge),
"march" (warnings of the boundary-layer march, then the point converges), "nan" (a line with
NaN, then it hangs), "stall" (it hangs before the print), "exit<code>" (the first process ends
after this point with the return code). A list gives one plan for each time the incidence is
asked. Each process writes one line to the log."""


def _plan_xfoil(tmp_path, monkeypatch, plan: dict[float, object]) -> Path:
    log = tmp_path / "runs.log"
    fake = tmp_path / "xfoil"
    fake.write_text(FAKE_PLAN.format(python=sys.executable, plan=plan, log=str(log)))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return log


def _up_sweep(tmp_path, monkeypatch, plan):
    """A sweep of 0 to 10 deg (no downward part) with the fake of `plan`. The time limit is
    30 s and the fake sleeps 60 s: a kill reason other than "time" says that the rule acted."""
    _plan_xfoil(tmp_path, monkeypatch, plan)
    xy, hinge = section("naca0009", 0.8, 0.0)
    return xfoil_hinge.hinge_sweep(xy, hinge, np.arange(0.0, 12.0, 2.0), RE, *FREE,
                                   time_limit_s=30.0)


def test_a_line_with_nan_ends_the_run_at_once(tmp_path, monkeypatch):
    result = _up_sweep(tmp_path, monkeypatch, {4.0: "nan"})
    assert result.killed == "nan"
    assert np.isfinite(result.ch[:2]).all() and np.isnan(result.ch[2:]).all()


def test_three_failed_points_in_a_row_end_the_run(tmp_path, monkeypatch):
    result = _up_sweep(tmp_path, monkeypatch,
                       {2.0: "fail", 4.0: "fail", 6.0: "fail", 8.0: "stall"})
    assert result.killed == "failed"
    assert np.isfinite(result.ch[0]) and np.isnan(result.ch[1:]).all()


def test_a_march_warning_is_not_a_failed_point(tmp_path, monkeypatch):
    # XFOIL prints `MRCHDU: Convergence failed at ...` inside an iteration of a point that can
    # converge after it. Only `VISCAL:  Convergence failed` is a point that did not converge.
    result = _up_sweep(tmp_path, monkeypatch, {2.0: "march", 4.0: "march", 6.0: "march"})
    assert result.killed == ""
    assert np.isfinite(result.ch).all() and np.isfinite(result.cl).all()


def test_the_failed_points_of_the_upward_part_do_not_count_in_the_downward_part(
        tmp_path, monkeypatch):
    # Up: 0 good, 2 and 4 failed. Down, after INIT: the repeat of 0 fails, -2 and -4 are good.
    log = _plan_xfoil(tmp_path, monkeypatch, {0.0: ["ok", "fail"], 2.0: "fail", 4.0: "fail"})
    xy, hinge = section("naca0009", 0.8, 0.0)
    result = xfoil_hinge.hinge_sweep(xy, hinge, np.array([-4.0, -2.0, 0.0, 2.0, 4.0]), RE,
                                     *FREE, time_limit_s=30.0)
    assert result.killed == "" and log.read_text().count("run") == 1
    assert np.isfinite(result.ch[[0, 1, 2]]).all() and np.isnan(result.ch[[3, 4]]).all()


@pytest.mark.parametrize("code", [0, 3])
def test_a_process_that_ends_early_is_a_kill_and_the_downward_part_is_run_again(
        tmp_path, monkeypatch, code):
    # The first process ends by itself after the point at 0 deg (a crash when `code` is not 0).
    log = _plan_xfoil(tmp_path, monkeypatch, {0.0: f"exit{code}"})
    xy, hinge = section("naca0009", 0.8, 0.0)
    result = xfoil_hinge.hinge_sweep(xy, hinge, np.array([-2.0, 0.0, 2.0]), RE, *FREE,
                                     time_limit_s=30.0)
    assert result.killed == "ended" and log.read_text().count("run") == 2
    assert np.isfinite(result.ch[[0, 1]]).all() and np.isnan(result.ch[2])


def test_a_process_that_prints_nothing_is_killed_and_not_run_again(tmp_path, monkeypatch):
    log = tmp_path / "pids"
    _plan_xfoil(tmp_path, monkeypatch, {2.0: "stall"})
    fake = tmp_path / "xfoil"
    fake.write_text(fake.read_text().replace(
        "print(\" XFOIL Version 6.99\")",
        f"import os; open({str(log)!r}, 'a').write(str(os.getpid()) + '\\n')\n"
        "print(\" XFOIL Version 6.99\")"))
    xy, hinge = section("naca0009", 0.8, 0.0)
    result = xfoil_hinge.hinge_sweep(xy, hinge, np.array([-2.0, 0.0, 2.0]), RE, *FREE,
                                     time_limit_s=30.0)
    assert result.killed == "silence" and xfoil_hinge.SILENCE_LIMIT_S == 3.0
    assert np.isfinite(result.ch[1]) and np.isnan(result.ch[[0, 2]]).all()
    pids = log.read_text().split()
    assert len(pids) == 1  # no second process after a hang
    assert not Path(f"/proc/{pids[0]}").exists()  # the child is ended


def test_the_output_of_xfoil_is_unbuffered_and_has_no_display(tmp_path, monkeypatch):
    # A fake `xfoil` that writes its environment where the test can read it.
    seen = tmp_path / "env.txt"
    fake = tmp_path / "xfoil"
    fake.write_text(
        f"#!{sys.executable}\nimport os, sys\nsys.stdin.read()\n"
        f"open({str(seen)!r}, 'w').write(os.environ.get('GFORTRAN_UNBUFFERED_ALL', '') + ' ' "
        "+ os.environ.get('DISPLAY', 'none') + ' ' + os.environ.get('WAYLAND_DISPLAY', 'none'))"
        "\nprint(' XFOIL Version 6.99')\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("DISPLAY", ":99999")
    monkeypatch.setenv("WAYLAND_DISPLAY", "no-such-socket")
    xy, hinge = section("naca0009", 0.8, 0.0)
    xfoil_hinge.hinge_sweep(xy, hinge, np.array([0.0]), RE, *FREE)
    assert seen.read_text() == "1 none none"


FAKE_ONE_WRITE = """#!{python}
import sys, time
plan = {plan!r}
sys.stdin.read()
text = " XFOIL Version 6.99\\n"
for alpha in {alphas!r}:
    what = plan.get(alpha, "ok")
    text += f"       a = {{alpha:6.3f}}      CL =  0.2096\\n"
    if what == "nan":
        text += " rms: NaN\\n"
    if what == "fail":
        text += " VISCAL:  Convergence failed\\n"
    text += " Hinge moment/span = 0.000100  x  1/2 rho V  c \\n"
sys.stdout.write(text)  # one write: the reader sees all the lines in one chunk
sys.stdout.flush()
time.sleep(60)
"""


def _one_write_sweep(tmp_path, monkeypatch, plan):
    fake = tmp_path / "xfoil"
    alphas = [0.0, 2.0, 4.0, 6.0, 8.0]
    fake.write_text(FAKE_ONE_WRITE.format(python=sys.executable, plan=plan, alphas=alphas))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    xy, hinge = section("naca0009", 0.8, 0.0)
    return xfoil_hinge.hinge_sweep(xy, hinge, np.array(alphas), RE, *FREE, time_limit_s=30.0)


def test_the_text_ends_at_the_third_failed_point_even_when_a_good_one_is_in_the_same_chunk(
        tmp_path, monkeypatch):
    result = _one_write_sweep(tmp_path, monkeypatch, {2.0: "fail", 4.0: "fail", 6.0: "fail"})
    assert result.killed == "failed"
    assert np.isfinite(result.ch[0]) and np.isnan(result.ch[1:]).all()  # 8 deg is a hole


def test_the_text_ends_at_a_nan_line_even_when_a_good_point_is_in_the_same_chunk(
        tmp_path, monkeypatch):
    result = _one_write_sweep(tmp_path, monkeypatch, {4.0: "nan"})
    assert result.killed == "nan"
    assert np.isfinite(result.ch[:2]).all() and np.isnan(result.ch[2:]).all()


def test_two_failed_points_and_then_a_good_one_do_not_end_the_run(tmp_path, monkeypatch):
    result = _up_sweep(tmp_path, monkeypatch, {2.0: "fail", 4.0: "fail", 8.0: "fail"})
    assert result.killed == ""
    assert np.isnan(result.ch[[1, 2, 4]]).all() and np.isfinite(result.ch[[0, 3, 5]]).all()


def _fake_xfoil(tmp_path, monkeypatch, *, flood_after: float, first_run: bool = True) -> Path:
    log = tmp_path / "runs.log"
    fake = tmp_path / "xfoil"
    fake.write_text(FAKE_XFOIL.format(python=sys.executable, log=str(log),
                                      flood_after=flood_after, first_run=first_run))
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return log


def test_a_process_that_prints_without_end_is_cut_and_the_downward_part_is_run_again(
        tmp_path, monkeypatch):
    # The fake prints a valid point for the incidence 0 and then lines without end (XFOIL does
    # this after its viscous solve goes to NaN). The first process is cut at the output limit
    # before its downward part; one more process gives the downward part.
    log = _fake_xfoil(tmp_path, monkeypatch, flood_after=0.0)
    xy, hinge = section("naca0009", 0.8, 0.0)
    result = xfoil_hinge.hinge_sweep(xy, hinge, np.array([-2.0, 0.0, 2.0, 4.0]), RE, *FREE,
                                     time_limit_s=30.0, output_limit=1_000_000)
    assert result.killed == "cap" and log.read_text().count("run") == 2
    assert np.isfinite(result.ch[[0, 1]]).all()  # the start point and the one below it
    assert np.isnan(result.ch[[2, 3]]).all() and np.isnan(result.cl[[2, 3]]).all()
    assert result.version == "XFOIL Version 6.99"
    assert xfoil_hinge.OUTPUT_LIMIT_BYTES == 16 * 1024 * 1024


def test_a_process_cut_in_its_downward_part_is_not_run_again(tmp_path, monkeypatch):
    # The flood starts at the repeat of the start point, after INIT: the downward part was reached.
    log = _fake_xfoil(tmp_path, monkeypatch, flood_after=-2.0)
    xy, hinge = section("naca0009", 0.8, 0.0)
    result = xfoil_hinge.hinge_sweep(xy, hinge, np.array([-2.0, 0.0, 2.0]), RE, *FREE,
                                     time_limit_s=30.0, output_limit=1_000_000)
    assert log.read_text().count("run") == 1
    assert np.isfinite(result.ch).all()


def test_a_missing_program_is_named(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(SystemExit) as stop:
        xfoil_hinge.programs()
    assert "xfoil" in str(stop.value)


def _block(alpha: float, moment: str, *, failed: bool = False, march: bool = False) -> str:
    """The text that XFOIL prints for one point: a CL line, an optional failure or warning of
    the boundary-layer march, one FMOM print."""
    return (
        f"       a = {alpha:6.3f}      CL =  0.2096\n"
        + (" MRCHDU: Convergence failed at  60  side 2    Res =  0.211E+00\n" if march else "")
        + ("\n VISCAL:  Convergence failed\n" if failed else "")
        + f" Hinge moment/span = {moment}  x  1/2 rho V  c \n\n"
    )


def _read(text: str, alphas: list[float]):
    """`ch` and `cl` of the text."""
    marks = list(range(len(alphas)))
    return xfoil_hinge._assign(marks, np.array(alphas), xfoil_hinge._points(text))[:2]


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


def test_a_point_with_a_march_warning_keeps_its_value():
    text = _block(0.0, "0.000010", march=True) + _block(2.0, "0.000020", march=True, failed=True)
    ch, _ = _read(text, [0.0, 2.0])
    assert -ch[0] == pytest.approx(0.00001) and np.isnan(ch[1])


def _pressure(cp: str, x: str) -> str:
    """The text that XFOIL prints for `CPMN`."""
    return (".OPERv   c>    Minimum Inviscid Cp = -1.2890   at x =  0.0476\n"
            f"  Minimum Viscous  Cp = {cp}   at x =  {x}\n")


def test_the_lowest_pressure_belongs_to_its_point():
    lift = "       a =  {:.3f}      CL =  0.2096\n"
    moment = " Hinge moment/span = 0.000010  x  1/2 rho V  c \n\n"
    text = (lift.format(0.0) + _pressure("-0.7497", "0.2696") + moment
            + lift.format(2.0) + _pressure("-0.9000", "0.1000")
            + " VISCAL:  Convergence failed\n" + moment
            + lift.format(4.0) + _pressure("********", "0.1252") + moment
            + lift.format(6.0) + moment)
    points = xfoil_hinge._points(text)
    ch, _, cp, x = xfoil_hinge._assign([0, 1, 2, 3], np.array([0.0, 2.0, 4.0, 6.0]), points)
    assert cp[0] == -0.7497 and x[0] == 0.2696
    assert np.isnan(cp[1]) and np.isnan(x[1]) and np.isnan(ch[1])  # the point failed
    assert np.isnan(cp[2]) and np.isfinite(ch[2])  # a number that does not fit its field
    assert np.isnan(cp[3]) and np.isfinite(ch[3])  # no print: no value from the point before


def test_the_sweep_gives_the_lowest_pressure():
    """The NACA 4412 at Re 8e5, tripped. The values are of the points of the NACA formula (120 a
    side, thickness normal to the camber line, open edge) in the probe of 2026-12-29. The command
    `NACA 4412` of XFOIL adds the thickness in the vertical direction: another nose, 6 % less
    at 8 deg."""
    xy, hinge = section("naca4412", 0.75, 0.0)
    got = xfoil_hinge.hinge_sweep(xy, hinge, np.array([0.0, 4.0, 8.0]), 8e5, *TRIPPED)
    assert got.cp_min == pytest.approx([-0.7384, -1.2155, -2.9913], rel=0.005)
    assert got.x_cp_min == pytest.approx([0.2659, 0.0528, 0.0044], abs=0.01)
