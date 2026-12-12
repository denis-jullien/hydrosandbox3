"""Check P1 of the sea design (plan B of stage 6, task 9; spec 8): a long regular head sea on a
deep foil gives the unsteady lift of the same foil in a heave of the same encounter frequency
and the same normal velocity amplitude. SOURCE of the equivalence: `faltinsen2005` section 6.12.

The case: a regular head sea 100 chords long (`k_w = 2 pi / (100 c)`, `w = sqrt(g k_w)`), from
0 degrees, the craft on heading 0 (north, into the sea). The foil is the 2-D stand-in of
`test_unsteady_bands.py` (aspect ratio 2000, chord 0.1 m, 8 x 1, no free tip width) with
`free_surface="none"` and `sea_surface="calm"`, its body origin 10 chords below calm water
(`pose={hs.flight.height: -10 c}`; the height is positive up, so the origin is at NED
z = +10 c). The plate is flat at zero pitch: the mean lift is zero.

For each reduced encounter frequency `k_e` the speed is `U = w c / (2 k_e - k_w c)` (from
`w_e = w + k_w U` and `k_e = w_e c / (2 U)`), and the sea height makes the orbital speed at the
foil `a w exp(-k_w 10 c)` equal to `0.005 U`. The step is `dt_s = c / (8 U)` (the solve of
`rectangular` at this `U`); density 1025 kg/m^3, `te_fraction` 0.2, wake 75 chords, as
`test_unsteady_bands._run`. Each run lasts 3 encounter periods; `harmonic` fits the last one
(as `test_unsteady_bands.py`; `walree1999` Fig. 5.9a: the start-up effects decay after one
oscillation).

Each helper gives the transfer of the lift for each metre of span (positive up, `-Fz` of the
body) to the normal velocity of the body, in the real-part convention `Re(A e^{i w_e t})`:
- the sea: over the harmonic of `-v_z`, with `v_z` the water velocity of the sea at the
  midchord (body x = -c/4) in body axes (z down). A water velocity up at the foil acts as a
  body velocity down (the relative flow is the same), so `-v_z` is the equal body velocity.
- the heave: over the body z velocity `W sin(w_e t) = Re(-i W e^{i w_e t})`, `W = 0.005 U`.
- Theodorsen: `bisplinghoff1955` eq. 5-311 for that heave (`heave_lift` of
  `test_unsteady_bands.py`), over `-i W`.

Band (a), sea against heave on the same engine: 2 % in amplitude and 2 degrees in phase (spec
8). (b), heave against Theodorsen, is printed with the band of the heave check (design 19.7),
not asserted here.

The horizontal water velocity of the sea (the same amplitude as the vertical one) changes the
lift of the flat plate only at the second order, at two times the encounter frequency; the fit
at the encounter frequency does not see it. The band is not corrected for it.
"""

import cmath
import dataclasses
import functools
import math
import re
import time

import numpy as np
import pytest
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.sea.frame import velocity_body
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.sim.simulator import POSE_NO_EFFECT, SEA_HOST_LOADS, march_frames
from hydrosandbox.validation.analytic import theodorsen_lift
from hydrosandbox.validation.measure import harmonic
from hydrosandbox.validation.wings import rectangular
from scripts.validate_sea import P1_ROWS
from scripts.validate_stage2a import CHORD_M, DENSITY_KGM3

pytestmark = pytest.mark.validation_slow

SPAN_M = 2000.0 * CHORD_M
SEMICHORD_M = 0.5 * CHORD_M
WAVE_NUMBER = 2.0 * math.pi / (100.0 * CHORD_M)        # k_w, rad/m: a sea 100 chords long
OMEGA_RADS = math.sqrt(G_MS2 * WAVE_NUMBER)            # w, deep water
DEPTH_M = 10.0 * CHORD_M                               # the foil 10 chords below calm water
ORBITAL = 0.005                                        # orbital speed at the foil over U
MIDCHORD = np.array([[-0.25 * CHORD_M, 0.0, 0.0]])     # the quarter chord is at the body origin
# Measured (task 9): the phase of the sea run against the heave is -0.90 to -0.91 degrees at each
# k_e, constant. It is `k_w c / 4` = 0.900 degrees: the sea phase changes by `k_w x` along the
# chord, and the reference point of the sea velocity is the midchord, c/4 ahead of the 3/4-chord
# point (a probe at the 3/4 chord gave -0.003 to +0.0004 degrees). This is a measured fact of
# the reference point, not a fault and not a correction: it uses 45 % of the phase band.

REDUCED = (0.05, 0.10, 0.20, 0.30)
AMPLITUDE_BAND, PHASE_BAND_DEG = 0.02, 2.0


def _speed(k_e: float) -> float:
    """The speed U (m/s) of the reduced encounter frequency `k_e`."""
    return OMEGA_RADS * CHORD_M / (2.0 * k_e - WAVE_NUMBER * CHORD_M)


def _encounter(k_e: float) -> tuple[float, float]:
    """The encounter frequency `w_e = 2 k_e U / c` (rad/s) and in Hz."""
    omega = 2.0 * k_e * _speed(k_e) / CHORD_M
    return omega, omega / (2.0 * math.pi)


@functools.cache
def _stand_in(k_e: float) -> tuple[hs.Craft, hs.Solve]:
    """The 2-D stand-in of `test_unsteady_bands.py` and its solve at the U of `k_e`
    (`dt_s = c / (8 U)`), made one time for each `k_e`."""
    return rectangular(aspect_ratio=2000.0, chord_m=CHORD_M, chordwise=8, spanwise=1,
                       speed_ms=_speed(k_e), tip_inset=0.0)


def _three_periods(k_e: float) -> float:
    """The duration of a run: 3 encounter periods."""
    return 3.0 / _encounter(k_e)[1]


def _steps(k_e: float) -> int:
    """The step count of a run (the rule of `Simulator.prescribed`, as
    `test_unsteady_bands._steps`)."""
    return math.floor(_three_periods(k_e) / _stand_in(k_e)[1].dt_s + 1e-9) + 1


def _run(k_e: float, engine: str, case: hs.Prescribed) -> tuple[NDArray[np.float64], hs.Result]:
    """The step times and the result of `case` on the stand-in of `k_e` through
    `hs.mesh_unchecked`, `te_fraction` 0.2, wake 75 chords, `sea_surface` "calm", on `engine`.
    A march that stops early fails. Prints the wall time."""
    vessel, plan = _stand_in(k_e)
    config = dataclasses.replace(plan, density_kgm3=DENSITY_KGM3, te_fraction=0.2,
                                 wake_length_m=75.0 * CHORD_M, engine=engine,
                                 sea_surface="calm")
    start = time.perf_counter()
    result = hs.build(vessel, hs.mesh_unchecked(vessel, plan), config).prescribed(case)
    print(f"P1 k_e {k_e} {engine} {'sea' if case.sea else 'heave'}: {_steps(k_e)} steps, "
          f"{time.perf_counter() - start:.1f} s")
    assert result.time_s is not None and len(result.time_s) == _steps(k_e), result.health
    return result.time_s, result


def _sea(k_e: float) -> hs.Sea:
    """The head sea of `k_e`: the orbital speed `a w exp(-k_w 10 c)` at the foil is 0.005 U."""
    amplitude_m = ORBITAL * _speed(k_e) * math.exp(WAVE_NUMBER * DEPTH_M) / OMEGA_RADS
    return hs.Sea.regular(height_m=2.0 * amplitude_m, period_s=2.0 * math.pi / OMEGA_RADS,
                          from_deg=0.0)


def _sea_lift(k_e: float, engine: str) -> complex:
    """The lift for each metre of span in the head sea over the equal body velocity `-v_z` of
    the water at the midchord (both first harmonics at `w_e`)."""
    speed = _speed(k_e)
    _, frequency = _encounter(k_e)
    sea = _sea(k_e)
    case = hs.Prescribed({hs.flight.surge: speed}, duration_s=_three_periods(k_e), sea=sea,
                         heading_deg=0.0, pose={hs.flight.height: -DEPTH_M})
    time_s, result = _run(k_e, engine, case)
    assert SEA_HOST_LOADS in result.health and POSE_NO_EFFECT not in result.health
    # The water velocity of the sea at the midchord at the frame of each step, with the depth
    # below the calm plane (`calm_plane`: the NED z of the point; the plate is at body z = 0
    # and does not turn).
    nu = np.zeros((len(time_s), 6))
    nu[:, 0] = speed
    frames = march_frames(case, nu, _stand_in(k_e)[1].dt_s)
    water_z = np.array([velocity_body(sea, frame, MIDCHORD, frame.position_ned[2])[0, 2]
                        for frame in frames])
    assert frames[0].position_ned[2] == pytest.approx(DEPTH_M, rel=1e-12)
    velocity = harmonic(time_s, -water_z, frequency)
    assert abs(velocity) == pytest.approx(ORBITAL * speed, rel=1e-6)
    # The same harmonic in closed form, from design 5.1 and not from `march_frames`: the sea
    # goes to the south (chi = pi, eps = 0) and the midchord is at x_N = U t - c/4, so
    # psi = -(w + k_w U) t + k_w c/4 and -v_z = a w exp(-k_w h) sin(psi)
    # = Re(i exp(-i k_w c/4) a w exp(-k_w h) e^{i w_e t}), with a w exp(-k_w h) = 0.005 U.
    closed = ORBITAL * speed * 1j * cmath.exp(-0.25j * WAVE_NUMBER * CHORD_M)
    assert abs(velocity - closed) <= 1e-6 * abs(closed)          # the guard above, rel 1e-6
    return harmonic(time_s, -result.total_wrench_body[:, 2] / SPAN_M, frequency) / velocity


def _heave_lift(k_e: float, engine: str) -> complex:
    """The lift for each metre of span in a heave of `w_e` with no sea, velocity amplitude
    W = 0.005 U, over the body z velocity `-i W` (the mapping of
    `test_unsteady_bands.heave_lift`)."""
    speed = _speed(k_e)
    _, frequency = _encounter(k_e)
    amplitude_ms = ORBITAL * speed
    motion = {hs.flight.surge: speed, hs.flight.heave: hs.Sine(0.0, amplitude_ms, frequency)}
    time_s, result = _run(k_e, engine, hs.Prescribed(motion, duration_s=_three_periods(k_e)))
    lift = harmonic(time_s, -result.total_wrench_body[:, 2] / SPAN_M, frequency)
    return lift / (-1j * amplitude_ms)


def _theodorsen(k_e: float) -> complex:
    """`bisplinghoff1955` eq. 5-311 for the heave of `_heave_lift`, over `-i W`."""
    omega, _ = _encounter(k_e)
    amplitude_ms = ORBITAL * _speed(k_e)
    lift = theodorsen_lift(k_e, heave_m=-amplitude_ms / omega, axis_a=-0.5,
                           semichord_m=SEMICHORD_M, speed_ms=_speed(k_e),
                           density_kgm3=DENSITY_KGM3)
    return lift / (-1j * amplitude_ms)


@pytest.mark.parametrize("k_e", REDUCED)
@pytest.mark.parametrize("engine", ["reference", pytest.param("warp", marks=pytest.mark.gpu)])
def test_p1_a_long_head_sea_is_a_heave(k_e, engine, request):
    if engine == "warp":
        request.getfixturevalue("gpu")
    sea_lift = _sea_lift(k_e, engine)          # complex: amplitude and phase against the water velocity
    heave = _heave_lift(k_e, engine)           # complex: the same against the heave velocity
    theodorsen = _theodorsen(k_e)
    print(f"P1 k_e {k_e} U {_speed(k_e):.6f} m/s, sea height {2.0 * _sea(k_e).amplitude_m[0]:.6f}"
          f" m, period {2.0 * math.pi / OMEGA_RADS:.6f} s, {_steps(k_e)} steps; (b) heave over "
          f"Theodorsen: amplitude {abs(heave) / abs(theodorsen) - 1.0:+.3%}, phase "
          f"{math.degrees(cmath.phase(heave / theodorsen)):+.3f} deg (band 2 %, 2 deg)")
    ratio = abs(sea_lift) / abs(heave)
    phase_deg = float(np.degrees(np.angle(sea_lift / heave)))
    print(k_e, engine, ratio, phase_deg, "theodorsen:", abs(heave) / abs(theodorsen))
    assert abs(ratio - 1.0) <= AMPLITUDE_BAND
    assert abs(phase_deg) <= PHASE_BAND_DEG
    # The P1 table of the page (`scripts/validate_sea.py`, typed) has these values to the
    # digits that it prints: each value is within half of its last printed digit, plus a margin
    # (designer: 2e-7 in the ratio, 2e-5 in the percent, 1e-4 degrees). The margin is about 2.5
    # times the measured difference of the two engines (up to 8e-8 in the ratio and 1e-5
    # degrees): two values are 3e-8 from a rounding edge (the ratio at k_e 0.05, the percent at
    # k_e 0.10), so a compare of the texts can fail on fp32 noise of the Warp engine.
    (row,) = [one for one in P1_ROWS if one[0] == f"{k_e:.2f}"]
    typed = re.fullmatch(r"(\S+) \((\S+) %\)", row[2])
    assert typed is not None and row[1] == str(_steps(k_e))
    assert abs(ratio - float(typed[1])) <= 0.5e-6 + 2e-7
    assert abs(100.0 * (ratio - 1.0) - float(typed[2])) <= 0.5e-3 + 2e-5
    assert abs(phase_deg - float(row[3])) <= 0.5e-3 + 1e-4
