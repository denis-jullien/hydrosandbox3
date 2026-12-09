# Free surface: validation record (stage 5)

Made by `scripts/validate_free_surface.py` from `docs/validation/free_surface.json`.
Do not edit: run the script with `--page`. The bands are those of the global
constraints of the stage 5 plan; a band that fails stays as it is.

## S1: step time on the final tree (gate 4 ms on "wave")

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 50.09 s.

| case | median ms | commit | tree | load before |
|---|---|---|---|---|
| image factors | 3.932 | 5ca56b9 | tracked files changed: docs/validation/lift.json, docs/validation/lift.md, scripts/validate_lift.py, tests/data/crafts/wadlin_ar10.py, tests/validation/test_lift_record.py; 2 new file(s); src/ as the commit | 2.42 |
| none factors | 2.528 | 5ca56b9 | tracked files changed: docs/validation/lift.json, docs/validation/lift.md, scripts/validate_lift.py, tests/data/crafts/wadlin_ar10.py, tests/validation/test_lift_record.py; 2 new file(s); src/ as the commit | 2.67 |
| wave coupled | 5.348 | 5ca56b9 | tracked files changed: docs/validation/lift.json, docs/validation/lift.md, scripts/validate_lift.py, tests/data/crafts/wadlin_ar10.py, tests/validation/test_lift_record.py; 2 new file(s); src/ as the commit | 1.93 |
| wave factors | 4.247 | 5ca56b9 | tracked files changed: docs/validation/lift.json, docs/validation/lift.md, scripts/validate_lift.py, tests/data/crafts/wadlin_ar10.py, tests/validation/test_lift_record.py; 2 new file(s); src/ as the commit | 2.2 |

Gate: 4.0 ms on "wave factors". Owner ruling 2026-12-09 'Recover time, keep results': the wave part stays as built; S1/S2 is recorded as MISSED; 'wave + factors <= 4 ms' is the target of the kernel split and fusion work after stage 5.

## W2: the wave table against the direct kernel (task 9, no run here)

2000 craft pairs: worst 0.00058, p99 0.000284, 0 above the band 0.001: PASS. Source: task 9 of the stage 5 plan (commit 4778ae0, `scripts/make_wave_table.py --check-random`, the full table key 0a074182ca53, log ~/claude-scratch/2026-12-08/free-surface/task9/w2-2.log).

Stated limit, the near-track corner: 6 of 1000 pairs above the band, worst 0.0147 (U 2.58 m/s, dx 0.563 m, dy 9.2 mm, depths 1.6 and 2.2 mm); the misses: shallower point 1.0 to 2.4 mm deep, deeper point 6.6 mm or less, |dy|/dx 0.025 or less, U 2.58 to 4.21 m/s; inside SHALLOW_PART: the shallow-part line fires for any part with a mean chord of 9.6 mm or more at that depth (every foil of a craft is far larger); controller ruling of task 9.

## W5: walree1999 Table 5.2, C_Zr = wave / image (band 1 %)

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 16.13 s.

| Fn_c | mesh | pitch deg | C_Zr | walree | error | C_Xr | walree C_Xr | band |
|---|---|---|---|---|---|---|---|---|
| 1.6 | 8x16 | 3 | 0.9144 | 0.885 | +3.32 % | 1.118 | -1.184 | yes |
| 1.6 | 8x16 | 1.5 | 0.9116 | 0.885 | +3.01 % | 1.112 | -1.184 | record |
| 1.6 | 8x16 | 6 | 0.9199 | 0.885 | +3.95 % | 1.13 | -1.184 | record |
| 1.6 | 12x32 | 3 | 0.9158 | 0.885 | +3.48 % | 1.115 | -1.184 | record |
| 1.6 | 8x16 | 3 | 0.8912 | 0.885 | +0.70 % | 1.197 | -1.184 | record, no clamp of k0 |
| 3.2 | 8x16 | 3 | 0.9506 | 0.957 | -0.67 % | 1.064 | -1.066 | yes |
| 3.2 | 8x16 | 1.5 | 0.9498 | 0.957 | -0.75 % | 1.062 | -1.066 | record |
| 3.2 | 8x16 | 6 | 0.9521 | 0.957 | -0.51 % | 1.068 | -1.066 | record |
| 3.2 | 12x32 | 3 | 0.9505 | 0.957 | -0.68 % | 1.064 | -1.066 | record |
| 6.4 | 8x16 | 3 | 0.9873 | 0.991 | -0.37 % | 1.016 | -1.013 | yes |
| 6.4 | 8x16 | 1.5 | 0.9873 | 0.991 | -0.37 % | 1.016 | -1.013 | record |
| 6.4 | 8x16 | 6 | 0.9873 | 0.991 | -0.37 % | 1.017 | -1.013 | record |
| 6.4 | 12x32 | 3 | 0.9873 | 0.991 | -0.38 % | 1.016 | -1.013 | record |

Worst banded C_Zr error 3.32 %: FAIL.

Health lines: wave part: 128 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5); wave part: 25600 table reads were outside the range of the wave table and were read at its end (free-surface design 5.5); wave part: the horizontal speed is below wave_min_speed_ms=2.21183 m/s; k0 uses that speed (plan ruling P4); wave part: the horizontal speed is below wave_min_speed_ms=2.24668 m/s; k0 uses that speed (plan ruling P4).

## M1: wadlin1955 Fig. 15, slope ratio (band 3 % at h/c >= 1)

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 204.5 s.

| fps | h/c | model a2/a1 (to 4.09) | measured | error | to 3.09 | read | band |
|---|---|---|---|---|---|---|---|
| 15 | 0.59 | 0.7856 | 0.7862 | -0.08 % | 0.7938 | blob | record |
| 15 | 1.09 | 0.892 | 0.9237 | -3.43 % | 0.9013 | blob | yes |
| 15 | 2.09 | 0.9658 | 0.9989 | -3.32 % | 0.9759 | on_line | yes |
| 15 | 3.09 | 0.9897 | 0.9707 | +1.95 % | 1 | profile | yes |
| 15 | 4.09 | 1 | 0.9989 | +0.11 % | 1.01 | on_line | record |
| 20 | 0.59 | 0.8005 | 0.7972 | +0.42 % | 0.8079 | blob | record |
| 20 | 1.09 | 0.9015 | 0.9135 | -1.32 % | 0.9098 | blob | yes |
| 20 | 2.09 | 0.9694 | 0.9823 | -1.32 % | 0.9784 | profile | yes |
| 20 | 3.09 | 0.9908 | 0.9924 | -0.16 % | 1 | hidden | yes |
| 20 | 4.09 | 1 | 1.002 | -0.20 % | 1.009 | profile | record |
| 25 | 0.59 | 0.8073 | 0.787 | +2.57 % | 0.8143 | blob | record |
| 25 | 1.09 | 0.9058 | 0.9134 | -0.84 % | 0.9136 | blob | yes |
| 25 | 2.09 | 0.9711 | 0.9848 | -1.39 % | 0.9795 | profile | yes |
| 25 | 3.09 | 0.9914 | 0.9928 | -0.14 % | 1 | hidden | yes |
| 25 | 4.09 | 1 | 1.002 | -0.19 % | 1.009 | profile | record |
| 30 | 0.59 | 0.8108 | 0.7869 | +3.04 % | 0.8176 | blob | record |
| 30 | 1.09 | 0.908 | 0.909 | -0.11 % | 0.9156 | blob | yes |
| 30 | 2.09 | 0.972 | 0.9516 | +2.14 % | 0.9801 | profile | yes |
| 30 | 3.09 | 0.9917 | 0.9868 | +0.50 % | 1 | on_line | yes |
| 30 | 4.09 | 1 | 1.002 | -0.23 % | 1.008 | on_line | record |
| 35 | 0.59 | 0.8129 | 0.8017 | +1.39 % | 0.8195 | blob | record |
| 35 | 1.09 | 0.9093 | 0.9078 | +0.17 % | 0.9167 | blob | yes |
| 35 | 2.09 | 0.9725 | 0.9707 | +0.18 % | 0.9804 | profile | yes |
| 35 | 3.09 | 0.9919 | 0.9872 | +0.48 % | 1 | on_line | yes |
| 35 | 4.09 | 1 | 1.003 | -0.27 % | 1.008 | on_line | record |

Worst banded error 3.43 %: FAIL.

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

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 1309 s.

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

## W3: wave drag, Kutta-Joukowski against wu1953 (record)

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 13.81 s.

| Fn_c | k0 speed m/s | KJ wave drag N | D4 N | D4 + 2 (D2+D3) N | KJ / (D4 + 2 (D2+D3)) | KJ / D4 | image KJ / (D2+D3) |
|---|---|---|---|---|---|---|---|
| 1.6 | 2.212 | 0.05918 | 0.1436 | 0.05974 | 0.9907 | 0.4121 | -0.9698 |
| 1.6 | 1.584 | 0.08596 | 0.1633 | 0.08413 | 1.022 | 0.5262 | -0.9698 |
| 3.2 | 3.169 | 0.1334 | 0.4983 | 0.1343 | 0.9933 | 0.2677 | -0.9698 |
| 6.4 | 6.338 | 0.136 | 1.71 | 0.1369 | 0.9938 | 0.07957 | -0.9698 |

D4 + 2 (D2+D3): eq. (29) taken about the code's image (the image KJ drag is -(D2+D3)); see `w3_wave_drag`.
Self-test: elliptic loading, strips / eq. (63) = 1.00002; D4 at kappa 0.001 / (-2 (D2+D3)) = 1.0003.
Stated limit: wu1953 is a lifting line (no phase along the chord).

## M2: morch1992 tandem, aft foil ratios (record)

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 20.61 s.

| panel | h m | U m/s | forward foil | x/b | C_Lr | measured | C_Dr | measured |
|---|---|---|---|---|---|---|---|---|
| a | 0.1575 | 3.45 | front 0 deg | 0.737 | 0.7683 | 0.532 | 1.339 | 1.287 |
| a | 0.1575 | 3.45 | front 0 deg | 1.47 | 0.8862 | 0.927 | 1.22 | 1.039 |
| a | 0.1575 | 3.45 | front 0 deg | 2.95 | 0.9492 | 1.066 | 1.082 | 0.981 |
| a | 0.1575 | 3.45 | front 0 deg | 4.42 | 0.9598 | 0.829 | 1.048 | 1.345 |
| a | 0.1575 | 3.45 | front 4 deg | 0.737 | 0.4658 | 0.532 | 1.216 | 1.287 |
| a | 0.1575 | 3.45 | front 4 deg | 1.47 | 0.7344 | 0.927 | 1.309 | 1.039 |
| a | 0.1575 | 3.45 | front 4 deg | 2.95 | 0.8623 | 1.066 | 1.12 | 0.981 |
| a | 0.1575 | 3.45 | front 4 deg | 4.42 | 0.8793 | 0.829 | 1.076 | 1.345 |
| b | 0.1575 | 5.167 | front 0 deg | 0.737 | 0.7365 | 0.479 | 1.386 | 1.413 |
| b | 0.1575 | 5.167 | front 0 deg | 1.47 | 0.8125 | 0.641 | 1.328 | 1.303 |
| b | 0.1575 | 5.167 | front 0 deg | 2.95 | 0.9274 | 0.948 | 1.138 | 1.052 |
| b | 0.1575 | 5.167 | front 0 deg | 4.42 | 0.9399 | 1.035 | 1.098 | 1.06 |
| b | 0.1575 | 5.167 | front 4 deg | 0.737 | 0.3983 | 0.479 | 1.164 | 1.413 |
| b | 0.1575 | 5.167 | front 4 deg | 1.47 | 0.5662 | 0.641 | 1.339 | 1.303 |
| b | 0.1575 | 5.167 | front 4 deg | 2.95 | 0.8382 | 0.948 | 1.182 | 1.052 |
| b | 0.1575 | 5.167 | front 4 deg | 4.42 | 0.8611 | 1.035 | 1.127 | 1.06 |
| c | 0.075 | 3.45 | front 0 deg | 0.737 | 0.7957 | 0.572 | 1.3 | 0.996 |
| c | 0.075 | 3.45 | front 0 deg | 1.47 | 0.9747 | 0.949 | 1.096 | 0.786 |
| c | 0.075 | 3.45 | front 0 deg | 2.95 | 1.058 | 1.141 | 0.8825 | 0.751 |
| c | 0.075 | 3.45 | front 0 deg | 4.42 | 1.061 | 0.857 | 0.8634 | 1.038 |
| c | 0.075 | 3.45 | front 4 deg | 0.737 | 0.5295 | 0.572 | 1.251 | 0.996 |
| c | 0.075 | 3.45 | front 4 deg | 1.47 | 0.9412 | 0.949 | 1.137 | 0.786 |
| c | 0.075 | 3.45 | front 4 deg | 2.95 | 1.1 | 1.141 | 0.6525 | 0.751 |
| c | 0.075 | 3.45 | front 4 deg | 4.42 | 1.092 | 0.857 | 0.6453 | 1.038 |
| d | 0.075 | 5.167 | front 0 deg | 0.737 | 0.741 | 0.494 | 1.351 | 1.102 |
| d | 0.075 | 5.167 | front 0 deg | 1.47 | 0.8635 | 0.617 | 1.259 | 0.897 |
| d | 0.075 | 5.167 | front 0 deg | 2.95 | 1.018 | 1.012 | 0.9352 | 0.674 |
| d | 0.075 | 5.167 | front 0 deg | 4.42 | 1.022 | 1.086 | 0.9092 | 0.715 |
| d | 0.075 | 5.167 | front 4 deg | 0.737 | 0.4093 | 0.494 | 1.141 | 1.102 |
| d | 0.075 | 5.167 | front 4 deg | 1.47 | 0.6861 | 0.617 | 1.35 | 0.897 |
| d | 0.075 | 5.167 | front 4 deg | 2.95 | 1.055 | 1.012 | 0.7059 | 0.674 |
| d | 0.075 | 5.167 | front 4 deg | 4.42 | 1.053 | 1.086 | 0.6795 | 0.715 |

## M3: day2019 Moth, immersion 100 / 457 mm (record)

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 5.091 s.

| U m/s | ratio flap 0 | measured | ratio flap 6 | measured | flap increment ratio | measured |
|---|---|---|---|---|---|---|
| 3 | 0.8432 | 0.9472 | 0.832 | 0.7911 | 0.8228 | 0.4884 |
| 3.5 | 0.8621 | 0.986 | 0.8508 | 0.8043 | 0.8415 | 0.4827 |
| 4 | 0.8743 | 1.021 | 0.863 | 0.8167 | 0.8537 | 0.4639 |
| 4.5 | 0.8824 | 1.021 | 0.8712 | 0.8185 | 0.8619 | 0.4831 |

## M4: martinezbarbera2025 kitefoil, shallow / deep C_L (record)

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 28.59 s.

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

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 5.363 s.

| march | steps | largest residual | steps above 1e-5 | iterations |
|---|---|---|---|---|
| heave | 401 | 7.33e-07 | 0 | 5 |
| roll | 401 | 6.68e-07 | 0 | 5 |

## B1 to B3: trims, roll pole, height derivative (record)

Run: commit 5ca56b9, changed 5 tracked file(s), 2026-12-09 10:07, load 2.67, 70.18 s.

| B2 trim | values (rad, m, m/s; prop commands rad/s) | thrust needed N (nan: the propellers are trimmed) |
|---|---|---|
| image 3 m/s | error: TrimFailed: trim failed: the solved rows are not within their tolerance after 8  | - |
| image 4.5 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.06961, height 0.15, pitch -0.01547, prop_port_cmd 40.2, prop_stbd_cmd 40.2, rake_port_cmd 0.06525, rake_stbd_cmd 0.06525, speed 4.5, surge 4.499, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| image 6 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.3049, height 0.15, pitch -0.05084, prop_port_cmd 51.13, prop_stbd_cmd 51.13, rake_port_cmd 0.05059, rake_stbd_cmd 0.05059, speed 6, surge 5.992, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| none 3 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave 0.1748, pitch 0.0583, prop_port_cmd 32.13, prop_stbd_cmd 32.13, rake_port_cmd 0.126, rake_stbd_cmd 0.126, speed 3, surge 2.995, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| none 4.5 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.09441, pitch -0.02098, prop_port_cmd 41.42, prop_stbd_cmd 41.42, rake_port_cmd 0.05878, rake_stbd_cmd 0.05878, speed 4.5, surge 4.499, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| none 6 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.3129, pitch -0.05217, prop_port_cmd 53.06, prop_stbd_cmd 53.06, rake_port_cmd 0.04731, rake_stbd_cmd 0.04731, speed 6, surge 5.992, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| wave 3 m/s | error: TrimFailed: trim failed: trim: angles[rake_stbd.angle]=-50.827 looks like degree | - |
| wave 4.5 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.05651, height 0.15, pitch -0.01256, prop_port_cmd 40.46, prop_stbd_cmd 40.46, rake_port_cmd 0.06135, rake_stbd_cmd 0.06135, speed 4.5, surge 4.5, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |
| wave 6 m/s | flap_port_cmd 0, flap_stbd_cmd 0, heave -0.3001, height 0.15, pitch -0.05004, prop_port_cmd 51.19, prop_stbd_cmd 51.19, rake_port_cmd 0.04963, rake_stbd_cmd 0.04963, speed 6, surge 5.992, yaw_port_cmd 0, yaw_stbd_cmd 0 | nan |

| B1 | roll pole (largest p share) 1/s | imag rad/s | p share | largest roll-angle share: eigenvalue | spectrum |
|---|---|---|---|---|---|
| MiniPOC none | -11.01 | 0 | 0.696 | 0.6512 (share 0.585) | -38.2; -32.1; -24.8; -22.3; -11; -1.72; 0.722; 0.651 |
| MiniPOC wave | -22.41 | 0 | 0.903 | 0.2939 (share 0.374) | -28.8; -23.7; -22.4; -5.83 3.36i; -5.83 -3.36i; -1.62; 0.649; 0.294 |
| boat none | -3.54 | 0 | 0.863 | 1.483 (share 0.221) | -20; -19.3; -0.115 1.11i; -0.115 -1.11i; 1.48; -3.54; -8.1; -8.38 |
| boat wave | -4.762 | 2.895 | 0.533 | -1.746 (share 0.141) | -17.6; -7.79; -4.76 2.89i; -4.76 -2.89i; -0.195 1.27i; -0.195 -1.27i; 1.13; -1.75 |

| B3 surface | foil or whole craft | d lift / d height N/m |
|---|---|---|
| image | elevator_port | -35.24 |
| image | elevator_stbd | -36.26 |
| image | front_foil | -133.3 |
| wave | elevator_port | -19.6 |
| wave | elevator_stbd | -20.64 |
| wave | front_foil | -162.1 |
| image | whole craft, captive body Fz (flow) | 87.96 |
| wave | whole craft, captive body Fz (flow) | 86.58 |
| wave | Jacobian column flight.height (Fx, Fy, Fz, Mx, My, Mz) | 98.2, 0.9776, 117.2, -0.4508, -55.76, 0.2378 |
