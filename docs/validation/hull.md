# The hull contact against measurements and CFD

Date: 2026-12-23. Design: `docs/superpowers/specs/2026-12-23-hull-contact-design.md`. The model:
`hydrosandbox.hull.forces` (one hull, one step) and `hydrosandbox.sim.hulls` (a flight). Each
table comes from `scripts/validate_hull.py`, which names its commands. The craft is the MiniPOC:
two hulls at 0.400 m to each side, 55.54 kg, each hull 124.3 l.

## What you can use it for

- **Good:** a hull that touches the water in flight, the floating position, the lift of the hulls
  up to about 6 kt (median error 4 %).
- **Not good:** the drag of a boat that sits on its hulls. There is no wave drag, so the drag is
  about half of the CFD.
- **Not in the model:** the waves that a hull makes (a floating boat has too little damping), the
  measured downward force on a hull that leaves the water, a hull that sinks its deck.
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

A free contact at 5 ms steps against 0.25 ms, for 8 places of the first touch in a step. The value
is the largest mean over 20 ms of the upward acceleration at the centre of gravity. The last two
columns are the largest errors of the attitude after 0.2 s.

| Down m/s | Trim deg | Forward m/s | Heel deg | Side m/s | Mean of 20 ms, g | Error, mean of 8 | Error, range | Roll error deg | Pitch error deg |
|---|---|---|---|---|---|---|---|---|---|
| 0.5 | 0 | 0 | 0 | 0 | 0.22 | -3.8 % | -6.2 to -2.2 % | 0.000 | 0.020 |
| 1 | 0 | 0 | 0 | 0 | 0.65 | -3.0 % | -12.1 to +5.6 % | 0.000 | 0.033 |
| 2 | 0 | 0 | 0 | 0 | 2.58 | -1.0 % | -4.4 to +0.8 % | 0.000 | 0.066 |
| 1 | 3 | 0 | 0 | 0 | 0.62 | +1.9 % | -5.6 to +7.6 % | 0.000 | 0.015 |
| 0.5 | 3 | 6 | 0 | 0 | 0.34 | -0.2 % | -0.9 to +0.6 % | 0.000 | 0.045 |
| 1 | -3 | 6 | 0 | 0 | 0.71 | -2.5 % | -3.4 to -0.9 % | 0.000 | 0.045 |
| 0.5 | 1 | 6 | 8 | 0 | 1.12 | -6.9 % | -7.8 to -6.2 % | 0.070 | 0.016 |
| 0.5 | 2 | 6 | 0 | 1.0 | 0.35 | +0.2 % | -0.6 to +1.1 % | 0.003 | 0.025 |

The limit is 5 %: **not a full pass**. The mean over the 8 places is within 5 % in 7 of 8 cases;
the contact with 8 deg of heel has -6.9 %. One single contact can be 12 % off. The motion after
the contact is much better: 0.07 deg.

At 12.5 ms the error of the MiniPOC goes to -27 %. The hull of the POC is longer: section 7.

## 4. The CFD of the two hulls

Steady loads at a given speed, trim and height, from the Gomboc project of the MiniPOC
(`docs/validation/hull_cfd_minipoc.csv`). 32 cases are POC cases with a Froude scale of 7.5. The
other 22 are a newer matrix; there is no record of its CFD setup. There is no pass value (design
section 7). No constant of HS was fitted on these cases.

| Cases | Count | Median error, lift | Pitch moment | Drag (with sign) |
|---|---|---|---|---|
| new | 22 | 4.5 % | 14 % | -52 % |
| scaled | 32 | 7.4 % | 30 % | -42 % |
| C_v 2 and more | 22 | 15.5 % | 25 % | -39 % |
| C_v below 2 | 32 | 4.2 % | 25 % | -49 % |

- From `C_v` 2 up the lift is 15 % low. This is the speed range of a flight.
- The error of the pitch moment is large against small moments. It is 25 N m (RMS) in the cases.
- Two sources differ on the slope of the keel (design section 11, step 4). Garme's form gives less
  error of the lift at speed (RMS 56 against 66 N), but it does not keep the momentum. HS keeps
  the form of `faltinsen2005` eq. 9.2.

All 54 cases:

| Set | Speed kt | Trim deg | CG height m | C_v | Lift CFD, N | Lift HS | Pitch moment CFD, N m | HS | Drag CFD, N | HS |
|---|---|---|---|---|---|---|---|---|---|---|
| new | 5.48 | 2.5 | 0.133 | 1.6 | 660 | 675 | -18 | -72 | 53 | 21 |
| new | 3.65 | -2.5 | 0.133 | 1.1 | 582 | 655 | 84 | 67 | 24 | 11 |
| new | 2.00 | 6 | 0.107 | 0.6 | 915 | 913 | -188 | -183 | 12 | 5 |
| new | 2.00 | 6 | 0.207 | 0.6 | 261 | 260 | -94 | -95 | 6 | 2 |
| new | 2.00 | -1 | 0.107 | 0.6 | 864 | 876 | 29 | 31 | 6 | 4 |
| new | 2.00 | -1 | 0.207 | 0.6 | 170 | 166 | 27 | 26 | 1 | 2 |
| new | 8.00 | 6 | 0.107 | 2.4 | 1195 | 955 | -164 | -145 | 163 | 59 |
| new | 8.00 | 6 | 0.207 | 2.4 | 386 | 311 | -113 | -106 | 53 | 31 |
| new | 8.00 | -1 | 0.107 | 2.4 | 842 | 806 | 58 | 1 | 110 | 51 |
| new | 8.00 | -1 | 0.207 | 2.4 | 150 | 87 | 46 | 39 | 23 | 24 |
| new | 2.00 | 0.909091 | 0.198 | 0.6 | 233 | 232 | -16 | -18 | 3 | 2 |
| new | 2.55 | -1 | 0.161 | 0.8 | 457 | 467 | 27 | 25 | 6 | 4 |
| new | 3.09 | -0.363636 | 0.107 | 0.9 | 830 | 870 | 4 | 8 | 18 | 9 |
| new | 3.64 | 2.18182 | 0.143 | 1.1 | 549 | 601 | -30 | -61 | 26 | 9 |
| new | 4.18 | 3.45455 | 0.134 | 1.2 | 620 | 681 | -44 | -97 | 47 | 13 |
| new | 4.73 | 5.36364 | 0.179 | 1.4 | 409 | 407 | -86 | -112 | 38 | 14 |
| new | 5.27 | 1.54545 | 0.170 | 1.6 | 399 | 401 | -3 | -39 | 26 | 15 |
| new | 5.82 | 0.272727 | 0.152 | 1.7 | 507 | 513 | 34 | -14 | 37 | 20 |
| new | 6.36 | 4.72727 | 0.125 | 1.9 | 823 | 776 | -89 | -124 | 89 | 33 |
| new | 6.91 | 6 | 0.207 | 2.0 | 352 | 297 | -101 | -103 | 44 | 24 |
| new | 7.45 | 4.09091 | 0.188 | 2.2 | 404 | 342 | -73 | -85 | 43 | 27 |
| new | 8.00 | 2.81818 | 0.116 | 2.4 | 912 | 810 | -44 | -79 | 103 | 48 |
| scaled | 1.83 | -0 | 0.133 | 0.5 | 661 | 667 | -2 | -0 | 5 | 3 |
| scaled | 5.48 | -0 | 0.133 | 1.6 | 614 | 647 | 44 | -8 | 50 | 20 |
| scaled | 9.13 | -0 | 0.133 | 2.7 | 648 | 605 | 4 | -22 | 91 | 53 |
| scaled | 5.48 | -0 | 0.173 | 1.6 | 352 | 371 | 28 | -7 | 27 | 15 |
| scaled | 7.30 | -0 | 0.173 | 2.2 | 352 | 357 | 22 | -11 | 40 | 26 |
| scaled | 5.48 | -0 | 0.207 | 1.6 | 151 | 159 | 17 | -1 | 15 | 11 |
| scaled | 9.13 | -0 | 0.207 | 2.7 | 158 | 131 | 11 | -8 | 37 | 29 |
| scaled | 7.30 | -0 | 0.240 | 2.2 | 26 | 8 | 5 | 8 | 10 | 8 |
| scaled | 9.13 | -0 | 0.240 | 2.7 | 18 | -4 | 3 | 11 | 18 | 12 |
| scaled | 7.30 | -0 | 0.253 | 2.2 | 3 | 0 | -1 | 1 | 6 | 4 |
| scaled | 9.13 | -0 | 0.253 | 2.7 | -2 | -3 | -2 | 2 | 10 | 5 |
| scaled | 5.48 | -0 | 0.240 | 1.6 | 26 | 18 | 5 | 5 | 5 | 5 |
| scaled | 5.48 | 2.5 | 0.207 | 1.6 | 201 | 197 | -33 | -46 | 18 | 12 |
| scaled | 5.48 | 2.5 | 0.133 | 1.6 | 652 | 675 | -22 | -72 | 58 | 21 |
| scaled | 3.65 | -2.5 | 0.133 | 1.1 | 570 | 655 | 84 | 67 | 27 | 11 |
| scaled | 3.65 | -0 | 0.207 | 1.1 | 141 | 165 | 13 | 3 | 7 | 5 |
| scaled | 9.13 | 2.5 | 0.253 | 2.7 | 15 | -11 | -18 | 6 | 17 | 7 |
| scaled | 7.30 | -2.5 | 0.133 | 2.2 | 594 | 591 | 91 | 44 | 66 | 39 |
| scaled | 3.65 | 2.5 | 0.207 | 1.1 | 174 | 195 | -29 | -44 | 10 | 6 |
| scaled | 3.65 | 2.5 | 0.173 | 1.1 | 355 | 396 | -36 | -60 | 20 | 8 |
| scaled | 3.65 | -0 | 0.133 | 1.1 | 586 | 659 | 25 | -2 | 30 | 10 |
| scaled | 7.30 | -0 | 0.133 | 2.2 | 662 | 630 | 28 | -15 | 71 | 35 |
| scaled | 5.48 | -2.5 | 0.173 | 1.6 | 315 | 356 | 90 | 52 | 31 | 17 |
| scaled | 9.13 | 2.5 | 0.207 | 2.7 | 256 | 195 | -62 | -48 | 47 | 30 |
| scaled | 9.13 | -2.5 | 0.240 | 2.7 | 40 | 19 | 15 | 13 | 21 | 14 |
| scaled | 3.65 | -2.5 | 0.207 | 1.1 | 147 | 168 | 51 | 50 | 8 | 6 |
| scaled | 1.83 | 2.5 | 0.133 | 0.5 | 662 | 679 | -69 | -75 | 6 | 3 |
| scaled | 7.30 | 2.5 | 0.133 | 2.2 | 710 | 673 | -36 | -71 | 79 | 36 |
| scaled | 7.30 | -2.5 | 0.173 | 2.2 | 324 | 328 | 85 | 41 | 46 | 29 |
| scaled | 1.83 | -2.5 | 0.133 | 0.5 | 662 | 671 | 68 | 73 | 5 | 3 |
| scaled | 9.13 | 2.5 | 0.240 | 2.7 | 73 | 48 | -45 | -30 | 27 | 17 |
| scaled | 5.48 | 2.5 | 0.173 | 1.6 | 396 | 397 | -32 | -61 | 33 | 16 |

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
| head sea 0.25 m, 2.5 s | yes | 0.041 | 0.084 | -1.1 to 1.3 | 37 | 0.066 | -0.09 to 0.02 |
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

| Cases | Count | Median error, lift | Lift (with sign) | Drag (with sign) |
|---|---|---|---|---|
| poc | 43 | 18.2 % | +8.6 % | -53 % |
| C_v 2 and more | 21 | 18.2 % | +7.1 % | -33 % |
| C_v below 2 | 22 | 17.1 % | +11.2 % | -68 % |

- At 1.0 m of depth the lift is within 8 %. At 0.5 m it is 7 to 60 % high, at 0.2 to 0.4 m from
  73 % low to 97 % high. At 0.1 m and less HS does not have the lift of the CFD at all; it is then
  1.6 kN or less. A small depth has a small load, so a small error of the depth is a large part.
- 32 of the MiniPOC cases of section 4 are also POC runs, at other scale. Where the two sets have
  the same pose they differ by 3 to 9 % where the lift is more than 1 kN, so the data have their own
  spread. The cause is not known.
- The drag has the same gap as in section 4: no wave drag.

### 7.3 The length of the step

Steps of 12.5 ms against 0.5 ms, 0.5 s, the weight carried by the foils. The value is the largest
mean over 50 ms (4 steps). The errors of the last three columns are at the end.

| Down m/s | Trim deg | Forward m/s | Heel deg | Side m/s | Mean of 50 ms, g | Error, mean of 8 | Error, range | Roll error deg | Pitch error deg | Height error mm |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0 | 0 | 0 | 0 | 0.138 | -1.5 % | -2.0 to -1.2 % | 0.000 | 0.006 | 6.6 |
| 2 | 0 | 0 | 0 | 0 | 0.386 | -1.9 % | -2.0 to -1.8 % | 0.000 | 0.006 | 9.2 |
| 0.5 | 0 | 12.86 | 0 | 0 | 0.042 | +1.5 % | +0.2 to +2.9 % | 0.000 | 0.025 | 7.9 |
| 1 | 0 | 12.86 | 0 | 0 | 0.227 | -5.9 % | -6.6 to -5.5 % | 0.000 | 0.041 | 12.1 |
| 2 | 0 | 12.86 | 0 | 0 | 0.420 | -4.7 % | -5.0 to -4.6 % | 0.000 | 0.031 | 12.5 |
| 1 | 2 | 12.86 | 0 | 0 | 0.193 | -5.0 % | -5.3 to -4.5 % | 0.000 | 0.016 | 4.3 |
| 1 | -2 | 12.86 | 0 | 0 | 0.218 | -18.4 % | -24.3 to -8.9 % | 0.000 | 0.080 | 19.0 |
| 0.5 | 0 | 12.86 | 8 | 0 | 0.016 | +8.2 % | +7.4 to +9.0 % | 0.019 | 0.012 | 6.8 |
| 0.5 | 0 | 12.86 | 20 | 0 | 0.030 | +0.4 % | -1.1 to +1.9 % | 0.012 | 0.009 | 6.7 |
| 0.5 | 0 | 12.86 | 20 | 1 | 0.031 | +0.8 % | -0.7 to +2.3 % | 0.011 | 0.009 | 6.8 |
| 1 | 0 | 18 | 0 | 0 | 0.272 | -8.3 % | -9.7 to -7.4 % | 0.000 | 0.065 | 16.1 |
| 1 | 3 | 7.7 | 0 | 0 | 0.180 | -5.9 % | -7.6 to -4.4 % | 0.000 | 0.035 | 1.4 |

11 of the 12 cases are within 8.3 %. **A stated limit:** the contact with the bow down 2 deg is 18 %
too soft, and one single contact 24 %. The motion is still within 19 mm and 0.08 deg.

### 7.4 Flights with the FS2 controller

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
