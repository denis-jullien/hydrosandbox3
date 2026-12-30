# POC: the limit of the engines

2026-12-30. Status: approved by Denis on 2026-12-30 with option B, the full torque curve (section 7); built
(section 8). The numbers of HS in sections 1 and 3 are from throwaway scripts in
`~/claude-scratch/2026-12-30/poc-engine` (`static.py`, `run.py`).

## 1. What is missing, and how much it matters

The shafts of the POC follow their command at any torque. Only the speed has a limit (29.17 rev/s).
At full command and low boat speed a shaft takes about 700 kW. The engine gives about 270 kW.

**Run from rest** (`plant_take_off.py`, calm water, shaft command 29.17 rev/s, flaps 5 degrees, rakes 0, no
controller, up to 9.6 m/s, where `lqi` takes over in the take-off flights):

| | Today | With the engine limit |
|---|---|---|
| Largest thrust, two propellers | 69 kN | 37 kN |
| Time to 5.4 m/s | 4 s | 6 s |
| Time to 9.6 m/s (18.7 kt) | 6.8 s | 14.6 s |
| Power of one shaft at 9.6 m/s | 628 kW | 272 kW |

**Level flight** (trim, origin 1.0 m above the water, pitch 0, one shaft; the limit is 272 kW):

| Speed, kt | 15 | 18 | 20 | 25 | 30 | 33 | 35 |
|---|---|---|---|---|---|---|---|
| Power needed, kW | 303 | 201 | 179 | 185 | 236 | 284 | 322 |
| Within the limit | no | yes | yes | yes | yes | no | no |

So take-off takes about two times as long, the boat cannot hold 15 kt at this height, and its top speed at
this height is a little above 32 kt in place of about 34 kt (the speed limit of the shaft). At 25 kt an
engine has 87 kW left for turns and waves.

## 2. Data

All from the Gomboc project `poc_sim`, 4be11b2 (2026-11-13), `GombocRoot/Propeller/Propeller01`:

- **Largest engine torque:** `6LY440_MaxTorque.pz.csv`, 16 points from 600 to 3499 rpm. The peak is
  1206.1 N m at 2300 rpm. From 2700 to 3399 rpm the power is flat, 325 to 327 kW. At 3499 rpm it is 298 kW.
  The name of the engine (440) agrees with 440 PS = 324 kW: an inference.
- **Gear ratio 2.0**, `Propeller01.bic:16`. **Efficiency of the transmission 0.83**, `Propeller01.bic:119`
  (0.8492 before 2026-10-15). One engine drives one propeller (`Propeller01.bic:121`).
- At the propeller: `Q = 2.0 x 0.83 x Q_engine`, `n = rpm / 120`. The largest torque is 2002 N m, the
  largest power 271.6 kW.
- The files do not say if this is the short-time curve or the continuous curve of the engine.

`lewandowski2004` section 7.3 has the balance of the shaft (eq. 3.96): engine torque times the gear ratio,
less friction, less propeller torque, is the inertia times the change of speed. For a diesel at a fixed
fuel setting it takes a constant torque (eq. 3.97, `p` = 0). `tavakoli2018` eq. 2 uses the same balance
for a boat that accelerates from rest.

## 3. Options

**A. Two numbers in the craft file (recommended before the choice of Denis).** `hs.Propeller` already has `torque_limit_nm` and
`power_limit_w` (built for the SiFly). The POC gets 2002 N m and 271.6 kW. The propeller turns at the
highest speed within the two. A flight in `Simulator` and the ROS plant use the limits; a trim gives a line
when it needs more. No solver code changes.

**B. The full torque curve (chosen by Denis).** A new input of the propeller, a table of torque against
speed.

**C. The balance of the shaft with its inertia.** The engine speeds up only as fast as the spare torque
lets it. The inertia of the engine, the gearbox and the propeller is not in the files, and nor is the
delay of the turbocharger. Not possible without data.

A against B, largest steady thrust of the two propellers at full command:

| Speed, kt | 0 to 10 | 14 | 18 | 25 | 30 | 35 |
|---|---|---|---|---|---|---|
| Curve, kN | 37.1 | 35.8 | 33.5 | 28.5 | 25.1 | 20.7 |
| Two numbers, kN | 37.4 | 36.3 | 33.6 | 28.6 | 25.1 | 21.8 |

The difference is 1.4 % or less up to 30 kt. At 35 kt it is 5 %, because the curve falls
at its last point. Below 2000 rpm the curve is much lower than the two numbers, but there the propeller asks for less
than the curve gives: the engine has 1.43 times the torque or more (closest at 1700 rpm, at `J` 0.5).

## 4. Limits of A and B

1. **Below about 6 m/s the propeller curve has no data.** It starts at `J` 0.5, and HS keeps its end
   value below that. With the engine limit this matters less than today: the torque is fixed, so only the
   ratio of thrust to torque can be wrong. But a real propeller near rest takes more torque than at `J`
   0.5. If it takes 1.43 times more, the engine stays near 1700 rpm and the thrust is much smaller than
   here. The CFD of the propeller at `J` 0 to 0.4 would answer this.
2. **The engine speeds up too fast.** The lag of 1.0 s stays (from FS2, "assumed" there). FS2 also has a
   ramp of 5 rev/s^2, "assumed" too. It is not used here: no source.
3. **After a limit, a lower command acts late.** The speed of the actuator goes on to 29.17 rev/s while the
   propeller turns at 21. When the command goes to 0, the thrust starts to fall about 0.3 s later.
4. The controllers do not know the limit. No control work is in this design.

## 5. Checks

| Check | Limit |
|---|---|
| Thrust and torque at full command, 0 to 30 kt, against the engine curve | 1.5 % |
| The same at 35 kt | 6 % |
| Trims at 18 to 30 kt, flights at 25 kt in calm water | no change, no motor line |
| `J` 0.5: the torque asked is below the engine curve from 600 to 2000 rpm | margin 1.4 or more |
| Take-off flights with `lqi` (`scripts/boat_take_off.py`, calm and sea 0.5 m) | reported, no limit: can the boat still take off? |
| Turn, landing and crash flights of `docs/validation/hull.md` section 10 | reported before and after |

## 6. Order of the build

1. The two values in `vessels/poc/poc.py` with their sources; the engine file in `assets` with its row in
   `SOURCES.md`; a test against the engine curve. 2. The stored ids and values of the POC that change
   with the craft. 3. The flights, the record in `docs/validation`, and the text on the missing motor
   limit in `hull.md`.

## 7. Decisions for Denis

Denis, 2026-12-30: "use the curve" for 1. He gave no other value for 2 and 3, so the recommended ones are
built.

1. A (recommended), or B for the last 5 % at 35 kt.
2. The torque curve as it is (recommended), or lower values if you know that it is a short-time rating.
3. The start lag of 1.0 s stays, with no ramp (recommended), or the assumed ramp of FS2.

## 8. Record of the build

- **The curve.** `hs.TorqueCurve(speed_revps, torque_nm)` holds the largest torque at the shaft of the
  propeller. `hs.TorqueCurve.read(path, gear_ratio=, efficiency=)` reads the columns `RPM` and `TORQUE_NM` of
  the engine. `hs.Propeller(torque_curve=)` uses it in place of the two numbers. Between two points the
  torque is linear; outside the points it keeps its end value (Gomboc also caps its curve).
- **More than one crossing.** A curve can cross the torque of the propeller more than one time. The
  propeller then turns at the lowest crossing, where an engine that runs up from rest stops. This is a
  choice. With the data of the POC there is one crossing. Cost if wrong: with propeller data below `J` 0.5,
  a boat that slows down could lose its thrust too early.
- **Checks of section 5.** The torque is on the engine curve within 1e-6, and the thrust is within 2 % of
  section 3, from 0 to 35 kt. The margin below 2000 rpm is more than 1.4. The trims at 18, 25 and 30 kt are not
  limited. The turn at 25 kt (`lqi`, 24 s) is the same.
- **Take-off with `lqi`, calm water and a sea of 0.5 m: the boat takes off** (`docs/validation/hull.md`,
  section 10.4). It takes about two times as long.
- **Time of a step:** 0.02 ms more for the two propellers, 0.07 ms at the limit (measured on the function).
