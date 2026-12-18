# Wake Trail & Foam Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One world-fixed trail grid (turbulence furrow, surface foam, bubbles, landing ripples) fed by the struts, the spray's landings, the wake's breaking crests and the hull's wash, drawn with Poseidon's foam dynamics and detail texture; the spray's landings force the wave solver; capillarity; the run-up hump; the old foam retired.

**Architecture:** `src/lib/sim/effects/trail/` holds the constants, a CPU reference of one trail step, the pure source helpers, Poseidon's detail-texture baker and the GPU grid (`trailField.ts`, replacing `wakeField.ts`). The spectral wake's band gains the fold measure (free output channel), a splash-impulse deposit buffer merged into its pressure raster, and capillarity. The spray's finalize kernel deposits landing momentum into the strut band. `Water.svelte` draws the furrow (depth on the fine tile, roughness everywhere), bubbles, textured foam and the run-up hump.

**Tech Stack:** three 0.186.1 WebGPU / TSL compute, raw WebGPU (P4A spray), Svelte 5, vitest.

**Spec:** `docs/superpowers/specs/2026-09-27-wake-trail-foam-design.md`

## Global Constraints

- Branch `beauty`, checked before every commit; never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`.
- Commit trailer (every commit):
  `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>`
  `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`
- The sea is not changed; the furrow depth and the run-up hump are added to the displacement on the fine tile only and hidden by the exact-surface toggle (`wakeBands.height`).
- The water's fragment stage stays at 16 samplers: the trail texture takes the old wake texture's slot, the ripple texture is retired, the detail texture takes its slot.
- Vendored Poseidon code (the detail-texture baker, the accumulator's tent blur and constants) keeps its MIT notice; `static/THIRD_PARTY_NOTICES.txt` already lists Poseidon (add the files adapted).
- Restart the dev server before any visual check; Svelte MCP autofixer on every edited `.svelte` file.
- Spec constants (verbatim): T τ = 20 s; B τ = 3 s; F τ(F) = 2 s + 8 s·(1 − smoothstep(0.1, 0.6, F)); R τ = 0.15 s; lifetime floor 10⁻³ s; tent blend w = 2·D·dt / (0.5·dx²) capped at 0.3; D_T = 0.01, D_F = 0.004, D_B = 0.002 m²/s; F ≤ 8, T, B ≤ 1; furrow W = clamp(0.2 m + 2·t·U/5, 0.2 m, 0.5 m) × min(1, U/4); bubble width t + 0.03 m, strength 1 spraying / 0.4 not; landings F += 0.3·m/area, B += 0.6·m/area; breaking F += 5·max(0, f − 0.3)·dt; wash T = max(T, min(1, U/3)), F += 2·min(1, U/3)·dt; furrow depth −0.03 m·T; roughness + 0.35·T; normal tilt 0.15·T; run-up min(U²/2g, 0.5·chord), σ = chord/2; σ_surface = 0.072 N/m; trail grids Low 1024² @ 15 cm, Medium 1024² @ 7.5 cm, High 2048² @ 5 cm; the boat a quarter from the window's forward edge; display faded over the outer 8 %.
- The area-compensation gain is **FOAM_GAIN = 1.3** (computed during planning: a disk at twice the render threshold, spread 10 s at D_F, keeps 96 % of its white area at 1.3, 67 % at 1.0); Task 2's test pins it.

## Review Focus

1. A quality change mid-flight: the trail texture is swapped behind the water's one texture node, the old grid disposed, no validation errors (pinned in Task 4: `TrailField.dispose` test on a fake renderer, texture node value swap test).
2. The foam & wake level to 0 and back: nothing runs at 0; back from 0 the grid is cleared (no stale foam reappearing) (pinned in Task 4: `trailResumed` test).
3. The boat ~100 km out: the fine tile's trail lookup exact (pinned in Task 2: `fineTrailOffset` precision test).
4. More than 8 surface-piercing parts, or none: stamps capped at 8, none → no stamps, no errors (pinned in Task 2: `packStruts` cap and empty tests).
5. The spray at level 0 while the wake runs: no splash impulses (pinned in Task 5: `WakeInput.splashOn` false → the band frame's `splash` false, fake-renderer test).

---

### Task 1: Solver additions — capillarity, the fold measure, splash impulses

**Files:**
- Modify: `src/lib/sim/effects/wake/params.ts`, `src/lib/sim/effects/wake/reference.ts`, `src/lib/sim/effects/wake/band.ts`, `src/lib/sim/effects/wake/wake.ts`
- Test: `src/lib/sim/effects/wake/reference.test.ts`, `src/lib/sim/effects/wake/band.test.ts`, `src/lib/sim/effects/wake/wake.test.ts`

**Interfaces:**
- Produces: `SIGMA_TENSION = 0.072`; `RefBand.fold(): Float64Array` (IFFT of |k|·η̂); `RefBand.kickImpulse(I: Float64Array)` (φ̂ −= Î/ρ); `modeTable` with ω = √(K·(g + σk²/ρ)); `GpuBand.splashBuffer` (atomic u32 per cell, × 10⁶ N·s); `BandFrame.splash: boolean`; the band texture's w channel = the fold measure; `WakeInput.splashOn: boolean`.

- [ ] **Step 1: Write the failing tests** (append to `reference.test.ts`)

```ts
describe('capillarity, the fold measure, splash impulses', () => {
    it('ω² = (g·k + σ·k³/ρ) in deep water (capillary-gravity)', () => {
        const b = new RefBand(64, 64, 0.02, { gamma0: 0, gammaHigh: 0 });
        const i = b.index(32 + 10, 32), k = (10 * 2 * Math.PI) / 1.28;
        expect(b.omega(i) ** 2).toBeCloseTo(9.81 * k + (0.072 * k ** 3) / 1000, 6);
    });
    it('the fold measure of a sine is its steepness a·k·cos(kx)', () => {
        const n = 64, dx = 0.25, b = new RefBand(n, n, dx), k = (2 * Math.PI * 4) / (n * dx), a = 0.05;
        const f = new Float64Array(n * n);
        for (let z = 0; z < n; z++) for (let x = 0; x < n; x++) f[x + z * n] = a * Math.cos(k * x * dx);
        b.fromEta(f);
        const fold = b.fold();
        for (let x = 0; x < n; x++) expect(fold[x]).toBeCloseTo(a * k * Math.cos(k * x * dx), 6);
    });
    it('a splash impulse opens a crater first, then radiates rings', () => {
        const n = 128, dx = 0.02, b = new RefBand(n, n, dx, { gamma0: 0, gammaHigh: 0 });
        const I = new Float64Array(n * n), c = n / 2;
        for (let z = 0; z < n; z++) for (let x = 0; x < n; x++)
            I[x + z * n] = (1e-3 / (2 * Math.PI * 0.02 ** 2)) * Math.exp(-(((x - c) * dx) ** 2 + ((z - c) * dx) ** 2) / (2 * 0.02 ** 2));
        b.kickImpulse(I);
        const none = b.forcing([]);
        for (let s = 0; s < 5; s++) b.step(none, 0.01);
        expect(b.eta()[c + c * n]).toBeLessThan(0);                     // the crater
        for (let s = 0; s < 25; s++) b.step(none, 0.01);
        const eta = b.eta();
        let crossings = 0;
        for (let x = c + 3; x < n - 2; x++) if (Math.sign(eta[x + c * n]) !== Math.sign(eta[x + 1 + c * n])) crossings++;
        expect(crossings).toBeGreaterThanOrEqual(2);                     // rings
    });
});
```

In `band.test.ts` add:

```ts
    it('capillarity: ω² = K·(g + σk²/ρ)', () => {
        const t = modeTable(64, 0.02, Infinity), i = (32 + 10) + 32 * 64, k = (10 * 2 * Math.PI) / 1.28;
        expect(t[4 * i + 3] ** 2).toBeCloseTo(k * (9.81 + (0.072 * k * k) / 1000), 2);
    });
```

In `wake.test.ts` (the fake-renderer block) add, spying on the band's step:

```ts
    it('splash impulses only while the spray runs (splashOn → the strut band frame)', async () => {
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush();
        w.ready = true;
        const step = vi.spyOn(GpuBand.prototype, 'step');
        w.step(renderer, { ...input(0, 0), splashOn: false });
        expect(step.mock.calls.every(([, f]) => f.splash === false)).toBe(true);
        step.mockClear();
        w.step(renderer, { ...input(0, 0), splashOn: true });
        expect(step.mock.calls.map(([, f]) => f.splash)).toEqual([false, true]);   // broad, strut
        step.mockRestore();
        w.dispose();
    });
```

(`input()` in that block gains `splashOn: false`.)

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/wake/`
Expected: FAIL — `omega` without the capillary term, `fold` / `kickImpulse` not functions, `splash` undefined.

- [ ] **Step 3: Implement**

`params.ts`: `export const SIGMA_TENSION = 0.072;   // N/m: capillarity in the dispersion`.

`reference.ts`:
- add `private readonly ge: Float64Array;` (allocated with the others) and in the constructor loop `const ge = G + (SIGMA_TENSION * k * k) / this.rho; this.ge[i] = ge; this.w[i] = Math.sqrt(K * ge);` (replacing `Math.sqrt(G * K)`; move the `this.rho` assignment before the loop). The rotation already uses `a = K/ω`, whose inverse is ω/K = ge/ω: unchanged.
- `energy()`: `0.5 * (this.ge[i] * (er² + ei²) + K * (pr² + pi²))`.
- add

```ts
    /** IFFT(|k|·η̂): the fold measure (the steepness a·k·cos of a sine; where waves fold, it exceeds ≈ 0.3). */
    fold(): Float64Array {
        const { nx, nz } = this, n = nx * nz, re = new Float64Array(n), im = new Float64Array(n);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            re[j] = this.er[i] * this.kk[i]; im[j] = this.ei[i] * this.kk[i];
        }
        fft2(re, im, nx, nz, +1);
        return re;
    }

    /** A pressure impulse I (N·s/m², physical): φ̂ −= Î/ρ. */
    kickImpulse(I: Float64Array): void {
        const { nx, nz } = this, n = nx * nz, re = Float64Array.from(I), im = new Float64Array(n);
        fft2(re, im, nx, nz, -1);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            if (this.dead[i]) continue;
            this.pr[i] -= re[j] / n / this.rho; this.pi[i] -= im[j] / n / this.rho;
        }
    }
```

`band.ts`:
- `modeTable`: `out[o + 3] = Math.sqrt(K * (G + (SIGMA_TENSION * k * k) / RHO));` (import `SIGMA_TENSION`).
- `packOut`: the second lane becomes i·(kz + |k|)·η̂ (∂η/∂z in its real part, the fold in its imaginary part):

```ts
            const kk = sqrt(md.x.mul(md.x).add(md.y.mul(md.y))), kzk = md.y.add(kk);
            const A = st.xy.mul(float(1).sub(md.x)), Bz = vec2(st.y.mul(kzk).negate(), st.x.mul(kzk));
```

- `writeOut`: `textureStore(texture as any, uvec2(x, z), vec4(v.x, v.y, v.z, v.w));`
- the splash buffer and the merged pressure raster: add `readonly splashBuffer: any;` = `instancedArray(NN, 'uint').toAtomic()` (import `instancedArray`, `atomicLoad`, `atomicStore`); uniforms `splashOn: uniform(0)`, `pressureOn: uniform(0)`, `invDtFrame: uniform(60)`; rename `hullRaster` → `pressureRaster` and its body's last lines become

```ts
            const hullP = select(inside.and(bottom.lessThan(1e5)), max(float(0), sea.sub(yb)).mul(RHO * G), float(0));
            const dep = float(atomicLoad(this.splashBuffer.element(instanceIndex)) as any).mul(1e-6);
            atomicStore(this.splashBuffer.element(instanceIndex), 0);
            const splashP = dep.div(dx * dx).mul(u.invDtFrame);          // N·s per cell → Pa over the frame
            B.element(instanceIndex).assign(vec4(select(u.hullOn.greaterThan(0.5), hullP, float(0)).add(select(u.splashOn.greaterThan(0.5), splashP, float(0))), 0, 0, 0));
```

  rename `hullStore` → `pressureStore`; in `forcing` the pressure spectrum is added when `u.pressureOn > 0.5` (rename `hullOn` in that kernel only: `pressureOn` = hull || splash; keep `hullOn` for the raster's hull term).
- `BandFrame` gains `splash: boolean`; `step()`:

```ts
        u.hullOn.value = f.hull ? 1 : 0;
        u.splashOn.value = f.splash ? 1 : 0;
        u.pressureOn.value = f.hull || f.splash ? 1 : 0;
        u.invDtFrame.value = f.dt > 0 ? 1 / f.dt : 0;
        if (f.hull) { /* the existing hull uniform updates */ }
        if (f.hull || f.splash) list.push(k.pressureRaster, ...this.fftFwd, k.pressureStore);
```

  (when there is no hull, `toMap` etc. keep their last values: the raster's hull term is gated by `hullOn`). `dispose()` also disposes `splashBuffer`.

`wake.ts`: `WakeInput` gains `splashOn: boolean`; the band frame passes `splash: f.splashOn && band.spec.split === 'strut'`.

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/effects/wake/ && npx svelte-check --threshold error 2>&1 | tail -2`
Expected: PASS (all wake tests, the existing free-mode / energy tests included — they use `omega(i)` and the capillary energy); svelte-check at the 7 known errors (update `WaterEffects.svelte`'s `spectral.step` call with `splashOn: levels.spray > 0 && !!fluid`).

- [ ] **Step 5: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/wake/ src/lib/sim/components/WaterEffects.svelte
git commit -m "wake: capillarity in the dispersion, the fold measure in the band texture's free channel, splash impulses merged into the pressure raster" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 2: Trail constants, CPU reference and sources

**Files:**
- Create: `src/lib/sim/effects/trail/params.ts`, `src/lib/sim/effects/trail/reference.ts`, `src/lib/sim/effects/trail/sources.ts`
- Test: `src/lib/sim/effects/trail/reference.test.ts`, `src/lib/sim/effects/trail/sources.test.ts`

**Interfaces:**
- Produces (`params.ts`): `TRAIL_SPECS: Record<QualityLevel, { n: number; dx: number; furrow: boolean }>`, `TRAIL_AHEAD = 0.25`, `TAU_T = 20`, `TAU_B = 3`, `TAU_R = 0.15`, `TAU_FLOOR = 1e-3`, `tauFoam(f)`, `D_T = 0.01`, `D_F = 0.004`, `D_B = 0.002`, `BLUR_W_MAX = 0.3`, `blurWeight(D, dt, dx)`, `F_MAX = 8`, `FOAM_GAIN = 1.3`, `FOAM_PER_KG = 0.3`, `BUBBLE_PER_KG = 0.6`, `RIPPLE_PER_KG = 9`, `DEPOSIT_SCALE = 1e-6`, `BUBBLE_PER_FOAM_DEPOSIT`, `FOLD_BREAK = 0.3`, `BREAK_RATE = 5`, `WASH_RATE = 2`, `FURROW_DEPTH = 0.03`, `ROUGH_T = 0.35`, `TILT_T = 0.15`, `EDGE_FADE = 0.08`, `RENDER_FOAM = 0.3`, `MAX_STRUT_STAMPS = 8`.
- Produces (`reference.ts`): `tent(field, n): Float64Array` (toroidal 3×3 tent), `class RefTrail(n, dx, opts?: { decay?: boolean })` with `T, F, B, R: Float64Array` and `step(dt)`.
- Produces (`sources.ts`): `furrowWidth(t, U)`, `furrowStrength(U)`, `bubbleWidth(t)`, `bubbleStrength(sprays)`, `washStrength(U)`, `breakingRate(fold)`, `landingDeposits(mass, dx)` → `{ foam, ripple }` (foam already × FOAM_GAIN), `runupHeight(U, chord)`, `trailOrigin(bx, bz, fx, fz, spec)` → `[ox, oz]` (cells, integers), `fineTrailOffset(x, z, spec)` → `[u, v]` (the tile centre modulo the texture period, f64-reduced), `packStruts(struts, originM: [number, number], out: Float32Array)` → count (≤ 8; 8 floats per strut: x0, z0, x1, z1 window-relative, σ_T, s_T, σ_B, s_B), `trailResumed(prev, level)`.

- [ ] **Step 1: Write the failing tests**

`reference.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { BLUR_W_MAX, D_F, D_T, FOAM_GAIN, RENDER_FOAM, TAU_B, TAU_T, blurWeight, tauFoam } from './params';
import { RefTrail, tent } from './reference';

describe('trail decay', () => {
    it('T and B at their lifetimes; F from 2 s dense to 10 s thin', () => {
        const r = new RefTrail(8, 0.05);
        r.T.fill(1); r.B.fill(1);
        for (let s = 0; s < 1200; s++) r.step(1 / 60);                   // 20 s
        expect(r.T[0]).toBeCloseTo(Math.exp(-20 / TAU_T), 3);
        expect(r.B[0]).toBeCloseTo(Math.exp(-20 / TAU_B), 3);
        expect(tauFoam(1)).toBeCloseTo(2, 9);
        expect(tauFoam(0.05)).toBeCloseTo(10, 9);
        expect(tauFoam(0.3)).toBeGreaterThan(tauFoam(0.5));
    });
});

describe('trail spread (Poseidon tent, physical diffusion)', () => {
    it('the tent conserves the total', () => {
        const n = 32, f = new Float64Array(n * n).map((_, i) => (i * 7919) % 13);
        const t = tent(f, n);
        expect(t.reduce((a, b) => a + b, 0)).toBeCloseTo(f.reduce((a, b) => a + b, 0), 9);
    });
    it('variance grows at 2·D per second whatever the cell size and frame rate', () => {
        for (const [dx, dt] of [[0.05, 1 / 60], [0.1, 1 / 30]] as const) {
            const n = 128, r = new RefTrail(n, dx, { decay: false });
            r.T[n / 2 + (n / 2) * n] = 1;
            for (let s = 0; s < Math.round(2 / dt); s++) r.step(dt);         // 2 s
            let m2 = 0, sum = 0;
            for (let z = 0; z < n; z++) for (let x = 0; x < n; x++) {
                const v = r.T[x + z * n]; sum += v; m2 += v * ((x - n / 2) * dx) ** 2;
            }
            expect(m2 / sum / (2 * D_T * 2)).toBeCloseTo(1, 1);
        }
    });
    it('the blend weight never exceeds 0.3', () => {
        expect(blurWeight(1, 1, 0.01)).toBe(BLUR_W_MAX);
    });
});

describe('foam area compensation (FOAM_GAIN)', () => {
    it("a disk at twice the render threshold keeps 90–110 % of its white area after 10 s of spread", () => {
        const n = 256, dx = 0.05, r = new RefTrail(n, dx, { decay: false });
        let area0 = 0;
        for (let z = 0; z < n; z++) for (let x = 0; x < n; x++) {
            const d = Math.hypot((x - n / 2) * dx, (z - n / 2) * dx);
            const f = 2 * RENDER_FOAM * Math.min(1, Math.max(0, (0.55 - d) / 0.1));
            if (f > RENDER_FOAM) area0++;
            r.F[x + z * n] = FOAM_GAIN * f;
        }
        for (let s = 0; s < 600; s++) r.step(1 / 60);
        const area = r.F.filter((v) => v > RENDER_FOAM).length;
        expect(area / area0).toBeGreaterThan(0.9);
        expect(area / area0).toBeLessThan(1.1);
        void D_F;
    });
});
```

`sources.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { BREAK_RATE, FOAM_GAIN, MAX_STRUT_STAMPS, TRAIL_SPECS } from './params';
import {
    breakingRate, bubbleStrength, bubbleWidth, fineTrailOffset, furrowStrength, furrowWidth, landingDeposits, packStruts,
    runupHeight, trailOrigin, trailResumed, washStrength,
} from './sources';

describe('strut stamps', () => {
    it('the furrow is 20–50 cm wide with thickness × speed, none at rest', () => {
        expect(furrowWidth(0.012, 8)).toBeCloseTo(0.2 + (2 * 0.012 * 8) / 5, 9);
        expect(furrowWidth(0.2, 15)).toBe(0.5);
        expect(furrowWidth(0.001, 1)).toBe(0.2);
        expect(furrowStrength(0)).toBe(0);
        expect(furrowStrength(8)).toBe(1);
    });
    it('the bubble line is narrow, stronger when the strut sprays', () => {
        expect(bubbleWidth(0.012)).toBeCloseTo(0.042, 9);
        expect(bubbleStrength(true)).toBe(1);
        expect(bubbleStrength(false)).toBe(0.4);
    });
    it('packs ≤ 8 struts window-relative; none → 0', () => {
        const s = { point: new Vector3(10, 0, 5), prev: new Vector3(9.9, 0, 5), thickness: 0.012, flowSpeed: 8, chord: 0.1, chordDir: new Vector3(1, 0, 0), sprays: true };
        const out = new Float32Array(8 * MAX_STRUT_STAMPS);
        expect(packStruts([], [0, 0], out)).toBe(0);
        expect(packStruts(Array(12).fill(s), [8, 4], out)).toBe(MAX_STRUT_STAMPS);
        // trailing edge = point + chordDir·chord/2
        expect([...out.slice(0, 4)].map((v) => +v.toFixed(4))).toEqual([1.95, 1, 2.05, 1]);
        expect(out[4]).toBeCloseTo(furrowWidth(0.012, 8) / 4, 6);                       // σ_T = W/4
        expect(out[5]).toBe(1);
        expect(out[6]).toBeCloseTo(bubbleWidth(0.012) / 4, 6);
        expect(out[7]).toBe(1);
    });
});

describe('other sources', () => {
    it('hull wash grows with speed; breaking starts at a fold of 0.3', () => {
        expect(washStrength(1.5)).toBeCloseTo(0.5, 9);
        expect(washStrength(6)).toBe(1);
        expect(breakingRate(0.25)).toBe(0);
        expect(breakingRate(0.5)).toBeCloseTo(BREAK_RATE * 0.2, 9);
    });
    it('landings: foam 0.3 / kg / m² × the area gain, ripple as before', () => {
        const d = landingDeposits(0.01, 0.05);
        expect(d.foam).toBeCloseTo((FOAM_GAIN * 0.3 * 0.01) / 0.0025, 9);
        expect(d.ripple).toBeCloseTo((9 * 0.01) / 0.0025, 9);
    });
    it('run-up: half a chord at speed, U²/2g slow', () => {
        expect(runupHeight(8, 0.1)).toBeCloseTo(0.05, 9);
        expect(runupHeight(0.5, 0.1)).toBeCloseTo(0.25 / 19.62, 9);
    });
});

describe('window', () => {
    it('the boat a quarter from the forward edge (integer cells)', () => {
        const spec = TRAIL_SPECS.high, L = spec.n * spec.dx;
        const [ox, oz] = trailOrigin(100, 50, 1, 0, spec);
        expect(ox).toBe(Math.floor((100 - 0.25 * L) / spec.dx) - spec.n / 2);
        expect(oz).toBe(Math.floor(50 / spec.dx) - spec.n / 2);
    });
    it('the fine tile lookup offset is exact 100 km out (Review Focus 3)', () => {
        const spec = TRAIL_SPECS.high, L = spec.n * spec.dx, x = 100003.456789;
        const [u] = fineTrailOffset(x, 0, spec);
        expect(Math.abs(u - (x - Math.floor(x / L) * L))).toBeLessThan(1e-4);
    });
    it('back from level 0 the grid restarts (Review Focus 2)', () => {
        expect(trailResumed(0, 1)).toBe(true);
        expect(trailResumed(1, 1)).toBe(false);
        expect(trailResumed(1, 0)).toBe(false);
    });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/trail/`
Expected: FAIL — modules unresolved.

- [ ] **Step 3: Implement**

`params.ts`:

```ts
// The wake trail & foam layer's constants (spec 2026-09-27-wake-trail-foam-design.md).
import type { QualityLevel } from '$lib/sim/stores/renderQuality';

export const TRAIL_SPECS: Record<QualityLevel, { n: number; dx: number; furrow: boolean }> = {
    low: { n: 1024, dx: 0.15, furrow: false },
    medium: { n: 1024, dx: 0.075, furrow: true },
    high: { n: 2048, dx: 0.05, furrow: true },
};
/** The boat's place in the window: this fraction of it from the forward edge. */
export const TRAIL_AHEAD = 0.25;
export const TAU_T = 20;
export const TAU_B = 3;
export const TAU_R = 0.15;
export const TAU_FLOOR = 1e-3;
const smooth01 = (u: number) => { const t = Math.min(1, Math.max(0, u)); return t * t * (3 - 2 * t); };
/** Foam lifetime (s): dense crest foam (stage A) 2 s, the lace it leaves (stage B) 10 s. */
export const tauFoam = (f: number): number => 2 + 8 * (1 - smooth01((f - 0.1) / 0.5));
export const D_T = 0.01;
export const D_F = 0.004;
export const D_B = 0.002;
/** Poseidon's cap on the per-step tent blend. */
export const BLUR_W_MAX = 0.3;
/** Tent blend weight for a diffusion D (m²/s): the tent adds 0.5 texel² of variance per full blend. */
export const blurWeight = (D: number, dt: number, dx: number): number => Math.min((2 * D * dt) / (0.5 * dx * dx), BLUR_W_MAX);
export const F_MAX = 8;
/** Area compensation on injected foam (blurring keeps the white area, not only the integral). */
export const FOAM_GAIN = 1.3;
export const FOAM_PER_KG = 0.3;
export const BUBBLE_PER_KG = 0.6;
export const RIPPLE_PER_KG = 9;
/** Atomic deposits hold amounts × 10⁶ as u32. */
export const DEPOSIT_SCALE = 1e-6;
/** Bubbles per unit of the foam deposit (which already carries FOAM_GAIN). */
export const BUBBLE_PER_FOAM_DEPOSIT = BUBBLE_PER_KG / (FOAM_PER_KG * FOAM_GAIN);
export const FOLD_BREAK = 0.3;
export const BREAK_RATE = 5;
export const WASH_RATE = 2;
export const FURROW_DEPTH = 0.03;
export const ROUGH_T = 0.35;
export const TILT_T = 0.15;
export const EDGE_FADE = 0.08;
/** The foam level the render starts to draw white at (the area test's threshold). */
export const RENDER_FOAM = 0.3;
export const MAX_STRUT_STAMPS = 8;
```

`reference.ts`:

```ts
// CPU reference of one trail step (tests only): Poseidon's tent spread blended at the physical
// diffusion, then decay, per channel — as trailField.ts on the GPU.
import { D_B, D_F, D_T, TAU_B, TAU_FLOOR, TAU_R, TAU_T, blurWeight, tauFoam } from './params';

/** Toroidal 3×3 tent: centre 0.25, edges 0.125, corners 0.0625 (second moment 0.5 texel²). */
export function tent(f: Float64Array, n: number): Float64Array {
    const out = new Float64Array(f.length), at = (x: number, z: number) => f[((z + n) % n) * n + ((x + n) % n)];
    for (let z = 0; z < n; z++) for (let x = 0; x < n; x++)
        out[x + z * n] = 0.25 * at(x, z) + 0.125 * (at(x + 1, z) + at(x - 1, z) + at(x, z + 1) + at(x, z - 1))
            + 0.0625 * (at(x + 1, z + 1) + at(x - 1, z + 1) + at(x + 1, z - 1) + at(x - 1, z - 1));
    return out;
}

export class RefTrail {
    readonly T: Float64Array; readonly F: Float64Array; readonly B: Float64Array; readonly R: Float64Array;
    private readonly decay: boolean;
    constructor(readonly n: number, readonly dx: number, opts: { decay?: boolean } = {}) {
        this.T = new Float64Array(n * n); this.F = new Float64Array(n * n); this.B = new Float64Array(n * n); this.R = new Float64Array(n * n);
        this.decay = opts.decay ?? true;
    }
    step(dt: number): void {
        const blend = (f: Float64Array, D: number) => {
            const w = blurWeight(D, dt, this.dx), t = tent(f, this.n);
            for (let i = 0; i < f.length; i++) f[i] += (t[i] - f[i]) * w;
        };
        blend(this.T, D_T); blend(this.F, D_F); blend(this.B, D_B);
        if (!this.decay) return;
        const k = (tau: number) => Math.exp(-dt / Math.max(tau, TAU_FLOOR));
        for (let i = 0; i < this.T.length; i++) {
            this.T[i] *= k(TAU_T); this.B[i] *= k(TAU_B); this.R[i] *= k(TAU_R); this.F[i] *= k(tauFoam(this.F[i]));
        }
    }
}
```

`sources.ts`:

```ts
// The trail's sources (pure): the struts' furrow and bubble line, hull wash, breaking, landings,
// the run-up hump; the window and its precise lookups.
import { BREAK_RATE, FOAM_GAIN, FOAM_PER_KG, FOLD_BREAK, MAX_STRUT_STAMPS, RIPPLE_PER_KG, TRAIL_AHEAD } from './params';

export const furrowWidth = (t: number, U: number): number => Math.min(0.5, Math.max(0.2, 0.2 + (2 * t * Math.max(U, 0)) / 5));
export const furrowStrength = (U: number): number => Math.min(1, Math.max(U, 0) / 4);
export const bubbleWidth = (t: number): number => t + 0.03;
export const bubbleStrength = (sprays: boolean): number => (sprays ? 1 : 0.4);
export const washStrength = (U: number): number => Math.min(1, Math.max(U, 0) / 3);
export const breakingRate = (fold: number): number => BREAK_RATE * Math.max(0, fold - FOLD_BREAK);
/** One landing of mass m (kg) in a cell of size dx (m): foam (× the area gain) and ripple intensity. */
export const landingDeposits = (m: number, dx: number): { foam: number; ripple: number } => ({
    foam: (FOAM_GAIN * FOAM_PER_KG * m) / (dx * dx),
    ripple: (RIPPLE_PER_KG * m) / (dx * dx),
});
export const runupHeight = (U: number, chord: number): number => Math.min((U * U) / (2 * 9.81), 0.5 * chord);

export interface TrailSpec { n: number; dx: number; furrow: boolean }
/** The window's cell-0 corner (integer cells): the boat TRAIL_AHEAD of the box from its forward edge. */
export function trailOrigin(bx: number, bz: number, fx: number, fz: number, spec: TrailSpec): [number, number] {
    const back = (0.5 - TRAIL_AHEAD) * spec.n * spec.dx;
    return [Math.floor((bx - fx * back) / spec.dx) - spec.n / 2, Math.floor((bz - fz * back) / spec.dx) - spec.n / 2];
}
/** A world point modulo the texture's period (f64): the fine tile samples uv = (local + this) / L. */
export function fineTrailOffset(x: number, z: number, spec: TrailSpec): [number, number] {
    const L = spec.n * spec.dx;
    return [Math.fround(x - Math.floor(x / L) * L), Math.fround(z - Math.floor(z / L) * L)];
}

export interface StrutStamp {
    point: { x: number; z: number }; prev: { x: number; z: number }; chordDir: { x: number; z: number };
    chord: number; thickness: number; flowSpeed: number; sprays: boolean;
}
/** ≤ 8 struts, window-relative (origin in metres, f64): trailing-edge segment, then σ_T, s_T, σ_B, s_B. */
export function packStruts(struts: readonly StrutStamp[], originM: [number, number], out: Float32Array): number {
    const n = Math.min(struts.length, MAX_STRUT_STAMPS);
    for (let j = 0; j < n; j++) {
        const s = struts[j], h = s.chord / 2, o = 8 * j;
        out[o] = s.prev.x + s.chordDir.x * h - originM[0]; out[o + 1] = s.prev.z + s.chordDir.z * h - originM[1];
        out[o + 2] = s.point.x + s.chordDir.x * h - originM[0]; out[o + 3] = s.point.z + s.chordDir.z * h - originM[1];
        out[o + 4] = furrowWidth(s.thickness, s.flowSpeed) / 4; out[o + 5] = furrowStrength(s.flowSpeed);
        out[o + 6] = bubbleWidth(s.thickness) / 4; out[o + 7] = bubbleStrength(s.sprays) * furrowStrength(s.flowSpeed);
    }
    return n;
}

export const trailResumed = (prev: number, level: number): boolean => prev <= 0 && level > 0;
```

(σ = W/4 makes the Gaussian's ±2σ span the full width W. The bubble strength also fades at rest: the test's U = 8 gives 1.)

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/effects/trail/`
Expected: PASS. If the area test misses 90–110 %, that is a finding about the gain calibration (the planning computation gave 96 % with this exact disk and tent) — debug the reference's tent / blend before touching `FOAM_GAIN`.

- [ ] **Step 5: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/trail/
git commit -m "trail: constants, CPU reference (Poseidon's tent spread at a physical diffusion, two-stage foam decay, area gain 1.3) and the pure sources" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 3: Poseidon's detail texture

**Files:**
- Create: `src/lib/sim/effects/trail/detailTexture.ts` (vendored from Poseidon `src/ocean/detailTexture.js`, MIT)
- Modify: `static/THIRD_PARTY_NOTICES.txt` (the Poseidon entry lists the files adapted)
- Test: `src/lib/sim/effects/trail/detailTexture.test.ts`

**Interfaces:**
- Produces: `bakeDetail(size?: number, octaves?: number, persistence?: number): Uint8Array` (RGBA8: R coarse cellular, G fine cellular, B low-frequency fbm, A higher-frequency fbm; mean ≈ 0.409·255), `makeDetailTexture(size?: number): DataTexture`.

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { bakeDetail } from './detailTexture';

describe('detail texture (Poseidon)', () => {
    const size = 128, d = bakeDetail(size);
    const at = (x: number, y: number, c: number) => d[(y * size + x) * 4 + c];
    it('tiles seamlessly: the wrap step is no larger than an ordinary neighbour step', () => {
        for (let c = 0; c < 4; c++) {
            let wrap = 0, inner = 0;
            for (let y = 0; y < size; y++) {
                wrap += Math.abs(at(size - 1, y, c) - at(0, y, c));
                inner += Math.abs(at(size / 2, y, c) - at(size / 2 + 1, y, c));
            }
            expect(wrap).toBeLessThan(2 * inner + size);
        }
    });
    it('each channel is centred near 0.41 of full scale', () => {
        for (let c = 0; c < 4; c++) {
            let s = 0;
            for (let i = 0; i < size * size; i++) s += d[i * 4 + c];
            expect(s / (size * size) / 255).toBeGreaterThan(0.35);
            expect(s / (size * size) / 255).toBeLessThan(0.47);
        }
    });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/trail/detailTexture.test.ts`
Expected: FAIL — module unresolved.

- [ ] **Step 3: Vendor the baker**

Create `detailTexture.ts`: a header with Poseidon's MIT notice (as `wake/fft.ts`'s) and the note "adapted from Poseidon src/ocean/detailTexture.js: split into `bakeDetail` (the RGBA8 data, pure) and `makeDetailTexture` (the three texture)"; then Poseidon's code verbatim from `TARGET_MEAN` through the per-texel loop (constants `TARGET_MEAN = 0.4089`, `TARGET_STD = 0.1328`, `CELL_COUNT_COARSE = 5`, `CELL_COUNT_FINE = 11`, `RADIUS_SIGMA = 0.45`, `cellularField`, `renormalise`, the fbm octave sum and its normalisation, `clamp255`), typed (`Float32Array`, `number`), returning `data` from `bakeDetail(size = 512, octaves = 5, persistence = 0.68)`, and

```ts
export function makeDetailTexture(size = 512): DataTexture {
    const tex = new DataTexture(bakeDetail(size), size, size, RGBAFormat, UnsignedByteType);
    tex.wrapS = tex.wrapT = RepeatWrapping;
    tex.magFilter = LinearFilter;
    tex.minFilter = LinearMipmapLinearFilter;
    tex.generateMipmaps = true;
    tex.needsUpdate = true;
    return tex;
}
```

(imports from `three`: `DataTexture, LinearFilter, LinearMipmapLinearFilter, RGBAFormat, RepeatWrapping, UnsignedByteType`.) The source to copy is Poseidon's `src/ocean/detailTexture.js` lines 30–237 (`gh api repos/owenyuwono/poseidon/contents/src/ocean/detailTexture.js --jq .content | base64 -d`).

In `static/THIRD_PARTY_NOTICES.txt`, the Poseidon entry's description becomes: "GPU FFT (src/ocean/fft.js), the foam accumulator's tent spread and constants (src/ocean/maps.js) and the detail-texture baker (src/ocean/detailTexture.js), adapted in src/lib/sim/effects/wake/fft.ts and src/lib/sim/effects/trail/."

- [ ] **Step 4: Run the test**

Run: `npx vitest run src/lib/sim/effects/trail/detailTexture.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/trail/detailTexture.ts src/lib/sim/effects/trail/detailTexture.test.ts static/THIRD_PARTY_NOTICES.txt
git commit -m "trail: Poseidon's detail texture (cellular foam holes + fbm streaks, vendored, MIT)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 4: The GPU trail field and its wiring (the old foam grid retired)

**Files:**
- Create: `src/lib/sim/effects/trail/trailField.ts`
- Test: `src/lib/sim/effects/trail/trailField.test.ts` (fake renderer)
- Modify: `src/lib/sim/effects/waterHooks.ts` (the trail texture node + uniforms + `trailSample` / `trailSampleFine`; the detail node; the wake / ripple textures and `wakeSample` / `rippleSample` removed)
- Modify: `src/lib/sim/components/WaterEffects.svelte` (TrailField per quality, fed each frame after the spectral wake; resume clear; deposits to the spray)
- Modify: `src/lib/sim/effects/fluid/fluid.ts` (imports `landingDeposits`, `DEPOSIT_SCALE` from `trail/sources` / `trail/params`)
- Delete: `src/lib/sim/effects/wakeField.ts`, `src/lib/sim/effects/wakeStamp.test.ts`; `wakeGrid.ts` loses `GRID_N` (its `wrap` / `windowOrigin` / `worldCell` stay with their tests)

**Interfaces:**
- Consumes: Task 2 (`TRAIL_SPECS`, the constants, `packStruts`, `trailOrigin`, `fineTrailOffset`, `trailResumed`, `washStrength`, `breakingRate`), Task 3 (`makeDetailTexture`), Task 1 (band textures' w = fold), `wakeBands` (band slots: `texture`, `size`, `originF64`, `dx`, `n`, `on`), `HullMapLike`, `hullWet`, `smoothForward`, `offsetF32`.
- Produces:
  - `class TrailField(spec: TrailSpec)` with `readonly n`, `readonly dx`, `readonly depositBuffer`, `readonly rippleBuffer`, `readonly texture: StorageTexture`, `step(renderer, frame: TrailFrame)`, `clear()`, `dispose()`
  - `interface TrailFrame { dt; boat: Vector3; velocity: Vector3; struts: readonly StrutStamp[]; hull: { map: HullMapLike; pose: Matrix4; wet: boolean } | null; speed: number }`
  - `waterHooks.trail`: `{ tex (base TextureNode), dx, n, center: Vector2 uniform, on, fineOffset: Vector2 uniform }`, `trailSample(xz)` (world, repeat), `trailSampleFine(local)` (fine tile), `waterHooks.detail` (base TextureNode)

- [ ] **Step 1: Write the failing test** (`trailField.test.ts`, fake renderer as `wake.test.ts`)

```ts
import { describe, expect, it, vi } from 'vitest';
import { Vector3 } from 'three';
import { TrailField } from './trailField';
import { TRAIL_SPECS } from './params';
import { trail } from '$lib/sim/effects/waterHooks';

const renderer: any = { compute: vi.fn(), getArrayBufferAsync: async () => new ArrayBuffer(16), backend: { device: null } };
const frame = (x: number) => ({ dt: 1 / 60, boat: new Vector3(x, 0, 0), velocity: new Vector3(8, 0, 0), struts: [], hull: null, speed: 8 });

describe('TrailField (Review Focus 1)', () => {
    it("points the water's trail texture node at its texture, and a rebuilt field (quality change) at the new one", () => {
        const a = new TrailField(TRAIL_SPECS.medium);
        expect(trail.tex.value).toBe(a.texture);
        const b = new TrailField(TRAIL_SPECS.high);
        a.dispose();
        expect(trail.tex.value).toBe(b.texture);
        expect(trail.n.value).toBe(2048);
        b.dispose();
    });
    it('steps with one compute call per frame and turns the layer on', () => {
        const f = new TrailField(TRAIL_SPECS.low);
        renderer.compute.mockClear();
        f.step(renderer, frame(0));
        expect(renderer.compute).toHaveBeenCalledTimes(1);
        expect(trail.on.value).toBe(1);
        f.dispose();
        expect(trail.on.value).toBe(0);
    });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/trail/trailField.test.ts`
Expected: FAIL — `./trailField` unresolved; `trail` not exported by waterHooks.

- [ ] **Step 3: waterHooks** (replace the wake / ripple textures and samplers)

```ts
// The trail (wake trail & foam, trail/trailField.ts): (T turbulence, F foam, B bubbles, R ripple) per
// world cell at texel (wx mod N, wz mod N); one base texture node, so a rebuilt field (quality) only
// swaps its value; sampled with repeat wrapping (world-locked).
const blankTrail = new StorageTexture(1, 1);
blankTrail.type = HalfFloatType;
export const trail = {
    tex: texture(blankTrail),
    dx: uniform(0.15),
    n: uniform(1024),
    /** The window's centre (world, f32): the edge fade. */
    center: uniform(new Vector2()),
    on: uniform(0),
    /** The fine tile's centre modulo the texture period (f64-reduced, trail/sources fineTrailOffset). */
    fineOffset: uniform(new Vector2()),
};
const trailFade = (xz: any): any => {
    const L = trail.dx.mul(trail.n), d = xz.sub(trail.center).abs();
    const edge = max(d.x, d.y).div(L.mul(0.5));
    return smoothstep(float(1), float(1 - EDGE_FADE), edge).mul(trail.on);
};
/** (T, F, B, R) at world xz (coarse lookups: f32 world, ample at these cell sizes). */
export const trailSample = (xz: any): any => trail.tex.sample(xz.div(trail.dx.mul(trail.n))).level(float(0)).mul(trailFade(xz));
/** (T, F, B, R) at a fine-tile local position (exact ~100 km out): uv = (local + fineOffset) / L. */
export const trailSampleFine = (local: any, worldXZ: any): any =>
    trail.tex.sample(local.add(trail.fineOffset).div(trail.dx.mul(trail.n))).level(float(0)).mul(trailFade(worldXZ));
/** Poseidon's detail texture (trail/detailTexture.ts), baked once by the trail field. */
const blankDetail = new DataTexture(new Uint8Array([104, 104, 104, 104]), 1, 1);
blankDetail.needsUpdate = true;
export const detail = texture(blankDetail);
```

(imports: `DataTexture`, `max`, `EDGE_FADE` from `./trail/params`; `blankTrail` wrap `RepeatWrapping`, `LinearFilter`.) Delete `wakeTexture`, `rippleTexture`, `wake`, `wakeSample`, `rippleSample` and the `GRID_N` import. `trail.tex.sample(...)` clones reference the base node, so `trail.tex.value = field.texture` retargets every sample.

- [ ] **Step 4: `trailField.ts`**

```ts
// The wake trail & foam grid (GPU, TSL): world-fixed, toroidal (buffer cell b holds world cell w ≡ b mod N
// in the window), the window offset astern along the smoothed heading. One kernel per frame: cells that
// entered the window read 0; Poseidon's tent spread (maps.js) blended at each channel's physical
// diffusion, then decay (T 20 s, B 3 s, F two-stage 2 → 10 s, R 0.15 s); the struts' furrow (T) and
// bubble line (B); the spray's landings (atomic deposits: F, B, R); breaking where the wake bands fold
// (F); the hull's wash while it is wet (T, F); caps; the display texture (T, F, B, R).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Vector2, Vector3, Vector4, HalfFloatType, LinearFilter, RepeatWrapping } from 'three';
import { StorageTexture, type WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, Loop, atomicLoad, atomicStore, clamp, exp, float, floor, instanceIndex, instancedArray, int, max, min, mix,
    select, smoothstep, textureStore, uint, uniform, uniformArray, uvec2, vec2, vec4, texture,
} from 'three/tsl';
import { waveSurface } from '$lib/waves/surface';
import { detail, trail, wakeBands } from '$lib/sim/effects/waterHooks';
import { smoothForward } from '$lib/sim/effects/wake/band';
import { offsetF32 } from '$lib/sim/effects/wake/forcing';
import {
    BREAK_RATE, BUBBLE_PER_FOAM_DEPOSIT, DEPOSIT_SCALE, D_B, D_F, D_T, FOAM_GAIN, FOLD_BREAK, F_MAX, MAX_STRUT_STAMPS,
    TAU_B, TAU_FLOOR, TAU_R, TAU_T, WASH_RATE, blurWeight,
} from './params';
import { packStruts, trailOrigin, washStrength, type StrutStamp, type TrailSpec } from './sources';
import { makeDetailTexture } from './detailTexture';
import type { HullMapLike } from '$lib/sim/effects/wake/forcing';

export interface TrailFrame {
    dt: number; boat: Vector3; velocity: Vector3; struts: readonly StrutStamp[];
    hull: { map: HullMapLike; pose: Matrix4; wet: boolean } | null; speed: number;
}

let detailBaked = false;

export class TrailField {
    readonly n: number;
    readonly dx: number;
    readonly texture: StorageTexture;
    readonly depositBuffer: any;
    readonly rippleBuffer: any;
    private readonly a: any;
    private readonly b: any;
    private readonly hullMap: any;
    private readonly steps: [any, any];
    private flip = false;
    private origin: [number, number] | null = null;
    private forward: [number, number] = [0, 0];
    private readonly packed = new Float32Array(8 * MAX_STRUT_STAMPS);
    private readonly u = {
        origin: uniform(new Vector2()), prevOrigin: uniform(new Vector2()),
        wT: uniform(0), wF: uniform(0), wB: uniform(0),
        kT: uniform(1), kB: uniform(1), kR: uniform(1), dt: uniform(0),
        nStruts: uniform(0, 'int'),
        seg: uniformArray(Array.from({ length: MAX_STRUT_STAMPS }, () => new Vector4()), 'vec4'),
        prof: uniformArray(Array.from({ length: MAX_STRUT_STAMPS }, () => new Vector4()), 'vec4'),
        band: uniformArray([new Vector4(), new Vector4()], 'vec4'),     // per band: window origin − band origin (m) x, z, dx, n (0: off)
        washOn: uniform(0), wash: uniform(0),
        toMap: uniform(new Matrix4()), fromMap: uniform(new Matrix4()), hullGrid: uniform(new Vector4()),
        originWorld: uniform(new Vector2()),
    };

    constructor(readonly spec: TrailSpec) {
        this.n = spec.n;
        this.dx = spec.dx;
        const NN = this.n * this.n;
        this.a = instancedArray(NN, 'vec4');
        this.b = instancedArray(NN, 'vec4');
        this.depositBuffer = instancedArray(NN, 'uint').toAtomic();
        this.rippleBuffer = instancedArray(NN, 'uint').toAtomic();
        this.hullMap = instancedArray(160 * 160, 'vec2');
        this.texture = new StorageTexture(this.n, this.n);
        this.texture.type = HalfFloatType;
        this.texture.wrapS = this.texture.wrapT = RepeatWrapping;
        this.texture.minFilter = this.texture.magFilter = LinearFilter;
        this.texture.generateMipmaps = false;
        this.steps = [this.kernel(this.a, this.b), this.kernel(this.b, this.a)];
        trail.tex.value = this.texture;
        trail.dx.value = this.dx;
        trail.n.value = this.n;
        if (!detailBaked) {
            detailBaked = true;
            detail.value = makeDetailTexture(512);
        }
    }

    private kernel(src: any, dst: any): any {
        const N = this.n, dx = this.dx, u: any = this.u;
        const dep: any = this.depositBuffer, rip: any = this.rippleBuffer, hull: any = this.hullMap;
        const wrap = (i: any) => i.mod(N).add(N).mod(N);
        const bands = [wakeBands.broad, wakeBands.strut];
        return Fn(() => {
            const i = instanceIndex;
            const bx = int(i.mod(N)), bz = int(i.div(N));
            const ox = int(u.origin.x), oz = int(u.origin.y);
            const wx = ox.add(wrap(bx.sub(ox))), wz = oz.add(wrap(bz.sub(oz)));
            const px = int(u.prevOrigin.x), pz = int(u.prevOrigin.y);
            const entered = (x: any, z: any): any => x.lessThan(px).or(x.greaterThanEqual(px.add(N))).or(z.lessThan(pz)).or(z.greaterThanEqual(pz.add(N)));
            const at = (ddx: number, ddz: number): any =>
                select(entered(wx.add(ddx), wz.add(ddz)), vec4(0), src.element(wrap(bz.add(ddz)).mul(N).add(wrap(bx.add(ddx)))));
            const c: any = at(0, 0);
            const tent: any = c.mul(0.25).add(at(1, 0).add(at(-1, 0)).add(at(0, 1)).add(at(0, -1)).mul(0.125))
                .add(at(1, 1).add(at(-1, 1)).add(at(1, -1)).add(at(-1, -1)).mul(0.0625));
            const T = mix(c.x, tent.x, u.wT).mul(u.kT).toVar();
            const F0 = mix(c.y, tent.y, u.wF);
            const tauF = float(2).add(float(8).mul(float(1).sub(smoothstep(0.1, 0.6, F0))));
            const F = F0.mul(exp(u.dt.negate().div(max(tauF, TAU_FLOOR)))).toVar();
            const B = mix(c.z, tent.z, u.wB).mul(u.kB).toVar();
            const R = c.w.mul(u.kR).toVar();
            // Window-relative position (m) of the cell centre: small numbers, exact.
            const p = vec2(float(wx.sub(ox)).add(0.5), float(wz.sub(oz)).add(0.5)).mul(dx);
            // The struts: the furrow (T) and the bubble line (B), Gaussian across the trailing-edge segment.
            Loop({ start: int(0), end: u.nStruts, condition: '<' }, ({ i: k }: any) => {
                const sg: any = u.seg.element(k), pr: any = u.prof.element(k);
                const a = sg.xy, ab = sg.zw.sub(sg.xy);
                const t = p.sub(a).dot(ab).div(max(ab.dot(ab), 1e-8)).clamp(0, 1);
                const d2 = p.sub(a.add(ab.mul(t))).dot(p.sub(a.add(ab.mul(t))));
                T.assign(max(T, exp(d2.negate().div(pr.x.mul(pr.x).mul(2))).mul(pr.y)));
                B.assign(max(B, exp(d2.negate().div(pr.z.mul(pr.z).mul(2))).mul(pr.w)));
            });
            // The spray's landings (u32 × 10⁶: foam already × the area gain), consumed.
            const fd = float(atomicLoad(dep.element(i)) as any).mul(DEPOSIT_SCALE);
            atomicStore(dep.element(i), 0);
            F.addAssign(fd);
            B.addAssign(fd.mul(BUBBLE_PER_FOAM_DEPOSIT));
            R.addAssign(float(atomicLoad(rip.element(i)) as any).mul(DEPOSIT_SCALE));
            atomicStore(rip.element(i), 0);
            // Breaking: where the wake bands fold.
            const fold = float(0).toVar();
            bands.forEach((slot, j) => {
                const bd: any = u.band.element(j);
                const cells = p.add(bd.xy).div(bd.z);
                const inside = bd.w.greaterThan(0.5).and(cells.x.greaterThan(1)).and(cells.y.greaterThan(1))
                    .and(cells.x.lessThan(bd.w.sub(2))).and(cells.y.lessThan(bd.w.sub(2)));
                If(inside, () => {
                    fold.addAssign((texture(slot.texture, cells.add(0.5).div(slot.size)).level(float(0)) as any).w);
                });
            });
            F.addAssign(max(float(0), fold.sub(FOLD_BREAK)).mul(BREAK_RATE * FOAM_GAIN).mul(u.dt));
            // Hull wash while it is wet: cells whose posed hull bottom is below the sea.
            If(u.washOn.greaterThan(0.5), () => {
                const m: any = u.toMap.mul(vec4(p.x, 0, p.y, 1));
                const g: any = u.hullGrid;
                const ci = floor(m.x.sub(g.x).div(g.z)), ck = floor(m.z.sub(g.y).div(g.z));
                const insideH = ci.greaterThanEqual(0).and(ci.lessThan(g.w)).and(ck.greaterThanEqual(0)).and(ck.lessThan(g.w));
                const bottom = (hull.element(uint(clamp(ck, 0, g.w.sub(1)).mul(g.w).add(clamp(ci, 0, g.w.sub(1))) as any)) as any).x;
                const yb = (u.fromMap.mul(vec4(m.x, bottom, m.z, 1)) as any).y;
                const sea = (waveSurface(p.add(u.originWorld)) as any).x;
                If(insideH.and(bottom.lessThan(1e5)).and(yb.lessThan(sea)), () => {
                    T.assign(max(T, u.wash));
                    F.addAssign(u.wash.mul(WASH_RATE * FOAM_GAIN).mul(u.dt));
                });
            });
            const out = vec4(min(T, 1), min(F, F_MAX), min(B, 1), min(R, 1));
            dst.element(i).assign(out);
            textureStore(this.texture as any, uvec2(bx as any, bz as any), out);
        })().compute(N * N);
    }

    step(renderer: WebGPURenderer, f: TrailFrame): void {
        const u: any = this.u, dx = this.dx, L = this.n * dx;
        this.forward = smoothForward(this.forward, f.velocity.x, f.velocity.z, f.dt);
        const origin = trailOrigin(f.boat.x, f.boat.z, this.forward[0], this.forward[1], this.spec);
        const prev = this.origin ?? [origin[0] + 2 * this.n, origin[1] + 2 * this.n];   // first frame: all entered
        u.prevOrigin.value.set(prev[0], prev[1]);
        u.origin.value.set(origin[0], origin[1]);
        this.origin = origin;
        const om: [number, number] = [origin[0] * dx, origin[1] * dx];             // f64 metres
        u.originWorld.value.set(om[0], om[1]);
        trail.center.value.set(om[0] + L / 2, om[1] + L / 2);
        trail.on.value = 1;
        u.dt.value = f.dt;
        u.wT.value = blurWeight(D_T, f.dt, dx); u.wF.value = blurWeight(D_F, f.dt, dx); u.wB.value = blurWeight(D_B, f.dt, dx);
        const k = (tau: number) => Math.exp(-f.dt / Math.max(tau, TAU_FLOOR));
        u.kT.value = k(TAU_T); u.kB.value = k(TAU_B); u.kR.value = k(TAU_R);
        u.nStruts.value = packStruts(f.struts, om, this.packed);
        (u.seg.array as Vector4[]).forEach((v, j) => v.set(this.packed[8 * j], this.packed[8 * j + 1], this.packed[8 * j + 2], this.packed[8 * j + 3]));
        (u.prof.array as Vector4[]).forEach((v, j) => v.set(this.packed[8 * j + 4], this.packed[8 * j + 5], this.packed[8 * j + 6], this.packed[8 * j + 7]));
        [wakeBands.broad, wakeBands.strut].forEach((slot, j) => {
            const on = (slot.on.value as number) > 0.5;
            (u.band.array as Vector4[])[j].set(offsetF32(om[0], slot.originF64[0]), offsetF32(om[1], slot.originF64[1]), slot.dx.value as number, on ? (slot.n.value as number) : 0);
        });
        const wet = !!f.hull?.wet;
        u.washOn.value = wet ? 1 : 0;
        if (wet && f.hull) {
            this.hullMap.value.array.set(f.hull.map.data);
            this.hullMap.value.needsUpdate = true;
            u.wash.value = washStrength(f.speed);
            u.toMap.value.copy(f.hull.pose).invert().multiply(new Matrix4().makeTranslation(om[0], 0, om[1]));
            u.fromMap.value.makeTranslation(-om[0], 0, -om[1]).multiply(f.hull.pose);
            u.hullGrid.value.set(f.hull.map.x0, f.hull.map.z0, f.hull.map.cell, 160);
        }
        renderer.compute(this.steps[this.flip ? 1 : 0]);
        this.flip = !this.flip;
    }

    /** Start afresh (back from level 0): every cell re-enters next frame. */
    clear(): void {
        this.origin = null;
    }

    dispose(): void {
        if (trail.tex.value === this.texture) trail.on.value = 0;
        for (const s of this.steps) s.dispose?.();
        for (const b of [this.a, this.b, this.depositBuffer, this.rippleBuffer, this.hullMap]) b.value?.dispose?.();
        this.texture.dispose();
    }
}
```

(`clear()` needs no renderer: the next step's "all entered" first-frame rule clears every cell.)

- [ ] **Step 5: Wire it in `WaterEffects.svelte`**

Replace the `WakeField` import / construction / `runWake` / `wake.*` uniform lines with:

```ts
    import { TrailField } from '$lib/sim/effects/trail/trailField';
    import { TRAIL_SPECS } from '$lib/sim/effects/trail/params';
    import { trailResumed } from '$lib/sim/effects/trail/sources';
    import { trail as trailHooks } from '$lib/sim/effects/waterHooks';
    // The trail (furrow, foam, bubbles, landing ripples): per quality, guarded.
    let trail: TrailField | null = null;
    let foamWas = 0;
    $effect(() => {
        const spec = TRAIL_SPECS[$renderQuality];
        untrack(() => {
            trail?.dispose();
            trail = null;
            if (dropped.has('trail')) return;
            try {
                trail = new TrailField(spec);
            } catch (e) {
                console.error('[water effects] trail unavailable', e);
                drop('trail');
            }
        });
    });
    const runTrail = guardLayer('trail', () => {
        const t = target;
        if (!trail || !t) return;
        const seaNow = get(sea), simT = poseTracker.currentSimT(), cx = t.position.x, cz = t.position.z;
        trail.step(gpu, {
            dt: frame.dt, boat: t.position, velocity: velocity.linear, speed: Math.hypot(velocity.linear.x, velocity.linear.z),
            struts: frame.list.map((e) => ({ point: e.point, prev: e.prev, chordDir: e.chordDir, chord: e.chord, thickness: e.thickness, flowSpeed: e.flowSpeed, sprays: sprayRate(e) > 0 })),
            hull: hullMap ? { map: hullMap, pose: hullPose, wet: hullWet(hullMap, hullPose, (x, z) => waterHeight(seaNow, x, z, simT, cx, cz), seaBoundOf(seaNow)) } : null,
        });
    }, (name) => {
        trailHooks.on.value = 0;
        trail?.dispose();
        trail = null;
        drop(name);
    });
```

(`seaBoundOf(sea) = Σ|amplitudes|` — hoist the expression already passed to the spectral wake into a local function and use it for both; import `hullWet` from `wake/forcing`.) In the task loop, after `runSpectral()` (order: spectral → trail → spray):

```ts
        if (trail && trailResumed(foamWas, levels.foam)) trail.clear();
        foamWas = levels.foam;
        if (trail && levels.foam > 0) runTrail();
        else trailHooks.on.value = 0;
```

and the spray's deposits: `fluid.deposits = trail ? { foam: trail.depositBuffer, ripple: trail.rippleBuffer, dx: trail.dx, n: trail.n, on: (trailHooks.on.value as number) > 0.5 } : null;` (the `GRID_N` import goes). `onDestroy`: `trail?.dispose();`. Drop the `wake.dx` effect.

`fluid.ts`: `import { landingDeposits } from '../trail/sources'; import { DEPOSIT_SCALE } from '../trail/params';` and `landingDeposits(this.sim.mass, d.dx)` (the `splash` argument is gone); `per.foam / DEPOSIT_SCALE`, `per.ripple / DEPOSIT_SCALE`.

- [ ] **Step 6: Delete the old grid**

`git rm src/lib/sim/effects/wakeField.ts src/lib/sim/effects/wakeStamp.test.ts`; remove `GRID_N` from `wakeGrid.ts`. `Water.svelte` still imports `wake`, `wakeSample`, `rippleSample` until Task 6 — in this task replace them minimally so it compiles: `wakeSample(positionWorld.xz).z` → `trailSample(positionWorld.xz).y`, `rippleSample(xz)` → `trailSample(xz).w`, and drop the `wake` import (Task 6 rewrites the foam shading).

- [ ] **Step 7: Run tests, svelte-check, autofixer; GPU smoke**

Run: `npx vitest run 2>&1 | tail -4 && npx svelte-check --threshold error 2>&1 | tail -2`
Expected: all green (the deleted `wakeStamp.test.ts`'s cases now live in `trail/sources.test.ts`); 7 known svelte-check errors. Autofixer on `WaterEffects.svelte`, `Water.svelte`. Restart the dev server; with `?wakeprof` extend the probe hook (`globalThis.__wake`) with `trail: () => trail` and read back its state (max of T, F, B; no NaN) at cruise: T > 0 behind the struts, F > 0 where the spray lands.

- [ ] **Step 8: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/trail/trailField.ts src/lib/sim/effects/trail/trailField.test.ts src/lib/sim/effects/waterHooks.ts src/lib/sim/components/WaterEffects.svelte src/lib/sim/components/Water.svelte src/lib/sim/effects/fluid/fluid.ts src/lib/sim/effects/wakeGrid.ts
git commit -m "trail: the GPU trail grid (world-fixed, astern window; Poseidon's tent spread and two-stage foam; furrow and bubble line from the struts, landing foam, breaking where the wake folds, hull wash) replaces the old foam grid" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 5: The spray's landings force the wave solver

**Files:**
- Modify: `src/lib/sim/effects/fluid/p4a/wgsl.ts` (finalize: binding 10, the momentum deposit), `src/lib/sim/effects/fluid/p4a/sim.ts` (`setSplash`, binding 10, dummy buffer), `src/lib/sim/effects/fluid/fluid.ts` (`FluidSim.splash`, `checkDevice` ≥ 10), `src/lib/sim/components/WaterEffects.svelte` (pass the strut band's `splashBuffer`; `splashOn`)
- Test: `src/lib/sim/effects/fluid/fluid.test.ts`

**Interfaces:**
- Consumes: `GpuBand.splashBuffer`, `wakeBands.strut` slot (already passed as `wakeB1`), `WakeInput.splashOn` (Task 1).
- Produces: `P4ASim.setSplash(buffer: GPUBuffer | null)`; `FluidSim.splash: any | null`.

- [ ] **Step 1: Write the failing test** (in `fluid.test.ts`'s device-check block)

```ts
        expect(() => checkDevice({ limits: { ...limits, maxStorageBuffersPerShaderStage: 9 } }, false)).toThrow(/storage/);   // the landing binds 10
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/fluid/fluid.test.ts`
Expected: FAIL — 9 is accepted today.

- [ ] **Step 3: Implement**

`fluid.ts` `checkDevice`: `if (l.maxStorageBuffersPerShaderStage < 10) throw new Error('fluid spray: storage buffer limit < 10');` (comment: "the landing kernel binds 10: particles, sea, deposits, the wake bands' η, the splash momentum"). `FluidSim` gains `splash: any | null = null;` and in `step`: `this.sim.setSplash(this.splash ? backend.get(this.splash.value)?.buffer ?? null : null);`.

`sim.ts`: `alloc('dummyE', 16);`; `private splashDep: GPUBuffer | null = null;`

```ts
    /** The strut band's splash-momentum deposits (three's atomic buffer); null: none. */
    setSplash(buffer: GPUBuffer | null): void {
        if (buffer === this.splashDep) return;
        this.splashDep = buffer;
        this.buildBindGroups();
    }
```

and the finalize bind group appends `this.splashDep ?? B.dummyE` (binding 10).

`wgsl.ts` finalize: add `@group(0) @binding(10) var<storage, read_write> splashDep : array<atomic<u32>>;` after binding 9, and inside `if (landed …)` handling (a separate block, independent of the wake grid's `on`):

```wgsl
  // Landing momentum into the strut band (band-relative cell): the wave solver's splash impulse.
  if (landed && P.wakeB1.w > 0.5) {
    let s = P.wakeB1;
    let cs = (p.xz - s.xy) / s.z;
    if (cs.x >= 0.0 && cs.y >= 0.0 && cs.x < s.w && cs.y < s.w) {
      let idx = u32(cs.y) * u32(s.w) + u32(cs.x);
      atomicAdd(&splashDep[idx], u32(P.b.z * abs(v.y) * 1.0e6));
    }
  }
```

(`P.b.z` is the particle mass, `v` the finalize kernel's velocity.)

`WaterEffects.svelte`: in `runSpray` set `fluid.splash = spectral?.ready ? spectral.bands.find((b) => b.spec.split === 'strut')?.splashBuffer ?? null : null;`; the spectral step passes `splashOn: levels.spray > 0 && !!fluid && !!spectral?.bands.some((b) => b.spec.split === 'strut')`.

- [ ] **Step 4: Run tests, svelte-check; GPU smoke**

Run: `npx vitest run 2>&1 | tail -4 && npx svelte-check --threshold error 2>&1 | tail -2`
Expected: green; 7 known errors. Restart the dev server; the spray still runs (no validation error, 10 bindings on this adapter), the `?wakeprof` probe shows the strut band's η with splash structure near the landing zone (a non-zero field where the sheet falls).

- [ ] **Step 5: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/fluid/ src/lib/sim/components/WaterEffects.svelte
git commit -m "spray: landing momentum deposited into the strut band (the wave solver's splash impulse), the landing kernel binds 10" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 6: The water's shading — furrow, run-up, bubbles, textured foam

**Files:**
- Modify: `src/lib/sim/components/Water.svelte`, `src/lib/sim/effects/waterHooks.ts` (the run-up uniforms), `src/lib/sim/components/WaterEffects.svelte` (fills them)
- Create: `src/lib/sim/effects/trail/runup.ts`, test `src/lib/sim/effects/trail/runup.test.ts`

**Interfaces:**
- Consumes: `trail`, `trailSample`, `trailSampleFine`, `detail` (Task 4), `runupHeight` (Task 2), `wakeBands.fineBox`, `wakeBands.height`.
- Produces: `waterHooks.runup = { items: uniformArray(8 vec4: local x, z, height, σ), count: uniform int }`; `packRunup(struts, tileX, tileZ, out: Float32Array): number`.

- [ ] **Step 1: Write the failing test** (`runup.test.ts`)

```ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { packRunup } from './runup';

describe('run-up hump packing', () => {
    it("each strut's leading edge relative to the fine tile, height min(U²/2g, chord/2), σ = chord/2; ≤ 8", () => {
        const s = { point: new Vector3(100005, 0, 7), chordDir: new Vector3(1, 0, 0), chord: 0.1, flowSpeed: 8 };
        const out = new Float32Array(32);
        expect(packRunup([s], 100000, 5, out)).toBe(1);
        expect([...out.slice(0, 4)].map((v) => +v.toFixed(4))).toEqual([4.95, 2, 0.05, 0.05]);
        expect(packRunup(Array(10).fill(s), 100000, 5, out)).toBe(8);
        expect(packRunup([], 0, 0, out)).toBe(0);
    });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/trail/runup.test.ts`
Expected: FAIL — module unresolved.

- [ ] **Step 3: Implement `runup.ts`, the uniforms and the shading**

`runup.ts`:

```ts
// The run-up hump at each strut's leading edge (Chapman: the sheet climbs about half a chord): packed
// relative to the fine tile's centre (f64 differences, one f32 rounding) for the water's vertex stage.
import { runupHeight } from './sources';

export interface RunupSource { point: { x: number; z: number }; chordDir: { x: number; z: number }; chord: number; flowSpeed: number }

export function packRunup(struts: readonly RunupSource[], tileX: number, tileZ: number, out: Float32Array): number {
    const n = Math.min(struts.length, 8);
    for (let j = 0; j < n; j++) {
        const s = struts[j], o = 4 * j, h = s.chord / 2;
        out[o] = Math.fround(s.point.x - s.chordDir.x * h - tileX);
        out[o + 1] = Math.fround(s.point.z - s.chordDir.z * h - tileZ);
        out[o + 2] = runupHeight(s.flowSpeed, s.chord);
        out[o + 3] = h;
    }
    return n;
}
```

`waterHooks.ts`: `export const runup = { items: uniformArray(Array.from({ length: 8 }, () => new Vector4()), 'vec4'), count: uniform(0, 'int') };` (import `uniformArray`, `Vector4`).

`WaterEffects.svelte` (in the trail's guarded step, after `trail.step`): `const box = wakeBands.fineBox.value; runup.count.value = box.z > 0 ? packRunup(frame.list, box.x, box.y, runupScratch) : 0; (runup.items.array as Vector4[]).forEach((v, j) => v.fromArray(runupScratch, 4 * j));` with `const runupScratch = new Float32Array(32);`. (`fineBox.xy` is the fine tile's centre in world f32; for f64 exactness pass Water's snapped centre: Water.svelte already writes `fineBox` from the f64 snapped values each frame — `packRunup` receives those f32 values; the run-up is ≥ 5 cm wide, so 8 mm is harmless.)

`Water.svelte`:
1. Vertex stage (inside `material.positionNode`, after `h`): the furrow and the run-up on the fine tile:

```ts
        const trV: any = trailSampleFine(positionLocal.xz, worldXZv);
        const hump = float(0).toVar();
        Loop({ start: int(0), end: runup.count, condition: '<' }, ({ i }: any) => {
            const r: any = runup.items.element(i);
            const d2 = positionLocal.xz.sub(r.xy).dot(positionLocal.xz.sub(r.xy));
            hump.addAssign(r.z.mul(exp(d2.negate().div(r.w.mul(r.w).mul(2)))));
        });
        const local = hump.sub(trV.x.mul(FURROW_DEPTH)).mul(fineAttr);
        return positionLocal.add(vec3(float(0), h.add(wakeV.x.add(local).mul(wakeBands.height)), float(0)));
```

   (`trail.tex` sampled in the vertex stage: a vertex sampler, not a fragment one.) Set `trail.fineOffset` in the `useTask` where the fine tile is snapped: `const [fu, fv] = fineTrailOffset(fx, fz, { n: trail.n.value, dx: trail.dx.value, furrow: true }); trail.fineOffset.value.set(fu, fv);`.
2. One fragment trail sample shared by the normal, colour and roughness nodes: `const trF: any = trailSample(positionWorld.xz);` and one detail sample `const dt4: any = detail.sample(positionWorld.xz.div(1.7)).level(float(0));` (defined once at the top level of the material setup, like `macroFragment`).
3. Normals: replace the rain ripple intensity `rippleSample(xz)` by `trF.w`, and add the furrow's turbulent tilt to `tilt`:

```ts
        const turb = vec3(dt4.z.sub(0.409), float(0), dt4.w.sub(0.409)).mul(trF.x.mul(TILT_T / 0.133));
        const tilt = wakeTilt.add(turb).add(vec3(ds.x.negate(), float(0), ds.y.negate())).add(vec3(rain.x.negate(), float(0), rain.y.negate()));
```

4. Roughness: `material.roughnessNode = float(0.02).add(trF.x.mul(ROUGH_T).mul(u_atmosphere));`
5. Foam and bubbles (replace the `gridFoamRaw` … `atmoAlbedo` lines):

```ts
        // The trail's foam through Poseidon's detail texture: cellular holes (R, G) and streaks (B).
        const holes = dt4.x.mul(0.6).add(dt4.y.mul(0.4));
        const foamIn = trF.y.mul(float(0.7).add(dt4.z.sub(0.409).mul(0.6)));
        const coverage = smoothstep(holes.sub(0.05), holes.add(0.05), foamIn.mul(0.8));
        const foamAll = max(foam.mul(float(1).sub(u_atmosphere)), coverage);          // the depth-edge foam: Classic only
        const foamLevel = trF.y.clamp(0, 1);
        const foamColor = vec3(...FOAM_TINT).mul(foamLevel.mul(FOAM_ALBEDO_FRESH - FOAM_ALBEDO_RESIDUAL).add(FOAM_ALBEDO_RESIDUAL));
        const bubbles = trF.z.mul(0.6).mul(foamAll.oneMinus());
        const core = smoothstep(float(0.6), float(1), trF.z).mul(0.5);
        const bodyColor = mix(vec3(optics.body as never), vec3(...BUBBLE_TINT).mul(0.08), bubbles);
        const atmoAlbedo = mix(mix(bodyColor.mul(vec3(1).sub(T)), vec3(...FOAM_TINT).mul(FOAM_ALBEDO_FRESH), core), foamColor, foamAll);
```

   (keep `atmoEmissive = sceneBehind.mul(T).mul(foamAll.oneMinus())`; the classic path keeps its `foam`.) Imports: `Loop`, `int`, `exp` from `three/tsl`; `trailSample`, `trailSampleFine`, `detail`, `runup`, `trail` from waterHooks; `FURROW_DEPTH`, `ROUGH_T`, `TILT_T` from `trail/params`; `fineTrailOffset` from `trail/sources`. Remove `t_fine`'s foam use (its ripple use stays).
6. Samplers: the fragment stage now samples `trail.tex` (was the wake texture), `detail` (was the ripple texture), and no longer the ripple texture: 16.

- [ ] **Step 4: Run tests, svelte-check, autofixer; visual**

Run: `npx vitest run 2>&1 | tail -4 && npx svelte-check --threshold error 2>&1 | tail -2`
Expected: green; 7 known errors; autofixer clean on `Water.svelte`, `WaterEffects.svelte`. Restart the dev server; no WebGPU validation errors (a 17th sampler would black the water — check the console); close strut view and a view from astern: a dark rough stripe behind each strut with a thin white line, foam patches with holes where the spray lands; X hides the furrow's depth and the hump.

- [ ] **Step 5: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/components/Water.svelte src/lib/sim/components/WaterEffects.svelte src/lib/sim/effects/waterHooks.ts src/lib/sim/effects/trail/runup.ts src/lib/sim/effects/trail/runup.test.ts
git commit -m "water: the trail drawn — the furrow (depth on the fine tile, roughness and turbulent normals everywhere), the bubble line, foam through Poseidon's detail texture, the run-up hump; the depth-edge foam kept for Classic only" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 7: Performance, acceptance, README

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Measure** (restart the dev server)

Frame-time A/B (`steps-fprof.cjs`: foam & wake 1 vs 0; High / Medium / Low; ×1), alternating runs, twice each. Budget over the previous commit's numbers: ≈ +0.8 ms High, +0.4 Medium, +0.2 Low. If over: first lower High's grid to 1024² at 7.5 cm (Medium's) — a ledgered ruling with the measurement; never the physics constants. Note the GPU memory (High ≈ 200 MB).

- [ ] **Step 2: Acceptance shots**

Cruise from astern, from the side and from above: the furrow (dark, rough, 20–50 cm, widening astern), the bubble line, the landing zone's foam with holes and lace, splash rings near the struts; compare with the user's r1–r3. If the simulator goes hull-borne during the session: the wash and breaking foam. X on / off.

- [ ] **Step 3: README**

In the water & effects paragraph replace "foam trails stirred by the struts and rudders where they cut the surface (a world-locked grid around the boat);" with: "a world-fixed trail around the boat — each strut's dark turbulent furrow with its bubble line, the spray's landing foam and splash rings (its landings also push the wave solver), breaking foam on steep wakes and the hull's white wash when hull-borne — spreading and fading with Poseidon's foam dynamics and drawn through its detail texture (MIT);" and replace "bright aerated white water at each piercing point with measured foam optics …" with "foam optics as measured (fresh albedo ≈ 0.5 fading to lace, slightly cyan, a turquoise bubble halo);".

- [ ] **Step 4: Final suite and commit**

Run: `npx vitest run 2>&1 | tail -4 && npx svelte-check --threshold error 2>&1 | tail -2`
Expected: green; 7 known errors.

```bash
test "$(git branch --show-current)" = beauty
git add README.md
git commit -m "trail: README (the furrow, bubble line, splash foam and rings, breaking and wash, Poseidon's foam)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
