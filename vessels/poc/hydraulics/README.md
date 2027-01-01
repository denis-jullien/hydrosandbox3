# POC flight-control hydraulics: Hopsan reference model

This folder is the reference copy of the model. It is in `vessels/poc/hydraulics/` of the repository.
`SOURCES.md` has the SHA-256 of `poc_fmu.fmu` and of each sheet. The test `tests/vessels/test_poc_hydraulics_files.py` checks them.
The first copy was made on 2026-12-15 in a scratch folder; it is not kept.

The `.hmf` files in `models/` are the reference. Edit them in HopsanGUI. Python in `tools/` runs, checks and
exports them. It does not own the model.

## Sheets (`models/`)
| file | content |
|---|---|
| `poc_replay.hmf` | top sheet: Supply + flap_P/S, rake_P/S, yaw_P/S (port column, starboard column) + P/T junctions. Inputs from `inputs/replay/<actuator>.csv` |
| `poc_fmu.hmf` | same top sheet (with the inputs of the failures), with FMU interface blocks for the inputs and outputs |
| `supply.hmf` | motor + AP1V pump (pressure compensated), relief, HP filter, accumulator, trunk, piston tank, return filter, cooler; shaft power and torque outputs |
| `flap_actuator.hmf` | one flap: check valve, branch P line, valve + M7 loop, 1/4in hose + strut tube, cylinder, load |
| `rake_actuator.hmf` | one rake: valve on the cylinder, short tube |
| `yaw_actuator.hmf` | one yaw actuator: same circuit as the rake (location not known yet); held at 0 deg in the replay |
| `icons/` | sheet icons (the connector routing assumes these sizes) |

- Each actuator sheet is an **external subsystem**: both flaps use `flap_actuator.hmf`, both rakes use `rake_actuator.hmf`. Change the sheet once and both sides change.
- To make one side different, set a sheet parameter on that instance in the top sheet (instance parameters). For example: `l_tube` on `flap_S` only.
- **Parameters.** Design values are named sheet parameters, with units and a description: bore, rod, kv, q_nom, l_tube, acc_v0…
  - Derived values are expressions on those parameters. Examples: `A_1 = pi/4*bore^2`, and the full speed of the rod in each direction from the areas and `q_nom`.
  - The top sheet holds `p_set`. The instances pass it down (`p_set` to the supply, `ps_design` to the actuators).
- **Safe state** (design `docs/superpowers/specs/2027-01-01-hydraulic-safe-state-design.md`, 2027-01-01). One
  safety valve (`safety_valve` in the top sheets, 3/2 with a spring) is between the supply and the gallery
  (`P_junction`). With power it connects them. With no power it connects the gallery to the tank and closes the
  supply. On each flap and rake a check valve (`dump_check`) and a restrictor (`dump_orifice`, `d_dump`) go from
  the chamber that the water loads to the gallery (port `D`): the rod side of a flap (port B), the full bore of a
  rake (port A). They are closed while the gallery has more pressure than the chamber. With the gallery at the tank
  the water moves the flaps to -9 deg and the rakes to -4 deg, for each position of the servo valves.
  - **The yaws lock.** A lock valve (`lock_A`, `lock_B`: pilot-operated check valve) is at each port of the yaw
    cylinder. The gallery pressure (port `D`) keeps it open. With the gallery at the tank the yaw stays where it is.
    The lock is not vented: the pressure on the side of the servo valve pushes the pilot piston back. This is
    necessary. The pilot-operated check valve of the Hopsan library does not have this term; with it, a yaw whose
    servo valve is stuck open went to its end stop, because the oil that flows out keeps about 100 bar behind the lock.
    So the sheet makes the lock from a 2/2 valve, a check valve and the force balance.
  - **Place of the lock.** With the lock at the servo valve, the tube to the cylinder rang and the lock of the Hopsan
    library opened again and again (the yaw crept by 1.7 deg in 2.7 s).
  - A restrictor in the return line of each yaw (`d_return`, 1.1 mm) limits how far a stuck yaw goes before the lock
    closes. The return port of the servo valve then sees up to 233 bar (bench). The D636 catalog permits 350 bar there
    with the leakage port Y to the tank, and 50 bar without it.
  - `phi_lock` 3.5, `pf_lock` 1 bar (values of the Hopsan library), `w_lock` and `d_return` are choices.
  - Not in the model: the hand pump and its lever valve, between the lock valves and the yaw cylinder (Denis,
    2027-01-01: to steer by hand when the boat is slow on its hulls). The lever valve is closed in all the cases here.
  - `d_dump` 1.5 mm (flap) and 1.8 mm (rake), and the size and the speed of the safety valve, are choices.
  - A load on the rod side of a flap above the supply pressure opens the check valve in normal flight, for example
    16 kN m (about 300 bar). The inlet check valve does not see it.
- **Inputs of the failures** (`poc_fmu.hmf` only; 0 is normal flight):
  - `safety_open_in` 1: the safety valve has no power.
  - `pump_off_in` 1: the pump stops at once. The accumulator stays. The shaft power and torque follow the flow.
  - `<flap_P, flap_S, rake_P, rake_S, yaw_P, yaw_S>_stuck_in`: the servo valve is stuck open, +1 from P to A (the rod
    extends: - flap, + rake, + yaw), -1 from P to B (the rod retracts).
- **M7 loop** (in each actuator sheet). It uses the reference, the rod position and the pressures pA and pB only.
  - `ref_travel` is `ref` clipped to the travel of the rod, 0 to `stroke`. Without the clip, `ref_shaped` goes on past an end stop, and the rod waits before it comes back (bench record, section 6).
  - `ref_shaped` follows `ref_travel` as a first-order lag with the time `t_ref` and the speed limit `v_max`. It starts at `e0`.
  - `speed_cmd = kff ref_speed + kv (ref_shaped - x)`: the speed of the shaped reference, plus the position error.
  - The valve opening is `speed_cmd` over the full speed of its direction (`v_ext_full` or `v_ret_full`). That speed comes from the areas, `ps_design`, `pt_design` and `load_est`, the low-pass (`w_load`) of the load `pA A1 - pB A2`. The net force in it is not below `n_min ps_design A2`.
  - The pressure damping (`kpf`, `w_dpf`) is subtracted. Then come the 1 kHz sample and hold and the latency.
  - The shaping runs at the internal step and not at 1 kHz. With `t_ref` = 0.1 s the difference is about 0.5 %.
  - In equations, with `A1`, `A2` the areas (full bore, rod side) and `load_est = LP(pA A1 - pB A2)`:

    ```
    ref_speed  = clip((clip(ref, 0, stroke) - ref_shaped) / t_ref, -v_max, v_max)     ref_shaped = integral of ref_speed
    v_ext_full = q_nom sqrt(max(ps_design A1 - pt_design A2 - load_est, n_min ps_design A2) / (dp_land (A1^3 + A2^3)))
    v_ret_full = q_nom sqrt(max(ps_design A2 - pt_design A1 + load_est, n_min ps_design A2) / (dp_land (A1^3 + A2^3)))
    xv         = xv_max speed_cmd / v_full - kpf HP(pA - pB)
    ```

    Source of the full speeds: Watton 2009, eq. 4.61 and 4.66, with the return pressure added.
  - The values. None has a source outside this model. "Bench" is `docs/validation/poc_actuator_loop.md`, and for `kv` and `kpf` of the rake `docs/validation/poc_mpc.md` (2026-12-24): the value fits this model, with its placeholders, and not the boat.

    | Parameter | Flap | Rake | Yaw | Reason |
    |---|---|---|---|---|
    | `t_ref`, s | 0.1 | 0.1 | 0.1 | choice: the lag that `lqi` assumes |
    | `kff` | 1 | 1 | 1 | choice: the full speed of the shaped reference |
    | `kv`, 1/s | 27 | 4 | 11 | bench: half of the value where a cycle starts (flap 55, hold of 10 s; rake 8, hold of 80 s); 1.5 times below it for the yaw (17, hold of 80 s). The factors 2 and 1.5 are choices. The last tested values with no cycle: 52, 7.5 and 16 |
    | `kpf`, m/Pa | 1e-12 | 1e-12 | 3e-12 | bench: a cycle starts at 2.75e-12 (flap, hold of 10 s, empty chamber), at 3e-12 (rake from -3.6 deg up, hold of 80 s, at -3.6 and 10 deg; none there at 2.5e-12), at 1.5e-12 (rake at -4.0 deg, the end of the travel; none at 1e-12) and at 4e-12 (yaw, hold of 80 s, empty chamber) |
    | `v_max`, m/s | 0.0436 | 0.0983 | 0.0966 | bench: a speed that the six hold together; 17.8, 5.7 and 22.1 deg/s |
    | `w_load`, Hz | 20 | 20 | 20 | bench: the smallest error at a load step in the first tuning; now 2 to 20 Hz give the same |
    | `n_min` | 0.1 | 0.1 | 0.1 | choice: 0.05 to 0.2 give no cycle |
    | `w_dpf`, Hz | 2 | 2 | 2 | choice, not changed |
- **For the M7.** What a firmware engineer needs with the equations and the table above. The numbers are those of this model.
  - **Order in one step:** 1. `ref_travel`, `ref_speed` (with `ref_shaped` of the step before), `ref_shaped`. 2. `speed_cmd`, with the rod position `x`. 3. `load_est`, `v_ext_full` and `v_ret_full`, from pA and pB. 4. `v_full`: extend if `speed_cmd` >= 0, else retract. 5. `xv`, with the pressure damping. 6. Hold and latency.
  - **Sample times.** Steps 1 to 5 run at the internal step: 50 us in the FMU of the plant and on the bench, 20 us in the sheets. Only `xv` is held at 1 kHz (`M7_hold`, `f_s`); then comes the latency `t_delay` of 0.2 ms. The inputs `ref` and `force` change at the exchange step of the master (12.5 ms in the plant, 1 ms on the bench).
  - **Units:** SI. `ref`, `x`, `ref_shaped`, `e0`, `stroke`, `xv` in m at the rod or the spool, speeds in m/s, pressures in Pa, `load_est` in N, `w_load` and `w_dpf` in rad/s in the sheets (the table gives Hz).
  - **`xv_max`** is 0.5 mm, a value of the valve model and not of the catalog. The valve opening is `xv / xv_max`, from -1 to 1. So `kpf` in m/Pa has a meaning only with this `xv_max`: the gain on the opening is `kpf / xv_max`, 2e-9 1/Pa (flap), 2e-9 1/Pa (rake) and 6e-9 1/Pa (yaw).
  - **Signs.** `xv` > 0 connects P to the port A (full bore) and extends the rod; `x` becomes larger. `load_est` > 0 is a load that retracts the rod. Extend is - flap, + rake and + yaw. For the yaw this sense is an assumption.
  - **Start states in the sheets.** `ref_shaped` = `e0`, the position where the rod starts. `load_est` = 0 N, not the load at the start. The output of the high-pass = 0, with pA - pB of the start as its last input. The hold, the latency and the slew limit start at the first value of `xv`. There is no other integral. The plant then lets the drive settle for 2 s before the flight, so these start states were not tested as a start on a boat.
  - **Gap: no clip of the command.** Between `cmd` and `valve_slew` the sheets have no clip of `xv` to -`xv_max` .. `xv_max`. Only the valve block limits its input. So the slew limit in the model can go past the full opening and needs time to come back. The M7 has to keep its command in the range of the valve; how it does this is not specified.
  - **Open: a bad pressure sensor.** Nothing is specified and nothing was tested. Calculated from the equations, not measured: the opening stays finite, because `n_min` is a floor in the root. But if pB of a flap reads 292 bar or more at the trim load, `v_ret_full` is at its floor and the valve gain in retract is 2.3 times too high. In the same way pA at 392 bar or more gives 4.0 times in extend. The `kv` margins on the bench are between 1.9 and 2.0 (flap), 1.88 and 2.0 (rake) and 1.45 and 1.55 (yaw): from the last tested value with no cycle to the first one with a cycle. The rake margin of `kv` holds on the full travel. For `kpf` of the rake: 2.5 to 3.0 from -3.6 deg up, but only 1.0 to 1.5 with the end at -4.0 deg. Denis chose this rake pair on 2026-12-24, in place of `kv` 5 with `kpf` 1.5e-12 (`docs/validation/poc_mpc.md`, section 4.1). The range of the sensors is not in the sheets.
  - **Open: the loop at 1 kHz.** No test ran the filters, the integral and the valve gain at 1 kHz. The gains and the margins come from the loop at 50 us with the output held.
  - **Not in the model:** noise and resolution of the sensors.
- **Cycles near the ends.** The conditions of the table are angles at least 2 deg (flap) and 5 deg (yaw) inside the travel, and -4.0 to 10 deg for the rake. The rake has no cycle at rest at any of the 18 angles tested, the ends of -4.0 and 10 deg included. The yaw has one near its ends, also with no load: from -33.5 deg on (up to 36 kN, 158 to 183 Hz) and at 34.9 deg (11.2 kN at 158 Hz; none in 10 s at 34.5 deg). The boat should not hold these yaw angles in this model. For the rake the cycle near the retracted end came from `kpf`: with 3e-12 it started at -3.6 deg, and with 1.5e-12 it was at -4.0 deg only (20.5 kN at 187 Hz). So near this end the margin of `kpf` is small, 1.0 to 1.5: at `kv` 4 there is a cycle at -4.0 deg with 1.5e-12 (21.6 kN), from -4.0 to -3.8 deg with 2e-12 (up to 30.7 kN) and from -4.0 to -3.7 deg with 2.5e-12 (up to 36.4 kN). From -3.6 deg up it is 2.5 to 3.0.
- **An empty chamber.** A large load that is there at the time 0 moves the rod so fast that one chamber of the cylinder becomes empty. The cavitation check of the Hopsan blocks then keeps it at 0 bar with no flow for tens of seconds, while the line beside it is at 50 to 100 bar. `pA A1 - pB A2` is then not equal to the load at rest. On the bench this happens at some angles for the flap at 9 kN m, the rake at +25 kN m and the yaw at 6 kN m, and not at the trim loads. To prevent it, put the load on after the start (bench record, section 3).
- **Values.** Placeholders unless the parameter description gives a source.
- **Interface sign conventions:**
  - `ref`: rod position reference, in m.
  - `force`: rod force, in N; positive retracts.
  - Kinematics of the design review 2026-12-15 (its strokes follow lever × sin):
    - Flap: rod = 0.14 (sin 15° − sin flap), force = −hinge moment / (0.14 cos flap). Retract = + flap. In this formula the hinge moment is positive toward − flap, so a moment toward + flap gives a positive force. The sheets agree (`tools/gen_flap.py`: "+ = retract = + flap angle").
    - Rake: rod = 0.98 (sin 4° + sin rake), force = 0 (rake loads not known yet). Extend = + rake.
    - Yaw: rod = 0.25 (sin 35° + sin yaw), held at 0°, force 0.
  - A one-off tool converted the rev-1 replay inputs (linear kinematics, P1 rake lever) to these. The tool is not kept.

## Tools (`tools/`)
- `hscratch.py`: the temporary folders and the hopsancli call of the other tools. The flatpak of Hopsan sees the home folder only; it does not see the `/tmp` of the host, and hopsancli then writes no file. So the tools make their temporary folders in `~/.cache/poc_hydraulics/` and delete them at the end. hopsancli writes `hopsan_logfile.txt` into its current folder; the tools run it in the temporary folder, so no log stays in the repository. A tool that is killed does not delete its folder: remove the old folders in `~/.cache/poc_hydraulics/` by hand.
- `hcli`: hopsancli in the flatpak. Give it **absolute** model paths, otherwise the external sheets are not found.
- `check.py`: regression check.
  - It runs `poc_replay.hmf` (short sea, Hs 0.5, 25 kt, 10.5 s) and compares 13 signals with `reference_short_sea.json`.
  - Run it after every edit. If the change is intended, run `--update`.
- `check_loop.py`: runs the first 5 s of `poc_replay.hmf` in a scratch copy with a log each 0.1 ms, and calculates `load_est`, `v_ext_full` and `v_ret_full` a second time from the logged pressures. Exit code 1 if they differ, or if a flap or a rake does not move in the two directions. Run it after a change of the loop.
  - The replay holds the yaws at 0 deg, so their `v_full` is checked in one direction only.
- `export_fmu.py`: exports `poc_fmu.hmf` to `poc_fmu.fmu` in this folder (FMI 2.0 co-simulation, linux64) in about 35 s, and writes `SOURCES.md`. The build files go to a temporary folder made by `hscratch.py`. A second argument gives another output file; then `SOURCES.md` stays as it is. Another sheet needs another output file. It needs `org.kde.Sdk//5.15-25.08`. It works around four Hopsan 2.24.4 generator problems:
  1. **Subsystems break the FMU** (wrong variable names, crash in fmi2Instantiate). The tool flattens the model first: it inlines the sheets, renames components `<instance>_<name>` and substitutes the sheet parameters into the expressions.
  2. **The generator drops the last character of the model file.** The flattened file ends with a newline.
  3. **The FMU is compiled without optimisation.** `fmu/cc/g++` adds `-O2` (2–3× faster).
  4. **The FMU does not free its model** (2.7 MB for each start and close). `fmu/cc/g++` patches `fmi2FreeInstance` in the generated wrapper: it ends the model (`finalize`) and deletes it with `HopsanEssentials::removeComponent`. `export_fmu.py` fails if the patch was not applied.
     - Measured on 2026-12-24 with 200 starts and closes: 2.71 MB for each start without the patch, 0.001 MB with it. The outputs are bit equal (1601 steps of 12.5 ms, 41 values). One run of 1200 s with no restart does not grow, with or without the patch.
     - An instance can be freed with and without `fmi2Terminate`, and beside another instance (checked with AddressSanitizer). What stays is two small buffers of the equation solvers of the accumulators, about 0.2 kB for each start.
     - Not changed: if Hopsan cannot load or check the model in `fmi2Instantiate`, there is no instance to free. A model that cannot be checked stays in the memory, and one that cannot be loaded stops the process. The model text is in the library, so neither is expected.
  - The library in the committed `poc_fmu.fmu` needs glibc 2.38 or later (`objdump -T`: `fmod` and `__isoc23_strtol` of `GLIBC_2.38`). With an older glibc the FMU does not load.
- `fmu/drive_fmu.py`: ctypes FMI 2 driver. It replays `inputs/replay` at a 1 ms exchange and times each step.
- `fmu/validate_fmu.py`: compares the exported FMU with the sheets, pointwise from t = 0. Exit code 1 if a limit is exceeded. Run it after each export.
- `render_preview.py`: SVG/PNG preview of a sheet, with icons embedded.
- `scaffold.py`: generator of the sheets.
  - Rev 1 wrote the first version.
  - Rev 2 (2026-12-15) regenerated all sheets, with Denis's agreement, for the layout cleanup and the review-deck sizing. Before that, a semantic diff showed that the GUI had only moved three objects. It had also turned `rake_S` in `poc_fmu.hmf` into an embedded copy, unlinked from `rake_actuator.hmf`; rev 2 restores the link.
  - `--check` lists layout problems without writing: icons or labels on top of each other, connectors through icons or labels, and connectors on top of each other. Rev 2 has 0.
  - `--force` overwrites the sheets and any GUI edits. If you edit in the GUI, port the edit into `scaffold.py` or stop regenerating.
  - Rev 1 is not in this folder.
- `layout.py`: the orthogonal connector router and the overlap check that `scaffold.py` uses.
- `semdiff.py`: semantic diff of two `.hmf` files (components, parameters, connections). It ignores positions.
- `variant.py`: runs `poc_replay` with sheet-parameter overrides, in a scratch copy (the folder is an argument).
- `margins.py`: margin cases. `python3 margins.py <file>` writes `margins.md` to that file; with no argument it writes it to a temporary folder that is deleted at the end. The results of 2026-12-24 are in the section "Margin cases" below.
  - Rate under load in both directions, with the load on the rod side or on the full bore.
  - All six actuators stepping at once.
- `fit_valve.py`: fit of the D636 spool model to the catalog plots.

## Rev 2 changes (2026-12-15 evening)
- **Sizing** (design review 2026-12-15):
  - flap 74/25.4/58.2, line 0.5 m hose + 1.6 m tube;
  - rake 44/19/240, lever 0.98, 10 l/min valve;
  - 2 yaw actuators 44/19/287, lever 0.25, 10 l/min valve.
- **Valve (D636)**: dead time 0.3 ms → slew limit (full stroke 6.7 ms) → 2nd order 300 Hz, ζ 0.9.
  - This gives 8.2 ms for a 0–100 % step and the catalog roll-off at ±5 % and ±90 % (±25 % is a little fast).
  - Null leakage is modelled as a small underlap: 0.6 l/min (20 l/min size) or 0.3 l/min (10 l/min) at 140 bar.
  - Check: with every actuator at rest, the pump delivers 3.4 l/min, against 3.2 l/min predicted.
- **Pressure feedback (DPF)**: `kpf` 3e-12 on rake and flap, 1e-11 on yaw. Provisional, set on the short-sea replay. These are the values of 2026-12-15; the values of today are in the table of the M7 loop above.
  - Without it the yaw, held at mid-stroke, has a 69 Hz limit cycle (its hydraulic resonance with almost no damping).
- **Relief** = `p_set` + 30 bar. **Supply** outputs `shaft_power` and `shaft_torque` (η 0.9 assumed). The motor stays at constant speed: its 50 N·m peak is never reached.
- **Regression reference** updated (`check.py --update`), with yaw and shaft signals added.

## Validation (2026-12-15)
The speed figures of this section are of 2026-12-15, from the first copy of the model.

- **Sheets against the earlier flat model** (`gen_system.py` (not kept)): identical results, short-sea replay, every signal at CSV precision.
- **Flattened model against the sheets:** identical.
- **FMU from the sheets against the earlier flat FMU:** largest difference 0.015 Pa and 1e-12 m.
- **FMU speed** (Hopsan ts 20 µs, 1 ms exchange): 0.19 ms per step (p99 0.22), 5.4× faster than real time, 9 ms to instantiate.
- **Rev 2:**
  - The flattened model gives results identical to the sheets.
  - **FMU against the sheets: validated** with `tools/fmu/validate_fmu.py` (pointwise from t = 0, full 10.5 s replay).
    - At a 0.1 ms exchange step: rod positions within 0.02 mm, pressures within 1.5 bar, pump flow within 0.02 l/min.
    - At the 1 ms exchange step: rake position within 0.2 mm and pressures within 15 bar (RMS 2 bar). This difference is the 1 ms input hold, not the model: it is ten times smaller at 0.1 ms.
  - **Defect found and fixed: the FMU started with every input at 0.**
    - Hopsan 2.24.4 reloads the start values in `fmi2EnterInitializationMode`, over the inputs written before it.
    - Each block with memory then started from the controller output for a zero reference. The valve slew limiter started at 38 times full stroke and took 0.25 s to come back, so every actuator ran away at start-up and the pump saturated.
    - Rev 1 probably had the same defect (not re-tested). It had no slew limiter, so only the delay blocks (about 0.5 ms) would have carried it.
    - Fix: `fmu/cc/g++` patches the generated wrapper. It copies each input value set before initialisation into the start node of its interface component. `export_fmu.py` fails if the patch was not applied.
    - **Any FMI master must set the inputs before `fmi2EnterInitializationMode`**, as `drive_fmu.py` does.
  - Speed with six actuators: 0.25 ms per step (p99 0.30), 4.0× faster than real time.

## Open items (model)
- What loads the piston tank: spring, gas, or bootstrap from system pressure.
- Accumulator type and data: gas or piston, size, pre-charge.
- Pump regulator dynamics and relief setting.
- All line lengths.
- Rake loads.
- `kpf` and `kv` values: re-tune with a step test on the new cylinders before quoting tracking figures.
- Flap load side (rod side or full bore) and the source of the 16 kN·m.

## Margin cases

Date: 2026-12-24, with the loop and the values of the section "Sheets". The results of 2026-12-15, with the loop before it, are in the git history of this file. The tables are those of `margins.py` (copied from its output `margins.md`); "n/a" is written by hand where a stalled surface has no return step.

### Findings

These are results of this model, not properties of the boat.

1. **`v_max` now sets most of the rates.** Flap 17.8, rake 5.7 and yaw 22.1 deg/s. Before, the valve set them (flap 25 to 70 deg/s).
2. **Flap at 16 kN.m.** The flap stalls in every case except one: load on the full bore at p_set 280 bar. In that case it moves at 7.7 deg/s, which is below the 10 deg/s target. The change of the loop does not change this.
   - Where it stalls, it also cannot hold the surface against the load. The load moves it back by about 2.5 deg with the load on the rod side, and by about 0.5 deg on the full bore at 250 bar.
   - This agrees with the static force at 2 deg: the load needs 114 kN.
   - The 74/25.4 cylinder gives, with no losses: full bore 108 kN at 250 bar and 120 kN at 280 bar; annulus 95 kN and 106 kN.
   - Valve and line drops and the return pressure take more off.
   - At 9 kN.m and at 7.3 kN.m: 17.3 to 17.5 deg/s against the load.
3. **Rake at 25 kN.m with the 10 l/min valve.**
   - Alone: 5.3 deg/s with the load on the rod side and 5.7 deg/s on the full bore. Target 5 deg/s.
   - With all six moving: 3.3 deg/s at 250 bar, 4.0 deg/s at 280 bar. So `v_max` is not held at these loads; it was set at the loads of the flights.
   - The cause is pressure: 25 kN on the 44/19 annulus needs 206 bar, so a small drop in supply pressure slows it a lot.
   - The 20 l/min valve gives 5.7 / 5.7 deg/s alone: `v_max` limits it.
4. **Yaw at 6 kN.m:** 19 / 22 deg/s alone, 14 deg/s with all six at 250 bar. Target 10 deg/s.
5. **All six step against their loads:**
   - The pump reaches its maximum (26.7 l/min), and the accumulator falls to 227 bar.
   - The lowest junction pressure is 191 bar at 250 bar and 213 bar at 280 bar. It was 92 and 109 bar before the speed limit.
   - The lowest rake inlet pressure is 175 bar (before: 108 bar).
   - This is an upper bound: all six references step in 0.1 ms at the same moment.
6. **Motor:**
   - Peak shaft torque 19.3 N.m at 250 bar (pump at maximum flow), 21.5 N.m at 280 bar.
   - This is about the 19 N.m continuous liquid-cooled rating, above the 14 N.m air-cooled rating, and far below the 50 N.m peak.
   - Short-sea replay (`check.py`): mean 5.2 N.m, max 13.1 N.m.
   - Torque is computed at constant speed with an assumed pump efficiency of 0.9.

Caveats:
- The rates are those of this tuning of the loop, on placeholder line lengths and masses.
- The loads are constant moments, not the foil's real load. They are there at the time 0, so a chamber can be empty (section "Sheets").
- The 16 kN.m load side (rod side or full bore) is not known yet.

Constant load; step at t = 0.8 s against the load, back at 2.7 s with it. Rate = mean rate 10-90 %. 'stall' = did not reach 90 % within 1.85 s. Error = angle error 1.85 s after the step against the load.

### Flap (10 deg step), 20 l/min valve

| hinge moment | load side | p_set (bar) | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |
|---|---|---|---|---|---|
| 7.3 kN.m | rod side | 250 | 17.5 / 17.6 | 515 / 510 | -0.01 |
| 7.3 kN.m | rod side | 280 | 17.5 / 17.6 | 515 / 510 | -0.01 |
| 7.3 kN.m | full bore | 250 | 17.4 / 17.5 | 517 / 514 | +0.00 |
| 7.3 kN.m | full bore | 280 | 17.4 / 17.4 | 517 / 514 | +0.00 |
| 9 kN.m | rod side | 250 | 17.5 / 17.6 | 517 / 510 | -0.01 |
| 9 kN.m | rod side | 280 | 17.5 / 17.6 | 515 / 510 | -0.01 |
| 9 kN.m | full bore | 250 | 17.3 / 17.5 | 518 / 513 | +0.01 |
| 9 kN.m | full bore | 280 | 17.4 / 17.5 | 517 / 513 | +0.01 |
| 16 kN.m | rod side | 250 | stall / n/a | - / n/a | -12.55 |
| 16 kN.m | rod side | 280 | stall / n/a | - / n/a | -12.44 |
| 16 kN.m | full bore | 250 | stall / n/a | - / n/a | +10.45 |
| 16 kN.m | full bore | 280 | 7.7 / 18.1 | 1134 / 498 | +0.01 |

Deck target: 10 deg/s at 16 kN.m.

### Rake (5 deg step), 25 kN.m

| valve | load side | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |
|---|---|---|---|---|
| 10 l/min | rod side | 5.3 / 6.7 | 857 / 663 | +0.01 |
| 10 l/min | full bore | 5.7 / 5.8 | 805 / 775 | -0.01 |
| 20 l/min | rod side | 5.7 / 6.8 | 795 / 658 | +0.02 |
| 20 l/min | full bore | 5.7 / 5.8 | 801 / 767 | -0.02 |

Deck target: 5 deg/s at 25 kN.m.

### Yaw (20 deg step), 6 kN.m, 10 l/min valve

| load side | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |
|---|---|---|---|
| rod side | 19.1 / 23.9 | 957 / 751 | +0.01 |
| full bore | 22.5 / 22.6 | 807 / 793 | -0.01 |

Deck target: 10 deg/s at 6 kN.m.

### All six step at once against their loads (flap 9 kN.m, rake 25 kN.m, yaw 6 kN.m; rod side holds)

| p_set (bar) | min junction p (bar) | min accumulator p (bar) | max pump flow (l/min) | max relief flow (l/min) | shaft torque max / rms (N.m) | rate against: flap / rake / yaw (deg/s) | t90: flap / rake / yaw (ms) | min rake valve inlet (bar) |
|---|---|---|---|---|---|---|---|---|
| 250 | 191 | 227 | 26.7 | 0.00 | 19.3 / 12.4 | 17.1 / 3.3 / 13.9 | 535/1359/1319 | 175 |
| 280 | 213 | 241 | 26.6 | 0.00 | 21.5 / 14.0 | 16.9 / 4.0 / 16.9 | 537/1098/1070 | 197 |

Motor GVM142-075 (48 V, winding Z): 19 N.m continuous liquid-cooled (14 air-cooled), 50 N.m peak.


## The safe state in the sheets (2027-01-01)
- `check.py` against the sheets before it: the rods are within 0.003 mm, the peak pressures within 1.5 bar (the safety
  valve is a resistance in the supply). The reference has the new values.
- `tools/fmu/validate_fmu.py` and `tools/check_loop.py`: no limit exceeded.
- The sections "Margin cases" and "Cycles near the ends", and the bench of the loop
  (`docs/validation/poc_actuator_loop.md`), are from the sheets before the safe state.
