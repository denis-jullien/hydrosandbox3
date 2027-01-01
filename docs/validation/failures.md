# The POC with a failure in flight

Date: 2026-12-31. Design: `docs/superpowers/specs/2026-12-31-failure-events-design.md`. Script:
`scripts/failure_flights.py`. This is a report of the model. It is not a certification of the boat, and it
has no pass or fail.

## 1. The flights

- Craft and plant: `vessels/poc/plant_hydraulic.py` (25 kt, 30 t, the hydraulics as the Hopsan FMU). For
  `mpc_waves`: `vessels/poc/plant_sensors.py`.
- Controllers: those of FS2 at b4f51e12, not changed, in lockstep: `lqi` and `mpc` on the true state,
  `mpc_waves` on the INS and the six radars. The setpoints stay as they are. The controller does not
  know of the failure, and no person reacts.
- The failure starts at 10 s and stays. The flight ends at 40 s.
- Motions: `straight`; `turn`, 8 deg/s to starboard (port is the outer side); `sea`, straight, 1 m and 5 s
  from ahead (JONSWAP, seed 1).
- 126 flights.

## 2. How the values are made

- **Acceleration.** At the centre of gravity, from the change of its velocity in a step. "Earth" is in the
  horizontal plane of the earth. "Deck" is in the plane of the deck, with the part of gravity: what a
  person on board feels. The level is that of the larger one: HSC Code (IMO MSC.97(73)), annex 3,
  table 1: level 1 to 0.20 g, level 2 to 0.35 g. The Code says "measured horizontally" and gives no
  axes.
- **The turn itself gives 0.18 to 0.19 g in the earth axes** (12.9 m/s times 8 deg/s) and 0.01 to
  0.03 g on the deck, because the boat banks. So in a turn a level of 2 can be a change of 0.02 g only.
  Read the deck value there.
- **The end of the model.** The values count until a foil is out of the water, or until the speed is below
  7.7 m/s, the lowest speed of the solve of this run file. After that the loads are outside the model. A hull
  touch after that time has the mark `*`.
- **A value of one step.** An acceleration that is above 0.15 g and more than 2.5 times that of the step
  before and of the step after is not counted; the row gives it. Section 5 says why.
- The Code asks for 100 samples a second. The step of the POC gives 80. A short peak can be too low.

## 3. What the flights show

- **A held control (`hold`) does almost nothing in these flights.** One flap, rake, yaw or engine that stops
  where it is: the boat flies on in each motion, with 0.11 g at most outside the turn. The controller has
  enough with the others. Not flown: a hold and then a change of the setpoint.
- **One engine off.** The boat holds its height, slows down, and is below 7.7 m/s after 16 to 21 s. The
  hull touches 17 to 25 s after the failure in calm water. In the sea a wave can touch it earlier (12.5 s
  with `lqi`). At most 0.13 g without the turn.
- **Both engines off.** Below 7.7 m/s after 6.4 to 6.7 s, hull touch after 7.5 to 8.5 s, with 0.10 to
  0.15 g and nearly no roll.
- **A flap that goes to its low end (less lift) is the fastest.** The hull touches after 0.9 to 1.8 s in
  each flight. With `mpc` the boat rolls by up to 27 deg in the turn and 19 deg straight. The acceleration
  stays in level 2 (0.32 g at most).
- **A flap that goes to its high end** lifts the front foil out of the water after 0.7 to 1.7 s. What
  comes next is outside the model.
- **A yaw that goes to its low end** (port) with `lqi`, straight: 0.37 g and 14 deg of roll in 1.9 s, then
  the foil comes out. This is the only flight above level 2 inside the model. With `mpc` the same failure
  gives 0.23 g, and the hull touches after 11 s.
- **A rake that goes to its high end** with `lqi`: the bow goes down by 11 to 13 deg and the hull touches
  after 2 to 2.6 s. In the turn with the outer (port) rake a foil comes out first, after 1.7 s. With `mpc`
  the effect is much smaller: section 4.
- **The INS gives no samples.** The controller stops and the last commands stay. Straight in calm water the
  boat rolls slowly to 12 deg and touches after 24 s; in the turn after 10 s; in the sea a foil is out
  after 4 s.
- **The INS repeats its last value.** This is worse than no samples: the controller believes it. Hull touch
  after 5 s in calm water and after 1 s in the sea.
- **All radars silent.** The boat goes up, by 0.9 m in 30 s in calm water. In the turn and in the sea a
  foil is out after 4.5 and 7 s. One frozen radar of six: no effect in calm water; in the sea a foil is
  out after 10 s.
- **No controller lands the boat after a failure.** Each landing here is what the boat does alone.

## 4. The table

| Controller | Motion | Failure | Largest horizontal accel., g: earth, deck | Level | Roll change, deg | Pitch change, deg | Height change, m | First hull touch, s after | Leaves the model, s after | State there, or at the end |
|---|---|---|---|---|---|---|---|---|---|---|
| lqi | straight | none | 0.00, 0.00 | 1 | -0.0 to +0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| lqi | straight | engines-off | 0.10, 0.10 | 1 | -0.0 to +0.0 | -0.1 to +0.4 | -0.25 to +0.03 | 8.2* | 6.7 (below 7.7 m/s) | flies, 7.7 m/s, roll +0.0 deg |
| lqi | straight | prop_port-hold | 0.00, 0.00 | 1 | -0.0 to +0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| lqi | straight | prop_port-off | 0.04, 0.06 | 1 | +0.0 to +2.5 | -0.0 to +1.7 | -0.65 to +0.00 | 21.9* | 19.5 (below 7.7 m/s) | flies, 7.7 m/s, roll +2.1 deg |
| lqi | straight | prop_port-high | 0.01, 0.01 | 1 | -0.2 to -0.0 | -0.0 to +0.0 | -0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| lqi | straight | yaw_port-hold | 0.00, 0.00 | 1 | -0.0 to +0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| lqi | straight | yaw_port-low | 0.37, 0.14 | above 2 | -13.7 to -0.0 | -2.3 to +0.0 | -0.01 to +0.30 | 2.0* | 1.9 (foil out) | flies, 13.1 m/s, roll -13.7 deg |
| lqi | straight | yaw_port-high | 0.07, 0.05 | 1 | +0.0 to +2.2 | -0.4 to +1.6 | -0.56 to +0.03 | 25.3* | 22.4 (below 7.7 m/s) | flies, 7.7 m/s, roll +0.9 deg |
| lqi | straight | flap_port-hold | 0.00, 0.00 | 1 | -0.0 to +0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| lqi | straight | flap_port-low | 0.11, 0.09 | 1 | -7.3 to -0.0 | -3.5 to +0.8 | -1.42 to -0.00 | 1.2 | no | on the hulls, 12.8 m/s, roll -5.6 deg |
| lqi | straight | flap_port-high | 0.12, 0.10 | 1 | +0.0 to +4.4 | -0.0 to +1.9 | +0.00 to +0.49 | 11.3* | 1.2 (foil out) | flies, 12.1 m/s, roll +4.4 deg |
| lqi | straight | rake_port-hold | 0.00, 0.00 | 1 | -0.0 to +0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +0.0 deg |
| lqi | straight | rake_port-low | 0.02, 0.04 | 1 | -0.6 to -0.0 | +0.0 to +2.2 | -0.21 to -0.00 | none | no | flies, 12.9 m/s, roll -0.2 deg |
| lqi | straight | rake_port-high | 0.14, 0.23 | 2 | +0.0 to +4.9 | -11.7 to -0.0 | -0.29 to +0.82 | 2.6 | no | on the hulls, 11.6 m/s, roll +2.1 deg |
| lqi | turn | none | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | engines-off | 0.20, 0.09 | 1 | -4.4 to -0.0 | -0.1 to +0.5 | -0.32 to +0.01 | 7.5* | 6.6 (below 7.7 m/s) | flies, 7.7 m/s, roll +5.7 deg |
| lqi | turn | prop_port-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | prop_stbd-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | prop_port-off | 0.19, 0.06 | 1 | -2.3 to +1.7 | -0.2 to +1.1 | -0.66 to +0.03 | 16.8* | 16.5 (below 7.7 m/s) | flies, 7.7 m/s, roll +7.8 deg |
| lqi | turn | prop_stbd-off | 0.20, 0.06 | 1 | -6.0 to -0.0 | -0.0 to +2.8 | -0.79 to +0.00 | 21.7* | 20.1 (below 7.7 m/s) | flies, 7.7 m/s, roll +4.1 deg |
| lqi | turn | prop_port-high | 0.19, 0.02 | 1 | -0.2 to -0.0 | -0.0 to +0.0 | -0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | prop_stbd-high | 0.19, 0.01 | 1 | -0.1 to +0.1 | -0.1 to +0.0 | -0.00 to +0.01 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | yaw_port-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | yaw_stbd-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | yaw_port-low | 0.19, 0.03 | 1 | -0.7 to -0.0 | -0.2 to +0.0 | -0.00 to +0.01 | none | no | flies, 12.0 m/s, roll +9.6 deg |
| lqi | turn | yaw_stbd-low | 0.20, 0.08 | 2 | -10.7 to -0.0 | -1.6 to +1.9 | -0.61 to +0.12 | 23.6* | 20.6 (below 7.7 m/s) | flies, 7.7 m/s, roll +1.8 deg |
| lqi | turn | yaw_port-high | 0.19, 0.02 | 1 | -0.1 to +0.4 | -0.1 to +0.0 | -0.00 to +0.00 | none | no | flies, 13.0 m/s, roll +10.0 deg |
| lqi | turn | yaw_stbd-high | 0.31, 0.07 | 2 | -0.0 to +3.9 | -0.4 to -0.0 | +0.00 to +0.06 | 1.2* | 0.9 (foil out) | flies, 13.2 m/s, roll +13.9 deg |
| lqi | turn | flap_port-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | flap_stbd-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | -0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | flap_port-low | 0.18, 0.13 | 1 | -11.1 to -0.0 | -4.3 to -0.0 | -1.86 to -0.00 | 1.3 | no | on the hulls, 9.9 m/s, roll +1.0 deg |
| lqi | turn | flap_stbd-low | 0.28, 0.10 | 2 | -0.0 to +5.7 | -2.5 to +0.3 | -0.97 to -0.00 | 0.9 | no | on the hulls, 12.5 m/s, roll +14.5 deg |
| lqi | turn | flap_port-high | 0.25, 0.08 | 2 | -0.0 to +1.9 | -0.0 to +0.3 | +0.00 to +0.12 | none | 0.7 (foil out) | flies, 12.7 m/s, roll +12.0 deg |
| lqi | turn | flap_stbd-high | 0.21, 0.11 | 2 | -5.1 to -0.0 | -0.0 to +1.5 | +0.00 to +0.47 | none | 1.2 (foil out) | flies, 12.2 m/s, roll +5.0 deg |
| lqi | turn | rake_port-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to +0.0 | -0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | rake_stbd-hold | 0.18, 0.01 | 1 | -0.1 to -0.0 | -0.0 to -0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.9 deg |
| lqi | turn | rake_port-low | 0.18, 0.04 | 1 | -0.6 to -0.0 | -0.0 to +1.8 | -0.17 to +0.00 | none | no | flies, 12.9 m/s, roll +10.0 deg |
| lqi | turn | rake_stbd-low | 0.20, 0.02 | 1 | -0.0 to +0.7 | -0.0 to +1.5 | -0.14 to +0.00 | none | no | flies, 12.9 m/s, roll +10.2 deg |
| lqi | turn | rake_port-high | 0.22, 0.09 | 2 | -0.0 to +0.6 | -4.8 to -0.0 | +0.00 to +0.47 | 1.8* | 1.7 (foil out) | flies, 12.9 m/s, roll +10.7 deg |
| lqi | turn | rake_stbd-high | 0.18, 0.26 | 2 | -9.5 to -0.0 | -13.0 to -0.0 | -0.52 to +0.86 | 2.3 | no | on the hulls, 10.8 m/s, roll +3.6 deg |
| lqi | sea | none | 0.08, 0.09 | 1 | -2.0 to +2.0 | -4.6 to +3.1 | -0.20 to +0.60 | none | no | flies, 12.8 m/s, roll +0.4 deg |
| lqi | sea | engines-off | 0.12, 0.15 | 1 | -1.6 to +0.5 | -2.8 to +3.2 | -0.19 to +0.51 | 7.6* | 6.5 (below 7.7 m/s) | flies, 7.7 m/s, roll +0.0 deg |
| lqi | sea | prop_port-hold | 0.07, 0.09 | 1 | -2.0 to +1.6 | -4.0 to +3.0 | -0.22 to +0.59 | none | no | flies, 12.8 m/s, roll +0.2 deg |
| lqi | sea | prop_port-off | 0.10, 0.13 | 1 | +0.0 to +3.2 | -5.1 to +3.2 | -0.76 to +0.48 | 12.5 | 19.3 (below 7.7 m/s) | flies, 7.7 m/s, roll +2.3 deg |
| lqi | sea | prop_port-high | 0.06, 0.09 | 1 | -2.1 to +1.3 | -4.4 to +2.8 | -0.18 to +0.60 | none | no | flies, 12.8 m/s, roll +0.3 deg |
| lqi | sea | yaw_port-hold | 0.06, 0.08 | 1 | -2.0 to +1.3 | -3.7 to +3.1 | -0.22 to +0.59 | none | no | flies, 12.8 m/s, roll +0.0 deg |
| lqi | sea | yaw_port-low | 0.15, 0.06 | 1 | -9.7 to +0.3 | -1.0 to +2.9 | -0.20 to +0.55 | 2.2* | 1.8 (foil out) | flies, 12.8 m/s, roll -9.6 deg |
| lqi | sea | yaw_port-high | 0.18, 0.20 | 1 | -1.3 to +1.9 | -7.8 to +3.5 | -1.30 to +0.78 | 6.5 | 17.3 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -0.6 deg |
| lqi | sea | flap_port-hold | 0.08, 0.05 | 1 | -2.6 to +1.3 | -1.8 to +1.7 | -0.41 to +0.13 | none | no | flies, 13.0 m/s, roll -1.0 deg |
| lqi | sea | flap_port-low | 0.23, 0.12 | 2 | -8.0 to +0.2 | -3.3 to +2.4 | -1.81 to +0.03 | 0.9 | no | on the hulls, 12.7 m/s, roll -4.5 deg |
| lqi | sea | flap_port-high | 0.15, 0.11 | 1 | +0.0 to +5.0 | -1.0 to +3.3 | -0.04 to +0.60 | 8.4* | 1.6 (foil out) | flies, 12.0 m/s, roll +5.1 deg |
| lqi | sea | rake_port-hold | 0.06, 0.09 | 1 | -2.0 to +1.4 | -4.3 to +1.9 | -0.11 to +0.56 | none | no | flies, 12.8 m/s, roll +0.3 deg |
| lqi | sea | rake_port-low | 0.07, 0.05 | 1 | -3.9 to +0.5 | -0.9 to +5.6 | -0.25 to +0.22 | none | 1.9 (foil out) | flies, 12.3 m/s, roll -3.8 deg |
| lqi | sea | rake_port-high | 0.17, 0.22 + 1.22 in one step | 2 | -0.9 to +5.1 | -10.9 to +0.0 | -0.56 to +0.67 | 2.0 | no | on the hulls, 12.1 m/s, roll +1.6 deg |
| mpc | straight | none | 0.00, 0.00 | 1 | -0.0 to +0.0 | +0.0 to +0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| mpc | straight | engines-off | 0.11, 0.10 | 1 | -0.0 to +0.0 | -0.2 to +1.8 | -0.35 to +0.01 | 8.5* | 6.6 (below 7.7 m/s) | flies, 7.7 m/s, roll -0.0 deg |
| mpc | straight | prop_port-hold | 0.00, 0.00 | 1 | -0.0 to +0.0 | +0.0 to +0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| mpc | straight | prop_port-off | 0.05, 0.05 | 1 | +0.0 to +1.1 | -0.1 to +4.4 | -0.56 to +0.01 | 23.8* | 20.7 (below 7.7 m/s) | flies, 7.7 m/s, roll +1.1 deg |
| mpc | straight | prop_port-high | 0.01, 0.01 | 1 | -0.4 to -0.0 | -0.1 to +0.0 | -0.00 to +0.01 | none | no | flies, 14.0 m/s, roll -0.2 deg |
| mpc | straight | yaw_port-hold | 0.00, 0.00 | 1 | -0.0 to +0.0 | +0.0 to +0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| mpc | straight | yaw_port-low | 0.23, 0.16 | 2 | -8.7 to -0.0 | -3.2 to +0.1 | -0.87 to +0.18 | 11.3 | 15.7 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -8.1 deg |
| mpc | straight | yaw_port-high | 0.09, 0.13 | 1 | +0.0 to +8.9 | -1.0 to +1.9 | -0.92 to +0.06 | 17.7 | 20.6 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +7.0 deg |
| mpc | straight | flap_port-hold | 0.00, 0.00 | 1 | +0.0 to +0.0 | -0.0 to +0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| mpc | straight | flap_port-low | 0.19, 0.31 | 2 | -19.0 to -0.0 | -2.1 to +2.8 | -1.76 to -0.00 | 1.3 | no | on the hulls, 10.4 m/s, roll -8.6 deg |
| mpc | straight | flap_port-high | 0.18, 0.08 | 1 | +0.0 to +9.5 | -0.0 to +0.6 | +0.00 to +0.31 | 3.2* | 1.2 (foil out) | flies, 12.3 m/s, roll +9.5 deg |
| mpc | straight | rake_port-hold | 0.00, 0.00 | 1 | -0.0 to +0.0 | -0.0 to +0.0 | +0.00 to +0.00 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| mpc | straight | rake_port-low | 0.01, 0.01 | 1 | -0.2 to +0.4 | +0.0 to +0.8 | -0.08 to -0.00 | none | no | flies, 12.7 m/s, roll +0.4 deg |
| mpc | straight | rake_port-high | 0.02, 0.05 | 1 | -0.9 to +0.2 | -2.5 to -0.0 | +0.00 to +0.33 | none | no | flies, 13.3 m/s, roll -0.9 deg |
| mpc | turn | none | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | engines-off | 0.19, 0.10 | 1 | -3.1 to +0.0 | -0.2 to +1.9 | -0.40 to +0.01 | 7.6* | 6.4 (below 7.7 m/s) | flies, 7.7 m/s, roll +6.3 deg |
| mpc | turn | prop_port-hold | 0.18, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | prop_stbd-hold | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to +0.00 | none | no | flies, 13.0 m/s, roll +9.6 deg |
| mpc | turn | prop_port-off | 0.19, 0.05 | 1 | -5.6 to +0.5 | -0.1 to +4.4 | -0.62 to +0.01 | 18.3* | 15.9 (below 7.7 m/s) | flies, 7.7 m/s, roll +4.0 deg |
| mpc | turn | prop_stbd-off | 0.19, 0.05 | 1 | -9.7 to +0.0 | -0.1 to +4.4 | -0.62 to +0.00 | 24.5* | 21.4 (below 7.7 m/s) | flies, 7.7 m/s, roll +0.2 deg |
| mpc | turn | prop_port-high | 0.20, 0.02 | 1 | -0.1 to +0.9 | -0.1 to +0.0 | -0.01 to +0.01 | none | no | flies, 13.8 m/s, roll +10.4 deg |
| mpc | turn | prop_stbd-high | 0.20, 0.03 | 2 | +0.0 to +1.6 | -0.1 to +0.0 | -0.00 to +0.02 | none | no | flies, 14.2 m/s, roll +11.1 deg |
| mpc | turn | yaw_port-hold | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | yaw_stbd-hold | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to +0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | yaw_port-low | 0.19, 0.15 | 1 | -9.6 to +0.2 | -2.1 to +2.3 | -0.74 to +0.11 | 26.9 | no | on the hulls, 8.4 m/s, roll +7.5 deg |
| mpc | turn | yaw_stbd-low | 0.20, 0.18 | 2 | -9.5 to +0.0 | -1.7 to +0.6 | -0.98 to +0.10 | 12.5 | 14.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +7.4 deg |
| mpc | turn | yaw_port-high | 0.19, 0.03 | 1 | +0.0 to +1.2 | -0.1 to -0.0 | -0.00 to +0.01 | none | no | flies, 12.7 m/s, roll +10.5 deg |
| mpc | turn | yaw_stbd-high | 0.32, 0.07 | 2 | +0.0 to +4.6 | -0.6 to -0.0 | +0.00 to +0.09 | 1.3* | 0.9 (foil out) | flies, 13.2 m/s, roll +14.1 deg |
| mpc | turn | flap_port-hold | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | flap_stbd-hold | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | flap_port-low | 0.18, 0.32 | 2 | -27.2 to +0.0 | -1.3 to +2.6 | -1.73 to -0.00 | 1.8 | no | on the hulls, 10.4 m/s, roll -16.0 deg |
| mpc | turn | flap_stbd-low | 0.32, 0.04 | 2 | +0.0 to +8.6 | -1.3 to +0.0 | -0.12 to -0.00 | 0.9 | 1.1 (foil out) | on the hulls, 13.1 m/s, roll +18.0 deg |
| mpc | turn | flap_port-high | 0.24, 0.06 | 2 | +0.0 to +2.8 | -0.0 to +0.3 | +0.00 to +0.11 | 11.8* | 0.7 (foil out) | flies, 12.7 m/s, roll +12.3 deg |
| mpc | turn | flap_stbd-high | 0.20, 0.08 | 2 | -15.5 to +0.0 | -0.1 to +0.7 | +0.00 to +0.60 | none | 1.7 (foil out) | flies, 11.8 m/s, roll -6.0 deg |
| mpc | turn | rake_port-hold | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | rake_stbd-hold | 0.19, 0.02 | 1 | +0.0 to +0.1 | -0.0 to -0.0 | -0.00 to -0.00 | none | no | flies, 12.9 m/s, roll +9.5 deg |
| mpc | turn | rake_port-low | 0.18, 0.02 | 1 | -0.1 to +0.8 | -0.0 to +0.9 | -0.10 to -0.00 | none | no | flies, 12.7 m/s, roll +10.2 deg |
| mpc | turn | rake_stbd-low | 0.19, 0.03 | 1 | -0.2 to +0.2 | -0.0 to +0.6 | -0.06 to -0.00 | none | no | flies, 12.8 m/s, roll +9.3 deg |
| mpc | turn | rake_port-high | 0.20, 0.08 | 1 | -8.8 to +0.2 | -3.2 to -0.0 | -0.00 to +0.40 | none | no | flies, 13.2 m/s, roll +2.2 deg |
| mpc | turn | rake_stbd-high | 0.18, 0.06 | 1 | -5.6 to +0.0 | -2.9 to -0.0 | -0.00 to +0.37 | none | no | flies, 13.0 m/s, roll +4.7 deg |
| mpc | sea | none | 0.08, 0.09 | 1 | -2.3 to +1.8 | -3.8 to +2.4 | -0.19 to +0.49 | none | no | flies, 12.8 m/s, roll +0.4 deg |
| mpc | sea | engines-off | 0.14, 0.14 | 1 | -2.9 to +2.6 | -3.6 to +2.7 | -0.20 to +0.44 | 7.6* | 6.4 (below 7.7 m/s) | flies, 7.7 m/s, roll +0.3 deg |
| mpc | sea | prop_port-hold | 0.08, 0.09 | 1 | -2.3 to +1.8 | -3.8 to +2.4 | -0.19 to +0.49 | none | no | flies, 12.8 m/s, roll +0.4 deg |
| mpc | sea | prop_port-off | 0.11, 0.12 | 1 | -0.7 to +3.9 | -4.5 to +4.3 | -0.60 to +0.48 | 21.4* | 19.3 (below 7.7 m/s) | flies, 7.7 m/s, roll +2.7 deg |
| mpc | sea | prop_port-high | 0.08, 0.07 | 1 | -2.0 to +2.3 | -3.7 to +2.3 | -0.16 to +0.49 | none | no | flies, 13.9 m/s, roll +0.1 deg |
| mpc | sea | yaw_port-hold | 0.08, 0.09 | 1 | -2.3 to +1.7 | -3.8 to +2.4 | -0.19 to +0.50 | none | no | flies, 12.8 m/s, roll +0.2 deg |
| mpc | sea | yaw_port-low | 0.29, 0.25 | 2 | -4.2 to +2.7 | -8.1 to +1.7 | -1.15 to +0.55 | 7.4 | 16.9 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll -1.0 deg |
| mpc | sea | yaw_port-high | 0.19, 0.19 | 1 | -1.1 to +3.5 | -6.7 to +1.8 | -0.88 to +0.59 | 2.6 | 15.4 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +2.3 deg |
| mpc | sea | flap_port-hold | 0.10, 0.05 | 1 | -4.4 to +3.3 | -2.5 to +1.6 | -0.23 to +0.44 | none | no | flies, 12.9 m/s, roll -1.4 deg |
| mpc | sea | flap_port-low | 0.23, 0.13 | 2 | -18.0 to +0.4 | -2.5 to +0.3 | -0.50 to +0.02 | 1.0 | 2.0 (foil out) | on the hulls, 13.0 m/s, roll -18.0 deg |
| mpc | sea | flap_port-high | 0.14, 0.12 | 1 | +0.0 to +9.4 | -1.2 to +0.5 | -0.00 to +0.69 | 2.2* | 1.6 (foil out) | flies, 12.0 m/s, roll +9.4 deg |
| mpc | sea | rake_port-hold | 0.11, 0.11 | 1 | -2.8 to +2.1 | -4.3 to +2.0 | -0.18 to +0.42 | none | no | flies, 12.9 m/s, roll -0.6 deg |
| mpc | sea | rake_port-low | 0.09, 0.06 | 1 | -3.5 to +2.1 | -2.1 to +4.0 | -0.25 to +0.34 | none | no | flies, 12.4 m/s, roll +1.0 deg |
| mpc | sea | rake_port-high | 0.12, 0.15 | 1 | -2.4 to +3.4 | -6.5 to +0.3 | -0.01 to +0.70 | 16.7 | no | flies, 13.2 m/s, roll -0.3 deg |
| mpc_waves | straight | none | 0.01, 0.01 | 1 | -0.5 to +0.2 | -0.2 to +0.0 | -0.00 to +0.07 | none | no | flies, 12.8 m/s, roll -0.0 deg |
| mpc_waves | straight | imu-silent | 0.11, 0.11 | 1 | +0.0 to +12.3 | -1.3 to +0.0 | -0.69 to +0.12 | 24.3 | no | on the hulls, 12.6 m/s, roll +12.4 deg |
| mpc_waves | straight | imu-frozen | 0.23, 0.19 | 2 | -8.6 to +0.1 | -7.0 to +6.3 | -1.80 to +0.41 | 5.3 | 17.1 (foil out) | on the hulls, 10.6 m/s, roll -8.4 deg |
| mpc_waves | straight | radars-silent | 0.04, 0.03 | 1 | -0.5 to +0.1 | -0.1 to +2.0 | +0.00 to +0.92 | none | no | flies, 10.4 m/s, roll +0.0 deg |
| mpc_waves | straight | radars-frozen | 0.01, 0.01 | 1 | -0.5 to +0.1 | -0.2 to +0.1 | +0.00 to +0.62 | none | no | flies, 12.9 m/s, roll -0.0 deg |
| mpc_waves | straight | radar_bow_port-frozen | 0.01, 0.01 | 1 | -0.5 to +0.2 | -0.2 to +0.0 | -0.01 to +0.08 | none | no | flies, 12.8 m/s, roll -0.0 deg |
| mpc_waves | turn | none | 0.19, 0.03 | 1 | -0.6 to +0.1 | -0.3 to +0.0 | +0.00 to +0.05 | none | no | flies, 12.9 m/s, roll +9.6 deg |
| mpc_waves | turn | imu-silent | 0.23, 0.05 | 2 | +0.0 to +5.6 | -1.3 to +0.0 | -0.56 to +0.06 | 9.7 | no | on the hulls, 12.5 m/s, roll +14.0 deg |
| mpc_waves | turn | imu-frozen | 0.20, 0.04 | 1 | -0.5 to +0.6 | -1.1 to +2.1 | -0.06 to +0.09 | 5.3* | 3.5 (foil out) | flies, 12.6 m/s, roll +9.5 deg |
| mpc_waves | turn | radars-silent | 0.19, 0.02 | 1 | -0.9 to +0.1 | +0.0 to +0.1 | +0.00 to +0.36 | none | 4.5 (foil out) | flies, 12.7 m/s, roll +8.8 deg |
| mpc_waves | turn | radars-frozen | 0.19, 0.02 | 1 | -1.0 to +0.5 | -0.5 to +0.0 | -1.13 to +0.19 | 19.1 | no | on the hulls, 12.7 m/s, roll +8.7 deg |
| mpc_waves | turn | radar_bow_port-frozen | 0.19, 0.03 | 1 | -0.6 to +0.1 | -0.3 to +0.0 | -0.02 to +0.06 | none | no | flies, 12.9 m/s, roll +9.6 deg |
| mpc_waves | sea | none | 0.06, 0.06 | 1 | -0.8 to +1.0 | -1.5 to +0.4 | -0.07 to +0.18 | none | no | flies, 12.8 m/s, roll +0.0 deg |
| mpc_waves | sea | imu-silent | 0.07, 0.06 | 1 | -0.8 to +1.6 | -0.7 to +2.1 | -0.22 to +0.74 | 15.0* | 4.0 (foil out) | flies, 12.3 m/s, roll +1.6 deg |
| mpc_waves | sea | imu-frozen | 0.23, 0.22 | 2 | -4.1 to +3.7 | -5.2 to +0.1 | -2.18 to +0.06 | 1.1 | 24.0 (below 7.7 m/s) | on the hulls, 7.7 m/s, roll +3.7 deg |
| mpc_waves | sea | radars-silent | 0.05, 0.04 | 1 | -1.4 to +1.1 | -2.5 to +1.5 | -0.05 to +0.77 | 11.8* | 7.1 (foil out) | flies, 12.5 m/s, roll -0.1 deg |
| mpc_waves | sea | radars-frozen | 0.08, 0.13 | 1 | -1.0 to +2.8 | -3.9 to +3.8 | -0.04 to +0.77 | 15.8* | 3.7 (foil out) | flies, 12.1 m/s, roll +2.8 deg |
| mpc_waves | sea | radar_bow_port-frozen | 0.05, 0.05 | 1 | -0.6 to +1.5 | -1.8 to +1.1 | -0.03 to +0.40 | none | 10.0 (foil out) | flies, 13.0 m/s, roll -0.3 deg |

## 5. An error of the solver that these flights show

For one step, a strut can get a force that is not real. The plant gives no fault. The part forces of three
flights (flown again, the same values):

| Flight | Part | Force, step before | Force in the step | Result in the step |
|---|---|---|---|---|
| lqi, turn, flap_stbd high, 1.4 s after | front strut port | 0.04 MN | 1.14 MN | 3.9 g |
| lqi, turn, yaw_stbd low, 25.4 s after | rudder port | 0.05 MN | 28.6 MN | speed 6.7 to 45 m/s |
| lqi, sea, rake_port high, 7.9 s after | front strut starboard | 0.04 MN | 2.05 MN | 1.0 g |

In the first two an end of the strut is near the surface: the lower end 5 mm below it, and the top end
25 to 50 mm above it. In the third the boat is on its hulls and the wave hides the distance. The
free-surface design (5.3) measured that a thin ring next to its image gives a force of about 1 / (its
width), so this is a possible cause. **It is not proven.** The first is with a foil out of the water, the
second is below the speed range. **The third is inside the range of the model.** So a landing in a sea can
have such a step also with no failure. Not repaired here.

**Repaired on 2027-01-01. The cause is proven; there were two.** The three steps were flown again with the
flow state kept, and each step was made again with one change at a time.

- Sea and yaw flights: the top end line of the strut was 1.6 to 9 micrometres below the plane. A bound
  segment on that line got the velocity of its own image, which grows as 1 / depth. By hand that pair alone
  gives 2,044 kN and 28,591 kN along the strut; the solver gave 2,047 and 28,538 kN. At 1 mm the false
  force was still 0.33 MN on the rudder.
- Flap flight: with 5 mm of wet strut, the control points of the first chordwise column were out of
  their rings (a bend of the root line). The circulation was 48 m2/s. A direct fp64 solve gives the same
  value, so the solver of the equations was correct.

The rules are in `reference.loads` ("The own image of a strut segment") and `reference.cut` (rule 2), with
the sources and the cost if wrong. The same steps from the same state, and new flights of 40 s:

| Flight | Force in the step, before | after | Largest force of a strut or rudder in the new flight |
|---|---|---|---|
| turn, flap_stbd high | 1,144 kN | 22 kN (the state at the start has the error of the steps before) | 55 kN |
| turn, yaw_stbd low | 28,566 kN | 50 kN | 94 kN |
| sea, rake_port high | 2,053 kN | 40 kN | 52 kN |

Limits: the table of section 4 is not made again. In the turn with the flap high, 30 s after the failure,
the port elevator still has forces that change from step to step (up to 168 kN); in the turn with the yaw low
the rudder force changes between 35 and 90 kN from step to step. Their cause was not examined.

## 6. Limits

- A propeller that is not driven has no drag in the model (about 1.0 kN if it turns freely, against
  10.1 kN of thrust; a blocked one has much more). So the boat slows down too slowly with an engine off.
- `low` and `high` go at the speed of the actuator loop (flap 17.8, rake 5.7, yaw 22.1 deg/s). A valve
  that sticks open can be faster.
- The loss of the hydraulic pressure, which stops six actuators at one time, is not in the FMU.
- The controllers fly from the true state (`lqi`, `mpc`), so they are better than on the boat.
- One sea, one seed, one start time. In the sea the time of the failure in the wave has an effect that was
  not measured.
