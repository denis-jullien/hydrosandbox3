# The POC hydraulics in the plant

Date: 2026-12-22. State: approved by Denis on 2026-12-22, with the four
recommended answers of section 8. Plan: `docs/superpowers/plans/2026-12-22-poc-hydraulics.md`.

Names: HS is this repository. FS2 is fcs-sandbox2, branch `hs3-contract`. The FMU is the Hopsan
model of the POC flight-control hydraulics, exported as an FMI 2.0 co-simulation unit. "The
sheets" are the Hopsan model files (`.hmf`) that the FMU is made from. "The spike" is the
throwaway measurement of 2026-12-22 (section 4).

## 1. Intent

The POC plant can move its two flaps, two rakes and two yaw joints with the Hopsan model of the
real hydraulics, in place of six first-order lags. Then the rate of each actuator comes from the
supply pressure, the valve, the oil flow and the water load, and the six actuators share one pump
and one accumulator.

Why: the lags have no rate limit. The Gomboc project has a fixed limit of 10 deg/s. The Hopsan
margin study (`poc_hydraulics/runs/margins/margins.md`, 2026-12-15) gives 21 to 39 deg/s for a
flap at 7 to 9 kN m, and 3.4 to 6.8 deg/s for a rake at 25 kN m with the 10 l/min valve. One fixed
number is wrong for both.

Goals:

1. The POC flies at 25 kt and 1.0 m with the FS2 strategy `lqi` and the hydraulics, in lockstep
   and in real time.
2. The records of the lag runs do not move.
3. The flight gives the numbers that a rate limit of the controller needs: the rate that each
   actuator reaches at the loads of the flight.

Not in this project: the rate limit in the controller (FS2, the next step after goal 3), a new fit
of the FS2 model, a sea, the propeller shafts (they stay lags), faults of the hydraulics (loss of
pump, stuck valve), hydraulics for the MiniPOC or the SiFly, and new values for the placeholders
of the sheets.

A failure, even if the flights pass: a placeholder of the sheets reported as a property of the
boat; a lag run that moved; a tolerance made wider to pass.

## 2. Approaches

| | What | For | Against |
|---|---|---|---|
| A (chosen) | The FMU runs in the plant, beside the HS core | The model exists, is checked against the sheets and flies in the spike; Denis edits it in HopsanGUI | Linux only; no copy of its state |
| B | Own Python elements ported from Hopsan (the idea of 2026-12-06) | State can be copied; no binary | A second model to keep equal to the sheets; slower in Python |
| C | A rate limit on the lags | Small | Gives a wrong rate for the flap and for the rake (section 1) |

Denis asked for the FMU and approved this direction on 2026-12-22. It replaces the idea of
2026-12-06.

## 3. Facts

- The FMU (`~/claude-scratch/2026-12-15/poc_hydraulics/build/poc_fmu.fmu`, Hopsan 2.24.4) has six
  actuators: `flap_P`, `flap_S`, `rake_P`, `rake_S`, `yaw_P`, `yaw_S`. The inputs of each: the
  rod reference (m) and the rod force (N, positive retracts). The outputs of each: the rod
  position, two chamber pressures, the inlet pressure and the flow. The supply gives pressures,
  flows, the shaft power and torque. The position loop (1 kHz) is in the FMU.
- The FMU cannot save, restore or copy its state (`modelDescription.xml` has no
  `canGetAndSetFMUstate`). `State.copy` of HS can. So the FMU cannot be a law of `advance`.
- A joint or a flap with no actuator takes its command at once in `advance`, with the rate
  `(command - value) / dt` (`sim/actuators.py`, `at_once`). So the angle of the FMU can enter HS
  as the command of such a thing, and `advance` does not change.
- The list of the actuators and of what they drive is a part of the mechanism id of a craft
  (`CraftIds`), and a trim holds that id. So a trim of the craft with lags is not valid for the
  craft with no lags: the run with the drive makes its own trim, from the same pins and ties.
- HS gives the loads: `Outputs.flap_load_of(flap).section_nm` and
  `Outputs.joint_load_of(joint).total_nm`, both positive in the direction of a positive angle.
- On the POC the propellers and the pods are not on the rake or yaw joints. Their thrust is not a
  part of these loads.

## 4. The spike

`~/claude-scratch/2026-12-22/hydraulics-spike/` (`spike.py`, `log_5e-5.txt`, `log_2e-5.txt`). The
real POC craft at the 25 kt trim, the FMU in place of the six lags, one exchange for each HS step
of 10 ms, the loads of the step before. "Held": the body velocities are held.

| Measure | Result |
|---|---|
| FMU time for 10 ms, internal step 50 us | mean 1.0 ms, max 1.1 ms |
| FMU time for 10 ms, internal step 20 us | mean 2.4 to 2.5 ms, max 3.2 ms |
| HS step beside it | mean 6.4 ms, max 6.8 ms |
| Loads at the trim | flap -6239 N m, rake -4310 N m, yaw 90 N m |
| Held, steps of flap 5, rake 3, yaw 5, flap -8 deg | stable; end error at most 0.013 deg |
| Largest rates in that run | flap +34 and -64 deg/s, rake +12 deg/s, yaw +53 deg/s |
| Lowest junction pressure in that run | 145 bar of 250 bar |
| Same run, load constant at its trim value | the angles differ by up to 0.25 deg (flap), 0.23 (yaw), 0.04 (rake) |
| Same run two times | bit equal |
| Free, no controller, 3 s | stable coupling; height 0.9984 to 1.0000 m |

Three findings set parts of this design:

1. **The FMU does not start at its reference.** At the start the flap rods are 3.0 mm and the rake
   rods 7.4 mm from the trim, so all six would jump. After 2 s with the trim reference and load
   the error is at most 0.003 deg. See section 5.4.
2. **The rakes of this model have a limit cycle at 82 Hz**, at both internal steps of the spike. (Corrected
   2026-12-22: the first text said "a slow ripple", which is wrong.) Measured with constant loads
   at an exchange of 1 ms: 0.022 deg peak to peak (rod 0.378 mm), and the force of the oil goes
   from -1020 to 9835 N around the load of 4398 N. The exchange of 10 ms samples it at 100 Hz, so
   in the spike it looked slow. The pressures of the rakes in the records (`StepRecord.drive`,
   `/fcs/plant/drive`) are aliased for the same reason. The loads are constant, so the coupling
   does not cause it. The valve gains of the sheets are provisional. It is reported, and the model
   is not tuned.
3. **50 us is enough** at this exchange. Against 20 us the largest angle difference during the
   moves is 0.06 deg (flap), 0.05 (yaw) and 0.011 (rake); at the trim it is 0.002 deg or less.

FMPy 0.3.32 drives the same FMU with 0.011 ms for all inputs and outputs of a step.

## 5. Design

### 5.1 The model in this repository

`vessels/poc/hydraulics/` holds the sheets with their icons, the tools that export and check them,
the replay inputs, the README and the FMU, copied from the folder of section 3. Today they are in
a scratch folder with no version control. The backup, the previews, the run logs and the supplier
data sheets are not copied. The size is about 2.5 MB. The paths of the tools become relative to
the folder.

The FMU is committed (1.4 MB, linux64): its export needs the Hopsan flatpak and the KDE SDK, which
another machine does not have. `SOURCES.md` gives the Hopsan version, the SHA-256 of the FMU and
the SHA-256 of each sheet. A test compares these with the files, so an edited sheet with an old
FMU fails.

### 5.2 `hydrosandbox.plant.drive`

A drive moves things of a craft from outside `advance`. The interface:

- `Drive` (a protocol): `things` (the names of the things that it moves), `start(angles, loads)`,
  `step(references, loads, dt_s) -> DriveStep`, `close()`.
- `DriveStep`: `angles` (rad, by thing name), `signals` (a read-only mapping of names to numbers),
  `health_lines`.

`Run` gets the field `drive: Callable[[], Drive] | None = None`. It is a function because each
`Plant` and each reset makes a new drive. `Run` refuses a drive that moves a thing with an
actuator of the craft, a thing that is not in the craft, or a propeller.

`Craft.without_actuators(things)` gives the craft with those things free of actuators. The run
file uses it; `poc.py` does not change.

### 5.3 The FMU drive

`hydrosandbox.plant.fmu_drive.FmuDrive` holds one FMU instance through FMPy. FMPy is a dependency
of the default and the `ros` environments. It is imported only when a drive is made.

The map from a thing to the FMU is data in the run file: for each thing the prefix of its FMU
variables, the lever `L`, the end angle `e` and the sense. With `a` the angle and `M` the load:

| Sense | Things | Rod | Rod force |
|---|---|---|---|
| retract is + angle | flaps | `x = L (sin e - sin a)` | `F = M / (L cos a)` |
| extend is + angle | rakes, yaws | `x = L (sin e + sin a)` | `F = -M / (L cos a)` |

Levers and end angles, from the README of the sheets (design review 2026-12-15): flap 0.14 m and
15 deg, rake 0.98 m and 4 deg, yaw 0.25 m and 35 deg. The force is that of virtual work:
`F dx = -M da`, with `F` positive in the retract direction. Which way a yaw rod moves for a
positive yaw, on each side of the boat, is **not known**: the README takes extend for both.

The internal step is 50 us.

### 5.4 The order in the plant

At the start and at each reset:

1. One throwaway step of a copy of the state with the trim command gives the loads at the trim.
2. A new FMU instance gets the trim reference and these loads, then runs 2 s of its own time with
   both constant. This takes about 0.2 s. The inputs are set before the initialisation (the README
   of the sheets says why).
3. The plant is at step 0 and waits, as now. The FMU does not run while the plant waits.

In each step:

1. The reference of each driven thing is its command, limited to its travel. A limited command
   gives the health line `command_limited`, as with a lag.
2. The drive runs 10 ms with the references and the loads of the HS step before.
3. HS `advance` gets the drive angles as the commands of the driven things and the plain commands
   of the others.
4. The loads of this step are kept for the next one.

`warm` does not touch the drive. An FMU status of error, or an angle that is not finite, stops
the plant as a fault with a health line that names the drive.

### 5.5 What the plant shows

- `StepRecord.command` stays the command of the controller. `StepRecord.actuators` has the real
  angles. So `/fcs/plant/truth` and `/fcs/actuators/state` do not change and FS2 does not change.
- `StepRecord.drive`: the signals of the drive (empty with no drive).
- A new message `DriveState` (stamp, epoch, names, values) on `/fcs/plant/drive`, each step, only
  with a drive. It has the pressures, the flows, the shaft power and torque, and the load of each
  driven thing in N m. FS2 builds it with the package and does not read it.

### 5.6 The run file

`vessels/poc/plant_hydraulic.py` is the POC run with the drive. The part that it shares with
`plant.py` (the solve, the trim, the periods, the controller point) moves to one function in
`vessels/poc/trimmed.py` that both call. The loop gate gets the vessel name `poc_hydraulic`.

The lags stay in `poc.py` for the trim, the linearization, the identification record and
`plant.py`.

## 6. Checks

| Check | Pass |
|---|---|
| Sign and kinematics, by unit test | rod and angle are inverse over the travel; a load in the direction of + angle pushes the rod that way, for each sense |
| FMU against the sheets (`validate_fmu.py`) | its present limits, with the committed FMU |
| Held steps of section 4 through `Plant` | the angles of the spike, bit equal between two runs |
| Start | the first step moves no driven thing by more than 0.02 deg |
| Reset during a flight | the flight after it is bit equal to the first |
| Load delay | the flight loads replayed in the FMU at 1 ms, linear between steps, against the 10 ms hold: the angle difference is reported |
| `lqi`, 25 kt, 1.0 m, 60 s, lockstep | height band 0.05 m, pitch band 1 deg (the bands of `poc_loop.md`, no source); two runs bit equal |
| The same in real time, no other GPU program | no late step |
| Height step +0.2 m and speed step +2 kt | reported beside the lag flights |
| POC with lags, MiniPOC, SiFly | bit equal before and after |

If `lqi` does not hold the boat with the hydraulics, that is a result. The project then reports it
and stops for a decision; it does not tune the FS2 controller or the valve gains.

The record is `docs/validation/poc_hydraulics.md`. It gives, for each actuator: the rate reached,
the load, the lowest supply pressure and the largest difference from the lag. That table is the
input of the controller limit.

## 7. Limits

- Placeholders in the sheets: line lengths, accumulator size and pre-charge, pump regulator, the
  moving masses (`m_eq` 50 kg and 100 kg at the rod), the tank. The loop gains are provisional.
  So the results show how the boat reacts to hydraulics of this kind, not its proven performance.
- The flap load is quasi-steady: it has no added mass and no damping from the flap rate
  (`FlapLoad`). At 30 to 60 deg/s this is the weakest part of the flap load. No source for its
  size is given here.
- The rake and yaw loads have no weight and no inertia of the units: the POC craft has no point
  masses there. The FMU has the inertia as `m_eq`.
- The load is one step (10 ms) late.
- The FMU is for Linux x86-64 only.

## 8. Decisions for Denis

Each has the recommended answer.

1. **The place of the model.** The sheets, the tools and the FMU move into HS, in
   `vessels/poc/hydraulics/`, and that copy becomes the reference. The scratch folder stays as it
   is.
2. **The supply pressure** is 250 bar, the value of the sheets. The review deck has 280 bar as an
   open point.
3. **FMPy** as a dependency, in place of the 60 lines of `ctypes` of the spike. It is the usual
   Python library for FMUs and its cost here is 0.011 ms for each step.
4. **The controller does not change** in this project. The rate limit follows, from the measured
   table.
