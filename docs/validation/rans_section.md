# The RANS check points of the flap hinge moment: the record

This record is made by `scripts/rans_section_record.py` from the kept results in `tests/validation/data/rans_section/`. Do not edit it by hand. The design is `docs/superpowers/specs/2026-12-06-section-cfd-check-points-design.md` (section 6); the bands B1 to B6 are those of the plan, approved by Denis on 2026-12-07. A band is hard: a miss is reported here and to the owner. It is never tuned.

**State: 2 of 44 cases have a kept result.** Maker version 1, OpenFOAM-v2412 (2412), build v2412.
The cases with no kept result show "not run". A band that needs them is not evaluated ("not run"). Run `scripts/rans_section_cases.py` for the missing cases.

Read this first:

- The values are 2-D RANS (`simpleFoam`, k-omega SST, fully turbulent). A case that does not converge goes on with URANS (`pimpleFoam`); its value is the time mean of the last window of 0.1 c/U (spec 5.4). The steady cycle mean and its half amplitude are always beside it.
- RANS includes the wall shear in `ch`. XFOIL `FMOM` uses the pressure only.
- `ch` is positive toward a positive flap angle (trailing edge down), by `1/2 rho U^2 c^2`; `ch_f = ch / (1 - hinge)^2`. The slopes are per degree.
- `cd` is not verified in this slice (every case has the flag "cd not verified"; the tables below do not repeat it).
- XFOIL (a): the kept table read at the RANS `cl` (the value of the simulator), with its causes. XFOIL (b): a new tripped XFOIL run at the incidence, flap angle and Reynolds number of the case, on the coordinates of the CFD case. Causes: "outside" (Reynolds number or flap angle outside the table axis: the end value is read), "lift" (the `cl` is outside a cell: the end value of the cell), "borrowed" (a cell with no branch of its own), "hole" (the reading joins two incidence points across points with no hinge value; for (b): XFOIL did not converge), "no table" (no store keeps the table).

## The bands

| Band | Check | Limit | Status | Worst value |
|---|---|---|---|---|
| B1 | NACA 0009, flap slope of `ch_f` against Toll | 10 % | not run | - |
| B2 | NACA 0009, incidence slope of `ch_f` against Toll | 15 % | not run | - |
| B3 | NACA 0009 0.20, incidence 2: spread of `ch_f`, f = 1, 0.71, 0.5 | 1 % | not run | - |
| B4 | NACA 0009 0.20: radius 60 c against 30 c | 2 % | not run | - |
| B5 | every case: second hinge moment against `forces` | 0.1 % | not run | 0.07 % |
| B6 | NACA 0009 mirror pairs, `cl` and `ch_f` | 1e-5 absolute | not run | - |

Band B5 for each case. The band value is the relative error `abs(own - forces) / max(abs(forces), 1e-12)` (`run.py`). Where `ch` is near 0 (the NACA 0009 at incidence 0 and flap 0, by symmetry), the small denominator makes the relative error large; the absolute difference is beside it. The band is not changed.

| Case | `ch_own` | `ch_forces` | Absolute difference | Relative error | Status |
|---|---|---|---|---|---|
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 1.41 R 30 | -0.000397849 | -0.000398132 | 2.8e-07 | 0.07 % | pass |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 0.707 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 0.5 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence 2 flap 0 Re 1.43e+06 f 1 R 60 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence 0 flap 2 Re 1.43e+06 f 1 R 60 | - | - | - | - | not run |
| naca0009 hinge 0.85 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.85 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.85 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.85 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.85 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.8 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.7 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.7 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.7 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.7 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.7 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.6 incidence -2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.6 incidence 0 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.6 incidence 2 flap 0 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.6 incidence 0 flap -2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| naca0009 hinge 0.6 incidence 0 flap 2 Re 1.43e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence -2 flap 0 Re 1e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 0 Re 1e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 1e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap -2 Re 1e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 2 Re 1e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence -2 flap 0 Re 3e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 0 Re 3e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 3e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap -2 Re 3e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 2 Re 3e+06 f 1 R 30 | - | - | - | - | not run |
| YAN_Minipoc_v6 hinge 0.5948 incidence -2 flap 0 Re 6e+05 f 1 R 30 | - | - | - | - | not run |
| YAN_Minipoc_v6 hinge 0.5948 incidence 0 flap 0 Re 6e+05 f 1 R 30 | - | - | - | - | not run |
| YAN_Minipoc_v6 hinge 0.5948 incidence 2 flap 0 Re 6e+05 f 1 R 30 | - | - | - | - | not run |
| YAN_Minipoc_v6 hinge 0.5948 incidence 0 flap -2 Re 6e+05 f 1 R 30 | - | - | - | - | not run |
| YAN_Minipoc_v6 hinge 0.5948 incidence 0 flap 2 Re 6e+05 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 1e+06 f 1.41 R 30 | -0.023743 | -0.0237514 | 8.4e-06 | 0.04 % | pass |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 2 flap 0 Re 1e+06 f 0.707 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 5 Re 1e+06 f 1 R 30 | - | - | - | - | not run |
| POC_fwd_cfdv7_260507 hinge 0.6486 incidence 0 flap 10 Re 1e+06 f 1 R 30 | - | - | - | - | not run |

## 1. Verification: NACA 0009, hinge 0.80, incidence 2 deg, Re 1.43e6

| f | Cells | Class | `cl` | `ch_f` | `cd` |
|---|---|---|---|---|---|
| 1.414 | 33434 | settled by URANS | 0.218098 | -0.00933675 | 0.0094384 |
| 1 | - | not run | - | - | - |
| 0.7071 | - | not run | - | - | - |
| 0.5 | - | not run | - | - | - |

Observed order of `cl` (f = 1, 0.71, 0.5): -; Richardson value of `cl`: -. Not all three grids have a value.
Spread of `ch_f` over f = 1, 0.71, 0.5 (band B3): - of the medium value (not run).

Domain radius (band B4). The 60 c domain has two cases only: incidence +2 and flap +2. The section is symmetric, so `ch_f` is 0 at incidence 0 and flap 0, and a slope is `ch_f / 2` at the two radii. So the ratio of the slopes is the ratio of the `ch_f` values of the same case at 60 c and 30 c (a reading of the band, stated here).

| Case | `ch_f`, 30 c | `ch_f`, 60 c | Change | `cl`, 30 c | `cl`, 60 c |
|---|---|---|---|---|---|
| incidence 2, flap 0 | - | - | - | - | - |
| incidence 0, flap 2 | - | - | - | - | - |

## 2. Validation: NACA 0009 against Toll, with XFOIL beside it

Toll: `grumman1965`, tables 3.3.4.2-II (incidence) and 3.3.4.3-II (flap), the rows of the true contour (the values of `tests/solver/test_xfoil_hinge.py` and of check 2 of `docs/validation/flap_hinge.md`). Slopes of `ch_f` per degree, central differences over +-2 deg, Re 1.43e6. XFOIL: column (b), tripped. Bands: B1 (flap, 10 %), B2 (incidence, 15 %).

| Flap chord | Incidence slope: Toll, RANS, ratio, XFOIL, ratio | Flap slope: Toll, RANS, ratio, XFOIL, ratio | `ch_f(0, 0)` RANS |
|---|---|---|---|
| 0.15 | -0.00350, -, -, -0.004044, 1.156 | -0.0101, -, -, -0.01136, 1.124 | - |
| 0.20 | -0.00450, -, -, -0.005213, 1.158 | -0.0112, -, -, -0.01237, 1.104 | - |
| 0.30 | -0.00700, -, -, -0.007744, 1.106 | -0.0127, -, -, -0.01375, 1.083 | - |
| 0.40 | -0.00950, -, -, -0.01007, 1.060 | -0.0140, -, -, -0.01522, 1.087 | - |

Mirror pairs (band B6, `abs(v(+) + v(-))`, limit 1e-5):

| Pair | Value | Status |
|---|---|---|
| flap chord 0.15, incidence +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.15, incidence +-2: abs(ch_f(+) + ch_f(-)) | - | not run |
| flap chord 0.15, flap +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.15, flap +-2: abs(ch_f(+) + ch_f(-)) | - | not run |
| flap chord 0.20, incidence +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.20, incidence +-2: abs(ch_f(+) + ch_f(-)) | - | not run |
| flap chord 0.20, flap +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.20, flap +-2: abs(ch_f(+) + ch_f(-)) | - | not run |
| flap chord 0.30, incidence +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.30, incidence +-2: abs(ch_f(+) + ch_f(-)) | - | not run |
| flap chord 0.30, flap +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.30, flap +-2: abs(ch_f(+) + ch_f(-)) | - | not run |
| flap chord 0.40, incidence +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.40, incidence +-2: abs(ch_f(+) + ch_f(-)) | - | not run |
| flap chord 0.40, flap +-2: abs(cl(+) + cl(-)) | - | not run |
| flap chord 0.40, flap +-2: abs(ch_f(+) + ch_f(-)) | - | not run |

## 3. The owner's sections: POC front foil and MiniPOC front foil

No measured hinge data exist for these sections: this is a comparison, with no band. Slopes per degree; (a) the table read at the RANS `cl`, (b) a new tripped XFOIL run.

- Table of `POC_fwd_cfdv7_260507` (hinge 0.6486, key `b138a94c547b9ebe`): kept, store `/home/denis/claude-scratch/2026-12-07/poc-store`; Reynolds axis 1.049e+06 to 1.678e+07; flap axis -10 to 15 deg.
- Table of `YAN_Minipoc_v6` (hinge 0.5948, key `673e1f77d5078e4a`): kept, store `/home/denis/claude-scratch/2026-12-07/minipoc-store`; Reynolds axis 3.117e+05 to 1.049e+06; flap axis -7 to 15 deg.

| Section, Re | Incidence slope: RANS, (a), (b) | Flap slope: RANS, (a), (b) | `ch_f(0, 0)`: RANS, (a), (b) | `cl` slopes RANS: incidence, flap | Causes of (a) |
|---|---|---|---|---|---|
| POC_fwd_cfdv7_260507 0.6486 1e+06 | -, -, -0.007323 | -, -, -0.01197 | -, -, -0.1914 | -, - | no RANS cl |
| POC_fwd_cfdv7_260507 0.6486 3e+06 | -, -, -0.007997 | -, -, -0.01352 | -, -, -0.207 | -, - | no RANS cl |
| YAN_Minipoc_v6 0.5948 6e+05 | -, -, -0.01128 | -, -, -0.0156 | -, -, -0.2517 | -, - | no RANS cl |

## 4. Grid study of one POC case: Re 1e6, incidence 2 deg, flap 0

| f | Cells | Class | `cl` | `ch_f` |
|---|---|---|---|---|
| 1.414 | 32287 | settled by URANS | 0.616383 | -0.192351 |
| 1 | - | not run | - | - |
| 0.7071 | - | not run | - | - |

Spread of `ch_f` over the three grids: - of the medium value. Observed order of `ch_f`: -; Richardson value: -. Not all three grids have a value. No band.

## 5. The trailing-edge effect: the steady cycle mean against the URANS mean

For each case settled by URANS (and each case not settled): the steady run stopped in a limit cycle or at its iteration limit. The steady cycle mean and its half amplitude, the URANS time mean of the last window, the change (URANS - steady) / abs(steady), the peak to peak of `ch_f` and `cl` in the last window, and the period of `cl`.

| Case | Class | `ch_f` steady mean +- half amplitude | `ch_f` URANS | Change | `cl` steady mean +- half amplitude | `cl` URANS | URANS ptp `ch_f`, `cl` | Period c/U | t end c/U |
|---|---|---|---|---|---|---|---|---|---|
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1.41, R 30 c | settled by URANS | -0.0089819 +- 0.00071 | -0.0093368 | -3.95 % | 0.21773 +- 0.00025 | 0.2181 | 0.002, 0.001 | 0.025 | 0.274 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1.41, R 30 c | settled by URANS | -0.19227 +- 0.00022 | -0.19235 | -0.04 % | 0.61589 +- 0.00028 | 0.61638 | 9.1e-06, 5.6e-06 | 0.00632 | 0.2828 |

## 6. POC at flap 5 deg and 10 deg, incidence 0, Re 1e6

| Flap | Class | Steady stop | `cl` | `ch_f` | Reversed wall shear from x | Near separation from x | (a) | (b) | Flags |
|---|---|---|---|---|---|---|---|---|---|
| 5 | not run | - | - | - | - | - | (no RANS cl) | -0.23406 | - |
| 10 | not run | - | - | - | - | - | (no RANS cl) | -0.28394 | - |

## 7. All check points

`ch_f`: the value of the case ("-" when it has none). Steady: the cycle mean +- the half amplitude of the steady run. Error: the second hinge moment `ch_own` against the `forces` value `ch_forces`, their absolute difference and the relative error (band B5).

| Case | Class | `cl` | `ch_f` | Steady `ch_f` | (a) `ch_f` (causes) | (b) `ch_f` | Error | Flags |
|---|---|---|---|---|---|---|---|---|
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1.41, R 30 c | settled by URANS | 0.2181 | -0.0093368 | -0.0089819 +- 0.00071 | (no table) | -0.010425 | own -0.000397849, forces -0.000398132, abs 2.8e-07, rel 0.07 % | checkMesh: high aspect ratio 1732 (212 cells); y+ max 2.19 away from the trailing-edge corner (limit 2) |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.010425 | - | - |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 0.707, R 30 c | not run | - | - | - | (no table) | -0.010425 | - | - |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 0.5, R 30 c | not run | - | - | - | (no table) | -0.010425 | - | - |
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1, R 60 c | not run | - | - | - | (no table) | -0.010425 | - | - |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 60 c | not run | - | - | - | (no table) | -0.02475 | - | - |
| naca0009, hinge 0.85, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.0080889 | - | - |
| naca0009, hinge 0.85, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0 | - | - |
| naca0009, hinge 0.85, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.0080889 | - | - |
| naca0009, hinge 0.85, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.022711 | - | - |
| naca0009, hinge 0.85, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.022711 | - | - |
| naca0009, hinge 0.8, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.010425 | - | - |
| naca0009, hinge 0.8, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0 | - | - |
| naca0009, hinge 0.8, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.024725 | - | - |
| naca0009, hinge 0.8, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.02475 | - | - |
| naca0009, hinge 0.7, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.015489 | - | - |
| naca0009, hinge 0.7, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0 | - | - |
| naca0009, hinge 0.7, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.015489 | - | - |
| naca0009, hinge 0.7, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.0275 | - | - |
| naca0009, hinge 0.7, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.0275 | - | - |
| naca0009, hinge 0.6, incidence -2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.020137 | - | - |
| naca0009, hinge 0.6, incidence 0, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0 | - | - |
| naca0009, hinge 0.6, incidence 2, flap 0, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.020137 | - | - |
| naca0009, hinge 0.6, incidence 0, flap -2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | 0.030437 | - | - |
| naca0009, hinge 0.6, incidence 0, flap 2, Re 1.43e+06, f 1, R 30 c | not run | - | - | - | (no table) | -0.030444 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence -2, flap 0, Re 1e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.17492 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 0, Re 1e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.19136 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.20421 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap -2, Re 1e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.16717 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 1e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.21504 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence -2, flap 0, Re 3e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.18955 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 0, Re 3e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.20697 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 3e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.22154 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap -2, Re 3e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.18074 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 2, Re 3e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.23483 | - | - |
| YAN_Minipoc_v6, hinge 0.5948, incidence -2, flap 0, Re 6e+05, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.22695 | - | - |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 0, Re 6e+05, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.25166 | - | - |
| YAN_Minipoc_v6, hinge 0.5948, incidence 2, flap 0, Re 6e+05, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.27209 | - | - |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap -2, Re 6e+05, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.22167 | - | - |
| YAN_Minipoc_v6, hinge 0.5948, incidence 0, flap 2, Re 6e+05, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.28409 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1.41, R 30 c | settled by URANS | 0.61638 | -0.19235 | -0.19227 +- 0.00022 | -0.20384 (outside (reynolds)) | -0.20421 | own -0.023743, forces -0.0237514, abs 8.4e-06, rel 0.04 % | checkMesh: high aspect ratio 1279 (31 cells); near separation (cf < 0.0005) on the flap from x = 0.9456 |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 0.707, R 30 c | not run | - | - | - | (no RANS cl) | -0.20421 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 5, Re 1e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.23406 | - | - |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 0, flap 10, Re 1e+06, f 1, R 30 c | not run | - | - | - | (no RANS cl) | -0.28394 | - | - |

## 8. Cost

Measured wall time of each case (one core for each case, up to 12 cases at the same time), the cells, the steady iterations and the URANS steps.

| Case | Cells | Steady iterations | URANS steps (t end, c/U) | Wall time |
|---|---|---|---|---|
| naca0009, hinge 0.8, incidence 2, flap 0, Re 1.43e+06, f 1.41, R 30 c | 33434 | 4179 | 1370 (0.274) | 12.1 min |
| POC_fwd_cfdv7_260507, hinge 0.6486, incidence 2, flap 0, Re 1e+06, f 1.41, R 30 c | 32287 | 4039 | 1414 (0.2828) | 10.4 min |

Sum of the wall times of the kept cases: 0.37 h (core hours).

## Make it again

```
pixi run -e cfd python scripts/rans_section_cases.py --work FOLDER   # the missing cases
pixi run -e cfd python scripts/rans_section_record.py               # this record
pixi run pytest -q tests/validation/test_rans_section.py            # the bands
```
