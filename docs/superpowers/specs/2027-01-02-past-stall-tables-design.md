# Lift and drag past stall (short design, 2027-01-02)

Status: approved by Denis on 2027-01-02, with one change that he asked for: the drag is read by the
incidence everywhere, not only past stall. Built. Section 7 (2027-01-02, approved by Denis the same day)
replaces points 2 and 3 of section 2 and adds the flap.

## 1. Why

Two faults, measured on 2027-01-02.

**Fault 1: the drag near stall is too low. The stall correction of the same day made it worse.** The
solver reads the drag by the lift coefficient. The correction lowers the lift but leaves the drag curve,
so the drag is read at a point of the table that is far from stall.

**Fault 2: past stall the drag and the lift are constant.** The drag stops at the value of the
highest lift that was read. The lift stops at the end of the table (20 deg, or less after the correction).

POC main section, flap 0, Re 3 million, drag coefficient:

| Incidence | Before the correction | Now | The table at this angle | `leishman2006` eq. 7.113 |
|---|---|---|---|---|
| 12 deg | 0.021 | 0.017 | 0.021 | not valid here |
| 14 deg | 0.029 | 0.017 | 0.028 | not valid here |
| 20 deg | 0.043 | 0.017 | 0.082 | 0.44 |
| 30 deg | 0.043 | 0.017 | no value | 0.75 |

## 2. The rule

`a0` is the angle of zero lift, `m` the factor of the stall correction (1 if there is none).

1. **Up to stall: the drag gets the same shift as the lift.** `cd_new(a0 + x) = cd(a0 + m x)`. The
   correction says that the flow separates at a smaller angle; the drag of that flow comes with it.
   This is our step. It has no source of its own; the check is section 3.
2. **From 20 deg from `a0`: the fits of `leishman2006`** (eq. 7.109 and 7.113, from measured sections):
   `cl = 1.175 sin 2(a - a0)`, `cd = 1.135 - 1.05 cos 2(a - a0)`. The book gives the lift fit for 20 to
   160 deg and says that past stall the shape of the section has little effect.
3. **Between stall and 20 deg: a straight line** in lift and in drag. A choice, no source.
4. The negative side is the same with the signs turned.

**The read.** At the load of the tables, each section gets one lift curve and one drag curve over the full
range of the incidence. In `lift="coupled"` the two engines read both at the incidence of the strip
(`alpha_e` of part B), below and past stall. There is no switch between two reads. Why: past stall one
lift occurs at two incidences with very different drag, so the lift cannot tell which one applies.

`lift="factors"` has no such incidence. It keeps the read by the lift, and its frozen values do not change.

## 3. First check: NACA 0015, tripped, Re 2 million (`piziali1994` figure 17, read by eye, +-0.01 in drag)

| Incidence | Lift: measured / now / rule | Drag: measured / now / rule |
|---|---|---|
| 11 deg | 1.05 / 1.09 / 1.09 | 0.020 / 0.014 / 0.022 |
| 13 deg | 1.16 / 1.16 / 1.16 | 0.033 / 0.014 / 0.038 |
| 15 deg | 0.95 / 1.13 / 1.06 | 0.075 / 0.014 / 0.113 |
| 17 deg | 0.80 / 1.13 / 0.94 | 0.135 / 0.014 / 0.200 |
| 20 deg | 0.75 / 1.13 / 0.76 | 0.230 / 0.014 / 0.331 |
| rms error, 14 to 20 deg | 0.30 now, 0.10 rule | 0.139 now, 0.067 rule |

**Correction (after the build):** this table used the measured highest lift, 1.16. The built rule gives 1.30 for this
section, so its errors are larger: `docs/validation/dynamic_stall.md`.

This is not a blind test: the plot was seen before the line between stall and 20 deg was chosen. No number was
fitted to it.

## 4. Limits

- Between stall and 20 deg the line gives too much drag on this section. Cost if wrong: a foil just past
  stall brakes the boat too much. Today it brakes far too little.
- A section that stalls near or past 20 deg (a flap at a negative angle) has no room for the line. The build must set a rule
  for it, with a test.
- The flap past stall: the fits have no flap. Only `a0` moves with the flap.
- A foil with a low aspect ratio (rudders) has less drag at 90 deg than a section. Not in this rule.
- The hinge load and the cavitation limits also read by the lift coefficient. They are not changed here.
- Reverse flow (past 160 deg) keeps the value of 160 deg.
- The pitching moment past stall (eq. 7.112) is not in this step.

## 5. Checks before a merge

1. Section 3 again with the built code, and a second measured section if the corpus has one.
2. Trims of the boats. The lift and the incidence of a strip do not agree exactly after two passes, so a small
   change of drag in normal flight is possible. Measure it.
3. POC step time in 1 m waves below 12.5 ms at 99 %.
4. The 45 failure flights with `mpc`, the landings and the turn with a yaw driven to its end.
5. Reference and GPU engine agree. Whole test tier one time.

## 6. Then

The stall delay (`2027-01-01-stall-delay-design.md`, stage 2) acts on these steady curves. So this step is first.

## 7. The second form of the rule (approved by Denis, 2027-01-02)

More measured sections showed two faults of section 2: the end of the line at 20 deg does not follow the stall
angle of the section, and in separated flow the incidence of the chord counts, not the incidence from zero lift.

1. **Full separation is at 1.4 times the stall incidence**, the two from zero lift (`SEPARATED_AT`). The
   line goes from stall to there, and is at least 5 deg long. **Our own fit, no published source:** 1.40 on the
   NACA 0009, 1.36 on the 0015, 1.43 on the 4412, 1.46 on the 4418.
2. **The fits of `leishman2006` read the incidence of the chord.**
3. **Flap, drag:** the chord line from the nose to the trailing edge, turned by the flap:
   `turn = atan2(E sin d, 1 - E + E cos d)`, with `E` the chord of the flap and `d` its angle.
4. **Flap, lift:** `5.1 sin(turn) cos 2(alpha - 38.8 deg)` is added. **Our own fit to one section:** the sealed
   flap of 36 % chord on the S809 (Ramsay, Janiszewska and Gregorek, NREL, July 1996, appendix B; not in the corpus). The size is from
   flap angles to 20 deg, the phase from -45 deg. The turned chord alone gives about half of the
   measured lift of the flap. An angle shift of any size has the wrong sign past 45 deg.

Choices with no source: the least length of 5 deg, `sin(turn)` as the scale for another flap chord, and the same flap term for
each section. Cost if wrong: a stalled flap has too much or too little control.

**What the flap term misses** (rms of the change of lift against flap 0, incidence above 20 deg, flap to 20 deg): 0.05 on
the sealed flap (fitted), 0.06 on the flap with a gap (not fitted), 0.17 on the spoiler flap (not fitted; its nose goes into
the flow). At -45 deg the size is too large: 3.2 fits there. The boats use -9 to +20 deg.

**Results of the checks of section 5** (details in `docs/validation/dynamic_stall.md`): trims within 0.5 % in propeller speed; POC step
in 1 m waves median 3.29 -> 3.40 ms, 99 % below 5.6 ms (limit 12.5 ms); 45 failure flights, none ends early, largest
change 0.004 g; the two engines agree in the tests.

**Open:** the highest lift of the tables (S809: 1.29 against 1.04 measured; NACA 4415: stall at 13.5 deg against 18 deg in
most runs) is now the largest error near stall.
