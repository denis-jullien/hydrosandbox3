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
4. **Wake, waves and gust on a pod.** Their velocity is read at 12 points on the axis (a choice) and is
   linear between them. The free wake that passes a pod does not see the panels.
5. **Added mass and moment.** The 6 x 6 matrix of the pod from its panels, moved to the body origin. The
   force is that of a rigid body in ideal flow (`newman2018` section 4.13), with the velocity of the pod
   relative to the water at its centre. The turning moment comes out of the same matrix.
6. **Viscous side force.** For each metre: `2 eta c_dc r q sin^2(a)` (`allen1951` eq. 1), with
   `c_dc` 1.2 and `eta` from its figure 14. The source keeps 1.2 above the critical Reynolds number too:
   the Akron and RM-10 tests agree better with it. The force acts at the station, along the cross flow.
7. **Propeller side force.** `F = rho Ua^2 D^2 f (K_Q / J - 0.5 dK_Q/dJ) a`, `f` 1.3
   (`lewandowski2004` eq. 3.94, after Glauert). `a` is the angle of the water at the hub, with the flow of
   the foils and the pod in it.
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
4. The side force of the propeller in the same build (recommended: it is small and cheap).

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
