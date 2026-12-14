# The sea (stage 6, first design)

Status: APPROVED by Denis in two steps. 2026-12-11: "continue" (read as: D1 to D5 stand), then
plan A approved ("ok subagent"). 2026-12-12, after plan A was built: "2 approv" to the question
"do you approve D1, D2, D3 and D5 as proposed": the wave plane (D1), the exit check (D2), no pod
pressure force (D3), the MiniPOC held at trim (D5). Plan A (the sea on the host) is built and
merged (section 13). Plan B (the sea in the engines) is not built. A builder check ran (a fresh
reader); its five questions are answered in the text (5.3 the wake, 5.4 the sum, 6.1 the
periods, 6.3 no free surface, checks P1, P2, F1, F2, decision D5).

Stage 6 of the roadmap ("Waves") is two designs. This one is the sea and its effect on the craft.
The second one is the sensors (height radar, VN300) and their faults in a sea. The split is a
proposal of the designer; Denis did not reject it.

Words: in this design and in the code, **sea** is the incident waves. **Wave part** stays the name
of the waves that the foil makes (`free_surface="wave"`, `solver/reference/waves.py`). New code
does not use "wave" or "waves" for the sea.

Records of the study (not in the repository):

- `~/claude-scratch/2026-12-11/waves-design/sources.md`: the equations and sentences of the
  corpus that this design cites, copied with their line ranges (items A to O). "Sources X.n"
  below points to it.
- `~/claude-scratch/2026-12-11/waves-design/code-recon.md`: where a sea connects to the code.
- `~/claude-scratch/2026-12-11/waves-design/spike/`: two throwaway calculations of this design
  (`plane_fit.py`, `row_cost.py`, with their results).
- `~/claude-scratch/2026-12-11/waves-recon/`: the study of the old wave code, the web study, the
  report of Denis on Mediterranean seas, and the throwaway calculation of second-order waves.

## 1. Intent

Denis wants to do manoeuvre studies, controller work and, later, hydraulic studies in a sea that
is like the real one. The first test site is near Valencia; the craft are the MiniPOC and the POC
(14 m, struts of about 2.5 m, a sea of about 2 m, short-crested).

His points, in his words or decisions (2026-12-11):

- The sea must be realistic, and he is not sure that the old simulator made realistic seas. He
  wants helpers that make a realistic sea, possibly from records, not a list of components typed
  by hand.
- No wave fronts that arrive. The fronts of the old node were not usable.
- Way 1 of three: a linear sea, made so that a second-order model can replace it later.

## 2. Goals, non-goals, anti-goals

Goals:

- G1. One record `hs.Sea`. Each way to make a sea (helpers, records, a file) gives the same
  thing: a table of harmonic components fixed in the world.
- G2. Helpers for realistic seas: one or two systems (wind sea, swell or decayed sea), each with
  a spectrum, a spreading and a direction; a seed; a report that says where the sea is against
  the limits of its sources.
- G3. The sea acts on the craft in the two engines: the water velocity of the sea at each point
  where the code uses a water velocity, and the free surface of each step at the local sea level.
- G4. The same seed gives the same sea. The sea is there at each place from the first step.
- G5. The interface between the craft and the sea is a query at points (a height, a water
  velocity). A second-order model can replace the linear one behind it.
- G6. Health lines, not models, for a part above the water and for a sea outside the range of
  its sources.
- G7. With no sea, each result of today is the same: 0 baseline keys change.

Non-goals (each with its reason):

- The sensors and their faults: the second design.
- Breaking waves, whitecaps, air in the water: no source gives a breaking rule for a linear sea
  (Sources I). They matter mostly for the height estimate (Denis), so they go to the sensors
  design and to stage 8.
- A hull in the water, slamming, "the sea reaches the hull": the craft has no hull part today.
- Ventilation and cavitation: stage 8. This design only says when a part is near or above the
  water.
- The pressure force of the sea on the parts (section 5.6).
- Finite depth: the model is for deep water. A depth input only checks the sea (section 5.1).
- Current and wind.
- A second-order sea (way 2) and a sea computed off-line (way 3).
- The change of a sea during a run with a fade (the ROS node needs it; section 6.4 keeps it
  possible).
- `density_kgm3` stays in `hs.Solve`. A move to the sea record changes the flow id of each
  solve; it is not needed for this stage.
- `hs.SineGust` stays as it is: it is a frozen gust with no decay, it does not move the wake,
  and the baseline keys of the gust cases depend on its path.

Anti-goals (a failure even if the code works):

- A sea that looks right and has no source: each number of a helper comes from the corpus or
  from a record, or the helper does not have it.
- A result that changes with the machine or the run for the same seed.
- A wave front, a start time or a place where the sea "is not there yet".
- Record data of Puertos del Estado in the repository (their use clause: no transfer to third
  parties).

## 3. What exists today (`main` ef9288f; `code-recon.md`)

- `hs.SineGust` is the only inflow. It goes in through `Prescribed(gust=)` only. It is read at the
  collocation points, the strip points and the segment middles. It is not read at the wake nodes,
  the pods, the junctions, the strut waterline drag or the propeller.
- The free surface is one plane, the calm plane NED z = 0, given to a step as `Pose(z0_m, down)`
  (`solver/surface.py`). About 15 files use it: the cut of the struts, the mirror image, the wave
  part, the lift factors, the buoyancy clip, the drag of the appendages, the health lines
  `FOIL_CUTS_SURFACE`, `STRUT_CUTS_SURFACE`, `SHALLOW_PART`, `WAKE_ON_PLANE`.
- The gravity direction of the weight and the buoyancy force is not this pose: it comes from the
  attitude of the state (`sim/advance.py:830-836`).
- A step does not know the x and y position, the yaw or the time. The state of a free flight has
  them (`sim/advance.py:478-492`).
- `hs.HeightRadar` is a part with no reading. There is no hull part. Pods have drag and buoyancy,
  no added mass.
- The MiniPOC step takes 3.05 ms against the gate of 4 ms (`docs/validation/free_surface.md`).
- `vessels/poc/poc.py` is the front foil only. It is not a flight craft.

## 4. Approaches

Three ways were shown to Denis on 2026-12-11.

1. **A linear sea with realistic inputs, replaceable.** A sum of linear components. Cheap, the
   same as the corpus sources for hydrofoil craft (`walree1999`, `martin1967`, `faltinsen2005`).
   Its error is known: the throwaway calculation gave a second-order part of the water velocity
   of 9 to 13 % rms at 1 to 2 m depth in the target wind seas (section 12).
2. **A second-order sea.** Adds the pair terms (`faltinsen2005` eq. 3.86, 3.87; `dnv2010`
   3.3.2.3). Better crests and troughs. The cost is N squared pair terms for each point; not
   measured. The corpus has the pair terms for long-crested deep water only (Sources H).
3. **A non-linear sea computed off-line and played back** (HOS-Ocean). The best water, but a
   stored field, a GPL tool, and a breaking model that is validated for long-crested seas only.

**Denis chose way 1** ("start designing approach 1 of the waves").

## 5. The physics, with sources

Axes: NED for the world (x north, y east, z down), body FSD for the craft. The height of the sea
`eta` is positive up; the surface is at NED z = -eta. A direction `toward` is the direction that
a component goes to, from north, positive to the east (the sign of the yaw).

### 5.1 One component, and the sum

For component i with amplitude a_i, frequency w_i, direction chi_i and phase eps_i:

    k_i   = w_i^2 / g                                          (deep water)
    psi_i = k_i (x cos chi_i + y sin chi_i) - w_i t + eps_i
    eta   = sum  a_i cos psi_i
    u_N   = sum  a_i w_i exp(-k_i h) cos chi_i cos psi_i
    u_E   = sum  a_i w_i exp(-k_i h) sin chi_i cos psi_i
    u_D   = - sum  a_i w_i exp(-k_i h) sin psi_i

h is the depth of the point (section 5.3).

- SOURCE `walree1999` eq. 4.23 to 4.25 (Sources A.3): the same sum, with z up; deep water.
  SOURCE `dnv2010` 3.2.2 Table 3-1 and `faltinsen2005` Table 3.1 (Sources A.1, A.2) for one
  component. SOURCE `dnv2010` 3.3.2.1 (Sources B.1): a real sea state "can be modelled as a
  summation of sinusoidal wave components"; random phases, uniform between 0 and 2 pi.
- SOURCE `walree1999` section 4.3 (Sources K.2.1): linear wave theory for the excitation is
  adequate for fully submerged foils "up to wave elevations where ventilation occurs".
- Deep water only. A component is in deep water when the depth is more than half its length
  (`dnv2010` 3.2.2.6, Sources A.1). `hs.Sea` takes an optional `depth_m`; `describe()` then gives
  the share of the energy in components that are not in deep water. The model does not change.
  Off Valencia the depth is about 25 m at 2.5 nautical miles (web study, not checked on a chart):
  a sea of Tp 5 to 6 s (length 39 to 56 m) is deep there; a swell of 8 s is not.
- No fluid acceleration and no pressure are computed (section 5.6).

### 5.2 Where the water velocity of the sea goes

Rule: at each place where the code makes the velocity of the water relative to a part, the
velocity of the sea at that place is added to the velocity of the water.

- The lattice: collocation points, segment middles, strip points (section drag, lift factors).
  SOURCE `walree1999` section 4.3: "The effects of incident waves on foil forces are accounted
  for by means of the orbital velocity components". SOURCE `martin1967` eq. 15, 17a, 52 (Sources
  K.4): the orbital velocity in the relative velocity of each foil segment and strut.
- The wake nodes, fixed wake and free wake: the node moves with the water. SOURCE `walree1999`
  section 5.2, "Wake roll-up effect" (corpus line 4064): "The wake shape for a lifting surface advancing in waves can be
  determined by adding the wave orbital velocity components to the velocity components induced at
  the wake element corner points." His Table 5.6 gives 0.03 % on the force amplitudes of the
  foil itself (beam waves, amplitude 0.5 chord). It is kept for the foil behind (the wake of the
  front foil at the aft foil); no source gives the size of that effect.
- The appendages (pods, junctions, strut drag at the waterline): the same rule. The onset at a
  point is the onset of the body plus the water velocity of the sea at that point (plan C,
  ruling C4; section 15). No source for a pod, a junction or the strut drag at the waterline in
  a sea; the rule is the definition of a relative velocity. Cost if wrong (designer): these host
  drag terms get a wrong inflow in a sea (the steady drag law at the relative speed at one point,
  with no unsteady term and no mean over the part). The size: the sea changes these terms by 4 to
  6 % of the largest calm value in the long test sea of plan C, task 1 (a regular sea of 6 m and
  60 s; 4.1e-2 to 5.8e-2 over its four function tests, measured). These places do not read the
  gust.
- The propeller (plan C, ruling C3; section 15): the advance speed is
  `(1 - w) (v_body - v_water) . axis` at the hub, with `w` the wake fraction of calm water.
  SOURCE `spyrou2006` section 4, the text at equations (6) to (9), read in the corpus: in a wave
  the inflow velocity of the propeller holds the local velocity of the water particles; the
  corrected velocity replaces `U` in the thrust equation, whose coefficients hold `(1 - w_p)`;
  the wake fraction is "customarily taken at [its] still-water value". The source does NOT give
  the sign and the form here: they are the definition of a relative velocity with the particle
  velocity of 5.1. Equation (8) of the source has its own axes and a factor `(omega - k U)` that
  the build does not use, and it takes the mean of the horizontal part over the propeller disc;
  the build takes the velocity at the hub point, along the propeller axis. A test (plan C,
  task 1) fixes the sign. Cost if wrong: the thrust ripple of a propeller in a sea.
- The water velocity of the sea is the velocity at the point, not a mean over the chord. SOURCE
  `faltinsen2005` section 6.12 (Sources K.1): the velocity at the foil centre is good when the
  wave is long against the chord; a length of 5 chords gives a factor 0.94. The lattice has
  several points along the chord, so it does not use this approximation.
- The foil's own free-surface effect (image, wave part) and the sea are added: SOURCE
  `walree1999` section 4.3: "When linear wave theory is used, it is consistent to use linearized
  free surface conditions as well".

### 5.3 The depth of a point, and the place of the free surface

This is the main choice of the design. The sources do not agree, and the data are thin.

- `walree1999` section 4.5 (Sources K.2.2 to K.2.4): the base method keeps the free surface at
  the calm plane; the depth of the decay is the depth below the calm plane (eq. 4.24, 4.29). His
  tests in waves agree with it for a wave amplitude of about 30 % of the submergence (corpus line
  4475). The main design (section 9.5) cites this section for "the foil is placed relative to the
  local wave surface". That is not what the section says in general: he gives it as "an
  engineering approach" for the non-linear method in high following seas, with a wave slope
  below 1 %, for the forces only.
- `martin1967` eq. 19 and 52 (Sources K.4): the submergence of each foil panel is its depth
  "below the instantaneous water surface", and the orbital velocity decays with that depth.
- `dnv2010` 3.3.3.1 (Sources G.1), Wheeler stretching: the linear velocity is read at
  z = (z_s - eta) / (1 + eta/d). For d to infinity this is z = z_s - eta: the depth below the
  local surface (one line of algebra by the designer). So the rule of `martin1967` is Wheeler
  stretching in deep water. `dnv2010` 3.3.3.4 says that Wheeler stretching with a linear record
  "underpredicts also at the free surface".

Choice of this design (**the wave plane**; decision D1 for Denis):

- At each step the host fits one plane to the height of the sea above the lifting parts (least
  squares at the fit points, in fp64). This plane takes the place of the calm plane in the pose
  of the flow step. So the cut of the struts, the mirror image, the wave part, the lift factors,
  the shallow limits and the buoyancy clip all see the local sea level. The gravity direction
  does not change.
- The depth h of section 5.1 is the depth below the wave plane, not less than 0.
- A setting keeps the other rule: `sea_surface="plane"` (default) or `"calm"` (the base method
  of `walree1999`: the calm plane for the free surface and for the decay).

Why one plane (MEASURED, `spike/plane_fit.py`; the craft layouts are typed by hand, rough; a
short-crested JONSWAP sea, 4000 instants, headings 0, 45 and 90 degrees):

| Place of the plane | Miss of the local sea height at the lifting points, rms (share of the submergence) | 99.9 % value |
|---|---|---|
| Calm plane | 19 to 42 % | 60 to 142 % (the foil is out of the water and the model does not see it) |
| One level plane at the mean sea height | 5 to 18 % | 19 to 80 % |
| One level plane for each foil | 1 to 13 % | 6 to 60 % |
| One fitted plane (this design) | 0 to 6 % | 2 to 25 % |

(POC layout at a submergence of 1.2 m in Hs 1 to 2 m; MiniPOC layout at 0.2 m in Hs 0.15 to
0.3 m. The slope of the fitted plane: rms 0.03 to 0.09 rad, 99.9 % value 0.08 to 0.28 rad.)

- One plane for each foil is worse than one fitted plane because a wide foil sees the slope of
  the sea along its span.
- One plane keeps the image an exact mirror (stage 5, design 5.2) and needs no change in the
  kernels of the free surface: the pose is already an input of each step.
- Limits, stated: (1) the plane has the mean slope over the craft, not the local slope at each
  foil; (2) the slopes are far above the 1 % of `walree1999`; (3) the free-surface condition on a
  plane that moves with the sea has no source at a high encounter frequency (head seas);
  (4) no measured case has a wave amplitude near the submergence, which is the case of the POC in
  2 m. COST IF WRONG: the image and the wave part are a correction of a few percent of the lift
  at a submergence above 1 chord and grow below it (stage 5), so the error is in the troughs,
  when the foil is near the surface. Check P2 runs the two settings against the one measured
  case.
- The largest miss of the plane at the fit points is an output of each step (metres).
- When the fit points do not fix a slope (a lone foil: all points on one line along the span),
  the plane is level in that direction: the least-squares answer of the smallest slope. A lone
  point gives a level plane. The checks P1 to P3 use a lone foil, so this rule is in them.
- **The wake against the plane** (question 1 of the builder check). The plane is fitted at the
  lifting parts and used for the whole wake. MEASURED (`spike/wake_miss.py`, the same rough
  layouts): between the front foil and the aft foil the plane misses the local sea height by 6 to
  12 % of the submergence rms (99.9 %: 21 to 50 %); aft of the last foil, to the end of the wake,
  by 23 to 65 % rms (99.9 %: 95 to 284 %). So wake nodes aft of the craft are often above the
  plane. Rule (designer; no source, as rule 5.7 of the free-surface design): the rule of stage 5
  stays as it is built, now against the wave plane: a free node that ends a step above the plane
  is put on the plane and counted in `WAKE_ON_PLANE`; a fixed wake node is not moved; the depth of
  the decay of a node is not less than 0. With `"calm"` the same rule runs against the calm
  plane. COST IF WRONG: the wake aft of the last foil is pressed against a plane that swings; no
  foil is behind it, so the effect on the forces is expected to be small (not measured). Checks
  P3 and F1 give the count of these nodes; P3 gives the change of the forces.
- A part above the water is flagged with the local sea height at its strips, not with the plane
  (section 5.5). Built in plan B at the fit points of the foils, for a point below the plane
  (section 14).

### 5.4 The spectrum, the spreading and the components

- **Spectrum.** JONSWAP, SOURCE `dnv2010` 3.5.5.1 to 3.5.5.3 (Sources C.1):
  S_J = A_gamma S_PM gamma^exp(-0.5 ((w - w_p)/(sigma w_p))^2), A_gamma = 1 - 0.287 ln(gamma),
  S_PM = (5/16) Hs^2 w_p^4 w^-5 exp(-(5/4)(w/w_p)^-4), sigma = 0.07 below the peak and 0.09
  above it. (The 2010 text prints "w^5" in 3.5.5.7; `dnvgl2017` prints w^-5.)
- **Peak factor.** If it is not given: SOURCE `dnv2010` 3.5.5.5: gamma = 5 for Tp/sqrt(Hs) <= 3.6;
  exp(5.75 - 1.15 Tp/sqrt(Hs)) up to 5; 1 above. For the target seas this gives 1.8 (Hs 1 m,
  Tp 4.5 s) to 2.9 (Hs 1.5 m, Tp 5 s). The report of Denis gives 2.4 for Italian wind seas
  (Piscopia 2003): a lead, the paper is not in the corpus.
- **Range.** SOURCE `dnv2010` 3.5.5.3: JONSWAP is "a reasonable model for 3.6 < Tp/sqrt(Hs) < 5".
  Outside: a line in `describe()`.
- **Periods.** A record that gives a mean period and not the peak period: SOURCE `dnv2010`
  3.5.5.4, Tz/Tp and T1/Tp as functions of gamma.
- **Steepness.** SOURCE `dnv2010` 3.5.4 (Sources F.1): Sp = (2 pi/g) Hs/Tp^2, limit 1/15 for
  Tp <= 8 s, 1/25 for Tp >= 15 s, linear between. A sea above the limit is not refused: a line in
  `describe()` and a health line. (The limits come from the Norwegian shelf, "expected to be of
  more general validity".)
- **Spreading.** SOURCE `goda1978` eq. 13 to 17 (Sources D.3), the form of Mitsuyasu:
  G(f, theta) = G0 cos^2S(theta/2), S = S_max (f/f_p)^5 below the peak and S_max (f/f_p)^-2.5
  above it; S_max = 10 for wind waves, 25 for swell with a short to medium decay distance, 75 for
  swell with a long decay distance. Defaults: 10 for a wind sea, 25 for a swell (the long peak of
  a Mediterranean sea is a decayed local sea in the report of Denis; a lead). `s_max=None` gives a
  long-crested system. Cross-check: `dnv2010` 3.5.8.7 gives a constant s of 4 to 9 for a wind sea
  and above 13 for swell (`dnvgl2017`: 5 to 15, above 15). GAP: no measured spreading of the
  Mediterranean is in the corpus.
- **Two systems.** SOURCE `dnv2010` 3.5.8.3: the sum of a wind-sea spectrum and a swell spectrum,
  each with its own spreading. The Torsethaugen spectrum is not used: it is fitted to Norwegian
  waters, and the two editions print different formulas (Sources E).
- **The sum of a short-crested system** is the double sum of the sources: N_w frequency
  intervals times N_theta direction cells, a_ij = sqrt(2 S(w_ij) G(w_ij, theta_j) dw_i dtheta_j).
  SOURCE `martin1967` eq. 63 to 66 (Sources K.4), `perez2005` eq. 2.73 and `fossen2011` 8.2.3
  (Sources B.5, B.6); `walree1999` eq. 4.25 and `faltinsen2005` 3.3 for a long-crested sea. The
  direction cells have equal width over 90 degrees each side of the main direction (the range of
  `dnv2010` 3.5.8.4; `goda1978` eq. 14 normalises G over the range that is used). The frequency
  intervals have equal width over the band.
- **Frequencies.** One random frequency in each interval. SOURCE `faltinsen2005` 3.3 and
  `perez2005` 2.10 (Sources B.2, B.5): this stops the repeat of the record. Here the draw is made
  for each cell (i, j), not for each interval i (designer): each component then has its own
  frequency. Two components with one frequency and two directions make a pattern that stands
  still in space, so Hs would change with the place. Check K5. (The spike `plane_fit.py` used one
  random direction for each component and a constant s; that form has no source and is not the
  form of this design.)
- **Amplitudes.** Fixed by the spectrum, not random. Then the amplitudes of each system are
  scaled by one factor so that 4 sqrt(sum a^2 / 2) is the Hs of that system exactly (designer;
  the cut of the band and of the direction range loses some energy). The Hs of a sea of two
  systems is the root of the sum of the squares. `dnv2010` 3.3.2.1 takes random (Rayleigh)
  amplitudes; not used: Hs would change with the seed.
- **Phases.** One random phase for each component, uniform from 0 to 2 pi (`dnv2010` 3.3.2.1).
- **Band.** From 0.5 w_p to sqrt(2 g / Hs), not more than 4 w_p. SOURCE `dnv2010` 3.3.2.4: the
  cut-off sqrt(2g/Hs) is given for the second-order model; it is used here so that the same
  components stay valid for way 2. SOURCE `dnv2010` 3.3.3.3 for 4 w_p. The lower limit has no
  source (designer; `faltinsen2005` 3.3 gives about pi/T2 for a Pierson-Moskowitz spectrum).
- **Number.** Defaults (designer): 25 intervals times 9 cells for a short-crested system (225
  components); 100 intervals for a long-crested system. They are arguments of each system. The
  sources differ: `fossen2011` 8.2.3 "50-100", `walree1999` 40 intervals, `dnv2010` 3.3.2.2 "at
  least 1 000" with dw = 2 pi / t for a record of length t. With 225 own frequencies the mean
  spacing gives about 85 peak periods (8 minutes at Tp 5.5 s) by the rule of `dnv2010`.
  `describe()` prints this length. More components cost time (section 7).

### 5.5 Health lines (no models)

- A strip of a lifting part above the local sea height, or shallower than the present shallow
  limit: the present lines `FOIL_CUTS_SURFACE`, `STRUT_CUTS_SURFACE`, `SHALLOW_PART`, now with the
  sea, plus one new line when the local sea height at a strip puts it out of the water while the
  plane does not. SOURCE `walree1999` section 4.3: ventilation in head waves "occurs when the
  wave amplitude equals or exceeds the foil submergence"; up to that instant the linear theory
  gives good lift variations. After the line the forces are outside the model (stage 8).
  Built in plan B: the three present lines read the plane of the step, and the new line
  `POINT_ABOVE_SEA` reads the local sea at the fit points of the foils (section 14).
- The sea is steeper than the limit of 5.4, or outside the JONSWAP range, or has energy in
  components that are not in deep water: one line at the first step, not at each step.
- Not here: a line for breaking (Sources I: the criterion B of `barthelemy2018` needs a
  non-linear crest) and a line for the hull (no hull part).

### 5.6 The pressure force of the sea: neglected (decision D3)

- Foils: SOURCE `faltinsen2005` section 6.12, eq. 6.202 (Sources K.1): the Froude-Kriloff force
  is the displaced volume times the vertical pressure gradient; "we will neglect it. The reason
  is that this term is small relative to other terms".
- Pods: the main design keeps it for pods with `brennen1982` eq. 24:
  F_i = -M_ij dU_j/dt + (M_ij + rho V delta_ij) dW_j/dt. This needs the acceleration of the water
  and the added mass M_ij of the pod. The simulator has no added mass of a pod, in any motion.
  ESTIMATE of the size, rho V a w^2 times 2: about 1 N for a MiniPOC pod (volume guessed at 0.6
  litre; Hs 0.2 m, Tp 2.5 s) against a weight of 545 N. Proposal: neglect it in this stage, give the bound from
  the loft volumes in the validation record, and change the sentence of the main design.
- Buoyancy: the volume below the wave plane (the same pose), along gravity. This is the
  long-wave part of the pressure force on a part that cuts the surface. ESTIMATE (strut sections
  guessed): 200 N for a POC strut in a 1 m crest, 0.6 N for a MiniPOC strut; below 0.5 % of the
  weight.

## 6. The interface

Names are proposals; the plan may change them, not the behaviour.

### 6.1 Making a sea

```python
sea = hs.Sea.regular(height_m=0.10, period_s=2.5, from_deg=0.0)           # one component
sea = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=2.5, from_deg=60.0, seed=1)
sea = hs.Sea.of(hs.WindSea(significant_height_m=1.5, peak_period_s=5.5, from_deg=60.0),
                hs.Swell(significant_height_m=0.6, peak_period_s=8.0, from_deg=110.0), seed=1)
sea = hs.Sea.read("valencia_2026-06-12.sea.csv")                           # a component table
sea.write("case.sea.csv")
print(sea.describe())
```

- `from_deg` is the compass direction that the waves come from, as the wave reports give it. The
  record holds `toward_rad`, reduced to [0, 2 pi) (Denis, 2026-12-12): two tables that differ by
  a whole turn in a direction are one sea.
- A relative path of a file (`read`, `write`, the readers of 6.2, the climate files) is read
  from the folder of the Python file that makes the call, as an outside file of a craft file
  is; from the current folder when the caller has no file (Denis, 2026-12-12).
- A system takes `peak_factor` (default: the rule of 5.4), `s_max` (default 10 or 25), the
  counts of 5.4, and, in place of the peak period, `mean_period_s` (T1 = m0/m1) or
  `zero_crossing_period_s` (Tz); exactly one of the three periods.
- `seed` is needed for a sea with more than one component: there is no default seed, so no two
  users get the same sea by accident and no run has a hidden random value.
- **The component table** is the one form of a sea: rows of amplitude, frequency, direction,
  phase. A sea made by a helper keeps its recipe (systems, seed) for the report. The identity of
  a sea is the digest of its table. A test holds the digest of one default sea, so a change of
  the synthesis is seen.
- `describe()` gives: Hs, Tp and direction of each system; the peak factor and where it comes
  from; Sp against its limit; Tp/sqrt(Hs) against the JONSWAP range; the number of components,
  the band and the record length of 5.4; with `depth_m`, the share of the energy not in deep
  water.

### 6.2 Records and the climate of a site

- `hs.Sea.of(...)` takes the numbers of any report: a bulletin, a hindcast partition (wind sea,
  first and second swell), a buoy.
- **Record files** (changed 2026-12-11 after the samples of Denis). Three readers, each gives
  the rows of a record by time; the user takes the row of one time and makes a sea:
  - A CSV file with named columns and a column map (time; height, a period and a direction of
    each system). This reads a table exported from a Copernicus Mediterranean product, with the
    variable names of the product as column names (`VHM0`, `VTPK`, `VMDR`, `VHM0_WW`, ...).
  - A SIMAR file as Puertos del Estado documents it (`puertosdelestado2026`, corpus lines 202 to
    236 and its Figure 5): text, columns separated by a tab, a first line "Valor nulo: -9999.9",
    a header of column titles, the date as `AAAA MM DD HH` (UTC), then Hm0, Tm02, Tp, the mean
    direction (from, 0 = N, 90 = E), the wind sea (height, direction), the first swell (height,
    mean period, direction) and the second swell (the same three).
  - A REDEXT buoy file as documented (`puertosdelestado2024`, corpus lines 211 to 290 and its
    Figure 5): the same form; the number of columns depends on the buoy; the wave columns are
    Hm0, Tm02, Tp, the largest wave, the mean direction, the peak direction and the directional
    spread at the spectral peak (degrees). A buoy gives no partition, so it gives a sea of one
    system. Its measured spread gives `s_max` by s = 2 / sigma^2 - 1 (sigma in rad; the
    definition of the spread of `innocenti2021` eq. A4 with the first circular moment s/(s+1) of
    cos^2s(theta/2); algebra of the designer). This is a measured spreading of the site, which
    5.4 lacks.
  - The readers find a column by its title, not by its position, and say which title is missing.
    The null value gives "no data", not a number. A system with no period or no direction of its
    own cannot make a system of a sea: the reader says so and offers the sea of one system from
    the totals. (The header of the example of `puertosdelestado2026` has a mean period for the swells only, and
    that period is the null value in all 8 rows of the example; its list of columns names no
    period of a swell. So a real SIMAR file probably gives no sea of two systems: the reader then
    refuses and offers the total, or the wind sea alone. No period is filled: no source. The wind sea
    then takes its period from the peak period of the total when the wind sea is the larger
    system. Designer; stated in the report of the sea.)
  - **The three samples of Denis are not real downloads** (`~/claude-scratch/2026-12-11/
    waves-design/samples/`). MEASURED: the wind-sea height is 0.70 of the total in each row of
    the Copernicus sample and 0.71 to 0.72 in the SIMAR sample, and Tp/Tm02 is 1.31 to 1.34 in
    each row; real records do not hold such ratios. The SIMAR and REDEXT samples do not have the
    documented layout (they have `#` lines, short titles, one swell with no period). So the
    readers follow the documented layout, not the samples, and the test files are typed in the
    documented layout with made-up numbers. The Copernicus sample has the real variable names for
    the totals but no period and no direction for its partitions.
  - No record data of Puertos del Estado goes in the repository.
- A climate table: the joint table of height and peak period of a site, and its table of height
  and direction, read from a file that the user keeps outside the repository.
  `climate.share(sea)` gives the share of the time of the cell of this sea: 0 means "not seen in
  the record". `climate.cases(least_share=...)` gives the cells to sweep, each with its share.
  For Valencia the tables are printed in the buoy report (`puertosdelestado2026a`, buoy 2630,
  Sources N); for example, with Hs of 1.5 to 2 m the most frequent Tp is 5 to 6 s. One height
  does not give one period: this table is the realistic range that Denis asked for.

### 6.3 Using a sea

```python
out = sim.advance(state, command, sea=sea)              # free flight
case = hs.Prescribed({hs.flight.surge: 6.0}, duration_s=10.0, sea=sea, heading_deg=0.0)
sea.height_m(points_ne, time_s)                         # (P,)  host, fp64
sea.velocity_ms(points_ned, depth_m, time_s)            # (P, 3) host, fp64
out.sea.height_m; out.sea.plane_miss_m
```

- A sea is an argument, as the main design says (rule 12). `sea=None` is calm water: nothing of
  today changes, and the identity of a case with no sea is the same.
- A prescribed march starts at the world origin with the given heading; its path comes from its
  velocity laws. A regular head sea with a constant speed is the towing-tank case.
- `Captive` (a steady solve) and the trim refuse a sea, with a message that says why (a sea
  changes with time) and what to use.
- `hs.flight.height` stays the height of the body origin above calm water.
- With `free_surface="none"` a flow step has no pose today. With a sea it gets the pose (the wave
  plane or the calm plane) for the decay of 5.1 only: no cut, no image, the buoyancy of the whole
  volume, no health line of the surface. So a prescribed march with a sea needs its start height
  and attitude with each `free_surface` value.
- `sea_surface` is a setting of `hs.Solve` (5.3); at its default it is not in the identity.

### 6.4 The seam for way 2

- Host: the sea answers two questions at points and a time: the height, and the water velocity.
  The reference engine asks these. A second-order sea answers the same questions.
- Device: a table of **harmonic rows**. A row has its own wave vector, frequency, phase, decay
  rate, and two velocity amplitude vectors (for the cosine and the sine) and a height amplitude.
  Nothing in a row assumes the linear relation between them. The pair terms of a second-order sea
  are rows of this kind (wave vector k_i - k_j, frequency w_i - w_j, decay |k_i - k_j|;
  `faltinsen2005` eq. 3.87). What a second-order sea changes in the device is the rule above the
  mean level (`dnv2010` 3.3.3.2 is a branch on z, not a row) and the number of rows (N squared;
  cost not measured). So way 2 replaces the row maker and one kernel function, not the engines.
- The table has a fixed capacity, set at the build (1024 rows, designer; this text said 512
  before plan B, section 14); the live count
  is an input of each step. A fade between two seas (the ROS node) is then a table with the rows
  of both and scaled amplitudes; not built here.
- A start ramp: `sea.scaled(factor)` gives the same sea with all amplitudes times a factor, at
  no cost in the step. A flight that starts from a calm trim can raise the factor from 0 to 1.
  This is an input schedule, not physics; there is no default ramp.

## 7. The engines

- **Host, each step** (fp64): the plane of 5.3 from the sea height at the fit points; the rows in
  body axes (the phase k . r_origin - w t + eps reduced modulo 2 pi, as the gust does today; the
  wave vector and the two amplitude vectors turned by the attitude, yaw included). The state
  gives the position, the attitude and the time; a prescribed march makes them for all its steps
  at the start.
- **Reference engine** (fp64, the oracle): takes the pose of the wave plane in place of the calm
  pose, and a function for the water velocity of the sea at body points with their depth. Its
  stored inverse misses at each step in a sea, as in a free flight; the tests with it are short.
- **Warp engine** (fp32, one graph a step): the rows and the wave-plane pose are pinned inputs.
  One launch sums the rows at all points (collocation points, middles, strip points, all wake
  nodes) into one buffer; the kernels that read the gust today, and the wake kernels, add this
  buffer. MEASURED (`spike/row_cost.py`, this GPU, one launch inside a graph): 0.026 ms for 100
  rows, 0.051 ms for 200, 0.10 ms for 400, 0.25 ms for 1000; the same for 800, 2000 and 14000
  points. Host, NumPy: the rows 0.022 ms for 200; the sea height at 84 points 0.21 ms for 200
  rows, so the fit uses few points or runs on the device (left to the builder).
- ESTIMATE of the step: 3.05 ms + 0.1 to 0.3 ms with 225 rows. The gate stays 4 ms (check S1).
  MEASURED in plan B: section 14 (a second graph and one launch; 450 rows for two default
  systems).
- The appendages and the propeller are host code: they ask the sea at their points.
- The preconditioner of the Warp solve is made at the start pose; the wave plane moves the pose
  more than a calm flight does. The present rule (the step runs again with a new preconditioner
  when the band is missed) stays; check S2 counts these steps. *Amended by design 19.43
  (2026-12-13):* the device makes the blocks again on a dry-set change and on a missed band
  (`2026-12-12-preconditioner-on-device-design.md`); see section 14.
- The pose of the wave plane is the same fp64 value for the two engines, so the twin band does
  not depend on the fit.
- The calm pose stays beside the pose of the wave plane: the march of a prescribed case
  integrates its height with the calm pose (`sim/simulator.py:275`), `hs.flight.height` reads
  it, and the rule of way 2 above the mean level (6.4) needs the depth below the calm plane.

## 8. Checks

A band is stated before the run. A band that fails is reported, not changed.

| Check | What | Band |
|---|---|---|
| K1 | Height and velocity of one component and of a sum against the formulas of 5.1 (host; device) | 1e-12 relative (fp64); 1e-5 (fp32) |
| K2 | A crest of one component moves at g/w; the velocity turns with the direction | exact to round-off |
| K3 | A helper sea: Hs exact; the moments m1, m2 of the components against a numerical integral of the spectrum over the band; the mean direction and the first circular moment against the spreading | Hs 1e-12; others: the builder states the band from the number of components before the run |
| K4 | Same seed, same digest; another seed, another table; write and read give the same table | exact |
| K5 | The variance of the height over a long record at 5 places far apart | the builder states the band from the record length before the run |
| K6 | The same sea seen from a craft at another place and yaw: the rows give the same water velocity as the host function | 1e-5 |
| B0 | With no sea: baseline keys changed | 0 |
| E1 | The two engines in a prescribed march in a regular sea and in a sea of 16 components, with `"plane"` and `"calm"` | the present twin band 1e-4 |
| P1 | A regular head wave 100 chords long, deep foil of aspect ratio 20 or more, `free_surface="none"`, a small amplitude (a w / U below 1 %); the speed is chosen for reduced encounter frequencies 0.05, 0.1, 0.2 and 0.3. The lift amplitude and phase, with the wave velocity at mid-chord as the phase reference, against (a) the same foil in heave with the same normal velocity at the same frequency (the two engines) and (b) `theodorsen_lift` | 2 % and 2 degrees against (a). SOURCE of the equivalence: `faltinsen2005` section 6.12, the wave velocity at the foil acts as a heave velocity when the wave is long. ESTIMATE of the difference from the wave length: below 1 degree and 0.1 % (thin-airfoil reasoning of the designer, no source). (b) is reported with the present band of the heave check |
| P2 | `walree1999` Fig. 5.33 (Wilson 1983, measured): foil of aspect ratio 6, NACA 64A010, submergence 0.5 chord, regular head waves of amplitude 0.22 chord, chord Froude numbers 1.22 and 3.66, reduced encounter frequency 0.14 to 0.5; lift amplitude C_ZA/(2 a/c), drag amplitude, lift phase; 10 measured points each, read from the figure of the corpus | decision D2 |
| P3 | Moving the wake with the sea: change of the force amplitudes of a lone foil in beam waves | reported (`walree1999` Table 5.6 gives 0.03 %; its speed and chord are not stated) |
| F1 | The MiniPOC held at its calm trim (speed, height, attitude; a prescribed march) in a real small sea (Hs 0.2 m, Tp 2.5 s, headings 0, 45, 90 and 180 degrees, 20 s): no fault; the health lines and their counts; mean and rms of the total force and moment | reported |
| F2 | The free flight of the test craft with the test controller (`tests/flight_craft.py`, pitch and roll loops) for 2 s in a regular sea of small amplitude: `advance(..., sea=)` on the two engines | the present twin band of the free flight |
| S1 | Step time of the MiniPOC, wave factors, default sea of 225 rows | 4 ms (the present gate) |
| S2 | Steps of F1 that miss the solve band and run again; free wake nodes put on the plane | reported |

- P2 is at a submergence of 0.5 chord with a wave amplitude of 44 % of it, so it tests the free
  surface of stage 5 and the place of the plane (5.3) with the sea. It runs with `"plane"` and
  `"calm"`, and with `free_surface` "image" and "wave". A miss cannot be given to the sea alone.
  At the chord Froude number 1.22 the steady wave part is below its stated range (stage 5).
- P2, what is assumed: a rectangular foil at zero mean incidence with no strut (`walree1999`
  says "plain foil" and computes it as one surface of 8 by 16 panels). The report of Wilson
  (1983) is not in the corpus. The chord is free: the case is fixed by the ratios.
- P1: `leishman2006` sections 8.11 to 8.13 treat a gust that moves at its own speed (a lead from
  one search; not read). If they give the lift for a sine gust, the builder adds it as a second
  reference at a shorter wave; if not, P1 stays as it is.
- F1 is not a flight. The repository has no controller for the MiniPOC and no height loop
  (decision D5).
- New tests stay below 10 s each; the validation checks go to the validation tier.

## 9. Decisions for Denis

- **D1. The place of the free surface in a sea.** Proposal: the wave plane of 5.3, with the calm
  plane as a setting.
  - For the wave plane: in a 2 m sea the calm plane misses the local sea height at the foils by
    41 % of the submergence rms, and in the largest troughs the foil is out of the water and the
    model does not see it. The fitted plane misses by 2 to 6 %.
  - Against it: the sources support it only as an engineering approach (following seas, small
    slope). The calm plane is the only method compared with tests, at a wave amplitude of 30 % of
    the submergence. Aft of the last foil the plane misses by 23 to 65 % rms, so the rule of stage
    5 moves wake nodes there in most steps; the calm plane does not have this effect.
  - How good the numbers are: the craft layouts are typed by hand and the submergence is assumed
    (1.2 m POC, 0.2 m MiniPOC). The sea of the spike has one random direction for each component
    and a constant s; it is not the sum of 5.4. The numbers show the size, not the last digit.
- **D2. The exit check of stage 6.** The roadmap says "wave cases of `walree1999`". What that
  thesis has (Sources K.3): one measured case of a lone foil in waves, plotted only (Fig. 5.33,
  check P2); a tandem foil system in head and beam waves, plotted only, geometry in a figure;
  full-scale trials of surface-piercing craft and of the Jetfoil, with no geometry. Tables 5.3 to
  5.6 are computed, and Table 5.3 has no sea. Proposal: the exit is P1 and P2, with the bands:
  lift amplitude of P2 within 10 % at the chord Froude number 3.66, for the run with the
  defaults (`sea_surface="plane"`, `free_surface="wave"`); the three other runs are reported (the
  computation of `walree1999` itself differs from the tests by about 6 % at some points); the lower Froude
  number, the drag (Wilson took an assumed viscous drag away) and the phase are reported. GAP,
  stated: no measured data for a foil in an irregular sea, and none with a wave amplitude near
  the submergence.
- **D3. The pressure force on pods is neglected** (5.6). This changes a sentence of the approved
  main design (section 9.5).
- **D4. What is smaller than the first proposal of 2026-12-11.** Deep water only (the depth is a
  check, not a model). No health line for breaking and none for the hull. No fade of a live sea
  in this design. The density stays in `hs.Solve`.
- **D5. The craft and the flight.** `vessels/poc/poc.py` is the front foil only, so the POC in a
  2 m sea cannot fly in this stage. The stage is built and checked with the MiniPOC in real small
  seas (Hs 0.1 to 0.3 m, Tp 2 to 3 s); the POC numbers of this design are estimates. The
  repository has no controller for the MiniPOC and no height loop, so the MiniPOC is held at its
  trim in the sea (check F1); a free flight in a sea runs only as a short test with the test
  craft (F2). The first real flight of the MiniPOC in a sea is then stage 7 (the ROS node with
  the real controller). The other choice: a simple height loop for the MiniPOC in this stage.
  Proposal: wait for stage 7.
- **D6. Records.** Denis, 2026-12-11: the three sample files were generated; ignore them. He
  approved plan A (the sea on the host) and the subagent-driven build the same day.
  The samples are not real downloads (6.2),
  so they do not show the real formats. The documents of Puertos del Estado in the corpus give
  the SIMAR and REDEXT layouts with an example, so the two readers are built from those; the
  Copernicus table goes through the CSV reader with a column map. Open: one real downloaded file
  of each kind, to run the readers on it once (not kept in the repository). The Valencia tables
  can be typed from the buoy report into a file outside the repository.

## 10. What changes in the main design (at the end of the build)

- Section 9.5 "Waves (stage 6)": the sentence on the local wave surface gets the sources and the
  limits of 5.3; "kept for pods" goes (D3).
- Section 6: the sketch (`hs.Sea.jonswap(..., toward_rad=)`, `sim.advance(state, cmd, sea)`)
  takes the names of 6.1 and 6.3.
- Section 14, row 6: the exit check of D2. The limit "the gust input holds one sine component" of
  the Warp engine text (line 4623): the rows.
- A results block (19.x) with the checks, the rulings and what waits for Denis.

## 11. Left to the builder

- The fit points of the plane and their weights (start: the strip points of the lifting parts
  with the strip area as weight), with the miss as an output, inside the time gate.
- The layout of a row and of the pinned inputs; the names of the new health lines and outputs.
- Where the local sea height at the strips is made (host or device) for the health line.
- Two plans (designer, 2026-12-11). Plan A is the sea on the host: steps (1) and (5) below. It
  gives working parts with no change of an engine. Plan B is the sea in the engines: steps (2),
  (3), (4) and (6); it is written when plan A is built, from its real interface.
- The order of the build. A proposal: (1) the sea package on the host, K1 to K5; (2) the rows
  and the water velocity in the two engines, prescribed march, E1, K6, P1; (3) the wave plane,
  the health lines, P2; (4) the free flight, the appendages, the propeller, the outputs, F1, S1,
  S2; (5) the readers and the climate table; (6) the record `docs/validation/sea.md`, the guide,
  the changes of section 10.

## 12. Gaps and stated limits

- **Linear sea.** MEASURED in the throwaway calculation (long-crested, deep water, one fixed
  point): in wind seas of Hs 1.5 to 2 m the second-order part of the water velocity is 9 to 13 %
  rms of the linear velocity at 1 to 2 m depth (6 to 8 % in an 8 s sea); the rms of the total
  changes by about 1 %; the highest crests are 9 % higher and the troughs 7 to 8 % less deep.
  A linear sea counts too many "foil out of the water" events and too few "sea at the hull"
  events. The rule of 5.3 and the plain decay from the mean level miss the second-order velocity
  by the same 6 to 14 % rms, so no linear rule is better there.
- **Near the surface.** `walree1999` section 4.3: the orbital velocities of linear theory "are
  not well defined for positions close to the watersurface".
- **The place of the free surface** (5.3): an engineering approach; four stated limits.
- **Spreading**: defaults from `goda1978` and `dnv2010`; no Mediterranean data in the corpus.
  Piscopia 2003, Goda 2010 and Cavaleri 2012 (the report of Denis) are not in the corpus; their
  numbers are leads, not sources.
- **Validation**: one measured case of a lone foil in regular waves (P2). Nothing in an irregular
  sea, nothing near amplitude = submergence, nothing for the wake of one foil at the next in a
  sea.
- **No pressure force of the sea**, no added mass of a pod (5.6).
- **Steady wave part in a sea**: the foil's own wave part is the steady one of stage 5, with the
  depth of the wave plane. `walree1999` Table 5.4 (computed, sea parameters not stated): the
  whole wave part, against the image only, changes the drag amplitude by up to 18 % and the lift
  amplitude by about 1 % in a sea at a submergence of 1 chord. The error of a steady wave part
  there has no source.
- **Breaking, whitecaps, air, the radar over foam**: not in this design.
- **Shallow water**: the model is deep water; the check of 5.1 says when the sea is not.

## 13. Results of plan A (the sea on the host), 2026-12-11

Built on the branch `sea-host` (from `main` 0358847) and merged to `main` on 2026-12-12, by the plan
`docs/superpowers/plans/2026-12-11-sea-host.md`: the package `hydrosandbox.sea` and the guide
`docs/make-a-sea.md`. No engine reads a sea; with no sea nothing changes. Run records (ledger,
briefs, reports, reviews): `~/claude-scratch/2026-12-11/sea-host-sdd/`.

**Checks.**

| Check | Result |
|---|---|
| K1 (host) | one component and a sum against the formulas of 5.1: 1e-12 relative; the velocity of a sum of 450 components: 8e-16 (final review) |
| K2 | a crest moves at g/w; the surface velocity is the rate of the height (1e-6, finite difference) |
| K3 | Hs exact (1e-12); bands set before the build from a pre-study of 200 seeds: m1/m0 3 % (largest miss 2.1 %), m2/m0 6 % (4.2 %), first circular moment 2 % (1.1 %), mean direction 2 degrees (1.5); passed with no change |
| K4 | same seed, same digest; the digest of the default sea of two systems is pinned (`ddee1c389f2e01ca`; it was `2666bfd3bdfaf126` before the directions were reduced: amplitude, frequency and phase bit-equal, 25 of 450 directions moved by exactly 2 pi); write and read give the same digest |
| K5 | 4 std of the height over 1 h at 5 places far apart: within 5 % of Hs (pre-study, 8 seeds: 0.973 to 1.014; with one frequency for several directions: 0.61 to 1.31) |
| B0 | with no sea, 0 baseline keys changed: outside `src/hydrosandbox/sea/` the only source change is 7 lines of `src/hydrosandbox/__init__.py` (the exports); the stored-oracle pass (`test-all`) is green |
| Tests | `tests/sea`: 158 tests, about 2 s. `pixi run test-all` on a60333c (the last code head, after the decisions of 2026-12-12): 3841 passed, 1 skipped, 24 xfailed, 0 failed, 560 s. Lint and typecheck clean on the same head. An earlier pass on f42a32e had 1 failure (a module-level dict of the new reader against the rule "no module holds an object that can change"), fixed in d241378. |
| Documented examples | the SIMAR example of `puertosdelestado2026` Fig. 5 and the REDEXT example of `puertosdelestado2024` Fig. 5, typed back from the corpus outside the repository: 8 and 29 rows read |

**What a user must know.**

- A real SIMAR row probably refuses a sea of two systems: in the example of the document each
  swell has no period. The ways out are the total sea (`split=False`) or the wind sea alone
  (`drop_incomplete=True`). No period is made up.
- Each default swell gets the report line "outside the JONSWAP range of dnv2010 3.5.5.3"
  (Tp/sqrt(Hs) >= 5). A start ramp (`scaled`, factor below 1) can get it too.
- The header of a real SIMAR or REDEXT file is read as ONE line; the figure of the document
  shows it on three lines. A real file is needed to confirm (D6).

**Rulings of the build** (R1 to R17, in the order they were made; each can be changed by Denis).

| | Ruling | Cost if wrong |
|---|---|---|
| R1 | `Resolved` has a first field `kind` ("wind sea" or "swell"); the report needs it | one field more |
| R2 | an implementer may wrap the test lines of the plan to 100 columns and add imports; no assertion and no value changes | none |
| R3 | the whole tier runs one time at the end; `tests/baseline` is not run apart | none |
| R4 | each implementer runs lint and typecheck on its own files only; the whole checks run at the end | a finding is seen late (one was: the module-level dict) |
| R5 | the step from a mean period to the peak period is a bisection on Tp over [T, 2T], not the iteration of the plan: the peak factor rule of `dnv2010` 3.5.5.5 jumps from 5 to 5.003 at Tp/sqrt(Hs) = 3.6 and the iteration did not settle there | Tp off by 4e-5 relative inside that window (0 of 3 986 systems above a residual of 1e-4 T) |
| R6 | the `s_max` defaults (10, 25) are field defaults, no sentinel | none |
| R7 | `scaled()` keeps the recipe (systems, seed); `factor` says that the table is scaled | a reader takes the recipe for the sea (R12 answers this in the report) |
| R8 | the readers are in `record_files.py`, the record model in `records.py` (the plan had one file) | none |
| R9 | `Record` has `swell_numbers`, so a message names the column group of the file ("swell 2") | one public field more |
| R10 | the whole checks are run by the controller on the final tree, not by the last task | none |
| R11 | the source of the `s_max` defaults is `goda1978` eq. 17 (10, 25, 75); only the choice of 25 and not 75 for a swell is of the designer | none (text) |
| R12 | the report of a scaled sea describes the table as it is: height, steepness and Tp/sqrt(Hs) after the factor; "made at X m, factor f" | during a start ramp (factor below 1) the report can say "outside the JONSWAP range" for a sea made inside it (measured at factor 0.25) |
| R13 | one text reader for the three file kinds: utf-8-sig then latin-1, lines split on "\n" only, a strict number ("1_0" refused); `inf` stays a high edge of a climate cell, `nan` stays "no data" in `read_csv`, both are refused in a sea table | a file with "\r" alone as its line end is refused |
| R14 | the directions of the components are not reduced to [0, 2 pi) and go in the digest as they are. REVERSED by Denis on 2026-12-12 ("reduce") | (done: the pin changed one time) |
| R15 | the reduction is made in the constructor of `Sea`, so each maker and `read` give 0 <= toward < 2 pi; the phase of a table is not reduced (a system makes its phases in [0, 2 pi) already) | two hand-made tables that differ by 2 pi in a phase are two seas. `t` and `t + 2 pi` give one digest only when the fp64 sum is exact; if not, the two differ by one fp64 step |
| R16 | `Sea.write` follows the folder rule of `Sea.read`, so write then read with one relative name in one script is one file | differs from `hs.export`, which writes from the current folder |
| R17 | Three points found by the review of the path rule are parked, not built: `Sea.write` gives the raw Python error for a folder that is not there or for a path that is a folder; the test of the 2 pi reduction is weak on the velocity; a caller whose code name is a path with no file (perhaps a notebook cell) was not run with a real kernel | a user of a notebook can get a relative path read from a folder that is not the folder of the notebook; the current folder is used when the caller has no file |

Rulings of the plan that stand: the mean period of a SIMAR swell, when a file has one, is read
as Tm02 (cost: its peak period off by about 7 %); the spread of a buoy is read as the spread of
`innocenti2021` eq. A4 at the spectral peak (cost: the width of the spreading of a sea from a
buoy record); `points_ne` (P, 2) with the depth as its own argument; `total_system()` gives a
`WindSea`; the wind sea takes the peak period of the total when it is the largest system.

**A limit of the digest.** The pinned digest is bit-exact for one machine and one NumPy build:
`exp`, the power and the cosine go into the amplitudes, and their last bit can differ on
another build. "Same seed, same sea" holds on one installation; a saved table (`sea.write`) is
the form that is the same everywhere.

**Decisions of Denis, 2026-12-12** (his words: "1 1, 2 approv,3 reduce ,4 from own folder, 5 ok").

1. The branch is merged to `main` locally.
2. D1, D2, D3 and D5 are approved as proposed. Plan B rests on them.
3. The directions are reduced to [0, 2 pi) (built: 0632df1).
4. A relative path is read from the folder of the calling file (built: 2b84dfa; a file that is
   not there is refused with the resolved path).
5. The wind sea takes the peak period of the total when it is the largest system by height:
   the rule stays.

**Still open for Denis.** One real downloaded file of each kind (SIMAR, REDEXT, Copernicus
export), to run the readers on it once outside the repository: the header on one line or three,
the null value in an integer column and the Copernicus names of the partition columns are not
confirmed without it.

**Left open (minor, in the ledger):** the three points of R17; a call of a reader from a helper
module reads from the folder of the helper, and a call that a library makes (as
`pool.submit(hs.Sea.read, "x")`) reads from the folder of the library (the guide says so); each
default swell gets the line "outside the JONSWAP range" (N1); a start ramp below factor 1 can get
the same line (R12); the points of `height_m` accept text and bool; a typing error in a title of
`columns` gives None with no message; K3 has no long-crested case and K5 one seed; `Climate(...)`
made directly is not checked; one commit of the fix wave (f34d25b) alone fails the import boundary
test (the head passes).

## 14. Results of plan B (a march in a sea on the two engines), 2026-12-12

Built on the branch `sea-engines` (from `main` df3096f), by the plan
`docs/superpowers/plans/2026-12-12-sea-engines.md`: 11 tasks, one added task (5b), one fix wave
after the whole-branch review, and a second fix wave for the small points (R39).
`hs.Simulator.prescribed(hs.Prescribed(..., sea=, heading_deg=))` runs on the reference engine and
on the Warp engine. With no sea nothing changes. The free flight in a sea, the host loads in a sea
and the checks F1, F2, S1, S2 are plan C (closed by plan C, section 15). Run records (ledger, briefs, reports, reviews):
`~/claude-scratch/2026-12-12/sea-engines-sdd/`.

**Checks.** MEASURED on this machine (RTX 5060 Ti), each band stated before the run.

| Check | Result |
|---|---|
| K1 (device) | the kernel of the sum against the host function, frame 4 km and 1000 s away: 1.06e-6 (band 1e-5) |
| K6 | the rows against the host function, other place and yaw: 2.76e-13 on the host (the test holds 1e-9; the design band is 1e-5) |
| B0 | with no sea, 0 baseline keys changed: the baseline tests (`tests/baseline`, no file of them changed) pass in the whole pass on d235a51 (116 passed on each `src` commit of the second wave too); the two no-sea guards (`none_graph` 2, `warp_flight` 6) pass after the last `src` commit (on 6283ee7); by reading (whole-branch review), no new operation on a value on the path with no sea; the generated code of the four kernels with no sea differs from `main` in comment lines and unused parameters only (compared in tasks 5 and 5b) |
| E1 (engine) | twin marches of `tests/solver/device/test_sea_twin.py`, Warp against the reference step: largest force error 6.32e-07 (the wave part, 12 steps, R35; 8.33e-07 with the 20 steps of before), moment 2.21e-06 of the scale (band 1e-4); wake rows 1.18e-07 (band 2e-5); with section tables and moving joint and flap angles: force 3.42e-07, moment 6.82e-07. The twin with part B (lift mode "coupled", 2 passes; second wave), sea of 16 components, 10 steps: force 5.31e-07, moment 1.79e-06; "coupled" against "factors" in this case: 6.2e-3 (so part B acts) |
| E1 (simulator) | `tests/validation/test_sea_engines.py` (slow tier), 200 steps with the image, force / moment error of the scale: regular sea, plane 1.91e-6 / 6.99e-6; 16 components, plane 2.50e-6 / 1.24e-5; regular, calm 3.06e-6 / 1.03e-5; 16 components, calm 2.56e-6 / 1.16e-5; 16 components, plane, wave part (40 steps) 2.58e-6 / 1.24e-5 (band 1e-4). The health lines are the same on the two engines |
| P1 | `tests/validation/test_sea_bands.py` (slow tier), k_e 0.05, 0.1, 0.2, 0.3, the two engines: amplitude of the sea against the heave -0.05, -0.10, -0.22, -0.36 % (band 2 %); phase -0.903, -0.907, -0.911, -0.900 degrees (band 2 degrees); the two engines agree to 1e-5 degrees. Heave against `theodorsen_lift`: +0.04, +0.05, +0.55, +1.65 % (reported) |
| P2 | `docs/validation/sea.md`. Lift amplitude against the measured points at the chord Froude number 3.66, the run with the defaults (`"plane"`, `"wave"`): -3.5, -7.7, -6.1, -7.3, -3.1 %. **Exit band of D2 (10 %): PASS.** `"plane"` with the image: +1.6, -3.1, -1.5, -3.0, +1.2 %. At the Froude number 1.22 (a record): defaults -9.3 to -17.1 %, image +2.1 to +8.3 % |
| P3 | the wake not moved by the sea, beam sea, reference engine: lift amplitude -0.021 % (`walree1999` Table 5.6: 0.03 %); drag amplitude at the sea frequency -0.94 % (a first harmonic of 0.6 N beside 7.3 N at two times the frequency) |
| Tests | `pixi run test-all` on d235a51 (the last head before this text): **3975 passed, 0 failed**, 1 skipped, 24 xfailed, 582 s (`main` before: 3841 passed). Lint and typecheck clean on d235a51. The first whole pass (b609b07, before the second wave) had 3960 passed and 1 failed: the guard list of the fields of `hs.Solve` in `tests/sim/test_trim_case.py` had no entry for `sea_surface` (fixed in 6dfdfca, R38). The slow files of this plan in the pass: E1 5 passed, P1 8 passed; E1 after the `src` changes of the second wave: the five force and moment values equal to the last printed digit |

**Step time.** MEASURED, MiniPOC, case S1 (wave part, lift factors, height 0.15 m), `engine.step`
of the steps that do not run again, three runs of 1000 steps for each case on the final source
(9f8c83d); the range of the three runs:

| Sea | Step (ms) | Device cost of the sea (ms) |
|---|---|---|
| no sea | 2.66 to 2.67 | |
| 16 rows | 2.76 to 2.78 | 0.06 |
| 450 rows | 2.99 to 3.00 | 0.23 to 0.24 |
| 675 rows | 3.08 to 3.11 | 0.31 to 0.34 |

- The one run of each case before the second wave gave 2.65, 2.76, 2.98 and 3.10 ms: the spread of a
  case is at most 0.03 ms.
- Before task 5b (five sum launches and two add launches) the device cost was 0.65 ms (450 rows) and
  0.90 ms (675 rows). Task 5b made them one launch with no change of a bit (23 of 23 arrays).
- Host, each step, 450 rows: the plane fit 0.34 ms (48 fit points) and the rows 0.06 ms.
- ESTIMATE on the basis of the gate (`sim.advance` adds about 0.38 ms): 3.46 to 3.49 ms with 675
  rows, 3.93 to 3.96 ms with the host fit in series. The gate is 4 ms. S1 is a check of plan C
  (`sim.advance` takes no sea today) (closed by plan C, section 15).
- The first step with a sea on the Warp engine (MiniPOC, 450 rows, one run each): 12.7 ms with the
  kernel cache of this machine, 0.51 s with an empty kernel cache. A later step: 2.9 ms (closed by plan C, section 15).

**What the build found.**

- **The preconditioner is made again in a sea** (S2, plan C). With the body held and the wave plane
  of a sea of 450 or 675 components (the plane moves through 0.31 m in 5 s), 31 or 54 of 1000 steps
  run again with a new preconditioner (about 0.1 s each; the same 31 and 54 in each of three runs):
  the MEAN step is 5.5 to 5.9 ms or 7.3 to 8.1 ms. About the same count comes with no sea at the
  same poses (33 and 51). So the cause is the rule of stage 5 "rebuild on a missed band" with a pose
  that moves, not the sea graph. (All numbers of this bullet: before 19.43.)
  *Amended by design 19.43 (2026-12-13).* The study that came after
  (`2026-12-12-preconditioner-on-device-design.md`, section 2) found that the main cause (66 of
  78 misses) is a ring that goes dry or wet: these misses had a change of the dry set; with each
  foil deeper than 30 mm, a preconditioner made 236 mm and 180 mrad away holds. The build makes
  the blocks again on the device on a dry-set change and on a missed band. Measured in the build
  (`docs/validation/sea_step_time.md` as made by the run on d25eef6; plan C made the page again,
  section 15; basis `engine.step`, 3 runs): 10 or 15 of 1000 steps run
  again (450 or 675 components), worst step 7.39 or 7.64 ms, median 2.98 or 3.06 ms, largest
  lag behind real time 2.39 or 2.64 ms, no step outside `RESIDUAL_BAND`. Section 8 of that design
  gives the results.
- **The first step with a sea on the Warp engine captures the second graph** inside the step: a
  pause one time, 12.7 ms with the kernel cache and 0.51 s with an empty one (above). A
  real-time caller of plan C must make it before (closed by plan C, section 15).
- **P1, the phase.** The difference is -0.90 to -0.91 degrees at each k_e. It is `k_w c / 4` for
  this sea of 100 chords: the sea moves over the chord, a heave does not. With the reference at
  the 3/4 chord the difference is at most 0.011 degrees (a probe on the same runs; measured, no
  source). The check keeps the mid-chord reference of section 8. Of the estimate of section 8
  ("below 1 degree and 0.1 %"), the phase part holds and the amplitude part does not (-0.10
  to -0.36 % at k_e 0.1 to 0.3). The bands hold.
- **P2, the phase and the drag** (no band, D2). The lift phase at the Froude number 3.66 is 85
  to 86 degrees against the sea height at the body origin; the measured points are 44 to 48
  degrees. The figure does not state its reference point. `walree1999` section 5.3 says of its
  own computation: "No explanation is found for the large deviation of the phase angle of the
  lift force for the higher Froude number case". The measured drag has the size of the fit at
  two times the encounter frequency (0.0011 to 0.0017 against 0.0010 to 0.0018), not of the fit
  at the encounter frequency. The source does not state which one its axis is.
- **P2, the wave part.** At the Froude number 3.66 the run with the image only is nearer to the
  measured lift than the run with the defaults (the image and the wave part).

**Text of sections 5 to 8 that the build changed.**

- 6.4 "default 512 rows": 1024 (plan ruling B12: a wind sea and two swells with the default
  counts have 675 components).
- 5.3, last bullet, and 5.5, first bullet: the lines `FOIL_CUTS_SURFACE`, `STRUT_CUTS_SURFACE`
  and `SHALLOW_PART` read the plane of the step: the wave plane with `"plane"`, the calm plane
  with `"calm"`. They do not read the local sea height at a strip. The one line that reads the
  local sea is `POINT_ABOVE_SEA`, at the fit points (at most 48, at the rest geometry; plan
  rulings B5 and B9; not on a strut, R37), for a point below the plane, and not with
  `free_surface="none"` (R34, as 6.3 says). No line reads "shallower than the shallow
  limit" against the local sea.
- 5.3 "The gravity direction does not change": the engines have one `down`, the normal of the
  plane. The depth of the decay is along it, and the wave part takes it as its vertical. The
  difference is `1 - cos(slope)` of the depth (designer). Plan C needs the gravity direction
  apart from it for the buoyancy (closed by plan C, section 15).
- 7, the Warp engine: a second captured graph for a step with a sea, with second forms of four
  kernels from one source (plan ruling B2); one launch sums the rows at all points and adds
  into the two onsets (R30).
- 7, the estimate "3.05 ms + 0.1 to 0.3 ms with 225 rows", and S1 "default sea of 225 rows": a
  sea of two default systems has 450 rows; the measured values are above.
- 7 "The pose of the wave plane is the same fp64 value for the two engines": the engines now
  refuse a pose that is not the plane of the sea step (R29).

**What a user must know.** The guide `docs/make-a-sea.md`, sections 8 and 9.

- The host loads (the strut drag at the waterline, the pods, the junctions, the propellers) are
  those of calm water, and their health lines read the calm pose. The line `SEA_HOST_LOADS`
  says so in each result (closed by plan C, section 15).
- `sim.advance` takes no sea (closed by plan C, section 15). A captive case and a trim take no sea.
- The Warp engine takes at most 1024 components. The simulator refuses a larger sea.
- With `sea_surface="calm"`, "no line of the cut" means "below the calm plane".
- With `free_surface="none"` no line says that a foil is above the sea (R34).
- `POINT_ABOVE_SEA` reads the local sea at the fit points of the foils only (R37), and only
  for a point below the plane.

**Rulings of the build** (R18 to R40; each can be changed by Denis). The rulings of the plan are
B1 to B15, at the end of the plan.

- R18. A test with the `gpu` fixture has the mark `gpu` (the plan left it off on two tests). Cost:
  none.
- R19. `SEA_HOST_LOADS` and `POINT_ABOVE_SEA` are texts of `sim/simulator.py`. Cost if wrong: one
  move of two constants (changed by plan C, section 15).
- R20, R21, R23. Test helpers of `tests/sim/test_sea_march.py`; `docs/interface.md` made again by
  each task with a public name; lint and type check on the own files of a task, the whole checks one
  time at the end. Cost: none.
- R22. E1 compares the health lines of the two engines but the lines of the preconditioner and of
  the solve residual. After the fix wave the filter takes only these two (it took each line with
  "residual" before). Cost: none known.
- R24. The foil of P2 and P3 is the flat `rectangular(aspect_ratio=6, chord_m=0.2, chordwise=8,
  spanwise=16)`: the library has no NACA 64A010, and in the lattice a symmetric section is its flat
  camber line. Cost: the thickness and the viscous drag of the section are not in P2.
- R25. The pin of the test "`sea_surface` at its default does not change a flow id" is
  `ae8db7c1484065f1` (the flow id on `main` df3096f with the coarse wave table of the tests). The
  plan had the id of the full table of this machine. Cost: none.
- R26. The one-component test of the device kernel has a frame with the heading 180 degrees, so that
  the vector of the plan holds as written (a sea from 0 degrees goes south). Cost: none.
- R27, R30. The step time was measured after the first build of the device graph; then the added
  task 5b made the five sum launches and the two add launches one launch, with each bit of a march
  in a sea kept. Cost: one task and one review.
- R28. Five defaults of task 5 that the plan left open: a gust and a sea in one device step is a
  `ValueError`; the four factory kernels keep their kernel keys through `name=`; the step time is
  measured for the case S1. Cost: none known.
- R29. The two engines refuse a step whose `pose` is not the plane of its sea step (`ValueError`),
  for each `free_surface` value. The plan said "the step does not check it"; the device then mixed
  two planes with no line. Cost: 4 compares for each step; a caller that wants two planes on purpose
  must change the rule.
- R31. The "steep sea" of the test of the limit lines has Tp 3.0 s (Hs 1.0 m): the sea of the plan
  (Tp 4.0 s) has no report line. Cost: none.
- R32. The validation page `docs/validation/sea.md` holds P1 too, with the phase finding as a stated
  limit. Cost: text only.
- R33. The drag of Fig. 5.33a is a reported value with the two fits and no claim: the source does
  not state which harmonic its axis is. Cost: none (no band on the drag).
- R34. No line `POINT_ABOVE_SEA` with `free_surface="none"` (6.3: "no health line of the surface").
  Cost if wrong: with `"none"` no line says that a foil is above the sea; the guide says so.
- R35. The twin of the wave part at the engine marches 12 steps, not the 20 of plan ruling B11: 20
  steps took 10.1 to 10.4 s with a cold store, above the 10 s line of the default tier. MEASURED
  with 12 steps: 5.7 s; force 6.32e-07, moment 9.68e-07. Cost: a shorter twin (E1 has 40 steps
  through the simulator).
- R36. The fix wave did each finding of the classes "before merge" and "cheap" of the whole-branch
  review (7 and 16); 30 stayed; the second wave took them (R39).
- R37. `POINT_ABOVE_SEA` counts only the fit points of the lifting parts that are not a strut, by
  the rule of `solver/reference/cut.py` for its two foil lines. Designer. MEASURED before the rule
  (host, MiniPOC in level flight at 6 m/s, 10 s, Hs 0.1 and 0.2 m): 57 to 87 lines with `"plane"`,
  18 to 23 with `"calm"`, 91 to 100 % of the counted points on struts and rudders. Cost if wrong: a
  strut strip between the sea and the plane gives no line (`plane_miss_m` still holds the miss).
- R38. The whole pass found one failure: the guard list of the fields of `hs.Solve`
  (`tests/sim/test_trim_case.py`) had no entry for `sea_surface`. One line of the test was added
  (6dfdfca); only that file ran again, not the whole pass. Closed by the second wave: the whole pass
  on d235a51 has 0 failures.
- R39. Denis, after the first report: "maybe fix all small point?". A second fix wave did the small
  findings that the first wave left and the small open points, in two parts: the changes of `src`
  first (reviewed: 0 Critical, 0 Important), then the tests, the script and the pages (reviewed: 1
  Important, fixed). Rule of the wave: no value changes. An item that needs a design choice, or that
  is not a pure move, was not done (list below). Cost if wrong: a refactor on a branch that was
  reviewed clean; the two reviews and the whole pass on the last head are the check.
- R40. The record `docs/validation/sea.json` was made again by a real run of P2 (17 s) and P3 (708
  s) on a committed script (2ae5e87), not by a one-time mode that changed the old text in place
  (that mode was built, then deleted: no shim). Each value of the record is equal to the run of
  before (0 differences; the reviewer walked each path of the file). Cost: 12 minutes of compute.
- With no R number, first wave: `SeaRecord` is not exported at the top level of `hs` (as `Fields`
  and `PodLoads`); the record of P2 holds the signed worst error (the mode `--verdict` of the script
  sets it from the stored points); the E1 filter takes the step number off a line before it
  compares; one assertion of a test of task 6 has another text for the type check (the same value).
- With no R number, second wave:
  - `SEA_ROWS = 1024` moved from `solver/device/sea.py` to the host module `solver/sea_step.py`, so
    that the limit is a class value of each engine with no Warp import. The refusal of a sea above
    the limit names `Solve.engine`.
  - `Sea._wavenumber` is the one place of `k = w^2/g` (three sites; the digest pin holds).
  - `step_runs` and `steps_text` (`solver/reference/march.py`) make the text "step a" / "steps a to
    b" for four callers; `health_lines` takes the text helper only (its runs have their own rule).
    Each line is byte-equal (20000 random cases, the baseline tests).
  - `sea_steps` refuses fit weights with a sum that is not above 0 (the plane fit gave NaN).
  - `SEA_HOST_LOADS` ends with "(these loads do not read the sea)", not with a word of the build (changed by plan C, section 15).
  - The test-only functions left `src`: `row_velocity`, `row_height` are in `tests/sea_rows.py`;
    `launch_sea_points` and its two kernels are in `tests/solver/device/sea_points.py`. The kernel
    locals of the row sum have their units in the name (bits equal on 20000 points and 450 rows).
  - The P1 table of the validation page is bound to the computed values by a test, within half of
    the last printed digit plus a margin (2e-7 in the ratio, 2e-5 in the percent, 1e-4 degrees;
    designer: two printed values are 3e-8 from a rounding edge and the fp32 engine differs from the
    reference by up to 8e-8).
  - A record test pins the wave-table key of P2 to the full table of today, and one pins the
    host-loads text: a change of the wave kernel or of that text makes them fail until P2 (17 s) or
    P2 and P3 (12 minutes) run again. The failure message says so (changed by plan C, section 15).
- Not done in the second wave, with the reason:
  - The order "checks of `nu` and the angles before the rows of the sea are written": the reference
    step writes no rows (nothing to move); in the device step it is not a pure move (a step with a
    `nu` that is not finite and a sea above the row limit would give a step fault in place of the
    `ValueError` of the docstring). The rows that a fault step writes are read by no launch.
  - Shape checks in `launch_sea_step`: each shape has one source at the build, so a check compares a
    value with itself. The docstring names the source of each.
  - The cite in the guide: its line cites `walree1999` section 5.2 for another claim (the wake moves
    with the water). The cite of the start-up decay in the P1 test is now "Fig. 5.9a".
  - `_sim` of the E1 file keeps `@cache`: a stored function calls it, a fixture cannot.
  - The part B twin has a comment with the measured effect of part B (6.2e-3), not an assertion.
  - The oracle functions of the rows do not work in blocks (no caller needs it); the refusals of
    `start_pose` use `case.declared_at` (as the present code of that function).
  - Two commit subjects hold a wrong number and stay (no amend): 77002e3 (the twin of 20 steps;
    right in 5f1412b) and d235a51 ("guide test 6 passed"; the run gave 3 passed).

**Not tested, stated.**

- Which parts the strut mask of R37 takes out on a craft whose fit points are a subset of its
  strips, in a committed test (a probe on the MiniPOC: 18 fit points out, 30 in).
- A sea with section tables through the simulator has one GPU test of 5 steps; the wave part through
  the simulator has E1 only. Part B in a sea has the engine twin of 10 steps (second wave), no march
  through the simulator.
- The first step with a sea was timed one time for each state of the kernel cache (changed by plan C, section 15).

**Open, for Denis.**

1. The preconditioner made again in a sea (mean step 5.5 to 8.1 ms with a moving plane, before
   19.43): the gate of S1 and the rule of stage 5. A decision of plan C. *Closed by design 19.43
   (2026-12-13):* the main cause (66 of 78 misses) is a ring that goes dry or wet. The device
   makes the blocks again (`2026-12-12-preconditioner-on-device-design.md`). Gate case, measured
   on the basis `engine.step`: 10 of 1000 steps run again (31 before), median 2.98 ms, worst step
   7.39 ms, largest lag 2.39 ms (the run on d25eef6; plan C made the page again, section 15);
   band D1 passes on that basis. The verdict of record is check S2
   of plan C (closed by plan C, section 15: the check is S1).
2. The step time with 675 components against the gate of 4 ms (ESTIMATE 3.93 to 3.96 ms with the
   host fit in series) (measured by plan C, section 15).
3. The phase reference of P1: mid-chord (built, -0.9 degrees) or the 3/4 chord (0.011 degrees; no
   source).
4. P2: the lift phase and the drag harmonic do not agree with the figure as read (no band). The
   image alone is nearer to the measured lift than the image with the wave part.
5. The health list of a long march: `POINT_ABOVE_SEA` gives one line for each run of steps. Plan C,
   with F1 (closed by plan C, section 15).
6. The first step with a sea captures the second graph inside the step (12.7 ms, or 0.51 s with an
   empty kernel cache): a real-time caller of plan C must make it before (closed by plan C, section 15).
7. Heave against `theodorsen_lift`: +1.65 % at k_e 0.3 (printed, not asserted).
8. The section number of `walree1999` in two cites was not confirmed (the corpus text has no section
   numbers): "section 5.2" in `tests/validation/test_unsteady_bands.py` (on `main`, for the start-up
   decay; the words are at Fig. 5.9a) and in the guide (for "the wake moves with the water", at
   Table 5.6).
9. One real downloaded file of each kind (SIMAR, REDEXT, Copernicus): still open from section 13.

**Decisions of Denis on the open points (2026-12-12, after the merge at cbdf8c6).**

- Point 1 (the preconditioner made again in a sea): "the goal is real-time, with wave". So a
  march in a sea must hold the gate with no step of 0.1 s; it is not enough to state the
  limit. The way (keep the preconditioner longer, make it again off the step, or another) is
  open: it is measured first (a study before plan C).
- Point 2 (the gate case S1): the sea of 450 components (a wind sea and one swell with the
  default counts). The sea of 675 components is reported, not gated. (The gate case: closed by plan C, section
  15; the 675 case is measured there, its lag is not met.)
- Point 5 (the health list of a long march): `POINT_ABOVE_SEA` gives ONE line for a march (the
  count of the runs of steps, the largest count of points, the first and the last step), not
  one line for each run. Built in plan C (closed by plan C, section 15).
- Points 3, 4, 8 and 9 and decision D4 (section 12): no answer yet.

## 15. Results of plan C (a free flight in a sea), 2026-12-13

Built on the branch `sea-flight` (from `main` 5153101), by the plan
`docs/superpowers/plans/2026-12-13-sea-flight.md`: 7 tasks, each with a review, then a
whole-branch review and one fix wave (below). Denis approved
the plan and its 7 decisions as recommended on 2026-12-13 ("ok do c as recommended"). **MERGED
to `main`** on 2026-12-13 on the word of Denis ("merge"), as a fast-forward (`main` at c9b200c;
the open points below still wait for him). The whole test tiers ran one
time on the final code tree (9d3981b, after the fix wave): all passed (block "The end of the
build" below).
`sim.advance(state, command, sea=sea)` flies a craft in a sea on the two engines. The loads of
the host read the sea, in a flight and in a prescribed march. With no sea nothing changes. Run
records (ledger `progress.md`, briefs, reports, reviews): `~/claude-scratch/2026-12-13/sea-flight-sdd/`;
the studies before the plan (recon, spike): `~/claude-scratch/2026-12-13/sea-flight-plan/`.

**What was built, by task.**

| Task | What | Commits |
|---|---|---|
| 1 | The host loads take a sea step (`sea=` keyword): the junction, pod and strut-waterline onsets and the propeller advance speed add the water velocity of the sea at their points (rulings C3, C4; one `water_velocity` call each). With `sea=None` the old statements run | 80c8e5c, e16f7cd |
| 2 | `sim.advance(..., sea=)`: one sea step for each call (the frame at the start of the step, the plane of C1 to the engine, the buoyancy and the terms); `Outputs.sea` (`SeaStepRecord`, C7); the line `POINT_ABOVE_SEA_STEP` (C6); the module `sim/sea_report.py`; `SeaFit` | 200f455 |
| 3 | The march calls the same host loads with the sea step and its plane (C2); `SEA_HOST_LOADS` deleted; one `POINT_ABOVE_SEA` line for a march (decision of Denis, 2026-12-12) | 90d1b3a, a472344, 96ff87a |
| 4 | The sea graph of the Warp engine is captured at the build (C9); the first step with a sea makes no capture | 6dab3a5 |
| 5 | Check F2 (`tests/validation/test_sea_flight_engines.py`) | 15bc000, 1282b04 |
| 6 | The records: F1 with S2, S1 on the basis `sim.advance`, P2 and P3 again | 6b95107, 242a4cf, f1a9b2e |
| 7 | The guide `docs/make-a-sea.md` (sections 8 and 9) and the design text | 4ad00b7, 4d65507, a6304f9, c2dd0c7 |
| Fix wave | The fixes of the whole-branch review (I1 to I4, M1 to M8, M16; R53) | aaabf24, 7a001c6, 4367a0c and a last commit (the time of `out.sea` after a fault) |

**Checks.** MEASURED on this machine (RTX 5060 Ti), each band stated before the run.

| Check | Result |
|---|---|
| F1 | `docs/validation/sea.md`, section "F1 and S2". The MiniPOC (lift `"factors"`, `free_surface="wave"`, Warp) trimmed in calm water at 6 m/s and 0.15 m (pitch -0.0500 rad), then held at the trim (a prescribed march) for 20 s (4001 steps) in a wind sea of Hs 0.2 m, Tp 2.5 s, 225 components, seed 1, at the headings 0, 45, 90 and 180 degrees: no march has a fault. **PASS.** Mean and rms (about the mean, R51) of the total for `time_s >= 2` s, for example at heading 0: Fz -507.7 N, rms 202 N; My 387.4 N m, rms 164.6 N m. The total is not a balance (no weight, no buoyancy, no thrust). Mean wall time of a step: 2.87 to 2.89 ms. Run on 242a4cf: 66 s |
| F2 | The test craft with the test controller (pitch and roll loops, the `PROTOTYPE` gains, C11), a regular sea of 0.1 m height and 2.5 s from 0 degrees, 400 steps (2 s), the two engines: largest difference 9.025e-7 at step 399 (surge), 1.59e-7 at step 100 (band `ENGINE_BAND` 1e-5). The sea changes the heave by 0.0938 m/s (floor 0.05). No new health line on either engine (R44). About 358 s in each run of `test-reference` (that tier runs with `--oracle live`, so it computes the reference trim and flight each time; 358 s is the first run of task 5, measured); 2.1 s only in a run by hand with a warm store (the stored result of R49, measured). The whole tier `test-reference` with F2 in it: 17 passed in 768 s on 9d3981b (measured; 4 workers, so F2 runs beside other tests) (R54). Study value: 8.8e-7 |
| S1 | `docs/validation/sea_step_time.md`, last section. The basis `sim.advance` (the sea step on the host, the host loads, the device step and the body update, in series), the MiniPOC held at its trim (C10), 3 runs of 1000 calls after 100 warm steps, 0 faults in each run (run of f1a9b2e on the tree 242a4cf). Median / largest step / largest lag behind real time (ms), range of the 3 runs, and the steps that ran again: no sea 3.052 / 3.11 to 3.34 / 0, 0; 225 components 3.491 to 3.495 / 7.77 to 7.80 / 2.77 to 2.80, 5; **450 (gate case)** 3.719 to 3.723 / 8.00 to 8.06 / 3.00 to 3.06, 9; 675 3.935 to 3.944 / 9.28 to 9.32 / 11.09 to 11.82, 18 |
| D1 (verdict of record, from S1) | Gate case 450, worst of the 3 runs: median 3.723 ms (under 4, met), largest step 8.06 ms (at most 10, met), largest lag 3.06 ms (at most 10, met), 0 faults (R52). **PASS.** The sea of 675 components (reported, not gated; decision of Denis 2026-12-12): median 3.944 ms (met), largest step 9.32 ms (met), largest lag 11.82 ms (**NOT met**) |
| S2 | The columns of F1 (headings 0, 45, 90, 180): steps that ran again with a new preconditioner 10, 16, 3, 1; steps with free wake nodes put on the plane 1645, 1534, 1563, 1211 (largest count of one step 173, 118, 52, 38); runs of steps with fit points above the sea 4, 3, 1, 0 (largest count 8, 9, 3, 0); steps outside the solve band 0. Reported, no band |
| P2, P3 again (C2) | P2: 0 values changed; the exit band of D2 still PASS, worst -7.70 % at k_e 0.1865. P3: each value equal (lift -0.0206 %, drag -0.938 %, drag at two times the frequency +0.342 %). The line `SEA_HOST_LOADS` left each run. Wall time 17.4 s and 705.7 s. Why nothing moved (by reading, not measured): the foil of P2 and P3 has no section tables, so the march has no host loads. So P2 and P3 do not exercise the host loads in a sea |
| The host loads (task 1) | Four function tests (junction, pod, strut waterline, propeller): the loads in a sea against the loads with the body velocity moved by the water velocity, 9.6e-6 to 3.5e-5 of the scale (band: at most 2e-3); against calm water 4.1e-2 to 5.8e-2 (band: at least 2e-2, so that the test sees the sea). The bands are estimates; the margins are about 57 times and about 2 times |
| The sea step (tasks 2, 3) | A held flight makes the frames and planes of a march, bit equal (reference engine, `"none"` and `"image"`). A Warp flight and the device march from the same flow state, 20 steps: bit equal (`"none"` only). The counts of fit points above the sea of a short steep sea through `sim.advance`: 0, 1, 1, 1, 0, 2 (the prototype counts). The pod wrench of a flight and of a march: difference 0.0; sea against calm at step 0: -1.7e-3 N in x, 3.45e-2 N in z |
| The build (task 4) | MiniPOC, `graph=True`, kernel cache of Warp full, median of 5 builds: 59.8 and 58.6 ms before, 64.2 and 62.9 ms after (two runs each): 4 to 5 ms more for each Warp build (the plan said 13 ms). With an empty kernel cache: not measured at the build |
| B0 (no sea) | The guards after each change of `src`: the six sim files 109 to 111 passed, `warp_flight` 6 passed, `none_graph` 2 passed. By reading: the calm path of `advance` makes no object and builds no list; `appendage_loads` and `strut_loads` build three short lists also with no sea (the fix wave took one list out of `strut_loads`) (ESTIMATE of the whole-branch review, by reading: below 3 us a step for the whole calm path). Measured after the fix wave, one session, base 5153101 against 9d3981b: +3.3 us on the basis `sim.advance`, below the spread of the runs (block "The end of the build" below). The whole tiers: all passed (same block) |

**What the build found.**

- **The calm path on the basis `sim.advance`** has a median of 3.052 ms against 3.03 to 3.04 ms
  of the prototype. On the basis `engine.step`, in the same run, it is 2.673 to 2.676 ms against
  2.661 to 2.670 ms of the record before, so part of the shift is in the device step too. The
  cause is not measured.
- **The lag of the 675 case** (11.09 to 11.82 ms) is up to 0.4 ms above the range of the study
  (10.8 to 11.4 ms). The study puts the plane fit in series at 0.50 ms (675) and 0.37 ms (450);
  the build did not measure the fit alone.
- **The capture at the build** costs 4 to 5 ms (warm kernel cache), not the 13 ms of the plan.
- **P2 and P3 do not see the host loads** (their foil has no section tables). The host loads in
  a flight in a sea are seen by S1 (the MiniPOC) and by the pod test of task 3 only.
- **The calm trim of F1 is not symmetric**: the lines `force_y` 0.298, `moment_x` 0.187 and
  `moment_z` 0.262 are above their tolerance ("the craft or its commands are not symmetric").
  They are on the record page. They can be part of the cause of the lateral means of F1 (for
  example Fy 0.715 N at heading 0); this is not measured.
- **The page of the step time was made again whole** (task 6, f1a9b2e, run on 242a4cf), also
  its sections on the basis `engine.step`. The gate case there is now: 10 steps ran again,
  median 2.976 ms, worst step 7.36 ms, largest lag 2.36 ms; the 675 case worst step 7.67 ms; the
  largest step with a block made and no second run 4.50 ms (measured). The values of design
  19.43, of section 8 of the preconditioner design and of section 14 of this design (7.39, 7.64,
  2.39, 4.47 and 3.41 ms) are those of the run on d25eef6 (the page on `main` 5153101); each of
  these places has a pointer (main design 19.44).

**What differs from the text of sections 5 to 8** (5.2 is changed in place; 6.3, 7 and 8 keep
their old text).

- 5.2: the propeller rule and its source (C3) and the onset of the appendages (C4), with the
  cost of C4 (fix wave, M16), are in the text.
- 5.3, section 14 ("Plan C needs the gravity direction apart from it for the buoyancy"): the
  buoyancy is the loft volume below the plane of the step, along gravity from the roll and the
  pitch of the attitude (C1). With `"none"` it is the whole loft volume.
- 6.3: `out.sea` is `SeaStepRecord(height_m, plane_miss_m)`, two floats, made by the function of
  `Result.sea` (C7). A flight needs no start height: it starts at the place of its state (C5).
  The rule "a prescribed march with a sea needs its start height" stays for the march.
- 7, the Warp engine: the second graph is captured at the build (C9), not at the first step with
  a sea.
- 5.3 (first bullet) and 5.6 (pods) describe main design 9.5 as it was before plan C. Task 7
  wrote the sources and limits of 5.3 into that bullet and took out "kept for pods" (D3).
- 8, S1: the basis is `sim.advance` with the MiniPOC held (C10); the gate case is 450 components
  (decision of Denis, 2026-12-12); 225 and 675 are measured too. F2: "the present twin band of
  the free flight" is 1e-5 (C11).

**What a user must know.** The guide `docs/make-a-sea.md`, section 8 ("A flight in a sea") and
section 9.

- A flight has no start heading and no start height: turn the sea (`from_deg`) (C5).
- A step in a sea does not get the lines of `sea.describe()`, and a state keeps no memory of a
  sea (C6).
- `K` and `Ma` stay those of calm water; the first steps in a sea hold a start transient (C8).
- The sea of 675 components does not meet the lag part of band D1 (11.82 ms).
- A prescribed march has no buoyancy and no propeller term; its junctions, pods and strut
  waterline read the sea.

**Rulings of the plan** (C1 to C13, with the reasons in the plan; each can be changed by Denis).

| | Ruling | Cost if wrong |
|---|---|---|
| C1 | The plane of the host loads (the buoyancy clip, the strut waterline) is the plane of the sea step, the object that the engine gets; the buoyancy stays along gravity; with `"none"` no plane (the whole loft volume) | one argument at two calls |
| C2 | The flight and the march call the same host load functions with the same inputs; `SEA_HOST_LOADS` is deleted | P2 and P3 ran again (17 s and 706 s); no value moved |
| C3 | The propeller advance speed `(1 - w) (v_body - v_water) . axis` at the hub, `w` of calm water (5.2) | the thrust ripple of a propeller in a sea |
| C4 | Pods, junctions, strut waterline: the onset is `onset_of_body + water_velocity` at the point; no new drag model; no source for these parts in a sea (5.2) | designer (added by the fix wave): these host drag terms get a wrong inflow in a sea; the sea changes them by 4 to 6 % in the long test sea of task 1 (measured; 5.2) |
| C5 | No start heading and no start height keyword; a state starts at yaw 0 at the place that `make_state` gives | a flight in a quartering sea needs a sea made for it; with `"none"` the tops of the struts of the test boat are 14 to 29 mm under calm water (study value, spike M4) |
| C6 | One line `POINT_ABOVE_SEA_STEP` for a step (only with a free surface); no lines of `sea.describe()`; no memory of a sea in a `State` | a caller that wants the lines of the sea asks the sea |
| C7 | `out.sea` is `SeaStepRecord(height_m, plane_miss_m)`, made by the function of `Result.sea`; None with no sea and for a call that makes no sea step (R47) | the plan states no cost |
| C8 | `K` and `Ma` stay those measured in calm water at the start; the flow state of a new state is the settled state of a calm trim | a start transient in the first steps (not measured) |
| C9 | The sea graph is captured at each Warp build | the plan said 13 ms a build; measured 4 to 5 ms (warm kernel cache) |
| C10 | The verdict of D1 comes from S1: the MiniPOC held at its trim through `sim.advance(..., sea=sea)` (no MiniPOC controller before stage 7) | the plan states no cost |
| C11 | F2 uses the `PROTOTYPE` gains of the Warp linear model for the two engines, band 1e-5; the reference side is a stored result (read only in a run by hand: `test-reference` computes it in each run, about 358 s, R54) | the plan states no cost (the reference linear model takes 2351 s) |
| C12 | No `blocks_made` in the engine seam; S2 counts from the health lines | the plan states no cost |
| C13 | Not in the plan: the text of `WAKE_ON_PLANE`; a lever on the fit time for 675 components; a trim in a sea; a MiniPOC flight in a sea (stage 7) | see "Open, for Denis" |

**Rulings of the build** (R41 to R55; they continue R18 to R40 of section 14; the name in the
ledger is in brackets; each can be changed by Denis).

- R41 (P1). Task 3 changes `points_above_sea` and `POINT_ABOVE_SEA` where task 2 put them
  (`sim/sea_report.py`). Cost: none.
- R42 (P2). `advance.py` imports `sea_record` by name and calls it in the host window, inside
  the `try` that ends the pending step. Cost: one test changes its patch target.
- R43 (P3). The implementer of task 3 chose the march of the one-line test so that it has more
  than one run of steps; the assertions stay. Cost: a test with one run would not prove the
  count of runs.
- R44 (P4). In F2 a "new line" is a health line of a step that is not one of the lines that
  each `Outputs` of that simulator gets last (the build and step lines); after a review the
  baseline is the first step of each flight. Cost: the assertion is too strict or too loose; a
  sea line that is there at step 1 already is not seen.
- R45 (P5). `f1_minipoc` takes the wave-table folder (`store`), as `p2_walree` does. Its last
  clause ("no kept store of results") is replaced by R50. Cost: a signature.
- R46 (P6). An error in the host work of a sea step makes the state faulted (the flow step is
  done), as on the calm path; the test makes the next step on a copy made before the call. The
  assertion of the plan contradicted the rule of the calm path. Cost: a user who catches a host
  error in a sea step must go on from a copy, as in calm water.
- R47 (P7). `Outputs.sea` holds the record of the sea step also when the body update gives a fault
  (the sea step was made); None only for a call that makes no sea step. Cost: one field of a faulted
  output. Tested by the fix wave: `test_a_step_with_a_fault_keeps_the_record_of_its_sea_step` (a
  fault of the flow step and a fault of the body update).
- R48 (P8). The test and `points_above_sea` keep only the runs of `step_runs` with a count
  above 0. Cost: none (the other reading states a wrong number of runs).
- R49 (P9). The stored reference flight of F2 takes a digest of `tests/trim_craft.py` and
  `tests/flight_craft.py` as a key argument; `KEY_PATHS` of `tests/oracle.py` does not change,
  and one sentence of its docstring names this second way. Reason: the two files in `KEY_PATHS`
  would make each stored result cold (about 750 s, measured in an earlier build) at each edit
  of two widely used helper files. Cost: if Denis wants the files in `KEY_PATHS`, a one-line
  change and one cold pass. The stored flight serves a run by hand only: the tier
  `test-reference` runs with `--oracle live` and computes the reference flight in each run
  (about 358 s, measured by task 5; I2 of the whole-branch review, R54). Since the fix wave the
  key holds kp, kd and the sign of each loop, and the flight makes its gains from the key (M2).
- R50 (P10). F1 builds the MiniPOC with `Store(kept, on_disk=("drag_table",))` (option
  `--kept`, default `~/claude-scratch/2026-12-07/step-time/kept`, the store of
  `measure_sea_step.py`): the craft file has `tables="kept"`, and `hs.build` refuses it with no
  store. Only the drag tables are read from disk; a trim or a march is never read back. Cost: a
  default path in scratch in a second script; one argument to change.
- R51 (P11). The `rms` of the F1 record is the rms about the mean (the page says so); the plain
  rms is sqrt(mean^2 + rms^2). Cost: one line and one F1 run (66 s).
- R52 (P12). The verdict of S1 holds only with 0 faults in the runs of the gate case (a step
  with a fault is fast and lowers the median); the three parts of band D1 do not change. Cost:
  none for a run with 0 faults (each run had 0).
- R53 (P13). The fix wave takes I1 to I4, M1 to M8 and M16 of the whole-branch review; the other
  minors (M9 to M15) stay as the review sorted them ("leave", with its reason). Reason: one fix
  wave, the list of the reviewer. Cost: a polish item waits.
- R54 (P14). F2 keeps its marks (`reference_slow`, in `test-reference`); the text says about
  358 s in each run of `test-reference`, and the choice goes to Denis (open point 11). Reason:
  Denis approved F2 in `test-reference` (plan decision 4) on the words "about 6 minutes the
  first time", which were wrong for that tier (`--oracle live`). Cost: 6 minutes in each run of
  a tier that he runs by hand.
- R55 (P15). The fix wave does not run F2 after the change of its key (M2); the one run of
  `test-reference` on the final tree is its check. Reason: no test runs two times on one tree
  (rule of Denis). Cost: a fault of M2 shows in the tier run and needs one more fix.

**The whole-branch review** (2026-12-13, range 5153101..c2dd0c7; `final-review.md` in the run
records). 0 Critical, 4 Important, 16 Minor (9 wanted before a merge). The four Important
findings are all text that was not true: I1 the guide and main design 19.44 on what uses the
plane of the sea step, I2 the cost of F2 in `test-reference`, I3 the design places that cite the
old values of the page of the step time, I4 five statements of this section. The review found no
fault in the physics or in the code of the step: it checked by reading the frame of the sea step,
the sign of the water velocity in each host load, the buoyancy, the one plane for the engines and
the host loads, each exit of `advance` and the calm path. One fix wave did I1 to I4, M1 to M8 and
M16 (R53). The scoped re-review of the fix wave (range c2dd0c7..9d3981b, by reading only):
each of the 13 findings is addressed, 0 new Critical, 0 new Important, two new text minors (one
long line in main design 19.43; the 4 to 6 % of the cost of C4 comes from the four tests of
task 1, one of them the propeller test of C3).

**The end of the build** (2026-12-13, the code tree 9d3981b; each number measured).

- `pixi run test-all`: 4014 passed, 1 skipped, 24 xfailed, 0 failed, 731 s. The store of the
  reference results was cold (63 read, 79 computed), because the branch changes `src`.
- `pixi run test-reference`: 17 passed, 0 failed, 768 s, with F2 in it. This run is also the
  first run of F2 after the change of its key (R55): it passed.
- `pixi run lint` and `pixi run typecheck`: no finding.
- The records against the final tree. F1 and S1 of the record are of a run on 242a4cf, before
  the last change of `src` (aaabf24 of the fix wave). The part F1 ran one time again on the
  final tree (67 s, into a copy of the record in the run records, `scratch/final-f1/`): each
  value of the four headings is bit-equal to the committed record; only the times and the
  version fields differ. The MiniPOC of F1 has section tables, so this run goes through the
  changed `strut_loads` in a sea. S1 was NOT measured again on the final tree: the verdict of D1
  is of 242a4cf. The A/B below is of the final tree, with no sea only.
- The calm step, base against branch, in ONE session (the question of the whole-branch review):
  the same script on the two trees, 8 new processes in the order base, head, head, base, base,
  head, head, base, 100 warm steps and 1000 timed steps each, the MiniPOC held at 6 m/s, no sea.

  | Basis | Base 5153101, mean of 4 medians (spread) | Branch 9d3981b, mean of 4 medians (spread) | Branch minus base |
  |---|---|---|---|
  | `sim.advance` | 3.0425 ms (13.4 us) | 3.0458 ms (15.0 us) | +3.3 us, below the spread |
  | `engine.step` | 2.6681 ms (16.9 us) | 2.6724 ms (5.9 us) | +4.3 us, below the spread of the base |

  So the shift of +12 to +22 us between the two records of two sessions is not found in one
  session: a calm step costs the same within the spread of the runs. The cause of the
  difference between sessions is not measured. The device memory of one Warp build is the same
  on the two trees (776 MiB for the process by `nvidia-smi`, 648 MiB by Warp): the second graph
  adds no memory that these two readings show. Records: `ab-report.md` and `scratch/ab/` in the
  run records.

**Not done, stated.**

- Ruling C13: the text of `WAKE_ON_PLANE` ("the calm-water plane"; in a sea it is the plane of
  the step); a lever on the fit time for 675 components; a trim in a sea; a MiniPOC flight in a
  sea (stage 7).
- No start heading and no start height of a flight (C5).
- The buoyancy plane has a wiring test (one `wet_lofts` call with the plane) and no value test.
- The strut waterline in a sea has a function test (task 1) and no test through a flight.
- F2 does not exercise the host loads: the test boat has none.
- The start transient of a flight in a sea (C8) is not measured.
- The bands of task 1 are estimates (measured margins above).
- The Warp twin of a flight and a march covers `"none"` only.
- The ledger has 41 lines "minor (deferred)" at the end of the task reviews. The whole-branch
  review sorted them: 13 fixed by the fix wave, 20 left with a reason, 5 already gone in the
  tree, 3 open points (open points 13, 14 and the Warp twin above). Its minors M9 to M15 stay
  (R53).

**Open, for Denis.**

1. The sea of 675 components: largest lag 11.09 to 11.82 ms against the 10 ms of band D1
   (reported, not gated, by your answer of 2026-12-12). A lever exists (the plane fit in series,
   0.50 ms in the study) and is not in plan C.
2. Closed by a measurement (block "The end of the build"): the calm path on the basis
   `sim.advance` was 3.052 ms in the record against 3.03 to 3.04 ms of the prototype, two
   sessions. One A/B in one session gives +3.3 us (`sim.advance`) and +4.3 us (`engine.step`),
   below the spread of the runs, and the same device memory. No decision is necessary.
3. A start heading and a start height of a flight (C5; decision 2 of the plan): no keyword now;
   stage 7 (the ROS node) needs a start pose and decides the interface.
4. The text of `WAKE_ON_PLANE` says "the calm-water plane" also in a sea (C13). A change of that
   constant can move stored keys. **Closed** by design 19.46 (branch `health-line`, commits
   e0ecbde..5d83c0e and the commit of its task 9): change 2 gives "were above the plane"
   (1658ca03); no baseline key moved (gate item 1); the stored texts of
   `docs/validation/free_surface.json` keep the old words (D7).
5. The stored reference flight of F2 keys on a digest of two helper files, not on `KEY_PATHS`
   (R49). This point has less weight now: the stored flight serves a run by hand only (R54).
6. The F1 build reads the kept drag tables from a default folder in scratch (R50).
7. No check has host loads in a sea with a band: P2 and P3 have no section tables, F2 has no
   host terms, the buoyancy plane has no value test.
8. The rms of the F1 record is the rms about the mean (R51).
9. Text outside the places of this task that still names check S2 as the verdict of D1: the
   preconditioner design (`2026-12-12-preconditioner-on-device-design.md`) sections 7 (D1),
   8.1 and 8.5; main design 19.43 (19.44 states the correction). `README.md` names the flight in
   a sea and `sea=` since the fix wave (M7).
10. Still open from section 14: points 3, 4, 7, 8 and 9, and decision D4.
11. F2 costs about 358 s in each run of `test-reference` (R54; the tier runs with `--oracle
    live`). Keep it there (recommended), or put it in another tier: without `reference_slow` it
    goes to `test-all`, and each change of `src` then makes it cold (about 358 s in the next
    `test-all`). The whole tier `test-reference` with F2 in it: 768 s on 9d3981b (measured).
12. The line of a step in a long flight: each call with fit points above the sea gets one line
    `POINT_ABOVE_SEA_STEP` (ruling C6), so a run of steps gives one line at each step (the steep
    march of the tests, at a forced shallow pose, has runs of 41 and 36 steps). The other step
    lines do the same. A logger of stage 7 needs a rule. **Closed** by design 19.46 (branch
    `health-line`, commits e0ecbde..5d83c0e and the commit of its task 9): a flight step still
    gives the lines of its own step (decision 6, no memory in the state), now as records
    (`Outputs.health_lines`) with their step (`Outputs.step`, from 0; e86e7c94). The rule of
    the logger is one function: `hs.health.grouped` and `hs.health.texts` on the lines of many
    steps give the groups and the texts of a march (ruling H6; d67f93cb).
13. The line `POINT_ABOVE_SEA` of a march gives "steps 5 to 5 (1 runs of steps)" for one run of
    one step (the text of the plan). A change of the text needs F1 again (66 s) for the record.
    **Closed** by design 19.46 (branch `health-line`, commits e0ecbde..5d83c0e and the commit of
    its task 9): change 3 deletes the march template; a march gives one line with the step words
    of the one text function (`step 5: 2 fit points are above ...`); F1 ran again (1658ca03,
    40bbe1ab, b9ef96be).
14. The raw JSON of S1 is not a file in the repository: the page `sea_step_time.md` cannot be
    made again without a run (as before plan C).
15. P2 and P3 of the record are of a run on 1282b04 with three changed files (two scripts and
    one test, `version.changed` of the record); the page shows the commit only. The fix wave
    changed `src` after that run (aaabf24: `strut_loads` pairs the water velocity by a row
    index, docstrings, a redundant test of `fit`), so "no file of `src` changed" is true at
    c2dd0c7 only. The craft of P2 and of P3 have no section tables, so they have no strut drag
    at the waterline (by reading; P2 and P3 not run again). P3 again costs about 706 s.
