# Lift corrections (stage 3, second design)

Date: 2026-12-08. State: decisions D1 to D5 taken by Denis (section 7); his read of the whole text is open. Approach C chosen by Denis on 2026-12-08 ("ok c").

This is the second design of stage 3 (the first is the force balance, design 19.36 of
`docs/superpowers/specs/2026-11-19-simulator-design.md`). It corrects the lift of the lattice for
viscosity: lift slope, zero-lift angle, flap efficiency and, with the second part, the lift near
and past stall.

## 1. Intent

Denis, 2026-12-08: "the overall goal is to have accurate authority for the controller and overall
envelope". The controller needs the right lift for each flap angle and incidence. The envelope
needs the right lift near its limits: high incidence and large flap angles at low speed
(take-off), where the flap loses efficiency and the section stalls.

Today the lift is that of the lattice: a potential flow. Its lift slope is near the right value
(the thickness and the viscosity nearly cancel, 19.36), but at the Reynolds numbers of these craft
(about 3e5 to 2e6) the viscosity takes a large part of the flap and camber lift. The only factor
table in `walree1999` (Appendix C, NACA 16-309) gives a flap efficiency factor of 0.607 at Re 1e5
and 0.789 at 1e6, and a camber factor of 0.716 and 0.904. The lattice has no stall: 19.36 only
writes a health line when a strip lift coefficient leaves its table branch.

## 2. Goals, non-goals, anti-goals

Goals:
- G1. Part A: a one-pass correction of incidence, camber and flap (`walree1999` eq. 2.85 to
  2.88), with the factors from the craft's own section tables at the Reynolds number of each
  strip. For the controller; cheap; on by default when the tables are on (decision D1).
- G2. Part B: a coupling of the section tables into the solve, iterated in each step, that gives
  the nonlinear flap efficiency, the maximum lift and a lift past stall. For envelope studies;
  behind a switch, off by default.
- G3. One reading of the tables (the lift branch against incidence and flap angle) for the two
  parts. B starts from the result of A.
- G4. Both engines (reference NumPy fp64 and Warp fp32) as twins, as today.
- G5. The MiniPOC step stays under 4 ms at 6 m/s with A on, and with B on at its default pass
  count.

Non-goals:
- Ventilation, the free surface, spray (stage 5); cavitation (stage 11); dynamic stall and stall
  hysteresis (`leishman2006`, `hansen2004`: not in stage 3).
- New CFD runs (CFD is set aside by Denis, 2026-12-07).
- The drag model of 19.36 does not change; only the lift coefficient that it reads changes.

Anti-goals (what makes this a failure even if it runs):
- A factor or a relaxation value tuned so that a check passes.
- A result of stage 2 that changes when the tables are off.
- A lift past stall shown with no health line, or presented as validated.
- A craft file that must change for the correction to work.

## 3. What exists today (recon, 2026-12-08)

- Section tables: `SectionTable` (`src/hydrosandbox/definition/section_table.py:200`), axes
  incidence (-16 to +20 deg, step 0.5), Reynolds number (log steps of ratio 1.5 at most), flap
  angle (step 5 deg at most); values `cl`, `cd`, `cm`, confidence for the two settings (free,
  tripped), from NeuralFoil (`scripts/make_tables.py`); `ch` and `ch_cl` from XFOIL, tripped only.
- The engines get only the drag branch (`StripTables`, `src/hydrosandbox/solver/drag_tables.py:235`:
  cd against cl). The lift against incidence and the moment never reach the engines.
- The strip lift coefficient: `cl = 2 gamma[te_ring] / (|V| c)` with `V` the onset with no
  induced velocity (reference `solver/reference/drag.py:69-73`; Warp `_drag_kernels.py:155-157`).
  No effective incidence exists in `src`.
- Flap: the geometry does not turn. Only the kinematic normal of the rings behind the hinge turns
  (Rodrigues about `hinge_axis`; `Layout.geometry` `layout.py:243-261`, Warp
  `_geometry_kernels.py:89-112`). This is the equivalent-incidence form of `walree1999` §3.2.
- Camber: the ring normal is the normal of the mean surface at the three-quarter point
  (`mesh/lattice.py:14-22`, design 19.12). Camber is in the geometric normals, which the matrix
  also uses.
- Right side: `-(onset . normals_kinematic + wake_velocity . normals)` (reference `step.py:458`;
  Warp kernel `right`, `_wake_kernels.py:319`). The solve: an explicit inverse in the reference
  march; Bi-CGSTAB, 5 iterations, warm start, in the Warp graph (`device/solve.py:165`). One more
  solve costs 0.339 ms (boat) and 0.351 ms (MiniPOC) (`docs/validation/stage2a.md` §14e).
- Readers of the lattice lift coefficient: the drag read, the stall line (`sim/validity.py:142`,
  `:230`), the hinge load (`ch` read against `cl`, `solver/hinge.py`), and, through the loads, trim,
  `linearize`, `advance` and the controller runs.
- Switch: the viscous record is `hs.Solve` (`mesh/solve.py:289`), fields `tables`, `transition`,
  `viscosity_m2s` in `_VISCOUS_FIELDS` (`:157`), which make `viscous_id` (`:640`).

## 4. Sources and what each gives

- `walree1999` §2.6 eq. 2.85 to 2.88: the one-pass rule. `C_lv = 2 pi f_a f_t (alpha - f_c
  alpha_0p + f_delta alpha_delta_p delta)`; `alpha_e = f_a f_t alpha`, `alpha_0e = f_a f_t f_c
  alpha_0p`, `delta_e = f_a f_t f_delta delta`. The factors come from XFOIL at the Reynolds number
  of the section ("Xfoil results will be used in the computational method"). Valid with no serious
  separation: incidence up to about 8 deg, flap up to about 20 deg. 2-D factors are "assumed" to
  apply to strips of a foil of large enough aspect ratio.
- `walree1999` §3.2 (effective incidence approach): camber and flap as an equivalent incidence give
  a lift error of 5 % at aspect ratio 4 and 2 % at 8 (potential flow, against the full geometry).
- `walree1999` §3.4 (Hydres): the factors of eq. 2.88 from XFOIL at model scale, against model
  tests of three hydrofoil craft. Appendix D: the viscous factors give a bias of 7.2 to 16.0 % in
  the lift coefficient at model scale. These tests are near the free surface (stage 5).
- `godo2023` §2.2: a nonlinear dynamic lifting line in a time march. Each step: the section lift
  model is made linear about the operating point, the system is solved, the inflow is updated, and
  the loop repeats until two solutions of the circulation agree within a threshold. The first pass
  of a step uses the induced velocity of the last pass of the last step. The effective angle is the
  angle of the local inflow at the bound line.
- `kontogiannis2021`, `gallay2015`, `mukherjee2006` (stage 3 recon,
  `~/claude-scratch/2026-11-27/stage3-recon/corpus.md` point 1 and point 8): steady coupling
  methods; past stall the solution is not unique; remedies are under-relaxation (0.1 to 0.3 past
  stall, `kontogiannis2021`), artificial viscosity, a slope limiter. The alpha method (van Dam, in
  `gallay2015`) needs no relaxation in attached flow, and the way the effective incidence is formed
  changes the answer past stall.
- `martinezbarbera2025` §4.2: the tank lift of the kitefoil is above the potential code and the
  RANS of the same geometry; the authors name transition (Re 5e5 or less), hydroelasticity and
  tank blockage. A viscous correction lowers the lift, so the kitefoil moves away from the tank.
- `wadlin1955` (NACA Report 1232): rectangular hydrofoils of aspect ratio 10 and 4, NACA 64A412,
  8-inch chord, no twist, measured in a towing tank. Fig. 7 gives the lift coefficient of the
  aspect-ratio-10 foil against incidence (-3.5 to 4 deg); Fig. 10 gives its lift-curve slope and
  zero-lift angle against Reynolds number (up to about 2e6) at depths 0.84c and 3.84c. A 3-D check
  of the slope and zero-lift parts of A, with no flap. At 3.84c the free surface still acts on the
  lift (Wadlin's own depth ratios); our solver has no free surface until stage 5.
- `grumman1965` §3.3.5, Fig. 3.3.5-1 and 3.3.5-2: the measured lift curve of the 64A309 section
  (Re 2.425e6) and its flap lift curve with a 25 % chord flap, credited there to Baloga 1979
  (Caltech water tunnel, HSWT 1131). A 2-D check of the flap efficiency that the tables give to A.
  Water tunnel: the text notes cavitation-number effects on some points.
- Checked and not usable as a 3-D check: `day2019` (the geometry of the foil is "not publicly
  available").
- Data of fcs-sandbox2 (Denis, 2026-12-08: "do not take previous fcs-sandbox interpretation /
  digitisation of the validation case for granted, they may be error"): its digitised points,
  geometry guesses and source names are not used. A survey of its pages (2026-12-08) found faults:
  `day2019` figures that disagree with each other, an aspect-ratio-4 `wadlin1955` slope that
  changes by a factor of 2 at zero incidence, the 64A309 flap data credited to another report, and
  citations that disagree. Each check of this design reads its data again from the corpus source.

## 5. Approaches (Denis chose C)

- A alone: one-pass factors. Cheap and robust; no maximum lift; constant flap efficiency at large
  flap angles. Not enough for the envelope.
- B alone: table coupling in the solve. Nonlinear flap efficiency, maximum lift, lift past stall;
  2 to 3 more solves per step; stability in a time march with a free body is ours to show; past
  stall the answer may not be unique. With no A first, there is no cheap result in attached flow
  to compare with.
- C (chosen): A as the default for the controller, B behind a switch for envelope studies, one
  table reading for the two. B starts from A.

## 6. The design

### 6.1 The lift tables of a strip (shared by A and B)

At build, for each strip with a section table: from the table of its section and the transition
setting of the solve (decision D2), the lift coefficient against incidence, Reynolds number and
flap angle, `cl_v(alpha, Re, delta)`, on the axes of the table. The engines get it as a per-strip
table, as `StripTables` carries the drag branch today. A strip with no table (no section table, or
the tables off) gets no correction.

From the same table, the linear fit of each Reynolds node (A, below): the viscous lift slope
`a_v(Re)`, zero-lift angle `alpha_0v(Re)` and flap efficiency `tau_v(Re)` (`walree1999` eq. 2.86,
`C_lv = a_v (alpha - alpha_0v + tau_v delta)`). The fit window: incidence -4 to +4 deg and flap
angle -5 to +5 deg about zero (my call: inside the attached range of `walree1999`, wide enough for
more than 10 table points; no source gives a window).

The potential values of the same strip, `alpha_0p` and `tau_p`: the zero-lift angle and the flap
efficiency of a 2-D lattice of the strip's own chordwise rings (its ring corners and normals, flap
by its kinematic normals, the slope fixed at `2 pi`). My call; `walree1999` uses thin-wing theory.
Why: A and B then correct the lattice that runs, and the chordwise error of a flap on 2 to 4 rings
(stage 2a item 5) is corrected with it. Cost if wrong: one function changes; no source for it.

Checks of the fit at build (my calls; no value is clamped or replaced, because a replaced value is
a tuned value):
- The fit uses all table points of the window. When a point of the window has a confidence below
  the note value of 19.36 (`CONFIDENCE_NOTE`, 0.5), the build writes a note for that strip, as the
  drag tables do today.
- `a_v` and, on a strip with a flap, `tau_v` must be greater than 0. If not, the build refuses the
  table with an error that names the section, the Reynolds node and the value.
- A symmetric section is no special case: the camber term of 6.2 is a difference
  (`alpha_0p - alpha_0v`), not a ratio, so it is 0 when both are 0 and small when the camber is
  small.

### 6.2 Part A: the one-pass correction

The target of each strip is the viscous line of 6.1, `C_lv = a_v (alpha - alpha_0v + tau_v
delta)`; the 2-D lattice of the strip gives `2 pi (alpha - alpha_0p + tau_p delta)`. Three
changes make the strip give the target, at the Reynolds number of the strip in this step:

1. The flap: the kinematic normals of the rings behind the hinge turn by `delta_e = f_d delta` in
   place of `delta`, with `f_d = tau_v / tau_p` (`walree1999` eq. 2.88, `delta_e`). `tau_p` is not
   0 on a strip with a flap, so the ratio is defined. The flap rate turns the same way
   (`f_d` times the flap rate), so the flap keeps one effective angle in time.
2. The camber: a normal velocity `-|onset| (alpha_0p - alpha_0v)` on all rings of the strip, in
   the right side. It moves the zero-lift angle of the strip from `alpha_0p` to `alpha_0v`. This is
   the camber term of eq. 2.87 written as a difference, so a symmetric section gets 0 (my call: a
   uniform incidence in place of a scaled camber line; the 2-D lift is the same, the chordwise
   load shape is not; no source).
3. The slope: the whole kinematic part of the right side (the onset with the body rates, the gust
   and the flap rate, on the kinematic normals of change 1, plus the camber velocity of change 2)
   gets the factor `f_s = a_v / (2 pi)` (eq. 2.88, `f_a f_t`).

So the right side of a ring of a strip with a table is

`-( f_s (onset . n_k(delta_e) - |onset| (alpha_0p - alpha_0v)) + wake . n_g )`.

The matrix does not change. The wake term gets no factor (my call: eq. 2.88 corrects the
incidence of the section; the wake velocity is induced, and `walree1999` does not say how Hydvlm
treats it; no source). The rate terms (body rates, gust, flap rate) get the same `f_s` as the
incidence (my call: the slope of the section applies to each change of incidence, quasi-steady;
no source gives a separate factor for them; the controller and `linearize` see this damping).

The Reynolds number of a strip: `|onset| c / nu` at its strip point, the same as the drag read
today. The factors are read from their table by linear interpolation in log Re, clamped to the
axis, with the clamp in the existing health line of 19.36 (no new line).

A has no extra solve. It is in the existing right-side kernel and its reference twin.

What A does not do: the maximum lift; a flap efficiency that changes with the flap angle; the
change of the induced incidence with the section slope (in 3-D, A scales the whole lift of a strip,
the induced part with it; a lifting line with the viscous slope does not). The third point is why A
and B differ in 3-D (6.4).

### 6.3 Part B: the table coupling

Behind a switch (decision D3), off by default. Each step, after the solve of A:

1. For each strip: the lift coefficient of the lattice `cl_l` (as today, from the circulation of
   its trailing-edge ring).
2. The effective incidence of the strip by the corrected 2-D model of 6.2 (the alpha method):
   `alpha_e = cl_l / a_v + alpha_0v - tau_v delta`.
   It is the incidence at which the corrected 2-D strip gives `cl_l`. (My call, from the alpha
   method of the recon; `godo2023` takes the angle of the local inflow at a bound line, which a
   lattice with several chordwise rings does not have. Cost if wrong: the answer past stall moves,
   `gallay2015`.)
3. The table value `cl_t = cl_v(alpha_e, Re, delta)`.
4. A correction of the incidence of the strip, `d_alpha = omega (cl_t - cl_l) / a_v`,
   added to all its rings as a normal velocity `-|onset| d_alpha` in the right side, summed over
   the passes of the step.
5. Solve again, from the last circulation.

Passes: a fixed count `K` per step, the same in the reference engine and in the Warp graph (the
graph cannot branch on a residual). Default `K = 2` (my call from the cost: two solves, about
0.7 ms on the MiniPOC; the plan measures the residual against `K` and the design records it).
The first pass of a step starts from the sum of the corrections of the last step (as `godo2023`
starts from the induced velocity of the last pass). Relaxation `omega`: 1 in attached flow (the
alpha method needs none); no source gives a value for a time march past stall; the plan measures
the march with `omega = 1` past stall first and records what happens.

The residual of a step: the largest `|cl_t - cl_l|` of the strips after the last pass. A residual
above a band (decision D5) gives a health line: B did not converge in this step.

Past stall: the table is read as it is; the health line of 19.36 (outside the branch) stays and
now names B. A lift past stall is a result of B and of NeuralFoil only, with no 3-D check: the
record says so.

When a measurement of the plan fails (my calls):
- B does not reach the residual band in attached flow at `K = 2`: the plan may raise `K` while the
  MiniPOC gate C8 holds, and records the count it takes. If no `K` under the gate reaches the band,
  the work stops for Denis.
- A march past stall with `omega = 1` diverges or does not converge: the plan may take `omega` in
  0.1 to 0.3 (`kontogiannis2021`, past stall, steady), measured, and records the value and the
  march. If no value in that range gives a march with no fault, B stays valid for attached flow
  only, the health line says so past the branch, and the record states the limit. That is a
  result, not a stop.

The correction is a state of the march (my call): the sum of `d_alpha` of each strip is an array
of the march state in both engines, as the wake is. So a saved state, the settle and trim of 2c
and the states of `linearize` carry it. A captive case (no time) starts it at 0 and runs the
passes of B until the residual band holds or `CAPTIVE_SOLVES` is reached, as the captive solve
runs again today (ruling P19).

### 6.4 The checks

- C1 (exact). With `f_s = f_d = 1` and `alpha_0v = alpha_0p` on all strips (a test table), A
  gives the result of `lift="lattice"` within the fp32 round-off of the right side (Warp) and the
  fp64 round-off (reference).
- C2 (exact, linear). In a steady captive case with `f_d = 1`, `alpha_0v = alpha_0p` and one `f_s`
  on all strips, the lift with A is `f_s` times the lift with no correction (the system is linear;
  the wake is in the matrix).
- C3 (consistency, 2-D). A rectangular foil of aspect ratio 40 at the middle strip: with B
  converged, the strip lift equals `cl_v(alpha_e)` within the residual band; with A, the middle
  strip lift slope is `f_s` times the slope with no correction.
- C4 (A against B, 3-D, measured). The boat, the MiniPOC and the kitefoil in captive cases in the
  attached range: the lift of A and the lift of B. Expected to differ by a few per cent at the
  aspect ratios of these foils (6.2); the difference is the error of A and is recorded for each
  craft. Band: decision D5.
- C5 (2-D sources against each other, recorded). The lift slopes of the NeuralFoil tables against
  the 2-D RANS slopes of `docs/validation/rans_section.md` (POC at Re 1e6 and 3e6, MiniPOC at 6e5):
  the error of the table data that both parts use. No band: it is a record of the input.
- C6 (twins). Reference against Warp with A on and with B on: `RUN_BAND` (1e-4), as today.
- C7 (march). With B on, a free flight of the boat and of the MiniPOC (the flights of stage 2c)
  runs with no fault; the residual of B is recorded.
- C8 (step time, gate). MiniPOC at 6 m/s, median of `sim.advance` with A on: under 4 ms; with B on
  at `K = 2`: under 4 ms. Boat and kitefoil recorded.
- C9 (kitefoil tank, recorded). The kitefoil rows of 19.36 again with A and with B. Expected to
  move away from the tank (section 4). Recorded with the reason; no band.

- C10 (Wadlin aspect ratio 10, recorded). The rectangular NACA 64A412 foil of `wadlin1955` as a
  test craft (aspect ratio 10, 8-inch chord, no twist; the strut not modelled), with section tables
  made for it by `scripts/make_tables.py`. Lift against incidence at the speeds of Fig. 7, and the
  slope and the zero-lift angle against Reynolds number as in Fig. 10, with `lattice`, `factors`
  and `coupled`. Compared with the points at 3.84c; the free-surface effect at that depth is stated
  next to the result, not removed. Recorded; no band.
- C11 (64A309 flap, 2-D, recorded). The lift of the 64A309 section with a 25 % flap from a section
  table made for it, against Fig. 3.3.5-1 and 3.3.5-2 of `grumman1965`: the lift slope, the
  zero-lift angle and the flap efficiency. This checks the table data that A and B use, not the
  lattice. Recorded; no band.
- Data rule of C10 and C11: each point is digitised again from the figure image in the corpus
  (`get_image` of the figure), with the figure, the axis calibration and the points kept in a data
  file under `tests/validation/data/` with the source and page. No number from fcs-sandbox2 is
  copied. When a figure cannot be read to better than its scatter, the record says so.

No measured 3-D lift data with flaps in deep water, at these Reynolds numbers and with a known
geometry, is in the corpus. The design has no validation band on 3-D lift; this is a stated limit.
C10 checks A in 3-D with no flap; C11 checks the flap input in 2-D only.

### 6.5 What changes outside the two engines

- Kept results and the frozen baseline: A on by default (D1) changes every result of a craft with
  tables (captive, trim, `linearize`, `advance`, the drag read, the hinge load). These keys change
  by one ruled change section with digests (`tests/baseline/rulings.md`, route (a) of the step-time
  work). With the tables off, no key changes and `viscous_id` does not change.
- One field of `hs.Solve`, `lift`, with the values `"lattice"` (no correction), `"factors"` (A)
  and `"coupled"` (A, then B), and a field `lift_passes` (the `K` of B, default 2). The two are in
  `_VISCOUS_FIELDS`, so they enter `viscous_id`. With the tables off they have no effect, and
  `viscous_id` of a solve with no tables does not change. The default of `lift` is decision D1.
  `"lattice"` is how a user (and C1, C4, C9) gets the lift with no correction through the public
  interface. (My call for the names; the plan may rename.)
- The trims of the saved craft move (the lift at a flap angle changes). The trim tests of stage 2c
  and 3 read their values from the store; the plan lists them.
- The hinge load reads `ch` against the corrected `cl`.
- The design 19.36 text "the lift is that of the lattice" changes; section 9.6 of the simulator
  design gets an amendment (19.37) that points here.

## 7. Decisions of Denis (2026-12-08: "ok for recommended and default tripped")

- D1. The default of `lift` when the tables are on is `"factors"` (A on). Every result of a craft
  with tables changes, by one ruled change. `"lattice"` stays for the lift of today.
- D2. The lift tables use the transition setting of the solve, one setting for lift and drag. The
  default of that setting is `tripped`; this also closes the open default of 19.36.
- D3. B is behind a switch (`lift="coupled"`), off by default.
- D4. My calls stand unless Denis says otherwise in his read: the fit window and the potential
  model of 6.1 (the lattice's own 2-D values, not thin-wing theory); the fit checks of 6.1 (notes,
  a refused table, no clamp); the camber as a uniform incidence and the rate terms with `f_s`
  (6.2); no factor on the wake term; the fall-back rules of B and B as a state of the march (6.3);
  the field names (6.5).
- D5. The bands, set before any result: the residual of B 0.005 in `cl`; C4 recorded, no band
  (no source gives the right value); C6 `RUN_BAND` (1e-4); C8 4 ms.

## 8. What is left to the builder

The kernel layout of the per-strip lift table, the interpolation code, the place of the B passes
in the Warp graph, and the tests of each item of 6.4, within the rules of this repository (twins,
focused tests per task, one tier run at the end, no test above about 10 s without Denis).
