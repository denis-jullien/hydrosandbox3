# Hull waves of the desk from the hull load of the plant

Status: approved by Denis on 2026-12-30 (approach B).

## 1. The question

The page makes the waves of a hull from the static pressure only: `rho g` times the depth of the hull below the sea
(`wake/band.ts`, `pressureRaster`). The plant calculates the full load of each of the 60 stations of a hull (slamming, lift
from forward speed, loss at the transom), but it keeps only the sum. Does the page need the full load?

## 2. How far the static force is from the force of the plant

Hulls and weight alone: no foils, no thrust, calm water. Script and command: `~/claude-scratch/2026-12-30/hull-waves/static.py`.

**Steady speed, static force / force of the plant.** The hulls carry 100, 50 and 20 % of the weight.

| Boat, speed | Trim 0 deg | Trim 3 deg (bow up) |
|---|---|---|
| MiniPOC, 4 m/s | 1.08, 1.12, 1.29 | 0.99, 0.99, 0.92 |
| MiniPOC, 6 m/s | 1.21, 1.34, 1.68 | 1.00, 1.01, 0.92 |
| POC, 12.86 m/s | 1.09, 1.15, 1.27 | 0.99, 0.98, 0.92 |

**Landing, part of the upward impulse that the static force has**, from the first touch:

| Boat: speed down, forward, m/s; trim, heel, deg | 0.05 s | 0.1 s | 0.2 s | 0.5 s | 1 s | Largest force, plant / static, weights |
|---|---|---|---|---|---|---|
| MiniPOC: 0.3, 6; 2, 0 | 3 % | 12 % | 36 % | 80 % | 97 % | 1.32 / 1.29 |
| MiniPOC: 1, 6; 2, 0 | 4 % | 17 % | 43 % | 83 % | 97 % | 1.70 / 1.40 |
| MiniPOC: 1, 6; 2, 25 | 4 % | 15 % | 29 % | 74 % | 93 % | 3.58 / 1.58 |
| POC: 0.3, 12.86; 2, 0 | 1 % | 2 % | 4 % | 30 % | 73 % | 1.34 / 1.57 |
| POC: 1.5, 12.86; 2, 0 | 1 % | 2 % | 8 % | 38 % | 78 % | 1.37 / 1.65 |
| POC: 1.5, 12.86; 2, 25 | 0 % | 2 % | 7 % | 34 % | 59 % | 3.22 / 1.67 |

So a take-off with the bow up changes little. A touch or a landing changes much: the page now has nearly no wave at the
moment of the touch.

## 3. What the source says

`schot1975`, paper of L. J. Doctors: in linear potential flow "the presence of the boat is modelled by the equivalent
pressure distribution" on the water surface. His case is a steady planing boat. The page already uses this for the foils
(section 8.2 of `docs/validation/live_desk.md`). Two parts have no source and are choices of HS:

- the same method for a load that changes in time;
- the split of the load in the static part of the page and the rest from the plant.

The search in the corpus was short (one question; the server stopped the others). I have no measured waves of a hull that
lands.

## 4. Approaches

- **A. Multiply the static pressure by one factor for each hull**, from the total force. It is the smallest message. But at a
  touch the static pressure is near zero, so the factor has no limit, and the force is at the wrong place.
- **B. Send the missing part of the force of each station, and put it on the water as the foils do. Recommended.** The page
  has a path for a force at a point with a width (`liftElements`). The total force is then correct for each depth, also at
  the first touch. The static part stays as it is. No new shader.
- **C. Calculate the water around the hull with a nonlinear method.** It could show the spray sheet and a breaking wave. It is
  a new solver on the GPU that the simulator needs. Not proposed.

## 5. The proposed change (approach B)

1. **Hull load** (`kernels.hull_load`): one more result, the upward force of each station less the weight of the water that it
   displaces. The wrench does not change.
2. **Message** `ViewLoads`: `hull_lift_n` (that force) and `hull_width_m` (beam at the water line), two stations in one value: 30
   values for each hull. Each value is the mean since the last message, so no impulse is lost. While a hull is wet, one message
   each 20 ms of sim time (now 50 ms; a choice), because a touch is short. Dry hulls: empty arrays, 50 ms as now.
3. The place of each value is in the same message (`hull_point_m`), so the scene does not change. (The draft had the places in
   `CraftScene`.)
4. **Page**: one element for each value, at the sea surface, as wide as half the beam and not less than the length of its
   stations. A negative force is permitted (transom). The number of elements stays below the limit of 256: POC 82 strips + 60
   hull elements + 8 for each strut in the water.
5. A boat or a plant that does not send the new values keeps the waves of today.

The simulation does not change: the foils and the radars do not see the hull waves.

## 6. Checks, with limits written before the code

| Check | Limit |
|---|---|
| 1. The stations add up to the vertical force of the hull in the plant | 1e-9 of the force |
| 2. The flight with and without the new output | equal, each bit |
| 3. Upward impulse on the water in the page over 1 s of each landing of section 2, against the plant | 5 % |
| 4. Dry hulls: picture and GPU time of the page | no change of the kernels that run |
| 5. Wet hulls: more GPU time for a frame; more time for a plant step (RTX 5060 Ti) | 0.2 ms; 0.05 ms |
| 6. The hardest crash of the POC (2.5 m/s down, 15 deg bow down, 25 deg heel) | finite; largest slope reported |

There is no check of the wave height against a measurement: I have none. Pictures before and after of a take-off, a touch and
a landing go to Denis, because the picture changes.

## 7. Limits

- The theory is for small slopes. In a hard landing the waves are steep and the real water breaks: the size of the first
  wave is then not a prediction.
- No spray sheet from the hull. The spray of the page comes from the struts only.
- No load of the deck between the hulls (`docs/validation/hull.md`, section 12).
- A force is up to 20 ms old in the page: 0.12 m of travel for the MiniPOC at 6 m/s and 0.26 m for the POC at 12.86 m/s.
