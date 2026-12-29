# Cavitation trial: can our CFD give the forces after cavitation starts?

Status: approved by Denis on 2026-12-27 for gate 1 on this computer. Gate 1 is finished (section 9): the mesh rule passes, but the point misses the limits. Gate 2 needs a new approval.
Base: branch `cfd-cloud` (the runner for this computer and for a rented machine).

## 1. Goal

Denis, 2026-12-27: the objective is the forces **after** cavitation starts, from CFD. This needs four steps:

1. **This trial:** compare our CFD with a water tunnel test on lift, drag and moment.
2. Run the sections of the POC over incidence, flap and cavitation number.
3. Add the cavitation number to the section tables of the simulator.
4. Fly the POC to 35 kt and in waves.

Steps 2 to 4 are not in this work. Each needs its own decision. If the trial fails, they do not start.

The cavitation number is `K = (p - p_v) / (0.5 rho U^2)`. The POC has about 1.3 at 25 kt and 0.66 to 0.69 at 35 kt. The MiniPOC at 8 m/s has 3.2.

## 2. The reference: `kermeen1956`

NACA 4412, chord 76.2 mm, in a closed channel 4.67 chords high, 9.14 m/s, Reynolds number 0.8e6. Table IC gives lift, drag and
moment about the quarter chord from wet flow to a full cavity. The values below are read from the scan. The OCR text of the table has
errors (a lost row, rows moved, wrong digits) and must not be used.

| Incidence | K | CL | CD | CM | Lift, part of the wet value |
|---|---|---|---|---|---|
| 4 deg | 5.033 (wet) | 0.788 | 0.0179 | -0.096 | 1 |
| | 0.850 | 0.772 | 0.0208 | -0.098 | 0.98 |
| | 0.661 | 0.708 | 0.0410 | -0.109 | 0.90 |
| | 0.505 | 0.503 | 0.0514 | -0.093 | 0.64 |
| | 0.345 | 0.256 | 0.0453 | -0.055 | 0.32 |
| 8 deg | 5.182 (wet) | 1.102 | 0.0308 | -0.084 | 1 |
| | 1.331 | 1.092 | 0.0731 | -0.106 | 0.99 |
| | 0.971 | 0.966 | 0.1135 | -0.141 | 0.88 |
| | 0.675 | 0.713 | 0.1037 | -0.114 | 0.65 |
| | 0.358 | 0.326 | 0.0659 | -0.047 | 0.30 |

At the K of the POC at 35 kt and 4 deg, lift is thus 10 % lower and drag is more than two times the wet drag.

**Limits of this reference:**

- **The pressure in the cavity is not known well.** K uses the vapour pressure. The report also measured the cavity pressure in other runs.
  For a full cavity it is 28 % above the vapour pressure, which moves K by only about 0.02. For a cavity shorter than the chord the
  difference is large: at 4 deg, K 0.532 becomes 0.379. The report calls these last values approximate. Our CFD sets the cavity to the vapour pressure.
  A difference in K of up to about 0.15 between CFD and test can thus come from the test, and lift is steep there.
- The report says that wall interference exists in cavitating flow and that its size is not known. The CFD must therefore contain the channel.
- The support had a gap that cavitated before the foil. It increases drag. We compare the **change** of drag from the wet value of the same run.
- Forces shake when the cavity is 0.5 to 1 chord long. The test gives a mean value only.

## 3. Approaches

| | For | Against |
|---|---|---|
| **A. `interPhaseChangeFoam`, Schnerr-Sauer, k-omega SST** | In our OpenFOAM. `kasi2021` used the same solver and models | Eddy viscosity is too high in the cavity, which stops the jet that breaks it (`akcabay2014`) |
| **B. A with less eddy viscosity in the cavity (recommended, with A as the check)** | The correction has sources: `akcabay2014` eq. 3 with n = 3 for k-omega SST; `wang2022a` eq. 12 with n = 10 for k-epsilon | One more setting. The two sources use different n |
| C. A potential-flow method with a cavity (`kinnas1993`, `celik2014`) | Much cheaper for one point | New code, no viscous drag, a separate rule for the end of the cavity, steady cavity only |

The correction of B multiplies the eddy viscosity by

`[rho_v + (1 - phi)^n (rho_l - rho_v)] / [rho_v + (1 - phi) (rho_l - rho_v)]`

where `phi` is the part of vapour. We use n = 3, because its source has our turbulence model. We do not tune n to the test.

OpenFOAM has a function object (`exprField`, action `modify`) that can change a field after each time step. B can thus need no compiled
code. The first check of the work was that the solver really uses the changed field. It does: a factor of 1000 changes the drag (`test_cavitation.py`).

C stays possible if CFD is good but costs too much for a table.

## 4. The CFD case

| Item | Value | Source |
|---|---|---|
| Size and speed | The real ones: 76.2 mm, 9.14 m/s, not the unit chord of our wet cases | The number of nuclei is for 1 m3, so the scale has an effect |
| Domain | The channel, 4.67 chords high, slip walls | `kermeen1956`; slip is a choice |
| Nuclei | 1.6e13 for 1 m3, 2e-6 m, Cc = Cv = 1 | `kasi2021`, OpenFOAM tutorial |
| Vapour | 0.023 kg/m3, the real density ratio | `ji2013`: better than a ratio of 1000 |
| Time step | 5e-4 chord/U | `kasi2021` |
| Length of a run | 50 chords/U, start from the wet flow | `kasi2021`. One cycle of the cavity is about 3.4 cavity lengths/U (`delange1998`) |
| Mesh | That of our wet cases near the foil, with a new outer shape. A second, finer mesh for the check | `kasi2021`: lift went from 0.72 to 0.59 with a finer mesh, so **the mesh can decide the result** |

2-D only. `kasi2021` had errors below 10 % at small incidence and above 10 % when the cavity broke up.

## 5. The work, with two gates

**Gate 1, small:** wet flow at 4 deg, then 4 deg and K 0.661 with A and with B, each on two meshes.
It gives the real time for one step, the effect of the mesh and the effect of the correction.
*Stop here* if lift or the change of drag moves by more than 10 % between the two meshes, and report it.

**Gate 2:** the ten points of section 2 with B, and two of them with A.

**Good means** (limits are a choice, set before the runs):

| Quantity | Limit |
|---|---|
| Wet lift | 5 % |
| Lift as a part of the wet value | 0.05 |
| Change of drag from wet | 20 %, or 0.005 where the change is small |
| Change of moment from wet | 0.015 |

A point that misses is a miss. For each miss we also give the change of K that would remove it, and compare it with the measured difference
in section 2. This tells us if the cavity pressure can explain the miss. It does not turn a miss into a pass.

The result is one of three: good for the full range; good only for a part of it (then the table gets that part); not good.

## 6. Cost

Our wet unsteady runs take 0.37 to 0.55 s for one step on one core (33 000 cells). A run has 100 000 steps, so about **10 to 15 core-hours for one
point**, before the extra work for the vapour, which is not measured. A finer mesh costs more.

- Gate 1 is five runs; gate 2 is about ten more. At this rate that is 150 to 230 core-hours: 13 to 19 h on the 12 cores of this computer.
- A later table of 200 points would be 2000 to 3000 core-hours: 7 to 10 days here, or about 20 to 30 $ on spot machines of Google
  at the present price. Gate 1 replaces this estimate with a measured one.

The trial runs on this computer. It rents nothing. Memory limit, `choom` and a time limit as for all heavy jobs.

## 7. What gets built

A cavitating case beside the wet one in `cfd/`, with its own key, so that the stored wet results stay valid; the channel mesh;
the reference table, typed from the scan and checked; one script and one report page. No change in `src/`.

## 8. The cavitating case as a task (added 2026-12-27)

`cfd.submit` takes a `CavitatingCase` as it takes a `SectionCase`, on this computer or on a rented machine. One task can have the two kinds.

- **Time.** Each case has its own estimate, because the time goes with 1 / f^3: 27 h for f = 1, 9.6 h for 1.41, 3.4 h for 2, on one core of this
  computer with 7 cases at the same time (0.96, 0.29 and 0.11 s for one step, first part of gate 1). A finished case corrects the estimate of the others.
  The solver is ended at 3 times the estimate (a choice). The record then has the time that it reached.
- **What comes back.** The record, the logs and `views/history.csv` (lift, drag, moment, K at the inlet and the volume of the vapour over time).
  The fields do not come back.
- **A lost machine loses the case that runs.** There is no restart in the middle of a case. For f = 1.41 that is up to about 10 hours for each core.
- **Several machines.** One task has one machine. Two tasks, each with its own folder, have two machines at the same time. The second task reads
  the quota that is left and takes a machine inside it. Each task deletes only its own machine. `max_cost` is the limit of one task, so two tasks
  can cost two times this limit.

## 9. Result of gate 1 (2026-12-28)

4 deg, K 0.661 asked. Three meshes (f = 2 coarse, 1.41 medium, 1 fine) for each model. Means are from 20 to 50 chords/U.
"Test" is the table of section 2, interpolated to the mean K at the inlet of each run.

| Model, f | K | Wet lift | Mean lift | Lift, part of wet | Change of drag | Change of moment | Change of K that removes the lift miss |
|---|---|---|---|---|---|---|---|
| A, 2 | 0.645 | 0.838 | 0.507 +/- 0.009 | 0.605 | 0.0443 | -0.0130 | -0.159 |
| A, 1.41 | 0.645 | 0.833 | 0.500 +/- 0.007 | 0.600 | 0.0441 | -0.0123 | -0.162 |
| A, 1 | 0.646 | 0.830 | 0.512 +/- 0.012 | 0.617 | 0.0468 | -0.0170 | -0.153 |
| B, 2 | 0.647 | 0.838 | 0.507 +/- 0.040 | 0.604 | 0.0576 | -0.0313 | -0.162 |
| B, 1.41 | 0.655 | 0.833 | 0.506 +/- 0.033 | 0.607 | 0.0579 | -0.0345 | -0.168 |
| B, 1 | 0.647 | 0.830 | 0.510 +/- 0.021 | 0.615 | 0.0583 | -0.0338 | -0.155 |
| Test | 0.645 to 0.655 | 0.788 | | 0.870 to 0.888 | 0.0238 to 0.0250 | -0.0124 to -0.0128 | |

The +/- value is the standard error of six blocks of 5 chords/U. It is a rough value, because the blocks are few and not fully independent.

- **Mesh rule (10 %, medium to fine): passes.** A: lift +2.6 %, change of drag +6.0 %. B: lift +0.9 %, change of drag +0.6 %.
  For B the pass is weak: the two lift means have standard errors of 6 % and 4 %.
- **Limits: missed by the two models on all meshes** for wet lift (+5.3 % on the fine mesh, limit 5 %), lift part and change of drag.
  The change of moment is good for A and a miss for B.
- **Correction of the eddy viscosity (B against A):** no clear effect on mean lift. It gives about 25 % more change of drag on the fine mesh,
  two or more times the change of moment, about two times the vapour volume and larger swings. It does not come nearer to the test.
- **Change of K:** 0.153 to 0.168 removes the lift miss. The test can explain up to about 0.15 (section 2). It stays a miss.
- **Outlet at 5 chords in place of 10** (B, f = 2): lift part 0.619, change of drag 0.0570. No clear effect.

The mesh is thus not the main cause at this point. The cause is not found: it can be the 2-D method, the vapour model, or the relation between
K in our channel and K in the test. One point cannot separate them.

Measured time for one case, wet part included, on one core with 7 cases at the start and fewer later: 3.0 h (f = 2), 6.3 h (f = 1.41), 11.7 to 12.3 h (f = 1).

### Check of the time stepping (2026-12-28)

Model A, f = 2, the same point, one change for each run. The limit is 10 %, as for the mesh.

| Run | K | Mean lift | Lift, part of wet | Change of drag | Change of moment |
|---|---|---|---|---|---|
| Reference: step 5e-4 c/U, 1 pass | 0.645 | 0.507 +/- 0.009 | 0.605 | 0.0443 | -0.0130 |
| Half the step, half the Courant limit | 0.648 | 0.526 +/- 0.006 (+3.8 %) | 0.628 | 0.0456 (+3.1 %) | -0.0174 |
| 3 passes (`nOuterCorrectors`) for one step | 0.657 | 0.507 +/- 0.005 (+0.1 %) | 0.605 | 0.0439 (-0.8 %) | -0.0128 |

The time stepping is not the main cause of the miss at this point. Short peaks of lift stay (up to 15 with half the step, from -3 to 2.2 with
3 passes). They have little effect on the means.

### Comparison with a public tutorial (2026-12-28)

The tutorial is "Cavitation" of BaramFlow (baramcfd.org): NACA 66, 4 deg, K 0.84, with the same solver and the same vapour model as here. Its main
differences are 10 000 times fewer nuclei (1.6e9 /m3), vapour 25 times denser, k-epsilon with wall functions and a time step 40 times longer (in c/U).
It compares pressure only, at one instant (20 c/U). It has no force from a test.

**Our point with the nuclei number of the tutorial** (model A, f = 2, 4 deg, K 0.661, one change):

| Run | K | Mean lift | Lift, part of wet | Change of drag | Change of moment | Change of K that removes the lift miss |
|---|---|---|---|---|---|---|
| Reference, 1.6e13 /m3 | 0.645 | 0.507 +/- 0.009 | 0.605 | 0.0443 | -0.0130 | -0.159 |
| 1.6e9 /m3 | 0.652 | 0.532 +/- 0.001 (+4.9 %) | 0.634 | 0.0435 (-1.8 %) | -0.0149 | -0.149 |

The nuclei number is below the 10 % limit and is not the main cause of the miss. We keep 1.6e13 /m3, the value set before the runs.

**The case of the tutorial on our OpenFOAM version, to 50 c/U.** Three numerical schemes and the two turbulence inlets are replaced, because v2412 does
not have them. Lift, drag and vapour are means from 45 to 50 c/U; the cavity end is a mean from 30 to 50 c/U.

| Quantity | Their step, 1e-2 s (max Courant 27) | 1/40 of the step, 2.5e-4 s (max Courant 0.64) |
|---|---|---|
| Lift | 0.688 (0.643 to 0.744) | 0.735 (0.732 to 0.736), +6.8 % |
| Drag | 0.0185 | 0.0225, +22 % |
| Vapour volume, c2 | 0.0076 | 0.0161, 2.1 times |
| End of the cavity (-Cp = 0.42), x/c | 0.56 | 0.67 |

- The front 45 % of the chord agrees with the test for the two steps. There -Cp is equal to K, so this agreement says little about the model.
- At the cavity end the result depends on the step. Mean -Cp from 10 to 25 s at x/c 0.557 and 0.680: 0.13 and 0.33 with their step, 0.84 and 0.02 with the short step,
  0.75 and 0.30 in the test. The good agreement of the tutorial is thus not a proof of its method.
- The cavity is steady with the two steps. The long step is not what keeps it steady.
- The median eddy viscosity where vapour is more than 10 % is 650 to 740 times (long step) and 1150 to 1210 times (short step) that of water. In our point (model A) it is
  6 to 46 times, at three instants. This can explain why their cavity is steady and ours swings. It is not proved: section, K, mesh and turbulence model are all different.

**One change of K does not remove all misses** (run with 1.6e9 /m3). At K 0.503 the test has the lift part of the CFD, but its change of drag is 0.0335 (CFD 0.0435, a miss)
and its change of moment is +0.003 (CFD -0.0149, a miss). The cavity pressure of the test alone does not explain this point.

### Error in the setup: surface tension at the wall (found 2026-12-28)

In all our cavitating runs, a layer of liquid stays between the cavity and the foil. It is one cell thick. Its pressure is above the vapour pressure:

| Model A, 4 deg, K 0.661 | f = 2 | f = 1.41 | f = 1 |
|---|---|---|---|
| Wall cell to next cell | 7.0 um | 4.5 um | 3.0 um |
| Pressure jump, part of `1/2 rho U^2` (median) | 0.160 | 0.218 | 0.269 |
| Jump times this size, divided by the surface tension | 0.67 | 0.58 | 0.48 |
| Part of the upper side with this layer (mean) | 0.36 | 0.32 | 0.22 |
| Lift lost directly by the jump (mean of 12 times from 39 to 50 c/U) | 0.053 | 0.066 | 0.057 |

The jump grows when the cells get thinner, as `sigma / size` does. It is thus an error of the numerical surface tension term, not physics:
at the size of the foil `rho U^2 c / sigma` is about 90 000, so surface tension has no real effect. The direct loss is about a quarter to a third of the lift miss (about 0.22 in CL).
The effect on the shape and motion of the cavity is not known. A run with `sigma` = 0 must show it.

- The seven points started on 2026-12-28 have the same error.
- The mesh rule of gate 1 passed with this error in all three meshes, so that pass is weaker than stated.
- The tutorial case has the same `sigma`, but its first cell is about 2 mm, so the jump there is much smaller.

**State of our test point:** in Fig. 20 of `kermeen1956` the cavity at 4 deg starts near mid-chord (K 0.75) and reaches the trailing edge at K 0.53. In our run it starts at 0.10 to 0.15 chord.

### The other seven points, coarse mesh (2026-12-29)

Model A, f = 2, the same settings as gate 1, so **with the surface tension error above**. All runs reached 50 c/U. Each cell with "/" gives CFD / test, at the mean K of the run.

| Point | Mean K | Lift, part of wet | Change of drag | Change of moment | Change of K that removes the lift miss | Lift, 5 to 95 % of the time |
|---|---|---|---|---|---|---|
| 4 deg, 0.850 | 0.845 | 0.815 / 0.979 | 0.035 / 0.003 | -0.027 / -0.002 | -0.23 | 0.48 to 0.89 |
| 4 deg, 0.661 | 0.645 | 0.605 / 0.870 | 0.044 / 0.025 | -0.013 / -0.012 (good) | -0.16 | 0.36 to 0.70 |
| 4 deg, 0.505 | 0.499 | 0.414 / 0.627 | 0.042 / 0.033 | 0.010 / 0.004 (good) | -0.11 | 0.27 to 0.50 |
| 4 deg, 0.345 | 0.347 | 0.208 / 0.330 | 0.040 / 0.028 | 0.027 / 0.040 (good) | -0.06 | 0.16 to 0.19 |
| 8 deg, 1.331 | 1.315 | 0.860 / 0.988 | 0.113 / 0.045 | -0.089 / -0.024 | -0.37 | 0.66 to 1.44 |
| 8 deg, 0.971 | 0.969 | 0.695 / 0.875 | 0.113 / 0.083 | -0.067 / -0.057 (good) | -0.24 | 0.53 to 1.12 |
| 8 deg, 0.675 | 0.664 | 0.477 / 0.635 | 0.095 / 0.072 | -0.024 / -0.028 (good) | -0.15 | 0.44 to 0.80 |
| 8 deg, 0.358 | 0.365 | 0.195 / 0.304 | 0.059 / 0.036 | 0.034 / 0.035 (good) | -0.12 | 0.23 to 0.26 |

- **Lift and drag miss at all eight points.** Lift is too low and drag is too high each time. The moment is good at six of eight.
- **Wet lift misses too:** +6 % at 4 deg, +12 % at 8 deg (limit 5 %). More wet lift means more suction, so cavitation starts earlier.
- **The miss is not only a matter of the unsteady flow.** At K 0.345 and 0.358 the CFD is nearly steady and still misses.
- **At 4 deg, K 0.850 the test foil has no cavitation** (Fig. 20 of `kermeen1956`). The CFD has a cavity that swings and takes 19 % of the lift.
- The change of K is not constant (0.06 to 0.37), and larger at high K. One error of the K in the test cannot explain it: the test uncertainty is about 0.15.

Result of the trial with this setup: **not good** (section 5). The setup error must be removed before the method itself is judged.

### Runs without surface tension (2026-12-29)

Model A, 4 deg, `sigma` = 0, all other settings as in gate 1. All four runs reached 50 c/U. Each cell with "/" gives CFD / test, at the mean K of the run.

| Point, mesh | Lift, part of wet, with `sigma` 0.07 | Lift, part of wet, with `sigma` 0 | Change of drag | Change of moment | Change of K that removes the lift miss |
|---|---|---|---|---|---|
| 0.850, f 2 | 0.815 | 0.878 / 0.978 | 0.037 / 0.003 | -0.033 / -0.002 | -0.19 |
| 0.661, f 2 | 0.605 | 0.688 / 0.865 | 0.049 / 0.025 | -0.024 / -0.012 (good) | -0.11 |
| 0.661, f 1.41 | 0.600 | 0.702 / 0.872 | 0.048 / 0.025 | -0.025 / -0.012 (good) | -0.10 |
| 0.345, f 2 | 0.208 | 0.257 / 0.330 | 0.041 / 0.028 | 0.024 / 0.040 | -0.04 |

- **The false layer is gone.** In 12 saved times of each of three runs, 35 of 3982 wall cells below vapour are liquid (all 35 at K 0.345), and the lift lost by a pressure jump there is 0.000.
- **Lift is still too low at all points.** The correction removes 32 to 40 % of the miss. At K 0.661 the lift is still about 20 % below the test.
- **Drag still misses,** and is a little higher than before.
- **The mesh is not the reason.** Between f 2 and f 1.41 the lift part changes by 0.014, and the miss is 0.17.

**Result: not good, also without the setup error.** Only 2 of 12 results are in the limits, both for the moment.

Other work has misses of the same type: `srivastava2024` gets too little lift at low K and too much drag with the same cavitation model.
A part of our miss can come from the test: a smooth nose can start to cavitate late (`shen1989`). This is not proved, and it does not explain the miss with a full cavity at K 0.345.

**Not done:** 8 deg and model B without surface tension. Gate 1 compared models A and B with the error in both, so that comparison is not clean.
**Recommendation:** stop the work on this CFD setup and do not rent computers for it. The next step is the cavity panel method (`2026-12-28-steady-cavitation-design.md`, section 11).
