# The sea: validation record (stage 6, plans B and C)

Made by `scripts/validate_sea.py` from `docs/validation/sea.json`. Do not edit: run
the script with `--page`. A band that fails stays as it is.

Commands:

```
nvidia-smi --query-gpu=memory.free --format=csv
systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
    pixi run python scripts/validate_sea.py
pixi run pytest tests/validation/test_sea_record.py -q
```

## P1: a long head sea against a heave

The case (spec 8; SOURCE of the equivalence `faltinsen2005` section 6.12): the 2-D
stand-in of `test_unsteady_bands.py` (aspect ratio 2000, chord 0.1 m, 8 x 1 rings),
`free_surface="none"`, `sea_surface="calm"`, 10 chords below calm water, in a
regular head sea 100 chords long. The orbital speed at the foil is 0.005 U. The lift
in the sea is compared with the lift of the same foil in a heave of the same encounter
frequency and the same normal velocity amplitude. Bands: 2 % in amplitude, 2 degrees
in phase. The values are those of the run of task 9 (commit 885df2f); P1 is not in
`sea.json`. The two engines agree to 1e-5 degrees and 1e-7 in the ratio.

Command: `pixi run pytest tests/validation/test_sea_bands.py -q -s -m validation_slow`

| k_e | steps | sea / heave amplitude | phase (deg) |
|---|---|---|---|
| 0.05 | 1508 | 0.999458 (-0.054 %) | -0.903 |
| 0.10 | 754 | 0.998965 (-0.103 %) | -0.907 |
| 0.20 | 377 | 0.997788 (-0.221 %) | -0.911 |
| 0.30 | 252 | 0.996449 (-0.355 %) | -0.900 |

Stated limit: the phase difference is -0.90 to -0.91 degrees at each k_e. It is equal
to `k_w c / 4` for this sea of 100 chords: the sea moves over the chord, a heave does
not. With the phase reference at the 3/4 chord the difference is at most 0.011
degrees (a probe on the same runs; measured, no source). The check keeps the
mid-chord reference of the design and no correction.

## P2: a shallow foil in a regular head sea (walree1999 Fig. 5.33)

SOURCE: `walree1999` section 5.3, Fig. 5.33 a, b, c: the points measured by Wilson
(1983), read from the figure images of the corpus
(`tests/validation/data/walree1999_fig533.json`, with the definitions and the
reading uncertainty in its `source` block). The case: a rectangular foil of aspect
ratio 6, 8 x 16 rings, zero mean incidence, no strut, the body origin (the quarter
chord) 0.5 chord below calm water, a regular head sea of amplitude 0.22 chord, chord
0.2 m (the case is fixed by the ratios), on the Warp engine. `k_e = omega_e c
/ (2 U)` with `omega_e = omega (1 + omega U / g)` (eq. 5.10). `C = F / (0.5 rho U^2
S)` with S the planform area (eq. 5.1); lift is `-Fz` and drag `-Fx` of the body. Each
run lasts 3 encounter periods. The lift amplitude, the drag amplitude and the phase
are read by a least-squares fit at the encounter frequency on the LAST encounter
period (`validation/measure.py` `harmonic`, as P1 and `test_unsteady_bands.py`), not
from the largest value. Wake 75 chords, `te_fraction` 0.2, density 1025 kg/m^3.

Exit band (D2): the lift amplitude of the run plane/wave within 10 % of each measured point at Fn_c
3.66. Largest difference: -7.7 % at k_e 0.1865 (its magnitude is compared with the band). Verdict:
**PASS**.

Run: commit 1282b04, 2026-12-13 12:42, GPU NVIDIA GeForce RTX 5060 Ti, 12248 MiB, Warp 1.19.0, 17 s.

Wave table of the `"wave"` runs:
`wave-df5ad1921a02c67d40931d2023d4b2dd49f5d8487e91cf705e8206cf6602f610.npz`, key
`df5ad1921a02c67d40931d2023d4b2dd49f5d8487e91cf705e8206cf6602f610` (read at the run).

### Fn_c 1.22

Lift amplitude `C_ZA / (2 zeta_a / c)` and its difference to the measured point:

| k_e | measured | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.179 | 0.3468 | 0.3713 (+7.1 %) | 0.2953 (-14.8 %) | 0.3729 (+7.5 %) | 0.2963 (-14.6 %) |
| 0.2473 | 0.4323 | 0.4440 (+2.7 %) | 0.3584 (-17.1 %) | 0.4461 (+3.2 %) | 0.3598 (-16.8 %) |
| 0.3165 | 0.4904 | 0.5006 (+2.1 %) | 0.4093 (-16.5 %) | 0.5032 (+2.6 %) | 0.4112 (-16.1 %) |
| 0.375 | 0.5265 | 0.5399 (+2.5 %) | 0.4454 (-15.4 %) | 0.5429 (+3.1 %) | 0.4478 (-15.0 %) |
| 0.5 | 0.5605 | 0.6068 (+8.3 %) | 0.5084 (-9.3 %) | 0.6106 (+8.9 %) | 0.5119 (-8.7 %) |

Drag amplitude `C_XA / (2 zeta_a / c)` at the encounter frequency (in brackets: at two times the
encounter frequency, a diagnostic):

| k_e | measured | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.179 | 0.005008 | 0.000271 (0.00643) | 0.000230 (0.00429) | 0.000149 (0.00646) | 7.17e-05 (0.00427) |
| 0.2473 | 0.008067 | 0.000494 (0.00898) | 0.000263 (0.00618) | 0.000309 (0.00903) | 0.000150 (0.00616) |
| 0.3165 | 0.009919 | 0.000781 (0.0110) | 0.000217 (0.00780) | 0.000521 (0.0111) | 0.000266 (0.00779) |
| 0.375 | 0.01254 | 0.00112 (0.0124) | 0.000287 (0.00893) | 0.000758 (0.0125) | 0.000418 (0.00892) |
| 0.5 | 0.01403 | 0.00167 (0.0141) | 0.000627 (0.0106) | 0.00107 (0.0144) | 0.000602 (0.0107) |

Lift phase (degrees; positive: the lift maximum comes before the maximum of the sea height at the
body origin, the lift positive up):

| k_e | measured | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.179 | 69.62 | 88.4 | 92.1 | 88.5 | 92.2 |
| 0.2473 | 74.68 | 89.8 | 94.0 | 89.9 | 94.2 |
| 0.3165 | 77.92 | 91.5 | 96.1 | 91.6 | 96.3 |
| 0.375 | 80.55 | 93.0 | 98.0 | 93.2 | 98.2 |
| 0.5 | 85.58 | 96.3 | 101.7 | 96.4 | 101.8 |

Health: lines of the preconditioner / steps that ran again / all lines of the march:

| k_e | steps | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.179 | 422 | 0 / 0 / 0 | 0 / 0 / 5 | 0 / 0 / 0 | 0 / 0 / 5 |
| 0.2473 | 305 | 0 / 0 / 0 | 0 / 0 / 5 | 0 / 0 / 0 | 0 / 0 / 5 |
| 0.3165 | 239 | 0 / 0 / 0 | 0 / 0 / 5 | 0 / 0 / 0 | 0 / 0 / 5 |
| 0.375 | 202 | 0 / 0 / 0 | 0 / 0 / 5 | 0 / 0 / 0 | 0 / 0 / 5 |
| 0.5 | 151 | 0 / 0 / 0 | 0 / 0 / 5 | 0 / 0 / 0 | 0 / 0 / 5 |

### Fn_c 3.66

Lift amplitude `C_ZA / (2 zeta_a / c)` and its difference to the measured point (the band is on the
run plane/wave):

| k_e | measured | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.1392 | 0.1558 | 0.1583 (+1.6 %) | 0.1503 (-3.5 %) | 0.1592 (+2.2 %) | 0.1511 (-3.0 %) |
| 0.1865 | 0.1822 | 0.1766 (-3.1 %) | 0.1682 (-7.7 %) | 0.1776 (-2.5 %) | 0.1692 (-7.2 %) |
| 0.2165 | 0.1879 | 0.1851 (-1.5 %) | 0.1765 (-6.1 %) | 0.1862 (-0.9 %) | 0.1775 (-5.5 %) |
| 0.2618 | 0.2006 | 0.1946 (-3.0 %) | 0.1860 (-7.3 %) | 0.1958 (-2.4 %) | 0.1871 (-6.7 %) |
| 0.3196 | 0.2006 | 0.2029 (+1.2 %) | 0.1944 (-3.1 %) | 0.2042 (+1.8 %) | 0.1957 (-2.5 %) |

Drag amplitude `C_XA / (2 zeta_a / c)` at the encounter frequency (in brackets: at two times the
encounter frequency, a diagnostic):

| k_e | measured | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.1392 | 0.001705 | 3.22e-05 (0.00118) | 2.55e-05 (0.00108) | 1.20e-05 (0.00118) | 1.03e-05 (0.00109) |
| 0.1865 | 0.001764 | 5.67e-05 (0.00145) | 4.43e-05 (0.00134) | 1.99e-05 (0.00146) | 1.71e-05 (0.00135) |
| 0.2165 | 0.001683 | 8.78e-05 (0.00157) | 7.17e-05 (0.00146) | 3.56e-05 (0.00159) | 3.17e-05 (0.00147) |
| 0.2618 | 0.001552 | 0.000103 (0.00171) | 8.41e-05 (0.00159) | 3.39e-05 (0.00173) | 2.93e-05 (0.00161) |
| 0.3196 | 0.001005 | 0.000155 (0.00180) | 0.000132 (0.00169) | 5.00e-05 (0.00184) | 4.39e-05 (0.00172) |

Lift phase (degrees; positive: the lift maximum comes before the maximum of the sea height at the
body origin, the lift positive up):

| k_e | measured | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.1392 | 44.46 | 85.0 | 85.8 | 85.0 | 85.8 |
| 0.1865 | 47.58 | 84.6 | 85.5 | 84.6 | 85.5 |
| 0.2165 | 47.68 | 84.6 | 85.5 | 84.6 | 85.5 |
| 0.2618 | 47.22 | 84.8 | 85.8 | 84.8 | 85.8 |
| 0.3196 | 47.35 | 85.3 | 86.4 | 85.3 | 86.3 |

Health: lines of the preconditioner / steps that ran again / all lines of the march:

| k_e | steps | plane/image | plane/wave | calm/image | calm/wave |
|---|---|---|---|---|---|
| 0.1392 | 542 | 0 / 0 / 0 | 0 / 0 / 1 | 0 / 0 / 0 | 0 / 0 / 1 |
| 0.1865 | 405 | 0 / 0 / 0 | 0 / 0 / 1 | 0 / 0 / 0 | 0 / 0 / 1 |
| 0.2165 | 349 | 0 / 0 / 0 | 0 / 0 / 1 | 0 / 0 / 0 | 0 / 0 / 1 |
| 0.2618 | 288 | 0 / 0 / 0 | 0 / 0 / 1 | 0 / 0 / 0 | 0 / 0 / 1 |
| 0.3196 | 236 | 0 / 0 / 0 | 0 / 0 / 1 | 0 / 0 / 0 | 0 / 0 / 1 |

The texts of the health lines of the P2 runs (each one time):

- `start state (the steady solve of step 1, plan ruling P7): wave part: 128 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5)`
- `start state (the steady solve of step 1, plan ruling P7): wave part: the horizontal speed is below wave_min_speed_ms=2.08534 m/s; k0 uses that speed (plan ruling P4)`
- `steps 0 to 150: wave part: the horizontal speed is below wave_min_speed_ms=2.08534 m/s; k0 uses that speed (plan ruling P4)`
- `steps 0 to 150: wave part: up to 128 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5)`
- `steps 0 to 201: wave part: the horizontal speed is below wave_min_speed_ms=2.08534 m/s; k0 uses that speed (plan ruling P4)`
- `steps 0 to 201: wave part: up to 128 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5)`
- `steps 0 to 238: wave part: the horizontal speed is below wave_min_speed_ms=2.08534 m/s; k0 uses that speed (plan ruling P4)`
- `steps 0 to 238: wave part: up to 128 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5)`
- `steps 0 to 304: wave part: the horizontal speed is below wave_min_speed_ms=2.08534 m/s; k0 uses that speed (plan ruling P4)`
- `steps 0 to 304: wave part: up to 128 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5)`
- `steps 0 to 421: wave part: the horizontal speed is below wave_min_speed_ms=2.08534 m/s; k0 uses that speed (plan ruling P4)`
- `steps 0 to 421: wave part: up to 128 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5)`
- `the steady wave part in unsteady motion is a stated limit (free-surface design 12): the march reads the wave velocity of the circulation of the step before`

## P3: the sea moves the wake or not

The same foil with `free_surface="none"`, the body origin 2 chords below calm water, a regular beam
sea (heading 90 degrees) of amplitude 0.5 chord, Fn_c 3.66, on the reference engine. The period: the
sea of k_e 0.1392 at Fn_c 3.66 of the data file (omega 2.8599 rad/s), the longest sea of that Froude
number. Two runs: the sea moves the wake (`FlowSettings.sea_moves_wake` True, the default) or not
(False; the setting goes to the engine through a private seam of the script). A beam sea has no
change of frequency: the fit is at omega, on the last of 3 periods. `walree1999` Table 5.6 gives
0.03 % (a record, no band).

The seam: 40 steps through the seam with True are bit-equal to a build with no change; with False
the largest difference of the wrench is 0.645 N.

| amplitude | sea moves the wake | wake not moved | change |
|---|---|---|---|
| lift (N) | 516.410 | 516.304 | -0.0206 % |
| drag (N), omega | 0.628432 | 0.622537 | -0.9381 % |
| drag (N), 2 omega | 7.27841 | 7.30328 | +0.3417 % |

Run: commit 1282b04, 2026-12-13 12:42, 1352 steps for each run, 260 ms a step, 706 s in all. No run
of P3 reads a wave table.

## F1 and S2: the MiniPOC held at its calm trim in a sea

The case (spec 8): the MiniPOC (`vessels/minipoc/minipoc.py`, lift `"factors"`,
`free_surface="wave"`, the Warp engine), trimmed in calm water at 6 m/s and the ride height 0.15 m
(pitch -0.0500 rad), then held at the trim: a prescribed march at the velocities, the joint and flap
angles and the pose of the trim for 20 s (step 5 ms). The sea: one wind sea, Hs 0.2 m, Tp 2.5 s,
from 0 degrees, seed 1, 225 components (digest `4433f717c023ac72`). The heading is that of the body
x axis: 0 degrees is a head sea, 180 a following sea. F1 is not a flight: the MiniPOC has no
controller before stage 7.

The health lines of the calm trim (the record field `trim_health`; the trim is made in calm water,
before the marches):

- `viscous: the tripped setting, viscosity 1.189e-06 m2/s, 4 tables`
- `viscous: part 'front_foil', section 'YAN_Minipoc_v6' (8a77d3465f72688d): the confidence of the tripped setting is 0.282 at flap 15.0 deg, Re 3.12e+05, below 0.5; the section drag there is not reliable`
- `viscous: part 'front_foil', section 'YAN_Minipoc_v6' (8a77d3465f72688d): the incidence sweep is open low in 22 of 24 cells; it does not reach the stall on that side and the drag outside it is the end value`
- `viscous: part 'front_strut_port', section 'StrutSec' (eb5eb909e850eaae): the confidence of the tripped setting is 0.185 at flap 0.0 deg, Re 4.95e+05, below 0.5; the section drag there is not reliable`
- `viscous: part 'front_strut_stbd', section 'StrutSec' (eb5eb909e850eaae): the confidence of the tripped setting is 0.185 at flap 0.0 deg, Re 4.95e+05, below 0.5; the section drag there is not reliable`
- `viscous: part 'elevator_stbd', section 'minipoc_aft_elev_v3_root_top' (39bf66c5503591e8): the incidence sweep is open low in 2 of 7 cells; it does not reach the stall on that side and the drag outside it is the end value`
- `viscous: part 'rudder_stbd', section 'RudderSec' (b5998af923752f40): the confidence of the tripped setting is 0.165 at flap 0.0 deg, Re 8.82e+05, below 0.5; the section drag there is not reliable`
- `viscous: part 'elevator_port', section 'minipoc_aft_elev_v3_root_top' (39bf66c5503591e8): the incidence sweep is open low in 2 of 7 cells; it does not reach the stall on that side and the drag outside it is the end value`
- `viscous: part 'rudder_port', section 'RudderSec' (b5998af923752f40): the confidence of the tripped setting is 0.165 at flap 0.0 deg, Re 8.82e+05, below 0.5; the section drag there is not reliable`
- `force_y is 0.297791, above its tolerance 0.00544661: the craft or its commands are not symmetric; this motion cannot trim it`
- `moment_x is 0.187469, above its tolerance 0.00563418: the craft or its commands are not symmetric; this motion cannot trim it`
- `moment_z is 0.261902, above its tolerance 0.00563418: the craft or its commands are not symmetric; this motion cannot trim it`

F1 passes when no march has a fault (it ended before its last step). Verdict: **PASS**. S2 is the
columns `ran again` and `wake on plane`: reported, no band.

Run: commit 242a4cf, 2026-12-13 13:10, GPU NVIDIA GeForce RTX 5060 Ti, 12247 MiB, Warp 1.19.0, 66 s
(the build and the trim 4 s). Each value and each time of this section is measured, in one run on
one machine.

Wave table of the `"wave"` runs:
`wave-df5ad1921a02c67d40931d2023d4b2dd49f5d8487e91cf705e8206cf6602f610.npz`, key
`df5ad1921a02c67d40931d2023d4b2dd49f5d8487e91cf705e8206cf6602f610` (read at the run).

Columns: `ran again`: the lines of the preconditioner / the steps that ran again with a new
preconditioner. `wake on plane`: the lines / the steps / the largest count of free wake nodes of one
step put on the plane. `above sea`: the runs of steps / the largest count of fit points of one step
above the local sea and below the plane (the one line `POINT_ABOVE_SEA` of a march). `residual`: the
lines of steps outside the solve band. `lines`: all health lines of the march (no build line).
`plane miss`: the largest miss of the plane at the fit points. `step`: the mean wall time of one
flow step.

| heading (deg) | steps | fault | ran again | wake on plane | above sea | residual | lines | plane miss (m) | step (ms) |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 4001 | no | 10 / 10 | 121 / 1645 / 173 | 4 / 8 | 0 | 156 | 0.0409 | 2.88 |
| 45 | 4001 | no | 16 / 16 | 106 / 1534 / 118 | 3 / 9 | 0 | 140 | 0.0506 | 2.89 |
| 90 | 4001 | no | 3 / 3 | 96 / 1563 / 52 | 1 / 3 | 0 | 106 | 0.0506 | 2.87 |
| 180 | 4001 | no | 1 / 1 | 61 / 1211 / 38 | 0 / 0 | 0 | 65 | 0.0484 | 2.88 |

The total wrench of the body for `time_s >= 2` s (designer: the first 2 s hold the start state of
the march). The rms is that of the value minus its mean. The total of a prescribed march is the flow
loads and the host drag terms only (the section drag, the junction drag, the pod drag, the strut
drag at the waterline): it has no weight, no buoyancy and no thrust, so it is not a balance.

Mean:

| heading (deg) | Fx (N) | Fy (N) | Fz (N) | Mx (N m) | My (N m) | Mz (N m) |
|---|---|---|---|---|---|---|
| 0 | -101.2 | 0.715 | -507.7 | 0.2071 | 387.4 | 0.5124 |
| 45 | -100.9 | 7.413 | -497.8 | 0.2651 | 379 | 4.287 |
| 90 | -99.54 | 16.5 | -501.8 | -7.91 | 384.7 | 10.48 |
| 180 | -100.5 | 8.2 | -493.7 | -3.952 | 376 | 5.825 |

Rms:

| heading (deg) | Fx (N) | Fy (N) | Fz (N) | Mx (N m) | My (N m) | Mz (N m) |
|---|---|---|---|---|---|---|
| 0 | 10.27 | 20.48 | 202 | 17.36 | 164.6 | 13.95 |
| 45 | 10.37 | 24.8 | 198 | 20.23 | 159.8 | 16.54 |
| 90 | 10.58 | 32.66 | 238.7 | 22.75 | 196.7 | 21.76 |
| 180 | 7.504 | 17.35 | 208.2 | 13.25 | 175.5 | 12.6 |

The other health lines of the marches (each text one time, with no step text):

- `elevator_port is shallower than 0.25 chord: outside the linear free-surface model (walree1999)` (headings 0, 45, 90, 180)
- `elevator_stbd, elevator_port is shallower than 0.25 chord: outside the linear free-surface model (walree1999)` (headings 0, 45)
- `lifting foil elevator_port cuts the surface: ventilation is not modelled (stage 8)` (headings 0, 45)
- `wave part: 22 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 0)
- `lifting foil elevator_stbd, elevator_port cuts the surface: ventilation is not modelled (stage 8)` (headings 0)
- `wave part: up to 17 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 0)
- `strut rudder_stbd cuts the surface with no single end in the water: its rings above the plane are left out (design 5.3)` (headings 0, 45)
- `wave part: up to 2 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 0)
- `wave part: up to 5 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 0)
- `strut rudder_port cuts the surface with no single end in the water: its rings above the plane are left out (design 5.3)` (headings 0, 45)
- `elevator_stbd is shallower than 0.25 chord: outside the linear free-surface model (walree1999)` (headings 0, 45, 90)
- `lifting foil elevator_stbd cuts the surface: ventilation is not modelled (stage 8)` (headings 0, 45)
- `wave part: up to 19 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 0)
- `wave part: up to 18 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 0)
- `strut rudder_stbd, rudder_port cuts the surface with no single end in the water: its rings above the plane are left out (design 5.3)` (headings 0)
- `the steady wave part in unsteady motion is a stated limit (free-surface design 12): the march reads the wave velocity of the circulation of the step before` (headings 0, 45, 90, 180)
- `sea: wind sea: Tp/sqrt(Hs) 5.59 is outside the JONSWAP range of dnv2010 3.5.5.3 (3.6 to 5)` (headings 0, 45, 90, 180)
- `front_foil is shallower than 0.25 chord: outside the linear free-surface model (walree1999)` (headings 45)
- `wave part: 24 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 45)
- `wave part: up to 11 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 45)
- `wave part: up to 10 sources or receivers above the depth floor of 1 mm took the floor (morch1992 §2.5)` (headings 45)

## Stated limits

- At Fn_c 1.22 the steady wave part is below its stated range (the wave table and
  the low speed of k0, free-surface design 12): the health lines name each clamped
  read. The values at Fn_c 1.22 are a record.
- The report of Wilson (1983) is not in the corpus. The points are read from the
  figures of `walree1999`; the mean incidence, the chord and the speed of the tests
  are not stated there. The phase reference of the figure (the point of the foil
  where the sea height is taken, the sense of a positive Z) is not stated: the phase
  here is against the sea height at the body origin, the lift positive up, with no
  band and no claim of agreement.
- A miss cannot be given to the sea alone: the march, the image, the steady wave part
  in a march (a stated limit of stage 5), the mesh and the measurement are in each
  value.
- In the lattice a symmetric section is its flat camber line: the thickness of
  NACA 64A010 is not modelled (the computation of `walree1999` is a lattice on the
  camber surface too).
- The drag: the source does not state which harmonic the axis `C_XA` of Fig. 5.33a
  is (`walree1999` section 5.3: the drag was got "by subtracting an assumed viscous
  drag from the total measured resistance", and "No reliable phase angle
  information for the drag could be obtained from the experiments"). The record
  gives the two fits (at the encounter frequency and at two times it) with no claim.
  The lattice has no viscous drag (no section tables).
- At zero mean incidence the X force of the lattice is mostly of the second order in the sea:
  measured in this record (the fit at 2 omega_e is 8 (Fn_c 1.22, k_e 0.5, run plane/image) to 105
  (Fn_c 3.66, k_e 0.1392, run calm/wave) times the fit at omega_e; it is the larger fit in 40 of the
  40 runs of P2), no source. The `drag_error` of the record is against the fit at omega_e: a
  reported value, not a miss.
- The phase: the thesis says of Fig. 5.33c "No explanation is found for the large
  deviation of the phase angle of the lift force for the higher Froude number case"
  (`walree1999` section 5.3): its own computation differs from the measured phase
  there. No claim of agreement with either.
