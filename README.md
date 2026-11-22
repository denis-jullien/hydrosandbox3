# hydrosandbox

`hydrosandbox` (import as `hs`) is the definition and mesh side of a simulator for hydrofoil
craft. You define a vessel as typed parts: rigid bodies, point masses, foils with flaps,
struts, pods, servos, shafts, propellers and height radars. Every part is given in body axes at
zero joint angles. A frame tree with fixed and revolute joints moves the parts; it does not
place them. A mesh plan sets the vortex-lattice size of each lifting part. `hs.mesh` makes the
lattices and the lofts and runs the build gates. A gate reports a fault; it does not repair the
mesh. The mesh goes to ParaView files.

A foil or a strut is a list of sections along the span. The section plane holds the body x axis
and follows the local span direction. Where a part bends, the two sides meet in a mitre. Between
two sections the surface is the straight-line loft of the two sections.

Two importers bring real craft into this definition: a reader of Gomboc `.foil` files and a CAD
session that reads STEP files. The folder `vessels/` holds two craft made with them.

`hs.build` makes a simulator of the vessel. In stage 2a it computes the loads of the lifting
parts with an unsteady vortex-ring lattice in unbounded water (see "Run a case").

## Install and test

pixi is the only package manager. Python is 3.14.

```bash
pixi install
pixi run test       # pytest, about 70 s
pixi run test-cad   # the tests that open the real STEP file; about 120 s
pixi run typecheck  # basedpyright
pixi run lint       # ruff
```

`pixi run test` does not run the slow CAD tests (marker `cad_slow`); `pixi run test-cad` runs
them, with the other tests of `tests/cad/` and `tests/vessels/test_kitefoil.py`.

The tests that read back the files and write the PNG pictures need `pvpython` (ParaView) on the
path. If it is not there, these tests are skipped.

## Use from Python

```python
import tempfile
from pathlib import Path

import hydrosandbox as hs

vessel = hs.reference_boat()
plan = hs.MeshPlan.for_vessel(
    vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
)
mesh = hs.mesh(vessel, plan)  # raises hs.GateFailed if a gate fails
print(mesh.report.table())

with tempfile.TemporaryDirectory() as folder:
    files = hs.export.paraview(mesh, Path(folder) / "vtk")
    print(f"{len(files)} files written")
```

A part is a key: `plan.of(vessel.parts.front_foil)` and `mesh.of(vessel.parts.front_foil)`
take the part object, not its name. `pixi run python examples/reference_boat.py` prints the
description of the reference boat.

A saved craft loads with `hs.Project.load`. Run this from the root of the repository:

```python
import hydrosandbox as hs

project = hs.Project.load("vessels/minipoc/project")
mesh = hs.mesh(project.vessel, project.plan, import_report=project.import_report)
print(mesh.report.table())  # with a source_position row for each lifting part
```

`pixi run python examples/saved_craft.py` prints the description and the gate table of the two
saved craft.

## Run a case

`hs.build` joins a vessel, its mesh and a configuration. The simulator runs two kinds of case:

- `hs.Captive`: body velocities and joint and flap angles that are held. One steady solve with a
  straight wake along the onset flow (100 lattice spans long). A mapping of flight quantities is
  a captive case with no angles.
- `hs.Prescribed`: the body velocities and the angles as laws in time (`hs.Hold`, `hs.Sine`,
  `hs.Step`, `hs.Samples`, or a number) for a duration, with an optional frozen gust
  (`hs.SineGust`). A time march with the ring wake of `katz1991` §13.12, one row for each step
  of `dt_s` (the time step of the mesh plan).

The wake core (design 19.15). A wake segment has the solid-body vortex core of `walree1999` §5.2
at the points of the other lifting parts: when such a point is nearer to the line of the segment
than the core radius `rc`, the velocity of the segment is the velocity at the point moved out to
`rc` on the same radial line, times `r / rc`. The core radius is `delta_v / 2` times the size of
the wake element across the segment (its width for a trailing segment, its length along the flow
for a spanwise segment; "the length or width of the vortex segment, as appropriate"), so a point
in the centre of a wake element gets no change; `delta_v = 1.0` is "a practical value" of the
source. A bound segment has no core, the wake of a part has no core on its own points, and the
leading segment of the newest wake row and the far segment of the straight wake have no core.
These parts of the rule have no source: one radius from the smaller element on a line that two
elements share, and the segments with no core (a consistency rule: the leading segment of the
newest row and the aft edge of the trailing-edge ring must cancel). The core on the points of
other parts only is a reading of the source, which applies the core to the interaction of two
foils; each band of one wing keeps its value. The source names the control points (our
collocation points) only; the same core at the middles of the bound segments, where the loads
read the velocity, is a choice of this design with no source (design 19.16). The source also
says that with a core the potential does not satisfy the Laplace equation, that in reality the
wake sheet cannot pass through the aft foil, and that "for a larger delta_v value the induced
velocity reduces too much". `hs.Lattice(wake_core=1.0)` sets `delta_v`; 0 gives no core (the law
before), a value below 0 is refused, no upper limit is set, and the value is in the configuration
document (it changes the identity of a configuration). A configuration document written before
this change has no `wake_core` and reads as 1.0 (format 1, no message).

```python
import hydrosandbox as hs

vessel = hs.reference_boat()
p = vessel.parts
plan = hs.MeshPlan.for_vessel(
    vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
)
sim = hs.build(vessel, hs.mesh(vessel, plan), hs.Config(dt_s=plan.dt_s))

level = sim.captive(hs.Captive({hs.flight.surge: 6.0}, {p.flap_port.angle: 0.05}))
fx, _, fz = level.total_wrench_body[:3]
print(f"captive: Fx {fx:.1f} N, Fz {fz:.1f} N")  # body axes, z down: Fz < 0 is lift
print(level.loads.of(p.front_foil).wrench_body)  # force and moment about the body origin

case = hs.Prescribed(
    {hs.flight.surge: 6.0, hs.flight.heave: hs.Sine(0.0, 0.2, frequency_hz=5.0)},
    {p.rake.angle: hs.Step(0.0, 0.02, at_s=0.05)},
    duration_s=0.1,
)
run = sim.prescribed(case)  # 21 steps of 5 ms
print(len(run.total_wrench_body), run.health, run.made_by["engine"])
```

The example stops at 0.1 s: the wake of the front foil reaches the elevator at 0.117 s (0.70 m at
6 m/s). In a longer run the wake passes the elevator. With the wake core, from 0.5 s no
one-step difference of the elevator load is above 2 % of its amplitude (record item 9), but the
entry of the first wake rows still gives a step (see the list below).

What stage 2a is and is not:

- Unbounded water: no free surface. A case that gives `height`, `pitch`, `roll`, `down`,
  `position` or `q` is refused; give the body velocities (`surge`, `sway`, `heave`) and the
  rates (`roll_rate`, `pitch_rate`, `yaw_rate`).
- No viscous effect: no friction drag and no stall. The drag is the induced drag only.
- The engine is the fp64 NumPy reference (`made_by["engine"]` is `"reference-numpy"`): the test
  oracle, not a real-time engine. A flow step of the reference boat (139 rings) takes about 0.1
  s (a march of 100 steps: 108 ms a step with the core, 92 ms with `wake_core` 0; not in the
  record); a step of the MiniPOC takes 92.7 ms (record item 6).
- The wake of a march moves with the onset of the body motion (no roll-up). Unless
  `hs.Lattice(wake_length_m=...)` sets it, its length is the distance along x from the foremost
  to the aftmost trailing edge plus 2 times the largest span of the lattice of a lifting part
  (a free tip width makes the lattice shorter than the part): each wake reaches 2 lattice spans
  behind the last surface (design 9.3; 1.94 spans of the part on the reference boat, 1.33 for a
  part of one strip with two free tips). On the reference boat (surge 6 m/s, heave 0.1
  m/s; default wake 2.37 m) the settled march differs from `captive` by +1.12 % on the elevator
  Fz, -2.65 % on the total pitch moment and -0.20 % on the total Fz; with a wake of 8 m by
  -0.17 %, +0.51 % and +0.03 % (record item 8). A captive case with a rotation rate keeps a
  straight wake and says so in `health`. A gust needs a motion with no rotation.
- A part in the wake of another part. On the reference boat in heave `Sine(0.1, 0.3, 2 Hz)` at
  6 m/s, measured from 0.5 s, the elevator Fz has one-step differences up to 0.37 N on an
  amplitude of 158.7 N, at no step above 2 % of the amplitude; with `wake_core` 0, up to 71.5 N
  on 153.0 N at 14 of 201 steps; with a wake that does not reach the elevator, up to 0.27 N
  (record item 9; the 2 % is the measure of the record and has no source). When the first rows
  of the wake reach the elevator (0.10 to 0.14 s) the load has steps of up to 18.6 N (18.605 N at
  0.120 s), equal to 6 decimals with `wake_core` 0 (not in the record): the core does not
  change this step. `walree1999` §5.2 finds this
  "discontinuity" on entry of the aft foil into the wake sheet. `health` does not report a
  spike.
- The load of a part in the wake of another part, against the strip count. The wake of the front
  foil of the reference boat lies in the plane of the elevator. Captive at 6 m/s, with 8, 12, 16,
  20, 24, 32, 48 and 64 strips on the two foils (`least_strips`), the elevator Fz is 73.24, 74.64,
  75.27, 75.59, 75.78, 76.05, 76.30 and 76.45 N and the total pitch moment +9.77 to +11.47 N m
  with the core; with `wake_core` 0 it is 103.4, 55.5, 55.9, 62.2, 68.3, 82.0, 78.3 and 76.2 N and
  -6.3 to +36.8 N m. With the elevator at 16 strips and 12, 14, 16, 18 and 20 on the front foil it
  is 74.82 to 75.49 N with the core, 55.9 to 69.3 N with `wake_core` 0 (record item 11b).
  `MeshPlan.for_vessel` gives 16 strips to each foil. The load with the core still moves by 4 %
  from 8 to 64 strips and by 1.6 % from 16 to 64, in order: the discretisation of the wake sheet
  of the front foil. `walree1999` §2.5 asks that the element widths of a forward and an aft foil
  make their trailing vortex lines coincide when they lie in the same plane; the strip layout
  does not do this (design 19.14).
- The MiniPOC elevators (span 0.27 m) see the wake of the front foil with 4 of its strips (64.9 mm).
  Their load at the saved plan is -11.15 N each (record item 6), and -12.62 N with strips 8 times
  finer (not in the record): the saved plan is 12 % below. The core does not change the load at the
  saved plan: the two outer trailing lines of the front foil on each side are at its 6.8 mm end
  strip, so the rule of the smaller element (design 19.15, item 5) gives them a core radius of 3.4
  mm, and no elevator point is in their core. At the saved plan the elevator Fz and the total My are
  -11.15 N and 68.92 N m with the rule (record items 6 and 11a), and -12.17 N and 67.26 N m with one
  radius from the larger element (not in the record); with strips 8 times finer they are -12.62 N
  (not in the record) and 67.04 N m (record item 11a). "The larger element" has no source and was
  measured on one craft only. The rule of the smaller element at a short end strip, the end strip
  rule of design 19.13 (item 4) or a finer front foil: a question for the next plan (design 19.16).
- The wake of a part has no core on its own points. With strips of two widths on one part (the
  MiniPOC front foil: 6.8 mm end strips next to 64.9 mm) a collocation point of a narrow strip is
  nearer to a trailing line than the half width of the wide strip (design 19.15).
- The result depends on how a foil is cut into parts, because the core acts between two parts only.
  A rectangular foil (span 0.8 m, chord 0.12 m, 16 strips, `tip_inset` 0, with a small aft foil 0.3
  m below it; not in the record) as one part gives Fz -609.88 N. Cut at the centre into two parts of
  8 + 8 strips it gives -609.88 N with `wake_core` 0 and -610.00 N with the core; 8 + 12 strips,
  -606.70 N and -604.31 N; 8 + 16 strips, -605.00 N and -602.87 N. With `tip_inset` 0.25 the core
  changes these values by less than 0.01 N (design 19.16).
- A junction of a strut and a foil has no model: the circulation of each part falls to zero at
  its ends, and the bound vortex lines have no core (the wake core is on wake segments only).
  The wake core acts at a junction, in two directions: the wake line of a strut foot is inside
  the core of the foil points near it, and the wake line of a foil is inside the core of the
  strut points near it. On the MiniPOC the rudder Fz is -0.176 N with the core (record item 6;
  -0.756 N before the core, the record of design 19.14). Most of this change comes from 4
  rudder segment middles on each side that are 0.17 mm (the nearest) from the wake line of the
  elevator at the junction, with a core radius of 9.2 mm (-0.225 N with these pairs only; not in
  the record). The change of the rudder side force (48.28 N to 48.49 N) comes from pairs that
  are not at a junction: 48.51 N with those pairs only and 48.26 N with the junction pairs only
  (not in the record). On the kitefoil the side components move by about 1e-6 N, from the wake
  of the mast foot. With a strut that carries load the change is not small (not in the record;
  the record has no case with leeway): the reference boat captive at 6 m/s with 0.5 m/s of sway
  (the front strut carries about 330 N) has a front foil Fz of -707.1 N with `wake_core` 0 and
  -678.1 N with the core; with 64 strips on the foils and struts 8 times finer, -681.2 N and
  -672.8 N. With `wake_core` 0 the front foil Fz changes with the sway as its square (-7.4,
  -28.0, -111.1 and -457.7 N at 0.125, 0.25, 0.5 and 1.0 m/s, the same at -0.5 m/s; -5.1,
  -20.6, -82.4 and -331.2 N with the core). At 0.5 m/s this is 18.6 % more lift with
  `wake_core` 0 and 13.8 % with the core, and 14.0 % and 12.6 % on the finer mesh. A lone flat
  plate in the same solver changes by 0.06 %, to less lift (not in the record). One part of the
  change is a mesh error that the core lowers (the default plan is 3.8 % above the finer mesh
  with `wake_core` 0, 0.8 % with the core). For the 13 % to 14 % that stay on the finer mesh it
  is not known if they are the potential flow of a strut with load on a foil or an error of the
  junction (design 19.16).
  `least_strips` 16 lowers the error at a junction; it does not remove its cause (design 19.13,
  item 3). The corpus gives no rule for the lattice at a junction (`willis2006` §4.1 and
  `ortega2010` §6.2 are not read). A strut gets `tip_inset` 0 from `MeshPlan.for_vessel`, so
  that the gate `junction_clearance` sees a strut foot. The
  cost: the side force of a lone strut at 4 degrees of sway incidence is +10.9 % from the
  converged value with `tip_inset` 0 and -3.2 % with 0.25 (design 19.12). This rule waits for a
  decision of Denis.
- The flap by rotation of the normals gives too little effectiveness `d(alpha) / d(beta)`:
  -10.20 %, -5.41 %, -2.77 %, -1.40 % at 4, 8, 16 and 32 chordwise rings against
  `flap_effectiveness(0.25)` (`bisplinghoff1955` eq. 5-298; 2-D, flap of 0.25 chord, the hinge
  on a ring edge; record item 5). This is the error of the discrete vortex method at the jump of
  slope; the rule of the normals does not change it (design 19.10). The section tables of
  stage 3 (design 9.6) must carry the flap effectiveness.

## Validation

`pixi run test-validation` runs the bands of stage 2a (marker `validation_slow`; design section
19.7, approved by Denis on 2026-11-21, as amended by sections 19.11 and 19.13 on 2026-11-22). A
band is never tuned. When a band fails and the failure is known and accepted by Denis, its test
gets a strict expected-failure mark with the reason and the measured value, so the validation
suite is green and a new failure is visible; a marked band that starts to pass fails the suite
until the mark is removed. A mark is added only on a decision of Denis; no band has a mark.

Strip layout (design 19.13). The sections of a lifting part give its shape; they are not ring
edges. The mesher keeps a ring edge at each hard point only: the two ends of the part, each flap
end, each kink (an inner section where the leading-edge line turns by more than 30 degrees,
`KINK_RAD`) and each junction (an inner section station that a section station of another
lifting part touches: the two mean lines are not farther apart than 0.05 of the chord,
`JUNCTION_FRACTION`, the fraction of the gate `junction_clearance`). So at a junction each of
the two parts needs a section. Between two hard points the strips have one width, and at a free
tip the outermost ring edge is a quarter of a strip inside the tip: `walree1999` §2.5 (after
Hough 1976), "the optimum free tip width is a quarter of the vortex element width when the vortex
elements have a constant width". The source rule is one width on the whole span; one width in
each segment between hard points has no source. A segment of length `L` with `t` free tips gets
the smallest count `n` with `w = L / (n + t tip_inset)` not wider than the strip limit of the
part: the smaller of `max_ring_aspect` times the mean ring chord and the span length over
`PartPlan.least_strips` (with a `tip_inset` of 0.5 or more a part can get one strip less than
`least_strips`). `least_strips` is 16 by default: `walree1999` §3.2, "For all uncambered
planform cases considered in this Section, N=4 and M=16 are required for errors less than 1% in
lift and 2% in induced drag" (one rectangular foil and one swept, tapered foil, each alone; for
cambered or flapped sections the same conclusions ask for 32 chordwise and 16 spanwise
elements). The count also lowers the error at a junction, which has no model (design 19.13,
item 3). `MeshPlan.for_vessel` gives a foil `tip_inset` 0.25 and `least_strips` 16, and a strut 0
and 1: the cases of the source are foils, and the 0 for a strut is a choice so that the gate
`junction_clearance` sees a strut foot (no source gives a rule for the end of a part at a
junction; the choice waits for a decision of Denis, design 19.12). A short end segment (a hard
point near a free tip, as the flap ends of the MiniPOC front foil) is shorter than
`1 + tip_inset` strips of the next segment: its free tip width is `tip_inset` strips of the next
segment and it is one strip of the rest; when the rest is narrower than 0.1 of the mean ring
chord (`MIN_WIDTH_FRACTION`, the limit of the gate `ring_min_width`), the hard point is left out.
The short end rule has no source. A flap that gets no strip is refused. `KINK_RAD`,
`JUNCTION_FRACTION` and `MIN_WIDTH_FRACTION` are mesh guards with no source; `WIDTH_TOLERANCE`
(1e-9, relative) is a numerical guard against round-off in the count and in the short end rule.
On the wing of aspect ratio 6 with 8 chordwise rings, the lift at 16 strips is -0.28 % from the
value extrapolated to 1/M -> 0 with the free tip width and +3.86 % with strips of one width up
to the tips (record item 10). The MiniPOC has 172 rings, the kitefoil 195 and the reference boat
139 (71 before the layout). Captive at 2 degrees, the induced drag (the force along the onset
flow) of the saved plan is 6.0 % (MiniPOC) and 1.8 % (kitefoil) below the value with strips 8
times finer (record item 11): the "2% in induced drag" of `walree1999` §3.2 is for one
uncambered foil alone, not a property of a craft. On the kitefoil the differences between the
four meshes have one sign and fall; on the MiniPOC Fz does not (with `wake_core` 0 the body x
force, Fz and the pitch moment do not; record item 11). The MiniPOC pitch moment of the saved
plan is +2.8 % from the value with strips 8 times finer (68.92 against 67.04 N m). A mesh plan
document written before design 19.13 has no `least_strips`, and each part then gets 16, also a
strut (`for_vessel` now gives a strut 1): the MiniPOC plan of before reads as 296 rings (172 now)
and the kitefoil plan as 230 (195), all gates pass, with the same plan id. Make such a plan again
with `MeshPlan.for_vessel`.

Normal of a ring. `katz1991` §11.1.1, Eq. (11.3), and `walree1999` eq. 2.53: the flow condition
uses the slope of the mean surface at the collocation point. The normal of a ring is the normal
of the flat quadrilateral on the aft half of its panel: a centred difference of the mean surface
about the collocation point, exact for a parabolic camber line (design 19.11, item 1b). It is
also the direction of the term `rho dGamma/dt A n` of the loads. On the cambered wing of the
record (f/c = 0.025, 16 strips, zero incidence) the steady lift at 2, 3 and 4 chordwise rings is
-1.18 %, -0.48 % and -0.30 % from 32 rings; the normal of the flat panel gave -47 %, -30 % and
-22 % (record item 2, before and after: design 19.12).

The 3-D wings of the bands have the spanwise layout of the source: strips of one width and the
free tip width 0.25. Along the chord the source used a cosine distribution for its N 1 against
N 32 result (`walree1999` §3.2); our rings are uniform along the chord (its §5.2). The
rectangular bands compare with our own finer results, as the source states them
(§3.2, §5.2). Measured values (`te_fraction` 0.2):

| Band | Measured | Band | Result |
|---|---|---|---|
| Rectangular AR 6, 4 deg, chordwise count: 2 x 16 against 16 x 16: lift, induced drag | -0.19 %, -0.44 % | 1 %, 2 % | passes |
| Same, spanwise count: 8 x 16 against the value extrapolated to 1/M -> 0 from 8 x 32 and 8 x 64: lift, induced drag | -0.28 %, -0.54 % | 1 %, 2 % | passes |
| Same wing, mean incidence 4 deg, k = 0.20, 8 x 16 against 16 x 16: heave, amplitude of the lift and of the force along x | +0.528 %, -0.100 % | 1 %, 1 % | passes |
| Same, pitch | +0.505 %, -0.085 % | 1 %, 1 % | passes |
| Same, 4 x 16 against 16 x 16: heave, amplitude of the lift and of the force along x | +1.764 %, -0.219 % | 2.5 %, 1 % | passes |
| Same, pitch | +1.639 %, -0.212 % | 2.5 %, 1 % | passes |
| Elliptic AR 20, 8 x 32: lift slope against `katz1991` eq. 8.36 | -1.71 % | 3 % | passes |
| Same: induced drag against eq. 8.37 | +0.90 % | 3 % | passes |
| AR 4, sweep 0, 8 x 32: lift slope against `katz1991` Fig. 12.17 (3.63) | -0.64 % (3.607) | 2 % | passes |
| AR 4, sweep 45 deg: lift slope (3.00) | -0.23 % (2.993) | 2 % | passes |
| 2-D heave (Theodorsen), 8 rings, k = 0.05 / 0.10 / 0.25: amplitude, phase | +0.04 % / +0.06 % / +1.04 %; +0.06 / +0.14 / +0.48 deg | 2 %, 2 deg | passes |
| 2-D pitch (Theodorsen), k = 0.05 / 0.10 / 0.25 | +0.03 % / +0.04 % / +0.96 %; +0.06 / +0.14 / +0.43 deg | 2 %, 2 deg | passes |
| 2-D gust (Sears), k = 0.05 / 0.10 / 0.25 | +0.04 % / +0.02 % / +1.05 %; +0.06 / +0.14 / +0.53 deg | 2 %, 2 deg | passes |
| 2-D Wagner, 8 rings, from U t / c = 1 to 20 | +2.18 % at 1 (the largest), +0.72 % at 2 | 3 % | passes |

All bands pass. The Wagner band starts at one chord of travel (design 19.11, item 3); before
it the lift is above the band: +4.76 % at U t / c = 0.5 and +3.11 % at 0.75 (in the record).

The oscillating bands read the N 16 x M 16 result in `tests/validation/data/stage2a_reference.json`
(`pixi run python scripts/validate_stage2a.py --unsteady`, about 11 minutes). The two meshes of
an oscillating band have the same wake rule (the default of `hs.Lattice`, 1.16 m on this wing),
so the band measures the chordwise count only: a wake twice as long changes the amplitude of the
force along x of the 8 x 16 heave case by +0.34 % (design 19.12).

The record of stage 2a (values declared, no band) is `docs/validation/stage2a.md`: the error of
2 to 16 chordwise rings (flat and cambered), the first wake ring fraction, the time step, the
flap, the saved craft, a cross-check with Ptera Software, on the reference boat the default
wake length and a part in the wake of another part, the spanwise strip count with and without
the free tip width, and the strips of the saved craft and of the reference boat (item 11). Items
9 and 11 also give the values with `wake_core` 0.
`pixi run validate-2a --record` makes it again from runs (22 minutes with 12 processes, all
items in one run; the 16-ring unsteady cases are the longest; the step times of item 6 come from
`--items craft --workers 1`); `pixi run -e crosscheck crosscheck-ptera` makes the cross-check
(6 minutes; a development-only pixi environment with Ptera Software).

`hs.export.result(result, folder)` writes the lattice and the wake of the last step of a result
to ParaView (`lattice.vtp`, `wake.vtp`, cell data `gamma`).

## Gates

`hs.mesh` runs eight build gates on each lifting part: `loft_volume_positive`,
`loft_min_thickness`, `chordwise_min`, `ring_aspect`, `ring_min_width`, `junction_clearance`,
`normals` and `step_ratio`. A pod has the gate `loft_volume_positive` only.

When the project has an import report, a ninth gate runs: `source_position`, the distance of
each imported lifting part to its source surface (the `.foil` laws or the CAD faces), measured
in two directions. Its limit is 1 % of the mean chord of the part. This limit is a first
setting of a mesh guard, not a value from a source. The gate also fails when the part changed
after the report measured it.

What the gate does not see. It reads the numbers of the import report; it does not measure. It
does not see a part cut short (the source points outside its end sections are not in the
measure; the report gives their largest distance as `uncovered_max_m`, and `hs describe` shows
it), a lifting part that the report does not name (`hs describe` lists it), a pod, a wrong frame
or pivot, or a wrong number in the report. For a craft from `.foil` files the script places the
part and its source with the same numbers, so the row measures the reader and the section
count; a test against the old plant checks the placement of the MiniPOC.

## The `hs` command

A project is a folder with `vessel.json` and `mesh_plan.json`, and `import_report.json` when an
importer made the vessel. A project made from a STEP file also has `cad_binding.json`: which
solid makes which part. Add `--json` to a command to get one JSON document. The exit code is 0
on success, 1 when a gate fails, and 2 on another error (a definition error, a usage error, or a
file or folder that cannot be read or written).

- `hs new-reference <folder>`: write the reference boat project into `<folder>`.
- `hs describe <folder>`: print the parts, the frames, the controls, the signals, the mesh plan
  and the import report.
- `hs check <folder>`: make the mesh and print one line for each gate and part. With an import
  report, `source_position` gives the distance of each imported part to its source.
- `hs mesh <folder> --out <out>`: write the ParaView files (`.vtp`) and `index.json` into `<out>`.
  When a gate fails, it prints the gate report and writes no file.
- `hs mesh <folder> --out <out> --pictures`: also write four PNG pictures (needs `pvpython`).
- `hs project types <folder>`: print a Python module with a typed class for the parts.
- `hs cad solids <file> --unit <u> [--axes "-x,+y,-z"] [--origin "0,88,0"]`: print the solid
  table of a STEP file in body axes and metres: index, box, extent, volume and face count.
  `--unit` is the unit of the file (`mm`, `m` or `inch`). `--axes` names the CAD axes that are
  body x, y and z; `--origin` is the CAD point of the body origin, in the unit of the file. It
  needs the CAD kernel.

Run them with `pixi run`, for example `pixi run hs check boat`.

## Importers

The definition script of a craft uses an importer to make the parts in body axes, and writes an
import report: the source files with their SHA-256, the distance of each part to its source,
and notes on what was not imported.

- Gomboc `.foil` files: `hydrosandbox.importers.gomboc.read_foil` reads the laws and the
  sections of each element, in the axes of the file. It needs numpy only.
- STEP files: `hydrosandbox.cad.open_step` opens a file with its unit and a map of its axes to
  body axes (`hydrosandbox.cad.AxesMap`) and gives a session: the solid table, the exact cut of
  a solid by a plane, and the distance of a point to the faces, in body axes and metres. A
  `hydrosandbox.cad.Binding` says which solid makes which part; `hydrosandbox.cad.apply` makes
  the parts and `hydrosandbox.cad.deviation` measures their distance to the CAD surface.
  `hydrosandbox.cad` needs the CAD kernel: OpenCascade through the Python package `OCP`, from
  the pip wheel `cadquery-ocp-novtk` (its metadata says Apache-2.0; OpenCascade is LGPL-2.1
  with its exception). The wheel carries other libraries under their own licences (FreeImage,
  LibRaw, OpenEXR, libgomp and others, in `cadquery_ocp_novtk.libs`); they were not checked one
  by one. The kernel is optional: `pixi install` installs it, and with pip it is the extra `cad`. Only
  the module `hydrosandbox.cad.kernel` imports it, inside its functions, so `import hydrosandbox`
  works without it.

## Vessels

The folder `vessels/` holds real craft. It is not part of the `hydrosandbox` wheel. A craft
folder holds `assets/`, the source files (see `assets/SOURCES.md`); `define.py`, the
definition script; and `project/`, the saved project that the script writes.

- `vessels/minipoc/`: the MiniPOC, a 71 kg foiling catamaran with 7 lifting parts, from its two
  Gomboc `.foil` files and the numbers of the simulator that flies it today. Largest distance to
  the source: 0.405 mm on the front struts (limit 0.846 mm). This row measures the reader and the
  section count; a test checks the placement against the old simulator itself
  (`tests/vessels/test_minipoc.py`, values recorded by `scripts/record_minipoc_placement.py`).
- `vessels/kitefoil/`: a kitefoil with 3 lifting parts (front wing, stabiliser, mast) and a
  fuselage, cut from one STEP file; its mass data comes from an earlier project. Largest
  distance to the source: 0.688 mm on the front wing (limit 0.885 mm); the stabiliser is the
  nearest to its limit, 0.543 mm against 0.571 mm. Not measured by the gate: the rounded tips
  outside the end stations (3.37 mm on the wing, 2.06 mm on the stabiliser) and the board plate
  on the mast (63.6 mm), the `uncovered_max_m` of the import report.

```bash
pixi run python -m vessels.minipoc.define    # write vessels/minipoc/project/
pixi run python -m vessels.kitefoil.define   # needs the CAD kernel; about 70 s
pixi run hs check vessels/minipoc/project    # each gate, with source_position
pixi run hs cad solids vessels/kitefoil/assets/V05_final_view_003_clean2.STEP \
    --unit mm --axes "-x,+y,-z" --origin "0,88,0"
```

## Known limits

- The fuselage of the kitefoil is a body of revolution with the area of the CAD section at each
  station. The CAD solid is not round aft, so a point of the CAD surface is up to 11 mm from
  the loft. No gate judges a pod; the import report gives the distance.
- The gates `ring_aspect` and `step_ratio` judge the mean of the part. Their messages give the
  smallest and the largest local value, and `hs describe` shows the local step ratio. Over the
  speed range of each saved craft, the local step ratio goes from 0.51 to 2.50 on the kitefoil
  wing (mean 0.65 to 1.08) and from 0.54 to 2.93 on its stabiliser; on the MiniPOC elevators
  from 0.66 to 2.80 (mean 0.89 to 1.58).
- The kitefoil wing between its end stations has 0.7 % less projected area than the CAD and
  99.0 % of the CAD span (the end stations are 0.005 of the span inside each tip). Its lattice
  has 1.4 % less area than the CAD and 97.3 % of the span: the outermost ring edges are a free
  tip width inside the end stations (`walree1999` §2.5).
- The speed range of each saved craft is the range of its use, inside the limits of the
  `step_ratio` gate at its time step (5 ms): 4.5 to 8.0 m/s for the MiniPOC (the speed sweep of
  the old simulator), 3.0 to 5.0 m/s for the kitefoil (about the tank speeds 3.5 and 4.0 m/s).
- A bend whose two sides are swept the same way along the span is not exact for a part made
  from nominal airfoils (written by hand, or made by a script from nominal sections as the
  MiniPOC, which has no bend): each side is not the prism of its own section. For a 10 degree
  kink of a wing swept 30 degrees, the error is 4.3e-3 of the chord. A part cut by the CAD
  binding has no such error at its stations: the binding stores each cut with the inverse of
  the rule. The docstring of `hydrosandbox.mesh.stations` gives the rule and more numbers.

## Conventions

- Body axes: x forward, y starboard, z down. World axes: north, east, down.
- SI units. A field name carries its unit: `mass_kg`, `chord_m`, `limits_rad`.
- Angles in radians.
- A joint angle is positive by the right-hand rule about its declared axis.
- Part coordinates are in body axes at zero joint angles. The frame of a part moves it:
  `vessel.frames.motion(frame, angles)` gives the pose that moves a point of the part.
- Sections go along the span, from the first section to the last. The section plane holds the
  body x axis and is normal to the lateral direction `m` of the section: the direction to the
  next leading edge with its x part removed, the bisector of the two sides at a bend. The upper
  side is the chord direction x `m`: list a foil from port to starboard to have its upper side
  up. Where a part bends, the two sides meet in a mitre. Between two sections the surface is
  ruled, so two different airfoils blend along the segment.
- Twist and flap angle: right-hand about `m`, in the section plane. A positive value moves the
  trailing edge toward the lower side.
- `hs.CONVENTIONS` holds these rules as text, with the ring winding of `hs.LatticeMesh`.

The ParaView files use display axes, z up. `index.json` names this frame.

## Documents

- Design: `docs/superpowers/specs/2026-11-19-simulator-design.md`.
- Interface summary, one line for each public name: `docs/interface.md`. Make it again with
  `pixi run python scripts/interface_summary.py`.
