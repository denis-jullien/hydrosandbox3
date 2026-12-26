# The POC `mpc` with the wake delay between the foils in its model

2026-12-25. A test in scratch: FS2 (`4535edab`) and pycontrol were not changed. HS `91ad56c8`. Reason: `poc_mpc_push.md`.

**Result: the delay is better in each of the nine disturbed flights, but it is not enough. The overshoot after the push goes from 746 to 558 mm (-25 %), the error in 1.0 m head seas goes down by 7.7 % (mean of six seeds), and the 0.5 m sea does not change (-0.7 and -2.0 %). `mpc` stays behind `lqi` in the push, in the 0.5 m sea and in five of the six 1.0 m seas.**

## 1. The change

The wash of each half of the front foil goes to the aft foil through first-order stages in series. The time of all stages together is the distance between the foils (6.05 m, `SURFACE_GEOMETRY`) over the surge speed: 0.47 s at 25 kt. Steady flight does not change. The stage states are not measured: the controller runs them with its model from the measured state. First-order stages are a choice; more stages are nearer to a pure delay.

## 2. The model against the logged push (no hulls, no estimate)

| Model | Missing pitch moment, rms | Largest |
|---|---|---|
| today | 100.6 kN m | 299 kN m |
| 1 stage | 76.1 | 267 |
| 2 stages | 69.9 | 253 |
| 4 stages | 64.0 | 237 |

So the delay takes away 36 % of the error as rms and 21 % of the largest value. The height of the wake from the path of the front foil, in place of the present flow angle, gives no more (63.7 and 219 with 4 stages). What makes the rest is not known.

## 3. Flights

Height error, mm rms. Change: 4 stages against `mpc` today.

| Case | `lqi` | `mpc` today | 2 stages | 4 stages | Change |
|---|---|---|---|---|---|
| `push` | 151.6 | 212.0 | 189.2 | 186.9 | -11.8 % |
| `push`, highest | none | 746 | 578 | 558 | -25 % |
| `h05_1` | 18.7 | 36.3 | 35.7 | 35.5 | -2.0 % |
| `h05_2` | 14.4 | 27.5 | - | 27.3 | -0.7 % |
| `h10_1` | 116.7 | 128.1 | - | 120.5 | -5.9 % |
| `h10_2` | 110.2 | 141.1 | 134.5 | 132.0 | -6.4 % |
| `h10_3` | 67.0 | 117.8 | - | 109.6 | -7.0 % |
| `h10_4` | 135.5 | 155.8 | - | 142.6 | -8.5 % |
| `h10_5` | 151.7 | 150.4 | - | 145.1 | -3.5 % |
| `h10_6` | 73.6 | 176.5 | - | 150.2 | -14.9 % |

No plan was refused, no command was missing, and no flight was lost. Calm water (`speed`, `turn`) is as good as today.

Solve time on this computer, each flight alone, `push`: median 17.4 ms today, 17.6 ms with 2 stages, 17.8 ms with 4; 99 % 20.2, 22.1 and 24.1 ms. The run of the stage states is not in these times. It is one more model step, about 7 ms here, and a real change can take it from the step that the controller makes already.

## 4. Limits

- One flight for each case. Seeds: six in 1.0 m, two in 0.5 m. 25 kt, head seas.
- True states. The delay has a stated length from the geometry; it was not fitted.
- The 0.5 m sea: the wake delay is not its cause.

Files: `~/claude-scratch/2026-12-25/wake-delay/` (`lag.py`, `node.py`, `fit.py`, `table.py`, `fly.sh`).
