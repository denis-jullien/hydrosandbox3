# Desk water: the sea of the plant and the waves of the foils

Date: 2026-12-23. State: APPROVED by Denis 2026-12-23 ("yes").
Design: `docs/superpowers/specs/2026-12-18-live-desk-design.md`, sections 6.3, 7.4, 7.6 (approved).

**Goal.** The water of the desk shows the sea in which the plant flies, and the waves that the
foils make with the forces of the solver.

**Today.** The page reads `/fcs/waves`, `/fcs/panels` and `/fcs/aux/ll_core/gamma`. HS publishes
none of them. So the sea is always calm on the page and the foils make no waves.

**In this plan:** all of 7.4 but the node `hs_sea`; from 6.3 and 7.6 only the strip forces.
**Not in this plan:** `hs_sea` and its Sea card controls, force arrows, panel paint, the vortex
layer, hull forces (they come with `2026-12-23-hull-contact-design.md`).

## Rules

- Branch `desk-water` in a worktree. One line for each commit, facts and numbers.
- No physics in the page that the core has: the page draws values of the core.
- No render effect is cut for step time. A wave front that arrives is not drawn.
- Remove the old topic readers in the same commit as their replacement. No shims.
- Focused tests for each task. Each full tier one time at the end. One heavy job at a time.

## Task 1. The plant publishes its sea

- `Plant.sea_fade`: public, read only: sea before, sea after, start time, length.
- New message `PlantSea`: `stamp`, `epoch`, `SeaTable before`, `SeaTable after`, `fade_start_s`,
  `fade_length_s`. Empty arrays: calm.
- Topic `/fcs/plant/sea`, latched: at the start, after an accepted `/fcs/sea`, after a reset. Not
  for each step. A refused sea publishes nothing.
- Tests: the sea of the run file arrives with no `/fcs/sea`; a change in the middle of a fade;
  reset; refusal.

## Task 2. The page uses the formula and all components of the core

- `sea.ts` reads `/fcs/plant/sea`. Phase `k (x cos chi + y sin chi) - w t + phase`,
  `k = w^2 / g`, `g` 9.80665, as `sea/sea.py`. The two tables blend with the linear weight of
  `plant/fade.py`.
- The 64 slots go to 1024 for each table (`SEA_ROWS`, the limit of the plant), in the water
  texture (`surface.ts`) and in the spray buffer (`fluid/p4a`, 64 and 128 are fixed there).
- The fade round the boat starts at the boat today: at 10 m the sea is 12 % too low. New: full
  height to 45 m, then to zero at 85 m. The 45 m has no source; gate task 5 can change it.
- Sea card, foam and cloud wind read height, period and direction. They come from the table:
  `Hs = 4 sqrt(sum a^2 / 2)` (one component: `H = 2 a`), the period of the largest component, the
  energy mean direction.
- Tests: a script writes a fixture from `Sea.height_m` (1, 225 and 450 components, and the middle
  of a fade). The page height agrees to 1e-9 m on the CPU. The GPU height agrees to 1 mm in
  the browser test.

## Task 3. The plant publishes the strip forces

- `StepRecord` gets the strip forces of the step (N, body axes, order of the scene lattice). They
  are on the host already.
- New message `ViewLoads`: `stamp`, `epoch`, `strip_force_n`. Topic `/fcs/view/loads`, each 50 ms of
  sim time, only with a reader. Slice 2 adds the other fields.
- `PlantRun` gets the water density of the run.
- Tests: the sum of the strip forces of a part equals its loads record; no message with no reader;
  the flight is bit-equal with and without a reader.

## Task 4. The foil waves

- `forcing.ts`: one element for each strip: vertical part of the strip force, at the strip point of
  the scene, moved with the frame of its part, at its depth below the sea. Width from the ring
  corners. The force formula from the circulation, `/fcs/panels`, `/fcs/aux/*/gamma` and their
  readers go, where nothing else uses them.
- A strip above the water gives no element.
- The limit of 96 elements goes to 256. The POC has 82 strips, and its struts add 8 each.
- The density comes from the run, not 1000.
- Tests: total vertical element force equals the sum of the strip forces; a turned wing; a dry
  strip; a stale message fades in 0.5 s as today.

## Task 5. Measure

| # | Measure | Pass |
|---|---|---|
| M1 | Page height against the core at the boat, live MiniPOC in the 450 component sea | under 5 mm on the CPU height |
| M2 | Foil wave height of the page (`reference.ts`) against the linear elevation of the HS free surface, `(U / g) u` at the plane, same forces, 6 m/s and one lower speed, 1 to 10 m behind the foil | reported: amplitude, wavelength, position. No band before the first run |
| M3 | Step time and late steps with the page open: calm, 225, 450 components (gate 3); reader on and off for the strip forces (part of gate 2) | reported against today; Denis rules, as in block 14 |
| M4 | Page frame rate for the same cases, and the CPU time of the height sums | reported; if the sums take much, a small height grid round the boat replaces the repeated sums |
| M5 | Screenshots: calm, sea, foil waves | shown to Denis |

M2 needs one source check first: the elevation formula for the total linear velocity at the
plane, read in the corpus. M3 on the laptop is not the record; the RTX 5060 Ti machine is.

Then: the full tiers one time, the page `docs/validation/live_desk.md`, `desk/web/README.md`.

## Order

1 and 2 give the sea and can be shown alone. 3 and 4 give the foil waves. 5 is last.

## Limits that stay

- The foil waves of the page go on in time and in the sea of its own box. The solver uses a steady
  formula. They can agree in steady flight only.
- The page waves do not act on the boat. Spray, foam and ripples are visual.
- The mesh of the water sets the shortest wave that has a shape.
