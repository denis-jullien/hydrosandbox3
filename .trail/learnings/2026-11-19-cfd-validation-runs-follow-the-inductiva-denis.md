---
title: "CFD validation runs follow the Inductiva interface shape, with our own local and cloud backends"
author: Denis-jullien
date: 2026-11-19
cost: { minutes: 130, tokens: 613208 }
id: l-cd9c5bef
scope: repo
status: active
src: agent
touches:
  - docs/superpowers/specs/2026-11-19-simulator-design.md
---

## Decided
- CFD (OpenFOAM URANS) validation runs are managed with three objects: a resource (this workstation or a cloud machine group, same type), a case (built from the vessel definition and the operating point), and a task (status, wait, fetch reduced results, cost). The model is the Inductiva Python client, which the user remembered as a clean way to manage HPC computation.
- We copy the interface shape only and write both backends. Reason: the Inductiva service looks dead (its web page did not load on 2026-11-19), and the user wants the same case to run locally or on cloud compute, chosen transparently, to optimise cost.
- Own OpenFOAM runs on our own geometry are the main reference. Reason: the 66 POC RANS cases are StarCCM results on a geometry the user does not have exactly, so they are a sanity check with a wide tolerance, not an acceptance gate.
- Keep each case on a single node, so the cloud backend only starts and stops one machine. The launcher tool is chosen after the first local case gives the cell count and core-hours.
- Core stack is Python + NVIDIA Warp (1.19.0 tested), fp32 on the GPU, the whole tick as one captured CUDA graph. Reason: on an RTX 5060 Ti the same particle kernel runs 1.04–1.22x the raw CUDA time, a captured graph of 5 kernels plus readback costs 13–19 us (raw CUDA graph 10–18 us), and a stand-in coupled tick (4,056 panels, 10k particles, moving 400-panel flap) takes 4.8 ms.
- No LU inside the tick (12 ms fp32, 157 ms fp64 at N=4,056). Use a stored operator built once, plus a warm-started refinement with the reference inverse for moving flaps: at 0.1 degree per tick one iteration reaches a residual of about 1e-4.
- Write sums so the GPU is full and memory access is coalesced: split each target's sum over several threads, and stride the matrix-vector product along the row. These forms gave 1.7–2.6x in plain Warp; the strided product is 1.25x cuBLAS.
- Experiments are objects (`Captive`, `Prescribed`, `Flight`) and the solver is an argument (`exp.run(on=sim)` or a CFD resource), with one result type. Reason: the same question then runs on the panel code and on OpenFOAM, and the UI shows experiments as workflow nodes. Quick use stays short: `sim.captive(x)` is a shortcut.
- A project is a folder of plain documents; each definition object converts to a document and back, has an identity, and results carry what made them. Reason: the UI edits the document, scripts and agents use the same one, and caches key on identities.
- An agent surface is in scope: an `hs` command with JSON output, errors that carry data, strict pyright tests, README code run as a test.
- One vessel description shared with the controller is not in scope now, but the core keeps four things for it: the vessel document, the same motion names as `fpc.flight`, steady queries with added mass apart, and field queries.
- The simulator and the CFD package share two frozen records, a case (`hs.Captive`) and a `Result`, and stay two different calls: `sim.captive(case)` answers in the call, `hs.cfd.submit(vessel, case, on=...)` returns a task. Reason: the record is needed by the project document, the UI and CFD in any case, and it costs little.
- The simulator has two tiers with one element type each. Real-time tier, built first: unsteady vortex lattice with several rings per chord, section tables with lift feedback, a reformulated vortex-particle wake, and the bound vorticity shown to the wake as regularised particles. Thick tier, second: constant panels on all parts for surface pressure, pods and junctions. Reason: real time or near it is required on one RTX 5060 Ti, and thick panels on a MiniPOC-size craft are estimated at a quarter to a half of real time.
- The lattice is the solver, not the actuator surface model of Alvarez and Ning: that model has one horseshoe per strip, a prescribed chordwise shape, and treats a flap as an equivalent twist. Its immersed-vorticity idea is kept for how the wake sees the surfaces.
- Viscous lift is corrected by a right-hand-side iteration with section tables that have a flap axis. A one-pass rule returns the inviscid lift in attached flow.
- Drag inside the step comes from circulation (rho u x Gamma l), not from a pressure integral.

## Tried and ruled out
- foamlib as "the existing project": it is a dependency of the user's old `foamui` GUI, but it was not the inspiration. It can still serve as the case-file layer.
- `foamui` and `foamui2` as a source of runner code: their execution package is empty; only the spec names local, Docker and remote runners.
- SkyPilot as a decided launcher: it is built for GPU jobs; CPU-only sizing, MPI and HPC instance types on spot were not verified. It stays a candidate.
- cuBLAS inside a Warp captured graph through CuPy: CuPy refuses cuBLAS calls during stream capture.
- Warp CPU device as a real-time fallback: it uses one core (55 ms for 486 panels + 2,000 particles).
- JAX Pallas, Triton, Mojo as the core: Pallas is experimental and its default GPU backend targets Hopper-class datacentre GPUs; Triton is a tile DSL for tensor kernels; Mojo reached 1.0 in August 2026 with no measured NVIDIA kernel data found.
- Study objects, a registry of sourced physics terms and a scoreboard as the centre of the interface: the user judged it over-complication. Convergence studies stay plain loops and reference cases stay a test tier.
- Reading "the last one is overcomplicating" as a rejection of all five earlier ideas: it applied to the evidence-centred proposal only.
- `exp.run(on=solver)` with a solver protocol: one real solver exists at the start, a CFD run behaves as a task with status and cost, CFD cannot run a free flight, and it gives two ways to run one case. Add a common `run` only when a third solver exists.

In the code:
- `docs/superpowers/specs/2026-11-19-simulator-design.md` section 6.1.
- "Thick constant panels on all parts from the start": the hydrosandbox result of -1.81 % lift used the nodal-linear element, and hydrosandbox2 measured the constant element at 4.4 % lift error at 12 panels per side with slow convergence of flap effectiveness.
- A mixed thin and thick system: no source validates that junction.
- Pressure-integral drag: failed in three earlier codes.

## Watch out
- Some fcs-sandbox2 documents label the 66 cases "OpenFOAM". That label is wrong.
- The runner has nothing specific to hydrofoils and brings cloud and container dependencies. Keep it outside the simulator core; the simulator repo owns only the case generator and the scorer.

In the code:
- No solver code yet: the repo holds `CLAUDE.md` and `references/dust` only, so this learning names no source file. Reference client: https://github.com/inductiva/inductiva (Apache-2.0, client only).
- Reference data path: `fcs-sandbox2/packages/fcs-sim/src/fcs_sim/validation/poc/cfd_cases.csv`.
- OpenFOAM was not installed on the workstation on 2026-11-19; `paraview`, `pvpython` and `gmsh` are in `/usr/bin`.
- Chunked sums with atomic adds are not bit-reproducible between runs (relative difference 1e-6 to 5e-5 after 200 ticks). Tests must use tolerances, or the sums need a fixed-order two-stage reduction.
- The local nvcc 13.3 emits PTX that the 13.2 driver refuses; raw CUDA needs `-arch=sm_120`, and a failed launch is silent until `cudaGetLastError` is read.
- The spike had no free surface; a negative image doubles the wake sources (estimate about 9 ms for the same case, not measured).

- No solver code yet in this repo. Spike scripts and `SPIKE-REPORT.md`: `~/claude-scratch/2026-11-19/stack-spike/` (`kernels.py`, `panels.py`, `m4_step.py`, `raw.cu`).
- A closed-loop flight is a demonstration, never an acceptance check (user ruling of 2026-09-24, carried over).
- "Tick" is the consumer period; a "flow step" is one flow solve. Real time means wall time per flow step is not longer than its time step.

- `docs/superpowers/specs/2026-11-19-simulator-design.md` sections 6.1 to 6.4, 11 and 12.
- The lattice plus regularised bound vorticity plus particle wake is not validated in any source. It needs a tandem test against CFD.
- A design premise taken from a summary report was wrong three times in the first draft. Check each premise at the primary record or paper before it goes into the design.
- hydrosandbox2 has 1,044 commits on a local branch only.

- `docs/superpowers/specs/2026-11-19-simulator-design.md` sections 4 and 9. Checks: `~/claude-scratch/2026-11-19/hydrosandbox3-recon/` files L, M, N.
