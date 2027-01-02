# Highest lift of the section tables below 9 million (design, 2027-01-02)

Status: approved by Denis and built on 2027-01-02 (section 9). **Section 10 changes the form of the
correction** (approved by Denis on 2027-01-02). It changes ruling 3 of
`2027-01-02-section-stall-correction-design.md` (below: "the first design").

## 1. Intent

The first design brings the highest lift of a table to `roskam2004` eq. 8.3. Its Reynolds chart
(Fig. 8.7) ends at 3 million. Below that, the chart value is held. So at low Reynolds number the
table keeps too much lift. The MiniPOC and the SiFly fly there, and the POC at low speed.

Goals:
- A better highest lift from 0.25 to 9 million, for each section, with no setting.
- No change at 9 million or more.

Not goals: the stall delay, air, control work, a new table tool.

## 2. What was measured

The highest lift was compared with two sets of tests. Most values were read by eye from plots
(error about 0.01 to 0.02).

- **NACA TN 1945** (Loftin and Smith, 1949): 11 of its 15 sections, Re 0.7 to 9 million, smooth.
  The other 4 had no shape file here.
- **Other laboratories**: 27 points, 9 sections, Re 0.25 to 1.95 million (`sheldahl1981`,
  `ostowari1985`, `piziali1994`, `kermeen1956`, `kermeen1956a`, `ramsay1996`, and de Paula in
  `simonet2024a`).

On TN 1945 the table is too high by nearly the same factor at each Reynolds number: 1.22, 1.22,
1.18 and 1.15 from low to high. So the table has the correct trend with Reynolds number. Only its
level is wrong.

Computed / measured highest lift, rms of the error:

| Set | Table | Now | R586 chart | Hold at 3 M | Hold at 6 M | **Hold at 9 M** | All / 1.22 |
|---|---|---|---|---|---|---|---|
| TN 1945, Re 0.7 to 1 | 0.227 | 0.203 | 0.111 | 0.082 | 0.069 | **0.067** | 0.049 |
| TN 1945, Re 1.5 to 2 | 0.222 | 0.106 | 0.084 | 0.059 | 0.065 | **0.075** | 0.046 |
| TN 1945, Re 3 | 0.195 | 0.054 | 0.058 | 0.055 | 0.066 | **0.078** | 0.070 |
| TN 1945, Re 6 to 9 | 0.158 | 0.046 | 0.046 | 0.046 | 0.046 | **0.044** | 0.076 |
| Other laboratories, 27 points | 0.236 | 0.199 | 0.152 | 0.133 | 0.111 | **0.098** | 0.111 |
| Mean ratio, other laboratories | 1.20 | 1.13 | 0.90 | 0.97 | 0.97 | **0.99** | 0.98 |

"R586 chart" is the scale-effect chart of NACA Report 586 (Fig. 44), joined at 3 million. The hold
point was selected with these same tests, so the last columns are not fully independent.

**Stall angle: no gain.** Computed less measured:

| Set | Table | Now | Hold at 9 M |
|---|---|---|---|
| TN 1945, 4 sections, mean / rms | +2.7 / 3.5 deg | 0.0 / 1.7 deg | -0.2 / 1.7 deg |
| Other laboratories, mean / rms | +1.0 / 3.1 deg | -0.3 / 3.1 deg | -2.1 / 3.6 deg |

On the tests of other laboratories the stall comes 2 deg too early in the mean.

**Flap.** The factor of flap 0 was compared on two sections with a flap:

- NACA 23012, plain flap of 20 % chord, -20 to +20 deg, Re 8.4 million (`abbott1938`): rms error
  0.093 with the table, 0.042 corrected. The gain is 0.0270 per degree measured, 0.0276 corrected.
  This is the present rule at high Re. It supports ruling 6 of the first design.
- S809, sealed flap of 36 % chord, Re 1 million (`ramsay1996`):

| Flap, deg | Measured | Now | Hold at 9 M |
|---|---|---|---|
| -20 | 0.56 | 0.56 | 0.49 |
| -10 | 0.85 | 1.00 | 0.87 |
| -5 | 0.95 | 1.15 | 1.01 |
| 0 | 1.02 | 1.29 | 1.14 |
| 5 | 1.12 | 1.40 | 1.23 |

**Our sections** (tripped, flap 0). There is no test of them.

| Section | Re, million | Now | New | Stall angle now -> new, deg |
|---|---|---|---|---|
| MiniPOC front, YAN v6 | 0.5 | 1.37 | 1.16 | 13.4 -> 10.7 |
| MiniPOC front, YAN v6 | 1.0 | 1.37 | 1.28 | 12.3 -> 11.2 |
| MiniPOC elevator | 0.62 | 1.29 | 1.11 | 14.4 -> 12.1 |
| E837 (SiFly) | 1.0 | 1.13 | 1.07 | 15.8 -> 15.0 |
| NACA 0016 | 2.1 | 1.26 | 1.30 | 16.4 -> 17.0 |
| NACA 0018 | 2.1 | 1.18 | 1.24 | 16.5 -> 17.2 |
| `RudderSec` | 0.88 | 0.83 | 0.77 | 11.5 -> 10.7 |
| POC strut | 4 | 1.24 | 1.15 | 17.5 -> 16.3 |
| POC main | 4 | 1.53 | 1.52 | 14.5 -> 14.3 |
| POC front | 2 | 1.43 | 1.40 | 13.6 -> 13.2 |
| POC main | 10, 20 | 1.64, 1.72 | no change | no change |

The MiniPOC changes most. The POC foils change by 2 % or less.

## 3. The rule

For each section, each transition setting and each side, at flap 0:

    m9 = max(1, highest lift of the tool at Re 9 million / eq. 8.3 at Re 9 million)

- Below 9 million: `m = m9`.
- At 9 million or more: `m` of the first design, from eq. 8.3 at that Reynolds number.

The two agree at 9 million. The shift of the curve, the flap rule and the curve past stall do not
change. 9 million is the base Reynolds number of the chart (Fig. 8.4), and the 39 sections of
Roskam Table 8.1 check the rule there.

## 4. Approaches

- **A. Hold the factor of 9 million (recommended).** Lowest error on the other laboratories.
  **No published source**: it is our own rule, from the comparison of section 2.
- **B. The chart of NACA Report 586.** It is published. But it is from a tunnel with much
  turbulence, and it is too low on symmetric sections: NACA 0012 at 0.7 million gives 0.89, and the
  tests give 1.01 to 1.06. Error 0.152 on the other laboratories.
- **C. One factor 1/1.22 for all.** Best on TN 1945. But the first design found two times the
  scatter on the 39 sections (0.12 against 0.06), and it has no source.
- **D. No change.** The highest lift stays 13 % too high in the mean below 2 million.

## 5. How the factor gets to the simulator

Many tables end below 9 million (MiniPOC front: 1.05 million), and the simulator does not have the
tool. So it needs a value that the kept tables do not hold.

- **A. A small kept record for each section (recommended):** the highest and the lowest lift of the
  tool at 9 million, flap 0, for the two settings. `scripts/make_tables.py` makes it. The kept
  tables stay, and the slow hinge part does not run again. **Each computer must run the maker one
  time.** A missing record stops the build with the command to run, as a missing table does.
- **B. New fields in the table.** One record, but each table must be made again, with its hinge part.

## 6. Rulings, with the cost if wrong

1. **The factor is constant below 9 million.** Checked from 0.25 to 9 million. Our tables go down to
   0.016 million, where there is no test. Cost: not known there; the loads at that speed are small.
2. **From 3 to 9 million the new rule replaces the chart too.** One rule, no step at 3 million.
   Cost: at 3 million the rms error on TN 1945 goes from 0.054 to 0.078.
3. **The stall angle gets no correction of its own.** Cost: about 2 deg early at low Re.
4. **Thick cambered sections get too low:** NACA 4418 is 16 % low in the mean, 4415 7 % low. Cost: a
   section of this type stalls too early.
5. **A table that can be too low gets lower:** `RudderSec` and the POC strut go down 7 %. Cost: less
   side force at the limit if the table was correct. A test or a CFD result of this section decides.
6. **Smooth section**, as in the first design.

## 7. Gaps in the sources

- The constant factor has no paper behind it. It is an observation on this tool (NeuralFoil
  `xlarge`, n_crit 9), and a new version of the tool needs the comparison again.
- NACA TN 1945 and Report 586 are not in marine-alexandria. TN 1945 must be there before the build,
  because the rule stands on it.

## 8. Checks for the build

1. The ratios of section 2 come out again in `docs/validation/lift.md`, from a script.
2. At 9 million or more each corrected table is the same as now.
3. The 39 sections at 9 million: no change.
4. Trim of each boat at its normal speeds, and the MiniPOC turn flights, before and after. The
   change is reported.
5. POC step time: no change is expected (the work is at build).
6. A build with no record stops with the command to run. `STALL_RULE_VERSION` goes to 4.

## 9. Result of the build (2027-01-02)

- Check 1: the ratios come out again. They are on a page of their own, `docs/validation/highest_lift.md`,
  made by `scripts/highest_lift_record.py`, and not in `lift.md`: that page is made in another
  environment.
- Checks 2 and 3: at 9, 12 and 20 million the corrected lift of 7 NACA sections is equal to the last bit.
  The rule does not change a table there, so the 39 sections were not calculated again.
- Check 4: `docs/validation/dynamic_stall.md`. Trims and the POC and SiFly flights are nearly the same. The
  MiniPOC loses control in a turn from 18 deg/s. With the first rule it does not below 22 deg/s.
- Check 5: the POC step time was not measured. The change is in the build only.
- Check 6: done. Each store needs one run of the table maker for the new record.

## 10. The form of the correction: half in the angle, half in a bend (2027-01-02)

**Why.** Sections 1 to 9 put all of the factor `m` in the angle. With the larger `m` at low Reynolds
number, the stall then came 2.4 deg too early on the tests of other laboratories, and the MiniPOC lost
control in a turn from 18 deg/s.

**The rule.** `m` of section 3 does not change. It has two equal parts, `t = b = sqrt(m)`:

    shifted(a0 + x) = cl(a0 + t x) / t
    cl_new(a0 + x)  = shifted * (1 - (1 - 1/b) * shifted / top of shifted)

- The highest lift is the same as in section 3.
- The stall angle from zero lift is `t` times smaller, not `m` times.
- The lift before the stall is smaller. The slope at zero lift stays.
- The drag gets the shift `t`.

**Measured lift curves** (19 curves, NACA 0012, 4412, 4415 and S809; error of the lift up to the stall,
rms): all in the angle 0.080, now 0.060. At Re 0.5 to 1 million: 0.099 and 0.070. The page
`docs/validation/highest_lift.md` has each group.

**Stall angle, other laboratories:** mean error -2.4 deg before, -1.0 deg now.

**Rulings, with the cost if wrong**

1. **One half, and a bend that is linear in the lift.** No paper has them. They were selected with the same
   curves that check them. Cost: the stall angle and the lift before the stall are not known better than
   about 2 to 3 deg and 0.06.
2. **The form holds at each Reynolds number, also at 9 million or more.** One rule, no step at 9 million. This
   drops the goal "no change at 9 million or more": there the highest lift stays, and the curve changes.
   At 6 and 9 million the error is 0.040, before 0.044. Cost: small changes of the POC.
3. **The stall of symmetric sections gets later.** On the NACA 0012 and 0015 of `sheldahl1981` and
   `piziali1994` the mean error of the stall angle goes up by about 1.3 deg. Cost: a strut stalls too late.

**Error found in the build: the two sides of a symmetric section had different factors.** The sweep of a
table goes from -16 to +20 deg. At high Reynolds number the tool stalls past -16 deg, so the last point of
the sweep was read as the highest lift of the lower side. On the POC strut the factor was 1.07 for one side
and 1.00 for the other. The first design had this error too; with no bend it changed the lift near stall
only. With the bend, a strip of the POC front foil had 1.63 N more on one side (limit of the test: 1.0 N).

Repair: the small record of section 5 now holds the highest and the lowest lift of the tool at **each**
Reynolds node of the table, and at 9 million, from a sweep of -24 to +24 deg. Each section of our boats
stalls inside it on the two sides, to 30 million. The difference is now 0.81 N. The record is one for each
table, and one run of the maker adds it to all the tables of a store.

What stays: the table has no lift past -16 deg, so there the corrected lift of the lower side is held. A
symmetric strut at high Reynolds number still has different stalls on its two sides, past about 15 deg. The
repair of that is a table with a wider sweep: all tables must then be made again.

**Gap.** At Re 0.5 to 1 million the measured slope at zero lift is 10 to 20 % below that of the tool. No
rule here corrects the slope.

Corpus search on this gap (2027-01-02). `grumman1984` eqs. 3.3.1.1-1 gives, for a smooth section below 3 million,
slope / slope at high Re = 0.874 + 0.042 Re (Re in millions), precision 5 %: 0.92 at 1 million. Its data are
mainly those of `loftin1949`, so it is not independent of our curves, and they start at 0.7 million. On 11
sections the tool itself loses 2 % in the mean from 6 to 1 million. So about 6 % is missing at 1 million, near the
precision of the tests. Other laboratories do not show the loss (`sheldahl1981` NACA 0012, `chellini2026`). So
the slope is not corrected. A flight log of the MiniPOC in steady flight would test it.
