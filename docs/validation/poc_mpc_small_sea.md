# Why the POC `mpc` has two times the error of `lqi` in the 0.5 m sea

2026-12-25. FS2 `4535edab`, not changed: the variants were made in a node outside the repository. HS `5cc811b4`. True states, head seas, 25 kt.

**Result: the cause is the design of `mpc`, not its model. With a lower price on the speed of the servos and a weight on the vertical speed, the error is 27 % less in the two 0.5 m seas, 11.7 % less in the 1.0 m seas (mean of six seeds, +0.4 to -26.2 %) and the same in calm water. The push gets only a little better (709 mm in place of 746).**

## 1. Both controllers on the model of the `mpc`

The force of the sea was taken from a logged `mpc` flight in HS (what the model lacks in each period) and put on the model as the boat. Then the prediction of `mpc` is right but for the waves to come. Height error, mm rms:

| Controller | `h05_1` | `h05_2` |
|---|---|---|
| `lqi` | 14.3 | 11.6 |
| `mpc` today | 31.7 | 23.8 |
| `servo_rate` 10 times larger (price 1/100) | 23.6 | 20.6 |
| the same, and a weight on the vertical speed as `lqi` (0.1 m/s) | 20.8 | 16.2 |
| the same, and the command not one period late | 15.3 | 12.0 |

So three differences of the design make almost all of the distance to `lqi`: the price on the speed of the servos (`lqi` has none), no weight on the vertical speed (`lqi` has one), and the command that is one period late. The target computer needs the late command. One change alone gives little: only the vertical speed 29.2, only not late 28.3 (`h05_1`).

## 2. In HS

Height error, mm rms. "Rate": `servo_rate` 10 times larger. "Rate and vertical speed": the same with `Term(flight.heave, 1 / 0.1**2)`.

| Case | `lqi` | `mpc` today | Rate | Rate and vertical speed | Change of the last |
|---|---|---|---|---|---|
| `h05_1` | 18.7 | 36.3 | 30.5 | 26.5 | -26.8 % |
| `h05_2` | 14.4 | 27.5 | - | 20.2 | -26.5 % |
| `h10_1` | 116.7 | 128.1 | - | 120.7 | -5.8 % |
| `h10_2` | 110.2 | 141.1 | 178.1 | 123.5 | -12.5 % |
| `h10_3` | 67.0 | 117.8 | - | 93.5 | -20.7 % |
| `h10_4` | 135.5 | 155.8 | - | 146.9 | -5.7 % |
| `h10_5` | 151.7 | 150.4 | - | 151.0 | +0.4 % |
| `h10_6` | 73.6 | 176.5 | 198.8 | 130.2 | -26.2 % |
| `push` | 151.6 | 212.0 | 211.8 | 209.8 | -1.0 % |

- **The two changes belong together.** The lower price alone is worse in 1.0 m (+26 and +13 %).
- Calm water: `speed` and `turn` are as good as today; the dip after the last event of `turn` is 50 mm in place of 66.
- The flaps and rakes work more: in `h05_1` the flap speed is 7.0 deg/s rms in place of 4.5 (`lqi` 7.2), the rake 3.4 in place of 1.7 (`lqi` 3.8). At the speed limit in `h10_2`: flap 3.6 % of the time (`lqi` 20.4 %), rake 0 % (`lqi` 51.3 %).
- No plan was refused, no command was missing, no flight was lost.
- `mpc` as it is was flown again on this HS (new hull wave drag) in `push`, `h10_2` and `h10_6`: the same within 0.1 mm rms.

## 3. Limits

- One flight for each case. The two values (10 times, 0.1 m/s) are a first choice, not a search.
- No sensor noise. A lower price on the servo speed lets more noise through to the flaps. This must be flown before the change is used on the boat.
- Not flown together with the wake delay (`poc_mpc_wake_delay.md`), at other speeds, or in seas from other directions.

Files: `~/claude-scratch/2026-12-25/small-sea/` (`model.py`, `force.py`, `node_v.py`, `table.py`).
