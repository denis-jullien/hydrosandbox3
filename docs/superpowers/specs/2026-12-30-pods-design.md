# Pods: side force, moment, added mass, and the flow that they make

2026-12-30. Status: approved by Denis on 2026-12-30 (section 7, all four recommendations). The numbers of HS in sections 1 and 3 are from
throwaway scripts in `~/claude-scratch/2026-12-30/pods` (`trial.py`, `trial_mesh.py`, `wingbody.py`,
`prop.py`, `stiff.py`).

## 1. What is missing, and how much it matters

Today a pod has a drag along the flow (`walree1999` eq. 2.116) and its buoyancy. It has no side force, no
turning moment and no added mass. It does not change the flow at the foils, the struts or the propeller.

The trial: the pods as closed bodies of source panels, solved together with the ring lattice of HS.
Steady flow, no water surface, joints at zero, MiniPOC at 6 m/s, POC at 15 m/s. Two pods together:

| Effect | MiniPOC | POC |
|---|---|---|
| Added mass to the side and up | 1.5 kg (2.6 % of the boat) | 400 kg (1.3 %) |
| Added mass along the axis | 0.1 % of the boat | 0.1 % |
| Turning moment of the pods, for each degree | 0.87 N m | 1470 N m |
| Viscous side force at 5 degrees (`eta` 0.65: a guess) | 4 N | 1.0 kN |
| Lift slope of all foils | +3.3 to +3.8 % | +1.9 to +2.4 % |
| Lift of the elevators, slope | -5 % | -4 % |
| Lift at zero angle | -2.9 to -3.4 % | -1.3 to -1.9 % |
| Side force slope of struts and rudders | +4.4 to +4.8 % | +3.5 to +3.8 % |
| Side force of the propellers, for each degree | 0.9 N | 260 N |

A range is the range of the meshes of the trial. The propeller row is at `J` near 1.0.

The forces are small. But they change the balance, which is a small difference of large moments. The
moment about the centre of gravity for each degree, with fixed height and no propeller (+ turns the boat
away from the flow):

| | Today | With the flow of the pods | And the moment of the pods |
|---|---|---|---|
| MiniPOC, pitch | +6.0 N m | +8.0 | +8.8 (+46 %) |
| MiniPOC, yaw | -24.1 N m | -22.9 | -22.0 (-9 %) |
| POC, pitch | -35.0 kN m | -32.6 | -31.1 (-11 %) |
| POC, yaw | -108 kN m | -105 | -104 (-4 %) |

All four go in the less stable direction. This is an estimate with quarter-chord points, not a stability
result: the change of height is not in it.

**Flow into the propeller.** The panels slow the water at the propeller disc by 6 % on both boats. The
boundary layer adds about 1.5 % (momentum of the pod drag, all of it inside the disc). The sum against the
wake fraction of the craft files (from Gomboc):

| | Panels | Boundary layer | Sum | Craft file |
|---|---|---|---|---|
| MiniPOC | 0.061 | 0.017 | 0.08 | 0.09 |
| POC | 0.056 | 0.015 | 0.07 | 0.02 |

The MiniPOC agrees. The POC does not. One possible cause: the CFD of the POC propeller already has the
torpedo in it. `SOURCES.md` does not say. Then the 0.02 is right and 0.07 would count the pod two times.
The closed tail of the trial also makes the panel part too large: the real tail runs into the hub.

## 2. Goals and limits of the work

- Goals: the moment, side force and added mass of a pod; its effect on the foils and struts; the side force
  of a propeller in oblique flow; all in the trim, in `linearize` and in a flight.
- Not in it: the propeller jet on the elevators (a separate design), the interference drag of pod and foil,
  air on a pod, cavitation of a pod, slamming of a pod through the surface.
- Limit: at most 0.10 ms more for each step on the MiniPOC and 0.15 ms on the POC (a choice).

## 3. Approaches

**A. Formulas only.** Added mass of a spheroid (`lewandowski2004` eq. 3.14 to 3.18, `newman2018`
section 4.15), the Munk moment from it, and the cross-flow drag (`allen1951` eq. 1).
Almost no step time. It has no effect on the foils: that is more than half of the change of the MiniPOC
pitch moment.

**B. Closed panels, solved when the boat is built (recommended).** The pod is a closed body of thick
panels beside the lattice, as in DUST (`tugnoli2021` eq. 10, 14 and 25). A pod does not change its shape,
so its panels are solved one time, when the boat is built. In a flight they are not unknowns: the lattice
matrix gets a fixed addition, and the wake and the waves are read at a few points on the pod axis.

**C. Closed panels in each step.** The same equations with all panels as unknowns. The trial has 1440
panels for each pod, against 224 rings of the MiniPOC and 364 of the POC. Too slow for real time. It is
the reference that B is checked against.

HS is a vortex lattice (thin surfaces), so thick panels are a new kind of element here. They give the
moment, the added mass and the flow. They cannot give a side force: a closed body in ideal flow has none
(`allen1951`). The viscous term stays a formula.

## 4. The law of B

1. **Panels.** Constant source panels on the surface of revolution of the pod stations, with no flow
   through the surface at each panel centre. Sources in place of the source and doublet pair of
   `tugnoli2021`: a pod carries no circulation of its own, so sources are sufficient.
2. **Foils and struts.** The panels add their flow at the collocation points of the lattice. The rings of
   the lattice inside the pod stay as they are. The trial tried two other rules (section 5, gap 2).
3. **Elimination.** With `S` the panels and `V` the rings: `(A_vv - A_vs A_ss^-1 A_sv) g = ...`. The
   bracket is made again only when a joint moves, as the lattice matrix is today.
4. **Wake, waves and gust on a pod.** Their velocity is read at 12 stations with 8 points around the
   surface at each (a choice) and is linear between them. The free wake that passes a pod does not see the
   panels. (The first text said 12 points on the axis. On the MiniPOC a wake line passes 2.6 mm from the
   axis: the error of the foil loads was 30 %. See section 9.)
5. **Added mass and moment.** The 6 x 6 matrix of the pod from its panels, moved to the body origin. The
   force is that of a rigid body in ideal flow (`newman2018` section 4.13), with the velocity of the pod
   relative to the water at its centre. The turning moment comes out of the same matrix.
6. **Viscous side force.** For each metre: `2 eta c_dc r q sin^2(a)` (`allen1951` eq. 1), with
   `c_dc` 1.2 and `eta` from its figure 14. The source keeps 1.2 above the critical Reynolds number too:
   the Akron and RM-10 tests agree better with it. The force acts at the station, along the cross flow.
7. **Propeller side force.** `F = rho Ua^2 D^2 f (K_Q / J - 0.5 dK_Q/dJ) a`, `f` 1.3
   (`lewandowski2004` eq. 3.94, after Glauert). `a` is the angle of the water at the hub, with the flow of
   the foils and the pod in it. **Not built: see section 9.**
8. **Part of a pod above the water.** Items 5 and 6 use the wet stations only. Item 2 is multiplied by the
   wet part of the volume (a choice, no source).

The wake fraction of the craft file stays. The panels do not change the thrust, so nothing is counted
two times.

9. **Loads of the foils.** The flow of the panels is also in the velocity at the segment middles, where the
   force of each ring segment is made. Without it the boundary condition and the force do not agree.
10. **Joints.** The panel flow is made with the joints at zero. A step uses the normals of the step. The
   error with the joints at their limits is part of the check of B against C.

**From the DUST code** (MIT licence, commit d6dd08d6, read after the approval; `src/aeroel/mod_surfpan.f90`,
`mod_vortlatt.f90`). It uses the closed formula of a flat source panel (a logarithm for each edge and the
solid angle), and a point source beyond 10 edge lengths: the build takes the closed formula. I found no
special rule for lattice rings inside a body, as in item 2. It gets the force on a body from the pressure
on its panels; item 5 uses the added mass, so the pressure that the foil puts on the pod is not in B.

## 5. Gaps: no source found

1. The measured moment of airship hulls is 70 to 80 % of ideal flow (`allen1951`). The source gives no law
   for it, so the moment will be too large by about a quarter. No factor is added.
2. The rings inside the pod. Tried on a wing with a body of 1/10 of the span: lift slope +5.7 % when they
   carry the circulation of the foil beside the pod, +6.0 % when they stay as they are, -8.0 % when they
   are zero. Tests give about +4 % (`hoerner1965` chapter VII section 6).
3. The joint of a strut end inside a pod. HS joins it to the foil or leaves it free, as today.
4. A pod near or through the water surface (item 8).
5. The propeller behind a pod in oblique flow: no measured case found in the corpus. No straightening of
   the flow by the pod is used (`lewandowski2004` has a factor for a hull, not for a pod).
6. The speed of the water at the tail of these pods with the propeller at work.

## 6. Checks

| Check | Data | Limit |
|---|---|---|
| Added mass of spheroids, length / diameter 4 and 6 | exact, `lewandowski2004` eq. 3.16 | 2 % |
| Flow of one panel, near and far | fine point sums | 0.1 % |
| Lift and moment against angle, airship R-101 | `allen1951` figure 2, digitised again | lift 20 %, moment recorded |
| The same, airship Akron | `allen1951` figure 7 | lift 20 %, moment recorded |
| Lift slope of a wing with a body, diameter 1/10 of the span | `hoerner1965`, about +4 % | +2 to +7 % |
| Lift on the exposed wing | `naca1307` eq. 14 | recorded: that value is for the two wing halves joined |
| B against C, both boats, level, pitch, yaw | the full panel solve | 0.5 % of the foil loads |
| Step time | `desk_gate.py`, alone on the machine | section 2 |

- The trial has 3 to 4.5 % error on the first check with 60 x 24 panels, so the build needs a better panel
  rule or more panels. They cost no step time.
- Record before and after: trim, the poles of `linearize`, one turn and one crash landing for each boat.
- SiFly was not in the trial. It gets the same checks.

## 7. Decisions for Denis

1. B (recommended), or A if only the forces of the pod itself are wanted.
2. No factor on the turning moment (recommended), or 0.75 as a mean of the airship tests.
3. The wake fractions stay (recommended). Does the CFD of the POC propeller have the torpedo in it? If it
   does not, 0.07 is a better value than 0.02 for the POC.
4. The side force of the propeller in the same build (recommended: it is small and cheap). **Changed: Denis
   decided on 2026-12-30, after the build, to leave it out (section 9).**

## 8. Order of the build

1. Panels, added mass, spheroid check. 2. Moment and viscous side force, airship checks. 3. The flow on the
lattice, reference first, then GPU; B against C. 4. Propeller side force. 5. Step time, flights, record.

## 9. Record of the build

**Added mass** (step 1): spheroids L/D 4 and 6 with 48 x 24 panels: axial -0.03 %, lateral +0.45 %,
rotation +0.2 %. Limit 2 %: passed.

**Airship hulls** (step 2; `tests/data/airship_hulls.py`, `tests/sim/test_pod_hulls.py`). Computed over
measured:

| Hull | Angle, deg | Lift | Moment |
|---|---|---|---|
| R-101 | 5, 10, 15, 20 | 0.63, 1.03, 1.27, 1.20 | 1.08, 1.11, 1.19, 1.24 |
| Akron | 6.4, 9.5, 12.3, 15.4, 18.4, 20.5 | 0.71, 0.80, 0.92, 0.97, 1.01, 1.03 | 1.23, 1.27, 1.30, 1.36, 1.40, 1.41 |

The 20 % limit on the lift is **missed** at R-101 5 and 15 degrees and at Akron 6.4 degrees. The two small
angles have a small lift: the reading error of the figure is about 0.01, which is 20 % of the R-101 value
at 5 degrees. The moment is too large by 8 to 41 %, as gap 1 says. No factor was added.

**Flow on the foils** (step 3; `solver/pod_flow.py`, `solver/device/pods.py`, `tests/solver/test_pod_flow.py`,
`tests/solver/device/test_pod_twin.py`).

- The tables are the full panel solve (C) at rest, less what the points read from the same straight wake.
  Thus the straight wake of a steady flight has no error from the reading.
- B against C, largest difference of a part, in % of the foil loads (limit 0.5 %):

| Case | With the tables | With no pods |
|---|---|---|
| MiniPOC, level, pitch, leeway, yaw rate, joints at 5 degrees | 0.004 or less | 0.8 to 4.3 |
| MiniPOC, heave 4 Hz, 4 degrees, step 5 ms | 0.03 | - |
| The same, step 10 ms | 0.12 (0.21 in the test, with the settings of its craft) | 3.2 |
| POC, heave 4 Hz, 4 degrees, step 12.5 ms | 0.10 | 1.6 |
| SiFly, heave 4 Hz, 4 degrees, step 5 ms | 0.12 | - |

- Four points at a station gave up to 0.96 %, 6 or 10 stations up to 1.0 %: the count is not cut to gain time.
- Device against reference: 3e-7 in a march and with a gust, 4.5e-5 in a sea with the pods half out of the
  water (band 1e-4), 6e-8 captive.
- A wing with a body of 1/10 of the span: +6.55 % lift (limit +2 to +7 %; tests about +4 %).
- The smallest vortex core at the panels (0.25 of a panel, no source): a value 2.5 times smaller or 2 times
  larger moves the foil loads by 0.1 % or less.
- Step time, alone on the machine, `measure_step.py`, two runs each: MiniPOC 1.515 -> 1.585 ms (+0.07, limit
  0.10: passed). POC 2.630 -> 2.787 ms (+0.157, limit 0.15: **missed** by 0.007 ms).
- The build of a boat takes 0.5 s more for the bodies and 0.5 to 3.2 s for the tables.

**Propeller side force: left out (decision of Denis, 2026-12-30).** The equation is item 7 of the build. The angle of the water at the hub needs the flow of the foils there:

| Boat | Force for 1 degree, each | Angle from the foils | Force of one propeller with it, against all foil loads |
|---|---|---|---|
| MiniPOC, 6 m/s | 0.51 N | 1.3 to 2.7 degrees | 0.2 % or less |
| POC, 12.86 m/s | 107 N | 2.3 to 5.0 degrees | 0.1 % |
| SiFly, 6 m/s | 1.3 N | 0.5 to 1.4 degrees | 0.7 % |

- The foils turn the water about as much as the pitch of the boat does, with the opposite sign. With the
  motion of the boat only, the force of the POC at 3 degrees of pitch is -322 N in place of +93 N. So a simple
  form is worse than none.
- The full form needs a new output of the GPU step, a new field of the flight state, and the same value in
  trim and `linearize`. The POC step is already at its limit.
- The hub of the MiniPOC is on the tail point of its pod, where the flow of the panels has no meaning.
- Decision 4 said "small and cheap". It is small, but not cheap.
- No measured case of a propeller behind a pod in oblique flow was found, so a build could not be checked.
- Look at this again if a boat has a larger propeller for its foils, or if such a measurement is found.

**Before and after, in flight** (the loads and the flow of the pods against main 4c448f76).

| Item | Before | After |
|---|---|---|
| MiniPOC, 6 m/s, trim of the run file: flap, rake, shaft | -4.248, 0.741 degrees, 52.06 rev/s | -4.219, 0.732, 52.14 |
| MiniPOC, real poles above 0 | 0.84, 0.62, 0.38 | 0.99, 0.69, 0.29 |
| MiniPOC, trim with free pitch, tripped: pitch, rake, shaft | -2.111, 1.550 degrees, 55.99 rev/s | -1.768, 1.280, 56.58 |
| POC, 25 kt, trim: flap, rake, shaft | 1.220, 0.433 degrees, 23.25 rev/s | 1.221, 0.367, 23.30 |
| POC, slowest poles | 0.00, -0.06, -0.22 +- 0.30j | +0.07, -0.14, -0.17 +- 0.41j |
| SiFly, 6 m/s, trim: pitch, elevators, shaft | 1.35, -3.82 degrees, 36.6 rev/s | 1.95, -5.74, 36.9 |
| SiFly, poles above 0 | 0.31, 0.27 | 0.27, 0.27 |
| MiniPOC, turn with `lqi`, 20 degrees/s: slip, roll at 12 s | -2.60, 10.62 degrees | -2.66, 10.61 |
| POC, turn with `lqi`, 7.9 degrees/s: slip, roll at 12 s | -3.51, 10.06 degrees | -3.71, 10.14 |
| MiniPOC, crash landing: largest up acceleration, depth | 0.64 g, 0.175 m | 0.57 g, 0.175 m |
| POC, crash landing: largest up acceleration, depth | 0.56 g, 1.116 m | 0.55 g, 1.096 m |

- After the take-off the MiniPOC of the crash case touches the water for 1.4 s longer (its last wet step is
  at 5.81 s, before 4.38 s), and its height in the last 5 s goes down to 0.052 m (before 0.071 m). The
  controller was tuned on the boat without pods and is not changed.
- The SiFly changes most. Its pod is near the front foil: 20 % less lift at the same attitude (-216 to
  -173 N, level). No measurement of the SiFly was compared.
- The slowest pole of the POC goes a little above 0. The turning moment of the pods pushes away from a
  straight course. That moment is 8 to 41 % too large on the airship hulls (above).

