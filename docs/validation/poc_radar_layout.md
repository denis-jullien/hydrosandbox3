# POC: where to put six radars (2026-12-26)

The POC gets six radars (distance and Doppler speed) for the wave estimation, and a VN-300. This study compares positions. It is a calculation in scratch files: no part of hydrosandbox3 or FS2 is changed, and no controller flew with it.

## 1. Method

The best linear estimate of the height, the vertical speed error of the VN-300, the wave height and the vertical water speed at the foils (1 m below the surface), from the last 15 s of the radars and the VN-300. The covariances come from the JONSWAP spectrum (linear waves, deep water, constant speed). The estimator knows the size and the period of the sea. "Direction unknown": it is made for waves from all directions. The error is calculated for the true sea (direction with a spread of 20 deg), with no random runs.

Six seas at 25 kt: 0.5 m from ahead, 45 deg off the bow, abeam and astern; 1.0 m from ahead; waves of 3 m length (0.1 m) from ahead.

Sensor errors: distance 3.4 mm for each period (A121); VN-300 vertical speed 0.05 m/s, pitch and roll 0.1 deg (datasheet), each with 10 s (no source). No source: Doppler noise 0.05 m/s, footprint (sigma 0.3 m), loss of phase of the wave model in 10 s, water speed at 1 m depth.

Two meanings of the Doppler speed. "Mirror": the rate of the distance. "Particle": the vertical speed of the water (scatter); then an angle error adds the forward speed times the angle. The radar of the POC is not known, so it is not known which one is true.

Checks: with the true spectrum, Doppler decreases each error. From 10 000 to 24 000 waves in the estimator, the errors with no Doppler and with "particle" change by 6 % or less, and with "mirror" by up to 23 % (1.0 m, direction unknown), so the "mirror" rows are upper values. A first method with a grid of waves did not pass the Doppler check and is not used.

## 2. Results

x is from the transom; each pair is on the centre lines of the two hulls (y = 3.029 m). Mean of the six seas, direction unknown. The last three columns are the error in % of the motion itself.

| Radars | Doppler | Height, mm | Wave at the front foil, now | 0.2 s ahead | Water speed, 0.2 s ahead |
|---|---|---|---|---|---|
| 2 at the front foil (6.3 m), as FS2 has now | none | 40 | 36 | 78 | 88 |
| 3: 2 at 14 m, 1 at 1 m | none | 32 | 62 | 63 | 42 |
| 6: 14, 13, 12 m | none | 35 | 34 | 35 | 29 |
| 6: 14, 7.5, 1 m | none | 24 | 26 | 40 | 36 |
| **6: 14, 9.5, 1 m** | none | 24 | 28 | 29 | 29 |
| 2 at the front foil | particle | 37 | 34 | 76 | 81 |
| 3 | particle | 27 | 33 | 34 | 29 |
| 6: 14, 13, 12 m | particle | 28 | 29 | 30 | 25 |
| 6: 14, 7.5, 1 m | particle | 19 | 23 | 29 | 28 |
| **6: 14, 9.5, 1 m** | particle | 19 | 24 | 25 | 23 |
| 6: 14, 9.5, 1 m | mirror | 24 | 26 | 27 | 27 |

- The positions 14, 9.5 and 1 m come from a search on the two hull lines (0.5 to 14 m, steps of 0.75 m; no Doppler; the sum of the relative errors of the height, the wave and the water speed 0.2 s ahead, in four of the seas). Five random starts, about 200 layouts each, end at 14 and 9.5 (one radar of one search at 10.25), and 0.5 to 3.5 m.
- A regular 2 x 3 is not bad. Its sum is 0.33, that of the best is 0.27, and that of the two radars at the front foil is 0.66.
- One radar lost (14, 9.5, 1 m): the wave 0.2 s ahead goes from 29 % to 39 (bow), 48 (middle) and 30 (aft) with no Doppler, and from 25 % to 27, 28 and 26 with "particle".
- With the direction known, the errors go down: 24 mm to 15 mm and 40 % to 22 % (14, 7.5, 1 m, no Doppler).
- The vertical speed error of the VN-300 (50 mm/s) goes down to 21 to 23 mm/s only. The error of the height in 1.0 m from ahead is 37 to 49 mm with six radars spread along the boat: long waves look like a slow change of height.

## 3. Limits

- The estimator knows the size and the period of the sea. A real one must find them.
- No turn, no speed change, no movement of the radars with the pitch and the roll of the boat, no spray, no lost echoes, no hull waves below the radars. The pair at 1 m is behind the foils: the wake of the foils is not in the model.
- The places on the real boat are not checked (structure, height, view of the water).

Later on 2026-12-26: the radar is the A212 (`poc_a212.md`). Its Doppler speed is that of the water at the surface ("particle").

Files: `~/claude-scratch/2026-12-26/radars/` (`lin.py`, `tab.py`, `summ.py`, `opt.py`, `best.py`, `conv.py`; `old/`: the first method).
