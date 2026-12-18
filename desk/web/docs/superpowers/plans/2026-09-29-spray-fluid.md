# Spray v4 (Particle Fluid) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the v3 parcels and sheet mesh with the spike's particle fluid: Particles4All's PBF (vendored, MIT) on three's device, inline rooster-tail emission, hull contact, wave landing into the wake grid, and screen-space liquid rendering.

**Architecture:** `effects/fluid/p4a/` (vendored solver, raw WebGPU), `effects/fluid/fluid.ts` (wrapper: anchor, emitters, waves, hull, deposits → three storage buffers), `effects/fluid/surface.ts` (TSL ellipsoid splats, narrow-range filter, pipeline composite). Source of truth for code: the spike worktree `../fcs-webgui-spike-fluid` (`src/lib/sim/effects/fluid/p4a/*`, `p4aFluid.ts`, `ssfr.ts`), cleaned of debug flags (`nohull`, `fluidonly`, `st`, `fluiddbg`, `__fluid*`).

**Tech Stack:** three 0.186.1 WebGPU / TSL + raw WebGPU compute, Svelte 5, vitest.

**Spec:** `docs/superpowers/specs/2026-09-29-spray-fluid-design.md`

## Global Constraints

- Water displacement never changed; Atmosphere only; layers guarded; branch `beauty` checked before each commit; never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`; commit trailer `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` + `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`; vendored files keep the Particles4All MIT notice; restart the dev server before visual checks.

## Review Focus

1. Anchor shifts and far-from-origin precision (the boat ~100 km out): no jumps, no lost particles.
2. Level 0 / quality Low / a failed device: nothing runs or draws, no errors.
3. Emitters appearing / disappearing (strut leaves the water, pose jump): no bursts, no stale spawn.
4. The composite with the camera inside or right behind the spray; occlusion by the hull.
5. Buffer interop: three's storage buffers not yet created on the first frames (copies skipped, not crashed).

---

### Task 1: Vendored solver

**Files:** Create `src/lib/sim/effects/fluid/p4a/{sim.ts,wgsl.ts,LICENSE-Particles4All}` (from the spike), `p4a/calibrate.test.ts`.

**Produces:** `P4ASim` (step, setHull, setHullPose, setWave, setWake), `calibrate(d, ρ0)`, `MAX_EMITTERS`, `SPAWN_K_WGSL`.

- [ ] Extract `calibrate` as an export; test: a full lattice particle sums to ρ0 (mass), the rest denominator positive and finite, h = 2d.
- [ ] Copy the kernels; strip debug; commit.

### Task 2: Launch profiles + fluid wrapper

**Files:** modify `sheet.ts` (+ `Launch`, `FAN_LAUNCH`, `INLINE_LAUNCH`, launch parameter on `launchVelocity` / `spawnGrid`) + `sheet.test.ts`; create `fluid/fluid.ts` + `fluid/fluid.test.ts`.

**Produces:** `FluidSim` (pos, nrm three buffers, anchor, setHull, deposits, step), pure helpers `emitterPlan(bands, flowSpeeds, dt, layers, carry)` (cols / rows / counts / table) and `anchorFor(x, z, anchor)`.

- [ ] Tests: inline launch has no sideways component and 10° / 28° elevations; emitter plan counts = cols·rows·L, carry preserved, table starts cumulative; anchor re-snaps past 16 m in whole 32 m cells.
- [ ] Implement; commit.

### Task 3: Liquid surface

**Files:** create `fluid/surface.ts` (ellipsoid splat, thickness, narrow-range filter ×2, composite with scene-camera uniforms, takram light, sun direction); modify `RenderPipeline.svelte` (composite hook, rebuild on change).

- [ ] Visual: side / close views at ×1 against the eFoil photos; commit.

### Task 4: Wiring and removal

**Files:** modify `WaterEffects.svelte` (the fluid replaces the parcel spray and the sheet mesh; budgets Low 0 / Medium 16k / High 65k; guard; level 0 → no step, surface hidden), `sprayMath.ts` (budgets); delete `spray.ts`, `sprayGrid.ts` (+ test), `sheetMesh.ts` (+ test), parcel-only parts of `parcels.ts` (+ tests); README.

- [ ] Full suite green; svelte-check no new errors; visual ×1 / ×10 / inspect; frame time; commit.

### Task 5: Final review

- [ ] Fresh whole-branch reviewer; fix pass; ledger; workspace cleanup.
