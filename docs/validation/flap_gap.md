# The effect of an open hinge gap on a flap (2026-12-31)

The section tables are for a smooth, sealed flap. The flaps of the MiniPOC and of the POC have an
open hinge gap (Denis, 2026-12-23). The gap width is not known. This record gives the loss of flap
lift for three gap widths, and the field that takes it: `Flap(lift_effect=k)`.

**The craft files of the boats are not changed: `lift_effect` is 1.0 (a sealed flap) until the gap
width is known.**

## The model

`k` is the lift that the flap gives with the gap, divided by the lift that it gives sealed.
`phillips2004` eq. 1.7.13 has the hinge as a factor on the flap effectiveness in this way, and says
"reduced by 20 percent" for a flap with no seal. In the simulator the lift of a strip is the table
lift at the flap angle `k delta` (`solver.lift_tables`). With `Solve.lift="lattice"` it has no effect.

Not in the model:

- the loss of the lift slope with incidence (1 to 13 % in the runs below; 19 % for the POC at 1 %);
- the larger drag, and the smaller hinge moment;
- a `k` that changes with the flap angle. It is smaller at 8 degrees (but not for the POC at 1 %).

## Published values

`grumman1965` Table 3.3.1.5-I (Toll, accuracy 10 %), flap effect with an open gap divided by that
with a sealed gap: 0.82, 0.86, 0.88 and 0.89 at a flap chord of 15, 20, 25 and 30 %. The table stops
at 30 %. The MiniPOC has about 41 % and the POC about 35 %.

## The runs

2-D RANS on the sections of the two boats (`scripts/rans_section_cases.py`), OpenFOAM v2412,
`simpleFoam`, k-omega SST, fully turbulent, wall-resolved, 70 000 to 82 000 cells. Reynolds number
0.6 million (MiniPOC), 1.0 million (POC), 1.43 million (NACA 0009, flap 30 %).

The shape of the gap has no source. The flap has a round nose about the hinge point. The cove of the
main part is the same curve plus the gap, with sharp lips. The real nose can give another loss.

A value is the mean of the last 200 iterations; the range of the lift coefficient there is below 4e-5.
Four runs do not become steady in 4000 iterations; their value is the mean of the last 2000. The range
of their lift coefficient: MiniPOC 1 % at +8 degrees 0.08, POC 0.5 % at +8 degrees 0.07, POC 1 % at +2
degrees 0.004, POC 1 % at +8 degrees 0.19.

## Results

`k` is the slope of the lift with the flap at incidence 0, open divided by sealed. The lift slope with
incidence is from the runs at -2 and +2 degrees with the flap at 0. The gap is a percentage of the
chord.

| section | gap | k, flap -2 to +2 degrees | k, flap -8 to +8 degrees | lift slope with incidence, open / sealed | hinge moment slope of the flap, per degree |
|---|---|---|---|---|---|
| NACA 0009, 30 % | 0.2 % | 0.951 | - | 0.985 | - |
| NACA 0009, 30 % | 0.5 % | 0.870 | - | 0.959 | - |
| MiniPOC | 0.2 % | 0.980 | 0.946 | 0.990 | -0.0129 (sealed -0.0133) |
| MiniPOC | 0.5 % | 0.885 | 0.726 | 0.944 | -0.0115 |
| MiniPOC | 1.0 % | 0.715 | 0.656 | 0.868 | -0.0094 |
| POC | 0.2 % | 0.947 | 0.885 | 0.985 | -0.0097 (sealed -0.0105) |
| POC | 0.5 % | 0.722 | 0.675 | 0.897 | -0.0084 |
| POC | 1.0 % | 0.492 | 0.618 | 0.809 | -0.0098 |

The NACA 0009 is symmetric, so its slopes are from the runs at +2 degrees only.

Drag coefficient at the flap angles +2, +8 and -8 degrees: MiniPOC sealed 0.0150, 0.0212, 0.0177 and
with 0.5 % 0.0171, 0.0433, 0.0224; POC sealed 0.0135, 0.0202, 0.0125 and with 0.5 % 0.0174, 0.0449,
0.0170. So at a large flap angle an open gap of 0.5 % doubles the drag of the section.

Check against the published table: NACA 0009 with 0.5 % gives a flap effectiveness (flap slope
divided by lift slope) of 0.907 of the sealed one; the table gives 0.89 at 30 %. The table does not
give its gap width.

Mesh check, flap -2 to +2 degrees, 0.5 % gap. MiniPOC: k 0.881 with cells 1.4 times larger, 0.885 (the
table) and 0.877 with cells 0.7 times as large. POC: k 0.725 with cells 1.4 times larger, 0.722 (the
table).

## The effect on the boats

Trim in steady flight with `lift_effect` 1, 0.95, 0.886 and 0.709: the flap of the MiniPOC goes to
-4.2, -4.4, -4.8 and -6.0 degrees (its stop is at -7). The flap of the POC goes from 1.2 to 1.7
degrees. The rake and the shaft speed do not change.

## What to do on the boats

Measure the gap width at the hinge, in mm, and look at the shape of the flap nose. 0.5 % is 0.5 mm on
the MiniPOC (chord 0.10 m) and 4.5 mm on the POC (chord 0.89 m in the middle of the foil).
Then set `lift_effect` in the craft file. With no measurement, the range is 0.5 to 1.

Scripts and runs: `~/claude-scratch/2026-12-31/explore/gapcfd/`.
