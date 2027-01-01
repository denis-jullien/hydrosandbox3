# The safe state of the POC hydraulics, in flight

Date: 2027-01-01. Design: `docs/superpowers/specs/2027-01-01-hydraulic-safe-state-design.md`, section 11. Script:
`scripts/failure_flights.py fly --safe`. This is a report of the model. It is not a certification of the boat.

## 1. The flights

- Craft and plant: `vessels/poc/plant_hydraulic.py` (25 kt, 30 t, the hydraulics as the Hopsan FMU, D636 valves with
  the spring positions D, F and M). Controller: `mpc` of FS2, not changed. It does not know of the failure.
- The failure starts at 10 s. The motions, the accelerations and the end of the model are those of
  `docs/validation/failures.md`, sections 1 and 2: `straight`, `turn` (8 deg/s to starboard, so port is the outer side),
  `sea` (1 m, 5 s, from ahead, one seed).
- The safety controller is a rule of the script, not a design. It acts 0.2 s after a fault (a choice), or when the
  supply pressure is below 200 bar (a choice; the pre-charge in the model is a placeholder):
  - `-safe` with a flap or a rake: the other lift valves and the failed one lose their enable, the engines stop.
  - `-safe` with a yaw: only that valve loses its enable. The flight goes on.
  - `pump-off-safe`: below 200 bar the six valves lose their enable and the engines stop.
- `valve_low`, `valve_high`: the electronics of a servo valve drive it fully open. `no_enable`: one valve loses its enable
  alone. `power`: all at once. `pump-off`: nobody reacts.

## 2. What they show

- **Each case with a reaction, and the loss of the power, is at 0.28 g at most** (limit of level 2: 0.35 g), without the
  two `pump-off-safe` rows of section 4.
- A fault of a flap or a rake: the hull touches after 0.6 to 2.0 s, and the boat is below 7.7 m/s after about 6 s.
- A fault of a yaw: the boat flies on. Exception: the inner yaw to its high end in the turn. A foil comes out after
  1.5 s, and the loads after that are outside the model.
- **Loss of the pressure with no reaction:** straight and in the turn nothing occurs for 30 s, but the boat has no control. In
  the sea the yaws go loose while the boat flies, with more than 3 g. The false oscillation of section 4 can be a large
  part of that value, so it is not a measure. So the action on the pressure is necessary.

## 3. The table

| Controller | Motion | Failure | Largest horizontal accel., g: earth, deck | Level | Roll change, deg | Pitch change, deg | Height change, m | First hull touch, s after | Leaves the model, s after | State there, or at the end |
|---|---|---|---|---|---|---|---|---|---|---|
| mpc | straight | power | 0.15, 0.16 | 1 | -0.0 to +0.0 | -3.8 to -0.0 | -2.10 to -0.00 | 1.2 | 6.1 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.0 deg |
| mpc | straight | pump-off | 0.00, 0.00 | 1 | -0.0 to +0.0 | +0.0 to +0.1 | -0.02 to +0.00 | none | no | flies, 13.0 m/s, roll +0.0 deg |
| mpc | straight | pump-off-safe | 0.16, 0.20 | 2 | -0.0 to +0.0 | -4.3 to +0.0 | -2.04 to +0.00 | 5.7 | 10.4 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.0 deg |
| mpc | straight | flap_port-valve_low-safe | 0.16, 0.19 | 1 | -6.5 to +1.1 | -3.9 to +0.0 | -2.09 to -0.00 | 0.9 | 5.9 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.1 deg |
| mpc | straight | flap_port-valve_high-safe | 0.14, 0.23 | 2 | -1.0 to +9.3 | -2.4 to +0.3 | -2.08 to +0.07 | 1.6 | 6.7 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.1 deg |
| mpc | straight | rake_port-valve_low-safe | 0.14, 0.14 | 1 | -2.4 to +0.2 | -2.1 to +0.4 | -2.08 to -0.00 | 1.5 | 6.6 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.0 deg |
| mpc | straight | rake_port-valve_high-safe | 0.16, 0.20 | 1 | -0.0 to +2.0 | -5.1 to -0.0 | -2.08 to +0.04 | 1.2 | 6.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.0 deg |
| mpc | straight | yaw_port-valve_low-safe | 0.02, 0.01 | 1 | -0.5 to +0.2 | -0.0 to +0.0 | -0.00 to +0.00 | none | no | flies, 12.8 m/s, roll +0.2 deg |
| mpc | straight | yaw_port-valve_high-safe | 0.03, 0.02 | 1 | +0.0 to +0.6 | -0.0 to +0.0 | -0.00 to +0.00 | none | no | flies, 12.8 m/s, roll +0.3 deg |
| mpc | straight | flap_port-no_enable-safe | 0.15, 0.17 | 1 | -1.7 to +0.3 | -3.8 to +0.0 | -2.10 to -0.00 | 1.3 | 6.2 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.0 deg |
| mpc | straight | rake_port-no_enable-safe | 0.15, 0.16 | 1 | -0.3 to +0.0 | -3.6 to +0.0 | -2.10 to -0.00 | 1.4 | 6.3 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.0 deg |
| mpc | straight | yaw_port-no_enable-safe | 0.00, 0.00 | 1 | -0.1 to +0.0 | -0.0 to +0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.1 deg |
| mpc | turn | power | 0.18, 0.18 | 1 | -10.6 to +0.2 | -2.9 to -0.0 | -2.11 to -0.00 | 0.9 | 6.2 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.2 deg |
| mpc | turn | pump-off | 0.20, 0.02 | 2 | -0.2 to +1.0 | -0.1 to +1.0 | -0.13 to +0.01 | none | no | flies, 13.1 m/s, roll +10.4 deg |
| mpc | turn | pump-off-safe | 1.43, 1.43 | above 2 | -10.4 to +0.2 | -3.5 to -0.0 | -2.06 to -0.00 | 5.4 | 8.9 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.7 deg |
| mpc | turn | flap_port-valve_low-safe | 0.20, 0.21 | 2 | -9.9 to -0.0 | -4.0 to +0.0 | -2.10 to -0.00 | 1.0 | 6.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.4 deg |
| mpc | turn | flap_port-valve_high-safe | 0.22, 0.21 | 2 | -11.1 to +6.4 | -1.9 to +0.1 | -2.09 to +0.08 | 1.3 | 6.6 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.6 deg |
| mpc | turn | flap_stbd-valve_low-safe | 0.21, 0.22 | 2 | -11.2 to +5.8 | -3.0 to +0.0 | -2.11 to -0.00 | 0.6 | 5.9 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.5 deg |
| mpc | turn | flap_stbd-valve_high-safe | 0.21, 0.21 | 2 | -10.3 to -0.0 | -2.5 to +0.4 | -2.09 to +0.06 | 2.0 | 6.7 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.4 deg |
| mpc | turn | rake_port-valve_low-safe | 0.18, 0.19 | 1 | -10.5 to +0.0 | -1.4 to +0.5 | -2.09 to -0.00 | 1.4 | 6.6 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.5 deg |
| mpc | turn | rake_port-valve_high-safe | 0.19, 0.21 | 2 | -10.3 to +1.2 | -4.2 to -0.0 | -2.08 to +0.05 | 1.0 | 6.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.0 deg |
| mpc | turn | rake_stbd-valve_low-safe | 0.19, 0.19 | 1 | -10.6 to +1.9 | -1.9 to +0.4 | -2.10 to -0.00 | 1.2 | 6.4 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.4 deg |
| mpc | turn | rake_stbd-valve_high-safe | 0.19, 0.22 | 2 | -10.9 to +0.0 | -4.5 to -0.0 | -2.11 to +0.04 | 1.1 | 6.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.4 deg |
| mpc | turn | yaw_port-valve_low-safe | 0.19, 0.02 | 1 | -0.1 to +0.2 | +0.0 to +0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.7 deg |
| mpc | turn | yaw_port-valve_high-safe | 0.19, 0.02 | 1 | -0.0 to +0.1 | -0.0 to -0.0 | -0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | yaw_stbd-valve_low-safe | 0.20, 0.04 | 2 | -1.5 to +0.0 | +0.0 to +0.3 | -0.02 to -0.00 | none | no | flies, 13.0 m/s, roll +9.5 deg |
| mpc | turn | yaw_stbd-valve_high-safe | 0.28, 0.05 | 2 | +0.0 to +4.6 | -0.4 to -0.0 | +0.00 to +0.05 | none | 1.5 (foil out) | flies, 12.9 m/s, roll +14.1 deg |
| mpc | turn | flap_port-no_enable-safe | 0.19, 0.20 | 2 | -10.3 to +0.0 | -3.2 to +0.0 | -2.11 to -0.00 | 1.1 | 6.2 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.2 deg |
| mpc | turn | flap_stbd-no_enable-safe | 0.18, 0.20 | 1 | -10.7 to +1.4 | -2.9 to +0.0 | -2.11 to -0.00 | 1.0 | 6.2 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.2 deg |
| mpc | turn | rake_port-no_enable-safe | 0.19, 0.19 | 1 | -10.6 to +0.0 | -2.7 to +0.0 | -2.11 to -0.00 | 1.2 | 6.3 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.1 deg |
| mpc | turn | rake_stbd-no_enable-safe | 0.19, 0.20 | 1 | -10.5 to +0.4 | -2.7 to +0.0 | -2.10 to -0.00 | 1.1 | 6.3 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.1 deg |
| mpc | turn | yaw_port-no_enable-safe | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | yaw_stbd-no_enable-safe | 0.20, 0.02 | 1 | -0.3 to +0.3 | -0.1 to -0.0 | -0.00 to +0.01 | none | no | flies, 12.9 m/s, roll +9.8 deg |
| mpc | sea | power | 0.15, 0.18 | 1 | -1.6 to +1.7 | -3.6 to +1.9 | -2.14 to +0.00 | 0.9 | 6.1 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.2 deg |
| mpc | sea | pump-off | 3.67, 3.68 | above 2 | -2.2 to +2.2 | -5.1 to +3.1 | -1.58 to +0.19 | 3.0 | 4.2 (below 7.7 m/s) | on the hulls, 7.8 m/s, roll +2.2 deg |
| mpc | sea | pump-off-safe | 1.52, 1.50 | above 2 | -1.4 to +1.9 | -4.5 to +0.3 | -2.11 to +0.05 | 1.1 | 5.7 (below 7.7 m/s) | on the hulls, 7.8 m/s, roll -0.9 deg |
| mpc | sea | flap_port-valve_low-safe | 0.17, 0.21 | 2 | -4.1 to +1.8 | -5.1 to +1.5 | -2.16 to -0.00 | 0.8 | 6.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.6 deg |
| mpc | sea | flap_port-valve_high-safe | 0.17, 0.23 | 2 | -1.9 to +7.7 | -4.4 to +1.9 | -2.15 to +0.11 | 1.0 | 6.2 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.6 deg |
| mpc | sea | rake_port-valve_low-safe | 0.16, 0.17 | 1 | -2.2 to +1.8 | -3.3 to +2.0 | -2.16 to -0.00 | 1.0 | 6.2 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.6 deg |
| mpc | sea | rake_port-valve_high-safe | 0.17, 0.24 | 2 | -1.9 to +2.2 | -5.1 to +1.1 | -2.14 to +0.07 | 0.8 | 5.9 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.8 deg |
| mpc | sea | yaw_port-valve_low-safe | 0.09, 0.06 | 1 | -1.3 to +2.7 | -3.6 to +2.4 | -0.15 to +0.48 | none | no | flies, 12.8 m/s, roll +0.2 deg |
| mpc | sea | yaw_port-valve_high-safe | 0.13, 0.09 | 1 | -2.2 to +1.5 | -4.2 to +2.9 | -0.23 to +0.50 | 23.4 | no | flies, 12.9 m/s, roll +0.9 deg |
| mpc | sea | flap_port-no_enable-safe | 0.17, 0.22 | 2 | -1.9 to +2.0 | -4.4 to +1.8 | -2.16 to +0.03 | 0.9 | 6.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.3 deg |
| mpc | sea | rake_port-no_enable-safe | 0.17, 0.20 | 1 | -1.8 to +1.8 | -4.0 to +2.0 | -2.16 to +0.01 | 0.9 | 6.1 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +0.0 deg |
| mpc | sea | yaw_port-no_enable-safe | 0.09, 0.09 | 1 | -2.4 to +1.6 | -3.8 to +2.4 | -0.20 to +0.50 | none | no | flies, 12.8 m/s, roll +0.2 deg |

## 4. The loss of the oil pressure

The two rows `pump-off-safe` above 1 g come from a motion of the yaws up to 35 deg, 3.7 s (turn) and 4.5 s (sea) after the
valves are off. At that time the boat is on its hulls since about 3 s, at 10.2 and 9.2 m/s. Before it, 0.22 g at most.

**This motion is mostly a false oscillation.** The plant gives the load to the hydraulics one time in a step. The same
flights, with the angle of the yaws given to the boat as fixed (the angle at the loss of the enable plus an offset, reached
in 1 s), and the hydraulic model still running with the true loads:

| Motion | Offset of the two yaws | Largest horizontal accel. | Yaw angle that the hydraulic model gives with these loads, in 15 s | Largest yaw load |
|---|---|---|---|---|
| turn | +3 deg | 0.26 g | -0.4 to 1.1 deg | 0.9 kN m |
| turn | -3 deg | 0.19 g | -0.9 to 1.5 deg | 1.4 kN m |
| sea | +3 deg | 0.23 g | 0.0 to 0.8 deg | 0.8 kN m |
| sea | -3 deg | 0.27 g | -0.3 to 0.1 deg | 0.9 kN m |

The angles are changes from the angle at the loss of the enable. So 3 deg is at least two times the free play, and the cases
stay in level 2. These flights were made with a scratch copy of the script.

**Repaired (2027-01-01, later).** The load now follows the motion of each surface inside the step of the plant
(`docs/superpowers/specs/2027-01-01-hydraulic-linear-load-design.md`). The same flights with the yaws free, 40 s:

| Motion | Case | Largest horizontal accel. (earth), load held | The same, with the load law | Yaw angles with the law |
|---|---|---|---|---|
| turn | `pump-off-safe` | 1.43 g (section 3); 7.38 g in a repeat, roll above 60 deg | 0.18 g | -0.2 to 5.0 deg |
| sea | `pump-off-safe` | 1.52 g (section 3); 5.43 g in a repeat | 0.17 g | -1.1 to 1.4 deg |
| turn | no failure | 0.19 g | 0.19 g | 0.0 to 4.4 deg |
| sea | no failure | not flown again | 0.09 g | -2.7 to 2.7 deg |

No surface swings. So the false motion is gone, and the loss of the oil pressure stays in level 1 or 2 in the two motions. In
the sea the starboard rake goes to its end at 10 deg; the cause was not examined. The table of section 3 is from before
the repair: its other rows were not flown again.

## 5. Trial: `mpc` knows the failed surface

From 0.2 s after the failure, the measured angle of the failed surface was given to `mpc` as the fixed value of its command: in
the limits of the plan, in the steady-state target and in the observer. No controller code was changed. 32 flights with it,
24 without.

- **Full deflection, valve not disabled: no clear gain, and often worse.** Yaw low, straight: 0.36 g against 0.21 g. Rake
  high: 0.16 against 0.07 g straight, 0.41 against 0.18 g in the turn (starboard), 0.35 against 0.15 g in the sea. Yaw high,
  straight: better, no hull touch. `mpc` turns the yaws to 35 deg to hold its setpoints, and the model of `mpc` has
  no stall.
- **A flap to less lift:** the steady-state target finds no flight that the other surfaces can hold. So the landing is
  the only answer.
- **A yaw that is disabled after 0.2 s:** nearly the same with and without the knowledge. The inner yaw to its high end in
  the turn is the one clear gain: no foil comes out, 0.25 g against 0.28 g, but the boat rolls by 12 deg.

## 6. Limits

- One speed (25 kt), one sea, one seed. The time of 0.2 s and the pressure of 200 bar are choices.
- The safety controller is not designed: a wrong sensor, a slower detection and a frozen INS are not in these flights.
- Not covered: a jammed spool (accepted for the first FMEA), a broken hose of a yaw, the slam loads on the structure.
- The spring of a D636 moves its spool here as quickly as a command: the catalogue gives no time.
