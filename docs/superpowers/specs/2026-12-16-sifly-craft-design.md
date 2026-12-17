# SiFly craft file, all-moving elevator panels and plant run file: design (APPROVED 2026-12-16)

Status: APPROVED by the owner 2026-12-16 ("yes"). BUILT and MERGED to `main` 2026-12-16 (block "Built" at the end). Plan: `docs/superpowers/plans/2026-12-16-sifly-craft.md`.
Base: hydrosandbox3 `main` fd782a02. Source of the geometry: fcs-sandbox2 `ros-sim` e19fdcbf
(read with `git show`, never changed). In this text, `S2` is fcs-sandbox2 and
`P` is `packages/fcs-vessels/src/fcs_vessels/sifly/` in S2. File:line references to hydrosandbox3
are at fd782a02.

Marks: **Proposal** = a choice for the owner to approve. **My call** = a choice that I made, with
its reason; the owner must check it (section 15 lists them all). **Decided** = an owner decision,
with its date. Each number has its origin or the words "no source".

Owner decisions that bind this design:

- 2026-12-16, Q1: foilborne only. No hull model, no floating, no take-off, no touch-down. The board
  is a mass and a display shape.
- 2026-12-16, Q2: fixed elevator centre (|y| <= 0.1435 m) and two panels, each turning about its
  own quarter chord.
- 2026-12-16, Q3: values that the source marks as assumed are used, each flagged "assumed" with its
  source line, until the owner gives real ones.
- 2026-12-16, D1: the elevator joint is way C, built in this design: one welded elevator; the two
  panels turn the surface normals (the boundary condition) as a flap does today. Way A (free tips)
  stays as a craft parameter for the measurement.
- 2026-12-16, D2: the default solve is T1 (dt 5 ms, 4.0 to 11.2 m/s). T2 (dt 2.5 ms, 4.2 to
  15 m/s) is behind a craft parameter. The decision on T2 comes after its step time is measured.
- 2026-12-16, D3: the public E837 coordinate file is copied into the repository with its origin
  (path, SHA-256, where it came from). The scan thickness difference stays a stated note.
- 2026-12-16, controller contract (from the sister controller design): 19 states = the 16 of the
  MPC in order, then x16 to x18 = the three applied commands. 3 controls. Period 0.05 s.
  `Run.stale_periods = 2` for every run; the constant `STALE_S` is deleted there.
- The craft origin is the SiFly datum. The elevator sign is right-hand about body +y. Names map the
  MPC tables one to one.

---

## 1. Intent

Make SiFly a hydrosandbox3 craft, so that the ROS plant node (design
`docs/superpowers/specs/2026-12-15-ros-node-design.md`) can fly it against the real controller of
SiFly. The controller is the S2 tracking MPC: 16 states plus 3 applied commands, 3 controls,
period 50 ms. MiniPOC is past; SiFly and POC are the targets.

Three deliverables:

1. `vessels/sifly/sifly.py`: the craft file (`craft(p)`, `solve(p)`).
2. A new part of the craft definition: the all-moving panel of a foil (`hs.MovingPanel`), in the
   definition, the mesh and both engines (section 8). SiFly is its first user.
3. `vessels/sifly/plant.py`: the run file for the plant node (`hs.plant.Run`).

Why now: the plant node is built and merged, but it has only the MiniPOC run file. The MPC
contract (state order, control order, period) is fixed. The craft file must fit that contract one
to one, so the controller needs no adapter. The elevator of SiFly has all-moving panels next to a
fixed centre; hydrosandbox3 has no model for that today.

## 2. What exists

### 2.1 In hydrosandbox3

- The craft-in-Python surface (`docs/write-a-craft.md`, design `2026-12-01-craft-in-python-design.md`):
  `hs.Foil`, `hs.Strut`, `hs.Section`, `hs.Flap`, `hs.Joint`, `hs.FirstOrder`, `hs.Propeller`,
  `hs.OpenWater`, `hs.Pod`, `hs.Body`, `hs.PointMass`, `hs.HeightRadar`, `hs.Vn300`,
  `hs.Reference` (`src/hydrosandbox/definition/parts.py`).
- `hs.Params` has `number(name, value, *, low, high)` only (`src/hydrosandbox/project/load.py:116`).
  A choice is a number.
- No hull part (`Part = Foil | Strut | Pod | Propeller | PointMass | HeightRadar | Vn300`).
- The flap (`hs.Flap`, `parts.py:455`): a trailing-edge flap of a foil. The flaps of a foil share
  one `hinge_x_over_c`; the hinge is a ring edge (`mesh/lattice.py:279-297`); the rings behind it
  are marked (`lattice.py:242-248`). A flap angle turns the normals of those rings in the kinematic
  boundary condition only; corners, collocation points and the normals of the matrix do not move
  (`solver/layout.py:29-32`, Rodrigues rule `layout.py:276-298`; `walree1999` §5.3).
- Junction rules A to F (design 19.17 and 19.23; `src/hydrosandbox/mesh/junctions.py`). They join
  the END of a part to the SURFACE of another part. They do not join two foils end to end along
  the span (measured, section 7.4).
- `pyproject.toml:29`: `filterwarnings = ["error::hydrosandbox.errors.JunctionWarning"]`.
- The trim (`sim.trim_problem(motion=hs.STRAIGHT, ties=...)`), straight motion only.
- The propeller: torque is an output only, not applied to the craft; no ramp limit, no power
  limit (README, limits of 19.36).
- `hs.FirstOrder`: `c + (v - c) exp(-dt/tau)`, no rate limit. It drives `Joint | Flap | Propeller`
  (`parts.py:336, 343`).
- The plant run (`src/hydrosandbox/plant/run.py`): `StateEntry(source, scale)` with no offset;
  `controller_period_s` must be a whole count of `dt_s`; at most 32 states and 8 controls.
- `hs.flight.height` is the height of the body origin above calm water (`src/hydrosandbox/flight.py:28`).
- Default water density 1025 kg/m3 (`src/hydrosandbox/mesh/solve.py:525`).
- Frozen digests: `tests/baseline/test_frozen_keys.py` (typed crafts, design 2026-12-01 section 13)
  and the sim and Warp keys with digests (step-time work, 2026-12-08).

### 2.2 In S2 (trusted: the geometry definition only)

- `P/definition.py`: the constants (values with line numbers in section 10).
- `P/cad/wings.py`: sections (E837 main foil :64-66, NACA 0016 mast :69-73, NACA 0018 elevator
  :41-117), hinges :120-134 (positive = nose up).
- `P/cad/cleanup.py`: the PCHIP clean-up of the scanned main foil and mast.
- `assets/sifly/planform.json` (scan), `assets/sifly/board_hull.stl` ("rough model").
- `packages/fcs-vessels/docs/sifly-notes.md` section "The elevator as drawn (2026-12-03)" (in this
  text "S2 notes"): the owner's drawing dimensions (chords, places, the 1.9 mm gap, what is not
  modelled). Used for geometry only.
- NOT trusted (owner rule): S2 validation data, digitised points, citations, fitted ROM numbers,
  cavitation bands. This design reuses none of them. The S2 trim is a comparison only.
- The recon report of 2026-12-16 with the value and origin table ("recon §1.3"):
  `/home/denis/claude-scratch/2026-12-16/next-recon/sifly-craft.md`.

### 2.3 Checks done for this draft

A throwaway sketch of the craft file is in
`/home/denis/claude-scratch/2026-12-16/designs/sifly-sketch/sifly.py` (not in a repository), with
the S2 clean-up copies in `.../sifly-sketch/s2/` and the station output in
`.../sifly-sketch/stations.py`. I ran `hs describe` and `hs check --no-kept` on it (CPU, no
tables). Its parameter `joined`: 0 = way A; 2 = the welded elevator with no moving part; 3 = way A
with `ends_on`; 4 = the welded elevator with two `hs.Flap` stand-ins at hinge 0.25 on the panel
spans. Results used below:

- Names, frame tree, control order and gate rows (sections 5.3, 5.9).
- Way A gives four `JunctionWarning`s; with `ends_on`, the mesh says "no lattice of another part
  under it" (section 7.4).
- The welded elevator passes all gates under T1 and T2 (section 8.3).
- With a flap stand-in whose `eta` end is 1.2e-7 off the station, `ring_min_width` fails
  (1.19e-7 m). With the exact `eta` it passes. This drives the panel place by section index
  (section 8.2).
- Correction to draft 1: its "joined 2 at T2 passes" row came from a sketch fault (that run
  built way A). The rows in 5.9 and 8.3 are from the fixed sketch.

## 3. Goals, non-goals, anti-goals

### 3.1 Goals

1. G1. A craft file that loads, meshes and passes all gates (`hs check`), with way C by default.
2. G2. Each geometry number traces to an S2 definition line, to the owner's drawing, or to one
   recorded run of S2's own clean-up code.
3. G3. Names of panels, actuators and controls map the MPC state and control tables one to one.
4. G4. The craft origin is the SiFly datum (board underside, centreline).
5. G5. Every assumed value is flagged "assumed" in the craft file with its source line (Q3).
6. G6. The all-moving panel (`hs.MovingPanel`) in the definition, the mesh and both engines, with
   0 changes of the frozen digests of the other crafts.
7. G7. A run file with 19 states and 3 controls in the contract order, period 0.05 s.
8. G8. A trim at 6 m/s, height 0.20 m, panels tied, that converges. Compared with the S2 trim,
   not gated on it.
9. G9. The measured difference of way C against way A at 0, +/-5, +/-10, +/-20 deg (report).

### 3.2 Non-goals

- Hull forces, floating, take-off, touch-down (Q1; also owner decision 7 of 2026-12-01).
- A motor model, a ramp limit, a power limit, a torque reaction on the craft (decision 7).
- A rate limit or a latency of an actuator (decision 7).
- A trim in a turn.
- Cavitation and ventilation.
- A moving lattice joint (way B) and a gap model.
- The source of the applied commands in a `StateEntry` (the controller design owns it).

### 3.3 Anti-goals

- No S2 validation number, digitised point or citation in the craft file, the tests or the record.
- No new physics without a corpus source. Where the corpus has none, this design says so.
- No adapter between the plant node and the MPC.
- No change of a frozen digest of another craft.

## 4. Approaches for the craft file

The main foil and mast come from a 3-D scan. S2 cleans the scan stations with PCHIP
(`P/cad/cleanup.py`): it moves the centreline 4.21 mm to port, resamples the tips to 6 stations,
keeps 4 mast stations and drops plate station 7.

| | (a) Hand-written, with origins | (b) Read `planform.json` at load | (c) One-time converter, output kept in the repo |
|---|---|---|---|
| What | Literal stations in `sifly.py`; each value has a comment to its origin | `sifly.py` reads the scan JSON and repeats the PCHIP clean-up | A script makes a stations file; `sifly.py` reads it |
| Clean-up code in hs3 | None | A copy of `cleanup.py` | A copy, used one time |
| Read by a person | Yes | No | Partly |
| Craft-file rules | Fits (nothing at import) | Reads a file and runs the clean-up at each load | The craft file cannot import another file of the folder; it must read data |
| Risk | Copy error (a digest test catches it) | Drift from S2; new code to keep | Two places for one truth |

**Proposal: (a), filled from one recorded run of S2's own code.** My call. Reason: the clean-up is
part of the trusted definition; literals keep the craft file readable (the MiniPOC style) and add
no clean-up code to hs3.

The record goes in `vessels/sifly/assets/SOURCES.md`:

- The command, run in the hs3 default environment on the S2 files at e19fdcbf (copies of
  `P/cad/cleanup.py`, `P/cad/scan.py` and `assets/sifly/planform.json`; the copies I used are in
  `.../sifly-sketch/s2/`, the script `run_clean.py`):
  `pixi run python -I -c "import sys; sys.path.insert(0, '<s2 copy>'); from fcs_vessels.sifly.cad.cleanup import clean_main_stations, clean_mast_stations; print(...)"`,
  with `root_z = POD_NOSE[2] = 0.7690561566472787` for the mast (`P/definition.py:174-178`).
- The SHA-256 of the station tuple rounded to 1e-10 (S2's own environment and the hs3 one can
  differ in the last bits).
- The S2 commit.

The builder copies the literals from `.../sifly-sketch/stations.py` (full float precision). The
15 main stations are derived numbers. The tip resample to 6 stations is an S2 sampling choice; I
keep it (my call: it is the trusted definition).

The mast has a constant section (one chord, one LE x, twist 0), so two sections (top and foot)
give the same geometry as the four S2 stations. My call.

## 5. The design

### 5.1 Folder

```
vessels/sifly/
  sifly.py            craft(p), solve(p)
  plant.py            the run file for the plant node
  assets/
    SOURCES.md        origin of each file and of the station literals
    e837.dat          E837 coordinates (D3, section 9.1)
    board_hull.stl    display only, copied from S2 assets/sifly (open point O7)
  project/            written by `python -m vessels.projects sifly`, never by hand
```

`vessels/projects.py` gets `sifly` in `CRAFTS`.

### 5.2 Axes, origin, signs

- `hs.Axes.BODY`: +x forward, +y starboard, +z down.
- Origin: the SiFly datum, the board underside on the centreline (the S2 frame). All S2
  coordinates are used as they are.
- `hs.flight.height` = height of the board underside above calm water. Trim height 0.20 m
  (`P/definition.py:20`).
- MPC position states x0 to x2 are the NED position of the datum. No offset is needed.
- Panel angle: positive turns the panel trailing edge toward the lower side (+z): nose up. For a
  level foil from port to starboard this is right-hand about body +y on both panels. This is the
  S2 sign (`P/cad/wings.py:120-134`) and the sign of `hs.Flap` (`parts.py:455`).
- `F_body[0] < 0` for forward motion: unchanged hs3 behaviour, a test checks it on the trim.

### 5.3 Names

My call for all names. Reason: a command is always `<thing>_cmd`, a signal `<thing>.angle` or
`<thing>.speed`; frames and things share one name space; no dots. The names give the firmware
command names where that is possible.

| Contract | Index | hs3 source | Notes |
|---|---|---|---|
| state x0-x2 | 0-2 | `north_m`, `east_m`, `down_m` | NED position of the datum |
| state x3-x6 | 3-6 | `qw`, `qx`, `qy`, `qz` | scalar first, body to NED |
| state x7-x12 | 7-12 | `u_ms`, `v_ms`, `w_ms`, `p_rads`, `q_rads`, `r_rads` | body axes |
| state x13 | 13 | `elevator_p.angle` | rad, moving panel `elevator_p` |
| state x14 | 14 | `elevator_s.angle` | rad, moving panel `elevator_s` |
| state x15 | 15 | `shaft.speed` | rev/s, propeller `shaft` |
| state x16 | 16 | applied `elevator_p_cmd` | source defined in the controller design |
| state x17 | 17 | applied `elevator_s_cmd` | same |
| state x18 | 18 | applied `shaft_cmd` | same |
| control u0 | 0 | `elevator_p_cmd` | same as the firmware yaml |
| control u1 | 1 | `elevator_s_cmd` | same as the firmware yaml |
| control u2 | 2 | `shaft_cmd` | pycontrol name; the firmware yaml says `shaft_speed` (O4) |

- Parts: `main_foil`, `mast`, `pod`, `elevator` (one foil, way C), `shaft`, `ballast`.
- Moving panels of `elevator`: `elevator_p`, `elevator_s`.
- Way A (parameter `elevator_way_a = 1`): parts `elevator_centre`, `elevator_panel_p`,
  `elevator_panel_s`, and joints `elevator_p`, `elevator_s`. The same thing names, so the signals
  and commands do not change between the two ways.
- Actuators: `servo_p`, `servo_s` (drive `elevator_p`, `elevator_s`), `esc` (drives `shaft`).
- Sensors: `a121_left`, `a121_right`, `vn300` (S2 names, `P/definition.py:51-59`).
- `hs describe` lists the controls as `shaft_cmd`, `elevator_p_cmd`, `elevator_s_cmd` (measured).
  So the run file writes its tuples in contract order and does not take them from
  `craft.controls()`.

### 5.4 Parts

All coordinates in metres, body axes, from the datum.

| Part | Kind | Frame | Geometry | Section | Origin |
|---|---|---|---|---|---|
| `main_foil` | `hs.Foil`, 15 sections, port to starboard | body | table 5.4.1 | E837 | scan via `cleanup.py` |
| `mast` | `hs.Strut`, top to foot, 2 sections | body | LE x -0.3116639660927353, chord 0.12343152064928664, z 0.01356572753906255 (top) to 0.7690561566472787 (foot), y 0, twist 0 | NACA 0016 | `cleanup.py`, `definition.py:174-178`, `wings.py:69-73` |
| `pod` | `hs.Pod` | body | nose (-0.1658046373414247, 0, 0.7690561566472787), stations 5.4.2 | - | `definition.py:123-171` |
| `elevator` | `hs.Foil`, 7 sections, panels `elevator_p` (sections 0 to 1) and `elevator_s` (sections 5 to 6) | body | table 5.4.3 | NACA 0018 | `definition.py:61-90`, owner's drawing |
| `shaft` | `hs.Propeller` | body | at (-0.6587, 0, 0.7682), D 0.140, axis (1,0,0), limits 0 to 90 rev/s | record 9.2 | `definition.py:92-113` |
| `ballast` | `hs.PointMass` | body | 7.0 kg at (0.7, 0, -0.1471) | - | `definition.py:30-31` |

Anhedral 0 (`definition.py:90`; the comment at `P/cad/definition.py:134-137` that says 5 degrees
is stale). Fin: none (`definition.py:84-86`).

#### 5.4.1 Main foil stations

From one run of `clean_main_stations()` at e19fdcbf (2026-12-16). Twist in degrees about the LE,
positive = nose up (`hs.Section` takes radians: `math.radians`). The full precision is in
`stations.py`; here 10 digits.

| y | chord | x_LE | z_LE | twist (deg) |
|---|---|---|---|---|
| -0.3880222641 | 0.0322395528 | -0.2283743803 | 0.7690728711 | 1.6910819 |
| -0.3571722571 | 0.0638900885 | -0.1961731540 | 0.7797362515 | 2.0582428 |
| -0.3273457837 | 0.0973730170 | -0.1625288821 | 0.7845985039 | 2.1156954 |
| -0.3140997908 | 0.1109665544 | -0.1490146222 | 0.7859729211 | 2.1150057 |
| -0.3078255611 | 0.1150483944 | -0.1448881703 | 0.7863802973 | 2.1148109 |
| -0.3030955461 | 0.1166710321 | -0.1431731989 | 0.7865636481 | 2.1147703 |
| -0.2419279246 | 0.1235234362 | -0.1353822690 | 0.7874977543 | 2.2071709 |
| 0 | 0.1235234362 | -0.1353822690 | 0.7874977543 | 2.2071709 |
| the mirror of the first six rows, y > 0 | | | | |

Span 0.7760 m, area 0.08751 m2, mean chord 0.1128 m (my computation). The LE depth is the scan
mid-chord depth (`wings.py`): about 2 mm deeper than scanned. I keep it (it is the definition).

#### 5.4.2 Pod stations (hs3 form: distance from the nose, radius)

x: 0, 0.0158, 0.0384, 0.0611, 0.0837, 0.1064, 0.129, 0.1516, 0.1856, 0.2309, 0.344, 0.4006,
0.4233, 0.4459, 0.4504.
r: 0, 0.0094, 0.0137, 0.0164, 0.0203, 0.027, 0.0283, 0.0327, 0.0353, 0.0362, 0.0361, 0.0371,
0.037, 0.035, 0.
From `POD_STATIONS`, `POD_RADII` (`definition.py:131-165`) and `POD_NOSE` (`:170-171`), converted to
distance from the nose. S2 puts the pod straight along -x from the nose; `hs.Pod` does the same.
`POD_PITCH 0.26` (`:129`) is not used by the S2 pod part; builder check B3.

#### 5.4.3 Elevator sections (way C)

Each section: `hs.Section((-0.7508 + c/4, y, 0.8840), c, N0018)`, twist 0 (`definition.py:71, 82`;
LE = quarter-chord point + c/4 forward, `wings.py` `_xsec`).

| Index | y | c | Origin |
|---|---|---|---|
| 0 | -0.30 | 0.0897 | `definition.py:73, 78` |
| 1 | -0.1444 | 0.1184 | owner's drawing: panel root at 144.4 mm (S2 notes "The elevator as drawn") |
| 2 | -0.1425 | 0.1487 | owner's drawing: centre end at 142.5 mm |
| 3 | 0 | 0.1750 | `definition.py:78` |
| 4 | 0.1425 | 0.1487 | as 2 |
| 5 | 0.1444 | 0.1184 | as 1 |
| 6 | 0.30 | 0.0897 | as 0 |

The S2 definition puts both ends at |y| 0.1435 (`definition.py:75`). One foil cannot have two
chords at one y, so way C uses the drawn places, 1.9 mm apart. My call (it is the owner's drawing,
and the mean of the two is the definition value 0.1435).

What the lattice has (measured, T1, `.../sifly-sketch/lattice_rows.py`): 18 strips. Their
leading-edge widths in mm, port to starboard: 36.61 x 4, **1.90**, 35.62 to 35.63 x 8, **1.90**,
36.61 x 4 (the first node at |y| 290.85 mm: tip inset). So each chord step is one sliver strip
1.9 mm wide, next to strips about 19 times wider. The gate `ring_min_width` passes (its value
0.004855 m is a mean over the ring, against 0.00329 m). No source gives the error of a sliver
strip between wide strips; the step is the drawn shape. Open point O11, builder check B14.

Way A (parameter `elevator_way_a = 1`): `elevator_centre` (sections at y -0.1435, 0, 0.1435;
chords 0.1487, 0.1750, 0.1487), `elevator_panel_p` on joint `elevator_p` (y -0.30 to -0.1435,
chords 0.0897 to 0.1184), `elevator_panel_s` on joint `elevator_s` (mirror). Joints
`hs.Joint(name, at_m=(-0.7508, -/+0.1435, 0.8840), axis=(0, 1, 0), limits_deg=(-20, 20))`. This
is the S2 definition as it is.

### 5.5 Mass

- `hs.Body(mass_kg=30.0, cg_m=(-0.1515, 0, 0.13), inertia_cg_kgm2=((2.461, 0, 0), (0, 7.331, 0), (0, 0, 6.164)))`
  (`definition.py:22-26`).
- `hs.PointMass("ballast", 7.0, (0.7, 0, -0.1471))`.
- Total (my arithmetic, parallel-axis rule as `definition.py:38-49`): 37 kg, CG
  (0.0095946, 0, 0.0775757) m, inertia about the total CG
  [[2.89680, 0, 1.33918], [0, 11.88196, 0], [1.33918, 0, 10.27916]] kg m2.
- The foils, the pod and the elevator have no mass of their own; S2 also puts all mass in the
  platform values. The drawn elevator is heavier than before (S2 notes). Open point O3.

### 5.6 Actuators

| Name | Drives | tau (s) | Status | Origin |
|---|---|---|---|---|
| `servo_p` | `elevator_p` | 0.02 | assumed | `definition.py:67` |
| `servo_s` | `elevator_s` | 0.02 | assumed | `definition.py:67` |
| `esc` | `shaft` | 0.1 | assumed | `definition.py:120` |

Panel travel +/-20 deg (`definition.py:65`). Shaft limits 0 to 90 rev/s (`definition.py:113`).

### 5.7 Propeller and open-water record

- `hs.Propeller("shaft", (-0.6587, 0.0, 0.7682), 0.140, limits_revps=(0.0, 90.0), open_water=OPEN_WATER)`.
- `OPEN_WATER = hs.OpenWater(kt=KT, kq=KQ, j_range=(0.0, 1.50), wake_fraction=0.0)`; the values and
  their origin are in section 9.2.
- The propeller is 42 mm aft of the pod tail (pod aft end x -0.6162, `definition.py:127`). The
  pod wake at the disc: no source, so wake fraction 0 (limit L7).

### 5.8 Sensors and reference

- `hs.HeightRadar("a121_left", (0.0, -0.15, 0.0))`, `hs.HeightRadar("a121_right", (0.0, 0.15, 0.0))`
  (default boresight (0, 0, 1)). `hs.Vn300("vn300", (-0.1515, 0.0, -0.06355))` (default axes).
  All "Assumed" in S2 (`definition.py:51-59`).
- The radars are at z = 0. At the trim height the range is about 0.20 m, which is the MiniPOC
  `start_m = 0.2` (`vessels/minipoc/plant.py`). The run file copies the MiniPOC `a121(name)` helper
  and its settings, but needs a SiFly `start_m`. Open point O5.
- `hs.Reference("assets/board_hull.stl", measure=False)` (default placement): display only. Only
  after the owner's word (O7); without it, the craft file has no reference.

### 5.9 Solve and time step (D2, decided 2026-12-16)

The gate: `U dt / trailing ring chord` in 0.5 to 2 at both ends of `speed_range_ms` (README
3015-3040; the limits are a choice, their sensitivity was measured, design 19 item 5). The
chordwise count is `min(12, max(2, round(mean_chord/(U_ref dt))))` (`walree1999` §5.2). For 4 to
15 m/s the trailing ring chord of each part must be in 7.5 dt to 8 dt.

I searched all `dt_s = 0.05 / k` (k = 5 to 100) with a free count of 2 to 12 for each part and a
trailing ring chord of about chord / n. No case holds 4 to 15 m/s (an estimate, not a gate run).

Measured with `hs check` (way A, the real gate):

| Case | dt (s) | U_ref | Range (m/s) | Chordwise main/mast/centre/panel | Result |
|---|---|---|---|---|---|
| T1 | 0.005 | 6 | 4.0 to 11.2 | 4/4/5/3 | all pass (main 1.967 at 11.2; panels 0.577 at 4) |
| - | 0.0025 | 8 | 4.0 to 15 | 5/6/8/5 | all five fail at 4 m/s (0.439 to 0.493) |
| - | 0.0025 | 8 | 4.2 to 15 | 5/6/8/5 | main fails at 4.2 (0.461) |
| T2 | 0.0025 | 8 | 4.2 to 15 | 6/6/8/5 (main set to 6) | all pass (main 1.975 at 15; panels 0.505 at 4.2) |
| - | 0.005 | 8 | 4.1 to 13.8 | | mast fails at 4.1 (0.498) |

Way C (the welded elevator, 18 strips): T1 chordwise 4, passes; T2 chordwise 7, passes
(section 8.3).

**Decided (2026-12-16, D2):** `solve(p)` reads `full_band = p.number("full_band", 0, low=0, high=1)`.

- 0 (default) = T1: `hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 11.2), tables="kept")`.
  10 steps per controller period. Above 11.2 m/s the step health line `speed_line`
  (`sim/advance.py:1257`) says so.
- 1 = T2: `hs.Solve(dt_s=0.0025, reference_speed_ms=8.0, speed_range_ms=(4.2, 15.0), tables="kept").with_part("main_foil", chordwise=6)`.
  20 steps per controller period.
- The decision on T2 waits for its measured step time (R-4, open point O6).
- `density_kgm3` and the free-surface settings stay at the hs3 defaults, as MiniPOC
  (`vessels/minipoc/minipoc.py:134-144`). Each `dt_s` and speed value has the comment "no source;
  step_ratio gate, design section 5.9".

### 5.10 Craft file layout (sketch, not code to copy)

```python
"""SiFly. Foilborne only (Q1). Origin: the SiFly datum, board underside on the centreline.
Geometry from fcs-sandbox2 ros-sim e19fdcbf; see assets/SOURCES.md."""

import math
from pathlib import Path
import hydrosandbox as hs

HERE = Path(__file__).resolve().parent
E837 = hs.Airfoil.from_dat(HERE / "assets/e837.dat")   # wings.py:64-66, owner-identified
N0016 = hs.Airfoil.naca4("0016")                        # wings.py:69-73 (mast)
N0018 = hs.Airfoil.naca4("0018")                        # wings.py:41-117 (elevator)

MAIN_STATIONS = (...)          # clean_main_stations() at e19fdcbf, digest in SOURCES.md
MAST_TOP, MAST_FOOT = (...)    # clean_mast_stations(root_z=POD_NOSE[2])
POD_NOSE = (...)               # :170-171
POD = (...)                    # :131-165
ELEVATOR_QC_X, ELEVATOR_QC_Z = -0.7508, 0.8840   # :71
PLATFORM_MASS_KG = 30.0        # assumed: P/definition.py:22
...                            # each assumed value flagged with its line (section 10)
KT = (...); KQ = (...)         # section 9.2

def main_foil() -> hs.Foil: ...
def mast() -> hs.Strut: ...
def pod() -> hs.Pod: ...
def elevator_c() -> hs.Foil: ...                      # way C: one foil, two hs.MovingPanel
def elevator_a() -> tuple[hs.Foil, hs.Foil, hs.Foil, hs.Joint, hs.Joint]: ...   # way A
def shaft() -> hs.Propeller: ...

def craft(p: hs.Params) -> hs.Craft:
    way_a = p.number("elevator_way_a", 0, low=0, high=1) == 1
    ...
def solve(p: hs.Params) -> hs.Solve:
    full_band = p.number("full_band", 0, low=0, high=1) == 1
    ...
```

### 5.11 Run file

```python
# vessels/sifly/plant.py (layout only)
HERE = Path(__file__).resolve().parent
loaded = hs.load(HERE / "sifly.py", params={})        # T1, way C
craft, solve = loaded.craft, loaded.solve            # the sensors are parts of the craft file
suite = hs.SensorSuite((a121("a121_left"), a121("a121_right"), hs.Vn300Model("vn300", "vn300")),
                       seed=1)                       # a121(): copy of vessels/minipoc/plant.py:53
sim = hs.build(craft, hs.mesh(craft, solve), solve,
               store=hs.Store(Path(os.environ["HS_STORE"])), sensors=suite)
p = craft.thing("elevator_p", hs.MovingPanel)
s = craft.thing("elevator_s", hs.MovingPanel)
trim = sim.trim_problem(motion=hs.STRAIGHT, ties={s.command: p.command}).solve(
    {hs.flight.speed: 6.0, hs.flight.height: 0.20})
STATES = (*(hs.plant.StateEntry(n, 1.0) for n in hs.plant.TRUTH_NAMES),   # x0..x12
          hs.plant.StateEntry("elevator_p.angle", 1.0),                    # x13
          hs.plant.StateEntry("elevator_s.angle", 1.0),                    # x14
          hs.plant.StateEntry("shaft.speed", 1.0),                         # x15
          *APPLIED)                                                        # x16..x18
CONTROLS = (hs.plant.ControlEntry("elevator_p_cmd", 1.0),
            hs.plant.ControlEntry("elevator_s_cmd", 1.0),
            hs.plant.ControlEntry("shaft_cmd", 1.0))
run = hs.plant.Run(sim, trim, states=STATES, controls=CONTROLS, controller_period_s=0.05)
```

- `APPLIED = (StateEntry("elevator_p_cmd.applied", 1.0), StateEntry("elevator_s_cmd.applied", 1.0), StateEntry("shaft_cmd.applied", 1.0))`.
  The source kind `"<control>.applied"` is designed in the controller design
  (`/home/denis/claude-scratch/2026-12-16/designs/2026-12-16-controller-node-design.md`, section
  6.1 item 3, decision D4 of 2026-12-16). This design only uses it; if that design changes the
  form, this list follows it.
- 19 states, 3 controls, all scales 1.0 (rad, rad/s, rev/s, m, m/s).
- `controller_period_s = 0.05` (owner). 0.05 / 0.005 = 10 steps (T1); 0.05 / 0.0025 = 20 (T2).
- **Closed (2026-12-16):** the stale limit is `Run.stale_periods = 2` for every run (controller
  design). At 50 ms the limit is 100 ms. The earlier limit L10 and open point O4 of draft 1 (a
  stale limit equal to the period) are closed.
- `hs.load(..., params={"full_band": 1})` gives T2.
- The run file flies way C only (`craft.thing(..., hs.MovingPanel)` refuses way A). Way A is for
  the measurement 8.7.

### 5.12 Trim

- Pins: `hs.flight.speed = 6.0` m/s (`definition.py:18`), `hs.flight.height = 0.20` m (`:20`).
- Tie: the `elevator_s` command follows the `elevator_p` command.
- Unknowns: pitch, `elevator_p_cmd`, `shaft_cmd`. Rows: force_z, moment_y, force_x (the propeller
  has an `OpenWater`).
- Gates (section 12): the trim converges; `F_body[0]` of the hydrodynamic load without thrust is
  negative.
- Report, not gate: pitch, panel angle (value and sign), shaft speed against the S2 trim
  (`P/results/plant_trim.json`): 1.1297 deg, -3.0347 deg, 36.432 rev/s. The S2 model is a
  different solver with untrusted validation, so a difference is a fact, not a fault.
- My estimate at the S2 shaft speed (B-series cubic, 1025 kg/m3): J 1.176, KT 0.1360, thrust
  71.1 N, torque 2.44 N m, shaft power 559 W. For orientation only.

## 6. Features with no model today

| # | Feature | This design | Stated limit | Measured or reported by |
|---|---|---|---|---|
| F1 | Elevator joint | Way C (section 8) | L1: small-angle boundary condition; the panel corners and wake start do not move (section 8.5) | R-3 (C against A) |
| F2 | Hull | None; the board is mass and display | L2: a state with height < 0 has no hull force; no take-off, no touch-down (Q1) | builder item B6 |
| F3a | Main foil through the pod nose | `main_foil` is one foil through y = 0; the pod has no lattice | L3: no wing-body interference. `hoerner1965` Ch. VII §6: about +4 % lift slope for a body of diameter b/10 (SiFly d/b about 0.095): order only, not applied | none |
| F3b | Mast foot | Mast to the pod axis (S2 definition `:174-178`); the foot is a free tip (the pod has no lattice) | L4: tip loss at the foot. `naca1307` defines "wing alone" as the exposed panels joined together; no corpus source for "to the axis". The foot is about 20 mm above the main foil wake | report the mast side force at trim and at 5 deg sideslip (R-6); open point O8 |
| F3c | Pod | `hs.Pod`, drag along the onset only | L5: no pod lift or moment | none |
| F4 | Drive: ramp 100 rev/s2, power 5 kW | Not modelled (decision 7); `esc` first order 0.1 s | L6: no ramp, no power limit; the torque reaction (about 2.4 N m at trim, one pusher) is not applied in roll | R-5 |
| F5 | Pod wake at the propeller | wake fraction 0 | L7: no source | none |
| F6 | Turns | `hs.STRAIGHT` trim only | L8: runs start straight; turns happen in the free-flight march | none |
| F7 | Servo speed | `FirstOrder` tau 0.02 s, no rate limit (decision 7) | L9: a step above about 9.2 deg gives a first rate above the 462 deg/s no-load speed (owner value, S2 notes 2026-12-03; 462 x 0.02 = 9.24 deg) | R-5 |
| F8 | Cavitation, ventilation | None | L11: none modelled; no corpus check in this design | later design |
| F9 | Propeller Reynolds number | B-series at its own Re | L13: `holtrop1982` §4: the polynomials hold at Re 2e6 and need a correction; SiFly blade Re is about 6e5 (my estimate, no blade chord measured); no correction | none |
| F10 | Panel hinge moment | Lattice moment about the pivot only | L14: potential only; no viscous hinge table for a panel (section 8.4) | R-3 reports it |

(L10 and L12 of draft 1 are closed or moved: L10 by `stale_periods`, L12 is now in 7.1.)

The mast pierces the surface (top z 0.0136 m, water at z 0.20 m at trim), as on MiniPOC and
kitefoil. Builder check B5.

## 7. The elevator joint: corpus and the ways

### 7.1 The geometry

- Centre: fixed, |y| <= 0.1435 m (definition), chord 0.1750 at y 0, 0.1487 at the ends.
- Panels: to |y| 0.30, chord 0.1184 at the root, 0.0897 at the tip; each turns about its own
  quarter chord (x -0.7508, z 0.8840), +/-20 deg.
- At 0 deg the panel trailing edge is 22.7 mm ahead of the centre trailing edge at the joint. At
  +/-20 deg the panel root trailing edge moves about 30 mm in z.
- The drawn gap is 1.9 mm (|y| 142.5 and 144.4 mm): G/c 0.013 to 0.016.
- Not modelled (S2 notes "The elevator as drawn"), stated limit L12:
  - the drawn centre quarter chord is 7 mm aft of the hinge line; the definition puts it on the
    line (with the drawn place, the trailing-edge step is about 30 mm);
  - the 10.8 mm rounded tip caps;
  - the servo bulge under the outer ends of the centre (27.5 % thick at |y| 121 and 143 mm);
  - the gap itself (way C welds the lattice).

### 7.2 What the corpus says about a moving panel next to a fixed part

- `katz1991` §12.7, Fig. 12.33 (Martin and Fortin 1988, VSAERO): a wing with a floating tip at a
  different incidence and a gap. Closed tips give a false deep loss of load at the gap (C_l to
  about -0.6). Open tips give a local dip only. The experiment stays at about 0.45 to 0.5 across
  the gap. Katz: the accurate potential solution is "practically inaccurate" here. (Image read.)
- `hoerner1965` Ch. VII "(c) Longitudinal gap", Fig. 24: a wing cut at the centre line. The
  experiment (A = 6) shows the blunt ends block the flow through the gap for y/c below about 0.03.
- `molland2007` §5.5.1-5.5.2: rudder root gap against a reflection plane: G/c 0.005 gives k 1.9,
  G/c 0.011 gives k 1.8 (about -5 % lift slope); §5.3.4-5.3.5: "increasing the gap decreases the
  lift curve slope".
- `walree1999` §2.5 (md 1300-1341): for partial-span flaps the trailing vortex lines of the flap
  edge elements coincide with the flap edges.
- `newman2018` §5.9: a change of circulation along the span sheds a free vortex of that strength.
- `phillips2004` §6.9 (md 12685-12838): the all-movable surface (stabilator); its deflection is
  the deflection of the whole surface, and its hinge carries all the lift of the surface.

The corpus supports a nearly continuous load across a narrow gap with one trailing vortex for the
load step; free tips at a narrow gap overpredict the loss.

### 7.3 What the corpus does not have

- A lattice rule to join two surfaces that turn relative to each other (a moving joint line).
- Data for an all-moving panel next to a fixed centre with a chord step at large deflection.
- Data for a 1.9 mm gap at this scale with deflection. `naca1307` puts differential incidence out
  of its scope.

### 7.4 How hs3 junctions work today (read and measured)

- Rules A to F join the end of one part to the surface of another (design 19.17, 19.23;
  `mesh/junctions.py`). `JUNCTION_FRACTION = 0.05` (no source, mesh guard) finds ends near another
  part. For parts on different frames, `snap_joined_ends` gives "a note and no record": no weld, no
  rule E (lines 532, 602-603).
- Measured (way A): no `ends_on` gives four `JunctionWarning`s ("... it is a free tip"); with
  `ends_on` (on the joints, and also all on the body frame) four notes "no lattice of another part
  under it". The declaration changes the panel trailing ring chord from 0.03468 to 0.03476 m (this
  agrees with the tip inset removed at the declared end; I did not determine it). No weld and no
  rule E follow.

### 7.5 The ways

| | Way A: free tips | Way B: end-to-end junction across frames | Way C: one welded elevator, panels turn the normals |
|---|---|---|---|
| Source | `katz1991` says free tips overpredict the loss | `walree1999` §2.5, `newman2018` §5.9; no source for a moving joint line | `walree1999` §5.3, §3.2 and thin-wing theory (section 8.4) |
| Needs | nothing new | a new junction rule, per-step joint geometry, both engines | `hs.MovingPanel` (section 8) |
| Limit | L1A: load falls to zero at the joint | large relative angles have no source | small-angle (section 8.5) |

**Decided (2026-12-16, D1): way C, built in this design.** Way A stays as the craft parameter
`elevator_way_a = 1` for the measurement R-3. Way B is not built.

## 8. The all-moving panel (way C)

### 8.1 Rule

A moving panel is a span range of one foil. All chordwise rings of its strips turn their normals
in the kinematic boundary condition by the panel angle, about the pivot line of the panel. The
corners, the collocation points, the normals of the matrix and the wake do not move. This is the
flap rule of `solver/layout.py:29-32` with two differences: all rings of the strip turn, not only
the rings behind a hinge edge; and the pivot line is a chord fraction of the sections, not a ring
edge.

### 8.2 The definition (proposal)

```python
hs.MovingPanel(name, pivot_x_over_c=0.25, *, sections, limits_deg=None, limits_rad=None,
               declared_at=None)
hs.Foil(name, sections=(...), *, panels=(...), flaps=(), on=None, ends_on=None)
```

- `name`: a thing name (one name space with frames and things, no dots). The panel owns its
  signals `angle` (rad), `rate` (rad/s) and its command `<name>_cmd`, as `hs.Flap` does
  (`parts.py:455-480`).
- `pivot_x_over_c` in [0, 1]: the pivot line goes through the points at that chord fraction of the
  first and the last section of the panel (a straight line). SiFly: 0.25.
- `sections = (i, j)`, `0 <= i < j < len(foil.sections)`: the panel covers the foil from section
  `i` to section `j`. Reason (my call): an `eta` value must equal the station place to `SAME_ETA`
  1e-9 (`mesh/lattice.py:85`), or the mesh makes a tiny strip; measured: an `eta` 1.2e-7 off the
  station gave a 1.19e-7 m strip and `ring_min_width` failed. Section indices are exact. A foil
  with a shape source (not typed) refuses a panel in this design.
- Travel: exactly one of `limits_deg` and `limits_rad` (as `Flap`, ruling T7).
- Sign: a positive angle turns the trailing edge toward the lower side of the foil (as `Flap`).
  For SiFly both panel axes are +y.
- `Foil.panels`: a new field. Panels of one foil do not overlap. A foil has flaps or panels, not
  both, in this design (refused). My call: this keeps the flap rule "one hinge edge per foil"
  (`parts.py:622-640`) out of the panel path.
- Things: `Thing = Joint | Flap | MovingPanel | Propeller` (`parts.py:1477`); `FirstOrder` accepts
  it (`parts.py:336, 343`); `_JOINT_OR_FLAP` (`definition/craft.py:610`) includes it.
- Records: the project document (`project/document.py`), the reflection rule
  (`definition/reflection.py:109-133, 240`; a mirrored panel gets `sections` mirrored to
  `(n-1-j, n-1-i)`), `hs describe`, the scene (8.6).
- Not chosen: a `Flap` with a "whole chord" switch. The flap is keyed to a hinge edge, hinge
  tables and `tau_p` in many places (`table_jobs.py:141-232`, `hinge.py`, `drag_tables.py:338-367`);
  a switch would touch each of them. A new class shares the solver arrays (8.3) and touches none.

SiFly:

```python
hs.Foil("elevator", sections=ELEVATOR_SECTIONS, panels=(
    hs.MovingPanel("elevator_p", 0.25, sections=(0, 1), limits_deg=(-20.0, 20.0)),
    hs.MovingPanel("elevator_s", 0.25, sections=(5, 6), limits_deg=(-20.0, 20.0))))
```

### 8.3 The mesh and the layout

`mesh/lattice.py`:

- Chordwise: no hinge edge for a panel. A foil with panels and no flaps keeps the uniform
  stations (`lattice.py:283-284`) and `hinge_index = -1`.
- Spanwise: the panel ends (sections `i` and `j`) are hard points, as flap ends are
  (`lattice.py:30, 337`). Their `eta` is the `eta` of the two sections in the shape stations
  (`Shape.stations`), the same numbers the kinks use, so no tiny strip can come. At SiFly they
  are also kinks.
- Marks: the rings of the panel strips get the panel number in the existing `flap` array, from
  chord index 0 (`flap[strips, 0:] = index`, where a flap writes `hinge_index:` at
  `lattice.py:248`). The panel numbers follow the flap numbers of the foil (here there are none).
- New field `LatticeMesh.pivot` (P, 2, 3): the two ends of each pivot line, from the sections.
- Measured on the sketch (`joined 2`: the same lattice as way C, without the panel marks):
  - T1: elevator chordwise 4, 18 strips, trailing ring chord 0.03325 m, step_ratio 0.6014 at 4 and
    1.684 at 11.2 m/s; all gates pass.
  - T2: chordwise 7, 18 strips, trailing ring chord 0.019 m, step_ratio 0.5525 at 4.2 and 1.973 at
    15 m/s (near the limit 2); all gates pass.
  - The flap stand-in (`joined 4`, hinge edge at 0.25, exact `eta`) also passes T1 and T2 with 18
    strips.

`solver/layout.py`:

- `flap_signals` (`layout.py:343, 394`) gets the panel angle signals after the flaps of each part,
  in part order. `hinge_point`, `hinge_axis` (`layout.py:460-461`) get the pivot ends and the unit
  axis; the axis sign is the one for which a positive angle moves the trailing edge toward the
  lower side. For a panel, `_hinge` (`layout.py:487-504`) reads `LatticeMesh.pivot` in place of
  `nodes[:, hinge_index]`, and takes the "aft" direction from the pivot to the trailing-edge nodes
  (rings ahead of the pivot would give the wrong sign).
- New field `flap_whole` (F,) bool: True for a panel.
- `strip_flap` (`layout.py:455`, today `ring_flap[te_ring]`): -1 for a panel strip. So the drag
  read (`solver/reference/drag.py:71`), the lift-table `tau_p` (`solver/lift_tables.py:349-355`),
  the hinge tables (`solver/hinge.py:190-209`) and the table jobs see a panel strip as a strip
  with no flap. Reason in 8.4.
- New field `ring_arm_sign` (R,) float64: -1.0 for a panel ring whose collocation point is ahead
  of the pivot (its chord fraction less than `pivot_x_over_c`, read from the chordwise stations,
  so it does not depend on the pose: a ring and its pivot are in one rigid group); +1.0 for every
  other ring, flap rings and rings with no flap included. `flap_arm_m` (`layout.py:296-298`,
  today `|arm|`) becomes `ring_arm_sign * |arm|`. For every craft with no panel the arrays are
  `1.0 * |arm|`: the same bits by construction.
- A collocation point exactly on the pivot has arm 0; its sign does not matter. At T2 (7 rings)
  ring 1 is such a ring (collocation at (1 + 0.75) / 7 = 0.25 of the chord).

### 8.4 The engines

Reference engine (NumPy):

- Geometry: `Layout.geometry` (`layout.py:276-298`) turns `normals_kinematic` of all panel rings by
  the panel angle (no code change; `ring_flap` marks them) and gives the signed arm (8.3).
- Lift corrections part A: `ring_lift` (`solver/reference/kernels.py:783-815`) turns by `f_d *
  delta`; a panel strip has `tau_p` NaN, so `f_d = 1` (`lift_tables.py:570`). No code change.
- Rate term: `collocation_onset` (`solver/reference/step.py:688-701`) adds
  `flap_rate * flap_arm_m` along `normals_kinematic`. With the signed arm, the rings ahead of the
  pivot move the other way. No code change beyond the sign.
- Flap rate and angles: `step.py:1089-1124` (no change).
- Moments: `flap_moments` (`solver/reference/loads.py:378-409`) sums the ring forces of
  `ring_flap` f about the moved hinge line: for a panel this is the pivot moment of all its rings.
  No change.
- Drag: `reference/drag.py:71` reads flap 0 for a panel strip (`strip_flap` -1).

Warp engine:

- Device arrays (`solver/device/arrays.py:5-55`): `ring_flap`, `hinge_point`, `hinge_axis` carry
  the panel rows as flap rows. No change.
- Geometry kernel (`solver/device/_geometry_kernels.py:91-111`): a new input `ring_arm_sign`
  (device array from the layout field); `length = ring_arm_sign[r] * wp.length(arm)`. This is the
  one kernel change. With 1.0 the fp32 product is the same bits.
- Lift kernel (`solver/device/_lift_kernels.py:175-236`): the rate term uses `flap_arm_m`; no change
  with the signed arm.
- Loads kernel (`solver/device/_loads_kernels.py:238-264`): flap moments about the moved hinge; no
  change.
- Captive and wake kernels (`solver/device/_captive_kernels.py`, `_wake_kernels.py`): the builder
  checks each use of `ring_flap` and `flap_arm_m` (grep hits listed in B11).

Read and found with no change needed (a panel strip has `strip_flap` -1):

- Lift corrections part B (`solver/lift_tables.py:680-695, 740-760`): `alpha_e = cl_l / a_v +
  alpha_0v - tau_v delta - D`, with `tau_v delta` = 0 for a strip with no flap, and the table read
  at flap 0. The panel angle is not lost: it is in `cl_l` (the lattice turned the normals), so
  `alpha_e` is the incidence of the plain section that gives `cl_l`, which is the incidence of
  the turned section. The stall and validity lines then see the panel angle through `alpha_e`.
- Hinge tables (`solver/hinge.py:189-215`): `flap_tables` returns None when no strip has
  `strip_flap >= 0`, so a craft with panels and no flaps needs no hinge table.
  `hinge.py:429-433` checks one angle for each flap signal: the panel signals are flap signals, so
  the count agrees.
- Validity (`sim/validity.py:460-480`): the hinge events loop over the flap signals and select
  strips with `strip_flap == flap`: a panel has no such strips, so no hinge event.
- `table_jobs.py`, `drag_tables.py`: no hinge job and no flap axis for a panel strip.

Not read (builder check B11): the other uses listed there.

### 8.5 What the corpus supports, what has no source, the stated limit

Supported:

- The boundary condition turned on an undeflected lattice: `walree1999` §5.3 (cited at
  `layout.py:29-32`) and §3.2 (md 2329-2362): "consistent with the linearization applied in thin
  wing theory where the tangential flow boundary conditions are applied at the reference plane".
- The small-disturbance basis: `bisplinghoff1955` Ch. 5, §5-1 and §5-4 (md 6581-6701): boundary
  conditions on z = 0 for a nearly plane wing with small slopes; `katz1991` perturbation methods
  (md 5140-5147): the thin-airfoil solution is the first term of a small-disturbance expansion.
- `f_d = 1` for a panel strip: a section turned whole by delta is the same section at incidence
  + delta. This is a kinematic identity, not a physics model; T-11 tests it on the boundary
  condition. No corpus cite is needed for it. `phillips2004` §4.3 (md 7805-7832) names the
  surface ("the entire horizontal tail rotates ... an all-flying tail") and Ch. 6 (md
  12812-12838) says its hinge "must carry all of the lift developed on the surface". So no flap
  effectiveness and no hinge table apply, and the drag read by lift coefficient
  (`reference/drag.py:44-45`) of the plain section holds.
- The trailing vortex at the panel end: `walree1999` §2.5 (strip edges on the flap edges; the panel
  ends are hard points) and `newman2018` §5.9.
- A welded (open) lattice at a narrow gap is nearer to experiment than closed tips: `katz1991`
  Fig. 12.33.

No source:

- The welded lattice at large relative angle: the real panel root moves 30 mm at 20 deg and a gap
  opens; the lattice keeps the centre and the panel joined.
- The size of the small-angle error at 10 and 20 deg for this case: measured (8.7), not from a
  source.
- The rate term ahead of the pivot (signed arm): kinematics of a rigid turn; the corpus tests
  (`walree1999` impulsive flap tests, md 4531-4548) cover trailing-edge flaps only.
- The panel hinge moment from the potential lattice only (L14).

**Stated limit L1:** the panel turns its normals only. Its corners, its trailing edge and the start
of its wake stay at 0 deg: at 20 deg the root trailing edge is about 30 mm (0.25 panel chord) from
its real place. The boundary condition is linearized (small angles). The joint stays welded at all
angles. No source gives the error; 8.7 measures it.

### 8.6 The drawn shape

The lattice does not move. For display, the scene turns the whole loft of the panel about its
pivot line, as it turns a flap about its hinge line today (`export/scene.py:15-21`, `FlapScene`
`scene.py:115-`). A `PanelScene` (or `FlapScene` with the pivot) gives `hinge_a`, `hinge_b` = the
pivot ends and the rings of all the panel strips. The studio shows the turned panel; the solver
does not use the display shape. My call: the owner reads the panel angle on the shape.

### 8.7 The measurement (report only)

- Cases: way C and way A, both panels at the same angle 0, +5, -5, +10, -10, +20, -20 deg.
- Condition: one captive case for each row (a captive case is one solve with a straight wake,
  `sim/trim.py:858-870`; its `pose=` gives `hs.flight.height`, `hs.flight.pitch`,
  `hs.flight.roll`; the onset is surge `U cos p`, heave `U sin p`, `docs/write-a-craft.md`
  "The free surface"). First solve the way C trim of 5.12. Take its pitch `p` and its shaft
  speed. Hold them, with U 6 m/s, height 0.20 m and roll 0, for all rows; only the panel angle
  changes from row to row (the same angle on both panels).
- Values: elevator lift, pitching moment about the CG, induced drag, the moment of each panel about
  its pivot, and the span load of the two strips next to each 1.9 mm sliver (the wide strip of the
  centre and the wide strip of the panel; the sliver strip itself is not a sure place, 5.4.3).
- Output: the table of absolute and relative differences C minus A, in the record
  `docs/validation/sifly.md`.
- No pass band: no source gives one (open point O1).
- Way C at 0 deg is the welded elevator, so the row 0 deg is also the draft-1 measure of way A
  against one whole elevator.

### 8.8 Frozen digests

- No existing craft has a `MovingPanel`. The signed arm is +1 for all flap rings (bit-same).
  `strip_flap` and all flap arrays are unchanged for crafts with no panel.
- Gate: `tests/baseline/test_frozen_keys.py` and the sim and Warp keys with digests show 0
  changed keys. SiFly adds new keys only.

## 9. What must be made

### 9.1 Section drag tables and the E837 file (D3, decided 2026-12-16)

Sections: E837 (main foil), NACA 0016 (mast), NACA 0018 (elevator). No flap and no hinge table
(the panels read the plain NACA 0018 table, 8.5).

E837 file:

- Copy to `vessels/sifly/assets/e837.dat` the file
  `.pixi/envs/tables/lib/python3.14/site-packages/aerosandbox/geometry/airfoil/airfoil_database/e837.dat`
  of aerosandbox 4.2.10 (the `tables` environment of `pixi.lock`).
- SHA-256 `2d49e245c5a844a003d06b2ad42bfe6ceb3e1483793b2d0c74b4ec4c19ad75e9`. The pterasoftware
  copy (`crosscheck` env) has the same digest. Header "EPPLER E837 HYDROFOIL AIRFOIL", 61 points.
- `SOURCES.md` states: the path, the package and version, the digest, and "the UIUC airfoil
  database format; the UIUC origin is not confirmed". Licence of the aerosandbox airfoil database:
  builder check B12.
- Stated note: symmetric (camber 0, my check), t/c 0.161 at x/c 0.37; the scan gives t/c 0.159
  (S2 planform meta `toc`, `P/cad/wings.py:64-66`). The main foil lift at zero pitch comes from the
  2.2 deg twist only.
- NACA 0016 and 0018: `hs.Airfoil.naca4("0016")`, `hs.Airfoil.naca4("0018")`. Mast t/c 0.16 from
  the scan t/c 0.164 rounded (`P/cad/wings.py:69-73`).

Commands (after the craft file exists; the store is on the SSD):

```
HS_STORE=~/claude-scratch/<date>/sifly-store pixi run python vessels/sifly/plant.py
#   hs.build raises hs.MissingKeys, writes <store>/jobs/<file> and prints the next command
pixi run -e tables make-tables <store>/jobs/<file>
```

Or: `hs.tables_needed(craft, solve, store=hs.Store(folder))` and
`hydrosandbox.solver.table_jobs.write_jobs(jobs, folder)`. Run once for T1 and once for T2
(`params={"full_band": 1}`): the Re ranges differ. The kept store for the repo tests follows the
MiniPOC practice (B7).

### 9.2 Open-water record (B-series)

- Source: `lewandowski2004` Appendix B, p. 136 (md 4160-4232): the B-series regression (van
  Lammeren et al. 1969), `K = sum C J^s (P/D)^t (AE/A0)^u Z^v`, 39 KT rows, 47 KQ rows. The text (md
  2813-2870) gives Z 2 to 7 and AE/A0 0.30 to 1.05; the P/D range is not in the text I read (O9).
- Check done: the S2 tuples (`P/propeller.py`) equal the corpus table row by row (86 rows). Six
  exponent cells are damaged in the OCR text (KT rows 3, 9, 20, 33; KQ rows 17, 41); the page image
  gives 1, 0, 0, 0, 1, 1. The S2 quadratic fits are not used.
- Inputs: P/D 1.4 (assumed, `definition.py:103`), AE/A0 0.50 (assumed, `:103`), Z 3 (`:103`),
  D 0.140 m (`:96`).
- Each term has s <= 3, so the series is an exact cubic in J (matches the full series to 5e-16):
  - `KT = (0.5463838888915197, -0.19396867941548812, -0.20235918896531194, 0.06008552672668481)`
  - `KQ = (0.11120640064936, -0.042383015753353605, -0.02640542023999999, 0.005269126194612795)`
  (coefficients of J^0 to J^3).
- KT = 0 at J 1.5074. `j_range=(0.0, 1.50)`, my call: the series value from J 0 to the zero-thrust
  point; outside it the end value is kept (hs3 rule).
- A test recomputes KT and KQ from a transcription of the corpus table made from the page image,
  `tests/vessels/data/bseries_lewandowski2004_appB.csv` (columns `kind,C,s,t,u,v`; 86 rows).

## 10. Values and their status (Q3)

Each "assumed" or "no origin" value has `# assumed: P/definition.py:N` (or `# no origin`) in the
craft file. Status words of Q3: measured on the scan, owner's CAD, assumed, no origin; plus
"measured (owner)" for hand measures.

| Value | Used value | Source (S2 file:line) | Status | Note (word of the source) |
|---|---|---|---|---|
| Main foil planform, twist, depth | 5.4.1 | `planform.json` via `cleanup.py:12-31, 94-225` | measured on the scan | tip resample "chosen" |
| Main foil section E837 | `e837.dat` | `cad/wings.py:64-66`, assets README:12 | assumed | "user-identified, not measured"; scan t/c 0.159, file 0.161 |
| Mast stations, chord | 5.4 | `cleanup.py:34-38, 228-250` | measured on the scan | station count "chosen" |
| Mast to the pod axis | foot z 0.769 | `definition.py:174-187` | assumed | S2 rule with a citation; no corpus source (O8) |
| Mast section NACA 0016 | t/c 0.16 | `cad/wings.py:69-73` | measured on the scan | t/c 0.164 rounded; family chosen |
| Pod stations, nose | 5.4.2 | `definition.py:123-171` | no origin | matches the scan meridian of fcs-sandbox-bis (recon §1.3) |
| Elevator geometry | 5.4.3 | `definition.py:61-90`, `cad/wings.py:41-117`, S2 notes | owner's CAD | centre on the panel QC line is a choice (drawn QC 7 mm aft) |
| Elevator travel | +/-20 deg | `definition.py:65` | assumed | "mechanical travel, fcs-sandbox" |
| Servo tau | 0.02 s | `definition.py:67` | assumed | "fcs-sandbox's elevator servo lag" |
| Propeller position | (-0.6587, 0, 0.7682) | `definition.py:93` | measured on the scan | scan datum `prop_body_m` |
| Propeller D, Z | 0.140 m, 3 | `definition.py:96, 103` | measured (owner) | 2026-12-10 |
| P/D | 1.4 | `definition.py:103` | assumed | "use 1.4 for now" |
| AE/A0 | 0.50 | `definition.py:103` | assumed | "estimated from the blade width" |
| B-series as the propeller | 9.2 | `definition.py:98-103` | assumed | "stand-in" |
| Wake fraction | 0 | - | no origin | |
| Shaft limits | 0 to 90 rev/s | `definition.py:113` | assumed | "chosen" |
| ESC tau | 0.1 s | `definition.py:120` | assumed | MiniPOC value |
| Shaft ramp | 100 rev/s2 (not modelled) | `definition.py:121` | assumed | MiniPOC value |
| Motor power | 5 kW (not modelled) | `definition.py:117` | assumed | owner 2026-11-05, "at the shaft (chosen)" |
| Platform mass | 30 kg | `definition.py:22` | assumed | "the bare autonomous platform, no rider" |
| Platform CG | (-0.1515, 0, 0.13) | `definition.py:24` | measured on the scan | "the scan's marker" |
| Platform inertia | diag(2.461, 7.331, 6.164) | `definition.py:26` | no origin | likely a plate-and-point estimate |
| Ballast | 7 kg at (0.7, 0, -0.1471) | `definition.py:30-31` | assumed | "design choice" from a sweep |
| VN300 mount | (-0.1515, 0, -0.06355) | `definition.py:51-59` | assumed | "no SiFly sensor layout is documented" |
| A121 mounts | (0, -/+0.15, 0), down | `definition.py:51-59` | assumed | same |
| A121 settings | MiniPOC values, `start_m` open | `vessels/minipoc/plant.py` | no origin | for SiFly |
| Water density | 1025 kg/m3 | hs3 default | no origin | B4 |

The trim speed and height (6 m/s, 0.20 m, `definition.py:18-20`) are an operating point.

## 11. Constraints

- C1. Nothing at import in `sifly.py`; no import of another file of the folder.
- C2. Paths from the craft file folder (`assets/...`).
- C3. Names without dots; one name space for frames and things.
- C4. `dt_s` divides 0.05 s.
- C5. At most 32 states and 8 controls (19 and 3 used).
- C6. No S2 validation numbers, digitised points or citations.
- C7. ASD-STE100 text in comments, `SOURCES.md` and the record.
- C8. Test diet: focused tests per task, one full tier at the end (owner, 2026-11-28, 2026-11-30).
- C9. One heavy job at a time; JAX and Warp jobs capped; no VRAM held while idle.
- C10. A refactor deletes the old surface and migrates callers in the same commit (CLAUDE.md).
- C11. 0 changed frozen digests (8.8).

## 12. Tests and gates

Fast tier, no GPU:

| # | Test | Pass rule | Origin of the number |
|---|---|---|---|
| T-1 | `hs check vessels/sifly/sifly.py` | all gates pass for `full_band` 0 and 1, way C | hs3 gates |
| T-2 | Station digest | SHA-256 of the literals rounded to 1e-10 equals `SOURCES.md` | record, section 4 |
| T-3 | Mass | 37 kg, CG and inertia of 5.5 to relative 1e-9 | arithmetic of `definition.py:22-49` |
| T-4 | Open water | KT, KQ equal the sum over the transcribed corpus table to 1e-12; KT(1.5074) = 0 to 1e-4 | `lewandowski2004` App. B |
| T-5 | Names | controls and signals as 5.3 | contract |
| T-6 | Panel sign | `elevator_p` at +0.1 rad: the kinematic normals of its rings equal the normals turned +0.1 rad about +y | 5.2 |
| T-7 | Run file shape | 19 states and 3 controls in contract order; `controller_period_s == 0.05`; `0.05 / dt_s` whole | contract |
| T-8 | Way A warnings | `elevator_way_a = 1` gives exactly the four expected `JunctionWarning`s; way C gives none | 7.4 |
| T-9 | MovingPanel refusals | refused: `i >= j`, index out of range, overlap, flaps and panels on one foil, untyped foil, pivot outside [0, 1], both or no limits | 8.2 |
| T-10 | Lattice marks | all chordwise rings of the panel strips marked; no hinge edge; panel ends are strip edges; no strip under 0.1 x mean ring chord | 8.3 |
| T-11 | Identity | for a panel ring, `onset . n_kin(delta)` equals `R(-delta) onset . n` to 1e-12 (Rodrigues) at delta 0.1 and 0.35 rad | 8.1 |
| T-12 | Signed arm | at T1 (4 rings, no collocation point on the pivot): `ring_arm_sign` -1 ahead of the pivot, +1 behind; +1 for every ring of the existing test crafts; `flap_arm_m` bit-equal to today for them | 8.3 |
| T-13 | Panel strips | `strip_flap` -1, `f_d` 1, drag read with flap 0, no hinge job | 8.4 |
| T-14 | Frozen | `tests/baseline/test_frozen_keys.py` and `tests/baseline/test_typed_crafts.py` (their keys include the Warp engine, `tests/baseline/crafts.py`): 0 changed keys | 8.8 |

Engine tier (GPU):

| # | Test | Pass rule | Origin |
|---|---|---|---|
| E-1 | Reference against Warp, SiFly way C, panels at 0, +10, -20 deg | within the tolerance that the existing engine-pair tests use (`tests/sim/test_engine.py`, `tests/sim/test_engine_seam.py`; the builder takes the value from there) | existing engine-pair tests |

Reference tier (by hand, kept tables):

| # | Test | Pass rule | Origin |
|---|---|---|---|
| R-1 | Trim at 6 m/s, 0.20 m, tied | converges; hydro `F_body[0] < 0` | CLAUDE.md |
| R-2 | Trim against S2 | report pitch, panel angle (value and sign), shaft speed against 1.1297 deg, -3.0347 deg, 36.432 rev/s | comparison only |
| R-3 | Way C against way A (8.7) | report | no source for a band |
| R-4 | Step time T1 and T2 | report, with the real-time ratio against 50 ms | no target in this design |
| R-5 | Lockstep run, 10 s, stand-in | report max abs panel rate (against 462 deg/s), max power `2 pi n Q` (against 5 kW), max shaft acceleration (against 100 rev/s2), fallback count | L6, L9 |
| R-6 | Mast side force | report at trim and at 5 deg sideslip | L4 |

## 13. Left to the builder

- B1. Copy the station literals from `.../sifly-sketch/stations.py`; write `SOURCES.md` with the
  command and the rounded digest.
- B2. Transcribe the corpus B-series table for T-4 from the page image (p. 136), not from S2.
- B3. Confirm that `POD_PITCH` is unused by the S2 pod part.
- B4. Confirm the S2 water density before R-2.
- B5. The surface-piercing mast: same solve treatment as MiniPOC and kitefoil.
- B6. A health line for a negative height, or the limit as text in the craft docstring.
- B7. `vessels/projects.py` (`CRAFTS`), the saved project, the kept tables for the repo tests as
  for MiniPOC. The default craft (way C) has no `JunctionWarning`; only the way A test filters them.
- B8. Measure the T2 step time (R-4) and write it in the record.
- B9. The A121 settings of the run file after O5.
- B10. Delete scratch clones and stores after use.
- B11. Check each use of `ring_flap`, `flap_arm_m`, `strip_flap` and `flap_signals` for a panel:
  `sim/validity.py:286, 408, 470`, `sim/trim.py`, `sim/simulator.py`, `sim/advance.py`,
  `solver/device/_captive_kernels.py`, `solver/device/_wake_kernels.py`,
  `solver/reference/cut.py`, `export/scene.py`, `cad/solid_file.py`.
- B12. The licence of the aerosandbox airfoil database for the copy of `e837.dat`.
- B13. The `APPLIED` state entries: build after the controller design 6.1 item 3 is in the code.
- B14. The 1.9 mm sliver strip (5.4.3): compare the wake core (`wake_core` of `hs.Solve`, a
  fraction of the wake element, `walree1999` §5.2) with 1.9 mm, and report the strip load of the
  sliver and its neighbours at 0 deg. Report to the owner; no gate.

## 14. Decisions and open points

Decided (owner, 2026-12-16): Q1, Q2, Q3, D1 (way C in this design), D2 (T1 default, T2 behind
`full_band`), D3 (E837 file copied with its origin), the 19-state contract, `stale_periods = 2`,
`controller_period_s = 0.05`, the datum origin, the panel sign, one-to-one names.

Closed by these: draft-1 O2 (the joint way), O4 (stale limit), O7 (speed band default), O9 (E837
file).

Open for the owner:

- O1. A pass band for way C against way A (8.7), or report only.
- O2. The applied-command source of x16 to x18: owned by the controller design (6.1 item 3);
  this design uses its names.
- O3. Platform mass and inertia: 30 kg assumed, inertia with no origin; the drawn elevator is
  heavier.
- O4. Control name `shaft_cmd` (hs3, pycontrol) against `shaft_speed` (firmware yaml).
- O5. The A121 `start_m` and settings for SiFly; mounts at z = 0 give 0.20 m at trim.
- O6. T2 as a standard after its step time (R-4).
- O7. The board STL as a display reference ("rough model").
- O8. The mast carried to the pod axis has no corpus source.
- O9. P/D 1.4 inside the B-series range is not confirmed in the corpus text.
- O10. Real values for the assumed rows of section 10 (P/D, AE/A0, propeller, ESC, servo, sensor
  mounts).
- O11. The elevator places at |y| 0.1425 and 0.1444 (drawn) in place of 0.1435 (definition),
  5.4.3. They make a 1.9 mm sliver strip at each chord step (no source for its error; B14 reports
  it). Other choice: one place and a chord step spread over one normal strip (not the drawn
  shape).
- O12. A differential panel case (P +10, S -10 deg) added to 8.7, for the roll and yaw moments.

## 15. My calls

1. Approach (a), literals from one recorded run of S2's clean-up (rounded digest).
2. Keep the S2 six-station tip resample; the mast as two sections.
3. All names of 5.3; lower-case panel names to give the firmware command names.
4. Run-file tuples written out in contract order.
5. `j_range = (0.0, 1.50)`; the exact cubic; wake fraction 0.
6. Way C elevator sections at the drawn |y| 0.1425 and 0.1444.
7. `hs.MovingPanel` as a new class with `sections=(i, j)` (exact places), not a `Flap` switch.
8. A foil has flaps or panels, not both (first version).
9. Panel strips are "no flap" for tables and lift factors (`f_d = 1`, no hinge job).
10. Signed `flap_arm_m` through a pose-free layout array `ring_arm_sign`, the one change of the
    rate term in both engines.
11. Way A kept as `elevator_way_a = 1`, filtered warnings in its test only.
12. Measurement 8.7 at a fixed pose from the way C trim; report only.
13. The display turns the whole panel loft about the pivot.
14. A121 settings from MiniPOC except `start_m`; board STL as a display reference.
15. Report-only rules where no source gives a band (R-2 to R-6, 8.7).
16. The status word "measured (owner)" for D and Z.

---

## Built (2026-12-16, branch `sifly-craft`, plan Tasks 1 to 8)

The plan `docs/superpowers/plans/2026-12-16-sifly-craft.md` is built on the branch `sifly-craft`
(base `main` c96704ca). The measurements are in `docs/validation/sifly.md`, with the commit and
the command of each table.

Whole tier on d4b52e2e (2026-12-16, one run): `lint` clean; `typecheck` and `typecheck-ros` 0 errors; `test-all` 4510 passed, 1 skipped, 24 xfailed, 0 failed (883 s); the `plant_run` tests with `HS_STORE` and `HS_STORE_SIFLY` 7 passed; `test-studio` 257 passed; `test-ros` 49 passed; `test-reference` 19 passed (1017 s; it holds the reference flight keys of the baseline and the two panel marches). The page tiers did not run (no page code changed).

### Results

- `hs.MovingPanel` is built through all layers: definition (ac3a96d0), lattice (ded850d0),
  layout and reference engine (ff4a4f64, 0b498ce2), `flap_load_of` (aecf1120), Warp engine
  (000f6c0a), drawn panel, pose and studio message (d8f767c3, 02cad505).
- The craft file `vessels/sifly/sifly.py` (way C; way A by `elevator_way_a = 1`), its assets and
  its saved project (e922afb0, e9e89457, 3623b49a). The run file `vessels/sifly/plant.py` with
  16 states (b76cfaef); 19 states since the controller plan, task 4 (x16 to x18, the applied
  commands). The baseline craft `file_sifly` (8ccd4a9f). The report script and E-1
  (b06ed330). The gate `loop` of `ros/scripts/loop_gate.py` with `--run` (33fb8efe; the
  fallback count 123d1d87; the cut at the last step a1119a22).
- R-1, the trim at 6 m/s and 0.20 m: pitch 1.35253 deg, panels -3.81759 deg, shaft 36.6015
  rev/s; 324 steps, 2 corrections; hydrodynamic `F_body[0]` -65.58 N. R-2: the S2 values
  (1.1297 deg, -3.0347 deg, 36.432 rev/s) are for comparison only; S2 is another solver.
- E-1 (bands of Task 4): the largest part force error 6.7e-7, moment 4.8e-7 (`RUN_BAND` 1e-4);
  panel moments 8.8e-6 (`ENGINE_BAND` 2e-4).
- R-3, way C against way A (report only, O1): at +10 deg the elevator lift is 371.9 N against
  253.3 N (+47 %), the panel moment 0.456 N m against 0.385 N m (+18 %); at -10 deg -337.4 N
  against -227.0 N (+49 %), -0.448 N m against -0.388 N m (+16 %).
- B14: the core radius of the trailing lines of each 1.9 mm sliver strip is 12.3 mm (the rule
  of design 19.15 takes the width of the wake ring: 24.692 mm for the sliver).
- R-4: T1 1.69 ms per step (10 steps: 0.34 of the 50 ms period); T2 2.98 ms (20 steps: 1.19 of
  the period; 1.17 in an earlier run), the step of the core only. With all costs of the node,
  R-5 takes 2.10 ms per T1 step (4.19 s for 2000 steps). O6 stays open.
- R-5 (lockstep, 10 s, trim controller; of commit 2ab7d3f4, 16 states; the run of the 19-state
  run file is in `docs/validation/sifly_loop.md`, section 2): largest panel rate 3.5e-8 rad/s (L9: 462 deg/s),
  largest `2 pi n Q` 575.1 W (L6: 5 kW), largest shaft acceleration 1.8e-5 rev/s2 (L6: 100
  rev/s2); 2239 commands with a stamp to step 2000 (2229 for the records and setpoints of the
  steps 0 to 2000), 72 fallback commands, the last at step 40 (5 fresh setpoints end the
  fallback; the stale limit was 50 ms at that commit, PR1: `stale_periods` is built since, limit 100 ms); at 10 s height 0.200233 m, pitch 1.35327 deg.
  The counts change from run to run with the count of records of step 0 before the first
  setpoint (1 and 28).
- R-6: at 5 deg sideslip the mast F_y is -384.5 N (lattice -382.9 N).
- The record lists six results that need a look (`docs/validation/sifly.md`): the sign change
  of the way A centre end strip at +-20 deg, the sign of the two-step panel moments of E-1
  against the settled ones (the cause from the code: no rate term and the start change of the
  circulation in the two steps), the captive against settled lift offset, the sliver core, the
  count of records of step 0 of R-5 that changes from run to run, and T2 above the period.

### Corrections to this design

| Place | The design said | The truth is |
| --- | --- | --- |
| 5.3 (line 250) | `hs describe` lists the controls as `shaft_cmd`, `elevator_p_cmd`, `elevator_s_cmd` (measured on the sketch) | `hs describe` lists the controls in the contract order: `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd` (the actuator order of the craft file). The run file still writes its tuples in contract order. |
| 8.6 | the studio shows the turned panel | the studio turns no piece (also no flap); it draws the pivot as a hinge mark. Only `hs.export.pose` and `hs pose` turn a piece. |
| 5.11, G7 | the run file has 19 states | the run file had 16 states and 3 controls (PR1, b76cfaef); the controller plan adds x16 to x18, the applied commands (task 4): 19 states now, as this design said; `Run.stale_periods` is built (controller plan, task 2). |
| 5.9, T2 | T2: all pass, panels 0.505 at 4.2 m/s | all pass, but the smallest `step_ratio` of T2 is that of the mast: 0.5104 at 4.2 m/s (limit 0.5), with the mast at chordwise 6 (Task 6, `hs check`). |
| 8.2, 8.3 (the pivot) | each panel turns about its own quarter chord line | the pivot is the line of the sections (the chord line) at the pivot fraction; a junction snap does not move it (T2-c). The sign of the arm of a ring comes from the chord fraction; the size of the arm comes from the straight pivot line between the two panel ends. On a panel with a kink the two can disagree. The SiFly panels have no kink. |

### Rulings

The rulings of the plan (PR1 to PR10):

| # | Ruling | State |
| --- | --- | --- |
| PR1 | The run file has 16 states here, 19 with the controller plan; `stale_periods` there | closed: built (b76cfaef); `stale_periods` built by the controller plan, task 2: the stale limit is 100 ms (two periods of 50 ms); the controller plan, task 4, adds x16 to x18 (19 states) |
| PR2 | A document writes `panels` only when the foil has a panel | built (ac3a96d0); the saved projects stay byte-equal |
| PR3 | New baseline keys are added keys, not changed keys (`update.py`, a section in `rulings.md`) | built; 0 existing keys changed |
| PR4 | A121 `start_m` 0.10 m for SiFly (no source) | built; O5 open |
| PR5 | No board STL, no `hs.Reference` | built; O7 open |
| PR6 | The run-file tests use the mark `plant_run` | built |
| PR7 | The panel tests use a small typed wing (`tests/panel_wing.py`) | built |
| PR8 | The display reuses `FlapScene` with the pivot ends | built; the page needs no change |
| PR9 | "No hull force below height 0" is text, not a health line | built (docstring of `sifly.py`, the record) |
| PR10 | SiFly joins the baseline as `file_sifly` with no tables | built (8ccd4a9f); `test_typed_crafts.py` 53.6 s before, 51.8 s after (wall, parallel workers). `file_sifly` is loaded with no tables, so it has no `sim/warp`, `sim/trim` or `sim/advance` key: no frozen key guards the Warp panel path. The engine-pair tests guard it (`tests/sim/test_panel_engines.py`, `tests/vessels/test_sifly_engines.py`). |

The rulings made in the run:

| # | Ruling |
| --- | --- |
| PF1 (pre-flight) | Task 1 asserts that no existing foil document has `panels`, and runs `tests/vessels/test_projects.py` and `tests/vessels/test_saved_craft.py` as the byte-equal guard (the plan named the wrong pair of files). |
| T1-a | A panel name clash raises `hs.DuplicateName` (the existing pattern), not `InvalidDefinition`. |
| T1-b | `panel_range(panel)` is the one reader of the section range of a panel outside `parts.py`. |
| T2-a | The mesh refuses a panel end that the short end rule leaves out (the rule of a break and an airfoil step). |
| T2-b | The rulings kind `add` of `tests/baseline/update.py` (it excuses no key) is the form of PR3. |
| T2-c | The pivot is the line of the sections (the chord line); a junction snap does not move it (stated in the docstring). |
| T3-a | `flap_load_of` accepts a `MovingPanel`: `FlapLoad(section_nm=None, lattice_nm=<pivot moment>)`. |
| T4-a | The panel moment pair of the engines uses `ENGINE_BAND` 2e-4 (`tests/sim/test_advance_flap_load.py:39`). |
| T4-b | The captive panel moments of the engine pair come from two seam steps; the slow march uses the same inputs on both engines. |
| T5-a | In the studio craft message a panel is a thing `flaps.<name>` of kind `flap`; its rows say "moving panel". |
| T5-b | Pose key `<part>.flaps[k]`; `hs pose` names a panel as a flap row; Rhino name `<part> panel <n> pivot`. |
| T8-a | The whole tier runs one time, by the controller, on the final tree after the final review; Task 8 runs the focused tests and the guard set only. |

Calls of Task 8 (implementer calls; the owner must check):

- The panel moments of R-3 come from a settled Warp march (the settle rule of the trim), not
  from the two seam steps of E-1: the two-step values have the other sign at +10 and -20 deg.
- The way A panel moment of R-3 is the lattice part of the joint moment, `(M_o - a x F) . e`,
  so that it is the same quantity as `lattice_nm` of way C.
- "Lattice drag" in R-3 is the lattice force of the elevator along the opposite of the onset
  (induced and wave parts; no section drag).
- The strip loads of R-3 are per strip width (N/m), because the strips of the two ways have
  different widths. A sliver is a strip narrower than 5 mm (`SLIVER_WIDTH_M`, no source).
- T2 of R-4 has its own trim with the pins and the tie of the run file, and the sensor suite of
  the run file.
- The rates and the power of R-5 are made after the run from the published values: no topic
  gives a rate or a torque. A fallback command of R-5 is a command with the values of the
  command of the trim (float64), a stated limit of the gate (no message gives the mode of each
  command); a command with `answers_step` -1 is counted apart. The gate counts the commands
  and the statuses with a stamp to the last step.
- The facts load of `loop_gate.py` (`_run_facts`, a load of the run before the launch) is for
  the gate `loop` only; the gates `realtime` and `lockstep` keep the MiniPOC constants and
  refuse `--run`, so their start times stay comparable with `docs/validation/plant_node.md`.
- `file_sifly` has a `MOVED` case (`elevator_p` 0.1 rad, `elevator_s` -0.07 rad) and no trim
  case (the baseline trims have no drag tables; the SiFly trim needs the propeller row).

### What moved on purpose

- New baseline keys (added, none changed or gone; counts from the `add` sections of
  `tests/baseline/rulings.md`): 52 `mesh/lattice/*/pivot` keys (Task 2), 32 `layout/flap_whole`
  and `layout/ring_arm_sign` keys (Task 3), 573 keys of the new craft `file_sifly` (Task 8).
- The studio craft message has a panel as a thing (T5-a).
- `Outputs.flap_load_of` accepts a panel (T3-a).
- The refusal of `hs pose` names the moving panels ("a pose moves the joints, the flaps and the
  moving panels only").
- Other texts that name the panel now: `Craft.own`, `FirstOrder` ("hs.Joint, hs.Flap,
  hs.MovingPanel or hs.Propeller"), `Craft.thing(kind=...)`, the kinds of `ruled_sections`; and
  after the final review the gate `ring_min_width` ("a panel end"), the refusal of
  `limits_deg`, the unknown angle signal of a case and the hint of `joint_load_of`. No baseline
  value holds one of these texts.

### Notes of the final review

- Open for the owner (M6): `GLOSSARY.md` says "avoid: flap" for a moving panel, but five public
  names call a panel a flap: `flap_load_of(panel)` (T3-a), the studio key `flaps.<name>` and the
  kind `flap` (T5-a), the pose key `<part>.flaps[k]` and the `hs pose` line (T5-b), and the layout
  arrays `flap_*`. Keep the names, or rename them later.
- The order "the flaps, then the panels of each part, in part order" is written in 8 places
  (`definition/craft.py:895`, `mesh/lattice.py:286`, `solver/layout.py:416-446`,
  `solver/drag_tables.py:408-412`, `export/scene.py:826` `_pieces`, `export/rhino.py:192`
  `_piece_name`, studio `scene.py:39`, studio `documents.py:239,508`). They cannot disagree today,
  because a foil has flaps or panels, not both (section 15 item 8). If that rule goes, one helper
  must give the order to the 8 places (M7).
- Two engine pairs have no test (triage 9): part A of the lift corrections on a flapped strip
  next to panel strips, and part B on panel strips. Both were checked by a reading of the code
  of the two engines. A test needs a section table with a flap effect.
- The SiFly store with the kept drag tables is in the scratch folder only
  (`~/claude-scratch/2026-12-16/sifly/store`; 624 kB after Task 7). The commands that make it
  again are in `docs/validation/sifly.md` (M10). To keep it elsewhere is the owner's decision.

### Open points O1 to O12

| # | State |
| --- | --- |
| O1 | Open. All rows of R-2 to R-6, B14 and the table of 8.7 are report only. |
| O2 | Closed: the controller plan, task 4, builds `<control>.applied`; the run file has 19 states (PR1). |
| O3 | Open; 30 kg assumed, inertia with no origin. |
| O4 | Open; the craft uses `shaft_cmd`. |
| O5 | Open; `start_m` 0.10 m (PR4). In the 100 steps after the trim (R-1) each radar reports `radar_acquiring` in 21 steps. |
| O6 | Open; measured: T2 20 steps take 1.17 to 1.20 of the 50 ms period (R-4). |
| O7 | Open; no board STL (PR5). |
| O8 | Open; R-6 gives the mast side force. |
| O9 | Open. |
| O10 | Open. |
| O11 | Built as proposed (drawn places 0.1425 and 0.1444 m, a sliver strip on each side). B14 measured; the error of the sliver has no source. |
| O12 | Built: the differential row (P +10, S -10 deg) is in R-3 with the roll, pitch and yaw moments. |
