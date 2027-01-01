# Free surface (stage 5)

Date: 2026-12-08. State: APPROVED by Denis 2026-12-08 ("ok"). Approach 1 with the universal wave table chosen by
Denis on 2026-12-08 ("ok"). Take-off and low speed are in the envelope of this stage (Denis,
2026-12-08, "yes"), so the wave part is in this design, not in a later one.

Recon reports (not in the repository): `~/claude-scratch/2026-12-08/stage5-recon/`
`A-corpus-free-surface.md` (corpus), `B-code-seams.md` (this repository), `C-earlier-code.md`
(hydrosandbox, hydrosandbox2, fcs-sandbox2 method only). Tags in this text: SOURCE (corpus, with
the cite key), READ (code), MEASURED (a record), ESTIMATE, GAP (no source).

## 1. Intent

Denis, 2026-12-08: the goal is accurate authority for the controller and an accurate envelope.
He chose stage 5 (free surface) before stage 4 (beams) for this reason (19.38).

Today the water is unbounded. A foil at ride height runs at about one chord or less below the
surface, where the surface changes the lift slope, the flap lift and the downwash on the elevator.
`wadlin1955` already shows a 3 % loss of lift slope at 3.84 chords (record C10 of
`docs/validation/lift.md`). The free craft is not stable in roll in unbounded water (19.34:
1.46 1/s on the boat, 0.67 1/s on the MiniPOC), and the buoyancy wets each part in full, also
the part of a strut above the water (19.32). These wait for this stage (19.35 ruling 9).

At low speed (take-off) the gravity waves of the foils matter. SOURCE `walree1999` Table 5.2
(AR 6, h = 1 c): the wave part changes the lift by 11.5 % at a chord Froude number of 1.6, 4.3 %
at 3.2 and 0.9 % at 6.4. SOURCE `walree1999` §5.4 and `godo2023` §2.8: the wave part changes the
mean flap angles (the trim authority) more than the motions. SOURCE `morch1992`: the wave part is
strong between foils that are several spans apart, as a front foil and an elevator are.

## 2. Goals, non-goals, anti-goals

Goals:
- G1. The flow step knows its pose against calm water: the depth of each point, at each step,
  in both engines.
- G2. The negative image of all vorticity (bound rings, junction patch triangles, wake rings) in
  every velocity sum: the matrix, the right side, the loads, the free-wake convection.
- G3. Struts and foils cut at the instantaneous calm-water plane: dry rings carry no
  circulation; the ring that the plane crosses is clipped. The buoyancy, the section drag and the
  lift factors see the wet part only.
- G4. The steady wave part (Kelvin-Havelock, `morch1992` horseshoe kernel) from one universal
  table, for every craft, speed and attitude, in the steady solve (exact) and in the march (one
  step of lag, approach 1).
- G5. A height is a real input: trim, captive cases, `linearize` and the free flight use it.
- G6. Both engines (reference NumPy fp64 and Warp fp32) as twins, as today.
- G7. The MiniPOC step at 6 m/s with `lift="factors"` and the wave part stays under 4 ms (gate),
  or the build stops and reports (section 8, check S1).

Non-goals:
- Incident waves and orbital velocity (stage 6). The image is about the calm plane, not about a
  local wave surface.
- The unsteady (transient) wave part (`walree1999` §4.5, App. B): its memory convolution costs too
  much (`godo2023` §2.8 says the same of their unsteady form).
- Ventilation, a foil that breaks the surface, broach and re-entry (stage 8). Here they get a
  health line only.
- Beams (stage 4); the propeller jet (a small design after this stage, 19.38).
- New CFD runs (CFD is set aside, 2026-12-07).

Anti-goals (a failure even if it runs):
- A cut-off, a factor or a floor tuned so that a check passes.
- A refusal that stops a flight in the middle (the lesson of hydrosandbox2: refusals met only in
  flight ended that project, recon C §3.9). Out of range values give a health line and a stated
  clamp, not a stop.
- A per-craft table with an attitude axis (hydrosandbox2 added one axis after each failed flight,
  recon C §3.8).
- A result with the free surface off that changes (the results of stages 2 and 3 stay when
  `free_surface="none"`).

## 3. What exists today (recon B, `main` f9f47c5)

- The wake is the free ring wake of 19.31 in both engines. There are no particles (recon B
  finding 1). So "the image of the rings and of the particles" of 9.5 means the image of the
  bound rings, the junction patch triangles and the wake rings.
- No strut is cut. Each strut lattice runs over the full span of the craft file. MiniPOC: struts
  from body z -0.04 to +0.29 m, foils at +0.28 to +0.29 m (MEASURED, recon B finding 2). The text
  of 9.5 ("struts cut at the calm plane of the trim") does not agree with the code.
- The flow step has no pose. The engines take `nu` and the joint angles only
  (`ref/step.py:254-265`, `sim/engines.py:305`, `sim/advance.py:1121`). `State._position` starts at
  zeros (`sim/advance.py:431`). The trim takes `flight.height` with the role "no effect"
  (`sim/trim.py:996-997`). A captive case refuses height and attitude (`case/cases.py:57`, `:129`;
  19.8).
- The Warp engine makes the whole influence matrix each step (`dev/step.py:722-723`). Its
  preconditioner (`dev/solve.py:72-90`) is the inverse of the own block of each rigid group in
  unbounded water at zero angles, with 5 Bi-CGSTAB iterations. The reference engine makes its
  inverse again when the key changes; in a free flight the key changes at each step already
  (`ref/step.py:879-890`).
- Buoyancy: `sim/statics.py:89-157`, each part wet in full, used by the trim, `advance` and
  `linearize`.
- Cost (MEASURED, `docs/validation/lift.json` C8, b17ca7c): MiniPOC 6 m/s `factors` 2.527 ms
  (graph 2.062 ms), `coupled` 3.624 ms. No per-kernel split of the present graph exists.

## 4. Approaches (Denis chose 1, 2026-12-08)

The parts that do not change between the approaches: the pose in each step, the cut at the
waterline, an exact mirror, and the wave part from one universal table. The approaches differ in
how the image and the wave part enter the solve.

1. **Image in every velocity sum; wave part on the right side of the march with one step of lag
   (chosen).** The exact mirror enters the matrix, the right side, the loads and the wake at
   each step. The wave part uses the circulation of the step before in the march; in the steady
   solve it is in the matrix, with no lag. This is the form of `godo2023` §2.8 (wave velocity
   linear in the bound circulation, one product a step) and of hydrosandbox2. Cost ESTIMATE:
   MiniPOC 6 m/s `factors` 3.6 to 4.0 ms. Risk: the effect of the lag in a manoeuvre was never
   measured; this design measures it (check W4).
2. **Image and wave part both in the matrix at each step (the fcs-sandbox2 way).** No lag, but a
   table read for each pair at each step: fcs-sandbox2 paid +1.9 ms. ESTIMATE about 5.5 ms: fails
   the gate.
3. **As 1, with the image of the far wake cut off past a length.** Cheaper, but the cut-off length
   has no source. Not used. A fallback only, if check S1 fails, and then only as a new decision for
   Denis with a measured band.

Inside approach 1, the table form (Denis chose the universal table, 2026-12-08):
- The per-craft matrix of `godo2023` (Q over speed and height, small roll and pitch): has a
  source, but holds for small roll and pitch only, and is large for a ring lattice (ESTIMATE
  0.7 GB for the MiniPOC before coarsening).
- **The universal table (chosen)**: the `morch1992` kernel depends on a pair only through
  a = k0 dx, b = k0 |dy|, z' = -k0 (z + zeta) (with k0 = g/U^2, in the `morch1992` frame), times
  k0^2. So three or four functions of (a, b, z') hold for every craft, speed, attitude and flap
  angle. The arrangement is the fcs-sandbox2 method (recon C §4.1); the physics is the `morch1992`
  kernel, with no new term.

## 5. The physics, with sources

### 5.1 Pose and depth

- Calm water is the plane NED z = 0. `flight.height` is the height of the body origin above calm
  water, positive up (`conventions.py:21`). The body origin is at NED z0 = -height.
- With `n = R^T e_z` (the down unit vector in body axes, the vector that `statics._wrench`
  already makes), the depth of a body point x is d(x) = z0 + n . x (positive in the water), and
  its mirror point is x~ = x - 2 d(x) n. Yaw does not enter. (Geometry, no physics.)
- The flow step of a march runs at the pose of the state at the start of the step, as the weight
  and the buoyancy do today (`sim/advance.py:1129`).

### 5.2 The negative image

- SOURCE `young2003` §4 eq. 19-21: phi = 0 on the plane (the limit of an infinite Froude number);
  each element gets an image of equal strength and opposite sign; the wake dipoles are imaged too
  (eq. 21). SOURCE `walree1999` eq. 4.35/4.36 (G0 = 1/R - 1/R0), eq. 4.56-4.58 (each vortex element
  and its image). SOURCE `godo2023` §2.6 eq. 11: the bound, trailing and deformed wake lines are
  mirrored with a minus sign. SOURCE `faltinsen2005` §6.8.2 Fig. 6.50: the image wake sheet has the
  same vorticity as the wake sheet.
- For a vortex ring, the negative image is the ring with its corners reflected about the plane, in
  the same corner order, with the same circulation: a horizontal segment keeps its direction, a
  vertical segment turns over (recon B §1.1, a derivation; to be proved by check I1).
- Form in the code (ESTIMATE, recon B §1.1): v_img(x) = -M v(x~), with M the reflection and v the
  velocity of the real sources. So the image enters as mirrored target points through the present
  velocity kernels, with no new source buffer. A matrix entry gets -(M n_i) . v_j(x~_i).
- The image is in every sum that has a real source: the matrix (bound rings, patch triangles), the
  right side (wake rings), the loads at the segment middles, the free-wake convection, the captive
  steady matrix and its straight wake.
- The image is exact (closed-form Biot-Savart on the mirror), never a quadrature. Lesson of
  hydrosandbox: a quadrature of the wake image gave a false anomaly at high Froude number (recon
  C §2.2).

### 5.3 The cut at the waterline

- SOURCE `young2003` §4.1: the solve is for submerged panels only; panels above the surface, and
  panels that the surface cuts, get phi and dphi/dn = 0, with no re-panelling. SOURCE `kinnas1993`
  eq. 20: a split panel "can be applied" (`young2003` §4.1 names it). SOURCE `walree1999` §4.5:
  only the submerged parts are considered; the submergence may vary in time.
- AMENDED 2026-12-08 (Denis, "yes" to option b, after Task 2 measured the first form). The first
  choice of this design was the split form: a ring that the plane crosses clipped to its wet part.
  MEASURED on the MiniPOC (reference, "image"): a thin clipped ring next to its own image gives a
  force of about 1/(its width): the strut Fz jumped 11.6 N for 0.25 mm of height (band 0.40 N), the
  craft Fz 28.9 N across one ring edge, the strut side force up to 20 N at 2 deg pitch, and a ring
  edge on the plane gave a singular matrix. That form is not used.
- Choice of this design: the wetted-span layout for struts. At each step, a strut that the plane
  crosses (its root end in the water, its other end above the plane) keeps its strip count, and
  its strip node lines are laid out again between its root node line and the plane, along each
  chordwise station of the lattice surface. The top node line lies on the plane. So no strut ring
  is dry or thin at a ring edge, and the forces change smoothly with the height. SOURCE
  `walree1999` (the non-linear simulation varies the wetted length of surface-piercing foil parts
  with the submergence; the lattice detail is not given). The same idea in fcs-sandbox2 (each
  element laid out over its wetted span; method only, claimed by fcs-sandbox2, not checked).
- Foils (lifting parts that are not struts) that the plane crosses: the zero form of `young2003`
  §4.1 (each ring with a corner above the plane is dry), with the health line that a lifting foil
  cuts the surface and that ventilation is not modelled (stage 8). The force jumps at ring edges
  are a stated limit of this case, which is outside the model.
- A whole part with no corner below the plane (depth > 0) is dry. A strut with both ends above the
  plane and a wet middle takes the zero form of the foils and a health line.
- A dry ring: an identity row, a zero column and a zero right side (circulation 0), so the device
  keeps a fixed size. Its trailing-edge ring sheds rings of zero circulation.
- The new wake row of a laid-out strut starts at its new trailing-edge nodes; the older rows stay
  where they are (no source; a small kink in the wake when the waterline moves).
- Strip arrays (section drag, lift factors: width, area, point) come from the laid-out geometry.
- The top segment of a laid-out strut lies in the plane, on its own image. SOURCE `navalhydro1990`
  (Newman and Xü): with the negative image the spanwise lift is zero at the surface (its slope is
  not). The present cut-off of `segment_velocity` gives 0 for a point on the line of a segment.
  Check I3 shows the strut loading goes to 0 at the plane as the strip count grows.
- AMENDED 2027-01-01 (two causes of a false strut force of 1 to 29 MN, `docs/validation/failures.md`
  section 5): (1) the middle of a chordwise segment of a strut gets no velocity from the image of its own
  segment, so an end just below the plane has no force of 1 / depth; (2) the collocation point of a laid-out
  ring keeps its uncut place in its ring (`katz1991` §12.3). Sources, gaps and cost if wrong:
  `reference.loads` and `reference.cut` rule 2.

### 5.4 Buoyancy

- SOURCE `newman2018` §6.16: linear hydrostatics; the buoyancy is the weight of the displaced
  water below the calm plane. Each part's loft is clipped by the plane at each step; the volume
  and its centroid below the plane give the buoyancy force and its point.
- GAP: no hydrofoil source for a partly wet part. The clip is the general rule, stated as such.
- The force rule of 19.32 (`fossen2011` §4.1, force R^T (0, 0, -rho g V) at the centroid) stays.
  The clip is host work between the start and the end of the graph, so it can hide behind the
  graph (lever H1 of the step-time design).

### 5.5 The wave part

- SOURCE `morch1992` eq. 2.2.15, App. A, App. B (also `walree1999` §2.5 eq. 2.34-2.48, `godo2023`
  §2.8 eq. 10-15): the potential of a half-infinite horseshoe vortex under a linearised free
  surface (deep water, k0 = g/U^2) is I1 (the line and its mirror) + I2 (local waves) + I3 (the
  wave train, downstream only). I1 is already the image of 5.2, so the wave part is I2 + I3 only
  (as hydrosandbox2, recon C §3.2: I1 here would count the image twice).
- The kernel is the corrected Newman spelling of hydrosandbox2 (recon C §3.2, §7.1): the App. B
  misprint (+2/v1, not +2/v0; found also by fcs-sandbox2 on its own), the App. A sign of u, and the
  factor-2 fault of the hydrosandbox port removed. The x column (dI/dx), which `morch1992` drops as
  second order, is kept: on a lattice, u_x times a spanwise circulation gives a vertical force.
- I2 by pole subtraction (closed-form principal value at the pole, then a quadrature on each
  side), not by the symmetric rule of hydrosandbox2, which did not converge at 0 of 16 poses (recon
  C §3.8 item 3). I3 by the Hally (1994) substitution t = tan(theta) (`godo2023` §2.8,
  `walree1999` §2.5). The pole position: `godo2023` §2.8 and hydrosandbox2 give opposite signs
  (recon C §3.2); check W1 decides it by the identities.
- Sources of the wave part: the bound vorticity only, with straight trailing legs along the
  `morch1992` x axis (the horizontal direction of the onset). SOURCE `godo2023` §2.8 (only the bound
  circulation makes waves; the dynamic wake does not) and §2.5.2 (the wave part does not convect
  the wake). The lattice is a sum of horseshoes: a ring of circulation G is a horseshoe on its
  front spanwise segment (+G) and one on its rear spanwise segment (-G); for a trailing-edge ring
  the rear horseshoe is the wake. So each spanwise bound segment is a wave source with its net
  circulation. (Algebra of the lattice, no physics.)
- Receivers: the collocation points (right side) and the segment middles (loads). Not the free-wake
  nodes (`godo2023` §2.5.2).
- Struts that pierce the surface have no wave part, as source or as receiver; they keep the image.
  SOURCE `godo2023` §3.2.1 (not for surface-piercing systems); SOURCE `chen2018` (title and
  abstract: the waterline integral of the time-domain Green function is ill-posed for a piercing
  body; to be read in full before any change of this rule). The rule is per part kind (every strut),
  so the builder does not have to judge which strut pierces the surface.
- The universal table: the wave velocity of one segment of length ds and dihedral beta, per unit
  circulation, is (1/4 pi) k0^2 ds times a sum of the table functions of (a, b, z') with sin(beta)
  and cos(beta) (recon C §4.1). Five functions: the three of fcs-sandbox2 (with F_zy = -F_ez) and
  two for the x column (its sin(beta) and cos(beta) terms, d2I/dx deta and d2I/dx dzeta; no
  relation between them is known). A test on a flat foil (beta = 0) reads only one x function, so
  W2 includes foils with dihedral. The
  frame: z up, x along the horizontal onset, as `morch1992`; the change to FSD body axes is a
  rotation, and each term in k0 (z + zeta) changes sign (recon A §2.3).
- A swept or sideslipping source segment is projected on the plane normal to the `morch1992` x
  axis (the kernel is for segments in that plane). No source; a stated limit.
- The source point: one point per segment (mid-span times ds) where the table is smooth; near
  pairs need more span points (recon C §7.2 item 1). The builder sets the rule by check W2.
- In the steady solve (captive, trim stage 1): the wave part is in the matrix, with no lag.
- In the march: the wave velocity at the collocation points comes from the ring circulation of
  the step before (approach 1, `godo2023` eq. 16-17). The first step of a march takes the
  circulation of its start state (a trim or a captive result), not zero. The loads take the
  wave velocity of the circulation of the present step (after the solve, no lag).
- Forces: Kutta-Joukowski at the segment middles with the wave velocity added, as the image. So
  the wave drag and the wave lift come out of the present force rule (`walree1999` eq. 2.65-2.69 do
  the same). The Havelock far-field (Kochin) wave drag is a check, not a force (check W3).
- The speed U of k0: the horizontal speed of the body origin through the water. Below a stated
  low speed (`Solve.wave_min_speed_ms`, builder sets the default from the table range), k0 uses
  that speed and a health line says so.
- Depth floor: a source or receiver above `morch1992` §2.5's floor of 1 mm takes the floor and is
  counted in a health line.

### 5.6 Strut drag at the waterline

- SOURCE `walree1999` eq. 2.111: spray drag of a piercing strut C_Ds = 0.24 on the area t^2 (t the
  strut thickness at the waterline). Added to the drag terms of 19.36 on each strut that the plane
  crosses.
- SOURCE `walree1999` eq. 2.112: strut wave drag C_Dw = 2.0 - Fn_c for 0.5 < Fn_c < 2.0 (area
  t^2). Outside that range the source gives no value: 0 above 2.0 (the formula goes to 0 there), and
  a health line below 0.5.
- Eq. 2.108-2.109 is not used: the source gives it for inclined shafts, not for struts
  (correction of 2026-12-25; the ventilation is in `2026-12-25-ventilation-design.md`).

### 5.7 Wake nodes at the plane (gap)

- GAP: no source gives a rule for a wake node that comes to the plane or crosses it, or for a
  wake element near its own image (recon A §1.3; also report M A8 of 2026-11-19). The negative
  image sets the horizontal velocity to zero on the plane and doubles the vertical one, so a node
  near the plane can cross it.
- Rule of this design (numerical, no physics source): a free node that ends a step above the plane
  is put back on the plane (its depth set to 0) and counted; the count is in a health line. The
  image of a strut's wake near the plane meets the real wake: the present core rule
  (`side_radius`) applies to the pair; no source.

## 6. The interface

Builder names where marked; the rest is decided here.

- `hs.Solve.free_surface`: `"none"`, `"image"` or `"wave"` (image and wave part). `"image"` stays
  for tests, comparisons and the image limit of `faltinsen2005` §6.8.1. The default is `"wave"`
  (decision D1, section 9).
- A height is needed when `free_surface` is not `"none"`: the trim takes `flight.height` as a
  pin with an effect; a captive case takes height and attitude again (19.8 reversed); `State`
  starts at NED z0 = -height. A missing height gives a teaching error that names the field.
- Incidence in a captive case with `free_surface` not `"none"` is given as pitch, not as a
  vertical velocity (decision D3, section 9). A captive case with a vertical velocity component
  in the earth frame is refused at build with a teaching error: it tells the user to set the
  incidence with `pitch`. A craft that moves up or down through a fixed surface is not a steady
  case, and its straight wake can cross the plane. With `"none"` the old form stays.
- A `Prescribed` march takes a start height and attitude; the pose is integrated from its velocity
  laws (rates included), so the pose and the velocities agree. Its first step starts from the
  steady solve at the start state, as a march from a trim does.
- When the table is missing, a run with `"wave"` stops at build (not in a step) with a teaching
  error that gives the command of the table script. A new machine builds the table one time.
- `linearize` gets a height column; its roll and pitch columns get the flow part, measured in the
  same way as the other columns.
- The density stays on `hs.Solve` (`mesh/solve.py:371-372` says it moves to a sea record with
  the sea); the sea record comes with stage 6 waves, not here.
- Health lines (new): a lifting foil cuts the surface (ventilation not modelled, stage 8); a wave
  source or receiver at the depth floor; speed below `wave_min_speed_ms`; a wake node at or above
  the plane (5.7); the steady wave part in unsteady motion is a stated limit of every march with
  `"wave"` (one line in the build notes, not each step).

## 7. The engines

- Reference (fp64): the oracle. `StepInput` gets the pose (z0 and n). It makes the depth and the
  mirror of each point in NumPy, the cut geometry, the wave part by direct table reads. The inverse
  cache key takes the pose (in a free flight it already misses at each step).
- Warp (fp32, one captured graph): four more floats in the pinned inputs (z0 and n), as the gust
  values (`dev/geometry.py:238-253`, `:299-303`). The cut runs first, BEFORE the geometry
  launch (`surface.launch_cut` before `geometry.launch_geometry`; ruling of task 5): it lays out
  the rest points of each crossed strut from the plane of its rigid group, so the geometry launch
  moves the laid-out points, one layout for each step (rulings R4 and R5 of task 2 follow from
  this order). One kernel after the geometry (`surface.launch_mirror`) makes the depth and the
  mirror of each point (collocation points, middles, active wake nodes). The velocity launches
  run again on the mirrored points, adding into the same outputs. The wave part
  is one gather of table reads per (receiver, source) pair plus a sum: (224 + 466) x 224 pairs on
  the MiniPOC (ESTIMATE, about 0.15 M pairs). No allocation in the graph: every new array is sized
  at build.
- The table: built one time in fp64 by a script (outside `src`, as `scripts/make_tables.py`),
  stored in fp32, cached on disk with a key of the kernel source and the grid (hydrosandbox2 and
  fcs-sandbox2 do the same). ESTIMATE: about 21 M nodes, five functions, about 420 MB on the
  device; build about 50 min on one CPU core (recon C §7.2 item 4). The engine loads it at build,
  never in the step. The GPU budget rule of this machine applies (16 GB shared): the table is
  loaded once per process. Tests use a small table.
- The preconditioner of the Warp solve: the group inverses are made at the start pose with the
  image (not in unbounded water at zero angles). The residual band of `dev/compare.py` shows a
  miss as the pose moves; check S2 measures it in a heave and a roll. If the band fails, more
  iterations is the first lever; the count is a measured decision recorded in the Results.
- The twin band stays RUN_BAND 1e-4 for the march with `"image"` and `"wave"`.

## 8. Checks

Bands below were proposals; Denis approved them with the design on 2026-12-08 (D2).

Identity checks (no data):
- I1. With `"image"`, the horizontal velocity of an element plus its image is 0 on the plane
  (`young2003` eq. 19), for a horizontal and a vertical segment, a ring, a patch triangle, a wake
  ring. Band 1e-12 (reference).
- I2. With `"image"`, a deep foil tends to the unbounded result: at h/c 20 the lift within 0.1 %
  of `"none"`.
- I3. A cut strut: continuous force against height across a ring edge (no step larger than the
  change between two heights 1 mm apart, times 3); the strut loading tends to 0 at the plane
  (`navalhydro1990`).
- I4. Twin: reference against Warp, captive and march, `"image"` and `"wave"`, within the bands of
  today (RUN_BAND 1e-4).

Wave kernel and table:
- W1. The identities of the hydrosandbox2 tests (recon C §3.5), written again: the Newman and the
  Havelock spellings agree (1e-5); far downstream the mean wave part is -2 times the biplane image
  (`morch1992` §2.2.3); the free-surface condition holds; k0 to 0 (infinite Froude number) gives the
  negative image limit, k0 to infinity the rigid lid (`navalhydro1990`; recon C §3.5 states these
  limits the wrong way round; the hydrosandbox2 tests have them right); waves only downstream; App. B and the x column equal finite differences of
  App. A. A planted sign flip or a halved wave train must fail one of them.
- W2. The table against the direct kernel at random pairs in its range: relative error band 1e-3 of
  the wave part (proposal); the span-point rule of near pairs set here.
- W3. The total free-surface drag (image + wave, Kutta-Joukowski) against `wu1953` D2 + D3 + D4
  (eq. (28) plus eq. (29)), on the AR 6 wing of W5: record, no band. Second line: the wave
  Kutta-Joukowski drag against the far-field D4 alone (KJ/D4). (Amended 2026-12-09, Denis,
  stage 5 decisions item 2: the first text, "Kutta-Joukowski against the Havelock far-field
  Kochin sum", did not fit the image split of the code, whose image drag is about -(D2 + D3).)
- W4. The lag: a march settled at a trim against the steady solve with the wave part in the matrix
  (band: the settled difference of today plus 1e-3 in lift, proposal); a fast heave (the
  `walree1999` §5.2 heave: amplitude 0.75 c about h = 1 c, k = 0.25) with the lag and with the wave
  part solved again inside the step: the difference is recorded, no band.
- W5. `walree1999` Table 5.2 (AR 6, rectangular, uncambered, h = 1 c): the ratio "wave"/"image" of
  the lift, at Fn_c 1.6, 3.2 and 6.4. Band 1 % on C_Zr (proposal; hydrosandbox2 reached -0.0144 %
  at one point). C_Xr: record only (its sign is unclear in the corpus copy, recon A §6). This is
  computed against computed.

Measured data (digitised again from the corpus; no fcs-sandbox2 data):
- M1. `wadlin1955` AR 4 (h/c 0.59, 1.09, 2.09, 3.09, 4.09) and AR 10 (0.84, 3.84): the lift slope
  at depth over the slope of the deepest run (ratios, so the tank effect and the zero angle drop
  out). Band 3 % for h/c of 1 and more (proposal; `godo2023` reached 2 % there), record at 0.59
  and 0.84. Replaces the estimate of C10.
- M2. `morch1992` configuration I tandem (via `walree1999` Fig. 3.16): rear-foil ratios. Record,
  no band (geometry mostly known; strut count lost in the OCR, recon A §4.1).
- M3. `day2019` Moth T-foil, flap at 457 mm and 100 mm: record, no band (geometry scaled from
  drawings; zero angles uncertain).
- M4. `martinezbarbera2025` kitefoil: the ratio of the shallow rows to the deep rows. Record. A
  ratio takes out the incidence datum, the first suspect of the failed stage-3 tank check (19.38).

Step time and solve:
- S1. MiniPOC 6 m/s, `lift="factors"`, `free_surface="image"` and `"wave"`, median of
  `sim.advance`: gate 4 ms. Measured in the first task, before the cut and the wave part are
  built. If the `"image"` step is above 4 ms, the build stops and reports to Denis; nothing is tuned.
  `"coupled"` with a free surface is measured and reported, not gated (ESTIMATE 4.7 to 5.1 ms).
- S2. The Warp residual against its band in a heave of +-0.5 chord and a roll of +-10 deg on the
  MiniPOC; the iteration count.

Behaviour (record, no band):
- B1. The roll pole of the free MiniPOC and of the boat with `"wave"` (unstable in unbounded water,
  19.34).
- B2. The MiniPOC trim at 3, 4.5 and 6 m/s: `"none"`, `"image"`, `"wave"` (pitch, flap, thrust).
- B3. The free-surface height derivative of the lift of each foil at the trim (the new `linearize`
  column).

## 9. Decisions for Denis

- D1. The default of `free_surface`. DECIDED by Denis 2026-12-08 ("yes" to the recommendation): `"wave"`. A craft that flies is always near the
  surface, and in unbounded water the free craft is not stable in roll, so a flight in unbounded
  water is not a real case. With `"wave"` as the default, every trim, flight and captive case of a
  craft needs a height; the validation wings (rectangular, elliptic, Weber-Brebner) set `"none"`.
  The frozen baseline changes by one ruled change section with digests: up to about 4,568 flow keys,
  plus 1,082 mesh and layout keys if the cut moves geometry keys (ESTIMATE, recon B §6). The other
  form: `"none"` as the default, and `"wave"` by choice; no frozen key changes.
- Build order (builder, recorded here): the plan builds with `"none"` as the default and changes the
  default to `"wave"` in its last task, in one ruled baseline change with digests.
- D2. The bands of section 8 (I1 to I4, W2, W4, W5, M1, S1). DECIDED by Denis 2026-12-08 ("ok"):
  the proposals stand.
- D3. Incidence of a captive case near the surface. DECIDED by Denis 2026-12-08 ("a"): refuse a
  vertical velocity, with a teaching error to give incidence as pitch. The captive tests of crafts
  that set incidence by heave (`tests/validation/test_junction.py:30`, `:211`;
  `tests/validation/test_trim_engines.py:117`, survey by the builder) are rewritten with pitch when
  the default changes to `"wave"`; their records change in the same ruled baseline change. The trim
  is already level (`sim/trim.py:755-759`) and does not change. The other forms (pitch set from the
  velocity in secret; solve as given with one more wake rule) were not taken.

## 10. What changes in the main design

- 9.5: the order "image, then wave tables, then the cut" changes: the cut comes with the image
  (recon B finding 3: on an uncut strut the image of its dry rings falls on its wet rings). The
  attitude axis gap is closed by the universal table. "Stages 2 and 3 run with struts cut at the
  calm plane of the trim" is not true of the code; the text is corrected.
- Section 14, stage 5 exit check: `walree1999` Table 5.2 can only check the wave part against the
  image (it is computed); the measured checks are M1 to M4; "first CFD cases" waits for CFD.
- Section 16: the steady wave part and the strut cut are put in stage 5 (the text says stage 4).
- 19.8 (height and attitude refused), 19.11 item 1a and 19.17 item 4 (the waterline end of a
  strut), 19.27 decision 5 (the preconditioner), 19.32 (buoyancy wet in full; height "no effect"),
  19.34 (roll), 19.35 ruling 9: amended when built.

## 11. Left to the builder

The names of new modules, fields and health-line texts (except `free_surface` and its three
values); the table grid (axes, stretching, ghost nodes, read rule; recon C §4.1 is a start) and its
cache place; the span-point rule of near pairs (from W2); the default of `wave_min_speed_ms` from
the table range; the loft clip method; the order of the new launches in the graph; the test layout.
No new test above about 10 s without Denis; the table build is a script, not a test.

## 12. Gaps and stated limits

- The wake node at the plane (5.7): a numerical rule, no source.
- The steady wave part in unsteady motion: no source gives its error (19.x 9.5); `walree1999`
  Table 5.3 (heave) shows the unsteady wave part matters at Fn_c 1.6 and 3.2. Check W4 records the
  lag only, not this.
  Note 2026-12-31: the error is now measured (`docs/validation/wave_memory.md`): 3 to 7 % of the
  oscillating lift of the elevators of the MiniPOC and the POC, up to 11 % for the POC at 9 m/s, and 4
  to 19 % for foils 25 chords apart (`walree1999`, measured).
- The wave part acts through straight trailing legs, not through the free wake (`godo2023`
  §2.5.2).
- The zero-lift angle moves near the surface; a lattice cannot find it (`walree1999` §3.3 Fig. 3.8;
  `morch1992` measured it at h/s 0.38). So the checks compare slopes and ratios.
- The image on an aft foil at high Froude number (`preprint2024` §5.2.1): the image alone gives a
  lift rise on the stabiliser that RANS does not show; the wave part is the answer of this design,
  but no check here tests that case.
- The strut side force at a moderate Froude number: `faltinsen2005` Fig. 6.58 (AR 0.5) stays 25 to
  35 % above the image limit at Fn 2.4, but `breslin1959` says the coefficients stop changing above
  F = 2. The struts have the image only (5.5). Stated limit.
- `young2003` and `walree1999` are not in the corpus as PDFs; their equations cannot be checked on
  the page (recon A §6). New corpus faults are in recon A §6, for the owner of the corpus.
