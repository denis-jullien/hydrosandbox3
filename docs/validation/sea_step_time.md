# The step time of the Warp engine in a sea (the preconditioner made again on the device)

Made by `scripts/measure_sea_step.py`. Do not edit: run the script again. Each number of the tables below is measured, on one machine, unless the text says estimate.

- Machine: NVIDIA GeForce RTX 5060 Ti, 595.99.02; Warp 1.19.0; code head 242a4cf (`src` changed since the head: no).
- Case: MiniPOC, 6 m/s, lift factors, `free_surface="wave"`, body held at 0.15 m, step 5 ms, 1000 counted steps, 3 runs of each case. Each case but `calm heave` (the sea cases and `no sea`) has 100 warm steps before the counted steps; they are not counted. The wave plane moves the foils in and out of the water, so the case is harsh.
- Basis of the time in the sections before the last: `engine.step`, the device step alone. The verdict of record of D1 (check S1 of the sea design) is on the basis `sim.advance`, with the host work of the sea in series: the last section.
- `ran again`: steps with a line of the kind `preconditioner_made_again` (`PRECONDITIONER_LINE`) in the health lines (a second run of the graph). `block, no rerun`: steps with a block made again in the first run and no second run. `outside band`: steps with a residual above `RESIDUAL_BAND` (1e-5) after the step.
- `lag`: the running sum of (step time - 5 ms), never below 0; the largest value. `no sea` is calm water at the held pose. `calm heave` is calm water, heave of 120 mm at 1 Hz, no warm steps.

Command:

```
systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
    pixi run python scripts/measure_sea_step.py
```

## Each run

| case | run | ran again | block, no rerun | outside band | median (ms) | p99 (ms) | largest (ms) | lag (ms) |
|---|---|---|---|---|---|---|---|---|
| no sea | 1 | 0 | 0 | 0 | 2.676 | 2.73 | 3.32 | 0.00 |
| no sea | 2 | 0 | 0 | 0 | 2.673 | 2.73 | 3.08 | 0.00 |
| no sea | 3 | 0 | 0 | 0 | 2.675 | 2.71 | 2.77 | 0.00 |
| 450 x0.5 | 1 | 0 | 0 | 0 | 2.950 | 3.00 | 3.03 | 0.00 |
| 450 x0.5 | 2 | 0 | 0 | 0 | 2.959 | 3.03 | 3.10 | 0.00 |
| 450 x0.5 | 3 | 0 | 0 | 0 | 2.957 | 3.02 | 3.16 | 0.00 |
| 450 x1 | 1 | 10 | 32 | 0 | 2.976 | 3.36 | 7.33 | 2.33 |
| 450 x1 | 2 | 10 | 32 | 0 | 2.969 | 3.37 | 7.36 | 2.36 |
| 450 x1 | 3 | 10 | 32 | 0 | 2.974 | 3.39 | 7.33 | 2.33 |
| 450 x2 | 1 | 21 | 104 | 0 | 3.034 | 7.24 | 8.15 | 3.15 |
| 450 x2 | 2 | 21 | 104 | 0 | 3.038 | 7.20 | 8.04 | 3.04 |
| 450 x2 | 3 | 21 | 104 | 0 | 3.024 | 7.24 | 8.19 | 3.19 |
| 675 x1 | 1 | 15 | 45 | 0 | 3.074 | 7.24 | 7.64 | 2.64 |
| 675 x1 | 2 | 15 | 45 | 0 | 3.051 | 7.24 | 7.62 | 2.62 |
| 675 x1 | 3 | 15 | 45 | 0 | 3.062 | 7.28 | 7.67 | 2.67 |
| calm heave | 1 | 10 | 0 | 0 | 2.677 | 2.86 | 6.68 | 1.68 |
| calm heave | 2 | 10 | 0 | 0 | 2.686 | 2.90 | 6.72 | 1.72 |
| calm heave | 3 | 10 | 0 | 0 | 2.677 | 2.86 | 6.69 | 1.69 |

## Against `main` before this change and against the prototype

Today and prototype: section 4 of the design (3 runs of 1000 steps; the prototype time is the worst step of the 3 runs). This record: steps that ran again of each run (equal in all runs, or the 3 values), worst step and worst lag of the 3 runs.

| case | ran again today | ran again, prototype | ran again, this record | worst step today / prototype / this record (ms) | lag today / prototype / this record (ms) |
|---|---|---|---|---|---|
| no sea | new case | new case | 0 | - / - / 3.3 | - / - / 0.0 |
| 450 x0.5 | new case | new case | 0 | - / - / 3.2 | - / - / 0.0 |
| 450 x1 | 31 | 10 | 10 | 151 / 7.5 / 7.4 | 1529 / 2.5 / 2.4 |
| 450 x2 | 114 | 21 | 21 | 186 / 8.2 / 8.2 | 8209 / 3.2 / 3.2 |
| 675 x1 | 54 | 15 | 15 | 170 / 7.6 / 7.7 | 2999 / 2.6 / 2.7 |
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
| 450 x1 | 1 | 32 | 3.256 | 3.33 |
| 450 x1 | 2 | 32 | 3.250 | 3.33 |
| 450 x1 | 3 | 32 | 3.234 | 3.36 |
| 450 x2 | 1 | 104 | 4.204 | 4.46 |
| 450 x2 | 2 | 104 | 4.150 | 4.39 |
| 450 x2 | 3 | 104 | 4.226 | 4.50 |
| 675 x1 | 1 | 45 | 3.402 | 4.36 |
| 675 x1 | 2 | 45 | 3.392 | 4.36 |
| 675 x1 | 3 | 45 | 3.394 | 4.40 |
| calm heave | 1 | 0 | - | - |
| calm heave | 2 | 0 | - | - |
| calm heave | 3 | 0 | - | - |

## Band D1 on the basis `engine.step` (not the verdict of record)

Gate case: the sea of 450 components, scale 1, worst of the 3 runs, basis `engine.step`.

- median step under 4 ms: 2.976 ms, met;
- no step above 10 ms: largest 7.36 ms, met;
- never more than 10 ms behind real time: largest lag 2.36 ms, met.

Result on this basis: PASS. The verdict of record is on the basis `sim.advance` (the next section; ruling C10 of plan C). A band that fails stays as it is: nothing is tuned.

## The basis `sim.advance` (S1, the verdict of record of D1)

Each time is the wall time of one call `sim.advance(state, command, sea=sea)`: the sea step on the host (the frame, the plane fit, the rows), the host loads, the device step and the body update, in series. The body is held: the state of the trim with the six velocities held (`sim.state(trim, held=...)`, ruling C10 of plan C), because the MiniPOC has no controller before stage 7. Seas: `225` is the wind sea alone (0.2 m, 2.5 s, from 0 deg, seed 1), `450` the wind sea and the swell of the gate case, `675` the three systems of `675 x1`. 100 warm steps (not counted, a new state for each case), then 1000 timed steps; one simulator for each of the 3 runs.

- `ran again`: steps with a line of the kind `preconditioner_made_again` (`PRECONDITIONER_LINE`) in `Outputs.health_lines`. `residual`: steps with a line of the kind `solve_residual`. `faults`: steps with `Outputs.stepped` False, warm steps too.

| case | run | ran again | residual | faults | median (ms) | p99 (ms) | largest (ms) | lag (ms) |
|---|---|---|---|---|---|---|---|---|
| no sea | 1 | 0 | 0 | 0 | 3.052 | 3.09 | 3.18 | 0.00 |
| no sea | 2 | 0 | 0 | 0 | 3.052 | 3.09 | 3.11 | 0.00 |
| no sea | 3 | 0 | 0 | 0 | 3.052 | 3.17 | 3.34 | 0.00 |
| 225 | 1 | 5 | 0 | 0 | 3.491 | 3.78 | 7.78 | 2.78 |
| 225 | 2 | 5 | 0 | 0 | 3.495 | 3.81 | 7.80 | 2.80 |
| 225 | 3 | 5 | 0 | 0 | 3.495 | 3.79 | 7.77 | 2.77 |
| 450 | 1 | 9 | 0 | 0 | 3.722 | 4.28 | 8.02 | 3.02 |
| 450 | 2 | 9 | 0 | 0 | 3.723 | 4.17 | 8.06 | 3.06 |
| 450 | 3 | 9 | 0 | 0 | 3.719 | 4.15 | 8.00 | 3.00 |
| 675 | 1 | 18 | 0 | 0 | 3.935 | 8.22 | 9.29 | 11.25 |
| 675 | 2 | 18 | 0 | 0 | 3.944 | 8.23 | 9.32 | 11.82 |
| 675 | 3 | 18 | 0 | 0 | 3.938 | 8.20 | 9.28 | 11.09 |

### Verdict of record (band D1, approved by Denis 2026-12-13)

Gate case: the sea of 450 components, worst of the 3 runs, basis `sim.advance`.

- median step under 4 ms: 3.723 ms, met;
- no step above 10 ms: largest 8.06 ms, met;
- never more than 10 ms behind real time: largest lag 3.06 ms, met.

Faults in the gate case: 0. The verdict needs 0 faults: a step with a fault is not a timed step of the flow. Verdict of record of D1: **PASS**. A band that fails stays as it is: nothing is tuned.

The sea of 675 components (reported, not gated; decision of Denis 2026-12-12), worst of the 3 runs, against the same three parts:

- median step under 4 ms: 3.944 ms, met;
- no step above 10 ms: largest 9.32 ms, met;
- never more than 10 ms behind real time: largest lag 11.82 ms, NOT met.
