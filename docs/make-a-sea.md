# Make a sea

A sea is a table of linear waves. Each wave has an amplitude (half its height), a frequency, a
direction and a phase.
This guide shows how to make a sea, read its report, keep it in a file, make it from a record
file or a climate table, ask it for the water height and the water velocity at points, and run
a prescribed march and a free flight of a craft in it.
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

## 8. A march in a sea

In this section and the next, "design" is the sea design
(`docs/superpowers/specs/2026-12-11-sea-design.md`).

`hs.Prescribed` takes a sea (`sea=`) and a heading (`heading_deg=`) (design 6.3). A free flight
takes a sea too: `sim.advance(state, command, sea=sea)` (section "A flight in a sea" below). The
march starts at the world origin. Its path comes from its velocity laws. `heading_deg` is the
compass direction of the bow (the body x axis) at the start: 0 is north, 90 is east.
`heading_deg` and `from_deg` turn the same way. At heading 0 the bow points north, so a sea
from 0 degrees comes from ahead: a head sea. At heading 90 the bow points east, and a sea from
0 degrees is a beam sea.

A case with a sea needs the start height of the body origin: `hs.flight.height` in `pose`
(positive up, from calm water). The water velocity of the sea decays with the depth
(`walree1999` eq. 4.23 to 4.25; design 5.1). So the simulator refuses a case with a sea and no
height. This is true for each `free_surface` value (design 6.3). With `free_surface="none"` the
height sets the place of the craft in the sea, so the height changes the loads: the water
velocity of the sea at the foils decays with their depth. For this cause, a case with a sea has
no line that says that the pose has no effect. A flight needs no start height: it starts at the
place of its state (section 9).

At each step the engine adds the water velocity of the sea to the velocity of the water at the
points of the lattice (`walree1999` section 4.3; design 5.2). The wake moves with the water
(`walree1999` section 5.2; design 5.2).

The loads of the host read the sea too, in a march and in a flight (design 5.2). The junctions,
the pods and the strut drag at the waterline add the water velocity of the sea at their points.
The strut drag at the waterline is at the plane of the step; it is there only with a free
surface (`"image"` or `"wave"`) and with section tables (as the junctions and the pods). No
source gives a pod, a junction or the strut drag at the waterline in a sea: the rule is the
definition of a relative velocity. In a flight, the propeller uses the
water velocity of the sea at its hub, along its axis, with the wake fraction of calm water
(`spyrou2006` section 4 takes the wake fraction at its still-water value; design 5.2). The
buoyancy of a flight is the loft volume below the plane of the step, along gravity (design 5.6);
with `free_surface="none"` it is the whole loft volume. A prescribed march has no propeller term
and no buoyancy.

The block below uses the reference boat, the reference engine (`engine="reference"`) and
unbounded water (`free_surface="none"`), so that it runs in a short time and with no GPU. Leave
out `engine` to use the Warp engine (the default).

```python
craft = hs.reference_boat()
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                 free_surface="none", engine="reference")
sim = hs.build(craft, hs.mesh(craft, solve), solve)
small = hs.Sea.of(hs.WindSea(0.3, 2.5, from_deg=0.0), seed=3)
case = hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.015, sea=small, heading_deg=0.0,
                     pose={hs.flight.height: -0.3})  # the body origin 0.3 m below calm water
run = sim.prescribed(case)  # 4 steps of 5 ms
print(run.sea.height_m, run.sea.plane_miss_m)
print(run.health)
```

### The plane of the free surface

`hs.Solve(sea_surface=...)` sets the plane that the sea acts on (design 5.3):

- `"plane"` (the default): at each step the host fits one plane to the sea height at the fit
  points of the lifting parts (least squares). With a free surface (`"image"` or `"wave"`) the
  engine uses this wave plane in place of the calm plane. The water velocity of the sea decays
  with the depth below the wave plane. This rule is a choice of the designer (design 5.3,
  decision D1). When the fit points do not fix a slope (a lone foil), the plane is level in
  that direction.
- `"calm"`: the free surface and the decay stay at the calm plane. This is the base method of
  `walree1999` section 4.5.

With `free_surface="none"` there is no free surface in the model, but the plane of
`sea_surface` still sets the depth of the decay of the water velocity of the sea (the wave
plane with `"plane"`, the calm plane with `"calm"`).

`sea_surface` is a flow setting. So a solve with `"calm"` has another flow id, and its kept
results are made again. At the default it is not in the document of the
solve.

The wave plane has four limits (design 5.3). The plane has the mean slope over the craft, not
the local slope at each foil. Its slopes are far above the slope of less than 1 % that
`walree1999` gives for this approach. No source gives the free-surface condition on a plane that
moves with the sea at a high encounter frequency (head seas). No measured case has a sea
amplitude near the submergence of the foil.

### The record of the sea

`run.sea` is the record of the sea. It is `None` for a case with no sea. It has one value for
each step:

- `height_m`: the sea height at the horizontal place of the body origin, positive up.
- `plane_miss_m`: the largest difference between the sea height and the plane at the fit
  points (design 5.3). With `"calm"` it is the miss of the calm plane.

The fit points are the strip points of the lifting parts, at most 48 (designer: the cost of
the fit on the host). So the miss between two fit points is not in `plane_miss_m`. A kept
result (`hs.Store`) keeps the record.

### A flight in a sea

`out = sim.advance(state, command, sea=sea)` makes one step of a free flight in the sea `sea`
(design 6.3). Each call makes one sea step on the host: the frame of the body at the start of
the step (the position, the attitude and the time of the state) and the plane of `sea_surface`,
fitted at the fit points. The engine, the pods, the junctions, the strut section at the
waterline and the propeller add the water velocity of the sea at their points. The decay depth
of that velocity is the depth below the plane of the step (not less than 0), for each
`free_surface` value. With a free surface (`"image"` or `"wave"`) the plane is also the pose of
the flow step, the clip of the buoyancy volume (the loft volume below the plane, along gravity)
and the place of the strut waterline. With `"none"` the plane gives the decay depth only: the
buoyancy is that of the whole loft volume and there is no strut drag at the waterline. A trim
takes no sea, so the state comes from a trim in calm water.

The block below uses the reference boat and the reference engine with `"none"`, as the march
above, but with a coarse solve of its own: two chordwise rings and four strips on each part,
`dt_s` 0.015 s, a wake of 2 m, no free wake and a wide gate of the step ratio. With the solve of
the march, the trim on the reference engine takes about 140 s; with the coarse solve it takes
about 2.5 s (MEASURED, one run on one machine each). The coarse solve is only for a short block:
its values are not results. With `"none"` the state starts with the body origin at calm water,
and no line says that a foil is above the sea.

```python
coarse = hs.PartMesh(chordwise=2, least_strips=4, max_ring_aspect=20.0)
parts = dict.fromkeys(("front_foil", "front_strut", "elevator", "rudder"), coarse)
solve = hs.Solve(dt_s=0.015, reference_speed_ms=6.0, speed_range_ms=(5.0, 7.0), parts=parts,
                 wake_length_m=2.0, free_wake_m=None, step_ratio_limits=(0.2, 5.0),
                 free_surface="none", engine="reference")
sim = hs.build(craft, hs.mesh(craft, solve), solve)
trim = sim.trim_problem(motion=hs.STRAIGHT).solve({  # a trim in calm water
    hs.flight.speed: 6.0,
    craft.thing("flap_port", hs.Flap).command: 0.0,
    craft.thing("flap_stbd", hs.Flap).command: 0.0,
    craft.thing("yaw", hs.Joint).command: 0.0,
})
state = sim.state(trim)  # the settled flow of the calm trim; K and Ma are measured in calm water
command = sim.command(trim)
push = sim.thrust_of(trim)  # the stand-in for the thrust: the boat has no open-water record
for _ in range(4):  # 4 steps of 15 ms in the sea of the march
    out = sim.advance(state, command, outside=push, sea=small)
    print(out.sea.height_m, out.sea.plane_miss_m, out.health)
```

`out.sea` is the record of the sea step of the call: `out.sea.height_m` and
`out.sea.plane_miss_m` are the two values of `run.sea` above, for one step, as floats. The
record is of the START of the step, at the place of the body before the update. After a step
it is at the time `out.time_s - dt_s`: `out.time_s` and `out[handle]` are of the end of the step,
so a sea height from `out.sea` and a value from `out[handle]` are one step apart. After a step
with a fault (`out.stepped` False, the state as before) it is at the time `out.time_s`.
`out.sea` is `None` for a call with no sea, and for a call that makes no sea step (a state with a
fault, or a value of the command or of `outside` that is not finite). A call with no sea is a step
in calm water: the state keeps no memory of a sea.

With a free surface (`"image"` or `"wave"`), a step with fit points of a foil above the local
sea height and below the plane gets one health line of its step (`out.step`, from 0): the count
of the points and the words of the line of a march below (from "fit points are above"). A step
does not get the lines of `sea.describe()`: ask the sea for them (section 9).

### The health lines

The health of a march with a sea has these lines:

- Each line of the report of the sea (`sea.describe()`), with the prefix "sea: ". It comes one
  time, not at each step (design 5.5).
- With a free surface (`"image"` or `"wave"`) only: one line for the steps where fit points are
  above the local sea height and below the plane. Its step words (`README.md`, "The health of a
  result") give the first and the last of these steps, their count when the steps have gaps, and
  the worst step: the step with the largest count of fit points. The text gives that count, for
  example `77 steps from 0 to 199, worst at step 0: 32 fit points are above the local sea height
  and below the plane of the free surface: the plane keeps them in the water (ventilation is not
  modelled, stage 8)`. The plane keeps these points in the water. In head seas, ventilation
  "occurs when the wave amplitude equals or exceeds the foil submergence" (`walree1999` section
  4.3; design 5.5). A march has no ventilation, so after this line the loads are outside the
  model. A flight has ventilation only with `Solve.ventilation="on"` (the default is `"off"`).
  Its angles have the water velocity of the sea, but its air paths read the plane and not the local
  sea, so the loads are outside the model there too, and the line has no words in parentheses. A
  wave also disturbs the start: it was measured 2 to 7 degrees earlier, and this is not in the
  model (read `stay_ratio` of `outputs.ventilation`). The line counts the fit points only (designer: the cost of
  the check on the host), and only the fit points of the lifting parts that are not struts
  (designer: a strut that cuts the surface always has a strip near the waterline between the sea
  and the plane; the source speaks of the foil submergence). This is the one line that reads the local
  sea height. It reads it at the fit points only, and only for a point below the plane. With
  `free_surface="none"` the line is not made (design 6.3: no health line of the surface), so
  with `"none"` no line says that a foil is above the sea.

The other lines of the free surface do not read the local sea height:

- The three lines of the cut at the plane (a lifting foil cuts the surface; a strut cuts the
  surface with no single end in the water; a foil is shallower than 0.25 chord) read the plane
  of the step: the wave plane with `"plane"`, the calm plane with `"calm"`. So with `"calm"`
  "no line" means "below the calm plane", not "in the water". With `"none"` there is no cut,
  and these lines are not made.
- The lines of the strut drag at the waterline (`strut <name>: ...`, with a free surface and
  section tables) are lines of the host. They read the plane of the step and the water velocity
  of the sea at the waterline, not the local sea height.
- The line of the free wake nodes says that the nodes "were above the plane". In a sea it is
  the plane of the step.

### What a case with a sea refuses

- A case takes a gust or a sea, not both. A `heading_deg` that is not 0 with no sea is
  refused.
- `hs.Captive` and `sim.trim_problem` refuse a sea: a sea changes with time, and a captive case
  (a trim) is a steady solve (design 6.3). Use `hs.Prescribed` or `sim.advance`.
- `sim.advance` refuses a `sea` that is not an `hs.Sea`, and, as a march, a sea with more
  components than the engine takes.

```python
try:
    hs.Captive({hs.flight.surge: 6.0}, sea=small)
except hs.InvalidDefinition as error:
    print("refused:", str(error).splitlines()[0])
```

The checks in a sea are on the page `docs/validation/sea.md`: P1 to P3 (a march of a lone
foil), F1 (the MiniPOC held at its calm trim in a sea, four headings) and S2 (the steps of F1
that run again, and the free wake nodes put on the plane). The step time S1 (the basis
`sim.advance`) is on the page `docs/validation/sea_step_time.md`. F2, the two engines in a free
flight in a sea, is the test `tests/validation/test_sea_flight_engines.py`.

## 9. Limits

- A sea is linear and for deep water only. A `depth_m` does not change the waves. The report
  says when part of the energy is not in deep water for that depth.
- A sea that is too steep, or outside the JONSWAP range, is made. The report says so.
- A sea of more than one component needs a seed.
- The same seed gives the same sea on one installation. On another machine or another NumPy
  build the last bit of a number can differ, and then the digest differs. A saved table
  (`sea.write`) is the same everywhere.
- The spreading defaults are of `goda1978` (eq. 17): `s_max` 10 for a wind sea, 25 for a swell
  (75 for a swell from far away). The sources have no measured spreading of the Mediterranean.
- A flight has no start heading and no start height. A state starts at yaw 0 (the bow points
  north) and at the place that `sim.state` gives: the height of the trim with a free surface,
  the body origin at calm water with `"none"`. To fly at another heading to the sea, turn the
  sea (`from_deg`).
- A step of a flight in a sea does not get the lines of `sea.describe()`: ask the sea for them.
  The state keeps no memory of a sea: each call uses the sea of the call.
- `K` and `Ma` of a state are measured in calm water, from the trim (`sim.state`), and they do
  not change in a sea. The flow of a new state is the settled flow of the calm trim. So the
  first steps of a flight in a sea hold a start transient. Its size is not measured. Design 6.4
  gives a start ramp with `sea.scaled(factor)`; there is no default ramp.
- The pressure force of the sea is not computed, on a foil or on a pod (design 5.6, decision
  D3). The buoyancy of a flight is the long-wave part of it (design 5.6).
- The Warp engine takes at most 1024 components of a sea (designer: the default sea of three
  systems has 675 components). The simulator refuses a larger sea before it makes a step. The
  reference engine has no limit.
- Each build of the Warp engine captures the graph of a step with a sea, so the first step with
  a sea makes no capture. The time of that first step was not measured after this change.
  MEASURED on one machine (RTX 5060 Ti, MiniPOC, the kernel cache of Warp full, median of 5
  builds): the build takes 4 to 5 ms more. The cost with an empty kernel
  cache was not measured at the build.
- A step in a sea takes longer than a step in calm water, and a step near the surface can run
  again with a new preconditioner. MEASURED on the same machine (MiniPOC at 6 m/s,
  `free_surface="wave"`, body held at its trim, 3 runs of 1000 calls
  `sim.advance(state, command, sea=sea)`): with no sea the median step is 3.05 ms. With the sea
  of 450 components (a wind sea and a swell) the median step is 3.72 ms, 9 steps run again, the
  largest step is 8.1 ms and the flight is never more than 3.1 ms behind real time: band D1
  (median below 4 ms, no step above 10 ms, never more than 10 ms behind) is met. With the sea of
  675 components (three systems) the median step is 3.94 ms and the largest step 9.3 ms, but
  the flight is up to 11.8 ms behind real time (11.1 to 11.8 ms in the 3 runs): the lag part of
  band D1 is not met. The record page `docs/validation/sea_step_time.md` has each case.
- A captive case and a trim take no sea (design 6.3).
- The wave plane has the four limits of section 8 (design 5.3).
