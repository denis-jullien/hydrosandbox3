# Why the POC `mpc` overshoots after the push

2026-12-25. Case `push` (500 kN down for 0.5 s from 15.0 s, 25 kt, flight height 0.6 m). HS `a765bb90`, FS2 `4535edab`. No controller was changed. One flight for each case.

**Result: the flaps are not late by a fault of the plan. The overshoot has two causes: the estimate keeps the push in its memory, and the model of the `mpc` has no delay between the wake of the front foil and the aft foil.**

## 1. What the flights show

Height from the target, after the push, at the point that the controller holds. (Corrected 2026-12-25: the first version had the height at the transom, for example +489 mm in place of +746 mm, and said that `mpc` dips less than `lqi`.)

| Flight | Lowest | Highest | Flap angle turns |
|---|---|---|---|
| `lqi` | -821 mm | no overshoot | 15.55 s |
| `mpc` | -897 mm | +746 mm | 15.85 s |
| `mpc`, estimate held at zero | -902 mm | +426 mm | 15.84 s |
| `lqi`, no hulls | -856 mm | no overshoot | 15.55 s |
| `mpc`, no hulls | -960 mm | +807 mm | 15.85 s |
| `mpc`, no hulls, estimate held at zero | -979 mm | +503 mm | 15.85 s |

The hulls in the water are not the cause. `mpc` dips deeper than `lqi`.

## 2. The `mpc` on its own model

The same controller, with its own model as the boat (no HS): the prediction is then right. "Missing force": the force that the model lacked in the HS flight with no hulls and no estimate, put on this boat as a function of time.

| Boat | Estimate on | Estimate at zero |
|---|---|---|
| the model | +294 mm | **+36 mm** |
| the model and the missing force | +733 mm | +409 mm |

The flaps turn at 15.85 s in all four. With a right prediction and no memory of the push this moment is good.

Flap speed (missing force, estimate at zero): the plan holds the flap at 17.8 deg/s at the start of a period only, so the flap moves at 14.1 deg/s as the mean. With 17.8 deg/s as the mean (limit 22.5): +350 mm. With a limit of 40 deg/s: +118 mm, but the hydraulics cannot do this. A tenth of the weight on the flap speed changes nothing (+432 mm).

## 3. What the model lacks

- The model lacks up to 286 kN m of pitch moment (nose up, at 15.95 s).
- A steady solve of HS at 12 states of the flight agrees with the model better than with HS in motion. At 15.95 s the change of the pitch moment from 14.95 s is -264 kN m (model), -275 (HS steady), +3 (HS in motion). So the model is good in steady flow, and an effect of time is missing.
- The front foil agrees with the model (at most 44 kN of 763 kN between 15.1 and 17.2 s). The aft foil does not (up to 65 kN).
- The error of the aft foil follows the load of the front foil with a delay of 0.45 to 0.50 s. The water needs about 0.44 s for the 5.7 m between the two foil origins at 25 kt. The model applies the wash of the front foil on the aft foil with no delay (pycontrol `hydro/wake.py`).
- This delay alone explains half of the error of the aft foil (50 % is left, as root of the sum of squares). The rest is not explained.

## 4. Limits

- The missing force is a record of one flight. On another path it would be different, so the values of section 2 show the cause and are not a forecast.
- A model with the delay was flown after this: `poc_mpc_wake_delay.md`. It takes 25 % off the overshoot and does not explain the 0.5 m sea.

Files: `~/claude-scratch/2026-12-25/late-flaps/` (`plans.py`, `missing.py`, `ideal.py`, `hs_side.py`, `foils.py`).
