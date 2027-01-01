# The checks of the POC hydraulics

Design: `docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`. Plan:
`docs/superpowers/plans/2026-12-22-poc-hydraulics.md`, Task 6. Flights of 2026-12-22 and 23.
"The hydraulics" is the Hopsan FMU of `vessels/poc/hydraulics/` in the plant
(`vessels/poc/plant_hydraulic.py`). "The lags" are the six first-order lags of 0.1 s of
`vessels/poc/plant.py`. The controller is the FS2 strategy `lqi`, with a period of 0.05 s.

## 1. The main finding: the loop is not calm

The boat stays in its bands of height and pitch, and the gate says "holds". But the loop of `lqi`
with the hydraulics is unstable around the trim. An oscillation grows from the trim in the first
0.6 s and then stays bounded. The commands move during the whole flight, the pump is near its
maximum, and the junction pressure is low. The gate verdict does not show this: it looks at the
height and the pitch only.

This finding is for this model of the hydraulics with its provisional position loop gain. It is not a
finding for the boat. Two sides can differ from the real boat: the actuator time of 0.1 s in the
controller, "assumed" in its source, and the gain in the sheets, "provisional" in design section 7 (both
below).

The first report of the early flight said that the flight was good. It used the height and the
pitch only. That was wrong; the record script showed the oscillation.

Both columns: calm water, 25 kt, base line 1.0 m, 5 s to 65 s, no set (flight `a`, and the lag
flight of `after/`).

| Measure | Hydraulics | Lags |
|---|---|---|
| Gate: holds | true | true |
| Largest height offset | 2.1 mm | 0.0001 mm |
| Largest pitch offset from the mean | 0.011 deg | 0.000005 deg |
| rms change of the command in one period: flap port, starboard | 0.594, 0.559 deg | 0.000001 deg |
| the same: rake port, starboard | 0.325, 0.319 deg | 0.000001 deg |
| the same: yaw port, starboard | 1.373, 1.372 deg | below 0.000001 deg |
| Largest change of a command in one period: flap, rake, yaw | 1.30, 0.62, 1.96 deg | 0.000004 deg or less |
| Junction pressure: mean, lowest (set pressure 250 bar) | 107.8, 42.6 bar | no hydraulics |
| Accumulator pressure: mean, lowest | 114.4, 48.7 bar | no hydraulics |
| Pump flow: mean, largest | 25.6, 27.6 l/min | no hydraulics |

Spectrum of the commands of flight `a`: the largest peak of each is at 10 Hz, the highest frequency
that a controller with a period of 0.05 s can command (the command changes sign each period). The part
of the variance within 0.5 Hz of this peak is 92 % for the yaw, 64 to 65 % for the rake and 42 to 45 %
for the flap. The flap has other peaks at 4.2 Hz and 5.8 Hz, the rake and the yaw at 5.8 Hz.

### The start of the oscillation

Largest distance of the six angle commands from the command of step 0, at successive controller
instants (the propellers are not in it):

| Instant, s | 0.20 | 0.25 | 0.30 | 0.35 | 0.40 | 0.45 | 0.50 | 0.55 | 0.60 |
|---|---|---|---|---|---|---|---|---|---|
| Hydraulics, deg | 0.016 | 0.018 | 0.036 | 0.055 | 0.122 | 0.266 | 0.543 | 1.062 | 1.633 |
| Lags of 0.1 s, deg | 0.0015 | 0.0015 | 0.0015 | 0.0015 | 0.0015 | 0.0015 | 0.0015 | 0.0015 | 0.0016 |

With the hydraulics the yaw command changes its side at each instant and its size about doubles.

### The cause: what is proved and what is an inference

**What the controller expects.** The gains of `lqi` are designed on a sampled model that has the six
actuators as first-order lags of 0.1 s, marked "assumed" (FS2 `8b984281`,
`packages/fcs-vessels/src/fcs_vessels/poc/`: `physical.py:69`, `SERVO_TAU = 0.1`; `rom.py:200`, each
servo of the model has it; `control.py:287` to `302`, `lqi_spec` is made on this model with the period
of `control.py:46`). The linear model of one sample comes from it (pycontrol `b3dbdf1`,
`design/lqi.py:4`). The angle of each servo is one of the states that the law uses (`control.py:267`).
The HS lags have the same 0.1 s (`vessels/poc/poc.py:151`).

**Proved: a lag of 0.02 s makes this loop unstable; a lag of 0.05 s does not.** Lockstep flights of the lag boat with
another time constant of the six lags, no hydraulics, 5 s + 15 s. Each is a
copy of `vessels/poc` with one changed value, `time_constant_s` at `vessels/poc/poc.py:151`
(`<W>/runs/probe_0.05` and `probe_0.02`):

| Time constant of the six lags | Result |
|---|---|
| 0.1 s (the model of the controller) | calm |
| 0.05 s | calm: largest height offset 0.0001 mm, rms command change 0.000001 deg |
| 0.02 s | the boat is lost. The command deviation about doubles each period, from 0.0028 deg at 0.35 s to 1.08 deg at 0.85 s, and changes its side each time |

**Measured: this model of the hydraulics is much faster than 0.1 s for small moves.** The drive alone, from the trim:
one port surface steps, the other references and all loads stay at the trim (flap -6239 N m, rake
-4310 N m, yaw -90 N m), exchange of 1 ms, supply at rest before the step (250 bar set). Each cell is for a
step of + / - the size.

| Surface, step | To 63 %, ms | To 90 %, ms | Part of the step after 50 ms (one period) |
|---|---|---|---|
| Flap 0.1 deg | 18.7 / 10.6 | 34.5 / 17.0 | 97 / 105 % |
| Flap 0.5 deg | 24.6 / 15.1 | 45.5 / 24.9 | 93 / 101 % |
| Flap 2 deg | 42.8 / 26.5 | 65.4 / 37.8 | 75 / 98 % |
| Rake 0.1 deg | 18.8 / 21.3 | 38.2 / 34.3 | 96 / 107 % |
| Rake 0.5 deg | 34.2 / 33.7 | 51.4 / 50.6 | 89 / 90 % |
| Rake 2 deg | 113 / 110 | 158 / 153 | 25 / 26 % |
| Yaw 0.1 deg | 12.6 / 13.8 | 24.6 / 25.7 | 98 / 97 % |
| Yaw 0.5 deg | 21.1 / 22.5 | 37.4 / 38.5 | 95 / 94 % |
| Yaw 2 deg | 32.7 / 35.6 | 50.1 / 53.5 | 90 / 86 % |
| Lag 0.1 s (exact) | 100 | 230 | 39 % |
| Lag 0.05 s (exact) | 50 | 115 | 63 % |
| Lag 0.02 s (exact) | 20 | 46 | 92 % |

The rake values at 0.1 deg have an error from its own oscillation of 0.022 deg (section 6).

**The speed for small moves is that of a provisional gain.** The position loop is in the model of the
drive. Its gain `kv` is a parameter of the sheets (`vessels/poc/hydraulics/models/`):

| Surface | `kv`, 1/s | 1/`kv`, ms | Measured to 63 % of 0.1 deg, ms | Source |
|---|---|---|---|---|
| Flap | 70 | 14.3 | 18.7 / 10.6 | `flap_actuator.hmf:18` |
| Rake | 60 | 16.7 | 18.8 / 21.3 | `rake_actuator.hmf:18` |
| Yaw | 60 | 16.7 | 12.6 / 13.8 | `yaw_actuator.hmf:18` |

Inference: `kv` sets the time of a small move. The measured times are around 1/`kv`; no other gain was
flown. The README of the sheets says in "Open items": "`kpf` and `kv` values: re-tune with a step test on
the new cylinders before quoting tracking figures." So the times in the two tables are figures of this
model with this gain. They are not the times of the pump, the valve and the cylinder of the boat.

**Inference: this is the cause of the oscillation with the hydraulics.** The measured times support
it. For 0.1 deg they are 11 to 21 ms, near the lag of 0.02 s that loses the boat and not near the lag of
0.05 s that is calm; and the two oscillations grow in the same way. It is not proved: no flight changed only
the speed of the hydraulics. The hydraulics also differ from a lag in other ways (dead time of the valve,
the 82 Hz oscillation of the rakes, one supply for all). The limit between 0.05 s and 0.02 s was not
searched.

**Inference: why it stays bounded with the hydraulics.** Large moves are slower (the rake at 2 deg:
110 ms), and slower again at a low pressure. A lag has no such effect: its time is the same for each size.
This was not tested.

## 2. Code, commands, model

- HS: the flights are of `3004244e` (branch `poc-hydraulics`). The tables are of `8fe0c395`, which
  changes labels of the record script only. FS2: `8b984281` (`hs3-contract`). pycontrol: `b3dbdf1`.
- Files: `<W>` is `~/claude-scratch/2026-12-22/poc-hydraulics`. Flights in `<W>/runs/`, tables in
  `<W>/runs/tables/`, the lag flights before and after in `<W>/before/` and `<W>/after/`. The step
  response: `<W>/runs/step_times.py`, result `<W>/runs/step_times.json`. The lag probes: `<W>/runs/probe_0.05`
  and `probe_0.02`.
- FMU: `vessels/poc/hydraulics/poc_fmu.fmu`, SHA-256
  `d37b1cf81ec4f923d05a4e66e0b3870125e7987e06526dbeb835790fd4fd5868` (equal to `SOURCES.md`),
  Hopsan 2.24.4, internal step 50 us, 2 s of settling.

```
export FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 HS_STORE=<W>/store
<P> = systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 pixi run -e ros python
<P> ros/scripts/vessel_loop_gate.py first-loop --vessel poc_hydraulic --strategy lqi --settle 5 \
    --seconds 60 [--set height=2.92875@20 | --set speed=13.889988@20] --folder <folder> --label <label>
<P> ros/scripts/vessel_loop_gate.py realtime --vessel poc_hydraulic --strategy lqi --settle 5 \
    --seconds 60 --folder <folder> --label rt
<P> scripts/poc_hydraulics_record.py <gate.json> --run vessels/poc/plant_hydraulic.py --out <folder> \
    [--load-hold]
```

**Use the environment `ros` for the record script.** There each true state of flight `a`, of the four
step flights and of the lag POC flight of `after/` is bit equal to the gate file. In the default environment the first step is not bit
equal, for the lags and for the hydraulics. The Warp versions differ (1.20.1 and 1.19.0;
`plant_node.md`, section 6).

`validate_fmu.py` (the FMU against the sheets, 3 s of the short-sea replay, exchange 0.1 ms) ended with
exit 0, "FMU matches the sheets". The largest differences:

| Signals | Largest difference | Limit |
|---|---|---|
| Rod positions, flap / rake / yaw | 0.0041 / 0.0148 / 0.0002 mm | 0.05 mm |
| Inlet pressures, flap / rake / yaw | 0.82 / 1.01 / 1.13 bar | 3 bar |
| Junction pressure | 0.74 bar | 3 bar |
| Pump flow | 0.018 l/min (3.07e-7 m3/s) | 1.2 l/min (2e-5 m3/s) |
| Gas volume of the accumulator | 4.6e-8 m3 | 1e-5 m3 |

The other checks of design section 6:

| Check | Result | Where |
|---|---|---|
| Sign and kinematics | pass: rod and angle are inverse, and a load toward + angle pushes the rod that way, for each sense | `tests/plant/test_fmu_drive.py` |
| Start: step 1 moves a surface by 0.02 deg at most | pass: 0.0092 deg (rake); 0.0106 deg in 100 steps | `test_the_first_step_does_not_move_the_surfaces` (1) |
| The flight after a reset | pass: bit equal to the first (true states, angles, signals of the drive) | `test_the_flight_after_a_reset_is_bit_equal` (1) |
| Held steps of the spike | not done: `Plant` cannot hold the body velocities. In its place a step of both flaps by 5 deg reaches its reference | `test_a_flap_step_reaches_its_reference` (1) |

(1) `tests/vessels/test_poc_plant_hydraulic.py`.

## 3. The flights

Calm water, start at 25 kt and base line 1.0 m. Height: of the controller point (trim 2.72875 m). The
extremes are over 5 s to 65 s, for `rt` over 5 s to 60 s.

| Flight | Height, m | Pitch, deg | Gate verdict |
|---|---|---|---|
| `a`, lockstep | 2.72667 to 2.73003 | -0.008 to 0.012 | holds |
| `b`, lockstep | the same | the same | holds; true states and commands bit equal to `a` |
| `rt`, real time, 60 s | 2.72655 to 2.73079 | -0.009 to 0.012 | in flight, 0 late steps |
| Height +0.2 m at 20 s, hydraulics | 2.72667 to 3.02718 | -0.283 to 0.854 | "holds False" |
| Height +0.2 m at 20 s, lags | 2.72875 to 2.97290 | -0.140 to 0.890 | "holds False" |
| Speed +2 kt at 20 s, hydraulics | 2.72223 to 2.73199 | -0.024 to 0.047 | holds |
| Speed +2 kt at 20 s, lags | 2.72658 to 2.72930 | -0.023 to 0.046 | holds |

The first 5 s are not in these extremes, and there the oscillation starts. In `a` and in `rt` the lowest
height in them is 2.7211 m (7.6 mm from the trim) and the largest pitch is 0.039 deg; both are in the
bands.

"holds False" of the two height flights is not a fault: the band of 0.05 m is around the trim height,
and the set point moved by 0.2 m. The verdict "holds" of the hydraulic flights does not say that the
loop is calm (section 1).

| After the step at 20 s | Hydraulics | Lags |
|---|---|---|
| Height: 90 % of the step after | 1.32 s | 0.65 s |
| Height: overshoot | 0.099 m | 0.044 m |
| Height: last time outside 0.02 m of the set point | 3.75 s | 2.09 s |
| Height: range in the last 5 s | 2.92796 to 2.92949 m | 2.92875 m |
| Speed: 90 % of the step after | 2.77 s | 2.77 s |
| Speed: overshoot | 0.154 m/s | 0.150 m/s |
| Speed: last time outside 0.1 m/s of the set point | 6.52 s | 6.58 s |

At the height step the command of a flap moves in one period by 12.4 deg (port) and 14.0 deg (starboard)
with the hydraulics, and by 12.9 deg (each) with the lags. The largest difference of a
flap from its reference is then 14.1 deg with the hydraulics and 11.7 deg with the lags. The lowest junction
pressure of that flight is 44.3 bar, at 20.10 s.

The lag flights of the SiFly, the MiniPOC and the POC (`lqi`, 60 s) before this work (`8e03a108`) and
after it (`3004244e`): true states and commands bit equal.

## 4. The rates and the loads

"Largest rate reached" is the largest rate in the flight, not a limit of the hydraulics. The rate over 10 ms
is the raw difference of two steps. The rate over 50 ms is over one controller period. Load: given to the
drive in these steps, positive toward a positive angle (over 50 ms: the mean), and if it acts
against or with the motion. Pressure: the lowest junction pressure in these steps. Command: the changes of
the reference that act in these steps.

Flight `a`. **Each of these rates falls in the first second, before the settle time of 5 s,** while the
oscillation grows and the pressure falls.

| Surface | Over | Rate, deg/s | At, s | Load, N m | Junction, bar | Command change, deg |
|---|---|---|---|---|---|---|
| `flap_port` | 10 ms | +24.8 | 0.70 | -6267, against | 183 | +1.99 |
| `flap_port` | 10 ms | -57.3 | 0.62 | -6355, with | 159 | -1.42 |
| `flap_port` | 50 ms | +23.5 | 0.71 | -6190, against | 181 | +1.99, -1.23 |
| `flap_port` | 50 ms | -23.3 | 0.65 | -6193, with | 159 | -1.42 |
| `flap_stbd` | 10 ms | +23.6 | 0.65 | -6270, against | 182 | +1.85 |
| `flap_stbd` | 10 ms | -49.4 | 0.57 | -6296, with | 168 | -1.09 |
| `flap_stbd` | 50 ms | +20.9 | 0.66 | -6205, against | 159 | +1.85, -1.42 |
| `flap_stbd` | 50 ms | -19.9 | 0.60 | -6175, with | 168 | -1.09 |
| `rake_port` | 10 ms | +10.8 | 0.60 | -4398, against | 208 | +0.70 |
| `rake_port` | 10 ms | -11.5 | 0.53 | -3738, with | 196 | -0.43 |
| `rake_port` | 50 ms | +9.7 | 0.61 | -4615, against | 168 | +0.70, -0.91 |
| `rake_port` | 50 ms | -9.8 | 0.86 | -3982, with | 151 | -0.70, +0.88 |
| `rake_stbd` | 10 ms | +10.0 | 0.85 | -4344, against | 177 | +0.63 |
| `rake_stbd` | 10 ms | -11.1 | 0.59 | -4020, with | 188 | -0.55 |
| `rake_stbd` | 50 ms | +9.3 | 0.67 | -4521, against | 159 | +0.99, -0.97 |
| `rake_stbd` | 50 ms | -9.5 | 0.91 | -3824, with | 153 | -0.89, +0.73 |
| `yaw_port` | 10 ms | +42.6 | 0.83 | -472, against | 151 | +1.87 |
| `yaw_port` | 10 ms | -42.9 | 0.70 | 144, against | 183 | -3.05 |
| `yaw_port` | 50 ms | +38.6 | 0.66 | -375, against | 159 | +2.67, -3.05 |
| `yaw_port` | 50 ms | -35.7 | 0.71 | 177, against | 181 | -3.05, +1.80 |
| `yaw_stbd` | 10 ms | +43.0 | 0.83 | -332, against | 151 | +1.85 |
| `yaw_stbd` | 10 ms | -41.0 | 0.70 | 318, against | 183 | -3.03 |
| `yaw_stbd` | 50 ms | +38.7 | 0.66 | -200, against | 159 | +2.65, -3.03 |
| `yaw_stbd` | 50 ms | -35.4 | 0.71 | 366, against | 181 | -3.03, +1.83 |

The height flight has the same largest rates: no rate after its step is larger. In the speed flight
these are larger, all after the step at 20 s:

| Surface | Over | Rate, deg/s | At, s | Load, N m | Junction, bar | Command change, deg |
|---|---|---|---|---|---|---|
| `flap_port` | 10 ms | +26.7 | 24.31 | -6744, against | 131 | -0.34 |
| `flap_stbd` | 10 ms | +24.7 | 56.51 | -6810, against | 164 | -0.94 |
| `flap_stbd` | 10 ms | -51.1 | 51.17 | -6859, with | 125 | -1.34 |
| `rake_port` | 10 ms | -11.6 | 58.29 | -5240, with | 193 | -0.59 |
| `rake_stbd` | 10 ms | +10.8 | 31.54 | -5291, against | 200 | +0.50 |
| `rake_stbd` | 50 ms | -9.6 | 56.36 | -4824, with | 141 | -0.69, +0.78 |

Flight `a` from 5 s to 65 s, with the bounded oscillation:

| Surface | Largest rate over 10 ms, deg/s | Over 50 ms, deg/s | rms command change, deg |
|---|---|---|---|
| Flap port, starboard | 37.7, 34.0 | 14.6, 13.0 | 0.594, 0.559 |
| Rake port, starboard | 8.8, 8.7 | 6.9, 7.4 | 0.325, 0.319 |
| Yaw port, starboard | 34.8, 35.6 | 22.6, 23.1 | 1.373, 1.372 |

| | Flight `a` | Height step | Speed step |
|---|---|---|---|
| Load range, flaps, N m | -6413 to -6012 | -6490 to -5984 | -6986 to -6012 |
| Load range, rakes, N m | -5445 to -2809 | -5973 to -2677 | -6941 to -2053 |
| Load range, yaws, N m | -565 to 633 | -565 to 633 | -572 to 633 |
| Lowest junction pressure, bar | 42.6 at 62.00 s | 44.3 at 20.10 s | 44.7 at 34.65 s |
| Largest pump flow, l/min | 27.6 | 27.6 | 27.6 |
| Relief flow | 0 | 0 | 0 |

The pressures and the flows are samples each 10 ms: a shorter dip is not seen.

The largest difference of each surface from its reference in flight `a` (the lag flight: 0.006 deg or less):
flap port -1.95 and starboard -1.76 deg, rake port 0.75 and starboard -0.91 deg, yaw port 2.57 and
starboard 2.60 deg.

### What a controller limit can use

In flight `a` the rates over one controller period reached 20 to 24 deg/s for a flap (load 6.2 kN m),
9.3 to 9.8 deg/s for a rake (3.8 to 4.6 kN m) and 35 to 39 deg/s for a yaw (below 0.4 kN m), at junction
pressures of 151 to 181 bar. These rates come from an oscillation at a falling pressure, with all
six surfaces in motion. They are not a limit of the hydraulics: a surface can be faster or slower at
another pressure, load or command. With the pressure of the bounded oscillation (mean 108 bar) the largest
rates over one period were 13 to 15, 6.9 to 7.4 and 23 deg/s. This record does not show that a rate limit alone
removes the oscillation: it grows from command changes of some hundredths of a degree in one period, and a limit of the size
of these rates does not act on such small changes.

## 5. The load hold

The plant gives the drive the load of the step before, held for 10 ms. The replay of flight `a` flies the drive
alone at 1 ms with each load linear between two steps and no delay. The replay with the loads
of the plant has the bits of the flight. The table has the largest difference to it:

| Surface | Linear loads: each step, deg | Mean over one period, deg | Held loads at 1 ms: each step, deg |
|---|---|---|---|
| Flap port, starboard | 0.189, 0.135 | 0.179, 0.084 | 0.064, 0.060 |
| Rake port, starboard | 0.007, 0.010 | 0.007, 0.006 | 0.003, 0.002 |
| Yaw port, starboard | 0.038, 0.042 | 0.018, 0.019 | 0.009, 0.010 |

The rakes oscillate, so two runs can have another phase; the mean over one period has much less of
this. For the port flap the mean is also 0.18 deg, so this is not only the phase. In this replay the boat does
not react to the other angles. The effect of the delay on the loop was not measured.

## 6. The 82 Hz oscillation of the rakes

With constant loads and references the rakes of the model oscillate at 82 Hz, 0.022 deg peak to peak (design
section 4, finding 2; the size measured again here, 0.022 deg, at 1 ms before each step of section 1). The
step of 10 ms samples it at 100 Hz, so in the plant records it looks slower. In the flights the commands
move the rakes by more (0.12 deg peak to peak of fast motion), so the flights do not show its size. The
valve gains of the sheets are provisional, and the model was not tuned.

## 7. Real time

60 s at factor 1, 6052 steps of 10 ms: **0 late steps**; mean step 8.08 ms, slowest 9.01 ms (at 45.49 s);
mean publish time 0.14 ms, slowest 1.34 ms. The largest time between two commands was 52.6 ms (period 50 ms, stale
limit 200 ms). RTX 5060 Ti, load average 0.6 before and 1.2 after.

`nvidia-smi` before and after: the same list, 1104 MiB in use of 16311 MiB, 0 % load. No other program computed in the
flight as far as these two reads show. The list: the desktop (KDE: kwin, plasmashell 109 MiB, the screen
lock 46 MiB and small ones), a program of 141 MiB with a cut name, the editor Zed (194 MiB) and the idle
marine-alexandria server (202 MiB).

## 8. The limits

Since 2027-01-01 two rows of this table are no longer true: the load of a thing follows its motion inside the step, and a flap
has a damping and a water inertia (`docs/superpowers/specs/2027-01-01-hydraulic-linear-load-design.md`). The flights of this
record are from before that change.

| Limit (design section 7) | Beside the results |
|---|---|
| Placeholders in the sheets: line lengths, accumulator, pump regulator, moving masses, tank; provisional loop gains | The pressures, the flows, the rates and the times of section 1 are those of this model. They are not properties of the boat. So the oscillation is not shown for the boat itself |
| The flap load is quasi-steady: no added mass and no damping from the flap rate | The flaps moved at up to 57 deg/s over 10 ms, so the flap loads during fast moves are the weakest loads here |
| The rake and yaw loads have no weight and no inertia of the units; the FMU has the inertia as `m_eq` | The loads of section 4 are hydrodynamic only |
| The load is one step late | Section 5 |
| The FMU is for Linux x86-64 only, and its library needs glibc 2.38 or later | All flights were on such a machine |

**A line that names the wrong cause.** At an end of the travel the drive can settle a little outside
the travel of the craft (final review: a yaw reference of 35 deg gives 35.051 deg). `advance` limits
the angle, which is right. But its health line then says that the *command* is outside its limits,
although the command of the controller was inside.

Which way a yaw rod moves for a positive yaw is not known (design 5.3). Calm water only: no sea and
no turn was flown.

**The desk.** With `vessels/poc/plant_hydraulic.py`, a scene node that has the craft file `vessels/poc/poc.py` gives the
status ERROR "mechanism id differs", because this craft has no lags on the six surfaces. The scene
still draws. This is read from the code; no desk was flown.

## 9. Open points

1. **The controller design against the actuator speed.** `lqi` is designed on lags of 0.1 s, "assumed"; the
   hydraulics are about 5 to 9 times faster to 63 % of a step of 0.1 deg, and about as slow as the lag for a
   rake step of 2 deg. The speed for small moves is that of the provisional gain `kv` of the sheets (section
   1, an inference). So it is not known which of the two is nearer to the boat.
2. **The proof of the cause.** Section 1 has an inference. It needs a flight in which only the actuator
   model of the controller, or only the speed of the hydraulics, changes. Such a proof is also for this model: with
   another gain in the sheets the result can be another one.
3. **The gate verdict.** It does not see an oscillation of the commands.
4. **The real-time margin.** The slowest step is 9.0 of 10 ms.
5. **The rates.** A flight with a calm loop is necessary for rates at a normal supply pressure.

## 10. The whole test tiers

One time each on `1da95a32`, 2026-12-23, logs in `<W>/tiers/`:

| Tier | Result | Time |
|---|---|---|
| `pixi run test-all` | 4830 passed, 1 skipped, 24 xfailed | 802 s |
| `pixi run -e ros test-ros` | 180 passed | 78 s |
| `pixi run lint` | no error | |
| `pixi run typecheck` | 6 errors, the same count as on `main` (`test_ends_on.py`, `test_junction_snap.py`) | 69 s |
| `pixi run -e ros typecheck-ros` | 0 errors | 5 s |
