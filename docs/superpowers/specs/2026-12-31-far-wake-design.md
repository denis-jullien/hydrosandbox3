# Merged rows of the far wake

Date: 2026-12-31. State: built on the local branch `far-wake` in the free exploration that Denis
gave until 18:00. Not merged.

## Why

The sums over the wake were the largest part of the GPU work of a step: 718 of 1508 us for the
MiniPOC, 1263 of 2733 us for the POC (calm water, kernel times). Of the wake rows 70 of 97
(MiniPOC) and 100 of 133 (POC) are behind the craft, and each sum read each row. Their effect at
the craft is smooth. A slower laptop is a goal, so the work of the GPU counts, not only the time on
the record machine.

## Sources

- `leishman2006` section 10.5, "Acceleration Methods": the induced effects of several far elements
  are put together in one element.
- `willis2006` section 5.2.3: lumping of the far wake.
- `marten2015`, "Vortex concentration": after a set count of revolutions the sheet is lumped. The
  trailing circulation is kept, the shed lines between the lumped rows go away.

No source gives a rule that uses the distance, and no source gives its number. The rule and the
number 0.2 are choices. The measured error sets them (below).

## The rule

The state keeps each wake row. Each step makes a second wake with fewer rows. The right side, the
loads, the free wake nodes and the pods read this second wake. So an error does not collect in the
state.

1. `behind` of a row: the distance along the body x axis from the aftmost trailing edge of the craft
   back to the foremost leading corner of the row.
2. `size` of a row: the largest length of one of its rings.
3. From the newest row aft, a group takes rows while the sum of their sizes is not more than
   `wake_merge * behind` of its first row. A row that is not behind the craft stays alone.
4. A merged ring has the leading corners of its first row and the aft corners of its last row. The
   wake stays closed. Its circulation is the mean of its rows, weighted with the length of their
   rings. Its core radii are those of its first and its last row.

With `wake_merge` 0.2 the sums read 50 of 97 rows (MiniPOC) and 63 of 133 rows (POC).

## The setting

`Solve.wake_merge`, 0 to 1, default 0.2. 0 gives the sums over each row. A saved document with no
field means 0, so an old result keeps its flow id. The default moves the flow id of each new solve.
A captive case has a straight wake of one row and does not read the setting.

## Limits

- The distance is measured along the body x axis. In a turn that brings the wake to the side of the
  craft, `behind` gets smaller, so the rows are merged less.
- A point on a pod can be behind the aftmost trailing edge. The error there is larger than the share
  suggests. The flights below have pods.
- The groups change in steps when the speed changes. The settled loads stay smooth: the elevator
  load is 0.0015 N off a cubic over the speed range (0.0016 N with each row).

## What was tried and is not kept

- Velocity at each second free node only, with linear interpolation between them (`leishman2006`
  section 10.5, after Bagai and Leishman): 5 % less GPU work after the merge, but the MiniPOC
  drifts 3.8 mm in 2 s of calm flight. Dropped.
- A share of 0.4: 60 to 80 us less than 0.2, but 1.1 mm in place of 0.5 mm in the worst flight.

## Results

`docs/validation/step_time.md`, "The far wake".
