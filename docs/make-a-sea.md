# Make a sea

A sea is a table of linear waves. Each wave has an amplitude (half its height), a frequency, a
direction and a phase.
This guide shows how to make a sea, read its report, keep it in a file, make it from a record
file or a climate table, and ask it for the water height and the water velocity at points.
A test (`tests/sea/test_guide_sea.py`) runs each Python block of this page, in order, in one
scope. A block that reads a file writes the file first. The numbers in the files are made up.

Directions: `from_deg` is the compass direction that the waves come from (0 = north, 90 = east).
The height is positive up. Each name has its unit at the end (`_m`, `_s`, `_deg`). In the
table, `toward_rad` (where each wave goes) is reduced to [0, 2 pi).

The sample files of sections 5 and 6 go in a temporary folder:

```python
import tempfile
from pathlib import Path

import hydrosandbox as hs

folder = Path(tempfile.mkdtemp())
```

## 1. A regular sea

One wave, no seed.

```python
regular = hs.Sea.regular(height_m=1.0, period_s=6.0, from_deg=90.0)
print(len(regular), regular.height_m([[0.0, 0.0]], time_s=0.0))
```

## 2. A sea of one system

`hs.WindSea` and `hs.Swell` describe one system each. A sea of more than one component needs a
`seed`. The same seed gives the same sea: the same `digest`.

```python
wind = hs.WindSea(1.2, 5.0, from_deg=60.0)
sea = hs.Sea.of(wind, seed=7)
print(sea.digest == hs.Sea.of(wind, seed=7).digest)
print(sea.describe())
```

`hs.Sea.jonswap` is a short form for a sea of one wind sea. `scaled` gives the same sea with
each amplitude times a factor, for example for a start ramp. `depth_m` is the water depth: it
does not change the waves, but the report uses it.

```python
same = hs.Sea.jonswap(significant_height_m=1.2, peak_period_s=5.0, from_deg=60.0, seed=7)
print(same == sea)
ramp = sea.scaled(0.5)
print(ramp.significant_height_m, ramp.factor)
```

The report says when the sea is steeper than the limit of `dnv2010`, when it is outside the
range of the JONSWAP spectrum, and, for a sea with a `depth_m`, when it is not in deep water.
The sea is made in each case. Read the report. The report of a scaled sea gives the height in
the table and the height at which each system was made.

The spreading has a default `s_max` (`goda1978`, eq. 17): 10 for a wind sea. For a swell the
source gives 25 when it comes from a short to medium distance and 75 when it comes from far
away. The default of a swell is 25. Give `s_max=75` for a swell from far away. `s_max=None`
gives a long-crested system.

## 3. A sea of two systems

```python
swell = hs.Swell(0.6, 9.0, from_deg=120.0)
two = hs.Sea.of(wind, swell, seed=7, note="made-up wind sea and swell")
print(two.significant_height_m)
```

## 4. Save and read a table

The table file has one line for each component. The first lines are the report, as comments.
The sea that you read has the same digest. A relative path is read from the folder of the Python
file that makes the call (from the current folder in an interactive line). `write` and each
reader of this page use this rule. A path with no file is refused with the full path. A call
from a helper module of yours in another folder uses the folder of that helper. A call that you
pass to a library (for example `pool.submit(hs.Sea.read, "x.csv")`) uses the folder of the
library: give an absolute path there. The plain `open()` of Python uses the current folder, so
the blocks below give one absolute path (`folder / ...`) to `open()` and to the reader.

```python
two.write("two.csv")
print(hs.Sea.read("two.csv").digest == two.digest)
```

## 5. A record file

A record is one line of data of a site: a total, a wind sea and swells. `hs.sea.read_puertos`
reads the layout that Puertos del Estado documents. The fields are tab-separated. The reader
looks for the header line: its first field starts with "Fecha" (for example "Fecha (GMT)"). The
null value is -9999.9. A file in another layout is refused.

In the example of that document, a swell has no period. A real SIMAR row can have the same
fault. The block below has such a row: a total, a wind sea and a swell with no period. A sea of
two systems from it is refused, and no period is made up for a swell. A wind sea with no period
takes the peak period of the total when it is the largest system. The report of the sea says so.

```python
T = "\t"
null = "-9999.9"
titles = [
    "Fecha (GMT)", "Altura Signif. del Oleaje(m)", "Periodo Medio(s)", "Periodo de Pico(s)",
    "Direcc. Media de Proced.(0=N,90=E)",
    "Mar de viento: Altura signif. Espectral(m)",
    "Mar de viento: Direcc. Media de Proced.(0=N,90=E)",
    "Mar de fondo 1: Altura signif. Espectral(m)",
    "Mar de fondo 1: Periodo Medio Espectral(s)",
    "Mar de fondo 1: Direcc. Media de Proced.(0=N,90=E)",
    "Mar de fondo 2: Altura signif. Espectral(m)",
    "Mar de fondo 2: Periodo Medio Espectral(s)",
    "Mar de fondo 2: Direcc. Media de Proced.(0=N,90=E)",
]
row = ["2031 02 03 06", "1.00", "3.80", "5.30", "66", "0.95", "61", "0.30", null, "115"]
row += [null, null, null]
with open(folder / "simar.txt", "w", encoding="utf-8") as f:
    f.write("Valor nulo: -9999.9\n" + T.join(titles) + "\n" + T.join(row) + "\n")
(record,) = hs.sea.read_puertos(folder / "simar.txt")
try:
    record.sea(seed=1)
except hs.InvalidDefinition as error:
    print("refused:", str(error).splitlines()[0])
```

There are two ways out. `split=False` makes the sea of the total. `drop_incomplete=True` drops
the system with no period.

```python
print(record.sea(seed=1, split=False).significant_height_m)
print(record.sea(seed=1, drop_incomplete=True).significant_height_m)
```

A buoy file (REDEXT) gives one system, the total. Its measured angular spread gives the
spreading of the system. `hs.sea.read_csv` reads a comma-separated file with your own titles,
or with the titles of Copernicus (`hs.sea.COPERNICUS`).

```python
with open(folder / "own.csv", "w", encoding="utf-8") as f:
    f.write("time,hs_m,tp_s,from_deg\n2031-02-03T04:00:00Z,1.4,6.0,70\n")
(own,) = hs.sea.read_csv(folder / "own.csv")
print(own.sea(seed=2, split=False).describe().systems[0].s_max)
```

## 6. The climate table of a site

A climate table gives the share of the time for each class of height and peak period. Its file
is comma-separated. Each line is one cell: the low and high edge of the height, the low and
high edge of the peak period (`inf` is allowed) and the share in percent. A second file can give
the shares by direction. Its header line is
`hs_low_m,hs_high_m,from_low_deg,from_high_deg,share_percent`. You type the tables of a site
from the report of that site. They stay outside the repository. Data of Puertos del Estado is
not passed on to other persons.

```python
with open(folder / "periods.csv", "w", encoding="utf-8") as f:
    f.write("hs_low_m,hs_high_m,tp_low_s,tp_high_s,share_percent\n")
    f.write("0.0,1.0,2.0,5.0,60.0\n1.0,2.0,4.0,8.0,30.0\n")
climate = hs.sea.Climate.read(folder / "periods.csv", name="made up")
print(climate.total_share, climate.share_of(1.2, 5.0))
print([case.share for case in climate.cases(least_share=0.1)])
```

## 7. Height and velocity at points

The points are north-east pairs in metres. `height_m` gives the water surface height, positive
up. `velocity_ms` gives the water velocity in north-east-down axes at the given depths
(`depth_m`, positive down). The depth is below the calm surface, not below the wave. A depth
below 0 is read as 0.

```python
import numpy as np

points = np.array([[0.0, 0.0], [10.0, 5.0]])
print(sea.height_m(points, time_s=3.0))
print(sea.velocity_ms(points, np.array([0.0, 2.0]), time_s=3.0))
```

## 8. Limits

- A sea is linear and for deep water only. A `depth_m` does not change the waves. The report
  says when part of the energy is not in deep water for that depth.
- A sea that is too steep, or outside the JONSWAP range, is made. The report says so.
- A sea of more than one component needs a seed.
- The same seed gives the same sea on one installation. On another machine or another NumPy
  build the last bit of a number can differ, and then the digest differs. A saved table
  (`sea.write`) is the same everywhere.
- The spreading defaults are of `goda1978` (eq. 17): `s_max` 10 for a wind sea, 25 for a swell
  (75 for a swell from far away). The sources have no measured spreading of the Mediterranean.
- No engine reads a sea yet. A flight in a sea is the next step of the work.
