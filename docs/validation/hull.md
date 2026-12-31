# The hull contact against measurements and CFD

Date: 2026-12-23; 2026-12-25 for the wave drag, take-off and landing (sections 3, 4, 7.2, 7.3 and 8
to 12); 2026-12-30 for the waves that a hull makes in heave and pitch (section 13). **The tables of
sections 3, 5, 7.3, 7.4, 10 and 11 are from before section 13**, which has the changes. Designs: `docs/superpowers/specs/2026-12-23-hull-contact-design.md` and
`2026-12-25-hull-take-off-landing-design.md`. The model: `hydrosandbox.hull.forces` (one hull, one
step), `hydrosandbox.hull.wave` (the wave drag) and `hydrosandbox.sim.hulls` (a flight). Each
table comes from `scripts/validate_hull.py`, which names its commands. The craft is the MiniPOC:
two hulls at 0.400 m to each side, 55.54 kg, each hull 124.3 l.

## What you can use it for

- **Good:** a hull that touches the water in flight, the floating position, the lift of the hulls
  up to about 6 kt (median error 4 %), the peak load and the depth of a landing (section 14: all but 1 of 25
  measured landings within 20 %).
- **Good:** the drag of the hulls at a Froude number of 0.6 to 1 on the wet length (median error 6 %
  on the MiniPOC, 5 % on the POC). This is the speed range of most of a take-off.
- **Fair:** the drag outside this range. Below 0.6 it is about 16 % high, above 1 about 25 % low.
- **Not good:** a crash that puts the deck in the water (section 11).
- **Fair:** the damping of heave and pitch by the waves of the hulls (section 13): the median error is
  6 to 25 % on a catamaran, and 38 to 70 % for heave before.
- **Not in the model:** the waves of sway, roll and yaw (a floating boat has too little roll damping),
  the measured downward force on a hull that leaves the water, a hull that sinks its deck.
- **One step is not a result** at the first touch. Use the mean over 20 ms.

## 1. The entry of a wedge

The slamming coefficient `F / (rho w^2 z)` of the drop tests of `tveitnes2001` (table 6-1), at a
constant speed, before the water comes to the chines. The value at 60 deg is his CFD. The errors
are against the "Measured" column.

| Deadrise | Measured | No pile-up | HS (`garme2005` factor) | Factor pi/2 |
|---|---|---|---|---|
| 5 deg | 825 | -52 % | +14 % | +19 % |
| 10 deg | 180 | -47 % | +19 % | +30 % |
| 15 deg | 72.1 | -45 % | +20 % | +36 % |
| 30 deg | 12.9 | -40 % | +15 % | +49 % |
| 45 deg | 3.56 | -33 % | +10 % | +65 % |
| 60 deg | 0.818 | -12 % | +25 % | +118 % |

HS uses the pile-up factor of `garme2005` eq. 13 (approved by Denis, 2026-12-23). It gives 10 to
25 % too much. With no factor (FS2) the force is 12 to 52 % too small. The factor needs a deadrise
angle. For a round section HS takes the angle from the keel to the water line: no source.

## 2. The floating position

The hulls alone with the mass of the boat. The mesh value cuts each triangle of the STL at the
water. HS reads its tables.

- Mesh: the body origin 0.13440 m below the water, bow up 1.2579 deg.
- HS against the mesh: +0.016 mm and +0.0022 deg. The limit is 1 mm and 0.05 deg: **pass**.

## 3. The length of the step

**Since 2026-12-31 the loss at the transom has another length. Section 14 has the new values.**

A free contact at 5 ms steps against 0.25 ms, for 8 places of the first touch in a step. The value
is the largest mean over 20 ms of the upward acceleration at the centre of gravity. The last two
columns are the largest errors of the attitude after 0.2 s.

| Down m/s | Trim deg | Forward m/s | Heel deg | Side m/s | Mean of 20 ms, g | Error, mean of 8 | Error, range | Roll error deg | Pitch error deg | Height error mm |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.5 | 0 | 0 | 0 | 0 | 0.220 | -3.8 % | -6.2 to -2.2 % | 0.000 | 0.020 | 0.6 |
| 1 | 0 | 0 | 0 | 0 | 0.645 | -3.0 % | -12.1 to +5.6 % | 0.000 | 0.033 | 0.5 |
| 2 | 0 | 0 | 0 | 0 | 2.582 | -1.0 % | -4.4 to +0.8 % | 0.000 | 0.066 | 1.1 |
| 1 | 3 | 0 | 0 | 0 | 0.621 | +1.9 % | -5.6 to +7.6 % | 0.000 | 0.015 | 0.7 |
| 0.5 | 3 | 6 | 0 | 0 | 0.331 | -0.1 % | -0.9 to +0.6 % | 0.000 | 0.045 | 0.4 |
| 1 | -3 | 6 | 0 | 0 | 0.703 | -2.5 % | -3.4 to -1.0 % | 0.000 | 0.046 | 1.3 |
| 0.5 | 1 | 6 | 8 | 0 | 1.119 | -6.9 % | -7.8 to -6.2 % | 0.070 | 0.017 | 0.6 |
| 0.5 | 2 | 6 | 0 | 1.0 | 0.340 | +0.2 % | -0.6 to +1.1 % | 0.003 | 0.025 | 0.2 |

The limit is 5 %: **not a full pass**. The mean over the 8 places is within 5 % in 7 of 8 cases;
the contact with 8 deg of heel has -6.9 %. One single contact can be 12 % off. The motion after
the contact is much better: 0.07 deg.

At 12.5 ms the error of the MiniPOC goes to -27 %. The hull of the POC is longer: section 7.

## 4. The CFD of the two hulls

Steady loads at a given speed, trim and height, from the Gomboc project of the MiniPOC
(`docs/validation/hull_cfd_minipoc.csv`). 32 cases are POC cases with a Froude scale of 7.5. The
other 22 are a newer matrix; there is no record of its CFD setup. There is no pass value (design
section 7). No constant of HS was fitted on these cases.

| Cases | Count | Median error, lift | Lift (with sign) | Drag (with sign) | Drag (size) | Pitch moment |
|---|---|---|---|---|---|---|
| new | 22 | 4.5 % | -0.4 % | +11 % | 14 % | 17 % |
| scaled | 32 | 7.4 % | +0.5 % | -2 % | 11 % | 32 % |
| C_v 2 and more | 22 | 15.5 % | -15.5 % | -11 % | 13 % | 24 % |
| C_v below 2 | 32 | 4.2 % | +2.4 % | +11 % | 13 % | 27 % |
| Fn (wet length) below 0.6 | 19 | 4.8 % | +4.8 % | +16 % | 20 % | 6 % |
| Fn 0.6 to 1 | 24 | 5.0 % | -0.5 % | +2 % | 6 % | 59 % |
| Fn 1 and more | 11 | 23.7 % | -23.7 % | -27 % | 27 % | 15 % |

- From `C_v` 2 up the lift is 15 % low. This is the speed range of a flight.
- The drag is with the wave drag of section 8. Before it, the median error was -52 % (new), -42 %
  (scaled). At `Fn` 0.6 to 1 it is +2 %: **pass** (limit 15 %). Below 0.6 it is +16 %, size 20 %:
  **not a pass**. Above 1 it is -27 %, with a lift that is 24 % low.
- The error of the pitch moment is large against small moments. It is 25 N m (RMS) in the cases.
- Two sources differ on the slope of the keel (design section 11, step 4). Garme's form gives less
  error of the lift at speed (RMS 56 against 66 N), but it does not keep the momentum. HS keeps
  the form of `faltinsen2005` eq. 9.2.

All 54 cases:

| Set | Speed kt | Trim deg | Point height m | C_v | Lift CFD, N | Lift HS | Drag CFD, N | HS | Pitch moment CFD, N m | HS |
|---|---|---|---|---|---|---|---|---|---|---|
| new | 5.48 | 2.5 | 0.133 | 1.6 | 660 | 675 | 53 | 59 | -18 | -79 |
| new | 3.65 | -2.5 | 0.133 | 1.1 | 582 | 655 | 24 | 23 | 84 | 65 |
| new | 2.00 | 6 | 0.107 | 0.6 | 915 | 913 | 12 | 18 | -188 | -185 |
| new | 2.00 | 6 | 0.207 | 0.6 | 261 | 260 | 6 | 14 | -94 | -97 |
| new | 2.00 | -1 | 0.107 | 0.6 | 864 | 876 | 6 | 14 | 29 | 29 |
| new | 2.00 | -1 | 0.207 | 0.6 | 170 | 166 | 1 | 2 | 27 | 26 |
| new | 8.00 | 6 | 0.107 | 2.4 | 1195 | 955 | 163 | 117 | -164 | -155 |
| new | 8.00 | 6 | 0.207 | 2.4 | 386 | 311 | 53 | 46 | -113 | -109 |
| new | 8.00 | -1 | 0.107 | 2.4 | 842 | 806 | 110 | 97 | 58 | -7 |
| new | 8.00 | -1 | 0.207 | 2.4 | 150 | 87 | 23 | 28 | 46 | 38 |
| new | 2.00 | 0.909091 | 0.198 | 0.6 | 233 | 232 | 3 | 4 | -16 | -18 |
| new | 2.55 | -1 | 0.161 | 0.8 | 457 | 467 | 6 | 7 | 27 | 25 |
| new | 3.09 | -0.363636 | 0.107 | 0.9 | 830 | 870 | 18 | 21 | 4 | 6 |
| new | 3.64 | 2.18182 | 0.143 | 1.1 | 549 | 601 | 26 | 25 | -30 | -64 |
| new | 4.18 | 3.45455 | 0.134 | 1.2 | 620 | 681 | 47 | 46 | -44 | -103 |
| new | 4.73 | 5.36364 | 0.179 | 1.4 | 409 | 407 | 38 | 42 | -86 | -118 |
| new | 5.27 | 1.54545 | 0.170 | 1.6 | 399 | 401 | 26 | 32 | -3 | -42 |
| new | 5.82 | 0.272727 | 0.152 | 1.7 | 507 | 513 | 37 | 42 | 34 | -19 |
| new | 6.36 | 4.72727 | 0.125 | 1.9 | 823 | 776 | 89 | 84 | -89 | -134 |
| new | 6.91 | 6 | 0.207 | 2.0 | 352 | 297 | 44 | 40 | -101 | -107 |
| new | 7.45 | 4.09091 | 0.188 | 2.2 | 404 | 342 | 43 | 43 | -73 | -88 |
| new | 8.00 | 2.81818 | 0.116 | 2.4 | 912 | 810 | 103 | 97 | -44 | -88 |
| scaled | 1.83 | -0 | 0.133 | 0.5 | 661 | 667 | 5 | 10 | -2 | -1 |
| scaled | 5.48 | -0 | 0.133 | 1.6 | 614 | 647 | 50 | 51 | 44 | -13 |
| scaled | 9.13 | -0 | 0.133 | 2.7 | 648 | 605 | 91 | 85 | 4 | -27 |
| scaled | 5.48 | -0 | 0.173 | 1.6 | 352 | 371 | 27 | 29 | 28 | -9 |
| scaled | 7.30 | -0 | 0.173 | 2.2 | 352 | 357 | 40 | 41 | 22 | -14 |
| scaled | 5.48 | -0 | 0.207 | 1.6 | 151 | 159 | 15 | 16 | 17 | -2 |
| scaled | 9.13 | -0 | 0.207 | 2.7 | 158 | 131 | 37 | 33 | 11 | -9 |
| scaled | 7.30 | -0 | 0.240 | 2.2 | 26 | 8 | 10 | 9 | 5 | 8 |
| scaled | 9.13 | -0 | 0.240 | 2.7 | 18 | -4 | 18 | 12 | 3 | 11 |
| scaled | 7.30 | -0 | 0.253 | 2.2 | 3 | 0 | 6 | 4 | -1 | 1 |
| scaled | 9.13 | -0 | 0.253 | 2.7 | -2 | -3 | 10 | 6 | -2 | 2 |
| scaled | 5.48 | -0 | 0.240 | 1.6 | 26 | 18 | 5 | 5 | 5 | 5 |
| scaled | 5.48 | 2.5 | 0.207 | 1.6 | 201 | 197 | 18 | 19 | -33 | -47 |
| scaled | 5.48 | 2.5 | 0.133 | 1.6 | 652 | 675 | 58 | 59 | -22 | -79 |
| scaled | 3.65 | -2.5 | 0.133 | 1.1 | 570 | 655 | 27 | 23 | 84 | 65 |
| scaled | 3.65 | -0 | 0.207 | 1.1 | 141 | 165 | 7 | 8 | 13 | 2 |
| scaled | 9.13 | 2.5 | 0.253 | 2.7 | 15 | -11 | 17 | 6 | -18 | 6 |
| scaled | 7.30 | -2.5 | 0.133 | 2.2 | 594 | 591 | 66 | 68 | 91 | 38 |
| scaled | 3.65 | 2.5 | 0.207 | 1.1 | 174 | 195 | 10 | 11 | -29 | -45 |
| scaled | 3.65 | 2.5 | 0.173 | 1.1 | 355 | 396 | 20 | 18 | -36 | -63 |
| scaled | 3.65 | -0 | 0.133 | 1.1 | 586 | 659 | 30 | 22 | 25 | -5 |
| scaled | 7.30 | -0 | 0.133 | 2.2 | 662 | 630 | 71 | 67 | 28 | -21 |
| scaled | 5.48 | -2.5 | 0.173 | 1.6 | 315 | 356 | 31 | 32 | 90 | 49 |
| scaled | 9.13 | 2.5 | 0.207 | 2.7 | 256 | 195 | 47 | 36 | -62 | -50 |
| scaled | 9.13 | -2.5 | 0.240 | 2.7 | 40 | 19 | 21 | 15 | 15 | 13 |
| scaled | 3.65 | -2.5 | 0.207 | 1.1 | 147 | 168 | 8 | 10 | 51 | 49 |
| scaled | 1.83 | 2.5 | 0.133 | 0.5 | 662 | 679 | 6 | 15 | -69 | -77 |
| scaled | 7.30 | 2.5 | 0.133 | 2.2 | 710 | 673 | 79 | 75 | -36 | -78 |
| scaled | 7.30 | -2.5 | 0.173 | 2.2 | 324 | 328 | 46 | 44 | 85 | 38 |
| scaled | 1.83 | -2.5 | 0.133 | 0.5 | 662 | 671 | 5 | 6 | 68 | 72 |
| scaled | 9.13 | 2.5 | 0.240 | 2.7 | 73 | 48 | 27 | 17 | -45 | -30 |
| scaled | 5.48 | 2.5 | 0.173 | 1.6 | 396 | 397 | 33 | 34 | -32 | -65 |

## 5. The flight

The MiniPOC of `vessels/minipoc/plant.py`: 6 m/s, the lowest point of the hulls 0.067 m above the
water. The controller is an LQR on the linear model of HS with all states known. It is not the FS2
controller. A flight with dry hulls is bit-equal to one with no hulls (60 steps).

| Case | Hulls | Lowest origin, m | At the end | Pitch, deg | Wet steps | Deepest, m | Hull lift / weight, 20 ms |
|---|---|---|---|---|---|---|---|
| push 1000 N, 150 ms | yes | 0.032 | 0.065 | -1.0 to 0.8 | 0 | 0.000 | 0.00 to 0.00 |
| push 1000 N, 150 ms | no | 0.032 | 0.065 | -1.0 to 0.8 | 0 | 0.000 | 0.00 to 0.00 |
| push 2000 N, 150 ms | yes | -0.003 | 0.065 | -1.6 to 1.0 | 25 | 0.026 | -0.59 to 0.32 |
| push 2000 N, 150 ms | no | -0.001 | 0.065 | -2.0 to 1.2 | 0 | 0.000 | 0.00 to 0.00 |
| head sea 0.1 m, 2.0 s | yes | 0.056 | 0.063 | -0.5 to 0.6 | 0 | 0.000 | 0.00 to 0.00 |
| head sea 0.1 m, 2.0 s | no | 0.056 | 0.063 | -0.5 to 0.6 | 0 | 0.000 | 0.00 to 0.00 |
| head sea 0.25 m, 2.5 s | yes | 0.041 | 0.084 | -1.1 to 1.3 | 37 | 0.066 | -0.09 to 0.03 |
| head sea 0.25 m, 2.5 s | no | 0.043 | 0.085 | -0.9 to 1.3 | 0 | 0.000 | 0.00 to 0.00 |

- The downward load of -0.59 of the weight is the water that moves with the hull (about 15 kg)
  when the push ends and the foils lift the boat with 2.5 g.
- In the sea of 0.25 m the crests touch the bow. The flight changes by some millimetres.

## 6. The time of a step

On the laptop (i9-12900H, RTX A2000), median: 9.6 ms with wet or dry hulls in calm water; 11.6 ms
wet and 11.2 ms dry in a sea of 225 components. The hull work runs while the GPU works. **Not
measured:** the limit of 4 ms on the record machine (Ryzen 9 5900X, RTX 5060 Ti).

## 7. The POC

2026-12-24. Design: `docs/superpowers/specs/2026-12-24-poc-hull-contact-design.md`. Two hulls at
3.029 m to each side, 30 t, each hull 32.95 m3 and 15.04 m long. The laws are those of the MiniPOC.
Commands: `scripts/validate_hull.py float|steps|cfd --vessel poc`.

**What you can use it for:** a hull that touches the water in flight, and what the boat does then.
**Not good:** the first load of a contact with the bow down (18 % too small), and the load of a hull
at 0.2 to 0.5 m of depth (7.2 below).

### 7.1 Floating position and dry flight

- Mesh: the body origin 1.00173 m below the water, bow down 0.0705 deg. The tables: -3.07 mm and
  -0.017 deg. The limit is 5 mm and 0.05 deg: **pass**.
- 60 steps with dry hulls are bit-equal to 60 steps with no hulls, in `plant.py` and in
  `plant_hydraulic.py`. In a push with the hulls 0.27 m deep the hydraulics have no fault.

### 7.2 The RANS cases

66 StarCCM cases of one hull (`hull_cfd_poc.csv`). **They are not a pass test:** the geometry is not
exactly ours, and there is no record of the setup. The table has the 43 cases with a lift of more
than 1 kN. All rows: the command prints them.

| Cases | Count | Median error, lift | Lift (with sign) | Drag (with sign) | Drag (size) | Pitch moment |
|---|---|---|---|---|---|---|
| poc | 43 | 18.3 % | +8.6 % | +4 % | 6 % | no value |
| C_v 2 and more | 21 | 18.3 % | +7.2 % | +2 % | 8 % | no value |
| C_v below 2 | 22 | 17.1 % | +11.3 % | +5 % | 5 % | no value |
| Fn 0.6 to 1 | 37 | 15.1 % | +8.6 % | +5 % | 5 % | no value |
| Fn 1 and more | 6 | 32.9 % | -4.6 % | -22 % | 22 % | no value |

- At 1.0 m of depth the lift is within 8 %. At 0.5 m it is 7 to 60 % high, at 0.2 to 0.4 m from
  73 % low to 97 % high. At 0.1 m and less HS does not have the lift of the CFD at all; it is then
  1.6 kN or less. A small depth has a small load, so a small error of the depth is a large part.
- 32 of the MiniPOC cases of section 4 are also POC runs, at other scale. Where the two sets have
  the same pose they differ by 3 to 9 % where the lift is more than 1 kN, so the data have their own
  spread. The cause is not known.
- The drag is with the wave drag of section 8. Before it, the median error was -53 %. At `Fn` 0.6 to
  1 it is +5 %: **pass** (limit 15 %). At `Fn` 1 and more it is -22 %, at 0.3 m of depth and less.

### 7.3 The length of the step

**Since 2026-12-31 the loss at the transom has another length. Section 14 has the new values.**

Steps of 12.5 ms against 0.5 ms, 0.5 s, the weight carried by the foils. The value is the largest
mean over 50 ms (4 steps). The errors of the last three columns are at the end.

| Down m/s | Trim deg | Forward m/s | Heel deg | Side m/s | Mean of 50 ms, g | Error, mean of 8 | Error, range | Roll error deg | Pitch error deg | Height error mm |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0 | 0 | 0 | 0 | 0.138 | -1.5 % | -2.0 to -1.2 % | 0.000 | 0.006 | 6.6 |
| 2 | 0 | 0 | 0 | 0 | 0.386 | -1.9 % | -2.0 to -1.8 % | 0.000 | 0.006 | 9.2 |
| 0.5 | 0 | 12.86 | 0 | 0 | 0.042 | +1.5 % | +0.2 to +2.9 % | 0.000 | 0.025 | 7.9 |
| 1 | 0 | 12.86 | 0 | 0 | 0.227 | -5.9 % | -6.6 to -5.5 % | 0.000 | 0.041 | 12.1 |
| 2 | 0 | 12.86 | 0 | 0 | 0.420 | -4.7 % | -5.0 to -4.6 % | 0.000 | 0.030 | 12.4 |
| 1 | 2 | 12.86 | 0 | 0 | 0.193 | -4.9 % | -5.3 to -4.5 % | 0.000 | 0.016 | 4.3 |
| 1 | -2 | 12.86 | 0 | 0 | 0.216 | -18.1 % | -23.9 to -8.7 % | 0.000 | 0.079 | 19.0 |
| 0.5 | 0 | 12.86 | 8 | 0 | 0.016 | +8.2 % | +7.4 to +9.0 % | 0.019 | 0.012 | 6.8 |
| 0.5 | 0 | 12.86 | 20 | 0 | 0.030 | +0.5 % | -1.0 to +2.0 % | 0.012 | 0.009 | 6.7 |
| 0.5 | 0 | 12.86 | 20 | 1 | 0.031 | +0.8 % | -0.7 to +2.3 % | 0.011 | 0.009 | 6.8 |
| 1 | 0 | 18 | 0 | 0 | 0.272 | -8.2 % | -9.6 to -7.4 % | 0.000 | 0.065 | 16.2 |
| 1 | 3 | 7.7 | 0 | 0 | 0.180 | -5.9 % | -7.6 to -4.4 % | 0.000 | 0.035 | 1.3 |

11 of the 12 cases are within 8.3 %. **A stated limit:** the contact with the bow down 2 deg is 18 %
too soft, and one single contact 24 %. The motion is still within 19 mm and 0.08 deg.

### 7.4 Flights with the FS2 controller

These flights are from before the wave drag (2026-12-24) and were not made again.

`lqi` of FS2 `d9ceb307`, `vessels/poc/plant_hydraulic.py`, 25 kt, lockstep. All cases fly at the
least height of the controller, with the hull base line 0.6 m above calm water (the height of the
table is that of the controller point, 1.729 m more). Each case flies with hulls and with no hulls.
The push is 500 kN for 0.5 s at the centre of gravity. The turn is 8 deg/s from 15 to 25 s. The sea
is JONSWAP from ahead, 1.0 m and 5 s, with two seeds. These values are chosen; no source.

```sh
FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store> \
  pixi run -e ros python ros/scripts/disturbed_flight.py fly --vessel poc --folder <folder>
```

`--no-hulls` flies the cases with no hull load. Records:
`~/claude-scratch/2026-12-24/poc-loop/a`.

| Case | Span, s | Height, m | Height error, mm rms | Pitch, deg | Roll, deg | Speed, m/s | Hull steps in water | Deepest, mm | Hull lift, 4 steps, weights |
|---|---|---|---|---|---|---|---|---|---|
| push, before | 12 to 15 | 2.329 to 2.329 | 0.1 | -0.11 to -0.06 | 0.00 | 12.81 to 12.85 | 0 of 240 | 0 | 0.00 to 0.00 |
| push, after | 15 to 35 | 1.507 to 2.329 | 151.3 | -1.70 to 5.19 | 0.02 | 12.67 to 13.57 | 57 of 1600 | 235 | -0.19 to 0.32 |
| push, no hulls, before | 12 to 15 | 2.329 to 2.329 | 0.1 | -0.11 to -0.06 | 0.00 | 12.81 to 12.85 | 0 of 240 | 0 | 0.00 to 0.00 |
| push, no hulls, after | 15 to 35 | 1.472 to 2.329 | 164.4 | -2.13 to 4.69 | 0.02 | 12.79 to 13.71 | 0 of 1600 | 0 | 0.00 to 0.00 |
| turn, before | 12 to 15 | 2.329 to 2.329 | 0.1 | -0.11 to -0.06 | 0.00 | 12.81 to 12.85 | 0 of 240 | 0 | 0.00 to 0.00 |
| turn, after | 15 to 35 | 2.320 to 2.339 | 3.0 | -0.90 to 0.20 | 9.95 | 12.83 to 12.95 | 0 of 1600 | 0 | 0.00 to 0.00 |
| turn, no hulls, before | 12 to 15 | 2.329 to 2.329 | 0.1 | -0.11 to -0.06 | 0.00 | 12.81 to 12.85 | 0 of 240 | 0 | 0.00 to 0.00 |
| turn, no hulls, after | 15 to 35 | 2.320 to 2.339 | 3.0 | -0.90 to 0.20 | 9.95 | 12.83 to 12.95 | 0 of 1600 | 0 | 0.00 to 0.00 |
| turn_sea, before | 12 to 15 | 2.302 to 2.481 | 46.8 | -3.31 to -0.79 | 0.45 | 12.71 to 12.89 | 0 of 240 | 0 | 0.00 to 0.00 |
| turn_sea, after | 15 to 35 | 2.147 to 2.443 | 57.9 | -3.17 to 1.87 | 10.76 | 12.61 to 13.11 | 540 of 1600 | 592 | -0.03 to 0.07 |
| turn_sea, no hulls, before | 12 to 15 | 2.302 to 2.481 | 46.8 | -3.31 to -0.79 | 0.45 | 12.71 to 12.89 | 0 of 240 | 0 | 0.00 to 0.00 |
| turn_sea, no hulls, after | 15 to 35 | 2.177 to 2.443 | 54.3 | -3.29 to 1.24 | 10.66 | 12.63 to 13.15 | 0 of 1600 | 0 | 0.00 to 0.00 |
| sea1, flight | 12 to 35 | 2.164 to 2.622 | 80.6 | -3.31 to 2.57 | 1.00 | 12.55 to 13.02 | 35 of 1840 | 99 | -0.01 to 0.01 |
| sea1, no hulls, flight | 12 to 35 | 2.163 to 2.623 | 81.7 | -3.31 to 2.61 | 1.01 | 12.55 to 13.02 | 0 of 1840 | 0 | 0.00 to 0.00 |
| sea2, flight | 12 to 35 | 1.981 to 2.514 | 86.5 | -4.00 to 1.02 | 1.60 | 12.73 to 13.15 | 43 of 1840 | 67 | -0.01 to 0.01 |
| sea2, no hulls, flight | 12 to 35 | 1.975 to 2.470 | 80.4 | -3.52 to 1.18 | 1.65 | 12.74 to 13.14 | 0 of 1840 | 0 | 0.00 to 0.00 |

- **Push:** the hulls go 0.24 m deep and carry up to 0.32 of the weight. The boat is back within
  50 mm after 1.81 s, and after 3.25 s with no hulls.
- **Turn in calm water:** no touch. `lqi` holds 8 deg/s (7.85 flown) for a larger setpoint, so a
  faster turn was not flown.
- **Turn in the sea:** the low hull is up to 0.59 m deep, in 540 of 1600 steps, with 0.07 of the
  weight at most. The boat goes 30 mm lower than with no hulls, and the turn holds.
- **Sea, straight:** the crests touch the hulls in 35 and 43 of 1840 steps, with 0.01 of the weight.
  In seed 2 the height error is larger with hulls (86.5 against 80.4 mm). One small touch changes
  the rest of the flight.
- The flight with 8 deg/s was made six times in all, with and without hulls and beside other
  flights: bit-equal.

### 7.5 The time of a step

On the laptop (i9-12900H, RTX A2000), `plant.py`, median: 14.7 ms with dry hulls and with no hulls.
In a push, the same 50 steps: 13.7 ms with wet hulls and 13.8 ms with no hulls. So the hulls add no
time that can be seen. **The limit of 12.5 ms is not kept on this laptop, with or without hulls.**
**Not measured:** the record machine (Ryzen 9 5900X, RTX 5060 Ti).

## 8. The wave drag

Design: `docs/superpowers/specs/2026-12-25-hull-take-off-landing-design.md`, part A. `wave_drag=True`
of `hs.Hull` adds the thin-ship wave drag of `tuck1987` (Michell's integral). The hull has a hollow
behind its transom, with the length of `godo2024`. The added drag is this wave drag less the steady
pressure drag that the strips already have. It is a level force, so the lift does not change. The
MiniPOC and the POC have it; the board of the SiFly does not.

- **Wigley hull** (`tests/hull/test_wave.py`): within 3 % of the curve of `faltinsen2005` fig. 4.14.
- **A fast ferry** (NTNU FF1, `scripts/validate_hull.py ferry`): the RANS wave drag of its author
  against the integral. The volume of the hull is right to 0.04 %.

| Froude number | Draught / design | RANS, 1e-3 | Wave drag | Error | With the transom term | Error |
|---|---|---|---|---|---|---|
| 0.5 | 1 | 1.341 | 1.308 | -2% | 1.753 | +31% |
| 0.6 | 1 | 0.969 | 1.070 | +10% | 1.379 | +42% |
| 0.7 | 1 | 0.726 | 0.853 | +18% | 1.081 | +49% |
| 0.8 | 1 | 0.585 | 0.698 | +19% | 0.872 | +49% |
| 0.9 | 1 | 0.491 | 0.588 | +20% | 0.726 | +48% |
| 1 | 1 | 0.421 | 0.503 | +19% | 0.614 | +46% |
| 0.9 | 0.75 | 0.332 | 0.324 | -2% | 0.354 | +7% |
| 0.9 | 0.88 | 0.599 | 0.451 | -25% | 0.528 | -12% |
| 0.9 | 1.12 | 0.417 | 0.740 | +77% | 0.961 | +130% |
| 0.9 | 1.25 | 0.701 | 0.916 | +31% | 1.243 | +77% |

At the design draught the wave drag alone is 2 % low to 20 % high. **It is not good away from that
draught:** 25 % low to 77 % high at `Fn` 0.9. The RANS values there go down and up with the draught
(0.599, 0.491, 0.417, 0.701); the cause is not known. The transom term is not in HS: it makes nine
of the ten cases worse.

The wave drag adds 0.08 ms for each hull and step (0.42 against 0.34 ms). `hs hull` makes its tables
in about 5 s for each boat.

## 9. Landings on a fixed trim

**Since 2026-12-31 the loss at the transom has another length. Section 14 has the new values.**

`scripts/validate_hull.py landing`: a prismatic hull with its weight carried comes down on a path at
a fixed trim. The theory is `milwitzky1948`, which its author compared with NACA landing tests.

| Deadrise | Trim | Path angle | Approach parameter | Peak load, HS / theory | Largest draught, HS / theory |
|---|---|---|---|---|---|
| 22.5 | 3 | 1.5 | 1.99 | 0.95 | 1.31 |
| 22.5 | 3 | 6 | 0.49 | 0.99 | 1.16 |
| 22.5 | 6 | 2 | 2.97 | 0.87 | 1.48 |
| 22.5 | 6 | 5 | 1.18 | 0.92 | 1.33 |
| 22.5 | 6 | 14 | 0.41 | 1.04 | 1.13 |
| 22.5 | 12 | 5 | 2.28 | 0.82 | 1.51 |
| 22.5 | 12 | 14 | 0.77 | 0.95 | 1.20 |
| 22.5 | 12 | 45 | 0.16 | 1.05 | 1.20 |
| 22.5 | 15 | 60 | 0.08 | 1.05 | 1.04 |
| 30 | 3 | 1.5 | 1.99 | 0.99 | 1.24 |
| 30 | 3 | 6 | 0.49 | 1.02 | 1.11 |
| 30 | 6 | 2 | 2.97 | 0.91 | 1.40 |
| 30 | 6 | 5 | 1.18 | 0.97 | 1.26 |
| 30 | 6 | 14 | 0.41 | 1.07 | 1.05 |
| 30 | 12 | 5 | 2.28 | 0.89 | 1.44 |
| 30 | 12 | 14 | 0.77 | 1.04 | 1.13 |
| 30 | 12 | 45 | 0.16 | 1.11 | 1.05 |
| 30 | 15 | 60 | 0.08 | 1.11 | 0.89 |
| 40 | 3 | 1.5 | 1.99 | 1.05 | 1.16 |
| 40 | 3 | 6 | 0.49 | 1.06 | 1.05 |
| 40 | 6 | 2 | 2.97 | 0.96 | 1.31 |
| 40 | 6 | 5 | 1.18 | 1.01 | 1.19 |
| 40 | 6 | 14 | 0.41 | 1.09 | 0.99 |
| 40 | 12 | 5 | 2.28 | 0.93 | 1.36 |
| 40 | 12 | 14 | 0.77 | 1.08 | 1.07 |
| 40 | 12 | 45 | 0.16 | 1.15 | 0.90 |
| 40 | 15 | 60 | 0.08 | 1.17 | 0.75 |

- Peak load: median 1.02, 0.82 to 1.17, 27 of 27 within 20 %: **pass**.
- Largest draught: median 1.16, 0.75 to 1.51, 16 of 27 within 20 %: **not a pass**. The flat paths
  with much trim go too deep.
- The cause is the loss of lift near the transom, a factor from steady planing. With no factor the
  draught is 0.89 to 1.01 of the theory and the peak load 1.08 to 1.13 (the cases tried). HS keeps the
  factor: the steady lift of section 4 needs it, and I found no source for its change in a short
  landing.

## 10. From rest to flight and back

`scripts/boat_take_off.py`, with the run files `vessels/minipoc/plant_take_off.py` and
`vessels/poc/plant_take_off.py` (solve `full_band=1`; below 1 m/s, or 2 m/s for the POC, the straight
wake). Records: `~/claude-scratch/2026-12-25/hull-drag/take-off`.

**At rest** (check B1). The full plant with the shafts stopped floats at 0.12659 m below the water and
1.1208 deg bow up (MiniPOC), and at 0.94517 m and 0.2421 deg bow down (POC). It is higher than the
hulls alone (section 2) because the foils and the pods have buoyancy. In 10 s it moves less than
0.01 mm and 0.001 deg. The limit is 5 mm and 0.1 deg: **pass**.

**How a flight goes.** The script holds the shafts, the flaps and the rakes. At the handover speed the
`lqi` of FS2 takes over on the true state. FS2 has no take-off strategy for these boats, and nothing in
FS2 was changed. The fixed commands are chosen, no source:

| Boat | Shafts, rev/s | Flaps, deg | Rakes, deg | Handover, m/s | Sea (JONSWAP from ahead) |
|---|---|---|---|---|---|
| MiniPOC | 50 of 116.7 | -4 | 6 | 4.2 | 0.10 m, 2 s |
| POC | 29.17 (the limit) | 5 | 0 | 9.6 | 0.50 m, 4 s |

**The MiniPOC cannot use its full shaft speed.** At 116.7 rev/s the net thrust is 1.6 to 1.9 of the
weight, below the centre of gravity: the bow goes up and the boat turns over in about 1 s. At 60 rev/s
with the rakes at 0 the pitch goes to 26 deg.

### 10.1 The MiniPOC in calm water (check B2)

| Speed, m/s | Time, s | Hull drag / weight | Hull lift / weight | Pitch, deg | Force left to go faster / weight |
|---|---|---|---|---|---|
| 1 | 0.40 | 0.040 | 0.84 | 6.6 | 0.276 |
| 1.5 | 0.59 | 0.046 | 0.67 | 7.1 | 0.255 |
| 2 | 0.79 | 0.049 | 0.55 | 5.1 | 0.272 |
| 2.5 | 0.98 | 0.045 | 0.49 | 3.7 | 0.233 |
| 3 | 1.25 | 0.042 | 0.38 | 3.1 | 0.168 |
| 3.5 | 1.58 | 0.040 | 0.27 | 1.8 | 0.139 |
| 4 | 2.02 | 0.050 | 0.26 | 0.2 | 0.091 |
| 4.5 | 2.53 | 0.087 | 0.44 | -0.9 | 0.238 |
| 5 | 2.69 | 0.096 | 0.45 | -0.6 | 0.378 |
| 5.5 | 2.84 | 0.104 | 0.34 | -0.5 | 0.270 |
| 6 | 3.11 | 0.105 | 0.18 | -1.1 | 0.126 |

The hull drag has two high places: 0.05 of the weight at 2 m/s, and 0.10 at 5 to 6 m/s because the
controller holds the boat low when it takes over. Each value is a mean of 9 steps.

### 10.2 The POC in calm water (check B2)

| Speed, m/s | Time, s | Hull drag / weight | Hull lift / weight | Pitch, deg | Force left to go faster / weight |
|---|---|---|---|---|---|
| 1 | 1.49 | 0.006 | 0.93 | 1.4 | 0.132 |
| 2 | 2.15 | 0.012 | 0.91 | 1.7 | 0.171 |
| 3 | 2.71 | 0.019 | 0.87 | 1.5 | 0.189 |
| 4 | 3.25 | 0.020 | 0.81 | 1.7 | 0.189 |
| 5 | 3.80 | 0.023 | 0.71 | 1.9 | 0.183 |
| 6 | 4.38 | 0.031 | 0.61 | 1.8 | 0.175 |
| 7 | 4.98 | 0.031 | 0.49 | 2.0 | 0.164 |
| 8 | 5.61 | 0.026 | 0.35 | 2.2 | 0.156 |
| 9 | 6.33 | 0.018 | 0.18 | 2.5 | 0.131 |
| 10 | 7.41 | 0.005 | -0.01 | 2.3 | 0.031 |
| 11 | 9.62 | 0.000 | 0.00 | 1.8 | 0.078 |
| 12 | 10.91 | 0.000 | 0.00 | 1.2 | 0.081 |

The largest hull drag is 0.031 of the weight, at 6 to 7 m/s. The smallest margin with wet hulls is 0.13
of the weight, so the thrust is enough at each speed. The low value at 10 m/s is the controller.

### 10.3 All flights (checks B3 and C2)

`land`: the thrust goes down to 0 in 8 s. `cut`: the thrust stops at once and the controller stays on.
`crash`: the thrust stops and the flaps go to their stop, trailing edge up. The loss of thrust starts at
10 s (MiniPOC) or 25 s (POC).

MiniPOC:

| Case | Handover, s | Last wet step before the end or the loss of thrust, s | Pitch to there, deg | Height in its last 5 s, m |
|---|---|---|---|---|
| calm | 2.31 | 4.36 | -3.1 to 7.5 | 0.108 to 0.109 |
| sea | 2.31 | 15.85 | -4.2 to 7.5 | 0.088 to 0.124 |
| land | 2.31 | 4.36 | -3.1 to 7.5 | 0.070 to 0.109 |
| cut | 2.31 | 4.36 | -3.1 to 7.5 | 0.070 to 0.109 |
| crash | 2.31 | 4.36 | -3.1 to 7.5 | 0.070 to 0.109 |

| Case | First touch, s after | Speed, m/s | Pitch, deg | Up, largest, mean of 4 steps, g | Back, g | Deepest, m | Pitch, deg | Roll, largest, deg | End: speed, height, pitch |
|---|---|---|---|---|---|---|---|---|---|
| land | 5.03 | 4.87 | -4.5 | 0.01 | 0.11 | 0.063 | -6.1 to -2.4 | 0.0 | 2.49, 0.001, -2.4 |
| cut | 1.98 | 3.87 | -5.2 | 0.12 | 0.11 | 0.105 | -6.0 to 1.1 | 0.0 | 0.60, -0.122, 1.1 |
| crash | 0.12 | 5.87 | -4.5 | 0.50 | 0.34 | 0.175 | -5.3 to 1.0 | 0.0 | 0.58, -0.125, 1.0 |

POC:

| Case | Handover, s | Last wet step before the end or the loss of thrust, s | Pitch to there, deg | Height in its last 5 s, m |
|---|---|---|---|---|
| calm | 6.86 | 7.96 | -0.2 to 3.0 | 1.000 to 1.000 |
| sea | 6.71 | 7.98 | -2.0 to 4.9 | 0.944 to 1.050 |
| land | 6.86 | 7.96 | -0.2 to 3.0 | 0.995 to 0.998 |
| cut | 6.86 | 7.96 | -0.2 to 3.0 | 0.995 to 0.998 |
| crash | 6.86 | 7.96 | -0.2 to 3.0 | 0.995 to 0.998 |

| Case | First touch, s after | Speed, m/s | Pitch, deg | Up, largest, mean of 4 steps, g | Back, g | Deepest, m | Pitch, deg | Roll, largest, deg | End: speed, height, pitch |
|---|---|---|---|---|---|---|---|---|---|
| land | 10.83 | 6.86 | 1.2 | 0.24 | 0.09 | 0.880 | -0.0 to 1.5 | 0.0 | 3.10, -0.878, -0.0 |
| cut | 8.05 | 6.91 | 1.1 | 0.24 | 0.10 | 0.913 | -0.1 to 1.5 | 0.0 | 2.52, -0.903, -0.1 |
| crash | 0.83 | 13.08 | -2.2 | 0.48 | 0.15 | 1.117 | -2.3 to 0.6 | 0.0 | 2.96, -0.965, -0.2 |

- Each flight is finite. Each boat takes off in calm water and in the sea, and holds its height.
- The hardest contact of a flight is the crash with the flaps at their stop: 0.50 g (MiniPOC) and
  0.48 g (POC). The foils still carry weight, and the bow goes down 2 to 5 deg only.
- After the loss of thrust each boat goes back to its floating position.

### 10.4 The POC with the limit of its engines (2026-12-30)

Design: `docs/superpowers/specs/2026-12-30-poc-engine-limit-design.md`. Each propeller has the largest
torque of a 6LY440 engine (gear ratio 2.0, efficiency 0.83). The same script, commands and controller as in
10.3. Records: `~/claude-scratch/2026-12-30/poc-engine/fl`.

| Value | Calm, no limit | Calm, engine | Sea 0.5 m, no limit | Sea 0.5 m, engine |
|---|---|---|---|---|
| Handover at 9.6 m/s, s | 6.9 | 14.8 | 6.7 | 14.4 |
| Last wet step of the take-off, s | 8.0 | 16.3 | 8.0 | 15.9 |
| Height 0.95 m, s | 11.2 | 19.1 | 11.4 | 18.7 |
| Speed 12 m/s, s | 11.0 | 26.0 | 10.9 | 25.3 |
| Pitch to 25 s, deg | -0.2 to 3.0 | -0.2 to 1.9 | -1.6 to 3.8 | -1.6 to 3.6 |
| Deepest hull after the handover, m | 0.25 | 0.27 | 0.43 | 0.49 |
| Speed and height at 45 s | 12.86, 1.00 | 12.86, 1.00 | 12.88, 1.00 | 12.88, 0.96 |

The boat takes off in the two cases, in about two times the time. From 18 s to 25 s it flies at 1 m with the
engines at their limit and little thrust left: from 10 to 12 m/s takes 6 s in place of 3.5 s.
The landing (`land`) is the same within 2 mm and 0.01 g. In the `crash` the hulls go 1.087 m deep in place of
1.096 m. The boat starts these two at 11.7 m/s, not 12.9 m/s, because the loss of thrust starts at 25 s.

## 11. A crash with no foils

**Since 2026-12-31 the loss at the transom has another length. Section 14 has the new values.**

`scripts/validate_hull.py crash --vessel minipoc|poc` (check D2): the hulls and the weight alone, at
the speed of flight, down to 15 deg of bow-down trim and 25 deg of heel. There are no foils and no
thrust. The first group is at the step of the flight, the second at a quarter of it. Accelerations are
means of 20 ms (MiniPOC, 1.5 s) and 50 ms (POC, 3 s).

MiniPOC:

| Trim, heel, deg | Down, forward, m/s | Up, back | Pitch, deg | Roll, largest | Deepest, m | End speed, m/s | Up, back | Pitch, deg | Roll, largest | Deepest, m | End speed, m/s | Change of depth, speed, pitch range, % | Table to, m |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2, 0 | 1, 6 | 0.7, 0.2 | 0.6 to 6.3 | 0 | 0.177 | 3.83 | 0.7, 0.2 | 0.4 to 6.2 | 0 | 0.177 | 3.83 | 0, 0, 3 | 0.40 |
| -5, 0 | 1, 6 | 0.9, 0.2 | -5.0 to 7.7 | 0 | 0.197 | 3.92 | 0.9, 0.2 | -5.0 to 7.7 | 0 | 0.198 | 3.92 | 1, 0, 0 | 0.40 |
| -10, 0 | 1.5, 6 | 1.6, 0.2 | -10.0 to 9.4 | 0 | 0.235 | 4.02 | 1.6, 0.2 | -10.0 to 9.2 | 0 | 0.237 | 4.01 | 1, 0, 1 | 0.40 |
| -15, 0 | 1.5, 6 | 2.0, 0.2 | -15.0 to 10.2 | 0 | 0.251 | 4.14 | 2.1, 0.2 | -15.0 to 9.8 | 0 | 0.253 | 4.14 | 1, 0, 2 | 0.40 |
| 2, 25 | 1, 6 | 2.6, 0.3 | 0.2 to 6.4 | 25 | 0.223 | 3.86 | 2.7, 0.3 | 0.0 to 6.3 | 25 | 0.223 | 3.86 | 0, 0, 3 | 0.40 |
| -15, 25 | 1.5, 6 | 3.9, 0.2 | -15.0 to 8.9 | 25 | 0.262 | 3.88 | 3.5, 0.2 | -15.0 to 8.8 | 25 | 0.266 | 3.93 | 1, 1, 1 | 0.40 |

POC:

| Trim, heel, deg | Down, forward, m/s | Up, back | Pitch, deg | Roll, largest | Deepest, m | End speed, m/s | Up, back | Pitch, deg | Roll, largest | Deepest, m | End speed, m/s | Change of depth, speed, pitch range, % | Table to, m |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2, 0 | 1.5, 12.86 | 0.4, 0.2 | -2.6 to 3.4 | 0 | 1.529 | 9.84 | 0.4, 0.2 | -2.8 to 3.3 | 0 | 1.532 | 9.83 | 0, 0, 2 | 2.18 |
| -5, 0 | 1.5, 12.86 | 0.6, 0.2 | -5.0 to 4.9 | 0 | 1.604 | 10.05 | 0.6, 0.2 | -5.0 to 4.8 | 0 | 1.601 | 10.03 | 0, 0, 1 | 2.18 |
| -10, 0 | 2.5, 12.86 | 1.0, 0.2 | -10.0 to 6.7 | 0 | 1.872 | 10.29 | 1.1, 0.1 | -10.0 to 6.6 | 0 | 1.872 | 10.28 | 0, 0, 1 | 2.18 |
| -15, 0 | 2.5, 12.86 | 1.4, 0.1 | -15.0 to 8.3 | 0 | 2.046 | 10.70 | 1.5, 0.1 | -15.0 to 8.2 | 0 | 2.045 | 10.69 | 0, 0, 1 | 2.18 |
| 2, 25 | 1.5, 12.86 | 2.3, 0.2 | -2.6 to 4.0 | 25 | 1.969 | 9.99 | 2.4, 0.2 | -2.8 to 3.9 | 25 | 1.967 | 9.98 | 0, 0, 2 | 2.18 |
| -15, 25 | 2.5, 12.86 | 2.4, 0.1 | -15.0 to 7.5 | 25 | 2.342 | 10.43 | 2.4, 0.1 | -15.0 to 7.5 | 25 | 2.355 | 10.46 | 1, 0, 0 | 2.18 |

- Finite, and the changes of depth, speed and pitch are 3 % at most. The limit is 10 %: **pass**.
- This shows that the model is stable. It does not show that the loads are right: I know no
  measurement or CFD of a crash of these boats.
- With the bow down 15 deg and a heel of 25 deg a hull of the POC goes 2.34 m deep. Its tables end at
  2.18 m, where the hull is fully under water, and keep their last value.

## 12. Limits

- **No deck.** The model has the two hulls only. When a hull is fully under water, the deck between
  them would be in the water too, with a large load. The deck law waits for the geometry of the deck.
- **Thrust near rest.** The propeller curves start at `J` 0.20 (MiniPOC) and 0.50 (POC, 8 m/s at the
  shaft limit). Below that the coefficients keep their end value, so the thrust is probably too small.
- **Limit of the motor.** Since 2026-12-30 the POC has the torque curve of its engines (section 10.4). The
  flights of sections 10.2, 10.3 and 13.4 are from before: there a shaft takes about 700 kW at 8 m/s, and
  the engine gives 270 kW. The MiniPOC has no motor limit: its motor is not known.
- **Not in the model:** spray, green water, the suction on a hull that leaves the water, and the waves
  of a hull on the foils. Section 13 has the waves of one hull on the other in heave and pitch.
- **Time of a step** (check D3): the wave drag adds 0.16 ms to 9.6 ms with two wet hulls, 1.7 %. The
  limit is 5 %: **pass**. Section 5 was made again with the wave drag, with the same results.

## 13. The waves that a hull makes in heave and pitch

Date: 2026-12-30. Design: `docs/superpowers/specs/2026-12-30-hull-radiation-design.md`. Model:
`hydrosandbox.hull.radiation`, for a hull with `wave_drag=True` (MiniPOC, POC). The hull goes through
20 slices of water that keep their waves (`navalhydro1990`, Ohkusu and Faltinsen). The two hulls act on
the same waves. Command: `scripts/validate_hull.py waves`.

**Only the motion makes waves** (Denis, 2026-12-30; no source). The full theory has the part
`speed x slope` too. With it the median lift error of the 54 MiniPOC cases of section 4 goes from 5.6
to 7.8 % (limit 6.6 %), and the drag of one case by 17 %. Without it sections 4 and 7.2 do not change:
the command `cfd` prints the same values.

### 13.1 A half circle at rest (R1)

Heave, against `vugts1968` (`hull_waves_vugts.csv`). x = omega sqrt(B / 2 g).

| x | Added mass, test | No waves | HS | Damping, test | No waves | HS |
|---|---|---|---|---|---|---|
| 0.3 | 1.240 | 1.107 | 1.631 | 0.441 | 0.001 | 0.534 |
| 0.5 | 0.871 | 1.107 | 1.033 | 0.583 | 0.001 | 0.597 |
| 0.6 | 0.754 | 1.107 | 0.881 | 0.572 | 0.002 | 0.573 |
| 0.75 | 0.648 | 1.107 | 0.770 | 0.525 | 0.002 | 0.518 |
| 1.0 | 0.617 | 1.107 | 0.747 | 0.384 | 0.003 | 0.374 |
| 1.25 | 0.702 | 1.107 | 0.808 | 0.247 | 0.004 | 0.236 |
| 1.47 | 0.804 | 1.107 | 0.872 | 0.162 | 0.004 | 0.149 |

- **Damping: pass** from x = 0.5 (8 % at most, limit 10 %). Vugts does not trust his points below that.
- **Added mass: not passed.** It is 8 to 21 % too high from x = 0.5. Most of this is the pile-up of
  the slamming law, which is in the added mass at rest too (1.107 in place of 1.0).

### 13.2 A catamaran with speed (R2)

Forced heave and pitch, against `navalhydro1990` figures 10 to 13 (`hull_waves_catamaran.csv`; hull
lines `hull_waves_catamaran_lines.csv`). The median error at the points that the authors trust, size
(with sign), %.

| Value | Fn | Points | No waves | HS |
|---|---|---|---|---|
| Added mass, heave | 0.5 | 9 | 66 (+66) | 3 (-1) |
| Added mass, heave | 0.89 | 9 | 25 (+25) | 9 (-9) |
| Damping, heave | 0.5 | 6 | 70 (-70) | 6 (+1) |
| Damping, heave | 0.89 | 9 | 38 (-38) | 25 (+25) |
| Inertia, pitch | 0.5 | 9 | 22 (+22) | 13 (+3) |
| Inertia, pitch | 0.89 | 9 | 6 (+6) | 11 (+1) |
| Damping, pitch | 0.5 | 9 | 31 (-31) | 7 (+1) |
| Damping, pitch | 0.89 | 9 | 5 (-2) | 18 (+18) |

All values are within 25 %: pass. The second part of the check, a smaller error than before at each
speed, is **not passed** for pitch at Fn 0.89.

### 13.3 A boat with a push, and the energy (R4)

The hulls alone, no foils. The range of the height in the first and the last sixth of the time:

| Boat | Push down, forward, m/s | Time, s | No waves, mm | HS, mm |
|---|---|---|---|---|
| MiniPOC | 0.3, 0 | 24 | 124 to 21 | 71 to 0.2 |
| POC | 0.6, 0 | 60 | 583 to 191 | 327 to 2.3 |
| MiniPOC | 0.3, 4 | 12 | 74 to 0.2 | 62 to 0.3 |
| POC | 0.3, 6 | 30 | 246 to 4.8 | 147 to 1.6 |

The waves take energy in each case; the POC at 6 m/s gets 0.05 % back for a short time. In the crashes
of section 11 they take 1 to 7 % of the energy at the start. **Pass.**

### 13.4 Landings, crashes and flights (R6, R7)

- **Landings on a fixed trim** (section 9, a trial with the waves of one hull): peak load median 1.02,
  0.82 to 1.18, 27 of 27 within 20 %: **pass**. The draught is as before: up to 51 % too deep.
- **Crash with no foils** (section 11): the hulls go 7 to 15 % less deep and the bow goes up less.
  With 15 deg bow down: MiniPOC 0.229 m in place of 0.251 m, POC 1.79 m in place of 2.05 m, largest
  pitch 6.0 deg in place of 8.3 deg. The largest load changes by about 0.5 g at most.
- **The length of the step** (sections 3, 7.3 and 11): the mean error of the peak load is 8.2 % at most,
  as before. In the crashes the change of the depth is 2 % at most, of the pitch range 5 %.
- **Take-off, landing, loss of thrust and crash with the FS2 controller** (section 10, calm and sea):
  all finite, the same handover, the same depth of the hulls within 2 mm.

| Value | MiniPOC before | HS | POC before | HS |
|---|---|---|---|---|
| Last wet step of the take-off, s | 4.36 | 4.38 | 7.96 | 8.06 |
| Pitch in the take-off, calm, deg | -3.1 to 7.5 | -3.0 to 6.4 | -0.2 to 3.0 | -0.2 to 3.0 |
| Pitch in the take-off, sea, deg | -4.2 to 7.5 | -4.1 to 6.8 | -2.0 to 4.9 | -1.6 to 3.8 |
| Up, crash, g | 0.50 | 0.64 | 0.48 | 0.56 |
| Up, loss of thrust, g | 0.12 | 0.18 | 0.24 | 0.24 |

### 13.5 Time (R8)

Both boats afloat at rest, median of 500 steps: MiniPOC 0.90 to 1.04 ms, POC 0.93 to 1.05 ms. The limit
is 0.3 ms more: **pass**. A dry step does not call the waves.

### 13.6 Limits

- **Choices with no source:** only the motion makes waves; the tables are read at the immersion with no
  pile-up; the waves change the force in both directions at an exit; when the deck goes under water the
  waves keep the section of that moment. With the section under water the waves gave up to 5 % of the
  energy at the start back to the POC in a crash.
- **Numbers:** a finite set of waves can grow in the water inside a section. A lid, a faster decay of
  the short waves and a check of each table entry stop this.
- **No source for a speed between rest and Fn 0.4.**
- **Not done:** the check R3 of the design (the forces on seven segments of a 2 m hull, `sun2012`).

## 14. The loss at the transom with the wet width (2026-12-31)

Design: `docs/superpowers/specs/2026-12-31-hull-transom-loss-design.md`. The length of the loss at the
transom is now `min(0.34 B C_v, 1.36 b)`, with `b` the width of the water line at the transom. Before, it
was `0.34 B C_v` with the full beam `B`. Records: `~/claude-scratch/2026-12-31/transom`.

### 14.1 Measured landings

`scripts/validate_hull.py measured`: 25 landings of a V hull with 22.5 deg of deadrise that `smiley1952`
measured (table II). The trim is fixed and the weight is carried. The three last columns are HS divided by
the test. One landing has no draught in the table. The five drops with no speed are left out.

| Run | Trim | Path angle | Weight, lb | Peak load, HS / test | Draught at the peak | Largest draught |
|---|---|---|---|---|---|---|
| 4 | 3.2 | 7.2 | 1177 | 1.09 | 0.97 | 0.96 |
| 5 | 3.2 | 10.7 | 1177 | 1.16 | 0.96 | 0.92 |
| 6 | 6.3 | 10.4 | 1177 | 1.06 | 0.97 | 0.98 |
| 7 | 9.3 | 4.6 | 1177 | 1.05 | 0.98 | 0.99 |
| 8 | 9.3 | 10.2 | 1177 | 1.02 | 1.00 | 1.03 |
| 9 | 9.3 | 4.9 | 1177 | 0.93 | 0.98 | 1.05 |
| 10 | 12.4 | 6.3 | 1177 | 1.00 | 1.01 | 1.05 |
| 11 | 12.4 | 6.3 | 1177 | 0.98 | 0.96 | 0.99 |
| 12 | 12.4 | 10.6 | 1177 | 1.05 | 0.92 | 0.98 |
| 13 | 12.4 | 12.8 | 1177 | 1.03 | 0.90 | 0.99 |
| 14 | 12.4 | 12.9 | 1177 | 1.03 | 0.95 | 0.99 |
| 15 | 20.5 | 15.4 | 1177 | 1.01 | 1.02 | 1.09 |
| 16 | 30.3 | 25.9 | 1177 | 1.25 | 0.79 | 0.85 |
| 19 | 6.3 | 5.5 | 2369 | 1.05 | 0.94 | 0.90 |
| 20 | 6.3 | 7.6 | 2369 | 1.08 | 0.95 | 0.88 |
| 21 | 6.3 | 10.0 | 2369 | 1.08 | 0.92 | 0.92 |
| 22 | 12.4 | 5.4 | 2369 | 0.95 | 0.99 | 1.02 |
| 23 | 12.4 | 13.7 | 2369 | 0.97 | 0.99 | 0.99 |
| 24 | 15.4 | 10.2 | 2369 | 0.92 | 1.03 | 1.03 |
| 25 | 15.4 | 14.1 | 2369 | 0.99 | 0.99 | 0.99 |
| 26 | 20.5 | 5.4 | 2369 | 0.81 | 1.07 | 1.12 |
| 27 | 20.5 | 7.5 | 2369 | 0.84 | 1.10 | 1.12 |
| 28 | 20.5 | 10.0 | 2369 | 0.90 | 1.09 | 1.08 |
| 29 | 20.5 | 15.0 | 2369 | 0.98 | 1.02 | 1.01 |
| 30 | 30.3 | 14.7 | 2369 | 0.98 | nan | nan |

| Value | Before | HS | |
|---|---|---|---|
| Peak load | 1.01, 22 of 25 within 20 % | 1.01 (0.81 to 1.25), 24 of 25 | **one is out** |
| Draught at the peak | 14 of 24 | 0.98 (0.79 to 1.10), 23 of 24 | **one is out** |
| Largest draught | 1.12 (0.85 to 1.46), 16 of 24 | 0.99 (0.85 to 1.12), 24 of 24 | **pass** |

The factor 1.36 was chosen with these tests in view, so they are not an independent proof of it.

### 14.2 The other checks

| Check | Before | HS |
|---|---|---|
| Theory of section 9, peak load within 20 % | 27 of 27 | 27 of 27, median 1.01: **pass** |
| Theory of section 9, largest draught within 20 % | 16 of 27 | 26 of 27, median 1.01, 0.75 to 1.20: **one is out** |
| Lift against CFD, MiniPOC, `C_v` below 2 / 2 and more | 4.2 / 15.5 % | 4.2 / 14.6 % |
| Lift against CFD, POC, `C_v` below 2 / 2 and more | 17.1 / 18.3 % | 17.1 / 18.3 % |
| Step length, worst mean error of the peak, MiniPOC / POC | -7.6 / 8.2 % | -7.7 / -8.9 %: **not a pass** (limit 5 %) |
| Crash with no foils, deepest, MiniPOC (15 deg bow down) | 0.229 m | 0.213 m |
| Crash with no foils, deepest, POC (15 deg bow down) | 1.79 m | 1.71 m |

"Before" has the waves of section 13. The hulls alone carry the MiniPOC as before up to 4 m/s. At 6 m/s it is
21 mm higher, with -0.7 deg of trim in place of 1.0 deg.

### 14.3 Flights

`scripts/boat_take_off.py`, with the FS2 controller, before and after the change (sections 10.3, 10.4):

| Value | MiniPOC before | HS | POC before | HS |
|---|---|---|---|---|
| Last wet step of the take-off, calm / sea, s | 5.81 / 7.68 | 5.80 / 7.69 | 16.25 / 15.94 | 16.25 / 15.95 |
| Pitch in the take-off, calm and sea, deg | -4.2 to 6.9 | the same | -1.6 to 3.6 | the same |
| Landing, deepest, m | 0.068 | 0.068 | 0.873 | 0.873 |
| Crash, deepest, m | 0.175 | 0.178 | 1.087 | 1.087 |
| Crash, up, largest mean of 4 steps, g | 0.57 | 0.62 | 0.52 | 0.60 |
| Crash, up, largest single step, g | 0.59 | 0.64 | 1.03 | 1.37 |

All 16 flights are finite. The rule is important for a fast, flat landing on the hulls alone. In these
flights the foils carry most of the weight, so only the peak of the crash changes: +10 to +14 %.

**The board of the SiFly** (`sifly.md`, T5 and T6): the towed board has the same positions and drag. The peak
load of a touch changes by 3 % at most. The step error of one touch (1 m/s down, 3 deg bow up, 4.5 m/s) goes from
4.7 to 8.3 %; the worst one goes from 11.6 to 12.1 %.

### 14.4 The error of the step length

Two hull steps in one step were built and tried, and are **not kept**: the worst touch stays at -7.4 %
(MiniPOC) and -8.9 % (POC). The cause is not the hull. It is the body update of the flight step:

- it moves the boat over the step with the velocity at the end of the step;
- it takes the turning-axes term (`w x m v`) at the start of the step.

A trial with the hulls alone takes both at the middle of the step, with one hull step. The value is the
largest mean error of the peak load, from the change of the velocity:

| | Now | Middle of the step |
|---|---|---|
| MiniPOC, 8 touches | -7.7 % | +4.2 % |
| POC, 12 touches | -8.8 % | -3.4 % |

Section 15 has this change, for a step with a wet hull only.

## 15. The body update of a step with a wet hull (2026-12-31)

Design: `docs/superpowers/specs/2026-12-31-mid-step-body-design.md`. In a step with a wet hull the pose moves with
the mean velocity, the turning-axes term is that of the middle of the step (`body.middle_update`), and the weight
of the water is the mean of the start and the end of the step. A dry step has the same bits as before. The hull tables
stay valid. Records: `~/claude-scratch/2026-12-31/midstep`.

### 15.1 Touches with the hulls alone

`scripts/validate_hull.py steps`: the mean error of the peak load of 8 touches, and the error of the height.

| Boat, step | Down m/s, trim deg, forward m/s, heel deg, side m/s | Peak before | Peak | Height before, mm | Height, mm |
|---|---|---|---|---|---|
| MiniPOC, 5 ms | 0.5, 0, 0, 0, 0 | -0.5 % | +0.0 % | 0.4 | 0.9 |
| MiniPOC, 5 ms | 1, 0, 0, 0, 0 | -1.9 % | +0.3 % | 0.9 | 1.0 |
| MiniPOC, 5 ms | 2, 0, 0, 0, 0 | -0.8 % | +2.6 % | 1.9 | 1.7 |
| MiniPOC, 5 ms | 1, 3, 0, 0, 0 | +3.1 % | +5.4 % | 0.4 | 0.9 |
| MiniPOC, 5 ms | 0.5, 3, 6, 0, 0 | +1.1 % | +3.0 % | 0.3 | 0.6 |
| MiniPOC, 5 ms | 1, -3, 6, 0, 0 | -5.0 % | +1.7 % | 3.1 | 2.2 |
| MiniPOC, 5 ms | 0.5, 1, 6, 8, 0 | -7.7 % | -0.2 % | 0.9 | 1.2 |
| MiniPOC, 5 ms | 0.5, 2, 6, 0, 1.0 | +1.8 % | +3.6 % | 0.8 | 1.0 |
| POC, 12.5 ms | 1, 0, 0, 0, 0 | -1.2 % | -0.1 % | 7.1 | 5.3 |
| POC, 12.5 ms | 2, 0, 0, 0, 0 | -1.4 % | +0.4 % | 11.2 | 6.9 |
| POC, 12.5 ms | 0.5, 0, 12.86, 0, 0 | +3.1 % | -0.6 % | 7.9 | 8.8 |
| POC, 12.5 ms | 1, 0, 12.86, 0, 0 | -5.7 % | -1.5 % | 14.3 | 11.7 |
| POC, 12.5 ms | 2, 0, 12.86, 0, 0 | -1.9 % | +1.1 % | 24.5 | 19.5 |
| POC, 12.5 ms | 1, 2, 12.86, 0, 0 | -4.8 % | -1.3 % | 7.9 | 5.6 |
| POC, 12.5 ms | 1, -2, 12.86, 0, 0 | -5.8 % | -4.1 % | 18.5 | 17.6 |
| POC, 12.5 ms | 0.5, 0, 12.86, 8, 0 | +8.2 % | +1.3 % | 6.9 | 7.4 |
| POC, 12.5 ms | 0.5, 0, 12.86, 20, 0 | +0.8 % | +1.7 % | 6.7 | 6.8 |
| POC, 12.5 ms | 0.5, 0, 12.86, 20, 1 | +1.2 % | +1.6 % | 6.7 | 6.8 |
| POC, 12.5 ms | 1, 0, 18, 0, 0 | -8.9 % | -1.9 % | 17.9 | 13.5 |
| POC, 12.5 ms | 1, 3, 7.7, 0, 0 | -6.7 % | -2.3 % | 5.3 | 4.0 |

- MiniPOC: 5.4 % at most, 7 of 8 within 5 %: **one is out**. POC: 4.1 % at most: **pass**.
- SiFly, 9 touches: 5 are better (12.1 to 4.6 %, 9.5 to 0.2 %, 8.3 to 2.6 %, 8.1 to -1.1 %, 4.2 to 3.6 %), 4 are worse:
  -0.1 to -1.7 %, -3.4 to -3.9 %, 7.0 to 11.3 %, and -4.8 to -13.7 % for a flat touch at 0.25 m/s. `sifly.md` T5 has
  the values from before section 14.

### 15.2 Touches with the foils on

From the trim (MiniPOC 6 m/s, POC 25 kt), a hull just above the water, a speed down, the controls held. The error is
against a quarter of the step, which has an error of its own.

| Boat, down m/s | Hull load before | Hull load | Depth before | Depth | Up, all forces, before | Up |
|---|---|---|---|---|---|---|
| MiniPOC, 0.25 | -13 % | -4 % | -26 % | -17 % | +2.8 % | +3.1 % |
| MiniPOC, 0.5 | -19 % | -8 % | -22 % | -13 % | +2.6 % | +2.7 % |
| MiniPOC, 1 | -22 % | -11 % | -21 % | -11 % | +2.6 % | +2.1 % |
| POC, 0.5 | -8 % | -1 % | -13 % | -7 % | +0.2 % | +0.9 % |
| POC, 1 | -11 % | -4 % | -9 % | -5 % | +0.1 % | +0.8 % |
| POC, 2 | -12 % | -4 % | -9 % | -5 % | +0.1 % | +0.6 % |

The hull load is **not** within 5 % on the MiniPOC at 0.5 m/s and more. The upward acceleration is: the foils give
almost all of it.

### 15.3 Other checks

- Free float with no speed, 20 s, swing of the depth in seconds 4 to 6 / 18 to 20, against an eighth of the step:
  POC 95.2 / 5.5 mm (94.1 / 5.3), MiniPOC 3.8 / 0.3 mm (4.2 / 0.3).
- Measured landings, theory, CFD, tow and float: the same values as in section 14.
- Time of a wet step: the hull load 0.18 to 0.20 ms (+0.01 ms), the second body solve +0.02 ms.
- Crash with no foils: deepest 0.216 m (MiniPOC, was 0.213 m) and 1.72 m (POC, was 1.71 m) with 15 deg bow down.

### 15.4 Flights

`scripts/boat_take_off.py` with the FS2 controller, before (section 14) and with the change; 8 flights, all finite.

| Value | MiniPOC before | HS | POC before | HS |
|---|---|---|---|---|
| Last wet step of the take-off, calm / sea, s | 5.80 / 7.69 | 5.79 / 7.67 | 16.25 / 15.95 | 16.25 / 15.95 |
| Landing, deepest, m | 0.068 | 0.068 | 0.873 | 0.874 |
| Crash, deepest, m | 0.178 | 0.178 | 1.087 | 1.087 |
| Crash, up, largest mean of 4 steps, g | 0.62 | 0.64 | 0.60 | 0.60 |
| Crash, up, largest single step, g | 0.64 | 0.66 | 1.37 | 1.37 |

The change has no effect that matters in these flights.
