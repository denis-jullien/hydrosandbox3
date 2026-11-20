---
title: Flexible parts use a beam with two coupling settings; loss of control and contact with solids are later stages outside the flow solver
author: Denis-jullien
date: 2026-11-20
branch: main
cost: { minutes: 32, tokens: 929325 }
id: l-5e6869c0
scope: repo
status: active
src: agent
touches:
  - CLAUDE.md
  - docs/superpowers/specs/2026-11-19-simulator-design.md
  - docs/superpowers/plans/2026-11-20-stage1a-definition-mesh.md
---

## Decided
- A foil or strut can carry an Euler beam (bending in two planes, torsion, a bend-twist term), off by default. It is solved static each flow step. Two coupling settings: staggered (one step of lag) and iterated to agreement inside the step. Reason: knudsen2024 states that the coupling must be two-way and that unsteady deformation needs a strong coupling; a static beam fits a 5 ms step because the first bending modes are at tens to hundreds of hertz.
- A dynamic beam must carry the fluid added mass in its equation (knudsen2024 section 2.3, akcabay2014 eq. 18), or the coupling is unstable.
- The simulator keeps running outside its validated range and flags each model that is out of range; only a numerical failure stops it. Reason: a loss of control is a case to simulate.
- Contact with a solid object is a force on the rigid body and on the beam, with a contact curve per part; the structure and rigid body take sub-steps while the flow is held.
- Each mesh defect that cost time in the earlier projects is a test that must fail a named gate: a part with almost no thickness (`loft_min_thickness`), a sliver strip (`ring_min_width`), a control point on a ring edge of a different part (`junction_clearance`), a time step too long for the chord (`step_ratio`). Reason: before, such defects showed first as a strange load (one sliver panel carried 128 % of the rear-wing lift; the mast had zero thickness for a month).
- A gate reports and never repairs: no break point is moved or merged. This follows the user's earlier ruling for the geometry doctor.
- A part whose end stands on a different part needs a break point of that part at the foot. The reference boat's elevator has a middle section for the rudder foot for this reason.
- The mesh command writes PNG pictures through pvpython, and the task says what to check by eye. Reason: the user's rule is to look at each mesh, and an agent can open the files.

## Tried and ruled out
- A 3-D structural model (shell or solid elements, layup, fracture) inside the simulator: the loads are exported for an external tool.
- A control-point-against-wake-line check in stage 1: the wake does not exist before stage 2, so only part-against-part clearance is gated now.

## Watch out
- The corpus has no source for the beam equations, for strike loads or for impact mechanics, and none for section tables at large incidence or re-entry loads of a foil. Each needs a source before code.
- The peak force of a strike depends on the contact curve only where the structure is not much softer than the contact.

In the code:
- `docs/superpowers/specs/2026-11-19-simulator-design.md` section 11 and stages 4, 8, 9.
- The gate limits (0.1 ring width, 0.05 clearance, 0.5 to 2.0 step ratio) are first settings of a mesh guard, not sourced values.
- The CAD import plan must carry a position gate (distance from mesh to CAD surface) from its first task; most earlier mesh defects came from CAD-driven meshing.

- `docs/superpowers/plans/2026-11-20-stage1a-definition-mesh.md` tasks 9 and 10, Review Focus item 2.
