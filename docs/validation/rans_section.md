# The RANS check points of the flap hinge moment: the record

This record is made by `scripts/rans_section_record.py` from the kept results in `tests/validation/data/rans_section/`. Do not edit it by hand. The design is `docs/superpowers/specs/2026-12-06-section-cfd-check-points-design.md` (section 6); the bands B1 to B6 are those of the plan, approved by Denis on 2026-12-07. A band is hard: a miss is reported here and to the owner. It is never tuned.

**State: 44 of 44 cases have a kept result.** Maker version 2, OpenFOAM-v2412 (2412), build v2412.

Read this first:

- The values are 2-D RANS (`simpleFoam`, k-omega SST, fully turbulent). A case that does not converge goes on with URANS (`pimpleFoam`); its value is the time mean of the last window of 0.1 c/U (spec 5.4). The steady cycle mean and its half amplitude are always beside it.
- Each stop is judged at fixed checkpoints (steady: every 100 iterations; URANS: every 0.01 c/U), so the stop is a function of the case only (ruling R13, maker 2). But on the one case measured (NACA 0009, hinge 0.8, incidence 2, f 1.41421356), the URANS level changed with its start state by about 1.4 % in `ch_f` (measured before R13; section 1, "The URANS level and its start state"). The other cases that shed were not measured.
- The y+ check and the side labels of `views/wall.json` take a wall face as base when abs(n_x) > 0.9 (`post.py`). This rule also takes faces at the nose. Measured on the test data `cfd/tests/data/n0_a2_f1`: 36 faces are base, 10 of them at the nose (x from 1e-5 to 7.4e-4 c). So the y+ mean and the y+ maximum away from the base skip the nose, the base y+ maximum holds nose values, and `wall.json` labels the nose "base" with no cf. On that case the nose y+ maximum is 1.587 and the reported maximum away is 1.495 (both below 2). `ch`, `ch_own` and band B5 do not use these faces (they use x > hinge). The fix changes the content of a result: it waits for the next maker version (spec, section 5.4, "The next maker version").
- RANS includes the wall shear in `ch`. XFOIL `FMOM` uses the pressure only.
- `ch` is positive toward a positive flap angle (trailing edge down), by `1/2 rho U^2 c^2`; `ch_f = ch / (1 - hinge)^2`. The slopes are per degree.
- `cd` is not verified in this slice (every case has the flag "cd not verified"; the tables below do not repeat it).
- XFOIL (a): the kept table read at the RANS `cl` (the value of the simulator), with its causes. XFOIL (b): a new tripped XFOIL run at the incidence, flap angle and Reynolds number of the case, on the coordinates of the CFD case. Causes: "outside" (Reynolds number or flap angle outside the table axis: the end value is read), "lift" (the `cl` is outside a cell: the end value of the cell), "borrowed" (a cell with no branch of its own), "hole" (the reading joins two incidence points across points with no hinge value; for (b): XFOIL did not converge), "no table" (no store keeps the table).

## The bands

| Band | Check | Limit | Status | Worst value |
|---|---|---|---|---|
| B1 | NACA 0009, flap slope of `ch_f` against Toll | 10 % | pass | 7.25 % |
| B2 | NACA 0009, incidence slope of `ch_f` against Toll | 15 % | pass | 4.18 % |
| B3 | NACA 0009 0.20, incidence 2: spread of `ch_f`, f = 1, 0.71, 0.5 | 1 % | miss | 2.47 % |
| B4 | NACA 0009 0.20: radius 60 c against 30 c | 2 % | pass | 0.17 % |
| B5 | every case: second hinge moment against `forces` | 0.1 % | miss | 2.52 % |
| B6 | NACA 0009 mirror pairs, `cl` and `ch_f` | 1e-5 absolute | miss | 8.87e-05 |

The misses (reported, not tuned). Each missed check is a strict expected failure in `tests/validation/test_rans_section.py` (`REPORTED_MISSES`, ruling R16): the tier fails when one of them starts to pass, or when a check that is not in the list misses.

- B3: ch_f of f = 1, 0.71, 0.5: (max - min) / abs(medium): 2.47 % (limit 1.00 %)
- B5: naca0009 hinge 0.85 incidence -2 flap 0 Re 1.43e+06 f 1 R 30: 0.12 % (limit 0.10 %) (own 0.000126569, forces 0.000126722, abs 1.5e-07, rel 0.12 %)
- B5: naca0009 hinge 0.85 incidence 0 flap 0 Re 1.43e+06 f 1 R 30: 0.15 % (limit 0.10 %) (own -4.58686e-05, forces -4.58016e-05, abs 6.7e-08, rel 0.15 %)
- B5: naca0009 hinge 0.85 incidence 2 flap 0 Re 1.43e+06 f 1 R 30: 0.11 % (limit 0.10 %) (own -0.00013102, forces -0.00013116, abs 1.4e-07, rel 0.11 %)
- B5: naca0009 hinge 0.8 incidence 0 flap 0 Re 1.43e+06 f 1 R 30: 2.52 % (limit 0.10 %) (own 1.36201e-06, forces 1.32856e-06, abs 3.3e-08, rel 2.52 %)
- B5: naca0009 hinge 0.6 incidence 0 flap 0 Re 1.43e+06 f 1 R 30: 0.33 % (limit 0.10 %) (own 2.56051e-05, forces 2.55206e-05, abs 8.4e-08, rel 0.33 %)
- B6: flap chord 0.15, incidence +-2: abs(cl(+) + cl(-)): 1.97e-05 (limit 1e-05)
- B6: flap chord 0.15, incidence +-2: abs(ch_f(+) + ch_f(-)): 2.13e-05 (limit 1e-05)
- B6: flap chord 0.15, flap +-2: abs(cl(+) + cl(-)): 1.73e-05 (limit 1e-05)
- B6: flap chord 0.15, flap +-2: abs(ch_f(+) + ch_f(-)): 8.87e-05 (limit 1e-05)
- B6: flap chord 0.20, incidence +-2: abs(cl(+) + cl(-)): 4.07e-05 (limit 1e-05)
- B6: flap chord 0.20, flap +-2: abs(cl(+) + cl(-)): 3.98e-05 (limit 1e-05)
- B6: flap chord 0.30, incidence +-2: abs(cl(+) + cl(-)): 2.3e-05 (limit 1e-05)
- B6: flap chord 0.30, flap +-2: abs(cl(+) + cl(-)): 1.5e-05 (limit 1e-05)
- B6: flap chord 0.40, incidence +-2: abs(cl(+) + cl(-)): 2.52e-05 (limit 1e-05)
- B6: flap chord 0.40, flap +-2: abs(cl(+) + cl(-)): 2.53e-05 (limit 1e-05)

Band B5 for each case. The band value is the relative error `abs(own - forces) / max(abs(forces), 1e-12)` (`run.py`). Where `ch` is near 0, the small denominator makes the relative error large; the absolute difference is beside it. The band is not changed.
The 5 misses of B5 are cases with `ch` near 0 (measured: abs(`ch_forces`) at most 0.000131; absolute differences 3.3e-08 to 1.5e-07).

| Case | `ch_own` | `ch_forces` | Absolute difference | Relative error | Status |
|---|---|---|---|---|---|
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 1.41 R 30 | -0.000402572 | -0.000402845 | 2.7e-07 | 0.07 % | pass |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | -0.000334339 | -0.000334558 | 2.2e-07 | 0.07 % | pass |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 0.707 R 30 | -0.000367884 | -0.00036797 | 8.6e-08 | 0.02 % | pass |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 0.5 R 30 | -0.000365919 | -0.000365961 | 4.2e-08 | 0.01 % | pass |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 1 R 60 | -0.000337567 | -0.00033777 | 2e-07 | 0.06 % | pass |
| naca0009 hinge 0.8 incidence 0 flap 2 Re 1.43e+06 f 1 R 60 | -0.000942033 | -0.00094245 | 4.2e-07 | 0.04 % | pass |
| naca0009 hinge 0.85 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | 0.000126569 | 0.000126722 | 1.5e-07 | 0.12 % | miss |
| naca0009 hinge 0.85 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | -4.58686e-05 | -4.58016e-05 | 6.7e-08 | 0.15 % | miss |
| naca0009 hinge 0.85 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | -0.00013102 | -0.00013116 | 1.4e-07 | 0.11 % | miss |
| naca0009 hinge 0.85 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | 0.000517208 | 0.000517532 | 3.2e-07 | 0.06 % | pass |
| naca0009 hinge 0.85 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | -0.000495155 | -0.00049551 | 3.6e-07 | 0.07 % | pass |
| naca0009 hinge 0.8 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | 0.000332656 | 0.000332876 | 2.2e-07 | 0.07 % | pass |
| naca0009 hinge 0.8 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | 1.36201e-06 | 1.32856e-06 | 3.3e-08 | 2.52 % | miss |
| naca0009 hinge 0.8 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | 0.00088615 | 0.000886603 | 4.5e-07 | 0.05 % | pass |
| naca0009 hinge 0.8 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | -0.000952918 | -0.0009533 | 3.8e-07 | 0.04 % | pass |
| naca0009 hinge 0.7 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | 0.00117183 | 0.00117219 | 3.5e-07 | 0.03 % | pass |
| naca0009 hinge 0.7 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | -6.26824e-05 | -6.26725e-05 | 9.9e-09 | 0.02 % | pass |
| naca0009 hinge 0.7 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | -0.00118884 | -0.00118915 | 3.2e-07 | 0.03 % | pass |
| naca0009 hinge 0.7 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | 0.00228699 | 0.00228755 | 5.6e-07 | 0.02 % | pass |
| naca0009 hinge 0.7 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | -0.00230836 | -0.00230894 | 5.8e-07 | 0.03 % | pass |
| naca0009 hinge 0.6 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | 0.0031035 | 0.00310377 | 2.7e-07 | 0.01 % | pass |
| naca0009 hinge 0.6 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | 2.56051e-05 | 2.55206e-05 | 8.4e-08 | 0.33 % | miss |
| naca0009 hinge 0.6 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | -0.00284426 | -0.00284471 | 4.5e-07 | 0.02 % | pass |
| naca0009 hinge 0.6 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | 0.0044202 | 0.00442094 | 7.4e-07 | 0.02 % | pass |
| naca0009 hinge 0.6 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | -0.00441466 | -0.0044154 | 7.4e-07 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence -2 flap 0 Re 1e+06 f 1 R 30 | -0.0202058 | -0.0202094 | 3.5e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 0 Re 1e+06 f 1 R 30 | -0.022077 | -0.0220809 | 3.9e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 1e+06 f 1 R 30 | -0.0235145 | -0.0235187 | 4.2e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap -2 Re 1e+06 f 1 R 30 | -0.0196436 | -0.0196471 | 3.5e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 2 Re 1e+06 f 1 R 30 | -0.0247947 | -0.0247991 | 4.4e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence -2 flap 0 Re 3e+06 f 1 R 30 | -0.0220344 | -0.0220385 | 4.1e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 0 Re 3e+06 f 1 R 30 | -0.0239636 | -0.0239681 | 4.4e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 3e+06 f 1 R 30 | -0.0254979 | -0.0255026 | 4.7e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap -2 Re 3e+06 f 1 R 30 | -0.0213981 | -0.0214022 | 4e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 2 Re 3e+06 f 1 R 30 | -0.0269072 | -0.0269121 | 4.9e-06 | 0.02 % | pass |
| YAN_Minipoc_v6 hinge 0.5948 incidence -2 flap 0 Re 6e+05 f 1 R 30 | -0.0337464 | -0.0337534 | 7e-06 | 0.02 % | pass |
| YAN_Minipoc_v6 hinge 0.5948 incidence 0 flap 0 Re 6e+05 f 1 R 30 | -0.0373761 | -0.0373837 | 7.6e-06 | 0.02 % | pass |
| YAN_Minipoc_v6 hinge 0.5948 incidence 2 flap 0 Re 6e+05 f 1 R 30 | -0.0402901 | -0.0402981 | 8e-06 | 0.02 % | pass |
| YAN_Minipoc_v6 hinge 0.5948 incidence 0 flap -2 Re 6e+05 f 1 R 30 | -0.0331311 | -0.0331377 | 6.6e-06 | 0.02 % | pass |
| YAN_Minipoc_v6 hinge 0.5948 incidence 0 flap 2 Re 6e+05 f 1 R 30 | -0.04193 | -0.0419385 | 8.5e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 1e+06 f 1.41 R 30 | -0.0237412 | -0.0237496 | 8.4e-06 | 0.04 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 1e+06 f 0.707 R 30 | -0.0233331 | -0.0233352 | 2.1e-06 | 0.01 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 5 Re 1e+06 f 1 R 30 | -0.0287291 | -0.0287338 | 4.7e-06 | 0.02 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 10 Re 1e+06 f 1 R 30 | -0.0335702 | -0.0335728 | 2.6e-06 | 0.01 % | pass |

## 1. Verification: NACA 0009, hinge 0.80, incidence 2 deg, Re 1.43e6

| f | Cells | Class | `cl` | `ch_f` | `cd` |
|---|---|---|---|---|---|
| 1.414 | 33434 | settled by URANS | 0.218165 | -0.00943194 | 0.0094411 |
| 1 | 66928 | settled by URANS | 0.217875 | -0.00938054 | 0.0095039 |
| 0.7071 | 133860 | converged | 0.217358 | -0.00919925 | 0.0095856 |
| 0.5 | 267712 | converged | 0.217073 | -0.00914904 | 0.009668 |

Observed order of `cl` (f = 1, 0.71, 0.5): 1.72; Richardson value of `cl`: 0.216725.
Spread of `ch_f` over f = 1, 0.71, 0.5 (band B3): 2.47 % of the medium value (miss).

### The URANS level and its start state (ruling R14)

Before ruling R13 (maker 1), one key ran three times: NACA 0009, hinge 0.8, incidence 2, flap 0, f 1.41421356 (the coarse grid). The steady stop then came from the wall-time poll, so each URANS run started from another steady state. All values below are measured (folders: `~/claude-scratch/2026-12-07/urans-probe/`, `~/claude-scratch/2026-12-07/urans-long/`, `~/claude-scratch/2026-12-07/urans-rerun/`).

| Run | Steady stop, iterations | URANS `ch_f` (settled) | Mean `ch_f`, 1 to 2 c/U |
|---|---|---|---|
| run 1 (probe) | 4260 | -0.0094344 | -0.0094304 |
| run 3 | 4229 | -0.0093158 | -0.0093006 |
| proof run | 4179 | -0.0093368 | - |

The gap between run 1 and run 3 does not close up to 2.0 c/U: `ch_f` 0.00011 at 0.3 to 0.4 c/U and 0.00013 at 1.9 to 2.0 c/U; `cl` 8e-05 and 0.00013. The spread of the two means over 1 to 2 c/U is 1.40 % in `ch_f` (computed from the measured means); the `cl` gap is about 0.06 % of `cl`. This record gives no cause for the two levels.

Ruling R13 (maker 2) judges each stop at fixed checkpoints, so the stop is now a function of the case only. Measured: two fresh runs of the same case with a poll of 5 s and 20 s gave a steady stop at 4000 iterations, a URANS end at 0.26 c/U and `ch_f` -0.009431944559866005, equal to the last digit. The run of this record (key `7bf888fb340d3532`) gives `ch_f` -0.009431944559866005 and `cl` 0.21816469785837325. But R13 does not remove the dependence of the URANS level on the start state: it fixes one start state for each key.

So:

- B3 (1 %) and B4 (2 %) cannot be judged below that spread on the NACA cases that shed (settled by URANS: 23 of the 25 kept NACA cases of this record). B3 measured 2.47 %, above the spread of 1.40 % (measured on the f 1.41421356 case). The B3 cases are of the classes settled by URANS, converged, converged (f = 1, 0.71, 0.5): a steady converged case has no URANS level. This record gives no cause for the B3 miss.
- The B6 values sit inside that spread: the largest B6 value is 4.1e-05 in `cl` and 8.9e-05 in `ch_f` (absolute), against the measured gaps of 8e-05 to 0.00013 in `cl` and 0.00011 to 0.00013 in `ch_f`. The spread is measured on one case only (f 1.41421356); the B6 pairs are at f = 1. A B6 pass would not show that each case sits on the right level.
- The B5 misses are cases with `ch` near 0, where the relative error has a small denominator (the absolute differences are in the B5 table above).
- The bands stay as approved.

Domain radius (band B4). The 60 c domain has two cases only: incidence +2 and flap +2. The section is symmetric, so `ch_f` is 0 at incidence 0 and flap 0, and a slope is `ch_f / 2` at the two radii. So the ratio of the slopes is the ratio of the `ch_f` values of the same case at 60 c and 30 c (a reading of the band, stated here).

| Case | `ch_f`, 30 c | `ch_f`, 60 c | Change | `cl`, 30 c | `cl`, 60 c |
|---|---|---|---|---|---|
| incidence 2, flap 0 | -0.00938054 | -0.00939682 | 0.17 % | 0.217875 | 0.219241 |
| incidence 0, flap 2 | -0.0231705 | -0.0231888 | 0.08 % | 0.112939 | 0.113669 |

## 2. Validation: NACA 0009 against Toll, with XFOIL beside it

Toll: `grumman1965`, tables 3.3.4.2-II (incidence) and 3.3.4.3-II (flap), the rows of the true contour (the values of `tests/solver/test_xfoil_hinge.py` and of check 2 of `docs/validation/flap_hinge.md`). Slopes of `ch_f` per degree, central differences over +-2 deg, Re 1.43e6. XFOIL: column (b), tripped. Bands: B1 (flap, 10 %), B2 (incidence, 15 %).

| Flap chord | Incidence slope: Toll, RANS, ratio, XFOIL, ratio | Flap slope: Toll, RANS, ratio, XFOIL, ratio | `ch_f(0, 0)` RANS |
|---|---|---|---|
| 0.15 | -0.00350, -0.003498, 1.000, -0.004044, 1.156 | -0.0101, -0.01083, 1.072, -0.01136, 1.124 | 0.000111 |
| 0.20 | -0.00450, -0.004688, 1.042, -0.005213, 1.158 | -0.0112, -0.01158, 1.034, -0.01237, 1.104 | -3.82e-05 |
| 0.30 | -0.00700, -0.006993, 0.999, -0.007744, 1.106 | -0.0127, -0.0129, 1.016, -0.01375, 1.083 | 9.04e-06 |
| 0.40 | -0.00950, -0.009239, 0.973, -0.01007, 1.060 | -0.0140, -0.01412, 1.008, -0.01522, 1.087 | -2.13e-05 |

Mirror pairs (band B6, `abs(v(+) + v(-))`, limit 1e-5):

| Pair | Value | Status |
|---|---|---|
| flap chord 0.15, incidence +-2: abs(cl(+) + cl(-)) | 1.97e-05 | miss |
| flap chord 0.15, incidence +-2: abs(ch_f(+) + ch_f(-)) | 2.13e-05 | miss |
| flap chord 0.15, flap +-2: abs(cl(+) + cl(-)) | 1.73e-05 | miss |
| flap chord 0.15, flap +-2: abs(ch_f(+) + ch_f(-)) | 8.87e-05 | miss |
| flap chord 0.20, incidence +-2: abs(cl(+) + cl(-)) | 4.07e-05 | miss |
| flap chord 0.20, incidence +-2: abs(ch_f(+) + ch_f(-)) | 8.18e-06 | pass |
| flap chord 0.20, flap +-2: abs(cl(+) + cl(-)) | 3.98e-05 | miss |
| flap chord 0.20, flap +-2: abs(ch_f(+) + ch_f(-)) | 5.96e-06 | pass |
| flap chord 0.30, incidence +-2: abs(cl(+) + cl(-)) | 2.3e-05 | miss |
| flap chord 0.30, incidence +-2: abs(ch_f(+) + ch_f(-)) | 9.53e-06 | pass |
| flap chord 0.30, flap +-2: abs(cl(+) + cl(-)) | 1.5e-05 | miss |
| flap chord 0.30, flap +-2: abs(ch_f(+) + ch_f(-)) | 3.76e-06 | pass |
| flap chord 0.40, incidence +-2: abs(cl(+) + cl(-)) | 2.52e-05 | miss |
| flap chord 0.40, incidence +-2: abs(ch_f(+) + ch_f(-)) | 8.72e-07 | pass |
| flap chord 0.40, flap +-2: abs(cl(+) + cl(-)) | 2.53e-05 | miss |
| flap chord 0.40, flap +-2: abs(ch_f(+) + ch_f(-)) | 5.59e-06 | pass |

The B6 values are smaller than the start-state spread of the URANS level that was measured on one case (section 1, "The URANS level and its start state").

## 3. The owner's sections: POC front foil and MiniPOC front foil

No measured hinge data exist for these sections: this is a comparison, with no band. Slopes per degree; (a) the table read at the RANS `cl`, (b) a new tripped XFOIL run.

The POC section is that of the front-foil craft `tests/data/crafts/poc_front_b/poc_front_b.py` (file B; it was `vessels/poc/poc.py` until 2026-12-21, when that file became the full POC on file C).

- Table of `POC_fwd_cfdv7_260507` (hinge 0.6486, key `b138a94c547b9ebe`): kept, store `~/claude-scratch/stores/xfoil/poc`; Reynolds axis 1.049e+06 to 1.678e+07; flap axis -10 to 15 deg.
- Table of `YAN_Minipoc_v6` (hinge 0.5948, key `673e1f77d5078e4a`): kept, store `~/claude-scratch/stores/xfoil/minipoc`; Reynolds axis 3.117e+05 to 1.049e+06; flap axis -7 to 15 deg.

| Section, Re | Incidence slope: RANS, (a), (b) | Flap slope: RANS, (a), (b) | `ch_f(0, 0)`: RANS, (a), (b) | `cl` slopes RANS: incidence, flap | Causes of (a) |
|---|---|---|---|---|---|
| POC_fwd_cfdv7_260507 0.6486 1e+06 | -0.006698, -0.007212, -0.007323 | -0.01043, -0.01116, -0.01197 | -0.1788, -0.1908, -0.1914 | 0.1078, 0.0729 | outside |
| POC_fwd_cfdv7_260507 0.6486 3e+06 | -0.007014, -0.007796, -0.007997 | -0.01116, -0.01313, -0.01352 | -0.1941, -0.2057, -0.207 | 0.1109, 0.07665 | none |
| YAN_Minipoc_v6 0.5948 6e+05 | -0.009965, -0.01126, -0.01128 | -0.0134, -0.01538, -0.0156 | -0.2277, -0.2503, -0.2517 | 0.1134, 0.0833 | none |

## 4. Grid study of one POC case: Re 1e6, incidence 2 deg, flap 0

| f | Cells | Class | `cl` | `ch_f` |
|---|---|---|---|---|
| 1.414 | 32287 | settled by URANS | 0.616185 | -0.192335 |
| 1 | 64070 | settled by URANS | 0.611112 | -0.190454 |
| 0.7071 | 127675 | settled by URANS | 0.602521 | -0.188975 |

Spread of `ch_f` over the three grids: 1.76 % of the medium value. Observed order of `ch_f`: 0.696; Richardson value: -0.183553. No band.

## 5. The trailing-edge effect: the steady cycle mean against the URANS mean

For each case settled by URANS (and each case not settled): the steady run stopped in a limit cycle or at its iteration limit. The steady cycle mean and its half amplitude, the URANS time mean of the last window, the change (URANS - steady) / abs(steady), the peak to peak of `ch_f` and `cl` in the last window, and the period of `cl`.

| Case | Class | `ch_f` steady mean +- half amplitude | `ch_f` URANS | Change | `cl` steady mean +- half amplitude | `cl` URANS | URANS ptp `ch_f`, `cl` | Period c/U | t end c/U |
|---|---|---|---|---|---|---|---|---|---|
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1.41, R 30 c | settled by URANS | -0.008982 +- 0.00071 | -0.0094319 | -5.01 % | 0.21773 +- 0.00025 | 0.21816 | 0.0022, 0.0012 | 0.0251 | 0.26 |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.0092274 +- 0.00043 | -0.0093805 | -1.66 % | 0.21767 +- 0.00015 | 0.21788 | 0.0024, 0.0013 | 0.025 | 0.3 |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 60 c | settled by URANS | -0.0092923 +- 0.00042 | -0.0093968 | -1.13 % | 0.21912 +- 0.00015 | 0.21924 | 0.0022, 0.0012 | 0.0251 | 0.31 |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 60 c | settled by URANS | -0.023095 +- 0.0004 | -0.023189 | -0.40 % | 0.11357 +- 0.00014 | 0.11367 | 0.0019, 0.001 | 0.0248 | 0.23 |
| naca0009, hinge 0.85, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.0067899 +- 0.00056 | 0.0070072 | +3.20 % | -0.21761 +- 0.00016 | -0.21784 | 0.003, 0.0014 | 0.0252 | 0.28 |
| naca0009, hinge 0.85, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -7.5877e-06 +- 0.00065 | 0.00011081 | +1560.45 % | 9.9844e-06 +- 0.00019 | -5.4405e-05 | 0.005, 0.0023 | 0.0261 | 0.22 |
| naca0009, hinge 0.85, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.0068366 +- 0.00052 | -0.0069859 | -2.18 % | 0.21767 +- 0.00015 | 0.21786 | 0.0027, 0.0012 | 0.025 | 0.28 |
| naca0009, hinge 0.85, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.021477 +- 0.00051 | 0.021708 | +1.08 % | -0.095945 +- 0.00015 | -0.096124 | 0.0026, 0.0012 | 0.0249 | 0.26 |
| naca0009, hinge 0.85, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.02152 +- 0.00047 | -0.021619 | -0.46 % | 0.095999 +- 0.00014 | 0.096107 | 0.002, 0.00093 | 0.0245 | 0.23 |
| naca0009, hinge 0.8, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.0091843 +- 0.00046 | 0.0093724 | +2.05 % | -0.21761 +- 0.00017 | -0.21783 | 0.0025, 0.0013 | 0.0252 | 0.28 |
| naca0009, hinge 0.8, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -6.8464e-06 +- 0.00053 | -3.8159e-05 | -457.36 % | 9.6326e-06 +- 0.00019 | 1.3353e-05 | 0.0042, 0.0022 | 0.0261 | 0.23 |
| naca0009, hinge 0.8, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.023021 +- 0.00042 | 0.023165 | +0.62 % | -0.11276 +- 0.00015 | -0.1129 | 0.0022, 0.0012 | 0.0251 | 0.21 |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.023062 +- 0.0004 | -0.02317 | -0.47 % | 0.11281 +- 0.00014 | 0.11294 | 0.0021, 0.0011 | 0.0249 | 0.22 |
| naca0009, hinge 0.7, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.013816 +- 0.00034 | 0.01399 | +1.26 % | -0.21761 +- 0.00016 | -0.21785 | 0.0021, 0.0014 | 0.0253 | 0.28 |
| naca0009, hinge 0.7, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -6.2703e-06 +- 0.00039 | 9.0378e-06 | +244.14 % | 9.8541e-06 +- 0.00019 | -1.1606e-05 | 0.0033, 0.0022 | 0.026 | 0.23 |
| naca0009, hinge 0.7, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.013855 +- 0.00032 | -0.013981 | -0.91 % | 0.21767 +- 0.00015 | 0.21787 | 0.0019, 0.0012 | 0.0251 | 0.28 |
| naca0009, hinge 0.7, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.025669 +- 0.00033 | 0.025804 | +0.52 % | -0.13962 +- 0.00016 | -0.13979 | 0.0017, 0.0011 | 0.0249 | 0.22 |
| naca0009, hinge 0.7, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.025705 +- 0.00031 | -0.0258 | -0.37 % | 0.13967 +- 0.00015 | 0.1398 | 0.0017, 0.0011 | 0.0248 | 0.25 |
| naca0009, hinge 0.6, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.018335 +- 0.00028 | 0.018478 | +0.78 % | -0.21761 +- 0.00016 | -0.21784 | 0.0018, 0.0014 | 0.0253 | 0.21 |
| naca0009, hinge 0.6, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -5.7886e-06 +- 0.00032 | -2.1295e-05 | -267.88 % | 9.8899e-06 +- 0.00019 | 1.2576e-05 | 0.0029, 0.0022 | 0.0261 | 0.26 |
| naca0009, hinge 0.6, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.01837 +- 0.00026 | -0.018479 | -0.59 % | 0.21767 +- 0.00015 | 0.21786 | 0.0016, 0.0012 | 0.025 | 0.28 |
| naca0009, hinge 0.6, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.028095 +- 0.00027 | 0.028232 | +0.49 % | -0.16063 +- 0.00016 | -0.16082 | 0.0018, 0.0014 | 0.0253 | 0.21 |
| naca0009, hinge 0.6, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.028128 +- 0.00026 | -0.028238 | -0.39 % | 0.16068 +- 0.00015 | 0.16084 | 0.0016, 0.0012 | 0.0249 | 0.25 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1, R 30 c | settled by URANS | -0.19084 +- 0.0026 | -0.19045 | +0.20 % | 0.61263 +- 0.0034 | 0.61111 | 4.9e-05, 7.5e-05 | 0.0102 | 0.23 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 1e+06, f 1, R 30 c | settled by URANS | -0.20081 +- 1.8e-05 | -0.20083 | -0.01 % | 0.54197 +- 1e-05 | 0.54224 | 5.1e-06, 3.7e-06 | - | 0.23 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence -2, flap 0, Re 3e+06, f 1, R 30 c | settled by URANS | -0.17846 +- 5.7e-05 | -0.17848 | -0.01 % | 0.20819 +- 3.1e-05 | 0.20829 | 2.4e-06, 6.3e-06 | - | 0.23 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 0, Re 3e+06, f 1, R 30 c | settled by URANS | -0.19405 +- 7.3e-05 | -0.1941 | -0.03 % | 0.43293 +- 4e-05 | 0.43316 | 1.5e-06, 4.9e-06 | - | 0.23 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 3e+06, f 1, R 30 c | settled by URANS | -0.20644 +- 9.3e-05 | -0.20653 | -0.04 % | 0.65139 +- 6.2e-05 | 0.65177 | 5.4e-06, 1.4e-05 | 0.0031 | 0.24 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap -2, Re 3e+06, f 1, R 30 c | settled by URANS | -0.17329 +- 5.6e-05 | -0.17332 | -0.02 % | 0.27742 +- 3.1e-05 | 0.27756 | 3.8e-06, 1.1e-05 | 0.00398 | 0.23 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 3e+06, f 1, R 30 c | settled by URANS | -0.21787 +- 0.0001 | -0.21795 | -0.04 % | 0.58384 +- 5.7e-05 | 0.58417 | 4.6e-06, 2e-06 | 0.00589 | 0.24 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 0, Re 6e+05, f 1, R 30 c | settled by URANS | -0.22762 +- 5.6e-05 | -0.22769 | -0.03 % | 0.39932 +- 3.4e-05 | 0.39954 | 7.7e-06, 1e-05 | 0.031 | 0.23 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 2, flap 0, Re 6e+05, f 1, R 30 c | settled by URANS | -0.24535 +- 0.00015 | -0.24544 | -0.04 % | 0.62261 +- 0.00013 | 0.62295 | 1.8e-05, 1.4e-05 | 0.0167 | 0.23 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap -2, Re 6e+05, f 1, R 30 c | settled by URANS | -0.20177 +- 5e-05 | -0.20182 | -0.03 % | 0.23064 +- 3.5e-05 | 0.23078 | 1e-05, 1.4e-05 | 0.0272 | 0.23 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 2, Re 6e+05, f 1, R 30 c | settled by URANS | -0.25535 +- 7.5e-05 | -0.25543 | -0.03 % | 0.56367 +- 4.6e-05 | 0.56398 | 9e-06, 6.7e-06 | 0.0404 | 0.23 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1.41, R 30 c | settled by URANS | -0.19227 +- 0.00023 | -0.19233 | -0.03 % | 0.61589 +- 0.00028 | 0.61618 | 5e-06, 8.9e-06 | - | 0.28 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 0.707, R 30 c | settled by URANS | -0.18991 +- 0.007 | -0.18898 | +0.49 % | 0.61031 +- 0.01 | 0.60252 | 4.1e-06, 1.9e-05 | 0.0015 | 0.89 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 5, Re 1e+06, f 1, R 30 c | settled by URANS | -0.24231 +- 0.012 | -0.23277 | +3.94 % | 0.76475 +- 0.008 | 0.76132 | 0.00016, 0.00074 | - | 0.79 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 10, Re 1e+06, f 1, R 30 c | settled by URANS | -0.29488 +- 0.058 | -0.27211 | +7.72 % | 1.0113 +- 0.11 | 0.96612 | 0.00055, 0.00034 | 0.0034 | 1.19 |

## 6. POC at flap 5 deg and 10 deg, incidence 0, Re 1e6

| Flap | Class | Steady stop | `cl` | `ch_f` | Reversed wall shear from x | Near separation from x | (a) | (b) | Flags |
|---|---|---|---|---|---|---|---|---|---|
| 5 | settled by URANS | limit cycle | 0.76132 | -0.23277 | 0.9421 | 0.8863 | -0.23644 (outside (reynolds)) | -0.23406 | checkMesh: high aspect ratio 1056 (10 cells); reversed wall shear on the flap from x = 0.9421; near separation (cf < 0.0005) on the flap from x = 0.8863 |
| 10 | settled by URANS | limit cycle | 0.96612 | -0.27211 | 0.6669 | 0.6491 | -0.2863 (outside (reynolds)) | -0.28394 | reversed wall shear on the flap from x = 0.6669; near separation (cf < 0.0005) on the flap from x = 0.6491 |

## 7. All check points

`ch_f`: the value of the case ("-" when it has none). Steady: the cycle mean +- the half amplitude of the steady run. Error: the second hinge moment `ch_own` against the `forces` value `ch_forces`, their absolute difference and the relative error (band B5).

| Case | Class | `cl` | `ch_f` | Steady `ch_f` | (a) `ch_f` (causes) | (b) `ch_f` | Error | Flags |
|---|---|---|---|---|---|---|---|---|
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1.41, R 30 c | settled by URANS | 0.21816 | -0.0094319 | -0.008982 +- 0.00071 | (no table) | -0.010425 | own -0.000402572, forces -0.000402845, abs 2.7e-07, rel 0.07 % | checkMesh: high aspect ratio 1732 (212 cells); y+ max 2.19 away from the trailing-edge corner (limit 2) |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.21788 | -0.0093805 | -0.0092274 +- 0.00043 | (no table) | -0.010425 | own -0.000334339, forces -0.000334558, abs 2.2e-07, rel 0.07 % | checkMesh: high aspect ratio 1868 (442 cells) |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 0.707, R 30 c | converged | 0.21736 | -0.0091993 | -0.0091993 +- 1.5e-06 | (no table) | -0.010425 | own -0.000367884, forces -0.00036797, abs 8.6e-08, rel 0.02 % | checkMesh: high aspect ratio 1857 (880 cells) |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 0.5, R 30 c | converged | 0.21707 | -0.009149 | -0.009149 +- 1.5e-06 | (no table) | -0.010425 | own -0.000365919, forces -0.000365961, abs 4.2e-08, rel 0.01 % | checkMesh: high aspect ratio 1889 (1782 cells) |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 60 c | settled by URANS | 0.21924 | -0.0093968 | -0.0092923 +- 0.00042 | (no table) | -0.010425 | own -0.000337567, forces -0.00033777, abs 2e-07, rel 0.06 % | checkMesh: high aspect ratio 2796 (628 cells) |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 60 c | settled by URANS | 0.11367 | -0.023189 | -0.023095 +- 0.0004 | (no table) | -0.02475 | own -0.000942033, forces -0.00094245, abs 4.2e-07, rel 0.04 % | checkMesh: high aspect ratio 3148 (627 cells) |
| naca0009, hinge 0.85, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.21784 | 0.0070072 | 0.0067899 +- 0.00056 | (no table) | 0.0080889 | own 0.000126569, forces 0.000126722, abs 1.5e-07, rel 0.12 % | checkMesh: high aspect ratio 1872 (446 cells); second hinge moment 0.000126569 differs from forces 0.000126722 by 0.121 % (limit 0.1 %) |
| naca0009, hinge 0.85, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -5.4405e-05 | 0.00011081 | -7.5877e-06 +- 0.00065 | (no table) | -0 | own -4.58686e-05, forces -4.58016e-05, abs 6.7e-08, rel 0.15 % | checkMesh: high aspect ratio 1872 (446 cells); second hinge moment -4.58686e-05 differs from forces -4.58016e-05 by 0.146 % (limit 0.1 %) |
| naca0009, hinge 0.85, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.21786 | -0.0069859 | -0.0068366 +- 0.00052 | (no table) | -0.0080889 | own -0.00013102, forces -0.00013116, abs 1.4e-07, rel 0.11 % | checkMesh: high aspect ratio 1872 (446 cells); second hinge moment -0.00013102 differs from forces -0.00013116 by 0.106 % (limit 0.1 %) |
| naca0009, hinge 0.85, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.096124 | 0.021708 | 0.021477 +- 0.00051 | (no table) | 0.022711 | own 0.000517208, forces 0.000517532, abs 3.2e-07, rel 0.06 % | checkMesh: high aspect ratio 2302 (436 cells) |
| naca0009, hinge 0.85, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.096107 | -0.021619 | -0.02152 +- 0.00047 | (no table) | -0.022711 | own -0.000495155, forces -0.00049551, abs 3.6e-07, rel 0.07 % | checkMesh: high aspect ratio 2302 (436 cells) |
| naca0009, hinge 0.8, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.21783 | 0.0093724 | 0.0091843 +- 0.00046 | (no table) | 0.010425 | own 0.000332656, forces 0.000332876, abs 2.2e-07, rel 0.07 % | checkMesh: high aspect ratio 1868 (442 cells) |
| naca0009, hinge 0.8, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 1.3353e-05 | -3.8159e-05 | -6.8464e-06 +- 0.00053 | (no table) | -0 | own 1.36201e-06, forces 1.32856e-06, abs 3.3e-08, rel 2.52 % | checkMesh: high aspect ratio 1868 (442 cells); second hinge moment 1.36201e-06 differs from forces 1.32856e-06 by 2.52 % (limit 0.1 %) |
| naca0009, hinge 0.8, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.1129 | 0.023165 | 0.023021 +- 0.00042 | (no table) | 0.024725 | own 0.00088615, forces 0.000886603, abs 4.5e-07, rel 0.05 % | checkMesh: high aspect ratio 2295 (435 cells) |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.11294 | -0.02317 | -0.023062 +- 0.0004 | (no table) | -0.02475 | own -0.000952918, forces -0.0009533, abs 3.8e-07, rel 0.04 % | checkMesh: high aspect ratio 2295 (435 cells) |
| naca0009, hinge 0.7, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.21785 | 0.01399 | 0.013816 +- 0.00034 | (no table) | 0.015489 | own 0.00117183, forces 0.00117219, abs 3.5e-07, rel 0.03 % | checkMesh: high aspect ratio 1868 (442 cells) |
| naca0009, hinge 0.7, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -1.1606e-05 | 9.0378e-06 | -6.2703e-06 +- 0.00039 | (no table) | -0 | own -6.26824e-05, forces -6.26725e-05, abs 9.9e-09, rel 0.02 % | checkMesh: high aspect ratio 1868 (442 cells) |
| naca0009, hinge 0.7, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.21787 | -0.013981 | -0.013855 +- 0.00032 | (no table) | -0.015489 | own -0.00118884, forces -0.00118915, abs 3.2e-07, rel 0.03 % | checkMesh: high aspect ratio 1868 (442 cells) |
| naca0009, hinge 0.7, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.13979 | 0.025804 | 0.025669 +- 0.00033 | (no table) | 0.0275 | own 0.00228699, forces 0.00228755, abs 5.6e-07, rel 0.02 % | checkMesh: high aspect ratio 2295 (436 cells) |
| naca0009, hinge 0.7, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.1398 | -0.0258 | -0.025705 +- 0.00031 | (no table) | -0.0275 | own -0.00230836, forces -0.00230894, abs 5.8e-07, rel 0.03 % | checkMesh: high aspect ratio 2295 (436 cells) |
| naca0009, hinge 0.6, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.21784 | 0.018478 | 0.018335 +- 0.00028 | (no table) | 0.020137 | own 0.0031035, forces 0.00310377, abs 2.7e-07, rel 0.01 % | checkMesh: high aspect ratio 1868 (442 cells) |
| naca0009, hinge 0.6, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 1.2576e-05 | -2.1295e-05 | -5.7886e-06 +- 0.00032 | (no table) | -0 | own 2.56051e-05, forces 2.55206e-05, abs 8.4e-08, rel 0.33 % | checkMesh: high aspect ratio 1868 (442 cells); second hinge moment 2.56051e-05 differs from forces 2.55206e-05 by 0.331 % (limit 0.1 %) |
| naca0009, hinge 0.6, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.21786 | -0.018479 | -0.01837 +- 0.00026 | (no table) | -0.020137 | own -0.00284426, forces -0.00284471, abs 4.5e-07, rel 0.02 % | checkMesh: high aspect ratio 1868 (442 cells) |
| naca0009, hinge 0.6, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | settled by URANS | -0.16082 | 0.028232 | 0.028095 +- 0.00027 | (no table) | 0.030437 | own 0.0044202, forces 0.00442094, abs 7.4e-07, rel 0.02 % | checkMesh: high aspect ratio 2294 (436 cells) |
| naca0009, hinge 0.6, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | settled by URANS | 0.16084 | -0.028238 | -0.028128 +- 0.00026 | (no table) | -0.030444 | own -0.00441466, forces -0.0044154, abs 7.4e-07, rel 0.02 % | checkMesh: high aspect ratio 2294 (436 cells) |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence -2, flap 0, Re 1e+06, f 1, R 30 c | converged | 0.17995 | -0.16366 | -0.16366 +- 2.5e-06 | -0.17471 (outside (reynolds)) | -0.17492 | own -0.0202058, forces -0.0202094, abs 3.5e-06, rel 0.02 % | checkMesh: high aspect ratio 1319 (66 cells); near separation (cf < 0.0005) on the flap from x = 0.9883 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 0, Re 1e+06, f 1, R 30 c | converged | 0.39955 | -0.17882 | -0.17882 +- 2.2e-06 | -0.19083 (outside (reynolds)) | -0.19136 | own -0.022077, forces -0.0220809, abs 3.9e-06, rel 0.02 % | checkMesh: high aspect ratio 1319 (66 cells); near separation (cf < 0.0005) on the flap from x = 0.9685 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1, R 30 c | settled by URANS | 0.61111 | -0.19045 | -0.19084 +- 0.0026 | -0.20355 (outside (reynolds)) | -0.20421 | own -0.0235145, forces -0.0235187, abs 4.2e-06, rel 0.02 % | checkMesh: high aspect ratio 1319 (66 cells); near separation (cf < 0.0005) on the flap from x = 0.9419 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap -2, Re 1e+06, f 1, R 30 c | converged | 0.25064 | -0.15911 | -0.15911 +- 2.3e-06 | -0.16636 (outside (reynolds)) | -0.16717 | own -0.0196436, forces -0.0196471, abs 3.5e-06, rel 0.02 % | checkMesh: high aspect ratio 1416 (75 cells); near separation (cf < 0.0005) on the flap from x = 0.9945 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 1e+06, f 1, R 30 c | settled by URANS | 0.54224 | -0.20083 | -0.20081 +- 1.8e-05 | -0.21099 (outside (reynolds)) | -0.21504 | own -0.0247947, forces -0.0247991, abs 4.4e-06, rel 0.02 % | checkMesh: high aspect ratio 1222 (46 cells); near separation (cf < 0.0005) on the flap from x = 0.9397 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence -2, flap 0, Re 3e+06, f 1, R 30 c | settled by URANS | 0.20829 | -0.17848 | -0.17846 +- 5.7e-05 | -0.18879 | -0.18955 | own -0.0220344, forces -0.0220385, abs 4.1e-06, rel 0.02 % | checkMesh: high aspect ratio 1293 (64 cells) |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 0, Re 3e+06, f 1, R 30 c | settled by URANS | 0.43316 | -0.1941 | -0.19405 +- 7.3e-05 | -0.20572 | -0.20697 | own -0.0239636, forces -0.0239681, abs 4.4e-06, rel 0.02 % | checkMesh: high aspect ratio 1293 (64 cells); near separation (cf < 0.0005) on the flap from x = 0.9945 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 3e+06, f 1, R 30 c | settled by URANS | 0.65177 | -0.20653 | -0.20644 +- 9.3e-05 | -0.21998 | -0.22154 | own -0.0254979, forces -0.0255026, abs 4.7e-06, rel 0.02 % | checkMesh: high aspect ratio 1293 (64 cells); near separation (cf < 0.0005) on the flap from x = 0.9745 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap -2, Re 3e+06, f 1, R 30 c | settled by URANS | 0.27756 | -0.17332 | -0.17329 +- 5.6e-05 | -0.17977 | -0.18074 | own -0.0213981, forces -0.0214022, abs 4e-06, rel 0.02 % | checkMesh: high aspect ratio 1392 (73 cells) |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 3e+06, f 1, R 30 c | settled by URANS | 0.58417 | -0.21795 | -0.21787 +- 0.0001 | -0.23228 | -0.23483 | own -0.0269072, forces -0.0269121, abs 4.9e-06, rel 0.02 % | checkMesh: high aspect ratio 1195 (41 cells); near separation (cf < 0.0005) on the flap from x = 0.9758 |
| YAN_Minipoc_v6, hinge 0.5948, incidence -2, flap 0, Re 6e+05, f 1, R 30 c | converged | 0.16921 | -0.20558 | -0.20558 +- 4.8e-06 | -0.22568 | -0.22695 | own -0.0337464, forces -0.0337534, abs 7e-06, rel 0.02 % | near separation (cf < 0.0005) on the flap from x = 0.7558 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 0, Re 6e+05, f 1, R 30 c | settled by URANS | 0.39954 | -0.22769 | -0.22762 +- 5.6e-05 | -0.25025 | -0.25166 | own -0.0373761, forces -0.0373837, abs 7.6e-06, rel 0.02 % | reversed wall shear on the flap from x = 0.9965; near separation (cf < 0.0005) on the flap from x = 0.9865 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 2, flap 0, Re 6e+05, f 1, R 30 c | settled by URANS | 0.62295 | -0.24544 | -0.24535 +- 0.00015 | -0.27073 | -0.27209 | own -0.0402901, forces -0.0402981, abs 8e-06, rel 0.02 % | reversed wall shear on the flap from x = 0.9937; near separation (cf < 0.0005) on the flap from x = 0.9825 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap -2, Re 6e+05, f 1, R 30 c | settled by URANS | 0.23078 | -0.20182 | -0.20177 +- 5e-05 | -0.21817 | -0.22167 | own -0.0331311, forces -0.0331377, abs 6.6e-06, rel 0.02 % | near separation (cf < 0.0005) on the flap from x = 0.7585 |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 2, Re 6e+05, f 1, R 30 c | settled by URANS | 0.56398 | -0.25543 | -0.25535 +- 7.5e-05 | -0.27969 | -0.28409 | own -0.04193, forces -0.0419385, abs 8.5e-06, rel 0.02 % | reversed wall shear on the flap from x = 0.9939; near separation (cf < 0.0005) on the flap from x = 0.9816 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1.41, R 30 c | settled by URANS | 0.61618 | -0.19233 | -0.19227 +- 0.00023 | -0.20383 (outside (reynolds)) | -0.20421 | own -0.0237412, forces -0.0237496, abs 8.4e-06, rel 0.04 % | checkMesh: high aspect ratio 1279 (31 cells); near separation (cf < 0.0005) on the flap from x = 0.9456 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 0.707, R 30 c | settled by URANS | 0.60252 | -0.18898 | -0.18991 +- 0.007 | -0.20309 (outside (reynolds)) | -0.20421 | own -0.0233331, forces -0.0233352, abs 2.1e-06, rel 0.01 % | checkMesh: high aspect ratio 1313 (129 cells); near separation (cf < 0.0005) on the flap from x = 0.9443 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 5, Re 1e+06, f 1, R 30 c | settled by URANS | 0.76132 | -0.23277 | -0.24231 +- 0.012 | -0.23644 (outside (reynolds)) | -0.23406 | own -0.0287291, forces -0.0287338, abs 4.7e-06, rel 0.02 % | checkMesh: high aspect ratio 1056 (10 cells); reversed wall shear on the flap from x = 0.9421; near separation (cf < 0.0005) on the flap from x = 0.8863 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 10, Re 1e+06, f 1, R 30 c | settled by URANS | 0.96612 | -0.27211 | -0.29488 +- 0.058 | -0.2863 (outside (reynolds)) | -0.28394 | own -0.0335702, forces -0.0335728, abs 2.6e-06, rel 0.01 % | reversed wall shear on the flap from x = 0.6669; near separation (cf < 0.0005) on the flap from x = 0.6491 |

## 8. Cost

Measured wall time of each case (one core for each case, up to 12 cases at the same time), the cells, the steady iterations and the URANS steps.

| Case | Cells | Steady iterations | URANS steps (t end, c/U) | Wall time |
|---|---|---|---|---|
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1.41, R 30 c | 33434 | 4000 | 1300 (0.26) | 26.6 min |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1500 (0.3) | 86.5 min |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 0.707, R 30 c | 133860 | 2300 | - | 85.7 min |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 0.5, R 30 c | 267712 | 3200 | - | 304.3 min |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 60 c | 72072 | 4000 | 1550 (0.31) | 101.8 min |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 60 c | 72159 | 4000 | 1150 (0.23) | 89.4 min |
| naca0009, hinge 0.85, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1400 (0.28) | 85.3 min |
| naca0009, hinge 0.85, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1100 (0.22) | 82.6 min |
| naca0009, hinge 0.85, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1400 (0.28) | 85.6 min |
| naca0009, hinge 0.85, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1300 (0.26) | 83.6 min |
| naca0009, hinge 0.85, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1150 (0.23) | 79.9 min |
| naca0009, hinge 0.8, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1400 (0.28) | 84.5 min |
| naca0009, hinge 0.8, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1150 (0.23) | 76.1 min |
| naca0009, hinge 0.8, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | 67010 | 4000 | 1050 (0.21) | 75.1 min |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | 67010 | 4000 | 1100 (0.22) | 76.0 min |
| naca0009, hinge 0.7, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1400 (0.28) | 85.3 min |
| naca0009, hinge 0.7, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1150 (0.23) | 82.6 min |
| naca0009, hinge 0.7, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1400 (0.28) | 84.5 min |
| naca0009, hinge 0.7, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | 67010 | 4000 | 1100 (0.22) | 77.8 min |
| naca0009, hinge 0.7, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | 67010 | 4000 | 1250 (0.25) | 81.0 min |
| naca0009, hinge 0.6, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1050 (0.21) | 74.2 min |
| naca0009, hinge 0.6, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1300 (0.26) | 86.8 min |
| naca0009, hinge 0.6, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | 66928 | 4000 | 1400 (0.28) | 80.4 min |
| naca0009, hinge 0.6, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | 67010 | 4000 | 1050 (0.21) | 71.0 min |
| naca0009, hinge 0.6, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | 67010 | 4000 | 1250 (0.25) | 88.3 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence -2, flap 0, Re 1e+06, f 1, R 30 c | 64070 | 2000 | - | 21.6 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 0, Re 1e+06, f 1, R 30 c | 64070 | 2900 | - | 42.0 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1, R 30 c | 64070 | 4000 | 1150 (0.23) | 91.7 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap -2, Re 1e+06, f 1, R 30 c | 64150 | 2700 | - | 43.2 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 1e+06, f 1, R 30 c | 64150 | 4500 | 1150 (0.23) | 90.9 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence -2, flap 0, Re 3e+06, f 1, R 30 c | 70409 | 4000 | 1150 (0.23) | 89.5 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 0, Re 3e+06, f 1, R 30 c | 70409 | 4000 | 1150 (0.23) | 92.7 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 3e+06, f 1, R 30 c | 70409 | 5400 | 1200 (0.24) | 112.3 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap -2, Re 3e+06, f 1, R 30 c | 70496 | 4000 | 1150 (0.23) | 91.9 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 3e+06, f 1, R 30 c | 70496 | 4000 | 1200 (0.24) | 93.4 min |
| YAN_Minipoc_v6, hinge 0.5948, incidence -2, flap 0, Re 6e+05, f 1, R 30 c | 59478 | 3600 | - | 46.8 min |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 0, Re 6e+05, f 1, R 30 c | 59478 | 4000 | 1150 (0.23) | 71.9 min |
| YAN_Minipoc_v6, hinge 0.5948, incidence 2, flap 0, Re 6e+05, f 1, R 30 c | 59478 | 4500 | 1150 (0.23) | 74.9 min |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap -2, Re 6e+05, f 1, R 30 c | 59555 | 4000 | 1150 (0.23) | 59.8 min |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 2, Re 6e+05, f 1, R 30 c | 59555 | 4000 | 1150 (0.23) | 50.7 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1.41, R 30 c | 32287 | 4000 | 1400 (0.28) | 24.7 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 0.707, R 30 c | 127675 | 4000 | 4450 (0.89) | 197.3 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 5, Re 1e+06, f 1, R 30 c | 64310 | 4000 | 3950 (0.79) | 101.1 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 10, Re 1e+06, f 1, R 30 c | 64550 | 4000 | 5950 (1.19) | 141.8 min |

Sum of the wall times of the kept cases: 62.89 h (core hours).

## Make it again

```
pixi run -e cfd python scripts/rans_section_cases.py --work FOLDER   # the missing cases
pixi run -e cfd python scripts/rans_section_record.py               # this record
pixi run pytest -q tests/validation/test_rans_section.py            # the bands
```
