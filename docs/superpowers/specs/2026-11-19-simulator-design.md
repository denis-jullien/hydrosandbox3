# hydrosandbox3: simulator design

Status: second draft, for approval. Date: 2026-11-19.

The first draft was checked against the corpus and the earlier repos (reports L, M and N in
`~/claude-scratch/2026-11-19/hydrosandbox3-recon/`). The check found errors that changed the
design. This draft has two tiers in place of "thick panels on all parts from the start", and it
carries the corrections. Section 4 says what changed and why.

This document covers the simulator package. Two shorter designs follow it: CFD validation, and
the user interface. Section 5 gives the limits between the three.

A paper key such as `walree1999` is a cite key in the marine-alexandria corpus. A citation
marked (snippet) was seen only as a search extract; read it in full before its equation is
coded. Other evidence: reports A to N in the folder above, and
`~/claude-scratch/2026-11-19/stack-spike/SPIKE-REPORT.md`.

## 1. Intent

Build a real-time simulator for hydrofoil craft that replaces `fcs-sim` in `fcs-sandbox2`. It
must be cleaner and easier to use, and its physics must go beyond the lifting line: a free
vortex-particle wake, unsteady loads by construction, added mass from the same solution, a free
surface that acts on the foils and on the wake, and, in a second tier, thick panels for
surface pressure, pods and junctions.

What the lifting line of `fcs-sandbox2` lacks today (report D): it flies quasi-steady; its wake
is a frozen flat sheet; lift slope is +10 to +30 % too high on parts of low aspect ratio; added
mass comes from 2-D strips with factors; it has no surface pressure. Its lift on a plain foil
is good (within 1 to 3 % of RANS on unswept foils, `kramer2018`).

## 2. Goals, non-goals, anti-goals

Goals:

1. One package that defines a vessel, builds a simulator, and advances it in real time or near
   it on one RTX 5060 Ti, for a craft of the size of the MiniPOC.
2. A complete simulator at each stage.
3. **Real-time tier:** thin lifting surfaces (unsteady vortex lattice) with section tables, a
   vortex-particle wake, a free surface, full rigid-body dynamics.
4. **Thick tier, second:** constant source/doublet panels on all parts, for surface pressure
   (ventilation, cavitation), pods and junctions. It shares all other parts with the real-time
   tier. It is not real time on a small craft on this GPU.
5. Trim, linearisation and captive runs as core functions.
6. Each physics equation has a source in the corpus. A gap is written down, not filled.
7. Accuracy and flow-step time are always measured on the same mesh.
8. Flexible foils and struts (beam model with two-way coupling), the behaviour of the craft
   after a loss of control, and contact with solid objects, as later stages (section 11). The
   first version keeps the places where they attach.

Non-goals (not in this package): controllers, reduced-order models, identification tools,
firmware export; the ROS node, the user interface, the CFD runner (separate packages on the
public interface); batched runs (later); differentiation through time; a 3-D structural
analysis with shell or solid elements, a composite layup or fracture (the simulator exports
the loads for an external tool).

Anti-goals: a solver without a simulator around it; equality with a different code as a
target; bitwise pins, digests and ledgers; a second way to build a simulator; global state; a
system that mixes thin and thick elements (no source validates that junction).

## 3. Constraints

- **Machine:** one RTX 5060 Ti (16 GB, shared with the desktop). A faster GPU is not available.
- **Real time:** the wall time of one flow step is not longer than its time step, or near it.
- **Stack:** Python with NVIDIA Warp (1.19.0 tested), fp32 on the GPU, the flow step as one
  captured CUDA graph. The spike measured 1.04 to 1.3 times the raw CUDA time on particle
  kernels. A C++/CUDA core is the fallback.
- **Environment:** pixi only, one lock file. The core has PyPI-only dependencies. Heavy parts are
  separate pixi environments (`studio`, `ros`, `cfd`).
- **Conventions:** body axes forward-starboard-down, world north-east-down, SI units, radians.
  `F_body[0] < 0` for a boat that moves forward at zero incidence.
- **Physics rule:** no equation without a corpus source (`CLAUDE.md`).
- **Tests:** a fast tier of about one minute; tolerances, never bit equality.

## 4. Approaches considered, and what the check changed

**What the check corrected (reports L, M, N).**

- The first draft said that `hydrosandbox` reached −1.81 % lift against RANS with thick
  constant panels. That result used the nodal-linear element with hybrid rows, a pod block and
  a static wake ribbon (`hydrosandbox/docs/2026-08-10-faithful-wake-campaign.md:1280-1296`).
- The constant thick panel is poor per panel. `hydrosandbox2` measured: 4.4 % lift error at 12
  panels per side (the linear element 0.5 to 0.9 %); flap effectiveness converges at an order
  near 0.75; derivatives within about 5 % cost 5 to 10 times its 984-panel mesh.
- The MiniPOC has chords of 0.106 m (front foil), 0.085 m (strut), 0.070 m (rudder) and 0.050 m
  (elevator), at 6 m/s. At 24 panels per side it needs about 3,650 to 6,240 thick panels. The
  spike gives 4.8 ms for 4,056 panels and 10,000 particles with no free surface. Thick panels
  on this craft are estimated at 10 to 20 ms per 5 ms step: a quarter to a half of real time.
- At a Reynolds number near 5·10⁵ the viscous loss of lift slope is 25 to 50 %
  (`walree1999` §2.6). It is larger than the panel error, and it must come from section data.
- Drag from the pressure integral on constant panels failed in three earlier codes (a thrust
  on the kitefoil up to 7,872 panels, `hydrosandbox2/validation/2026-08-13-p4-convergence.md`).

**Physics model**

| Approach | Decision |
|---|---|
| A. Two tiers in one package: a thin real-time tier first, a thick tier second, each with one element type | **Chosen** (Denis, 2026-11-19: real time or near it is needed; no faster GPU) |
| B. Thick panels only; real time only for craft with long chords; MiniPOC loop stays on `fcs-sandbox2` | Rejected: `fcs-sandbox2` is not replaced |
| C. Thick panels on a coarse mesh (about 13 per side) | Rejected: 4 to 9 % inviscid error and a pressure field too coarse for ventilation or cavitation |
| D. A faithful port of DUST | Rejected: tried in `hydrosandbox2`, 50 ms per step |

**The thin element**

| Approach | Decision |
|---|---|
| Lifting line (one horseshoe per strip) with a prescribed chordwise spread of bound vorticity: the actuator surface model of `alvarez2024a` §II.D | Not taken as the solver: flap deflection is "an equivalent twist of the elements" there, and the chordwise loading is prescribed, not solved |
| Vortex lattice with several rings per chord (`walree1999` ch. 4–5), with the bound vorticity shown to the wake as regularised particles (the immersed-vorticity idea of `alvarez2024a` §II.B) | **Chosen** (Denis, 2026-11-19). The lattice solves flap effectiveness, low aspect ratio and moments. The combination is not validated in any source; section 9.9 gives its test. |

**Interface**

| Approach | Decision |
|---|---|
| Parts as typed fields with handles (pycontrol model), a frame tree, a CAD binding file (`hydrosandbox` design of 2026-07-02) | **Chosen** |
| Case and result records shared by the simulator and CFD; a project document with identities; a surface made for agents | **Chosen**, kept small: sections 6.1 to 6.3 |
| Experiments with a pluggable solver (`exp.run(on=...)`) | Rejected for now: one real solver at the start, CFD behaves as a task |
| One vessel description for the simulator and the controller | Not now; section 6.4 keeps the door open |
| Study objects, a registry of sourced physics terms, a scoreboard; an fp64 build of the kernels | Rejected as too complex or not worth the cost |

## 5. System map

```
hydrosandbox (core, this document)
  definition   vessel parts, frame tree, airfoils, CAD binding
  mesh         lattice mesh (real-time tier), panel mesh (thick tier), surface loft, gates, report
  solver       lattice or panels, particle wake, free surface, loads     (Warp kernels)
  dynamics     rigid body, added mass, actuators, propulsor, sea
  sim          build, state, advance, trim, captive, linearize
  case         the case records and the Result record
  project      the project folder, documents, identities, cache
  export       ParaView files, MCAP stream, document / compare
  validation   reference cases and their loaders
  cli          `hs` command with JSON output

separate packages, public interface only
  hydrosandbox-ros     ROS 2 node, same messages and topics as fcs_simulator_node
  hydrosandbox-studio  Python server + web application (reuses fcs-webgui components)
  hydrosandbox-cfd     OpenFOAM case generator, scorer, local and cloud runner
```

A test enforces the direction of the imports. The tier is one field of the configuration:
`hs.Config(model=hs.Lattice(...))` or `hs.Config(model=hs.Panels(...))`.

## 6. Public interface

```python
import hydrosandbox as hs

elevon_port = hs.Servo("elevon_port", time_constant_s=0.05, limits_rad=(-0.26, 0.26))
elevon_stbd = hs.Servo("elevon_stbd", time_constant_s=0.05, limits_rad=(-0.26, 0.26))
motor       = hs.Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 120.0))
main        = hs.Foil("main", sections=..., flaps=[hs.Flap(elevon_port.angle, hinge_x_over_c=0.62),
                                                    hs.Flap(elevon_stbd.angle, hinge_x_over_c=0.62)])
prop        = hs.Propeller("prop", shaft_speed=motor.speed, diameter_m=0.1)

class Boat(NamedTuple):
    body: hs.RigidBody; main: hs.Foil; elevator: hs.Foil; mast: hs.Strut
    elevon_port: hs.Servo; elevon_stbd: hs.Servo; motor: hs.Shaft; prop: hs.Propeller
    radar: hs.HeightRadar

vessel = hs.Vessel(Boat(...))
p = vessel.parts

plan = hs.MeshPlan(vessel)                       # prints its choices; each one can be changed by name
mesh = hs.mesh(vessel, plan)                     # CPU only; gates pass or it raises
sim  = hs.build(vessel, mesh, hs.Config(dt_s=0.005, model=hs.Lattice()))

problem = sim.trim_problem(motion=hs.STRAIGHT, ties={p.elevon_stbd.command: p.elevon_port.command})
trim = problem.solve(pins={hs.flight.surge: 8.0, hs.flight.height: 0.3},
                     guess={p.elevon_port.command: 0.0, p.motor.command: 60.0})

state = sim.state(trim)
cmd   = sim.command(trim).with_(p.elevon_port.command, 0.03)
sea   = hs.Sea.of(hs.WindSea(significant_height_m=0.5, peak_period_s=4.0, from_deg=0.0), seed=1)
out   = sim.advance(state, cmd, sea=sea)         # writes `state`; out.sea: the record of the sea step
out.loads.of(p.elevator).wrench_body; out.mass_rigid; out.mass_added; out.health
out.structure.of(p.main).root_moment_nm          # only for a part that has a beam (section 11.1)

loads = sim.captive(hs.Captive({hs.flight.surge: 8.0, hs.flight.height: 0.3, hs.flight.pitch: 0.02}))
jac   = sim.linearize(trim)
sim.sensor(state, p.radar); sim.truth(state, p.radar)
hs.export.paraview(sim, state, "run/")
```

Rules:

1. **One build path.** Vessel users and validation cases use `hs.build`.
2. **Keys come from parts.** A command, a load, a state value is addressed by a handle
   (`p.elevon_port.command`). No string and no array position is a key.
3. **Handle identity.** A handle is the pair (part name, quantity name). A vessel refuses two
   parts with the same name. Two handles are equal when the pair is equal. A simulator accepts a
   handle only if its vessel has that part and that quantity.
4. **Wiring by handle.** A flap takes `servo.angle`. The build checks the unit.
5. **One motion namespace.** `hs.flight.*` has the names, units and signs of `fpc.flight` in
   pycontrol where pycontrol has the quantity (it has `height`, `down`, `surge`, `speed`,
   `heave` as the downward velocity). One test holds this contract. Quantities that pycontrol
   lacks are added in `hs.flight` under the same naming rule. `height` is positive up, of the body
   origin above calm water; it is the only height word.
6. **Trim in two calls,** as in pycontrol: a problem (motion, ties), then a solve (pins, guess).
   The motion is always given.
7. **One explicit state.** Pose, velocities, actuator and sensor states, wake particles and the
   solver carry are in `state`. `advance` writes it. `state.copy()` makes a snapshot.
8. **Fixed return type.** `advance` always returns the same `Outputs`. Element fields come from
   `sim.fields(state)`.
9. **Commands are complete and checked once.** `sim.command(...)` packs a device array.
10. **Errors teach, at build.** One error lists each unknown key, the nearest name, and the file
    and line of the declaration.
11. **Units in names.** A field name carries its unit. `_deg` exists only on authoring
    parameters. An angle parameter above about 1.6 raises with the text "looks like degrees".
12. **Nothing global.** Sea and device are arguments. There is no precision option.
13. **The simulator does not crash in a run, and it does not stop at the edge of its valid
    range.** Each model reports in `out.health` when it is outside the range of its source
    (incidence past stall, a foil out of the water, a Froude number outside a ventilation map).
    The run goes on, because a loss of control is a case to simulate. Only a numerical failure
    (a not-a-number) sets a fault and holds the last valid state.
14. **Self-description.** `hs.describe(vessel, plan)` needs no GPU. `sim.id`, `sim.document()` and
    `hs.compare()` say what changed between two builds, with units.
15. **A type gate.** The README example and the examples folder pass strict pyright; tests hold
    lines that pyright must refuse.

Not taken from pycontrol: its CasADi contributor protocol, flat public state and input arrays.

### 6.1 Cases and results

A case is a small frozen record that says what is held and what moves. It converts to a
document. The simulator and the CFD package take the same case and return the same result type.

```python
case = hs.Captive({hs.flight.surge: 8.0, hs.flight.height: 0.3, hs.flight.pitch: 0.02})
a = sim.captive(case)                                   # in the same call
task = hs.cfd.submit(vessel, case, on=hs.cfd.cloud())   # hydrosandbox-cfd: a task with status and cost
b = task.result()                                       # the same Result type
hs.compare(a, b)
```

- Two records, no solver protocol. A mapping of flight quantities is accepted in place of
  `hs.Captive` for short scripts.
- One `Result` type: values per part by handle (settled or as time series), flow-step time or
  core-hours, and `made_by`.
- Stage 2 adds a `Prescribed` case (a motion or a command in time) for the unsteady checks.
- Later: a `Flight` scenario record; a common `run` only if a third solver appears.

### 6.2 Project document

- A project is a folder of plain text documents: vessel, mesh plan, configuration, cases.
- Each definition object converts to a document and back. The document is the canonical form;
  the user interface edits the same document.
- `hs project types` writes a typed class from a vessel document, so that `p.elevon_port` is
  checked by pyright also for a vessel that was made in the user interface.
- Each object has an identity: a hash of what was declared, with numbers rounded to 9
  significant digits. Meshes, operators and CFD results are cached under the identities of
  their inputs. Each result carries `made_by`.

### 6.3 A surface for agents

A command `hs` with JSON output (`describe`, `check`, `mesh`, `run`, `compare`); errors that
carry data and text; `py.typed`; README code that runs as a test; an interface summary file
made from the code at each release.

### 6.4 The path to one vessel description for simulator and controller

Not in scope now. The core keeps four things so that a later bridge needs no change: the vessel
document; the motion namespace contract; steady queries (`captive`, `trim`, `linearize`) with
added mass as a separate output; field queries (`sim.velocity_at(state, points)` and a summary
of each part). The core imports no pycontrol type.

## 7. Vessel definition

- **Parts:** `RigidBody`, `Foil`, `Strut`, `Pod`, `Flap`, `Servo`, `Shaft`, `Propeller`,
  `PointMass`, sensors. Each is a frozen record, checked at construction.
- **Frame tree:** the placement and motion model. A joint is a degree of freedom with an
  actuator; a part attaches to a frame. The MiniPOC needs it from the start: its aft legs rake
  and yaw as complete parts. The tree of `hydrosandbox2` (`dynamics/tree.py`) is keyed by
  strings and was not used in a flight; it is re-keyed by handles and tested here. Linkages
  (a wand that drives a flap) are later.
- **Geometry sources:** authored sections, or a CAD session (`hs.CadPack`) that writes a binding
  file. A CAD import produces the same parts and reports its deviation.
- **Airfoil:** NACA, database, `.dat`, raw points, through one clean-up pipeline. The same
  object feeds the mesh and the section tables.
- **Conventions:** a frozen `hs.CONVENTIONS` object, asserted by tests.
- **Optional data on a part, for the later stages of section 11:** a beam (`beam=hs.Beam(...)`),
  a collision shape, a contact curve, a strength limit. A part without them is rigid and has no
  contact.

## 8. Meshing

One surface loft per part, from the vessel definition. Two meshes come from it.

- **Lattice mesh (real-time tier):** vortex rings on the mean surface of each foil, strut and
  rudder. Chordwise spacing is uniform; `walree1999` §5.2 ties the time step to the chordwise
  panel, Δt = c/(N·U), and rejects cosine spacing for that reason. Spanwise spacing is refined
  at tips, at flap ends and at the waterline. The span is given its panels before the chord
  (lesson of `hydrosandbox2`).
- **Panel mesh (thick tier):** closed parts, raw overlap at junctions with a burial mask. Closed
  trailing edges. The chordwise law is chosen in the thick-tier study (section 9.11): full
  cosine spacing with an implicit Kutta row failed at 48 per side in DUST and in its port.
- **Gates at build:** for panels, closed volume with positive signed volume, outward normals,
  panel to surface distance, no zero-thickness part. For the lattice, ring aspect ratio, normal
  direction, and U·Δt against the trailing ring length over the speed range. A failed gate raises.
- **Outputs:** a report table, a VTK file, a picture. The rule is to look at each mesh.
- **Existing software, by step.** The lattice and the lofts are our own code. A STEP file is
  read with OpenCascade (through the Python package OCP), by plane cuts of the solid. The
  union of overlapping lofts to one watertight surface for CFD uses a triangle-mesh boolean
  library (`manifold3d`, after a trial). The CFD volume mesh is snappyHexMesh or cfMesh. The output of an external
  tool passes the same gates and gets the same pictures. The core depends on none of them.
- **OpenVSP is the model, not a dependency.** It is mature and it derives several outputs
  (surface, camber plate, stick) from one parametric geometry, declares control surfaces as
  regions of a surface, and unites overlapping parts on triangles. The design takes these
  ideas. It does not take its user interface, its Python interface or its file format
  (Denis, 2026-11-20). `hydrosandbox` measured that quad-meshing a raw CAD file fails (61 times
  the expected panel count, inverted elements) and that one boolean union of all parts did not
  end in 30 minutes; only the pair-by-pair sequence worked.

## 9. Hydrodynamics

"Gap" means that the corpus has no source; section 16 lists the gaps.

### 9.1 Real-time tier: the lattice

- **Element.** Vortex rings on the mean surface, with collocation points where the normal
  velocity is zero. Source: `walree1999` ch. 4 (the only complete time-domain hydrofoil-craft
  simulator in the corpus uses it); `katz1991` §13.12.
- **Boundary condition.** At each collocation point the normal velocity from the lattice
  cancels that of the body motion, the wake, the other parts and the sea (`alvarez2024a` eq. 12
  gives this form with the wake velocity taken before the bound vorticity is added).
- **Kutta condition and first wake ring.** The newest wake ring is in the system; its far edge
  is 0.2 to 0.3 of U·Δt behind the trailing edge (`katz1991` §13.12, the wake shedding of vortex
  rings). Its direction is the trailing-edge bisector (`katz1991` §13.3). The Kinnas and Hsin linear wake panel is the
  alternative, kept for the thick tier (section 9.11).
- **Time step.** Chosen so that U·Δt is near the chordwise ring length (`walree1999` §5.2). For
  the MiniPOC at 6 m/s and 5 ms this gives 4 rings on the front foil, 3 on a strut, 2 on an
  elevator. A test measures the error over the speed range of 4 to 10 m/s.
- **Flaps.** A rotation of the normals of the rings behind the hinge (`walree1999`, "Impulsive
  flap deflections", snippet). Only the right-hand side changes. The valid angle range has no
  source. **Gap**; CFD is the check.
- **Parts that move as a whole** (the aft legs of the MiniPOC in rake and yaw): their rings
  move, and the blocks between that part and the others are assembled again each step. The
  block of a rigid part on itself is constant in its own frame.
- **Solve.** About 500 to 1,200 unknowns for the MiniPOC. The stored inverse of each part's own
  block is the preconditioner of a short iteration with a warm start. No factorisation in the
  step. The spike measured this kind of refinement only on a sphere; a test with the wake and
  the moving legs is in stage 2.

### 9.2 Loads on the lattice

- **Force of each bound segment:** F = ρ u_local × Γ ℓ, with the local velocity from the motion,
  the wake and the other parts (`alvarez2024a` eq. 14–15). This form includes the induced drag,
  so the step has a drag that does not come from a pressure integral.
- **Unsteady part:** ρ (dΓ/dt) A n per ring (`alvarez2024a` §II.D.3; the lattice form is
  `walree1999` eq. 4.63–4.70).
- **Section tables:** section 9.6.

### 9.3 The wake

- **Particles.** The reformulated vortex particle method: `alvarez2024` eq. 52–53, with the core
  size as a state of each particle. Transposed stretching and the Pedrizzetti relaxation, as in
  `alvarez2024a` §II.A. The source needed its subfilter-scale model as well for lasting
  stability; the real-time tier runs without it (the low-fidelity setting of FLOWUnsteady), so
  wake stability over a long flight is a test, not a given.
- **Conversion.** The wake leaves the trailing edge as rings and becomes particles after a set
  number of rows. The conversion must keep the circulation (Kelvin's condition). The row count
  comes from a length, not from a fixed number: `hydrosandbox` measured that the operator wake
  must be about 0.8 chord long, with at least 3 rows on thick panels. The lattice law is
  measured in stage 2 (Wagner at three row counts must agree).
- **Core size and overlap.** `alvarez2022` uses an overlap of 2.125. The FLOWUnsteady
  convergence page (`references/FLOWUnsteady-master/docs/src/theory/convergence.md`) recommends
  that value and reports that the result diverges as the overlap goes to 1. Near a downstream foil the core rule comes
  from the wake spacing (`walree1999` §5.2, `godo2023` eq. 8).
- **Time integration.** Euler in the real-time tier; the low-storage third-order scheme of
  `alvarez2022` §4.9 as the reference setting.
- **Extent.** A resolved wake of 1.5 to 2 spans behind the last surface is enough for the wing
  loads (`alvarez2024a` §IV.A: lift converged after about two span-distances). Behind it the
  particles are removed; the circulation at the cut end needs a rule. **Gap.**
- **Summation.** Direct, on the GPU (crossover with a fast multipole method at 65,536 particles,
  `hu2013`), with the sums split over several threads (spike).
- **Wake edges at junctions** (foil to pod, strut to foil): `willis2006` §4.1 and `ortega2010`
  §6.2 are the sources to read before stage 2.

### 9.4 How the wake sees the surfaces

The bound vorticity of each ring is given to the wake as regularised particles
(`alvarez2024a` §II.B, eq. for the bound and free velocity fields), so that a wake particle
that passes close to a surface meets a smooth field and not a thin filament. In
`alvarez2024a` this is done on one horseshoe per strip with a prescribed chordwise shape; here
it is done on the solved rings. This combination has no validation in a source. Its test is in
section 9.9.

`alvarez2024a` §II.D.1 adds a relaxation of the circulation (factor 0.3) for stability when a
wake hits the wing. A relaxation is a lag, and it would change the unsteady response. The
design does not use it at the start; if the tests need it, its effect on the Wagner case is
measured.

### 9.5 Free surface

Corrected by 19.39 (stage 5, `docs/superpowers/specs/2026-12-08-free-surface-design.md`). The
order of the first text ("image, then wave tables, then the cut") changed: the cut comes with
the image, because on an uncut strut the image of its dry rings falls on its wet rings. Built in
stage 5 on both engines:

- **Negative image.** The image of all vorticity about the calm plane (the bound rings, the
  junction patch triangles and the wake rings; the wake has no particles, 19.31) in every
  velocity sum: the matrix, the right side, the loads and the free-wake convection
  (`young2003` eq. 19-21). The image limit is a depth Froude number near 10 for 2-D lift
  (`faltinsen2005` §6.8.1), near 5 for one 3-D foil, and it fails for a stabiliser behind a foil
  at a chord Froude number of 9 (`preprint2024` §5.2). Setting `free_surface="image"`.
- **The cut at the waterline.** A strut that the plane crosses gets the wetted-span layout: the
  same strip count, its node lines laid between the root line and the plane. A foil that the
  plane crosses gets the zero form of `young2003` (a ring with a corner above the plane is dry)
  and the health line of ventilation (stage 8). A dry ring has no circulation. The buoyancy,
  the section drag and the lift factors see the wet part only. Strut spray and wave drag at the
  waterline (`walree1999` 2.111, 2.112; `hoerner1965` chapter VII).
- **Steady wave part.** The Kelvin-Havelock horseshoe kernel of `morch1992` from one universal
  table for every craft, speed and attitude (no per-craft table, no attitude axis: the gap of
  the first text is closed). Exact in the steady solve, one step of lag in the march. Setting
  `free_surface="wave"`, the default of `hs.Solve` (decision D1). The corpus has no number for
  the error of a steady wave part in unsteady motion; `walree1999` table 5.3 compares the
  unsteady wave term with no wave term (12 % lift and 24 % drag amplitude at a chord Froude
  number of 3.2). It stays a stated limit.
- **No cut in stages 2 and 3.** The first text said that stages 2 and 3 run with struts cut at
  the calm plane of the trim. That was not true of the code: each strut lattice ran over its full
  span in unbounded water. Their results stay as they were with `free_surface="none"`.
- **Waves (stage 6).** The sea design (`2026-12-11-sea-design.md`) holds the rules. The orbital
  velocity of a linear sea is added at the collocation points, the segment middles, the strip
  points and the wake nodes (`walree1999` §4.3 and §5.2; sea design 5.2), and at the points of
  the appendages and the propeller (sea design 5.2). At each step the host fits one plane to the
  sea height at the lifting parts; this plane takes the place of the calm plane for the free
  surface and for the decay depth (sea design 5.3, decision D1). Sources (sea design 5.3):
  `walree1999` §4.5 keeps the free surface at the calm plane in its base method, and gives the
  local wave surface only as an engineering approach (high following seas, a slope below 1 %,
  the forces only); `martin1967` eq. 19 and 52 read the depth below the instantaneous surface,
  which is the Wheeler stretching of `dnv2010` 3.3.3.1 in deep water (one line of algebra by
  the designer). Limits (sea design 5.3):
  the plane has the mean slope over the craft, not the local slope at each foil; its slopes are
  far above 1 %; no source gives the free-surface condition on a plane that moves with the sea at
  a high encounter frequency; no measured case has a sea amplitude near the submergence. The
  setting `sea_surface="calm"` keeps the base method of `walree1999`. The incident-wave pressure
  term is neglected for a foil (`faltinsen2005` §6.12) and for a pod (decision D3 of the sea
  design: the simulator has no added mass of a pod; sea design 5.6). The buoyancy of the volume
  below the plane is its long-wave part.

### 9.6 Viscous effects

- **Why:** skin friction is 62 % of the drag at zero incidence in a turbulent RANS at a Reynolds
  number of 10⁶ (`ocanablanco2017` §8). The lift slope loss is 17 % at 10⁷ and 25 to 50 % at
  5·10⁵ (`walree1999` §2.6).
- **Lift:** each strip takes its effective incidence from the lattice, reads the section table,
  and the difference goes back into the solve through the right-hand side, iterated
  (`savinoa_unknown` eq. 1.32–1.35; `kontogiannis2021` eq. 9). This corrects lift slope,
  zero-lift angle and flap effectiveness, because the tables have a flap axis. A one-pass rule
  does not: in attached flow it returns the inviscid lift. *Amended by 19.37 (2026-12-08):* the
  last two sentences are about a one-pass rule that reads the table at the incidence of the
  lattice. The one-pass rule of `walree1999` §2.6 eq. 2.85 to 2.88 is a different rule: its
  factors (eq. 2.88) come from the linear fit of each table, not from a read at the lattice
  incidence. So it corrects the lift slope, the zero-lift angle and the flap efficiency in
  attached flow. The lift now has two parts (lift corrections design, approach C). Part A is
  that rule, the default with tables (`lift="factors"`), with no extra solve. Part B
  (`lift="coupled"`) is the iterated coupling of this item (`kontogiannis2021` eq. 9), 2 passes
  for each step, behind a switch.
- **Drag:** profile drag from the table, read by the local lift coefficient
  (`alvarez2024a` §II.D.3).
- **Tables:** incidence, Reynolds number, flap angle. NeuralFoil first; tables from 2-D RANS are
  better (`godo2023` §3.1). The transition setting is stated with each result.
- **Other drag terms:** spray, junction and strut wave drag (`walree1999` eq. 2.111–2.115); pod
  drag 0.075 on frontal area (`walree1999` eq. 2.117).
- **Not used:** a 3-D boundary-layer coupling. Dynamic stall was not in scope here; since
  2027-01-02 each strip has a stall delay (`2027-01-01-stall-delay-design.md`, section 8).
- **Limits:** no validity past stall. The 12 to 40 % drag deficit of `patterson2022` is for the
  total drag of one T-foil at a Reynolds number of 5.5·10⁵.

### 9.7 Pods

In the real-time tier a pod is not a lifting element: drag as above, added mass and side force
from slender-body results (`brennen1982`; `ocanablanco2017` fig. 18 for the size of the side
force). The thick tier has panels on pods.

### 9.8 What is unsteady and what is quasi-steady

| Effect | How | Kind |
|---|---|---|
| Lift lag after a change of incidence, flap angle or speed; gusts; the delay from the front foil to the elevator | Shed circulation in the wake | Unsteady, by construction |
| Added-mass force | ρ (dΓ/dt) A n, with the scheme of section 10 | Unsteady |
| Viscous lift and drag | Tables at the instantaneous effective incidence | Quasi-steady |
| Wave part of the free surface | Steady tables | Quasi-steady, a stated limit |
| Ventilation, cavitation | A strut ventilation state in stage 8 (section 11.2); cavities on the thick tier | Later |

The loads of a flow step are held during the rigid-body integration inside it.

### 9.9 The test of the foil-in-a-wake model

Two lifting surfaces in line, the second in the wake of the first, with and without the
regularised bound vorticity, against: the tandem data of `walree1999` §3.3 (compared at equal
front-foil lift, as the source does), the propeller-wing cases of `alvarez2024a` as a check of
method, and our own CFD case of the same tandem. The elevator load must be smooth in time
while particles pass.

### 9.10 Expected cost of the real-time tier (estimate, not measured)

From the spike rates: 1,000 unknowns, 5,000 to 10,000 particles and their images give about 2
to 4 ms per flow step. A second short spike at the start of stage 2 measures it with the
lattice, the image and the moving legs.

### 9.11 Thick tier (second; summary, with the corrections of the check)

Its purpose is surface pressure, pods and junctions, and a cross-check of the real-time tier.
It starts with an element study on a flapped wing, then on the craft, with a stated pass value.

- Constant source and doublet, interior Dirichlet condition (`morino1974a`, `katz1991` §13,
  `maskew1987` §2.3); operators in body axes with a stored inverse (supported by earlier data).
- First wake panel: one of two sourced forms, not a mix: a constant panel shortened to 0.2–0.3
  of U·Δt (`katz1991` §13.13), or a linear panel of full length (`navalhydro1990`, Kinnas and
  Hsin §2.2, §2.5.1). The second is the plan.
- A pressure Kutta condition is needed in unsteady flow and with cross flow at the trailing
  edge; the base-problem method keeps the operator constant (`navalhydro1990`).
- Pressure near a wake: the wake-potential term and its correction, `willis2006` eq. 2.65–2.68.
  Unsteady Bernoulli as `katz1991` eq. 13.23.
- Drag from circulation, not from the pressure integral.
- The operator of a real foil has a condition number of 3.5·10⁴ to 6.5·10⁵ (`hydrosandbox2`);
  fp32 needs a residual in fp64 with the fp32 inverse from the start.
- Free surface: the image as in `young2003`; no waterline lid is needed with it; a waterline
  integral is needed if a Kelvin kernel enters the equation of a thick strut (`walree1999`
  eq. 4.40).
- Cavities: `kinnas1993` covers steady partial vapour cavities; ventilated cavities are
  `kinnas2003` and `young2003`, and they need a panelled wake under the cavity.

## 10. Dynamics

- State: position, unit quaternion, body velocities, joint states, actuator and sensor states.
  The rigid-body state is fp64.
- Equations of motion in Fossen's form.
- **Added mass.** `hydrosandbox2` built a joined solve, (M_rigid + M_A) q̈ = τ, with an M_A from
  unit-acceleration solves and a flow march that carried no acceleration. It measured that the
  inertia the marched pressure gives is 16 to 109 % above that M_A. The growth of 1.78 per step
  of the explicit loop was for a 3.18 kg foil assembly; the 71.1 kg MiniPOC has a heave ratio
  below 1. The design keeps the added-mass estimate on the two sides of the equation, the
  practice of `akcabay2014` eq. 18. That source is for a 2-DOF flexible foil and uses a fuller
  estimate; the two terms cancel only as the time step goes to zero. No source gives the
  stability condition for a craft. **Gap**; the test is a free release with the wake active.
- Actuators own their dynamics. Propeller from a thrust curve. Gravity. Buoyancy of the wetted
  parts.
- **Places kept open from the first version:** a force from outside the flow solver (a hull, a
  contact, a tow line) is a normal input to the rigid body, addressed by a handle; the loads per
  spanwise strip are a standard output; the rigid-body integration can take sub-steps inside
  one flow step.

## 11. Structure, loss of control, contact

These three are later stages (section 14). None is in the flow solver. "Gap" has the same
meaning as in section 9.

### 11.1 Flexible foils and struts: the beam

- **Why.** Thin foils bend and twist under load, and this changes the forces and the balance
  of the craft. `knudsen2024` (NACRA 17, RANS with a finite-element solid) finds that the
  deflection reduces the side force and increases the vertical lift, that it increases the heave
  motion in waves, and that the coupling must be two-way. Its own model over-predicts lift and
  deflection by 17 % and drag by 27 % against the tunnel test.
- **Model.** An Euler beam along each foil and strut that has a `hs.Beam`: bending in two
  planes, torsion, and a bend-twist coupling term. `knudsen2024` §1.2 notes that models go from
  beam elements to shell and solid elements, and that some studies found the bend-twist coupling
  important. About 10 to 20 elements per part, clamped where the part attaches to its frame.
  The section properties along the span are inputs. The beam equations themselves have no
  source in the corpus. **Gap**: add a structural reference before the code.
- **Static first.** Each flow step the beam is solved for its static shape under the strip
  loads. The first bending modes of a small stiff foil are at tens to hundreds of hertz, which a
  5 ms flow step cannot follow.
- **Coupling settings.**
  - *Staggered:* the loads of a step go to the beam, and the next step uses the deflection. One
    step of lag.
  - *Iterated:* flow and beam are solved to agreement inside the step; each added iteration is
    one flow solve with no wake update. `knudsen2024` §1.2 states that unsteady deformation in
    waves needs a strong coupling, with information exchanged several times in a time step.
  - In a steady solve (trim, captive), an under-relaxation of the deflection delays convergence
    and loses no accuracy (`knudsen2024` §2.3 uses a factor of 0.1).
- **Dynamic beam (option, for vibration and impact).** The fluid added mass must be in the
  structural equation, or the coupling is not stable: `knudsen2024` §2.3 needs an added mass of
  about the mass of the foil, and finds that larger values do not change the results;
  `akcabay2014` eq. 18 keeps an estimate of the fluid mass, damping and stiffness on the two
  sides of the equation for a 2-DOF flexible foil.
- **How the flow sees the deflection.** Fast form: twist as a rotation of the ring normals, and
  the bending velocity in the boundary condition; only the right-hand side changes. Full form:
  the rings move to the deflected shape and the blocks of that part are assembled again. The
  fast form is checked against the full form. The twist changes the incidence, and it can bring
  stall and ventilation forward (`young2017` §6, snippet).
- **Outputs per part:** deflection and twist along the span, bending moment and torque along
  the span, the reactions at the root, a stress estimate from section data, and the margin
  against a strength limit that the user gives.
- **Limits.** No chordwise bending, no layup, no fracture. Above the divergence speed the static
  solution grows without limit; that limit is physical and the run shows it.
- **Checks:** analytic beam cases; the strut data of `young2020`, `young2023a` and `young2023b`
  (snippet); the NACRA 17 foil of `knudsen2024`.

### 11.2 Loss of control

The purpose is the motion of the craft and the behaviour of a controller after a failure. Peak
loads are rough.

- **Failures as events:** a servo that sticks, a loss of thrust, a sensor that fails. They are
  in a `Flight` scenario record, which comes with this stage.
- **Large incidence.** Section tables past stall, to large angles. The method to extend a table
  has no source in the corpus. **Gap.**
- **A foil that leaves the water and comes back.** Rings above the surface carry no load; the
  cut is the same as for a strut (section 9.5). The loads at re-entry have no source. **Gap.**
- **Ventilation of struts as a state** (wetted, ventilated, with a delay and a return), from the
  published strut data: inception and rewetting in `damleystrnad2019` eq. 16–17, the change of
  force in eq. 7, 9 and 11, the regime map of Harwood for a depth Froude number of about 1 to 4
  (report G). All of it is for vertical struts at model scale; the state reports when it is
  outside that range.
- **The hull.** Buoyancy, and the slamming force when the hull meets the water, from 2-D strips
  with a momentum method (`garme2005`; known errors at water exit, `tavakoli2020`; both from
  report G, to read in full). Structural loads of interest are named in `faltinsen2005` §6.1
  (snippet): slamming, and the bending of the forward foil and strut in the recovery from a
  broach.

### 11.3 Contact with a solid object

- **What it is.** A contact force between a collision shape of a part and an obstacle: a plane
  (seabed, ramp) or a body with a mass (a log, a buoy), fixed or free. The force is one more
  input to the rigid body, and to the beam if the part has one.
- **Contact curve.** Force against indentation, per part. Default: the closed formula for two
  elastic curved bodies. Better: a table from a local finite-element model of the section, or
  from an indentation test. A beam cannot give this curve, because it treats each section as
  rigid.
- **During the contact** the structure and the rigid body take small sub-steps with the flow
  held and the added-mass matrix kept, because a contact lasts tens of milliseconds.
- **Outputs:** the force history and its impulse, the motion of the craft after the hit, the
  bending moment at the root against the strength limit, the energy taken by the structure.
- **What the result is worth.** The impulse and the motion after the hit depend on masses and
  speed, which are known. The peak force depends on the contact curve only where the structure
  is not much softer than the contact (a hit near the root, a short stiff part, and the first
  instant of any hit). Past the strength limit the result is "it fails here"; the beam has no
  model of fracture.
- **Sources.** The corpus has no source for the loads of a strike on a foil or a strut, and none
  for impact mechanics. **Gap**: add sources (the ship-collision literature on rigid-body motion
  with added mass, and an impact-mechanics text) before the code. There is no validation data;
  a drop test or a pendulum test on a strut would give it.

## 12. Flow step, precision, steady mode

- A **flow step** is one flow solve with one wake update. A **tick** is the period of the
  consumer (10 ms at 100 Hz) and holds one or more flow steps. One captured graph per flow step.
  Each `Outputs` carries the wall time of its flow step.
- **Precision.** The flow kernels are fp32. fp64 stays for the stored inverses at build, the
  rigid-body state, and an fp64 NumPy reference of each kernel. Earlier fp32 failures to guard
  against: the sum of free stream and induced velocity, positions in world axes, and trim steps
  of 60 to 85 N in `fcs-sandbox2`. The design computes in body axes and adds the free stream
  last. The build reports the fp32 against fp64 difference of a test solve.
- **Kernel rules from the spike:** sums split over several threads, coalesced matrix access, no
  kernel factories, no closure constants, no tile functions.
- **Steady mode.** `captive` holds pose, speed and commands and marches until the loads settle;
  a start runs until the starting vortex has passed the last surface. `trim` is a Newton
  iteration with central finite differences and stated steps, on a prescribed straight wake
  first, then on the settled wake. `linearize(trim)` returns the Jacobian of the effective
  wrench over the motion quantities and the commands, the added-mass matrix apart, and A and B
  matrices named by handle. A settled-wake trim by finite differences was never tested before;
  its cost and its noise are measured in stage 2.

## 13. Tests and validation

- **Fast tier:** kernels against the fp64 reference, conventions, gates, typing, README code.
- **Steady:** elliptic and rectangular wings; the swept wing of Weber and Brebner as in
  `alvarez2024a` §III.A.
- **Unsteady:** Wagner and Theodorsen against analytic references (`bisplinghoff1955`,
  `walree1999` eq. 4.1–4.3, Kinnas and Hsin eq. 36), with a time-step study and three wake row
  counts; a sinusoidal gust; a flap step; a free release with the wake active.
- **Papers:** `walree1999` table 5.2 and the tandem ratios, `godo2023`, `kramer2018`, the
  Martínez-Barberá tank data on the kitefoil. Wadlin and Mørch loaders are to be written;
  Wilson 1983 has no corpus entry.
- **CFD:** our own OpenFOAM cases on our own geometry (separate design). The 66 StarCCM cases of
  the POC are a sanity check with a wide tolerance.
- **Bands:** each stage plan gives the pass band of each check with its source, before the code
  of the stage is written. Denis approves the bands with the plan.
- **A closed-loop flight is a demonstration, not an acceptance check.**
- **Records:** values may move when declared, scores ratchet, bands are hard. No digests.

## 14. Stages

| Stage | Content | Exit check |
|---|---|---|
| 0 | Stack spike | Done: Warp chosen |
| 1 | Interface, vessel definition with the frame tree, project document, surface loft and lattice mesh, gates, ParaView export, the `hs` command. No solver. | The reference boat, the kitefoil from its STEP file and the MiniPOC mesh, pass the gates and show in ParaView. Typing tests pass. |
| 2 | Real-time tier in unbounded water: lattice, particle wake, loads, added mass, actuators, moving legs, steady mode, case and result records | Steady and unsteady tiers of section 13 pass their bands. The test of section 9.9 without CFD. Flow-step time of the MiniPOC recorded. A free flight with a simple controller runs with no fault (demonstration). |
| 3 | Section tables with lift feedback; drag terms; pods | `kramer2018` lift; kitefoil lift and drag against the deep end of the tank data. |
| 4 | Beams on foils and struts: static, staggered and iterated coupling, the fast and the full form of the deflection (section 11.1) | Analytic beam cases; the fast form against the full form; the strut data of `young2020`. |
| 5 | Free surface: the image with the cut at the waterline, then the steady wave part from one universal table (19.39) | `walree1999` table 5.2 checks the wave part against the image only (it is computed, not measured). The measured checks are M1 to M4 of the free-surface design (`wadlin1955`, the `morch1992` tandem, `day2019`, `martinezbarbera2025`); record `docs/validation/free_surface.md`. The CFD cases of the tandem wait for the CFD work (set aside 2026-12-07). |
| 6 | Waves: a linear sea on the host and in the two engines, a march and a free flight in a sea (sea design `2026-12-11-sea-design.md`) | Decision D2 of the sea design: check P1, and check P2 (`walree1999` Fig. 5.33, measured by Wilson 1983) with the lift amplitude within 10 % of the measured points at the chord Froude number 3.66 for the run with the defaults (`sea_surface="plane"`, `free_surface="wave"`); the other runs, the lower Froude number, the drag and the phase are reported. Met in plan B (sea design section 14, record `docs/validation/sea.md`). |
| 7 | ROS adapter; MiniPOC flown by the same controller on the old plant and the new one | A stated list of expected differences (the old plant is quasi-steady, has a Green-function free surface and a wet hull). |
| 8 | Loss of control (section 11.2): hull with slamming, foils that leave the water, strut ventilation state, tables at large incidence, the `Flight` scenario with failure events | Each model against its source data; a set of failure cases runs to the end with the range flags set. |
| 9 | Contact with solid objects (section 11.3): contact curves, dynamic beam, sub-steps | After sources are added to the corpus; a strike test if one exists. |
| 10 | Thick tier (section 9.11), from its element study | Pass value of the study; pressure against CFD. |
| 11 | Ventilation and cavitation on the thick tier | Each step against its source data. |

In parallel from stage 2: the CFD validation design and build, and the studio design. The
viscous stage is before the tandem comparison, because the front-foil lift sets the downwash
on the elevator.

## 15. What to carry from earlier work

| Item | State | Note |
|---|---|---|
| STEP files, section `.dat` files, digitised anchors and their scripts, tank data loaders | Data | Usable as is |
| Per-component RANS anchors with tolerance rules | In a memory file, not in a repo | Copy into this repo's validation data |
| MiniPOC geometry (`fcs-vessels/minipoc/`: `.foil` files, `physical.py`) | Data | Convert to the new vessel definition |
| `fs_green.py`, `fs_tabulator.py` | Code | Start of the wave tables |
| CAD package of `hydrosandbox` (`cad/`), airfoil pipeline | Code | Usable with work |
| `hydrosandbox2/dynamics/` (`tree.py`, `eom.py`, `added_mass.py`), `mesh_plan.py` | Code tied to DUST data structures | Take the algebra and the tests, write the code again |
| Viscous files of `hydrosandbox` (`coupled_closure.py`, `polar.py`) | Code for one global onset flow, tables with no flap axis | Take the method, write again per strip with a flap axis |
| The spike kernels | Code | Start of the particle kernels |
| FLOWUnsteady and FLOWVPM (`references/`, MIT), DUST | Reference codes | Offline cross-checks at a stated tolerance |

`hydrosandbox2` has 1,044 commits that exist only on a local branch (`linear-element`). Back
that repo up before any of this is taken.

Not carried: the junction meshers, the nodal-linear element, the static wake ribbon, the march
and plant modules of `hydrosandbox2`, DUST's hinge model, all ledgers and pins.

## 16. Risks and gaps

| Item | Kind | Plan |
|---|---|---|
| The lattice with regularised bound vorticity and a particle wake is not validated in a source | Risk | Section 9.9, with CFD |
| Real-time cost of the lattice tier is an estimate | Risk | Second spike at the start of stage 2 |
| Wake stability without the subfilter-scale model; circulation at the cut end of the wake | Risk, gap | Long-flight test in stage 2 |
| Flap by rotation of normals: valid angle range | Gap | CFD flap cases |
| Parts that move as a whole: convergence of the iteration | Risk | Stage 2 test on the MiniPOC legs |
| Stability of the rigid-body and flow coupling | Gap | Free release with the wake active |
| Settled-wake trim by finite differences: cost and noise | Risk | Stage 2 |
| Steady wave part in unsteady motion | Gap | Stage 5 built it with one step of lag (19.39); its error has no source; CFD. The attitude axis of the wave tables is closed by the universal table of stage 5 |
| Strut cut at the moving waterline | Risk | Built in stage 5 (19.39): the wetted-span layout of the struts and the zero form of the foils; sources `young2003`, `walree1999` §4.5 |
| Viscous tables: quality at low Reynolds number, no validity past stall | Risk | Stage 3; 2-D RANS tables if needed |
| Thick tier: element convergence, drag, conditioning, Kutta form | Risk | Its element study in stage 7 |
| Ventilation from strut to foil (about 50 % lift loss, `faltinsen2005` fig. 6.60) and its scale effect; broach and re-entry | Gap | Stage 8 |
| The cause of the aft-elevator error of `fcs-sandbox2` on the POC (+21 to +34 %) is not known | Open | `walree1999` §3.3 gives 8 % and 12.5 % as the total error of a flat-wake model with a Kelvin term and says roll-up is not important; `morch1992` §4 disagrees for low aspect ratio. The tandem CFD cases are the test. |
| Beam: no corpus source for the beam equations; section properties of a composite foil are uncertain (`knudsen2024` names internal structure and stiffness as its main uncertainty) | Gap, risk | Add a structural reference; tune to a static load test of the real foil where one exists |
| Loss of control: tables at large incidence, loads at re-entry of a foil | Gap | Stage 8; named when reached |
| Contact: no source for strike loads or impact mechanics; contact curve; no validation data | Gap | Stage 9; sources first |
| Results are not bit-reproducible | Limit | Tolerances; fixed-order sums in the steady functions |

## 17. Left to the builder

Module and file names; the exact record types of `Outputs`; the VTK and MCAP field lists; the
gate limits; the particle count and the wake extent from the stage 2 study; the iteration used
for the solve; the test file layout.

## 18. Amendments after stage 1a (2026-11-20)

Stage 1a is built and merged. These rules came out of its plan and its final review. Denis
confirmed the first four on 2026-11-20. They bind the later stages.

- **Part coordinates.** Every located part gives its coordinates in body axes at zero joint
  angles: the sections of a foil and a strut, a pod, a point mass, a propeller, a height radar.
  The frame tree moves a part; it does not place it. A fixed frame gives no motion.
  `FrameTree.motion(frame, angles)` is the pose that moves a point from its place at zero
  angles to its place at the given angles. (Section 7 says "placement and motion model"; read
  it as the motion model.)
- **Document rule.** A field that has a default is optional when a document is read, and a
  field at its default is not in the identity. A document is written in full. A change of a
  default value needs a new format number.
- **Gates on the part mean.** The ring aspect gate and the step ratio gate judge the mean of
  the part, the same measure that sizes the lattice, and show the smallest and the largest
  local value. The stage 2 convergence study sets the final rule.
- **Sections and bends (first task of plan 1b).** The airfoil of a section is its shape in a
  plane that holds the body x axis. The plane follows the local span direction. Where a part
  bends, the two sides meet in a mitre. Between two sections the surface is the straight-line
  loft of the two section curves. Twist is the angle of the chord in the section plane. This is
  geometry; the position gate is its test.
- **Names.** The array record of the vortex lattice is `LatticeMesh`; `hs.Lattice` stays free
  for the flow model of section 6. A mesh plan is made by `MeshPlan.for_vessel(vessel, dt_s=...,
  reference_speed_ms=..., speed_range_ms=...)`, not by `hs.MeshPlan(vessel)`.
- **Flap sign.** A positive flap angle is right-hand about the span direction of the part: the
  trailing edge moves toward the lower side.
- **Position gate.** No earlier project had this gate as code (the recon note that said so was
  wrong). Plan 1b defines it: the distance between the loft of a part and its source surface,
  in the two directions, with a limit that is a first setting.
- **CAD kernel.** Since 2026-11-21 the kernel is OpenCascade 8.0.1 through the Python package
  `OCP`, from the pip wheel `cadquery-ocp-novtk` (its metadata says Apache-2.0; OpenCascade is
  LGPL-2.1 with its exception). The wheel carries other libraries under their own licences
  (FreeImage, LibRaw, OpenEXR, libgomp and others); they were not checked one by one. The
  reason is the licence: gmsh (`python-gmsh` 4.15.2 from conda-forge,
  GPL-2.0-or-later) was the kernel of stage 1b. The wheel has no VTK and no Qt (the conda
  package `ocp` pulls both, 2.8 GB). Only the module `hydrosandbox.cad.kernel` imports it,
  inside its functions. Each CAD session has its own model, so two sessions can be open at one
  time.
- **Names of the CAD session.** Section 7 names `hs.CadPack`. In the code it is
  `hydrosandbox.cad.open_step`, which gives a `CadSession`; the binding file is
  `cad_binding.json` of a project, and the report of an import is `import_report.json`.

## 19. Amendments at the start of stage 2 (2026-11-21)

Approved by Denis on 2026-11-21. Sources: the second spike
(`~/claude-scratch/2026-11-21/stage2-spike/SPIKE2-REPORT.md`) and a reading of the corpus with the
place of each statement (`~/claude-scratch/2026-11-21/stage2-recon/bands.md`). Where this section
and sections 9, 13 or 14 differ, this section holds.

### 19.1 Second spike (replaces the estimates of 9.1 and 9.10)

- The saved MiniPOC has 182 rings, the kitefoil 239 (9.1 said 500 to 1,200 unknowns). Condition number 25
  to 63; fp32 direct solve against fp64: 1e-7.
- The whole matrix is assembled each flow step (0.03 ms). The stored inverse of each rigid group with 2
  iterations gives a residual of 2e-7 with the aft legs in motion. No partial re-assembly rule.
- The wake is the cost: MiniPOC with image, one particle row each step: 2.7 ms at 8 m/s, 4.3 ms at 6 m/s,
  about 8 ms at 4.5 m/s. One row each second step: 1.4 ms at 6 m/s, 2.2 ms at 4.5 m/s.
- The streamwise particle spacing is a quantity of its own, not U dt. The stage 2 study finds the largest
  spacing that keeps the unsteady results.

### 19.2 Chordwise ring count (new finding)

`walree1999` §5.2, rectangular wing of aspect ratio 6:
- uncambered, unsteady (k = 0.20): error below 1 % needs N = 8 chordwise and M = 16 spanwise; with N = 4,
  M = 16 the error is below 1 % for the induced drag and below 2.5 % for the lift;
- cambered sections (parabolic, f/c = 0.025): N of 16 or more in the text, "N=32 and M=16" in the
  conclusion;
- camber as an equivalent incidence: right for the amplitude of the lift only (Table 5.1: 0.7 to 0.8 %),
  wrong by 8 to 48 % for the other force quantities.
The saved craft have N = 4 (front foil, cambered), 3 (strut), 2 (elevator, rudder) at dt = 5 ms. No source
gives an error for N = 2 or 3. The rule dt = c/(N U) ties N to the time step: N = 8 on a 0.1 m chord at
6 m/s needs dt = 2 ms.

Proposed decision: keep the working resolution. Stage 2a measures the error of N = 2, 3, 4 against N = 8
and 16 (steady, k = 0.20, and a cambered section) and records it. The hard bands apply at the resolution of
the source (N = 8, M = 16). Camber and flap effectiveness at the working resolution are corrected by the
section tables of stage 3; the size of what stays wrong is then known from the stage 2a record.

### 19.3 Wake scheme and time step (corrects 9.1)

Section 9.1 says that the newest wake ring is in the system and that its far edge is 0.2 to 0.3 of U dt
behind the trailing edge. `katz1991` §13.12 says something else (read at the source on 2026-11-21): the
aft edge of each trailing-edge ring is placed at 0.2 to 0.3 of the path that the trailing edge covered in
the last step; the newest wake ring is made between these aft points and their place at the last step; its
circulation is that of the trailing-edge ring at the last step (Eq. 13.142); all wake rings are on the
right-hand side (Eq. 13.145). Stage 2a builds this scheme as written. At a ratio U dt / (ring chord) of 1
and a fraction of 0.25, the aft edge is where the quarter-chord rule of the stage 1 lattice puts it.

`walree1999` eq. 5.2 (dt = c / (N U), no offset) is another scheme. No source uses both. The fraction is
set once, from the Wagner case, inside 0.2 to 0.3 (the source names this figure as the way to set it). The
sensitivity to the ratio from 0.5 to 2 (the limits of the `step_ratio` gate) is measured and recorded.

Set on 2026-11-21 (stage 2a): the fraction is 0.2, the lower end of the range. See 19.10.

### 19.4 Corrections of citations

- `walree1999` eq. 4.1 to 4.3 is Theodorsen, not Wagner. Wagner: `bisplinghoff1955` eq. 5-367 to 5-372.
- Kinnas and Hsin eq. 36 (`navalhydro1990`) is the Sears gust circulation, not a Wagner reference.
- The Sears function is in the corpus: the gust check has an analytic reference.
- `alvarez2024a` has one horseshoe a strip, not a ring lattice, and gives no error for the Weber and
  Brebner wing. Its values exist in a figure only; the drag is pressure drag.

### 19.5 The test of section 9.9 in stage 2

All tandem data in the corpus are near the free surface (`walree1999` §3.3 steady, §5.3 oscillating). The
source does not compare "at equal front-foil lift"; it sets the viscous lift-slope factor to 1. So stage 2
(unbounded water) has no data for this test. Stage 2 keeps the two checks that need no data (the elevator
load is smooth while particles pass; with and without the regularised bound vorticity). The comparison
with the tandem data moves to stage 5 and to CFD.

### 19.6 Stage 2 in three plans

- 2a: reference solver in NumPy fp64 (rings, ring wake, loads, flaps by rotation of normals), the records
  `Captive`, `Prescribed`, `Result`, `hs.build` with `captive` and a prescribed march; steady and unsteady
  checks; the resolution record. No GPU.
- 2b: Warp kernels against the reference; particle wake, conversion, regularised bound vorticity; the
  particle-spacing study; the two checks of 19.5; flow-step time of the MiniPOC.
- 2c: rigid body, added mass on the two sides, actuators, moving legs, `advance`, `trim`, `linearize`,
  free release, free flight with a simple controller.

### 19.7 Bands of stage 2a (approved by Denis on 2026-11-21)

Hard bands, at the resolution of the source ("proposed" in the last column: the corpus gives no tolerance, the value is ours):

| Check | Reference | Band | Source of the tolerance |
|---|---|---|---|
| Rectangular wing AR 6, steady, N 8 x M 16 against N 16 x M 32 | own finer result | lift 1 %, induced drag 2 % | `walree1999` §3.2, §5.2 |
| Same wing at a mean incidence of 4 degrees, heave and pitch at k = 0.20, N 8 x M 16 against N 16 x M 32 | own finer result | first-harmonic amplitudes of the lift and of the force along x: 1 % | `walree1999` §5.2, Fig. 5.4a (the source does not state its mean incidence) |
| Same, N 4 x M 16 against N 16 x M 32 | own finer result | lift amplitude 2.5 %, amplitude of the force along x 1 % | `walree1999` §5.2 |
| Theodorsen, 2-D (AR 100, no trailing segments, as `walree1999` Fig. 5.9), heave and pitch, k = 0.05, 0.10, 0.25, N 8 | `bisplinghoff1955` eq. 5-309, 5-311 | amplitude 2 %, phase 2 degrees | none in the corpus; proposed |
| Wagner, 2-D, N 8, for U t / c of 0.5 and more | `bisplinghoff1955` eq. 5-369 (our own quadrature) | 3 % | `walree1999` Fig. 5.10 read from the figure (1.9 % at U t / c = 2); proposed |
| Sears gust, 2-D, k = 0.05, 0.10, 0.25, N 8 | Sears function (`bisplinghoff1955` eq. 5-376) | amplitude 2 %, phase 2 degrees | none; proposed |
| Elliptic wing AR 20, steady | `katz1991` eq. 8.36, 8.37 | lift slope 3 %, induced drag 3 % | none; proposed (lifting-line theory is itself a large-aspect-ratio limit) |
| Untapered wings AR 4, sweep 0 and 45 degrees, steady | `katz1991` Fig. 12.17: 3.63 and 3.00 per radian | lift slope 2 % | none; proposed |

Records with no band (values declared, may move):
- N = 2, 3, 4 against N = 16: steady, k = 0.20, cambered section (f/c = 0.025).
- First wake ring fraction 0.2, 0.25, 0.3; ratio U dt / ring chord from 0.5 to 2.
- Flap by rotation of normals: steady effectiveness against `walree1999` eq. 3.4 and the unsteady step.
- Weber and Brebner lift at 2.1 to 10.5 degrees (figure values).
- Finite aspect ratio transients against `katz1991` Fig. 13.34 (figure values).

### 19.8 The reference comes first, with three guards

Stage 2a builds the fp64 NumPy reference before any Warp kernel, because the open questions are physics
(wake scheme, loads, flap, the error of 2 to 4 chordwise rings) and the answer on the ring count decides
the design of the kernels. Three guards keep the reference from giving its shape to the real-time engine:

1. Same shape as the spike: flat arrays and the phases that the second spike measured (geometry, assembly,
   right-hand side, solve, loads, wake advance). Each NumPy function is the twin of one future kernel.
2. Test oracle only: no option of the configuration selects an engine or a precision. In stage 2a the
   reference is the engine of `hs.build` and each result says so in `made_by`; stage 2b puts the Warp
   engine under the same interface and keeps the reference for the tests.
3. Small scope: rings, a ring wake, loads, flaps. No dynamics, no particles.

One cost stays: the unsteady bands pass with a ring wake in 2a and must pass again with the particle wake
in 2b.

In unbounded water the loads depend on the body velocities and the joint angles only. A case of stage 2
gives these; height and attitude are refused with a text that says why, and they come back with the free
surface (stage 5).

### 19.9 Ptera Software as a reference code (adds to section 15)

Ptera Software (`references/pterasoftware`, MIT, PyPI `pterasoftware`) is an unsteady ring vortex lattice
after Katz and Plotkin with a ring wake, images, a rigid body through MuJoCo and a torsional spring at
each wing cross section. It is not real time (Numba on the CPU), has no viscous term, no particle wake and
no frame tree with actuators. It is not an engine of this project. Its uses:

- Stage 2a: an independent cross-check of the unsteady lattice on the same wing, ring counts and time
  step (a record, in a development-only pixi environment). The bands of 19.7 on 3-D unsteady cases compare
  with our own finer mesh, which cannot show a fault of the formulation.
- Stage 2c: its note `docs/STRONG_COUPLING.md` (a fixed-point iteration between the flow and the rigid
  body with Aitken relaxation; the plain iteration diverges when the added-mass ratio is above one) is a
  precedent for the coupling gap of section 10. Read it in full before the plan of stage 2c. It is a
  reference code, not a corpus source: a rule taken from it is marked as such.

### 19.10 Results of stage 2a (2026-11-21)

Measured with the reference solver (8 chordwise rings unless a row says otherwise). The record with all
values is `docs/validation/stage2a.md`.

**First-ring fraction.** Set to 0.2 from the Wagner case, as 19.3 allows: the difference from the Wagner
function at half a chord of travel is 4.76 % (7.09 % at 0.25, 9.07 % at 0.3). The trend of the three
values suggests a smaller difference below 0.2; that is outside the range of the source and is not used.
The phase lead of the lattice is set by the place of this first ring, which scales with the time step; it
is not a fixed timing offset.

**Bands as measured.**

| Band of 19.7 | Result | Limit | |
|---|---|---|---|
| Rectangular wing AR 6, steady, 8 x 16 against 16 x 32: lift | +1.83 % | 1 % | fails |
| Same: induced drag | +0.63 % | 2 % | passes |
| Elliptic wing AR 20: lift slope, induced drag | -1.27 %, -1.73 % | 3 % | passes |
| Wings AR 4, sweep 0 and 45 degrees: lift slope | +1.59 %, +1.81 % | 2 % | passes |
| Theodorsen heave, pitch and gust, 2-D, k = 0.05, 0.10 | at most +0.06 %, +0.14 degrees | 2 %, 2 degrees | passes |
| Same at k = 0.25 | at most +1.05 %, +0.53 degrees | 2 %, 2 degrees | passes |
| Wagner, 2-D, from half a chord of travel | +4.76 % at 0.5, +3.11 % at 0.75, +2.18 % at 1, +0.72 % at 2 | 3 % | fails before one chord |
| Oscillating wing AR 6 (two rows of 19.7) | not run | | held |

**The first three rows of 19.7 misread their source.** In `walree1999` §3.2 the 1 % (lift) and 2 %
(induced drag) compare chordwise counts at a fixed spanwise count (1 ring against 32, both with 16
strips). The band "8 x 16 against 16 x 32" changes the two counts. Measured: the chordwise count changes
the steady lift by less than 0.06 % (4 to 16 rings at 16 strips); the 1.83 % comes from the spanwise
count. The conclusion of §3.2 does give a spanwise statement (16 strips for 1 % lift and 2 % induced
drag), with the tip inset below.

**Findings on the stage 1 lattice (no change made in stage 2a).**

1. Spanwise layout. With strips of equal width up to the tip, the lift converges at first order in the
   strip count: 3.8 % high at 16 strips and 2.0 % at 32, against the value extrapolated to no strip
   width. `walree1999` §2.5 places the outermost trailing vortex a quarter of a strip width inside the
   tip (after Hough 1976) and says that uniform spacing without it converges slowly. A scratch run with
   an inset near that value gave -0.30 % for 8 x 16 against 16 x 32. The cosine spacing at a tip that
   the mesher has today gave +1.68 %.
2. Camber. The normal of a ring is the normal of its flat panel, so it has the slope of the camber line
   at the middle of the panel. In a 2-D discrete vortex method this gives the thin-airfoil lift of a
   parabolic camber line times (1 - 1/N): -50 %, -33 %, -25 % at 2, 3, 4 rings; the 3-D record follows
   the same law. With the slope of the camber line at the collocation point the 2-D result is exact for
   each count (the normal at the collocation point is the form of `katz1991` §11.1.1).
3. Flap. The flap by rotation of normals gives 10.2 %, 5.4 %, 2.8 %, 1.4 % too little effectiveness at
   4, 8, 16, 32 rings (hinge on a ring edge). This is the error of the discrete vortex method at the
   jump of slope; an ideal 2-D method with exact normals gives the same values. The rule of the normals
   does not change it. The section tables of stage 3 (9.6) must carry the flap effectiveness.
4. Flat wing, chordwise count, k = 0.20 (AR 6, 16 strips): the lift amplitude is 5.1 %, 3.2 %, 2.3 %
   high at 2, 3, 4 rings and the phase leads by 3.4, 2.3, 1.7 degrees, against the value extrapolated
   in 1/N. The steady lift changes by less than 0.2 %. The extrapolation assumes first-order convergence in
   1/N; the record shows steps that fall by 2.2 to 2.3 for each doubling.
5. Time step against ring chord, 0.5 to 2 (the limits of the `step_ratio` gate), 2-D pitch at k = 0.10:
   amplitude +0.50 % to -0.50 %, phase +0.85 to -0.63 degrees.

**Two limits of the reference that the final review found.**

1. Wake length of a march. The first default (2 spans of the largest part) misread 9.3, which asks for
   1.5 to 2 spans behind the last surface. The default is now the distance along body x from the foremost
   to the aftmost trailing edge plus 2 times the largest span (2.42 m on the reference boat). Settled
   march against the steady solve on the reference boat: elevator load +9.2 % with the first default,
   +3.1 % with the new one, +1.1 % with 8 m; total pitch moment -6.9 %, -2.3 %, -0.7 %.
2. A part in the wake of another part. The rings of the reference have no core, so a wake ring that
   passes close to a collocation point gives a load spike: on the reference boat in heave, one-step
   differences of the elevator load up to 150 N on an amplitude of 173 N, with no health line. The
   regularised wake of 9.4 (stage 2b) is the remedy. The reference cannot be the oracle of the check
   "the elevator load is smooth" of 19.5. A health line for this needs a threshold that no source gives.

**Shape of the reference (for the plan of stage 2b).** The heavy phases (matrix, right-hand side, solve,
loads, the sum of induced velocities) are functions on flat arrays. The wake phase and the state of a step
are inside the loop of the march, and `loads` takes a function for the onset: there is no single step
function yet. The first task of stage 2b gives each phase its function and the step its state record.

**Cross-check with Ptera Software 5.1.0** (same wing, counts and step; our solver at a fraction of 0.25,
the value of that code). The steady solvers agree to 0.01 %. After an impulsive start our lift is 2.39 %
and our induced drag 4.13 % below that code as published; most of it is its vortex core (bound core of
0.03 mean chord, growing in the wake), which this design does not have. Without the core the differences
are +0.64 % and +1.21 %; the cause of the rest was not measured.

**Corrections of the plan found in the run.** A flat wing whose incidence comes from the body's own
vertical velocity has a forward body force (the lift is normal to the onset flow): `F_body[0] < 0` holds
at zero incidence, as the project rule says, not for such a case. A bound side segment of a
trailing-edge ring must be a piece of its own ring side: the plan ended it at the trailing-edge node,
which is off the ring side when the onset is not in the panel plane.

**Carried to later plans.** The trailing-edge path of a part whose joint turns (stage 2c): the aft
corners follow the body motion only. The identity of a result document holds a wall time.

**Decisions open on 2026-11-21 (Denis).** The spanwise tip inset and the normal at the collocation
point as changes of the stage 1 lattice; the wording of the first three bands; the start of the Wagner
band; then the two held bands.

### 19.11 Decisions of 2026-11-22 (Denis: "1 to 4 as recommended")

The four open decisions of 19.10 are taken. This section is the specification of the plan
`docs/superpowers/plans/2026-11-22-stage2a-lattice-and-bands.md`. The values marked "probe" are
from a scratch run before the plan (`~/claude-scratch/2026-11-22/lattice-plan/probe.py`); the plan
measures them again with the project code.

**1a. Free tip width (changes section 8 and the stage 1 lattice).** `walree1999` §2.5: with
uniform spacing the lift and the drag converge slowly; "the optimum free tip width is a quarter of
the vortex element width when the vortex elements have a constant width" (after Hough 1976), and
the source adopts this layout. The rule of the mesher:

- Each end of a lifting part (its first and its last section) is a free tip when its plan has
  `tip_inset` above 0. `MeshPlan.for_vessel` gives 0.25 to each foil and 0 to each strut
  (`plan.with_(strut, tip_inset=0.25)` gives a strut the free tip width). The 0 for a strut is
  a ruling of the run of 2026-11-22, not a decision of Denis, and it waits for his
  confirmation: it is a choice so that the gate `junction_clearance` sees a strut foot. No
  source gives a rule for the end of a part at a junction. Its cost is in 19.12.
- In each span segment (between two break points) the strips have one width. A segment of length
  `L` with `n` strips and `t` free tips (0, 1 or 2) has the strip width `w = L / (n + t *
  tip_inset)`. The outermost ring edge is `tip_inset * w` inside the tip.
- `PartPlan.tip_inset` is the free tip width over the strip width: default 0.25 (the source),
  0 for no inset, less than 1. It is a field and not a constant, because the source changes the
  free tip width to put the trailing vortex lines of two foils in line (`walree1999` §2.5, "by
  variations in the free tip width"); only 0.25 has a source as a value.
- `PartPlan.tip_cosine` and the cosine spacing are deleted. Measured (19.10 and probe): cosine
  spacing with the collocation point at the strip centre gives a lift 3.5 % high at 16 strips and
  1.8 % high at 32, no better than equal strips. No source uses cosine spacing with an inset.
- The loft of a part keeps its full span: its stations are the lattice stations plus the two tips.

Probe, rectangular wing of aspect ratio 6 at 4 degrees, 8 chordwise rings, lift coefficient against
the value extrapolated to no strip width (0.29403): equal strips +7.2 %, +3.9 %, +2.0 %, +1.0 % at
8, 16, 32, 64 strips; with the inset -1.0 %, -0.28 %, -0.09 %, -0.05 %. Induced drag at 16 strips:
+1.5 % and -0.54 %. Lift slope of the wing of aspect ratio 4 against 3.63: +1.59 % (32 equal
strips), -0.78 % and -0.64 % (16 and 32 strips with the inset).

Limits, with no source:
- The source rule is for strips of one width on the whole span. Our strips have one width in each
  segment only. On an imported part with close sections at the tip (kitefoil wing: tip strip 9 mm)
  the inset is small and its effect was not measured. The open question of stage 1b (strips free
  of section stations) stays open.
- An end at a junction (the foot of a strut on a foil). The lattice of a part carries no
  circulation into another part, so its circulation falls to zero there, with or without an
  inset; no source gives a rule. A strut gets no inset (above). Found in the run: with an
  inset at a strut foot the lattice ends a quarter strip from the foil (17 to 26 mm on the
  MiniPOC), and the gate `junction_clearance` no longer sees a foot that is below the surface
  of the foil or that has no break point under it. The junction model is later work (9.3,
  "Wake edges at junctions"); the waterline end comes with stage 5.

**1b. Normal of a ring (changes the stage 1 lattice).** `katz1991` §11.1.1, Eq. (11.3): the
normal at a collocation point comes from the surface shape at that point. `walree1999` eq. 2.53:
the flow condition uses the slope of the camber line at the three-quarter point of the element.
The stage 1 lattice took the normal of the flat panel, which has the slope of the middle of the
panel. The rule: the normal of a ring is the normal of the flat quadrilateral on the aft half of
its panel (corners on the mean surface at the middle and at the aft edge of the panel, on the two
strip edges; the diagonals give the normal, as before). The centre of this quadrilateral is the
collocation point, so the rule is a centred difference of the mean surface about the collocation
point, and it gives the exact slope of a parabolic camber line. The ring nodes, the collocation
points and the areas do not change. One normal array stays: it is also the direction of the term
`rho dGamma/dt A n` of 9.2. The two normals differ by `2 (f/c) / N` radians at most for a
parabolic camber line (0.0125 rad at f/c = 0.025 and 4 rings).

Probe, wing of aspect ratio 6, f/c = 0.025, zero incidence, 16 strips, lift against 32 rings: flat
panel normals -47.4 %, -30.3 %, -21.9 %, -9.3 % at 2, 3, 4, 8 rings; the new rule -1.18 %,
-0.48 %, -0.30 %, -0.03 %. The statement of 19.2 that cambered sections need 16 to 32 rings is for
flat-panel normals (the source needs the same counts: its vortex elements are on the base plane).

**2. The first three bands of 19.7, in the words of the source.** They replace rows 1 to 3 of the
table of 19.7. All use the layout of the source (strips of one width, free tip width 0.25) and
compare with our own results, not with an analytic value.

| Check | Reference | Band | Source of the tolerance |
|---|---|---|---|
| Rectangular wing AR 6, steady, chordwise count: N 2 x M 16 against N 16 x M 16 | own finer result | lift 1 %, induced drag 2 % | `walree1999` §3.2 (its N = 1 against N = 32 at M = 16; our lattice has 2 rings or more) |
| Same, spanwise count: N 8 x M 16 against the value extrapolated to 1/M -> 0 (linear in 1/M from M = 32 and 64) | own extrapolation | lift 1 %, induced drag 2 % | `walree1999` §3.2 ("the extrapolated result for 1/M -> 0 as the true value"), §5.2 |
| Same wing, mean incidence 4 degrees, heave and pitch at k = 0.20, N 8 x M 16 against N 16 x M 16 | own finer result | first-harmonic amplitudes of the lift and of the force along body x: 1 % | `walree1999` §5.2, Fig. 5.4a ("for an error less than 1 %, N = 8 is required, for M = 16") |
| Same, N 4 x M 16 against N 16 x M 16 | own finer result | lift amplitude 2.5 %, amplitude of the force along body x 1 % | `walree1999` §5.2, conclusion |

The band on the force along x is against our finer mesh. It is not a statement on the difference
from an analytic thrust (final review of 2a: in 2-D the mean thrust at 8 rings is 0.5 % from 16
rings and 1.4 % from Garrick).

**3. The Wagner band starts at one chord of travel** (`U t / c` from 1 to 20, 3 %). The values
before one chord stay in the record (+4.76 % at 0.5, +3.11 % at 0.75 with `te_fraction` 0.2).

**4. A band that fails by measure.** A band is never tuned. When a band fails and the failure is
known and accepted by Denis, its test gets a strict expected-failure mark with the reason and the
measured value, so the validation suite is green and a new failure is visible; a marked band that
starts to pass fails the suite until the mark is removed. A mark is added only on a decision of
Denis. With decisions 2 and 3 no band is marked today.

### 19.12 Results of the closure of stage 2a (2026-11-22)

The plan `docs/superpowers/plans/2026-11-22-stage2a-lattice-and-bands.md` applied the decisions of
19.11. The record `docs/validation/stage2a.md` is made again with the new lattice (`pixi run
validate-2a --record`, 1,111 s with 12 processes; `pixi run -e crosscheck crosscheck-ptera`,
240 s). The corrections of the plan found in the run are listed below.

**Bands as measured.** All bands are in `pixi run test-validation` (19 tests); all pass and no
band has a mark (19.11, item 4).

| Band of 19.7, as 19.11 amends it | Result | Limit | |
|---|---|---|---|
| Rectangular wing AR 6, steady, chordwise count, 2 x 16 against 16 x 16: lift, induced drag | -0.19 %, -0.44 % | 1 %, 2 % | passes |
| Same, spanwise count, 8 x 16 against the value extrapolated to 1/M -> 0 from 8 x 32 and 8 x 64: lift, induced drag | -0.28 %, -0.54 % | 1 %, 2 % | passes |
| Same wing, mean incidence 4 degrees, k = 0.20, 8 x 16 against 16 x 16, heave: amplitude of the lift, of the force along body x | +0.53 %, -0.10 % | 1 %, 1 % | passes |
| Same, pitch | +0.51 %, -0.09 % | 1 %, 1 % | passes |
| Same, 4 x 16 against 16 x 16, heave | +1.76 %, -0.22 % | 2.5 %, 1 % | passes |
| Same, pitch | +1.64 %, -0.21 % | 2.5 %, 1 % | passes |
| Elliptic wing AR 20, 8 x 32: lift slope, induced drag | -1.70 %, +0.96 % | 3 % | passes |
| Wings AR 4, sweep 0 and 45 degrees, 8 x 32: lift slope | -0.64 %, -0.23 % | 2 % | passes |
| Theodorsen heave, pitch and gust, 2-D, k = 0.05, 0.10 | at most +0.06 %, +0.14 degrees | 2 %, 2 degrees | passes |
| Same at k = 0.25 | at most +1.05 %, +0.53 degrees | 2 %, 2 degrees | passes |
| Wagner, 2-D, from one chord of travel | +2.18 % at 1, +0.72 % at 2 | 3 % | passes |

The 2-D stand-in has no free tip width (`tip_inset` 0): its values did not change (items 3, 4
and 5 of the record are equal to the record before to 10 digits). The finer case of the
oscillating bands is `tests/validation/data/stage2a_reference.json` (N 16 x M 16, the default
wake of `hs.Lattice`, 1.16 m).

**The record before and after** (before: the record of `fae61ab`, 16 strips of equal width and
the normal of the flat panel; after: free tip width 0.25 and the normal of 19.11, item 1b).

- Item 1, flat wing, 16 strips: the free tip width lowers the steady lift by 3.98 to 3.99 %
  at each chordwise count (N 16: CL 0.30541 to 0.29324) and the heave lift amplitude by 3.66 %. The
  chordwise convergence does not change: N 2 against N 16, steady lift -0.18 % before, -0.19 %
  after; heave lift amplitude +4.49 % before and after.
- Item 2, cambered section (f/c = 0.025), steady lift at zero incidence against N 32: -47.45 %,
  -30.36 %, -21.90 %, -9.34 % at N 2, 3, 4, 8 before; -1.18 %, -0.48 %, -0.30 %, -0.03 % after.
  The lift does not lose the factor (1 - 1/N) of 19.10, finding 2. N 16 and N 32 differ by less
  than 0.01 %.
- Item 5, flap: no change (2-D). Effectiveness -10.20 %, -5.41 %, -2.77 %, -1.40 % at 4, 8, 16,
  32 rings against `flap_effectiveness(0.25)`.
- Item 6, saved craft, captive at 2 degrees: MiniPOC 182 to 176 rings, total Fz -1,270 N to
  -1,603 N, total My 82.45 to 70.61 N m, Fx 22.54 to 20.27 N; kitefoil 239 to 211 rings, total
  Fz -195.7 N to -210.0 N, My 12.46 to 19.91 N m, Fx 3.33 to 3.10 N. Fx is forward because the
  incidence comes from the heave velocity of the body (19.10, "Corrections of the plan"). The
  normal rule makes most of the change: with the code of `ff485e8` (normal rule, no free tip
  width, scratch measure) the total Fz is -1,619 N and -210.8 N. The MiniPOC elevators change
  from +4.65 N to -10.81 N each (their camber now acts). The side force of the kitefoil mast
  changes from -0.028 N to -0.237 N, from the normal rule (-0.234 N at `ff485e8`). The cause:
  the mean line of each measured mast section is noise within 1.1e-4 of the chord, with changes
  of sign between the ring nodes and the half stations. The slopes of the whole panels cancel
  (their sum times dx is 7.7e-10); the slopes of the aft halves do not (2.06e-4 rad). Mast Fy:
  -0.2366 N at head, -0.0290 N with flat-panel normals on the mast only, +0.0003 N with `n_x` 0
  (final review, probe 1). Step time of one reference step (1 worker): 86.7 ms and
  73.0 ms.
- Item 7, Ptera Software: no change. Our wing has `tip_inset` 0 (the two codes solve the same
  lattice) and a flat section (the two normal rules agree on a flat panel). Steady: -0.01 %;
  impulsive start, at 20 chords: lift -2.39 %, induced drag -4.13 % (without the core of Ptera
  +0.64 %, +1.21 %).
- Item 8, default wake length, reference boat: 111 to 71 rings (cosine spacing deleted, free
  tip width); default wake 2.42 m to 2.33 m (the largest span of the lattice, ruling of the
  run). Captive: elevator Fz 26.17 N to 50.05 N, total Fz -595.5 N to -669.5 N (with the code
  of `ff485e8`: 42.60 N and -715.0 N); captive total My -31.27 N m to -14.15 N m. Settled march
  against captive, default wake: elevator Fz +3.07 % to +0.88 %, total My -2.28 % to -2.75 %,
  total Fz -0.26 % to -0.19 %; wake 8 m: +1.06 %, -0.74 %, -0.04 % to -0.32 %, +1.13 %,
  +0.04 %; 2 lattice spans (1.6 m to 1.506 m): +9.22 %, -6.89 %, -0.71 % to +5.64 %, -17.86 %,
  -0.76 %.
- Item 9, a part in the wake of another part: one-step differences of the elevator Fz up to
  150 N on an amplitude of 173 N at 16 of 201 steps before; 116 N on 155 N at 14 of 201 steps
  after. With the short wake: 0.29 N before, 0.26 N after.
- Item 10 (new), spanwise strip count, AR 6, 8 chordwise rings, 4 degrees, against `2 v(64) -
  v(32)` of the layout with the free tip width (CL 0.29403): lift +7.20 %, +3.86 %, +1.98 %,
  +0.99 % at 8, 16, 32, 64 strips with `tip_inset` 0; -1.00 %, -0.28 %, -0.09 %, -0.05 % with
  0.25. Induced drag at 16 strips: +1.55 % and -0.54 %.

**Ring counts of the saved craft** (strips x chordwise rings). MiniPOC, 176 rings: front foil
14 x 4, front struts 4 x 3 each, rudders 4 x 2 each, elevators 20 x 2 each. Kitefoil, 211
rings: front wing 18 x 4, stabiliser 16 x 3, mast 13 x 7. The struts, the rudders and the mast
have `tip_inset` 0 (`MeshPlan.for_vessel`); all gates pass.

**Corrections of the plan found in the run.**

1. The sign of the camber slope in the brief of Task 1 was wrong: the geometry gives
   `s = +4 f (1 - 2 x_c)`. The test derives it from the node coordinates.
2. The MiniPOC symmetry test of the strut normals: tolerance 1e-6 to 2e-6. The section of the
   strut has a camber of -1.32e-7 of the chord at one node; the new rule takes it over half the
   panel.
3. `TIP_INSET` is in `hydrosandbox.mesh.plan`, not in `lattice.py` (`lattice.py` imports
   `plan.py`; the other way is an import cycle).
4. A strut gets no tip inset. With an inset at a strut foot the lattice ends a quarter strip from
   the foil (17 to 26 mm on the MiniPOC) and the gate `junction_clearance` does not see a foot
   below the surface of the foil. `MeshPlan.for_vessel` gives 0.25 to a foil and 0 to a strut
   (19.11, item 1a, amended in the run). This is a ruling of the run, with no source; it waits
   for the confirmation of Denis (its cost is under "What stays open").
5. The loft of a part needs its stations exactly at 0 and 1: an end station within `SAME_ETA`
   of a tip moves onto the tip.
6. The default wake length keeps the largest span of the lattice (reference boat 2.42 m to
   2.33 m). A free tip width makes the lattice shorter than its part, so 2 lattice spans are
   less than 2 part spans: 1.88 on the reference boat (lattice 0.753 m, part 0.8 m), 1.78 for a
   part of four strips, 1.60 for two strips, 1.33 for one strip (two free tips at 0.25). The
   last is below the 1.5 to 2 spans of 9.3. The texts of `hs.Lattice` and of the simulator say
   "lattice span".
7. The elliptic test wing makes its free tip width with its sections (its part plan has
   `tip_inset` 0). A section at the tip and sections at the inner ring edges would give a wrong
   chord at the outer ring edge (0.159 against 0.201 of the root chord at M 32). Its ring aspect
   limit uses the widest segment along the leading edge.
8. Item 5 of the record (flap) stays on the 2-D stand-in with no free tip width, as items 3 and
   4. The plan gave it the free tip width 0.25; a 2-D stand-in has no free tip.

**What stays open.**

- The source rule (`walree1999` §2.5) is for strips of one width on the whole span. Ours have
  one width in each segment only, so a short end segment gives a narrow end strip: kitefoil
  front wing 13.1 mm (inner strips up to 62.6 mm), stabiliser 9.5 mm (38.9 mm); MiniPOC front
  foil 18.4 mm (86.5 mm), elevators 5.0 mm (37.9 mm). The free tip width is a quarter of the end
  strip: 4.6 mm (MiniPOC front foil), 1.25 mm (elevators), 3.3 mm (kitefoil front wing), 2.4 mm
  (stabiliser), that is 0.05 to 0.14 of the median strip width, not 0.25. Measured (final
  review, probe 3) on the wing of item 10 (AR 6, 8 rings, 4 degrees), lift against the
  reference 0.294029:

  | Layout | Lift from the reference |
  |---|---|
  | Source layout, 16 strips | -0.28 % |
  | A section 20 / 10 / 5 / 2 mm from each tip | +1.49 / +2.57 / +2.99 / +3.37 % |
  | No free tip width (`tip_inset` 0) | +3.86 % |
  | A section 20 mm from each tip, `tip_inset` 0.82 (free tip width 9.0 mm, a quarter of the inner strip) | -0.69 % |

  So the foils of the saved craft keep most of the first-order error of equal strips; the free
  tip width in metres is the quantity that matters. Two ways for a next plan, on a decision of
  Denis: the free tip width from the width of the inner strips, or strips free of section
  stations (the open question of stage 1b).
- `walree1999` §2.5 also puts the trailing vortex lines of a fore and an aft foil in line, by a
  change of the free tip width (19.11, item 1a). Not done. It is relevant to the load spikes of
  a part in the wake of another part (item 9).
- The strut rule (19.11, item 1a; it waits for Denis). In the lattice of stage 2a the
  circulation of a part falls to zero at each of its ends and the water is unbounded, so each
  end of a strut is a free end for the solver. Cost (final review, probe 7): a lone strut
  0.45 m x 0.08 m at 4 degrees of sway incidence, side force against the converged -190.63 N:
  `tip_inset` 0 (the plan of `for_vessel`), 5 strips, +10.9 %; `tip_inset` 0.25, 4 strips,
  -3.2 %. The struts and rudders of the MiniPOC have 4 strips. The gate `junction_clearance`
  stays blind for a `Foil` whose end is on a strut foot: a foot 20 mm too deep passes with the
  plan of `for_vessel` (final review, probe 2, case G; it fails with `tip_inset` 0 on the foil).
  `tip_inset` is one value for the two ends of a part, so a part with one free end and one end
  at a junction cannot have the inset at its free end only. `PartPlan` has the default 0.25 and
  `for_vessel` gives 0 to a strut: two defaults for one part type. Ways for a next plan: the
  gate measures from the end section of the definition, not from the lattice edge (then an
  inset does not blind it); an inset for each end. `willis2006` §4.1 and `ortega2010` §6.2
  (named by 9.3 for junctions) are to be read before the junction work.
- A limit of the normal rule for measured sections: the aft-half rule samples the mean line at
  half-panel points, so noise of a measured mean line with a wavelength near the panel length
  gives a net incidence (kitefoil mast, item 6: 2.06e-4 rad, 0.24 N on 210 N; the MiniPOC strut
  symmetry tolerance, correction 2, has the same cause).
- The spanwise convergence with the free tip width is second order (the steps of CL fall by
  3.80 and 4.01, of CDi by 3.78 and 4.03; final review, probe 5). So the linear reference
  `2 v(64) - v(32)` is 0.03 % high: with a second-order reference the band value -0.28 % is
  -0.25 % and CDi -0.54 % is -0.48 %. The band keeps the linear rule of 19.11 (the stricter one)
  until Denis decides.
- The elliptic test wing ends at 0.995 of the half span (`_ELLIPTIC_END`), so its free tip
  width from the true tip is 0.33 strip, not 0.25. With the ends at 1.0: lift slope -1.51 %,
  CDi +0.00 % (band values -1.70 %, +0.96 %; final review, probe 6). Not changed: it moves a
  band value, a decision of Denis.
- The identity of a mesh plan and `made_by` do not see the change of the lattice rules: a plan
  of foils at the defaults keeps its id, format 1 and version 0.1.0 stay, so results before and
  after this plan that differ (MiniPOC Fz 26 %) have the same `made_by`. The check of
  `stage2a_reference.json` compares the identities of the vessel and of the mesh plan and the
  settings; it does not see a change of the mesher or of the solver. For the plan of stage 2b:
  one identity of the code in `made_by` and in the reference file.
- The oscillating bands compare two meshes with the same wake rule, so they measure the
  chordwise count only. A wake twice as long (2.33 m) moves the amplitude of the force along x
  of the 8 x 16 heave case by +0.34 % (3 times its difference from 16 x 16, -0.10 %) and the
  lift amplitude by +0.11 %. The default wake (11.6 chords) is shorter than one wavelength at
  k = 0.20 (15.7 chords).
- The limits of 19.10 that this plan did not change: flap effectiveness (item 5, above); a part
  in the wake of another part (item 9: 116 N on 155 N, no health line); the wake length of a
  march (item 8: elevator Fz +0.88 %, total My -2.75 % against captive with the default wake).

### 19.13 Decisions of 2026-11-22, second set: the strip layout (Denis: "One width, sections are shape")

Denis answered the open decisions of 19.12 with "decision as recommended": the free tip width from
the width of the inner strips, as a small plan; the strut rule stays until the junction gate
measures from the definition; the default wake keeps the span of the lattice; the spanwise band
keeps its linear reference and the elliptic test wing keeps its end at 0.995. A measure before the
plan showed that the first of these does not hold on the saved craft, and Denis then chose the
layout of this section. It is the specification of the plan
`docs/superpowers/plans/2026-11-22-strip-layout.md`. The values marked "prototype" are from scratch
runs (`~/claude-scratch/2026-11-22/free-tip/`: `rules.py`, `flap_end.py`, `proto.py`, `craft16.py`,
`craft_loads16.py`, `part_loads.py`, `elliptic.py`, `kinks3d.py`); the plan measures them again
with the project code.

**The measure.** Each imported foil has a ring edge at each section station (stage 1b), so its
strips are graded (kitefoil front wing: 12 to 63 mm; MiniPOC elevator: 4.5 to 37 mm) and "the
inner strip width" has no single value. Each foil alone, 6 m/s, 4 degrees, lift against the value
of 96 and 192 strips of one width (second order):

| Layout | Kitefoil front wing | Kitefoil stabiliser | MiniPOC elevator | MiniPOC front foil (no flap) |
|---|---|---|---|---|
| Layout of 19.11 (0.25 of the end strip) | +2.54 % | +2.93 % | +2.24 % | -0.95 % |
| Free tip 0.25 of the median strip | +2.01 % | +2.43 % | +1.76 % | -1.25 % |
| Free tip 0.25 of the widest strip | +0.99 % | +1.21 % | -1.62 % | -1.58 % |
| Strips of one width, same count, free tip 0.25 | +0.95 % | +1.00 % | +0.28 % | -0.90 % |
| Strips of one width, half the count, free tip 0.25 | +1.53 % | +1.72 % | +0.07 % | -2.88 % |

The layout of the source (`walree1999` §2.5: vortex elements of a constant width, with the free
tip width of a quarter of that width) is the only one with a small error on each foil.

**1. Ring edges (changes 19.11 item 1a and the stage 1b layout).** The section stations of a part
give its shape; they are not ring edges. A ring edge is kept at a hard point only:

- the two ends of the part;
- each flap end;
- a kink: an inner section where the leading-edge line turns by more than `KINK_RAD`, 30 degrees.
  This is a first setting of a mesh guard, not physics, with no source. The largest turn of a
  smooth line on the saved craft is 20.6 degrees (kitefoil stabiliser, at its raked tip); the root
  of a wing with 45 degrees of sweep turns by 90 degrees. (The question to Denis said 20 degrees,
  from the turn in the plane normal to x, 12.3 degrees at most; the sweep must count, so the
  measure is the leading-edge line in 3-D and the setting is 30 degrees: a ruling of mine.)
- a junction: an inner section station that a section station of another lifting part touches.
  The two touch when the smallest distance between their mean lines (17 points along the chord
  of the other part to the polyline of this part) is not more than `JUNCTION_FRACTION` = 0.05
  times the chord of the section. 0.05 is the fraction of the gate `junction_clearance`; no
  source. Prototype: MiniPOC front foil at its two struts (0.03 mm), each elevator at its rudder
  (0.10 mm); reference boat front foil and elevator at their struts (0.42 mm, 0.00 mm). A part
  that meets another part where the other has no section gets no ring edge there, and the gate
  `junction_clearance` fails as today.

**2. Strips.** Between two hard points the strips have one width. The count of a segment of length
`L` with `t` free tips is the smallest `n`, 1 or more, with `w = L / (n + t * tip_inset)` not
wider than the strip limit of the part. The strip limit is the smaller of `max_ring_aspect` times
the mean ring chord (as before) and the span length over `least_strips`.

**3. Least strip count (new; a ruling of mine, from the junction finding below).**
`PartPlan.least_strips`, default 16: `walree1999` §3.2, "N=4 and M=16 are required for errors less
than 1% in lift and 2% in induced drag". `MeshPlan.for_vessel` gives 16 to a foil and 1 to a strut
(the cases of the source are foils; no source for a strut). Without it the strip count of a foil
comes from the ring aspect limit only (MiniPOC elevator: 4 strips of 68 mm), and the load at a
junction is wrong: with 4 strips the foot strip of each MiniPOC rudder gets -28 N of vertical force
(-0.1 N with strips 8 times finer), each elevator +2.0 N (-12.4 N), and the pitch moment of the
craft is 35 % low. The cause is the pair of ring edges 0.1 mm apart at the junction, with no vortex
core and no junction model (9.3, 9.4): the error falls with the strip width at the junction. With
16 strips: rudder -0.8 N, elevator -11.2 N, pitch moment -1.4 % (prototype).

**4. Free tip width.** As 19.11: `tip_inset` times the strip width of the end segment. New: a short
end segment. When the end segment (a free tip to the first hard point) is shorter than
`(1 + tip_inset)` strips of the next segment, the free tip width is `tip_inset` times the strip
width of the next segment and the end segment is one strip of the rest. When the rest is narrower
than the least ring width (`MIN_WIDTH_FRACTION` = 0.1 times the mean ring chord, the limit of the
gate `ring_min_width`), the hard point is left out: the end segment and the next segment are one
segment. The rule looks at the next segment only. Prototype, MiniPOC front foil with its flap end
23 mm from each tip, inner strips of 85 / 64 / 42 mm: layout of 19.11 +2.30 / +1.61 / +0.87 %;
this rule -0.98 / -0.76 / -0.47 %; one width with no edge at the flap end -0.90 / -0.54 / -0.25 %.
A flap that gets no strip is refused.

**5. The loft** keeps each section station, the lattice stations and the two tips.

**6. Test wings.** The rectangular wings keep their layout (sections at the tips; a swept root is
a kink). The elliptic wing gives its shape by `2 * spanwise + 1` sections, uniform in the angle
`asin(2 y / b)`, to -+ 0.995 of the half span, and the mesher lays the strips with `tip_inset`
0.25. Prototype, AR 20, 8 x 32: lift slope -1.71 %, CDi +0.90 % (19.12: -1.70 %, +0.96 %).

**7. Not changed.** The strut rule of 19.11 (`tip_inset` 0 from `for_vessel`); the default wake
(the span of the lattice); the bands and their references. A strip width is a length along the
leading-edge line (`eta`), as in stage 1.

**Prototype values** (captive, 6 m/s, 2 degrees; "fine" is the same layout with strips 4 and 8
times finer, second order):

| Craft | Rings | Fz from fine | My from fine | Fx from fine |
|---|---|---|---|---|
| MiniPOC, layout of 19.11 | 176 | +2.11 % | +2.42 % | +16.7 % |
| MiniPOC, this section | 172 | -0.83 % | -1.42 % | +10.5 % |
| Kitefoil, layout of 19.11 | 211 | +2.47 % | +1.11 % | +12.1 % |
| Kitefoil, this section | 195 | +0.55 % | +0.59 % | +4.2 % |

Ring layouts (prototype): MiniPOC front foil 18 x 4 (end strips 6.8 mm at the flap ends, free tip
16.2 mm), elevators 16 x 2, struts 4 x 3, rudders 3 x 2; kitefoil front wing 16 x 4, stabiliser
18 x 3, mast 11 x 7; reference boat 139 rings (front foil 16 x 4, elevator 16 x 3; 71 before). All
gates pass on the three craft. The fine value of the MiniPOC pitch moment is not well converged
(61.5 and 67.1 N m at 4 and 8 times finer strips).

**Limits.** The source rule is for one strip width on the whole span; a part with hard points has
one width in each segment. The corpus gives no rule for the lattice at a junction of a strut and a
foil (`walree1999` has no such text; `willis2006` §4.1 and `ortega2010` §6.2 are not read): the
least strip count lowers the junction error, it does not remove its cause. The identity of a mesh
plan does not see the change of the layout rule (19.12).

### 19.14 Results of the strip layout (2026-11-22)

The plan `docs/superpowers/plans/2026-11-22-strip-layout.md` applied 19.13. The record
`docs/validation/stage2a.md` is made again (`pixi run validate-2a --record`, 1,278 s with 12
processes; item 6 again alone with `--items craft --workers 1` for its step times; `pixi run -e
crosscheck crosscheck-ptera`, 366 s). It has a new item 11, "Strip layout of the craft". The
corrections of the plan found in the run are listed below.

**Bands as measured.** All bands are in `pixi run test-validation` (19 tests); all pass and no
band has a mark. The oscillating band values did not move. They have three decimals here;
19.12 gave the pitch values +0.505 % and -0.085 % with two decimals as +0.51 % and -0.09 %.

| Band of 19.7, as 19.11 amends it | Result | Limit | |
|---|---|---|---|
| Rectangular wing AR 6, steady, chordwise count, 2 x 16 against 16 x 16: lift, induced drag | -0.19 %, -0.44 % | 1 %, 2 % | passes |
| Same, spanwise count, 8 x 16 against the value extrapolated to 1/M -> 0 from 8 x 32 and 8 x 64: lift, induced drag | -0.28 %, -0.54 % | 1 %, 2 % | passes |
| Same wing, mean incidence 4 degrees, k = 0.20, 8 x 16 against 16 x 16, heave: amplitude of the lift, of the force along body x | +0.528 %, -0.100 % | 1 %, 1 % | passes |
| Same, pitch | +0.505 %, -0.085 % | 1 %, 1 % | passes |
| Same, 4 x 16 against 16 x 16, heave | +1.764 %, -0.219 % | 2.5 %, 1 % | passes |
| Same, pitch | +1.639 %, -0.212 % | 2.5 %, 1 % | passes |
| Elliptic wing AR 20, 8 x 32: lift slope, induced drag | -1.71 %, +0.90 % (19.12: -1.70 %, +0.96 %) | 3 % | passes |
| Wings AR 4, sweep 0 and 45 degrees, 8 x 32: lift slope | -0.64 %, -0.23 % | 2 % | passes |
| Theodorsen heave, pitch and gust, 2-D, k = 0.05, 0.10 | at most +0.056 %, +0.143 degrees | 2 %, 2 degrees | passes |
| Same at k = 0.25 | at most +1.045 %, +0.527 degrees | 2 %, 2 degrees | passes |
| Wagner, 2-D, from one chord of travel | +2.18 % at 1, +0.72 % at 2 | 3 % | passes |

Only the elliptic band moved: its wing now gives its shape by `2 M + 1` sections and the mesher
lays the strips (19.13, item 6). The rectangular wings and the 2-D stand-in kept their lattices.
The reference file `tests/validation/data/stage2a_reference.json` was made again: only its
`plan_id` changed (the part plan of the test wing has the new field `least_strips` 1; 19.13,
item 6), and its harmonics are equal to the 12 digits of the file.

**Ring layouts of the three craft** (strips x chordwise rings; hard points in `eta`). All gates
pass on the three craft.

| Craft | Rings | Parts |
|---|---|---|
| MiniPOC | 172 (176 before) | front foil 18 x 4: hard points at the flap ends 0.0216, 0.5, 0.9784 and the strut junctions 0.2656, 0.7344, all kept; end strips 6.8 mm, inner strips to 64.9 mm along the leading edge; elevators 16 x 2 (junction 0.5, strips 18.6 mm); front struts 4 x 3; rudders 3 x 2 |
| Kitefoil | 195 (211 before) | front wing 16 x 4 (no inner hard point, strips 40.2 to 40.8 mm); stabiliser 18 x 3 (flap ends 0.2704, 0.7296; strips 18.9 to 21.4 mm); mast 11 x 7 |
| Reference boat | 139 (71 before) | front foil 16 x 4 (0.5: flap ends and junction); elevator 16 x 3 (junction 0.5); front strut 4 x 3; rudder 5 x 3 |

The gates that the layout changes, value against limit (one side of each symmetric pair):

| Craft, part | `ring_aspect` (<= 4.04) | `ring_min_width` (m) | `junction_clearance` (>= 0.05 ring chord) | `normals` |
|---|---|---|---|---|
| MiniPOC front foil | 2.45 | 0.00678 (>= 0.00265) | 0.97 | 0.981 |
| MiniPOC elevator | 0.75 | 0.0163 (>= 0.00248) | 0.49 | 0.998 |
| MiniPOC front strut, rudder | 3.18, 3.29 | 0.0897, 0.115 | 1.54, 2.06 | 1, 1 |
| Kitefoil front wing | 1.84 | 0.0316 (>= 0.00221) | 1.34 | 0.998 |
| Kitefoil stabiliser | 1.12 | 0.0138 (>= 0.0019) | 11.7 | 0.973 |
| Kitefoil mast | 3.96 | 0.0815 (>= 0.00206) | 4.11 | 1 |
| Reference boat front foil, elevator | 1.63, 1.00 | 0.0485, 0.0267 | 0.70, 0.50 | 0.994, 1 |
| Reference boat front strut, rudder | 3.33, 3.38 | 0.111, 0.090 | 1.70, 1.69 | 1, 1 |

**Item 11 (new): the strips of the craft.** Each saved craft in the case of item 6 (captive, 2
degrees by heave velocity; MiniPOC 6 m/s, kitefoil 4 m/s), with the saved plan and with strips
2, 4 and 8 times finer on each lifting part (`max_ring_aspect` divided and `least_strips`
multiplied by the factor). The finer meshes are `hs.mesh_unchecked`: with strips 8 times finer
the gate `ring_min_width` (a mesh guard) fails on the MiniPOC elevators and on the kitefoil
stabiliser. Each value is compared with the value of the two finest meshes, extrapolated with an
assumed order of 2, `v8 + (v8 - v4) / 3` ("extrapolated" below). Fx is the body x force: the
forward part of the lift less the induced drag, a small difference of two larger forces. The drag
is the force along the onset flow (`lift_drag` with the velocity of the case), the induced drag.

| Craft | Strips | Rings | Fx (N) | Drag (N) | Fz (N) | My (N m) | Fx from extrapolated | Drag from extrapolated | Fz from extrapolated | My from extrapolated |
|---|---|---|---|---|---|---|---|---|---|---|
| MiniPOC | saved plan | 172 | 19.189 | 35.157 | -1556.88 | 67.960 | +10.85 % | -6.13 % | -0.76 % | +1.24 % |
| | x 2 | 326 | 18.179 | 36.478 | -1565.82 | 66.311 | +5.02 % | -2.60 % | -0.19 % | -1.21 % |
| | x 4 | 646 | 17.948 | 36.989 | -1573.83 | 66.495 | +3.68 % | -1.24 % | +0.32 % | -0.94 % |
| | x 8 | 1276 | 17.470 | 37.336 | -1570.10 | 66.968 | +0.92 % | -0.31 % | +0.08 % | -0.23 % |
| | extrapolated | | 17.310 | 37.452 | -1568.85 | 67.125 | | | | |
| Kitefoil | saved plan | 195 | 2.879 | 4.315 | -206.11 | 19.805 | +4.66 % | -1.82 % | +0.67 % | +0.74 % |
| | x 2 | 381 | 2.815 | 4.363 | -205.63 | 19.739 | +2.30 % | -0.73 % | +0.44 % | +0.40 % |
| | x 4 | 762 | 2.776 | 4.387 | -205.19 | 19.695 | +0.90 % | -0.19 % | +0.23 % | +0.18 % |
| | x 8 | 1515 | 2.757 | 4.393 | -204.85 | 19.669 | +0.22 % | -0.05 % | +0.06 % | +0.05 % |
| | extrapolated | | 2.751 | 4.396 | -204.73 | 19.660 | | | | |

The record does not show an order of 2. The differences between successive meshes (`v1 - v2`,
`v2 - v4`, `v4 - v8`) and the ratios of two differences in a row (4 is second order, 2 first
order):

| Craft | Quantity | Differences | Ratios |
|---|---|---|---|
| MiniPOC | Fx | +1.0102, +0.2311, +0.4780 | 4.37, 0.48 |
| | Drag | -1.3213, -0.5106, -0.3474 | 2.59, 1.47 |
| | Fz | +8.934, +8.014, -3.734 | 1.11, -2.15 |
| | My | +1.6494, -0.1840, -0.4730 | -8.96, 0.39 |
| Kitefoil | Fx | +0.0649, +0.0387, +0.0185 | 1.68, 2.09 |
| | Drag | -0.0480, -0.0236, -0.0064 | 2.03, 3.68 |
| | Fz | -0.483, -0.431, -0.346 | 1.12, 1.25 |
| | My | +0.0654, +0.0437, +0.0269 | 1.50, 1.63 |

On the kitefoil each quantity is monotonic and its differences fall (ratios 1.1 to 3.7; for Fx, Fz
and My at most 2.1, an order of about 1 or less). On the MiniPOC Fx, Fz and My are not in order (a
difference changes sign or grows); only the drag is. So each MiniPOC value "from extrapolated"
(Fx, Fz and My) is an estimate only. The four MiniPOC meshes are not one family: on the front foil
the saved plan and x 2 use the short end rule at the flap ends near the tips (free tip 16.2 mm and
8.1 mm, 0.25 of a strip of the next segment, with one end strip of 6.8 mm and 14.9 mm), and x 4
and x 8 do not (the end segment is not short there: two strips of 10.2 mm at x 4, three of 7.1 mm
at x 8, free tip 2.6 mm and 1.8 mm). The induced drag of the saved plan is 5.8 % (MiniPOC) and 1.8
% (kitefoil) below the x 8 value; the "2% in induced drag" of `walree1999` §3.2 is for one
uncambered foil alone (a rectangular foil and a swept, tapered foil), not a property of a craft.
The prototype of 19.13 gave the MiniPOC My 61.5 and 67.1 N m at 4 and 8 times finer strips; the
prototype made its finer strips with `max_ring_aspect` only, with no least strip count, and ran
the kitefoil at 6 m/s, so its values are not the values of this item.

Item 11b, the reference boat (the plan of `for_vessel`, `least_strips` M on the front foil and on
the elevator, `hs.mesh`, captive at surge 6 m/s with no heave, the case of the finding of the run):

| M | Rings | Front foil Fz (N) | Elevator Fz (N) | Total Fz (N) | Total My (N m) |
|---|---|---|---|---|---|
| 8 | 83 | -589.2 | 103.4 | -485.8 | +36.8 |
| 12 | 111 | -594.3 | 55.5 | -538.7 | -5.9 |
| 16 | 139 | -596.0 | 55.9 | -540.1 | -6.3 |
| 20 | 167 | -596.7 | 62.2 | -534.4 | -0.9 |
| 24 | 195 | -597.0 | 68.3 | -528.8 | +4.4 |
| 32 | 251 | -597.3 | 82.0 | -515.3 | +16.4 |

**The record before and after** (before: the record of `main` at `3f4f853`; after: this plan).
Items 1, 2, 3, 4, 5, 7 and 10 are equal to the record before to 10 digits (the rectangular wing,
the 2-D stand-in and the Ptera wing kept their lattices).

- Item 6, saved craft, captive at 2 degrees: MiniPOC 176 to 172 rings, total Fz -1,603.1 N to
  -1,556.9 N (2.9 % less lift), My 70.61 to 67.96 N m, Fx 20.27 to 19.19 N; front foil Fz -1,561.4
  N to -1,514.7 N; elevators -10.81 N to -11.15 N each; rudder side force 40.61 N to 48.28 N,
  strut 23.30 N to 25.02 N. Kitefoil 211 to 195 rings, total Fz -210.05 N to -206.11 N, My 19.91
  to 19.80 N m, Fx 3.10 to 2.88 N; mast Fy -0.2366 to -0.2367 N. Step time (1 worker): MiniPOC
  86.7 to 87.8 ms, kitefoil 73.0 to 79.1 ms (load average 11.9 before, 4.8 after).
- Item 8, reference boat: 71 to 139 rings; default wake 2.326 m to 2.372 m (the lattice spans
  0.753 m to 0.776 m). Captive (heave 0.1 m/s): elevator Fz 50.05 N to 46.89 N, total Fz
  -669.5 N to -679.8 N, total My -14.15 N m to -17.82 N m. Settled march against captive, default
  wake: elevator Fz +0.88 % to +1.09 %, total My -2.75 % to -2.53 %, total Fz -0.19 % to -0.20 %;
  wake 8 m: -0.32 %, +1.13 %, +0.04 % to -0.21 %, +0.59 %, +0.03 %; 2 lattice spans (1.506 m to
  1.552 m): +5.64 %, -17.86 %, -0.76 % to +5.49 %, -12.93 %, -0.69 %.
- Item 9: one-step differences of the elevator Fz up to 115.7 N on an amplitude of 154.6 N at 14
  of 201 steps before; 71.5 N on 153.0 N at 14 of 201 steps after. With the short wake: 0.26 N
  before, 0.27 N after.
- Item 11: new (above). "What the record says about the working resolution" now also gives the
  saved plan of each craft against the value of the strips 4 and 8 times finer, extrapolated with
  an assumed order of 2, what the differences show, and the elevator range of item 11b.

**Corrections of the plan found in the run.**

1. The two wing builders (`wings.rectangular`, `wings.elliptic`) and their tests moved from the
   task of the bands to the task of the layout: their tests are in the default suite, and that
   task had to end green.
2. The short end rule tests the two ends against one layout. The first form tested one end,
   left out a hard point and returned, so a symmetric part could get a layout that was not
   symmetric (6 of 20,000 random cases).
3. `hs.describe` lays the lattice of the mesh (`mesh.lattices`). It laid each part with no
   junction, so a tee gave 16 strips in `describe` and 17 in the mesh.
4. A tie at a limit. `WIDTH_TOLERANCE` = 1e-9 (relative; a numerical guard against round-off,
   no source) in the strip count and in the short end rule: an end of length `a` and an end of
   length `1 - (1 - a)` differ by one ulp, and at an exact tie they got different counts. The
   rest test has the other direction: a rest below the least width times (1 + 1e-9) is left out,
   so that a rest that is kept passes the gate `ring_min_width`, which has no tolerance. The first
   direction kept a rest within 1e-9 below the least width, and the gate refused it.
5. The elliptic test wing takes its strip limit from `L / (M + 2 tip_inset)`, as the rectangular
   wing. The plan gave `L / M`, which gives M - 1 strips for `tip_inset` 0.5 or more; the band
   cases (0.25 and 0) keep M strips.
6. Item 11 of the record (not in the plan text): the finer meshes are `hs.mesh_unchecked`,
   because the strips 8 times finer fail the gate `ring_min_width`; the kitefoil runs at 4 m/s,
   the speed of item 6. Item 11b is a second table of the same item.
7. The plan took the reference of item 11 as second order (`v8 + (v8 - v4) / 3`) and gave a
   reading rule of 2 % (no source) for a moment. The record of the craft does not show an order:
   on the MiniPOC Fx, Fz and My change sign or grow between the meshes. The page now calls the
   reference "extrapolated with an assumed order of 2", gives the differences and their ratios,
   and the 2 % rule is removed.

**What stays open.**

- **The reference boat (the most important item).** Captive at 6 m/s with no heave, the layout
  before 19.13 (71 rings; not in the record) gave an elevator Fz of +77.5 N, a total Fz of -512.1
  N and a pitch moment of +13.6 N m; with 16 strips on each foil (139 rings) the record gives
  +55.9 N, -540.1 N and -6.3 N m (item 11b). The elevator load is not converged in the strip
  count: 103.4 / 55.5 / 55.9 / 62.2 / 68.3 / 82.0 N at 8 / 12 / 16 / 20 / 24 / 32 strips on the
  two foils (item 11b), and 76.2 N at 64 (not in the record). With the elevator at 16 strips and
  12 / 14 / 16 / 18 / 20 strips on the front foil it is 65.8 / 69.3 / 55.9 / 61.5 / 57.3 N (not in
  the record). The front foil converges (-589.2 N to -597.3 N). The wake of the front foil lies in
  the plane of the elevator (z 0.4507 m against 0.4500 m). With the same strip count on the two
  foils (16, 32, 64) a trailing leg of the front foil passes 0.9 to 1.5 mm from an elevator
  collocation point (41.6 mm with 4; the heights and these distances are mesh geometry, not in
  the record), and the solver has no vortex core (9.4; 19.10, the item on a part in the wake of
  another part). `walree1999` §2.5 says that the element widths of the forward
  and aft foils must be selected such that the trailing vortex lines from both foils coincide when
  they lie in the same plane. The layout of 19.13 does not do this. So the pitch moment of the
  reference boat, and each load of a foil in the wake plane of another foil, has no converged
  value in the strip count. Ways for a next plan: the trailing lines of the two foils in line
  (`walree1999` §2.5: "by selecting a suitable number of vortex elements of the forward and aft
  foils and by variations in the free tip width"; its §2.3 conclusions put the aft foil control
  points half-way between the vortex lines of the forward foil), or the regularised wake of stage
  2b (9.4). A decision of Denis.
- The junction of a strut and a foil has no model and no vortex core: `least_strips` lowers the
  junction error, it does not remove its cause (19.13, item 3). `willis2006` §4.1 and
  `ortega2010` §6.2 (named by 9.3 for junctions) are not read.
- The rulings that wait for Denis: the strut rule (`tip_inset` 0 and `least_strips` 1 from
  `for_vessel`; its cost is in 19.12); the kink setting 30 degrees (`KINK_RAD`); the junction
  fraction 0.05 (`JUNCTION_FRACTION`); `least_strips` 16 (`walree1999` §3.2; it sets the ring
  counts above).
- Formats and identities (a ruling that waits for Denis). A mesh plan document of format 1 written
  before this change has no `least_strips`, and each part then gets the default 16, also a strut
  (`for_vessel` now gives a strut 1). The MiniPOC plan of before reads as 296 rings (front struts
  16 x 3, rudders 16 x 2) against 172, the kitefoil plan as 230 (mast 16 x 7) against 195; all
  gates pass, and the plan id does not change. The remedy: make the plan again with
  `MeshPlan.for_vessel`. No new format was made: the rule of `FORMAT_VERSION` asks for a new
  format at a changed default, and this change adds a field with a default. `tip_inset` has the
  same case since 19.11 (a strut of an old document reads as 0.25). The identity of a plan and
  `made_by` do not see the change of the layout rule (19.12): `made_by` has no version of the
  layout rule, so a MiniPOC result before and after (total Fz -1,603 N and -1,557 N) has the same
  `made_by`. The mesh plan id of each validation wing changed (a part plan with a new field
  value); only the reference file records one.
- `_ASPECT_MARGIN` (1e-9) of `src/hydrosandbox/validation/wings.py` is redundant with
  `WIDTH_TOLERANCE`. It is not removed (its removal can move a band case at a tie).
- The source rule is for one strip width on the whole span; a part with hard points has one
  width in each segment. The MiniPOC front foil has end strips of 6.8 mm next to inner strips of
  64.9 mm (the short end rule at its flap ends).
- The finest case of item 11 fails a mesh guard (`ring_min_width`), and the four meshes of the
  MiniPOC are not one family (above); a reference of item 11 from one family is for a next plan.
- The lift has a step of about 0.8 % in the position of a hard point at the limit of the short end
  rule: a foil of 1 m x 0.1 m, 4 x 16, 4 degrees, with a flap end (flap not turned) at the same
  distance from each tip, against the same foil with no flap at 64 and 128 strips (linear in 1/M):
  -0.40 % at 76 mm, +0.42 % at 80 mm from the tip; from -0.81 % to +0.42 % for 16 to 200 mm,
  inside 1 %.
- `junctions` is optional in `lattice()`: only `mesh.lattices` gives the lattice of a part of a
  vessel with its junctions. For the next plan.
- A kink or a junction that the short end rule leaves out gives no message (only a flap with no
  strip is refused). For the next plan.
- The one fraction 0.05 is used on two lengths: the section chord in `junction_stations` and the
  ring chord in the gate `junction_clearance`. A strut foot 0.04 x chord (4 mm on a 0.1 m chord)
  from a foil section is a junction, so the foil gets a ring edge at its section station, 4 mm
  from the foot, and the gate refuses the foil: a spanwise ring edge from that station to the next
  one passes through the strut (its two ends 4 mm and 57 mm from the strut, on opposite sides;
  limit 0.33 mm, 0.01 x the panel chord), with 3 or 4 chordwise rings. For the next plan.
- The junction rule compares station lines only: a section of one part on the surface of another
  part, between the sections of that part, is not a junction, and a cross junction where only one
  part has a section there fails the gate `junction_clearance` (its text asks for a section of
  each part). A test against the mean surface of the other part would keep this case. A decision
  of Denis.
- The limits of 19.12 that this plan did not change, with their values now: flap effectiveness
  (item 5: -10.20 %, -5.41 %, -2.77 %, -1.40 % at 4, 8, 16, 32 rings); a part in the wake of
  another part (item 9: 71.5 N on 153.0 N, no health line); the wake length of a march (item 8:
  elevator Fz +1.09 %, total My -2.53 % against captive with the default wake); the aft-half
  normal on a measured mean line (kitefoil mast Fy -0.2367 N on 206.1 N of Fz); the linear
  reference of the spanwise band (-0.28 %; -0.25 % with a second-order reference); the elliptic
  wing end at 0.995 (band -1.71 %, +0.90 %); the oscillating bands measure the chordwise count
  only (the same wake rule in the two meshes).

### 19.15 Decisions of 2026-11-22, third set: the wake core (Denis: "ok as recommended")

Denis decided on 2026-11-22, after the merge of the strip layout: the elevator load of the
reference boat (19.14, the first open item) is the first item of stage 2b, with a regularised
wake. The other rulings of 19.14 (the junction rule on section stations, no new plan document
format, the kink setting, the junction fraction, `least_strips` 16) stand; this is the reading
of the same answer, he did not name them. This section is the specification of the plan
`docs/superpowers/plans/2026-11-22-stage2b-wake-core.md`. Where it and 9.3, 9.4 or 19.6 differ,
it holds.

**Source.** `walree1999` §5.2, "Fore-aft foil interaction", is the same problem: "Under normal
operating conditions the aft foil is continuously positioned in or close to the forward foil wake
sheet. Very high velocities are then induced at control points located close to vortex segments
in the wake sheet." Its answer is a solid-body vortex core (Fig. 5.20): the tangential velocity of
a vortex line is `Gamma / (2 pi r)` outside the core and `2 r Gamma / (pi (delta_v Delta_s)^2)`
inside it; the core diameter is `delta_v Delta_s`. In words of the source: when a control point is
within the core radius of a vortex line segment, its distance perpendicular to the segment is set
to the core radius and the velocity of the segment is reduced by the factor `r / (core radius)`;
"Delta_s is the length or width of the vortex segment, as appropriate"; "a practical value for
the vortex core diameter or desingularization parameter is delta_v = 1.0"; "the procedure ...
results in an interpolation on the induced velocities obtained for control points located in the
centre of wake sheet vortex elements, which remain unaffected by the procedure". The source also
says that with the core "the disturbance potential no longer satisfies the Laplace equation" and
that a larger `delta_v` "reduces [the induced velocity] too much". (The symbols of the text are
damaged in the corpus copy; the formulas are read from Fig. 5.20.)

**The rule.**

1. **The kernel.** For a straight segment from `a` to `b` with unit circulation and a point `p`:
   `e` is the unit vector of the segment, `a1 = (p - a) . e`, `a2 = (p - b) . e`, `rho` is the
   part of `p - a` normal to `e`, `r = |rho|`. With a core radius `rc` and `re = max(r, rc)` the
   velocity is `(r / re) / (4 pi re) * (a1 / sqrt(a1^2 + re^2) - a2 / sqrt(a2^2 + re^2)) *
   (e x rho) / r`, and zero at `r = 0`. With `rc = 0` this is the law of `katz1991` Eq. 10.115
   that the kernel has now. Inside the core it is the velocity at the point moved to `rc` on the
   same radial line, times `r / rc` (the source rule).
2. **Which segments.** The segments of wake rings only. A bound segment has no core.
3. **Which points.** The points of the other lifting parts only: a collocation point (the
   right-hand side of the march, the matrix of the captive case) or the middle of a bound segment
   (the loads) whose part is not the part of the wake ring. The wake of a part on its own points
   keeps the law with no core. Reason: the source applies the core to the interaction of two
   foils; each band of one wing (19.7, 19.11) keeps its value.
4. **The core radius** is `delta_v / 2` times the size of the wake element across the segment:
   - a trailing segment (along the flow): the width of the element, the distance between the two
     trailing lines of its strip at the leading edge of the ring;
   - a spanwise segment of a march row: the length of the element along the flow.
   This is the reading of "the length or width of the vortex segment, as appropriate": the
   source gives the radius of a spanwise segment as `0.5 delta_v l` with `l` "the length of a wake
   vortex element in streamwise direction", and a point in the centre of an element is at the
   core radius of each of its four segments, so it is "unaffected".
5. **A line that two elements share.** Two neighbour strips of one part share a trailing line;
   two rows share a spanwise line. The two ring segments on one line get one radius: from the
   smaller of the two element sizes. Reason: it is the largest radius that leaves the centre of
   each of the two elements unaffected (the property of the source). With two radii on one line
   the net line (circulation difference of the two rings) gets the full circulation of each ring
   between the two radii: measured on the MiniPOC, elevator load -14.70 N against -11.15 N. The
   source has elements of one width; this item has no source of its own.
6. **Segments with no core.** The leading segment of the newest wake row of a march lies on the
   aft edge of the trailing-edge ring, a bound segment of the opposite direction; the two must
   cancel when the circulation is steady, so this wake segment has no core. In the straight wake
   of a captive case only the two trailing segments have a core (its leading segment is such a
   pair, its far segment is 100 lattice spans away). No source; a consistency rule.
7. **The setting.** `hs.Lattice(wake_core=1.0)`: `delta_v`, default 1.0 (the source value). 0
   gives no core (the law before). A negative value is refused. It is in the configuration
   document, so the identity of a configuration changes.

**What it gives** (prototype in scratch, the solver of `main` patched; the values that the plan
must find again with the project code).

Reference boat, captive at 6 m/s with no heave, M strips on the front foil and on the elevator
(item 11b of the record):

| M | 8 | 12 | 16 | 20 | 24 | 32 | 48 | 64 |
|---|---|---|---|---|---|---|---|---|
| Elevator Fz, no core (N) | 103.4 | 55.5 | 55.9 | 62.2 | 68.3 | 82.0 | 78.4 | 76.2 |
| Elevator Fz, core (N) | 73.24 | 74.64 | 75.27 | 75.59 | 75.78 | 76.05 | 76.30 | 76.45 |
| Total My, no core (N m) | +36.8 | -5.9 | -6.3 | -0.9 | +4.4 | +16.4 | +13.2 | +11.3 |
| Total My, core (N m) | +9.77 | +10.42 | +10.74 | +10.91 | +11.01 | +11.18 | +11.36 | +11.47 |

- With the elevator at 16 strips and 10 to 40 strips on the front foil: 74.81 N to 75.92 N with
  the core, 55.9 N to 89.3 N without. With the front foil at 16 and 8 to 32 strips on the
  elevator: 75.04 N to 76.05 N with the core, 55.9 N to 96.3 N without.
- `delta_v` 0.5, 1.0, 1.5, 2.0 at 16 strips: 75.41, 75.27, 74.51, 73.62 N; at 64 strips: 76.58,
  76.45, 76.22, 76.00 N. At 0.25 the load is not in order (87.4, 73.5, 78.5, 76.2 N at 8, 16, 32,
  64 strips).
- The march of item 9 (heave oscillation, the wake rows pass the elevator): the largest one-step
  difference of the elevator Fz falls from 71.50 N to 0.38 N (14 steps above 2 % of the amplitude
  to none); with 32 strips from 15.69 N to 0.42 N. The amplitude moves from 153.0 N to 158.8 N.
- Kitefoil, the case of item 6: no change (the stabiliser is not near the wake of the wing).
- MiniPOC, the case of item 6, strips 1, 2, 3, 4, 8 times finer: total My 68.92, 67.96, 67.12,
  67.45, 67.04 N m with the core; 67.96, 66.31, 65.91, 66.49, 66.97 N m without. The saved plan
  is +2.8 % from the finest mesh with the core (+1.5 % without, in a sequence that is not in
  order). Elevator Fz at the saved plan -11.15 N with and without the core, -12.62 N at the
  finest mesh. Rudder Fz -0.76 N to -0.18 N (finest +0.08 N).

**Limits and what stays open.**

- The core is a model of the interaction, not of the flow: the source says that the wake sheet
  cannot pass through the aft foil in reality, and that the potential does not satisfy the
  Laplace equation inside a core.
- The elevator load of the reference boat still moves by 4 % from 8 to 64 strips (73.2 N to
  76.5 N) and by 1.6 % from 16 to 64. This is the discretisation of the wake sheet of the front
  foil, in order; the trailing lines of the two foils are not put in line (`walree1999` §2.5).
- The MiniPOC front foil has strips of 64.9 mm, and its elevators (span 0.27 m, 11 mm above the
  wake of the front foil at this incidence) see that wake with 4 strips. The elevator load of the
  saved plan is 12 % below the finest mesh, with or without the core. A finer front foil is a
  decision for the plan that sets the working resolution with the step time of the stage 2b
  engine.
- The rudder side force of the MiniPOC is not converged at the saved plan (48.3 N; 38.8 N at the
  finest mesh). The cause is the junction and the strut rule (19.14), not the wake.
- Bound segments have no core: the junction of a strut and a foil is not changed (19.14).
- The wake of a part on its own points has no core. With strips of two widths on one part (the
  MiniPOC front foil) a collocation point of the narrow strip is nearer to a trailing line than
  the half width of the wide strip; this is the lattice as before.
- The particle wake of 9.3 has its own core size. When it replaces the ring wake near an aft
  foil, its core near that foil must give this rule again (9.3: "near a downstream foil the core
  rule comes from the wake spacing"); the Warp kernel of the ring wake is the twin of item 1.
- Stage 2b after this plan, in this order (19.6 and the carry-over of 19.12 and 19.14): the step
  function and the state record of the reference; the Warp kernels against the reference; the
  particle wake, the conversion and the regularised bound vorticity; the particle-spacing study;
  the flow-step time of the MiniPOC.

### 19.16 Results of the wake core (2026-11-22)

The plan `docs/superpowers/plans/2026-11-22-stage2b-wake-core.md` applied 19.15. The record
`docs/validation/stage2a.md` is made again (`pixi run validate-2a --record`, 1,332 s with 12
processes, load average 5.2 at the start; item 6 again alone with `--items craft --workers 1` for
its step times; `pixi run -e crosscheck crosscheck-ptera`, 336 s). Items 9 and 11 now give each
case with the core (the default, `wake_core` 1) and with `wake_core` 0. A new validation test,
`tests/validation/test_wake_core.py`, is the march check of item 9. The corrections of the plan
found in the run are listed below.

2026-12-04: the test `tests/validation/test_wake_core.py` is deleted (the owner's decision, the test diet). What still holds this: record item 9 of `docs/validation/stage2a.md` (made by `pixi run validate-2a --record --items wake_crossing`). What is no longer checked by a test: the march check of item 9 (no one-step difference of the elevator Fz above 2 % from 0.5 s) by a live march.

**The project code against the prototype of 19.15.** Item 11b, the reference boat captive at 6
m/s with no heave, M strips on the front foil and on the elevator:

| M | 8 | 12 | 16 | 20 | 24 | 32 | 48 | 64 |
|---|---|---|---|---|---|---|---|---|
| Elevator Fz, core (N) | 73.2417 | 74.6394 | 75.2689 | 75.5920 | 75.7795 | 76.0471 | 76.3023 | 76.4484 |
| Difference from 19.15 (N) | +0.0017 | -0.0006 | -0.0011 | +0.0020 | -0.0005 | -0.0029 | +0.0023 | -0.0016 |
| Total My, core (N m) | 9.7666 | 10.4219 | 10.7412 | 10.9087 | 11.0082 | 11.1786 | 11.3591 | 11.4735 |
| Difference from 19.15 (N m) | -0.0034 | +0.0019 | +0.0012 | -0.0013 | -0.0018 | -0.0014 | -0.0009 | +0.0035 |
| Elevator Fz, no core (N) | 103.41 | 55.54 | 55.88 | 62.24 | 68.26 | 81.96 | 78.35 | 76.19 |
| Total My, no core (N m) | +36.75 | -5.92 | -6.27 | -0.87 | +4.35 | +16.45 | +13.18 | +11.25 |

Each value with the core is within 0.0035 N or N m of the prototype (the check of the plan: 0.05).
With no core, M 8 to 32 are equal to the record before (largest relative difference 0); M 48 and
64 are new in the record: 78.35 N and 76.19 N against 78.4 N and 76.2 N of 19.15 (My 13.18 and
11.25 N m against 13.2 and 11.3 N m). The front foil Fz goes from
-589.61 N to -597.68 N with the core (-589.19 N to -597.68 N with no core).

With the elevator at 16 strips and the front foil at 12, 14, 16, 18 and 20 strips, the elevator Fz
is 74.82, 75.11, 75.27, 75.49 and 75.40 N with the core, and 65.81, 69.34, 55.88, 61.52 and 57.27
N with no core (new in the record; 19.14 gave the values with no core as "not in the record", and
they agree). The largest deviation from the mean of the five is 0.53 % with the core (11.9 % with
no core). The tolerance of the plan for this, 1.5 %, has no source. The prototype gave 74.81 N to
75.92 N for 10 to 40 strips on the front foil; the record has 12 to 20 strips only.

Item 9, the reference boat in heave `Sine(0.1, 0.3, 2 Hz)` at 6 m/s, from 0.5 s: the largest
one-step difference of the elevator Fz is 0.374 N (prototype 0.38 N) on an amplitude of 158.74 N
(prototype 158.8 N), and no step is above 2 % of the amplitude. With no core it is 71.50 N on
152.97 N at 14 of 201 steps, equal to the record before. The limit of 2 % is the record measure of
19.10, and the limit of 1 N of the march check is a limit of the plan; neither has a source. The
prototype values with 32 strips (15.69 N to 0.42 N) and for `delta_v` 0.25 to 2.0 are not in the
record.

Item 11a, the MiniPOC with the core: total My 68.9175, 67.9634, 67.4498, 67.0358 N m at strips 1,
2, 4 and 8 times finer (prototype 68.92, 67.96, 67.45, 67.04; largest difference 0.0042 N m). With
no core the four values are equal to the record before (largest relative difference 0); so is the
kitefoil with no core.

**The kitefoil.** Fx, Fz and My of the total wrench of the kitefoil (items 6 and 11a) are equal to
the record before to more than 6 digits (2.8794 N, -206.1083 N, 19.8046 N m), and its values with
no core are equal to the record before to 10 digits. Its side components move by about 1e-6 N
with the core (correction 4). The page gives the change of each craft with no core as a computed
sentence (the largest over the factors): on the kitefoil Fx, Fz and My differ by at most 4e-7 %,
Fy by at most 1.2e-6 N, Mx and Mz by at most 7.1e-7 N m; on the MiniPOC by at most 2.4 %, 4.5e-6
N and 3.4e-6 N m.

**Bands as measured.** All bands are in `pixi run test-validation` (20 tests: the 19 bands and the
march check); all pass and no band has a mark. Each band case is one lifting part, and a call with
one part value takes the kernel path with no core (`kernels._core_inputs` gives None), so the
band values are the values of 19.14 bit for bit. The record items of the same wings (1 to 5 and
10) and the cross-check (item 7) are equal to the record before with a largest relative difference
of 0.

**The record before and after** (before: the record of `main` at `0f1d541`; after: this plan).
Items 1, 2, 3, 4, 5, 7 and 10 are equal.

- Item 6, saved craft, captive at 2 degrees: MiniPOC total My 67.96 to 68.92 N m, total Fz
  -1,556.88 N to -1,555.73 N, Fx 19.19 to 19.20 N; elevators -11.147 N to -11.151 N each; rudder
  Fz -0.756 N to -0.176 N (strips 8 times finer: +0.085 N, not in the record), rudder side force
  48.28 N to 48.49 N; front foil Fz -1,514.660 N to -1,514.663 N; strut side force 25.024 N to
  25.025 N. Kitefoil: see above. Step time (1 worker): MiniPOC 87.8 to 92.7 ms (+5.6 %), kitefoil
  79.1 to 78.6 ms (load average 4.8 before, 6.3 after).
- Item 8, reference boat, surge 6 m/s and heave 0.1 m/s: captive elevator Fz 46.89 N to 47.15 N,
  total My -17.82 N m to -17.59 N m, total Fz -679.84 N to -679.57 N. Settled march against captive
  (elevator Fz, total My, total Fz): default wake +1.09 %, -2.53 %, -0.20 % to +1.12 %, -2.65 %,
  -0.20 %; 8 m -0.21 %, +0.59 %, +0.03 % to -0.17 %, +0.51 %, +0.03 %; 2 lattice spans +5.49 %,
  -12.93 %, -0.69 % to +5.50 %, -13.19 %, -0.69 %.
- Item 9: above. The front foil amplitude is 368.76 N to 368.81 N (largest one-step difference
  0.73 N). With the short wake (0.5 m, it does not reach the elevator) the elevator amplitude
  changes by a relative 2.9e-9 (134.72 N): the core acts there at points of other parts (the
  pairs are not traced).
- Item 11: 11a has a block of the MiniPOC with `wake_core` 0, and a computed sentence on the
  change of each craft with no core. With the core the MiniPOC differences between successive
  meshes have one sign and fall for Fx, the drag and My (ratios 1.2 to 4.4) and not for Fz; with
  no core only the drag is in order (as 19.14). The saved plan is +3.02 % in My from the value
  extrapolated with an assumed order of 2 (+2.8 % from the strips 8 times finer), and its induced
  drag is 6.0 % below the strips 8 times finer. 11b has M 48 and 64, the values with no core and
  the table of the front foil counts.

**Step times and the cost of the core.** On the development machine (not in the record): a march
of the reference boat of 100 steps (139 rings, 3,239 wake rings at step 99) takes 9.2 s with no
core; with the core 13.87 s with the kernel of the second task of the plan and 10.85 s with the
final kernel (+18 %). At step 99 the call of the loads takes 111.1 ms with no core and 130.5 ms
with the core (166.9 ms before the change below); the right side 54.3 ms and 63.9 ms (81.1 ms). A
march of one rectangular wing (8 x 16, 150 steps) takes 8.77 s with `wake_core` 0 and 8.85 s with
1 (10.93 s before the change): one part pays nothing for the core. `pixi run test` takes 70 s
(74.9 s after the second task of the plan).

**Corrections of the plan found in the run.**

1. The cost of the core (a ruling after the review of the second task, before the record): (a) a
   call whose point parts and ring parts hold one value only takes the kernel path with no core,
   so a case of one part pays nothing; (b) the kernel makes the mask of the pairs in a core from
   the (Q, 4) radii by broadcast, with no (P, Q, 4) radius array, tests the parts and the cut-off
   only on the pairs that pass the distance test, and reads the inside pairs through one flat
   index. No float changed: `induced_velocity`, `ring_velocity` and `segment_velocity` are
   `np.array_equal` to the kernel before the change in 57 cases (random cores on many pairs, two
   to four part values, negative and zero radii, points at corners and on segments, two chunks of
   points and up to 200 chunks of rings), and so are `part_wrench` and `gamma` of a 40-step march
   of the reference boat with the core.
2. The four minor points of the review of the first task, fixed in the second task: a negative
   radius gives no core (it acted as its absolute value); `straight_wake_core` and
   `march_wake_core` refuse a `strip_part` of a wrong shape; one more exactness test (radii above
   0 and below each distance to a line give the floats of no core); the error text names each
   core input that is not given.
3. The minor points of the review of the second task: the test of a march with steps of no forward
   motion now checks item 6 of 19.15 (the radii that the right side of each step gets have no core
   on the leading segment of row 0, also in the four steps that shed no row; the test fails when
   that segment gets a core of 0.015 m); the helper of the tests is the reference boat with four
   lifting parts and has that name; the march uses the value that the check of `wake_core` gives.
4. The reason of 19.15 for the kitefoil ("no change (the stabiliser is not near the wake of the
   wing)") is incomplete; the prototype compared printed digits only. The mast is a lifting part,
   and the trailing line of its foot (strip 81.6 mm wide, core radius 40.8 mm) passes 20.6 mm to
   22.6 mm from the 8 central collocation points of the front wing and 38.2 mm to 39.4 mm from 6
   central points of the stabiliser. In the loads, segment middles of the front wing (3.3 mm to
   21.9 mm) and of the stabiliser are near the same line, and segment middles of the mast are
   11.4 mm to 14.4 mm from trailing lines of the wake of the front wing (core radius 21.8 mm). In
   all 49 pairs are in a core (mesh geometry, not in the record). This is the rule of 19.15, items
   2 to 4, at work, not a fault. The circulation of the mast is nearly zero (side force -0.24 N),
   so the side components move by about 1e-6 N: total Fy -0.2352413 N to -0.2352401 N, total Mx by
   7e-7 N m; the mast Fz (-6.72e-6 N to -7.42e-6 N) and My (1.5e-7 to 7.9e-8 N m) are at the level
   of round-off of a symmetric load. The check of the plan is read as: Fx, Fz and My of the total
   wrench are equal to the record before to 6 digits (it holds). No code, tolerance or setting
   was changed.
5. Item 11a (not in the plan text): the kitefoil also runs with `wake_core` 0, so that the page
   can say how much it changes from a computed comparison; it has no block in the table.
6. Item 11b (not in the plan text): the table of the front foil counts takes its column 16 from the
   case M = 16 (the same mesh), and the elevator Fz and total My are given with two decimals.
7. The core at the load points. 19.15 item 3 gives the core at the middles of the bound segments
   (the loads) as a part of the rule of the source. The source (`walree1999` §5.2) names control
   points only ("When a control point is positioned within a distance ..."). The same core at the
   middles of the bound segments is a choice of this design with no source; reason: the loads use
   the velocity field of the flow condition. No code changed; the docstrings of `loads` and
   `hs.Lattice` and README say so. Reference boat captive at 6 m/s, elevator at 16 strips, front
   foil at 12, 14, 16, 18 and 20 strips (not in the record): with the core at the collocation
   points only, elevator Fz 74.86, 75.18, 75.29, 75.73, 75.43 N and Fx 1.36, 1.46, 1.08, 1.24,
   1.12 N; with the core at the two places (the code), Fz 74.82, 75.11, 75.27, 75.49, 75.40 N and
   Fx 1.61, 1.63, 1.63, 1.64, 1.64 N. The core at the collocation points gives the order of Fz;
   the core at the load points gives the order of Fx (spread 30 % to 2 %). A test pins the core
   at the load points (the elevator Fx of the captive test, the loads with two parts against an
   independent sum, and the radii that the loads of each march step get).
8. Item 7 of the page said "our segments have no core, only a cut-off".
   `scripts/crosscheck_ptera.py` now says that in this case no segment of ours has a core (one
   lifting part: the wake core acts at points of other parts only); the cross-check was run
   again, and each number of item 7 is equal to the record before.

**What stays open** (the list of 19.15, with what the run adds).

- The core is a model of the interaction, not of the flow (`walree1999` §5.2: the potential does
  not satisfy the Laplace equation in a core, and in reality the wake sheet cannot pass through
  the aft foil). The run adds nothing.
- The core at the middles of the bound segments (the loads) is a choice of this design with no
  source (correction 7). A choice that waits for Denis.
- The elevator load of the reference boat still moves by 4.4 % from 8 to 64 strips (73.24 N to
  76.45 N) and by 1.6 % from 16 to 64; the record shows it monotonic in M, and 0.53 % from the
  mean over 12 to 20 strips on the front foil. The trailing lines of the two foils are not put in
  line (`walree1999` §2.5).
- The first rows of the wake give a step when they reach the elevator: in the case of item 9,
  steps of up to 18.6 N from 0.100 s to 0.140 s (18.605 N at 0.120 s), the same with the core and
  with `wake_core` 0 (not in the record; the wake reaches the elevator at 0.117 s and the measure
  of item 9 starts at 0.5 s). The step is equal to 6 decimals in the two runs, so the core does
  not change it (the distance from the first wake rows to the elevator points is not measured).
  `walree1999` §5.2 finds the same "discontinuity" on entry of the aft foil
  into the wake sheet, and says that it "can be easily avoided in the time domain by keeping the
  hydrofoil craft captive for a brief period after the start of the simulation".
- The MiniPOC elevators see the wake of the front foil with 4 of its strips: their load at the
  saved plan is -11.15 N (record item 6) and -12.62 N with strips 8 times finer (not in the
  record), 12 % below. The core does not change the load at the saved plan. The two outer
  trailing lines of the front foil on each side (y 509.0 mm and 515.8 mm) are at the 6.8 mm end
  strip, so 19.15 item 5 (the smaller element) gives them a core radius of 3.4 mm; they carry
  the tip circulation and pass 13 mm below the outer end of each elevator (span to 522.4 mm),
  and no elevator point is in their core. At the saved plan, elevator Fz and total My: -11.15 N
  and 68.92 N m with the rule (record items 6 and 11a); -12.17 N and 67.26 N m with one radius
  from the larger element (not in the record). With strips 8 times finer: -12.62 N (not in the
  record) and 67.04 N m (record item 11a), the same with the two radius rules. "The larger
  element" has no source and was measured on one craft only.
  The question for the next plan, not answered here: item 5 at a short end strip, or the end
  strip rule of 19.13 item 4, or a finer front foil (with the step time of the stage 2b engine).
- The rudder side force of the MiniPOC is not converged at the saved plan: 48.49 N with the core
  (record item 6), 38.80 N with strips 8 times finer, with and without the core (not in the record).
  At strips 4 times finer (not in the record) the core moves it from 43.10 N to 40.50 N, and the
  pairs that are not at a junction give this change (40.50 N with those pairs only, 43.10 N with the
  junction pairs only): the wake of the front strut and of the front foil is a part of it at that
  mesh. The junction and the strut rule (19.14) are not measured apart. This corrects the words "not
  the wake" of 19.15 for this load.
- Bound segments have no core, but the core also acts at a junction, in two directions: the wake
  line of a strut at its junction with a foil is inside the core of the foil points near the
  junction, and the wake line of the foil is inside the core of the strut points near it. So the
  core changes the loads there when the strut carries load. 19.15 did not look at this, and the
  junction has no model (19.14). On the kitefoil the mast carries almost no load (correction 4).
  On the MiniPOC at the saved plan (not in the record, the core on chosen pairs of parts):
  - elevator points in the core of the wake of the rudder foot (12 matrix pairs and 26 load pairs
    on each side): rudder Fz -0.756 N to -0.708 N, side force 48.28 N to 48.26 N;
  - rudder segment middles in the core of the wake of the elevator (4 pairs on each side, the
    nearest 0.17 mm from the trailing line of the elevator at the junction station, median 0.55
    mm, core radius 9.2 mm): rudder Fz -0.756 N to -0.225 N, total My 67.96 N m to 68.82 N m,
    that is 0.86 N m of the 0.96 N m that the core adds to the total My;
  - front foil points in the core of the wake of each front strut foot (8 matrix pairs on each
    side): the total Fz changes by 0.0004 N.
  What the record shows, item 6 before (no core) and after (core): front strut side force 25.024 N
  to 25.025 N and Fz -9.207 N to -9.206 N; rudder side force 48.28 N to 48.49 N, Fz -0.756 N to
  -0.176 N, My -0.305 N m to +0.167 N m. The side force change comes from pairs that are not at a
  junction (48.51 N with those pairs only, 48.26 N with the junction pairs only; not in the
  record). Item 11a gives the total only: with the core minus with no core, Fz +1.15, +2.06,
  +1.28, +0.08 N and My +0.96, +1.65, +0.96, +0.07 N m at strips 1, 2, 4 and 8 times finer.
  With a strut that carries load the change is not small. The record has no case with leeway.
  Reference boat captive at surge 6 m/s and sway 0.5 m/s (not in the record; the front strut
  carries about 330 N): front foil Fz -707.1 N with `wake_core` 0 and -678.1 N with the core; with
  64 strips on the foils and the struts 8 times finer, -681.2 N and -672.8 N (the sequences in the
  strip count are not monotonic, so these do not prove the right value). With no sway the front
  foil Fz is -596.0 N with `wake_core` 0 and -595.7 N with the core (record item 11b, M 16). Its
  change with the sway is even and goes as the square of the sway: -7.4, -28.0, -111.1 and -457.7
  N at 0.125, 0.25, 0.5 and 1.0 m/s with `wake_core` 0 (the same at -0.5 m/s), and -5.1, -20.6,
  -82.4 and -331.2 N with the core. At 0.5 m/s this is 18.6 % more lift with `wake_core` 0 and
  13.8 % with the core; on the finer mesh (-597.7 N with no sway) it is 14.0 % and 12.6 %. A lone
  flat plate in the same solver (aspect ratio 6, 4 x 16 rings, incidence 4 degrees; not in the
  record) also changes as the square of the sway, but by 0.06 % at 0.5 m/s, and to less lift. So
  the form of the change is not a fault; its size is the question. One part of it is a mesh
  error: the default plan with `wake_core` 0 is 3.8 % above the finer mesh, and 0.8 % with the
  core. For the 13 % to 14 % that stay on the finer mesh, it is not known if they are the
  potential flow of a strut with load on a foil, or an error of the junction, which has no model
  (19.14). No source was read for this case and no measure separates the two.
- The wake of a part on its own points has no core (the MiniPOC front foil, strips of 6.8 mm and
  64.9 mm). The run adds nothing.
- The result depends on how a foil is cut into parts, because the core acts between two parts only
  (item 3). A rectangular foil (span 0.8 m, chord 0.12 m, 16 strips, `tip_inset` 0, with a small aft
  foil 0.3 m below it, far from its wake; not in the record) as one part: Fz -609.88 N. Cut at the
  centre into two parts: 8 + 8 strips, -609.88 N with `wake_core` 0 and -610.00 N with the core; 8 +
  12 strips, -606.70 N and -604.31 N; 8 + 16 strips, -605.00 N and -602.87 N. With `tip_inset` 0.25
  the core changes these by less than 0.01 N. This is also the mechanism at a junction (above).
- The particle wake of 9.3 has its own core size; near an aft foil it must give this rule again.
  The Warp kernel of the ring wake is the twin of item 1 of 19.15, with the mask of correction 1.
- Stage 2b after this plan, in this order (19.6 and the carry-over of 19.12 and 19.14): the step
  function and the state record of the reference; the Warp kernels against the reference; the
  particle wake, the conversion and the regularised bound vorticity; the particle-spacing study;
  the flow-step time of the MiniPOC. A record case with leeway (struts that carry load) and the
  junction model come before a free flight with leeway is read as a result.

### 19.17 Decisions of 2026-11-23: the open items of 19.16 (Denis: "ok do open items")

Each open item of 19.16 was measured before a rule was written. The measures are prototypes
(scripts in `~/claude-scratch/2026-11-22/open-items/`, the project code with patches of the
script; not in the record). The plan `docs/superpowers/plans/2026-11-23-junction-loads.md` puts
the rules in the code and the numbers in the record. This section is the specification of that
plan. Three rules are new (A, B and C); rule C has no source.

**What was measured.**

1. *The leeway case is a force between the strut and the foil.* Reference boat captive at surge
   6 m/s, with and without a sway of 0.5 m/s, the code of 19.16:

   | Mesh | Front foil dFz (N) | Front strut Fz (N) | Sum of the two, change (N) |
   |---|---|---|---|
   | Default plan (M 16) | -82.43 | +70.89 | -11.54 |
   | M 64, struts 8 times finer | -75.10 | +62.96 | -12.14 |

   The strut is a vertical lattice: the pressure force of a thin vertical surface has no
   vertical component. All of its +70.89 N comes from the velocity that the bound rings of the
   foil induce at the middles of the foot segments of the strut; the foil gets -76.85 N from
   the bound rings of the strut. The foot segments of the strut are 0.99 mm to 2.2 mm from the
   chordwise segments of the foil at the junction station (the strut ends at z = 0.444 m, the
   mean surface of the foil is at 0.445 m to 0.451 m). The two segment sets are one physical
   line (the junction); the lattice has them as two lines, and the force of each on the other
   goes as 1 / distance. So the "13 % to 14 %" of 19.16 is not a lift of the craft: it is this
   pair of forces.
2. *A flat T-foil as the reference.* Foil: span 0.8 m, chord 0.1 m, NACA 0012, 16 strips, 4
   chordwise rings, at z = 0.45 m. Strut: same chord and leading edge, 4 chordwise rings, 8
   strips (rules A and B below), from z = 0 to the foil. Surge 6 m/s, heave 0.2 m/s, sway 0.5
   m/s. With no gap the foot segments are on the junction segments of the foil, and the
   lattice gives no velocity from one on the other (the cut-off of a point on a line): this
   case needs no rule and is the reference.

   | Case | Foil dFz with sway (N) | Strut Fz (N) | Sum Fz (N) |
   |---|---|---|---|
   | No gap, code | -6.490 | -0.026 | -231.403 |
   | Gap 2 mm, code | -56.326 | +49.963 | -231.251 |
   | Gap 2 mm, rule C | -6.692 | +0.291 | -231.289 |

   With a gap of 1 mm and 5 mm the code gives a strut Fz of +104.4 N and +17.2 N: the split
   goes as 1 / gap, and the sum does not move (-6.44 N and -6.12 N of change with the sway
   against -6.52 N). The sum is right in the code; the split between the parts is wrong.
3. *The aft T of the reference boat has no gap* (the rudder ends in the plane of the flat
   elevator, with the same chordwise nodes): rudder Fz 0.13 N with the sway. It agrees with 2.
4. *The side force of a strut against its strip count.* Reference boat, sway 0.5 m/s, front
   strut Fy with 4, 7, 14 and 27 strips (loads with rule C): -325.6, -317.7, -310.5, -305.4 N
   with no free tip width (the rule of 19.11, item 1a), and -301.9, -304.2, -303.7, -301.8 N
   with a free tip width of 0.25 at the top end only. The top end of a strut is a free tip in this solver (no
   free surface). The foot stays with no inset, so the gate `junction_clearance` sees it.
5. *The MiniPOC rudder side force is the strip count of the rudder.* Saved plan, one group of
   parts 8 times finer and the others as saved: rudders finer 48.4 N to 40.4 N; front foil
   finer 46.9 N; struts finer 47.6 N; elevators finer 48.4 N. The rudder has 3 strips at the
   saved plan (`least_strips` 1 for a strut, a ruling of 19.13 with no source). With rules A
   and B (8 strips): 39.71 N; all parts 8 times finer: 38.5 N to 38.8 N.
6. *The MiniPOC elevator load is the strip count of the front foil.* Elevator Fz -11.15 N at
   the saved plan; front foil 2, 4 and 8 times finer (the others as saved): -11.21, -12.31,
   -12.37 N; elevators 8 times finer: -11.47 N; all 8 times finer: -12.62 N. The elevators are
   in the wake of 4 strips of the front foil.
7. *The entry step* (an estimate from the heave law of item 9, not a measure): when the first
   wake row reaches the elevator (0.117 s) the body has moved 33 mm in heave, so the start
   vortex passes about 33 mm from the elevator plane. The core radius of that line is 15 mm
   (half of `U dt`). The step is the start vortex of an impulsive start outside its core.
8. *Sources.* `walree1999` eq. 2.65 to 2.67 and 4.63 to 4.65 give the Kutta-Joukowski force
   on the bound vortex of each element with the velocity at its centre; "regularized" in eq.
   2.66 is in the steady method, before the core of §5.2, and reads as the removal of the
   self-induced velocity. No text says that the core of §5.2 is used at the bound vortex
   positions. `willis2006` §4.1: a wake that does not align with the body "will act as a
   strong vortex". `ortega2010` §5.3 and §6.2 use no matching panels at a wing-body junction
   of a panel method. No source in the corpus gives a rule for the force at a junction of two
   lattices.

**Rule A: the free tip width is at free ends only** (the mesh; replaces 19.11 item 1a).
An end of a part is a junction end when its end section station touches a section station of
another lifting part (the distance rule of `hydrosandbox.mesh.junctions` with
`JUNCTION_FRACTION` times the chord of the end section). A junction end gets no free tip
width and no short end rule. Each other end is a free tip and gets `tip_inset` strip widths
(`walree1999` §2.5, after Hough 1976). `MeshPlan.for_vessel` gives `tip_inset` 0.25 to each
part, strut or foil.

**Rule B: a strut gets `least_strips` 8** from `MeshPlan.for_vessel` (was 1). Reason:
`walree1999` §3.2 asks for M = 16 across the span of a foil; a strut that stands on a foil is
one half of a foil with its image in that foil. The reading "one half" is of this design. A
plan document written before keeps its value.

**Rule C: the junction core of the loads** (no source; the reference is the flat T of 2).

1. At the middle of a bound segment (a load point), a bound segment of a ring of *another*
   lifting part has the solid-body core of 19.15 item 1. The segments of the same part, and
   all segments at the collocation points, have no such core: the circulation does not change.
2. Radius of a segment of a bound ring: `delta_v / 2` times the size of the ring across the
   segment (the mean length of its two neighbour segments in the ring). A line that two rings
   of one part share takes the smaller of the two values (19.15 item 5). The aft segment of a
   trailing-edge ring gets 0: it cancels with the leading segment of the first wake row, which
   has no core (19.15 item 6).
3. The radius of a pair is the smaller of the radius of the segment that induces and the
   radius of the segment at whose middle the velocity is taken. Reason: the two forces of a
   pair are then reduced by the same rule, and their sum, which the code has right, stays.
   With the radius of the inducing segment only, the sum of a flat T with a gap of 2 mm moves
   by 0.18 N at 16 strips and by 3.9 N at 64 strips (the strut plan of before); with the pair
   radius it moves by 0.04 N and 0.27 N.
4. `delta_v` is `hs.Lattice.wake_core` (one setting for the wake core and the junction core;
   0: neither, the solver of before). A case of one lifting part has no pair and keeps its
   values bit for bit.
5. The wake core of 19.15 does not change (the radius of the wake segment only).

**The other items of 19.16: no rule, with the reason.**

- The core at the load points (19.16, correction 7) stays, and rule C extends it. No source
  was found (measure 8). It is a choice of this design.
- Item 5 of 19.15 (a shared line takes the smaller element) now has a reason from the source:
  `walree1999` §5.2 says that points at the centre of a wake element "remain unaffected by the
  procedure". The centre of the narrow element is at half its width from the line, so only
  the smaller radius keeps it outside the core. "The larger element" (19.16) is not taken.
- The MiniPOC elevator load (measure 6) is a mesh result: the remedy is a larger
  `least_strips` on the front foil (4 times: 372 rings). The default does not change.
- The elevator load of the reference boat against the strip count (1.6 % from 16 to 64 strips)
  is ordinary convergence of a small difference; the trailing lines are not put in line.
- The entry step (measure 7) is the start of the run. The remedy of the source is a captive
  period after the start; it goes to the plan of the step function (a free flight starts
  after a captive period, `walree1999` §5.2).
- The result of a foil cut into parts (0.02 % to 0.4 %) stays a known limit: cut a foil only
  where the strips of the two parts have one width.
- The core as a model of the interaction, and no core for the wake of a part on its own
  points: no change.

**Expected numbers** (prototype of rules A, B and C; the plan checks the project code against
them within 0.05 N or N m). Rings: reference boat 160 (was 139), MiniPOC 216 (was 172),
kitefoil 195.

- Reference boat, surge 6 m/s, no sway: front foil Fz -595.689 N, elevator Fz 75.269 N, total
  My 10.741 N m (the values of 19.16: a strut in the plane of symmetry carries no load).
- Reference boat, sway 0.5 m/s: front foil Fz -601.695 N (change -6.006 N), front strut Fy
  -305.264 N and Fz +0.223 N (the code before rule C: +70.859 N), rudder Fy -192.912 N,
  elevator Fz 79.703 N, total Fy -499.651 N, total Fz -521.737 N, total Mz 178.508 N m.
- MiniPOC, item 6: total Fx 18.434 N, Fz -1,552.905 N, My 68.670 N m; rudder side force 39.713
  N (was 48.49 N), front strut side force 21.664 N (was 25.02 N), elevator Fz -11.292 N.
- Kitefoil, item 6: total Fx 2.8794 N, Fz -206.1083 N, My 19.8046 N m (no change); total Fy
  -0.2195 N (was -0.2352 N: the mast now has a free tip width at its two ends).

**What will stay open.**

- Rule C needs a gap that is small against the core radius: the part of the pair force that
  stays goes as (gap / radius) squared. Flat T, gap 2 mm: strut Fz 0.29 N at the default plan
  (radius 24 mm), 1.4 N with strips 2 times finer and 4.4 N with strips 4 times finer. The
  remedy is in the mesh (the foot of a strut put on the mean surface of the foil); it is not
  in this plan. It goes with the junction gate that measures from the definition (19.12).
- Rule C also acts on pairs that are not at the junction line when the rings are small: on
  the flat T with no gap it changes nothing at 16 and 32 strips (0.06 N and 0.04 N) and moves
  the sum by 0.63 N at 64 strips (-6.76 N to -6.13 N of change with the sway).
- The change of the lift of a T-foil with the sway (-6.5 N on 225 N for the flat T) is a
  second-order effect that converges slowly in the strip count when the strut chord is not
  the foil chord (-4.1, -3.4, -1.8 N at 16, 32, 64 strips). No reference value is known.
- The MiniPOC elevators (12 % low) and the entry step, as above.

### 19.18 Results of the open items of 19.16 (2026-11-23)

The plan `docs/superpowers/plans/2026-11-23-junction-loads.md` applied 19.17 in three tasks:
rules A and B (the mesh, `4872084`), rule C (the loads, `eea297e`), and the record with a new
item 12 (this section). The record `docs/validation/stage2a.md` is made again (`pixi run
validate-2a --record`, 1,435 s with 12 processes; load average 1.1 at the start, about 110
during the run from the BLAS threads of the 12 processes; item 6 again alone with `--items craft
--workers 1`; `pixi run -e crosscheck crosscheck-ptera`, 244 s). Item 12, the junction of a strut
and a foil: 12a T-foils with no sway and with a sway of 0.5 m/s (the flat T of 19.17 with gaps
of 0, 1 and 2 mm; the shape "unequal" and the flat T with the strut at five more places along x,
each with gaps of 0 and 2 mm: correction 7), 12b
the reference boat captive at surge 6 m/s with a sway of 0, 0.25 and 0.5 m/s at the default
plan and at a fine plan (`least_strips` 64 on the two foils, 32 on the two struts), 12c the
side force of the two struts at a sway of 0.5 m/s against `least_strips` 4, 8, 16 and
32 on the struts. Each case of 12a and 12b has three variants: "rule C" (`wake_core` 1, the
default), "no junction core" (the wake core and the loads at `junction_core` 0, which is the
code before rule C; there is no public setting for it, so the record script calls
`captive_solve` of `hydrosandbox.sim.simulator`, the solve of `Simulator.captive`, with
`junction_core` 0) and "`wake_core` 0" (neither core). Item 12 also records the z of each strut
foot, the z range of the foil segments on the junction line, the x of the chordwise nodes of the
two lines and the radii of rule C, so that the page computes the gap, the node offset and the
pair radius. A new validation file,
`tests/validation/test_junction.py`, has the flat T with a gap of 2 mm and the strut side force
of rule B (the two passed on the code of `eea297e` before the record was made), and the sum of
the "unequal" T (correction 7). The corrections of the plan found in the run are listed below.

**The project code against the expected numbers of 19.17.** Each value is in the record (item
12 or 6); a script compares them (`~/claude-scratch/2026-11-23/junction-loads/check_expected.py`;
the other scripts of this section are in the same folder):

| Value | 19.17 | Record | Difference |
|---|---|---|---|
| Flat T, no gap, no junction core: foil Fz change with the sway (N) | -6.490 | -6.4899 | +0.0001 |
| Flat T, no gap, no junction core: strut Fz; sum Fz (N) | -0.026; -231.403 | -0.0258; -231.4034 | +0.0002; -0.0004 |
| Flat T, 1 mm, no junction core: strut Fz (N) | +104.4 | +104.4342 | +0.0342 |
| Flat T, 1 mm, no junction core: change of the sum Fz (N) | -6.44 | -6.4405 | -0.0005 |
| Flat T, 2 mm, no junction core: foil Fz change; strut Fz; sum Fz (N) | -56.326; +49.963; -231.251 | -56.3261; +49.9631; -231.2507 | -0.0001; +0.0001; +0.0003 |
| Flat T, 2 mm, rule C: foil Fz change; strut Fz; sum Fz (N) | -6.692; +0.291; -231.289 | -6.6921; +0.2905; -231.2893 | -0.0001; -0.0005; -0.0003 |
| Boat, no sway: front foil Fz; elevator Fz (N); total My (N m) | -595.689; 75.269; 10.741 | -595.6891; 75.2689; 10.7412 | -0.0001; -0.0001; +0.0002 |
| Boat, sway 0.5: front foil Fz; its change (N) | -601.695; -6.006 | -601.6952; -6.0061 | -0.0002; -0.0001 |
| Boat, sway 0.5: front strut Fy; Fz; Fz with no junction core (N) | -305.264; +0.223; +70.859 | -305.2636; +0.2229; +70.8589 | +0.0004; -0.0001; -0.0001 |
| Boat, sway 0.5: rudder Fy; elevator Fz (N) | -192.912; 79.703 | -192.9123; 79.7026 | -0.0003; -0.0004 |
| Boat, sway 0.5: total Fy; Fz (N); Mz (N m) | -499.651; -521.737; 178.508 | -499.6511; -521.7366; 178.5077 | -0.0001; +0.0004; -0.0003 |
| MiniPOC, item 6: total Fx; Fz (N); My (N m) | 18.434; -1,552.905; 68.670 | 18.4344; -1,552.9048; 68.6702 | +0.0004; +0.0002; +0.0002 |
| MiniPOC, item 6: rudder side force; front strut side force; elevator Fz (N) | 39.713; 21.664; -11.292 | 39.7135; 21.6631; -11.2921 | +0.0005; -0.0009; -0.0001 |
| Kitefoil, item 6: total Fx; Fy; Fz (N); My (N m) | 2.8794; -0.2195; -206.1083; 19.8046 | 2.8794; -0.2195; -206.1083; 19.8046 | 0.0000 |
| Rings: reference boat; MiniPOC; kitefoil | 160; 216; 195 | 160; 216; 195 | 0 |

The largest difference is 0.034 N, on a value that 19.17 gives to one decimal; each other is
below 0.001 N or N m (the limit of the plan: 0.05). 19.17 gives the strut Fz of 5 mm (+17.2 N)
and the values of measure 1 (the mesh of 19.16); the record does not have these cases.

**What item 12 shows in addition** (record item 12; the page computes each sentence).

- Flat T: with rule C the strut Fz at the sway is +0.139 N at 1 mm and +0.290 N at 2 mm; the
  change of the foil Fz differs from that of no gap by -0.079 N and -0.143 N. The sum Fz with the
  sway differs between rule C and no junction core by at most 0.059 N over the three gaps; with
  `wake_core` 0 by at most 0.599 N from rule C. The pair radius is 24.24 mm; the part of the
  strut Fz of no junction core that stays with rule C (each less the value of no gap) is 0.00158
  and 0.00633, and (gap / radius) squared is 0.00170 and 0.00681.
- Reference boat: the front strut ends at z = 0.444 m and the middles of the front foil
  segments on the junction line are at z = 0.4450 m to 0.4486 m (1.00 mm to 4.60 mm; over the
  full root chord). The rudder foot and the elevator junction line are both at z = 0.4500 m.
  The pair radius at the front junction is 24.26 mm (default) and 6.21 mm (fine). With no sway
  rule C and no junction core differ by at most 4e-9 N or N m in the wrench of a part. At the
  sway of 0.5 m/s the change of the front foil Fz, of the front strut Fz and of their sum is
  -6.006, +0.223 and -5.783 N with rule C, -83.726, +70.859 and -12.867 N with no junction
  core, -99.573, +73.409 and -26.164 N with `wake_core` 0 (default plan); -16.037, +3.796 and
  -12.241 N, -75.458, +58.629 and -16.829 N, -77.736, +58.629 and -19.107 N (fine plan). So
  the change of the sum moves by 7.084 N (default) and 4.588 N (fine) between rule C and no
  junction core, against at most 0.059 N on the flat T.
- The T shapes and the places of the strut (12a, correction 7). "Unequal": foil chord 0.14 m,
  strut chord 0.10 m with its leading edge 10 mm aft (the chords and the strut place of the
  front junction of the reference boat, with no camber, no taper and the foil leading edge at x
  = 0). The places: the flat T with the strut leading edge at x = +10, 0 (the flat T), -5, -10,
  -12.5 and -25 mm. The two parts have rings of 25 mm along the chord, so the chordwise nodes of
  the strut foot are in line with the nodes of the foil junction line at 0 and -25 mm (node
  offset 0) and 5, 10 or 12.5 mm out of line at the other places. This is for the inner nodes
  (x = -6.25, -31.25, -56.25 and -81.25 mm on the foil): the last bound segment of each line
  ends at the trailing edge (-100 mm), which is not on this grid. The change of the sum Fz with
  the sway, rule C | no junction core, no gap: +10 mm -7.214 | -9.924 N; 0 -6.574 | -6.516 N;
  -5 mm -6.273 | -5.015 N; -10 mm -5.952 | -3.657 N; -12.5 mm -5.785 | -6.136 N; -25 mm -4.791 |
  -4.699 N. Gap 2 mm, rule C: -7.025, -6.402, -6.060, -5.689, -5.502, -4.518 N; no junction
  core: -9.847, -6.363, -5.101, -2.117, +3.328, -0.211 N. Unequal: no gap -5.930 | -5.851 N,
  2 mm -5.937 | -9.573 N.
- The reading of these values (of this design; the final review measured the places and read
  the geometry, not each pair of segments):
  - With no gap the two junction lines are one line: a load point of one is on the line of the
    segments of the other, and the kernel gives zero. So the error with no gap is not a force
    pair of the junction lines.
  - The error of the code before rule C comes from the bound segments of the other part that
    end on the junction line: the spanwise segments of the strut foot strip, and the leading
    segments of the two foil strips at the junction. When the nodes are not in line, such a
    segment ends near a load point (2.5 mm for 10 mm out of line; 0.625 mm at the last
    segment of the line, which ends at the trailing edge). When they are in line, it ends
    12.5 mm from the load point, which is the pair radius of these segments, so rule C does not
    change them there (9.375 mm at the last segment, which is inside the radius; the two
    variants differ by 0.058 N and 0.092 N at the two places in line). With no junction core the change of the sum with no gap is a
    saw tooth with the period of one ring (25 mm) against the place of the strut (-9.924 N to
    -3.657 N); with rule C it is smooth (-7.214 N to -4.791 N). The two agree where the nodes
    are in line (within 0.092 N) and differ by 0.351 N to 2.710 N where they are not.
  - The strut foot aft of the foil trailing edge is not the cause: at +10 mm the foot is ahead
    of the foil leading edge and the difference is 2.710 N; at -25 mm the foot is 25 mm aft of
    the foil trailing edge and the difference is 0.092 N.
  - `walree1999` §5.2 names the effect for a point near a lattice: "Some waviness is present
    in the induced velocity for distances smaller than the dimension of the vortex elements in
    the lattice" (Fig. 5.21c). It is the source of the effect, not of rule C.
  - With a gap there is in addition the false force pair that goes as 1 / gap (19.17, measure
    1). With a gap of 2 mm the change of the sum moves from its value with no gap at the same
    place by up to 9.464 N with no junction core, and by at most 0.283 N with rule C.
- What this shows, and what it does not show. Shown: the code before rule C has an error of the
  sum that depends on the gap and on the place of the nodes, also with no gap; rule C removes
  it (each rule C value with a gap of 2 mm is within 0.283 N of its value with no gap, and the
  rule C values are smooth in the place of the strut). Not shown: that the value of the
  reference boat with rule C is right. The boat has no case with no gap (its root is cambered),
  and its value is not converged: -5.783 N at the default plan and -12.241 N at the fine plan.
  So the difference of 7.084 N (default plan) between rule C and no junction core on the boat
  is read as the removal of this error; it is not a checked correction. The front junction of
  the boat alone (the cambered, tapered foil and the strut of the boat, heave 0; not in the
  record, the script of the controller
  `~/claude-scratch/2026-11-23/junction-loads/controller/unequal_tee.py`) gives -5.733 | -12.757
  N, near the boat (-5.783 | -12.867 N). The fine plan of the boat is not a reference: its pair
  radius is 6.21 mm against a gap of 1.00 mm to 4.60 mm, so a large part of the pair stays
  (strut Fz +3.796 N), the known limit of 19.17.
- Strut strips (12c): front strut Fy -301.862, -305.264, -303.688, -301.102 N and rudder Fy
  -187.741, -192.912, -195.984, -197.956 N with 4, 8, 16 and 32 strips on the two struts. At
  the default of rule B (8 strips) the front strut is +1.38 % and the rudder -2.55 % from the
  value at 32 strips.

**Bands as measured.** All bands are in `pixi run test-validation` (23 tests: the 19 bands, the
march check of item 9 and the three tests of the junction); all pass and no band has a mark. Each
band case is one lifting part: it has no junction end (rule A gives the tip width of before) and
no pair (rule C takes the one-call path of before), so the band values are those of 19.16 bit
for bit.

**The record before and after** (before: the record of `eea297e`, which is the record of 19.16;
after: this plan). A script compares the two files value by value (`compare_records.py`).

- Items 1, 2, 3, 4, 5, 7 and 10: equal (largest relative difference 0).
- Item 6, MiniPOC (rings 172 to 216): total Fx 19.200 to 18.434 N, Fz -1,555.73 to -1,552.90 N,
  My 68.918 to 68.670 N m; rudder side force 48.491 to 39.713 N and Fz -0.176 to -0.003 N; front
  strut side force 25.025 to 21.663 N and Fz -9.206 to -7.970 N; elevator Fz -11.151 to -11.292
  N each; front foil Fz -1,514.663 to -1,514.373 N. Kitefoil (rings 195): Fx, Fz and My differ
  by at most 3.9e-7 relative (2.8794 N, -206.1083 N, 19.8046 N m); total Fy -0.2352 to -0.2195
  N and Mx -0.1055 to -0.0990 N m (the mast Fy -0.2367 to -0.2211 N: the mast now has the free
  tip width at its two ends, rule A).
- Item 8: each value within 8.5e-11 relative of the record before. Item 9: within 4.1e-12; the
  march check passes (the largest one-step difference of the elevator Fz from 0.5 s and the
  count of steps above 2 % are equal to the record before).
- Item 11b: each value within 1.6e-10 relative of the record before; the rings are 21 more in
  each case (160 at M 16, was 139): a strut in the plane of symmetry carries no load.
- Item 11a: the kitefoil values with and without the core differ by at most 3.9e-7 relative in
  Fx, Fz and My; at 8 times finer it has 1,508 rings (was 1,515). The MiniPOC (216, 424, 848
  and 1,680 rings, were 172, 326, 646 and 1,276), with the core: My 68.670, 68.203, 67.626,
  66.990 N m (were 68.918, 67.963, 67.450, 67.036); Fz -1,552.90, -1,562.02, -1,571.75,
  -1,569.86 N; drag 35.772 N (saved plan) to 37.312 N (8 times finer). The saved plan is +2.51 %
  in My from the strips 8 times finer (was +2.81 %) and +2.83 % from the value extrapolated
  with an assumed order of 2 (was +3.02 %); its induced drag is 4.13 % below the strips 8 times
  finer (was 5.97 %). The differences between the meshes are in order for the drag only (Fx,
  Fz and My are not), with the core and with `wake_core` 0; before this plan My with the core
  was in order. Rule C moves the MiniPOC totals by at most 0.013 N (Fx), 0.030 N (Fz) and 0.005
  N m (My) at each of the four meshes (not in the record; the probe of the final review
  `~/claude-scratch/2026-11-23/junction-loads/final-review/minipoc_probe.py`), so the loss of
  order of My comes with the meshes of rules A and B, not with rule C. With `wake_core` 0 the
  saved plan
  is -1.26 % in My from the strips 8 times finer (was +1.48 %).
- Item 12: new (above).

**Step times and the cost of rule C.** Item 6 (1 worker): MiniPOC 92.7 to 143.0 ms, kitefoil
78.6 to 83.6 ms (load average 6.3 at the start of the run before, 1.9 now). Not in the record
(the same 40 steps, load average 0.9, two runs each): MiniPOC 141.0 and 141.7 ms with rule C,
134.2 and 135.0 ms with the loads at `junction_core` 0; kitefoil 82.7 and 82.8 ms, 75.6 and
75.7 ms. So the junction core costs about 5 % (MiniPOC) and 9 % (kitefoil) of a step. The rest
of the change of the MiniPOC step follows the ring count of rules A and B (216 rings, was 172):
(216 / 172) squared times 92.7 ms is 146 ms (an estimate, not a measure; the step measured
with `junction_core` 0 is about 134.6 ms, so the estimate is about 8 % above it; with rule C
the record has 143.0 ms).
The second task measured a march of the reference boat of 100 steps with sway (not in the
record): 14.14 s with rule C and 13.58 s with `junction_core` 0, and a march of one rectangular
wing (8 x 16, 150 steps): 7.83 s and 7.92 s (the same floats). `pixi run test` takes 79.9 s.

**Corrections of the plan found in the run.**

1. The variants (a ruling after the second task). The plan says "`wake_core` 1 and 0" for the
   sum test of the second task and for items 12a and 12b. The prototype numbers of 19.17
   measure 2 for "the code" have the wake core on and the junction core off. `hs.Lattice
   (wake_core=0.0)` turns off the two cores, and the flat T with a gap of 2 mm then gives
   another sum: -230.708 N, against -231.251 N with the wake core only and -231.289 N with rule
   C. So the sum test of the second task compares rule C with the wake core and the loads at
   `junction_core` 0 (0.039 N), and item 12 has three variants. The expected numbers of 19.17
   for "the code" are the variant "no junction core".
2. The strut side force test (`test_the_strut_side_force_of_the_default_plan_is_near_the_fine_plan`).
   The prototype value of the plan, -301.8 N, is 19.17 measure 4 at 27 strips. With rule A,
   `least_strips` 32 gives 32 strips: -301.102 N (record item 12c). The default is 1.38 % from it
   (the limit of the plan: 2 %, no source).
3. The flat T test (`test_a_gap_of_2_mm_at_the_strut_foot_gives_the_loads_of_no_gap`): the
   change of the foil Fz with the sway is -6.692 N at 2 mm and -6.549 N with no gap (the plan:
   -6.69 N and -6.55 N), a difference of 0.143 N (limit 0.5 N, no source); strut Fz +0.290 N
   (limit 1.0 N, no source).
4. Texts that said the strut rule of before or "the leeway case" of 19.16 now say rules A, B and
   C: two passages of README (the end rule of a strut and the strip layout), the leeway item of
   the known limits (replaced by the limits of 19.17), the wake core paragraph (a bound segment
   now has the junction core at load points), and two comments of
   `tests/project/test_document.py`. A plan document of before 19.13 (`9ab845a`) still reads as
   296 rings (MiniPOC) and 230 (kitefoil) with the code of now, all gates pass (not in the
   record; a plan document keeps its strut values).
5. `docs/interface.md` does not change: `scripts/interface_summary.py` covers the public package
   only, and `bound_core` is in `hydrosandbox.solver.reference`.
6. Rule A as built tests the end station line of a part against the mean surface of the other
   part; 19.17 says "touches a section station". A foot on a foil with no section there is a
   junction end too.
7. Rule C, item 3 of 19.17 ("their sum, which the code has right, stays") holds only where the
   chordwise nodes of the two junction lines are in line (the flat T, and the flat T with the
   strut one ring aft). Where they are not (the shape "unequal" and the other places of the
   strut), the sum of the code before rule C has an error that depends on the place of the
   nodes, also with no gap, and rule C removes it (record item 12a; the reading is above, "What
   item 12 shows in addition"). The nodes of the front junction of the reference boat are not
   in line too; for the boat the same is a reading and not a checked result (item 12a has T
   cases only, and the boat has no case with no gap). Item 12a has the
   shape "unequal" and the flat T with the strut leading edge at x = +10, -5, -10, -12.5 and -25
   mm for this. The place -10 mm replaces the shape "moved" of the first record of this item
   (the same values); the flat T is the place 0. The test of the sum is
   `test_rule_c_keeps_the_sum_when_the_junction_segments_do_not_face_each_other`
   (`tests/validation/test_junction.py`, the "unequal" T).
8. The captive solve (a review finding, ruling of the controller): one internal function,
   `captive_solve` in `hydrosandbox/sim/simulator.py` (not in `hydrosandbox.__all__`), holds the
   solve of `Simulator.captive`, with a keyword `junction_core` (None: `wake_core` of the
   configuration). The record script calls it with 0 for the variant "no junction core"; it no
   longer has a copy of the solve. No public setting is added. The part wrenches, strip forces,
   totals and circulations of 9 captive cases (the reference boat with `wake_core` 1 and 0 at a
   sway of 0 and 0.5 m/s and with a yaw angle, a flap and a yaw rate; the MiniPOC and the kitefoil
   of item 6; one rectangular wing) are `np.array_equal` before and after (88 arrays; not in the
   record).

9. Rule B has a source for a rectangular part with 4 chordwise rings (a finding of the final
   review; 19.17 says that the 8 is a reading of this design). `walree1999` §3.2, conclusions:
   "for rectangular planforms with uncambered sections a lifting line approach needs at least
   16 spanwise (M) vortex elements for results with a discretization error less than 1 % in
   lift and 2 % in induced drag. If 4 chordwise (N) vortex elements are selected, 8 spanwise
   vortex elements are required for the same accuracy". §3.4, for foil systems of "a number of
   parts (up to 8)": "Per foil part, 4 chordwise (N=4) and 8 spanwise (M=8) vortex elements
   were used". Two facts limit it. The struts have fewer than 4 chordwise rings: 3 on the front
   struts and 2 on the rudders of the MiniPOC (saved plan), 3 on the two struts of the
   reference boat (`MeshPlan.for_vessel`); so the source does not cover them fully (the
   kitefoil mast has 7 and 11 strips; not in the record,
   `~/claude-scratch/2026-11-23/junction-loads/final-fix/strut_chordwise.py`). And a strut with
   two free ends (the kitefoil mast, rule A) also gets 8, where the reason "a strut that stands
   on a foil" does not hold. "A strut is one half of a foil with its image in that foil" stays
   as the reading of this design for a junction end. `STRUT_LEAST_STRIPS` and README cite the
   source.
10. Rule C and a text of the corpus on its cause (a finding of the final review).
    `navalhydro1990`, "4.2 Forces on the propeller" (corpus file lines 22700 to 22705; the paper
    of the volume that holds it is not identified: the heading before it in the file names "A
    Potential Based Panel Method for the Unsteady Flow Around Open and Ducted Propellers", not
    checked): forces from "the application of Joukowski's rule to each vortex segment using
    velocities evaluated at the vortex segment (usually on its midpoint). Guermond [6] has
    correctly criticized this approach. Its fault lies in the fact that velocities calculated on
    the body anywhere away from the control points do not satisfy the kinematic boundary
    condition", and "One may interpolate the velocities, correctly computed at the control
    points, to the vortex elements or one may evaluate vorticity at the control points." The
    source is on the forces of a propeller lattice in general; it does not name a junction or
    a second lattice. This design reads it as a text on the cause of the junction error (the
    velocity at the middle of a bound segment near another lattice); it gives two remedies
    with a source. This plan did not weigh them against rule C; the decision is for Denis. The
    sentence of 19.17, measure 8, "No source in the corpus gives a rule for the force at a
    junction of two lattices", stays true.

**What stays open** (the list of 19.17, with what the run adds).

- Rules A, B and C wait for a decision of Denis. He said "ok do open items" on 2026-11-23 and
  has not read the three rules. Rule C has no source. The 8 strips of rule B have a source for a
  rectangular part with 4 chordwise rings (correction 9); the reading "a strut is one half of a
  foil" is of this design.
- Rule C: `navalhydro1990` §4.2 gives two remedies with a source for the velocity at a bound
  segment (the velocities of the control points interpolated to the vortex elements, or the
  vorticity at the control points; correction 10). This plan did not weigh them against rule C.
- Rule C needs a gap that is small against the pair radius. The record shows it: on the flat T
  the part of the pair force that stays is near (gap / radius) squared (above); on the reference
  boat the front strut Fz at a sway of 0.5 m/s is +0.223 N at the default plan (radius 24.26 mm)
  and +3.796 N at the fine plan (6.21 mm), against +70.859 N and +58.629 N with no junction core.
  The remedy is in the mesh (the foot of a strut on the mean surface of the foil), with the
  junction gate that measures from the definition (19.12).
- The sum at a junction where the nodes of the two lines are not in line: rule C removes the
  error of the code before (record item 12a, the places of the strut: rule C with a gap of 2 mm
  within 0.283 N of no gap, no junction core up to 9.464 N; with no gap no junction core is a
  saw tooth, 0.351 N to 2.710 N from rule C where the nodes are not in line). The reference boat
  has no case with no gap, and its value is not converged (-5.783 N of change of the sum at 0.5
  m/s at the default plan, -12.241 N at the fine plan), so its value with rule C is not checked
  against a reference.
- Rule A has two behaviours that no gate reports (not in the record; the probes of the final
  review `~/claude-scratch/2026-11-23/junction-loads/final-review/threshold_probe.py` and
  `ends_probe.py`):
  - An end farther than 5 % of its end chord from the mean surface of each other part is a free
    tip, with no message. Flat T, strut Fy with rule C: -301.970 N at a gap of 2 mm, -297.128 N
    at 4 mm (a junction end), -270.786 N at 5 mm (a free end; the lattice foot is then 18.09 mm
    above the foil): 9 % for 1 mm. A strut that ends on the skin of a thick foil is a free tip
    (root chord 0.14 m of 12 %: half thickness 8.4 mm against a limit of 5 mm). An end on a pod
    or a fuselage is a free tip: the foot of the kitefoil mast is on the fuselage, 44 mm above
    the wing (mast Fy -0.2367 N before and -0.2211 N after, record item 6).
  - One point of the end line within the limit makes a junction end: two foils in line with 3
    mm between the trailing edge of one and the leading edge of the other get four junction
    ends.
  The remedy belongs to the next plan (the junction gate that measures from the definition; the
  mesh report says which ends are junction ends). The rule is for Denis.
- With `wake_core` 0 the change of the sum of "unequal" is -35.709 N (rule C -5.930 N, no
  junction core -5.851 N; record item 12a) and of the boat -26.164 N (record item 12b): the wake
  line of the strut foot lies on the foil when the strut trailing edge is ahead of the foil
  trailing edge (not in the record; the probe of the final review
  `~/claude-scratch/2026-11-23/junction-loads/final-review/wake_overlap_probe.py`). It is the
  item "the wake core acts at a junction" of 19.16.
- Rule C also acts on pairs that are not at the junction line when the rings are small (19.17,
  not in the record). The run adds nothing.
- The change of the lift of a T-foil with the sway converges slowly in the strip count. The run
  adds: the front foil of the reference boat changes by -6.006 N at the default plan and by
  -16.037 N at the fine plan with rule C (record item 12b).
- The rudder side force against the strip count of the struts: -2.55 % from 32 strips at the
  default of 8 (record item 12c). On the MiniPOC the rudder side force is 39.71 N at the saved
  plan (record item 6) and 39.51, 38.60 and 38.67 N with all strips 2, 4 and 8 times finer (not
  in the record).
- The MiniPOC elevators: -11.292 N at the saved plan (record item 6), -11.654, -12.324 and
  -12.594 N with all strips 2, 4 and 8 times finer (not in the record): the saved plan is 10.3 %
  below. The remedy of 19.17 (a larger `least_strips` on the front foil) is not applied.
- The entry step, the core at the load points (19.16, correction 7, now with rule C), the core
  as a model of the interaction, no core for the wake of a part on its own points, and the
  result of a foil cut into parts: as 19.17.
- Stage 2b after this plan, in this order (19.6, 19.16 and 19.17): the step function and the
  state record of the reference, with a captive period at the start of a free flight
  (`walree1999` §5.2, the entry step); the foot of a strut on the mean surface of the foil, with
  the junction gate that measures from the definition; the Warp kernels against the reference
  (with the junction core of rule C); the particle wake, the conversion and the regularised bound
  vorticity; the particle-spacing study; the flow-step time of the MiniPOC. The record now has a
  case with leeway (item 12b).

### 19.19 Decisions of 2026-11-23 after the review against `fcs-sandbox2` and the reference solvers (Denis: "yes")

Corrected by 19.20 (corrections 1, 2 and 6): the scale and the text of the force check, the
source of the free-stream force, and the expected numbers at finer strips.

Denis asked for a review of rules A, B and C (19.17, 19.18) against the existing simulator
(`fcs-sandbox2`) and against the reference solvers, and then for the best solution, "not the
easiest one". This section gives what the review found, what was measured, and the two
decisions that Denis took ("yes": the narrow form of rule C and a force check as a health
line). Rules A and B do not change. The reports, scripts and logs of the review are not in the
repository: `~/claude-scratch/2026-11-23/junction-loads/` (`vs-fcs/`, `vs-refs/`, `best/`).

**What the existing simulator does** (`fcs-sandbox2` at `28f53bd8`, a lifting line).

- `fcs_sim/ll_core/_wetted.py`, `cross_line_core`: a core between lifting lines, on the
  streamwise pieces of a horseshoe only (legs and joint arms), at the control points of a
  SEPARATE line; radius `0.5 * delta_vc * node span`, `delta_vc` 1.0 (`walree1999` §5); the
  Vatistas profile. Lines that are joined at a junction get no core (a ruling of 2026-10-16: "a
  core on one side only breaks the cancellation"; measured there: a centre elevator -45 % lift,
  the end plate junction off its classical limit).
- `fcs_sim/geometry/lifting_line.py`: junctions of ends use the blend of `reid2020` §2.1.3 and
  `goates2021` eq. 7 through the junction. A T-junction never chains (its defect D11). The
  module gives the mechanism of 19.18 with a source: `reid2020` §2.1.2, the raw end of a bound
  segment of another line induces `Gamma / (4 pi d)` at a point at the distance `d`. 19.17 and
  19.18 do not cite these two papers; they are in the corpus.
- The MiniPOC in the old plant (8 panels a segment, infinite depth, 6 m/s, pitch 2 degrees,
  flaps and rake 0; not in the record, `vs-fcs/fcs_minipoc.py`), against this code at the same
  condition (`vs-fcs/hs3_minipoc.py`), old plant | rule C | no junction core. Change with a sway
  of 0.5 m/s: front foil Fz -4.36 | -6.45 | -29.48 N; front strut Fz port / starboard +52.6 /
  -51.4 | +65.6 / -64.9 | +78.3 / -48.3 N; front strut Fy -144 / -141 | -174 / -173 N. With no
  sway: strut side force 16.0 | 21.66 N; rudder side force 31.4 | 39.71 N (48.49 N before rule
  B); elevator Fz -13.55 | -11.29 N. So the old plant agrees with rule C on the leeway case and
  with rule B on the rudder; the strut side-force slope of this code is 20 % above the old plant
  (not explained).

**What the reference solvers do** (sources read; the lines are in the reference trees).

- No code has rule C as built in 19.17 (a core in the loads only, on the bound segments of
  another surface).
- AVL 3.52 (`avl_doc` lines 455 to 484 and 1115 to 1137; `src/aic.f:96-106`;
  `src/aero.f:608-656`): the core acts only between surfaces of different COMPONENTs; the
  manual says to give a T-tail or a wing and its winglet one COMPONENT, because with the core
  "the downwash for control points within several core radii will be too low". The force is on
  the bound leg; the chordwise legs have no force by default, and with the option they get the
  free stream and the rotation only ("this ignores the h.v. induced contribution").
- DUST (`src/aeroel/mod_vortlatt.f90:529-546`, `mod_doublet.f90:236-250`): a solid-body core of
  0.1 times the segment length in the system and in the loads, for each surface; the force is on
  the spanwise edge only. FLOWUnsteady: the bound segment only, by default. flow5: the Trefftz
  plane and the free stream.
- FLOWVLM, Ptera Software, VSPAERO and SHARPy (linear) put the full induced velocity on the
  chordwise segments, as this code, with no core; VSPAERO finds a junction from shared nodes
  and OpenVOGEL joins edges whose nodes agree within 1 mm.
- No code has a free tip width, and no code gives a least strip count for a strut.

**What was measured** (a prototype in `best/variants.py`: seven load rules on one solved
circulation; its "full" rule is the loads of this code with no junction core to 1e-13 N).

1. *Rule C as built breaks the end-plate limit.* A wing (span 0.6 m, chord 0.1 m, NACA 0012,
   6 m/s, incidence 4 degrees) between two tip plates of 0.2 m: the drag (the force against the
   body velocity) with no junction core is 4.453, 4.521, 4.582 and 4.603 N at 8 / 4, 16 / 8,
   32 / 16 and 64 / 32 strips; with rule C of 19.17 it is 4.453, 4.830, 6.362 and 6.415 N (+39
   %). The plate drag goes from -0.27 N to +0.62 N: the rule removes the thrust that the tip
   vortex of the wing gives to the plates (a leading segment of a plate is half a strip from
   the wing tip segment). With no junction core the ratio of drag over lift squared to that of
   the wing alone is 0.611, 0.615 and 0.616, against 0.612 from `hoerner1965` chapter VII,
   equation 18 (`Delta A_i / A = k h / b`, `k` about 1.9; here `h / b` is 1 / 3).
2. *The false forces are at chordwise load points.* The force pair of a gap and the error of
   nodes that are not in line (19.18) come from the velocity at the middles of chordwise
   segments. With the junction core at those load points only, each value of 19.18 for the
   T-foils, the reference boat at the default plan, the MiniPOC and the kitefoil stays (within
   0.001 N; saved craft within 0.0002 N), and the tip plates give the values of no junction
   core.
3. *The other load rules, against the far-field force of the same circulation* (`rho U x sum
   (gamma s)` across the flow and the Trefftz-plane drag; `best/arbiter.log`,
   `best/conformal.log`):
   - All velocities from collocation points (the pressure form of `katz1991` §13.12, the second
     remedy of `navalhydro1990` §4.2): drag +340 % on the rectangular wing. It has no
     leading-edge suction. Not usable for the loads of this design.
   - Leading segments with the velocity of the chordwise segments and the wake only (the lift
     and drag of `katz1991` §12.3): the nearest on the T-foils (rms 0.43 N) but drag -44 % on
     a wing with 30 degrees of sweep.
   - Chordwise segments with the mean velocity of the two collocation points (the first remedy
     of `navalhydro1990` §4.2): 0.05 N of gap effect at the default mesh, but -2.1 N and -4.5 N
     from the far field with a gap of 2 mm at 2 and 4 times finer strips; a V of 20 degrees:
     drag -1.55 %, side force with sway -6 %.
   - The way of AVL and DUST (chordwise segments with the onset only, or with no force): the
     most stable total (-0.9 to -2.3 N from the far field in 20 T cases), strut Fz 0, about
     half the loads time; but a V of 20 degrees: drag +1.3 %; MiniPOC side force with sway
     -11.3 N (1.9 %).
   - The narrow form of rule C: equal to the code for one part (V of 20 degrees: drag +0.08 %
     from the far field); 14 T cases at the default mesh: rms 0.70 N, largest 0.90 N; 20 T
     cases with finer meshes: -0.99 N to +0.27 N.
   - No rule: up to 8.1 N from the far field on the T cases.
   The floor of this comparison: a junction with no gap and nodes in line, with no rule, stays
   0.5 N to 0.9 N from the far field at each mesh (a reading of this design: the straight wake
   is not free of force). Differences below about 1 N are not resolved.
4. *No load rule holds with the gap of the reference boat on fine meshes.* At 4 times finer
   strips the change of the total Fz with a sway of 0.5 m/s is -0.95 N in the far field; the
   narrow form gives -5.6 N, the way of AVL -3.9 N, no rule -10.1 N. The remedy is in the mesh
   (19.18).
5. *The time of the loads* (the prototype in NumPy, MiniPOC, 216 rings): no rule 18.0 ms, narrow
   form 21.4 ms, the way of AVL 8.6 ms. The loads are one part of a step (19.18: the junction
   core is about 5 % of a MiniPOC step).

**Decision 1: rule C in the narrow form.** Rule C of 19.17 stays, with one change: the junction
core acts at the load point of a CHORDWISE bound segment only (`Layout.seg_chordwise`). At the
load point of a leading segment no bound segment has a core. The radii, the pair radius (the
smaller of the two), `delta_v` (`hs.Lattice.wake_core`), the one-part path and the unchanged
solve are as 19.17. The rule has no source, as before; its references are the flat T (19.17),
the far-field force (measure 3) and the end-plate value of `hoerner1965` (measure 1). It is a
guard for a junction whose lattice lines do not agree; the remedy of the cause is the mesh.

**Decision 2: a force check as a health line of a captive case.** For a captive case with no
rotation rate and two or more lifting parts, the simulator compares, for each lifting part,
the near-field force across the flow with the Kutta-Joukowski force of the free stream
(`katz1991` §8.1.3):

- `F_free(part) = rho * U x sum over the strips of the part of gamma_te * (te_node_1 -
  te_node_0)`, with `U = -nu[:3]` (the fluid velocity relative to the body) and `gamma_te` the
  circulation of the trailing-edge ring of the strip.
- `difference(part) = | F_near(part) - (F_near(part) . d) d - F_free(part) | / | sum over the
  parts of F_free |`, with `d` the unit vector of `U`.
- When the largest difference is above `FORCE_CHECK_LIMIT = 0.01`, the result has the health
  line `"captive: the force of <part> differs from its free-stream force by <x> % of the total
  (limit 1 %)"`, for the part with the largest difference.
- No check: one lifting part; a rotation rate; a total `F_free` below 1e-9 N.

The check is not a load. It is not exact for a part: the velocity that the other parts induce
along the flow changes the force of a part. The limit of 1 % has no source; it comes from these
values (`best/health.log`; largest part, narrow form | no junction core): reference boat at
the default plan, sway 0.25 and 0.5 m/s: 0.51 % and 0.79 % | 3.39 % and 10.95 %; flat T with a
gap of 2 mm and of 1 mm: 0.31 % | 13.3 % and 27.5 %; "unequal" with 2 mm: 0.46 % | 13.7 %;
MiniPOC with sway: 0.29 % | 1.35 %; kitefoil with sway: 0.38 %; one part: 0.04 % to 0.21 %; tip
plates: 0.13 %. The reference boat with 4 times finer strips and a sway of 0.5 m/s gives 1.26 %
with the narrow form: the line then reports the known limit of rule C (the gap against the
radius).

**Expected numbers** (prototype; the plan checks them within 0.005 N or 0.0005 of a ratio).

- Each value of items 6, 12a, 12c and of item 12b at the default plan stays within 0.001 N of
  the record of 19.18. Item 12b, fine plan, rule C, sway 0.5 m/s: the change of the sum of the
  front foil and front strut Fz is -12.309 N (was -12.241 N); the front strut Fz stays +3.796 N.
- Tip plates (measure 1), drag: 4.521, 4.582 and 4.603 N at 16 / 8, 32 / 16 and 64 / 32 strips;
  the ratio of drag over lift squared to the wing alone (32 strips): 0.611, 0.615, 0.616.
- Force check, largest part: the values of decision 2.

**What stays open.**

- Rules A, B and the narrow rule C: Denis said "yes" to the narrow form and the force check
  after the review; the merge is his decision.
- Rule C has no source. One alternative with a precedent in an established code is the way of
  AVL (measure 3); it is not taken because it drops load that the far field shows.
- The mesh remedy (the foot of a strut on the mean surface of the foil, nodes in line) is the
  next plan. With unequal chords it needs chordwise rings of the foil that agree with those of
  the strut under the foot; a part that turns against the part it stands on cannot keep nodes
  in line.
- The strut side-force slope is 20 % above the old plant; the MiniPOC elevators are 17 % below
  it.
- The far-field comparison and the force check are for the steady captive solve; the march is
  not compared.

### 19.20 Results of the narrow rule C and the force check (2026-11-23)

The plan `docs/superpowers/plans/2026-11-23-narrow-junction-core.md` applied the two decisions of
19.19 in two tasks: the narrow rule C and the force check (`4eb102e`, with the fix round
`0a0cb52`), and the record with a new item 12d, a validation test, README and this section. The
record `docs/validation/stage2a.md` is made again (`pixi run validate-2a --record`, 1,377 s with
12 processes, no failed case; load average 11.2 at the start, from a run of item 12 alone just
before; these two values are not in the record, `record.log`; item 6 again alone with
`--items craft --workers 1`; item 7, the cross-check, is not run again). New in item 12: 12d, the
wing between two tip plates of 19.19, measure 1 (16 / 8, 32 / 16 and 64 / 32 strips in the
variants "rule C" and "no junction core", and the wing alone with 32 strips), and the force check of
each case of 12a, 12b and 12d (the largest part difference and its part). The scripts and logs of
this section are in `~/claude-scratch/2026-11-23/narrow-core/task2/` (not in the repository).

**The expected numbers of 19.19 against the record.** The force check values are those of the
scale as built (correction 1); the controller gave them before the run, from
`~/claude-scratch/2026-11-23/junction-loads/best/health_sum.log`. A script compares the record
with the record of 19.18 (`compare.py`, `compare.log`).

| Value | Expected | Record | Result |
|---|---|---|---|
| Item 12d, rule C and no junction core: drag at 16 / 8, 32 / 16, 64 / 32 strips (N) | 4.521, 4.582, 4.603 (within 0.005) | 4.5212 / 4.5208, 4.5820 / 4.5820, 4.6034 / 4.6034 | met |
| Item 12d: ratio of drag over lift squared to the wing alone | 0.611, 0.615, 0.616 (within 0.001) | 0.6113, 0.6148, 0.6164 (the two variants) | met |
| Item 12b, fine plan, rule C, sway 0.5 m/s: change of the sum of the front foil and front strut Fz (N) | -12.309 (within 0.005) | -12.3094 (was -12.2412) | met |
| Same case: front strut Fz (N) | +3.796 (within 0.005) | +3.7958 | met |
| Force check, reference boat, default plan, sway 0.25 m/s: rule C; no junction core | 0.32 %; 2.13 % | 0.32 % (front strut); 2.13 % (front foil) | met |
| Same, sway 0.5 m/s | 0.49 %; 6.69 % | 0.49 % (front strut); 6.69 % (front foil) | met |
| Same, fine plan, sway 0.5 m/s | 0.76 %; 5.60 % | 0.76 % (front strut); 5.60 % (front foil) | met |
| Force check, flat T, gap 2 mm: rule C; no junction core; `wake_core` 0 | 0.22 %; 9.51 %; 9.76 % | 0.22 % (strut); 9.51 % (foil); 9.76 % (foil) | met |
| Force check, flat T, gap 1 mm: rule C; no junction core | 0.22 %; 19.65 % | 0.22 %; 19.65 % (foil) | met |
| Force check, "unequal", gap 2 mm: rule C; no junction core | 0.33 %; 9.72 % | 0.33 % (strut); 9.72 % (foil) | met |
| Items 1 to 5, 7 and 10: largest relative difference | 0 | 0 | met |
| Item 8: largest relative difference | as 19.18 | 8.5e-11 | met |
| Items 6, 9, 12a, 12b at the default plan: each value within 0.001 N | 0.001 N | 3.6e-5 N, 1e-9 N, 0, 4.4e-9 N | met |
| Item 12c: each value within 0.001 N | 0.001 N | 0.344 N (32 strips, rudder Fy) | not met (correction 6) |
| Item 11: each value within 0.001 N (the plan; 19.19 does not name item 11) | 0.001 N | 0.0129 N (MiniPOC, 4 times finer, Fz) | not met (correction 6) |

The values in percent are in the record to 12 digits; the page gives two decimals. With rule C
no case of 12a or 12b has a difference above the limit of 1 %, so no case has the health line;
the largest is 0.76 % (the reference boat at the fine plan). The reference boat at the fine plan
does not get the line (19.19 expected 1.26 % with the scale of the size of the total).

**Corrections of 19.19 and of the plan found in the run.**

1. The scale of the force check and the text of the line (a finding of the review of the first
   task; ruling of the controller). 19.19 divides by the size of the sum of the free-stream
   forces of the parts. That sum can cancel: the reference boat with no sway at a heave of -0.330
   m/s has a total free-stream force of 0.18 N with about 160 N on the front foil and on the
   elevator, and the old scale gave the line "elevator 58.1 %" (not in the record; the probe of
   the reviewer `~/claude-scratch/2026-11-23/narrow-core/review1/probe2.py`). As built:
   `difference(part) = | F_near(part) across the flow - F_free(part) | / (sum over the lifting
   parts of |F_free(part)|)`; the scale has no source, as the limit. The line is `"captive: the
   force of <part> differs from its free-stream force by <x.xx> % of the sum of the part forces
   (limit 1 %)"`. No check when the scale is at or below 1e-9 N (`FORCE_CHECK_FLOOR_N`, a
   numerical guard). The values of 19.19, decision 2 with the old scale (0.51 % and 0.79 %,
   3.39 % and 10.95 %, 0.31 % and 13.3 %, 27.5 %, 0.46 % and 13.7 %, 1.26 %) are replaced by the
   values of the table above.
2. The source of the free-stream force. 19.19 cites `katz1991` §8.1.3 only. The vector form
   for a unit width is `katz1991` §3.11, Eq. (3.113), `F = rho Q_inf x Gamma`, "the aerodynamic
   force per unit width" (corpus file `hydrodynamics/lifting-line/katz1991/katz1991.md`, line
   2484). §8.1.3 gives the sum over the span with the free stream: with a small induced angle,
   "the lift of the wing is given by an integration of the local two-dimensional lift (see Eq.
   (3.113))", Eq. (8.19), `L = rho Q_inf int Gamma(y) dy` (line 5880); the section first turns
   the free stream by the induced angle (Fig. 8.5, `F = rho q x Gamma`). `free_stream_force` is
   Eq. 3.113 summed over the strips as in Eq. 8.19. The docstrings of
   `loads.free_stream_force` and of the force check, and the comment of the test of
   `free_stream_force`, now cite the two.
3. The plan asks `np.array_equal` between the forces of the leading segments with and without
   the junction core. With the junction core the loads sum the bound rings and the wake rings in
   two calls, with `junction_core` 0 in one call; 77 of 288 leading-segment values of the flat T
   with a gap of 2 mm differ by up to 4.4e-16 N (the order of the sum; not in the record, the
   report of the first task `.superpowers/sdd/2026-11-23-narrow-junction-core/task-1-report.md`).
   The test (`test_a_leading_segment_gets_no_junction_core`) checks bit-equality against the
   same two calls with no junction core, and agreement with the loads at `junction_core` 0 within
   1e-13 of the largest force. It also has the tip plates (32 / 16), because on the flat T rule C of
   19.17 gave no leading segment a core.
4. "The reference boat at speed 0" cannot run: `hs.Captive` refuses a surge of 0. The test checks
   that refusal and calls the check with a body velocity of 0 on a solved boat (no line, no
   division by zero).
5. `hs.Lattice(wake_core=0.0)` turns off the two cores, so a captive case of two or more lifting
   parts can get the line: the flat T with a gap of 2 mm gives 9.76 % (foil). In the record,
   `wake_core` 0 gives the line in 10 of the 15 T cases of 12a at the sway and in the four cases
   of the reference boat with sway (1.87 % to 6.98 %). README says it.
6. The expected numbers "each value of items 6, 12a, 12c and of 12b at the default plan stays
   within 0.001 N" (19.19) and the same for item 11 (the plan) were checked in the prototype at
   the default plans only. With finer strips a load point of a leading segment of a strut foot
   strip comes inside a pair radius, and decision 1 gives it no junction core. So these values
   move, as the decision says (ruling of the controller after the run; nothing is tuned):
   - Item 12c (reference boat, sway 0.5 m/s, rule C), front strut Fy | rudder Fy (N), before
     (rule C of 19.17) and now: 4 strips -301.862 | -187.741 and the same; 8 strips (the default
     of rule B) -305.264 | -192.912 and the same; 16 strips -303.688 | -195.984 and -303.701 |
     -195.984; 32 strips -301.102 | -197.956 and -301.273 | -197.612. Rule B at 8 against 32
     strips: front strut +1.32 % and rudder -2.38 % (were +1.38 % and -2.55 %). With the narrow
     rule the strut side force at 32 strips is the value of no junction core (-301.2727 N and
     -197.6118 N; not in the record, the probe
     `~/claude-scratch/2026-11-23/narrow-core/task2/probe_12c.py`, `probe_12c.log`): the side
     force of a strut comes from its leading segments, and they have no junction core. The same
     probe with the rule of 19.17 (the core also at the leading segments) gives the values of
     before exactly.
   - Item 11, the MiniPOC with strips 2, 4 and 8 times finer: total Fx -0.0016 N, -0.0004 N and
     -0.0019 N; Fz below 1e-5 N, +0.0129 N and -0.0010 N; My -0.0007, -0.0003 and -0.0008 N m
     (the saved plan: Fx +4e-5 N). On the page: the Fx of the saved plan is +5.72 % from the
     extrapolated value (was +5.70 %), and the ratios of the drag differences are 2.3 to 6.2 (were
     2.3 to 6.4). The kitefoil and the reference boat of item 11 move by less than 1e-6 N. The probe
     `probe_11.py` (`probe_11.log`; not in the record) gives each difference as the narrow rule
     against the rule of 19.17 at the same mesh.
   - Item 12b, fine plan, rule C (64 strips on the foils, 32 on the struts). At a sway of 0.5
     m/s the largest moves are, in order of size: total Fx +1.005 N, elevator Fx +0.897 N, total
     Fz -0.642 N, elevator Fz -0.574 N, rudder Fy +0.388 N, rudder Mz -0.335 N m, total Mz -0.321
     N m, total Fy +0.174 N, rudder Mx -0.172 N m, front strut Fy -0.151 N, front foil Fx +0.116
     N; each other value moves by less than 0.1 N or N m. At 0.25 m/s the elevator Fx moves by
     +0.255 N and the rudder Fy by +0.192 N; with no sway 0. The two banded numbers are met (table).
     The variants "no junction core" and "`wake_core` 0" do not move.
   - Which values are right. The aft junction of the reference boat has no gap and its nodes are
     in line (record `boat_line`, `aft`: the same four x for the rudder foot and the elevator
     line, z 0.45 m for the two), so it needs no rule, and there the value with no junction core
     is the reference. At the fine plan with a sway of 0.5 m/s the narrow rule gives that value:
     elevator Fx 2.680 N, elevator Fz 83.146 N and rudder Fy -197.128 N with the narrow rule and
     with no junction core; the rule of 19.17 gave 1.783 N (-33 %), 83.721 N and -197.516 N
     (record of `a522218`). So the rule of 19.17 had a second defect, on the boat itself, and the
     narrow rule removes it.
7. The record needs the force check value below the limit, and `force_check` gives a line only
   above it. The formula is in one internal function, `simulator.force_check_differences`
   (`force_check` calls it and makes the line; the record script calls it); not in
   `hydrosandbox.__all__`.

**What the record shows in addition.**

- Item 12d: the plate drag (the two plates) is -0.550, -0.538 and -0.533 N at 16 / 8, 32 / 16
  and 64 / 32 strips: the plates give a thrust. The two variants differ by at most 0.00031 N in
  drag. The wing alone (32 strips): drag 5.185 N, lift 326.99 N. The force check of the tip
  plates is 0.09 %, 0.13 % and 0.18 %.
- The force check at the sway of 0.5 m/s over the 15 T cases of 12a: rule C 0.20 % to 0.34 %;
  no junction core 0.20 % to 19.65 % (8 cases above the limit: each case with a gap of 2 mm, and
  the flat T with 1 mm); `wake_core` 0 0.20 % to 20.18 %. Where the nodes are in line with no
  gap, rule C and no junction core agree within 0.02 percent points (flat T 0.22 % and 0.21 %,
  strut at -25 mm 0.20 % and 0.20 %). The reference boat with no sway: 0.04 % in each variant at
  the default plan.
- The force check sees the false force pair of a gap (no junction core: 9.51 % at 2 mm, 19.65 % at 1
  mm on the flat T), not the error of nodes that are not in line with no gap (19.18): the T cases
  with no gap and no junction core give 0.20 % to 0.86 % (the largest with the strut at -10 mm),
  below the limit, also where the change of the sum differs from rule C by up to 2.710 N (strut at
  +10 mm, 0.67 %). It is a weak signal of the limit of rule C on a fine mesh: the reference boat at
  the fine plan gives 0.76 % at a sway of 0.5 m/s (strut Fz +3.796 N against +58.629 N with no
  junction core), and 1.60 % (front foil) at 1.0 m/s; the flat T with a gap of 2 mm at 64 / 32
  strips gives 0.97 % with a false strut Fz of +4.4 N (not in the record; the final review,
  `~/claude-scratch/2026-11-23/narrow-core/final-review/probe_craft.log` and `probe_fine_tee.log`).
- The force check depends on the load (a finding of the final review). In a sound case the
  difference of a part is a real mutual force between two parts (the force of the velocity that the
  other part induces along the flow). It goes as the product of the two circulations, and the scale
  goes as their sum, so the percent increases with the load: the limit of 1 % holds at the load
  level of the record only (heave 0.2 m/s or none, sway up to 0.5 m/s). Sound cases (rule C, default
  or saved plan) that get the line (not in the record;
  `~/claude-scratch/2026-11-23/narrow-core/final-review/probe_craft.log` and `probe_check.log`): the
  MiniPOC at an incidence of 5 and 8 degrees with a sway of 1 m/s, 1.01 % and 1.43 % (rudder_stbd);
  the MiniPOC at 2 degrees with flaps of 0.25 rad and a sway of 1 m/s, 1.49 %; the reference boat
  with flaps of 0.3 rad and a sway of 1 m/s, 1.12 % (front strut); two foils one chord apart with no
  junction, heave 0.42 and 0.8 m/s, 1.02 % and 1.95 %. The case it misses: the MiniPOC with no
  junction core (the false pair is there) at 5 degrees with a sway of 0.5 m/s, 0.79 %. On the
  MiniPOC the values with rule C (0.09 % to 1.49 %) and with no junction core (0.79 % to 3.94 %)
  overlap. So a line at a large incidence with a large sway is not by itself a defect. On the flat T
  and on the reference boat the check is a clear signal for `wake_core` 0 with a gap. On the
  MiniPOC it is not: with `wake_core` 0 and a sway of 0.5 m/s it gives 1.12 % at 2 degrees and
  1.01 % at 5 degrees, the value of a sound case at 5 degrees with a sway of 1 m/s (not in the
  record; `~/claude-scratch/2026-11-23/narrow-core/final-rereview/probe_wake0.log`). It is a
  weak signal for the limit of rule C on a fine mesh. The percent also depends on the distance
  between two parts (two foils one chord apart, above), not only on the load.
- The end-plate comparison of item 12d is a reading of `hoerner1965` chapter VII, equation 18:
  `1 / (1 + k h / b)` takes the effective aspect ratio of the wing alone as `A`. The lattice
  wing alone has a span efficiency of 0.983 (record item 12d: drag 5.185 N, lift 326.99 N);
  with it the same equation gives 0.608, and the record is then +0.5 % to +1.3 % from it (-0.15
  % to +0.67 % from 0.612). The two are inside the width of 3 % of the validation test.
- A gain of the narrow rule that the run did not record: the rule of 19.17 also acted on pairs
  that are not at the junction line when the rings are small (19.17: the sum of the flat T with
  no gap moved by 0.63 N at 64 strips). With the narrow rule the change of the sum with the sway
  of the flat T with no gap is -6.755 N with rule C and with no junction core at 64 / 32 strips,
  -6.009 N in the two at 64 / 8 (not in the record; the final review,
  `~/claude-scratch/2026-11-23/narrow-core/final-review/probe_fine_tee.log`).

**The record before and after** (before: the record of `a522218`, which is the record of 19.18;
after: this plan; `compare.py`).

- Items 1, 2, 3, 4, 5, 7 and 10: equal (largest relative difference 0). Item 8: within 8.5e-11
  relative (as 19.18). Item 9: within 1e-9 N.
- Item 6: within 3.6e-5 N (MiniPOC total Fx 18.43436 to 18.43439 N; elevator Fx 0.03997 to 0.03999 N
  each). Step times (1 worker, load average 1.9 at the start, as the record before): MiniPOC 149.7
  ms (was 143.0 ms), kitefoil 88.1 ms (was 83.6 ms). A second run at load average 0.75 (not in the
  record; `craft_again.log`): 151.9 ms and 88.9 ms. The +5 % is not the code: an interleaved A/B on
  this machine (three pairs, a march of 40 steps, best of two; not in the record; the final review,
  `~/claude-scratch/2026-11-23/narrow-core/final-review/time_step.py`; the values are in
  `~/claude-scratch/2026-11-23/narrow-core-sdd/final-review.md`, minor m6) gives for the code of
  `a522218` 153.9, 149.0 and 151.4 ms and for the code of this plan 148.2, 147.2 and 149.7 ms
  (MiniPOC), and 91.2, 90.1 and 88.7 ms against 91.2, 89.5 and 89.2 ms (kitefoil). The 143.0 ms of
  the record before is the state of the machine at that run.
- Item 11: correction 6.
- Item 12a: equal (0); item 12b at the default plan: within 4.4e-9 N; item 12b at the fine plan
  and item 12c: correction 6. New: item 12d and the force check of each case of 12a, 12b and 12d
  (also for no sway and for `wake_core` 0; the page gives the cases with the sway).

**Tests.** `pixi run test-validation` has 24 tests (the 19 bands, the march check of item 9 and
four tests of the junction); all pass and no band has a mark. The new validation test
`test_a_wing_between_tip_plates_has_the_end_plate_drag` (`tests/validation/test_junction.py`)
checks the ratio at 16 / 8 and 32 / 16 strips within 3 % of 0.6122 (the width of 3 % has no
source); it passed on the code of the first task. The docstring of the strut side-force test
now gives -301.273 N at 32 strips and 1.32 % (the limit of 2 % does not change). Tests of the
record script pin the tip-plate lattice of the script to that of the tests and the force check
of the record to that of the simulator. A test of the force check with a joint angle (the
reference boat with a yaw angle of 0.2 rad and no sway: rudder 0.29 %, no line) pins that
`free_stream_force` reads the moved trailing edge. `pixi run test`: 789 passed; `pixi run
test-cad`: 55 passed; lint and typecheck: no error.

**What stays open** (the list of 19.19, with what the run adds).

- Rules A and B and the narrow rule C wait for the decision of Denis on the merge. He said "yes"
  to build the narrow form and the force check (19.19); he has not read this result.
- Rule C has no source, and the limit of 1 % and the scale of the force check have no source.
- The mesh remedy (the foot of a strut on the mean surface of the foil, nodes in line) is the
  next plan. The force check is a weak signal of the limit of rule C on a fine mesh (the
  reference boat at the fine plan: 0.76 % at a sway of 0.5 m/s, 1.60 % at 1.0 m/s; above), so
  the junction gate that measures from the definition (19.12) stays the check of the gap.
- What the force check is for: a decision that waits for Denis. The check cannot tell a false
  pair from a real mutual force (the two are equal and opposite forces between two parts, and
  the two go as the product of the circulations), and its value increases with the load (above).
  The three choices of the final review, none with a source: (a) keep the line and the limit,
  and give the load dependence in the texts (this is what this plan did); (b) keep the value as
  an internal check for the record (`force_check_differences`) and give no health line; (c) a
  measure without the load level, for example the difference over `rho Gamma_a Gamma_b` of the
  two parts with the largest differences (a new rule with no source, a new plan).
- The force check is a check of the gap pair only: the error of nodes that are not in line with
  no gap (19.18) stays below 0.9 % in the check (above).
- With finer strut strips the side force of a strut is that of no junction core (correction 6);
  the strut side-force slope is 20 % above the old plant and the MiniPOC elevators 17 % below it
  (19.19); the run adds nothing to these.
- The far-field comparison and the force check are for the steady captive solve; the march is
  not compared. The other items of 19.18 and 19.19 stay as they are.

### 19.21 Decision of 2026-11-23: no health line from the force check (Denis: "1 remove")

19.20 gave Denis three choices for the force check of 19.19, decision 2: keep the health line
with its weakness in the texts, keep only the value for the record, or a new measure. Denis
chose the second ("remove"). The reason is in 19.20: the difference of a part is in part a real
mutual force between two parts, it increases with the load and with a smaller distance, so a
sound case gets the line (MiniPOC, 5 degrees, 1 m/s of sway: 1.01 %) and a false force pair does
not always get it (MiniPOC with no junction core: 0.79 %).

The rule from this section on (it replaces 19.19, decision 2 and 19.20, correction 1 where they
give a health line and a limit):

- A captive case gets no health line from the force check. `Simulator.captive` does not compute
  the check. The health lines of a captive case are those of before 19.19.
- The limit of 1 % (`FORCE_CHECK_LIMIT`) and the function that made the line are deleted. No
  setting replaces them.
- The value stays as a diagnostic: `force_check_differences` gives, for each lifting part, the
  difference of its near-field force across the flow from its free-stream Kutta-Joukowski force
  (`katz1991` §3.11, Eq. 3.113, summed over the strips as §8.1.3, Eq. 8.19), as a fraction of
  the sum over the parts of the sizes of their free-stream forces. The record keeps it for the
  cases of item 12; the page gives the values and says what they are. It is not a load and not a
  test of a junction; no limit goes with it.
- The narrow rule C (19.19, decision 1) and rules A and B do not change. No load value changes.

A measure that does not depend on the load level (19.20, choice c) is not planned.

### 19.22 Results of 19.21 (2026-11-23)

- `FORCE_CHECK_LIMIT` and `force_check` are deleted; `Simulator.captive` gives only the rotation
  line. The flat T with a gap of 2 mm and `wake_core` 0 (surge 6, heave 0.2, sway 0.5 m/s) had the
  line (foil 9.76 %); now its health is empty, and `force_check_differences` gives 9.76 %.
- The tests of `force_check_differences` keep the values: reference boat, default plan, sway 0.25
  and 0.5 m/s, 0.32 % and 0.49 % (front strut); flat T 2 mm 0.22 %; with no junction core 6.69 %
  and 9.51 %; heave -0.330 to -0.336 m/s 0.03 %; yaw angle 0.2 rad 0.29 % (rudder).
- Record item 12 made again: 3754 numbers equal to those of 00e806c (largest relative difference
  0); the only change is the removed settings key `force_check_limit`. The page loses the
  sentences on the cases with the health line.
- `pixi run test`: 787 passed, 1 skipped; `pixi run test-validation`: 24 passed; lint and
  typecheck clean.

### 19.23 Decisions of 2026-11-23: the wakes at a junction (Denis: "no problem 3 first", "yes")

Problem: with a sway, the lift of a T-foil does not converge with the mesh when the trailing
edge of the strut is not on the trailing edge of the foil ("problem 3"), and in the march it does
not converge with equal trailing edges also. Prototypes only until this section (scratch
`~/claude-scratch/2026-11-23/junction-mesh/`: `p3_gamma`, `p3_rule`, `jw`, `jw_steady`,
`jw_march`, `jw_aft`, `jw_diag2`, `jw_kirch`, `real_march`). The case of all numbers: a T, foil
span 0.8 m, strut 0.45 m, surge 6, heave 0.2 m/s, with and without a sway of 0.5 m/s; "dFz" is
the change of the total Fz with the sway; meshes are foil strips / strut strips x chordwise
panels.

Measured causes.

1. The junction line holds a circulation that the lattice does not balance. The circulation of
   the strut foot strip and the jump of the foil between its two strips at the junction must be
   equal and opposite. At the trailing edge the sum is -0.0275, -0.0140, -0.0068, -0.0034 m^2/s
   for 8, 16, 32, 64 strut strips (equal chords; the strut foot has -0.119 to -0.122): of the
   first order in the strip width. The foil circulation is steep next to the junction, and a
   strip holds its mean.
2. So the result is sensitive to a sideways distance between the trailing lines at the junction
   and the ring edges of the foil. A sideways move of 0.6 mm of the aft corner of the strut foot
   only changes the total Fz by -2.5 N (32/16 x 4) and -4.9 N (64/32 x 4): it doubles when the
   strip width is halved. The same move of the aft corners of the foil that are not on the
   junction gives -4.1 N; of the corner of the foil on the junction +4.6 N; of the other strut
   corners +0.4 N (not mesh dependent). A fixed distance must be zero, it cannot be small.
3. `willis2006` §4.1 gives the requirement for a wake that meets a body: "one must ensure that
   the dipole wakes align with the body discretization exactly. If the wake does not align with
   the body discretization, the edge of the wake sheet next to the body will act as a strong
   vortex." `willis2006a` §4.3 says the same of a wing on a fuselage.
4. Two places in the code make such a distance.
   - The march puts the aft corners of the trailing-edge rings along the path of the trailing
     edge (`katz1991` §13.12), so with a sway they leave their node lines sideways from the front
     corner of the ring on. Equal chords, `main` at 7ca881a, end of a march of 0.7 s: dFz -7.06,
     -8.30, -10.07 N at 16/8, 32/16, 64/32 x 4; the captive solve gives -6.57, -6.81, -6.75 N.
   - Where the two trailing edges are not at the same place, the wake of the part that ends
     ahead leaves along the flow and goes over (or beside) the rings of the other part. With the
     wake straight aft the dFz is exactly 0. Strut 30 mm ahead, captive, far field: -5.3, -2.6,
     -2.3, -4.1, -8.6 N (16/8, 32/16, 64/32 x 4, 64/32, 128/32 x 8); with no wake core -13 to
     -64 N. Strut 30 mm behind: the far field is steady (-3.9 to -4.1 N) but the strut loads
     are not (strut Fz -0.06 to -3.6 N, Fy -366 to -379 N; with no wake core Fz -22 to -39 N).

The rules (D to F follow A to C of 19.17 and 19.19).

- **Rule D, the aft corners of the march.** Each aft corner of a trailing-edge ring is on its
  own node line: the trailing-edge node plus `te_fraction` times the part of the path of one
  step along the side of the last panel (from the front corner of the ring to the node), not
  less than 0. The size is of `katz1991` §13.12 (0.2 to 0.3 of the path); the direction on the
  node line has no source, the reason is cause 2 and 3. The rule is for all parts, not only at a
  junction (a tip and a flap end have steep circulation too). The side of the ring is then the
  line of the bound segment, so `_on_the_ring_sides` has nothing to do and is deleted. Equal
  chords, prototype march: -5.75, -5.72, -5.46, -5.58 N (code: -6.37, -7.53, -9.37, -8.15 N).
  Every march result changes by a small amount.
- **Rule E, the wake at a junction.** A junction here: a junction end of part A (19.17) whose
  end nodes are on a node line of part B, with A and B on one frame. On the junction line the
  wakes of A and B start at one point, the aft corner (of the trailing-edge rings on the line)
  that is farthest aft along the line. A strip of the part that ends ahead of that point, with a
  side on the line (the end strip of A, or the one or two strips of B), gets:
  - its wake from the common point, in the captive solve and in each row of the march;
  - a patch: triangles from its other aft corner to the pieces of a path. The path goes from
    its own aft corner, by the ring corners of the other part on the line that are behind it, to
    the common point. A triangle is a wake ring with the circulation of the trailing-edge ring of
    the strip at this step (it is in the matrix as that ring is).
  - Loads: the path is on ring sides of the other part. Where a ring side is a bound chordwise
    segment, the net circulation of that segment counts the circulation of the path, with the
    part of the segment that the path covers (the junction line goes on). The patch is in the
    induced velocity. A path piece has the core of a trailing segment of its strip (19.15) at
    points of other parts; this keeps the loads finite where a snapped corner is a fraction of
    a millimetre off the line (cambered foil: -300 to -6000 N with no core, in bounds with it).
  - Equal aft corners: no patch, nothing changes.
- **Rule F, the foot snap.** Each node of a junction end moves along the span direction of its
  node line onto the lattice surface (the triangles of the node grid) of the other part, when
  the move is not more than `JUNCTION_FRACTION` of the end chord. A node with no surface under
  it (a strut behind the foil) gets the move of the nearest node of the end that has one. The
  ring nodes and the collocation points are made again from the moved nodes; the normals stay (a
  node moves in the surface of its part); the gates see the moved lattice.
  Reason: rule E needs the end on the lattice of the other part, and the false strut Fz of 19.18
  decreases (boat, narrow rule C: +0.22, +1.12, +3.80 N as defined, -0.01, -0.11, -0.47 N with
  the snap). The snap needs rule C: with no junction core a snapped foot on a cambered foil
  gives +207 N.

Prototype results with rules D, E, F (far field; the bound-segment value is within 2.2 N of
it, the equal-chords control within 1.1 N):

| shape | captive, 16/8, 32/16, 64/32 x 4, 64/32, 128/32 x 8 | march end, first four meshes |
|---|---|---|
| equal chords, flat | -5.85, -5.90, -5.64, -6.40, -5.97 | -5.75, -5.72, -5.46, -5.58 |
| strut 30 mm ahead, flat | -4.03, -3.87, -3.95, -4.40, -4.55 | -4.34, -4.17, -4.18, -4.23 |
| strut 30 mm ahead, NACA 4412 | -3.52, -3.53, -3.82, -4.21, -4.13 | -3.81, -3.81, -4.01, -4.04 |
| strut 30 mm behind, flat | -7.61, -7.96, -8.21, -8.78, -8.95 | -7.43, -7.72, -7.94, -8.04 |
| strut 30 mm behind, NACA 4412 | -7.59, -7.93, -8.07, -8.64, -8.75 | -7.42, -7.71, -7.82, -7.95 |

The same with and without the wake core (differences below 0.6 N). Strut 30 mm behind with the
rules: strut Fy -364.6 to -366.7 N, strut Fz -0.8 to -1.1 N (flat), -0.8 to -1.9 N (4412).

Record item 13 (new) and its bands, first settings of mine with no source, hard:

- shapes and meshes of the table (four meshes: 16/8, 32/16, 64/32 x 4 and 64/32 x 8), the
  captive solve and the end of a march of 0.7 s (`wake_length_m` 3);
- band 1: for each shape, largest minus smallest captive far-field dFz over the four meshes is
  not more than 1.5 N (prototype 0.5 to 1.2 N; the code of 7ca881a: 3.0 N for the strut ahead);
- band 2: for each shape and mesh, the march-end dFz is within 1.5 N of the captive dFz, both
  from the loads (prototype up to 0.9 N; 7ca881a, equal chords: 0.5, 1.5, 3.3 N);
- band 3: for each shape, largest minus smallest march-end dFz over the four meshes is not more
  than 1.5 N (prototype 0.3 to 0.6 N; 7ca881a, equal chords: 3.0 N);
- kept with no band: strut Fy and Fz, the sum of cause 1.

2026-12-04: the tests `test_march_end_agrees_with_captive_equal_chords` and `test_march_end_agrees_with_captive_unequal_chords` (`tests/validation/test_junction.py`) are deleted (the owner's decision, the test diet). What still holds this: the three bands of item 13 on the record (`test_item_13_band_*` in the same file). What is no longer checked by a test: rules D and E by a live march of the reference against the captive solve, also with the default free wake (design 19.31): the deleted tests marched with the default `free_wake_m` of `hs.Solve`, and record item 13 is made with `free_wake_m=None`.

Tried and not chosen.

- Move the trailing-edge node of the part that ends ahead (mesh only): converges, but adds area
  (strut side force +2 %, strut Fz +1.5 N).
- Wake straight aft: dFz is exactly 0, and the march cannot keep it.
- Only the corners on the junction line stay on the line in the march: -6.48, -7.48, -9.15 N,
  no gain (cause 2: the other corners of the foil count as much).
- The path of the corner without its part along the normal of the ring: the strut is right, the
  foil keeps a sideways part in its plane; +0.24, +0.48 N at 32/16, 64/32, it doubles.
- A single patch triangle with a straight edge: right on a flat foil; on a cambered foil the
  edge is off the ring corners of the foil.
- A balance of the circulation on the junction line as an equation of the system (cause 1): not
  evaluated; it needs chordwise panels of the two parts in line.

Corrections of earlier texts and reports.

- 19.20 said the march is not compared; it is compared now, and the march of 7ca881a is wrong
  at a junction with a sway (cause 4).
- My first report of the remedy gave -6.1 to -6.6 N for the strut ahead. The far-field sum left
  out the move of the junction corner; the right values are in the table.

Limits and what is not covered.

- All numbers are of one T at one state; the reference boat (elevator in the wake of the front
  foil) and the MiniPOC are run in the record, not in the prototype.
- A junction end beside a node line of the other part, a junction with no station on the other
  part (the gate `junction_clearance` reports it) and a junction of two parts on different
  frames get no rule E; the mesh report says it. Not tested.
- Cause 2 is general: a wake of one part that passes near the rings of another part (the
  elevator behind the front foil) has no such exact place; the wake core of 19.15 is the only
  guard there.
- The mechanism of cause 2 is measured (the coefficients add up over seven placements), not
  derived.
- The wake rule in a free wake (stage 2b, particles) is not designed: the rows next to a
  junction must keep the common line while they are rings.

### 19.24 Results of 19.23 (2026-11-23)

The plan `docs/superpowers/plans/2026-11-23-junction-wake.md` built 19.23 in six tasks on the
branch `junction-wake`: rule D (`9dac1a0`), rule F (`7569d1e`, fix round `0338d08`), the geometry
of rule E (`a308df2`, fix round `cad40fc`), rule E in the captive solve and the loads
(`8108ea8`), rule E in the march (`20997ff`), and record item 13 with the texts (this section).
Sections 19.1 to 19.23 are not changed; this section gives each place where the build differs
from 19.23. The scripts and logs of the last task are in
`~/claude-scratch/2026-11-23/junction-wake-sdd/task6/` (not in the repository); the ledger of the
run is `.superpowers/sdd/2026-11-23-junction-wake/progress.md`.

**The record made again.** `pixi run validate-2a --record --items junction_wake --workers 12`:
3657 s, 60 cases, none failed (the sum of the case times is 42502 s; a march of the 64/32 x 8 T
takes up to 2831 s, of the 64/32 x 4 T about 1070 s, under a load average of about 18). In
parallel, from 1085 s after its start, the items 1 to 5 and 8 to 12 with `--workers 8`: 2851 s,
none failed. Then `pixi run -e crosscheck crosscheck-ptera` (item 7, 248 s) and item 6 alone with
`--items craft --workers 1` (11 s, load average 3.5 at the start). All in all 4053 s of wall time
(these times are not in the record).

**Record item 13** (the T of 19.23 with no gap; captive and the end of a march of 0.7 s; surge 6,
heave 0.2, sway 0.5 m/s; dFz in N; the strut Fy and Fz and the sum of cause 1 are of the captive
case with the sway; the prototype column is the captive far field of the table of 19.23):

| Shape | Mesh | Captive, far field | Prototype | Captive, loads | March, loads | March minus captive | Strut Fy | Strut Fz | Sum of cause 1 (m^2/s) |
|---|---|---|---|---|---|---|---|---|---|
| equal chords, flat | 16/8 x 4 | -5.85 | -5.85 | -6.57 | -6.59 | -0.01 | -307.1 | -0.03 | -0.0275 |
|  | 32/16 x 4 | -5.90 | -5.90 | -6.81 | -6.84 | -0.03 | -309.6 | +0.01 | -0.0140 |
|  | 64/32 x 4 | -5.64 | -5.64 | -6.75 | -6.79 | -0.03 | -310.8 | +0.02 | -0.0068 |
|  | 64/32 x 8 | -6.40 | -6.40 | -7.28 | -6.70 | +0.58 | -310.3 | +0.05 | -0.0077 |
| strut 30 mm ahead, flat | 16/8 x 4 | -4.03 | -4.03 | -5.59 | -5.82 | -0.23 | -310.3 | -0.02 | -0.0337 |
|  | 32/16 x 4 | -3.87 | -3.87 | -5.52 | -5.77 | -0.25 | -312.8 | +0.01 | -0.0289 |
|  | 64/32 x 4 | -3.95 | -3.95 | -5.37 | -5.56 | -0.19 | -314.0 | +0.02 | -0.0255 |
|  | 64/32 x 8 | -4.40 | -4.40 | -5.91 | -5.93 | -0.02 | -313.4 | +0.06 | -0.0282 |
| strut 30 mm ahead, NACA 4412 | 16/8 x 4 | -3.66 | -3.52 | -5.21 | -5.41 | -0.20 | -316.3 | +0.10 | -0.0331 |
|  | 32/16 x 4 | -3.59 | -3.53 | -5.43 | -5.65 | -0.22 | -318.8 | +0.15 | -0.0278 |
|  | 64/32 x 4 | -3.78 | -3.82 | -6.01 | -6.12 | -0.12 | -318.4 | +0.40 | -0.0237 |
|  | 64/32 x 8 | -4.11 | -4.21 | -5.82 | -5.89 | -0.08 | -319.5 | +0.20 | -0.0274 |
| strut 30 mm behind, flat | 16/8 x 4 | -7.61 | -7.61 | -8.04 | -8.14 | -0.10 | -364.6 | -0.77 | -0.0348 |
|  | 32/16 x 4 | -7.96 | -7.96 | -8.24 | -8.29 | -0.05 | -365.6 | -0.84 | -0.0192 |
|  | 64/32 x 4 | -8.21 | -8.21 | -8.36 | -8.41 | -0.05 | -366.7 | -0.85 | -0.0115 |
|  | 64/32 x 8 | -8.78 | -8.78 | -9.24 | -8.64 | +0.61 | -365.7 | -1.05 | -0.0078 |
| strut 30 mm behind, NACA 4412 | 16/8 x 4 | -7.55 | -7.59 | -7.98 | -8.10 | -0.12 | -370.6 | -0.69 | -0.0333 |
|  | 32/16 x 4 | -7.78 | -7.93 | -8.09 | -8.17 | -0.09 | -370.2 | -0.63 | -0.0175 |
|  | 64/32 x 4 | -7.70 | -8.07 | -8.09 | -8.20 | -0.11 | -368.7 | -0.27 | -0.0093 |
|  | 64/32 x 8 | -8.55 | -8.64 | -9.09 | -8.28 | +0.81 | -371.8 | -0.82 | -0.0081 |

The three bands (1.5 N, hard, no source):

| Shape | Band 1: captive far field, largest minus smallest | Band 2: march minus captive (loads), largest (mesh) | Band 3: march, largest minus smallest |
|---|---|---|---|
| equal chords, flat | 0.76 | 0.58 (64/32 x 8) | 0.25 |
| strut 30 mm ahead, flat | 0.53 | 0.25 (32/16 x 4) | 0.37 |
| strut 30 mm ahead, NACA 4412 | 0.52 | 0.22 (32/16 x 4) | 0.71 |
| strut 30 mm behind, flat | 1.16 | 0.61 (64/32 x 8) | 0.50 |
| strut 30 mm behind, NACA 4412 | 1.00 | 0.81 (64/32 x 8) | 0.18 |

Each band holds for each shape (prototype: band 1 0.5 to 1.2 N, band 2 up to 0.9 N, band 3 0.3
to 0.6 N; the code of 7ca881a: band 1 3.0 N with the strut ahead, band 2 up to 3.3 N and band 3
3.0 N with equal chords). `tests/validation/test_junction.py` checks the three bands on the
record (15 tests). What the tables show in addition:

- The flat shapes give the prototype far field within 0.01 N on each mesh. The NACA 4412 shapes
  differ from the prototype by up to 0.37 N (strut behind, 64/32 x 4). A possible cause, not
  measured: the snap of the code (R7 to R10 below) is not that of the prototype.
- The 64/32 x 8 meshes fail the gate `step_ratio` on the two parts at 10 m/s only. The gate asks
  for U dt / trailing ring chord from 0.5 to 2 at 4 and 10 m/s (19.3; dt 5 ms). With 8 chordwise
  rings it is 2.86 (chord 0.14 m), 3.08 (0.13 m) and 4.0 (0.1 m) at 10 m/s on the flat shapes
  (NACA 4412 foil: 2.84 and 3.97), and 1.135 to 1.6 at 4 m/s on the five shapes; with 4
  chordwise rings it is 1.421 to 2.0 at 10 m/s on the five shapes, and the gate passes. The
  smallest value is of the NACA 4412 foil with the strut ahead in the two ranges (the flat
  shapes: 1.14 and 1.43). Sources: the final fix wave, `f4_step_ratio.log` (64/32 meshes), and
  the pass before the merge, `~/claude-scratch/2026-11-23/junction-wake-sdd/pass2/p32_ratios.log`
  (all meshes of item 13: the 16/8 and 32/16 meshes give the same values to 4 digits). On the x 8
  meshes the march is farthest from the captive solve for three of the five shapes (0.58 to
  0.81 N). The other meshes pass all gates.
- The sum of cause 1 is -0.0275, -0.0140, -0.0068 m^2/s with equal chords on the first three
  meshes, as 19.23 gives, and -0.0077 at 64/32 x 8. With the strut behind it falls in the same
  way; with the strut ahead it does not fall (-0.024 to -0.034 m^2/s on the four meshes; the
  cause is not measured). It has no band.
- The strut Fy at the sway moves by at most 3.7 N (1.2 %, strut ahead, flat) over the four
  meshes; the strut Fz stays below 1.1 N in size.
- No march has a health line.

**The reference boat and the MiniPOC** (default plans, `wake_core` 1).

Reference boat, captive, surge 6 m/s, sway 0.5 m/s, the change of the total Fz with the sway (N;
x2 and x4: `least_strips` 32 and 64 on the two foils, 16 and 32 on the two struts; x4 is the plan
"fine" of item 12b). The loads at the default plan and at x4 are in record item 12b (also in the
record of `13bf745`); the far field and x2 are not in the record (the probe `boat_dfz.py`, run on
the code of `13bf745` in a work tree and on this code, `boat_dfz_13bf745.log` and
`boat_dfz_now.log`):

| Plan | Far field, 13bf745 | Far field, now | Loads, 13bf745 | Loads, now | Elevator Fz at the sway, 13bf745 | now |
|---|---|---|---|---|---|---|
| default (160 rings) | +0.12 | -0.95 | -1.32 | -2.93 | 79.70 | 77.73 |
| x2 (320 rings) | +3.66 | +5.43 | +1.56 | +3.85 | 84.34 | 84.81 |
| x4 (640 rings) | -0.95 | +3.04 | -5.55 | +3.21 | 83.15 | 83.58 |

The boat does not converge as the T does: the far field moves by 6.4 N over the three plans
(4.6 N before), the loads by 6.8 N (7.1 N before). The change of Fz with the sway of each part
(N, now; not in the record, the probe `boat_parts.py`, `boat_parts.log`, a copy of the probe of
the task review):

| Plan | Front foil, loads | Front foil, far field | Front strut, loads | Front strut, far field | Elevator, loads | Elevator, far field | Rudder, loads | Rudder, far field |
|---|---|---|---|---|---|---|---|---|
| default | -5.31 | -5.59 | +0.08 | +1.89 | +2.46 | +2.75 | -0.16 | 0.00 |
| x2 | -4.73 | -5.46 | +0.03 | +1.90 | +8.77 | +8.99 | -0.21 | 0.00 |
| x4 | -3.60 | -5.59 | -0.05 | +1.91 | +7.13 | +6.72 | -0.26 | 0.00 |

The elevator has the spread: 6.31 N of the 6.78 N of the loads and 6.24 N of the 6.39 N of the
far field. The front foil moves by 1.71 N in the loads and by 0.13 N in the far field; the
front strut and the rudder by 0.14 N or less. The mechanism is not measured on the boat: the
plans x2 and x4 also make the strips of the elevator finer, and no case separates the elevator
from the junction. A possible cause, not measured, is the limit "cause 2 is general" of 19.23
(the elevator is at the z of the front foil, in its wake, and the wake core is the only guard
there). At the default plan rule E moves the elevator Fz from 80.34 N to 77.73 N (-3.2 %;
the record of `cad40fc`, before rule E, against now): the start of the wake of the strut foot
moved 30.6 mm (4.4 mm across the flow), and the elevator is in the wake of the junction. With no
sway nothing changes (the strut has no circulation). The front strut side force converges now
(item 12c, sway 0.5 m/s: -306.77, -312.09, -313.71 and -313.80 N at 4, 8, 16 and 32 strips on the
struts; before -301.86, -305.26, -303.70 and -301.27 N): the default of 8 strips is -0.54 % from
32 strips (was +1.32 %). At the plan "fine" the strut Fy is -319.04 N (was -300.95 N, +6.0 %).

MiniPOC (item 6, captive, incidence 2 degrees, no sway): front strut Fy 21.66 N in the record of
`13bf745`, 21.51 N after rule F, 23.27 N now (+8.2 % for rule E); front strut Fz -7.97, -7.89 and
-8.53 N; elevator Fz -11.29, -11.32 and -10.95 N (-3.3 % for rule E); total Fz -1552.91 to
-1553.25 N, total My 68.67 to 69.25 N m. The cause: the front struts end about 40 mm behind the
trailing edge of the front foil, so the wake of the two foil strips at each strut now starts
40.4 mm farther aft, on the strut foot line. That change of the wake start gives +1.56 N of the
+1.77 N of strut Fy; the path weights give +0.20 N (the review of Task 4, not in the record; the
report of that task gave another cause, which is wrong). The step time is 146.3 ms (MiniPOC) and
85.3 ms (kitefoil), one worker, load average 3.5 (was 149.7 and 88.1 ms; a step time is a state
of the machine, 19.20).

**The other record items against the record of `13bf745`** (the commit before the plan; numbers
that are in the two files; the step times and their conditions are left out; the script
`compare.py`, `compare.log`). The record of the last commit before this task (`20997ff`) is the
same as the new record in each item but item 7 (the cross-check was not made again before) and
the step times of item 6.

| Item | Numbers changed | Largest relative change (value with a size of 1e-3 or more) | Cause |
|---|---|---|---|
| 1 resolution | 20 of 30 | 9.4e-2: heave phase at N 8, 0.0896 to 0.0812 deg; amplitudes 6.6e-4 or less | rule D |
| 2 camber | 10 of 22 | 2.1e-1: heave phase at N 8, 0.0780 to 0.0616 deg; amplitudes 4.8e-4 or less | rule D |
| 3a te_fraction | 30 of 63 | 2.1e-3 (3.3e-2 on a value of 3.4e-5) | rule D |
| 3b first_order | 12 of 12 | 2.6e-3 | rule D |
| 4 step_ratio | 6 of 9 | 1.2e-3 | rule D |
| 5 flap | 0 of 45 | 0 | |
| 6 craft | 50 of 78 | 5.77 (the largest): MiniPOC rudder Fz (each rudder) -0.003 to +0.016 N; then the front strut Mx 1.896 to 2.329 N m (0.23), Fy +7.4 %; kitefoil 0 | rules E, F |
| 7 crosscheck | 44 of 116 | 1.3e-2 on the differences against Ptera (the induced drag at the end, 0.01211 to 0.01195); heave amplitudes 3.7e-4 | rule D |
| 8 default_wake | 9 of 15 | 6.5e-3: total My with the wake of 2 spans; default wake against captive: elevator +1.12 % to +1.31 %, My -2.65 % to -3.21 % | rule D |
| 9 wake_crossing | 13 of 27 | 0.19: elevator, `wake_core` 0, largest one-step difference 71.50 to 57.80 N (steps above 2 %: 14 to 12); with the core 0.374 to 0.373 N; one health line added (R11) | rule D, R11 |
| 10 spanwise | 0 of 16 | 0 | |
| 11 layout | 49 of 280 (MiniPOC only) | 8.5e-2: MiniPOC, `wake_core` 0, saved plan, My 66.11 to 71.74 N m; with the core: Fx +5.9 %, drag -4.2 %, My +3.7 % from 8 times finer | rules E, F |
| 12 junction | 2003 of 2899 | 243 (the largest): the force check difference of the control with no junction core, boat plan "fine", sway 0.25, 0.018 to 4.34; on a load 41: the same control at sway 0.5, total My 23.4 to -939.4 N m (the front foil Fz of that control, default plan, sway 0.5: -679 to -12933 N, 18); rule C: boat fine plan, sway 0.5, front strut Fy -300.95 to -319.04 N | rules E, F |
| 13 junction_wake | new | | |

No band of stage 2a changed state: `pixi run test-validation` passes as at `13bf745` (where it
had 24 tests and no item 13). In item 12 the force-check part changes in 11 cases (for example
"unequal", 2 mm, no junction core: foil to strut): the snap closes the gaps of 12a.

**README numbers outside the record, measured again** (the probe `readme_numbers.py`, this code,
not in the record): the oscillating bands, 8 x 16 against 16 x 16, heave +0.528 % to +0.521 % and
-0.100 % to -0.104 %, pitch +0.505 % to +0.498 % and -0.085 % to -0.088 %; 4 x 16, heave +1.764 %
to +1.746 % and -0.219 % to -0.228 %, pitch +1.639 % to +1.621 % and -0.212 % to -0.221 %; the
2-D Sears band at k 0.25 +1.05 % to +1.04 %; the other 2-D rows and the Wagner row do not change
at the decimals of the table. A wake twice as long (2.33 m) on the 8 x 16 heave case: +0.34 % of
the force along x (no change), +0.10 % of the lift (was +0.11 %). The one-step difference of the
elevator Fz when the first wake rows reach it (item 9 case, 0.10 to 0.14 s): 19.148 N at 0.120 s
(was 18.605 N), equal to 10 decimals with `wake_core` 0. The step time of the reference boat in
a march of 100 steps with sway: 145.9 ms (was 141 ms; `boat_step.py`). The strut Fy of the flat
T at a gap of 2 and 4 mm is now that of no gap, -307.096 N (the snap); at 5 mm, a free tip,
-270.786 N (`gap_fy.py`; before the snap -301.970, -297.128 and -270.786 N).

**The final fix wave** (after the final review of the branch,
`.superpowers/sdd/2026-11-23-junction-wake/final-review.md`, items I1 to I4; the rulings R15 to
R18 of the ledger are in "Differences from 19.23" below). Scripts and logs:
`~/claude-scratch/2026-11-23/junction-wake-sdd/final-fix/` (not in the repository). The record is
of `52f8c26` and is not made again; the fixes change no case of it. Proof: for each craft and
mesh with a junction of the items 6, 8, 9, 11, 12 and 13, and for the kitefoil and the lone wing
of 12d (no junction), the probe `proof_probe.py` saves the nodes, the ring nodes, the junction
records and notes and the arrays of `junction_wake` of the captive geometry (66 cases). 42 of
the 66 cases also save the arrays of each step of a march of 5 steps: 37 with the sway of
0.5 m/s (the 20 meshes of item 13, the 15 T of 12a, and the reference boat at the default plan
of 12b and of the items 8 and 9) and 5 with no sway (the three meshes of the tip plates of 12d,
surge 6 and heave 0.42 m/s; the MiniPOC and the kitefoil at the plan x1, incidence 2 degrees).
The other 24 cases have no march (12b at the plan "fine", 12c, the lone wing, item 11 and the
plans x2 to x8 of the MiniPOC and the kitefoil; `proof_new.log`). At `52f8c26` and with the
fixes the arrays are bit-equal (`proof_compare.log`: 66 cases, 0 of 504 fields different). No
mesh of the record has a junction note, so
`Mesh.snapped_ends` holds the ends of the records and the health line of item 9 keeps its text.
The record page changes in the text of 13f only (the reason of the `step_ratio` failure, made
again with `pixi run validate-2a --page`).

**Differences from 19.23** (rulings of the controller in the run; the ledger
`.superpowers/sdd/2026-11-23-junction-wake/progress.md` gives each with its reason and its cost
if wrong).

- R7, rule F: the ring nodes of the end row are made from the moved nodes and then also move
  along the span direction of their line onto the node grid of the other part. 19.23 says only
  "the ring nodes ... are made again from the moved nodes". Without this the ring nodes of the
  foot were 0.23 to 1.23 mm off the cambered foil (a quarter panel aft on the straight line
  between two snapped nodes), and the gate `junction_clearance` failed on the two front struts
  of the MiniPOC and on the reference boat with 5 chordwise rings on the front foil.
- R8, rule F: the rows between the junction end and the nearest hard point of the strip layout
  move with the end, in proportion to their distance from that hard point, so the strips of that
  segment keep one width (19.13). With the move on the end row only, the end strip of the front
  strut of the reference boat was 4.34 mm longer and the gate `ring_aspect` failed at dt 2 and
  2.5 ms (4.161 and 4.052 against 4.04); now 3.875 and 3.802.
- R9, rule F, with R15 (the final fix wave): when a node line of the other part that can take
  the weld is within `JUNCTION_FRACTION` of the end chord of each end node that has a crossing,
  each end node then moves to the nearest point of that line (the weld), and the mesh makes the
  record; else a note and no record. A node line can take the weld when it is at a hard point of
  the strip layout of the other part (`hard_points`: an end, a flap end, a kink or a junction
  station; R18), or when the moved nodes are already on it within round-off (`_AT_THE_FOOT_M`,
  1e-9 m, no source). The mesh guard `JUNCTION_LINE_TOLERANCE` of the plan is not made. Reason
  for R9: the front struts of the MiniPOC were 0.259 mm beside the foil node line, so a fixed
  tolerance kept rule E off the MiniPOC, and 19.23, cause 2 says a fixed distance must be 0. Cost:
  a strut leans by up to 5 % of its end chord over its last segment (MiniPOC front struts:
  0.707 mm in all). Reason for R15 (the final review, I3): R9 as first built took any node line,
  so where the other part has no section at the junction the place of the weld and the loads
  changed with the strip count, and all gates passed. Measured at `52f8c26` (flat T, strut 30 mm
  ahead, strut at y 20 mm, no foil section there; the review probe `probe_weld`, a):

  | Foil strips | Record or note | Foot y after the mesh | Failed gates | dFz far field | dFz loads | Strut Fz |
  |---|---|---|---|---|---|---|
  | 16 | note, beside 20.000 mm | 20.000 mm | `junction_clearance` | +153.2 N | +149.6 N | -0.00 N |
  | 32 | record, moved 4.615 mm | 24.615 mm | none | -4.49 N | -6.22 N | +3.24 N |
  | 64 | record, moved 4.806 mm | 24.806 mm | none | -4.51 N | -6.01 N | +3.40 N |
  | 128 | record, moved 1.323 mm | 18.677 mm | none | -7.16 N | -8.60 N | -0.91 N |

  The same T with the strut on a node line (y 0) gives -4.03, -3.87, -3.95 and -4.05 N (far
  field). Now each of the four counts gives the state of 19.23: the note "no node line of
  foil at a hard point or at the foot", no record, the foot at y 20.000 mm and the failed gate
  `junction_clearance` (`hs.mesh` refuses the mesh; `f3_states.log`). The six records of the
  MiniPOC and of the reference boat are on junction stations of the other part and do not
  change.
- R10, rule F: the aft corner of the trailing-edge ring of the end row (the ring node aft of
  the trailing edge) is not snapped. It stays on the line of the last panel through the
  trailing-edge node (the same principle as rule D). With it snapped, the bound side of that
  ring was 0.29 mm off its ring: front strut Fz -415 N on the reference boat. So the path of
  rule E starts a fraction of a millimetre off the foil; the core of the path covers it.
- R11, with R16 (the final fix wave): a simulator built with `wake_core` 0 on a mesh with a
  snapped junction end (`Mesh.snapped_ends`: each junction end that the snap moved, with a
  record or with a note only) gives one health line on each captive and prescribed result:
  "wake_core 0 with a junction (<part> on <other>[, ...]): the loads at the junction have no core
  and are not valid (design 19.23)". The loads are computed as before (no refusal). 19.23 has
  no rule for this case; with no core a snapped foot on a cambered foil gives very large loads
  (reference boat front foil Fz -679 to -12845 N at the snap, force check 1036 %). Reason for R16
  (the final review, I2): R11 as first built read the records only, and a foot that is snapped and
  has a note only has the same loads (strut on a hinge frame, NACA 4412 foil, sway 0.5 m/s: foil Fz
  -947.03 N with the cores and -1609.90 N with `wake_core` 0, and no health line; the review probe
  `probe_weld`, b). The text of the line names each snapped end as "<part> on <other>"; for a mesh
  with records only it is the text of R11.
- R12: "the mesh report says it" (19.23, limits) is made so: `GateReport.table()` ends with one
  line for each junction record (part, end, other part, node line, move in mm) and each
  junction note. `Mesh.junctions` and `Mesh.junction_notes` hold the data.
- R14, rule E: an L junction (the end of A on an end line of B and the end of B on an end line
  of A) is one junction: `Layout.junction_line` keeps one row for each unordered pair of node
  lines, so the patch and the path weights are made once.
- R17, rule E (the final fix wave): the triangles of the patch of a side go from its other start
  corner (19.23: "from its other aft corner"): the start corner of the other side of the strip as
  it is then, the aft corner, or the common point of another junction line when that side has
  its patch already. With one patched side nothing changes. Reason (the final review, I1): a
  strip between two junction lines whose parts end behind it gets a patch on its two sides, and
  two fans from the aft corners as built leave a closed loop with the circulation of the
  trailing-edge ring. Measured (a foil of 0.8 m and chord 0.1 m with two struts at y = -h and
  +h, 16/8 x 4, surge 6 and heave 0.2 m/s, no sway, all gates pass; `f1_control_base.log` and
  `f1_control_new.log`):

  | h | Foil strips between the lines | Total Fz, struts of 0.1 m (no patch) | Struts of 0.13 m (behind), 52f8c26 | Struts of 0.13 m, now |
  |---|---|---|---|---|
  | 25 mm | 1 | -225.011 N | -242.967 N (+8.0 %) | -225.011 N |
  | 12.5 mm | 1 | -224.926 N | -229.558 N (+2.1 %) | -224.936 N |
  | 12.5 mm, foil `least_strips` 64 | 2 | -225.560 N | -225.564 N | -225.564 N |
- R18, rule F (on R15, after the final fix wave): the node lines that can take the weld are the
  hard points of the strip layout of the other part (`hard_points`): its junction stations, its
  part ends, its flap ends and its kinks. Each is fixed in the definition, so the place of the
  junction does not change with the strip count (the purpose of R15). R15 named the junction
  stations and the ends only. Cost: a foot within `JUNCTION_FRACTION` of its end chord of a flap
  end or a kink of the other part is welded on that line; no shape of the fleet has one.
- Interface: `loads` and `solve_steady` take `patch_core_m` (the radii of the path pieces);
  `loads` refuses a patch with a wake core and no `patch_core_m`; `free_stream_force` and
  `force_check_differences` take the start corners of the wake (`lead`); the force check reads
  them in each multi-part case (a change at round-off where there is no patch). A step of the
  march with `nu[0] <= 0` also gets `junction_wake`, with the aft corners at the trailing-edge
  nodes.
- The bands of item 13 hold for each shape and mesh (above); no band and no code was changed
  for them.

**Tests.** New: the three bands of item 13 on the record (`tests/validation/test_junction.py`,
15 tests, `validation_slow`); the jobs of item 13, the sign of the sum of cause 1 (-0.0275 m^2/s
at 16 / 8 x 4) and the band arithmetic (`tests/validation/test_reference_script.py`); `tee` (the
test helper and the copy of the record script) takes `chordwise`, and the test that the two give
the same lattice has a case with 8 chordwise rings. `pixi run
test-validation`: 46 passed (no band has a mark); `pixi run test`: 829 passed, 1 skipped; `pixi
run test-cad`: 55 passed; lint and typecheck: no error.
The final fix wave adds: a strip with a patch on its two sides (R17: the second fan starts at
the common point of the first side; the total Fz equals the control within 5e-3 N, measured
5.9e-4 N) and the mirror tests (the L at the +y and at the -y tip of the foil, strut ahead and
behind; the wing between tip plates of 0.13 and 0.08 m, a part with two junction ends; 3e-14 to
2.3e-13 N) in `tests/solver/test_junction_loads.py`; the weld onto a hard point only (R15; the
strut at y 20 mm at 16, 32, 64 and 128 foil strips, and a strut on a node line with no section)
and `Mesh.snapped_ends` in `tests/mesh/test_junction_snap.py`; the health line of a snapped end
with a note only (R16; a strut on a hinge frame) in `tests/sim/test_simulator.py`. `pixi run
test`: 839 passed, 1 skipped; `pixi run test-validation`: 46 passed; lint and typecheck: no error.

**Not done, and limits** (the limits of 19.23 with what the run adds).

- The bands of item 13 and the prototype are of one T at one state (surge 6 m/s, heave 0.2 m/s,
  sway 0.5 m/s). The bands and the limit of 1.5 N have no source.
- A junction end beside the node lines of the other part that can take the weld (farther than
  `JUNCTION_FRACTION` of its end chord after the snap; R9 with R15), a junction end with no
  lattice of another part under it, and a junction of two parts on different frames get no
  record and so no rule E; the gate report table and `Mesh.junction_notes` say it (R12). A foot
  beside a node line where the other part has no section (no junction station) gets the note
  "no node line ... at a hard point or at the foot", the failed gate `junction_clearance` and no
  rule E (R15). Two frames: the snap moves the nodes, there is no weld; this case is tested with
  a load case (the health line of R16), the others are not.
- Cause 2 is general: a wake of one part that passes near the rings of another part (the
  elevator of the reference boat in the wake of the front foil) has no exact place; the wake
  core of 19.15 is the only guard there.
- The mechanism of cause 2 is measured on the T of 19.23 (the coefficients of seven placements),
  not derived. It is not measured on the reference boat.
- A gap, open: the change of the total Fz of the reference boat with a sway does not converge
  with the strips (above: 6.8 N over the default plan, x2 and x4, loads); the elevator has the
  spread; the cause is not measured.
- The wake rule in a free wake (stage 2b, particles) is not designed: the rows next to a
  junction must keep the common line while they are rings.
- No gate compares the moved rings with the stored normals: the normals stay (rule F), and a
  weld of 4 mm turns a ring by 0.51 degrees against its normal (the probe of the review of
  Task 2; not in the record).
- `Junction`, the type of the records of `Mesh.junctions`, is in the public signature of `Mesh`
  but not exported from `hydrosandbox`.
- With no core at a snapped foot on a cambered foil (`wake_core` 0, or `junction_core` 0 of the
  record script) the loads are very large and not valid (record item 12b); the health line of
  R11 with R16 is the only message, and the "no junction core" control has no public setting.
- The weld leans the last segment of a strut by up to 5 % of its end chord (R9).
- Not done in this run: the minors that the final review put to later (an L junction where the
  two ends move, live tests of the bands of item 13, the export of `Junction`). The pass before
  the merge did three of them: `free_stream_force` takes `lead` with no default;
  `kernels.add_patch`, which the captive solve and the march use, refuses a patch with a wake
  core and no `patch_core_m`, and a `patch_core_m` with no `point_part` or `strip_part`; the note
  of the foil end of an L on a cambered foil says that the strut is joined on that end.

### 19.25 Decisions of 2026-11-24: the step function and the state record (Denis: "ok")

Purpose: the reference solver gets one function for one flow step and one record for the state
between two steps (19.10, "Shape of the reference"; 19.16, 19.18 and 19.20, "Stage 2b after this
plan"). The Warp kernels of stage 2b and `advance` of stage 2c (section 6, rules 7, 8 and 13)
then have one thing to match. No result changes and nothing public changes.

**Measured before this plan: the elevator scatter** (the open gap of 19.24; probe of 2026-11-24
on `main` at `83a598e`, scratch `~/claude-scratch/2026-11-24/elevator-probe/`, page
`report.html`). Reference boat, captive, 6 m/s; "elevator dFz" is the elevator Fz with a sway of
0.5 m/s minus the elevator Fz with no sway (far field); the meshes x1 to x8 multiply the least
strip count of each part.

- The cause is one trailing line: the line that starts at the common wake start of the front
  strut and the front foil (rule E). With the sway its net circulation is 0.0331, 0.0298,
  0.0279, 0.0256, 0.0241 and 0.0213 m^2/s at x1, x1.5, x2, x3, x4 and x8: not converged, and 3 to
  11 times a line of the foil wake near it (0.0088 to 0.0019 m^2/s). The straight wake puts it
  0.9 mm from the plane of the elevator; it crosses the elevator 60 mm to starboard of its
  centre. Its core radius is in proportion to the strip width (19.15).
- Parts left out (x1, x1.5, x2, x3, x4): whole boat +2.75, +9.07, +8.99, +7.59, +6.72 N; with no
  front strut -1.75 to -2.14 N (converges); with no front foil +10.83 to +11.51 N; with no
  rudder +4.53 to +10.96 N.
- The elevator moved along z: at 20 mm and more the five meshes agree within 1 N (x4: 6.40 N
  with 20 mm up, 6.81 N with 20 mm down); at 10 mm and less they do not.
- The elevator moved along y in steps of 2.5 mm: on x1 the value goes between -1.9 and +13.9 N
  with a period of 27.5 mm, the width of one elevator strip. About a straight line the scatter
  is 3.8 N (rms) on x1, 1.1 N on x2 and 1.0 N on x4: it does not fall from x2 to x4. On x1 the
  elevator load changes by 11 N between a sway of 0.50 and 0.55 m/s (the load is about 78 N).
- `wake_core` 0, 0.25 and 0.5 give a spread of 17 to 57 N over the five meshes; 1 gives 6.3 N; 2
  gives 1.8 N; 4 gives 0.3 N, with a value (5.9 N) below the two heights that converge.
  `walree1999` §5.2 says of a larger value that "the induced velocity reduces too much".
- Second finding, not examined: the loads and the far field of the elevator agree within 0.5 N
  up to x4 and differ by 2.4 N at x6 and 5.5 N at x8.
- Not measured: the limit of the circulation of the junction line; the height of a wake that
  moves with the flow; other speeds and angles. No remedy is decided. The particle wake of
  stage 2b gets a test from this probe: the sweep along y must give a smooth curve.

**Approaches.**

1. Taken: the step and its state in the reference, `march` as a loop over the step. Each phase
   is a function on arrays, so each has a Warp twin, and a run can stop and go on.
2. Not taken: keep the loop of `march` and add only a save and a restore of its local values.
   It is less work, but the wake phase stays inside the loop and has no twin.
3. Not taken: write the Warp step first and make the reference follow it. The Warp kernels then
   have no oracle while they are written (19.8: the reference comes first).

**Decisions.**

1. **The state record, `FlowState`** (`hydrosandbox.solver.reference`): the count of steps done;
   the wake rows and their circulation, the newest row first; the circulation, the start
   corners (`JunctionWake.lead`), the geometry before the aft corners and the flap angles of
   the last step done; the stored inverse with its key (the joint angles and the aft-corner
   offsets); the mark "no wake, said once". A new state has no step done and no wake row.
   `copy()` gives a snapshot that shares no array that a step writes.
2. **The settings record, `FlowSettings`**: `dt_s`, `te_fraction`, `wake_length_m`,
   `density_kgm3`, `wake_core`, checked when the record is made (the checks of `march` today).
3. **The step function, `step(layout, settings, state, inputs)`**: one flow step, the six
   phases of `march` in the same order and with the same arithmetic. `inputs` holds `nu` (6,),
   the angles and the gust function of this step; the time is the step count of the state times
   `dt_s`. It returns the circulation, the loads, the geometry of the step, the wake and the
   patch as the fields need them, and the health texts of this step with no step number. The
   state is written only when the step is done. A step that has a fault (a value that is not
   finite, a singular matrix) returns the fault text and leaves the state as it was (section 6,
   rule 13: "holds the last valid state").
4. **One record for the wake of a step, `StepWake`**: the wake ring corners, their core radii
   and parts (or none), the `JunctionWake` and the core radii of its patch (or none). The wake
   phase makes it; the matrix (`kernels.add_patch`, `kernels.solve_steady`), the right side and
   the loads take it, so one step cannot give two different wakes to its phases. The record
   refuses a patch with a wake core and no patch core, and core radii with no parts; the two
   guards of the pass before the merge (`kernels.add_patch`, `loads.loads`) go into it. The
   captive solve makes the same record from the straight wake.
5. **`loads` takes arrays**: the onset at the segment middles, (M, 3), in place of a function.
   The caller makes it with the same function as before, so the values are the same.
6. **`march` is a loop over `step`.** It takes an optional state and returns the state after
   its last step done. A march of N steps and a march of N1 steps followed by a march of
   N - N1 steps from the returned state give the same arrays, bit for bit. The health lines of
   each march are made from its own steps: a range of steps with no forward motion that crosses
   the cut gives one line in each part.
7. **The wake buffer.** The state holds the wake rows as arrays of the rows that exist; the
   reference has no fixed capacity. The fixed size of the device arrays, and what occurs when
   they are full, are decisions of the plan of the Warp kernels.
8. **The captive period** (19.17 and 19.20; `walree1999` §5.2, the entry step): decision 6 is
   what it needs, a march with the motion held and then a run that goes on from that state. Its
   public form comes with the free flight of stage 2c. `Simulator.captive`,
   `Simulator.prescribed`, `hs.Config` and `Result` do not change.
9. **The lean of a welded end is a value, not a gate.** `Junction` gets `lean_rad`: the largest
   angle, over the nodes of the end, between the line from the node of the nearest hard point
   to the end node before the foot snap and after it. The gate report gives it in degrees in
   the text of the junction. No source gives a limit (19.24: 5 % of the end chord over the last
   segment), so there is no limit and no gate. `Junction` is exported from `hydrosandbox`.
10. **Small corrections** left by the review of the pass before the merge: the help text of
    `--page` (the page of item 13f reads the meshes that the code makes); the docstring of
    `_ratio_text`; the test style at `tests/solver/test_junction_loads.py` (three blank lines,
    `not np.allclose` with `atol=0.0`); one short line of the README.

**Proof.**

- A probe runs on the commit before the plan and on the last commit: each march and each
  captive case of a list (the reference boat with a sway, a heave and a flap motion; the
  MiniPOC; the kitefoil; the five T shapes of item 13; a run with a gust; a run with steps of
  no forward motion; a run with a wake shorter than one row). Each array of each `Result` is
  equal bit for bit, at one thread count (another count gives other bits). A difference is
  reported with its size; it is not accepted without a decision. A run that ends on a fault
  cannot be made through the public interface: the tests of the march keep these cases.
- `docs/validation/stage2a.json` and `tests/validation/data/stage2a_reference.json` are not made
  again, and `pixi run test-validation` passes against them.
- Tests: the march in two parts (decision 6), with a wake that is cut by `wake_length_m` and
  with a junction; the state after a fault is equal to its copy before the step; `copy()`
  shares no written array; `StepWake` refuses the two cases of decision 4; `lean_rad` of the
  front strut of the reference boat and of a strut with no move (0).

**Not in this plan.** The Warp kernels and the public `state` and `advance`. A captive case that
marches until the loads settle (section 12). A remedy for the junction line. An L junction
where the two ends move. Live tests of the bands of item 13. The shape of `Result`, the case
mappings as tuples of pairs, one identity of the code in `made_by`, and the page maker of
`scripts/validate_stage2a.py` in its own module (the carry-over of 19.12 to 19.20).

### 19.26 Results of 19.25 (2026-11-24)

The plan `docs/superpowers/plans/2026-11-24-stage2b-step.md` built 19.25 in four tasks on the
branch `stage2b-step`: the wake record and `loads` with arrays (`0449b1c`), the step function
and the state record (`9c35aab`), the lean of a welded end and the small corrections (`b04e52b`,
fix round `eee5a49`), and the results (this section). A final review and one fix wave came
after the four tasks (code: `2233f5a`). Sections 19.1 to 19.25 are not changed; this section
gives each place where the build differs from 19.25. The scripts and logs of the last task are
in `~/claude-scratch/2026-11-24/stage2b-step-sdd/task4/`, those of the final review in
`final-review/` and those of the fix wave in `final-fix/` of the same folder (not in the
repository).
The records of the run (ledger, task reports, reviews) are kept in
`~/claude-scratch/2026-11-24/stage2b-step-sdd/workspace/` (ruling P5); the ledger is
`progress.md` in that folder.

**What was built** (the modules are in `hydrosandbox.solver.reference` unless a path is given).

- `wake.py`: `StepWake(corners, core_m=None, part=None, junction=None, patch_core_m=None,
  patch_part=None)` (decision 4), frozen. It stores each array as a read-only copy, and
  `patched` is True for a junction with one patch triangle or more. It refuses a wrong shape,
  core radii with no parts (and parts with no radii), patch radii with no `junction`, and a
  patch with a wake core and no patch core (`InvalidGeometry`, with `field` and `value`).
  `check_point_part(site, wake, point_part)` is the refusal of a consumer (not exported).
- `kernels.py`: `add_patch(matrix, geometry, te_ring, wake, *, point_part=None)` and
  `solve_steady(geometry, te_ring, onset, wake, *, point_part=None)` take a `StepWake`.
- `loads.py`: `segment_middles(geometry)` gives the middles (M, 3) of the bound segments, the
  load points. `loads(layout, geometry, gamma, gamma_rate, middle_onset, wake, wake_gamma,
  density_kgm3, middle_velocity=None, *, junction_core=0.0)` takes the onset at these points as
  an array and the wake as a `StepWake` (decision 5).
- `step.py` (new):
  - `FlowSettings(dt_s, te_fraction, wake_length_m, density_kgm3, wake_core)` (decision 2),
    frozen, checked when it is made.
  - `StepInput(nu, angles, gust=None)`: the inputs of one step.
  - `FlowState` (decision 1): `steps_done`, `wake_rows`, `wake_row_gamma`, `gamma`, `lead`,
    `moved`, `flap`, `inverse`, `inverse_key`, `no_wake_said`; `FlowState.start(layout)` and
    `copy()`. `inverse_key` is the joint angles, the aft-corner offsets (S, 2, 3) and the
    `wake_core` of the step that made the inverse (ruling P7).
  - `StepOutput(time_s, gamma, loads, geometry, wake, wake_gamma, patch_gamma, health)` and
    `StepFault(time_s, health)`: the two results of a step. The arrays of `StepOutput` are
    read-only.
  - `WakePhase` and `march_wake(layout, settings, state, moved, nu)`: the wake phase of a march
    step. It makes new arrays and does not write the state.
  - `straight_step_wake(layout, geometry, junction, nu, length_m, wake_core)`: the wake phase
    of the captive solve, the same `StepWake` from the straight wake.
  - `step(layout, settings, state, inputs)` (decision 3): returns `StepOutput` or `StepFault`.
  - Moved from `march.py` with the same arithmetic: `onset_of_body`, `collocation_onset`,
    `wake_advance`, `right_side`, `aft_corners`, `TE_FRACTION_RANGE`, `NO_FORWARD_MOTION`,
    `check_wake_core`. Two texts changed: the docstring of `TE_FRACTION_RANGE` names
    `FlowSettings` in place of `march`, and `right_side` takes a `StepWake` (since `0449b1c`).
- `march.py` keeps `MarchInput`, `MarchOutput` (new last field `state`) and
  `march(layout, inputs, settings, *, state=None)`, a loop over `step` (decision 6). `march`
  checks `nu` (N, 6) and the count of `angles` (owner `march`) and adds the step number of the
  state to each health text.
- `hydrosandbox.sim.simulator`: `Simulator.prescribed` makes one `FlowSettings`;
  `captive_solve` calls `straight_step_wake`; `CaptiveSolve.wake` is the `StepWake`.
- `hydrosandbox.mesh.junctions`: `Junction.lean_rad`, after `moved_m` (decision 9). The text
  of a junction in the gate report ends with `, lean <d> deg`. `hs.Junction` is exported
  (`docs/interface.md` made again by `scripts/interface_summary.py`).
- The small corrections of decision 10: the help text of `--page`, the docstring of
  `_ratio_text`, the README line. In `tests/solver/test_junction_loads.py` the check
  `not np.allclose(..., atol=0.0)` is now `np.max(np.abs(nodes - with_lead)) > 2.0` (measured
  2.0089 N). The place with three blank lines was deleted with a guard test in `0449b1c`.

**Proof.** `proof.py` of `~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/` runs 24 cases
through the public interface (`hs.build`, `Simulator.captive`, `Simulator.prescribed`) and the
craft makers of `scripts/validate_stage2a.py`:

- The reference boat, default plan: two captive cases (sway, heave, flap and rake; a pitch
  rate) and six marches (sway, heave, flap and a yaw step; rake held; a gust; steps with no
  forward motion; a wake of 0.6 m with no core; a wake of 0.001 m, shorter than one row).
- The MiniPOC and the kitefoil: captive, and a march of 40 steps.
- The five T shapes of record item 13 at 32/16 x 4, and the strut 30 mm ahead with NACA 4412
  at 16/8 x 8: captive, and a march of 30 steps.

It compares 334 fields: the total wrench, the health lines, the times, the wrench and the strip
forces of each part, and the arrays of `Result.fields`. The base file is of `83a598e` at
`OMP_NUM_THREADS=8`. Two runs at 8 threads are bit-equal (0 different; the controller, at the
start of the run: the ledger). Another thread count gives other bits: the base file (8 threads)
against the code of `eee5a49` at 3 threads gives 224 of 334 fields different, the largest
absolute difference 1.091e-11 N (the total wrench of the case "boat march short wake no core";
`~/claude-scratch/2026-11-24/stage2b-step-sdd/proof/threads.log`). On `2233f5a`, the last code
commit (the fix wave), the probe at 8 threads gives `24 cases, 334 fields, 0 different`
(`final-fix/proof.log`; also on `0449b1c`, `9c35aab`, `b04e52b` and `eee5a49`).
The record files do not change: `git diff 83a598e -- docs/validation/stage2a.json
tests/validation/data` prints nothing.

**Tests.** New: `tests/solver/test_step_wake.py` (the refusals of `StepWake`) and
`tests/solver/test_step.py` (37 tests in the two files): the march in two parts, with a wake
cut by `wake_length_m`, a junction with a patch, a joint angle that changes at the cut and a cut
inside the steps with no forward motion; steps one by one against the march; a fault in `nu`
and a fault in the loads; a march from a state with a fault; `copy()` (also the two arrays of
`inverse_key`); a march of no step; the health texts of a step; "no wake" said once for a
state; the refusals of `FlowSettings`; `straight_step_wake` against the kernels. The fix wave
added three: a step with another `wake_core` from a state gives, bit for bit, the step from the
same state with no stored inverse, and the key then holds the new value; the inverse is used
again while its key stays (a count of the calls of `assemble`); the arrays of `StepOutput` are
read-only. In `tests/mesh/test_junction_snap.py`: six tests of the lean, at end 0 and at end 1,
with and without a node row at the hard point, and one test of `hs.Junction`. The runs of the
fix wave (`final-fix/`): `pixi run test`: 881 passed, 1 skipped; `pixi run test-validation`: 46
passed; `pixi run test-cad`: 55 passed; lint and typecheck: no error.

**Step time** (a measurement, no limit). The reference boat, default plan, surge 6 m/s, sway
0.5 m/s, steps of 5 ms; `Result.step_time_s`, the mean wall time of one flow step;
`OMP_NUM_THREADS=8`; the machine of the run. The base is a worktree of `83a598e`; the head is the
code of `eee5a49`. The logs are in `~/claude-scratch/2026-11-24/stage2b-step-sdd/task4/`. The
first series (`step_time.log`, script `step_time.py`): 200 steps, in the order base, head, base,
head, base, head.

| Tree | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) | Mean (ms) | Spread (ms) |
|---|---|---|---|---|---|
| `83a598e` (base) | 186.810 | 167.508 | 168.729 | 174.349 | 19.302 |
| `eee5a49` (head) | 187.312 | 185.531 | 188.044 | 186.962 | 2.513 |

The series of the controller of the run, after the first series (runs alternated, in pairs):

| Log | Steps | Order | Base (ms) | Head (ms) |
|---|---|---|---|---|
| `step_time_controller.log` | 200 | base first, 6 pairs | 186.516, 170.948, 169.335, 170.527, 169.313, 169.033 | 186.266, 184.785, 187.425, 187.049, 184.953, 185.788 |
| `step_time_reverse.log` | 200 | head first, 3 pairs | 180.79, 178.46, 180.71 | 190.50, 188.71, 189.74 |
| `step_time_lengths.log` | 200 | base first, 2 pairs | 180.21, 176.72 | 190.20, 188.55 |
| `step_time_lengths.log` | 150 | base first, 2 pairs | 173.11, 173.30 | 173.41, 172.70 |
| `step_time_lengths.log` | 100 | base first, 2 pairs | 141.48, 140.13 | 147.28, 147.04 |

- 200 steps, 14 pairs: the head is 184.8 to 190.5 ms in all 14 runs. The base is 167.5 to
  180.8 ms in 12 runs, and 186.8 and 186.5 ms in the other 2 (the first base run of
  `step_time.log` and of `step_time_controller.log`). In the other 12 pairs the head is 9.0 to
  19.3 ms (about 5 to 11 %) above the base, in the two orders of the runs.
- 150 steps: no difference is measured.
- 100 steps: the head is 4 to 5 % above the base (5.8 and 6.9 ms).
- A profile of 100 steps (cProfile, script `profile_step.py`, its lines in
  `step_time_lengths.log`): 400 calls of `induced_velocity` and 1 inverse on the two trees;
  14.902 s against 14.978 s; 732,064 against 735,189 function calls.
- The logs give 3,793 wake rings at the end of each run of 100, 150 and 200 steps (the length
  of `Result.fields.wake_gamma`, which holds the wake rings and then the patch triangles). The
  mean total time of the march (`total` in `step_time_lengths.log`) of the base is 14.085 s,
  25.985 s and 35.700 s at 100, 150 and 200 steps: 0.238 s for each step from 100 to 150 steps
  and 0.194 s from 150 to 200. The head: 14.720 s, 25.965 s and 37.885 s: 0.225 s and 0.238 s.
  These values are differences of the totals of different runs, not times of steps of one run.

The final review measured the step time again (logs `per_step.log`, `per_step2.log` and
`original_scripts.log` in `final-review/`): the same case, 200 steps, `OMP_NUM_THREADS=8`, a
new worktree of `83a598e` (base) against `8d11779` (head), runs alternated in pairs, base first.
`per_step.py` and `per_step2.py` also time each step; `per_step2.py` also reads the minor page
faults and the system and user time of each step (`getrusage`). The mean of a run:

| Log | Allocator | Pairs | Base (ms) | Head (ms) |
|---|---|---|---|---|
| `per_step.log` | default | 3 | 191.24, 188.37, 187.06 | 189.15, 186.48, 192.03 |
| `original_scripts.log` (`steps_time.py` of Task 4) | default | 2 | 189.87, 194.60 | 190.67, 195.57 |
| `per_step2.log` | default | 1 | 190.93 | 190.59 |
| `per_step2.log` | `MALLOC_MMAP_THRESHOLD_=33554432 MALLOC_TRIM_THRESHOLD_=536870912` | 2 | 170.82, 168.28 | 168.11, 171.47 |

- Today the two trees have the same step time. Head minus base is -2.1, -1.9, +5.0, +0.8, +1.0
  and -0.3 ms in the six pairs with the default allocator, and -2.7 and +3.2 ms in the two
  pairs with the two thresholds fixed: -2.7 to +5.0 ms in the 8 pairs.
- A new worktree does not make a base run slow: the six base runs with the default allocator
  after the new worktree of the final review are 187.1 to 194.6 ms.
- The time of one step is constant when the wake is full. With the default allocator, steps 0
  to 79 (the wake grows) have a mean of 128.3 to 131.2 ms on the two trees (`per_step.log`,
  `per_step2.log`). In each run of `per_step.log`, the median of steps 100 to 149 and the median
  of steps 150 to 199 are 223.0 to 233.7 ms and differ by 0.1 to 3.3 ms. The state has 79 wake
  rows of 48 rings (3,792 rings) after step 79 and after each step that follows (steps numbered
  from 0; `final-fix/wake_rows.log`). Thus the mean of a run grows with its length only because
  the first 79 steps are shorter.
- Two regimes, and the code revision does not select them (in `per_step2.log` the two trees
  have the faults with the default allocator and no fault with the two thresholds fixed). With
  the default allocator, each step from 100 to 199 has a median of 13,452 (base) and 13,789
  (head) minor page faults and 20.0 and 21.0 ms of system time (`per_step2.log`). With the two
  thresholds fixed there are 0 faults and 0.0 ms of system time, and the mean of a run is 168.1
  to 171.5 ms on the two trees.
- The march runs on one thread: with the default allocator a step from 100 to 199 has a median
  of 208.8 ms (base) and 209.7 ms (head) of user time and 229.1 and 230.5 ms of wall time
  (`per_step2.log`); user and system time together are about the wall time.
- Measurement and reading. The base values of Task 4 (167.5 to 171.0 ms in 7 of the 14 runs at
  200 steps) are near the values with no faults, and its head values (184.8 to 190.5 ms) are
  near the values with faults. That the base runs of Task 4 were in the regime with no faults
  is the reading of the final reviewer from these equal numbers; no log of Task 4 has a count of
  faults. What put the base tree in that regime in those runs is not found, and the values
  176.7 to 180.8 ms are not explained.
- With the two allocator thresholds fixed the reference is about 10 % faster in this march
  (168.1 to 171.5 ms against 186.5 to 195.6 ms); no change is made (outside the plan).

Conclusion: no cost of the new code for each step is measured. The measured difference of one
pair (`per_step2.log`, default allocator) is 337 page faults for each step (13,789 against
13,452), about 0.5 ms at the 1.5 microseconds of system time for each fault of that log (20.0
ms for 13,452 faults); this is inside the spread.

**Differences from 19.25**, each with its reason.

- Decision 9, the point of the lean (ruling P4). Decision 9 says "the node of the nearest hard
  point". The lattice has no node row at a free tip with a tip inset: the first row is a quarter
  strip from the tip (at eta 0.0303 on the strut of the plan test and on the reference front strut,
  at their strip counts), so no row has a share of 0. There the lean is measured from the point
  where the line through the two rows nearest to the hard point reaches a share of 0. The rows move
  in proportion to their share, so this point gives the turn of the node lines of the segment. With
  the first row as the point, the plan test (a strut at y 1 mm, 0.45 m long) gives 0.002292 rad and
  not atan2(0.001, 0.45) = 0.002222 rad (the eta and the two angles: `task-3-report.md` in the
  folder of the records of the run). The point is exact for a straight last segment only. Where a
  row has a share of 0 (a hard point with a node row, such as a kink), that row is the point
  (`mesh/junctions.py`, `_lean`).
- The angle is `atan2(|a x b|, a . b)` (ruling P3). Decision 9 gives the angle, not the formula.
  The ledger gives a round-off of about 1e-8 rad near 0 for `arccos` of a dot product, and the
  plan test of a strut with no lean asks for 1e-12 rad.
- The reference boat: the lean of the front strut is 0.00 deg (its foot moves 4.340 mm along
  its node lines only) and of the rudder 0.00 deg (no move). A lean above 0 comes from a side
  move of a weld: the tests use a strut with a foot moved 1 mm to the side.
- The test of a fault in the loads. The plan asked for a surge of 1e200 m/s. That gives no
  fault (`task-2-report.md`): the first wake row starts about 1e197 m behind the trailing edge,
  the cut drops each row, and the loads stay finite. The test uses a gust of 1e160 m/s with a
  surge of 7 m/s: the circulation is finite, the loads overflow, and the step made a new
  inverse before the fault.
  It asserts the fault text, that the state is equal to its copy before the step (the stored
  inverse and its key too), and that the next valid step gives the values of a march of 6 steps
  bit for bit (`tests/solver/test_step.py`).
- `step` makes each array that it puts into the state read-only, and `FlowState.start` and
  `copy()` give read-only arrays. 19.25 does not ask for this. NumPy then refuses a write in
  place, and `StepOutput.gamma` and `wake_gamma`, which are arrays of the state, are safe to
  give out. `StepOutput.patch_gamma` is a copy and is read-only too (the fix wave: one rule for
  the arrays of a step result). `copy()` shares `moved` (a frozen `Geometry` with read-only
  arrays).
- Decision 1 gives the key of the stored inverse as the joint angles and the aft-corner
  offsets. The key also holds `wake_core` (ruling P7): with a junction patch the matrix holds
  the core radii of the patch, which `kernels.patch_core` makes from `wake_core`, and a state
  can go on with other settings.
- The refusals of the settings have the owner `FlowSettings` in place of `march`, with the
  site where the record is made. `FlowSettings` stores the checked values as floats.
- The guards of decision 4. The owner in each refusal text of the record is `StepWake`. The
  text of the patch guard is the text of the old guard of `kernels.add_patch` with "the matrix
  and the loads put the core of the wake on the patch" in place of "the loads put ..." (the fix
  wave): the record feeds the matrix and the loads. The part
  of the old guard of `add_patch` on `point_part` cannot go into the record (the record has no
  points): `check_point_part` of `wake.py` gives one refusal (`InvalidGeometry`, field
  `point_part`) for its three consumers, `add_patch`, `solve_steady` and `step.right_side`.

**Limits and not done.**

- A state does not record the settings or the layout that made it (ruling P7). Since the fix
  wave, `wake_core` is in the key of the stored inverse (`step.py`, `step`, the key test before
  `assemble`): with a junction patch the matrix depends on `wake_core` through the patch core
  radii (`kernels.add_patch`, `kernels.patch_core`), and a step with another `wake_core` makes
  the matrix and the inverse again. The size of the defect that this closes, from the probe of
  the final review (`final-review/probe_state.log`, probe 1; the T with the strut 30 mm ahead,
  5 steps with `wake_core` 1.0, then one step with 2.0, against the same step from a copy of
  the state with no stored inverse): a largest difference of `gamma` of 5.984e-03 m^2/s (the
  largest `gamma` is 9.586e-02 m^2/s), a largest difference of the part wrench of 7.348 N, and
  no health text. From 1.0 to 0.0 the difference was 0 on that mesh.
- Still open (the docstrings of `FlowState`, `step` and `march` say it): a state of another
  layout with the same shapes is accepted with no message (probe 2: a largest difference of
  `gamma` of 9.233e-03 m^2/s against a new inverse); another `dt_s` gives a time that is not the
  time that went by (`steps_done * dt_s`; probe 10: 4 steps of 5 ms, then one step of 2.5 ms,
  gives `time_s` 0.01 s after 0.020 s). No caller does this today. The refusal of a state with
  other settings or of another layout is left to the plan of stage 2c (ruling P7).
- `StepInput` has no shape check: a direct caller of `step` with a `nu` that is not (6,) gets a
  NumPy error, not a refusal. `march` checks `nu` before it calls `step`.
- The fix wave closed the minors 2, 3, 6, 8, 12 and 13 of the triage of the final review (the
  text of the patch guard, the key of the inverse, the arrays of `inverse_key` in the test of
  `copy()`, the README line, the step-time text). The other minors of the reviews, put to
  later:
  - `tests/solver/test_step_wake.py` has no case for `patch_part` with no `patch_core_m`, for
    a `patch_part` of a wrong shape and for `corners` with a wrong count of dimensions, and no
    test asserts the `value` of the refusal data.
  - The test of a march of no step from a given state does not assert that the state is the
    same object, the geometry and the empty patch arrays.
  - In `march`, the branch `junction is None` is not used (a march step always has a junction);
    it is there for the type of `StepWake.junction`.
  - `test_the_lean_is_in_the_text_of_the_gate_report` repeats a part of another test.
  - The docstring of `_lean` does not say that the extended point is a value for the report,
    not a node. No test holds "the two rows nearest to the hard point" for a strut with a
    gentle bend below `KINK_RAD`: there the rows are not on one line, and another pair of rows
    gives another point.
- The list "Not in this plan" of 19.25 still holds.

**For the Warp plan and for the plan of stage 2c** (observations of the final review; no change
in this branch; ruling P8; each is checked against the code of the fix wave).

1. Host values in the inputs (`step.py`, `StepInput`, `step`): `angles` is a mapping by
   `Signal` and `gust` is a function. `step` calls the gust two times, at the collocation
   points and at the segment middles. The twin needs the gust as arrays at these points or as
   a kernel.
2. Sizes that change with the data: the count of wake rows (`step.py`, `march_wake`: a row is
   added, the cut drops rows), and the count of patch triangles and of weighted segments
   (`junction.py`, `junction_wake`: a Python loop over the junction lines, the sign of `gap`,
   a mask on the points of the path). They can change from one step to the next when `nu` or a
   joint angle changes. The patch needs a decision as the wake buffer does (decision 7).
3. The stored inverse does not help in free flight (`step.py`, `step` and `aft_corners`): the
   key holds the aft-corner offsets, which change with `nu` (`dt_s * onset . t`). When `nu`
   changes at each step, each step makes the matrix and the inverse again.
4. Five fault exits between the phases (`step.py`, `step`: `nu`, the angles, a singular
   matrix, `gamma`, the loads). On the device each is a read on the host; one test at the end
   gives the same fault text only with one flag for each phase.
5. The state is replaced, not written in place (`step.py`, `step`, the write at the end). The
   newest row first comes from a new array of all rows at each step (`march_wake`,
   `np.concatenate`). A ring buffer written in place needs two buffers or a late write to keep
   "a fault leaves the state as it was".
6. `FlowState.moved` is a whole `Geometry` (`step.py`); `step` reads only its `collocation`,
   `seg_start` and `seg_end`.
7. Three marks of "no step done" (`step.py`, `step` and `march_wake`): `steps_done == 0` (zero
   `gamma_rate`), `moved is None` (zero point velocities and flap rates), `lead is None` (no
   row shed). `FlowState.start` sets the three together and `FlowState` has no check. A state
   made by hand (`sim.state(trim)` of 2c) must say which mark it sets.
8. `StepFault` has no loads and the state does not keep the last loads (`step.py`). Rule 8 of
   section 6 (`advance` always returns the same `Outputs`) then needs a carry in the state of
   2c.
9. `FlowState.copy()` copies the R x R inverse (`step.py`). No array of the state is written in
   place, so a copy could share each array as it shares `moved`.
10. M2: `hydrosandbox.solver.reference` exports the function `step` with the name of the module
    `step.py` (`reference/__init__.py`). `import hydrosandbox.solver.reference.step as m` gives
    the function (`final-review/probe_state.log`, probe 8), so the tests reach the module with
    `importlib.import_module`. `march` has the same form. The Warp plan must not copy it.
11. M3: three ways are left to give parts of a wake that do not belong together. `wake_gamma`
    is not in `StepWake`, and no consumer checks its length against `wake.corners`
    (`kernels.induced_velocity` only reshapes it). `straight_step_wake` (`step.py`) takes the
    junction and the geometry that it comes from as two arguments. `StepWake` (`wake.py`)
    accepts a patch core with no wake core (probe 11).
12. M5: a march from a state that has a fault at its first step (`march.py`, `march`) gives
    the wake of the state, an empty patch and `Layout.geometry()` at zero angles
    (`MarchOutput` says it; probe 6). The caller of 2c must not read the fields of such an
    output.

**Rulings of the controller in this run** (the ledger of the run, `progress.md` in
`~/claude-scratch/2026-11-24/stage2b-step-sdd/workspace/`):

- P1: Task 3 finds the two places of test style by their content, not by a line number.
- P2: a test that the plan gives as a comment or in words gets real assertions; a test with no
  assertion is a defect.
- P3: `lean_rad` is `atan2(|a x b|, a . b)`, not `arccos`.
- P4: with no node row at the nearest hard point, the point of the lean is where the line
  through the two rows nearest to it reaches a share of 0 (above).
- P5: the records of the run are archived in the scratch folder named above; the workspace in
  the repository is deleted after the final review.
- P6: the minors of the review of Task 4 in the text of 19.26 and the README are corrected in
  its fix round; they do not extend the loop if the re-review finds them still open.
- P7: I1 of the final review in the narrow form: `wake_core` in the key of the inverse, the
  comment and the docstrings; no refusal of a state with other settings (a 2c decision).
- P8: the nine design observations of the final review and its M2, M3 and M5 go into 19.26 as
  a list for the Warp plan and the 2c plan; no code change in this branch.

### 19.27 Decisions of 2026-11-24: the Warp engine of the lattice step (Denis: "warp", "1", "ok 1")

Purpose: the flow step of the reference (19.25, 19.26) gets a twin on the GPU, and the simulator
can run a case on it. This is the first real-time engine: the vortex-ring lattice with the linear
ring wake, the model of `walree1999`. The particle wake (9.3, 9.4) comes after it and adds to the
two engines. Words of Denis: a public GPU engine; "gpu can be mandatory, no warp cpu (except if
you need it for debug)"; "default should be gpu"; for the solver, "do the better design".

**Measured before this plan** (2026-11-24, `main` at `7095212`; scripts and logs in
`~/claude-scratch/2026-11-24/warp-recon/`: `solve_spike.py`, `dump_systems.py`, `gpu_solve.py`,
`inverse_table.py`, `captive_solve.py`, `trajectory.py`, `candidates.py`, `gpu_candidates.py`,
`jacobi.py`, `jacobi_gpu.py`; the check of this section by a builder with its two probes:
`builder-check.md`, `builder_check_form.py`, `builder_check_rho.py`).

- The second spike (19.1) found that the stored inverse of each rigid group with 2 iterations
  gives a residual of 2e-7. That was before rule D (19.23): the aft corners of the trailing-edge
  rings now follow the body velocity, so the matrix of a step differs from the stored one.
  Measured on the systems of a reference step with a manoeuvre (surge +/- 30 %, sway, heave,
  pitch and yaw rate) and each joint at 5 degrees and 1 Hz: the spectral radius of
  `I - M A` is 0.06 to 0.09 near the stored speed (6 m/s) and 0.22 at 10 m/s (`M`: the inverse
  stored at 6 m/s). The inverse of each group and the inverse of the whole matrix give the same
  numbers: the groups are coupled through the wake, not through the bound rings (as in 19.1).
- The solve of one step on the RTX 5060 Ti, fp32, Warp 1.19, in one captured graph; the error is
  the largest difference of the circulation from the fp64 reference, over its largest value:

  | Method | Boat, 160 rings | MiniPOC, 216 | Boat x 4 strips, 640 | Error |
  |---|---|---|---|---|
  | Stored inverse, 4 iterations | 0.10 ms | 0.10 ms | 0.54 ms | 4e-7 to 2e-6 at 4 and 6 m/s; 2e-5 at 10 m/s |
  | Stored inverse, 8 iterations | 0.19 ms | 0.19 ms | 1.08 ms | 2e-7 to 2e-6 at 4, 6 and 10 m/s |
  | Gauss-Jordan with no pivoting, 2 N + 3 launches | 0.41 ms | 0.62 ms | 4.9 ms | 6e-7 to 6e-6 |
  | LAPACK on the host, with the transfers | 0.51 ms (p99 13 ms) | 0.72 ms (p99 3.8 ms) | 4.6 ms (p99 25 ms) | 1e-7 |

- One stored inverse is not enough over all speeds. Straight ahead, zero joint angles, the
  spectral radius of `I - M A` for an inverse stored at one speed (rows) and a step at another
  speed (columns), reference boat / MiniPOC (`inverse_table.log`):

  | Stored at | Step at 0 | 2 m/s | 4 m/s | 6 m/s | 10 m/s |
  |---|---|---|---|---|---|
  | 0 | 0 | 0.18 / 0.21 | 0.29 / 0.33 | 0.37 / 0.41 | 0.47 / 0.50 |
  | 6 m/s | 0.59 / 0.69 | 0.30 / 0.33 | 0.12 / 0.13 | 0 | 0.16 / 0.16 |
  | 10 m/s | 0.89 / 1.02 | 0.55 / 0.59 | 0.34 / 0.35 | 0.19 / 0.20 | 0 |

  With the inverse stored at 6 m/s, a step with no forward motion (the aft corners are then on
  the trailing-edge nodes) leaves an error of 6 % (boat) to 20 % (MiniPOC) after 8 iterations
  of `x <- x + M (b - A x)` (the builder check).
- Five solvers that can run in a captured graph, on the same systems. "Harsh run": 160 steps
  with a rest, a ramp to 10 m/s in 0.2 s, a stop, a restart, a manoeuvre and joint motion; the
  error is the largest one of the run in fp32 (`candidates.log`, `jacobi.log`). The times are
  p50 on the GPU (`gpu_solve.log`, `gpu_candidates.log`, `jacobi_gpu.log`).

  | Solver | Made at build | In the state | MiniPOC, 216 rings | Boat x 4, 640 rings | Error, harsh run |
  |---|---|---|---|---|---|
  | Bi-CGSTAB, 5 iterations, one stored inverse as preconditioner | 1 inverse | nothing | 0.34 ms | 1.61 ms | 7e-7 |
  | Bi-CGSTAB, 3 iterations, the same preconditioner | 1 inverse | nothing | 0.21 ms | 1.00 ms | 4e-5 |
  | Bi-CGSTAB, 12 iterations, diagonal preconditioner | nothing | nothing | not timed | not timed | 9e-7 |
  | Jacobi-Richardson, damping 0.8, 36 iterations (the real-time profile of `fcs-sandbox2`) | nothing | nothing | 0.38 ms | 2.4 ms (error 3e-4); 120 iterations: 7.9 ms | 9e-6 |
  | Stored inverses at 0, 1, 3, 6, 10 m/s, the nearest by surge, 8 iterations of `x <- x + M (b - A x)` | 5 inverses | nothing | 0.19 ms | 1.06 ms | 7e-7 |
  | Inverse carried in the state, one Newton-Schulz refresh and 2 iterations each step | 1 inverse | an N x N matrix | 0.09 ms | 1.22 ms | 0.3 at a jump; 7e-7 with a restart from a stored inverse (2 restarts) |

  The spectral radius of the Jacobi iteration is 0.69 to 0.75 at 160 and 216 rings and 0.88 to
  0.91 at 640 rings. The table of stored inverses covers the speed only. The carried inverse
  had the same weak point at jumps in `fcs-sandbox2`
  (`docs/architecture/small_n_gpu_realtime_candidates.md`, lever E).
- The patch of rule E has the most triangles when the aft corners are on the trailing-edge
  nodes (`nu[0] <= 0`): boat 2 triangles (1 at the reference speed), MiniPOC 20 (16), the T
  with the strut ahead 4 (2 at 10 m/s) (the builder check).
- Warp 1.19 has no general dense solver for a kernel: its tile functions give a Cholesky
  factorisation (symmetric matrices) and triangular solves; its iterative solvers test the
  residual on the host.
- `kernels.CUTOFF` (1e-12 of the segment length) and `junction.SAME_POINT_M` (1e-9 m) are below
  the resolution of fp32 at the size of a craft (about 1e-7 m at 1 m).

**Approaches.**

1. Taken: the whole step on the device in one captured graph; each phase of `step.step` has a
   kernel twin that is tested against its reference function; the state is in device arrays.
2. Not taken: the host keeps the geometry, the wake and the junction logic in NumPy and the
   device makes only the sums. About half the code, but arrays go between the host and the
   device at each step, and the host times above have a p99 of 4 to 25 ms.
3. Not taken: wait for the particle wake and write the twins one time. Section 9.3 keeps the
   rings near the trailing edge, so the twins of the geometry, the matrix, the patch, the solve,
   the right side and the loads stay (an estimate: four fifths of the code); and a GPU engine
   with the ring wake lets stage 2c fly in real time if the particle wake is too slow at a low
   speed (19.1: 4.3 ms at 6 m/s, about 8 ms at 4.5 m/s).

**Decisions.**

1. **The public form.** `hs.build(vessel, mesh, config, *, engine="warp", device=None)`. The
   default engine is the GPU engine (Denis). `engine="warp"` runs `Simulator.captive` and
   `Simulator.prescribed` on the GPU; `device` is a CUDA device name of Warp (None:
   `"cuda:0"`). `engine="reference"` is the fp64 NumPy reference on the host, the oracle; a
   `device` is refused with it. `Simulator.document()` and `Result.made_by` give the engine:
   `"reference-numpy"` or `"warp-fp32"`; the identity of a simulator holds it. `Result` does not
   change. The record of stage 2a, its script and each test that holds an fp64 value or a band
   of the reference give `engine="reference"` in their call; their values do not change.
2. **The GPU is mandatory for the engine `"warp"`.** There is no Warp CPU device in the
   product or in the tests. `hs.build` with the engine `"warp"` (the default) and no CUDA
   device raises an error that says so and that names `engine="reference"`. `import
   hydrosandbox`, `hs.describe`, `hs.mesh` and the engine `"reference"` need no GPU and do not
   start Warp. `warp-lang` (1.19 or later) becomes a dependency of the
   package; only the package of the device engine imports it (the import boundary test).
3. **Precision.** The device arrays are fp32 and int32. The layout, the mesh, the stored
   inverses and the poses of the frame tree are made in fp64 on the host and then cast (section
   12). All positions are in body axes.
4. **One captured graph for a march step.** The phases of `step.step` in the same order. Before
   each step the host writes one small array (the body velocity, the pose of each rigid group
   from the frame tree, the flap angles, the gust values, the time). After it the host reads one
   small array (the wrench of each part, the strip forces, the health flags, the residual of the
   solve). The circulation and the wake are read only for the fields of a result.
5. **The solve: Bi-CGSTAB with a stored inverse as the preconditioner.** Sources: `kelley1995`
   §3.6 (Bi-CGSTAB; "A single iteration requires four scalar products"; "the iteration can
   break down in steps 2b and 2e"); `ortega2010` §4.3 solves the system of an unsteady panel
   method with a bi-conjugate gradient method that starts from the solution of the last time
   step, so that "only a few solver iterations are needed". Here: 5 iterations, a fixed count,
   from the circulation of the last step, with a right preconditioner `M`: the inverse of the
   own block of each rigid group, made at build in fp64 at zero joint angles for a straight run
   at the reference speed of the mesh plan. The own block of a rigid group does not change when
   the group moves as a whole. (The table above used the inverse of the whole matrix; in the
   test of the first bullet the inverse of each group gave the same spectral radius.) Each
   scalar product is a sum in a fixed order, so a run gives the same bits again. A denominator
   of zero (the two breakdowns of the source) gives a scalar of zero: that iteration then adds
   nothing, with no branch on the host. The relative residual after the last iteration goes to
   the host; above a limit (bands below) the step gives a health line. There is no fault
   "singular matrix" on this engine. Why not the others of the table: the stored inverses at
   several speeds are the fastest with no state, but the matrix will also change with the
   deflection of a foil (stage 4) and with the height and the attitude through the image
   (stage 5), and a table over the speed does not follow these; the Jacobi iteration needs
   nothing from the build, but it slows down with the strip count; the carried inverse puts a
   matrix in the state and needs a restart rule at each jump.
   *Amended by 19.43 (2026-12-13):* with the cut, the device makes the own block of a group
   again from the matrix of the step when its dry set changes or when the solve misses the band.
6. **The wake buffer.** A fixed count of rows: `ceil(wake_length_m / (v_low * dt_s)) + 1`, with
   `v_low` the low end of `MeshPlan.speed_range_ms`. The rows are cut by `wake_length_m` as in
   the reference (the count of live rows is a device value; each wake kernel runs over all rows
   with a mask, so the cost of a step is constant). When all rows are live and a new row is
   shed (a speed below the range, or a wake that a yaw or pitch rate bends so that its rows stay
   near), the oldest row is dropped and the step gives a health line; the reference keeps that
   row, so the two engines then differ. The count has no margin for the rates: no rule gives
   one.
7. **The junction patch.** The reference makes the patch of rule E with tests on a distance of
   1e-9 m. The device cannot make these tests. So the form of each patch is made at build by
   `junction.junction_wake` in fp64, at zero joint angles and with the aft corners on the
   trailing-edge nodes (no forward motion): which strip sides get a patch, from which line of
   the other part, with which points and which bound segments. An aft corner only moves aft
   along its node line (rule D), so this form holds each point that a path can have at a
   speed; the points that a speed leaves out are the ones that go to the aft corner below.
   Rule E needs the two parts on one frame, so a joint does not change this form. At
   each step the device makes the values: the common point, the start corners, the path (a
   line point that is not behind the aft corner of the patched strip goes to that corner, so
   its triangle has no area and gives no velocity) and the weights of the covered segments.
   When the sign of the distance between the two aft corners on a junction line is not the sign
   of the build, the step gives a health line.
8. **Guards of the reference that fp32 cannot hold.** `kernels.CUTOFF`: on the device a pair is
   on the line of a segment when the sine of the angle between the two vectors from its ends to
   the point is below a value of some fp32 round-off units. `junction.SAME_POINT_M`: decision 7.
   Each such guard is a numerical guard with no source; the plan lists each one with its value
   and the measurement that set it.
9. **Faults and the state.** The host tests the inputs of a step (as `step.step` does for `nu`
   and the angles). The device sets a flag when the circulation or the loads are not finite.
   The state of the device is written only when no flag is set (section 6, rule 13); a state
   has a `copy()`.
10. **The gust.** The sine gust of `Prescribed` (`hs.SineGust`) is a kernel. A Python function
    for the water velocity is not possible on the device.
11. **A captive case** is solved on the device too, with the same iteration. Its matrix has the
    columns of the straight wake in it; it changes with the direction of the wake and with the
    joint angles, not with the speed. The stored inverse is that of the whole steady matrix at
    zero joint angles for a straight run, made at build in fp64. Measured
    (`captive_solve.log`): the spectral radius of `I - M A` is 0.007 at an incidence of 2
    degrees, 0.02 at an incidence of 6 degrees with a leeway of 5 degrees, 0.035 at a leeway of
    10 degrees, and 0.06 (boat) and 0.03 (MiniPOC) with each joint at 15 degrees and a leeway of
    5 degrees; the inverses of the groups give 0.04 to 0.08. The solve is the solver of decision
    5 with this inverse as the preconditioner, from zero, with the same residual line. There is
    no solve on the host in a case.
12. **Sums.** The sums over the strips and the parts use index lists made at build, in a fixed
    order (the kernel rules of section 12: sums split over several threads, no kernel factory,
    no closure constant, no tile function).
13. **Tests need the GPU.** The tests of the device engine have the marker `gpu` and are in
    `pixi run test`. A machine with no CUDA device fails them; it does not skip them.
14. **The test solve of the build** (section 12: "The build reports the fp32 against fp64
    difference of a test solve"). `hs.build` with the engine `"warp"` solves one captive case
    (the reference speed, straight ahead, zero angles) on the two engines. The largest
    difference of the circulation over its largest value is `Simulator.fp32_difference` (None
    with the engine `"reference"`). It is not in the document of the simulator (a document
    gives the same identity on each run). Above the band of the kernels (2e-5) each result of
    that simulator gets a health line.
15. **The fields of a result** of the engine `"warp"` hold the live wake rows only, and the
    patch triangles that have an area, in the order of the reference. So a result has the same
    form on the two engines.

**Bands** (numerical, no source; hard as in section 13: a band that fails is reported, the
code is not tuned to it).

- Each kernel twin against its reference function, on the reference boat, the MiniPOC and the
  five T shapes of record item 13, at a state after 40 steps of a manoeuvre and at a state with
  no forward motion: the largest difference of each output is not more than 2e-5 of the largest
  value of that output. The outputs are compared where they have one meaning on the two
  engines: the geometry and the aft corners; the live wake rows and their core radii; the matrix
  (with the patch in it); the right side; the circulation after the solve; the velocity at the
  segment middles; the strip forces and the part wrenches. The patch arrays have another length
  on the device (decision 7), so the patch is compared by the matrix and by the velocity that
  it gives. (Measured so far: 2e-7 for the matrix and 4e-7 for the solve in the first spike,
  2e-7 to 2e-6 for the solve above.)
- The solve: the relative residual after the 5 iterations is not more than 1e-5 on each step
  of the cases of the next two bands; the health limit of decision 5 is this value.
- A march on the two engines (the marches of the proof probe of 19.25: the boat with a sway, a
  heave and a flap motion, a gust, a short wake, steps of no forward motion; the MiniPOC; the
  five T shapes; 200 steps where the case allows it): each force component of each part is
  within 1e-4 of the largest force magnitude of a part in that run, and each moment component
  within 1e-4 of the largest moment magnitude. The health lines are equal except the lines of
  decisions 5 to 7.
- A captive case on the two engines (the captive cases of the same probe, and a case with a
  leeway of 10 degrees and each joint at 15 degrees): the same band.

**Record.** Item 14 of the stage 2a record, "the two engines": the differences of the bands
above for each case, and the flow-step time of the MiniPOC and of the reference boat on the GPU
(p50 and p99 of 1,000 steps at 4, 6 and 10 m/s, and the time of each phase). The time is for the
ring wake. There is no pass value: the pass value of 19.1 (4 ms) is for the step with the
particle wake and the image.

**Not in this plan.** The particle wake, the conversion and the regularised bound vorticity
(9.3, 9.4). The free surface and the image. The public `state` and `advance`, the rigid body
(stage 2c). `trim` and `linearize`. The thick tier. A record of the validation made with the
GPU engine (item 14 compares the two engines; the bands of stage 2a stay on the reference). A
Warp twin of `loads.free_stream_force` (a diagnostic of the record). The remedy for the
junction trailing line of 19.25.

### 19.28 Results of 19.27 (2026-11-25)

The plan `docs/superpowers/plans/2026-11-24-stage2b-warp-engine.md` built 19.27 in ten tasks on
the branch `stage2b-warp`: the device layout and the geometry (`bd4b114`), the velocity kernels
(`e1c02b6`, rulings `7f5a775`, fix round `54f9fd8`), the wake buffer (`0045ecb`), the junction
patch (`9c3ce2b`), the solve (`7af5eec`), the loads (`c1ba5c8`), the graph of a step and the
march (`19571e6`, fix round `3b6c68c`), the captive case (`872b583`, fix round `2123af8`), the
public engine argument (`0c5dffe`, fix round `1968bf7`), and record item 14 with the texts (this
section). Sections 19.1 to 19.27 are not changed; this section gives each place where the build
differs from 19.27. The records of the run (ledger, task reports, reviews) are kept in
`~/claude-scratch/2026-11-24/stage2b-warp-sdd/workspace/`; the ledger is `progress.md` in that
folder. The scripts and logs of each task and review are in
`~/claude-scratch/2026-11-24/stage2b-warp-sdd/` (`task1/` to `task10/`, `task1-review/` and the
others, `controller/`), not in the repository.

**What was built** (the modules are in `hydrosandbox.solver.device` unless a path is given; the
kernels of a module `m.py` are in `_m_kernels.py`; the twins are in the module docstrings).

| Module | Public names | Reference twin |
|---|---|---|
| `runtime.py` | `start(device)`, `DEFAULT_DEVICE` (`"cuda:0"`) | none: starts Warp one time; no CUDA device gives `NoDevice` |
| `arrays.py` | `DeviceLayout`, `device_layout`, `own_segments`, `vec3s`, `floats`, `ints` | the arrays of `Layout`, cast last; `own_segments`: the rule of `kernels.bound_core` (ruling P9) |
| `compare.py` | `KERNEL_BAND`, `RESIDUAL_BAND`, `RUN_BAND`, `band_error` | none (the bands) |
| `geometry.py` | `StepInputs`, `StepGeometry`, `Gust`, `step_inputs`, `step_geometry`, `gust_values`, `write_inputs`, `launch_geometry` | `Layout.geometry`, the point and middle velocities of `step.step`, `collocation_onset`, the onset at the segment middles, `aft_corners`; the gust kernel: `sim.engines.gust_velocity` with `SineGust.velocity_ms` |
| `velocity.py` | `launch_matrix`, `launch_induced`, `partial_sums`, `CHUNKS` | `kernels.assemble`; `kernels.induced_velocity` with the cores of `kernels._ring_core` |
| `wake.py` | `WakeBuffer`, `WakeScratch`, `wake_capacity`, `wake_buffer`, `wake_scratch`, `launch_wake`, `launch_right_side`, `launch_straight_wake` | the wake part of `step.march_wake`; `step.right_side`; `kernels.straight_wake` and `straight_wake_core` |
| `junction.py` | `PatchTables`, `patch_tables`, `PatchForm`, `patch_form`, `StepPatch`, `step_patch`, `launch_patch`, `launch_patch_columns`, `launch_patch_velocity`, `GAP_ROUND_OFF` | the form: `junction.junction_wake` in fp64 at build; `launch_patch`: `junction.junction_wake` and `kernels.patch_core`; `launch_patch_columns`: `kernels.add_patch`; `launch_patch_velocity`: `loads._from_patch` |
| `solve.py` | `group_inverse`, `steady_inverse`, `Solver`, `make_solver`, `launch_solve`, `ITERATIONS` (5) | the circulation of `kernels.solve` (the stored inverse of the reference); Bi-CGSTAB of `kelley1995` §3.6 |
| `loads.py` | `LoadTables`, `load_tables`, `StepLoads`, `step_loads`, `launch_loads` | `loads.loads` as `step.step` calls it, with `kernels.bound_core` |
| `step.py` | `DeviceEngine` (`step`, `march`, `captive`, `new_state`, `copy_state`, `fields`, `state_values`), `DeviceState`, `DeviceStepOutput`, `DeviceStepFault`, `DeviceMarchOutput`, `DeviceCaptive`, `DeviceFields`, `step_health`, `march_lines`, the health texts | `step.step`, `march.march` and its rule of the lines of no forward motion |
| `captive.py` | `CaptiveArrays`, `captive_arrays`, `check_wake_direction`, `launch_steady_matrix`, `launch_steady_right`, `launch_captive`, `launch_captive_again`, `launch_captive_loads`, `run_captive`, `CAPTIVE_SOLVES` (4) | `sim.simulator.captive_solve` (`solve_steady` with `straight_step_wake`) |
| `sim/engines.py` | `EngineRun`, `ReferenceEngine`, `WarpEngine`, `fp32_test`, `gust_velocity`, `TEST_ANGLE_RAD` | the engine-neutral record of a case; `gust_velocity` was `simulator._gust_velocity` |

- The public form (decisions 1, 2 and 14): `hs.build(vessel, mesh, config, *, engine="warp",
  device=None)` with `engine: Literal["warp", "reference"]`; `Simulator.engine`;
  `Simulator.fp32_difference` (None with `"reference"`; not in `document()`);
  `made_by["engine"]` `"warp-fp32"` or `"reference-numpy"` (`simulator.ENGINES`); `hs.NoDevice`,
  whose text names `engine="reference"` and the site of the call; `simulator.FP32_LINE`, the
  line of each result of a GPU build whose test solve is above `KERNEL_BAND`. The record of stage
  2a, its script and 58 calls of `hs.build` in the tests and scripts give `engine="reference"`
  (`task-9-report.md`); their values do not change.
- Record item 14 (this task): `scripts/validate_stage2a.py` (`engine_values`,
  `engine_differences`, `engines_item`, `engines_timing`, `_engines_section`),
  `docs/validation/stage2a.json` (key `engines`), section 14 of `docs/validation/stage2a.md`,
  and `tests/validation/test_engines.py`.

**Proof that the reference does not change.** No file of `src/hydrosandbox/solver/reference/`
changed on the branch. The proof probe of 19.25 on the engine `"reference"` (a copy of
`proof.py` with the argument) gave `24 cases, 334 fields, 0 different` at `0c5dffe` and
`1968bf7` (`task9/proof_reference_compare.log`, `proof_reference_fix1_compare.log`). `pixi run
validate-2a --record --items engines` made item 14 only: a script that loads the record file of
`7095212` and the new one finds the 5,108 values outside item 14 equal and no key removed
(`task10/compare_outside.log`); `tests/validation/data/stage2a_reference.json` does not change.
A second run of the item gives the same file except 101 values under `engines/timing`
(`task10/compare_second_run.log`).

**The bands with the measured values.**

The kernel band (2e-5 of the largest value of each output; the seven craft of the device tests,
two states each): the largest error of each phase that the band asks, from the task reports.

| Phase (task) | Largest error | Where | Source |
|---|---|---|---|
| Geometry (1) | 3.44e-7 (`flap_arm_m`); the other fields 2.4e-7 or less | boat, MiniPOC manoeuvre | `task-1-report.md` |
| Matrix (2) | 4.89e-6 | MiniPOC stop | `task-2-report.md` |
| Velocity with the wake core at the middles (2) | 1.35e-5 | MiniPOC stop | `task-2-report.md` |
| Velocity with the junction core at the points (2) | 1.37e-5 | T ahead 4412 stop | `task-2-report.md` |
| Wake rows, their circulation, core radii, right side (3) | 1.02e-7, 4.29e-8, 5.19e-6, 1.93e-6 | boat, T equal | `task-3-report.md` |
| Start corners, matrix with the patch, patch velocity with the patch core, patch weights (4) | 1.12e-7, 4.89e-6, 1.37e-5, 1.99e-6 | MiniPOC, T ahead 4412 | `task-4-report.md` |
| Circulation after the solve (5) | 4.81e-7 (harsh run: 1.18e-6) | MiniPOC manoeuvre (step 90 of the harsh run) | `task-5-report.md` |
| Velocity at the middles, segment forces, strip forces, part forces, part moments, junction core radii (6) | 1.22e-5, 5.42e-6, 1.53e-6, 2.19e-7, 5.86e-7, 1.14e-6 | MiniPOC stop, T ahead 4412 stop, boat | `task-6-report.md` |
| Steady matrix and circulation of a captive case (8) | 4.23e-6, 7.3e-6 | MiniPOC, leeway 10 deg, joints 15 deg | `task-8-report.md` |

The residual band (1e-5): 4.54e-7 at most on the 14 states and 8.55e-7 on the harsh run
(task 5); in item 14, 6.19e-7 at most over the steps of the twelve marches (MiniPOC)
and 7.70e-7 in the captive cases (T equal).

The run band (1e-4), record item 14 (`docs/validation/stage2a.md`, section 14; 200 steps for a
march; the two cases with each joint at 15 degrees run on the engine of the simulator, because
`Simulator.captive` refuses 15 degrees on the rake joints: boat 0.26 rad, MiniPOC -4 to 10
degrees):

| Case | Force | Moment | Residual | Solve runs |
|---|---|---|---|---|
| March, boat sway heave flap | 2.67e-6 | 5.36e-6 | 5.63e-7 | |
| March, boat rake held | 5.52e-6 | 1.19e-5 | 4.94e-7 | |
| March, boat gust | 2.23e-6 | 9.19e-6 | 5.39e-7 | |
| March, boat stop and go | 1.57e-6 | 8.75e-6 | 5.82e-7 | |
| March, boat short wake (`wake_core` 0; not asked, rulings P6 and P13) | 1.70e-3 | 1.66e-3 | 4.78e-7 | |
| March, boat no wake | 1.16e-6 | 8.50e-7 | 1.70e-7 | |
| March, MiniPOC | 1.29e-6 | 5.05e-6 | 6.19e-7 | |
| March, T equal / ahead flat / ahead 4412 / behind flat / behind 4412 | 4.81e-7 / 4.87e-7 / 4.07e-7 / 4.04e-7 / 3.64e-7 | 8.00e-7 / 7.61e-7 / 9.00e-7 / 7.11e-7 / 8.41e-7 | 5.15e-7 or less | |
| Captive, boat sway flap | 4.69e-8 | 8.03e-8 | 5.20e-7 | 1 |
| Captive, boat pitch rate | 3.93e-8 | 5.00e-7 | 2.17e-7 | 1 |
| Captive, boat leeway 10 deg joints 15 deg | 2.90e-7 | 2.86e-7 | 3.99e-7 | 1 |
| Captive, MiniPOC | 4.83e-7 | 8.64e-7 | 6.03e-7 | 1 |
| Captive, MiniPOC leeway 10 deg joints 15 deg | 6.49e-7 | 1.95e-6 | 4.63e-7 | 1 |
| Captive, the five T shapes | 2.40e-7 or less | 4.19e-7 or less | 7.70e-7 or less | 1 |

Each band holds for each case that asks it. Each case has the health lines of the reference and
no line of the device. `Simulator.fp32_difference` (decision 14, the case of ruling P22) is
3.08e-7 to 7.55e-7 on the seven craft (boat 4.22e-7, MiniPOC 7.55e-7; item 14d). The two live
cases of `test_engines.py` (the march "boat rake held" and the captive hard case of the boat)
are in the bands and within a factor of 10 of the recorded values (ruling P24).

The final review of the plan ran the default engine through `hs.build` on eight craft that the
device tests do not have, a captive case and a march of 40 to 100 steps against the reference
(`final-review/probe-outputs.log`, `gpu_probe.py`, `breadth_probe.py`):

| Craft | Rings | `fp32_difference` | Captive force / moment | March force / moment |
|---|---|---|---|---|
| Lone rectangular wing (no junction, a patch of size 0) | 48 | 2.5e-7 | 1.1e-7 / 3.2e-6 | 3.3e-7 / 5.0e-6 |
| The same with a flap in motion | 48 | 2.5e-7 | 1.1e-7 / 3.4e-7 | 4.2e-7 / 1.7e-6 |
| Kitefoil (saved craft, 3 parts) | 195 | 3.4e-7 | 1.8e-7 / 2.6e-7 | 7.0e-7 / 9.9e-7 |
| Elliptic wing | 64 | 3.9e-7 | 5.4e-9 / 1.3e-5 | 3.9e-7 / 3.7e-6 |
| Swept cambered wing with a root kink | 48 | 4.7e-7 | 1.4e-7 / 3.9e-7 | 3.8e-7 / 4.2e-7 |
| T with a gap of 5 mm | 96 | 5.1e-7 | 2.9e-7 / 2.1e-7 | 2.4e-7 / 9.7e-7 |
| T off centre, NACA 4412 | 96 | 3.9e-7 | 4.6e-8 / 4.1e-7 | 4.4e-7 / 1.1e-6 |
| Wing with two tip plates | 80 | 2.9e-7 | 4.0e-7 / 2.6e-7 | 4.0e-7 / 7.9e-7 |

Each case has the health of the reference and equal field shapes. `tests/sim/test_engine.py`
keeps the lone wing (a captive case and 10 steps; ruling P30).

**The numerical guards of fp32** (decision 8; each is a numerical guard with no source).

- `CUTOFF_SINE` = 6.6e-5 (`_velocity_kernels.py`; rulings P7, P11, P14). A pair (point,
  segment) gives no velocity when `|r1 x r2| <= CUTOFF_SINE |r1| |r2|`. Measured on the seven
  craft and the two states of the device tests, with the fp32 sine of the device positions, the
  own pairs left out: the largest sine of a pair that the reference cuts off is 7.04e-6 (a
  middle of the MiniPOC on the extension of a collinear bound segment), the smallest sine of a
  pair that it keeps with the foot between the ends is 6.14e-4 (a middle of the front foil of
  the boat 4.2e-6 m from a chordwise line of the strut). The value is their geometric mean
  (6.575e-5), a factor 9.3 from each set. Between the ends the cut pairs have a sine of 6.9e-7
  at most for the bound rings and 3.7e-6 for the patch; the kept pairs of the patch have
  6.4e-3 at least. The kept pairs on the extension that this value cuts off give 1.1e-6 of the
  largest output value at most (`task-4-report.md`, the docstring of `CUTOFF_SINE`). Before
  task 4 the value was 9.0e-5.
- The own segment of a load point by its index (ruling P9; `DeviceLayout.seg_own_ring`,
  `seg_own_side`, made at build in fp64 by `arrays.own_segments`), not by the sine: the fp32
  sine of a middle on its own segment is the round-off of its position, about 3.5 ulp(|x|) / L,
  and is not bounded by the craft. A middle at |x| = 4 m on a segment of 3 mm gave a velocity of
  7.9e3 with the sine alone and 1.4e-7 with the index (`task-2-report.md`, fix round 1).
- The segment law with no cancellation on the extension of a segment (`segment` of
  `_velocity_kernels.py`; the review of task 2, I1): when `r1 . r2 > 0` the factor
  `r0 . (r1 / |r1| - r2 / |r2|) / |r1 x r2|^2` is computed as
  `(|r1| + |r2|) / (|r1| |r2| (|r1| |r2| + r1 . r2))`, the same quantity. At a kink of 3e-4 rad
  the error went from 7.8e-4 to 3e-8 of 1/(4 pi L) (commit `54f9fd8`).
- `GAP_ROUND_OFF` = 1e-6 (`junction.py`; ruling P14 with the correction of the ledger): the
  sign flag of a junction line is set when its gap has the other sign than at the build by more
  than `GAP_ROUND_OFF * (|aft A| + |aft B|)`: a fraction of the two positions, not a length.
  The measured fp32 error of the gap is 46 times below it (`task-4-report.md`). The docstring
  gives the number and the limit (a line with no patch and an fp64 gap between `SAME_POINT_M`
  and the guard: a small reference patch that the device does not make and does not flag; none
  on the seven craft).
- The donor corners of the patch path (`path_point`, `_junction_kernels.py`): a donor ring
  corner is a path point when `(corner - own) . t > 0`, where the reference asks more than
  `SAME_POINT_M` (1e-9 m). So a donor corner less than 1e-9 m ahead of the own aft corner along
  the line can give a device triangle with a very small area (a sliver) where the reference has
  a collapsed triangle, and in the fields a patch triangle "with an area" that the reference does
  not have. No case of the checks shows it: on the 1,050 wide states of the review of task 4 the
  set of collapsed triangles of the device was that of fp64 on each state (the final review,
  M7).
- The patch form made at zero aft offset (decision 7): `patch_tables` runs `junction_wake` in
  fp64 at zero joint angles with the aft corners on the trailing-edge nodes. "The form only
  shrinks" held in fp64 on 21,000 states (3,000 for each of the 7 craft; task 4), on about
  22,000 more states of the review of task 4 (surge -6 to 25 m/s, rates to 20 rad/s, joints and
  flaps to 60 degrees), and for the captive geometry on 2,821 states (task 8) and 2,156 more to
  +/-45 degrees (the review of task 8).
- `CHUNKS` = 128 (`velocity.py`, ruling P8): the sum over the rings in fixed chunks, then the
  chunks in order, so a run gives the same bits again. The boat wake sum went from 2.50 ms (one
  thread for each point) to 0.093 ms (commit `7f5a775`).
- `CAPTIVE_SOLVES` = 4 (`captive.py`, ruling P19): two times the measured need (2 runs of 5
  iterations up to a beam flow and for a pure heave).

**Step times** (a measurement, no pass value; record item 14e). What the times are for: the
ring wake of this engine, with no particle wake and no image; the pass value of 19.1 (4 ms) is
for the step with the particle wake and the image. The machine: an RTX 5060 Ti, Warp 1.19.0,
shared with the desktop; `nvidia-smi` gave 11,376 MiB free and a use of 0 % before the times and
55 % after them; the load average (1 min) was 16.1 at the start of the times (the reference
jobs of the item had just ended). The case: surge 4, 6 and 10 m/s, sway 0.5 m/s, heave 0.2
m/s, no angle; `DeviceEngine.step` (the inputs written, the graph, the read of the output, which
waits for the device), 1,000 steps after 200 (ms):

| Craft (rings, wake rows) | Step p50 at 4 / 6 / 10 m/s | Step p99 at 4 / 6 / 10 m/s |
|---|---|---|
| Boat (160, 120) | 1.382 / 1.388 / 1.402 | 1.412 / 1.419 / 1.438 |
| MiniPOC (216, 130) | 2.303 / 2.324 / 2.338 | 2.408 / 2.392 / 2.412 |

The MiniPOC at 4 m/s is below the speed range of its plan (4.5 to 8 m/s): 1,069 of its 1,200
steps have the line of a full wake buffer, at the same cost (each wake kernel runs over all
rows). Each phase alone in its own graph, 300 launches on the state after 600 steps, the median
at 6 m/s (ms), and the host part of a step:

| Craft | Geometry | Patch | Wake | Matrix | Right side | Solve | Loads | Commit | Sum | Graph | Write inputs (poses) | Read output |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Boat | 0.014 | 0.013 | 0.038 | 0.015 | 0.141 | 0.338 | 0.300 | 0.018 | 0.877 | 0.836 | 0.484 (0.306) | 0.025 |
| MiniPOC | 0.014 | 0.015 | 0.051 | 0.016 | 0.315 | 0.350 | 0.767 | 0.024 | 1.551 | 1.514 | 0.736 (0.548) | 0.026 |

The host share of a step: the step p50 minus the graph is 0.55 ms (boat) and 0.81 ms (MiniPOC)
at 6 m/s. The write of the inputs is most of it. In the write, the poses from the frame tree in
Python take 0.31 and 0.55 ms (task 7 measured 0.29 and 0.56 ms); the rest of the write (the nine
copies and the host arithmetic of the rates) takes about 0.18 ms. A captive solve takes 1.239 ms
(boat) and 1.552 ms (MiniPOC) with 1 run of the solve and 1.744 and 2.084 ms with 2 runs (a beam
flow). A build takes 128.9 and 335.0 ms on the engine `"warp"` (with the test solve) and 13.2
and 102.0 ms on the engine `"reference"`. Task 7 measured the step in the manoeuvre of the device
tests (`task7/timing2.log`, p50 / p99): boat 1.392 / 1.529 ms, MiniPOC 2.315 / 2.370 ms.

**Differences from 19.27**, each with its reason.

- Decision 3 and the plan: the velocity of a point of a rigid group is `rotation_rate x0 +
  position_rate`, with the rates `(R_n - R_n-1) / dt` and `(p_n - p_n-1) / dt` of the poses
  made on the host in fp64 (ruling P5). The plan form, `(moved - last) / dt` of two fp32
  positions on the device, gave an error of 1.3e-4 (point velocity) and 1.4e-4 (middle
  velocity), above the kernel band, on the MiniPOC "stop" state (the ledger, task 1). The review
  of task 1 found the two forms equal to 3e-13 in fp64. So `StepInputs` has `rotation_rate` and
  `position_rate`, and the state keeps the angles and the poses of the last valid step on the
  host.
- Decision 4: the host writes nine small arrays before a step (`write_inputs`: `nu`, the
  rotations, the positions, their two rates, the flap angles and their rates, the gust values,
  the scalars), not one. It reads one array after it. The write without the poses takes about
  0.18 ms (item 14e).
- The plan said one thread for each point of a velocity sum; `launch_induced` sums the rings in
  128 fixed chunks and then the chunks in order (ruling P8; decision 12 and section 12 ask for
  sums split over several threads in a fixed order). Times above (the guards).
- Decision 8 gives the sine cut-off as the guard of a pair on the line of a segment. Two more
  rules are built: the own segment of a load point is left out by its index (ruling P9), and the
  segment law has a form with no cancellation on the extension of a segment (the guards above).
- Decision 5 cites `kelley1995` §3.6. In Algorithm 3.6.3 rho is updated in step 2g as
  `rho = -omega r0 . t`; the device computes `rho = r0 . r` at each iteration (ruling P15). The
  two are equal in exact arithmetic; in fp32 the update gave 1.2e-5 and the product 5.0e-7 on
  the harsh run of the boat (`task-5-report.md`). An iteration still has four scalar products.
- Decision 13 says that the tests of the device engine are in `pixi run test`. The comparisons
  of the twelve marches over 200 steps and the harsh run of the solve are in
  `tests/validation/test_device_runs.py` with the markers `validation_slow` and `gpu`, run by
  `pixi run test-validation` (ruling P16): the twelve fp64 marches took about 416 s and made
  `pixi run test` 10:40. The default run keeps the boat and the MiniPOC at 40 steps. Record item
  14 and its band test (`tests/validation/test_engines.py`) are in the same tier.
- Decision 11 says "the same iteration" and "the same residual line" for a captive case. A
  captive solve runs the 5 iterations again from its last circulation while the residual is not
  in the band, up to `CAPTIVE_SOLVES` = 4 runs, and reads the residual on the host between two
  runs (ruling P19). Measured on the device (`2123af8`): a beam flow of the boat 2.9e-4 to
  4.7e-7 and of the MiniPOC 4.1e-4 to 6.3e-7, a pure heave of the MiniPOC 6.5e-5 to 5.6e-7, each
  in 2 runs. The limit of a captive case is in "Limits" below (ruling P25).
- Decision 14: the test solve of the build is a captive case at the reference speed with an
  incidence of 2 degrees and a leeway of 2 degrees (`engines.TEST_ANGLE_RAD`, ruling P22), not
  "straight ahead". Straight ahead, the circulation of a craft with symmetric sections is exactly
  0 on the two engines, so the value showed nothing (0.0 on the three flat T shapes,
  `task-9-report.md`). When the reference circulation is exactly 0 at each ring, the value is the
  largest absolute circulation of the device (not infinity).
- Decision 10: the gust on the device is the protocol `geometry.Gust` (the solver package does
  not import `case`); `hs.SineGust` meets it. The phase `wave . shift + phase_rad` is made on
  the host in fp64 and reduced modulo 2 pi; the device adds `wave . p` in fp32.
  `DeviceEngine.march` takes the positions of the body origin of the steps of that call
  (`shift_m`).
- The length of the straight wake of a captive case is an argument of `DeviceEngine`
  (`straight_wake_m`, given by `sim.engines.WarpEngine` as `STRAIGHT_WAKE_SPANS` times
  `largest_span_m`): the solver package does not import `sim`.
- Warp 1.19 (decision 2): there is no `wp.config.quiet`; `runtime.start` sets
  `warp.config.log_level` to warnings and filters one `DeprecationWarning` of Warp on Python 3.14
  (its `ctypes` records with `_pack_`). With no CUDA device Warp prints `Warp CUDA error 100: no
  CUDA-capable device is detected ...` on stderr inside `wp.init()`, before `NoDevice`; no query
  before `wp.get_device` removes it (`task-9-report.md`, ruling P23).
- `simulator.py` and `engines.py` depend on each other: `engines` uses `captive_solve`,
  `STRAIGHT_WAKE_SPANS` and `FP32_LINE` of `simulator`, and `Simulator.__init__` imports
  `engines` inside the function.
- Record (19.27): the hard captive case of the bands ("a leeway of 10 degrees and each joint at
  15 degrees") runs in item 14 on the engine of the simulator, with the body velocities that
  `Simulator.captive` makes: `Simulator.captive` refuses an angle outside the limits of its
  servo, and 15 degrees is outside those of the rake joints. The cases of the device tests with
  a surge of 0 (a beam flow, a pure heave) are not in item 14: `hs.Captive` refuses them. The
  flow-step time is that of `DeviceEngine.step` (the private engine of the simulator), because a
  `Result` gives only the mean time of a step.

**Limits and not done.**

- No core at a welded foot (rulings P6 and P13). With `wake_core` 0, on a craft with a welded
  strut foot on a cambered foil (the boat, the MiniPOC, the two 4412 T shapes), the two engines
  differ above the bands: the foot of the front strut of the boat is 4.2e-6 m from the foil
  line, and the fp32 positions (about 1e-7 m) change that distance by some percent; the fp64
  law on the same fp32 positions gives the same error. Measured: the velocity of the bound rings
  at the segment middles, 1.93e-3 (boat), 5.84e-5 (MiniPOC), 6.4e-4 (T ahead 4412), 7.9e-5 (T
  behind 4412) (`task-2-report.md`); the patch velocity, 8.8e-5 (boat) and 3.4e-4 (MiniPOC),
  with a load point 2.3e-4 m and 7.9e-5 m from a path piece (`task-4-report.md`); the part
  force, 1.6e-3 (boat), 1.9e-6 (MiniPOC), 1.1e-3 (T ahead 4412), 2.5e-5 (T behind 4412)
  (`task-6-report.md`);
  the march "boat short wake" of item 14 (table above). The reference gives this state the line
  of `junction_without_core` (not valid). The tests keep each case as a strict expected failure
  with its number; with the cores (the default) each band holds. Each failure has a passing twin
  that asks finite values and each band error at most 3 times its number (ruling P28).

  The state is a range of `wake_core`, not the value 0 only (the final review, `core_sweep.py`:
  a captive case and a march of 60 steps through `hs.build`; the larger of the two largest part
  force differences):

  | `wake_core` | Boat | T ahead 4412 | Health line |
  |---|---|---|---|
  | 1 (default) to 0.1 | 1.5e-7 to 2.0e-6 | 9.2e-8 to 1.1e-6 | none |
  | 0.03 | 2.1e-6 | 6.2e-6 | none |
  | 0.01 | 1.3e-5 | 5.2e-5 | none |
  | 0.003 | 6.3e-5 | 5.6e-4 | none |
  | 0.001 | 3.1e-4 | 1.0e-3 | none |
  | 0 | 1.7e-3 | 1.0e-3 | `junction_without_core` |

  So the two engines are in the run band at `wake_core` 0.01 and above on the two craft, and
  above it at 0.003 on the T (5.6e-4) and at 0.001 on the boat (3.1e-4), with no health line:
  the line of `junction_without_core` is given at exactly 0 only. `Simulator.fp32_difference` is
  of the circulation of the test solve (decision 14) and does not show this state: 3.5e-7 on
  the boat and 4.1e-7 on the T at each `wake_core` from 0.03 to 0, also where the part loads
  differ by 1.7e-3. Not taken in this plan (a decision of Denis, for the next plan): a test solve
  of the build that also compares the part loads with the run band (the reference solve of the
  build has them); it changes decision 14 and the values of item 14d.
- The limit of the straight run, for a captive case and for a prescribed march (rulings P19 to P21,
  corrected by P25; P27). A captive case or a prescribed march in which the flow is more than about
  90 degrees from the straight run of a part, with the joint angle of the part counted with its
  sign, is not solved by either engine. The controller measured it on the reference boat at 6 m/s,
  sway to port, with the aft yaw joint, through `hs.build` on the two engines
  (`controller/limit_probe.log`). With the yaw angle +0.35 rad the two engines agree up to a leeway
  of 71 degrees (signed angle 91.1 degrees); at 75 degrees (95.1) both give a largest part force of
  5.9e4 N; at 80 degrees the reference gives 1.28e6 N and the GPU engine 9.2e5 N; at 85 degrees
  8.3e6 and 3.8e6 N. With +0.2 rad the engines agree up to 80 degrees (91.5) and not at 85 degrees
  (96.5). With -0.35 and -0.2 rad, and with no joint angle, each leeway up to 89 degrees is in band
  (3.7e3 N, no line). Past the limit the largest part force of the reference is 16 to 2,200 times
  that with no joint angle in the three cases of record item 14c (the probe gives up to 5.4e4 times,
  with +0.2 rad at a signed angle of 100.5 degrees), and the reference gives no health line; the GPU
  result has the solve-residual line after 4 runs of the solve. Record item 14c has nine of these
  cases (the two results past the limit are not valid, so the record gives no difference of them). A
  reading, not measured: past the limit the flow meets the part from behind its trailing edge, the
  state that P20 named at the level of the engine. A reverse surge does not converge on the device
  (`controller/captive_restart.log`: 120 and 180 degrees); `hs.Captive` refuses a surge of 0 or
  less. The review of task 9 gave the first form of this limit (P21: "about 75 degrees or more",
  "the engine `"reference"` solves it"); P25 corrects it.

  A prescribed march has the same limit (ruling P27; the final review, `march_limit.py` and
  `march_limit2.py`: the same boat and joint, the yaw angle +0.35 rad held, `hs.Prescribed`
  through `hs.build` on the two engines, 80 or 160 steps; "engines differ by": the largest
  difference of a part force component over the largest part force of the reference):

  | Signed angle | Largest part force (reference / GPU) | Engines differ by | Lines, reference / GPU |
  |---|---|---|---|
  | 80.1 to 90.1 deg, and 85 and 89 deg with no joint angle | 3.3e3 to 3.8e3 N, steady | 2.8e-6 or less | none / none |
  | 91.1 deg | 3.6e3 N | 2.2e-4 in the first 40 steps, then 3.4e-5 | none / none |
  | 92.1 deg | 2.4e4 N (6.5 times that at 91.1 deg), steady | 3.0e-4 | none / none |
  | 93.1 deg | 3.2e10, 3.8e18, 7.8e26, 1.6e35 N in the four quarters of 160 steps | 4.9e-3 to 6.5e-3 | none / none |
  | 95.1 deg | 1.9e12 N at 40 steps (this fix wave), 3.9e21 N at 80 steps (the captive case: 5.9e4 N) | 1.3e-4 (40 steps), 3.5e-4 (80 steps) | none / none |
  | 100.1 deg | 8.9e89 N / the GPU march stops at step 33 (8.6e36 N before it) | | none / fault |
  | 105.1 deg | 8.8e73 N / the GPU march stops at step 38 (5.5e36 N before it) | | none / fault |

  In a march the solve converges (no residual line), so the line that a captive case gets on
  the GPU engine is not there: from 92 degrees the default engine returns loads 6.5 to 4e31 times
  a normal load with no line. On the GPU engine a line comes only when the fp32 values overflow:
  the march stops with the lines `solve residual nan above 1e-05` and `fault, not a number in
  gamma` (steps 33 and 38 at 100.1 and 105.1 degrees); the reference goes on with no line. At
  91.1 degrees, inside the limit of a captive case, a march is out of the run band in its first
  40 steps. A reading, not measured: the limit is of the trailing-edge wake when the flow meets
  a part from behind its trailing edge, in a march too. `tests/sim/test_engine.py` pins a march
  inside the limit (85 degrees, -0.35 rad, 40 steps: in band, force 7.4e-7) and records the gap
  (75 degrees, +0.35 rad, 20 steps: 6.4e7 N on the two engines against 3.6e3 N with no joint
  angle, no line on either engine; `final-fix/march_gap_probe.log`, the same values on two runs).

  Not taken in this plan (a decision of Denis, first on his list, before the plan of stage 2c):
  a health line or a refusal on the two engines, for a captive case and for a march, when the
  onset at a part is more than 90 degrees from its chord. A change of the reference is outside
  this plan.
- The wake buffer (decision 6) has `ceil(wake_length_m / (v_low dt_s)) + 1` rows: boat 120,
  MiniPOC 130 (item 14d). Below the low end of the speed range of the plan, or when a rate
  keeps the rows near, the buffer is full: the oldest row is dropped and each such step has the
  line `wake buffer full ...`; the reference keeps that row, so the two engines differ. Item 14e
  shows it on the MiniPOC at 4 m/s (its range starts at 4.5 m/s).
- A patch sign flip (decision 7): when the gap on a junction line has the other sign than at
  the build, the device makes no patch on that line (its triangles have no area) and gives the
  line `junction patch: an aft corner passed the other one`, where the reference patches the
  other part. No case of the seven craft reaches it (the fp64 checks of tasks 4 and 8); the test
  sets the flag by a wrapper of `launch_patch`.
- The cut of a wake row by `wake_length_m` compares an fp32 distance: a row within about 1e-6 m
  of the limit can be cut one step earlier or later than in the reference (the review of task
  3). In the twelve marches of task 7 the live count of rows was that of the reference at each
  of 2,207 steps.
- The drift of the core radii (ruling P12): the fp32 round-off of the moves of the wake rows
  takes the core radii of the oldest rows out of the kernel band after about 70 steps (2.2e-5 at
  step 80 on the boat, `task-3-report.md`). The review of task 3 put the device rows into the
  fp64 reference step at steps 60 to 150: the loads moved by 2.5e-7 of the scale of the run band
  at most. No compensated move is built.
- The sine cut-off depends on |position| / segment length for the pairs that are not own pairs:
  a plate 37 m from the origin moved the device from the reference by 2.1e-5 (the review of task
  6). Body-axis positions of the craft are some metres. On the donor line of a patch the margin
  to the cut-off is 18 on the MiniPOC (the review of task 4): with the patch core no effect; with
  `wake_core` 0 a craft with shorter donor segments can cross it.
- The minors put to later by the reviews (each line "minor (deferred" of the ledger):
  - Task 1: the check of `last_angles` in `cases.py` compares the collocation only; one
    line-level type ignore for the `wp.cross` stub; the reference states add 59 s to
    `pixi run test`.
  - Task 2: no check of the corner shape in `velocity.py`, and its docstring omits the
    `max(1, ...)` of the chunk size; no test with a ring count of 0 or below the ring array; a
    real pair between the ends is cut when the weld offset of 4.2e-6 m is on a segment about 7
    times longer (0.23 m); the bands are close (1.12e-5 and 1.35e-5 of 2e-5);
    `test_each_run_gives_the_same_bits` does not give the own indices.
  - Task 3: `flags[0]` is also set when the reference cuts the dropped row in the same step; the
    no-wake test of `test_wake.py` has no comment on its inputs; `near` is computed two times in
    `_wake_kernels.py`; `wake_capacity` has no check of `speed_low_ms` and `dt_s`.
  - Task 4: a collapsed patch triangle gives about 1e-7 of a velocity, not exactly 0; the patch
    pairs on the donor line depend on the sine cut-off (above); the flip test does not assert
    that the weights are 0, and the graph test resets only the corners; "0.32 m" should be
    0.31 m in `_velocity_kernels.py`; the docstring of `GAP_ROUND_OFF` does not give its limit
    (done in the fix wave of the final review).
  - Task 5: the suite time (done in the fix wave: the README gives it, ruling P29); the oracle of
    the block test uses the call sequence of `group_inverse`; no test of more iterations than
    `ITERATIONS` after convergence; `test_solve.py` tests one constant only.
  - Task 6: the finiteness asserts of the no-core loads test are inside the expected failure (done
    in the fix wave, ruling P28), and that test covers the manoeuvre state only; the cut of P7 far
    from the origin (above).
  - Task 7: the docstring of `march` does not say that `shift_m[n]` is the row of step n of the
    call; a line of 101 characters in `_geometry_kernels.py`.
  - Task 8: `DeviceEngine.captive` does not check that the angles are finite; `solve.py`
    repeats the assembly of `solve_steady`; the bit-equality of the ten cases against the code
    before the fix is shown by a script only; the old text of `CAPTIVE_SOLVES` (now corrected);
    a case with more runs makes its loads one time for nothing (about 0.35 ms).
  - Task 9: the import cycle of `engines` and `simulator` (above); no test of the in-band side with
    a joint angle near the limit (covered: the record cases at 90.1 and 91.1 degrees in
    `test_engines.py`, and the march test of ruling P27); the spy test cannot catch a device path
    that calls `simulator.captive_solve` directly; the Warp text on stderr with no CUDA device.
  - Task 10: `_phase_launches` of the record script copies the launch block of
    `DeviceEngine._launch`, and its bit-equal check sees the packed output only; two commits,
    not one. The re-review: "15 to 5e4" beside "16 to 2,200" in the README and the two false
    statements of `CAPTIVE_SOLVES` (done in the fix wave); `_limit_row` labels a case between
    91.5 and 95 degrees "past the limit" (none is recorded); `INSIDE_DEG` and `PAST_DEG` of
    `test_engines.py` are copies of the script constants with no tie; the page column "Signed
    angle" is the aft value only.
  - The final review (ruling P30), for the next plans: M3, move `captive_solve`, `CaptiveSolve`,
    `STRAIGHT_WAKE_SPANS` and `largest_span_m` to `sim/captive.py` when stage 2c adds `state` and
    `advance` (the import cycle); M4, one list of named phase launches on `DeviceEngine` that
    `_launch` runs and the record script times (in place of the copy of task 10); M5, the places
    of `StepInputs.scalars` and `gust` are bare numbers in three kernel files (`scalars[2]`,
    `time_s`, is written and not read; `SCALARS` is 5 in `geometry.py` and 4 in `solve.py`; `OWN`
    and `COMMON` are defined in `junction.py` and in `_junction_kernels.py`); M8, a GPU build can
    raise an error that is not an `HsError` (the `ValueError` of `loads._partners`, an
    out-of-memory error of Warp), and `Simulator.__init__` converts `NoDevice` only. Done in the
    fix wave: M1 (the lone wing), M6 (the re-export of `ring`, `segment` and `CUTOFF_SINE` in
    `velocity.py` deleted), M7 (the two guard texts above), M9 (texts and the marker `gpu` on the
    live tests of `test_engines.py` only), M10 (a test ties the engine of a default build to
    `runs.engine_of`); M2 is of the controller.
- The suite times: `pixi run test` 3:24 (1355 passed, 1 skipped, 14 xfailed) and `pixi run
  test-validation` 15:51 (120 passed, 2 xfailed: the no-core run band of `test_device_runs.py`
  and of `test_engines.py`) at the end of this plan (`task10/test.log`, `validation.log`); 3:21
  and 15:02 at task 9. `pixi run test-cad`: 55 passed in 2:00. After the fix wave of the final
  review: `pixi run test` 3:27 (1394 passed, 1 skipped, 14 xfailed; `final-fix/test.log`); 443 of
  its 1,409 tests have the marker `gpu`; with the device hidden (`CUDA_VISIBLE_DEVICES=""`)
  `pytest -m "not gpu and not cad_slow and not validation_slow"` gives 965 passed and 1 skipped
  in 2:25 (`final-fix/nogpu_suite.log`).
- The list "Not in this plan" of 19.27 still holds.

**Rulings of the controller in this run** (the ledger `progress.md` of the records named above;
each line gives the ruling, not its reason):

- P1: a wake ring that is not live has a circulation of 0 and finite corners; the ring count of
  a launch is the fixed buffer size; the live count is a device value that the kernels read.
- P2: a test that the plan gives as a comment, `...` or words gets real assertions.
- P3: the device tests may call private helpers of the reference for intermediate values.
- P4: one GPU test session at a time on this machine.
- P5: the velocity of a point of a rigid group is `rotation_rate x0 + position_rate`, with the
  two rates made on the host in fp64 from the poses of this step and of the last step.
- P6: the kernel band is not asked of the velocity with no core at the segment middles of a
  craft with a welded foot on a cambered foil (boat, MiniPOC, the two 4412 T shapes): strict
  expected failures with their numbers.
- P7: the fp32 cut-off splits the pairs by the foot of the point (between the ends of the
  segment, or on its extension).
- P8: `launch_induced` sums the rings in fixed chunks, then the chunks in order.
- P9: the own segment of a load point is left out by its index, made at build in fp64.
- P10: a single-pair test near the extension of a segment compares its error with
  1/(4 pi L).
- P11: `CUTOFF_SINE` stays 9e-5 until task 4 measures the patch pairs.
- P12: no compensated move of the wake rows; the run band of task 7 tests the drift.
- P13: P6 holds for the patch velocity with no core (boat, MiniPOC).
- P14: `CUTOFF_SINE` is 6.6e-5; `GAP_ROUND_OFF` 1e-6 is a guard of the sign flag (a fraction of
  `|aft A| + |aft B|`, the correction of the ledger).
- P15: rho of Bi-CGSTAB is the scalar product `r0 . r` of each iteration.
- P16: the twelve 200-step marches and the harsh run of the solve are validation tests
  (`validation_slow`, `gpu`); the default run keeps a short form.
- P17: three small test points of the review of task 7 go into its fix round.
- P18: a captive case on the device has `PATCH_SIGN_LINE` too.
- P19: a captive solve repeats the 5 iterations from its last circulation while the residual is
  not in the band, at most 4 runs.
- P20: a flow from behind is a known limit (corrected by P21).
- P21: the known limit of a captive case is a flow that meets a part at about 75 degrees or more
  from its straight run; `hs.Captive` refuses a flow from behind (corrected by P25).
- P22: the test solve of the build is a captive case at the reference speed with an incidence
  and a leeway of 2 degrees.
- P23: four small points of the review of task 9 go into its fix round.
- P24: the live test of item 14 asserts the bands and a factor of 10 to the record (not 2).
- P25: the limit of a captive case is a flow more than about 90 degrees from the straight run of
  a part, with its joint angle counted with its sign; it is a limit of the straight-wake model on
  the two engines, not of the device solve; the texts of P21 are corrected.
- P26: the small text points of the review of task 10 go into its fix round.
- P27: the limit of P25 is stated for a captive case and for a prescribed march, with the march
  numbers of the final review; one test pins the in-band side of a march, one records the gap;
  the record is not made again (the page text of 14c only).
- P28: each of the three no-core tests of the device package becomes a strict expected failure
  with `raises=AssertionError` on the kernel band and a passing test (finite values, each band
  error at most 3 times its number).
- P29: the README states the 16 strict marks of P6 and P13 as a fact that waits for Denis, and
  gives the suite time, the GPU need and the command for a machine with no GPU.
- P30: the minors M1, M6, M7, M9 and M10 of the final review go into its fix wave; M3, M4, M5
  and M8 go to the next plan; M2 is of the controller.
- A correction of the controller: a step with a residual above the band is committed with its
  line; only a value that is not finite holds the state (decisions 5 and 9).

**For the plan of the particle wake and for the plan of stage 2c** (what this engine gives and
what is open; no change in this branch).

1. The wake buffer (`wake.py`): K rows of S rings, row 0 the newest, the live count a device
   value, each wake kernel over all K * S rings with a mask (cost constant with the speed). The
   particle wake (9.3, 9.4) keeps rings near the trailing edge and converts the older rows: the
   plan must say where the conversion reads the rows (a device kernel on the buffer, or the
   host), and what happens to the count of decision 6 when the rows go to particles.
2. The state (`DeviceState`): the device arrays of the last valid step (the wake buffer, the
   circulation, the start corners, the ring corners, the patch triangles) and a host part
   (`steps_done`, the mark "no wake, said once", the angles and the poses of the last valid
   step). `copy()` makes new device arrays. A state goes on only with the engine that made it;
   this is not checked. The public `state` and `advance` of stage 2c must say how a state is
   made from a trim (19.26, item 7 of its list: the marks of "no step done"; here
   `steps_done == 0` gives a zero rate of the circulation and zero pose rates) and what a fault
   step returns (`DeviceStepFault` has no loads, as `StepFault`).
3. The host share of a step: the whole step is about the graph plus the write of the inputs
   (item 14e). The frame tree in Python makes the poses of one step (the state keeps the poses
   of the last step). Stage 2c adds the rigid body on the host or on the device; the plan must
   say where the poses are made.
4. The default engine is `"warp"`. Record item 14 compares the two engines; the record of the
   validation of stage 2a (items 1 to 13) stays made with the engine `"reference"`
   (decision 1). A record of the validation made with the GPU engine is not done (19.27, "Not in
   this plan").
5. A residual above the band does not hold the state. Only a value that is not finite does
   (decisions 5 and 9; `find_fault` and `commit` of `_step_kernels.py`): a step whose solve did
   not converge is committed with its line, and its circulation goes into the wake. `advance` of
   stage 2c must say what it does with that line. A march past the limit of the straight run
   has no line at all (the limits above).
6. One engine has one `FlowSettings`. The wake length, the wake core and the density are launch
   arguments of the captured graphs (`DeviceEngine._launch`), and the guards (`CUTOFF_SINE`,
   `GAP_ROUND_OFF`) are constants of the kernels, so a change of them needs a new engine;
   `dt_s` and `te_fraction` are device inputs (`StepInputs.scalars`). The reference takes the
   settings at each step.
7. The gust input holds one sine component (`geometry.GUST_VALUES` = 8: the amplitude, the wave
   vector, the phase and on or off). A sea is not a gust: it is a table of harmonic rows (at most
   `SEA_ROWS` = 1024, `solver/sea_step.py`), a pinned input of each step. One launch in a second
   graph, captured at the build, sums the rows at all points (sea design 6.4, 7, sections 14 and
   15). A step takes a gust or a sea, not both.
8. The wake buffer has `ceil(wake_length_m / (v_low dt_s)) + 1` rows (`wake.wake_capacity`), with
   no upper limit and no message, and each wake kernel runs over all rows: the cost and the
   memory of a step grow as `wake_length_m / (v_low dt_s)`. A mesh plan with a low end of
   0.1 m/s gives 40 times the rows of the boat (4 m/s).
9. The device memory (`final-review/gpu_probe.py`): a process holds about 166 MiB of VRAM from its
   first GPU build, and the probe saw no drop before it ended; each boat simulator adds about
   1.7 MiB (21 simulators: 200 MiB). A `Simulator` has no `close()`. After `del` of the
   simulators 7.4e6 of the 4.4e7 bytes in use of the pool of Warp (about one sixth) wait for
   `gc.collect()`, and after it the process still holds 200 MiB. A long-lived process (the
   real-time loop of stage 2c) must know it: the rule of this machine is that a process does not
   hold VRAM while it is idle.
10. `Simulator.fp32_difference` is of the circulation of the test solve only. It does not show a
    difference of the loads at a welded strut foot with no core or a small core (3.5e-7 on the
    boat where the part loads differ by 1.7e-3; the limits above). A test solve on the loads is
    not taken (a decision of Denis).

### 19.29 A part that moves trailing edge first: a health line (2026-11-25)

Purpose: 19.28 ("Limits") left one state with no line: a flow more than about 90 degrees from a
part. Words of Denis on it: "90 flow it's normal we don't get something right no ? way past
lifting surfaces validity?", then "yes" to a health line at the limit of the model itself. So
this section does not make that state right. It makes it said.

**The rule.** For each strip of a lifting part, at each captive case and each step of a march:
the chord (from the middle of the leading corners of its first ring, a quarter of a panel aft
of the leading edge, to the middle of its trailing-edge nodes, moved by the joint angles) and
the velocity of the middle of its trailing edge from the body velocities. When that velocity
has a positive component along the chord, the trailing edge goes ahead of the leading edge:
the flow is more than 90 degrees from the chord. The result then has
the line `flow from the trailing edge of <parts>: outside the lattice model`; a march has one
line `steps <first> to <last>: ...` for each run of steps with the same parts. The run goes on
(section 6, rule 13).

**Why 90 degrees, and what it is not.** The lattice sheds its wake from the trailing edge with
the steady Kutta condition. `walree1999` (wake model) takes the criteria of `katz1991` for that
condition; two of them: the angle of attack does not exceed the stall angle, and the velocity
normal to the surface at the trailing edge is small against the speed of advance. The 90
degrees of this rule
is not one of these criteria and is not a measured threshold: it is the point where the edge
that sheds the wake is no longer the downstream edge. The model is not valid long before
(stall). A line for an incidence past stall needs a stall angle for each section: it comes with
the section tables of stage 3 and is not in this section. **Gap until then:** between stall and
90 degrees a result has no line.

**Where.** `hydrosandbox.sim.validity` (`ChordCheck`, `captive_line`, `march_lines`), called by
`Simulator.captive` and `Simulator.prescribed`. The check is on the host in fp64 and is the same
for the two engines: no file of `solver/reference` or `solver/device` changes. Order of the
health: the lines of the engine, the rotation-rate line of a captive case, this line, the line
of `junction_without_core`, the fp32 line. Not counted: the rate of a joint, a flap angle, a
gust. No tolerance: at 90 degrees exactly the sign of a round-off decides. The chord of the
rule differs from the line of the true leading edge to the trailing edge by up to 0.7 degrees
on a cambered section (the review of this change: 0.5 degrees on the boat front foil).

**What follows from the rule (each one measured or tested).**

- The reference boat at 6 m/s with the aft yaw joint at +0.35 rad: no line at a leeway of 69
  degrees (89.05 degrees at the aft parts), the line for the elevator and the rudder at 71
  degrees (91.05). No line with -0.35 rad at a leeway of 85 degrees, and none with no joint
  angle at 89 degrees (`tests/sim/test_validity.py`). Each bad case of 19.28 is above 90
  degrees (a march from 92.1 degrees, a captive case from 95.1), so each one has the line.
- The cases at 90.1 and 91.1 degrees of record item 14c are in the bands and have the line:
  the line says "outside the model", not "wrong numbers".
- A step with no forward speed and another body velocity can have the line: in the march "boat
  stop and go" of the proof probe of 19.25, steps 7 to 20 have `no forward motion, no wake
  shed` and now also the line for the front foil. This is the one difference of the 24 cases
  of that probe on the reference engine (334 fields, 1 different: that health).
- With no forward speed each strip is within about 1 degree of 90 degrees, so the parts in the
  line follow the sign of a small angle: in a heave at no speed the line names the front foil
  for one sign of the heave and the front strut for the other, and a heave sine of 200 steps
  gives 11 lines (the review of this change, `review/probe3.py` and `probe4.py` in
  `~/claude-scratch/2026-11-25/trailing-edge-line/`). The line is true there, the list of
  parts has no meaning, and the engine line `no forward motion, no wake shed` is on the same
  steps. With a surge of 0.01 m/s there is no line. To leave the line out of the steps with no
  forward motion is not taken (a decision of Denis).
- The cost is one frame tree for each new set of joint angles. Measured on the host for a
  march of 200 steps (reference engine build, 2026-11-25, machine under load): with held
  joints 0.05 ms a step (boat) and 0.03 ms (MiniPOC); with each joint in motion 0.38 ms (boat)
  and 0.62 ms (MiniPOC), against a GPU flow step of 1.39 and 2.32 ms (19.28). It is outside
  the step time of a result. The real-time loop of stage 2c has the poses of the step already
  and must use them, not make them a second time.

**Changed with it.** The two tests of `tests/sim/test_engine.py` that recorded "no line" as a
known gap now assert the line on the two engines. The limit cases of record item 14 were made
again (their health has the line; items 1 to 13 and the band values of item 14 do not change).
The texts of the README, of `sim/simulator.py` and of `solver/device/captive.py` say the line
in place of "not solved by either engine, no line". Three of the text defects that the last
re-review of the Warp plan left (`final-rereview.md` of its run records: m1, m3 and the range
"15 to 5e4") are gone with these sentences; the column label and "4e31 times" of 19.28 stay.

**Not done.** No refusal of such a case. No line between stall and 90 degrees (above). No line
for a small `wake_core` above 0 at a welded strut foot, and no test solve of the build on the
loads (19.28, "Limits"): they wait for a decision of Denis.

### 19.30 The default tests keep the reference results in a store (2026-11-25)

Purpose: the free-wake prototype ran on NumPy at seconds for each step. Words of Denis on it:
"we should remove the cpu only testing from default test suite once we have a working warp
implemenetaion?". The GPU engine works (19.28), so this is done now, before the free wake.

**Measured first** (`pixi run test` on main at b9b5351, 235 s; the time inside the code of
`solver/reference` and of `solver/device`, outermost call, with `sys.monitoring`):

| Part | Time | Share |
|---|---|---|
| Reference solver (NumPy) | 130 s | 59 % |
| GPU engine, the 444 GPU tests | 5 s | 2 % |
| The rest (CAD 19 s, pictures 8 s, the MiniPOC project 6 s, meshing, the command line) | 86 s | 39 % |

Of the 130 s, about 98 s are marches that give the arrays that the GPU must match
(`tests/solver/device/`, `tests/sim/test_engine.py`) and about 31 s are tests of the reference
itself. 32 tests have 115 s of it; the other 859 tests that enter the reference have 14 s.

**Approaches.**

- A. Move each test that runs the reference to the validation tier. About 80 s, and the
  default suite no longer compares the GPU with the reference at all.
- B. Keep the comparisons and keep the reference results in a store on disk that follows the
  source files. **Taken (Denis: "B").**
- C. Commit stored values. The arrays are 3 to 5 MB for each craft (44 MB in all), so only
  small values could be committed and the comparisons of each GPU module would leave the
  default suite, as in A; it also needs a record command and a check for stale values.

**The rule.** `tests/oracle.py`, `stored(function)`: the function computes its value one time
and writes it to a file; a later session reads the file when its key holds. The key is a hash
of (a) the names and the bytes of each file that a reference result can depend on: all of
`src/hydrosandbox` but `solver/device`, `vessels/minipoc/project`, `tests/helpers.py`,
`tests/oracle.py`, `tests/solver/device/cases.py` and `runs.py`, `pixi.lock`, with the versions
of Python and NumPy; (b) the bytes of the source file of the function; (c) the arguments. The
list (a) is wide on purpose: a file too many costs one slow run, a file too few gives a stale
oracle. A path of the list that is not there is an error. One file for each function and set of
arguments, so the store does not grow with each change of the code (a file of a function or of
arguments that no test uses any more stays until `pytest --cache-clear`). The files are in the
cache directory of pytest (`.pytest_cache/d/hs-oracle`, not in git).

Three guards, from the review of this change:

- The stamp is made when `tests/oracle.py` is imported (the first import of `conftest.py`,
  before the package), and the hash of the source file of a function when its module is
  imported. Before a value is written they are made again; when one differs, the value is not
  written. Without this, a key file edited while a session runs gave a value of the old code
  under the key of the new file, read by each later session (shown by a probe of the review).
- The first line of a file has the key and the hash of the value bytes. A file with other
  bytes is not read (the review: a block of zeros in a file was read as a value in 45 of 100
  cases).
- `pytest --oracle check` (`pixi run test-oracle`, the default suite) computes each value and
  compares it with its file, field by field and bit by bit; a difference is an error that
  names the place. This is the check of the store that does not depend on the key. Run it
  before a merge of a change of the reference. `pytest --oracle live` reads and writes no
  file; the validation tier runs so, but it computes other values than the default suite (its
  runs have 200 steps), so it is not that check.

The end of a session says the counts: values read, computed, compared, not written.

**Stored:** `reference_states`, `first_step` and `reference_march` of `cases.py`,
`reference_run` of `runs.py`, the 150-step march of the fields test of `test_step.py`, and the
four reference marches of `tests/sim/test_engine.py` (a `Result` holds read-only mappings that
`pickle` does not take: its fields are stored and the result is made again from them). 24
values, 44 MB.

**Moved:** the marker `reference_slow` ("marches the fp64 reference solver for more than about
1 s") on seven tests: four of `tests/solver/test_march.py`, two of `tests/solver/test_step.py`,
one of `tests/sim/test_simulator.py` (21 s). `pixi run test-validation` runs them with the
bands.

**Results** (same machine, same day):

| Run | Before | After |
|---|---|---|
| `pixi run test`, no change of the reference | 235 s | 95 to 108 s |
| `pixi run test`, first run after a change of a key file | 235 s | 217 to 226 s |
| Time inside the reference solver | 130 s | 20 s |
| Tests | 1409 passed, 14 xfailed | 1418 passed, 14 xfailed (16 new tests of the store, 7 moved) |
| `pixi run test-validation` | 126 passed, 2 xfailed | 133 passed, 2 xfailed, 16 min 58 s |
| `pixi run test-oracle` | | 220 s; the 24 stored values are those of a new session bit for bit |

The first run of `pixi run test-oracle` found one field that is not a result: the wall time
`step_time_s` of the four stored results of `tests/sim/test_engine.py`. It is stored as 0.

**Not as first said, and why.** The words to Denis for B were "the reference's own tests move
to the validation tier, and the simulator behaviour tests move to the GPU engine", for about
90 s. Measured: `tests/sim/test_simulator.py` on the GPU engine takes 12.9 s against 10.1 s on
the reference (the build of a GPU simulator costs more than a march of 11 steps), and 4 of its
41 tests are tests of the reference engine. So that file stays on the reference. Of the
reference's own tests only those above about 1 s moved; the others (46 tests of the march and
the step, 4 s) stay as guards in the default suite, as `tests/solver/test_unsteady_guard.py`
does for the unsteady bands.

**Limits.**

- The first run after a change of the reference, of the mesher, of the definition or of the
  helpers is as slow as before. This is the state of each run while the free wake is written
  in the reference; it is fast again for the work on the GPU twin.
- The key does not see what is outside its list: an environment variable, the linear algebra
  library when `pixi.lock` does not change, a helper of a later stored function in a file that
  is not in the list. `pixi run test-oracle` finds such a case; nothing runs it by itself.
- The seven `reference_slow` tests need no GPU, but `pixi run test-validation` has GPU tests.
  On a machine with no GPU: `pixi run pytest -m reference_slow`.
- About 87 s of the 108 s are not the flow solver (CAD 19 to 26 s, pictures 8 s, the MiniPOC
  project 6 s).
  Not touched here.
- The files are read with `pickle`: only this module writes them.

### 19.31 The free ring wake (2026-11-25; approved by Denis)

**Approval (2026-11-25).** Denis approved this section ("ok, as recommended") with these four
decisions:

1. The free wake is on by default (`free_wake_m=0.0`). The loads of a craft with two foils
   change (boat elevator -3.9 %).
2. The bands of tests 1 and 2 are 0.5 deg and 10 %. The height of the sheet is a record with
   no band.
3. The bound core at the wake nodes stays (rule 4), with no source for its radius. The load of
   the MiniPOC elevators is an open item for the CFD validation.
4. The captive solve keeps a straight wake. A steady free wake is a later design.

Purpose, in the words of Denis: "my main interest is front to back interaction" (the wake of
the front foil on the aft foil). He chose the free ring wake ("yes" to approach B below) with a
throwaway prototype first. This section is the design that the prototype gives. It replaces 9.3
and 9.4 for the lifting surfaces of the real-time tier.

**The fault of today.** The wake rows of a march stay where the trailing edge shed them
(19.25: "no gust and no induced part"). This is the "curved" sheet of `walree1999` §5.2. The
downwash of the foil does not move its own sheet, so the sheet of the front foil stays at the
height of its trailing edge. Our craft have the foils at one height: the sheet goes through
the elevator. `godo2023` §2.5.2 names the case: "Hydrofoil vessels typically have all
hydrofoils in the same horizontal plane [...] A minor vertical convection of the wake might
hence have significant effects on the induced velocities on downstream hydrofoils, as it alters
the wake trajectory into a path underneath rather than straight onto the latter."

**Approaches.**

- A. The wake of today, with the wake core of 19.15 to keep the loads finite. The sheet is in
  the wrong place by 20 to 35 mm at the elevator (measured below).
- B. A free ring wake: the corner points of the wake rings move with the local induced velocity
  (`katz1991` §13.12, "Vortex wake rollup"; `walree1999` §5.2 "rolled-up"). The rings, the
  circulation rule, the junction rule and the core stay. **Taken (Denis: "yes").**
- C. The particle wake of 9.3 (`alvarez2024`). It has a new kernel, a conversion rule, a core
  law, a removal rule and a gap at the cut end (9.3). It stays the option for a propeller and
  for the thick tier. Not for this work.

**What the prototype measured.** The prototype is NumPy on top of `reference.step` (not in the
repository; `~/claude-scratch/2026-11-25/free-wake-proto/` and `free-wake-design/`, with a
page of the results, `report.html`). "Today" is the wake of 19.25; "free" is the rule below,
with the nodes free for 1.2 m behind each trailing edge (more than rule 3 frees). The runs of
the boat had the first form of the bound core (rule 4, third item); on the boat the forms agree
to 0.01 %.

| Case | Today | Free |
|---|---|---|
| Reference boat, 6 m/s: height of the front sheet below the elevator | 0.6 mm | 28.7 mm |
| Reference boat: elevator Fz | 75.77 N | 72.81 N (-3.9 %) |
| Reference boat: front foil Fz | -594.90 N | -594.77 N |
| Reference boat, mesh x2: change of the elevator Fz | +1.0 % | -0.1 % |
| Reference boat, sway 0.5 m/s, elevator moved 0 to 30 mm to the side: scatter of the sway effect about a line | 6.5 N | 1.3 N |
| The same, -60 to +60 mm (22 points): the sway effect is a line, 0.13 N/mm | not run | scatter 1.2 N |
| Reference boat, 800 steps: drift of the elevator Fz in the last 100 steps | 0.0000 N | 0.0000 N |
| Reference boat, heave 20 mm at 2 Hz: elevator Fz amplitude | 132.3 N | 128.6 N (-2.8 %), phase +0.5 deg, as smooth |
| Reference boat, heave 10 mm at 6 Hz (the lift of the front foil changes by 68 %): step-to-step roughness of the elevator Fz | 3.1 N | 5.7 N (amplitude 122 N) |
| Kitefoil, 6 m/s, 2 deg: stabiliser Fz | 72.20 N | 77.03 N (+6.7 %) |
| Kitefoil: height of the front sheet at the stabiliser | -26.6 mm | +2.0 mm (the sheet goes through the stabiliser) |
| MiniPOC, 8 m/s, 2 deg: elevator Fz (each) | -18.30 N | -18.32 N (see "The MiniPOC" below) |
| MiniPOC: height of the front sheet at the elevators | -13.1 mm | +22.2 mm (-10 to +45) |
| Lone wing, aspect ratio 6, 10 deg: lift coefficient | 0.7496 | 0.7489 (-0.1 %) |

The 6 Hz case: the sheet sinks by about 9 to 47 mm as the lift changes, and the elevator meets
it one time in each period. `walree1999` §5.2 reports the same for a fore-aft pair in heave
("differences ... for the force amplitudes ... especially for the lift force"). It is a record,
not a pass value.

**Against NACA Report 651 and 648** (`silverstein1939`, `silverstein1938`; the numbers of the
reports are in `~/claude-scratch/2026-11-25/free-wake-design/naca-data.md`, read from the page
images). A flat rectangular wing of aspect ratio 6, 4 x 24 rings, each node free. x is the
distance behind the quarter-chord point in semispans (1 semispan = 3 chords); the aft foil of a
craft is at 0.6 to 1.6.

- Largest downwash angle in the plane of symmetry, x = 0.6 to 1.6, against the measured
  curves of R651 Fig. 18: the model is within 0.41, 0.30 and 0.42 deg (5 by 30 in wing, C_L
  1.09, 0.74, 0.25) and 0.19 and 0.47 deg (2 by 12 ft wing, C_L 1.16, 0.64). The lifting-line
  calculation of the report is within 0.70, 0.36, 0.42, 0.53, 0.59 deg. The report gives its
  angles as "accurate to within about ±0.25°", and two of its figures differ by up to 0.5 deg
  for one case.
- Height of the sheet centre below the trailing edge for C_L = 1, percent of the semispan:

  | x | 0.35 | 0.65 | 1.0 | 1.6 |
  |---|---|---|---|---|
  | R648 Fig. 1 (computed by the authors, lifting line, `h = ∫ tan ε dx`) | 1.6 | 5.1 | 8.2 | 13.2 |
  | Model, free wake | 1.9 | 5.7 | 9.2 | 14.5 |
  | R651 Fig. 20, measured wake centre, part that changes with the lift (C_L 1.09 minus 0.25) | | 3.4 (x 0.62) | 7.5 | 13.2 |

  The measured line is the centre of the viscous wake (the least dynamic pressure), which the
  report takes as the sheet. Its three curves are about 1.1 deg steeper than its own downwash
  at each lift (cause not stated), so only the part that changes with the lift is compared.
  From x = 0.62 to 1.62 the sheet sinks by 9.8 (measured), 9.3 (model) and 8.4 (R648) percent
  of the semispan for C_L = 1. The model sheet is 1.4 to 2.1 percent of the semispan (0.04 to
  0.06 chord) lower than the measured wake centre; the difference is there at the first
  measured station, 0.8 chord behind the trailing edge. About 0.4 percent of the semispan of
  it is the time scheme (rule 2); the cause of the rest is not known.
- The displacement is in proportion to the lift (5 and 10 deg: 0.3 % apart). R651 concludes:
  "The rolling-up of the trailing vortex sheet may be neglected, but the vertical displacement
  of the vortex sheet requires consideration." The model has the two.

**The rule.** In the march only, on the two engines.

1. **What moves.** A wake node is a corner point of a wake ring, or a start corner of the wake
   (`FlowState.lead`). After the loads of step n, each free node moves by `dt * v`, with `v`
   the induced velocity at the node of the bound rings, the wake rings and the patch triangles
   of step n with the circulation of step n (`katz1991` Eq. 13.153 and 13.154: "each vortex
   must move with the local stream velocity"). Step n + 1 then moves each wake node with the
   body motion as today. The circulation of a wake ring does not change (`katz1991` §13.12
   takes the stretching as small, and so do we).
2. **Time scheme.** Explicit, one evaluation for each step, at the node (`katz1991`; DUST,
   Ptera, vortexje, OpenVOGEL do the same). Its error is of first order in the time step. On
   the lone wing the slope of the sheet is 1.10 times the downwash in the first half chord,
   1.03 to 2 chords and 1.01 behind; the height at 3 chords is 5 % more than the limit of a
   small time step (2.7 % with half the step). On the boat this is 1.2 mm of the 28.7 mm and
   0.2 % of the elevator load.
   **Looked at and not taken:** the velocity midway between the node and the next node
   downstream (`godo2023` §2.5.2). It removes that error at no cost (slope ratio 0.98 to 1.01,
   the same height at the two time steps; boat elevator 72.95 N, kitefoil stabiliser 76.92 N).
   But on the MiniPOC the wake lines near the tip of the front foil then do not settle (they
   move by 8 mm in 10 steps) and the elevator load moves between -33 and -41 N with no end in
   500 steps. At a node the segments of its own line give no velocity; at the midway point they
   do, and the tip roll-up of a lattice with narrow tip strips is then not stable.
   `walree1999` §5.2: "The wake sheet tends to become chaotic at strongly deformed edges."
   The predictor-corrector of `marten2015` (two evaluations) was not tried.
3. **Which nodes are free.** A node is free while its body x is not less than the x of the
   aftmost trailing-edge node of the lifting parts minus `free_wake_m`. `free_wake_m` is a new
   setting of `hs.Lattice`: 0 (the default), a length, `math.inf` (each node is free), or None
   (no node moves: the wake of 19.25). A node that is no longer free keeps its place and moves
   with the body motion only. Sources: `godo2023` §2.5.2 deforms "only the upstream section of
   the wake, typically limited to 5–15 chord lengths"; `willis2006` §5.2.3 computes no induced
   velocity for the far wake. The place of the limit (the aftmost trailing edge) has no source;
   it is measured: elevator Fz of the reference boat 74.31 N (free 0.4 m behind each trailing
   edge), 73.44 (0.6), 72.89 (0.72, the leading edge of the elevator), 72.811 (0.80, its
   trailing edge), 72.809 (0.9), 72.812 (1.2), 72.794 (each node). On the lone wing a limit at
   4 or 8 chords leaves the sheet ahead of it as it is (4 digits). A second reason: the far
   end of a wake that is all free rolls up at the cut (node speeds of 3 to 12 m/s there, more
   with a smaller core).
4. **The core at a wake node.** `katz1991` §14.1: "an artificial vortex core (or cut-off
   distance) must be defined". The form is the solid-body core of 19.15 (`walree1999` §5.2).
   The cores act at each wake node: no rule of "the other part" here, and no radius of the
   point. `wake_core=0` is no core at all, also for the free wake (as today; legal, and
   against `katz1991` §14.1).
   - A wake segment and a patch edge have the radius of 19.15, also at the nodes of their own
     part. (`walree1999` uses no core for its own roll-up and reports chaos far behind.)
     Measured: wake core 0.5, 1 and 2 give the same sheet behind the lone wing (4 digits) and
     the same elevator load of the boat but for 2 (-0.5 %).
   - A bound segment has the radius `wake_core / 2` times the size of its ring across the
     segment (the chord of the ring for a spanwise segment, the width for a chordwise one), on
     each bound segment, also the aft segment of a trailing-edge ring. The principle is
     `alvarez2024a` §II.B (9.4: a wake point near a surface must meet a smooth field); the
     radius is the size rule of `walree1999` §5.2 put on a bound ring, with no source for that
     use. Measured against no bound core: boat elevator 16.601 against 16.603 N (2 deg),
     kitefoil stabiliser 77.03 against 76.99 N, MiniPOC elevator -18.32 against -21.80 N.
   - The leading segment of the newest wake row lies on the aft segment of its trailing-edge
     ring. At a wake node it gets the radius of that bound segment, so the two cancel as they
     do with no core (19.15, item 6). The prototype had the core on the bound one only at
     first: two wake nodes of the kitefoil front wing that pass 3 mm from the stabiliser
     trailing edge got 3.4 m/s; with the same radius on the two the largest node speed there is
     0.75 m/s and the stabiliser load is the same (77.03 against 77.02 N).
   - The radii of 19.17, rule C (`kernels.bound_core`) are not used here: with them the MiniPOC
     elevator is at -21.8 N, as with no bound core.
   - The load points and the collocation points keep the rules of 19.15 and 19.17 as they are.
5. **One velocity for one node.** A node is known from the layout: a node line (a
   trailing-edge node of the lattice, which neighbour strips of one part share) and a row. The
   corners of a node get one displacement. Two lines of two parts that start at one place (a
   junction, rule E of 19.23) are two nodes with the same coordinates: the velocity is the same
   function of the place with the same order of the sum, so they get the same bits. The
   requirement, and a test on each engine: corners that have equal bits before the move have
   equal bits after it (the rings stay closed and joined).
6. **The start corners.** `lead` of step n moves as the other nodes (it is the aft edge of the
   row that step n + 1 sheds), also on a step that shed no row.
7. **Not changed.** The newest row, rule D and rule E, the cut at `wake_length_m`, the wake
   capacity of the device, the matrix and its key, the right side, the loads, the health lines,
   the captive solve (a straight wake). The gust does not move the wake (as today).
8. **Faults.** A wake node that is not finite is a `StepFault` ("fault, not a number in the
   wake"); the state is not written.

**The step.** A seventh phase `wake_free` after `loads`: the node velocities and the new
places of `wake_rows` and `lead`, written to the state with the other results of the step.
`StepOutput.wake` stays the wake that the solve of the step used.

**The interface.** `hs.Lattice(free_wake_m=0.0)`; `FlowSettings.free_wake_m`. With None the
results are those of today, bit for bit. With the default a craft of one lifting part with a
straight trailing edge has no free node, so its results do not change either.

**The MiniPOC: an aft foil in the tip roll-up, not settled.** The elevators of the MiniPOC
reach as far out as the tips of the front foil (y to 0.52 m, both), so their outer part is in
the tip roll-up of the front sheet, and their inner part is behind a strut junction. Their
load is small (18 N each; the front foil has 2,685 N) and it changes with each choice of this
design: -18.30 N (today), -18.32 N (the rule), -21.80 N (no bound core at the wake nodes), -33
to -41 N and not steady (velocity midway). `morch1992` §3.5.3 found the same for a rear foil
behind the rolled-up sheets of two front foils: "the inflow angle changes with more than 5
degrees over a short length of the rear foil span", it grows as the smoothing parameter gets
smaller, and "we can do no better than guess" its size. There is no measurement in the corpus
to judge this case. It is a case for our own CFD validation; until then the load of an aft
foil in a tip roll-up has no accuracy claim. The sinking of the sheet (the boat, the kitefoil,
the NACA wings) does not depend on these choices.

**Cost on the GPU, measured** (the existing kernel `launch_induced` at the node count, RTX
5060 Ti, p50; a step of today is 1.38 ms for the boat and 2.33 ms for the MiniPOC, and the
budget of 19.1 is 4 ms):

| Nodes x rings | Time |
|---|---|
| 2,050 x 3,952 (boat, 6 m/s, free for 1.2 m behind each trailing edge) | 0.98 ms |
| 2,635 x 6,202 (MiniPOC, the same) | 1.84 ms |
| 4,050 x 3,952 (boat, each node free) | 1.94 ms |
| 8,300 x 8,216 (MiniPOC, a full wake buffer, each node free) | 6.89 ms |

With rule 3 at its default the free nodes are those of the front parts over the craft length:
about 800 on the boat at 6 m/s. The time is to be measured on the twin; it is not a pass value.

**Tests and bands** (for approval; a band is hard, a failure is reported and not tuned).

The wing of tests 1 to 3 is that of the prototype (`wing.py`, `naca_compare.py` in the scratch
directory; they become a script of the validation tier and a data file of the NACA numbers
with the figure and the reading uncertainty of each): a flat rectangular foil, aspect ratio 6,
4 x 24 rings of one size, 6 m/s, `dt = c / (4 U)`, 10 deg, a wake of 20 chords, 35 chords of
travel, `free_wake_m=inf`. The downwash is that of the bound rings, the wake rings and a
straight extension of the last wake row, in wind axes. The values for another lift coefficient
are in proportion (one run; the prototype at 5 deg agrees to 0.3 %).

1. Against R651 Fig. 18 (measured): the largest downwash angle in the plane of symmetry at
   x = 0.6 to 1.6 semispans for the five lift coefficients within 0.5 deg (the difference
   between two figures of the report for one case; prototype: 0.47 deg at worst, at one of 29
   points; the next is 0.42).
2. Against R651 Fig. 20 (measured): the sinking of the sheet centre from x = 0.62 to 1.62 for
   C_L = 1 (the part that changes with the lift) within 10 % of 9.8 percent of the semispan
   (prototype: 9.3, -5 %). The height itself is a record (prototype: 1.4 to 2.1 percent of the
   semispan too low), with no band, because its cause is not all known.
3. The sheet follows its downwash: the slope of the centre line over the tangent of the
   downwash on it is 0.95 to 1.05 from 0.5 chord behind the trailing edge (prototype: 1.03 and
   1.01). Record: the same ratio in the first half chord (1.10) and the change of the height
   at 3 chords with half the time step (2.3 %).
4. `free_wake_m=None` gives the results of today, bit for bit. The proof is made one time:
   the 24 stored values of 19.30 are copied before the first edit of the reference and
   compared (`oracle.difference`) with the values of the new code at `free_wake_m=None`. The
   lasting test: with None no wake node moves but with the body motion.
5. The reference boat: elevator Fz within 0.1 % for `free_wake_m` 0, 0.4 and `inf` (prototype
   0.03 %); mesh x2 changes the elevator Fz by less than 0.5 % (0.1 %); 800 steps with no
   drift and no health line.
6. The side-shift sweep of the boat (sway 0.5 m/s, -60 to +60 mm): scatter about a line under
   2 N (1.2 N).
7. The bands of 19.7 and 19.11 (Wagner, the lone wings) hold with the default; measured, not
   assumed.
8. The two engines: the node velocity in the kernel band; marches with the free wake in the
   run band. The kitefoil (the sheet goes through the stabiliser) and the MiniPOC are the hard
   cases: their differences are measured and reported.
9. Records with no band: the two heave cases above, the MiniPOC elevator load, the step time
   of the boat and the MiniPOC on the GPU, the largest node speed of each craft.

The tandem tests of `walree1999` §3.3 (9.9) are near the free surface: they wait for stage 5
and for the CFD cases, as 19.5 says (corrected on 2026-11-27: this line said "stage 2c"; the
two designs of stage 2c, 19.32 and 19.34, hold no tandem test).

**Order of the work.** The reference first (the oracle), then the Warp twin, as 19.8. While
the reference changes, each default test run computes the stored results again (19.30).

**Which engine runs which test** (the writer's call). A free step of the NumPy reference costs
seconds (about 3 million ring sums for 800 nodes), so:

- The stored cases of 19.30 and the engine bands of 19.27 test other things (stop steps, a
  gust, a short wake, no core): they take `free_wake_m=None` and keep their values.
- New stored cases compare the two engines with the free wake on short marches (40 steps or
  less) of the boat, the MiniPOC and the kitefoil.
- Tests 1 to 3 run on the reference in the validation tier (about 15 minutes). Tests 5 and 6,
  the 800 steps and the records of test 9 run on the GPU engine, after test 8 holds.

**No source, said plainly.** The radius of the bound core at a wake node (rule 4; it changes
the MiniPOC elevator load from -21.8 to -18.3 N); the place of the free limit (rule 3); the
wake core at the nodes of the same part with the radius of 19.15 (rule 4; a core is required
by `katz1991`, its size is ours). Each has its measured effect above.

**Limits and open items.**

- The load of an aft foil in the tip roll-up of a front foil is not settled (the MiniPOC,
  above).
- The time scheme is of first order: the sheet is 5 % too low at 3 chords at `dt = c / (4 U)`.
- The captive solve keeps a straight wake. For a craft with an aft foil in the sheet of a front
  foil, a captive result is not the steady state of a march (boat elevator: 3.9 %). A steady
  free wake for the captive solve (the displaced sheet of R651, `h = ∫ tan ε dx`) is a later
  design.
- The gust does not move the wake.
- The model sheet is 0.04 to 0.06 chord lower than the measured wake centre of R651 from the
  first chord behind the trailing edge on; the cause is known in part only.
- Not run in the prototype: joints in motion, a turn (yaw rate), rule 3 in the form of this
  section (the prototype frees a length behind each trailing edge), rule 6 on a step that shed
  no row (the prototype does not move the start corners on the first step), fp32.

**Results of the run (2026-11-26).** Plan 2026-11-25-free-ring-wake, tasks 1 to 8 (branch
`free-wake-design`). The rules above are not changed. The values are those of the task reports
of the plan, of record item 15 (`docs/validation/stage2a.md`, section 15; the GPU engine with
`free_wake_m=None` against the default) and of the tests. A band that fails is not tuned: its
test is a strict expected failure with the measured value, and it waits for Denis.

| Test | Measured | Band | Result |
|---|---|---|---|
| 1. Largest downwash against R651 Fig. 18, each x of the report from 0.6 to 1.6 | 0.418, 0.344, 0.441, 0.199, 0.479 deg | 0.5 deg | holds |
| 2. Sinking of the sheet from x 0.62 to 1.62, C_L 1 | 9.275 against 9.798 % of the semispan (-5.3 %) | 10 % | holds |
| 3a. Slope over tan(downwash), interval form, 0.5 to 2 and 2 to 4 chords | 1.0323, 1.0111 | 0.95 to 1.05 | holds |
| 3b. The same at each node from 0.5 chord | 1.0775 at 0.54 c, 1.0521 at 0.79 c; 1.0087 to 1.0425 from 1.0 to 14.5 c; above 1.05 from 14.75 c to 4.97 at the cut at 20 c | 0.95 to 1.05 | strict expected failure (ruling R5) |
| 4. `free_wake_m=None` gives the results of before | the 24 stored values of 19.30 bit-equal (task 3); after the default changed, 20 equal and 4 equal but for `made_by.config` (task 7, ruling R10) | bit for bit | holds |
| 5. Boat elevator Fz with `free_wake_m` 0, 0.4, `inf` | 72.959, 72.820, 72.794 N: 0.23 % (0.4 and `inf`: 0.04 %) | 0.1 % | strict expected failure (task 8) |
| 5. Boat, mesh x2: change of the elevator Fz | -0.12 % | 0.5 % | holds |
| 5. Boat, 800 steps: trend of the elevator Fz in the last 100 steps; health | +0.000003 N; no line | 0.01 N (a number of the plan, no source); no line | holds |
| 6. Boat, sway 0.5 m/s, aft T-foil -60 to +60 mm: largest distance from the line | 1.19 N (line 0.118 N/mm) | 2 N | holds |
| 7. The bands of 19.7 and 19.11 with the default | no free node in any band march (task 7, a probe of `free_nodes`): the values of before; validation tier 141 passed in task 7, 145 passed and 4 strict expected failures at the end of task 8, 146 passed and 4 strict expected failures after the fix of the final review | the bands | holds |
| 8. Node velocity, device against reference | boat 1.3e-6, MiniPOC 6.7e-6, `t_ahead_4412` 2.4e-6 | 2e-5 | holds |
| 8. Free marches, force and moment error (`runs.FREE_RUNS`) | `boat free` 2.1e-6, 5.9e-6 (40 and 200 steps); `boat free all` 3.8e-7, 1.0e-6; `minipoc free` 1.2e-6, 5.9e-6; `kitefoil free` (5 m/s) 6.2e-7, 2.0e-6; `boat free turn` (final review: joints in motion, a yaw rate and a pitch rate, 40 steps) 6.4e-7, 8.9e-7 | 1e-4 | holds |
| 8. Node velocity with `wake_core` 0, device against reference | `t_ahead_4412` 2.66e-6; MiniPOC 2.72e-5 | 2e-5 | MiniPOC: strict expected failure (final review) |
| 8. `boat free stop and go` | force 8.5e-5 (inside), moment 1.189e-4 (above) | 1e-4 | strict expected failure (ruling R7) |

Each strict expected failure of the plan, for the list of Denis:

- Test 3b (ruling R5): the numbers of this section for test 3 (1.03, 1.01) are interval ratios;
  the per-node form of the plan fails near the wing (1.0775, 1.0521) and at the cut, where the
  sheet that is all free rolls up.
- `boat free stop and go`, run band (ruling R7): in the stop (steps 7 to 20, surge 0, heave
  0.2 m/s) the free nodes near the trailing edge of the front foil move forward over the foil
  (15.6 mm ahead of the trailing edge at step 20); at step 15 a wake node is 0.16 mm from a
  bound segment. The reference itself is not smooth: front foil Fz -46, -213, +724, -61 N at
  steps 14 to 17, against a steady 24 N with None. The two engines agree on the node places to
  0.01 mm; the solve amplifies their fp32 round-off.
- Test 5, the free limit (task 8): with 0 no node of the elevator wake is free (rule 3 takes
  one x for the craft, and the elevator has the aftmost trailing edge). The reference gives the
  same values (72.9593 N at 0, 72.8205 N at 0.4, 300 steps). The 0.03 % of the prototype was
  with its form of the limit, a length behind each trailing edge, so the elevator wake was free
  there.
- The node velocity of the MiniPOC with `wake_core` 0, kernel band (final review): band error
  2.72e-5 (2.7223e-5 measured again) against 2e-5 in the state "manoeuvre" with each node free.
  The cause is not examined.

The tests that take `free_wake_m=None` (the writer's call above, and task 7): the stored cases
of 19.30 (`tests/solver/device/cases.py`, `runs.PROBE_RUNS`, the stored results of
`tests/sim/test_engine.py` through `_boat()`, which also feeds its tests of a march past 90
degrees and of a march that stops on a fault); `tests/solver/test_march_junction.py::
test_prescribed_fields_list_the_patch_after_the_wake` (a test of the interface against
`march` with None); record items 1 to 14 (`FREE_WAKE_M` of `scripts/validate_stage2a.py`) and
the tests that read them (`test_wake_core.py`, `test_engines.py`). The bands on the oscillating
wing and band 2 of item 13 in `tests/validation/test_junction.py` keep the default (no free
node in the first; in the second 32 and 64 free nodes, march minus captive 0.14 to 0.26 N
against the band of 1.5 N, where record item 13 is made with None).

Record item 15 (no band), the table of the prototype made again on the GPU engine
(None against the default; prototype today and free in brackets):

| Case | None | Default |
|---|---|---|
| Boat 6 m/s: front sheet below the elevator | 0.6 mm (0.6) | 28.5 mm (28.7) |
| Boat: elevator Fz | 75.77 N (75.77) | 72.96 N, -3.71 % (72.81, -3.9 %) |
| Boat: front foil Fz | -594.89 N (-594.90) | -594.76 N (-594.77) |
| Boat, mesh x2: change of the elevator Fz | +1.00 % (+1.0 %) | -0.12 % (-0.1 %) |
| Kitefoil 5 m/s, 2 deg (top of the speed range of its plan): stabiliser Fz; front sheet at the stabiliser | 50.11 N; -26.7 mm | 53.55 N, +6.86 %; +1.6 mm |
| Kitefoil 6 m/s, 2 deg (the prototype; no line): stabiliser Fz; sheet | 72.20 N (72.20); -26.6 mm (-26.6) | 77.11 N, +6.80 % (77.03, +6.7 %); +1.9 mm (+2.0) |
| MiniPOC 8 m/s, 2 deg: each elevator Fz, not settled | -18.30 N (-18.30) | -18.14 N (-18.32) |
| MiniPOC: front sheet at the port elevator | -13.1 mm (-13.1) | +22.2 mm, -9.9 to +45.4 (+22.2, -10 to +45) |
| Boat, heave 20 mm at 2 Hz: elevator Fz amplitude | 132.31 N (132.3) | 128.72 N, -2.71 %, phase +0.50 deg, roughness 0.36 against 0.38 N (128.6, -2.8 %, +0.5 deg) |
| Boat, heave 10 mm at 6 Hz: roughness of the elevator Fz | 3.13 N (3.1) | 5.62 N, amplitude 121.81 N (5.7, 122) |
| Largest node speed | | boat 0.51, kitefoil 0.58 (5 m/s) and 0.68 (6 m/s), MiniPOC 3.50 m/s |
| Step time on the GPU, p50 (boat; MiniPOC) | 1.41; 2.32 ms | 1.96; 3.85 ms (`inf`: 3.73; 11.05 ms) |

The step times are those of the method of task 6 (200 calls of `DeviceEngine.step`; record
item 15e); the budget of 19.1 is 4 ms: the MiniPOC is under it at 0 and far above it at `inf`.
Not a pass value. The heave records use the method of the prototype; at 6 Hz the period is
33.3 steps and the analysis takes 33, so the phase there (+6.4 deg) is not a clean value.

What the run found that this section did not say:

- With no forward motion the free nodes near a trailing edge drift onto the foil, and the
  loads are not smooth (the stop above). Rule 6 moves the start corners also on a step that
  sheds no row. This section has no rule for a free node that enters a lattice. Open; it waits
  for Denis; no rule is added.
- A march past 90 degrees (19.29) with the default free wake does not grow and does not stop on
  a fault on the GPU engine: at 95.1 degrees at the aft parts the largest part force after 20
  steps is 3198.6 N against 3203.1 N with no joint angle; at 100.1 degrees the march makes 60 of
  60 steps. With None it grows (19.28) and stops on an fp32 fault. The cause is not examined.
  The health line of 19.29 still comes; the result is not valid with either value. Open, with
  the open decision of the Warp run on the flow past 90 degrees.
- A point 1e-8 m from the end of a patch edge with no core gets a very large velocity (the
  device gave 75,520 m/s where the reference gives 0, ruling R6): only corners with equal bits
  are safe there. In the engine the start corners of row 0 are a bit-equal copy of the patch
  corners.
- The node velocity of the MiniPOC with `wake_core=0` differs from the reference by 2.72e-5,
  above the kernel band of 2e-5 (a strict expected failure since the final review, with a
  passing twin; `t_ahead_4412` is in the band, 2.66e-6).
- The step time: with the default the MiniPOC step is 3.85 ms after the fault check of the
  wake became parallel (ruling R8; it was 4.77 ms with one thread). With `inf` the step is
  11.05 ms; `launch_free` alone was 5.1 ms in task 5 (3,738 active nodes); the parts of the
  phase at `inf` are not measured.
- The identity of a default configuration and the document format 1 are kept (ruling R9): a
  document with no `free_wake_m` reads as the default 0, so the march results of a default
  configuration change with the same identity. This waits for Denis.
- Test 3 and rule 2 give 1.10 for the slope ratio in the first half chord. The run gives
  1.1239 (the interval form, nodes at 0.048 to 0.293 chord) and 1.1406 (the one node at 0.293
  chord) with 4 rings; with 8 rings the interval value is 1.0662.
- "With the default a craft of one lifting part with a straight trailing edge has no free
  node" (the interface, above) is true only in forward motion and when each trailing-edge node
  is at one body x. Rule 3 takes one x for the craft: on a swept wing alone the inner span is
  ahead of the aftmost trailing-edge node, so its nodes there are free.
- A lone wing gets free nodes in a stop or in reverse (final review). With no forward motion,
  or a flow from behind, rule D (19.23) can put the start corners at the trailing-edge nodes,
  on the inclusive limit of rule 3, so they are free. A flat plate of 4 x 8 rings on the
  reference (`step`, surge 6 m/s, heave 0.3 m/s): bit-equal to None in forward motion; after 3
  stop steps 9 of 54 nodes are free, and the Fz of the first step after the stop is -225.84 N
  against -229.39 N with None. Lone wing
  of `helpers.lone_wing(16)` at the level of `hs.build`, reference: 10 stop steps give 4.47 N
  of difference at the first step after them (Fz -232.44 N with None); 10 steps at -1 m/s give
  up to 153.9 N. The two engines agree in the run band in these marches (stop: force 4.3e-7,
  moment 7.4e-7; reverse: 9.9e-6, 8.9e-6). Part of the open item on no forward motion; no rule
  is added.
- The six fields of `made_by` of a default march are the same before and after the change of
  the default (ruling R9), also `made_by["version"]` (0.1.0), while the loads change. The
  reference boat, `hs.Config(dt_s=0.005)`, surge 6, heave 0.2, sway 0.5 m/s, 40 steps, on main
  (858b6b9) and on this branch: `vessel`, `mesh_plan`, `config` (6a33447ef23a8ee0), `case`,
  `engine` and `version` equal; the elevator Fz of the last step 26.907 N on main against
  25.157 N on this branch (GPU engine; the reference 26.907 and 25.157 N).
- In `boat free stop and go` (`runs.STOP_AND_GO`, 40 steps) steps 7 to 20 also carry the line
  of 19.29, "flow from the trailing edge of front_foil: outside the lattice model", at the
  level of `hs.build`, with None and with the default, on the two engines. The run of
  `runs.FREE_RUNS` does not show it: it is a line of the simulator (`sim.validity`), not of
  `march`.
- Rule 3 at 0 leaves the wake of the aftmost part fixed (test 5 above). The measured place of
  the limit in rule 3 (74.31 N at 0.4, 72.811 N at 0.80) is of the prototype form; with rule 3
  the boat gives 72.959 N at 0, 72.820 N at 0.4, 72.794 N with each node free.
- The kitefoil runs at 5 m/s, the top of the speed range of its plan (3 to 5 m/s); the
  prototype ran it at 6 m/s. At 6 m/s the simulator gives no line, and the values agree with
  the prototype.

The open items of this section stay open: the load of an aft foil in the tip roll-up of a front
foil (the MiniPOC elevators: -18.14 N with the default, not settled), the captive solve with a
straight wake (the march with the default moves the boat elevator Fz by -3.71 % from the wake
of before), and the first-order time scheme (half the time step changes the height at 3
chords by -2.29 %).

**Amendment 1 (2026-11-26; approved by Denis).** Denis said "ok" to the recommendations on
the open decisions of the run above, and "ok" to this block. It is the text of the three that
change a rule, a test or a contract, with the measurements made for it; the code comes with
plan 2026-11-26-free-wake-amendment. The probe is in the scratch directory (`free-wake-amend/probe_stop_rule.py`, not
in the repository).

*A. A new rule 9: no free node on a step with no forward motion.*

9. **No forward motion.** On a step with `nu[0] <= 0` no node is free. This is the test that
   the march has today for "no forward motion" (19.23, 19.25: no row is shed, the health line
   `NO_FORWARD_MOTION`); no new threshold. Phase `wake_free` moves nothing on that step: the
   wake rows and the start corners after the step are those of the same step with
   `free_wake_m=None`, bit for bit. The places that the nodes got in the steps before stay.
   Rule 6 keeps its other case (the first step, which sheds no row in forward motion).

The reason is a limit of the method, not physics. A wake that is shed at speed keeps its
circulation when the craft stops, so its nodes move with the induced velocity and nothing
carries them away; they go into the bound lattice, and a lattice has no rule for a wake node
that goes through a surface. The remedy with a source is a core (`katz1991` §14.1), and the
core radius at a bound ring has no source (rule 4). **The switch has no source** (searched:
`katz1991` §13.12, `birdphd2021` §6.2.4, `walree1999`, `willis2006a` give no rule for a free
wake with no forward speed). It is a fall back to the wake of 19.25 on the steps where the
free wake is not usable.

Measured on the reference (fp64), the boat, `runs.STOP_AND_GO` (surge 6 m/s, heave 0.2 m/s, a
stop in steps 7 to 20, 40 steps); "rule" is a step with `free_wake_m=None` on each step with
`nu[0] <= 0`:

| | None | Default as built | Default with rule 9 |
|---|---|---|---|
| Front foil Fz in the stop, steps 8 to 20 | 3.6 to 24.5 N | -213.0 to +724.3 N | -13.2 to +25.2 N |
| Front foil Fz, first step after the stop (21) | -809.2 N | -921.1 N | -804.7 N |
| Front foil Fz, step 23 | -759.1 N | -764.0 N | -762.8 N |
| Elevator Fz in the stop, steps 8 to 20 | 0.72 to 2.09 N | 0.73 to 2.11 N | 0.71 to 2.09 N |
| GPU engine against the reference, force; moment (band 1e-4) | (stored run, in the band) | 8.5e-5; 1.19e-4 | 2.5e-6; 1.2e-5 |

The GPU value with the rule is from the probe (the engine with plain launches and no call of
`launch_free` on the stop steps), not from a built kernel.

What rule 9 does not do:

- **Reverse.** With surge -1 m/s in steps 7 to 20 the loads are not smooth with any of the
  three (front foil Fz: None -1385 to +3500 N; as built -171 to +553 N; with rule 9 -1365 to
  +2437 N). The march moves the wake forward through the foil; this is the limit of 19.25 and
  the health line of 19.29, not a matter of the free wake. With rule 9 the two engines agree
  there (4.5e-5; 4.2e-5); as built the force error is 7.6e-4, above the band.
- **A slow forward speed.** With `nu[0] > 0` the nodes are free at each speed. A hold at 0.3
  m/s in steps 7 to 20 gives no spike (front foil Fz within 14.0 N of None, largest at step 9);
  at 1.0 m/s within 2.7 N. Only a hold of 14 steps (70 ms) is measured. A long time at a speed
  that is small against the induced velocity of a wake shed at a high speed is not measured:
  a limit.
- The loads in a stop have no accuracy claim with either wake (the line of 19.29 comes at the
  level of `hs.build`).

Tests of rule 9 (a band is hard):

- A1. On each engine: after a step with `nu[0] <= 0` and the default, the wake rows and the
  start corners have the bits of the same step from the same state with `free_wake_m=None`.
- A2. `boat free stop and go` is in the run band of 1e-4. Its strict expected failure (ruling
  R7) and the passing twin go away.
- A3. A lone wing with a straight trailing edge, a march with stop steps and reverse steps, the
  default: each result has the bits of the march with None. So the sentence of the interface
  ("a craft of one lifting part with a straight trailing edge has no free node") holds again
  for each `nu[0]`; the swept wing stays the exception.
- Record, no band: the front foil Fz of the reference in the stop (the table above).

*B. Test 5 and the default of rule 3.*

Rule 3 and its default of 0 stay. The reason: with 0 the wake of each front part is free up to
the aftmost trailing edge with no length for each craft; a rule for each part needs a length
(0.8 m on the boat) and more free nodes, and the MiniPOC step is at 3.85 ms of 4 ms with 0.

- Test 5, first part, becomes: boat elevator Fz within 0.1 % for `free_wake_m` 0.4 and `inf`
  (measured 72.820 and 72.794 N: 0.04 %). The band and its claim ("a longer free wake changes
  nothing") stay; the pair is the one for which the claim holds with rule 3. This changes what
  a hard band compares: it is the decision of Denis, not a tuned band.
- The value at 0 is a record and a limit: 72.959 N, 0.23 % from each node free, because rule 3
  at 0 leaves the wake of the aftmost lifting part fixed. The effect of the free wake on this
  load is -3.71 %.
- The strict expected failure of test 5 and its twin go away.
- The numbers in rule 3 ("74.31 N at 0.4 ... 72.811 at 0.80") are of the prototype form (a
  length behind each trailing edge). With rule 3: 72.959 N (0), 72.820 N (0.4), 72.794 N
  (`inf`). The step time at 0.4 is not measured.

*C. Test 3.*

- The interval form (3a: 1.0323 and 1.0111, band 0.95 to 1.05) is test 3; the numbers of this
  section were interval ratios. The form at each node (3b) and its strict expected failure go
  away. Its values stay in the results above as a record (1.0775 at 0.54 c; above 1.05 from
  14.75 c to the cut).
- The record of the first half chord is 1.124 with 4 rings along the chord (1.066 with 8),
  not the 1.10 of rule 2 and test 3.

*D. The identity and the document.*

The fault: `identity` leaves out each field at its default, and `free_wake_m` came in with a
default (0, the free wake) that is not the behaviour of before. So a default configuration has
one identity (6a33447ef23a8ee0) for two behaviours: boat elevator Fz 26.907 N on 858b6b9 and
25.157 N now, with the six fields of `made_by` equal.

- A document with no `free_wake_m` means None (no node moves): the behaviour when the document
  was written. `from_document` gives None for it (today: 0).
- `identity` leaves out `free_wake_m` when it is None, and writes it for each other value, 0
  also. So a configuration with None has the identity of before 19.31 (the default
  configuration with None: 6a33447ef23a8ee0), and the default configuration (`hs.Lattice()`,
  0) gets a new identity.
- `to_document` writes the field always (as today). `hs.Lattice()` stays at 0.
- Format 1 stays, with no exception: each document of before reads as it was made, so no
  document needs a change. The rule for the docstring of `FORMAT_VERSION`: a new field keeps
  the format when a document with no field means the behaviour of before the field.
- Cost: the stored results of 19.30 that carry `made_by.config` get that field again (the 4
  values of ruling R10 go back to the identity of before; each number stays bit-equal); one
  run of `pixi run test-oracle`. The tests `test_a_document_with_no_free_wake_m_reads_as_the_
  default` and `test_two_configurations_that_differ_in_free_wake_m_only_have_different_
  identities` change to the rule above.
- Not changed, and the same question: `Lattice.wake_core` (commit 8b47c13) came in with the
  default 1 and a document with no field reads as 1. It waits for Denis.

*E. Small items, with the "ok" of Denis.*

- `scripts/crosscheck_ptera.py` (record item 7) sets `free_wake_m=None`, as record items 1 to
  14.
- The limit of 0.01 N on the trend of the 800 steps is a guard against a regression (measured
  +0.000003 N), not a value with a source; the text of the test says so.
- The step time of the MiniPOC with the default (3.85 ms, measured with the GPU 71 to 92 %
  busy) is measured again on an idle GPU. A record, not a pass value.
- Kept as built: record items 1 to 14 with None, the text `"inf"`, the strict expected failure
  of the MiniPOC node velocity with no core (2.72e-5), the open item on a flow more than 90
  degrees from a part.

**Results of amendment 1 (2026-11-26).** Plan 2026-11-26-free-wake-amendment, tasks 1 to 4
(branch `free-wake-amendment`). The rules, the results of the run above and the amendment text
are not changed: where a sentence of them is no longer true, this block says what changed. The
values are those of the task reports of the plan and of the tests. A band that fails is not
tuned; none failed.

| Item | Measured | Band | Result |
|---|---|---|---|
| A1. After a step with `nu[0] <= 0` (0, -0, -1) and the default: wake rows and start corners equal to those of the same step with `free_wake_m=None` | bit-equal on the reference (task 1) and on the device (task 2); the first step after a stop has free nodes again | bits | holds |
| A2. `boat free stop and go`, GPU engine against the reference | force 2.5e-6, moment 1.2e-5 (as built: 8.5e-5 and 1.19e-4; with rule 9 on the reference only: 0.835 and 0.552) | 1e-4 | holds; its strict expected failure and its twin are removed |
| A3. A lone wing with a straight trailing edge, the default, a march with stop steps and a short reverse (3 steps at -1 m/s, 15 mm) | the bits of the march with None, on each engine | bits | holds on each step with `nu[0] <= 0`, in forward motion, after a stop and after a short reverse; not after a long reverse (limit below) |
| A. Forward marches | the five forward free runs (`boat free`, `boat free all`, `minipoc free`, `kitefoil free`, `boat free turn`) bit-equal to the store of before (165 fields, task 1; the device, task 2) | bits | holds |
| A. Boat step time, p50, default | 1.938 ms before, 1.934 ms after (one graph, no launch size from a device value) | no band | record |
| 5. Boat elevator Fz, 0.4 against `inf` | 72.820 and 72.794 N: 0.04 % | 0.1 % | holds (the test of part B) |
| 5. The value at 0 against `inf` | 72.959 N: +0.23 % (guard 0.5 %, no source) | record and limit | record |
| 5. Boat, mesh x2; 800 steps | -0.12 %; trend +0.000003 N, no health line (guard 0.01 N, no source) | 0.5 %; guard | holds |
| 3. Slope over tan(downwash), interval form, 0.5 to 2 and 2 to 4 chords | 1.0323, 1.0111 | 0.95 to 1.05 | holds |
| 3b. The same at each node from 0.5 chord | 1.0775 at 0.54 c; above 1.05 from 14.75 c to 4.97 at the cut | none | record (`slope_ratio` stays for record item 15) |
| D. Identity | `hs.Config(dt_s=0.005, ...)` with `free_wake_m=None`: 6a33447ef23a8ee0, the identity of before the free wake; default configuration (0): 4b843c6a3ffa92bc; a document with no `free_wake_m` reads as None; a `Config` document with no `model` reads as the default `Lattice` with None | | holds (task 3) |
| E. MiniPOC step time, p50, default, GPU 0 %, 3 runs of 200 steps, tree 0f937ee (before the rule 9 kernel) | 3.815, 3.821, 3.807 ms (p90 3.85 to 3.86); boat 1.929, 1.945, 1.937 ms; None: 2.309, 2.313, 2.321 ms (MiniPOC) and 1.374, 1.378, 1.383 ms (boat) | no band | record: the thin margin to 4 ms is real, it is not an effect of a busy GPU (the 3.85 ms above was made with the GPU 71 to 92 % busy) |
| E. The same, tree 5c4b2f1 (the head, with rule 9), GPU 0 %, CPU load average 3.7 from other sessions | MiniPOC None p50 2.38 to 2.40 ms; default p50 3.88 to 3.89 ms, p90 4.00 to 4.13 ms; boat default p50 1.97 to 2.00 ms | no band | record: None is slower by the same share as the default (about 3 to 5 %), so the difference is the machine load, not the rule 9 kernel; with a loaded CPU the p90 of the MiniPOC with the default passes the 4 ms of the budget |
| Record. Front foil Fz of the reference in the stop (heave 0.2 m/s), the built rule 9, tree 5c4b2f1 | steps 8 to 20: -13.23 to +25.22 N; step 21: -804.66 N; step 23: -762.76 N; elevator 0.71 to 2.09 N; the reference with the built rule gives the values of the probe bit for bit; built GPU engine against the reference: 2.53e-6 and 1.20e-5 (stop), 4.46e-5 and 4.16e-5 (reverse, surge -1 m/s) | no band | record |
| E. `scripts/crosscheck_ptera.py` | gets `free_wake_m=None`; not run (needs the Ptera environment) | | done |

Strict expected failures, before and after the plan:

| Suite | Before (main 923f9d4) | After |
|---|---|---|
| `pixi run test` (default) | 1508 passed, 16 xfailed | 1525 passed, 1 skipped, 15 xfailed; `boat free stop and go` is gone |
| `pixi run test-validation` | 146 passed, 4 xfailed | 147 passed, 2 xfailed; test 3b and test 5 are gone, with the twin of test 5 |
| `pixi run test-oracle` | | 1525 passed, 1 skipped, 15 xfailed |

The strict expected failures that stay: the no-core cases of rulings P6 and P13, and the node
velocity of the MiniPOC with `wake_core` 0 (2.72e-5). Test 3b is now a record with no band, and
test 5 compares 0.4 with `inf`: this changes what a hard band compares, by the decision of
Denis, and no band is tuned.

What the tasks found that the amendment did not say:

- A document with no `free_wake_m` is not enough for part D. The default of `Config.model` is
  `Lattice()` (0): without a second rule the default `Config` kept the old identity and a
  configuration with None got another one (616dbd01cb590e82). Task 3 reads the default of a
  field that holds a record with each absent field at its table value (`_before`, one table
  `_ABSENT`). A `Config` document with no `model` then reads as the default `Lattice` with None.
- The stored values with `made_by.config` change as the amendment says: 6 files of the store,
  `made_by.config` only, each number bit-equal (None configurations go back to 6a33447ef23a8ee0,
  where they had 38c33ae4bc828107; one default configuration has 4b843c6a3ffa92bc). Only
  `boat free stop and go` of the reference changes in numbers (rule 9).
- A test of rule 6 (task 1) asserted that the start corners move on a step with `nu[0] = 0`.
  It now checks the first forward step only: rule 9 is the rule of a step with no forward
  motion.
- The README and the docstring of `Lattice.free_wake_m` said that a lone wing has free nodes in
  a stop. That is not true with rule 9; the texts and one test comment say rule 9.
- The health line of 19.29 on `boat free stop and go` (steps 7 to 20) is not changed by rule 9.
  The loads in a stop have no accuracy claim with either wake; reverse is not valid with either
  wake; a long time at a slow forward speed is not measured (see rule 9 above).
- Part A of the amendment says that the interface sentence "holds again for each `nu[0]`". This
  is more than rule 9 gives. A lone wing with the default has the bits of None on each step with
  `nu[0] <= 0`, in forward motion, and after a stop or a short reverse. It has not after a
  reverse that leaves wake nodes ahead of the trailing edge: the march moves the wake forward
  through the foil, and a node ahead of the aftmost trailing edge is free by rule 3. Measured
  on a lone plate, the default against None, on the two engines: 7.151 N of 229 N after 10
  steps at -1 m/s; 98.875 N after 3 steps at -6 m/s. Test A3 passes because its reverse is 15
  mm. This is a stated limit by ruling A2 of the plan; a rule would have no source; it waits
  for Denis.
- Not changed, and waiting for Denis: `Lattice.wake_core` (default 1; a document with no field
  reads as 1), the open item on a flow more than 90 degrees from a part, the effect of the
  default on the MiniPOC elevators, and the time scheme of the first order.

**Amendment 2 (2026-11-26; approved by Denis): a smooth free limit.** Denis chose it ("1")
when the work on the trim (19.32) found that rule 3 is a switch, and said "ok" to this text.

*The fault.* Rule 3 frees a node while its x is not less than the limit (the x of the aftmost
trailing-edge node minus `free_wake_m`). A node is free or not: when a joint angle moves the
aftmost trailing edge by a fraction of a millimetre, one row of nodes changes its last free
step, and the settled loads make a step. Measured on the boat at its trim (pitch 1.167 deg,
6 m/s, rake swept in steps of 0.005 deg on the GPU engine): one jump of 0.036 N in the
vertical force and 0.028 N m in the pitch moment at a rake of -0.69 deg; with `None` and with
`inf` the loads are smooth to 0.0005 N. The fp64 reference has the same jump (0.038 N between two
neighbour points). A
central difference across it is 0.4 % wrong (the rake column at a step of 0.1 deg, on the two
engines), and the jump is 5 times the trim tolerance of 19.32. For a flight it is a noise of
5e-5 of the weight.

*The rule.* Rule 3 gets a weight in place of the switch:

- The limit is as before: `x_lim` = the x of the aftmost trailing-edge node minus
  `free_wake_m`.
- A node moves by `weight * dt * v` (rule 1). The weight is 0 for `x <= x_lim`, 1 for
  `x >= x_lim + L`, and `(x - x_lim) / L` between them. `L` is the length of two wake
  rows, `2 * nu[0] * dt_s` (rule 9: a step with `nu[0] <= 0` has no free node).
- The velocity is computed at the nodes with a weight above 0.
- `free_wake_m=inf`: each weight is 1 (no limit), as before. `None`: no node moves, as before.
- Rule 5 holds: the weight is a function of the place of the node, so corners with equal bits
  get equal weights.
- The other rules do not change.

The ramp is ahead of the limit. No node behind the limit moves, as with the switch: with 0
the wake of the aftmost part does not move, and a lone wing with a straight trailing edge has
the bits of `None`. The sheet of a front foil moves in part over its last two rows before the
limit.

*Change of the ramp (2026-11-26; Denis chose it: "ahead").* The first text of this amendment
had the ramp behind the limit (weight 1 for `x >= x_lim`, 0 for `x <= x_lim - L`), and tasks 1
and 2 of the plan built that form. Measured with it on the GPU engine: the count of active
nodes goes from 724 to 854 (boat) and from 890 to 1088 (MiniPOC); the MiniPOC step goes from
3.83 to 4.05 ms (p50; the budget is 4 ms); a lone wing with the default no longer has the bits
of `None` (a difference of 5.9e-5 of the load). The ramp ahead adds no node to the set of the
switch (free with the switch: `x >= x_lim`; with a weight above 0 here: `x > x_lim`). Its
cost: the boat elevator Fz moves by +0.15 % from the value of the switch, away from the value
with each node free (which is 0.23 % below the switch in test 5). The free wake changes this
load by 3.7 %. Denis chose the ramp ahead from these numbers and the table below. Not measured
at the time of the choice: the GPU engine with the ramp ahead.

*Measured* (prototypes on the fp64 reference, scratch `trim-probe/ramp_proto.py` and
`ramp_ahead_proto.py`, `L` = 0.06 m; the boat at its trim pitch, rake from -0.74 to -0.64 deg
in steps of 0.01 deg, each point 120 steps of one running march):

| | Switch (as built) | Weight, ramp behind (first text) | Weight, ramp ahead (the rule) |
|---|---|---|---|
| Change of the vertical force between two neighbour points | -0.4653 N, and -0.4274 N at the jump | -0.4650 N, each of the ten | not printed |
| Largest distance of the vertical force from a parabola | 0.0175 N | 0.00001 N | 0.00003 N |
| The same for the pitch moment | 0.0133 N m | 0.00001 N m | 0.00002 N m |
| Elevator Fz at a rake of -0.69 deg | 71.812 N | 71.781 N (-0.04 %) | 71.916 N (+0.15 %) |
| Front foil Fz | -753.8559 N | -753.8514 N | -753.8507 N |
| Total Fz, total My | not printed | -682.0705 N, 3.7270 N m | -681.9344 N, 3.8475 N m |

*No source.* The place of the limit has none (rule 3); the ramp and its length of two rows
have none. A weight that is continuous in the place of the node makes the move of a node, and
so the loads, continuous in the place of the limit. A length below one row would leave a
steep change in place of the jump.

*Not measured.* The GPU engine with the weight (the prototype is the reference only); the
step time (two more rows of nodes are active: the writer's estimate is 0.1 ms on the MiniPOC,
which is at 3.85 ms of the 4 ms); the loads over a sweep of the speed (the speed sets the row
length, so the switch acts there too; by the same reason the weight makes them smooth); the
MiniPOC and the kitefoil. (Task 2 measured the speed sweep after this text: it is not smooth,
with each setting, and the cause is not the free limit. See the results of amendment 2.)

*Tests and bands* (a band is hard):

- C1. The boat on each engine, the rake sweep above: the vertical force and the pitch moment
  are within 0.002 N and 0.002 N m of a parabola (the switch gives 0.0175 and 0.0133).
  2026-12-04: the test `test_the_settled_load_is_smooth_in_the_rake` (`tests/solver/test_free_wake.py`, the reference) is deleted (the owner's decision, the test diet). What still holds this: `test_c1_the_settled_load_is_smooth_in_the_rake` on the GPU engine (`tests/validation/test_free_wake_craft.py`). What is no longer checked by a test: C1 on the reference wake code (`solver/reference/free_wake.py`).
- C2. The boat on the GPU engine, the surge from 6.00 to 6.25 m/s in steps of 0.01 m/s (a node
  at the aft foil moves by one row length over this range): within 0.002 N and 0.002 N m of a
  polynomial of degree 3. The value of the switch is measured first and reported.
- C3. The weight on the device against the reference: bit-equal where it is 0 or 1; the
  kernel band of 2e-5 between them. The free runs of 19.31 test 8 stay in the run band.
- C4. `free_wake_m=None` and `inf`: each result of before, bit for bit, on the two engines.
- C5. Tests 1 to 9 of 19.31 and A1 to A3 of amendment 1 hold with their bands. The values
  with 0 and 0.4 change; each new value is reported, and record item 15 is made again for the
  craft cases.
- Records with no band: the step time of the boat and of the MiniPOC before and after; the
  elevator Fz of the boat with 0, 0.4 and `inf`.

**Results of amendment 2 (2026-11-26).** Plan 2026-11-26-free-wake-smooth-limit, tasks 1 to 4
(branch `free-wake-smooth-limit`). The rules and the amendment text are not changed: where a
sentence of them is no longer true, this block says what changed. The values are those of the
task reports of the plan, of the tests and of record item 15. Tasks 1 and 2 built the ramp
behind the limit; Denis chose the ramp ahead ("ahead", 2026-11-26) and task 4 built it. Both
forms are in the table. A band that fails is not tuned.

| Item | Switch (as built) | Ramp behind | Ramp ahead (the rule) | Band | Result |
|---|---|---|---|---|---|
| C1. Rake sweep, reference, Fz and My from the parabola | 0.0175 N, 0.0133 N m | 1.5e-5 N, 1.1e-5 N m | 0.00003 N, 0.00002 N m | 0.002 | holds |
| C1. The same, GPU engine | 0.01739 N, 0.01335 N m | 0.00012 N, 0.00009 N m | 0.00020 N, 0.00006 N m | 0.002 | holds |
| C2. Speed sweep 6.00 to 6.25 m/s, GPU engine, Fz and My from a cubic | 0.02624 N, 0.01660 N m | 0.02803 N, 0.01211 N m | 0.02833 N, 0.01269 N m | 0.002 | strict expected failure (below) |
| C3. Weight on the device against the reference; run errors of the six free runs | | 5e-7 to 2e-6 | force 3.8e-7 to 2.5e-6, moment 1.0e-6 to 1.2e-5 | kernel 2e-5; run 1e-4 | holds; a node within `LIMIT_MARGIN_M` (1e-6 m) of `x_lim` or of `x_lim + L` is not compared |
| C4. `None` and `inf` against the results of before | | equal bytes | equal bytes (reference store, device wrenches) | bits | holds |
| C5. Tests 1 to 9 of 19.31 and A1 to A3 of amendment 1 | | | `pixi run test-validation`: 150 passed, 3 xfailed; the 3 are the two of before and C2 | bands | holds, with the new values below |

*Step time and nodes* (record, no band). Active nodes: boat 724 and MiniPOC 890 with the
switch and with the ramp ahead; 854 and 1088 with the ramp behind. Step p50 (task 2, load
average 2.2 to 2.9): with the switch boat 1.96 to 1.97 ms and MiniPOC 3.82 to 3.86 ms; with the
ramp behind boat 2.01 to 2.02 ms and MiniPOC 4.05 to 4.06 ms. The coordinator measured the
switch (commit bee2b59) and the ramp ahead (756dc88) in turn, 4 pairs, with the machine under
load from another job (load average 5 to 10): boat p50 2.107, 2.112, 2.126, 2.149 ms (switch)
against 2.077, 2.107, 2.112, 2.231 ms (ahead); MiniPOC 4.317, 4.328, 4.290, 4.336 ms (switch)
against 4.221, 4.232, 4.201, 4.786 ms (ahead; the last pair had a load peak). The ramp ahead
adds no cost. On an idle machine the switch gave 1.96 ms (boat) and 3.83 ms (MiniPOC); the ramp
ahead was not measured on an idle machine.

*Values of 19.31 that changed* (record item 15, the GPU engine, made again with the ramp ahead
of the limit; the wing cases use `inf` and are bit-equal to before):

| Value | Before | After |
|---|---|---|
| Test 5, boat elevator Fz with 0 | 72.959 N | 72.991 N (+0.27 % from `inf`; was +0.23 %) |
| Test 5, with 0.4 and `inf` | 72.820 N, 72.794 N | 72.821 N, 72.794 N (0.04 %, holds) |
| Test 5, mesh x2 | -0.12 % | -0.13 % (band 0.5 %, holds) |
| Test 5, 800 steps, trend of the last 100 steps | +0.000003 N | -0.000003 N (guard 0.01 N, no health line) |
| Test 6, largest distance from the sway line | 1.19 N | 1.19 N (1.1926; band 2 N, holds) |
| Boat, front sheet below the elevator | 28.5 mm | 28.1 mm |
| Boat, elevator Fz against None | 72.96 N (-3.71 %) | 72.99 N (-3.67 %) |
| Kitefoil 5 m/s, stabiliser Fz | 53.55 N (+6.86 %) | 53.54 N (+6.84 %) |
| Kitefoil 6 m/s, stabiliser Fz | 77.11 N (+6.80 %) | 77.12 N (+6.81 %) |
| MiniPOC elevator Fz | -18.14 N | -18.31 N (None -18.30 N) |
| Boat in heave, 2 Hz amplitude; 6 Hz roughness | 128.72 N; 5.62 N | 128.71 N; 5.53 N |
| Part force of the 0.0 runs, change from the switch | | boat free 2.349 N, boat free turn 2.382 N, kitefoil free 1.046 N, minipoc free 0.290 N, stop and go 0.00004 N |
| Lone wing, default against `None`, after a reverse (largest Fz difference; plate AR 6, 10 steps at -1 m/s; 3 steps at -6 m/s) | 7.151 N; 98.875 N (switch) | 1.611 N; 87.644 N (reference and device, head; the same to 3 decimals; the nodes ahead of the trailing edge after the reverse are in the ramp) |
| Boat past 90 degrees, GPU engine, default: largest part force after 20 steps at 95.1 degrees (3203.1 N with no joint angle; 60 of 60 steps at 100.1 degrees) | 3198.6 N | 3198.8 N (60 of 60 steps, no fault; the hold runs at 0.3, 1.0 and -1.0 m/s are equal to before: 14.0 N, 2.7 N, -1365 to +2437 N) |

*What the tasks found that the amendment did not say.*

- C2 is a strict expected failure with each setting. The sentence of the amendment "by the same
  reason the weight makes them smooth" was wrong for the speed sweep. The sawtooth is the same
  with `None` (0.0285 N) and with `inf` (0.0252 N with the ramp behind), so it is not the free
  limit. The cause, measured in the fix round of task 2: the wake is cut at `wake_length_m`
  (19.25). The 3 jumps of Fz (0.053, 0.055 and 0.057 N, between 6.06 and 6.07, 6.14 and 6.15,
  6.22 and 6.23 m/s) are at the 3 points where the count of live wake rows drops 79 to 78 to 77
  to 76. With a wake 1.5 times as long (3.557 m) there are 5 jumps of 0.012 to 0.014 N, at the
  5 changes of the count. It is a second switch, not a matter of the free wake. It is not
  proved that this is the physical cause (no sweep with a fixed row count). The test has a
  guard twin at 3 times the measured value. It waits for Denis.
- A lone wing with a straight trailing edge: with the ramp behind, the default differed from
  `None` by 5.9e-5 of the load, and the tests A1 to A3 of amendment 1 had to change. With the
  ramp ahead it has the bits of `None` again, and the tests are as they were before this plan.
- The ramp ahead moves the boat elevator Fz by +0.15 % from the switch on the reference
  prototype; with the default on the GPU engine the value is 72.991 N (the value of test 5 with
  0 went from +0.23 % to +0.27 % above `inf`).
- Not measured: the loads over a speed sweep with a fixed count of live rows; the step time of
  the ramp ahead on an idle machine.

### 19.32 Trim and `linearize` on the settled march (2026-11-26; approved by Denis)

*Built after amendment 2 of 19.31 (the smooth free limit).*

**Decisions of Denis (2026-11-26).** Stage 2c (19.6) is two designs: this one, then the rigid
body with `advance`, the actuators, the moving legs and the flight. The trim comes from a
settled march, not from the captive solve with a straight wake. The step budget is accepted for
now (the MiniPOC step is 3.8 to 3.9 ms of 4 ms). The articulations go into the second design;
a joint stays driven by its servo; the second design must keep the way open for joint loads and
for a joint that moves under its loads (failure analysis, stage 8). `linearize` uses finite
differences with a spread and an oracle test, and not the automatic differentiation of Warp.

**Intent.** The march with the free wake (19.31) puts the sheet of the front foil at its
height at the aft foil; the captive solve keeps a straight wake. The steady state of a flight
is that of the march. This design gives the steady straight flight of a craft (`trim`) and the
derivatives of its loads there (`linearize`) from the march. No body integration: the trim is
the start state of the flight of the second design.

**What exists.** `Simulator.captive` (a straight wake) and `Simulator.prescribed` (a march);
the engines `"warp"` and `"reference"` with `captive` and `prescribed` only (`sim/engines.py`);
`DeviceEngine.step`, `new_state`, `copy_state` and `reference.step`, `FlowState` below them;
`hs.RigidBody`, `hs.PointMass`, `hs.Servo` (a time constant and limits, not simulated),
`hs.Propeller` (a shaft speed and a diameter, no thrust curve); the flight quantities of
`hs.flight`; the loft volume of a part (`mesh/loft.py`; the centroid of the volume is new
code).

**What the probe measured** (scratch, `trim-probe/`, not in the repository; GPU engine, the
default free wake, level flight at 6 m/s, unknowns the pitch and the rake of the aft foil, rows
the vertical force and the pitch moment, weight only):

| | Reference boat | MiniPOC |
|---|---|---|
| A march from rest: loads within 0.01 N of the final value | step 124 | step 142 |
| After a change in a running march: the same | 53 to 77 steps | (one correction of 200 steps used) |
| A running march after a change against a march from rest | 0.00001 N | 0.000002 N m |
| The rows of the settled trim in a new march from rest | 0.0004 N; 0.0003 N m | -0.003 N; -0.005 N m |
| Range of the settled rows over 100 steps | 0.0002 N | 0.00001 N |
| Straight-wake trim: pitch; rake | 1.1579; -0.5791 deg | -2.5467; 1.7759 deg |
| Settled-march trim: pitch; rake | 1.1673; -0.5972 deg | -2.5381; 1.7628 deg |
| Rows of the straight-wake trim in a settled march | 0.70 N; -0.48 N m | 1.25 N; -0.36 N m |
| Pitch moment for each radian of pitch on the level path (`w = U sin(pitch)`): straight wake; settled march | -1741; -1567 N m (11 %) | -247.7; -273.9 N m (10.6 %) |
| Vertical force for each radian of pitch on the level path: straight wake; settled march | -9661; -9443 N (2.3 %) | -11882; -11887 N (0.04 %) |
| Newton with central differences on marches from rest (approach A) | 2400 steps, 5.0 s | not run |
| Straight-wake trim, then corrections on one running march (approach B) | 700 steps, 1.5 s, 2 corrections | 1.3 s, then 800 steps to settle and 1 correction of 200 steps (0.9 s) |
| A and B: difference of the result | 0.000003 deg | |
| Settled-march derivatives at steps of 0.02 to 0.5 deg (boat), 0.05 to 0.2 deg (MiniPOC) | 4 digits; the two values of the rake column 0.39 % and 0.35 % off at the step of 0.1 deg (see "The jump" below) | 4 to 5 digits |
| Force along x left at the trim (thrust needed) | 13.7 N | 8.6 N |

The trim changes little with the wake (0.009 and 0.018 deg on the boat). The pitch stiffness
changes by 11 %: this is the effect of the sheet height on the aft foil, and it is the reason
for `linearize` on the settled march.

**Approaches.**

- A. Newton with central differences, each evaluation a march from rest (the text of section
  12). Simple. The cost grows with the count of unknowns: 1 + 2 n marches for each iteration.
- B. Two stages (taken, the recommendation): the trim on the straight wake first, then
  corrections on one running march with the Jacobian of the straight wake. The residual is
  always that of the settled march; the straight wake gives only the direction of the
  correction. The cost does not grow with the unknowns (the Jacobian is made of captive
  solves), and the march at the end is the settled state at the trim, which the flight of the
  second design starts from. Risk: it converges only while the straight-wake Jacobian is near
  the true one; then A, on running marches, is the fall back.
- C. The straight-wake trim alone. Not taken (the decision of Denis): its rows in a settled
  march are 0.7 to 1.3 N.

**The steady state.** A steady straight flight: constant body velocities, no rotation rate, a
level path. With no acceleration and no rotation rate the rigid-body equation (`fossen2011`
Eq. 3.1) is the sum of the wrenches in body axes about the body origin, which must be 0:

`tau_flow + tau_weight + tau_buoyancy = 0`

- `tau_flow`: the sum of the part wrenches of the settled march, the mean of its last 20 steps.
- `tau_weight` (`fossen2011` §4.1, Eq. 4.3 and 4.5): the force `R^T (0, 0, W)` at the centre
  of gravity, `W = m g`, `g` = 9.80665 m/s2. `R` is the rotation of roll and pitch
  (`fossen2011` §2.2.1). The mass is that of `hs.RigidBody` plus each `hs.PointMass`; a point
  mass is at its place at the joint angles of the trim (the frame tree). The writer's call: the
  rigid body and the point masses add.
- `tau_buoyancy` (`fossen2011` §4.1, Eq. 4.4 and 4.5): the force `R^T (0, 0, -rho g V)` at the
  centroid of the volume, for each part that has a loft. In unbounded water each part is wet in
  full. This is a limit until stage 5 cuts the struts at the waterline; the value of each part
  is in the result. The writer's call; the other choice is weight only.
- **The force along x is not a row in this stage.** There is no thrust curve on
  `hs.Propeller` and no viscous drag before stage 3, so no command acts on that row. The trim
  gives its value: the thrust needed (induced drag only). The row comes back with the drag
  terms and the thrust curve.
- A level path at the speed `U` with roll 0 and sway 0: `u = U cos(pitch)`,
  `w = U sin(pitch)`. In unbounded water the attitude acts on the weight and the buoyancy only;
  the flow sees `nu` and the joint angles.

**The motion, the unknowns, the pins, the ties** (the form of pycontrol, `analysis/trim.py`;
section 6, rule 6). `hs.STRAIGHT` is the one motion of this design: the rows are the vertical
force and the pitch moment; roll, sway and the turn rate are fixed at 0. The unknowns are the
pitch, the surge, and each servo command that is not tied. A shaft command is not an unknown
in this stage (no thrust curve: no row depends on it); the result gives it the role "no
effect", as the height. A tie makes one command equal to
another. A pin fixes an unknown; `hs.flight.speed` can be pinned in place of the surge. The
count of free unknowns must be the count of rows: an error names the free unknowns and the
rows. The rank of the straight-wake Jacobian is checked at the guess and at the solution
(`RankDeficient` names the unknowns that no row sees and the rows that depend on the others).
`hs.flight.height` has no effect before stage 5: a pin on it is taken and the result says "no
effect in unbounded water"; it is never a free unknown.

- A command is the angle of its servo at a steady state (`hs.Servo` is of first order). The
  solve does not clip a command at `limits_rad`: a command outside its limits is in the health
  of the result with its value and the limits.
- The three rows that the motion does not require (the side force, the roll moment, the yaw
  moment) are in the result with their values. A row above the tolerance gives a health line:
  the craft or its commands are not symmetric, and this motion cannot trim it. A turn and a
  straight flight with roll and sway are later motions.

**The solve (approach B).**

1. Stage 1: Newton on the rows with the captive solve of the straight wake. The Jacobian is
   by central differences of captive solves.
2. Stage 2: a march starts at the point of stage 1 and runs until it is settled. The rows are
   read. The correction is `-J^-1 r` with `J` the straight-wake Jacobian at the point of stage
   1, not made again. The same march goes on at the new point until it is settled. This goes on
   until each row is in the tolerance.
3. The fall back: when a correction does not make the largest row smaller by a factor of 2,
   the Jacobian is made by central differences on marches that go on from copies of the state
   of the running march (approach A on running marches), and the corrections go on with it.
   After 8 corrections with no convergence the trim fails with its data (`TrimFailed`: the
   values, the rows, the history).
4. Settled: the march has made the steps in which the craft moves by its length plus the
   largest chord (the starting vortex of the change is behind the last surface: section 12),
   and the mean of each row over the last 20 steps is within 0.1 of the tolerance of its mean
   over the 20 steps before. A march that is not settled after the steps of 2 wake lengths
   fails the trim with the range of the rows.
5. The tolerance: each force row within 1e-5 of the weight, each moment row within 1e-5 of the
   weight times the largest span (0.007 N on the boat; the settled rows have a range of 0.0002
   N there).

**The result** (`Trim`): the value of each unknown by handle with its role (pinned, solved,
derived), the six rows left, the thrust needed, the weight and the buoyancy with the place of
each, the conditioning and the weakest unknown, the count of steps and corrections, the
difference from the straight-wake trim, the health, `made_by`. It keeps the settled flow
state for `sim.state(trim)` of the second design.

**`linearize(trim)`.** The derivative of the six rows (the wrench about the body origin) at
the trim over the body velocities (surge, sway, heave, roll rate, pitch rate, yaw rate), the
roll and the pitch, and each command, named by handle.

- A flow column: central differences of two marches that go on from copies of the settled
  state of the trim, each until it is settled. A steady rotation rate gives a curved wake; the
  derivative is that of the steady turn (a quasi-steady derivative: it has no lag of the wake).
- The roll and pitch columns: the weight and the buoyancy only, in closed form.
- Two steps, `h` and `2 h`: the result has the Jacobian at `h` and the spread (the difference
  of the two) for each entry. An entry whose spread is above 0.1 % of the largest entry of its
  row is in the health. `h` is 0.1 deg for an angle, `U tan(0.1 deg)` for a velocity and
  `U tan(0.1 deg)` over the largest span for a rate.
- The A and B matrices and the added mass need the mass matrices: they come with the second
  design. This design gives the wrench Jacobian.

**The engine.** The two engines get three methods below the simulator (not public):
a new flow state, one step of a state at `nu` and the joint angles, a copy of a state. They
exist in `DeviceEngine` and in `reference.step`; `sim/engines.py` gives them one form. The
public `state` and `advance` are the second design.

**The interface** (section 6):

```python
problem = sim.trim_problem(motion=hs.STRAIGHT, ties={p.flap_stbd.command: p.flap_port.command})
trim = problem.solve(pins={hs.flight.speed: 6.0, p.flap_port.command: 0.0, p.yaw.command: 0.0},
                     guess={hs.flight.pitch: 0.02})
trim[hs.flight.pitch]; trim[p.rake.command]; trim.role(p.rake.command); trim.thrust_needed_n
print(trim)                      # one line for each unknown, the rows, the conditioning
jac = sim.linearize(trim)        # jac.of(row, column), jac.spread, jac.health
```

**Tests and bands** (for approval; a band is hard, a failure is reported and not tuned).

1. The weight and the buoyancy wrench against `fossen2011` Eq. 4.6 written by hand, at a pitch
   and a roll, with a centre of gravity and a centroid off the origin: 1e-12 relative.
2. Stage 1: the rows of the captive solve at its solution are in the tolerance.
3. The settled trim, the boat and the MiniPOC: the rows of a new march from rest at the trim
   are in the tolerance (an evaluation that the solve did not make).
4. The two engines, the boat: the rows of the trim of the GPU engine in a settled march of the
   reference are in the tolerance (measured: 0.0004 N and 0.0001 N m for a tolerance of 0.007
   N). Validation tier.
5. The fall back: with a straight-wake Jacobian made wrong on purpose (one column times 3) the
   trim converges to the same values within 1e-4 deg.
6. The count rule and the rank check: a height as a free unknown, two commands that act the
   same with no tie, one unknown too many: each error names the unknown.
7. A command outside its limits and a craft that is not symmetric: the health lines.
8. `linearize`, the two steps: each entry of the boat and of the MiniPOC has a spread below
   0.1 % of the largest entry of its row; an entry above it is reported, not hidden.
9. `linearize`, the oracle: the heave and rake columns of the boat on the GPU engine against
   the reference with a step of 0.001 deg (the pitch column of `linearize` is the weight and
   the buoyancy in closed form; the "pitch on the level path" of the table above is the heave
   column times `U cos(pitch)` less the surge column times `U sin(pitch)`, plus that part). Band: 0.1 % of the largest entry of the row (measured 0.012 %).
10. Records with no band: the trim of the boat and of the MiniPOC, the thrust needed, the
    difference from the straight-wake trim, the pitch stiffness of the two wakes, the steps and
    the time of a trim and of a `linearize`.

**The reference check of the derivatives, and the jump.** The boat at its trim; the
derivatives of the two rows over the pitch on the level path and over the rake:

| | fp64 reference, step 0.001 deg | fp64 reference, step 0.05 deg | GPU engine, step 0.05 deg |
|---|---|---|---|
| Vertical force over pitch | -9442.581 N | -9442.644 N | -9442.78 N |
| Vertical force over rake | -2666.741 N | -2666.741 N | -2667.06 N |
| Pitch moment over pitch | -1566.971 N m | -1567.030 N m | -1566.96 N m |
| Pitch moment over rake | -2335.756 N m | -2335.756 N m | -2335.76 N m |

Away from a jump a difference on the GPU engine is within 0.012 % of the tangent of the
reference. At a step of 0.1 deg the rake column is 0.39 % and 0.35 % off on the two engines:
the step crosses a jump of the settled loads (0.036 N at a rake of -0.69 deg). The cause is
the free limit of 19.31, rule 3, a switch; amendment 2 of 19.31 puts a weight in its place.
This design is built after that amendment: its tolerance (0.007 N on the boat) and its
differences need loads that are smooth in the unknowns. Denis asked for the check: "in
fcs-sandbox we found sometime big difference in derivation depending on how the
differentiation was made".

**No source, said plainly.** The steady rows are `fossen2011`. The numbers of the solve are
ours and measured: the window of 20 steps, the factor 0.1, the tolerance of 1e-5, the 8
corrections, the factor of 2 for the fall back, the steps of the differences and the 0.1 % of
the spread. The form of the problem (motion, pins, ties, the rank check, the roles) is that of
pycontrol, a code and not a corpus source.

**Limits and open items.**

- Unbounded water: the height has no effect; the trim is not that of the craft near the
  surface (stage 5).
- No viscous drag and no thrust: the row along x is not solved; the pitch moment of the thrust
  is not in the trim (stage 3).
- The buoyancy is that of each part in full, also of a strut that goes through the surface on
  the real craft.
- `linearize` gives quasi-steady derivatives of a settled wake. The lag of the wake (Wagner)
  is in a march, not in these numbers.
- The load of an aft foil in the tip roll-up of a front foil has no accuracy claim (19.31): the
  trim of the MiniPOC takes its elevator load as the model gives it.
- One motion only (`hs.STRAIGHT`, the vertical plane). A turn, and a straight flight with roll
  and sway for a craft that is not symmetric, are later.
- The step budget and the cost of the Python loop of a trim are recorded, not judged.

**Not in this design** (the second design of stage 2c): the rigid body, the added mass,
`state`, `command`, `advance`, the servo dynamics, the wake start of a turning joint, the mass
of a moving part in motion, joint loads, the A and B matrices, the flight.

**Results of 19.32 (2026-11-27).** Built on branch `trim` (the commits after 2e7973d, up to
013a815, the final fix wave after the final review, and this text). The numbers come from the task reports of the run, from the records script
`~/claude-scratch/2026-11-27/trim/records.py` (GPU engine, default `hs.Lattice()`, 6 m/s; log
and json beside it) and, for the numbers marked "after the fix", from the scripts of the fix wave in
`~/claude-scratch/2026-11-27/trim/fix/` (same engine and lattice). This block changes none of the text above. Each number with no source in
the corpus says so.

*The tests 1 to 9.* "Holds" means the band of the test above is met. A band that failed was
not tuned.

| Test | Measured | Result |
|---|---|---|
| 1. Weight and buoyancy against Eq. 4.6 by hand | 1e-12 relative. Reference boat at zero angles: W 686.4655 N (70 kg); B 17.8311 N, My -5.0041 N m, V 1.77392e-3 m3 (front foil, front strut, elevator, rudder) | holds |
| 2. Stage 1: rows of the captive solve at the solution (reference boat) | force_z -0.00462 N, moment_y -0.00399 N m; tolerance 0.00686 N, 0.00533 N m | holds |
| 3. Rows of a new march from rest at the trim | boat force_z 1.7e-4 N, moment_y 4.9e-5 N m; MiniPOC force_z -1.9e-3 N, moment_y -4.5e-3 N m; tolerance 0.00686 N and 0.00533 N m (boat), 0.00697 N and 0.00719 N m (MiniPOC) | holds |
| 4. GPU trim in a settled march of the reference (boat, validation tier) | force_z 2.95e-4 N, moment_y 1.16e-4 N m; tolerance 0.006865 N, 0.005325 N m; the reference settles after 177 steps | holds |
| 5. Fall back, rake column of the Jacobian times 3 | same trim within 1e-4 deg; fall back used; 841 steps, 2 corrections (the trim with no fall back: 325 steps) | holds |
| 6. Count rule and rank check | reference engine: each error names the unknown. fp32 engine (default): the two flap commands free with no tie give no `RankDeficient`; the ratio of the singular values of the scaled matrix is 1.57e-6 (above the tolerance 1e-9) and the trim ends with `TrimFailed` ("angles[flap_port.angle]=-6237.36 looks like degrees"; MiniPOC, two rakes: -21237 rad) | holds on the reference engine; **strict expected failure** on the fp32 engine (ruling T8): it waits for Denis |
| 7. Command outside its limits, craft not symmetric | the lines of the health | holds |
| 8. `linearize`, spread below 0.1 % of the largest entry of the row | after the fix (ruling T7), the largest spread ratio of each row, in the order `force_x`, `force_y`, `force_z`, `moment_x`, `moment_y`, `moment_z`: boat 5.2e-6, 1.75e-4, 3.09e-5, 1.93e-4, 4.36e-5, 1.74e-4; MiniPOC 1.21e-5, 4.95e-5, 2.05e-5, 4.62e-5, 4.04e-5, 4.98e-5 (band 1e-3); `health` is empty for both. Before the fix (final review): the lateral rows over the roll rate and the yaw rate were above 0.1 %: boat `force_y` 2.151e-3, `moment_x` 1.948e-3, `moment_z` 2.290e-3 (6 entries); MiniPOC `moment_x` 1.942e-3 (1 entry) | holds (a plain test; the strict expected failures and their guard twins are removed) |
| 9. `linearize` against the reference, step 0.001 deg (boat), as a percent of the largest entry of the row | `force_z` over heave 0.0005 %, `force_z` over rake 0.0011 %, `moment_y` over heave 0.0002 %, `moment_y` over rake 0.0038 %; band 0.1 % (19.32 measured 0.012 %) | holds |

Sources: Task 2 report (test 1); Task 3 report (test 2); Task 4 report (test 3); Task 5 report
(tests 4, 9); `pixi run pytest tests/sim/test_trim.py -s` (test 5, run on 2026-11-27, and again
after the fix with the same 841 steps; test 3 and test 4 have the same rows after the fix);
`fix/report_numbers.py` (test 8, after the fix; the boat and the MiniPOC with the buoyancy);
the probe of the review for test 6 on the fp32 engine (ratio 1.5675e-6, repeated by the guard
twin of `tests/sim/test_trim.py`).

*The cause of the test 8 failure (found by the final review; a fault of the plan, ruling T7).*
`settle` tested the two solved rows only (`force_z`, `moment_y`). A sway, a roll rate or a yaw
rate moves no solved row of a symmetric craft in first order, so the rule held at or near the
first check (step 40 to 63, about half a wake length) for these columns, and the march at `2 h`
stopped later (47 to 55 steps for the boat). So `h` and `2 h` were read at two different points
of the transient, and the lateral columns were not settled. The reading "a steady rate curves the
wake" of the earlier text had no measurement behind it and is withdrawn. 19.32 says "the mean of
each row": the plan narrowed it. After the fix `settle` applies the rule to the six rows, each
against 0.1 of its own tolerance, for the trim and for `linearize`. Measured by the review before
the fix, against a fixed march of 400 steps: yaw rate `force_y` 0.95 %, `moment_x` 0.69 %,
`moment_z` 1.27 %; roll rate `force_y` 0.69 %, `moment_z` 2.4 %; sway `force_y` 0.31 %,
`moment_z` 0.62 %. After the fix (probe 1 again, `fix/probe1_after.log`), as a percent of the
largest entry of the row: sway `force_y` 0.0020 %, `moment_x` 0.0019 %, `moment_z` 0.0018 %;
roll rate 0.0003 %, 0.0002 %, 0.0004 %; yaw rate 0.0005 %, 0.0003 %, 0.0005 %; heave and the
other rows below 0.0008 %. The marches of these columns now stop at 109 to 113 steps (`h` and `2 h`
within 4 steps of each other), the heave column at 134 and 138, the pitch rate column at 112 to
113 (`h`) and 130 to 131 (`2 h`) (`fix/probe1_after.log`; added on 2026-11-27). The test of
`tests/sim/test_linearize.py` compares the yaw rate column with marches of 400 steps within
0.1 %. The cost: `linearize` takes more steps (boat 3596 to 4551 steps, 7.5 to 9.4 s; MiniPOC
4990 to 5984 steps, 21.6 to 27.6 s). A trim does not change: the steps, the rows and the
values are the same (boat 325 steps, MiniPOC 326; the reference settles after 177 steps; on the
reference, with the six rows tested, the rows of the GPU trim are force_z 2.95e-4 N and moment_y
1.16e-4 N m, the other four rows below 1e-12 on the reference and below 2.4e-5 on the GPU).

*The records (test 10; no band).* "Probe" is the table of this section (weight only). "No
buoyancy" is the build with the volumes set to nothing (records script, same code). "Build" has
the buoyancy of each part with a loft.

| | Boat, probe | Boat, no buoyancy | Boat, build | MiniPOC, probe | MiniPOC, no buoyancy | MiniPOC, build |
|---|---|---|---|---|---|---|
| Pitch; rake of the settled trim (deg) | 1.1673; -0.5972 | 1.1673; -0.5956 | 1.0756; -0.6540 | -2.5381; 1.7628 | -2.5380; 1.7627 | -2.7056; 1.6328 |
| Pitch; rake of the straight-wake trim (deg) | 1.1579; -0.5791 | 1.1579; -0.5791 | 1.0664; -0.6307 | -2.5467; 1.7759 | -2.5467; 1.7759 | -2.7139; 1.6438 |
| Settled less straight-wake: pitch; rake (deg) | 0.009; -0.018 | 0.0094; -0.0165 | 0.0092; -0.0233 | 0.009; -0.013 | 0.0087; -0.0132 | 0.0082; -0.0110 |
| Thrust needed (N) | 13.7 | 13.70 | 13.12 | 8.6 | 8.59 | 7.83 |
| Weight; buoyancy (N) | not given | 686.4655; 0 | 686.4655; 17.8311 | not given | 697.2528; 0 | 697.2528; 40.1501 |
| Pitch moment for each radian of pitch on the level path, straight wake (N m) | -1741 | -1744.0 | -1708.3 | -247.7 | -245.3 | -279.6 |
| The same, settled march (N m) | -1567 | -1566.1 | -1569.4 | -273.9 | -274.0 | -306.0 |
| Settled less straight wake, as a percent of the straight-wake value | 11 % (as printed) | 10.2 % | 8.1 % | 10.6 % (as printed) | -11.7 % | -9.4 % |
| Vertical force for each radian of pitch, straight wake; settled (N) | -9661; -9443 | -9664.7; -9441.5 | -9618.7; -9440.7 | -11882; -11887 | -11880.6; -11886.4 | -11910.9; -11914.2 |
| Steps of a trim; corrections; fall back | (approach B: 700 steps, 2 corrections) | 324; 2; no | 325; 2; no | (1.3 s, 800 steps, 1 correction of 200 steps) | 328; 1; no | 326; 1; no |
| Wall time of a trim (s) | 1.5 | 0.68 | 0.72 | 1.3 + 0.9 | 1.43 | 1.50 |
| Steps of a `linearize`; wall time (s), after the fix (before: 3825; 7.84, 3596; 7.51, 5011; 21.40, 4990; 21.39) | not measured | 4607; 9.7 | 4551; 9.4 | not measured | 5994; 26.0 | 5984; 27.6 |
| Entries of `linearize` above the spread flag, after the fix (before: 5, 6, 1, 1) | not measured | 0 | 0 | not measured | 0 | 0 |

How to read the table. The pitch moment for each radian of pitch on the level path is, for
both wakes, the heave column times `U cos(pitch)`, less the surge column times
`U sin(pitch)`, plus the pitch column. For the straight wake the columns come from
`straight_jacobian` of `sim/trim.py` (central differences of captive solves; its pitch column
is already on the level path at a pinned speed and holds the statics). For the settled march
they come from `linearize` (the pitch column is the weight and the buoyancy in closed form).
Both wakes are at the settled trim of the same row of the table, not at their own trims. The
percent column is the settled value less the straight-wake value, over the straight-wake value.
The probe prints 11 % for the boat and 10.6 % for the MiniPOC with no sign; it does not say the
base, and 11 % is the difference over the settled value (174 over 1567); for the MiniPOC the
printed 10.6 % is over the straight-wake value. The signs in the table follow "settled less
straight wake" over the size (the absolute value) of the straight-wake value: the pitch moment
is negative, so a positive percent is a softer settled march and a negative one a stiffer
march. With this reading the probe percents are +10.0 % (boat: -1741 to -1567 N m, 174 over
1741; corrected on 2026-11-27, this line said +11 %) and -10.6 %
(MiniPOC: -247.7 to -273.9 N m); the probe itself gave no sign. The sign of the MiniPOC is
the other way: its pitch moment is stiffer in the settled march (more negative); the boat is
softer. The wake changes the pitch stiffness by 8 to 12 %
on both craft, with and with no buoyancy. The vertical-force column changes by 2 % on the boat
and 0.03 % to 0.05 % on the MiniPOC.

Values that differ from the probe by more than the last printed digit:

- The trims with the buoyancy: boat 1.0756 / -0.6540 deg and 13.12 N (probe 1.1673 / -0.5972
  deg and 13.7 N); MiniPOC -2.7056 / 1.6328 deg and 7.83 N (probe -2.5381 / 1.7628 deg and
  8.6 N). The probe had the weight only. With the buoyancy at zero the build gives the probe
  values in their bounds (boat 1.1673 deg, -0.5956 deg, 13.70 N against 1.1673, -0.5972,
  13.7; MiniPOC -2.5380, 1.7627, 8.59 against -2.5381, 1.7628, 8.6). The rake of the boat
  differs by 0.0016 deg at zero buoyancy: not examined. The buoyancy moves the
  straight-wake trim of the boat by -0.09 deg in pitch (1.0664 against 1.1579 deg) and -0.05 deg
  in rake (Task 3 report); it moves the settled trim by -0.092 deg in pitch and -0.058 deg in
  rake (records script).
- The pitch moment of the straight wake with no buoyancy, boat -1744.0 against -1741 and
  MiniPOC -245.3 against -247.7 N m: not examined. The records script reads the straight-wake
  Jacobian at the settled trim on the GPU; the probe reads it at the straight-wake trim (Task 3
  has -1741.37 for the boat at that point on the reference engine). The evaluation point may
  be the cause of the difference; this is not shown to be the cause. The settled values agree
  with the probe to 1 N m (-1566.1 against -1567; -274.0 against -273.9).
- The steps and the time of a trim: boat 324 steps and 0.68 s against 700 steps and 1.5 s;
  MiniPOC 328 steps and 1.43 s against 800 steps and 1.3 + 0.9 s: not examined. The first
  call of the Warp kernels is not in these times (one warm-up solve of the boat before them).
- The settled rule first holds at step 177 (boat) and 206 (MiniPOC) for a march from rest; at
  106 and 120 after the first correction; at 42 after the second correction of the boat (Task
  4 report). The probe had the loads within 0.01 N at step 124 and 142; the settled rule asks
  for the mean of each solved row to move by less than 0.1 of its tolerance (0.0007 N on the
  boat).

*What the build changed or added to 19.32.*

1. **The probe used the weight only.** 19.32 adds the buoyancy of each part with a loft (boat
   17.83 N, 2.6 % of the weight; MiniPOC 40.15 N, 5.8 %). The pinned values of the tests are
   those with the buoyancy; a second case with the buoyancy at zero holds the probe values in
   their bounds (ruling T1).
2. **The limit of a march that does not settle is 4 wake lengths, not 2** (ruling T3; no
   source). With 2 wake lengths no march from rest can settle: the settled rule first holds at
   step 177 for a limit of 159 on the boat, at 206 for 193 on the MiniPOC. The limit stops a
   march that never settles, so a larger limit changes no result. The limit is 317 steps
   (boat) and 386 steps (MiniPOC). The first check of the rule has a floor of 40 steps (two
   windows of 20): the rule needs two windows.
3. **A march of `linearize` must be settled in the six rows** (ruling T7; the final review).
   The first build tested the two solved rows only; that was the cause of the lateral spread
   of test 8 (above). With the six rows test 8 holds on both craft. A settled march of a column
   that moves no solved row is also what 19.32 says ("the mean of each row").
4. **A command column of `linearize` holds the flow part and the statics part** (ruling T5):
   the derivative of the weight and the buoyancy over the command (the masses and volumes of
   the parts on the frame of the servo move with it), by a central difference at the same
   step. Boat rake: force_z 0 N/rad, moment_y +1.568 N m/rad, which is 0.067 % of the flow
   part (-2338.53); the matrix has -2336.96 N m/rad. The reference check of test 9 adds the same
   statics part to the reference side.
5. **The calls of the plan that 19.32 left open** (told to Denis when the run started; each
   is a name or a solver number): the error class `IllPosedTrim` (with `RankDeficient` and
   `TrimFailed`); the row handles `hs.rows` (`force_x` to `moment_z`); 8 Newton iterations at
   most in stage 1, counted as 8 tested points (so 7 corrections at most in stage 1); the rank
   tolerance 1e-9 of pycontrol; a free surge needs a guess; a guess on a pinned handle is
   refused. `Simulator.vessel`, `.mesh` and `.config` are public read-only properties (the
   import boundary needs them). `TrimProblem` is made by `Simulator.trim_problem` only: there
   is no public `captive_run`; the settled flow state of a `Trim` and the context of a
   `TrimProblem` are private (rulings T2 and T4). The planned way to a state is `sim.state(trim)`
   of the second design. The numbers of the solve have no source.
6. **What the tasks found that 19.32 did not say.**
   - An angle that looks like degrees (above 1.6 rad) is refused at once, as a pin or a guess
     (`LooksLikeDegrees`). A Newton step that makes one gives `TrimFailed` with its data
     (values, rows, history, reason), in stage 1 and in stage 2. The hopeless case of 0.5 m/s
     ends this way.
   - The health line of the rows is for the three rows that the motion does not solve
     (`force_y`, `moment_x`, `moment_z`) and not for `force_x`: `force_x` is the thrust needed
     (-13.1 N on the boat) and would give a line on every trim.
   - The corpus markdown of `fossen2011` has two transcription faults: Eq. 4.6 row 4 lost a
     minus sign (`fossen2011.md` line 2339; the PDF has `-(y_g W - y_b B) cos(theta)
     cos(phi) + ...`) and Eq. 2.18 element (1,3) reads `c psi c theta s phi` where the PDF has
     `c psi c phi s theta` (line 1031). The code and the test use the PDF form. The corpus is
     read-only here.
   - The buoyancy moves the trim of the boat by -0.09 deg in pitch (above).
   - A shaft pin gives no health line; only a pinned height does (as 19.32 says).
   - The settled march moves the rake of the boat by 0.023 deg from the straight-wake value:
     the value of stage 1 is not the settled trim.
7. **One limit more** (the README has it): the rank check does not act on the fp32 engine (test
   6 above; ruling T8). The buoyancy wets each part that has a loft in full, so the 17.83 N of
   the boat includes struts that go through the surface on a real craft: that is the call of 19.32
   (item 1), not a new limit; the README lists it with the limits of 19.32.
8. **Rulings of the final review** (2026-11-27). T7: `settle` tests the six rows, each against 0.1
   of its own tolerance, for the trim and for `linearize` (item 3). T8: the rank tolerance stays
   at 1e-9 (a number that waits for Denis); test 6 on the fp32 engine is a strict expected
   failure with its real result, and the README and this block state the limit. T9: `Trim` gives
   access by handle (`trim.row_left(row)`, `trim.tolerance_of(row)` with a handle of `hs.rows`;
   `trim.buoyancy_of(part)` with a part of the vessel, in the form of `loads.of(part)`: a part
   with no buoyancy gives `UnknownKeys`); the arrays and the mapping by name are private; each
   array of a `Trim` is a read-only copy (section 6, rule 2).

*Open for Denis.* The rank tolerance 1e-9 on the fp32 engine (test 6; ruling T8); the limit of 4
wake lengths (one number); the statics part in a command column (a small term that he may want
out); the buoyancy in full for each part; the two faults of the corpus copy of `fossen2011`.
No rule is proposed here.

### 19.33 The exact wake cut (2026-11-26; Denis: "ok exact cut")

*The fault.* The march cuts the wake by rows (`march_wake`; device `row_distance`,
`live_rows`): the first row whose leading nodes are all farther than `wake_length_m` from their
trailing-edge nodes goes, with the rows behind it. So the wake ends between `wake_length_m` and
`wake_length_m` plus one row. A row has the length `nu[0] * dt_s`. When the speed changes, the
count of live rows changes by one at some speeds, and the end of the wake jumps by one row
(0.03 m at 2.37 m on the boat). The far end of the wake acts as a starting vortex, so the
settled loads make a step. Test C2 of amendment 2 of 19.31 found it: the boat at its trim, the
speed from 6.00 to 6.25 m/s in steps of 0.01 m/s; steps of 0.053 to 0.057 N in the vertical
force where the count goes 79, 78, 77, 76; the distance from a polynomial of degree 3 is
0.0283 N (band 0.002 N), with `free_wake_m` None and `inf` too. The surge column of
`linearize` (19.32) must not cross such a step, and a flight with a changing speed gets this
noise.

*The rule.* The rows are chosen as before. Then the last live row is cut:

1. For each strip `s` and side `g` of the last live row: `a` is its leading node minus the
   trailing-edge node `te_nodes[s, g]`, `b` is its aft node minus that trailing-edge node, and
   `L` is `wake_length_m`. The fraction `f(s, g)` is 1 when `|b| <= L` (the line does not reach
   `L`); 0 when `|a| > L`; else the root `t` in [0, 1] of `|a + t (b - a)| = L` (the place
   where the line crosses `L`).
2. The cut fraction of the row is `t`, the largest `f(s, g)`. The line that is nearest to its
   trailing edge gives it. This is the line that keeps the row live in the rule of before.
3. When `t < 1`, each aft node of the last live row becomes `lead + t (aft - lead)`, with one
   `t` for the row. When `t = 1` the row keeps its bits. Each other row keeps its bits.
4. The step uses the cut rows for the matrix, the right side, the loads and the free wake. The
   core radii (19.15) come from the cut rows. The state keeps the cut rows.
5. Two lines with equal bits in their leading and aft nodes have equal bits after the cut (one
   `t` for the row). So the wake lines of two parts that share a place at a junction (19.23,
   rule E) stay together.
6. A last row of zero length (`t = 0`) is legal and gives finite values.
7. No new setting. A march whose wake does not reach `wake_length_m` is not cut, and its
   results do not change by one bit.

The wake then ends at `wake_length_m` on its nearest line, at each speed. A row that goes has
no length at that time, so the loads are continuous when the count of rows changes. The device
note of 19.28 (an fp32 distance can cut a row one step before or after the reference) then has
no effect on the loads above the round-off.

*Approaches.* Denis chose the exact cut from these numbers (prototypes on the fp64 reference,
scratch `~/claude-scratch/2026-11-26/wake-cut/cut_proto.py`; the sweep of C2 with 250 steps at
the first speed and 120 at each other):

| | As built | Exact cut (the rule) | Far wake |
|---|---|---|---|
| Vertical force, largest distance from the polynomial | 0.0283 N | 0.0016 N | 0.0016 N |
| Pitch moment, the same | 0.0127 N m | 0.0014 N m | 0.0014 N m |
| The same from 6.07 m/s on (the start of the march left out) | not computed | 0.00013 N, 0.00012 N m | not computed |
| Change of the vertical force of the boat | | +0.002 to +0.053 N | -1.69 N (0.25 %) |
| Change of the elevator Fz at 6.00 m/s | | +0.003 N | -0.65 N (1 %) |
| Change of the pitch moment | | +0.001 to +0.024 N m | -0.59 N m |

- A cut for each line on its own (each line ends at `L` from its own trailing-edge node) was
  measured first: the same distances (0.0016 N, 0.0014 N m), 0.0015 N from the rule in the
  vertical force. Not taken: two lines that share a place at a junction would end at two
  places.
- The far wake (the aft nodes of the last row put 50 m behind its leading nodes, straight
  lines; a stand-in for semi-infinite lines, `nsh1993`, the rudder model with a near field of
  finite segments and a semi-infinite vortex behind it) removes the step too, and it removes the
  error of the cut itself: 1.69 N of 686 N, 1 % of the elevator load. It needs rules for the
  direction of the far lines in a turn and for their circulation in unsteady motion, and each
  march value of the record changes. Not taken now. It stays an open question for Denis.
- A longer wake keeps the step (0.0125 to 0.0138 N with 1.5 times the length, measured on the
  GPU engine) and costs step time. A fixed count of rows makes the wake length a function of
  the speed. Not taken.

The distance of 0.0016 N is at the first speeds of the sweep (6.00 to 6.04 m/s). The writer
reads it as the start of the march (250 steps); this is not checked.

*Sources.* The cut of the wake at a distance: design 9.3 (`alvarez2024a` §IV.A), and
`shaler2023` §2.1 ("the root and tip vortices are truncated after a specific distance
downstream"). The place of the cut inside a row, the choice of the nearest line and one
fraction for the row: no source. They make the rule of before exact; they add no physics.

*Not measured.* The GPU engine with the rule; the step time (the writer expects no change: two
small launches); the MiniPOC and the kitefoil; a turn; a march with `free_wake_m=inf`; a
change of the speed in time.

*Tests and bands* (a band is hard):

- E1. Reference, on a marched state of the boat with a cut wake: the aft node of the nearest
  line is at `L` from its trailing-edge node within 1e-12 m; each other aft node of the last
  row is at `L` or farther; `t` is in [0, 1]; each row but the last has the bytes that the
  rule of before gives.
- E2. Reference and device, on a craft with a junction and a patch: aft nodes with equal bits
  before the cut have equal bits after it.
- E3. Each engine: a state whose last row has the length zero gives finite loads and no
  health line of a fault.
- E4. Device against reference: the cut fraction and the cut nodes within `KERNEL_BAND`; the
  march runs of 19.28 and the free runs of 19.31 stay in `RUN_BAND`.
- E5. A march whose wake does not reach `L`: each stored result of before, bit for bit, on the
  two engines. The plan lists these runs.
- E6. C2 on the GPU engine holds its band (0.002 N, 0.002 N m). Its strict mark and its guard
  twin go away. The sweep of C1 holds its band.
- E7. The tests of 19.25, 19.28 and 19.31 hold with their bands. A pinned value of a march
  with a cut wake changes; each new value is reported. The record items whose marches reach
  `L` are made again.
- Records with no band: the step time of the boat and of the MiniPOC before and after, measured
  in turn; the value of C2 on the reference (the table above).

*What changes for a user.* No setting changes. The loads of a long march change by up to
0.06 N on the boat. The limit "the settled load makes a step when the speed changes the count
of wake rows" (README, 19.31 results of amendment 2) goes away.

**Results of 19.33 (2026-11-26).** Plan 2026-11-26-exact-wake-cut, tasks 1 to 3 (branch
`exact-wake-cut`; the cut on the reference at 0b4db66, on the device at 05e6425). The rules and
the text above are not changed. The values are those of the task reports, of the tests, of
`pixi run test-validation` and of record item 15. A band that fails is not tuned.

| Item | Result | Status |
|---|---|---|
| E1. Reference, boat with a cut wake: the aft node of the nearest line at `L` within 1e-12 m; the others at `L` or farther; `t` in [0, 1]; the other rows keep their bytes | `tests/solver/test_step_wake.py`, 18 tests pass | holds |
| E2. Equal bits at a junction (E2 on the two engines) | reference and device (`t_equal`): equal bits after the cut | holds |
| E3. A last row of zero length gives finite loads | reference: aft nodes within 1e-12 m of the leading nodes; device: `t` below 1e-3, not exactly 0 (fp32 lengths) | holds |
| E4. Device against reference: cut fraction and cut nodes in `KERNEL_BAND`; run errors in `RUN_BAND` | 15 device tests that failed after task 1 (rows band 0.0018 to 0.0222) pass at the band 2e-5; run errors 3.7e-7 to 1.2e-5 (band 1e-4) for the runs that hold | holds; "boat short wake" (no core): 1.697e-3 / 1.663e-3, the known strict expected failure, unchanged |
| E5. A march whose wake does not reach `L` keeps its bits | stored reference runs: 43 of 44 files equal; the 6 free runs of the device (40 steps or less) and "boat no wake" equal | holds |
| E6. C2 on the GPU engine in its band (0.002 N, 0.002 N m); C1 in its band | C2 on 6.00 to 6.25 m/s 0.00152 N, 0.00140 N m (before 0.02833, 0.01269); the same sweep with `free_wake_m=None` 0.00033 N, 0.00011 N m (before 0.0285 N); the default on 5.90 to 6.15 m/s 0.00338 N, 0.00302 N m; C1 0.00016 N, 0.00007 N m (before 0.000195, 0.000062) | C2 holds and is a plain test (mark, reason and guard twin removed); the test with `None` holds; the second range is a strict expected failure (`raises=AssertionError`, waits for Denis, a guard twin at 3 times the values) |
| E7. The tests of 19.25, 19.28 and 19.31 | `pixi run test`: 1552 passed, 1 skipped, 15 xfailed; `pixi run test-validation` at 05e6425 and the record: 150 passed, 2 xfailed (3 before: C2 is not one now) in 39 min 17 s; the tests added after that run were run alone, not in a whole tier run: fix round 2 added 2 passing tests and 1 strict expected failure; the fix wave after the final review added the far end test (1 strict expected failure, 1 passing guard twin) and the stop and reverse run on a cut wake (3 passing device tests, one for each `free_wake_m`) | holds; no pinned value changed |

*C2 on the GPU engine.* The distance from the cubic fell from 0.02833 N and 0.01269 N m to
0.00152 N and 0.00140 N m (band 0.002; the margin is 24 % in force and 30 % in moment). The
reference prototype of the table above gave 0.0016 N and 0.0014 N m. The largest distances are
at 6.03 m/s. With `free_wake_m=None` the same sweep gives 0.00033 N and 0.00011 N m: the wake
cut is exact. With `math.inf` it gives 0.00662 N and 0.00282 N m. The default on other ranges
(measured by the coordinator): 5.90 to 6.15 m/s 0.00338 N and 0.00302 N m, both at 6.03 m/s;
6.10 to 6.35 m/s 0.00227 N and 0.00224 N m, both at 6.27 m/s (the second range is a strict
expected failure in the tests; the third is not a test).

*Runs that kept their bits, and runs that did not.* Reference store (task 1): one run has a
cut wake, the boat with 150 steps and 79 rows: the largest part force change is 0.0167 N (step
103), the moment 0.0146 N m; each stored run of 40 steps or less keeps its bits. Device (task
2): the 6 free runs (40 steps or less) and "boat no wake" keep their bytes. The runs of 200
steps change in the largest part force by: sway heave flap 0.0341 N, rake held 0.0109 N, gust
0.0066 N, stop and go 0.0068 N, MiniPOC 0.0806 N, t_equal 0.0209 N, t_ahead_flat 0.0199 N,
t_ahead_4412 0.0627 N, t_behind_flat 0.0195 N, t_behind_4412 0.0621 N. "Boat short wake"
(`wake_length_m` 0.6 m, no core, the known unstable case) changes by 8.08 N. Record item 15
(the GPU engine, made again) changes by a small amount; the elevator Fz of the boat with the
default is 72.994 N (was 72.991 N), with `inf` 72.808 N (was 72.794 N), with `None` 75.776 N
(was 75.774 N); the lone wing of tests 1 to 3 (`inf`, reference) changes in the 4th digit
(C_L 0.74885, was 0.74886; the downwash band errors of test 1 change by 0.001 deg at most; the
ratio of test 3b near the tip: 23 nodes outside 0.95 to 1.05, was 22, and the largest ratio 9.84,
was 4.97). The MiniPOC elevator Fz is -18.29 N (was -18.31 N).

*Step time* (not 19.33's expectation). The text above expected no change. It was wrong: the
two added launches cost time. The coordinator measured the head before the cut (06fb60b) and
the cut (05e6425) in turn, 4 pairs, load average 3 to 9: boat p50 1.975, 1.968, 2.011, 2.010 ms
before against 1.998, 2.029, 2.043, 2.006 ms with the cut; MiniPOC 3.878, 3.888, 3.898,
3.930 ms before against 3.893, 3.922, 3.937 ms with the cut (a fourth value of 7.640 ms is left
out: another job used the GPU). That is about +0.03 ms on the boat and +0.02 to +0.04 ms on the
MiniPOC. Record item 15e at head (GPU utilisation 72 % before the times and 92 % after; `docs/validation/stage2a.md`
section 15e): boat 1.97 ms, MiniPOC 3.87 ms with the default; the budget is 4 ms (design 19.1).

*Records made again.* The full record was made again (`validate_stage2a.py --record`, 12 workers,
70 min of wall time, GPU free memory 10.8 GB, no failed case), then the page. Items with no cut
wake (craft with 40 steps, te_fraction, first_order, flap, junction, layout, spanwise) have no
change but run times. Items whose marches reach `L` changed; the number of changed values and
the largest change of each, against the record at 06b7851 (item 15 was already made again at
that head):

| Item | Changed values | Largest change |
|---|---|---|
| 1 resolution (heave, pitch) | 20 | 0.00018 N (amplitude), 2.4e-5 relative |
| 2 camber (heave) | 10 | 0.00020 N, 7.2e-5 relative |
| 5 step_ratio | 6 | 0.0021 relative (amplitude difference), 6e-5 deg |
| 8 default_wake | 9 | 0.145 N (elevator Fz of the wake of 2 lattice spans; 0.6 % relative in its moment); default wake elevator Fz 47.770 to 47.774 N, My -17.025 to -17.021 N m (+1.31 to +1.32 %, -3.21 to -3.23 % from captive) |
| 9 wake_crossing | 12 | 0.418 N (elevator amplitude with the 0.5 m wake: 134.71 to 134.29 N); default wake: elevator amplitude 158.78631 to 158.78510 N, 0.00122 N |
| 13 junction_wake | 480 | 0.0106 N in a total (64/32 x 4, sway 0.5); the largest relative change (111) is of a value near zero; the three bands of item 13 hold (`tests/validation/test_junction.py` passes with the new record) |
| 14 engines | 36 (and run times) | 8.06 N in the force scale of "boat short wake" (the known no-core case); run errors at or below 1.2e-5 for the holding runs; "boat short wake" 1.697e-3 (was 1.697e-3) |
| 15 free_wake | none (made again before) | |

The record step times of items 6, 14 and 15 are run times of the machine and not values of the
solver. Item 15e at head (made on a GPU at 72 % to 92 % use by another job): boat 1.97 ms and
MiniPOC 3.87 ms with the default free wake (boat 1.41 and 3.76 ms, MiniPOC 2.36 and 11.09 ms
with `free_wake_m=None` and `math.inf`). The 4 ms budget of 19.1 is close for the MiniPOC with a
loaded GPU.

The items with a short wake change by more than the "up to 0.06 N on the boat" of 19.33
(default_wake with 2 lattice spans: 0.145 N; wake_crossing with a wake of 0.5 m: 0.418 N),
because the end of their wake is near the foils. With the default wake these items change by
0.004 N or less (default_wake/default elevator Fz 47.7698 to 47.7737 N). The sentence of 19.33
holds for the default wake of the boat only.

*What the tasks found that 19.33 did not say.*

- The step time (above): the expected "no change" was wrong by about 0.03 ms.
- The device test of a last row of zero length reaches `t` below 1e-3 and not exactly 0
  (fp32 lengths); the reference test reaches 0 within 1e-12 m.
- The kernel `cut_row` has a host argument `strips` (no array gives the strip count).
- The largest distances of C2 are at 6.03 m/s, not at the start of the march: with 1600 steps at
  the first speed and 600 at each other speed they are the same to 1e-5 N. The reading of 19.33
  ("it is the start of the march") was wrong. The cause of the rest is not the wake cut (with
  `free_wake_m=None` the distance is 0.00033 N). For the default it is a ripple of the free limit weight of
  amendment 2 of 19.31, about 0.003 N with a period of about 0.24 m/s in the speed: a speed
  change moves the node rows of the front sheet at the aft foil by one row (about 26 rows of
  0.03 m behind the front trailing edge). It was hidden before under the 0.028 N of the wake
  cut. C2 holds its band on its range because the dip at 6.03 m/s is near the edge of the
  range. The ripple waits for Denis. With `inf` the cause is another one (the bullet "A free
  far end", below).
- The far wake (-1.69 N) stays an open question for Denis.
- A free far end and the cut work against each other (the final review of this plan; probes in
  `~/claude-scratch/2026-11-26/wake-cut/review-probes/`: `far_end.py`, `steady.py`, `kinks.py`).
  With `free_wake_m=math.inf` (and with a `free_wake_m` length that reaches the end of the
  wake, and with the default when `wake_length_m` is shorter than the distance to the aftmost
  trailing edge: boat, 0.5 m) a march at one constant speed is not steady at some speeds. Steps
  500 to 700, total Fz: at 6.03 m/s the largest one-step change is 0.133 N (0.148 N peak to
  peak) and `t` goes from 0.0015 to 0.99; at 6.19 m/s 0.089 N; at 6.06 and 6.21 m/s 0.0002 N.
  The default with the default wake length is steady at these four speeds (0.0002 N, `t`
  constant). Second difference of the settled Fz in the speed (5.90 to 6.35 m/s): `inf` up to
  0.018 N, None 0.0008 N, the default 0.0019 and 0.0015 N at its two dips. The fault is older
  than the cut: at commit 06fb60b `inf` gives 0.102 N at 6.19 m/s and is steady at 6.03 m/s;
  the exact cut moves it to other speeds. The 0.00662 N of the `inf` sweep above is a mean of 20
  steps over this noise. The cause "the free limit weight" is for the default only (with `inf`
  each weight is 1). The cause in the code: the core radii of the cut row are `0.5 * delta_v *
  t * len` (design 19.15, rule 4 of 19.33) and the nodes of the cut row are `t * len` apart, so
  they are outside that core and the node velocity goes as `1 / (t * len)`; all values stay
  finite and `t` stays in [0, 1]. Two rules could remove it: no free node on the last live row,
  or the core of the cut row from its uncut length. Neither has a source. The choice is a
  decision of Denis, and it waits for Denis. The test
  `test_the_free_far_end_is_smooth_in_the_speed` (6.00 to 6.25 m/s, band 0.002 N and 0.002 N m)
  is a strict expected failure (0.00662 N and 0.00282 N m, the same in two runs) with a guard
  twin at 3 times these values.
- The condition of "no effect on the loads above the round-off" (19.33, the paragraph after the
  rules) when the two engines differ by one row (the note of 19.28): the radius of the end line
  goes from near 0 to `0.5 * delta_v * len` (0.015 m on the boat) when a row of length near 0
  goes away. A point of another part inside that radius gets a jump in the velocity; outside it
  the floats are equal (`segment_velocity`). So the statement holds when the wake does not end
  on another part, as with the default wake length. A wake that ends on another part (a short
  `wake_length_m`) can show a jump: before the cut that case had a step of one row.
- A stop and a reverse on a cut wake (the final review, Minor 3): the boat with `wake_length_m`
  0.5, 6 m/s for 30 steps, a stop for steps 31 to 37, -2 m/s for steps 38 to 42, then forward,
  for `free_wake_m` None, 0.0 and `inf`: the wake is cut before the stop, the loads are finite
  on the two engines, and the largest run error is 2.44e-5, 2.86e-5 and 2.95e-5 (band 1e-4;
  `tests/solver/device/test_wake.py`). The `cut_fraction` root form has no cancellation for
  `b >= 0` only; with `b < 0` and `c` near 0 it cancels and at `c = 0` it gives 0 (the
  docstrings say it; no code change).
- Lone wing, test 3b of 19.31 (a record with no band): the ratio of the slope of the sheet at the
  last node near the cut went from 4.97 to 9.84, and the nodes from 79 to 80. The cause is not
  examined. No band reads it.
- Not measured: a march with a change of the speed in time. The kitefoil and the MiniPOC are in
  item 15 and in the free runs now; a turn is in the run "boat free turn" (40 steps, no cut).

### 19.34 The rigid body, `advance` and the free flight (2026-11-27; approved by Denis on 2026-11-27; built, see "Results of 19.34")

*The second design of stage 2c (19.6). It builds on the trim and `linearize` of 19.32.*

**Decisions of Denis (2026-11-27).** The first proof is a release and a kick with no
controller, against the linear model of `linearize`; the second is a flight with a simple
controller written here ("yes"). The coupling is scheme C below, with four additions that keep
the way open for the beam and the later stages ("ok ... do scheme C with additions"). The
Python work of a step is made lean first. No spike of JAX or Pallas now. A point mass on a
turning joint gives its reaction to the body ("yes"). From 19.32: a joint
stays driven by its servo, and the design keeps the way open for joint loads and for a joint
that moves under its loads.

**Intent.** The craft flies: its body moves under the loads of the flow, its weight, its
buoyancy and a force from outside, and the flow sees that motion in the next step. The start
is the settled state of a trim. The differences between this flight and the linear model of
`linearize` are the memory of the wake: the interest of Denis in the action of the front foil
on the aft foil.

**What exists.** The engine seam (new state, step, copy: 19.32). `Trim` with its settled flow
state, `linearize`, the weight and buoyancy wrench (`sim/statics.py`). The records `hs.Servo`
(a time constant and limits), `hs.Shaft`, `hs.Propeller` (no thrust curve), `hs.RigidBody`,
`hs.PointMass`: none is simulated in time. No vessel has a point mass. A joint angle that
changes in time is in the flow already: the two engines take the velocity of a part from the
change of its pose between two steps, for the boundary condition and for the loads. One gap:
the wake start (`aft_corners`) uses the body velocity only. No code gives a hinge moment. No
state of the craft, no `advance`, no command record.

**What the probes measured** (scratch `~/claude-scratch/2026-11-27/body-design/`, not in the
repository; GPU engine, the default lattice, each craft at its trim of 19.32, step 5 ms):

| | Reference boat | MiniPOC |
|---|---|---|
| Mass; inertia about x, y, z | 70 kg; 20, 35, 35 kg m2 | 71.1 kg; 9.47, 10.81, 10.38 kg m2 |
| Inertia of the flow in one step, heave (`K`) | 16.2 kg | 18.3 kg |
| Its part that needs an acceleration (the added mass `Ma`), heave | 8.9 kg | 9.7 kg |
| Largest `K / M` on the diagonal | 0.23 (heave) | 0.30 (yaw) |
| Growth of an explicit loop in one step (largest eigenvalue of `M^-1 K`) | 0.27 | 0.44 |
| Release at the trim, 2 s, commands held, scheme C: largest change of the pitch; of the roll; of a body velocity | 0.00003 deg; 0.0001 deg; below 0.0001 m/s | 0.002 deg; 0.0001 deg; 0.0003 m/s (surge) |
| Kick of 0.05 m/s in heave: scheme C against the iterated scheme, heave velocity | 0.0019 m/s | 0.0023 m/s |
| The same kick: march against the linear model, 0.5 to 2 s: heave; pitch rate | 0.00029 m/s; 0.00075 rad/s | 0.00024 m/s; 0.00007 rad/s |
| The same, before 0.5 s: pitch rate | 0.0059 rad/s at 0.125 s | 0.0102 rad/s at 0.035 s |
| Eigenvalues of the linear model, the slowest of the vertical plane | -0.0032 +- 1.089i 1/s | -0.030 +- 0.543i 1/s |
| The same, the lateral plane | +1.46 1/s (not stable) | +0.67 1/s (not stable) |
| Growth of the roll in a free march with no controller, after a kick of 0.0001 rad/s in roll rate (a fit while the roll is between 0.0001 and 0.01 rad) | 1.408 1/s | not measured |

More measured values:

- The kitefoil has a mass of 3.18 kg. `hydrosandbox2` measured a growth of 1.78 for an
  explicit loop on it. A boat with its mass and inertia divided by 10 (7 kg) has a growth of
  2.75 here: the explicit loop is not finite after 10 steps; scheme C is stable and within
  0.011 m/s of the iterated scheme.
- A flight of 10 s of the boat (2,000 steps) with a pitch loop on the rake and a roll loop on
  the two flaps (the rule of test 10: gains 0.389 and 0.109 for the pitch, 0.936 and 0.218 for
  the roll), all six degrees free, a step of +0.5 deg of the pitch reference at 0.5 s and a
  kick of 0.02 rad/s in roll rate at the start: no fault; the largest roll is 0.084 deg at
  0.2 s and it is below 0.00001 deg after 4 s; the pitch rate is below 0.00003 rad/s after
  8 s; the largest flap angle is 0.16 deg and the largest rake 0.79 deg. The pitch goes from
  1.076 to 1.230 deg for a reference of 1.576 deg (a loop with no integral term keeps an
  error), and the surge falls from 6.00 to 5.89 m/s (the thrust is held). With the lateral
  velocities held and no kick the pitch is the same to 0.000001 deg. With no roll loop the
  roll grows from 0.000004 deg to 7.2 deg in 10 s.
- The pitch rate just after the kick is larger in the march than in the linear model (-0.0131
  against -0.0075 rad/s at 0.05 s on the boat). The largest difference is at 0.125 s; the
  sheet of the front foil reaches the aft foil after 0.13 s (0.79 m at 6 m/s). The writer
  reads this as the memory of the wake; this reading is not checked.
- The host: the pose of one moving frame costs 232 us for each call of `FrameTree.motion`
  (checked records), and 16 us in a lean form with the same result to 1e-15; the step makes 2
  calls on the boat and 3 on the MiniPOC. A body update in plain NumPy costs 149 us. The
  prototype of the flight, not lean, has a whole step of 4.1 ms on the boat (the flow step is
  2.0 ms).

**Approaches** (the coupling of the body and the flow; the kick of the table):

- A. Explicit: `M a_n = f_n`, with `f_n` the loads of step n. One flow solve for each step.
  Stable on the boat and the MiniPOC; not finite on a light craft. Not taken.
- B. The added mass on the two sides: `(M + Ma) a_n = f_n + Ma a_{n-1}`, with the pure added
  mass. Stable on the light boat (0.015 m/s from D).
- C (taken). The same with the whole inertia of one step `K` in place of `Ma`. Stable, the
  nearest to D on the light boat (0.011 m/s; in the first step -0.3710 against -0.3710 m/s
  where B gives -0.3863), within 0.0005 m/s of B on the two craft. One flow solve.
- D. Iterated: each step repeats the flow step from a copy of the state at a new guess of
  the end velocity, 6 passes with the relaxation `1 / (1 + growth)`, then the step itself.
  7 flow steps for each step. It has no test of convergence: on the light boat a direction
  with a small `K` is not converged after 6 passes. It is a reference in the tests, not a scheme of
  the simulator. D takes the flow at the end velocity of the step and A to C at its start, so
  D is a second scheme of the first order and not the exact answer.

The principle of B and C has a source: `akcabay2014` Eq. 18, the loosely hybrid coupled
method (an estimate of the fluid force by potential flow on the two sides of the equation of
motion, the left side implicit and the right side explicit; the two terms drop out as the
step goes to zero), and `knudsen2024` §2.3 (an added mass to keep the structure solver
stable, with no effect on the result). The estimate of this design is the inertia that the
engine itself shows in one step. That choice has no source; it is measured.

**The equation.** The six body velocities `nu` about the body origin (`fossen2011` Eq. 3.1):

`M d(nu)/dt + C(nu) nu = tau_flow + tau_weight + tau_buoyancy + tau_outside`

- `M`: the mass matrix about the body origin (`fossen2011` Eq. 3.44), of the rigid body with
  its inertia about its centre of gravity, plus each point mass at its place at the joint
  angles of the step. `C(nu)` from `M` by `fossen2011` Eq. 3.46.
- `tau_weight`, `tau_buoyancy`: 19.32, at the attitude of the step. `tau_flow`: the sum of the
  part wrenches of the flow step. `tau_outside`: below.
- The attitude is a unit quaternion, scalar first, body to NED (`fossen2011` Eq. 2.58); its
  rate is Eq. 2.62; the position rate is the rotation times the linear velocity. The state of
  the body is fp64.
- A point mass on a turning joint moves against the body. The body and its point masses are
  one system: the rate of its linear momentum and of its angular momentum about the body
  origin is the force and the moment from outside (`uicker2017` §12.14, the momentum of a
  system in moving axes; `klein2006` §3.2 notes that the rigid-body equation needs more terms
  when a part moves inside the craft). In body axes the momentum is `M nu + b`:
  `b = (sum m_i u_i, sum m_i r_i x u_i)`, with `r_i` the place of mass i and `u_i` its
  velocity against the body. `C(nu) nu` becomes the same expression with the whole momentum
  (`w x P`, and `w x H + v x P`). No vessel has such a mass today.

**One step (`advance`), scheme C.** With the state at step n:

1. The command gives the servo angles and the shaft speeds of the step (below).
2. The flow step at `nu_n` and these angles gives `tau_flow`.
3. `f_n = tau_flow + tau_weight + tau_buoyancy + tau_outside - C(nu_n) nu_n`.
4. `(M + K) a_n = f_n + K a_{n-1} - ((M - M_before) nu_n + b - b_before) / dt` (`a` is zero
   before the first step). `M` and `b` are those of the angles of this step, `M_before` and
   `b_before` those of the step before; `u_i` of a step is the change of `r_i` over the step
   divided by `dt` (the velocity that the flow has for a part), and `b` is zero before the
   first step. The last term is the balance of momentum over the step: it is the reaction of
   a mass that moves, and it is correct for a servo whose rate jumps. With no point mass on a
   turning joint it is zero.
5. `nu_{n+1} = nu_n + dt a_n`.
6. The attitude turns by the angle `dt` times the new rotation rate, about its axis (exact for
   a constant rate), and is made of unit length again (`fossen2011` Algorithm 2.1); the
   position moves by `dt` times the new velocity in NED.

The order of 5 and 6 (the new velocity moves the pose) has no source: it is the scheme of the
prototype, of the first order as the flow step is.

**The four additions for the later stages** (written here, not built):

1. *One equation in blocks.* The unknowns are the body velocities and the joint rates, and
   later the beam unknowns. `M` and `K` are block matrices. In this design each joint row is
   prescribed by its servo: it is not solved, its reaction on the body is the term of step 4,
   and its load is an output. A joint that
   moves under its loads (stage 8) and a dynamic beam (stages 4 and 9) add solved rows to the
   same equation; `hydrosandbox2` measured a joint with a dry inertia near zero, where only
   the two-sided form works.
2. *Two matrices are kept:* `K` (the whole inertia of one step) for the flow step, and `Ma`
   (the part that needs an acceleration) for a sub-step with the flow held (11.3: "with the
   flow held and the added-mass matrix kept") and as the output `mass_added` (6.4).
3. *Sub-steps.* The body update is a function of the held flow wrench, the matrices and a
   step length. `advance` calls it one time; a later stage can call it more.
4. *Two halves.* `advance` is "the loads of the flow at a motion" then "the body update". A
   later stage can ask for the loads again in one step (the iterated beam coupling of 11.1
   needs one more flow solve with no wake update). That solve is not built here.

**The inertia of one step.** Made when a state is made from a trim, and on request
(`sim.measure_inertia(state)`), with the engine itself: for each body velocity, a step up and
a step down of `d` from two copies of the flow state, two flow steps each; `K[:, j]` is minus
the difference of the wrench of the first step, times `dt / (2 d)`; `Ma[:, j]` the same with
the first step minus the second. `d` is the step of `linearize` (`U tan(0.1 deg)`; over the
largest span for a rate). 24 flow steps. Limits: the matrices are those of the start state;
a large change of the speed, a foil that leaves the water or a change of depth make them old.
The writer's algebra (not a source): with an estimate `E` in place of `K`, the loop is stable
while the largest eigenvalue of `(M + E)^-1 (K - E)` is below 1 in size, so an estimate that
is too large is safe and slow, and one that is less than about half of `K - M` is not safe.
`10.` says that no source gives the condition for a craft.

**The servo and the shaft.** `hs.Servo` is of the first order: over a step the angle goes
from its value to `command + (angle - command) exp(-dt / time_constant_s)` (exact for a
command held over the step). The command is limited to `limits_rad` first; a command outside
them gives a health line with its value. The rate of the step is the change of the angle over
`dt`: the rate that the flow sees. `hs.Shaft` the same with its speed and `limits_revps`; a
shaft speed has no effect before the thrust curve of stage 3.

**The wake start of a turning joint.** The aft corners of the trailing-edge rings and the
start corners of the wake use the velocity of the trailing-edge node against the water: the
body velocity at the node plus the velocity of the node from the motion of its joint (the
change of the pose over the step, as the collocation points have it). `katz1991` §13.12
places the wake start at 0.2 to 0.3 of the distance that the trailing edge covers in the
step. On the two engines. With joint angles that do not change, each result keeps its bits.

**The joint load.** For each revolute joint, the moment about its axis, at its place at the
joint angles of the step, of the loads on what it carries (its frame and the frames below
it): the flow wrench of the parts, the buoyancy of the parts with a loft, the weight of the
point masses, and the inertia of the point masses (minus the mass times its acceleration in
fixed axes, from the change of its velocity over the step). The output gives the four parts
and their sum, positive about the axis of the joint: the moment that the servo must hold. A
lifting part has no mass of its own (the mass of the craft is in the rigid body and in the
point masses). A flap has no joint load in this design (a flap turns the normals; its moment
needs the loads of the rings behind the hinge).

**The force from outside.** `advance` takes one wrench in body axes about the body origin
(6 values, N and N m). The stand-in for the thrust is `trim.thrust_needed_n` along +x with no
moment, as the rows of the trim have it (19.32). A force with a name and a handle (a
propeller with its curve, a hull, a tow line, a contact: 10.) comes with the model that makes
it.

**Held degrees of freedom.** A state can hold some of the six body velocities at their
values (`held=`): their acceleration is zero, the other rows are solved, and the wrench that
the holder gives is an output: the held rows of `(M + K) a_n - f_n - K a_{n-1}` with the
solved accelerations. In a steady state it is minus the sum of the other wrenches on those
rows; in a transient it holds the terms of the estimate `K` (the writer's call). Uses: a flight in the vertical plane (sway, roll rate and yaw
rate held), a craft with no thrust (the kitefoil: the surge held).

**The linear model.** `sim.linear_model(trim)`: the matrices A and B by handle, from the
Jacobian of `linearize`, `M` and `Ma`: the states are the six body velocities, the roll and
the pitch; the inputs are the servo angles.
`(M + Ma) d(nu)/dt = J_nu d(nu) + J_attitude d(roll, pitch) - d(C nu)/d(nu) d(nu) + J_command d(angles)`;
`d(roll)/dt = p + tan(pitch) r`; `d(pitch)/dt = q` (at roll 0). It has no memory of the wake
and no servo dynamics.

**The host.** Before the body update: the poses of a step in a lean form (the same values,
no checked record for each frame) and one packed copy to the device in place of nine. The
step time of the boat and the MiniPOC is recorded before and after each of the two, and
again with `advance`. 19.32 says the step budget is recorded, not judged; the MiniPOC flow
step is 3.9 ms of 4 ms today.

**The interface** (section 6):

```python
state = sim.state(trim)                       # the settled flow of the trim, K and Ma measured
state = sim.state(trim, held=(hs.flight.sway, hs.flight.roll_rate, hs.flight.yaw_rate))
cmd = sim.command(trim).with_(p.rake.command, -0.012)      # complete; each control has a value
push = sim.thrust_of(trim)                    # {hs.rows.force_x: 13.1}: the stand-in thrust
out = sim.advance(state, cmd, outside=push)   # one flow step; writes `state`
out.time_s; out[hs.flight.heave]; out.acceleration_of(hs.flight.heave)
out.loads.of(p.elevator).wrench_body
load = out.joint_load_of(p.rake)              # load.total_nm, .flow_nm, .buoyancy_nm, .weight_nm, .inertia_nm
out.held_wrench[hs.rows.force_y]; out.mass_rigid.of(hs.rows.force_z, hs.flight.heave)
out.mass_added.of(hs.rows.force_z, hs.flight.heave); out.health
state.position_m; state.attitude; state[hs.flight.pitch]; state[p.rake.angle]
snapshot = state.copy()
model = sim.linear_model(trim)                # model.a, model.b, model.states, model.inputs
sim.measure_inertia(state)                    # K and Ma again, from the present state
```

Keys are handles (section 6, rule 2; the writer's calls, in the form of `Jacobian` and of
ruling T9 of the trim): a body velocity and an acceleration are read by a flight quantity
(`out[hs.flight.heave]`, `out.acceleration_of(hs.flight.heave)`); a wrench is a mapping by
the row handles of `hs.rows` (`outside`, `out.held_wrench`); a matrix has its `rows`, its
`columns` and `of(row, column)`.

A fault (section 6, rule 13). The command and the wrench from outside are checked before the
flow step: a value that is not finite gives the health line, and nothing is written. A fault
of the flow step keeps the state (the seam). A body update that is not finite with a finite
flow wrench needs a matrix that cannot be solved: the state is then marked as faulted with
the flow one step ahead of the body, and each later `advance` gives the same line and does
nothing. The flight works on the two engines through the seam; a state is made from a trim
of its own simulator.

**Tests and bands** (for approval; a band is hard, a failure is reported and not tuned).

1. `M` and `C(nu) nu` against `fossen2011` Eq. 3.44 and the component form of the six
   equations (`perez2005` Eq. 4.40) written by hand, with a centre of gravity off the origin:
   1e-12 relative.
2. The attitude: a constant rotation rate about an axis that is not a body axis, 1,000 steps,
   against the closed form of a rotation about a fixed axis (`phillips2004` §11.5 names this
   check): 1e-12; the quaternion has the length 1 within 1e-15.
3. A body with no flow (a seam that gives no wrench) and no weight: a rotation rate with a
   linear velocity. The velocity in NED and the angular momentum in NED keep their values
   with an error of the first order: the error at 2 s is halved, within 1.8 to 2.2, when the
   step is halved.
4. The servo: the angle after n steps of a held command against `1 - exp(-t / tau)`, 1e-12; a
   command outside the limits stops at the limit and gives the health line.
5. The inertia of one step (a record with one band): `K` and `Ma` of the boat and the MiniPOC
   beside the values of the table; a second measurement from the same state gives the same
   bytes.
6. The coupling, the kick of 0.05 m/s in heave, 1 s: scheme C against scheme D made in the
   test: heave velocity within 0.005 m/s and pitch rate within 0.004 rad/s on the boat and
   the MiniPOC (measured 0.0019 and 0.0011; 0.0023 and 0.0018). The light boat (7 kg): 200
   steps finite and within 0.03 m/s (measured 0.011); the explicit loop on it is not finite
   (a record).
7. Proof 1, the release: 2 s from the trim with the commands held and the stand-in thrust,
   the boat and the MiniPOC: each body velocity within 0.001 m/s or rad/s of its trim value,
   the pitch and the roll within 0.01 deg (measured with scheme C: 0.0003 m/s, 0.002 deg and
   0.0001 deg on the MiniPOC).
8. Proof 1, the kick against the linear model, the boat and the MiniPOC: from 0.5 to 2 s the
   heave velocity within 0.001 m/s, the pitch rate within 0.002 rad/s, the pitch within
   0.0006 rad (measured 0.00029, 0.00075, 0.0002). Before 0.5 s the differences are a record
   (the memory of the wake), with the time of the largest one.
9. Proof 1, the lateral plane, the boat: commands held, no controller, a kick of 0.0001
   rad/s in roll rate. The growth rate of the roll (a line through the logarithm of its size
   while it is between 0.0001 and 0.01 rad) is within 10 % of the eigenvalue of the linear
   model that is not stable (measured 1.408 against 1.460 1/s: 3.6 %).
10. Proof 2, the boat, all six degrees free, 10 s, the stand-in thrust held. The controller
    is a helper of the tests, from the true state: `rake = trim + s (kp (pitch - reference) +
    kd q)`, and the two flaps in opposite senses by `s (kp roll + kd p)`; `kp = I w^2 / |G|`
    and `kd = 2 z w I / |G|`, with `I` the diagonal entry of `M + Ma`, `G` the moment for
    each radian of the command from `linear_model`, `s` the sign that makes the loop stable,
    `z` = 0.7, `w` = 5 rad/s for the pitch and 6 rad/s for the roll. A step of +0.5 deg of
    the pitch reference at 0.5 s; a kick of 0.02 rad/s in roll rate at the start. Pass: 2,000
    steps with no fault and an empty health; the roll below 0.3 deg at each time and below
    0.001 deg after 4 s; the pitch rate below 0.001 rad/s after 8 s (measured: 0.084 deg,
    0.000007 deg, 0.00002 rad/s). With no kick, the same flight with the lateral velocities
    held gives the pitch of the free flight within 0.001 deg (measured 0.000001 deg). The
    pitch at 10 s is a record (1.230 deg for a reference of 1.576 deg: the loop has no
    integral term). The vertical speed is not held (the writer's call: the flaps hold the
    roll).
11. The two engines, the boat: each engine makes its own trim and its own state; the kick of
    test 6, 100 steps: each body velocity of the reference within 1e-4 of the speed (0.0006
    m/s) of that of the GPU engine. Not measured: the plan measures it first, and a failure
    is reported in the strict form. Validation tier.
    2026-12-04: the test `test_the_two_engines_fly_the_same` (`tests/validation/test_flight_engines.py`) is deleted (the owner's decision, the test diet). What still holds this: `tests/sim/test_advance_force_balance.py::test_the_two_engines_fly_the_same_with_the_terms` (the propelled viscous boat, band 1e-5 m/s). What is no longer checked by a test: the two-engine flight of the inviscid boat and the outside push on the two engines.
12. The wake start: for a joint rate, the aft corner against the rule written by hand
    (1e-12 on the reference, the kernel band on the device); with no joint rate each stored
    result keeps its bits.
13. The joint load. With the body held and the servo at rest: the four parts against the
    wrench of the parts and the weight of a point mass by hand (1e-12), with their sign. With
    the servo moving a point mass and no flow: the inertia part against minus the mass times
    its acceleration written by hand with the same differences (1e-10).
14. The lean host: the lean poses against `FrameTree.motion` (1e-15); the device against the
    reference in its bands as before.
15. Records with no band: the step time of the boat and the MiniPOC at each stage of "The
    host" and with `advance`; the eigenvalues of the linear model; the flight of test 10.
16. The reaction of a moving mass, no flow, no weight: a craft at rest with a point mass on a
    revolute joint; the servo turns the joint by 0.2 rad and stops. At each step the whole
    linear momentum and the whole angular momentum about the body origin (`M nu + b`) are
    zero within 1e-12 of `m_i` times the largest speed of the mass; when the servo is at
    rest again, each body velocity is below that value. A second case starts with a rotation
    rate: the error of the momentum in fixed axes at 1 s is halved, within 1.8 to 2.2, when
    the step is halved.

**No source, said plainly.** The equation and the kinematics are `fossen2011`. The two-sided
form is `akcabay2014` and `knudsen2024`. The momentum of a system with a moving mass is
`uicker2017`; its form over one step is ours. Ours and measured: the inertia of one step as the
estimate, the step `d`, the order of the velocity and the pose in a step, the stability
algebra of the estimate, the bands.

**Limits and open items.**

- Unbounded water. A free craft is not stable in roll here (1.46 1/s on the boat): a flight
  needs a roll loop or held lateral velocities. The height has no effect.
- The thrust is a stand-in with no moment; no viscous drag (stage 3).
- The matrices `K` and `Ma` are those of the start state.
- The scheme is of the first order. On a craft much lighter than `K` (the light boat) the
  largest difference from the iterated scheme after the kick is 22 % of the kick; the first
  step agrees to 0.00005 m/s.
- A joint is driven by its servo. A point mass has no inertia about its own centre: a leg
  needs two or three point masses, and a record for a body on a frame comes with the joint
  that moves under its loads. No vessel gives the mass of its moving parts: the rule is
  tested on a craft made for the test.
- A flap has no joint load. The kitefoil has no thrust and one flap: its flight holds the
  surge.
- The step budget: the body update is host work.

**Not in this design:** a joint that moves under its loads, the beam, the sensors, the sea,
the thrust curve, the `Flight` scenario record with failures, the ROS adapter, the controller
of `fcs-sandbox2` in the loop.

**Results of 19.34 (2026-11-27).** Built on branch `body-design` (the commits after the design
commit 833cf3c): the plan 649a727; the lean poses of the device inputs 59590a3 (review fix
c8bc535); the wake start of a turning joint 7adea45; the body algebra c3f87c9; the servo, the
shaft and the command f9e0565; the state and the inertia of one step afdc4b6; `advance` and the
joint load 06ce088; the linear model b3c654f; proof 2 and the two engines af73259; four small
commits of review findings (5edb0e5, e7b17c0, 237d01d, d441504) and 634c9fe (the Task 7
findings); the README and the first form of this text 8831471; the code and the tests of the
fix wave after the final review b3bd598; this text 1933a46, and the last corrections of its
wording by the coordinator after the second review of the fix wave (ruling B14: text only, not
reviewed again).

Words of this block. "The plan" is `docs/superpowers/plans/2026-11-27-rigid-body-and-flight.md`;
"Task N" is a task of the plan. "The coordinator" is the agent that ran the plan and gave each
task to an implementer; "the reviewer" is the agent that reviewed a task, and "the final review"
is the review of the whole branch with 12 probes. A "ruling" (B0 to B14) is a decision of the
coordinator where the design is silent or where two texts disagree. "The seam" is the three
calls that each flow engine gives (a new flow state, one step, a copy). "Scheme C" is the step
of this design: the flow engine's own inertia of one step (`K`) on the two sides of the body
equation. "Scheme D" is the same step made again until the acceleration does not change; it is
used only as the check of scheme C.

Sources. The numbers come from the task reports and the ledger of the run, the records script
`~/claude-scratch/2026-11-27/flight/records.py` (log `records.log`, helper logs
`records-steptime.log`, `records-seam-root.log`, `records-release.log`), the scripts of the
coordinator under `~/claude-scratch/2026-11-27/flight/controller/`, and the probes of the final
review under `~/claude-scratch/2026-11-27/flight/final-review/`. These files are not in the
repository. The ledger (`progress.md`), the task reports and the reviews are archived to
`~/claude-scratch/2026-11-27/body-design/sdd/` at the end of the run. Each number with no source
in the corpus says so. This block changes none of the text above.

The suites ran on the tree of b3bd598 (the code and the tests of the fix wave, before this text):
`pixi run test` 1696 passed, 1 skipped, 16 xfailed, 167 deselected in 483.85 s;
`pixi run test-oracle` 1696 passed, 1 skipped, 16 xfailed, 167 deselected in 471.16 s (36 reference
results checked); `pixi run typecheck` "0 errors, 0 warnings, 0 notes"; `pixi run lint` "All checks
passed!". The validation test of the two engines ran one time on the same tree:
`pixi run pytest -q --oracle live -m "validation_slow or reference_slow" tests/validation/test_flight_engines.py -s`:
1 passed in 219.89 s (log `~/claude-scratch/2026-11-27/flight/fix/validation.log`). This text and
the README section "Free flight" were edited after these runs; `tests/test_readme.py` (it runs the
example of the README and compares `docs/interface.md`) and `tests/test_import_boundary.py` ran
again on the final tree: 13 passed. The coordinator ran `pixi run test` on 1933a46: 1696 passed,
1 skipped, 16 xfailed in 281 s (a warm store of reference results); typecheck 0 errors; lint
clean. No strict expected failure was added in this run
(`git diff main -- tests` has no new `xfail`); the 16 strict expected failures of the suite are
those of the earlier stages.

*The tests 1 to 16.* "Holds" means the band of the test above is met. No band was tuned.

| Test | Band | Measured | File and test | Result |
|---|---|---|---|---|
| 1. `M` and `C(nu) nu` against `fossen2011` Eq. 3.44 and `perez2005` Eq. 4.40 by hand | 1e-12 relative | `M` 1.2e-17; the six equations 8.2e-17 (no fault found in the markdown of Eq. 4.40) | `tests/sim/test_body.py::test_the_mass_matrix_against_fossen_by_hand` | holds |
| 2. Attitude, constant rate about a free axis, 1,000 steps | 1e-12 against the closed form; length 1e-15 | 4.0e-15; length error 2.2e-16 (quaternion against `statics.attitude` 1.1e-16) | `test_body.py::test_a_constant_rate_turns_about_a_fixed_axis`, `::test_the_quaternion_and_the_euler_angles_agree` | holds |
| 3. Free body, momentum in NED: error of the first order | ratio 1.8 to 2.2 when the step is halved | linear momentum 2.0018, 2.0009; angular momentum about the centre of gravity 2.0006, 2.0003 (steps 10, 5, 2.5 ms) | `test_body.py::test_a_free_body_keeps_its_momentum_to_first_order` | holds |
| 4. Servo against the closed form; a command outside the limits | 1e-12 | 4.2e-17 over 40 steps (an Euler step is 4.2e-4 away); the limit and the health line hold, also for a command of 5 and 100 rad; the shaft: the test asserts 1e-10 absolute at 60 rev/s (about 1e-12 relative) | `tests/sim/test_actuators.py::test_servo_follows_the_exact_law_against_a_closed_form`, `::test_a_command_outside_the_limits_stops_at_the_limit_with_a_health_line`, `::test_a_large_servo_command_is_kept_and_the_step_limits_it`, `::test_a_shaft_follows_the_same_law_with_its_limits` | holds |
| 5. `K` and `Ma`; a second measurement gives the same bytes | 2 % of the table; growth 0.01 | boat `K` heave 16.2291, `Ma` heave 8.9468, growth 0.2739; MiniPOC 18.3143, 9.7067, 0.4390; same bytes | `tests/sim/test_state.py::test_the_inertia_of_one_step` | holds |
| 6. Scheme C against scheme D, kick 0.05 m/s, 1 s | heave 0.005 m/s, pitch rate 0.004 rad/s; light boat 0.03 m/s | boat 0.00192 m/s, 0.00112 rad/s; MiniPOC 0.00233, 0.00184; light boat (7 kg) 0.0114 m/s over 200 steps; the explicit loop on it is above 1e3 at step 10 | `tests/sim/test_advance.py::test_scheme_c_against_the_iterated_scheme`, `::test_scheme_c_on_the_light_boat_and_the_explicit_loop` | holds |
| 7. Proof 1, release 2 s (400 steps) | each velocity 0.001; pitch and roll 0.01 deg | boat: velocities at most 4.6e-6, pitch 0.000026 deg, roll 0.00011 deg; MiniPOC: 3.05e-4 (surge), 0.001968 deg, 0.000100 deg. The position (fix wave): step by step against `dt R(q) v` by hand within 1e-12 relative; against the line of the trim 3.4e-6 m on the boat (band 1e-4 m) and 2.1e-4 m on the MiniPOC (no band: see "What the run found", item 10) | `test_advance.py::test_the_release_holds_the_trim` | holds |
| 8. Proof 1, kick against the linear model, 0.5 to 2 s | heave 0.001, pitch rate 0.002, pitch 0.0006 | boat 0.00029, 0.00075, 0.00020; MiniPOC 0.00024, 0.00007, 0.00004. Before 0.5 s (record): pitch rate 0.00591 rad/s at 0.125 s (boat), 0.01019 at 0.035 s (MiniPOC) | `tests/sim/test_linear_model.py::test_the_kick_against_the_linear_model` | holds |
| 9. Proof 1, roll growth of the boat | within 10 % of the eigenvalue | fit 1.4082 1/s against 1.4598 (ratio 0.965; window 1.350 to 4.615 s, 654 samples) | `test_linear_model.py::test_the_roll_growth_against_the_linear_model` | holds |
| 10. Proof 2, flight of 10 s with a controller | roll 0.3 deg and, after 4 s, 0.001 deg; pitch rate after 8 s 0.001 rad/s; lateral held 0.001 deg | no fault, no health line; roll 0.08387 deg at 0.2 s, 0.0000066 deg after 4 s; pitch rate 0.000021 rad/s after 8 s; quaternion length 1.1e-16; lateral held: pitch difference 3e-7 deg; a wrong sign of the roll loop gives its first health line at step 145 (roll 8.97 deg), and the same flight flown on for 600 steps goes on (fix wave; values in "What the run found", item 8) | `tests/sim/test_flight_control.py::test_the_flight_with_a_simple_controller`, `::test_the_lateral_plane_held_gives_the_same_pitch`, `::test_a_wrong_sign_of_the_roll_loop_fails_the_flight`, `::test_a_lost_flight_flies_on`, `::test_the_gains_follow_the_rule` | holds |
| 11. The two engines, kick, 100 steps (validation tier) | 6e-4 | surge 1.77e-8, sway 1.03e-7, heave 8.29e-8, roll rate 2.67e-7, pitch rate 9.65e-8, yaw rate 2.30e-8; the largest is 2.7e-7 (the fix wave: the same values as Task 8) | `tests/validation/test_flight_engines.py::test_the_two_engines_fly_the_same` | holds |
| 12. Wake start of a joint rate | 1e-12 (reference), kernel band (device); no joint rate: same bits | reference by hand within 1e-12; largest node speed 0.184 m/s and largest change of an aft corner 1.8e-4 m (rake joint at 0.4 rad/s); device in `KERNEL_BAND`, and the body-only rule is outside it. With constant angles: stored results 38 of 47 equal bytes, device runs 16 of 18; the changed ones have a joint that moves (Task 2 report) | `tests/solver/test_march_aft_corners.py::test_aft_corner_follows_the_velocity_of_the_node_from_its_joint`, `tests/solver/device/test_geometry.py::test_the_aft_corners_follow_the_velocity_of_the_node_from_its_joint`, `::test_joint_angles_that_do_not_change_keep_the_aft_corners_of_the_body_velocity` | holds |
| 13. Joint load | 1e-12 by hand; inertia part 1e-10 | boat rake: flow 3.5399 N m, buoyancy -0.2376 N m, by hand within 1e-12; yaw joint below the rake joint: flow -11.2666 N m within 1e-12 of the largest term; point mass weight 4.4126 N m by hand; inertia part against the second difference 6.5e-13 of 53.4 N m | `test_advance.py::test_the_joint_load_of_the_flow_and_the_buoyancy`, `::test_the_joint_load_of_a_joint_below_another_joint`, `::test_the_joint_load_of_a_point_mass` | holds |
| 14. Lean host | 1e-15; device in its bands | `motion_arrays` against `motion`, 20 random sets of angles, each frame of the boat and the MiniPOC: 1e-15; poses of the device inputs against `motion`: 1e-15; the part wrenches of the 18 device runs: equal bytes before and after the lean poses | `tests/definition/test_frames.py::test_motion_arrays_gives_the_values_of_motion_for_each_frame`, `tests/solver/device/test_geometry.py::test_the_poses_of_the_inputs_are_the_motion_of_each_group_frame` | holds |
| 15. Records | none | the tables below | `records.py`, `controller/step_time_quiet.py` | recorded |
| 16. Reaction of a moving mass | 1e-12 of `m_i` times the largest speed; ratio 1.8 to 2.2 | whole momentum 1.0e-15 (bound 1.8e-12); body velocities at the end 1.4e-17; with a rotation rate: ratios 2.00002, 2.00001 | `test_body.py::test_a_mass_that_moves_gives_its_reaction` | holds |

Sources: the Task 3 to Task 8 reports (tests 1 to 4, 6, 8 to 14, 16); the Task 5 report and
`records.py` (test 5; the values agree to the printed digit); `records.py` and
`records-release.log` (tests 7, 8, 9: the same values as the task reports); the test output of
the fix wave (the position of test 7, the commands of 5 and 100 rad of test 4, the lost flight
of test 10, test 11). Tests 12 and 14 hold by the Task 1 and Task 2 reports. One rule of "One
step" had no test before the fix wave: the position (item 6). The test of all six velocities
held now checks it against `n dt R(q) nu` by hand within 1e-12 m (`test_advance.py::
test_all_six_held_is_a_prescribed_march`); with the rotation removed from the code, this test
and the release test fail.

*The records (test 15; no band).* `K`, `Ma`, the eigenvalues, the flights and the joint load
are from `records.py` (one session). The step times are three sets, from three sessions; they
are not one measurement.

Step time. Set (i), the Task 1 report (`task-1-report.md`): the seam step (the engine step
alone) of the craft of the device runs (boat at 6 m/s; MiniPOC at 8 m/s with incidence), a new
state, p50 of 300 steps, three runs, before and after the lean poses, in one session:

| Seam step, set (i) | Before Task 1 (649a727) | After Task 1 (59590a3) |
|---|---|---|
| Boat, craft of the device runs, 6 m/s | 2.021 / 1.998 / 1.996 ms | 1.701 / 1.701 / 1.699 ms |
| MiniPOC, craft of the device runs, 8 m/s | 4.323 / 3.887 / 3.901 ms (the first value is an outlier of that session) | 3.363 / 3.367 / 3.364 ms |

The gain of Task 1 is 0.30 ms on the boat (2.00 to 1.70 ms) and 0.52 to 0.54 ms on the
MiniPOC (set (i), the outlier left out); the session of Task 9 gives 0.44 to 0.60 ms for the
same MiniPOC case (`records-steptime.log`). The poses of all frames of a step went from 304 to
312 us to 41 to 42 us (boat) and from 534 to 540 us to 73 to 76 us (MiniPOC); the nine copies
to the device cost about 0.10 ms (99 to 105 us; about 11 us each) before and after (Task 1
report).

Set (ii), the session of Task 9 (`records.py`, `records.log` and its helper logs; the machine
load was 4 to 5, stated by the implementer, not logged). Its values for the same cases are up
to 0.27 ms above those of set (iii): the boat is the same within the spread (whole `advance`
2.10 to 2.11 ms against 2.09 to 2.18 ms), the MiniPOC at 6 m/s is up to 0.17 ms above (4.21 to
4.33 against 4.16 to 4.26 ms), the MiniPOC at 8 m/s is 0.19 to 0.27 ms above (4.03 to 4.08
against 3.81 to 3.84 ms). The cause is not examined. Its p99 values exist nowhere else; read
them with that caution. Whole `advance` in a release at the trim, 900 steps after 100 warm
steps, in three blocks of 300 (ms):

| Set (ii) | Whole p50 | Flow part p50 | Host part p50 | Whole p99 |
|---|---|---|---|---|
| Boat, 6 m/s | 2.105 / 2.106 / 2.102 | 1.746 / 1.746 / 1.743 | 0.355 / 0.358 / 0.357 | 2.422 / 2.325 / 2.345 |
| MiniPOC, 6 m/s (its trim speed) | 4.209 / 4.326 / 4.264 | 3.794 / 3.928 / 3.824 | 0.392 / 0.394 / 0.409 | 5.174 / 5.273 / 5.365 |
| MiniPOC, 8 m/s | 4.078 / 4.029 / 4.053 | 3.654 / 3.627 / 3.635 | 0.410 / 0.405 / 0.421 | 5.066 / 4.723 / 4.736 |

The flow part is `out.flow_step_s`; the host part is the median of the difference for each
step. In the same session: the flight of proof 2 (the boat; the controller moves the servos at
each step; 2,000 steps, three flights): p50 2.168 / 2.173 / 2.182 ms, p99 2.411 / 2.452 / 2.487
ms (the Task 8 report has 2.14 and 2.39 ms); `sim.state(trim)`, five calls: boat 48.6 to 50.9
ms, MiniPOC 102.8 to 106.0 ms (Task 5 report: 47 and 95 ms).

Set (iii), a quiet session of the coordinator (script
`~/claude-scratch/2026-11-27/flight/controller/step_time_quiet.py`, log `step_time_quiet.log`;
load average 1.5 to 2.1, logged; the trim craft of `tests/trim_craft.py`; p50 of 300 steps,
three values, ms):

| Set (iii), craft, speed | Seam, new straight state | Seam, settled trim state | `advance` whole | Flow part | Host part |
|---|---|---|---|---|---|
| Boat, 6 m/s | 1.716 / 1.715 / 1.717 | 1.719 / 1.742 / 1.741 | 2.182 / 2.089 / 2.086 | 1.775 / 1.735 / 1.733 | 0.407 / 0.354 / 0.353 |
| MiniPOC, 6 m/s (its trim speed) | 3.763 / 3.858 / 3.743 | 3.746 / 3.744 / 3.738 | 4.159 / 4.256 / 4.185 | 3.766 / 3.859 / 3.779 | 0.393 / 0.397 / 0.406 |
| MiniPOC, 8 m/s (its own trim at 8 m/s: surge 7.9789, heave -0.5813 m/s) | 3.414 / 3.425 / 3.416 | 3.440 / 3.430 / 3.437 | 3.835 / 3.834 / 3.813 | 3.434 / 3.436 / 3.422 | 0.401 / 0.398 / 0.391 |

Reading of set (iii). A settled trim state and a new straight state take the same step time
(within 0.03 ms). The whole `advance` of the MiniPOC is 3.81 to 3.84 ms at 8 m/s (inside the 4
ms of a 250 Hz step) and 4.16 to 4.26 ms at 6 m/s (0.16 to 0.26 ms over). The boat is 2.09 to
2.18 ms. An earlier session of the coordinator (`controller/minipoc_step_cause.py`: the trim
craft, a new state, straight) gave a seam step of 3.69 ms at 6 m/s and 3.36 ms at 8 m/s for the
MiniPOC, and 1.86 ms with no free wake (the craft of the device runs at 8 m/s with incidence,
`free_wake_m=None`). Between these two quiet sessions the same case moved by about 0.06 ms
(3.36 ms there against 3.41 to 3.43 ms in set (iii) for the MiniPOC seam at 8 m/s); the loaded
session of set (ii) was up to 0.27 ms higher.

The step is longer at 6 m/s than at 8 m/s (above). By the rule of the wake length, the count of
wake rows is the wake length over `U dt`: 96.4 rows at 6 m/s and 72.3 at 8 m/s for the MiniPOC
(wake length 2.8923 m), 79.1 and 59.3 for the boat (2.3715 m). These counts are computed from
the rule, not read from the device. That the rows are the cause of the difference is not
measured.

The host part of `advance` (the Task 6 report, script `t6/step_time.py`; p50 with wrappers on
the functions, about 1 us of overhead for each wrapped call; boat / MiniPOC, us): whole host
part 357 / 394, of which checks 8 / 10, actuators 27 / 41, statics, `M` and `b` 100 / 113, body
update 100 / 104, attitude and position 16 / 16, outputs 25 / 27, the rest 76 / 80.

`K` and `Ma` (kg and the like; rows Fx Fy Fz Mx My Mz, columns u v w p q r; the full matrices are
in the Task 5 report; `records.py`):

| | Boat | MiniPOC |
|---|---|---|
| Mass; inertia about x, y, z | 70 kg; 20, 35, 35 kg m2 | 71.1 kg; 9.4744, 10.8143, 10.3752 kg m2 |
| `K` heave; `Ma` heave | 16.2291; 8.9468 kg | 18.3143; 9.7067 kg |
| Diagonal of `K` (u v w p q r) | 0.0519, 9.2585, 16.2291, 1.2601, 2.9873, 3.0679 | 0.1161, 10.4619, 18.3143, 2.1336, 1.6841, 3.0765 |
| Diagonal of `Ma` | 0.0258, 4.4434, 8.9468, 0.6437, 1.352, 1.3439 | 0.0297, 4.5959, 9.7067, 1.0406, 0.5931, 1.2659 |
| Largest `K / M` on the diagonal | 0.232 (heave) | 0.297 (yaw) |
| Growth (largest eigenvalue of `M^-1 K`) | 0.2739 | 0.4390 |

Eigenvalues of the linear model (1/s, all eight; `records.py`):

| Boat | MiniPOC |
|---|---|
| -20.8325, -19.4706, -8.4198, -8.1845, -3.6127, -0.0032 +- 1.089i, +1.4598 | -38.0721, -24.0868, -19.5795, -18.3927, -10.3912, -0.0299 +- 0.543i, +0.6656 |

The flight of proof 2 (the boat; `records.py`, the same as the Task 8 report):

| t (s) | Roll (deg) | Pitch (deg) | Pitch rate (rad/s) | Surge (m/s) | Heave (m/s) | Down (m) |
|---|---|---|---|---|---|---|
| 0.4 | 0.064666 | 1.0755 | -0.000003 | 5.9989 | 0.11263 | 0.0000 |
| 1 | 0.013685 | 1.3146 | 0.007470 | 5.9904 | 0.11431 | -0.0048 |
| 2 | 0.000248 | 1.4422 | -0.000876 | 5.9400 | 0.12119 | -0.0349 |
| 4 | 0.000002 | 1.2712 | -0.000960 | 5.8883 | 0.12995 | -0.0606 |
| 6 | 0.000004 | 1.2276 | -0.000044 | 5.8852 | 0.13066 | -0.0545 |
| 8 | 0.000004 | 1.2290 | 0.000021 | 5.8863 | 0.13049 | -0.0456 |
| 10 | 0.000006 | 1.2302 | 0.000003 | 5.8864 | 0.13046 | -0.0374 |

The largest roll is 0.08387 deg at 0.200 s. The largest rake angle is 0.791 deg (limit 14.9) and
the largest flap angles are 0.159 deg (limit 20.1). The down position is the NED z of the body
origin (negative is up). The pitch at 10 s is 1.2302 deg for a reference of 1.576 deg (no
integral term). The surge falls from 5.9989 to 5.8864 m/s because the thrust is held.

The kick against the linear model, 0.05 m/s in heave (`records.py`; the difference from the
trim; flight / model):

| Time (s) | Boat heave (m/s) | Boat pitch rate (rad/s) | Boat pitch (rad) | MiniPOC heave | MiniPOC pitch rate | MiniPOC pitch |
|---|---|---|---|---|---|---|
| 0.05 | 0.01602 / 0.01886 | -0.01310 / -0.00747 | -0.000494 / -0.000239 | 0.01211 / 0.01470 | -0.01261 / -0.00305 | -0.000557 / -0.000113 |
| 0.25 | 0.00054 / 0.00027 | -0.00004 / -0.00269 | -0.001878 / -0.001383 | 0.00001 / 0.00009 | 0.00272 / -0.00023 | -0.000599 / -0.000378 |
| 0.5 | -0.00128 / -0.00098 | 0.00111 / 0.00036 | -0.001713 / -0.001576 | -0.00040 / -0.00015 | 0.00007 / -0.00000 | -0.000432 / -0.000393 |
| 1 | -0.00207 / -0.00186 | 0.00180 / 0.00155 | -0.000974 / -0.001030 | -0.00064 / -0.00041 | 0.00009 / 0.00006 | -0.000399 / -0.000379 |
| 2 | -0.00178 / -0.00177 | 0.00172 / 0.00171 | 0.000987 / 0.000786 | -0.00100 / -0.00081 | 0.00018 / 0.00015 | -0.000258 / -0.000274 |

From 0.5 to 2 s the largest difference is: boat heave 0.00029 m/s, pitch rate 0.00075 rad/s,
pitch 0.00020 rad; MiniPOC 0.00024, 0.00007, 0.00004. Before 0.5 s the largest pitch-rate
difference is 0.00591 rad/s at 0.125 s (boat) and 0.01019 rad/s at 0.035 s (MiniPOC). The roll
growth of the boat is 1.4082 1/s against 1.4598.

The release, 400 steps (`records-release.log`; largest change from the trim):

| | u | v | w | p | q | r | Pitch | Roll |
|---|---|---|---|---|---|---|---|---|
| Boat (m/s, rad/s) | 4.62e-6 | 2.07e-6 | 7.35e-7 | 2.74e-6 | 4.60e-7 | 8.83e-7 | 0.000026 deg | 0.000111 deg |
| MiniPOC | 3.05e-4 | 9.74e-7 | 4.84e-5 | 1.53e-6 | 2.02e-5 | 6.18e-7 | 0.001968 deg | 0.000100 deg |

The joint load of the boat rake at the trim, one step from the trim (`records.py`; the same
values with the six velocities held): flow 3.5399 N m, buoyancy -0.2376 N m, weight 0, inertia 0,
total 3.3022 N m. The flap has no joint load.

*Probes of the final review* (scripts and logs under
`~/claude-scratch/2026-11-27/flight/final-review/`; GPU engine; run on the code of 8831471,
before the fix wave):

| Probe (script) | What was measured | Reading |
|---|---|---|
| 1. The kitefoil, 3.18 kg (`probe_kitefoil.py`) | trim at 4 m/s: pitch -3.96 deg, elevator 0.2515 rad, thrust 1.236 N; growth of `M^-1 K` 6.21 (`K` sway 16.7 kg, heave 7.5 kg), where an older code measured 1.78 for this craft (the design named 1.78); scheme C stays finite, the explicit loop is above 1e3 at step 16; a release of 400 steps with the surge held: pitch 0.0010 deg, heave 2.9e-7 m/s, held Fx 1.2361 N, no line; its trim leaves lateral loads (see "Waits for Denis") | works; the growth is 6.2 here |
| 2. The MiniPOC with the test controller (pitch loop on the two rakes, roll loop on the flaps), 5 s (`probe_more.py`) | gains 0.1634 / 0.0458 and 0.3004 / 0.0701; roll at most 0.033 deg, 0.00008 deg at 5 s; pitch -2.706 to -2.396 deg (reference -2.206 deg), surge 5.827 m/s and still falling; no line; quaternion length 1.1e-16 | works; the slow pair is not settled in 5 s |
| 3. A copy in mid flight (`probe_boat.py`) | 100 steps with the same commands: equal bytes (velocities, part wrenches, strip forces, momentum, flow); another command on the copy: 1.11 deg apart, and the source keeps its bytes | works |
| 4. `measure_inertia` again in mid flight, at 1 s (`probe_boat.py`) | `K` changes by 0.04 % of its largest entry, `Ma` by 0.02 %; the same bytes two times; 200 steps after, 2.3e-8 between the new and the old `K`; the state does not change | works; no jump |
| 5. A point mass, the rake stepped to 0.4 and -0.4 rad (limit 0.26), six free (`probe_more.py`) | finite; 60 limit lines; the whole momentum over each step by hand (with the `K` terms): 3.7e-16 relative; the stored momentum is equal; joint inertia load -120.6 N m at the jump of the rate to 5 rad/s | works |
| 6. The release of a held velocity | no public way exists | a gap of the interface (carry-over) |
| 7. The boat with the controller, 20 s (`probe_boat.py`) | no line; quaternion length 1.1e-16; steady from 12 s: pitch 1.23019 deg, surge 5.88638 m/s, sink 0.004 m/s (by hand from the table values 0.00405 m/s); yaw 0.029 deg | works; the sink is the limit "vertical speed is not held" |
| 8. The boat with no controller, 30 s (`probe_more.py`, `probe_chord.py`) | roll 180 deg, pitch -74 to +58 deg, surge up to 27.7 m/s, 39 m down; `out.health` empty in each of the 6,000 steps; no fault | a limit: no line (see "What differs", item 2) |
| 9. Fault paths (`probe_boat.py`) | a real GPU fault (surge 1e30): a line, the state faulted, the values kept, the same line again, the copy faulted, `measure_inertia` refused; `measure_inertia` at 1e30: `TrimFailed` with the column; heave 1e6: finite, no line; NumPy scalars accepted | works |
| 10. Memory and the model (`probe_last.py`) | the health of the Jacobian is empty on the three craft; 300 calls of `measure_inertia`, 97 ms each: the GPU memory stays constant; 200 MiniPOC states: 128 MiB; the kitefoil model: +0.173 1/s | works |
| 11. Lost flights and the check of 19.29 (`probe_chord.py`) | the flight with the roll loop reversed, flown past its first limit line (step 145, roll 8.97 deg): the code of 8831471 raised `LooksLikeDegrees` at step 223 (roll 56 deg, command 1.602 rad); the check of 19.29 gives a line in 0 of its 222 steps and in 0 of the 6,000 steps of probe 8; `ChordCheck.parts` costs 437 to 445 us for each step on the boat | a fault path, fixed in the fix wave (a command value is not refused); the check of 19.29 stays out of `advance` |
| 12. The interface block of 19.34 under basedpyright (`block_types.py`) | each line of the block passes; three wrong lines are refused; the block runs | works |

*Comparison with the table of 19.34 (the prototype).* Each value of the table above that 19.34
gives (the mass and the inertia, `K` and `Ma` of the heave, the largest `K / M`, the growth, the
release, the kick against the linear model from 0.5 to 2 s and before it, the eigenvalues, the
roll growth, the flight of 10 s with its gains, the pitch rate at 0.05 s) agrees to its last
printed digit. The differences are in the step times only:

- The boat step of the flight prototype: 19.34 has a whole step of 4.1 ms (flow step 2.0 ms, not
  lean). This build: 2.09 to 2.18 ms in a release (set (iii)) and 2.17 to 2.18 ms in the flight
  (set (ii)). Task 1 explains about 0.3 ms of the difference; the rest is not examined.
- The MiniPOC flow step: 19.34 ("The host") says 3.9 ms of 4 ms. This build: 3.36 ms in the
  setup of Task 1 (set (i), 8 m/s), 3.74 to 3.86 ms for a seam step at its trim speed of 6 m/s
  (set (iii)).
- 19.34 gives 232 us for each call of `FrameTree.motion` and 16 us for the lean form. The run
  measured the poses of all frames of a step: 304 to 312 us before and 41 to 42 us after
  (boat), 534 to 540 us before and 73 to 76 us after (MiniPOC). These are for each step, not
  for each call; the two are not the same quantity.

*What differs from the text of 19.34.* Each item: the reason and the cost if wrong. The numbers
of the rulings are those of the ledger.

1. **The packed copy to the device ("The host") was not built.** The lean poses were built
   (Task 1). The nine copies cost about 0.10 ms for each step (Task 1 report; 102 to 108 us in
   `records-steptime.log`; about 11 us each; 3 % of the MiniPOC step and 6 % of the boat step).
   A packed copy would save a part of that and change the inputs of the kernels of six files.
   The step budget is recorded, not judged (Denis, 2026-11-26). Cost if wrong: Denis wants the
   0.1 ms: one task. (Rulings B1, B2, B9.)
2. **`advance` does not make the check of the trailing edge of 19.29** (the health line "flow
   from the trailing edge"). 19.34 does not list it. The trim march (`settle`) does not make it
   either; only `captive` and `prescribed` do. A flight that turns a part more than 90 degrees
   to the flow gives wrong loads and no line; this question is open from stage 2b. Two facts
   that the final review measured (probes 8 and 11): (1) a flight far outside the model gives
   no health line: the boat with no controller, 30 s, roll 180 deg, pitch -74 to +58 deg, surge
   up to 27.7 m/s (the mesh plan is for 4 to 10 m/s), 39 m down, `out.health` empty in each of
   the 6,000 steps, no fault; (2) the check of 19.29 would give a line in none of these steps
   and in none of the 222 steps of the lost flight that the final review flew; as built
   (`ChordCheck.parts`) it costs 437 to 445 us for each step on the boat. Cost if wrong: the
   check as built adds about 0.44 ms to each step; a lean form of it does not exist. (Ruling
   B6.)
3. **The sign of `JointLoad.total_nm`.** It is the moment of the loads about the axis of the joint
   (the sum of the four parts); the servo applies minus it. 19.34 says "positive about the axis
   of the joint: the moment that the servo must hold", and this can be read both ways. The names
   of the parts (`flow_nm`, `weight_nm`) are moments of loads. Cost if wrong: one sign in one
   field. (Ruling B7.)
4. **The checks of a command and the record of a call with no step.** After the fix wave the
   code follows the text of 19.34: a command value is never refused for its size or because it
   is not finite. A value outside the limits of its servo or shaft, of any size, is limited with
   a health line ("The servo and the shaft"); a value that is not finite gives a health line and
   no step, and the state is not faulted ("A fault"). `Command` and `with_` raise only for a
   handle that is not a control (`hs.UnknownKeys`) and for a value that is not a real number
   (`hs.InvalidDefinition`). The plan had asked for a raise (`hs.InvalidDefinition` for a value
   that is not finite, `hs.LooksLikeDegrees` above 1.6 rad); this was a fault of the plan,
   found by the final review: the wrong-sign flight raised `LooksLikeDegrees` at step 223 with
   a roll of 56 deg, so a loss of control stopped the run (section 6, rule 13: "a loss of
   control is a case to simulate"). An `Outputs` now has `stepped` (False when the call made no
   step); its `loads` and `joint_load_of` still raise `hs.UnknownKeys` when no step was made,
   with a message that names `out.stepped`. Cost if wrong: Denis wants a raise for a command
   in degrees (one check back in `with_`), or loads of not-a-number in place of the raise, or
   another error class. (Rulings B10 and B11; they replace B3 and B8.)
5. **`measure_inertia` (and so `sim.state`) raises `hs.TrimFailed` at a fault of one of its flow
   steps**, and `hs.InvalidDefinition` for a linear velocity of size zero (the step `d` would be
   zero). It is an explicit call, not a step of a run; a quiet `nan` matrix would poison each
   later step. Cost if wrong: a health line and a state with no matrices: one branch. (Ruling
   B5.)
6. **A command is checked for completeness by `advance`** (`hs.MissingKeys` before the flow step),
   not by its constructor: the record does not know the vessel. `sim.command(trim)` gives a
   complete one. Cost if wrong: one check moved. (Ruling B4.)
7. **The controller gains use `M + Ma` and the Jacobian of `linearize`** (the moment for each
   radian of a command is read from `linearize` and divided by the diagonal of `M + Ma`).
   19.34 says "the moment for each radian of the command from `linear_model`". The gains from
   `b` of the model alone are 3.0 % (pitch) and 1.5 % (roll) higher, because of the cross terms of
   `(M + Ma)^-1` (pitch 0.4005 / 0.1121 against 0.3889 / 0.1089; roll 0.9500 / 0.2217 against
   0.9363 / 0.2185). The flight with those gains was not measured. Cost if wrong: another helper
   in the tests. (Task 8 report.)
8. **The file of the flight test is `tests/sim/test_flight_control.py`**: `tests/test_flight.py`
   exists, and two test files of the same base name stop the collection.
9. **Choices where 19.34 is silent** (the Task 6 report; the reviewer agrees): one buoyancy volume
   at the centroid of the volumes (the same wrench as the sum over the parts); the new attitude
   turns the velocity for the position; the acceleration of a point mass is turned back with the
   attitude before the step; a servo that turns more than one joint gives `UnknownKeys`; a flow
   wrench that is not finite is a body fault; a duplicate held quantity is taken one time; a kick
   on a held velocity is allowed.
10. **`out.held_wrench` has a momentum term that the text of 19.34 does not have.** The code
    gives the held rows of `(M + K) a_n - f_n - K a_{n-1} + (M nu_n + b - p_n) / dt`; 19.34
    ("Held degrees of freedom") has no last term. The term is zero with no moving mass (`b = 0`
    and `p_n = M nu_n`). Cost if wrong: one term in one output.
11. **`docs/interface.md` shows the constructor arguments of internal types** for `State` and
    `Outputs` (`TrimContext`, `StepTable`, `_StepLoads`), as it does for `Trim` and `Result`.
    The constructors are internal (`sim.state` and `sim.advance` make the records). Cost if
    wrong: a change of the summary script.

The buoyancy rule of 19.32 (each part wet in full) is not changed: the flight uses one buoyancy
volume at the centroid of the volumes, the same wrench as the sum over the parts (item 9).

*What the run found that 19.34 did not say.*

1. **The step time of the MiniPOC.** The whole `advance` at its trim speed (6 m/s) is 4.16 to
   4.26 ms (set (iii)), 0.16 to 0.26 ms above the 4 ms of a 250 Hz step; at 8 m/s it is 3.81 to
   3.84 ms. The p99 at 6 m/s is 5.2 to 5.4 ms (set (ii), a loaded machine). The ledger had
   estimated "about 3.75 ms" at 8 m/s from a seam step of 3.36 ms; set (iii) gives 3.81 to 3.84
   ms. The reviewer of Task 6 lists savings of the host part: statics, `M` and `b` kept by the
   key of the angles (about 50 us); a kept factorization (30 to 40 us); the glue (40 to 60 us).
   They help most when no joint angle moves. With a controller the angles change at each step,
   and the saving is about 60 to 80 us (an estimate, not measured). The packed copy saves at
   most the 0.10 ms of the nine copies. The two savings together are at most about 0.18 ms; the
   excess at 6 m/s is 0.16 to 0.26 ms. No measured way to 4 ms at 6 m/s exists (ruling B9,
   "Waits for Denis").
2. **A `Step` law of a joint angle is a joint rate of 10 rad/s for one step** (0.05 rad in 5 ms),
   and the wake start now answers it. Two stored runs changed: "boat free turn" by 18.7 N in a
   part force (of 1210 N) and "boat sway heave flap" by 1.2 N (of 1239 N). In a flight the
   servo of the first order makes the rate finite. The aft corner moves by 6 to 16 mm on the node
   line for such a step (the review of Task 2). The record item "boat sway heave flap" of
   `scripts/validate_stage2a.py` changes and was not run again.
3. **The kick against the linear model from 0.5 to 2 s cannot see the added mass of the model; the
   table of eigenvalues can.** With `Ma` dropped, the values of the kick test are 0.00027, 0.00073
   and 0.00022 (boat), almost the same as 0.00029, 0.00075 and 0.00020. Only the test of the
   kinematic rows and the command columns (it builds `inv(M + Ma)` on its own) and the table of
   eigenvalues see it. The boat eigenvalues (script `controller/ma_in_eigenvalues.py`): with
   `M + Ma`: -20.83, -19.47, -8.42, -8.18, -3.61, -0.0032 +- 1.089i, +1.4598; with `M` only: -23.86,
   -21.49, -8.53, -8.36, -3.66, -0.0040 +- 1.0892i, +1.4665; with `M + K`: -18.75, -17.53, -8.31,
   -8.01, -3.57, -0.0045 +- 1.0882i, +1.4548. The slow pair and the roll divergence hardly depend on
   `Ma`; mainly the two fast poles do. The third and the fourth poles move by 1.3 % and 2.2 % (-8.42
   to -8.53 and -8.18 to -8.36 with `M` only). The test of the design table (0.006) fails with `Ma`
   dropped or with `K` in its place. The five fast MiniPOC poles are pinned at 0.006 as a regression
   pin of this build; the design table has only the slowest pair and the unstable one for the
   MiniPOC.
4. **The two engines agree to 2.7e-7 in a flight of 100 steps** after the heave kick (band 6e-4):
   the largest differences by velocity are in test 11. The trims differ by 0.000001 deg in pitch and
   0.000003 N in thrust (reference minus GPU); `K` heave differs by -0.00002 kg and `Ma` heave by
   +0.00003 kg (16.2291 and 8.9468 kg). The test took 219.89 s in the fix wave; the coordinator
   estimates that most of it is the trim of the reference engine and its 124 steps (not measured
   part by part). The test asserts that the two craft are on two engines (`sim.engine`).
5. **A nearly singular `M + K` is expected to give finite values, not a fault** (not tested).
   The reading of the final review: `M` is positive definite and the measured `K` is positive,
   so the sum does not come near a singular matrix in use. An exactly singular matrix gives
   `LinAlgError`, which `advance` turns into a fault of the state (a test: `K = -M`). The state
   is marked, the flow is one step ahead of the body, and each later `advance` gives the same
   line and does nothing.
6. **The degrees check of the device poses covers each joint signal now** (Task 1): a joint
   angle that looks like degrees on a joint that is on no group chain is refused as well. This is
   stricter than before. A servo angle cannot come from a command in degrees: the limits of a
   servo are below 1.6 rad by the check of its definition.
7. **The reaction of a moving mass has an effect in a step.** In a flight at the trim of a craft
   with a point mass on the rake leg (with the flow, the weight and the stand-in thrust), a step
   of +0.1 rad on the rake command from step 21 gives a pitch rate of -0.03837 rad/s at step 21, -0.0770 at step 25
   and -0.2532 at step 40; the same mass fixed in the body gives -0.01464, -0.0648 and -0.2559
   (`tests/sim/test_advance.py::test_a_command_step_gives_a_finite_reaction`; the Task 6
   report). The test that compares four steps with scheme C written by hand is
   `::test_a_moving_mass_gives_the_step_of_scheme_c`.
8. **A flight with the sign of the roll loop reversed.** Its first health line (a servo command
   outside its limits) comes at step 145, with a roll of 8.97 deg; the guard test stops there. The
   same flight flown on for 600 steps (`test_flight_control.py::test_a_lost_flight_flies_on`, fix
   wave): the roll is 57.06 deg at step 223 and 171.65 deg at step 600 (largest 179.79 deg); the
   controller asks the flaps for up to 4.710 rad; each step gives its `Outputs`, and a step with a
   command outside the limits gives its health line; no numerical fault comes in the 600 steps. The
   600 steps take 1.42 s. Before the fix wave the flight stopped at step 223 with `LooksLikeDegrees`
   (final review, probe 11). Without the roll loop the roll of the prototype grows from 0.000004 to
   7.2 deg in 10 s (19.34, not run again).
9. **The measurement of `K` and `Ma` makes 12 copies of the flow state on the device for each
   call.** The final review measured the GPU memory: 300 calls, constant; 200 MiniPOC states,
   128 MiB (probe 10).
10. **The position in a release of the MiniPOC.** After 400 steps the position is 2.1e-4 m from
    the line of the trim (3.4e-6 m on the boat). The surge of the MiniPOC changes by up to
    3.05e-4 m/s and its pitch by 0.002 deg in the release, inside the bands of test 7. The band
    of 1e-4 m that the fix list gave is asserted on the boat only; the MiniPOC is checked step
    by step against `dt R(q) v` by hand (ruling B13: the 1e-4 m is the coordinator's number, not
    a band of 19.34). Cost if wrong: one assert. A bound with a source exists: the velocity band
    of test 7 (1e-3 m/s) over 2 s gives about 2e-3 m, and the measured 2.1e-4 m is inside it. A
    command and an `outside` that are both not finite give two health lines and no step (read
    in the code by the second review; no test of the two together).

*Waits for Denis.* The open items of 19.34 "Limits and open items" that still stand:

- A free craft is not stable in roll in unbounded water (1.46 1/s on the boat, 0.67 1/s on the
  MiniPOC): a flight needs a roll loop or held lateral velocities. The height has no effect.
- The thrust is a stand-in (no moment, no thrust curve, no viscous drag): stage 3.
- `K` and `Ma` are those of the start state. A large change of the speed, a foil out of the
  water or a change of depth make them old.
- The scheme is of the first order. On the boat with a tenth of its mass the largest difference
  from the iterated scheme after the kick is 22 % of the kick (19.34; the measured 0.0114 m/s over
  200 steps is inside the band of 0.03).
- A joint is driven by its servo. A point mass has no inertia about its own centre. No vessel
  gives the mass of its moving parts: the rule is tested on a craft made for the test.
- A flap has no joint load. The kitefoil has no thrust and one flap: its flight holds the surge.
- The kitefoil trim is straight but leaves lateral loads (Fy -0.22 N, Mx -0.104 N m, Mz -0.010
  N m): a release with only the surge held turns at once (yaw rate -0.015 rad/s after 10 steps,
  roll -0.066 deg at 2 s; final review, probe 1).
- The step budget: the body update is host work; the whole `advance` of the MiniPOC at its trim
  speed is 0.16 to 0.26 ms above 4 ms. Denis decides whether the lean pass and the packed copy
  are built (ruling B9), or the step is judged against another budget.

From "What differs": the check of the trailing edge of 19.29 in `advance`, together with the
open question of a flow more than 90 degrees from a part, and a health line for a speed outside
the range of the mesh plan (item 2; a design question); the sign of `total_nm` (item 3); the
rulings B10 and B11 on the command checks and `Outputs.stepped` (item 4); the rule that
`measure_inertia` raises at a fault, and its class `TrimFailed` in mid flight (item 5); the
momentum term of `held_wrench` (item 10).

Carry-over (recorded, not fixed):

- A held velocity cannot be released, and a free one cannot be held later: the held set is
  fixed when the state is made (`sim.state(trim, held=)`), and a state comes from a trim only.
- The shaft speeds of a state start at 0, also when the trim pins a shaft speed. A shaft speed
  has no effect before the thrust curve of stage 3.
- The pose update and the store of the momentum are in `advance`, not in the second half
  (`body_step`). A loop of sub-steps of a later stage must move them into it first; 19.34 says
  that the four additions are "written here, not built" (ruling B12). Cost if Denis wants the
  function of a sub-step complete now: one change of `advance.py` with equal bytes of the
  results, and one test.
- The six new test files of `tests/sim` take 101 s of the default tier (final review).
- `body.relative_momentum` has no caller in `src/` (the tests and `scheme_d` use it).

The names that this run chose (`hs.State`, `hs.Command`, `hs.Outputs`, `hs.JointLoad`,
`hs.WrenchMatrix`, `hs.LinearModel`, `sim.state`, `sim.command`, `sim.thrust_of`, `sim.advance`,
`sim.measure_inertia`, `sim.linear_model`, `held=`, `outside=`, `out.stepped`) are the writer's
calls from the interface of 19.34; Denis may rename them.

### 19.35 Close-out of stage 2 (2026-11-27)

*What this section is.* Denis asked for a close-out of stage 2 after the merge of 19.34. This
section holds: the exit check of stage 2 (section 14) item by item on `main` at 0c8bd84; his
rulings of 2026-11-27 on the open items of the plans 2a, 2b and 2c (he said "ok" to the list of
recommendations of the agent that ran the close-out); what was built on the branch
`stage2-closeout`; two probes. Scripts and logs are in
`~/claude-scratch/2026-11-27/stage2-closeout/` (not in the repository).

**The exit check.** Section 14 says for stage 2: "Steady and unsteady tiers of section 13 pass
their bands. The test of section 9.9 without CFD. Flow-step time of the MiniPOC recorded. A
free flight with a simple controller runs with no fault (demonstration)." On `main` at 0c8bd84:
`pixi run test-validation` 158 passed, 4 strict expected failures (45 min 50 s);
`pixi run test` 1696 passed, 1 skipped, 16 strict expected failures. No expected failure is
on a band of the steady or the unsteady tier.

| Part of the exit check | Band (section) | Test | State |
|---|---|---|---|
| Rectangular wing, chordwise and spanwise counts | lift 1 %, induced drag 2 % (19.11) | `tests/validation/test_steady_bands.py` | passes |
| Elliptic wing, aspect ratio 20 | lift slope 3 %, induced drag 3 % (19.7) | same file | passes |
| Wings of aspect ratio 4, sweep 0 and 45 degrees | lift slope 2 % (19.7) | same file | passes |
| Swept wing of Weber and Brebner | no band (19.7: a record) | record item 16 (built in this close-out) | record |
| Wagner; Theodorsen in heave and pitch; Sears gust | 3 %; 2 % and 2 degrees (19.7, 19.11) | `tests/validation/test_unsteady_bands.py` | passes |
| Oscillating wing of aspect ratio 6 | 1 % and 2.5 % (19.11) | same file | passes |
| Time-step study; flap step; wake length | no band (19.7: records) | record items 4, 5, 8 | record |
| Free release with the wake active | 0.001 m/s or rad/s, 0.01 deg (19.34 test 7) | `tests/sim/test_advance.py` | passes |
| 9.9: the elevator load is smooth in time behind the front foil | 2 % of the amplitude and 1 N (19.16; no source) | `tests/validation/test_wake_core.py` | passes |
| 9.9: with and with no core | no band | record item 9 | record |
| 9.9: the tandem data of `walree1999` §3.3; the propeller-wing cases of `alvarez2024a` | none in stage 2 | none | not in stage 2 (below) |
| Flow-step time of the MiniPOC | no pass value (19.27) | record items 14, 15; 19.34 | recorded: a whole `advance` is 4.16 to 4.26 ms at 6 m/s |
| Free flight with a simple controller | 19.34 test 10 | `tests/sim/test_flight_control.py` | passes |

2026-12-04: the test `tests/validation/test_wake_core.py` of row 9.9 above is deleted (the owner's decision, the test diet). What still holds this: record item 9. What is no longer checked by a test: the smooth elevator load behind the front foil by a live march.

What the early sections named and a later section replaced: the particle wake, the change of
rings into particles and the study of the particle spacing (9.3, 9.4, 19.6) were not built;
the free ring wake of 19.31 replaces them for the lifting surfaces. "Regularised bound
vorticity" was not built as 9.4 wrote it; the pieces that exist are the wake core (19.15), the
junction core (19.17 to 19.20) and the bound core at the wake nodes (19.31 rule 4). "Three
wake row counts" of section 13 has no test of that name; record item 8 compares wake lengths.
The image of 9.10 is not built (stage 5). The record "finite aspect ratio transients against
`katz1991` Fig. 13.34" of 19.7 is not built. The propeller-wing cases of `alvarez2024a` (9.9)
are not built: no propeller model exists before the pods of stage 3.

**Rulings of Denis (2026-11-27).**

1. *The tandem data* (`walree1999` §3.3, the foil in a wake) wait for stage 5 and for the CFD
   cases, as 19.5 says; the line of 19.31 that said "stage 2c" is corrected. In deep water the
   CFD cases are then the only test of the load on the aft foil against data.
2. *The far wake* (the wake cut leaves -1.69 N, 0.25 %, on the vertical force of the boat and
   -0.65 N, 1 %, on the elevator: 19.33) stays as it is until a CFD tandem case can judge it.
   (The list that Denis accepted said "-1.69 N of 686 N, about 1 % of the elevator load": the
   1 % is the -0.65 N of the elevator.)
3. *The ripple of the free limit weight* (0.00338 N and 0.00302 N m in the speed, 19.33) is a
   stated limit. Its test stays a strict expected failure with its guard; the reason text
   says "accepted".
4. *The free far end that is not steady* (0.00662 N; only with `free_wake_m=math.inf` or a
   wake shorter than the distance to the aft foil) is a stated limit, with the same form of
   test.
5. *The change of the elevator load with sway against the mesh* is measured again (probe 1).
6. *A flight outside the range of the mesh plan* gives a health line (built, below). A line
   for the stall waits for the section tables of stage 3.
7. *`wake_core = 0` on a craft with a welded junction is not a supported state.* The reference
   already gives the line of `junction_without_core`. The engines are not held to their bands
   there; the 17 strict expected failures of this state are deleted and the guards on the size
   of the known difference stay (built, below).
8. *The rank tolerance of the trim* is 1e-4 (his choice from probe 2; it was 1e-9, the value
   of pycontrol). The strict expected failure of the two free flaps on the fp32 engine is a
   plain test now; a guard holds the two margins (the deficient ratio more than a decade
   below the tolerance, the sound ratio more than two decades above it).
9. Wait for a later stage, with no change now: the buoyancy that wets each part in full and
   the free craft that is not stable in roll in unbounded water (stage 5); the first-order time
   scheme; the stand-in thrust (stage 3); a held velocity that cannot be released and the
   function of a sub-step that is not complete (stages 8 and 9).
10. *The step budget of the MiniPOC* (0.16 to 0.26 ms above 4 ms at 6 m/s, 19.34) is recorded;
    it gets a plan before stage 5, where the free surface adds cost.
11. *The names* of the records and of the errors stay until the ROS adapter of stage 7 uses
    them.
12. *The numbers with no source* (the tip rule of a strut, junction rule C, the 1 % limit of
    the force check, the radius of the bound core at the wake nodes) stay marked "no source";
    they are inputs to the design of the CFD validation.

Not ruled, because the close-out did not read them again: the trailing lines of two foils in
line (`walree1999` §2.5; 19.12, 19.14); the MiniPOC elevators that are "not settled" (19.16,
19.31); the questions of identity and format of a project document (19.14, 19.31); the flow
more than 90 degrees from a part, and the check of 19.29 that `advance` does not make (19.28,
19.29, 19.34 "What differs"; the speed line of ruling 6 does not see an attitude); the free
wake with no forward motion or in a reverse (19.31). `Jacobian.health` does not hold the line
of the engine itself (the fp32 line), as the other results do: a gap older than this
branch, found by the review of the close-out. Two faults
in the corpus copy of `fossen2011` (Eq. 4.6 row 4, Eq. 2.18; 19.32) wait for Denis: the corpus
is not written by this project.

**Built on the branch `stage2-closeout`.**

- *Record items 14 and 15 made again* (8b96895): the runs with a joint that moves changed with
  the wake start of 19.34 ("boat sway heave flap": moment error 5.36e-6 to 5.42e-6, band
  1e-4), and the step times now show the lean poses of 19.34 (page section 14e, the ring wake
  at 6 m/s: boat 1.407 to 1.113 ms, MiniPOC 2.366 to 1.843 ms; page section 15e, the default
  free wake: boat 1.97 to 1.67 ms, MiniPOC 3.87 to 3.36 ms).
- *Record item 16, the swept wing of Weber and Brebner* (1c46ed9; no band). A flat wing with
  45 degrees of sweep (span 2.489 m, span over chord 5, `wings.rectangular`, N x M = 8 x 32 and
  16 x 64) against Table 4B of Weber and Brebner at 2.1, 4.2, 6.3, 8.4 and 10.5 degrees. The
  numbers are the tables in the code of FLOWUnsteady (`examples/wing/wing_postprocessing.jl`,
  MIT licence; copied to `tests/validation/data/weber_brebner.json`), not values read from a
  figure, and they were not checked against the report R&M 2882; 19.4 and 19.7 said "figure
  values". The lift differs by -3.44 %, -1.92 %, -0.13 %, +1.95 % and +3.63 % (8 x 32); the
  finer mesh moves it by 0.07 % or less. The cause of the trend with the incidence is not
  examined (the lattice is a thin flat surface; the wing of the test has a section of 12 %
  thickness). The drag of the test has form drag: it is shown beside our induced drag with no
  percent. The section lift at 4.2 degrees (16 x 64) is within -5.5 % to +4.0 % at eight of
  nine stations and -20.9 % at 0.949 of the half span.
- *A health line for a speed outside the range of the mesh plan* (969097b), in `advance` only:
  "the speed ... is outside the speed range of the mesh plan (... to ... m/s); the mesh gates
  checked the step ratio of the lattice (U dt / trailing ring chord) for this range only". The
  low end of the range also gives the size of the wake buffer of the GPU engine; a full
  buffer has its own line. The step is made; the two ends of the range give no line; the cost is 0.24 us for each step.
  `captive`, `prescribed` and the trim do not give it (there the user sets the speed, and the
  health of stored runs that stop or go back would change). The lost flight of 19.34 gets it
  from step 455 (13.5 m/s).
- *The no-core state* (8f4d0fe): the 17 strict expected failures are deleted (15 in the
  default tier, 2 in the validation tier); the four guard twins stay; one new guard holds the
  march "boat short wake" (force 1.697e-3, moment 1.663e-3 of the largest part force and
  moment, limits 5.1e-3 and 4.98e-3). The line of `junction_without_core` was missing in
  `linearize` (and so in `linear_model`): added. `captive`, `prescribed`, the trim and
  `advance` had it. Tests of the no-core state that pass on other craft stay. After this the
  default tier has 1 strict expected failure (the rank check; none after ruling 8) and the
  validation tier 2 (the two limits of ruling 3 and 4).
- *Texts*: the four lines of 2d7e3c7 (the tandem data; the heading of 19.34; "+10.0 %" and the
  march lengths of the pitch rate column in the results of 19.32). The "841 steps" of the
  results of 19.32 is printed again by `tests/sim/test_trim.py -s` on 2026-11-27.

**Probe 1: the change of the elevator load with sway, against the mesh** (scripts `p1_*.py`,
tables `p1_tables.log`). The reference boat at 6 m/s at its trim (pitch 1.0756 deg, rake
-0.0114 rad); each case is a new march of 400 steps (4 wake lengths are 316 to 322 steps), the
mean of the last 20 steps; the GPU engine. "x k" multiplies `least_strips` of each lifting
part by k (the spanwise strips only; 160, 320, 640, 1280 rings). The elevator load at no sway
is 72.84 N. The change of the vertical force of the elevator with a sway of 0.5 m/s:

| Mesh | Free wake on (the default) | Free wake off (`free_wake_m=None`) |
|---|---|---|
| x 1 | +6.137 N | +3.971 N |
| x 2 | +6.711 N | +7.333 N |
| x 4 | +6.449 N | +6.658 N |
| x 8 | +6.457 N | +6.543 N |

The spread over x 1 to x 4 is 0.575 N (0.79 % of the elevator load) with the default and
3.36 N (4.5 % of the 74.29 N of that case) with the free wake off; the captive solve of stage
2a gave 6.3 N (8.7 % of 72.84 N). The
other changes since stage 2a (the march, the mesh rule, the junction rules, the wake cut) are
not separated. The fp64 reference gives 6.13645 N against 6.13660 N of the GPU engine at x 1.
The change is even in the sway within 1.3e-4 N. It does not go to a limit with the mesh: over
seven meshes (x 1 to x 8) it lies between 6.08 and 6.81 N with no trend. With only the aft
T-foil made finer it goes to a limit (6.30, 6.05, 6.01, 5.99, 5.97 N); with only the front
T-foil made finer it scatters (6.14 to 7.48 N): the scatter that is left goes with the strip
count of the front T-foil; what in the front T-foil makes it is not examined. With only the
front foil made finer the change lies between 4.69 and 11.64 N, and with only the front strut
between 2.26 and 5.51 N: more than with the two together; a difference of the strips of the
two parts at their junction may be in these two runs (not examined). The change of
the vertical force of the whole craft does not go to a limit either (1.36 to 3.17 N; the part
of the front foil lies between -4.47 and -2.85 N). Near 0.5 m/s the curve against the sway
has a wave: the largest distance from a cubic on 0.40 to 0.60 m/s is 0.16 N at x 1, 0.17 N at
x 2 and 0.004 N at x 4 (1.64 N at x 1 with the free wake off).

**Probe 2: the ratio of the rank check of the trim** (script `p2_rank.py`). The ratio is the
smallest singular value over the largest of the scaled matrix of stage 1, as
`_require_rank` of `sim/trim.py` gets it. For a sound case the table gives the smallest ratio
over the calls of stage 1 (at the guess, at each iteration, at the solution); for a deficient
case the ratio at the guess, where stage 1 stops.

| Case | GPU engine (fp32) | Reference (fp64) | Kind |
|---|---|---|---|
| Boat at 6, 4 and 10 m/s (pitch, rake) | 0.2134, 0.2151, 0.2040 | the same to 4 digits | sound |
| Boat (pitch, one flap) | 0.04463 | 0.04463 | sound in the two solved rows |
| MiniPOC at 6 m/s with its ties | 0.1324 | 0.1324 | sound |
| Kitefoil at 4 m/s | 0.05629 | 0.05629 | sound |
| Boat, the two flaps free | 1.5675e-6 | 6.61e-15 | deficient |
| MiniPOC, the two rakes free, no tie | 6.9433e-7 | 2.5539e-9 | deficient |
| MiniPOC, the two flaps free, no tie | 3.3771e-8 | 3.4416e-10 | deficient |

A tolerance above 1.57e-6 and below 0.0446 separates the two groups on the two engines (4.5
decades on fp32, 7.2 on fp64). The tolerance of today (1e-9) finds no deficient case on fp32
and misses one on fp64 (the MiniPOC with the two rakes free). The GPU ratios are the same to
10 digits in new runs. Not covered: deficient cases that are not a mirror pair; cases near
deficient between the two groups; the fall-back Jacobian of stage 2 of the trim, which has no
rank check. Denis chose 1e-4 (ruling 8): 1.8 decades above the largest deficient ratio on
fp32 and 2.6 decades below the smallest sound ratio.

### 19.36 The force balance: section drag, pod and junction drag, the thrust curve (2026-11-27; approved by Denis on 2026-11-27)

*The first of the two designs of stage 3 (section 14). It replaces the drag and pod text of
9.6 and 9.7 and the thrust stand-in of 19.32 and 19.34. The lift stays that of the lattice.*

**Decisions of Denis (2026-11-27).** Stage 3 is two designs, and the force balance is the
first ("ok force balance"). The section data come from NeuralFoil tables made offline from the
sections of the craft, with two transition settings; the formulas of `walree1999` serve for
the terms with no table and as a check; tables from 2-D RANS replace them when the CFD
pipeline exists ("yes acceptable"). He approved this section with one "ok": with it, the copy
of the propeller curve file of the MiniPOC from `fcs-sandbox2`, and the MiniPOC records that
move when the MiniPOC gets its curve. The calls of the writer that he read with it: the
default setting "tripped"; the section drag in the two engines; no propeller term in a
captive case; the MiniPOC shafts tied in a trim with three rows.

**Intent.** The craft has a real drag and a real thrust. The trim finds the shaft speed that
holds the speed, the flight has a speed that answers the throttle, and the thrust line gives
its moment. The drag is given with its uncertainty: at the Reynolds numbers of these craft
(2.5e5 to 6.1e5 at 6 m/s) the state of the boundary layer is not known, and it changes the
section drag by a factor of 1.5 to 1.9.

**What exists.** The lattice gives the induced drag only (README: "No viscous effect"). The
thrust is a stand-in: `trim.thrust_needed_n`, given back as a constant force by
`sim.thrust_of` with no moment. `hs.Propeller` (shaft speed signal, diameter, position, axis)
and `hs.Shaft` (time constant, limits) are records; the shaft speed is a state of `advance`
with no effect. `hs.Pod` has a loft that gives buoyancy only. `hs.Config` has a density and no
viscosity. The engines return the part wrenches and the strip forces; no circulation of a
strip, no load on a pod or a propeller. The MiniPOC importer left out the thrust curve of its
propellers (import note). No section table and no validation data of a drag are in this
repository.

**Corrections to 9.6 and 9.7.** Section 9.6 misreads three sources. (1) The "17 %" slope loss
of `walree1999` §2.6 is `f_alpha = 0.83` of a curve that the source itself finds too low; with
the thickness factor of eq. 2.82 the source finds a slope near 2 pi at full scale. The "25 to
50 %" is a loss of section lift of one section at a Reynolds number of 5e5, from slope,
zero-lift angle and flap together. (2) `godo2023` §3.1 compares tables from XFOIL and from 2-D
RANS inside a lifting line; NeuralFoil is `sharpe2025`, and its accuracy is given against
XFOIL only. (3) `kramer2018` has no measured data (a lifting line against RANS, the Reynolds
number is not stated), so it is not an exit check of a drag. The lift feedback of 9.6 is not
in this design: it is the second design of stage 3. The side force, the moment and the added
mass of a pod (9.7) are not in this design.

**What the probe measured** (scratch `~/claude-scratch/2026-11-27/stage3-probe/`, script
`profile_drag_probe.py`; NeuralFoil 0.3.3, model "xlarge", under Python 3.14; each craft at
its trim of 19.32 at 6 m/s, GPU engine; the lift coefficient of a strip from its force, a
short cut of the probe; one section for each part; viscosity 1.189e-6 m2/s):

| | Reference boat | MiniPOC |
|---|---|---|
| Thrust needed today (the lattice only) | 13.1 N | 7.8 N |
| Section drag, free transition (`n_crit` 9) | 25.6 N | 47.7 N |
| Section drag, tripped at 5 % of the chord | 49.4 N | 70.0 N |
| The formula of `walree1999` eq. 2.77 with the ITTC 57 line (turbulent) | 49.1 N | 70.3 N |
| Tripped over free | 1.93 | 1.47 |
| Smallest confidence that NeuralFoil gives for a table (free; tripped) | 0.96; 0.91 | 0.04; 0.22 (the 18 % sections of the struts and rudders); 0.94; 0.86 (front foil) |

- The tripped tables and the formula agree within 3 % on each part of the two craft. They are
  two sources (a fit of XFOIL; a fit of the section data of Abbott and Von Doenhoff). So the
  uncertainty is the state of the boundary layer, not the tool.
- At a Reynolds number of 2.6e5 (the MiniPOC elevators) the free and the tripped drag are the
  same within 4 %: the free table has the high drag of a laminar bubble there.
- NeuralFoil gives a confidence of 0.04 to 0.23 for the strut and rudder sections of the
  MiniPOC. The cause is not examined. Their tripped drag is within 3 % of the formula.
- One pod of the MiniPOC by eq. 2.116: 4.97 N (wetted area 0.0595 m2, length 0.377 m,
  diameter over length 0.146, ITTC 57). A T junction by eq. 2.114 (hand calculation with the
  mean chords): 2.1 N at a front strut and 1.5 N at a rudder of the MiniPOC, 0.5 N and 0.3 N
  on the boat.
- The thrust curve of the MiniPOC (`minipoc_propeller_cfd_curves.csv` of `fcs-sandbox2`: 13
  points of `J`, `K_T`, `10 K_Q`, from 0.2 to 1.6; who made the CFD is not stated). A cubic in
  `J` fits `K_T` to 0.19 % and `K_Q` to 0.93 % of their largest value; a quadratic to 1.02 %
  and 3.06 %.
- With the induced drag, the section drag and the two pods (no junction term), the two
  propellers hold 6 m/s at 51.9 rev/s (free: 65.4 N, `J` 1.16, 2 x 285 W at the shafts) and at
  55.3 rev/s (tripped: 87.7 N, `J` 1.09, 2 x 389 W). The limit of the shafts is 120 rev/s and
  the best efficiency of the curve is at `J` 1.2. The numbers of the drag and of the
  propeller come from two sources that do not know each other; they fit.
- A host form of the section drag in NumPy (82 strips, a table with three axes) costs 98 us
  for each step (p50, quiet machine). A kernel in the step graph of the GPU engine costs one
  launch more; the solve of today is 0.339 ms for 53 launches, so about 0.01 ms (an estimate,
  not measured).
- The propellers of the MiniPOC are at x -0.188, y 0.249, z 0.425 m, diameter 0.1 m. The
  elevators are at x -0.72 to -0.76, y 0.237 to 0.526, z 0.414 m. So each jet meets the inner
  0.06 m of an elevator of 0.29 m. With 44 N for each propeller, the momentum theory gives a
  jet 14 % faster than the craft (a hand calculation). This design does not model the jet.

**Approaches** (the section drag):

- A. Formulas only (`walree1999` eq. 2.77 to 2.81). No data file. It gives the turbulent case
  only. The rise of the drag with the lift (eq. 2.80) needs the lift coefficient of least drag
  and a constant `k` that the source gives for full scale only. Not taken as the model; used
  as a check and for the pods and junctions.
- B (taken). A table of the drag coefficient against the lift coefficient, the Reynolds
  number and the flap angle for each section, read with the lift coefficient that the strip
  has in the lattice (`alvarez2024a` §II.D.3: "the most accurate results are obtained through
  the local lift coefficient"). The lattice is not changed.
- C. A table read with an incidence, and the lift of the table fed back into the solve. It is
  the second design. It costs one more solve for each iteration (0.35 ms) and no source gives
  it for a time march with a free body.

Where B is computed: in the two engines (taken), or on the host from the circulation of the
strips. The host form is one piece of code for the two engines and costs 0.10 ms for each step
(measured above); the engine form costs about 0.01 ms (estimate) and is written two times
(NumPy fp64, Warp fp32). The MiniPOC step is above its 4 ms today, so the engine form is
taken. The plan measures its cost first; it is written into the results.

**The fluid.** The viscous record of the config (below) holds the kinematic viscosity,
default `1.189e-6 m2/s`: standard sea water at 15 deg C (`ittc2024`, the example of §3.3.1).
It is a field of that record and not of `hs.Config` itself, so a config with no viscous record
keeps its identity of today. The density stays 1025.0 kg/m3 (the same source gives 1026.02;
not changed here).

**The section tables.**

- One table for each section shape of a part. A table holds, for each transition setting
  (free: `n_crit` 9; tripped: transition forced at 5 % of the chord on the two sides), each
  flap angle, each Reynolds number and each incidence: the lift, drag and moment coefficients
  and the confidence of the tool. It also holds the identity of the section (from its
  coordinates), the hinge place, the tool, its version and its settings. The incidence axis
  and the lift and moment values are kept for the second design.
- A script outside `src` makes the tables with NeuralFoil. NeuralFoil is a dependency of that
  script only (a pixi feature, as `crosscheck` is): `src` keeps NumPy and Warp only. The
  tables are files of the craft folder and of the test data; they are tracked.
- The axes cover at least the speed range of the mesh plan (with the chords of the part) and
  the limits of the flap servo; the script takes a wider speed range when a case needs it (the
  kitefoil tables go to 10 m/s for record 10; a captive solve has no speed gate). A flap axis
  exists only for a section with a flap; the flap is a turn of the aft part of the base shape
  about the hinge. The exact grids are the plan's call.
- At build, each table gives for each setting, flap angle and Reynolds number the drag against
  the lift on the branch between the least and the largest lift coefficient of the incidence
  sweep. The reading is linear in the lift coefficient, in the logarithm of the Reynolds
  number and in the flap angle. A value outside an axis takes the end value and gives a health
  line. Nothing is extrapolated (a table that was extrapolated ended a flight of
  `fcs-sandbox2` in 0.41 s).
- A strip between two sections with different shapes takes the two drag values and mixes them
  by its place along the span, as the surface is ruled between the sections.
- The build refuses a table whose section identity or hinge place is not that of the part, and
  a part with no table when the viscous record is on. The message says how to make the table.
- The 5 % of the tripped setting: `walree1999` §2.6 fixes the transition at 1 % of the chord
  in XFOIL "to mimic stimulated flow"; `hydrosandbox2` measured that the confidence of
  NeuralFoil falls below 5 % (0.97 at 0.05, 0.88 at 0.02, 0.47 at 0.00) and that `n_crit`
  below 0.25 gives wrong values. So 5 % is the lowest place that the tool supports: a call of
  this design.

**The section drag of a strip** (each flow step and each captive solve, in the two engines):

1. `V`: the velocity of the water relative to the strip at its point (below): the same onset
   that the engine has there (body motion, joint motion, gust), with no induced velocity.
2. `Gamma`: the circulation that the strip sheds (that of its last ring).
3. `c_l = 2 Gamma / (|V| c)` (`alvarez2024a` §II.D.3), positive toward the upper side of the
   section. `c` is the chord of the strip. `Re = |V| c / nu`.
4. `c_d` from the table at `c_l`, `Re` and the flap angle of the strip.
5. `dF = 1/2 rho |V|^2 c w c_d V / |V|`, with `w` the width of the strip: the planform area
   (`walree1999` §2.6), along the relative flow (`savinoa_unknown` eq. 1.36).
6. The force acts at the quarter chord of the strip at the middle of its width.

The lattice gives the induced drag and no other drag, so nothing is counted two times. The
section drag is quasi-steady (9.8).

No source for: the use of the onset speed and direction in place of the local velocity with
the induced part (`alvarez2024a` writes `U_inf`; `savinoa_unknown` writes the local velocity;
the two differ by the induced angle); the point where the force acts; a strip with sweep or a
flow along the span (the full speed is used); the drag of a flap in an unsteady motion. Each
is a call of this design.

**The stall line.** When the lift coefficient of a strip is outside the branch of its table,
the result gets a health line: the part, the strips, the value, the limit, and the words that
the lift of the lattice has no stall. It is the line that 19.29 and ruling 6 of 19.35 left
for the tables. A march puts the steps of one run in one line, as the chord check does. The
drag of such a strip is the end value of the table.

**Junction drag** (`walree1999` eq. 2.114; its source is `hoerner1965` chapter VIII eq. 13).
At each junction of a strut with a foil or with a strut that the mesh has welded:
`D = 1/2 rho |V|^2 t^2 (17 (t/c)^2 - 0.05)`, with `t` and `t/c` of the strut at the junction
and `V` the onset at the junction point, along `V`, at that point. The force goes to the
strut.

- The data of the source are wind tunnel data of aircraft junctions with no fairing. A
  fairing can take the term down to a tenth (`hoerner1965`, the same chapter). No vessel
  gives its fairing: the term has no fairing factor.
- The formula is negative below `t/c = 0.054`. For such a strut the term is zero and the
  build says so (a call of this design; no saved craft has such a strut).
- Not used: the growth with the lift squared that `hoerner1965` names with no formula; the
  loss of lift of eq. 2.115 (the second design); the strut-hull form eq. 2.113 (no hull).

**Pod drag** (`walree1999` eq. 2.116; its source is `hoerner1965` eq. 28):
`C_D = C_F (1 + 1.5 (d/l)^1.5 + 7 (d/l)^3)` on the wetted area, with `l` the length, `d` the
largest diameter, the wetted area from the stations of the pod, and the Reynolds number of
the length. `C_F` is the ITTC 57 line for the tripped setting and the Prandtl-Schlichting
transition line for the free setting (the lines of `walree1999` §2.7; 0.00409 and 0.00321 for
a pod of the MiniPOC). The force is along the onset at the centre of the volume of the pod,
and acts there. It is the drag of an axial flow: there is no cross-flow term. The blunt pod of
eq. 2.117 and the effect of a pod on the foil (eq. 2.118, below 0.5 % by the source) are not
used.

**The propeller.**

- `hs.Propeller` gets an open-water record: the coefficients of `K_T` and `K_Q` as cubics in
  `J` (`lewandowski2004` gives them as cubic functions of `J`), the range of `J` of the data,
  and a wake fraction `w` (default 0).
- `U_a = (1 - w)` times the component along the shaft axis of the velocity of the hub against
  the water (`faltinsen2005` §2.10.3). `J = U_a / (n D)`, `T = rho n^2 D^4 K_T`,
  `Q = rho n^2 D^5 K_Q`, `P = 2 pi n Q` (`walree1999` eq. 2.96 and 2.97), with `n` the shaft
  speed of the state in rev/s.
- The force `T` is along the shaft axis at the hub, in the frame of the propeller; its moment
  about the body origin is that of this force (eq. 2.98 written for any axis). The thrust
  deduction is 0: no source gives a value for a pod under a foil.
- Outside the range of `J` the coefficients keep their end value and the result gets a health
  line. With `n = 0` the thrust is zero: the drag of a stopped propeller is not modelled, and
  the line says so. A shaft that turns backward is outside the range.
- The torque and the power are outputs. The torque is not applied to the craft: the
  definition has no direction of rotation, and the two propellers of the MiniPOC may cancel.
  It is an open item.
- The shaft stays the first-order lag with limits of 19.34. No ramp limit and no power limit.
- The MiniPOC gets its curve: the file is copied from `fcs-sandbox2` into
  `vessels/minipoc/assets/` with its SHA-256 in `SOURCES.md`, the importer reads it, and the
  import note loses its line. Denis approved this copy on 2026-11-27.

**Where the terms enter.** One function of the simulator gives the wrench of the junctions
and the pods from the body velocity and the joint angles, and one gives the wrench of the
propellers from the body velocity, the joint angles and the shaft speeds. The engines give the
section drag of each strip in a field of its own beside the flow force (`EngineStep` has one
part wrench today): the flow wrench stays that of the lattice.

- A captive and a prescribed result get the section drag, the junction drag and the pod drag
  when the viscous record is on. They have no propeller term and no line for it: a captive
  case is a towed craft and has no shaft speed. Its total is the sum of these flow loads, with
  no weight and no buoyancy, as today.
- The trim adds the three drag terms and the propeller term to its rows in its two stages
  (`TrimProblem.point` and `settle` get the shaft speeds). `linearize` adds them to each of
  its differences and gets a column for each shaft command; this is new code in `linearize`.
- `advance` adds all of them to the wrench of the step. The terms are explicit: they use the
  state at the start of the step. `measure_inertia` takes the lattice wrench only, so the
  matrices `K` and `Ma` of 19.34 do not change.
- A state made from a trim starts with the shaft speeds of the trim, and `sim.command(trim)`
  gives the shaft commands of the trim (today a state starts with shaft speeds of 0).
- The load of a joint (19.34) takes the section drag, the junction drag and the pod drag of
  its parts into its flow part.
- With no viscous record and no open-water record, each result of stage 2 is the same as
  today, bit for bit on the reference, with the same identity. This holds for the boat and
  the kitefoil. The MiniPOC gets its open-water record, so its vessel identity changes and
  each of its trims solves a shaft speed and has the moment of the thrust line: its records
  that come from a trim move, and they are declared again.

**The config.** `hs.Config` gets an optional viscous record: the tables, the transition
setting (`"tripped"` or `"free"`) and the viscosity. With the record, the section drag, the
junction drag and the pod drag are all on. The record holds the tables as loaded data, each
with the identity of its section; a reader makes it from the table files of a craft folder.
The config does not know the vessel: the tables are matched to the parts by the section
identity when the simulator is built. The document of the config holds, for each table, its
hash, its section identity and its tool settings, not its arrays; so the record is in the
identity of the config. The default of the setting is `"tripped"`: a call of this design, for
Denis to check. *Closed by 19.37 (2026-12-08):* Denis kept `"tripped"` (decision D2 of the lift
corrections design); the lift tables use the same setting.
The reasons: a craft at sea has no clean laminar flow; the free tables gave 12 to 40 % too
little total drag on a T-foil in a tank at 5.5e5 (`patterson2022`, with XFOIL tables); the
free tables of `hydrosandbox2` gave 0.58 to 0.76 of the friction of the RANS of
`ocanablanco2017` and the tripped ones 1.20 to 1.27. A result names its setting.

**The trim.** For a vessel that has a propeller with an open-water record, the straight
motion has three solved rows: `rows.force_x`, `rows.force_z` and `rows.moment_y`. For any
other vessel it has the two rows of today. With three rows:

- Each shaft command of such a propeller is a candidate unknown, after the servo commands. A
  tie takes shaft commands (it refuses them today), and a pin on one has the role of a pin
  (today "no effect").
- The count rule of 19.32 stays: the free unknowns are as many as the solved rows, or the trim
  is refused (`IllPosedTrim`). So the MiniPOC with the speed pinned needs its two shafts tied
  or one of them pinned: the unknowns are then the pitch, one servo command and one shaft
  command. With the shaft commands pinned and the surge free, the trim finds the speed.
- The tolerance of the row is that of a force (1e-5 of the weight). The step of the
  differences for a shaft command is the plan's call.
- `trim.thrust_needed_n` and `sim.thrust_of` stay for a vessel with two rows; the thrust
  needed then has the viscous drag in it when the record is on. For a vessel with three rows
  `sim.thrust_of` gives no force.

**`linearize` and the linear model.** A shaft command gets a column in the Jacobian and in
`B`: the shaft speed replaces its command, as a servo angle does. The surge row has the slope
of the drag and of the thrust with the speed.

**Outputs.** A step and a captive result give, by part: the flow wrench (as today), the
viscous wrench, and the section drag of each strip; for a pod its drag wrench; for a
propeller its thrust, torque, power, advance ratio and wrench; the junction drag with the
strut. The total wrench is the sum. `PartLoads.part` is a lifting part today: the result
types get wider for a pod and a propeller. The names are the plan's call.

**Health lines** (all through `out.health`, the run goes on): the stall line; a Reynolds
number or a flap angle outside a table; `J` outside the curve; a stopped propeller; at build,
a table whose confidence is below 0.5 on its branch (a call of this design: the tool's own
number, not an error bound).

**Tests and records** (bands are proposals; Denis approves them with the plan):

1. A rectangular wing with a table of one constant value: the section drag is
   `1/2 rho U^2 S c_d` along the flow, to rounding; with a yaw rate each strip has its own
   speed.
2. The reading of a table: at its nodes, between them, at the ends (end value and line); a
   table of another section is refused.
3. The two engines give the same section drag at the same state (within the fp32 of the
   circulation).
4. The tripped tables of the saved craft against eq. 2.77 at zero lift: within 10 % (measured
   in the probe at the trim: 3 %).
5. The propeller: the fit against the 13 points (0.19 % and 0.93 %); the thrust and the torque
   at three points of the file; `J` outside the range.
6. The trim with three rows on the MiniPOC and on a test boat with a propeller: the row
   `force_x` is inside its tolerance, the shaft speed is inside its limits, and the trim with
   the shaft pinned at that value and the surge free gives the speed back. The values go in
   the record, for the two settings.
7. A release of 2 s holds the trim with the real thrust (the bands of 19.34: 0.001 m/s).
8. A kick of the surge against the linear model, as test 9 of 19.34.
9. With no viscous record and no open-water record the results of stage 2 are not changed.
10. Record, no band: the kitefoil at 4 m/s against the deep end of the tank data of
    `martinezbarbera2025` (tables B1 to B3: the whole assembly, Reynolds number 2.9e5, in the
    transition regime), with the two settings; and at 10 m/s against the drag of the RANS of
    `ocanablanco2017` (0.02594 at cruise, friction 0.01583, read from figures). The lift of
    these records is that of the lattice. The values of the papers are typed into
    `tests/validation/data/` with their source lines.
11. The step time of the MiniPOC and of the boat with all terms on, with craft, speed, flow
    state and machine load.

**Not in this design.** The lift corrections and the lift past stall (the second design). The
side force, the moment and the added mass of a pod. The jet of a propeller on the parts behind
it. The torque of a shaft on the craft, a ramp or a power limit of a shaft, a stopped or
reversed propeller. Spray, wave drag of a strut and ventilation (they need the free surface,
stage 5). Roughness (eq. 2.79). Tables from RANS or from measured data: the engine reads
them with no change when they exist.

**What must not happen.** A factor that scales the drag with no name in the config. A table
read outside its axes. A result of stage 2 that changes with the new records off. A band that
is tuned to pass.

**Limits and open items.**

- The drag is known within the two settings only: a factor 1.47 (MiniPOC) to 1.93 (boat) on
  the section drag. No data in the corpus say which is right for these craft; a measured
  thrust or shaft power of the real MiniPOC at a known speed would.
- The lift is that of the lattice. The drag is read at the lift coefficient of the lattice,
  which is too high where a flap or the camber gives the lift (an estimate of 20 to 45 % for
  a flap from the factors of `walree1999` for another section). The effect on the drag is of
  the second order near the least drag and is not measured. *Amended by 19.37 (2026-12-08):*
  with the tables on, the lift now has the lift factors (part A, the default `lift="factors"`),
  and the drag is read at the corrected lift coefficient. `lift="lattice"` gives the lift of
  this text.
- The jet of each MiniPOC propeller meets the inner fifth of an elevator. It changes the load
  of the aft foil, which is the main interest of Denis. Sources for a later model:
  `molland2007` (a rudder in a propeller race), `alvarez2024a` (a propeller wake on a lattice
  wing).
- The junction formula is for aircraft junctions with no fairing; the pod formula is for an
  axial flow.
- NeuralFoil has a low confidence for the 18 % sections of the MiniPOC (cause not examined).
- The thrust curve of the MiniPOC is CFD of an unknown hand; the wake fraction and the thrust
  deduction are 0.
- The struts are wet over their full span (unbounded water), so their drag is that of the
  full span.
- The kitefoil record compares at a Reynolds number in the transition regime; its authors
  give the same warning.

**Results of 19.36 (2026-11-28).** Built on branch `force-balance-design` (the commits after the
design commit 27aa3d3): the plan 6e9fc48; the section tables 011d49b (fix d4b14a7); the viscous
record of the config 8c375c2 (fix 51e3b58); the section drag in the reference engine d3647c2
and in the GPU engine 487b412; the junction and pod drag ffcf4b3; the open-water record 1deff7d;
the viscous results ac009aa (fix 78b47b2); the trim with the row `force_x` 3531740 (fix
1c0d571); `linearize` 47a261a; `advance` 1a472ef; the data of the MiniPOC and of the kitefoil
a1bd7cd and 35f9e46; the records, the record page and this text in the commit of Task 12.

Words of this block. "The plan" is `docs/superpowers/plans/2026-11-27-force-balance.md`; "Task
N" is a task of the plan. "The coordinator" is the agent that ran the plan. A "ruling" (F0 to
F14) is a decision of the coordinator where the design is silent or where two texts disagree.
Rulings F10 to F14 decide the open choices of the final review of the branch (the fix wave of
2026-11-28; its report is `fix-wave-report.md` in the folder of the ledger).
"Item N" is the record item N of `docs/validation/stage2a.md` (made by
`scripts/validate_stage2a.py`). The ledger and the task reports are in
`.superpowers/sdd/2026-11-27-force-balance/` (not tracked); the probes of Task 12 are in
`~/claude-scratch/2026-11-27/force-balance/task12/` (not in the repository). "Pinned" means that
a test of the repository asserts the value; "measured again" means that Task 12 measured it again
with a probe or with the output of the test (the log is named).

The suites. Task 12: `pixi run pytest -q` ran on the tree of 4017579 (after fix round 2 of the
review of Task 12, the last code change of Task 12): 1844 passed, 1 skipped, 167 deselected in
366.0 s; `pixi run typecheck` 0 errors; `pixi run lint` clean. `pixi run test-validation` ran on
the tree of 3734c8b, the first commit of Task 12: 160 passed, 2 xfailed (the two strict expected
failures of `tests/validation/test_free_wake_craft.py`, from before), 1213 deselected in 2954.8
s. The two fixes after 3734c8b changed tests and texts only; the record test that they changed,
`tests/validation/test_force_balance.py`, has no slow marker, so the default tier of 4017579 ran
it. Logs in `~/claude-scratch/2026-11-27/force-balance/task12/` (`default3.log`,
`validation.log`). The fix wave (measured, logs in
`~/claude-scratch/2026-11-27/force-balance/fix-wave/`): `pixi run test-validation` ran on the tree
of 8e9c94e (the code of the fix wave; the commit after it changes texts, the record of item 19,
the record page and the filter of the build notes of the page only): 160 passed, 2 xfailed (the
same two), 1232 deselected in 3103.1 s (`validation.log`). `pixi run pytest -q` ran on the final
tree of the fix wave: 1858 passed, 1 skipped, 167 deselected in 561.6 s (`default_final.log`);
`pixi run typecheck` 0 errors; `pixi run lint` clean; no warning in the two logs.

*The tests 1 to 11.* "Holds" means the band of the test is met. No band was tuned; no strict
expected failure was added.

| Test | Band | Measured | File and test; source of the number | Result |
|---|---|---|---|---|
| 1. Rectangular wing, a table of one value; a yaw rate | to rounding | the part wrench equals `1/2 rho \|V\|^2 c w c_d` along `-V` within 1e-12; each strip speed equals `\|v + omega x r\|` within 1e-14 | `tests/solver/test_section_drag.py::test_the_drag_of_a_rectangular_wing`, `::test_each_strip_has_its_own_speed_in_a_yaw_rate`; pinned (the tolerance of the test) | holds |
| 2. The reading of a table; a table of another section | exact at the nodes; end value and line | at the nodes, between them and at the ends as the rule; a table of another section or hinge is refused (`MissingKeys`) | `tests/solver/test_drag_tables.py::test_read_drag_at_nodes_and_between`, `::test_read_drag_takes_the_end_value_outside`; `tests/sim/test_viscous_build.py`; pinned | holds |
| 3. The two engines, the same state | 2e-4 of the largest value of each array (a call of the plan) | 1.17e-6 (the lift coefficient of a strip, march of 50 steps); section drag 2.4e-7 | `tests/solver/device/test_drag.py::test_the_two_engines_give_the_same_section_drag`; measured again (`probe_engines.log`; Task 4 gave 1.2e-6) | holds |
| 4. Tripped tables against `walree1999` eq. 2.77 at zero lift | 10 % | each strip at the reference speed of its craft: boat -2.1 % to +2.7 % (6 m/s), MiniPOC -3.9 % to +5.1 % (6 m/s), kitefoil -5.5 % to -3.6 % (4 m/s) | `tests/sim/test_viscous_results.py::test_the_tripped_tables_against_the_formula_at_zero_lift[boat, minipoc, kitefoil]` (the three craft since Fix 1 of Task 12; the ranges pinned within 0.1 %) | holds |
| 5. The propeller: fit, the thrust and the torque at three points of the file, `J` outside | fit 0.25 % and 1.0 %; 0.5 % (thrust) and 1 % (torque) at a point | fit 0.1852 % of the largest `K_T`, 0.9301 % of `K_Q`; at 60 rev/s against the file: `J` 1.0 thrust +0.13 %, torque -0.75 %; `J` 1.10 +0.08 %, -0.34 %; `J` 1.15 +0.05 %, -0.05 % (1.10 and 1.15: the points of the file nearest the `J` of the two MiniPOC trims, a call of Task 12); out of range: end value and one line | `tests/vessels/test_minipoc.py::test_the_open_water_record_of_the_minipoc` (measured again, `probe_release_kick.log`); `tests/sim/test_propulsion.py::test_thrust_and_torque_at_three_points_of_the_file` (Fix 1 of Task 12), `::test_thrust_torque_and_power_at_one_point`, `::test_j_outside_the_range_keeps_the_end_value_and_gives_a_line` | holds at the three chosen points (ruling F9); the per-point band fails at `J` 0.4 (torque +1.12 %), 1.3 (torque +1.01 %), 1.4 (torque +1.43 %), 1.5 (thrust -2.10 %) and 1.6 (thrust -1.67 %) |
| 6. The trim of three rows; the shaft pinned and the surge free | row `force_x` 1e-5 of the weight; shaft inside its limits; speed back 1e-3 m/s | the tables below; speed back 5.999998 to 6.000002 m/s on the two craft and the two settings | `tests/sim/test_trim_force_x.py` (pins of the pitch, the rake and the shaft speed: 0.01 deg, 0.02 rev/s); item 17 | holds |
| 7. Release of 2 s with the real thrust | each velocity 0.001 m/s | propelled boat, tripped: 9.0e-6 m/s; MiniPOC, tripped: 2.13e-4 m/s (surge), pitch 0.0026 deg | `tests/sim/test_advance_force_balance.py::test_a_release_holds_the_trim_with_the_real_thrust`, `::test_a_release_of_the_minipoc_holds_its_trim`; measured again (`probe_release_kick.log`) | holds |
| 8. Kick of the surge against the linear model | 2e-3 m/s from 0.5 to 2 s (a call of the plan) | 6.31e-4 m/s at 1.155 s; 2.2e-4 m/s before 0.5 s | `test_advance_force_balance.py::test_a_kick_of_the_surge_against_the_linear_model`; measured again | holds |
| 9. No viscous record and no open-water record: no change | bit for bit; identities | the lattice march of the boat has its pinned SHA-256; the GPU step graph has no launch more; the default config identity `6a33447ef23a8ee0`; the eigenvalues of the boat of today within 1e-4 | `test_section_drag.py::test_no_tables_no_drag_and_the_same_loads`, `tests/solver/device/test_drag.py::test_no_tables_keeps_the_output_of_today`, `tests/sim/test_config.py::test_config_identity_is_the_same_with_no_viscous_record`, `tests/sim/test_linear_model.py::test_the_models_of_today_do_not_change`; pinned | holds |
| 10. The kitefoil against the tank and the RANS | none | the table below | item 18; `tests/validation/test_force_balance.py` checks the record | recorded |
| 11. The step time | none | the table below | item 19 | recorded |

*The trims at 6 m/s* (item 17; GPU engine, the free wake on; each force along body x, so the
lattice term has the lift turned by the pitch and the statics have the weight and the buoyancy
at the pitch; measured; the pitch, the rake and the shaft speed are pinned by
`tests/sim/test_trim_force_x.py`, the other rows are from item 17):

| | Boat, tripped | Boat, free | MiniPOC, tripped | MiniPOC, free |
|---|---|---|---|---|
| Pitch, rake command (deg) | 1.2285, -1.2191 | 1.1587, -0.9599 | -2.7504, 1.9626 | -2.7435, 1.8998 |
| Shaft speed (rev/s) | 60.73 | 54.10 | 56.06 (two, tied) | 52.50 (two, tied) |
| Thrust (N) | 63.91 | 40.16 | 93.71 | 70.29 |
| Section drag (N) | 49.57 | 26.00 | 69.94 | 48.72 |
| Junction drag, pod drag (N) | 0.85, 0 | 0.85, 0 | 5.78, 9.92 | 5.78, 7.78 |
| Lattice, statics: minus the force along x (N) | -0.84, 14.34 | -0.21, 13.52 | 39.61, -31.53 | 39.46, -31.45 |
| `J`, shaft power of each propeller | 0.988, 594 W | 1.109, 357 W | 1.069, 421 W | 1.142, 310 W |

The section drag tripped over free at the trim: 1.907 (boat) and 1.435 (MiniPOC); the probe
of this design gave 1.93 and 1.47. The design text above keeps its probe values; the README now
gives the measured ones.

*The linear model of the MiniPOC* (item 17; `sim.linear_model` at the trim at 6 m/s; measured,
no band; the eigenvalues in 1/s):

| Setting | dT/du of the two propellers | `a(u, u)` | Slow poles | Fast poles |
|---|---|---|---|---|
| No viscous record (shaft 40.48 rev/s) | -25.73 N s/m | -0.546 | -0.743, +0.303, +0.667 | -38.14, -24.07, -20.00, -18.45, -10.39 |
| Tripped (56.06 rev/s) | -33.36 N s/m | -1.017 | -1.464, +0.553, +0.670 | -38.67, -24.22, -20.67, -18.85, -10.44 |
| Free (52.50 rev/s) | -31.31 N s/m | -0.832 | -1.213, +0.489, +0.668 | -38.52, -24.17, -20.53, -18.71, -10.43 |

`dT/du` is a central difference of `propeller_loads` with 0.01 m/s on the surge, the shaft
speeds held. The free MiniPOC has two unstable poles with each setting; with the drag the
second one is larger (+0.553 and +0.489 against +0.303). The cause of this move is not
measured. With no viscous record Task 11 measured the cause of the two real poles: the thrust
falls with the surge and acts 0.425 m below the body origin (a probe outside the repository).
The poles of the row "no viscous record" are also pinned by
`tests/sim/test_linear_model.py::test_the_eigenvalues_of_the_design_table`.

*The kitefoil* (item 18; the reference engine, captive, `free_wake_m=None`; fresh water: 1000
kg/m^3 and 1.0034e-6 m^2/s, not stated by the paper; the coefficients on 0.059 m^2; the drag
"cut" has the mast strips less than 0.698 m above the body origin, the wet length of the tank at
`h_c` 9.5; measured, no band). The rows at 4 m/s and the row at 10 deg (3.5 m/s only):

| alpha (deg) | CL tank | CL ours | CD tank | CD free | CD tripped | CD free, cut | CD tripped, cut |
|---|---|---|---|---|---|---|---|
| -5 | -0.1126 | -0.2285 | 0.0446 | 0.0300 | 0.0497 | 0.0275 | 0.0444 |
| -2.5 | 0.1221 | 0.0048 | 0.0462 | 0.0254 | 0.0460 | 0.0229 | 0.0407 |
| -1.25 | 0.2407 | 0.1209 | 0.0500 | 0.0254 | 0.0462 | 0.0230 | 0.0409 |
| 0 | 0.3708 | 0.2376 | 0.0660 | 0.0269 | 0.0478 | 0.0244 | 0.0425 |
| 1.25 | 0.4791 | 0.3551 | 0.0677 | 0.0298 | 0.0509 | 0.0274 | 0.0456 |
| 2.5 | 0.5954 | 0.4733 | 0.0792 | 0.0343 | 0.0555 | 0.0318 | 0.0502 |
| 5 | 0.8426 | 0.7112 | 0.1081 | 0.0486 | 0.0689 | 0.0461 | 0.0635 |
| 10 (3.5 m/s) | 1.1505 | 1.1906 | 0.2272 | 0.1118 | 0.1258 | 0.1092 | 0.1203 |

Over the 15 rows of the tank the cut drag is 0.37 to 0.62 (free) and 0.53 to 1.00 (tripped) of
the tank drag, and the lift of the lattice is -0.133 to +0.040 from the tank. At 10 m/s and 0
deg (Reynolds number 7.3e5 on 0.0735 m; the RANS states 1e6 and not its fluid): ours 0.0216
(free) and 0.0406 (tripped) with the mast over its full span, 0.0139 and 0.0235 with the mast
cut at the 0.200 m of the RANS mast, against 0.02594 of the RANS (read from its Fig. 14). The
induced drag of the lattice is 0.00366; the Apame line gives 0.00618 and the RANS pressure drag
0.00942. The causes of the differences are not examined. The page of item 18 has all the rows,
the drag of each term and the confidence of the tables.

*The step time* (item 19; each craft at 6 m/s from its settled trim state, the free wake on, the
GPU engine; the p50 of 300 steps, three times; measured). After the fix wave (record item 19 of
`docs/validation/stage2a.json`): one quiet session on 2026-11-28, the 1-minute load average 0.41
to 0.78 with the process of the run in it (5-minute 0.96 to 1.00), GPU at 0 % use before the
run:

| Craft, 6 m/s | Whole `advance` | Flow step | Host part |
|---|---|---|---|
| Boat, stand-in thrust (stage 2) | 2.070 to 2.080 ms | 1.724 to 1.729 ms | 0.346 to 0.351 ms |
| Propelled boat, no viscous record | 2.109 to 2.111 ms | 1.718 to 1.720 ms | 0.391 to 0.391 ms |
| Propelled boat, tripped tables | 2.249 to 2.257 ms | 1.737 to 1.742 ms | 0.511 to 0.515 ms |
| MiniPOC, no open-water record (stage 2) | 4.095 to 4.102 ms | 3.717 to 3.720 ms | 0.378 to 0.382 ms |
| MiniPOC, open-water records, no viscous record | 4.195 to 4.200 ms | 3.727 to 3.731 ms | 0.467 to 0.469 ms |
| MiniPOC, open-water records, tripped tables | 4.483 to 4.489 ms | 3.753 to 3.757 ms | 0.730 to 0.732 ms |

Before the fix wave (Task 12; one quiet session on 2026-11-28, the 1-minute load average 0.65 to
0.85 with the process of the run in it, GPU at 0 % use before the run):

| Craft, 6 m/s | Whole `advance` | Flow step | Host part |
|---|---|---|---|
| Boat, stand-in thrust (stage 2) | 2.076 to 2.084 ms | 1.725 to 1.733 ms | 0.350 to 0.354 ms |
| Propelled boat, no viscous record | 2.131 to 2.136 ms | 1.721 to 1.724 ms | 0.408 to 0.411 ms |
| Propelled boat, tripped tables | 2.332 to 2.341 ms | 1.741 to 1.749 ms | 0.591 to 0.592 ms |
| MiniPOC, no open-water record (stage 2) | 4.100 to 4.103 ms | 3.721 to 3.722 ms | 0.380 to 0.382 ms |
| MiniPOC, open-water records, no viscous record | 4.209 to 4.215 ms | 3.722 to 3.728 ms | 0.486 to 0.487 ms |
| MiniPOC, open-water records, tripped tables | 4.610 to 4.615 ms | 3.748 to 3.753 ms | 0.862 to 0.864 ms |

The craft of stage 2 are at or below the values of 19.34 in the two sessions (boat 2.09 to 2.18
ms, MiniPOC 4.16 to 4.26 ms there). Against them in the session after the fix wave (the medians):
all terms add 0.39 ms to the MiniPOC (0.35 ms in the host part, 0.04 ms in the flow step) and
0.18 ms to the boat (0.17 ms host, 0.01 ms flow); before the fix wave they added 0.51 ms (0.48 ms
host) and 0.26 ms (0.24 ms host). On the MiniPOC the flow step with the tables is 0.028 ms longer
than with the open-water records alone (0.022 ms before; the design estimated 0.01 ms for the
drag kernel; Task 4 measured +0.016 ms on the device step). The host part of `terms_of` was
measured in the fix wave (ruling F14 below); the other parts of the host cost were not measured.
A first session of the fix wave, with the 1-minute load at 0.82 to 2.77 during the run (the
5-minute load 3.4 to 3.8 after the test runs before it), gave the MiniPOC with all terms 4.468 to
4.482 ms: the two sessions agree within 0.03 ms (log `step_time_2.log` and `quiet_runs.log` of the
fix wave, scratch folder `~/claude-scratch/2026-11-27/force-balance/fix-wave/`).

*What differs from the design.*

- F0: the plan was not reviewed by Denis before the run (the agreed workflow); its calls come
  back as these rulings.
- F1: the two probe numbers of Task 7 (-49.4 N, -25.6 N) are a comparison, not a band; the build
  gives -49.50 N and -25.97 N at the trim point of today.
- F2: `settle` keeps its signature; the lines of `propeller_loads` are taken once at the
  solution of a trim.
- F3: the check of Task 1 "each tripped confidence above 0.5" is not a band of the design; the
  confidence of each cell is kept, and the build note names the smallest value and its cell.
- F4: a document with a `Viscous` record is refused by `from_document` with a clear message;
  `strip_tables` has no `mesh` argument.
- F5: the GPU engine reads `settings.tables` as the reference does; the geometry modules did not
  change; the drag launch comes after `find_fault`.
- F6: a free shaft command with no guess starts at the middle of `j_range` at the start speed.
- F7: the tables of a craft are `vessels.<craft>.define.tables()`.
- F8: the test reference `scheme_d` takes the terms of 19.36 at its guess.
- F9: the three points of design test 5 are `J` 1.0, 1.10 and 1.15 (the file points nearest the
  MiniPOC trims), with the per-point bands of the plan (0.5 % thrust, 1 % torque); the design
  names no points and gives only the fit band of the largest value (0.19 %, 0.93 %). Cost if
  wrong: near `J` 1.5 (the trim with no viscous record is at `J` 1.48) the cubic gives a thrust
  2.1 % low against the file. The misses at the other points of the file (measured,
  `probe_curve_points.log`, not tested): torque +1.12 % at `J` 0.4, +1.01 % at 1.3, +1.43 % at
  1.4; thrust -2.10 % at 1.5 and -1.67 % at 1.6. The fit band of the design holds.
- The design text gives 0.04 to 0.23 for the confidence of the MiniPOC struts and rudders and a
  factor 1.47 to 1.93 between the settings; the build measures 0.032 to 0.033 (free) and 0.146
  to 0.185 (tripped), and 1.435 to 1.907 at the trim.
- The kitefoil record at 10 m/s is in the water of the tank (Reynolds number 7.3e5), not at the
  Reynolds number of the RANS (1e6, fluid not stated); the RANS mast is 0.200 m long, so its
  total compares only with our mast cut there.
- F10: the friction line of a pod outside its range. `walree1999` section 2.7 gives the laminar
  (`1.327 / sqrt(Re)`), the transition and the turbulent line "depending on the flow regime",
  with no Reynolds number for the change. The free setting takes the larger of the laminar line
  and the transition line; they cross at `Re` 4.87e5, `C_F` 0.00190 (computed; 1.53 m/s on a
  MiniPOC pod). The tripped setting holds the ITTC 57 line at its value at `Re` 1e4 below 1e4: a
  numerical floor against the singular point at `Re` 100, not physics (on a MiniPOC pod the drag
  there is 6.3e-4 N at 0.0315 m/s, computed). `Re` 0 gives no force. Before the fix the free line
  gave a thrust on a MiniPOC pod below 0.88 m/s (+0.033 N at 0.5 m/s, measured by the final
  review), and the tripped line failed at `Re` 100. The values above the crossing do not change
  (computed: the MiniPOC pod is at `Re` 1.9e6 at 6 m/s, the kitefoil fuselage at 2.1e6 to 2.4e6
  in the water of the tank at 3.5 to 4 m/s), and no pin moved.
- F11: a part with no flap reads a hinged table of its section at flap angle 0 when the tables
  have no table with no hinge for that section (the rule that a strip with no flap of a flapped
  foil has already). A strip that reads flap angle 0 outside the flap axis of its table gets the
  flap line, on the two engines (the check is on the host). Two foils with one section and two
  hinge places are refused by the table script and by the build, with a message that says what
  the user can do.
- F12: "A result names its setting" is one build line, `"viscous: the <setting> setting,
  viscosity <nu> m2/s, <count> tables"`, with the other build notes. So each captive and
  prescribed result, trim, Jacobian and step has it. No new field; no stored document changed.
- F13: a propeller with an open-water record on a frame that a joint carries gives a build note
  that names the propeller and the joint: the thrust is not in the joint load, and the joint rate
  is not in the advance speed. The term is not added.
- F14: the host cost of the terms (items 1, 2, 3, 4 and 9 of the final review): `advance` gives
  its poses of the step to `terms_of` (the same `motion_arrays` at the same angles); the list of
  the propellers with a record and the hub place and unit axis of each are made one time at build
  (`propulsion.propeller_items`); `d/l` and the form factor of a pod are made at build; the
  health tuple of a step is made at build. Items 5 to 8 were not done. Each result stays the same
  bit for bit: the trim values, `terms_of` at five points and 50 steps of `advance` (a rake
  command and a shaft command changed at step 10) of the MiniPOC and of the propelled boat, tripped,
  on the reference engine, are equal by `numpy.array_equal` before and after (the health has the
  line of F12 more). `terms_of` on the MiniPOC, tripped (best of 5 x 2000 calls, 1-minute load
  0.96 to 1.13): 385 us before, 370 us after with no poses (the path of the trim and
  `linearize`), 285 us after with the poses of the step (the path of `advance`); measured.
- A junction where the end of a foil is welded on a strut has no drag term (the design says "at
  each junction of a strut with a foil"; the force goes to the strut, and there the strut has no
  welded end). The build gives a note. A welded strut-strut junction has the term, on the strut
  whose end is welded.
- The shaft speed of the thrust in `advance` is that after the actuator step (`act.speeds`), as
  the servo angles of the lattice, with the body velocities `nu_n` of the start of the step. The
  design says "they use the state at the start of the step". A call of the writer; the final
  review found no test that tells the two apart.

*Waits for Denis.*

1. The default setting is "tripped": a call of this design. Tripped over free at the trim is
   1.435 (MiniPOC) and 1.907 (boat). *Closed by 19.37 (2026-12-08):* Denis kept "tripped"
   (decision D2 of the lift corrections design).
2. The section drag is computed in the two engines (a call of this design). Measured: the
   flow step of the MiniPOC is 0.022 ms (Task 12) and 0.028 ms (the fix wave) longer with the
   tables.
3. A captive result has no propeller term (a call of this design).
4. The MiniPOC shafts are tied in a trim of three rows (a call of this design).
5. The joint load has no thrust. A propeller with a record on a frame that a joint carries gives
   a joint load with no thrust and an advance speed with no joint rate; since the fix wave a
   build note says so (ruling F13). No saved craft has one (Task 10).
6. The host cost of the new terms: 0.35 ms on the MiniPOC after the fix wave (0.48 ms before;
   ruling F14). Its step is 4.49 ms with all terms, 0.49 ms above the 4 ms of a step at 250 Hz
   (4.10 ms with the terms off); measured, item 19. Items 5 to 8 of the host cost of the final
   review are not done.
7. The jet of a propeller on the elevators is not modelled. Each MiniPOC propeller (x -0.188 m,
   y +-0.249 m, z 0.425 m, diameter 0.1 m) is ahead of an elevator. A hand calculation with
   momentum theory gives a jet about 14 % faster than the craft over the inner 0.06 m of an
   elevator of 0.29 m (this design, at 44 N for each propeller): an estimate, not a
   measurement.
8. The confidence of NeuralFoil is low: MiniPOC struts and rudders 0.032 to 0.033 (free) and
   0.146 to 0.185 (tripped); kitefoil mast 0.024 to 0.033, front wing 0.088 to 0.36, stabiliser
   below 3e-6 at the flap limit of 20 deg (0.041 to 0.451 at flap 0), and the stabiliser sweep
   is open at the high end in 30 of 30 cells. The section drag there is not reliable.
9. The free MiniPOC has a second unstable pole: +0.303 1/s with no viscous record, +0.553
   (tripped) and +0.489 (free) with the tables, beside the roll pole 0.67 1/s.
10. The build notes fire on the real tables: 7 lines on the propelled boat, 8 (free) and 9
    (tripped) on the MiniPOC, 82 (free) and 84 (tripped) on the kitefoil (measured after the
    fix wave; one more line each than before, the line of ruling F12). They are in the health of
    each result, trim and step.
11. Carried from stage 2: a flow more than 90 degrees from a part gives wrong loads with no line;
    the free wake in a stop or a reverse.
12. The kitefoil drag is 0.37 to 1.00 of the tank drag over the two settings, and its lift is up
    to 0.133 below the tank. The causes are not examined.
13. The thrust curve near the trim with no viscous record (ruling F9): the MiniPOC trim with no
    viscous record is at `J` 1.48 (6 / (40.48 x 0.1)). There the cubic thrust is 2.1 % low
    against the file (`J` 1.5, measured). The "none" row of the linear model of the MiniPOC
    (dT/du -25.73 N s/m, the poles -0.743 and +0.303 1/s, also in the README) comes from that
    region of the curve.
14. The change of the friction line at the crossing in the free setting (ruling F10): the larger
    of the laminar and the transition line, which cross at `Re` 4.87e5, is a call; the source
    gives no Reynolds number for the change. The floor of the tripped line at `Re` 1e4 is a
    numerical floor.
15. The full thrust term of a joint load (ruling F13): the moment of the thrust about the joint
    axis, `(M_o - a x F) . e`, is statics only, as for a pod; its place (in `flow_nm` or in a
    field of its own) and the joint rate in the advance speed are his decision.
16. Two foils with one section and two hinge places are refused (ruling F11): the table script
    writes one table for each section. A file name that carries the hinge would remove the
    limit.

### 19.37 The lift corrections (2026-12-08; the design of it approved by Denis on 2026-12-08)

The design is `docs/superpowers/specs/2026-12-08-lift-corrections-design.md` (the second design
of stage 3). It corrects the lift of the lattice for viscosity, from the section tables of 19.36.
This section gives what changes here. The design has the physics, the sources and the checks.

- **Approach C.** Part A, the lift factors: the default when the tables are on
  (`hs.Solve.lift="factors"`, decision D1). The linear fit of each table gives the viscous lift
  slope, zero-lift angle and flap efficiency (`walree1999` §2.6 eq. 2.85 to 2.88). The factors
  change the right side of the lattice; there is no extra solve. They are not read at the
  incidence of the lattice, so A corrects the lift in attached flow (9.6 as amended). Part B,
  the table coupling
  (`kontogiannis2021` eq. 9): behind the switch `lift="coupled"` (decision D3), off by default,
  `K = 2` passes for each step (`hs.Solve.lift_passes`). `lift="lattice"` gives the lift of
  19.36. With the tables off, the field has no effect, and no key of the frozen baseline and no
  `viscous_id` changes.
- **Transition.** The lift tables use the transition setting of the solve, one setting for the
  lift and the drag (decision D2). Its default stays `"tripped"`. This closes the open default
  of 19.36.
- **Step time.** MiniPOC at 6 m/s, `sim.advance` median, commit 838fac9: 2.536 ms with
  `lift="factors"`, 3.617 ms with `lift="coupled"` at `K = 2` (gate C8: 4 ms).
- **Amended texts.** 9.6 (the lift item) and 19.36 ("The lift is that of the lattice"; the
  default `"tripped"`, item 1 of "Waits for Denis").
- **Results that change.** Each result of a craft with tables changes (captive, trim,
  `linearize`, `advance`, the drag read, the hinge load). The frozen baseline changes by one
  ruled change section with digests (`tests/baseline/rulings.md`, 2026-12-08, route a of the
  step-time work).
- **Trims that move** (GPU engine, 6 m/s, record `docs/validation/stage2a.json` item 17; pitch,
  rake command, shaft speed). Propelled boat tripped: 1.2285 to 1.7499 deg, -1.2191 to -1.6141
  deg, 60.73 to 60.68 rev/s; free: 1.1587 to 0.9612 deg, -0.9599 to -0.8188 deg, 54.10 to 54.12
  rev/s. MiniPOC tripped: -2.7504 to -2.1109 deg, 1.9626 to 1.5504 deg, 56.06 to 55.99 rev/s;
  free: -2.7435 to -2.7068 deg, 1.8998 to 1.7117 deg, 52.50 rev/s. The boat with no propeller
  needs 63.72 N of thrust (63.91 N before). The second unstable pole of the free MiniPOC (item 9 of
  "Waits for Denis" of 19.36): +0.565 1/s tripped and +0.548 1/s free (+0.553 and +0.489 before).
- **Records that change.** Items 17 and 18 of `docs/validation/stage2a.md` (the kitefoil lift
  now differs between the two settings), and check 3 of `docs/validation/flap_hinge.md` (the
  section "Check 3 since the lift factors": tail 11 lattice slope -16 %, section slope +4.1 %).

### 19.38 Close-out of stage 3 (2026-12-08)

*What this section is.* Stage 3 is the two designs 19.36 (force balance) and 19.37 (lift
corrections), both built and merged (`main` 476931e). Denis asked for a close-out. The agent
gave a recommendation for each open item of 19.36 ("Waits for Denis") and of section 9.5 of the
lift design. Denis answered "as recommend" (2026-12-08). This section holds those rulings. No
code changes.

**The exit check.** Section 14 says for stage 3: "`kramer2018` lift; kitefoil lift and drag
against the deep end of the tank data."
- `kramer2018` has no measured data (a lifting line against RANS; 19.36). There is no check to
  run.
- Kitefoil against the tank (`martinezbarbera2025`): **failed, cause not examined.** The drag
  is 0.37 to 1.00 of the tank drag over the two settings. The lift is up to 0.133 below the tank
  (19.36 item 12). With the lift factors the rows move: `docs/validation/lift.md` C9. Stage 3
  closes with this check named as failed. A small task examines it later. The first suspect is
  the incidence datum of the kitefoil.

**Rulings on 19.36 "Waits for Denis".**

| Item | Ruling |
|---|---|
| 1 default "tripped" | Closed by 19.37 (D2) |
| 2 section drag in the two engines | Accepted |
| 3 no propeller term in a captive result | Accepted |
| 4 MiniPOC shafts tied in the trim | Accepted |
| 5, 15 no thrust in a joint load | Deferred until a craft has a propeller on a jointed frame; the build note (F13) stays |
| 6 MiniPOC step above 4 ms | Closed: the step is 2.53 ms (19.37, `lift.md` C8) |
| 7 propeller jet on the MiniPOC elevators | Not modelled. A small design after stage 5. It changes the elevator authority |
| 8 low NeuralFoil confidence | Accepted as a stated limit: the section drag there is not reliable |
| 9 second unstable pole of the free MiniPOC (+0.565 1/s tripped) | Accepted as a model result. The controller must hold it. Check against the real boat when data exist |
| 10 count of build notes in each health | Accepted; a rule that merges lines can come later |
| 11 flow more than 90 deg from a part; free wake in a stop or reverse | Moved to stage 8 (loss of control) |
| 12 kitefoil against the tank | See the exit check |
| 13 cubic thrust 2.1 % low at `J` 1.5 | Accepted |
| 14 change of the friction line at `Re` 4.87e5 (free) | Accepted |
| 16 one section with two hinge places refused | Accepted as a limit; a file name with the hinge removes it when a craft needs it |

**Rulings on the lift design, section 9.5.**

| Item | Ruling |
|---|---|
| 1 merge | Done: `main` 476931e |
| 2 R22, the flap past the table axis (no source) | Accepted as a stated limit |
| 3 kitefoil A-to-B gap in free transition with no health line | Accepted as a stated limit of part A |
| 4 part B past stall not measured; K | Deferred to stage 8 (tables at large incidence). K stays 2 |
| 5 hinge check 3 moved (R11) | The 15 % hinge band stays |
| 6 boat trim pitch moved | Accepted |
| 7 `f_s` above 1 on the symmetric parts (free) | Accepted: the tables give it |
| 8 C9 rows against the expectation | Accepted as recorded |
| 9 R21; 10 R20; 11 R6; 12 the corrections of 9.3 | Accepted |
| 13 the F11 table case | Accepted as a limit; no craft has it |
| 14 corpus faults | Listed in 9.5 item 14 of the lift design, for the owner of the corpus |

**Carried out of stage 3.** The kitefoil-against-tank task; the propeller jet design (after
stage 5); part B past stall (stage 8); flow past 90 deg and reverse (stage 8); thrust in a joint
load (when needed).

**Next.** Denis chose stage 5 (free surface) before stage 4 (beams) (2026-12-08): for the
authority of the controller and the envelope, the free surface comes first. A foil at ride
height runs much nearer the surface than the 3.84 chords of `wadlin1955`, where the lift slope
already falls by about 3 % (C10).

### 19.39 Stage 5, the free surface: built (2026-12-09)

*What this section is.* The free-surface design
(`docs/superpowers/specs/2026-12-08-free-surface-design.md`, approved by Denis on 2026-12-08,
`main` eec4ed4) is built on the branch `free-surface` in 13 tasks (plan
`docs/superpowers/plans/2026-12-08-free-surface.md`). This section holds the changes of its
section 10 to this design, the owner rulings of 2026-12-09, the misses and the items that wait
for Denis. The branch is not merged: it merges only on his word.

**What is built.** Both engines (reference fp64, Warp fp32) have the three settings of
`hs.Solve.free_surface` (section 9.5, corrected): `"none"` (unbounded water), `"image"` (the
negative image and the cut at the waterline) and `"wave"` (the image, the cut and the steady wave
part of `morch1992` from one universal table). Also built: the pose of a case (`pose=` of
`hs.Captive` and `hs.Prescribed`), the height pin of a trim, the height column of `linearize`,
the buoyancy of the wet loft (`newman2018` 6.16 clip), the strut spray and wave drag
(`walree1999` 2.111, 2.112) and the health lines of the free surface (`FOIL_CUTS_SURFACE`,
`STRUT_CUTS_SURFACE`, `SHALLOW_PART` at a quarter chord after `walree1999` chapter 4, the wave
table lines). The record of the checks is `docs/validation/free_surface.md`.

**The default is `"wave"` (decision D1, task 13).** The default of `hs.Solve.free_surface` is
`"wave"`. So every trim, flight and captive case of a craft needs a height. In the code:

- A saved solve document with no `free_surface` field reads as `"none"` (`_ABSENT` of
  `project/document.py`), and the identity leaves out the field at `"none"`: a saved solve and a
  kept result of before keep their flow id (carry C4; test
  `tests/mesh/test_solve.py::test_a_solve_document_of_before_reads_as_no_free_surface_and_keeps_its_ids`).
  The document of a solve writes `"wave"` and `"image"`; the three vessel projects
  (`vessels/*/project/solve.json`) now say `"wave"`.
- The checks of stages 2 and 3 in unbounded water set `"none"` with a one-line reason
  (free-surface design 6: with `"none"` the old form stays): the validation wings
  (`validation/wings.py`), the test crafts of `tests/helpers.py`, `tests/built_crafts.py`,
  `tests/trim_craft.py`, `tests/k0.py` (the MiniPOC subject), the lift helper of
  `tests/solver/test_lift_tables.py`, and the kept-trim tests (`tests/sim/test_kept_trim.py`,
  carry C2). In `tests/solver/device/cases.py` (carry C2) the solve of the boat and the
  `FlowSettings` of every craft are `"none"` (the typed MiniPOC and kitefoil read `"none"` from
  their documents, C4): the oracle of the device twins of stages 2 and 3 is in unbounded water;
  the free-surface twins are in their own files. The records of stages 2 and 3 (scripts
  `validate_stage2a.py`, `validate_lift.py` C11, `measure_step.py` by default,
  `report_stage3.py`) set `"none"` too. The count is in "Waits for Denis", item 13.
- The baseline (`tests/baseline/`) has the default on five crafts, with a height for each
  (`crafts.HEIGHTS`): reference_boat, small_reference_boat and mass_on_joint 0.30 m (the height
  of the free-surface tests and record: the foils at body z 0.45 m are 0.15 m deep),
  user_boat 0.45 m (its foils at body z 0.6 m are 0.15 m deep, as those of the reference boat),
  file_minipoc_gomboc 0.15 m (the S1 height of task 11). The heights have no source: ride
  heights of the tests. Cost if wrong: other baseline values, no physics. The crafts with no height (`crafts.NO_HEIGHT`:
  hard_part, tilted_propeller, file_kitefoil) set `"none"`; the saved crafts (saved_minipoc,
  saved_kitefoil) read `"none"` from their documents (C4). The ruled change is the section of
  2026-12-09 in `tests/baseline/rulings.md`: 1017 keys changed (reference_boat 370 with its
  reference flight, user_boat 261, mass_on_joint 252, file_minipoc_gomboc 88,
  small_reference_boat 46) and 23 keys added (the height pin of each trim and one more Jacobian
  column), 0 keys gone, with the digest of each craft; no key of a craft with `"none"` changed.
  The reference boat trim at 6 m/s and 0.30 m: pitch 1.076 to 1.724 deg, thrust needed 13.12 to
  18.73 N, buoyancy 17.83 to 13.95 N.
- D3: only the baseline adapter levels its cases (`tests/baseline/adapter.py`; the commit
  subject of 350d781, "D3 captive tests by pitch", says more than that). A captive and a
  prescribed case of the baseline with a free surface is level: its
  incidence is the pitch `atan2(heave, surge)` of the body velocity of the case, and the case
  gives `pose=` (`adapter.level_pitch`). Deviation from the text of D3: the captive tests of
  `tests/validation/test_junction.py:30` and `:211` (the tee and the tip plates against
  `hoerner1965` and the records of rule C) stay in unbounded water (`"none"` through
  `tests/helpers.py`): their sources are in unbounded water. With `"none"` the refusal of D3
  does not apply and a pose has no effect, so their incidence stays a heave; a rewrite with pitch
  would lose the incidence. `tests/validation/test_trim_engines.py:117`
  has no captive case (the heave is a column of a march) and uses `"none"` through
  `tests/trim_craft.py`.
- The guide (`docs/write-a-craft.md`, section 7) and the README say what a user must give: the
  height pin of a trim, `pose=` of a case, the incidence as pitch, the wave table one time on a
  machine. The guide boat trims at a height of 0.45 m.
- Test time (P3, coarse table in the tests): each `"wave"` build loaded the wave table again
  (the coarse table in tests, the full table of 254 MB in use); the final fix wave reads it one
  time while a build holds it (`wave_table.shared`, Waits item 9). Measured before that fix on
  the default baseline guard (`pytest tests/baseline -m "not cad_slow and
  not reference_slow"`): 38.5 s before the change of the default, 61.2 s after it (the captive
  solves and the trims of the five crafts with the wave part); `tests/sim/test_simulator.py`:
  8.1 s before and after.

**Changes of section 10 of the free-surface design.**

- 9.5: corrected (the cut comes with the image; the attitude axis gap is closed by the
  universal table; the "struts cut in stages 2 and 3" text was not true of the code).
- Section 14, stage 5 row: the exit check is the record of M1 to M4; `walree1999` Table 5.2
  checks the wave part against the image only; the CFD cases wait for the CFD work.
- Section 16: the steady wave part and the strut cut are in stage 5, not stage 4.
- Amended when built: 19.8 (height and attitude are no longer refused: a case with
  `"image"` or `"wave"` takes them); 19.11 item 1a and 19.17 item 4 (the waterline end of a
  strut: the wetted-span layout of design 5.3, amended by Denis, option b); 19.27 decision 5 (the
  preconditioner: with the image, the fp64 inverse of the device steady matrix of each captive
  case, and the image preconditioner of the march, plan ruling P8); 19.32 (the buoyancy is that of
  the wet loft; the height pin has an effect with a free surface and "no effect" only with
  `"none"`); 19.34 (the roll pole moves with the free surface: record B1); 19.35 ruling 9.
- Free-surface design section 7: the cut runs before the geometry launch (ruling of task 5),
  not after it; the text is corrected.

**Owner rulings of 2026-12-09.**

- S1 (gate 4 ms on `"wave"` with lift factors): MISSED. Task 11 measured 4.235 ms, task 12
  4.247 ms (none 2.528, image 3.932, wave with coupled lift 5.348 ms) on the MiniPOC at 0.15 m.
  Denis: "Recover time, keep results": the wave part stays as built; `"wave"` with factors at
  4 ms or less is the target of the kernel split and fusion work after stage 5.
- The validation record has four strict expected failures (the bands are not widened):
  S1 above; W5 at `Fn_c` 1.6 (C_Zr +3.32 % against band 1 %: outside the range of the table at
  any scale, b 2.13 above b_max 1.13; the crafts of the project are at `Fn_c` 2.57 to 2.94 at
  their lowest speed; 3.2 and 6.4 pass at -0.67 % and -0.37 %); M1 at 15 fps for two points
  (-3.43 % and -3.32 % against band 3 %; depth Froude number 1.08 near critical in a 6 ft tank,
  cause not confirmed: `wadlin1955` found no clear effect of the critical speed on the slope).
- W3: the wording of the free-surface design ("Kutta-Joukowski against the far-field D4") does
  not fit the image split of the code (KJ/D4 0.08 to 0.53). The total free-surface drag against
  `wu1953` D2+D3+D4 is 0.980 and 0.973. Denis decides the wording.

**Waits for Denis** (each with its record). CLOSED: Denis decided each item on 2026-12-09;
19.40 gives each decision and its outcome. The texts below are the state of 19.39.

1. W5 below `Fn_c` 2.2: (b) a check-only table with a wider b axis, or (c) a wider `FULL_GRID`.
2. The W3 wording (above).
3. R10 (a strut with a wet span below 1e-3 of its smallest strip width is dry; no source) and
   the switch jump of the MiniPOC front strut at the root line (0.177 N against 0.190 N at ten
   times the switch value: the test passes with 7 % margin).
4. A march whose dry set changes (a foil that crosses the plane) gives a solve residual line
   (1.0e-1); a rebuild between steps on such a change is his decision.
5. The linear model has no height state (no source gives one; line `NO_HEIGHT_STATE`); the
   height step of 1 mm has no source. (History: 19.40 adds the height state from
   `fossen2011` Eq. 2.23; the line `NO_HEIGHT_STATE` is gone.)
6. The prescribed case starts from the steady solve with `"wave"` only (P7); with `"image"` it
   starts from rest. A prescribed `"wave"` case whose first step has no onset speed (U 0) raised
   `InvalidGeometry` in the seed on both engines (the straight wake of the steady solve has no
   direction). The final fix wave took option (a) of the controller: such a march starts from
   rest, as with `"image"`, with one health line (`engines.SEED_SKIPPED`) and the lines of no
   forward motion, on both engines (`engines.seeds`). Its cost (no source): with rotation rates
   at zero speed, circulation 0 is not the steady state of the first step, so the first steps
   have a start transient. Denis can switch to a teaching refusal.
7. `hoerner1965` eq. 31 strut drag: C_Ds 0.24 holds above F_c 3; the wave-drag humps below 0.5
   are not in the model (an under-prediction there).
8. The near-track corner of the wave table (W2: 6 of 1000 pairs above the band, worst 1.47e-2,
   inside `SHALLOW_PART`) is a stated limit.
9. The wave table and long-lived processes. The final review found that the Warp table (254
   MB) stayed on the GPU for the life of a process, and that each build read the host table
   again and kept its own copy. Today no project process holds it while idle: the studio
   server and its worker never import Warp (`hydrosandbox_studio.device`: only a short child
   process reads the platform text), the language server (`hs lsp`) imports no core, and no
   other project process lives long. The final fix wave
   releases the table in all processes: the device cache is weak (`surface.device_table`: the
   array goes with the last engine that holds it; the Warp memory pool has a release threshold
   of 0, so the memory goes back to the device, measured), and the host table is one read-only
   copy for each file, also weak (`wave_table.shared`, by the resolved path, the modification
   time and the size). Nothing waits on this item now.
10. B2: the MiniPOC trim at 3 m/s (outside its speed range) runs away into a dry front foil
    with the height pinned at 0.15 m; it converges at 0.10 and 0.05 m.
11. M3 (`day2019` Moth): the flap gain of the model is 1.5 times the measured gain at depth;
    the flap-0 lift is 27 to 35 % low. A datum or set-up fault of the data is likely; not a
    free-surface finding.
12. D3 against his decided text: the captive tests of `tests/validation/test_junction.py:30`
    and `:211` (tee and tip plates) are not rewritten with pitch; they stay on `"none"`
    (free-surface design 6: with `"none"` the old form stays; their sources, `hoerner1965` and
    the records of rule C, are in unbounded water, and with `"none"` a pose has no effect, so a
    pitch would lose their incidence). Only the baseline adapter levels its cases.
13. The `"none"` policy is wider than D1 (D1 names the validation wings only). Count rule: in
    each Python file changed since 725c3bf, the sites of the syntax tree that set the value
    `"none"` (a keyword `free_surface="none"` or a dict entry `"free_surface": "none"`; no
    comment, no docstring), at the head less at 725c3bf. Result: 84 sites in 50 files: 4
    scripts (9 sites), the validation wings (1), 8 helper modules of the tests (15, with
    `tests/baseline/crafts.py`) and 37 test files (59, with the 3 sites of the C4 test in
    `tests/mesh/test_solve.py`). Not in that count: 2 sites in code text that a test runs (the
    craft file of `tests/sim/test_engine.py`, the solve template of
    `tests/project/test_sensitivity.py`), 1 parameter value of
    `tests/test_import_boundary.py`, and 4 runnable blocks of the README. Each site has a
    one-line reason.
14. The ride heights of the baseline crafts and of the guide (0.30, 0.45 and 0.15 m) have no
    source.
15. The switch jump at the root line of the MiniPOC front strut: a ruling of task 2 of the
    build accepted 0.053 N as a stated limit; the later fixes of task 5 moved it (5.6e-3 N, then
    0.153 N as a strict expected failure, then 0.177 N against 0.190 N at ten times the switch
    value: the test now passes with a margin of 7 %, see item 3).

**Next.** The final review of the branch and its fix wave, then the whole test tier one time on
the final tree, then the merge on Denis's word. After stage 5: the kernel split and fusion
(S1), then stage 4 (beams).

### 19.40 Stage 5 decisions: built (2026-12-09)

*What this section is.* Denis decided the 15 items of 19.39 "Waits for Denis" on 2026-12-09
(short design `docs/superpowers/specs/2026-12-09-stage5-decisions-design.md`, approved "as
proposed except the wave table range, widen"; plan
`docs/superpowers/plans/2026-12-09-stage5-decisions.md`, 4 tasks, branch `stage5-decisions`).
This section gives the outcome of each item, the two decisions that he made in the build (D-a,
D-b) with their measured reasons, the numbers of tasks 1 to 4 and what still waits for him. It
closes the list of 19.39. The branch is not merged: it merges only on his word.

**The items of 19.39 and their outcome.**

| Item of 19.39 | Decision | Outcome |
|---|---|---|
| 1 W5 below `Fn_c` 2.2 | Widen the project table (option c) | Built: `U_LOW_MS` 3.0 -> 2.0 m/s and the a density 24 -> 48 (D-b); full table 626 MB, key df5ad1921a02. W5 at `Fn_c` 1.6 is now inside the table and MISSES its band (+1.30 %, below); the strict expected failure stays with its new ruling text (cause not measured) |
| 2 W3 wording | The total free-surface drag against `wu1953` D2 + D3 + D4 | Built: the record states the total ratio first, KJ/D4 as a second line; free-surface design W3 text amended. Total ratio 0.977, 0.980, 0.973 at `Fn_c` 1.6, 3.2, 6.4 (record, no band) |
| 3, 7, 8, 10, 15 | Stated limits | Accepted. Item 8 on the new table: see W2 below |
| 4 dry set changes in a march | Rebuild the preconditioner on a dry-set change | Replaced in the build by D-a (rebuild on a missed band). Crossing worst 3.5e-6 (was 1.0e-1) |
| 5 no height state | Add the height state from a corpus source | Built: `fossen2011` Eq. 2.20 / 2.23, the height last (9 states); `NO_HEIGHT_STATE` is gone |
| 6 prescribed "wave" from rest | Keep option (a), `SEED_SKIPPED` | As built, no change |
| 9 | Closed by the final fix wave of stage 5 | Closed. The full table is now 626 MB on the GPU while an engine holds it; the weak holders let it go |
| 11 Moth (M3) | Not a free-surface item | A separate look later (open) |
| 12, 13, 14, stated holders 5 to 8 | Accepted as built | Accepted |

**Decision D-a (task 1, Denis 2026-12-09): the preconditioner is made again on a missed band,
not on a dry-set change.** The dry-set trigger of the short design was measured first and
cannot meet the band: on the fast crossing march steps 10 and 11 miss `RESIDUAL_BAND` (up to
1.7e-3) while the dry set does not change yet (the part is shallow, `SHALLOW_PART`); on the slow
crossing 15 steps miss, worst 3.6e-2. Denis: "Rebuild on a missed band". So when the solve of
a step misses `RESIDUAL_BAND`, the Warp march makes the preconditioner again at the present pose
and runs the step again, at most one time; if the step still misses, `RESIDUAL_LINE` stays.
Result: the crossing worst residual 3.5e-6 (was 1.0e-1) with 3 rebuilds (steps 10, 12, 13) of
about 70 ms each. A step with no miss keeps its results bit for bit (7 digests). Cost of a
normal step: +0.007 ms in interleaved runs (4.249 -> 4.256 ms; +0.002 ms of it is the
one-thread compare kernel), inside the spread of 0.011 ms set before the change. Commits
4df04b8, ed65285. *Amended by 19.43 (2026-12-13):* the repair makes the blocks again on the
device from the matrix of the step; the host no longer makes `group_inverse` for a repair. The
numbers of this block are measured before 19.43.

**Decision D-b (task 3, Denis 2026-12-09): the a axis of the table x 2.** The first table of
`U_LOW_MS` 2.0 m/s (a density 24: 15.73 M nodes, 315 MB, key e76c9ddd8379, built in 1758 s)
MISSED W2: worst 1.84e-3 at seed 0 (1 of 2000 pairs: a kitefoil pair at U 1.67 m/s, both points
about 1 cm deep) and 3.16e-3 at seed 1. Denis: "measure cause, then decide". Measured cause: the
a axis. The outer cells of the a sinh map (a 0.72 to 1.94) turn the phase of the wave train by
0.6 to 1.2 rad per cell; b and z' refined alone change little; the kernel with a quadrature 4
times tighter agrees to 2.6e-14, so the kernel is not at fault. Denis: "speed axis x2, 626 MB".
`FULL_DENSITY[0]` 24 -> 48: 1097 x 234 x 122 nodes with the ghost nodes (31.32 M), 626.3 MB,
key df5ad1921a02, built in 3498 s (58 min) on 22 workers (the short design estimated 600 to 800
MB and 45 min). The coarse test table has the key 560fd8295766 (D-b does not change it).
Commits af0d885, 16a985f, cf79a4f, bb78439.

- W2 on this table (2000 random craft pairs per seed): worst 5.38e-4, 5.06e-4, 4.87e-4 (seeds
  0 to 2), 0 above the band 1e-3: PASS.
- Near-track corner (record, stated limit; 19.39 item 8): 2, 4, 4 of 1000 pairs above the
  band, worst 1.39e-2 (was 6 of 1000, worst 1.47e-2), |dy| / dx 0.043 or less, the deeper point
  6.6 mm deep or less, U 1.64 to 3.12 m/s: inside `SHALLOW_PART` for any foil of the project.
- Segment record (stated limit, new on this table): 1, 1, 0 of 1000 above the band, worst
  2.27e-2 (was 0, worst 5.09e-4), each a table miss of a pair with both points 1.7 to 4.2 mm
  deep at U 2.02 to 2.05 m/s: inside `SHALLOW_PART` too.
- P4 low speeds (the lowest speed with all pairs of the craft at rest inside the table):
  MiniPOC 2.0 m/s, kitefoil 1.64, POC 4.96 (were 3.0, 2.46, 7.44). So the crafts have the wave
  part down to take-off speeds.

**The height state (task 2).** The model of `linear_model` gets `flight.height` as its ninth
state, last, when the Jacobian has a height column (a free surface). Its row is the down row of
`fossen2011` Eq. 2.20 / 2.23 at the body origin (no lever arm) with the sign of `flight.height`
(positive up); `steinert2026` (h as a state of a 6-DoF foiling model) and `kim2004` support the
state. The derivative of Eq. 2.23 at the trim is the writer's algebra (the docstring says so).
The sign was derived by hand and checked by a probe through `body.pose_step` (largest difference
6e-6). With `"none"` the model keeps its eight states and its bits. `HEIGHT_STEP_M` (1 mm) stays
a step with no source. Commit 16a8b83.

- An open-loop finding FOR DENIS: the MiniPOC with `"wave"` at 6 m/s and 0.15 m has an unstable
  longitudinal (surge, height, pitch) root. Task 2 (coarse test table, `tables=None`, Warp):
  +1.17 1/s with the height state, +0.52 1/s with no height state (time to double 0.59 s). The
  record B1 (full table, the kept drag tables of the craft file, Warp): +1.15 1/s with the
  height state (its roll-rate and roll-angle shares are below 1e-6, so it is not lateral),
  +0.65 1/s with no height state (19.39). The reviewer's explanation, from the Jacobian of
  task 2 (coarse table, `tables=None`): the height stiffness J[Fz, h] = +85.2 N/m acts about
  0.56 m aft of the CG (the CG at x 0.794 m from the body origin), so a rise pitches the nose
  up, and the nose-up pitch makes the rise grow. The heave-height loop alone is stable. This
  is a model result, not tuned; the controller must hold it, as the stage 3 pole of 19.38
  item 9. The coarse boat with `"image"` at 0.30 m has
  +0.09 1/s (record of the test `test_height_state_gives_nine_finite_eigenvalues`).

**The record on the new table (task 4).** `docs/validation/free_surface.md`, run on commit
818b5bb (a clean tree), table df5ad1921a02. All parts ran; the changes against 19.39:

- W5 (band 1 % on C_Zr): `Fn_c` 1.6 is now inside the table (b 2.13 against b_max 2.54, no
  clamped read, no P4 clamp): C_Zr 0.8965 against 0.885, +1.30 % (was +3.32 % with the P4
  clamp): MISSED. 12 x 32 gives +1.28 %, so not the mesh. Measured sensitivity to the
  incidence of the pose: at this `Fn_c` C_Zr grows linearly with the pitch, about 0.0049 per
  deg: -0.22 % at 0.25 deg, -0.09 % at 0.5, +0.19 % at 1.0, +0.46 % at 1.5, +1.30 % at 3,
  +2.98 % at 6; the line gives -0.36 % at 0 deg. At `Fn_c` 3.2 and 6.4 the pitch changes C_Zr
  by 0.24 % and 0.003 %. The cause of this sensitivity is not measured (one guess: the depths
  of the pitched pose about h = 1 c; another: the wake laid along the pitched pose).
  `walree1999` does not give the incidence of Table 5.2, and the incidence of the check (3 deg,
  `W5_PITCH_DEG`) has no source. The band and the pitch are not changed; the strict expected
  failure stays (`W5_RULING`). 3.2 and 6.4 pass as before (-0.67 %, -0.37 %).
- W3 (record): total ratio 0.977 at `Fn_c` 1.6 (was 0.982 at the clamped k0 speed 2.21 m/s and
  1.005 with no clamp), 0.980 at 3.2 and 0.973 at 6.4 (no change). KJ/D4 0.505, 0.268, 0.080.
- M2 (record): the tandem at the largest spacing (x/b 4.42) was below its P4 speed; the clamp of
  k0 drops from 6.17 to 4.11 m/s, so those rows move (panel c, front 4 deg: C_Lr 1.092 -> 0.799);
  a few rows at x/b 1.47 and 2.95 of panels a and c move by up to 0.09.
- Same as before to 4 digits or within 1e-7 relative: M1 (the two strict expected failures at
  15 fps stay), M3, M4 (58 rows), W4 (part 1 PASS: wave 2.66e-3 against 3.69e-3), B1 roll
  poles, B2, B3 (captive dFz/dh with "wave" 86.58 -> 86.56 N/m). S2 largest residual 7.4e-7 and
  7.0e-7 (were 7.3e-7, 6.7e-7).
- B2: the MiniPOC trim at 3 m/s with "wave" still runs away (rake -50.8 rad); the cause of
  19.39 item 10 (a pinned height of 0.15 m) stands.
- The health line of `NO_HEIGHT_STATE` is gone from B1.
- The strict expected failures of the record are four, as in 19.39: S1, W5 at `Fn_c` 1.6, M1
  at 15 fps (two points).

Kept results: a result kept with the old table (key 0a074182ca53) has another flow id than a
result of the new table (the flow id holds the table key: test
`tests/solver/reference/test_waves.py::test_wave_identity_takes_the_table_key_not_the_path`;
the MiniPOC craft file solve gives flow 0ba3e7e5abf7 with the old table and 35fa25c7b4d1 with
the new one, same mesh id). `hs.status` reads it as out of date with `"solve flow"`
(`tests/project/test_status.py`, the `density_kgm3` row), and a trim is made again. The lift
record `docs/validation/lift.json` and its page `lift.md` keep the table key 0a074182ca53: it
is the key of the run that made them (the page is made from the json;
`tests/validation/test_lift_record.py`).

**The baseline change (task 4).** One ruled change for tasks 1 to 3: the section of 2026-12-10
in `tests/baseline/rulings.md` (commit cea668a), with the digest of each craft. Route: the
add-then-change route of the change of 2026-12-09 (drivers
`tests/baseline/changes/record_changed.py` and `apply_change.py`; prefixes `captive`,
`sim/result`, `sim/trim`, `sim/advance`, `sim/warp`). 802 keys changed and 3 keys added
(`sim/warp/linear/states/8`), 0 keys gone, on the five crafts with `"wave"`: reference_boat 308
(174 of them its reference flight), mass_on_joint 211, user_boat 208, file_minipoc_gomboc 55,
small_reference_boat 20. Causes: task 1 none; task 2 the height state (9 keys `sim/warp/linear`
a, b, eigenvalues of reference_boat, user_boat and mass_on_joint, and the 3 new keys); task 3
the coarse table of `U_LOW_MS` 2.0 m/s (793 keys). The union of the changed keys is the list of
task 3 (631 keys, the 12 linear keys in it) plus the 174 reference-flight keys of
reference_boat (`sim/trim`, `sim/advance`, not computed by the default guard), and no other key.
No craft with `"none"` changed: the guard (`pytest tests/baseline -m "not cad_slow and not
reference_slow"`) gives 116 passed. Reference boat trim at 6 m/s (reference engine): pitch
1.7242 -> 1.7243 deg, rake -0.869 -> -0.872 deg, thrust needed 18.735 -> 18.745 N. MiniPOC Warp
trim: pitch -3.6185 deg (no change at 5 digits), rake 3.3471 -> 3.3469 deg.

**S1.** The gate stays 4 ms on `"wave"` with lift factors, and it stays MISSED (the strict
expected failure of the record). The goal of the kernel work is that gate. Its start value
is 4.274 ms measured (the sum of the parts is 4.275 ms): the MiniPOC `"wave"` step with
factors, interleaved, on this tree with the 626 MB table. The parts are 4.249 ms (the base
before stage 5 decisions) + 0.007 ms (D-a) + 0.019 ms (the table of D-b). 4.256 ms is the step of D-a on the old table (interleaved, task 1). The
table cost comes from an interleaved A/B of task 4 (3 pairs, MiniPOC 6 m/s, 0.15 m, factors,
the same tree, only `wave_table.DEFAULT_FILE` changed): 4.251, 4.252, 4.262 ms (mean 4.255)
with the old 254 MB table (key 0a074182ca53) and 4.262, 4.279, 4.282 ms (mean 4.274) with the
626 MB table: +0.019 ms. The record of task 4 (one run per setting, not interleaved) gives
none 2.538, image 3.937, wave 4.279, wave with coupled lift 5.367 ms (were 2.528, 3.932,
4.247, 5.348).

**Waits for Denis.**

1. The MiniPOC open-loop longitudinal root +1.15 to +1.17 1/s with `"wave"` (above): accept as a
   model result for the controller, or ask for a check (a source for the height stiffness of a
   foil near the plane).
2. W5 at `Fn_c` 1.6: the incidence of the check. With 3 deg (no source) it misses at +1.30 %;
   at about 2.4 deg or less it is inside the band (the line of the measured rows). Keep the
   miss, or set an incidence with a source.
3. Kernel joining (the S1 work): must a joined kernel give the same bits as the separate
   kernels, or results inside a band (and which band)? He has not answered.
4. The time of the D-b table: +0.019 ms on a normal `"wave"` step (4.255 -> 4.274 ms,
   interleaved A/B above; the global constraints ask for a report of any added step time).
   Accept it into the recovery work, or ask for a cause (the larger table on the device).
5. The new stated limits of the table: the segment record (worst 2.27e-2) and the near-track
   corner (worst 1.39e-2), both inside `SHALLOW_PART`.
6. M3 (the Moth, `day2019`): the separate look of item 11.
7. The items of 19.39 that this section accepts as stated limits stay as written there.

**Denis's answers (2026-12-10).**

1. Accepted: the open-loop root +1.15 to +1.17 1/s of the MiniPOC with `"wave"` is a model
   result for the controller.
2. Kept: W5 at `Fn_c` 1.6 stays a miss at 3 deg (strict xfail).
3. Kernel joining gives results inside a band, not the same bits ("results inside a band"; the
   rows below are the controller's proposal, and his "other are ok" accepts them). Each row comes
   from the largest change of the step-time change of 2026-12-07 (route (a), 19.36 record
   `docs/validation/step_time.md`) and from the rank tolerance 1e-4 of 19.35:
   - the loads and the flow of a step: 1e-4 of the largest value of its group (2026-12-07: 5.3e-5);
   - the Jacobian: 1e-4 relative (2.7e-5); the eigenvalues: 1e-3 absolute (1.3e-4);
   - the trim angles: 1e-5 rad; the settle step count: 15 steps (1 to 14);
   - (settle row re-worded by Denis on 2026-12-10, "accept, re-word the row"; 19.41) A march that
     stops at another local dip of its settle measure is allowed when the Jacobian and the trim it
     gives stay in their band. Example: reference_boat `sim/warp/jacobian/steps` 5064 -> 5042; march
     46 stops at 108 steps, not 125; the cause is that the trim start moved 263 -> 264 steps; its
     Jacobian changes by 3.2e-05 and its trim by 1.8e-08 rad.
   - the values near zero (side loads of a symmetric craft, trim residual rows): 1e-3 N or
     N m absolute (3.1e-4 N).

   The twin bands (Warp against the reference engine) do not change: they are the check of the
   physics. The baseline changes by one ruled change with a digest per craft and the largest
   change of each group. A change outside a row stops the work and goes to Denis; no row is made
   wider. A graded a axis of the wave table changes the table values, not only the order of a
   sum: it is a separate item with its own build and W2 (band 1e-3).
4. to 7. Accepted as written ("other are ok"). The cause of item 4 is measured: the +14.4 us is in
   `wave_pairs`, from the a density 48 (the reads fall on 1.7 times more a planes); the size of
   the table gives about 10 % of it. The fixes go to the step-time work: a graded a axis (about
   18 us back, new bits, W2 again), or a 16 B load of four of the five values or another axis
   order (same bits, not measured). Record: `~/claude-scratch/2026-12-10/table-time/report.md`.

**Next.** The per-kernel split of the step time (where the 4.274 ms go), then kernel joining
against the target of 4 ms on `"wave"`; then stage 4 (beams).

### 19.41 Kernel joining: built (2026-12-10)

*What this section is.* The S1 work of 19.40 ("Next"): short design
`docs/superpowers/specs/2026-12-10-kernel-joining-design.md` (approved by Denis, "yes",
2026-12-10), plan `docs/superpowers/plans/2026-12-10-kernel-joining.md` (5 tasks, branch
`kernel-joining`, base df1b94c). This section gives the outcome, the baseline change and what
waits for Denis. The detail is in the Results of the design and in
`docs/validation/step_time.md` (section "Kernel joining"). The branch is not merged: it merges
only on his word.

**The gate of S1 holds.** The MiniPOC craft file at 6 m/s with `"wave"`, `lift="factors"` and
0.15 m: 3.438, 3.436 and 3.443 ms in three runs on the final tree, interleaved with the base
(4.264, 4.273 and 4.282 ms; 19.40 gave 4.274 ms). Gate 4 ms. Boat 1.300 to 1.305 -> 0.911 to 0.915 ms, kitefoil
1.290 to 1.294 -> 0.979 to 0.981 ms.

| Lever | Outcome | S1 (ms) | Bits |
|---|---|---|---|
| A1 the Bi-CGSTAB solve in one kernel (53 -> 1 launches, 147 -> 95 a step) | kept | 4.261 -> 3.840 | changed (order of the sums) |
| A2 coalesced products | not built (A1 kept) | - | - |
| A3 joined chains | not built: about 6 us in total, under the spread; the totals got a better read in its place (blocks of 32, then a shared tile) | 3.843 -> 3.525 | same |
| B1 profile of the wake sum | measured only | - | - |
| C1 table read, 16 B load and b innermost | kept | 3.523 -> 3.436 | same |

**The premise of the design was wrong.** Of the 633 us of "gaps" of 19.40, about 580 to 594 us
is the time between two graphs (one captured graph a step): host Python on the critical path.
In the graph the gaps are about 31 us. Joins cannot remove the host time.

**The settle count row of 19.40 item 3 is re-worded** (Denis 2026-12-10, "accept, re-word the
row"; the text is in item 3). Task 1 moved one Jacobian march of reference_boat from 125 to 108
steps (`sim/warp/jacobian/steps` 5064 -> 5042): its trim start moved by one step (263 -> 264),
and the settle measure then went below 1 at an earlier local dip (0.941; base 1.040). Its
Jacobian (3.2e-05) and trim (1.8e-08 rad) stay in their band.

**The baseline change.** One ruled change (route (a); `tests/baseline/rulings.md`, the second
section of 2026-12-10, "kernel joining", a digest per craft; written with the prefixes of the
change of stage 5, so that the digests cover the prefixes of the earlier sections): 1156 keys
below `sim/warp` of 6 crafts, 0 outside it. The largest change of each row of 19.40 item 3
(margin = change / band): loads and flow 7.8e-05 (0.78); the Jacobian row (`jacobian/matrix`,
`linear/a`, `linear/b`) 6.2e-05 relative to the largest entry of the matrix (0.62); eigenvalues
7.9e-04 1/s (0.79); trim angles 5.3e-08 rad (0.01); values near zero 5.0e-04 N (0.50); trims -1
to +1 steps; Jacobians -22 to +2 steps (the re-worded row). No row: the Jacobian spread changes
by 0.109, and `trim/conditioning` (7 keys, a solver diagnostic) by 1.2e-05 relative. `NONE_DIGESTS` of `tests/solver/device/test_image_twin.py` is written again with the same
ruling (it failed since 8bea0fe).

**The free-surface record.** Its S1 part was run again on this branch (commit dfabfb6, src of
e66a931): "wave factors" 3.423 ms (19.40: 4.279), "none factors" 1.940, "image factors" 3.179, "wave
coupled" 3.672. `S1_RULING` now says that S1 passes after kernel joining. S2 was run again at
62872e6 (heave 4.30e-07, roll 3.35e-07); it was run again with fast math at 334a8c3 (see 19.42). The
strict expected failure of `test_s1_wave_step_time_gate` is removed: the test passes.

**Waits for Denis.**

1. The next step-time design: the host work that does not feed the next step runs while the
   GPU runs (about -0.24 ms on S1, estimate), plus the wake-sum levers L1, L2 and L4 with the
   same bits (about -0.3 to -0.5 ms, estimate; L1 measured -0.046 ms).
2. `ncu` as root, for the counters of `wake_chunks` and `wave_pairs` (command in
   `~/claude-scratch/2026-12-10/kernel-joining/task4/report.md`).
3. Fast math in the wake sum: -0.40 ms on S1 (one nsys run each, no A/B, no spread; a
   reciprocal form was not measured), but not the same bits (1152 of 2026 key arrays differ):
   it needs an A/B and a band check against item 3 first. (Taken, V1, Denis 2026-12-11: 19.42.)

**Next.** On his word: merge, then the design of item 1, or stage 4 (beams).

### 19.42 Fast math V1: built (2026-12-11)

*What this section is.* Item 3 of "Waits for Denis" of 19.41. A measure-only study
(`~/claude-scratch/2026-12-10/fast-math/report.md`) measured three variants with an A/B and the band
of 19.40 item 3. Denis chose V1 on 2026-12-11 ("v1"). It is built on the branch `kernel-joining`
(base b6126d2) and merges with it. The detail is in `docs/validation/step_time.md` (section "Fast
math V1") and in the design Results of `2026-12-10-kernel-joining-design.md` (decision 3). This is a
separate entry, not a paragraph of 19.41, because it has its own ruling, its own baseline change and
its own ruling on the rank guard (ruling A).

**What changes.** One line in `_velocity_kernels.py`: `wp.set_module_options({"fast_math":
True})`. NVRTC `--use_fast_math` switches on flush to zero and the approximate fp32 division,
reciprocal and square root (PTX: 640 `div.approx.ftz`, 18 `rcp.approx.ftz`, 124
`sqrt.approx.ftz`). fmad does not change (it was on already). The junction, surface and captive
kernels inline `segment`, but a `wp.func` takes the options of the module of its calling
kernel, so they stay IEEE (their PTX does not change). The influence matrix
(`velocity.launch_matrix`, also of the captive solve) is built in this module, so it is fast math.
No physics changes.

**Time.** The study A/B (8 rounds): S1 3.441 -> 3.041 ms (-0.400 ms, 21 times the spread of
0.019), boat 0.915 -> 0.829 ms, kitefoil 0.981 -> 0.881 ms. The gate on the final tree:
S1 3.047, 3.041 and 3.048 ms in three runs, interleaved with b6126d2 (3.430, 3.446 and
3.438 ms). Gate 4 ms. Boat 0.909 to 0.912 -> 0.827 to 0.829 ms, kitefoil 0.977 to 0.980 ->
0.879 to 0.882 ms (not slower: pass).

**The baseline change.** One ruled change (route (a); `tests/baseline/rulings.md`, section of
2026-12-11, a digest per craft, the 5 prefixes of the change of stage 5): 1152 keys below
`sim/warp` of 6 crafts, 0 outside it. The key arrays are byte-equal to those of the study V1.
Against main df1b94c (kernel joining and fast math together), the largest change of each row of
19.40 item 3 (margin): loads and flow 9.33e-05 (0.93); Jacobian 6.33e-05 (0.63); eigenvalues
7.71e-04 1/s (0.77); trim angles 6.6e-08 rad (0.01); values near zero 4.01e-04 N (0.40); 0 keys
out of band. Against b6126d2 the largest margin is 0.19 (eigenvalues). `NONE_DIGESTS` of
`test_image_twin.py` is written again with the same ruling.

**The rank-ratio guard.** The ratio of the singular values of the two rank-deficient boat flap
columns (fp32 noise) moved 1.5675e-6 (2026-11-27) -> 3.865e-6 (kernel joining) -> 4.719e-6 (fast
math V1). The old guard (3 x a pinned `RANK_RATIO` below 0.1 x `RANK_TOLERANCE` = 1e-5) cannot pass
at 4.719e-6 (1.416e-5). Ruling A of Denis (2026-12-11): the test checks the measured ratio itself,
`ratio < 0.1 x RANK_TOLERANCE`. This is the form that 19.35 item 8 states (the deficient ratio more
than a decade below the tolerance). The 3 times allowance and the `RANK_RATIO` constant are deleted;
`RANK_TOLERANCE` 1e-4 is kept. With fast math the ratio is 21 times below the tolerance, and the
test passes. The headroom to the guard (1e-5) is 2.1 times (4.719e-6); the ratio is fp32 noise that
moved about 3 times over two changes (1.5675e-6, 3.865e-6, 4.719e-6).

**The free-surface record.** Its S1 part was run again on the clean commit 8b1d0e3 (src of 373b5fe):
"wave factors" 3.036 ms (19.41: 3.423), "none factors" 1.742, "image factors" 2.807, "wave coupled"
3.282. `S1_RULING` names fast math V1. S2 was run again on clean d7c0171 with fast math V1: heave
worst residual 4.66e-07 (4.30e-07 before), roll 3.41e-07 (3.35e-07), 0 steps above the band 1e-5.

**The edge case.** A point less than about 1e-19 m from a segment end, with no core (its squared
distance is a denormal in fp32): 0 under FTZ; IEEE gives inf, NaN or a value near 1e18. This cannot
occur at fp32 positions near 1 m (numpy fp32 emulation; the device probe checked 1e-20 m).
Controller ruling: the case is recorded as a docstring line in `_velocity_kernels.py`, with no test,
because it is unreachable at craft scale.

**Waits for Denis.**

1. The band budget: against main, loads and flow uses 0.93 of its row (kernel joining alone:
   0.78).

**Next.** As 19.41: on his word, merge, then the next step-time design or stage 4 (beams).

### 19.43 The preconditioner made again on the device: built (2026-12-13)

*What this section is.* The design
`docs/superpowers/specs/2026-12-12-preconditioner-on-device-design.md` (Denis 2026-12-13: band D1
and decision D2 approved), plan
`docs/superpowers/plans/2026-12-12-preconditioner-on-device.md` (branch `precond-device`). It
amends 19.27 decision 5 and decision D-a of 19.40, and closes point 1 of "Open, for Denis" of the
sea design, section 14. The detail is in section 8 of the design. The branch merges only on his
word.

**The rule** (design section 3). Only with the cut; with `free_surface="none"` each bit stays. One
kernel (`invert_blocks` in `solver/device/_precond_kernels.py`; the launch is in
`solver/device/precond.py`) makes the own block of a rigid group again from the matrix of
the step (Gauss-Jordan with a row pivot, fp32; a block that it cannot invert becomes the
identity). Trigger 1: the dry set of the group changed since its block was made (in the graph,
no health line). Trigger 2: the solve missed `RESIDUAL_BAND`; the step runs again one time with
each block made again (`PRECONDITIONER_LINE`). This replaces the host `group_inverse` of a repair
(about 70 ms, before 19.43). The first step of a state does not change, so a march with no
dry-set change and no miss keeps each bit. The kernel steps and the triggers are designer
choices with no source; cost if wrong: a step keeps `RESIDUAL_LINE`.

**Measured in the build** (`docs/validation/sea_step_time.md` as made by the run on d25eef6;
plan C made the page again, see 19.44: MiniPOC, body held under a moving
wave plane, 1000 steps of 5 ms, 3 runs, basis `engine.step`; before 19.43 in brackets). Gate
case, the sea of 450 components: 10 steps ran again (31), median 2.98 ms, worst step 7.39 ms
(151), largest lag 2.39 ms (1529). Band D1 passes on this basis; the verdict of record is check S2
of plan C (named S1 in plan C, ruling C10: see the sea design, section 15). No step is outside `RESIDUAL_BAND` in the six cases. The loads change by at most
9.0e-7 of the largest load (measured on the two crossing marches of the tests); 0 of 694 values of
P2 differ at the printed precision of the record.

**Limits** (design section 6). No measured way gives each step under 4 ms. A step that makes the
block of 128 rings again takes 4.2 to 4.5 ms (prototype); in the build the largest step with a
block made and no second run is 4.47 ms (run on d25eef6; 19.44). The worst step of a case with
steps that run again is 6.7 to 8.2 ms (four cases). The kernel time grows with the block size
(195 rings: 4.27 ms, prototype). Not measured: the POC, a free flight in a sea (check S2 of plan
C (named S1 in plan C, ruling C10: see the sea design, section 15)), runs longer than 1000 steps. Open points: design section 8.

### 19.44 A free flight in a sea: built (2026-12-13)

*What this section is.* Plan C of stage 6 (`docs/superpowers/plans/2026-12-13-sea-flight.md`,
approved by Denis 2026-12-13, branch `sea-flight`). Merged to `main` on 2026-12-13 on his word
("merge"). The
record is section 15 of the sea design (`2026-12-11-sea-design.md`): the checks, the rulings, what
was not done and the open points.

**The rule.** `sim.advance(state, command, sea=sea)` makes one sea step on the host for each call:
the frame of the body at the start of the step, the plane fitted to the sea, the rows. The engine,
the pods, the junctions, the strut section at the waterline and the propeller add the water velocity
of the sea at their points. The decay depth of that velocity is the depth below the plane of the
step (not less than 0), for each `free_surface` value. With a free surface the plane is also the
pose of the flow step, the clip of the buoyancy volume (the loft volume below the plane, along
gravity) and the place of the strut waterline. With `free_surface="none"` the plane gives the decay
depth only: the buoyancy is that of the whole loft volume and there is no strut drag at the
waterline. The prescribed march calls the same host loads. `Outputs.sea` is the record of the step.
The Warp engine captures the graph of a step with a sea at the build. With no sea nothing changes.

**Measured** (sea design section 15). S1, the verdict of record of band D1 (the MiniPOC held at
its trim, basis `sim.advance`, gate case 450 components, worst of 3 runs of 1000 steps): median
3.723 ms, largest step 8.06 ms, largest lag 3.06 ms, 0 faults: PASS. The sea of 675 components
(reported, not gated): largest lag 11.82 ms, above the 10 ms of the band. F1 (the MiniPOC held in
a sea, 4 headings, 20 s): no fault. F2 (the two engines in a free flight in a regular sea, 400
steps): 9.0e-7 against the band 1e-5.

**The page of the step time was made again.** Plan C made the whole page
`docs/validation/sea_step_time.md` again on 242a4cf (commit f1a9b2e). Its sections on the basis
`engine.step` now give, for the gate case (450 components, worst of 3 runs): 10 steps ran again,
median 2.976 ms, worst step 7.36 ms, largest lag 2.36 ms; for the 675 case a worst step of
7.67 ms; the largest step with a block made and no second run 4.50 ms (all measured). The values
in 19.43, in section 8 of the preconditioner design and in section 14 of the sea design (7.39,
7.64, 2.39, 4.47 and 3.41 ms) are those of the run on d25eef6 (the page on `main` 5153101).

**Correction of 19.43.** 19.43 says that the verdict of record is "check S2 of plan C", and its
limits name "a free flight in a sea (check S2 of plan C)". The verdict is check S1 (ruling C10 of
plan C): the sea design names the step time S1 and the count of the steps that run again S2. S1
times the MiniPOC held at its trim, not a free flight: the MiniPOC has no controller before
stage 7.

**Limits and open points.** Sea design section 15.

### 19.45 The water of a step at the engine seam: design (2026-12-13)

*What this section is.* The design of candidate 1 of the architecture review of 2026-12-13 (the
engine seam; report in `~/claude-scratch/2026-12-13/architecture-review/`). Denis chose it ("ok
candidate 1") and answered three rounds of questions the same day, each "as recommended". Status:
DESIGN APPROVED by Denis 2026-12-13 ("ok": form 1 of the value, the 18 decisions, the amendment
of the gate). BUILT on the branch `engine-seam` the same day on his word on the plan ("ok") and
MERGED to `main` on his word ("merge", fast-forward to cd44d9b, not pushed): the block "Built" at
the end of this section, with three corrections of this text. The
plan: `docs/superpowers/plans/2026-12-13-engine-seam.md`. Terms:
`GLOSSARY.md`. The decision on the depth: `docs/adr/0001-...md`.

**The fault of today.** A flow step gets its water in three separate arguments at the seam of
`sim/engines.py` (the gust with the body origin, the pose, the sea step), each with a default.
Six callers branch on a missing pose to call a method in two forms (`trim.py:1479`,
`simulator.py:1100`, `1380`, `1517`, `advance.py:1021`, `1247`; a seventh is `fp32_test`,
`engines.py:670`: "Built", correction 1). The test fakes of the engine have
four signature forms (9 methods in 6 files). `TrimContext.engine` has the type `Any`. The wrappers'
`start` and `step` take no gust; only `prescribed` does. Two rules of the inputs ("a gust and a sea
in one step", "a pose that is not the plane of the sea step") can be broken by a caller in `sim/`
and are found only inside the solver.

**The change.**

1. *The water of a step is one value* (`Water`, new module `sim/water.py`). It is calm water or a
   gust, each with a plane or with no plane, or a sea step. A sea step holds its own plane, so a
   second plane with a sea and a gust with a sea cannot be written.
2. *`start` and `step` of the two wrappers take it as a required argument*:
   `start(state, nu, angles, water)`, `step(state, nu, angles, water)`. No default.
3. *A gust on one step is a new path at the wrappers.* The wrapper gives the gust and the body
   origin of the step to its solver, which takes them today (`StepInput.gust`,
   `DeviceEngine.start(gust, shift_m)`). The reference wrapper makes the function
   `gust.velocity_ms(points + shift_m)`: the expression of `gust_velocity` of today at that step
   (the reference step reads the gust at its own step time only, `reference/step.py:1054`).
   `Simulator.advance` does not change: no flight gets a gust from this.
4. *`captive` keeps its plane*: `captive(nu, angles, *, pose)`, `pose` required, `None` for no
   plane. It is a steady solve in calm water; a sea or a gust has no meaning there.
5. *`prescribed` keeps its march arguments*, each required:
   `prescribed(nu, angles, gust, shift, *, poses, seas)`. In 4 and 5 the required arguments
   `pose`, `poses`, `seas` are keyword-only (ruling L1 of the plan: the calls that give them by
   keyword today do not change). The solver marches below take arrays; a
   sequence of N waters would be packed and unpacked one call later. Its form is decided with one
   march above the seam (part (b), below).
6. *The seam has a written type*: one `Protocol` (`Engine`, in `sim/engines.py`) with the nine
   methods `captive`, `prescribed`, `new_state`, `start`, `finish`, `step`, `copy_state`,
   `host_state`, `state_from_host`. `TrimContext.engine` gets it in place of `Any`. The flow state
   stays an opaque value of its engine (`Any`).
7. *With a sea the wrapper gives the plane of the sea step as the pose*, for each `free_surface`
   value. With `"none"` no value of the flow reads the pose, and the plane of the decay depth
   comes from the sea step (read in the code: `reference/step.py:1040-1048`,
   `device/step.py:1214-1224`, `1262-1274`). *Corrected in the build:* this text said "the two
   solvers do not read the pose"; with a sea step each solver compares a given pose with the
   plane of the sea step ("Built", correction 2). A test of the plan proves that this is
   bit-equal to the call of today (no pose) on each engine.

**What does not change.** The two solvers (`solver/reference`, `solver/device`): their arguments,
their checks of the two rules and their marches (ADR 0001). The host loads and the buoyancy
(`terms_of(..., pose=, sea=)`, `wet_lofts(poses, plane)`): candidate 4. On the host "no plane"
means "no free surface", so the host loads will need that flag beside the water. The 26 files of
`tests/` and `scripts/` that reach the engine through private fields: candidate 2. The branch on a
missing pose in `fp32_test` (`engines.py:670`) was listed here as a call of the solver: that
was false, it calls the seam, and the build removed it ("Built", correction 1). The user
interface (`hs.Prescribed`, `sim.advance(..., sea=)`).

**The two forms of the value.** Denis chose form 1 (2026-12-13).

*Form 1: three cases.* Each case is a small frozen record; `Water` is the name of "one of the
three". The sea case is the `SeaStep` of today, with no wrapper.

```python
@dataclass(frozen=True, eq=False)
class Calm:
    plane: Pose | None            # None: no plane (free_surface="none")

@dataclass(frozen=True, eq=False)
class GustStep:
    gust: SineGust                # the gust of the case
    shift_m: NDArray[np.float64]  # (3,) the body origin in the water axes at the step
    plane: Pose | None

type Water = Calm | GustStep | SeaStep

engine.start(state, nu, angles, Calm(pose))   # calm, with or with no plane
engine.start(state, nu, angles, sea_step)     # a sea
```

*Form 2: one record with named makers.*

```python
@dataclass(frozen=True, eq=False)
class Water:
    plane: Pose | None = None
    gust: SineGust | None = None
    shift_m: NDArray[np.float64] | None = None
    sea: SeaStep | None = None    # __post_init__ refuses a gust with a sea, a plane that is
                                  # not sea.plane, a gust with no shift_m

    @classmethod
    def calm(cls, plane: Pose | None) -> Water: ...
    @classmethod
    def of_gust(cls, gust, shift_m, plane) -> Water: ...
    @classmethod
    def of_sea(cls, step: SeaStep) -> Water: ...
```

| | Form 1 | Form 2 |
|---|---|---|
| The two rules | cannot be written: no field for the wrong pair | a check at run time |
| A wrapper reads it | `match` on three cases, checked by the type checker | four fields |
| A sea | `sea_step` itself | `Water.of_sea(sea_step)` |
| New names | `Calm`, `GustStep`, `Water` | `Water` |
| Candidate 4 (host loads) | takes the same union | takes the same record |

Recommended: form 1. Decision 3 of round 1 asks that the value makes the two wrong pairs
impossible; only form 1 does this in the type. Its cost is two more names.

**The tests.**

- New, `sim/water.py`: the cases and what each gives to a solver.
- New, a gust on one step, on each engine: `start` and `finish` over N steps from `new_state()`
  with a gust are bit-equal to `prescribed` with that gust. Two settings: `"none"` (no plane) and
  `"image"` (a gust with a plane, as `simulator.py:1517` allows). Not with `"wave"`: its march
  starts from the seed of a steady solve (`engines.py:356-366`), a state that `new_state()` does
  not make; stated, not tested.
- New, change 7: with `"none"` and a sea, the pose `sea.plane` is bit-equal to no pose, on each
  engine.
- The fakes get the one signature in the same commit as the seam (no shim). A fake stays partial
  (1 to 7 of the nine methods). The fakes go in by `dataclasses.replace(context, engine=...)` (11
  places) and one `monkeypatch.setattr`; the type checker reads neither.
- Each direct call of `start`, `step`, `captive` and `prescribed` of a wrapper in `tests/` and
  `scripts/` gets the required argument.

**The probe** (measured 2026-12-13 in a throwaway worktree of eee1c50, deleted; logs
`seam-probe-typecheck.log` and `seam-probe-typecheck2.log` in
`~/claude-scratch/2026-12-13/architecture-review/`). The new signatures and a `Protocol` of the
nine methods on `TrimContext.engine`, then `pixi run typecheck`: 48 errors of a call in 13 files
(4 of `src`, 1 script, 8 of `tests`), no error at a place where a fake goes in, no error where
the context is built (the two wrappers satisfy the `Protocol`). One error of another kind:
`tests/sim/test_sea_flight.py:394` reads the device engine inside the wrapper through the
`Protocol` type; it needs a cast. The type check does not see a call on a receiver of type `Any`
(for example the about 15 calls of `tests/sim/test_engine_split.py`): those fail in their test at
run time. The plan names three nets: the type check, the focused tests, and a hand list for the
scripts and the slow tiers.

**The gate: no result changes** (decision 6 of round 1, with one amendment for Denis).

1. `tests/baseline`: 0 changed keys (the trim and the 5 steps of the march from it, on each
   engine). It holds no sea and no gust.
2. The sea path. *Corrected 2026-12-13:* part `f1` of `scripts/validate_sea.py` is a prescribed
   march (`sim.prescribed`), so it proves `prescribed` only, whose body does not change. The
   proof of a flight is a digest of N steps of `sim.advance`, in a sea and in calm water, made by
   one script on the base and on the head: equal bits (Task 3 of the plan). Part `f1` run again,
   bit-equal to `docs/validation/sea.json`, stays as the check of `prescribed` with a sea. F2
   runs in `test-reference` at the end.
3. The gust path: `prescribed` keeps its form; its tests of today, not edited.
4. *Amendment.* The answer of round 1 said "twin tests not edited". With the required argument a
   twin test that calls a wrapper gets one more argument in its call
   (`tests/sim/test_sea_flight.py:388-404`, `tests/validation/test_trim_engines.py:90`,
   `tests/sim/test_engine_split.py`). The rule becomes: no asserted value and no band of a twin
   test is edited; a call gets the water argument. *Made exact for the plan (2026-12-13, after
   his "ok"; the plan states it at its top for his review):* a call of the seam changes form (the
   water for `start` and `step`; `pose`, `poses`, `seas` for `captive` and `prescribed`), and an
   assertion on what the seam was given changes form (a spy that kept `(pose, sea)` keeps the
   water: `tests/sim/test_sea_flight.py:392-393`, `tests/sim/test_free_surface_cases.py`). No
   asserted result and no band changes. `tests/validation/free_wake_craft.py:160`, named here
   before, calls the device engine and not the seam: it does not change.
5. The calm step, A/B in one session (base against head, as at the end of plan C): the change is
   inside the spread.
6. The kept results on disk go cold one time (the code id changes).
7. The whole tiers one time at the end: `test-all`, `test-reference`, lint, type check.

**The decisions of Denis** (2026-12-13, three rounds, each "as recommended").

1. The first step is the value at the seam only (part (a)). One march above the per-step seam
   (part (b)) is a separate decision.
2. The value holds the water of the step (the plane, the sea step, the gust), not the velocities
   and the angles.
3. The value makes impossible "a plane that is not the plane of the sea step" and "a gust and a
   sea in one step". "A free surface needs a plane" stays in the engine.
4. The seam gets a `Protocol` in place of `Any`.
5. The files that reach the engine through private fields stay (candidate 2). The fakes move in
   the same commit.
6. The gate is "no result changes" (above; item 4 of the gate amends its words).
7. The depth is the wrapper seam only; the solvers keep their arguments and their checks (ADR
   0001).
8. `start` and `step` give a gust to the engine: a new path with one test for each engine.
9. `captive` keeps its plane argument and does not take the value.
10. The water argument is required: no default, "no plane" is given by name.
11. The term is "the water of a step", the type name `Water` (`GLOSSARY.md`).
12. `prescribed` keeps its march arguments in this step, each required.
13. Part (b) is decided after part (a) is merged, with the time of a solver march against a loop
    of steps through the seam measured first (no file states it today).
14. One `Protocol` of the nine methods; the fakes stay partial. Cost: the type checker does not
    guard the signature of a fake; a fake with an old signature fails in its test at run time.
15. The value lives in `sim/` (the solver does not read it; `sim` may import the sine gust of
    `case`, `solver` may not).
16. No parallel design agents; the two forms are shown here for his choice.
17. One ADR records the depth decision (`docs/adr/0001-...md`).
18. Delivery: this section, then a plan in `docs/superpowers/plans/`, then a subagent-driven build
    on a branch in a worktree under `~/claude-scratch/2026-12-13/`, the whole tiers one time at
    the end, merge on his word.

**Limits, stated.** The two rules stay written in three places (the value, the reference step,
the device step). The seam has two forms for the water until part (b): the value for one step,
arrays for a march. A gust on one step has no user: no case and no flight gives one. The type
checker does not guard the fakes.

**Built (2026-12-13).** Branch `engine-seam`, three commits on 990cfad: 2207854 (the value),
5284168 (the seam, one commit, 30 files), 73aac54 (the fix wave of the whole-branch review:
docstrings, comments and one test line), then two text commits. Status: MERGED to `main` on
2026-12-13 on the word of Denis ("merge"), fast-forward to cd44d9b; the worktree and the branch
are deleted. Records:
`~/claude-scratch/2026-12-13/engine-seam-sdd/` (ledger `progress.md`, briefs, reports, reviews,
`gate/`, the tier logs).

*What the tree has now.* `sim/water.py`: `Calm`, `GustStep`, `Water = Calm | GustStep | SeaStep`,
`solver_arguments(water) -> (gust, shift_m, pose, sea)`. The two wrappers:
`start(state, nu, angles, water)`, `step(state, nu, angles, water)`,
`captive(nu, angles, *, pose)`, `prescribed(nu, angles, gust, shift, *, poses, seas)`, no
default. `Engine` (a `Protocol` of the nine methods) is the type of `TrimContext.engine`. No file
under `src/hydrosandbox/solver/` changed.

*Three corrections of this section* (faults of the text of the controller, found in the build):

1. **`fp32_test` calls the seam.** "What does not change" says that its branch on a missing pose
   (`engines.py:670` of the base) calls the solver. It calls the `captive` of the wrapper
   (`WarpEngine.__init__` gives `self.captive`). So seven callers branched, not six, and the
   build removed the seventh too (ruling F5). The type check of the probe did not see it: the
   argument has the type `Callable[..., EngineRun]`. The plan has the same false sentence in
   Task 2, step 4.
2. **Change 7: the solver does read the pose with `"none"`.** With a sea step each solver
   compares a pose that is given with the plane of the sea step, for each `free_surface` value
   (`reference/step.py:1029-1038`, `device/step.py:1266-1272`). With `"none"` no value of the
   flow, no stored key of the state and no health line reads it (by reading, the whole-branch
   review; and the digests below). Two consequences: the comparison is new work on a sea step
   with `"none"` (a few microseconds, estimate, not measured; not in the calm A/B), and a plane
   with a value that is not a number would give `ValueError` in place of a flow fault (not
   reachable, by reading).
3. **Gate item 2** was corrected before the build (part `f1` proves `prescribed` only).

*The gate: no result changes.*

| Check | Result |
|---|---|
| `tests/baseline` (fast part) | 116 passed, 0 changed keys (measured, task 2, on 5284168) |
| A flight, base 990cfad against head 5284168, sha256 of each step of `sim.advance` | 480 steps for each tree, 0 differences (measured): Warp MiniPOC held at its trim, 200 steps in the gate sea (450 components) and 200 in calm water; Warp boat with `"none"`, 20 in a sea and 20 calm (the path of change 7); reference boat, 20 in a sea and 20 calm. Wrench, flight values, health lines and trim values |
| Part `f1` (`prescribed` with a sea) on the head | 16 of 608 leaves differ from `docs/validation/sea.json`, each a time or version field. The record rounds its floats: equal at the precision of the record, not proven bit for bit |
| Calm step, A/B in one session (ABBA ABBA, the wrapper timed) | `sim.advance` 3.0450 ms to 3.0471 ms, +2.1 us, spread 14.4 and 9.2 us; `engine.step` 2.6772 ms to 2.6747 ms, -2.5 us, spread 12.8 and 6.8 us: inside the spread (measured). Device memory 776 MiB on both trees |
| The fix wave changed no code of `src` | the syntax tree of each of the 4 changed files, with the docstrings removed, equals that of 5284168 (measured, two independent checks) |
| Whole tiers on the code tree 73aac54 | `test-all` 4031 passed, 1 skipped, 24 xfailed, 0 failed, 763 s (4014 passed before the branch; the 17 more are the new items); `test-reference` 17 passed, 768 s, with the twin flight in a sea (F2); lint clean; type check 0 errors (all measured) |

The kept results on disk go cold one time (the code id changes).

*The new tests.* `tests/sim/test_water.py` (5 functions, 6 items, 0.03 s) and
`tests/sim/test_engine_water.py` (5 functions, 11 items; the longest item 0.84 s, measured). A
gust at each step through the seam gives the bits of `prescribed` with that gust, on each engine,
with `"none"` and with `"image"`. With `"none"` a sea step through the seam (the pose is its
plane) gives the bits of the march with no pose, on each engine.

*Edits of tests that were there before.* By the words of the gate:

- The form of a call of the seam: 29 calls found by the type check, 33 calls and 4 fakes by hand
  (receivers of type `Any`, which the type check and the probe do not see; 6 of the calls and 1
  fake were not in the lists of the plan).
- Assertions on what the seam was given: `tests/sim/test_sea_flight.py` (the spy keeps the
  water; nine assertion lines written again; one deleted at `:173`, "the pose that came with a
  sea step is its plane with a free surface, else none": true by construction with the value);
  `tests/sim/test_free_surface_cases.py` (the spy reads `water.plane` and asserts `Calm`);
  `tests/sim/test_prescribed_pose.py`.
- **A third kind, outside the words of the gate:** three added lines
  `assert out.drag is not None` (`tests/sim/test_trim_force_x.py:110`, `:396`,
  `scripts/validate_stage2a.py:2384`). The typed engine makes the type checker ask for them.
  They assert no result.
- No asserted result, band, stored value, digest or baseline key changed.

*Rulings of the plan and of the build* (each with its cost if it is wrong; ledger `progress.md`).

- **L1.** `pose`, `poses`, `seas` are keyword-only. Cost: one edit of a signature and its calls.
- **L2.** `tests/sim/test_sea_flight.py` reaches the device engine inside the wrapper with a
  cast. Cost: one line.
- **F1.** A test file makes its own small values; no import from another test module. Cost: a
  few lines written twice.
- **F2.** A new default-tier test above about 10 s: fewer steps first, then the mark
  `validation_slow`. Not used: the longest new item is 0.84 s.
- **F3.** A bit-equal assertion that fails is not weakened. Not used: none failed.
- **F4.** The test of the type of the seam has one run-time assertion. Cost: none.
- **F5.** `fp32_test` always gives `pose=`; its branch goes; two fakes of
  `tests/sim/test_engine.py` take the keyword. No local function with a default. Cost: two fakes
  edited back.
- **F6.** One fix wave after task 3, text and one test line, with no code path of `src` changed,
  so that the proofs made on 5284168 hold for the head. Cost: the proofs run again.
- **F7.** One more digest part: Warp with `"none"` in a sea (the path of change 7 had no proof
  of base against head). Cost: a few minutes of GPU.

*Reviews.* Task 1: clean (2 minors). Task 2: clean (4 minors). Whole branch (most capable model,
reading only): ready to merge with fixes, 0 Critical, 1 Important (correction 2 above, at five
places of the docstrings), 10 Minor; the fix wave did the Important and three minors; its scoped
re-review: 4 of 4 addressed, no new problem.

*Not done, stated.*

- A gust on one step with `"wave"` is not tested (design, above). A gust on one step has no user.
- `GustStep` checks the shape of `shift_m` only: no copy, no check of finite values.
- The sea test of `test_engine_water.py` asserts the part wrench only.
- Two test lines are longer than 100 characters (`tests/sim/test_linearize.py:130`,
  `tests/solver/reference/test_image.py:325`); the lint does not check `tests/`.
- The subject of commit 5284168 says "7 new tests"; its new file has 5 functions and 11 items
  (no amend, by rule; the subject of 73aac54 says it).
- The time of a sea step was not measured again (S1 of the sea design is of 242a4cf).
- `scripts/validate_stage2a.py`: its two changed calls of the seam and its added assertion were
  read by two reviewers and compiled, not run (the script is a long validation run).
- Each changed test of a slow tier ran: the five `reference_slow` tests of the changed files
  are in the 17 tests of `test-reference` (collected with the marks of the tier); no changed file
  has a test with the mark `tables`.
- The docstring of `tests/sim/test_engine_split.py` says that a reference step of the boat costs
  about 0.5 s; the new tests suggest about 0.03 s (estimate). Not changed.

*Open points for Denis.*

1. The merge of `engine-seam`: done 2026-12-13 on his word.
2. The three added `assert out.drag is not None`: a kind of edit that the gate words did not
   name.
3. A dead default `pose=None` on `Simulator._trim_captive` (`simulator.py:1371`; no caller
   leaves the pose out) and on `trim.settle` (`trim.py:1450`; callers use it): the seam has no
   default now, these two functions above it still have one.
4. `fp32_test` takes `Callable[..., EngineRun]`: the cause of correction 1. A small `Protocol`
   would let the type checker guard it.
5. In `ReferenceEngine.prescribed` the local name `water` holds the gust function, and the gust
   expression is written two times (`engines.py`, `start` and `gust_velocity`).
6. Part (b), one march above the per-step seam: the time of a solver march against a loop of
   steps through the seam is to be measured first (decision 13).
7. The agent of task 3 waited about 45 minutes for a notice that did not come; the controller
   saw it only on a status question. Wall time lost, no result touched.

**Part (b), measured and not built (2026-12-14).** The time of one call of `prescribed` (the
solver march) against a loop of `step` through the seam, time per step = wall time of the whole
window / steps, `main` at 09c84bb, calm water, constant motion, no fault:

| engine, craft | free surface | steps | march ms | loop ms | loop plus stacking ms | reading |
|---|---|---|---|---|---|---|
| Warp, MiniPOC 6 m/s | `"none"` | 400 | 1.299 | 1.294 | 1.294 | the loop is 4 to 5 us faster, just outside the 3 us spread |
| Warp, MiniPOC 6 m/s | `"image"` | 400 | 2.492 | 2.490 | 2.502 | inside the spread |
| reference boat | `"none"` | 20 | 55.5 to 57.9 | 56.7 | 56.1 | inside the spread |
| reference boat | `"image"` | 20 | 110.0 to 112.2 | 109.8 | 110.1 | inside the spread |

The wrench and the strip forces of the march and of the loop are equal bit for bit. Limits:
`"wave"` not measured (the seam cannot make the seeded start state of ruling P7), one craft for
each engine, no fault, no gust, no sea, 4 runs on Warp and 2 on the reference. Record:
`~/claude-scratch/2026-12-14/seam-march-time/report.md`. So the time does not decide.
Decision (Denis, 2026-12-14, "ok as recommended" on question 7 of the grilling on candidate 3):
part (b) is not built now. It opens again when a change of the march must be written two times
(in the solver march and in the loop of steps). This closes the open point 6.

**Waits for Denis.** The open points 2 to 5 and 7 of the block "Built". Next by his order:
candidate 3 (a health line as data) before the ROS node.

### 19.46 A health line as data: design (2026-12-14)

*What this section is.* The design of candidate 3 of the architecture review of 2026-12-13
(report in `~/claude-scratch/2026-12-13/architecture-review/`). Denis chose it after candidate 1
("ok continue", 2026-12-14) and answered three rounds of questions the same day: 26 questions,
each "as recommended", question 1 after his correction (a pinned text is a guard against an
accident, not a reason to keep a worse text). Status: DESIGN APPROVED by Denis 2026-12-14
("yes": the eleven items marked **[D1]** to **[D11]** as written). The plan:
`docs/superpowers/plans/2026-12-14-health-line-as-data.md`, approved the same day ("yes").
Terms:
`GLOSSARY.md` (section "The health of a result"). The decision on the depth:
`docs/adr/0002-a-health-line-is-data-from-the-solver-up.md`. Facts, read and run on `main` at
09c84bb and 3dd96f8: `~/claude-scratch/2026-12-14/health-line/facts.md` and `design-facts.md`
(the rows A1 to A72 below are the rows of `design-facts.md`, section A).

**The fault of today.** A health line is a text in a tuple. The code makes the text from a flag,
a count or a value, and then reads its own text back.

- 6 places in `src` parse a line (`reference/march.py:156-178`, `:241`;
  `reference/waves.py:289-299`; `simulator.py:1611`; `project/sensitivity.py:335-342`), and 5
  places remove repeats by equal text (`trim.py:1078`, `:1496`, `:1508`; `linearize.py:357`;
  `actuators.py:212`).
- The scripts hold about 25 parse places (3 regular expressions in `scripts/validate_sea.py`)
  and read the private `sim._build_health` at 9 places; the tests read it at 7 places.
- "Which steps had this" has four rules with four texts, plus one suffix for the struts.
- 11 places put a step number in a text, from 5 counters with 2 bases (0 and 1).
- The place of a line in the tuple is its kind: `src` builds four orders and states them in
  docstrings ("the fault last", "the build lines last", "`FP32_LINE` last", "the seed lines
  first"), and the tests read a line by its place at 36 places.
- Two lines hold other lines in their text: the start-state line of a march in waves (A21) and
  the flow fault line of a flight (A60).
- A flight step gives each line again at each step, and no rule groups them for a logger (open
  point 12 of the sea design, section 15).
- 71 test assertions match loose words; 9 test statements parse a step range or a count.

**The change.**

1. *A health line is a record* (`HealthLine`, new module `hydrosandbox/health.py`, standard
   library only, layer 0 of the import table). It holds its kind, its text, its subject, at most
   one number, its origin and its step. The code that finds a condition makes the record there,
   in the two solvers also (ADR 0002). On the device the kernels write flags and counts as
   today; the host functions that make text today (`step_health`, `cut_health`, `wave_health`)
   make records.
2. *A kind has a name* (`Kind`). A test, a script or a node asks "is this kind present"; no code
   matches words. The words of a line stay beside the code that finds the condition: the
   template constants of today stay where they are, and each gets its kind beside it. A text
   that the two engines make with the same words has one template and one kind.
3. *One function groups, one function makes the text.* `grouped(lines)` gives one group for
   each condition, with the first step, the last step, the number of lines and the worst line.
   `texts(lines)` gives the text of each group in one stated order. The four grouping rules,
   the strut suffix, the 5 places that remove repeats and the 6 parse places are deleted.
4. *A result stores the records.* Each result that has `health` today gets `health_lines` (the
   records, not grouped) and keeps `health` (the text, made from the records when it is read).
   A march stores the lines of each step.
5. *One step counter, from 0.* The step of a line is the row of the result arrays. A flight
   step says which step it is (`Outputs.step`, new). The text of a step line holds no step
   number; the step words come from the text function.
6. *No text inside text.* A line of the start-state solve keeps its kind and has a flag. A flow
   fault of a flight gives the engine lines as lines of their own beside one fault line. A
   state with a fault keeps the fault record, not its text.
7. *The order is not a contract.* The text function gives the faults first, then the run lines,
   then the step lines in the order of their first step, then the build notes. No code and no
   test reads a line by its place.
8. *The known bad texts are corrected* ("The texts that change on purpose", below).

**What does not change.** The physics: each wrench, each flight value, each trim and each
linear model is bit-equal (the gate). The conditions: which condition gives a line, and each
limit and band. The words of each line outside the list of changes below; the lines with many
values keep their text as their content (decision 2). The build notes: their 108 frozen
baseline texts and the 48 frozen counts of lines (run 2026-12-14: 48 of 48 equal to the code of
today, and 0 move under this design). `hs.status`, the CLI, the studio and the editor (they
show no health today). No level of severity (decision 5). No memory in the flight state
(decision 6).

**The record** **[D1: the names, the fields and the public place]**.

```python
# hydrosandbox/health.py

type Origin = Literal["build", "run", "step"]
# "build": a build note, made one time at the build and true for each result
# "run":   a run line, made one time for a case, a march, a trim or a linear model
# "step":  a step line, made at one step

@dataclass(frozen=True)
class Kind:
    name: str              # "wake_on_plane": what a test, a script or a node compares
    fault: bool = False    # a line of this kind says that the step or the solve gave no result

    def line(self, text: str, *, subject: tuple[str, ...] = (),
             number: float | None = None) -> HealthLine: ...   # a run line (see below)

@dataclass(frozen=True)
class HealthLine:
    kind: Kind
    text: str                        # the words, with no step words
    subject: tuple[str, ...] = ()    # what the line is about: part, strips, section, command
    number: float | None = None      # the size of the condition: larger is worse
    origin: Origin = "run"
    step: int | None = None          # the step (from 0) of a step line; None for the others
    start_state: bool = False        # the line comes from the start-state solve of a march

    def document(self) -> dict[str, object]: ...   # plain values, for a file

@dataclass(frozen=True)
class Group:
    line: HealthLine       # the worst line of the condition, or the first
    first: int | None      # the first and the last step; None when the lines have no step
    last: int | None
    count: int             # the number of lines of the condition

def at_step(lines, step) -> tuple[HealthLine, ...]    # the lines as step lines of `step`
def build_notes(lines) -> tuple[HealthLine, ...]      # the lines as build notes
def grouped(lines) -> tuple[Group, ...]               # one group for each condition, in the order
def texts(lines, *, steps: bool = True) -> tuple[str, ...]       # the text of each group
```

- *The origin is set by the code that knows it.* The code that finds a condition calls
  `kind.line(...)` and does not know if it runs in a captive solve or at a step. The march and
  the flight step call `at_step` on the lines of a step. The build calls `build_notes` on its
  lines. So a step line of a result always has its step, and no solver step needs a step number
  (as today: "the caller counts its steps", `engines.py:186`).
- *The origin is a plain word*, not an enumeration: the warm-against-cold tool of the tests
  (`tests/baseline/record.py:240-264`) walks dataclasses of plain values and refuses another
  type.
- *The subject* is a tuple of names: the parts of a cut line, the part and the strips of a
  section line, the part and the section of a table note, the command of an actuator line, the
  value that is not a number of a fault. For rows A27 and A28 the subject holds the part AND
  the section, and for A28 the side also: two parts can share one section and one part can
  have 16 (run 2026-12-14). With the side in the subject, and with build notes that are not
  put together, no frozen count moves; with the side left out, one would (`reference_boat`
  `sim/result/prescribed/lines`, 8 to 7).
- *A condition* is `(kind, subject, origin, start_state)`. Two kinds are equal when their
  fields are equal, so a record read from a file gives an equal kind with no table of kinds.
  A test proves that no two kinds of `src` have one name.
- *Public place.* `hydrosandbox.health` is a public module (a new section of
  `docs/interface.md`), because a logger of a flight calls `grouped` and `texts` (decision 6).
  `hs.HealthLine` is exported for the types of the results. The internal fields that hold
  lines are named `health_lines` also (today `health`, `lines`, `notes`).
- *`health` stops being a field.* On each public result it is a value made from
  `health_lines` when it is read, so the result is built with `health_lines=` and no more with
  `health=`. `src` has 19 places with `health=`; `tests` and `scripts` have 5 lines in 4 files,
  2 calls of `EngineStep(...)` and 2 of `LinearModel(...)`. The test fakes that give a tuple
  with a health text in it (an engine fake, a captive fake with `"test line"`) are not counted;
  the plan searches them.

**The number and the worst line** **[D2]**. The number is the size of the condition, and larger
is worse for each kind:

- a count (A12 the free wake nodes on the plane, A14 and A15 the wave part, A63 the fit points
  above the sea);
- the distance of a value past the limit that it broke, `abs(value - limit)`: the rule of
  `DragCheck.march_lines` of today (`validity.py:407`). A residual that is not a number has the
  size infinity (the store writes it: `store.py:455` uses the JSON of Python, which keeps
  `Infinity`).

The worst line of a condition is the line with the largest number, and the first line when no
line has a number. This makes question 14 exact: "its count or its worst value" becomes "its
count or its distance past the limit", because 8 kinds compare a value with a range of two
limits (the three section kinds, the advance ratio, a command, the speed range, the period
range of a sea, the trim limits),
where "the largest value is the worst" is false. The value and its limit stay in the text. The
rule "the worst line stands for the condition" has no source (`march.py:214-216` says so for
the count of today); the cost if wrong: a group shows the worst single step, not a sum or a
mean over its steps. One rule replaces three of today: the largest count (`health_lines`), the
worst event (`DragCheck.march_lines`) and "the values of the first" (the strut suffix).

**The text of a group** **[D3: the exact words]**. `T` is the text of the worst line.

| the lines of the condition | text |
|---|---|
| one line with no step (a run line, a build note) | `T` |
| a line of the start state | `start state (the steady solve of step 1, plan ruling P7): T` (the words of today) |
| one step | `step 12: T` |
| consecutive steps, an equal text at each step | `steps 12 to 40: T` |
| consecutive steps, a number that differs | `steps 12 to 40, worst at step 31: T` |
| consecutive steps, no number, texts that differ | `steps 12 to 40, values of step 12: T` |
| steps with gaps | `37 steps from 12 to 4000` in place of `steps 12 to 40` in the three rows above |
| lines with no step that repeat (a trim, a model, an actuator step) | `T` (question 23: no step words; the count is in the group) |
| the lines of one flight step (`texts(lines, steps=False)`) | `T` |

- `Outputs.health` is `texts(lines, steps=False)`: each line of a flight step is a line of the
  step `Outputs.step`. A state with a fault stays at the step that it did not make
  (`State._steps` moves only at the end of a step that was made, `advance.py:1396`), so each
  later call has the `Outputs.step` of the fault and gives the fault record again.
- A build note is a group of its own: build notes are not put together.
- The order: the groups of a fault kind; then the run lines (the start state first); then the
  step lines by first step; then the build notes. In each class the order of the lines given.

**The kinds** **[D4: the names]**. 61 kinds for the 72 forms of words of today. Columns: the
rows of `design-facts.md`; O = the origin where the line is made (b build, r run, s step, s+r a
step and a captive solve); the subject; N = the number (c a count, d a distance past the limit,
- none); "fires" = how a test makes the line today (run: through a solver or a simulator; run+p:
with a patch that forces the cause; direct: a call of the function that makes the text; none).
A kind marked F is a fault.

| kind | rows | O | subject | N | fires |
|---|---|---|---|---|---|
| `part_shallow` | A1 | s+r | parts | - | run, both engines |
| `foil_cuts_surface` | A2 | s+r | parts | - | run, both |
| `strut_cuts_surface` | A3 | s+r | parts | - | run, reference |
| `no_forward_motion` | A4 | s | - | - | run, both |
| `no_wake` | A5 | s | - | - | run, both |
| `not_a_number` F | A6 to A10 | s+r | `nu`, `angles`, `gamma`, `the loads` or `the wake` | - | run and run+p, both; `the wake` on Warp: direct |
| `singular_matrix` F | A11 | s | - | - | run+p, reference |
| `wake_on_plane` | A12 | s | - | c | run, reference; Warp: text only |
| `preconditioner_made_again` | A13 | s | - | - | run, Warp |
| `wave_depth_floor` | A14 | s+r | - | c | direct |
| `wave_table_end` | A15 | s+r | - | c | direct |
| `wave_low_speed` | A16 | s+r | - | - | run, Warp; direct |
| `lift_coupling_residual` | A17 | s+r | - | d | run, both |
| `solve_residual` | A18 | s+r | - | d | run, Warp |
| `wake_buffer_full` | A19 | s | - | - | run, Warp |
| `junction_patch_sign` | A20 | s+r | - | - | run+p, Warp |
| `start_state_skipped` | A22 | r | - | - | run, both |
| `fp32_differs` | A23 | b | - | d | run+p, Warp |
| `junction_without_core` | A24 | b | the pairs of parts | - | run, both |
| `propeller_on_joint_frame` | A25 | b | propeller | - | run |
| `viscous_setting` | A26 | b | - | - | run |
| `drag_table_low_confidence` | A27 | b | part, section | - | run |
| `drag_table_open_sweep` | A28 | b | part, section, side | - | run |
| `lift_fit_low_confidence` | A29 | b | section, cell | - | direct |
| `junction_not_a_strut` | A30 | b | the two parts | - | run, baseline only |
| `junction_thin_strut` | A31 | b | the two parts | - | run |
| `hinge_free_setting` | A32 | b | - | - | direct |
| `hinge_lift_gap` | A33 | b | part, section | - | direct |
| `hinge_gap_not_checked` | A34 | b | part, section | - | direct |
| `hinge_empty_cells` | A35 | b | part, section | - | direct |
| `wave_part_unsteady` | A36 | b | - | - | run, both |
| `rotation_with_straight_wake` | A37 | r | - | - | run, both |
| `pose_no_effect` | A38 | r | - | - | run, reference |
| `flow_from_trailing_edge` | A39 | s+r | parts | - | run, both |
| `section_stall` | A40 to A42 | s+r | part, strips | d | run (A40 reference, A42 Warp); A41 direct |
| `section_reynolds` | A43, A44 | s+r | part, strips | d | run, reference (A44); A43 direct |
| `section_flap` | A45, A46 | s+r | part, strips | d | run, both (A46); A45 direct |
| `hinge_lift_outside` | A47 | s | part, flap, strips | - | direct |
| `hinge_borrowed_cell` | A48 | s | part, flap, strips | - | run+p, Warp |
| `hinge_flap_outside` | A49 | s | part, flap, strips | - | direct |
| `hinge_reynolds_outside` | A50 | s | part, flap, strips | - | direct |
| `strut_low_froude` | A51 | s+r | strut | d | run+p, reference |
| `propeller_stopped` | A52 | s+r | propeller | - | direct |
| `propeller_reversed` | A53 | s+r | propeller | d | direct |
| `propeller_advance_ratio` | A54 | s+r | propeller | d | run, Warp (baseline); direct |
| `command_limited` | A55 | s | command | d | run |
| `command_not_finite` F | A56 | s | the commands | - | run, Warp |
| `outside_not_finite` F | A57 | s | the rows | - | run, Warp |
| `speed_outside_range` | A58 | s | - | d | run, Warp |
| `step_stopped_by_error` F | A59 | s | - | - | run+p, Warp |
| `flow_fault` F | A60 | s | - | - | run+p, reference |
| `body_update_not_finite` F | A61 | s | - | - | run+p, Warp |
| `wrench_not_finite` F | A62 | s | - | - | run+p, reference |
| `points_above_sea` | A63, A64 | s | - | c | run, reference |
| `sea_steep` | A65 | r | the wave system | d | run, reference |
| `sea_period_range` | A66 | r | the wave system | d | run, reference |
| `sea_not_deep` | A67 | r | - | d | none in `health` (the sea report: `tests/sea/test_report.py:39`) |
| `trim_outside_limits` | A68, A69 | r | the thing | d | run, Warp (an angle); a speed: none |
| `trim_not_symmetric` | A70 | r | the row | d | run, Warp |
| `trim_height_pinned` | A71 | r | the handle | - | run, Warp |
| `jacobian_spread` | A72 | r | row, column | d | none |

- A21 (`SEED_LINE`) is not a kind: it is the flag `start_state` on the lines of the start-state
  solve.
- The words of a kind can differ with a setting of the solve (`section_stall` has 3 forms of
  words, `section_reynolds` 2, `section_flap` 2, `trim_outside_limits` 2). A simulator has one
  setting, so one simulator gives one form.
- **[D11]** Two cases do not fit the glossary entry of question 12 ("a step or a solve gave no
  result"). `not_a_number` of `gamma` in a captive case of the reference engine still gives a
  `Result`, whose loads are not a number (`engines.py:328-344`, as today). `command_not_finite`
  and `outside_not_finite` make no step, but the state has no fault: the next call with finite
  values makes a step (as today), so a fault kind is not the same thing as `State.faulted`.
  Entry (approved, in `GLOSSARY.md`): "Fault: a kind that says that a step or a solve gave no
  valid result: the step was not made, or its loads are not a number."
- The lines of a sea are made in `sea/report.py` with no prefix (`SeaReport.lines` stays text,
  made from them). The simulator adds the words `sea: ` when it puts them in the result of a
  march, at one place, as today.

**The texts that change on purpose** **[D5]** (decision 1: each change is in this list; the gate
proves that no other text moved).

| # | text of today | new text | why |
|---|---|---|---|
| 1 | a march: one line for each run of steps, in four forms (`step n: T`, `steps a to b: T`, `steps a to b: up to N ...`, `steps a to b (r runs of steps): up to N ...`) and the strut suffix `(in s of the k steps; the values of the first)` | one line for each condition, with the step words of the table above | questions 9 and 15 |
| 2 | `{count} free wake nodes were above the calm-water plane and were put on the plane (...)` | `{count} free wake nodes were above the plane and were put on the plane (...)` | in a sea the plane is the plane of the step (open point 4 of the sea design, section 15) |
| 3 | `steps 5 to 5 (1 runs of steps): up to 2 fit points are above ...` | `step 5: 2 fit points are above ...` (rule 1; the march template `POINT_ABOVE_SEA` is deleted, the step template stays) | open point 13 of the sea design |
| 4 | a flight step: `advance: step {n}: T` on the section, hinge, strut, propeller, sea and speed lines; no prefix on the actuator, engine and build lines | `T` on each line; the step is `Outputs.step` | questions 11 and 17 |
| 5 | `advance: the command value ... is not finite; ...`, `advance: the outside value ... is not finite; ...` | the same words with no `advance: ` | the prefix of rule 4 goes on each line or on none |
| 6 | `advance: step {n}: the flow step has a fault ({lines}); the state keeps the values of step {n - 1}; make a new state` | `the flow step has a fault; the state keeps the values that it had before the step; make a new state`, and each engine line as a line of its own | question 22; from 0 the words "step {n - 1}" give "step -1" for a fault at the first step |
| 7 | `advance: step {n}: an error stopped the step ...`, `advance: step {n}: {cause}; the flow state is one step ahead ...` | the same words with no prefix | rule 4 |
| 8 | a later call on a state with a fault: the fault text again, with `advance: step {n}: ` | the fault line again with no prefix; `Outputs.step` is the step of the fault | question 22, rule 4 |
| 9 | a trim, a linear model, an actuator step: one line for each distinct text | one line for each condition (the worst) | question 23 |
| 10 | the order: the engine lines, the host lines, the build lines, `FP32_LINE` last; a fault last among the engine lines | the order of the text function (faults first) | question 24 |
| 11 | a flight counts its steps from 1 in the text | `Outputs.step` from 0; `State.steps` stays the count of steps made | question 10 |
| 12 | `TrimFailed`: `... at step {count} of this march` and `data["step"]`, from 1; `measure_inertia`: `flow step {count} of ...`, from 1 | from 0 | question 10: one base for each step number in a text |
| 13 | the sensitivity table: a side trim line is "new" when its text with each number replaced by `#` is not in the base trim | "new" when its condition is not in the base trim | the parse place `_shape` goes; the strips are part of the subject, so other strips are another condition |
| 14 | `TrimFailed.data["health"]`, `UnknownKeys.data["health"]`: a list of texts | the same key with the texts of the groups, and a new key `health_lines` with the records (`document()`) | an error document holds plain values (`errors.py:27-32`) |

The twin texts of the two engines (`fault, not a number in ...` at 4 places, `no wake, ...` at 2)
get one template; their words do not change.

**The fields.** Each place that holds health text today holds records. The public results keep
`health` as text made from the records.

| layer | fields of today | change |
|---|---|---|
| solver | `StepOutput`, `StepFault`, `WakePhase`, `MarchOutput`, `DeviceStepOutput`, `DeviceStepFault`, `DeviceMarchOutput`, `DeviceCaptive` (`.health`); `step_health`, `cut_health`, `wave_health`, `count_lines`; the notes of `strip_tables`, `fit_viscous_line`, `hinge_notes` | records; a march gives the lines of each step with `at_step`; `health_lines`, `_run_kind`, `_Run`, `step_runs`, `line_kind` and `run_line` are deleted; `steps_text` moves to `health.py` |
| wrapper | `EngineStep.health`, `EngineRun.health`, `engine.health` (the fp32 note) | records; the start-state lines get the flag |
| host | `Simulator._build_health`, `_march_lines`, `_step_lines`; `_ViscousLoads.lines`, `Appendages.notes`, `StrutLoads.lines`, `Terms.lines`, `ActuatorStep.health`, `StageOne.health`, `Settled.health` and `table_health`; `State._faulted`; `validity.march_lines`, `DragCheck.march_lines`, `points_above_sea` | records; the three march functions give the lines of each step; `State._faulted` holds one record; `_build_health` is deleted as a name that scripts and tests read |
| public | `Result`, `Outputs`, `Trim`, `Jacobian`, `LinearModel` (`.health`), `Sensitivity.health` (a mapping) | each gets `health_lines`; `health` stays `tuple[str, ...]`; `Outputs.step` is new |
| stored | kept trim, kept linear model, kept march (`"health": [text]`); `Result.document()`; `Sensitivity.document()` | question 25, below |

**The stored forms** (question 25) **[D6]**.

- A kept trim, a kept linear model and a kept march store `HealthLine.document()` for each
  line: the name of the kind, `fault`, `text`, `subject`, `number`, `origin`, `step`,
  `start_state`. The read makes the records again. The old kept results are not read in any
  case: each change of `src` changes their key (`_version.py:25-58`).
- `Result.document()` and `Sensitivity.document()` give the groups under the key
  `health_lines`: for each, the document of its line plus `first`, `last` and `count`. They
  keep the key `health` with the texts of the groups, so a reader of a document has the two
  forms as a reader of a result has.

**The scripts** (question 19) **[D7]**.

- The scripts that run cases select lines by the data: the origin in place of the set
  difference with `sim._build_health` (9 places), the kind in place of a regular expression or
  a substring on a live result.
- `scripts/validate_sea.py`: its three regular expressions and its `_COUNTED` list go. Part F1
  writes the groups (the form of `Result.document()`) and `page()` reads them. F1 runs again
  one time (4 marches of 4001 steps; 66 s by the sea design). `docs/validation/sea.json` and
  `sea.md` change in the F1 block only. The four counts of health lines of F1 (156, 140, 106,
  65 today, one line for each run) become counts of conditions. `sea.json` holds 539 texts: 467
  health and 12 trim texts of F1, and 60 of P2. `page()` reads only the F1 texts with the live
  templates (probe of `facts.md` 1.4); it shows the P2 texts as stored. The run paths of P2 and
  P3 select their lines with the same two functions (`_new_lines`, `_preconditioner`), so they
  are edited too. The plan measures the time of P2 and P3: under 10 minutes each they run again
  and their blocks change too; else their blocks keep the texts of today and their edited
  paths are "compiled and read, not run".
- The four other scripts (`validate_lift.py`, `validate_free_surface.py`, `validate_stage2a.py`,
  `report_stage3.py`) keep their record as text in this change: their pages are compared with
  records that do not run again. Only their selection of lines moves to the data. This reads
  question 25 as "the record form comes to a script when its record is made again". Their run
  times are not measured; the plan runs one case of each edited path, or lists the path as
  "compiled and read, not run".

**The tests** (question 20). Counts from `facts.md` section 6 (338 assertions in 56 files).

| form of today | count | change |
|---|---|---|
| a whole typed text | 59 | stay as the guard of the words; edited where a text of the list above changes |
| a template or a line function of `src` | 70 | stay; a test that asks only "is it present" can take the kind |
| loose typed words (`in`, `startswith`) | 71 | the kind and the data |
| a parse of the text | 9 statements | the data (`first`, `last`, `count`, `number`) |
| empty (`== ()`) | 48 | stay |
| one run against another | 46 | stay (the two sides change together; the order comes from one function) |
| a line by its place | 36 places | `kind.fault`, the origin or the kind |
| a read of `sim._build_health` | 7 places | the origin |

New tests: `health.py` (the grouping, the worst line, each row of the table of step words, the
order, `document()` and back); each kind has one name; a march gives the same groups as a
flight of the same steps; a fault at the first step of a flight; a later call on a state with
a fault gives the fault record and the step of the fault; an equal number with texts that
differ.

**The gate** (decisions 1 and 8, question 26) **[D8]**.

1. *The physics is bit-equal.* `tests/baseline`: 0 changed keys. The 48 frozen counts of lines
   and the 108 frozen note texts do not move (run and read 2026-12-14). This needs one edit of
   the guard, named here: the recorder walks the notes of the tables and of the appendages as
   they are (`tests/baseline/record.py:468`, `:476`), and a record in their place would change
   the 108 key paths. The recorder takes the text of each note; the keys and the values stay. The flight digest of
   candidate 1 (`flight_digest.py`: 480 steps of `sim.advance`, Warp MiniPOC in a sea and in
   calm water, Warp `"none"`, the reference) on the base and on the head: equal bits.
2. *The texts.* One script runs a list of cases on the base and on the head and writes each
   health text. The list names, for each kind of the column "fires: run", the case that makes
   it fire on the two trees. The comparison:
   - a line of one step, of a captive case, of a trim or of a model: the head text is equal to
     the base text after the changes 2 and 4 to 10 of the list, written as rules in the script;
   - a line of a march: the runs of the base text (first step, last step, count) are made
     again from the head records and are equal;
   - *not proven by comparison*, each checked by a test of its words only: the rows that fire
     only by a direct call of the function that makes the text (15 rows: A14, A15, A29, A32 to
     A35, A41, A43, A45, A47, A49, A50, A52, A53), A10 and A12 on the Warp engine (no device run
     found), and the kinds with no case (`sea_not_deep` in `health`, a speed
     of `trim_outside_limits`, `jacobian_spread`). The plan adds a test that fires each of the
     three with no case, or names the reason that it cannot.
3. *The time.* A/B in one session, base against head, as for candidate 1: a calm flight step is
   inside the spread. A flight step with lines present (the sea flight with fit points above
   the sea) is measured and reported; no band is set before the measurement. No text is made
   when no line is present, and no text is made for a step whose `health` is not read.
4. *The records.* F1 of the sea record runs again; the page test of the sea record passes on
   the new record. No other record file changes.
5. The kept results on disk and the test store go cold one time (the code id changes).
6. The whole tiers one time at the end: `test-all`, `test-reference`, lint, type check.

**The decisions of Denis** (2026-12-14, three rounds, each "as recommended").

1. The gate: the physics numbers are bit-equal; each text that changes is in a list, old form
   to new form; a comparison proves that no other text moved.
2. Values as data only for what code reads back today (the kind, the count, the origin); the
   lines with many values keep their text as their content.
3. The data starts where the line is made, in the solvers also (ADR 0002).
4. Each public `health` stays a tuple of text; the data comes beside it.
5. No level of severity; the ROS mapping is decided in the design of stage 7.
6. A flight step gives the lines of its own step, with no memory in the state; the grouping is
   one function that a logger or a march calls.
7. Candidate 3 before part (b) of candidate 1; part (b) is not built (19.45).
8. The time gate of candidate 1, plus a step with lines present; no text when no line.
9. One form for the steps replaces the four grouping texts and the strut suffix.
10. One step counter, from 0.
11. The known bad texts are corrected in this change, each in the list.
12. The terms: health line, origin (build note, run line, step line), fault as a property of a
    kind (`GLOSSARY.md`).
13. Each form of words gets a kind name.
14. A line carries its subject and at most one number; the other values stay in the text.
15. A march gives one line for each condition, not one for each run of steps.
16. A result stores the data; `health` is made from it; a march stores the lines of each step.
17. The text of a flight step line has no step number; the step result says which step it is.
18. One top-level module holds the type, the grouping and the step words; the words of each
    kind stay beside the code that finds the condition.
19. The scripts that run cases move to the data; only F1 of the sea record runs again.
20. Tests that ask "is this condition present" move to the kind; tests of whole words stay.
21. One plan; delivery as for candidate 1 (this section, ADR 0002, the glossary, a plan, a
    build by subagents in a worktree, the whole tiers one time, the merge on his word).
22. An inner line keeps its own kind.
23. A trim, a linear model and an actuator step give one line for each condition, with no step
    words.
24. The order of the lines is not a contract; the text has one stated order, faults first.
25. Kept results store the data; `Result.document()` gives a record for each line; a validation
    script that runs again writes the record form, the old files stay text.
26. The gate names a firing case for each kind and lists the kinds with none as "not proven by
    comparison".

**The items for the word of Denis.**

- **[D1]** The names and the place: `HealthLine`, `Kind`, `Group`, the fields above; the field
  `health_lines` beside `health`; `health` as a value made on read (a result is built with
  `health_lines=`); `hydrosandbox.health` as a public module.
- **[D2]** The number is "a count, or the distance past the limit", not the value (it makes
  question 14 exact).
- **[D3]** The exact step words of the table.
- **[D4]** The 61 kind names; one kind for the forms of words that differ only by a setting
  (`section_stall`, `section_reynolds`, `section_flap`, `trim_outside_limits`) and one kind
  `not_a_number` with the value as its subject.
- **[D5]** The list of 14 text changes. Not asked in the rounds: change 5 (no `advance: ` on
  the two "not finite" lines), change 12 (the step of `TrimFailed` and of `measure_inertia`
  from 0), change 13 (the sensitivity table compares conditions), change 14 (the error data).
- **[D6]** The documents keep the key `health` (text) and get `health_lines` (records).
- **[D7]** The four other validation scripts keep a text record in this change.
- **[D8]** The gate, with its list "not proven by comparison".
- **[D9]** `Outputs.step` of a call that makes no step is the number of the step that it did
  not make (`State.steps`); a state with a fault stays at that step.
- **[D10]** `WAVE_UNSTEADY` (A36) stays a build note that only a march and a flight step get,
  as today.
- **[D11]** The glossary entry "fault" gets the words "no valid result" (under the table of the
  kinds): a captive case with a circulation that is not a number still gives a `Result`, and a
  fault kind is not the same thing as `State.faulted`.

**Limits, stated.**

- The number is a size, not the value: a reader of the data who needs the value reads the text
  (decision 2).
- The text of a line is made at each step where its condition holds, as today; a march of 4001
  steps with a condition at each step holds 4001 records for it. The memory and the time of
  that are not measured; gate item 3 measures a flight step, and F1 run again gives the time
  of a long march.
- The comparison of gate item 2 proves the kinds that fire through a run; 15 rows, 2 more
  on the Warp engine and 3 kinds with no case are proven by a test of their words only.
- Four validation scripts keep text records; their edited paths may be "compiled and read, not
  run".
- The record files `stage3.json`, `free_surface.json`, `stage2a.json` and `lift.json` keep the
  texts of today, with the old step words.
- The words of the README and of the guides that quote a health text (`README.md:728`,
  `:1558`, prose at 9 places) are read and corrected by hand; no test checks them.
- `studio/web`, the Zed extension and `hs lsp` were searched for the word only, not read.

**Built (2026-12-14).** Branch `health-line`, 25 commits on 38c077b (tasks 0 to 9 of the plan,
their fix rounds, and the fix wave of the whole-branch review: 4faf3c2, 5ce3561). Status: MERGED
to `main` on 2026-12-14 on the word of Denis ("yes"), fast-forward to aa83510, not pushed; the
worktree and the branch are deleted. Records:
`~/claude-scratch/2026-12-14/health-line-sdd/` (ledger `progress.md`, briefs, reports, reviews,
`final-review.md`, `gate/`, the tier logs).

*What the tree has now.* `src/hydrosandbox/health.py` (layer 0): `Kind`, `HealthLine`, `Group`,
`Condition`, `at_step`, `build_notes`, `of_start_state`, `grouped`, `texts`, `worst_lines`,
`condition`, `health_records`. 61 kinds, each a module-level constant `<NAME>_KIND` beside the
code that makes its line; 8 are faults. Each result (`Result`, `Outputs`, `Trim`, `Jacobian`,
`LinearModel`, `Sensitivity`) holds `health_lines` (records) and gives `health` (text) from
them through `texts`. No code parses a health text. `step_runs`, `steps_text`, `march_lines`,
`SEED_LINE`, `CAPTIVE_FAULT`, `STEP_NUMBER` and `_shape` are deleted. A kept march, trim or model
of the old form is a miss.

*The gate (D8).* The texts and the digest are measured on the last tree with a change of `src`
(5ce3561). The time is measured on 5d83c0e, before the fix wave; the fix wave changed two
places that run only when a step has a fault, so the time was not measured again. The sea
record is made from 167d499.

1. The physics: the flight digest is equal over 480 steps (three crafts, calm and sea, the two
   engines), the three trim digests are equal, and 0 baseline keys changed.
2. The texts: 65 cases, 299 base lines, 0 cases differ. A script outside the repository makes
   the base text from the head records with one rule for each of the 14 changes; no rule
   outside the table was needed. With no rule, 30 cases differ. A spoiled record makes the
   script fail (11 controls: 7 in the task, 4 by the reviewer).
3. The time, A/B in one session (A B B A A B B A, each run a new process):

   | case | basis | base | head | head minus base |
   |---|---|---|---|---|
   | calm step, MiniPOC 6 m/s, `"wave"`, session 1 | `advance` | 3.0505 ms | 3.0587 ms | +8.2 us (at the edge of the spread, 8.0 and 9.2 us) |
   | the same, session 2 (no other command) | `advance` | 3.0532 ms | 3.0546 ms | +1.5 us (inside the spread) |
   | lines present (Warp, reference boat coarse, image, short sea; the line of the fit points above the sea in 661 of 1000 steps) | `advance` | 1.2920 ms | 1.3175 ms | +25.5 us (+15.5 us in session 1) |
   | the same | a read of `out.health` | 0.0002 ms | 0.0140 ms | +13.8 us |
   | the same | `advance` and the read | 1.2923 ms | 1.3295 ms | +37.2 us (2.9 %), outside the spread |
   | the same | the engine step wrapper | 0.4039 ms | 0.4094 ms | +5.6 us (1.4 %), outside the spread, in the two sessions |

   The calm step is inside the spread. The step with lines present costs more; the design set
   no band for it. The causes are not measured (open point 3).
4. The records: F1 and P2 of the sea record were made again from a committed tree on a quiet
   machine (load average 1.65): 80 leaves of F1 and 554 of P2 are equal to the record before;
   F1 step 2.90 to 2.92 ms (old record 2.87 to 2.89 ms, another day). P3 was not run (over 600
   s); its block is equal byte for byte. `docs/validation/sea_step_time.md` changed in two
   lines by hand (the words that its script writes now); its script was not run.
5. The whole tiers, one time on the final tree (5b0362f, 2026-12-14): `test-all` 4110 passed,
   1 skipped (a package that is not installed), 24 xfailed, in 735 s; `test-reference` 17
   passed in 775 s (the sea flight on the two engines among them, 625 s); lint clean; type
   check 0 errors. The commit after it changes these lines only.

*Rulings of the build* (the controller decided; each with its cost if it is wrong). H1 to H6
are in the plan. The others:

- H7: a line of the start state with a step shows `step n: start state (...)`. No row of the D3
  table has it. Cost: none found.
- H8: the row "equal texts, numbers differ" of D3 holds only when the texts differ; with equal
  texts the group shows the text one time. Cost: none found.
- H9: `build_notes` and `of_start_state` refuse a line that has a step. Cost: none.
- H10: a group document has no `uniform` key (a reader makes it from the lines). Cost: none.
- H11: the order of change 10 (faults first, step lines by first step) is in the one text
  function from task 2. Cost: none.
- H12: the test of the device line order asks a set of kinds (question 24: the order is no
  contract). Cost: one guard of the order less.
- H13: the fp32 note stays on `engine.health_lines`; the simulator joins it to a case, a trim
  and a flight step. A Jacobian and a linear model do not get it. Cost: a reader of a model
  does not see the fp32 band.
- H14: the subject of a sea line is (kind of the limit, place), so two swells give two
  conditions. The table rows A63 and A64 say "sea" only. Cost: an encoding change if the
  place must be a number.
- H15: a number in a document is strict JSON: infinity is the text `"inf"` or `"-inf"`, not a
  number is `null`. The words of D1 "keeps `Infinity`" are replaced by this. Cost: a reader
  of a document must read the two texts.
- H16: a test reads a fault record by `kind.fault`, not by its place. Cost: none.
- H17: a trim, the settled march of a trim, a Jacobian, a linear model, an actuator step and
  the error data of a step keep ONE record for each condition, the worst line
  (`worst_lines`). Measured on the shallow trim: 175 records become 1 (42175 B to 241 B); on
  the shallow linear model 2926 become 4 (705369 B to 1167 B). Cost: the count of repeats and
  the range of values are not kept, and there is no link to the trim point. The row of D3 "the
  count is in the group" and the `count` of `Sensitivity.document()` in D6 are false for these
  owners (the count is 1). The other way: keep group documents (line and count).
- H18, H19: the four validation scripts select their lines by one function, `run_lines` of
  `scripts/validate_lift.py`: origin not `"build"`, plus the two kinds of `stated_kinds()`
  (`WAVE_PART_UNSTEADY_KIND`, `FP32_DIFFERS_KIND`). This is the old selection exactly; no
  stored record loses a line. The words of D7 "select lines by the data: the origin" are not
  enough alone. Cost: a list of two kinds by hand (open point 1).
- H20: the origin `"build"` has two meanings (open point 1). The fix wave added a guard test
  that fails when a third stated kind comes; the grouping by hand in `_fly` stays.
- H21: the sentence of gate item 3 "no text is made for a step whose `health` is not read"
  holds for the text of a group only. The text of each record is made when the record is
  made, as the block "Limits, stated" says. The two sentences of this section did not agree;
  the build followed the stated limit. Cost: the engine step pays for the text of a record
  when no one reads `health` (open point 3). A decision of Denis.
- H22: the error data of a step and of `measure_inertia` hold the worst line of each
  condition, as their texts do (a part of H17; it changes with H17). Cost: the error data
  of a failed step loses the repeats of one condition.
- H23: the subject of A29 is (table name, section id, cell), as the table says ("section,
  cell"). Before, its first item was a phrase or a bare name. The text did not move. Cost:
  the kept results go cold one more time.

*Corrections of this section* (faults of the text of the controller, found in the build):

1. The `Group` of D1 has four fields in a document (H10), and five in the code (H2).
2. "`steps_text` moves to `health.py`": it is the private `_steps_words`; no public function
   has that name.
3. The table of the kinds: A12 fires on a Warp run, A15 and A47 fire by a run, A51 needs no
   patch (found by task 0). The gate compares them now; the list "not proven by comparison" is
   shorter by these rows.
4. The design test of D8 "a march gives the same texts" changed form (ruling H6 of the plan).
5. D8 item 4 "No other record file changes": `sea_step_time.md` changed in two lines, and P2 of
   the sea record was made again with F1.
6. The glossary: a condition is the kind with its subject, its origin and the mark of the
   start state; a build note is not always true for each result (the two stated kinds).

*Open points.*

1. The origin of a stated limit of a run. `FP32_DIFFERS_KIND` and `WAVE_PART_UNSTEADY_KIND`
   have the origin `"build"`, but they are not notes of the craft build and not each result
   gets them. An origin of their own (or `"run"`) deletes `stated_kinds` and the grouping by
   hand of `_fly` (`scripts/validate_lift.py`). A decision of Denis; it changes D1.
2. H17: one record for each condition, or group documents with the count.
3. The time with lines present (+37.2 us for `advance` and a read, 2.9 %; +5.6 us in the
   engine step). Likely places, read and not measured: each `Kind.line(...)` makes a frozen
   record with its checks and a `str.format`, and `at_step` makes a second one; `Outputs.health`
   runs `texts` at each read with no kept result, on the step lines and on each build note.
   With no line present, `advance` makes the tuple of the notes at each call and
   `Outputs.__post_init__` checks the type of each note. Accept, or ask for a study.
4. The words of the start state: `START_STATE_WORDS` and `SEED_SKIPPED` say "the steady solve
   of step 1" beside steps that count from 0. The base had the same two counts. A correction
   is a 15th change of the table, with F1 of the sea record again.
5. `health_records` is in the public `__all__` of `health.py`; it is a check for the owners,
   not a tool for a user.
6. `docs/interface.md` shows no value for the type aliases `Condition` and `Origin` (its
   script does not write the value of a type alias).
7. The word tests of 7 rows ask loose words only (A29, A32 to A35, A52, A53) and of 2 rows a
   typed start and end (A41, A43), as before this change; each test asks the kind too. The
   typed words of A14 to A16 are in tests with the GPU mark only.
8. `errors._plain` writes not a number as `"nan"`; a health document writes `null`. Minor points
   left by the re-review of the fix wave: the two guards of the kinds do not see an import
   under another name; the README list of the fields of a record leaves out `text` and
   `start_state`; the docstring of `Outputs` does not say that its error data holds the worst
   line of each condition; one README sentence on the step words is false for a group of
   lines of a run (they have no step); one glossary sentence on a condition reads badly.
9. The stored pages `stage2a.md`, `stage3`, `free_surface`, `lift` keep the old step words
   until their scripts run. P3 of the sea record was not run.
10. The history: commit 1658ca0 is a draft of task 7 by a second program that ran in the build
    folder by mistake (2026-12-14, about 17:20 to 18:42); 40bbe1a, 167d499 and b9ef96b checked
    and corrected it. Some commit subjects hold wrong counts (76f36f8, 3aefc78, 8764e95,
    e86e7c9, 7f85a7f, 28d07f3). A squash at the merge is a choice of Denis.
11. The validation records: W3 of `validate_free_surface.py` reads its low speed from
    `wave_setup` now (the same value to 3e-6 relative; no stored row is below it). The column
    "above sea" of the sea page counts steps and the largest count (before: runs and the
    largest count). F1 of the sea record stores `health` beside `health_lines`.

**State.** Built and reviewed (ten tasks, one whole-branch review with no critical point, one
fix wave), merged. The open points 1 to 5 wait for Denis.
