# The highest lift of the section tables against tests

Made by `scripts/highest_lift_record.py`; do not edit by hand. The rule and its limits:
`docs/superpowers/specs/2027-01-02-highest-lift-low-re-design.md`.

- Table: the sweep of the table maker (NeuralFoil), as made.
- Before: corrected at each Reynolds number, with the chart held below 3 million.
- Now: below 9 million, the scale of 9 million; half of it in the angle, half in a
  bend.

The measured values were read by eye from plots. The point 9 million was selected with
these same tests, so they are not fully independent.

## Highest lift, computed / measured (mean / rms of the error)

| Test | Points | Table | Before | Now |
|---|---|---|---|---|
| `loftin1949`, Re 0.7 to 1 million | 22 | 1.22 / 0.226 | 1.17 / 0.202 | 1.04 / 0.066 |
| `loftin1949`, Re 1.5 to 2 million | 22 | 1.21 / 0.222 | 1.07 / 0.106 | 1.04 / 0.074 |
| `loftin1949`, Re 3 million | 11 | 1.18 / 0.195 | 0.98 / 0.054 | 1.01 / 0.078 |
| `loftin1949`, Re 6 to 9 million | 22 | 1.15 / 0.158 | 0.98 / 0.046 | 0.98 / 0.045 |
| Other laboratories, Re 0.25 to 1.95 million | 27 | 1.19 / 0.236 | 1.13 / 0.199 | 0.99 / 0.101 |

## Stall angle, computed less measured, other laboratories

| | Table | Before | Now |
|---|---|---|---|
| Mean, deg | +0.5 | -0.6 | -1.0 |
| Rms, deg | 2.8 | 3.3 | 3.0 |

## The lift up to the stall, computed less measured (rms / mean of the error)

Measured curves of `scripts/lift_curves.py`; the angles are from zero lift. "All in the
angle": the same scale as now, with no bend. The two halves were selected with these
curves.

| Curves | Count | Table | All in the angle | Now |
|---|---|---|---|---|
| Re 0.5 to 1 million | 9 | 0.171 / +0.164 | 0.099 / +0.067 | 0.070 / +0.042 |
| Re 3 million | 3 | 0.091 / +0.079 | 0.051 / +0.017 | 0.047 / -0.023 |
| Re 6 and 9 million | 6 | 0.096 / +0.085 | 0.044 / +0.030 | 0.040 / -0.014 |
| S809, Re 1 million | 1 | 0.153 / +0.133 | 0.070 / +0.062 | 0.058 / +0.044 |
| All | 19 | 0.143 / +0.128 | 0.080 / +0.049 | 0.060 / +0.017 |

## Other laboratories, each test

| Section | Re, million | Source | Measured | Table | Before | Now |
|---|---|---|---|---|---|---|
| 0012 | 0.36 | `sheldahl1981` | 0.96 at 11.5 deg | 1.21 at 14 deg | 1.21 at 14 deg | 1.03 at 13 deg |
| 0012 | 0.7 | `sheldahl1981` | 1.01 at 11.5 deg | 1.32 at 15 deg | 1.32 at 15 deg | 1.11 at 14 deg |
| 0012 | 0.86 | `sheldahl1981` | 1.13 at 13 deg | 1.36 at 15.5 deg | 1.36 at 15.5 deg | 1.15 at 14 deg |
| 0012 | 1.76 | `sheldahl1981` | 1.33 at 14.2 deg | 1.54 at 17 deg | 1.43 at 16 deg | 1.31 at 15.5 deg |
| 0015 | 0.36 | `sheldahl1981` | 1.07 at 13.5 deg | 1.26 at 16.5 deg | 1.26 at 16.5 deg | 1.05 at 15 deg |
| 0015 | 0.49 | `sheldahl1981` | 1.13 at 14 deg | 1.29 at 16 deg | 1.29 at 16 deg | 1.07 at 15 deg |
| 0015 | 0.69 | `sheldahl1981` | 1.14 at 14.5 deg | 1.35 at 16 deg | 1.30 at 15.5 deg | 1.12 at 15 deg |
| 0015 | 1.95 | `piziali1994` | 1.10 at 12.8 deg | 1.59 at 18.5 deg | 1.30 at 15 deg | 1.32 at 16.5 deg |
| 0015 | 1.95 | `piziali1994`, tripped | 1.16 at 12.8 deg | 1.60 at 18.5 deg | 1.30 at 15 deg | 1.33 at 16.5 deg |
| 0020 | 0.29 | `simonet2024a` | 1.05 | 1.26 at 20 deg | 1.15 at 18.5 deg | 0.99 at 18 deg |
| 4409 | 0.25 | `ostowari1985` | 1.28 at 16 deg | 1.41 at 12.5 deg | 1.41 at 12.5 deg | 1.23 at 11.5 deg |
| 4409 | 0.5 | `ostowari1985` | 1.30 at 15.5 deg | 1.45 at 14 deg | 1.45 at 14 deg | 1.27 at 13 deg |
| 4412 | 0.25 | `ostowari1985` | 1.35 at 17 deg | 1.45 at 17 deg | 1.45 at 17 deg | 1.26 at 15.5 deg |
| 4412 | 0.5 | `ostowari1985` | 1.34 at 17 deg | 1.50 at 14.5 deg | 1.50 at 14.5 deg | 1.30 at 13.5 deg |
| 4412 | 1 | `ostowari1985` | 1.33 at 17 deg | 1.64 at 16 deg | 1.59 at 15.5 deg | 1.42 at 14.5 deg |
| 4412 | 0.55 | `kermeen1956` | 1.40 at 15 deg | 1.52 at 15 deg | 1.52 at 15 deg | 1.32 at 13.5 deg |
| 4412 | 0.8 | `kermeen1956` | 1.38 at 15 deg | 1.59 at 15.5 deg | 1.59 at 15.5 deg | 1.38 at 14 deg |
| 4415 | 0.25 | `ostowari1985` | 1.43 at 19 deg | 1.45 at 20 deg | 1.39 at 19 deg | 1.21 at 18 deg |
| 4415 | 0.5 | `ostowari1985` | 1.42 at 17 deg | 1.53 at 15.5 deg | 1.39 at 14 deg | 1.27 at 14 deg |
| 4415 | 0.75 | `ostowari1985` | 1.40 at 18 deg | 1.60 at 16 deg | 1.39 at 13.5 deg | 1.33 at 14.5 deg |
| 4415 | 1 | `ostowari1985` | 1.33 at 13.5 deg | 1.65 at 16.5 deg | 1.39 at 13.5 deg | 1.37 at 15 deg |
| 4418 | 0.25 | `ostowari1985` | 1.50 at 18 deg | 1.46 at 13.5 deg | 1.26 at 11.5 deg | 1.15 at 11.5 deg |
| 4418 | 0.5 | `ostowari1985` | 1.46 at 19 deg | 1.52 at 15.5 deg | 1.26 at 12 deg | 1.20 at 13.5 deg |
| 4418 | 1 | `ostowari1985` | 1.40 at 20 deg | 1.62 at 17 deg | 1.26 at 12.5 deg | 1.28 at 15 deg |
| S809 | 1 | `ramsay1996` | 1.04 at 15 deg | 1.29 at 16.5 deg | 1.29 at 16.5 deg | 1.14 at 15.5 deg |
| 66-012 | 0.89 | `kermeen1956a` | 0.75 | 1.08 at 12 deg | 1.08 at 12 deg | 0.80 at 10.5 deg |
| 66-012 | 1.19 | `kermeen1956a` | 0.75 | 1.17 at 13.5 deg | 1.17 at 13.5 deg | 0.87 at 11.5 deg |
