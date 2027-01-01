# The water load inside the step of the hydraulics

Date: 2027-01-01. Status: approved (Denis, 2027-01-01), in build. Trial files:
`~/claude-scratch/2027-01-01/linear-load`.

## 1. The question

The plant holds the load of each rod for one step of the craft (12.5 ms). The hydraulic model takes 250 steps of
50 us in that time. The water has a damping and an inertia that the rod then feels one step late. With no oil
pressure the yaws oscillate for this reason only: up to +-35 deg and 7.4 g in the turn (`docs/validation/safe_state.md`,
section 4). The load of a flap has no damping and no water inertia at all.

## 2. The load law

In one step, for each thing that the drive moves:

`M = M_n + K (a - a_n) + D (a' - a'_n) + A (a'' - a''_n)`

- `M_n` is the load of the flow step, as now. The index `n` is the motion that the flow step used (backward
  differences over the step).
- `K`, `D`, `A` are the slopes of that load against the angle, its rate and its acceleration.
- For a flap, `M_n` is the value of the section tables. It has no part from the rate or the acceleration, so the law
  has `a'_n = a''_n = 0`: the damping and the water inertia are then added in full.

## 3. The slopes

**A joint (yaw, rake).** Two small solves for each joint, with the matrix of the step: the circulation from a unit rate
(`G_r`) and from a unit angle (`G_k`), on the rings of the parts that the joint carries.

- `K` = steady force of `G_k` + the turn of the onset.
- `D` = steady force of `G_r` + unsteady force of `G_k`. (The force from the own speed of a segment is normal to that
  speed, so it has no moment about the axis.)
- `A` = unsteady force of `G_r`, minus the inertia of the point masses on the joint.
- The section drag gives `K` and `D` parts. It is almost all of the damping of a rake.

The force rules are those of the solver (`walree1999` eq. 4.63 to 4.68). No new physics: the slopes are derivatives of
the load that HS already has. They are right for the change inside one flow step only (they hold a start vortex at the
trailing edge), and the law uses them only so.

**A flap.** The thin-foil theory of `theodorsen1935` (eq. XIX, the terms of the flap angle), strip by strip, with the speed
and the wet width of each strip that the lattice gives. The lift lag `C(k)` is 0.5, its value for a fast motion (a choice;
with 1 the damping is 6 % larger).

Changed in the build (2027-01-01): the first design took the flap slopes from the lattice. The check against the theory
showed that this is wrong on the mesh of the saved craft. An oscillating flap of 0.362 of the chord in the lattice, as a
factor on the moment of the theory (`k` 0.25):

| Rings along the chord | 4 | 8 | 16 | 32 |
|---|---|---|---|---|
| Lattice / theory | 1.71 | 1.24 | 1.11 | 1.05 |

The damping alone is 2 to 3 times too large with 4 rings. The lattice can be made right with a factor: the theory times
(lattice with the true span / lattice in 2-D), the two on the same mesh. For a flap of 4.7 chords of span, this changes the
damping of the strips by 5 % at most and the stiffness by 12 to 16 % (`k` 0.3 and 0.6; 4, 8 and 16 rings agree). It costs a
solve for each flap, so the strips stay. It can come later in the same place.

## 4. In the hydraulic model

The load goes into the mass block of each actuator sheet, which steps at 50 us. Each sheet gets three inputs: `mass`
(added to `m_eq`), `damp` and `stiff`. The force input is then the force at position, speed and acceleration 0.
With the rod `x`, `q = L cos a_n`: stiffness `-K/q^2`, damping `-D/q^2`, mass `-A/q^2`.

Blocks: the Hopsan library block `MechanicMultiPortTranslationalMass` (its mass and damping are inputs), one multiply,
two adds. With the three inputs at 0 the model is the old model (largest difference 0.00001 deg).

Other ways that I rejected: steps of 1.25 ms of the FMU with the law outside (0.3 ms for each step; not stable on
the flap, where the water has 7 to 10 times the inertia of the rod).

## 5. Limits

- The turn of a yaw also changes the rake load (18.6 kN m/rad at 8 deg of yaw). It stays one step late. At 60 deg/s
  that is 0.24 kN m for 12.5 ms: a loose rake moves 0.009 deg. So no cross terms.
- The lift part of the flap damping is partly in the section value already (through the lift coefficient).
  Thin-foil theory gives it 15 % of the damping.
- The strips of a flap know no finite span: 5 % at most on the damping, 12 to 16 % on the stiffness (section 3).
- The law holds the lift corrections and the drag coefficients of the step. On the test boat the change of the load in one
  step is then right to 0.4 % (yaw) and 6.6 % (rake).
- Not in the slopes of a joint: its weight, its buoyancy and its pods.
- The mesh of the POC makes the yaw damping too large. Measured with the port aft unit turned by 1 deg at 1 and 3 Hz,
  25 kt, against 16 (rudder) and 12 (elevator) rings along the chord at 3.1 ms:

  | Rings, rudder and elevator | Yaw damping | Yaw load | Rake damping | Rake load |
  |---|---|---|---|---|
  | 4 and 3 (the craft file) | 1.28 to 1.30 | 1.03 to 1.13 | 1.02 to 1.04 | 0.97 to 0.99 |
  | 8 and 6 | 1.09 to 1.10 | 1.00 | 1.07 to 1.09 | 0.98 to 0.99 |

  This is an error of the lattice and not of the load law.
- The theory gives a too large unsteady hinge moment in a thick boundary layer (`liu2008`).
- No slopes at low speed (straight wake) and for a moving panel: the load is held there, as now.
- `m_eq` of the sheets stays a placeholder (50, 100, 100 kg). The masses of the rudder and elevator units are not
  in the craft file (Denis).
  (Note, 2027-01-01: the craft file now has 8 rings on each rudder; `docs/validation/poc_loop.md`, section 12.)

## 6. Checks

1. The slopes against a pulse of one step in HS, for a yaw and a rake.
2. The theory of the flap against an oscillating flap in the lattice, with more and more rings.
3. The `mpc` flights with no oil pressure, in the turn and in the sea: no oscillation.
4. Normal flight: the same flight as now.
5. The step time of the POC: 1.74 ms with no slopes, 1.78 ms with the two flaps, 3.05 ms with all six (RTX 5060 Ti).
