# The body update of a step with a wet hull

Date: 2026-12-31. Status: built (Denis, 2026-12-31), section 7. Records and the trial patch
(`trial.patch`): `~/claude-scratch/2026-12-31/midstep`.

## 1. The question

The peak load of a touch of the hulls has an error of up to -7.7 % (MiniPOC) and -8.9 % (POC) from the length of
the step (`hull.md` sections 14.2 and 14.4). The limit is 5 %. The cause is the body update, not the hull.

## 2. What the step does now, and its source

- The new velocity moves the pose for the whole step. `fossen2011` eq. B.38 and B.39 is the source: forward Euler
  for the velocity, backward Euler for the position. It says that this order is stable for an oscillator with no
  damping. (Design 19.34 has "no source" here. This is the source.)
- The turning-axes term `C(nu) nu` is that of the start of the step.
- The hull load has two parts. The change of the added mass is a mean over the step. The weight of the water, the
  friction and the static pressure are those of the start.

## 3. The proposal

In a step with a wet hull only:

1. The pose moves with `0.5 (nu_n + nu_{n+1})`.
2. The turning-axes term uses the mean momentum and the mean velocity of the step. This needs one more body solve.
3. The weight of the water is the mean of the start and of the predicted end of the step.

A dry step stays as it is, bit for bit.

**Stability.** I calculated the growth of an oscillator of frequency `w` with no damping, for one step `dt`:

| Load | Pose with the new velocity (now) | Pose with the mean velocity |
|---|---|---|
| Of the start of the step (foils, weight of the water now) | 0 | grows, `w^2 dt / 4` |
| Mean of the start and of the predicted end | damped, `w^2 dt / 4` | 0 |

- Thus part 1 is not good for a dry flight, and part 3 must go with part 1.
- In a wet step the load of the foils still gets the growth. The free modes in the records of 19.34 have `w` of about
  1 rad/s: 0.003 1/s at 12.5 ms.

**Sources.** The scheme as a whole has no source in the corpus. `fossen2011` B.46 (Heun) and `lewandowski2004`
section 10.1 have schemes with more than one load for each step, which need more flow solves. The mean over the step is
an inference of HS. Cost if wrong: an error of the first order in the step, as now.

## 4. The trial

**Hulls only** (`validate_hull.py steps`): the largest mean error of the peak load.

| | Now | Parts 1 and 2 | Part 2 only | All three |
|---|---|---|---|---|
| MiniPOC, 8 touches | -7.7 % | +4.6 % | -6.2 % | **+5.4 %** (one touch above 5 %) |
| POC, 12 touches | -8.9 % | -3.8 % | -5.2 % | **-4.1 %** |

**Free float with no speed**, 20 s: the swing of the depth in the last 2 s.

| | Now | Parts 1 and 2 | All three | Step / 8 |
|---|---|---|---|---|
| MiniPOC, mm | 0.3 | 0.5 | 0.3 | 0.3 |
| POC, mm | 5.5 | 7.9 | 5.5 | 5.5 |

**With the foils on**, from the trim (MiniPOC 6 m/s, POC 25 kt) with a hull just above the water and a speed down.
Controls held. The reference is a quarter of the step, which has an error of its own.

| Boat, down m/s | Hull load, now | All three | Depth, now | All three | Up, all forces, now | All three |
|---|---|---|---|---|---|---|
| MiniPOC, 0.25 | -13 % | -4 % | -26 % | -17 % | +2.8 % | +3.1 % |
| MiniPOC, 0.5 | -19 % | -8 % | -22 % | -13 % | +2.6 % | +2.7 % |
| MiniPOC, 1 | -22 % | -11 % | -21 % | -11 % | +2.6 % | +2.1 % |
| POC, 0.5 | -8 % | -1 % | -13 % | -7 % | +0.2 % | +0.9 % |
| POC, 1 | -11 % | -4 % | -9 % | -5 % | +0.1 % | +0.8 % |
| POC, 2 | -12 % | -4 % | -9 % | -5 % | +0.1 % | +0.6 % |

- The foils give almost all of the upward acceleration. Its error is 3 % or less, now and with the change.
- The error of the hull load goes down by half or more, that of the depth by a third to a half. On the MiniPOC most
  values stay above 5 %. Part 2 alone does nothing here.

**Flights with the FS2 controller** (take-off calm and in a sea, landing, crash; 8 flights, all finite):

| | MiniPOC now | All three | POC now | All three |
|---|---|---|---|---|
| Last wet step, calm / sea, s | 5.80 / 7.69 | 5.79 / 7.67 | 16.25 / 15.95 | 16.25 / 15.95 |
| Landing, deepest, m | 0.068 | 0.068 | 0.873 | 0.874 |
| Crash, deepest, m | 0.178 | 0.178 | 1.087 | 1.087 |
| Crash, up, mean of 4 steps, g | 0.62 | 0.63 | 0.60 | 0.60 |

**Other checks.** Crash with no foils: the depth changes by 1 % at most, and the change with the length of the step is 6 % at
most (limit 10 %). A float at speed: the same swing with each form.

**SiFly**, 9 touches: the mean error of 5 goes down (12.1 to 4.6 %, 9.5 to 0.2 %, 8.3 to 2.6 %), of 4 goes up
(-0.1 to -1.8 %, -3.4 to -3.9 %, 7.0 to 11.3 %, and -4.8 to -13.8 % for a flat touch at 0.25 m/s, where one touch in a set has -74 % in both).

**Time.** 0.02 ms for the second solve and below 0.01 ms for the weight of the water, in a wet step only.

## 5. Options

- **A. Build all three parts.** A small change in `advance.py`, `kernels.py` and `validate_hull.py`. The stored
  values of flights with a wet hull move.
- **B. Leave it.** The four flights of each boat show no difference that matters.

I recommend A: it is cheap, and it makes hard touches less dependent on the step. It is not urgent. The limit of
5 % then holds for all POC touches and for 7 of 8 of the MiniPOC, with hulls only. It is **not** met for the hull
load with the foils on.

## 6. Checks of a build

- A test that fails first: the POC touch at 18 m/s, error within 5 % of the fine step (now -8.9 %).
- The free float against a step of an eighth: the same swing within 5 %.
- A flight with dry hulls: the same bits as before.
- A craft with a mass that moves, and held velocities: the momentum balance of the step.
- The sensors: the path of a point between two steps with the new pose.
- The flights and touches of section 4 again, and the whole test tier one time.

## 7. Result of the build (2026-12-31)

- `body.middle_update` (used by `advance` and `validate_hull.py`) and `kernels._weight_of_water`. The values are
  those of the trial: `hull.md` section 15.
- **One change from the trial.** The trial left out the half of the end when the hull was dry at the start of the
  step. The build has both halves, each with its own pose and centroid.
- **The position uses the attitude at the end of the step**, as in a dry step. The attitude of the middle was tried: the
  height error of a touch goes down by about 10 %, the peak load stays (POC -4.1 to -2.5 %, MiniPOC 5.4 %, one
  SiFly touch 11.3 to 12.2 %). Not built. Cost if wrong: about 1 mm of depth in a touch.
- **The hull tables stay valid.** `WAVE_VERSION` does not change: the drag of the strips has the same bits.
