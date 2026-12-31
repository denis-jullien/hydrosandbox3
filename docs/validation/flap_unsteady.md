# The unsteady lift of a flap (2026-12-31)

The lift of a flap that oscillates, against the theory of a thin airfoil (`theodorsen1935`
eq. XVIII, terms of the flap angle; `validation.analytic.theodorsen_flap_lift`). Before this record
only a steady flap and a flap step were checked.

Case: the 2-D stand-in with a flap of 0.25 chord, 6 m/s, chord 0.1 m, flap amplitude 1 degree, wake
75 chords, 3 periods, the reference solver, no viscous tables. `k = w c / (2 U)`. The first harmonic
of the lift is given in two ways: against the theory, and against the theory times the steady ratio
of the same lattice. The second one is the unsteady part only.

| Rings | Steady ratio | k | Amplitude | Amplitude over steady | Phase |
|---|---|---|---|---|---|
| 4 | 0.898 | 0.05 | -10.14 % | +0.07 % | +0.29 deg |
| 4 | 0.898 | 0.1 | -9.95 % | +0.27 % | +0.59 deg |
| 4 | 0.898 | 0.25 | -8.05 % | +2.40 % | +1.31 deg |
| 4 | 0.898 | 0.5 | -2.47 % | +8.61 % | +0.68 deg |
| 8 | 0.946 | 0.05 | -5.40 % | +0.01 % | +0.05 deg |
| 8 | 0.946 | 0.1 | -5.39 % | +0.02 % | +0.12 deg |
| 8 | 0.946 | 0.25 | -4.60 % | +0.86 % | +0.38 deg |
| 8 | 0.946 | 0.5 | -1.76 % | +3.86 % | +0.05 deg |
| 16 | 0.972 | 0.05 | -2.78 % | -0.01 % | -0.05 deg |
| 16 | 0.972 | 0.1 | -2.85 % | -0.07 % | -0.08 deg |
| 16 | 0.972 | 0.25 | -2.61 % | +0.17 % | -0.03 deg |
| 16 | 0.972 | 0.5 | -1.32 % | +1.50 % | -0.23 deg |
| 32 | 0.986 | 0.05 | -1.41 % | -0.01 % | -0.08 deg |
| 32 | 0.986 | 0.1 | -1.51 % | -0.11 % | -0.14 deg |
| 32 | 0.986 | 0.25 | -1.52 % | -0.12 % | -0.18 deg |
| 32 | 0.986 | 0.5 | -1.00 % | +0.41 % | -0.32 deg |

Reading:

- The unsteady part is good. At 8 rings it is within 0.9 % and 0.4 degrees up to k = 0.25, and the
  difference becomes smaller with more rings.
- The steady ratio is the known error of a flap on a coarse lattice (`stage2a.md` section 5). In a
  flight the section tables correct it.
- At 4 rings the lift is 2.4 % too large and 1.3 degrees early at k = 0.25, and 8.6 % too large at
  k = 0.5. The saved craft have 2 to 4 rings, so a very fast flap motion gives too much lift there.
- This is a check against a theory, not against a measurement. One corpus search gave measurements
  only for an airfoil in compressible air (`hariharan1996`). They are not used here.

The test is `test_theodorsen_flap` (`tests/validation/test_unsteady_bands.py`), with the limits of the
other unsteady cases: 2 % and 2 degrees on the unsteady part, at 8 rings.
