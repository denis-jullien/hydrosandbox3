# The step time of the Warp engine in a sea (the preconditioner made again on the device)

Made by `scripts/measure_sea_step.py`. Do not edit: run the script again. Each number of the tables below is measured, on one machine, unless the text says estimate.

- Machine: NVIDIA GeForce RTX 5060 Ti, 595.99.02; Warp 1.19.0; code head d25eef6 (`src` changed since the head: no).
- Case: MiniPOC, 6 m/s, lift factors, `free_surface="wave"`, body held at 0.15 m, step 5 ms, 1000 counted steps, 3 runs of each case. Each case but `calm heave` (the sea cases and `no sea`) has 100 warm steps before the counted steps; they are not counted. The wave plane moves the foils in and out of the water, so the case is harsh.
- Basis of each time: `engine.step`, the device step alone. The gate of 4 ms (check S1 of the sea design) is on the basis of `sim.advance`, with the host work of the sea in series. Add about 0.4 ms (estimate, sea design section 14).
- `ran again`: steps with `PRECONDITIONER_LINE` in the health (a second run of the graph). `block, no rerun`: steps with a block made again in the first run and no second run. `outside band`: steps with a residual above `RESIDUAL_BAND` (1e-5) after the step.
- `lag`: the running sum of (step time - 5 ms), never below 0; the largest value. `no sea` is calm water at the held pose. `calm heave` is calm water, heave of 120 mm at 1 Hz, no warm steps.

Command:

```
systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
    pixi run python scripts/measure_sea_step.py
```

## Each run

| case | run | ran again | block, no rerun | outside band | median (ms) | p99 (ms) | largest (ms) | lag (ms) |
|---|---|---|---|---|---|---|---|---|
| no sea | 1 | 0 | 0 | 0 | 2.661 | 2.70 | 2.83 | 0.00 |
| no sea | 2 | 0 | 0 | 0 | 2.669 | 2.70 | 2.75 | 0.00 |
| no sea | 3 | 0 | 0 | 0 | 2.670 | 2.70 | 2.83 | 0.00 |
| 450 x0.5 | 1 | 0 | 0 | 0 | 2.948 | 3.01 | 3.10 | 0.00 |
| 450 x0.5 | 2 | 0 | 0 | 0 | 2.943 | 2.99 | 3.11 | 0.00 |
| 450 x0.5 | 3 | 0 | 0 | 0 | 2.953 | 3.02 | 3.11 | 0.00 |
| 450 x1 | 1 | 10 | 32 | 0 | 2.976 | 3.41 | 7.30 | 2.30 |
| 450 x1 | 2 | 10 | 32 | 0 | 2.978 | 3.38 | 7.39 | 2.39 |
| 450 x1 | 3 | 10 | 32 | 0 | 2.965 | 3.39 | 7.36 | 2.36 |
| 450 x2 | 1 | 21 | 104 | 0 | 3.031 | 7.28 | 8.22 | 3.22 |
| 450 x2 | 2 | 21 | 104 | 0 | 3.026 | 7.23 | 8.16 | 3.16 |
| 450 x2 | 3 | 21 | 104 | 0 | 3.030 | 7.23 | 8.17 | 3.17 |
| 675 x1 | 1 | 15 | 45 | 0 | 3.064 | 7.27 | 7.64 | 2.64 |
| 675 x1 | 2 | 15 | 45 | 0 | 3.061 | 7.26 | 7.60 | 2.60 |
| 675 x1 | 3 | 15 | 45 | 0 | 3.060 | 7.25 | 7.63 | 2.63 |
| calm heave | 1 | 10 | 0 | 0 | 2.677 | 2.88 | 6.67 | 1.67 |
| calm heave | 2 | 10 | 0 | 0 | 2.672 | 3.15 | 6.71 | 1.71 |
| calm heave | 3 | 10 | 0 | 0 | 2.675 | 3.03 | 6.70 | 1.70 |

## Against `main` before this change and against the prototype

Today and prototype: section 4 of the design (3 runs of 1000 steps; the prototype time is the worst step of the 3 runs). This record: steps that ran again of each run (equal in all runs, or the 3 values), worst step and worst lag of the 3 runs.

| case | ran again today | ran again, prototype | ran again, this record | worst step today / prototype / this record (ms) | lag today / prototype / this record (ms) |
|---|---|---|---|---|---|
| no sea | new case | new case | 0 | - / - / 2.8 | - / - / 0.0 |
| 450 x0.5 | new case | new case | 0 | - / - / 3.1 | - / - / 0.0 |
| 450 x1 | 31 | 10 | 10 | 151 / 7.5 / 7.4 | 1529 / 2.5 / 2.4 |
| 450 x2 | 114 | 21 | 21 | 186 / 8.2 / 8.2 | 8209 / 3.2 / 3.2 |
| 675 x1 | 54 | 15 | 15 | 170 / 7.6 / 7.6 | 2999 / 2.6 / 2.6 |
| calm heave | 10 | 10 | 10 | 131 / 6.9 / 6.7 | 126 / 1.9 / 1.7 |

## Steps with a block made again and no second run

The pivot search of the kernel runs on one thread of each block. The time of these steps includes its cost (with the read-back of the preconditioner to the host); it is not measured alone. Compare with the median step of the same case in the first table.

| case | run | steps | median (ms) | largest (ms) |
|---|---|---|---|---|
| no sea | 1 | 0 | - | - |
| no sea | 2 | 0 | - | - |
| no sea | 3 | 0 | - | - |
| 450 x0.5 | 1 | 0 | - | - |
| 450 x0.5 | 2 | 0 | - | - |
| 450 x0.5 | 3 | 0 | - | - |
| 450 x1 | 1 | 32 | 3.252 | 3.37 |
| 450 x1 | 2 | 32 | 3.248 | 3.34 |
| 450 x1 | 3 | 32 | 3.245 | 3.36 |
| 450 x2 | 1 | 104 | 4.214 | 4.47 |
| 450 x2 | 2 | 104 | 4.203 | 4.43 |
| 450 x2 | 3 | 104 | 4.193 | 4.42 |
| 675 x1 | 1 | 45 | 3.408 | 4.39 |
| 675 x1 | 2 | 45 | 3.391 | 4.37 |
| 675 x1 | 3 | 45 | 3.398 | 4.40 |
| calm heave | 1 | 0 | - | - |
| calm heave | 2 | 0 | - | - |
| calm heave | 3 | 0 | - | - |

## Verdict (band D1 of the design, approved by Denis 2026-12-13)

Gate case: the sea of 450 components, scale 1, worst of the 3 runs, basis `engine.step`.

- median step under 4 ms: 2.978 ms, met;
- no step above 10 ms: largest 7.39 ms, met;
- never more than 10 ms behind real time: largest lag 2.39 ms, met.

Result on this basis: PASS. This is not the verdict of record. The verdict of record is the check S2 of plan C of the sea design (a free flight in a sea, basis `sim.advance`, host work of the sea in series). The body here is held. A band that fails stays as it is: nothing is tuned.
