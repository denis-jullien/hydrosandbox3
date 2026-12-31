"""The unsteady bands of stage 2a: the bands of design section 19.7 (approved by Denis on
2026-11-21) as amended by section 19.11 (Denis, 2026-11-22). A band is never tuned. When a band
fails and the failure is known and accepted by Denis, its test gets a strict expected-failure
mark with the reason and the measured value, so the validation suite is green and a new failure
is visible; a marked band that starts to pass fails the suite until the mark is removed. A mark
is added only on a decision of Denis (design 19.11, item 4); no band has a mark.

The analytic bands use the 2-D stand-in: the rectangular wing of aspect ratio 2000 (span
200 m), chord 0.1 m, 8 chordwise rings and one strip with no free tip width, through
`hs.mesh_unchecked` (one strip of a very large aspect ratio cannot pass the ring aspect gate).
Its sections are at the two tips and its part mesh has `least_strips` 1, so the mesher keeps the
one strip (design 19.13, item 6).
The quarter-chord line goes through the body origin, so the midchord is at body x = -c/4.
Settings: 6 m/s, density 1025 kg/m^3 (`SPEED_MS`, `CHORD_M` and `DENSITY_KGM3` of
`scripts/validate_stage2a.py`), `dt_s = c / (8 U)` (the solve), `te_fraction = 0.2` (the
default of `hs.Solve`, set from the Wagner case), wake 75 chords = 7.5 m (`walree1999` §5.2:
"more than sufficient"). The lift for each metre of span is the force over the span.

The reduced frequency is `k = w c / (2 U)`. A period has `pi N / k` steps (N = 8: 502.7, 251.3
and 100.5 steps for k = 0.05, 0.10, 0.25). Each oscillating run lasts 3 periods and is measured
on the last one with `harmonic` (`walree1999` §5.2: the start-up effects decay after one
oscillation). All complex amplitudes are in the real-part convention
`value(t) = Re(A e^{i w t})`, as the functions of `hydrosandbox.validation.analytic`.

The reference lift of `bisplinghoff1955` eq. 5-311 and 5-376 is normal to the mean flight path.
In the heave and gust cases the body does not turn: the lift is `-Fz` of the body. In the pitch
case the body turns about its origin, whose velocity stays along the flight path: the lift is
`lift_drag` (the force normal to the velocity of the body origin).

The bands on the oscillating wing (design 19.11, item 2, rows 3 and 4; `walree1999` §5.2) use the
3-D wing of the record (`heave_run` and `pitch_run` of `scripts/validate_stage2a.py`): aspect
ratio 6, flat section, 16 strips with the free tip width 0.25 (sections at the two tips, part
plan `least_strips` 1: design 19.13, item 6), `hs.mesh`, `dt_s = c / (N U)`, the `te_fraction`
of `hs.Solve` (its default, 0.2 today; the settings of the reference file record it, so a new
default makes the file stale) and the default wake of `hs.Solve` (design 9.3), mean incidence
4 degrees, k = 0.20, 3 periods. They compare the first-harmonic amplitudes of the lift (normal to
the mean flight path in heave, to the velocity of the body origin in pitch) and of the body x
force with our own N 16 result, in `data/stage2a_reference.json`; make it with
`pixi run python scripts/validate_stage2a.py --unsteady`.
"""

import cmath
import dataclasses
import json
import math
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.validation.analytic import (
    sears_lift,
    theodorsen_flap_lift,
    theodorsen_lift,
    wagner,
)
from hydrosandbox.validation.measure import harmonic, lift_drag
from hydrosandbox.validation.wings import rectangular
from scripts.validate_stage2a import (
    CHORD_M,
    DENSITY_KGM3,
    FLAP_CHORD_RATIO,
    OSCILLATING_FINER,
    SPEED_MS,
    Motion,
    flap_steady,
    oscillating_harmonics,
    oscillating_settings,
    record_wing,
    rounded,
    stand_in,
)

pytestmark = pytest.mark.validation_slow

SPAN_M = 2000.0 * CHORD_M
SEMICHORD_M = 0.5 * CHORD_M
REDUCED_FREQUENCIES = (0.05, 0.10, 0.25)


def _stand_in() -> tuple[hs.Craft, hs.Solve]:
    """The 2-D stand-in, 8 x 1, with no free tip width (the lift for each metre of span is the
    force over the full span); its solve has `dt_s = c / (8 U)`."""
    return rectangular(aspect_ratio=2000.0, chord_m=CHORD_M, chordwise=8, spanwise=1,
                       speed_ms=SPEED_MS, tip_inset=0.0)


def _steps(duration_s: float) -> int:
    """The step count of a run of `duration_s`. It copies the rule of `Simulator.prescribed`:
    `floor(duration_s / dt_s + 1e-9) + 1` steps at the times `n dt_s` (the `1e-9` keeps a
    quotient just below a whole number, as 0.29 / 0.0025, from losing its last step). The rule is
    not public; `_run` checks the step count of each run against it, and the pitch test checks
    each step time against its Samples times, so a change of the rule fails here."""
    return math.floor(duration_s / _stand_in()[1].dt_s + 1e-9) + 1


def _run(case: hs.Prescribed) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The step times and the body wrenches (K, 6) of `case` on the 2-D stand-in through
    `hs.mesh_unchecked`, `te_fraction` 0.2, wake 75 chords. A march that stops early fails."""
    vessel, plan = _stand_in()
    config = dataclasses.replace(plan, density_kgm3=DENSITY_KGM3, te_fraction=0.2,
                                 wake_length_m=75.0 * CHORD_M, engine="reference")
    result = hs.build(vessel, hs.mesh_unchecked(vessel, plan), config).prescribed(case)
    assert result.time_s is not None and len(result.time_s) == _steps(case.duration_s), (
        result.health)
    return result.time_s, result.total_wrench_body


def _frequency(k: float) -> tuple[float, float]:
    """The circular frequency (rad/s) and the frequency (Hz) of the reduced frequency `k`."""
    omega = 2.0 * k * SPEED_MS / CHORD_M
    return omega, omega / (2.0 * math.pi)


def _three_periods(k: float) -> float:
    """The duration of an oscillating run: 3 periods."""
    return 3.0 / _frequency(k)[1]


def _check(found: complex, reference: complex) -> None:
    """Band: amplitude 2 %, phase 2 degrees (design 19.7). One assertion, so that a failure
    gives the two differences."""
    amplitude = abs(found) / abs(reference) - 1.0
    phase_deg = math.degrees(cmath.phase(found / reference))
    assert abs(amplitude) <= 0.02 and abs(phase_deg) <= 2.0, (
        f"first harmonic of the lift {abs(found):.4f} N/m at {math.degrees(cmath.phase(found)):.3f}"
        f" deg; reference {abs(reference):.4f} N/m at {math.degrees(cmath.phase(reference)):.3f}"
        f" deg: amplitude {amplitude:+.2%} (band 2 %), phase {phase_deg:+.3f} deg (band 2 deg)")


def heave_lift(k: float) -> tuple[complex, complex]:
    """The 2-D heave case at `k`: the first harmonic of the lift for each metre of span, and the
    reference of bisplinghoff1955 eq. 5-311. Shared with the guard of the default suite
    (`tests/solver/test_unsteady_guard.py`).

    Heave with a velocity amplitude of U tan(1 degree), surge U.
    Mapping: the body z velocity (down) is w(t) = W sin(w t) = Re(-i W e^{i w t}); the heave h
    of eq. 5-311 is positive down, so h' = w and h = Re((-W / w) e^{i w t}): heave_m = -W / w.
    The axis does not change a pure heave; the quarter chord (a = -1/2) is given."""
    omega, frequency = _frequency(k)
    amplitude_ms = SPEED_MS * math.tan(math.radians(1.0))
    motion = {hs.flight.surge: SPEED_MS, hs.flight.heave: hs.Sine(0.0, amplitude_ms, frequency)}
    time_s, wrench = _run(hs.Prescribed(motion, duration_s=_three_periods(k)))
    reference = theodorsen_lift(k, heave_m=-amplitude_ms / omega, axis_a=-0.5,
                                semichord_m=SEMICHORD_M, speed_ms=SPEED_MS,
                                density_kgm3=DENSITY_KGM3)
    return harmonic(time_s, -wrench[:, 2] / SPAN_M, frequency), reference


@pytest.mark.parametrize("k", REDUCED_FREQUENCIES)
def test_theodorsen_heave(k):
    # Band: amplitude 2 %, phase 2 degrees against bisplinghoff1955 eq. 5-311 (design 19.7).
    _check(*heave_lift(k))


@pytest.mark.parametrize("k", REDUCED_FREQUENCIES)
def test_theodorsen_pitch(k):
    # Band: amplitude 2 %, phase 2 degrees against bisplinghoff1955 eq. 5-311 (design 19.7).
    # Pitch of 1 degree about the quarter chord (the body origin): a = -1/2.
    # Case: theta(t) = theta_a sin(w t) (nose up); the body origin moves at U along a straight
    # path, so in body axes surge = U cos(theta), heave = U sin(theta), pitch_rate = theta',
    # given as Samples at each step time (the simulator samples a law at n dt_s).
    # Mapping: theta = Re(-i theta_a e^{i w t}): pitch_rad = -i theta_a.
    omega, frequency = _frequency(k)
    steps = _steps(_three_periods(k))
    time_s = np.arange(steps) * _stand_in()[1].dt_s           # the step times of the run
    theta_a = math.radians(1.0)
    theta = theta_a * np.sin(omega * time_s)
    surge, heave = SPEED_MS * np.cos(theta), SPEED_MS * np.sin(theta)
    rate = theta_a * omega * np.cos(omega * time_s)

    def samples(values):
        return hs.Samples(tuple(time_s.tolist()), tuple(values.tolist()))

    motion = {hs.flight.surge: samples(surge), hs.flight.heave: samples(heave),
              hs.flight.pitch_rate: samples(rate)}
    run_time_s, wrench = _run(hs.Prescribed(motion, duration_s=_three_periods(k)))
    np.testing.assert_array_equal(run_time_s, time_s)
    zero = np.zeros(steps)
    lift, _ = lift_drag(wrench, np.column_stack((surge, zero, heave, zero, zero, zero)))
    reference = theodorsen_lift(k, pitch_rad=-1j * theta_a, axis_a=-0.5,
                                semichord_m=SEMICHORD_M, speed_ms=SPEED_MS,
                                density_kgm3=DENSITY_KGM3)
    _check(harmonic(time_s, lift / SPAN_M, frequency), reference)


@pytest.mark.parametrize("k", REDUCED_FREQUENCIES)
def test_theodorsen_flap(k):
    # An oscillating flap of 0.25 chord, 1 degree, on the 2-D stand-in at rest in incidence, against
    # theodorsen1935 eq. XVIII. The steady lift of a flap is 5.4 % too small at 8 rings (design
    # 19.10, item 5: the section tables carry the flap effectiveness), so the lift is divided by the
    # steady ratio of the same lattice, and this test looks only at the unsteady part. Band:
    # amplitude 2 %, phase 2 degrees, the limits of the other unsteady cases (design 19.7).
    # Measured 2026-12-31: +0.01, +0.02, +0.86 %; +0.05, +0.12, +0.38 degrees.
    # Mapping: beta = beta_a sin(w t) = Re(-i beta_a e^{i w t}).
    _, frequency = _frequency(k)
    vessel, plan = stand_in(8, flap=True)
    config = dataclasses.replace(plan, density_kgm3=DENSITY_KGM3, te_fraction=0.2,
                                 wake_length_m=75.0 * CHORD_M, engine="reference")
    beta_a = math.radians(1.0)
    angle = hs.Sine(0.0, beta_a, frequency)
    result = hs.build(vessel, hs.mesh_unchecked(vessel, plan), config).prescribed(
        hs.Prescribed({hs.flight.surge: SPEED_MS}, {vessel.thing("flap", hs.Flap).angle: angle},
                      duration_s=_three_periods(k)))
    steady = flap_steady(8)
    reference = theodorsen_flap_lift(k, flap_rad=-1j * beta_a, flap_chord_ratio=FLAP_CHORD_RATIO,
                                     semichord_m=SEMICHORD_M, speed_ms=SPEED_MS,
                                     density_kgm3=DENSITY_KGM3)
    lift = harmonic(result.time_s, -result.total_wrench_body[:, 2] / SPAN_M, frequency)
    _check(lift, reference * steady["effectiveness"] / steady["reference"])


@pytest.mark.parametrize("k", REDUCED_FREQUENCIES)
def test_sears_gust(k):
    # Band: amplitude 2 %, phase 2 degrees against bisplinghoff1955 eq. 5-376 (design 19.7).
    # Upward gust of amplitude 0.1 m/s: amplitude_ms = (0, 0, -0.1) (body z is down); surge U
    # only (the simulator refuses a gust with a rotation); wavelength 2 pi U / w = pi c / k.
    # Phase: the gust at a water point X is 0.1 cos(2 pi X / L + phase) upward. The axes of the
    # water are the body axes at t = 0 and the body moves at U along x, so the midchord (body
    # x = -c/4) is at X = U t - c/4: the gust there is 0.1 cos(w t - 2 pi (c/4) / L + phase),
    # with 2 pi U / L = w. For 0.1 cos(w t) at the midchord: phase = 2 pi (c/4) / L = k / 2.
    # A point a distance d aft of the midchord is at X = U t - c/4 - d: it sees
    # 0.1 cos(w (t - d / U)), the gust of eq. 5-374. Mapping: gust_ms = 0.1 (real).
    _, frequency = _frequency(k)
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, -0.1), wavelength_m=math.pi * CHORD_M / k,
                       phase_rad=k / 2.0)
    time_s, wrench = _run(
        hs.Prescribed({hs.flight.surge: SPEED_MS}, duration_s=_three_periods(k), gust=gust))
    reference = sears_lift(k, gust_ms=0.1, semichord_m=SEMICHORD_M, speed_ms=SPEED_MS,
                           density_kgm3=DENSITY_KGM3)
    _check(harmonic(time_s, -wrench[:, 2] / SPAN_M, frequency), reference)


WAGNER_TRAVEL = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 20.0)
"""The travel U t / c at which a failure of the Wagner band shows the curve."""


def test_wagner():
    # Band: 3 % at each step with U t / c from 1 to 20 against wagner(2 U t / c) times the
    # steady 2-D lift pi rho U^2 c sin(alpha) for each metre of span (design 19.7; the start
    # at one chord of travel is design 19.11, item 3: the values before one chord are in the
    # record, docs/validation/stage2a.md; the message gives the curve from 0.5). The
    # reference is bisplinghoff1955 eq. 5-367, L = 2 pi rho U^2 b alpha phi(s), with phi of eq.
    # 5-369: its coefficient is the steady lift of thin-airfoil theory (phi = 1), here with
    # sin(alpha) for alpha (5e-5 apart at 1 degree). This analytic 2-D value is the reference,
    # not the captive lift of the stand-in. Impulsive start at incidence 1 degree: surge U cos(alpha) and heave
    # U sin(alpha) from step 0, constant. The time of step n is n dt_s (the impulsive start is
    # step 0), so U t / c = n / 8 and s = 2 U t / c is the travel in semichords. The motion is
    # constant, so the lift is `lift_drag`.
    alpha = math.radians(1.0)
    velocity = np.array([SPEED_MS * math.cos(alpha), 0.0, SPEED_MS * math.sin(alpha), 0, 0, 0])
    motion = {hs.flight.surge: float(velocity[0]), hs.flight.heave: float(velocity[2])}
    time_s, wrench = _run(hs.Prescribed(motion, duration_s=20.0 * CHORD_M / SPEED_MS))
    lift, _ = lift_drag(wrench, velocity)
    travel = SPEED_MS * time_s / CHORD_M
    assert travel[-1] == pytest.approx(20.0, rel=1e-12)
    steady = math.pi * DENSITY_KGM3 * SPEED_MS**2 * CHORD_M * math.sin(alpha)
    difference = lift / SPAN_M / (wagner(2.0 * travel) * steady) - 1.0
    inside = travel >= 1.0 - 1e-9
    worst = int(np.argmax(np.where(inside, np.abs(difference), 0.0)))
    curve = ", ".join(f"{x:g}: {difference[np.argmin(np.abs(travel - x))]:+.2%}"
                      for x in WAGNER_TRAVEL)
    largest = float(abs(difference[worst]))
    assert largest <= 0.03, (
        f"lift over the Wagner lift - 1 at U t / c = {curve}; largest {difference[worst]:+.2%} "
        f"at U t / c = {travel[worst]:g} (band 3 %)")


REFERENCE = Path(__file__).parent / "data" / "stage2a_reference.json"


def _oscillating_reference(motion: Motion) -> dict[str, complex]:
    """The first harmonics of the N 16 x M 16 case of `motion` in the reference file. The file
    holds the finer case of the bands: a change of the wing builder, of the solve or of a
    setting makes it stale (run the script again), and the test stops here."""
    finer = json.loads(REFERENCE.read_text())["unsteady"]["rectangular_ar6_16x16"]
    vessel, plan = record_wing(OSCILLATING_FINER, 0.0)
    assert (finer["vessel_id"], finer["plan_id"]) == (vessel.id, plan.mesh_id), (
        "stale reference file: run scripts/validate_stage2a.py --unsteady")
    assert finer["settings"] == rounded(oscillating_settings()), (
        "stale reference file: run scripts/validate_stage2a.py --unsteady")
    return {name: complex(*finer[motion][name]) for name in ("lift", "force_x")}


def _check_oscillating(motion: Motion, chordwise: int, lift_band: float) -> None:
    """Band: the first-harmonic amplitude of the lift within `lift_band`, of the body x force
    within 1 %, against N 16 x M 16. One assertion, so that a failure gives the two
    differences."""
    reference = _oscillating_reference(motion)
    found = oscillating_harmonics(motion, chordwise)
    lift = abs(found["lift"]) / abs(reference["lift"]) - 1.0
    force_x = abs(found["force_x"]) / abs(reference["force_x"]) - 1.0
    assert abs(lift) <= lift_band and abs(force_x) <= 0.01, (
        f"{motion} {chordwise} x 16 against 16 x 16: lift amplitude {abs(found['lift']):.4f} N "
        f"against {abs(reference['lift']):.4f} N, {lift:+.2%} (band {lift_band:.1%}); force_x "
        f"amplitude {abs(found['force_x']):.4f} N against {abs(reference['force_x']):.4f} N, "
        f"{force_x:+.2%} (band 1.0%)")


@pytest.mark.parametrize("motion", ["heave", "pitch"])
def test_oscillating_wing_8x16_against_16x16(motion):
    # Band: lift amplitude 1 %, force_x amplitude 1 % (design 19.11, item 2, row 3; walree1999
    # §5.2, Fig. 5.4a: "for an error less than 1 %, N = 8 is required, for M = 16").
    _check_oscillating(motion, 8, 0.01)


@pytest.mark.parametrize("motion", ["heave", "pitch"])
def test_oscillating_wing_4x16_against_16x16(motion):
    # Band: lift amplitude 2.5 %, force_x amplitude 1 % (design 19.11, item 2, row 4;
    # walree1999 §5.2, conclusion).
    _check_oscillating(motion, 4, 0.025)
