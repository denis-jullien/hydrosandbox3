# Free surface: validation record (stage 5)

Made by `scripts/validate_free_surface.py` from `docs/validation/free_surface.json`.
Do not edit: run the script with `--page`. The bands are those of the global
constraints of the stage 5 plan; a band that fails stays as it is.

## S1: step time on the final tree (gate 4 ms on "wave")

Run: commit 6eb6bc4, changed 0 tracked file(s), 2026-12-11 16:29, load 0.796, 41.82 s.

| case | median ms | commit | tree | load before |
|---|---|---|---|---|
| image factors | 2.803 | 6eb6bc4 | tracked files as the commit; src/ as the commit | 0.813 |
| none factors | 1.743 | 6eb6bc4 | tracked files as the commit; src/ as the commit | 0.796 |
| wave coupled | 3.288 | 6eb6bc4 | tracked files as the commit; src/ as the commit | 0.877 |
| wave factors | 3.051 | 6eb6bc4 | tracked files as the commit; src/ as the commit | 0.855 |

Gate: 4.0 ms on "wave factors". Kernel joining (design 19.41, 2026-12-10) and fast math V1 in the velocity kernels (design 19.42, Denis 2026-12-11): S1 passes the 4 ms gate on 'wave + factors' (the target that the owner ruling of 2026-12-09 'Recover time, keep results' set for the work after stage 5; the wave part stays as built). S2 is run again on the one-kernel Bi-CGSTAB solve (kernel joining, A1): its band is not changed. S2 is run again with fast math V1.

## W2: the wave table against the direct kernel (table check, no run here)

Table key df5ad1921a02, seeds 0, 1, 2. 2000 craft pairs per seed: worst 0.000538, 0.000506, 0.000487, p99 0.000289, 0.000274, 0.000264, 0 above the band 0.001: PASS. Source: stage 5 decisions task 3 (commit bb78439, `scripts/make_wave_table.py --check-random 2000 --seed 0, 1, 2`, the full table key df5ad1921a02, U_LOW_MS 2.0 m/s, a density 48; logs ~/claude-scratch/2026-12-09/stage5-decisions/task3-w2-a48-seed0.log to seed2.log).

Stated limit, the near-track corner: 2, 4, 4 of 1000 pairs above the band, worst 0.00471, 0.00562, 0.0139 (seed 2 (the log gives the range of the misses only)); the misses: |dy|/dx 0.043 or less, the deeper point 6.6 mm deep or less, U 1.64 to 3.12 m/s; inside SHALLOW_PART: both points 6.6 mm deep or less, so the shallow-part line fires for any part with a mean chord of more than 26.4 mm at that depth (the smallest mean chord of a project foil is 50.75 mm, the MiniPOC elevators); controller ruling of task 9, kept in stage 5 decisions task 3.

Stated limit, the segment record (table and span rule against 64 span points): 1, 1, 0 of 1000 segments above the band, worst 0.0125, 0.0227, 0.000958 (seed 1, U 2.05 m/s, ds 27.4 mm, r_c 46.5 mm, dx 0.832 m, depths 3.7 and 3.9 mm; the table part 2.27e-2, the span rule 3.7e-6); the misses: each a table miss of a shallow pair (both points 1.7 to 4.2 mm deep) at U 2.02 to 2.05 m/s; inside SHALLOW_PART: both points 4.2 mm deep or less, so the shallow-part line fires for any part with a mean chord of more than 16.8 mm at that depth (the smallest mean chord of a project foil is 50.75 mm, the MiniPOC elevators).

## W5: walree1999 Table 5.2, C_Zr = wave / image (band 1 %)

Run: commit 818b5bb, changed 0 tracked file(s), 2026-12-09 23:57, load 0.636, 80.58 s.

| Fn_c | mesh | pitch deg | C_Zr | walree | error | C_Xr | walree C_Xr | b at U | band |
|---|---|---|---|---|---|---|---|---|---|
| 1.6 | 8x16 | 3 | 0.8965 | 0.885 | +1.30 % | 1.196 | -1.184 | 2.131 | yes |
| 1.6 | 8x16 | 1.5 | 0.8891 | 0.885 | +0.46 % | 1.181 | -1.184 | 2.131 | record |
| 1.6 | 8x16 | 6 | 0.9114 | 0.885 | +2.98 % | 1.226 | -1.184 | 2.131 | record |
| 1.6 | 12x32 | 3 | 0.8963 | 0.885 | +1.28 % | 1.195 | -1.184 | 2.131 | record |
| 3.2 | 8x16 | 3 | 0.9506 | 0.957 | -0.67 % | 1.064 | -1.066 | 0.5327 | yes |
| 3.2 | 8x16 | 1.5 | 0.9498 | 0.957 | -0.75 % | 1.062 | -1.066 | 0.5327 | record |
| 3.2 | 8x16 | 6 | 0.9521 | 0.957 | -0.51 % | 1.068 | -1.066 | 0.5327 | record |
| 3.2 | 12x32 | 3 | 0.9505 | 0.957 | -0.68 % | 1.064 | -1.066 | 0.5327 | record |
| 6.4 | 8x16 | 3 | 0.9873 | 0.991 | -0.37 % | 1.016 | -1.013 | 0.1332 | yes |
| 6.4 | 8x16 | 1.5 | 0.9873 | 0.991 | -0.37 % | 1.016 | -1.013 | 0.1332 | record |
| 6.4 | 8x16 | 6 | 0.9873 | 0.991 | -0.37 % | 1.017 | -1.013 | 0.1332 | record |
| 6.4 | 12x32 | 3 | 0.9873 | 0.991 | -0.38 % | 1.016 | -1.013 | 0.1332 | record |

Worst banded C_Zr error 1.30 %: FAIL.

Ruling (a strict expected failure): Stage 5 decisions task 4 (controller ruling; the band and the pitch are not changed): on the widened table (key df5ad1921a02, b_max 2.54) W5 at Fn_c 1.6 is inside the table (b 2.13; no clamped read, no P4 clamp) and misses the band: C_Zr 0.8965 against 0.885 (+1.30 %, band 1 %). Not the mesh: 12x32 gives +1.28 %. Measured sensitivity to the incidence of the pose: at this Fn_c C_Zr grows linearly with the pitch: +0.46 % at 1.5 deg, +1.30 % at 3, +2.98 % at 6 (record rows), and in a probe -0.22 % at 0.25 deg, -0.09 % at 0.5, +0.19 % at 1.0 (about 0.0049 per deg; the line gives 0.882, -0.36 %, at 0 deg). At Fn_c 3.2 and 6.4 the pitch changes C_Zr by 0.24 % and 0.003 % only. The cause of this sensitivity is not measured (one guess: the depths of the pitched pose about h = 1 c; another: the wake laid along the pitched pose). walree1999 does not give the incidence of Table 5.2 and W5_PITCH_DEG (3 deg) has no source. Before: outside the table, +3.32 % with the P4 clamp (task 12). The owner decides the incidence of the check.

Table range (scale-free): b = k0 dy = (dy/c) / Fn_c^2 with dy/c 5.455 (strip points of the wing); b_max of FULL_GRID 2.542. The wing is inside the b axis from Fn_c 1.46. Each banded row is inside the b axis (Fn_c 1.6 and up): the table of the stage 5 decisions (U_LOW_MS 2.0 m/s, Denis 2026-12-09, item 1) was widened for this. The health lines below name each read out of the range of any axis.

Fn_c of the project crafts at their P4 speeds (lowest over the foils; the mean chord of each foil): kitefoil 1.72 (P4 speed 1.64 m/s; front_wing c 0.09323 m: 1.72, stabiliser c 0.06024 m: 2.13); minipoc 1.96 (P4 speed 2 m/s; elevator_port c 0.05075 m: 2.84, elevator_stbd c 0.05075 m: 2.84, front_foil c 0.106 m: 1.96); poc 1.96 (P4 speed 5.48 m/s; elevator_port c 0.3874 m: 2.81, elevator_stbd c 0.3874 m: 2.81, front_foil c 0.7985 m: 1.96). Fn_c 1.6 is below each of them. The block of poc was made apart from the run above: 2026-12-21, Task 7 of the POC craft plan (the full craft of commit 0ee1fe8f): `_craft_froudes` alone with `POC_EXTENTS` of that commit; no case of W5 ran again.

Health lines: none.

## M1: wadlin1955 Fig. 15, slope ratio (band 3 % at h/c >= 1)

Run: commit 818b5bb, changed 0 tracked file(s), 2026-12-09 23:57, load 0.636, 210.6 s.

| fps | Fn_h | h/c | model a2/a1 (to 4.09) | measured | error | to 3.09 | read | band |
|---|---|---|---|---|---|---|---|---|
| 15 | 1.08 | 0.59 | 0.7856 | 0.7862 | -0.08 % | 0.7938 | blob | record |
| 15 | 1.08 | 1.09 | 0.892 | 0.9237 | -3.43 % | 0.9013 | blob | yes, strict xfail (ruling) |
| 15 | 1.08 | 2.09 | 0.9658 | 0.9989 | -3.32 % | 0.9759 | on_line | yes, strict xfail (ruling) |
| 15 | 1.08 | 3.09 | 0.9897 | 0.9707 | +1.95 % | 1 | profile | yes |
| 15 | 1.08 | 4.09 | 1 | 0.9989 | +0.11 % | 1.01 | on_line | record |
| 20 | 1.44 | 0.59 | 0.8005 | 0.7972 | +0.42 % | 0.8079 | blob | record |
| 20 | 1.44 | 1.09 | 0.9015 | 0.9135 | -1.32 % | 0.9098 | blob | yes |
| 20 | 1.44 | 2.09 | 0.9694 | 0.9823 | -1.32 % | 0.9784 | profile | yes |
| 20 | 1.44 | 3.09 | 0.9908 | 0.9924 | -0.16 % | 1 | hidden | yes |
| 20 | 1.44 | 4.09 | 1 | 1.002 | -0.20 % | 1.009 | profile | record |
| 25 | 1.8 | 0.59 | 0.8073 | 0.787 | +2.57 % | 0.8143 | blob | record |
| 25 | 1.8 | 1.09 | 0.9058 | 0.9134 | -0.84 % | 0.9136 | blob | yes |
| 25 | 1.8 | 2.09 | 0.9711 | 0.9848 | -1.39 % | 0.9795 | profile | yes |
| 25 | 1.8 | 3.09 | 0.9914 | 0.9928 | -0.14 % | 1 | hidden | yes |
| 25 | 1.8 | 4.09 | 1 | 1.002 | -0.19 % | 1.009 | profile | record |
| 30 | 2.16 | 0.59 | 0.8108 | 0.7869 | +3.04 % | 0.8176 | blob | record |
| 30 | 2.16 | 1.09 | 0.908 | 0.909 | -0.11 % | 0.9156 | blob | yes |
| 30 | 2.16 | 2.09 | 0.972 | 0.9516 | +2.14 % | 0.9801 | profile | yes |
| 30 | 2.16 | 3.09 | 0.9917 | 0.9868 | +0.50 % | 1 | on_line | yes |
| 30 | 2.16 | 4.09 | 1 | 1.002 | -0.23 % | 1.008 | on_line | record |
| 35 | 2.52 | 0.59 | 0.8129 | 0.8017 | +1.39 % | 0.8195 | blob | record |
| 35 | 2.52 | 1.09 | 0.9093 | 0.9078 | +0.17 % | 0.9167 | blob | yes |
| 35 | 2.52 | 2.09 | 0.9725 | 0.9707 | +0.18 % | 0.9804 | profile | yes |
| 35 | 2.52 | 3.09 | 0.9919 | 0.9872 | +0.48 % | 1 | on_line | yes |
| 35 | 2.52 | 4.09 | 1 | 1.003 | -0.27 % | 1.008 | on_line | record |

Worst banded error 3.43 %: FAIL.

Fn_h = V / sqrt(g h) with the water depth of tank no. 2, h = 6 ft (sqrt(g h) = 13.9 fps). The misses are at 15 fps, Fn_h 1.08: near the critical speed of the tank (wadlin1955 md line 112: below and above it the lift and drag differ; lines 578 to 592: the transverse waves go with the foil only below it). The model is deep water. Likely cause, not confirmed: wadlin1955 found no appreciable effect of the critical speed on the lift-curve slope (md lines 104 and 240, the AR 10 foil in two tanks). The 2.09 c point at 15 fps has the same pixel as the 4.09 c point (882, 1357): the symbols merge, so it is not an independent read.

Ruling: Task 12 fix round 1 (controller ruling): M1 AR 4 at 15 fps misses the 3 % band (1.09 c: 0.8920 against 0.9237, -3.43 %; 2.09 c: 0.9658 against 0.9989, -3.32 %). The tank no. 2 is 6.0 ft deep: sqrt(g h) = 13.9 fps, so the depth Froude number is 1.08, near the critical speed (wadlin1955 md lines 112, 578 to 592); the model is deep water. Not confirmed: wadlin1955 found no appreciable effect of the critical speed on the lift-curve slope (md lines 104, 240). The 2.09 c point at 15 fps has the same pixel as the 4.09 c point (the symbols merge): it is not an independent read.

AR 10, slope at 0.84 over slope at 3.84 chords (record):

| fps | model | tank 1 | tank 2 |
|---|---|---|---|
| 15 | 0.8058 | - | - |
| 17 | 0.8202 | - | 0.8336 |
| 20 | 0.834 | 0.8573 | 0.8289 |
| 22 | 0.8401 | 0.8536 | 0.8168 |
| 25 | 0.8465 | 0.8563 | 0.8581 |
| 30 | 0.8529 | 0.8536 | 0.8435 |
| 35 | 0.8567 | 0.8571 | 0.838 |
| 40 | 0.8591 | - | 0.8384 |

## W4: the march against the steady solve

Run: commit 818b5bb, changed 0 tracked file(s), 2026-12-09 23:57, load 0.636, 1390 s.

Part 1 (band): MiniPOC trim with "wave", 6 m/s, height 0.15 m, pitch -2.867 deg, reference engine.

| surface | steady lift N | march lift N | steps | difference | tail |
|---|---|---|---|---|---|
| image | 536.646 | 535.205 | 237 | 0.00269 | 8.2e-08 |
| wave | 529.829 | 528.419 | 237 | 0.00266 | 7.7e-08 |

Band: image difference + 1e-3 = 0.00369: PASS.

Part 2 (record): the heave of walree1999 section 5.2 (0.75 c about 1 c, k 0.25), the lag of one step against the wave part solved again in the step:

| largest difference / lift range | phase lag deg | amplitude ratio | iterations (largest, mean) |
|---|---|---|---|
| 0.000997 | 0.0908 | 1.0004 | 7, 5.54 |

## W3: total free-surface drag, Kutta-Joukowski against wu1953 (record, no band)

Run: commit 818b5bb, changed 0 tracked file(s), 2026-12-09 23:57, load 0.636, 14.39 s.

The total free-surface drag (Denis 2026-12-09, stage 5 decisions item 2): the code's image KJ plus wave KJ drag against D2 + D3 + D4 of wu1953 (eq. (28) plus eq. (29)), with no re-referencing:

| Fn_c | k0 speed m/s | image KJ N | wave KJ N | code total N | D2+D3 N | D4 N | D2+D3+D4 N | code total / wu1953 total |
|---|---|---|---|---|---|---|---|---|
| 1.6 | 1.584 | 0.03879 | 0.08345 | 0.1222 | -0.04 | 0.1651 | 0.1251 | 0.9771 |
| 3.2 | 3.169 | 0.1765 | 0.1334 | 0.3099 | -0.182 | 0.4983 | 0.3163 | 0.9798 |
| 6.4 | 6.338 | 0.7627 | 0.136 | 0.8987 | -0.7864 | 1.71 | 0.9233 | 0.9734 |

Second line, the wave part alone: the wave KJ drag against D4 and against D4 + 2 (D2+D3), eq. (29) taken about the code's image (the image KJ drag is -(D2+D3)); see `w3_wave_drag`. KJ / D4 alone does not compare one quantity: the code's image is about -(D2+D3), not D2+D3.

| Fn_c | k0 speed m/s | KJ wave drag N | D4 N | D4 + 2 (D2+D3) N | KJ / (D4 + 2 (D2+D3)) | KJ / D4 | image KJ / (D2+D3) |
|---|---|---|---|---|---|---|---|
| 1.6 | 1.584 | 0.08345 | 0.1651 | 0.08511 | 0.9805 | 0.5054 | -0.9698 |
| 3.2 | 3.169 | 0.1334 | 0.4983 | 0.1343 | 0.9933 | 0.2677 | -0.9698 |
| 6.4 | 6.338 | 0.136 | 1.71 | 0.1369 | 0.9938 | 0.07957 | -0.9698 |

Self-test: elliptic loading, strips / eq. (63) = 1.00002; D4 at kappa 0.001 / (-2 (D2+D3)) = 1.0003.
Stated limit: wu1953 is a lifting line (no phase along the chord).

## M2: morch1992 tandem, aft foil ratios (record)

Run: commit 818b5bb, changed 0 tracked file(s), 2026-12-09 23:57, load 0.636, 27.8 s.

| panel | h m | U m/s | forward foil | x/b | C_Lr | measured | C_Dr | measured |
|---|---|---|---|---|---|---|---|---|
| a | 0.1575 | 3.45 | front 0 deg | 0.737 | 0.7683 | 0.532 | 1.339 | 1.287 |
| a | 0.1575 | 3.45 | front 0 deg | 1.47 | 0.8986 | 0.927 | 1.207 | 1.039 |
| a | 0.1575 | 3.45 | front 0 deg | 2.95 | 0.9422 | 1.066 | 1.067 | 0.981 |
| a | 0.1575 | 3.45 | front 0 deg | 4.42 | 0.8868 | 0.829 | 1.152 | 1.345 |
| a | 0.1575 | 3.45 | front 4 deg | 0.737 | 0.4658 | 0.532 | 1.216 | 1.287 |
| a | 0.1575 | 3.45 | front 4 deg | 1.47 | 0.7686 | 0.927 | 1.298 | 1.039 |
| a | 0.1575 | 3.45 | front 4 deg | 2.95 | 0.8747 | 1.066 | 1.08 | 0.981 |
| a | 0.1575 | 3.45 | front 4 deg | 4.42 | 0.7294 | 0.829 | 1.225 | 1.345 |
| b | 0.1575 | 5.167 | front 0 deg | 0.737 | 0.7365 | 0.479 | 1.386 | 1.413 |
| b | 0.1575 | 5.167 | front 0 deg | 1.47 | 0.8125 | 0.641 | 1.328 | 1.303 |
| b | 0.1575 | 5.167 | front 0 deg | 2.95 | 0.9274 | 0.948 | 1.138 | 1.052 |
| b | 0.1575 | 5.167 | front 0 deg | 4.42 | 0.9222 | 1.035 | 1.126 | 1.06 |
| b | 0.1575 | 5.167 | front 4 deg | 0.737 | 0.3983 | 0.479 | 1.164 | 1.413 |
| b | 0.1575 | 5.167 | front 4 deg | 1.47 | 0.5662 | 0.641 | 1.339 | 1.303 |
| b | 0.1575 | 5.167 | front 4 deg | 2.95 | 0.8382 | 0.948 | 1.182 | 1.052 |
| b | 0.1575 | 5.167 | front 4 deg | 4.42 | 0.8273 | 1.035 | 1.182 | 1.06 |
| c | 0.075 | 3.45 | front 0 deg | 0.737 | 0.7957 | 0.572 | 1.3 | 0.996 |
| c | 0.075 | 3.45 | front 0 deg | 1.47 | 0.9889 | 0.949 | 1.072 | 0.786 |
| c | 0.075 | 3.45 | front 0 deg | 2.95 | 0.9993 | 1.141 | 0.9469 | 0.751 |
| c | 0.075 | 3.45 | front 0 deg | 4.42 | 0.9205 | 0.857 | 1.086 | 1.038 |
| c | 0.075 | 3.45 | front 4 deg | 0.737 | 0.5295 | 0.572 | 1.251 | 0.996 |
| c | 0.075 | 3.45 | front 4 deg | 1.47 | 0.9847 | 0.949 | 1.072 | 0.786 |
| c | 0.075 | 3.45 | front 4 deg | 2.95 | 1.011 | 1.141 | 0.8182 | 0.751 |
| c | 0.075 | 3.45 | front 4 deg | 4.42 | 0.7986 | 0.857 | 1.138 | 1.038 |
| d | 0.075 | 5.167 | front 0 deg | 0.737 | 0.741 | 0.494 | 1.351 | 1.102 |
| d | 0.075 | 5.167 | front 0 deg | 1.47 | 0.8635 | 0.617 | 1.259 | 0.897 |
| d | 0.075 | 5.167 | front 0 deg | 2.95 | 1.018 | 1.012 | 0.9352 | 0.674 |
| d | 0.075 | 5.167 | front 0 deg | 4.42 | 0.9804 | 1.086 | 0.996 | 0.715 |
| d | 0.075 | 5.167 | front 4 deg | 0.737 | 0.4093 | 0.494 | 1.141 | 1.102 |
| d | 0.075 | 5.167 | front 4 deg | 1.47 | 0.6861 | 0.617 | 1.35 | 0.897 |
| d | 0.075 | 5.167 | front 4 deg | 2.95 | 1.055 | 1.012 | 0.7058 | 0.674 |
| d | 0.075 | 5.167 | front 4 deg | 4.42 | 0.9668 | 1.086 | 0.9245 | 0.715 |

## M3: day2019 Moth, immersion 100 / 457 mm (record)

Run: commit 58924adf, changed 0 tracked file(s), 2026-12-23 09:50, load 0.49, 5.107 s.

Lift area L / (0.5 rho V^2) in m^2, model / measured (day2019 Fig. 9):

| U m/s | flap 0, h 457 mm | flap 0, h 100 mm | flap 6, h 457 mm | flap 6, h 100 mm |
|---|---|---|---|---|
| 3 | 0.03895 / 0.04016 | 0.03276 / 0.03804 | 0.07 / 0.06088 | 0.058 / 0.04816 |
| 3.5 | 0.0389 / 0.03847 | 0.03344 / 0.03793 | 0.06988 / 0.0602 | 0.05919 / 0.04842 |
| 4 | 0.03893 / 0.03716 | 0.03393 / 0.03793 | 0.0699 / 0.05865 | 0.06005 / 0.0479 |
| 4.5 | 0.03897 / 0.03575 | 0.03429 / 0.03651 | 0.06996 / 0.05736 | 0.06068 / 0.04695 |

Ratios shallow / deep:

| U m/s | ratio flap 0 | measured | ratio flap 6 | measured | flap increment ratio | measured |
|---|---|---|---|---|---|---|
| 3 | 0.8411 | 0.9472 | 0.8286 | 0.7911 | 0.8129 | 0.4884 |
| 3.5 | 0.8597 | 0.986 | 0.8471 | 0.8043 | 0.8313 | 0.4827 |
| 4 | 0.8717 | 1.021 | 0.8592 | 0.8167 | 0.8435 | 0.4639 |
| 4.5 | 0.8797 | 1.021 | 0.8674 | 0.8185 | 0.8518 | 0.4831 |

Before any free-surface effect the model differs from the deep data: the flap-0 lift area at 457 mm is -3 to +9 % against the data, and the deep flap increment (flap 6 minus flap 0) is 1.43 to 1.50 times the data. So the shallow / deep ratios do not isolate the free surface. The foil has the section that the paper draws (Fig. 2, camber 3.2 % at 67 % of the chord). day2019 flags the zero positions of the incidence and of the flap as uncertain (md line 121), the flap pointer moving by more than 2 deg under load (md line 123), a vertical raked forward about 7 deg in the boat with the horizontal mounted to reflect it (md lines 54, 99; the craft file has no rake), and a possible depth Froude effect at the shallow immersion (md line 171). A linear lattice gives about one shallow / deep ratio at both flap angles (the model columns); the data do not. A record: no verdict on the free surface.

## M4: martinezbarbera2025 kitefoil, shallow / deep C_L (record)

Run: commit 818b5bb, changed 0 tracked file(s), 2026-12-09 23:57, load 0.636, 28.63 s.

| alpha deg | h_c | U m/s | model ratio | measured ratio |
|---|---|---|---|---|
| -5 | 2 | 3.5 | 0.9466 | 0.9031 |
| -5 | 2 | 4 | 0.9502 | 0.9192 |
| -5 | 2.5 | 3.5 | 0.96 | 0.9109 |
| -5 | 2.5 | 4 | 0.9633 | 0.9254 |
| -5 | 4 | 3.5 | 0.9796 | 0.9694 |
| -5 | 4 | 4 | 0.9818 | 0.9796 |
| -2.5 | 2 | 3.5 | 1.739 | 0.9005 |
| -2.5 | 2 | 4 | 1.789 | 0.8968 |
| -2.5 | 2.5 | 3.5 | 1.605 | 0.9179 |
| -2.5 | 2.5 | 4 | 1.642 | 0.9156 |
| -2.5 | 4 | 3.5 | 1.291 | 0.9635 |
| -2.5 | 4 | 4 | 1.31 | 0.9558 |
| -1.25 | 2 | 3.5 | 0.8575 | 0.9118 |
| -1.25 | 2 | 4 | 0.8585 | 0.9256 |
| -1.25 | 2.5 | 3.5 | 0.8874 | 0.9346 |
| -1.25 | 2.5 | 4 | 0.8888 | 0.9522 |
| -1.25 | 4 | 3.5 | 0.9446 | 0.9689 |
| -1.25 | 4 | 4 | 0.9457 | 0.9917 |
| 0 | 2 | 4 | 0.8907 | 0.915 |
| 0 | 2 | 3.5 | 0.889 | 0.9185 |
| 0 | 2.5 | 4 | 0.9149 | 0.9409 |
| 0 | 2.7 | 3.5 | 0.9211 | 0.9481 |
| 0 | 4 | 4 | 0.9583 | 0.9415 |
| 1.25 | 2 | 3.5 | 0.8986 | 0.9084 |
| 1.25 | 2 | 4 | 0.9004 | 0.919 |
| 1.25 | 2.5 | 3.5 | 0.921 | 0.9266 |
| 1.25 | 2.5 | 4 | 0.9228 | 0.9374 |
| 1.25 | 4 | 3.5 | 0.961 | 0.9629 |
| 1.25 | 4 | 4 | 0.9622 | 0.972 |
| 2.5 | 1 | 3.5 | 0.8272 | 0.8375 |
| 2.5 | 1 | 4 | 0.8286 | 0.8428 |
| 2.5 | 2 | 3.5 | 0.9028 | 0.9042 |
| 2.5 | 2 | 4 | 0.9047 | 0.9066 |
| 2.5 | 2.5 | 3.5 | 0.9246 | 0.9239 |
| 2.5 | 2.5 | 4 | 0.9263 | 0.9259 |
| 2.5 | 4 | 3.5 | 0.9628 | 0.9595 |
| 2.5 | 4 | 4 | 0.9639 | 0.9615 |
| 5 | 1 | 3.5 | 0.8298 | 0.8108 |
| 5 | 1 | 4 | 0.8316 | 0.808 |
| 5 | 1.5 | 3.5 | 0.8758 | 0.8489 |
| 5 | 1.5 | 4 | 0.8778 | 0.8462 |
| 5 | 2 | 3.5 | 0.9061 | 0.9038 |
| 5 | 2 | 4 | 0.908 | 0.9033 |
| 5 | 2.5 | 3.5 | 0.9275 | 0.9194 |
| 5 | 2.5 | 4 | 0.9292 | 0.9162 |
| 5 | 4 | 3.5 | 0.9645 | 0.9466 |
| 5 | 4 | 4 | 0.9654 | 0.936 |
| 10 | 0.5 | 3.5 | 0.7418 | 0.7902 |
| 10 | 1 | 3.5 | 0.8259 | 0.8711 |
| 10 | 1.5 | 3.5 | 0.8747 | 0.9127 |
| 10 | 2 | 3.5 | 0.9064 | 0.9373 |
| 10 | 2.5 | 3.5 | 0.9284 | 0.9606 |
| 10 | 3 | 3.5 | 0.9443 | 0.9733 |
| 10 | 3.5 | 3.5 | 0.9562 | 0.9824 |
| 10 | 4 | 3.5 | 0.9654 | 0.9826 |
| 10 | 4.5 | 3.5 | 0.9726 | 0.998 |
| 10 | 5 | 3.5 | 0.9782 | 1.001 |
| 10 | 6 | 3.5 | 0.9865 | 0.9977 |

## S2: Warp solve residual in heave and roll (record, residual line 1e-5)

Run: commit d7c0171, changed 0 tracked file(s), 2026-12-11 16:06, load 0.576, 5.577 s.

| march | steps | largest residual | steps above 1e-5 | iterations |
|---|---|---|---|---|
| heave | 401 | 4.66e-07 | 0 | 5 |
| roll | 401 | 3.41e-07 | 0 | 5 |

## B1 to B3: trims, roll pole, height derivative (record)

Run: commit 818b5bb, changed 0 tracked file(s), 2026-12-09 23:57, load 0.636, 77.44 s.

| B2 trim | values (rad, m, m/s; prop commands rad/s) | thrust needed N (nan: the propellers are trimmed) |
|---|---|---|
| image 3 m/s | error: TrimFailed: trim failed: the solved rows are not within their tolerance after 8  | - |
| image 4.5 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.06961, height 0.15, pitch -0.01547, prop_port_cmd 40.2, prop_stbd_cmd 40.2, rake_port_cmd 0.06525, rake_stbd_cmd 0.06525, speed 4.5, surge 4.499, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| image 6 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.3049, height 0.15, pitch -0.05084, prop_port_cmd 51.13, prop_stbd_cmd 51.13, rake_port_cmd 0.05059, rake_stbd_cmd 0.05059, speed 6, surge 5.992, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| none 3 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave 0.1748, pitch 0.0583, prop_port_cmd 32.13, prop_stbd_cmd 32.13, rake_port_cmd 0.126, rake_stbd_cmd 0.126, speed 3, surge 2.995, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| none 4.5 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.09441, pitch -0.02098, prop_port_cmd 41.42, prop_stbd_cmd 41.42, rake_port_cmd 0.05878, rake_stbd_cmd 0.05878, speed 4.5, surge 4.499, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| none 6 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.3129, pitch -0.05217, prop_port_cmd 53.06, prop_stbd_cmd 53.06, rake_port_cmd 0.04731, rake_stbd_cmd 0.04731, speed 6, surge 5.992, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| wave 3 m/s | error: TrimFailed: trim failed: the trim diverged: the iterate has rake_stbd.angle=-50. | - |
| wave 4.5 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.05651, height 0.15, pitch -0.01256, prop_port_cmd 40.46, prop_stbd_cmd 40.46, rake_port_cmd 0.06135, rake_stbd_cmd 0.06135, speed 4.5, surge 4.5, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| wave 6 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.3001, height 0.15, pitch -0.05004, prop_port_cmd 51.19, prop_stbd_cmd 51.19, rake_port_cmd 0.04963, rake_stbd_cmd 0.04963, speed 6, surge 5.992, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |

| B2 trim that fails | iterate | pitch rad | rake rad | prop rad/s | front foil depth m | elevator depth m | largest row / tolerance | health (surface lines) |
|---|---|---|---|---|---|---|---|---|
| image 3 m/s | 0 | 0 | 0 | 30.33 | 0.139 | 0.129 | 5.31e+04 | - |
| image 3 m/s | 1 | 0.08115 | 0.1726 | 35.58 | 0.0637 | 0.119 | 3.63e+03 | - |
| image 3 m/s | 2 | 0.103 | 0.1435 | 33.75 | 0.043 | 0.116 | 1.74e+03 | - |
| image 3 m/s | 3 | 0.1329 | 0.1297 | 34.33 | 0.0147 | 0.111 | 7.02e+03 | front_foil is shallower than 0.25 chord |
| image 3 m/s | 4 | 0.1212 | 0.1354 | 33.88 | 0.0258 | 0.113 | 2.75e+03 | front_foil is shallower than 0.25 chord |
| image 3 m/s | 5 | 0.1078 | 0.142 | 33.69 | 0.0386 | 0.115 | 1.52e+03 | - |
| image 3 m/s | 6 | 1.054 | -0.3159 | 55.29 | -0.809 | -0.114 | 4.68e+04 | lifting foil front_foil, elevator_stbd, elevator_port cuts t; front_foil, elevator_stbd, elevator_port is shallower than 0 |
| image 3 m/s | 7 | 1.046 | -0.5733 | 70.01 | -0.802 | -0.111 | 2.29e+04 | lifting foil front_foil cuts the surface; front_foil is shallower than 0.25 chord |
| wave 3 m/s | 0 | 0 | 0 | 30.33 | 0.139 | 0.129 | 5.47e+04 | - |
| wave 3 m/s | 1 | 0.09659 | 0.1419 | 37.89 | 0.0491 | 0.117 | 7.74e+03 | - |
| wave 3 m/s | 2 | 0.2487 | -0.06945 | 36.97 | -0.0964 | 0.0918 | 7.59e+04 | lifting foil front_foil cuts the surface; front_foil is shallower than 0.25 chord |
| wave 3 m/s | 3 | 1.184 | -0.4017 | 108.5 | -0.894 | -0.153 | 9.48e+04 | lifting foil front_foil, elevator_stbd, elevator_port cuts t; front_foil, elevator_stbd, elevator_port is shallower than 0 |

| B2 check (image, 3 m/s, lower height pin) | result | pitch rad | front foil depth m |
|---|---|---|---|
| image 3 m/s height 0.05 m | trimmed | 0.07242 | 0.172 |
| image 3 m/s height 0.1 m | trimmed | 0.07906 | 0.116 |

3 m/s is outside the MiniPOC speed_range_ms (4.5, 8). The iterates of the failed trims (table above, full text and health lines in the json): with the height pinned at 0.15 m the trim needs a pitch near 0.11 rad, which puts the front foil within 1.5 to 6.4 cm of the plane (SHALLOW_PART: under 0.25 chord, 2.7 cm). The rows do not fall below their tolerances, and one Newton step then runs away to a pitch near 1.05 rad with the front foil out of the water (image), or to 0.25 then 1.18 rad and a rake of -50.8 rad (wave). With the height pinned at 0.10 or 0.05 m the same trim converges with the front foil 0.12 or 0.17 m deep. Cause shown by this run: a Newton run-away into a shallow, then dry, front foil with the height pinned at 0.15 m. The trim code is not changed. The message 'looks like degrees' on a diverged iterate was misleading; the final fix wave changed it to 'the trim diverged: the iterate has <key>=<value> rad'.

| B1 | roll pole (largest p share) 1/s | imag rad/s | p share | largest roll-angle share: eigenvalue | spectrum |
|---|---|---|---|---|---|
| MiniPOC none | -11.01 | 0 | 0.696 | 0.6512 (share 0.585) | -38.2; -32.1; -24.8; -22.3; -11; -1.72; 0.722; 0.651 |
| MiniPOC wave | -22.41 | 0 | 0.903 | 0.2939 (share 0.374) | -28.8; -23.3; -22.4; -5.83 3.36i; -5.83 -3.36i; -2.43; 1.15; -0.0661; 0.294 |
| boat none | -3.54 | 0 | 0.863 | 1.483 (share 0.221) | -20; -19.3; -0.115 1.11i; -0.115 -1.11i; 1.48; -3.54; -8.1; -8.38 |
| boat wave | -4.762 | 2.895 | 0.533 | -1.746 (share 0.141) | -17.1; -8.18; -0.219 1.96i; -0.219 -1.96i; -0.0118; 1.13; -1.75; -4.76 2.89i; -4.76 -2.89i |

| B3 surface | foil or whole craft | d lift / d height N/m |
|---|---|---|
| image | elevator_port | -35.24 |
| image | elevator_stbd | -36.26 |
| image | front_foil | -133.3 |
| wave | elevator_port | -19.59 |
| wave | elevator_stbd | -20.63 |
| wave | front_foil | -162.1 |
| image | whole craft, captive body Fz (flow) | 87.96 |
| wave | whole craft, captive body Fz (flow) | 86.56 |
| wave | Jacobian column flight.height (Fx, Fy, Fz, Mx, My, Mz) | 98.2, 0.9748, 117.1, -0.447, -55.76, 0.2337 |

Captive dFz / dheight by part (body Fz, N/m; struts in it):

| part | image | wave |
|---|---|---|
| elevator_port | 35.17 | 19.55 |
| elevator_stbd | 36.19 | 20.59 |
| front_foil | 133.3 | 162.1 |
| front_strut_port | -56.54 | -56.06 |
| front_strut_stbd | -57.72 | -57.23 |
| pod_port | 0 | 0 |
| pod_stbd | 0 | 0 |
| rudder_port | -1.213 | -1.196 |
| rudder_stbd | -1.215 | -1.198 |
| sum | 87.96 | 86.56 |

Column flight.height of the Jacobian (wave), split as `linearize` makes it (Fx, Fy, Fz, Mx, My, Mz):

| part of the column | values |
|---|---|
| column | 98.2, 0.9748, 117.1, -0.447, -55.76, 0.2337 |
| held_statics | 1.463, 0, 29.21, -0.009387, -16.43, 0.0004701 |
| terms | 4.377, 0, -0.2192, -8.186e-05, -2.611, -0.001634 |
| flow | 92.36, 0.9748, 88.14, -0.4375, -36.72, 0.2349 |

Like with like: the flow part Fz 88.14 N/m against the captive Fz 86.56 N/m (+1.8 %; settled marches against a straight wake). The held statics (the clipped buoyancy, rho g A_wp of the struts) give 29.21 N/m, the terms (strut drag at the waterline, pods, propellers) -0.2192 N/m.
