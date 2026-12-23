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
| `poc_fmu.hmf` | same top sheet, with FMU interface blocks for the inputs and outputs |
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
- **M7 loop** (in each actuator sheet). It uses the reference, the rod position and the pressures pA and pB only.
  - `ref_shaped` follows `ref` as a first-order lag with the time `t_ref` and the speed limit `v_max`. It starts at `e0`.
  - `speed_cmd = kff ref_speed + kv (ref_shaped - x)`: the speed of the shaped reference, plus the position error.
  - The valve opening is `speed_cmd` over the full speed of its direction (`v_ext_full` or `v_ret_full`). That speed comes from the areas, `ps_design`, `pt_design` and `load_est`, the low-pass (`w_load`) of the load `pA A1 - pB A2`. The net force in it is not below `n_min ps_design A2`.
  - The pressure damping (`kpf`, `w_dpf`) is subtracted. Then come the 1 kHz sample and hold and the latency.
  - The shaping runs at the internal step and not at 1 kHz. With `t_ref` = 0.1 s the difference is about 0.5 %.
  - `t_ref`, `v_max`, `kff`, `w_load` and `n_min` are choices: they have no source.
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
- `check_loop.py`: runs `poc_replay.hmf` and calculates `load_est`, `v_ext_full` and `v_ret_full` a second time from the logged pressures. Exit code 1 if they differ. Run it after a change of the loop.
- `export_fmu.py`: exports `poc_fmu.hmf` to `poc_fmu.fmu` in this folder (FMI 2.0 co-simulation, linux64) in about 35 s, and writes `SOURCES.md`. The build files go to a temporary folder made by `hscratch.py`. A second argument gives another output file; then `SOURCES.md` stays as it is. Another sheet needs another output file. It needs `org.kde.Sdk//5.15-25.08`. It works around three Hopsan 2.24.4 generator problems:
  1. **Subsystems break the FMU** (wrong variable names, crash in fmi2Instantiate). The tool flattens the model first: it inlines the sheets, renames components `<instance>_<name>` and substitutes the sheet parameters into the expressions.
  2. **The generator drops the last character of the model file.** The flattened file ends with a newline.
  3. **The FMU is compiled without optimisation.** `fmu/cc/g++` adds `-O2` (2–3× faster).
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
- `margins.py`: margin cases. `python3 margins.py <file>` writes `margins.md` to that file; with no argument it writes it to a temporary folder that is deleted at the end. The results of 2026-12-15 are in the section "Margin cases" below.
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
- **Pressure feedback (DPF)**: `kpf` 3e-12 on rake and flap, 1e-11 on yaw. Provisional, set on the short-sea replay.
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

Reference sheets 2026-12-15 rev 2. Table of `margins.py` (copied from its output `margins.md`).


### Findings

1. **Flap at 16 kN.m.** The flap stalls in every case except one: load on the full bore at p_set 280 bar. In that case it moves at 7.6 deg/s, which is below the 10 deg/s target.
   - Where it stalls, it also cannot hold the surface against the load. With the load on the rod side it is back-driven from 2 deg to about -0.5 deg. With the load on the full bore at 250 bar it is back-driven about 0.65 deg. The surface never reaches the far position, so the return step ('with' column) does not apply there (n/a).
   - This agrees with the static force at 2 deg: the load needs 114 kN.
   - The 74/25.4 cylinder gives, with no losses: full bore 108 kN at 250 bar and 120 kN at 280 bar; annulus 95 kN and 106 kN.
   - Valve and line drops and the return pressure take more off.
   - At 9 kN.m: 25-35 deg/s against the load. At 7.3 kN.m: 31-39 deg/s.
2. **Rake at 25 kN.m with the 10 l/min valve.**
   - Alone: 5.4 deg/s with the load on the rod side and 6.8 deg/s on the full bore. Target 5 deg/s.
   - With all six moving: 3.4 deg/s at 250 bar, 4.4 deg/s at 280 bar.
   - The cause is pressure: 25 kN on the 44/19 annulus needs 206 bar, so a small drop in supply pressure slows it a lot.
   - The 20 l/min valve gives 8.3 / 10.5 deg/s alone.
3. **Yaw at 6 kN.m:** 19 / 29 deg/s alone, 14 deg/s with all six. Target 10 deg/s.
4. **All six step against their loads:**
   - The pump is at its maximum (26.7 l/min) for 1.25 s, and the accumulator falls to 226 bar.
   - The junction stays at 213 bar or above.
   - The 92 / 109 bar minimum in the table is a 7 ms dip at the return step (t = 2.7 s), when all six move with their loads. The 7 mm x 2 m trunk causes it (length is a placeholder). Tested at 250 bar: a 10 mm trunk gives 149 bar minimum, a 0.5 m trunk gives 171 bar, and the accumulator stays at 246 bar in all three.
   - This is an upper bound: all six references step in 0.1 ms at the same moment.
   - The rake inlet then falls to 108 bar.
5. **Motor:**
   - Peak shaft torque 19.3 N.m at 250 bar (pump at maximum flow), 21.5 N.m at 280 bar.
   - This is about the 19 N.m continuous liquid-cooled rating, above the 14 N.m air-cooled rating, and far below the 50 N.m peak.
   - Short-sea replay: mean 7.3 N.m, max 19.3 N.m.
   - Torque is computed at constant speed with an assumed pump efficiency of 0.9.

Caveats:
- kv and kpf were set on the previous line sizes, so the rates are those of this controller tuning.
- The loads are constant moments, not the foil's real load.
- The 16 kN.m load side (rod side or full bore) is not known yet.

Constant load; step at t = 0.8 s against the load, back at 2.7 s with it. Rate = mean rate 10-90 %. 'stall' = did not reach 90 % within 1.85 s. Error = angle error 1.85 s after the step against the load.

### Flap (10 deg step), 20 l/min valve

| hinge moment | load side | p_set (bar) | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |
|---|---|---|---|---|---|
| 7.3 kN.m | rod side | 250 | 31.4 / 63.2 | 297 / 150 | -0.00 |
| 7.3 kN.m | rod side | 280 | 35.9 / 65.3 | 260 / 145 | -0.00 |
| 7.3 kN.m | full bore | 250 | 35.1 / 61.5 | 265 / 154 | +0.00 |
| 7.3 kN.m | full bore | 280 | 38.7 / 64.0 | 240 / 148 | +0.00 |
| 9 kN.m | rod side | 250 | 25.5 / 69.9 | 364 / 137 | -0.00 |
| 9 kN.m | rod side | 280 | 30.7 / 69.6 | 303 / 137 | -0.00 |
| 9 kN.m | full bore | 250 | 30.0 / 64.5 | 302 / 147 | +0.00 |
| 9 kN.m | full bore | 280 | 34.6 / 66.7 | 262 / 143 | +0.00 |
| 16 kN.m | rod side | 250 | stall / n/a | - / n/a | -12.56 |
| 16 kN.m | rod side | 280 | stall / n/a | - / n/a | -12.45 |
| 16 kN.m | full bore | 250 | stall / n/a | - / n/a | +10.65 |
| 16 kN.m | full bore | 280 | 7.6 / 78.4 | 1159 / 122 | +0.01 |

Deck target: 10 deg/s at 16 kN.m.

### Rake (5 deg step), 25 kN.m

| valve | load side | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |
|---|---|---|---|---|
| 10 l/min | rod side | 5.4 / 18.3 | 835 / 255 | +0.00 |
| 10 l/min | full bore | 6.8 / 15.5 | 674 / 297 | -0.00 |
| 20 l/min | rod side | 8.3 / 32.5 | 546 / 147 | +0.00 |
| 20 l/min | full bore | 10.5 / 26.4 | 438 / 178 | -0.00 |

Deck target: 5 deg/s at 25 kN.m.

### Yaw (20 deg step), 6 kN.m, 10 l/min valve

| load side | rate against / with (deg/s) | t90 against / with (ms) | error (deg) |
|---|---|---|---|
| rod side | 19.0 / 70.3 | 961 / 264 | +0.01 |
| full bore | 28.7 / 60.6 | 638 / 302 | -0.00 |

Deck target: 10 deg/s at 6 kN.m.

### All six step at once against their loads (flap 9 kN.m, rake 25 kN.m, yaw 6 kN.m; rod side holds)

| p_set (bar) | min junction p (bar) | min accumulator p (bar) | max pump flow (l/min) | max relief flow (l/min) | shaft torque max / rms (N.m) | rate against: flap / rake / yaw (deg/s) | t90: flap / rake / yaw (ms) | min rake valve inlet (bar) |
|---|---|---|---|---|---|---|---|---|
| 250 | 92 | 226 | 26.7 | 0.00 | 19.3 / 11.1 | 21.5 / 3.4 / 13.9 | 427/1295/1338 | 108 |
| 280 | 109 | 240 | 26.6 | 0.00 | 21.5 / 12.2 | 24.8 / 4.4 / 16.5 | 369/989/1105 | 108 |

Motor GVM142-075 (48 V, winding Z): 19 N.m continuous liquid-cooled (14 air-cooled), 50 N.m peak.
