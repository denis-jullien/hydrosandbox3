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

At 12.5 ms (the step of the POC) the error goes to -27 %. The POC needs smaller steps in contact.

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
