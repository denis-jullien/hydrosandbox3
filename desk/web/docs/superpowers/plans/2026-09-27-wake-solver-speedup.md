# Wake Solver Speed-up and a Finer Strut Band Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the spectral wake's strut band 2048² at 2 cm on High (1024² at 2 cm on Medium) within 4 ms of GPU time, by a workgroup-memory FFT, a fused per-frame "advance" kernel, a once-per-frame sponge that also applies the splash, and a forcing floor at the grid scale with a swept kick.

**Architecture:** `wake/fft.ts` gains a new `FFT` (one workgroup transforms a whole row in workgroup memory: 2 dispatches per 2D transform) and keeps the old one as `GlobalFFT` (the fallback). `wake/band.ts`'s `GpuBand` runs per frame: [hull pressure] → advance (inline modes, inline depth-culled forcing, n substeps with the swept kick) → sponge (+ splash in space) → output. `wake/wake.ts` picks the bands per quality and the device's granted workgroup storage (`bandsFor`), floors the forcing at the strut band's cell (`sigmaFloor`), and rebuilds on the fallback FFT if the new one fails its self-test. Each band owns its texture; the water, the trail and the spray follow a swapped texture node.

**Tech Stack:** TypeScript, three.js 0.186 (WebGPU, TSL: `workgroupArray`, `workgroupBarrier`, `Break`, `tanh`, bit operators), Svelte 5, Vitest.

**Spec:** `docs/superpowers/specs/2026-09-27-wake-solver-speedup-design.md`

## Global Constraints

- Branch `beauty`; verify with `git branch --show-current` before every commit.
- Never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`.
- Every commit message ends with the two trailer lines:
  `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`.
- Run the Svelte MCP autofixer on every changed `.svelte` file (no issues allowed).
- Quality table (verbatim from the spec): Low broad 256² at 1 m only; Medium broad + strut **1024² at 2 cm (20.48 m)** if its solver ≤ today's Medium + 0.5 ms, else **512² at 4 cm**; High broad + strut **2048² at 2 cm (40.96 m)** when 32 KB workgroup storage is granted, else **1024² at 2 cm**; the strut box `ahead: 0.25`.
- FFT gates: 1024² ≤ **0.25 ms** and 2048² ≤ **1.0 ms** per inverse transform; final: High's whole solver ≤ **4 ms**, Medium's within today's Medium **+ 0.5 ms** (GPU time, render loop paused, the reference RTX 5060 Ti).
- Forcing floor `SIGMA_MIN` per quality = the strut band's cell (0.06 m on Low); applied once before banding.
- Depth cull: the element loop stops at the first element with **k·h > 9.2** (elements sorted by depth, ascending).
- Sponge once per frame with the mask raised to **n/3** (n = the frame's substeps); splash **φ −= I/ρ**, I = deposit · 10⁻⁶ / dx² (N·s/m²), applied in space before the mask.
- Workgroup: **256 invocations** per row (N/2 for N < 512); request `maxComputeWorkgroupStorageSize` = min(adapter, **32768**) when the adapter offers more than **16384**.
- FFT self-test failure → `GlobalFFT` with High 512² / 4 cm and Medium 256² / 6 cm, logged once; the layer stays.

## Review Focus

1. **A live quality switch mid-flight (High ↔ Medium ↔ Low):** the strut band rebuilds with a new texture size; the water, the trail's fold sampling and the spray's lookups must follow with no validation error — pinned by Task 8's slot test (rebuild swaps `tex`/`size`, dispose restores the blank) and Task 9's GPU switch check.
2. **The new FFT fails its start-up self-test (a driver bug in workgroup memory):** the wake must rebuild on `GlobalFFT` at the old sizes and stay on — pinned by Task 8's fallback test.
3. **A device without 32 KB workgroup storage (the WebGPU default 16 KB):** High must build 1024², never a 2048-point kernel — pinned by Task 5's `bandsFor` test and Task 8's store test.
4. **Hull-borne frames:** the hull's pressure raster + forward FFT must still run (the splash left that path) — pinned by Task 7's schedule test (4 FFTs hull-borne, 3 foilborne).
5. **A stopped boat (v = 0):** the sweep factor sinc(k·v·h/2) must be exactly 1 (no 0/0) — pinned by Task 4's reference test (a zero-velocity sweep equals no sweep) and the TSL guard in Task 7.

---

### Task 1: Request 32 KB of workgroup storage

**Files:**
- Modify: `src/lib/sim/webgpu.ts`
- Modify: `src/routes/viewer/+page.svelte:38,123`
- Test: `src/lib/sim/webgpu.test.ts`

**Interfaces:**
- Produces: `grantedWorkgroupStorage(limits: RequiredLimits): number`; `deviceWorkgroupStorage: Writable<number>` (default 16384); `RequiredLimits.maxComputeWorkgroupStorageSize?: number`.

- [ ] **Step 1: Write the failing tests** — append to `src/lib/sim/webgpu.test.ts`, and add `grantedWorkgroupStorage` to its import line:

```ts
describe('workgroup storage (the FFT keeps a whole row on chip)', () => {
    it('asks for 32 KB when the adapter has more than the default 16 KB (a 2048-point row)', async () => {
        const adapter = (n: number) => ({ gpu: { requestAdapter: async () => ({ limits: { maxComputeWorkgroupStorageSize: n } }) } });
        expect(await checkWebGpu(adapter(49152))).toEqual({ ok: true, requiredLimits: { maxComputeWorkgroupStorageSize: 32768 } });
        expect(await checkWebGpu(adapter(20000))).toEqual({ ok: true, requiredLimits: { maxComputeWorkgroupStorageSize: 20000 } });
        expect(await checkWebGpu(adapter(16384))).toEqual({ ok: true, requiredLimits: {} });
    });
    it('knows what the device was granted', () => {
        expect(grantedWorkgroupStorage({})).toBe(16384);
        expect(grantedWorkgroupStorage({ maxComputeWorkgroupStorageSize: 32768 })).toBe(32768);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/webgpu.test.ts`
Expected: FAIL — `grantedWorkgroupStorage is not a function` and the requiredLimits mismatch.

- [ ] **Step 3: Implement** — in `src/lib/sim/webgpu.ts`:

```ts
type AdapterLimits = { maxSampledTexturesPerShaderStage?: number; maxStorageBuffersPerShaderStage?: number; maxComputeWorkgroupStorageSize?: number };
export type RequiredLimits = { maxSampledTexturesPerShaderStage?: number; maxStorageBuffersPerShaderStage?: number; maxComputeWorkgroupStorageSize?: number };
```

below `WANTED_STORAGE_BUFFERS`:

```ts
// Workgroup storage: the default 16 KB holds a 1024-point FFT row (two complex lanes, vec4 f32);
// High's 2048² strut band keeps a 2048-point row on chip: 32 KB.
const DEFAULT_WORKGROUP_STORAGE = 16384;
const WANTED_WORKGROUP_STORAGE = 32768;

/** Workgroup storage (bytes) on a device created with these limits. */
export const grantedWorkgroupStorage = (limits: RequiredLimits): number =>
    limits.maxComputeWorkgroupStorageSize ?? DEFAULT_WORKGROUP_STORAGE;

/** Set by the viewer when it creates the renderer. */
export const deviceWorkgroupStorage = writable(DEFAULT_WORKGROUP_STORAGE);
```

in `checkWebGpu`, after `const storage = …`:

```ts
        const wg = adapter.limits?.maxComputeWorkgroupStorageSize ?? DEFAULT_WORKGROUP_STORAGE;
```

and inside `requiredLimits: { … }` after the storage-buffers line:

```ts
                ...(wg > DEFAULT_WORKGROUP_STORAGE ? { maxComputeWorkgroupStorageSize: Math.min(wg, WANTED_WORKGROUP_STORAGE) } : {}),
```

In `src/routes/viewer/+page.svelte` line 38 import `deviceWorkgroupStorage, grantedWorkgroupStorage` from `$lib/sim/webgpu` too, and after line 123 (`deviceSampledTextures.set(…)`):

```ts
                deviceWorkgroupStorage.set(grantedWorkgroupStorage(requiredLimits));
```

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/webgpu.test.ts`
Expected: PASS (all tests in the file).

- [ ] **Step 5: Autofixer + commit**

Run the Svelte autofixer on `src/routes/viewer/+page.svelte` (no issues). Then:

```bash
git add src/lib/sim/webgpu.ts src/lib/sim/webgpu.test.ts src/routes/viewer/+page.svelte
git commit -m "webgpu: request 32 KB workgroup storage when the adapter has it (a 2048-point FFT row on chip); the granted value in a store

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: The dev benchmark and today's baselines

**Files:**
- Create: `src/lib/sim/effects/wake/bench.ts`
- Modify: `src/lib/sim/effects/wake/band.ts` (`step` → `frameKernels` + `step`)
- Modify: `src/lib/sim/components/WaterEffects.svelte:173-176` (the `?wakeprof` hook)
- Test: `src/lib/sim/effects/wake/band.test.ts`

**Interfaces:**
- Produces: `GpuBand.frameKernels(f: BandFrame): any[]` (sets the frame's uniforms, returns the batched kernel list; `step` = `renderer.compute(frameKernels(f))`); `GpuBand.lastFrame: BandFrame | null`; `timeKernels(renderer, kernels, reps?): Promise<number>` (ms per run); `globalThis.__wake.bench(): Promise<Record<string, number>>` under `?wakeprof`.

- [ ] **Step 1: Write the failing test** — append to `src/lib/sim/effects/wake/band.test.ts` (add `GpuBand` to the `./band` import and `import { FFT } from './fft';` — at this task `FFT` is still the radix-2 class):

```ts
describe('GpuBand frame kernels (the benchmark times what step runs)', () => {
    it('step computes exactly frameKernels(f), and remembers the frame', () => {
        const band = new GpuBand({ n: 16, dx: 0.1, split: 'strut', ahead: 0.25 }, new FFT(16), wakeTexture16());
        const f = { dt: 1 / 60, substeps: 3, shift: [0, 0] as [number, number], velocity: [6, 0] as [number, number], elements: new Float32Array(8 * 96), count: 0, depth: Infinity, hull: null, splash: false };
        // 3 substeps: the sponge (every 3 substeps until Task 7) falls once in each call, so two calls match.
        const seen: any[] = [];
        band.step({ compute: (l: any) => seen.push(l) } as any, f);
        expect(seen).toHaveLength(1);
        expect(seen[0]).toEqual(band.frameKernels(f));
        expect(band.lastFrame).toBe(f);
    });
});
```

with, at the top of the file (after the imports):

```ts
import { StorageTexture } from 'three/webgpu';
const wakeTexture16 = () => new StorageTexture(16, 16);
```

(At this task `GpuBand`'s constructor still takes the texture; Task 6 removes that argument and updates this helper call.)

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/wake/band.test.ts`
Expected: FAIL — `band.frameKernels is not a function`.

- [ ] **Step 3: Implement** — in `band.ts`, add `lastFrame: BandFrame | null = null;` to `GpuBand`'s fields and split `step` (lines 257-294): the body up to and including the substep loop and the output push becomes

```ts
    /** One frame's kernels, its uniforms set (batched by step into a single compute call). */
    frameKernels(f: BandFrame): any[] {
        this.lastFrame = f;
        const u = this.u, k = this.k;
        // … the existing body of step() from `if (f.depth !== this.depth)` through
        //   `list.push(k.packOut, ...this.fftInv, k.writeOut);` unchanged …
        return list;
    }

    /** One frame, batched into a single compute call (WebGPU orders the dispatches of a pass). */
    step(renderer: WebGPURenderer, f: BandFrame): void {
        renderer.compute(this.frameKernels(f));
    }
```

(Moving the body verbatim keeps the sponge counter `this.steps` advancing once per call, as before.)

Create `src/lib/sim/effects/wake/bench.ts`:

```ts
// Dev probe (?wakeprof): GPU time of a kernel list, by the difference of two batch sizes (the fixed
// submit latency cancels). Run with the render loop paused (renderer.setAnimationLoop(null)): the page
// stops drawing — reload it afterwards.
/* eslint-disable @typescript-eslint/no-explicit-any */

/** Milliseconds per run of `kernels` (the median of 3 measurements of `reps` extra runs). */
export async function timeKernels(renderer: any, kernels: any[], reps = 100): Promise<number> {
    const device = renderer.backend.device;
    const run = async (r: number) => {
        const t0 = performance.now();
        for (let i = 0; i < r; i++) renderer.compute(kernels);
        await device.queue.onSubmittedWorkDone();
        return performance.now() - t0;
    };
    await run(4);
    const m: number[] = [];
    for (let t = 0; t < 3; t++) { const a = await run(4), b = await run(4 + reps); m.push((b - a) / reps); }
    return m.sort((x, y) => x - y)[1];
}
```

In `WaterEffects.svelte`, replace the hook line 176 with:

```ts
    if (wakeProf) (globalThis as any).__wake = {
        spectral: () => spectral, trail: () => trail, bands: wakeBands, gpu,
        // GPU ms per inverse FFT (256…2048 where allowed) and per band frame; stops the render loop (reload after).
        bench: async () => {
            const { timeKernels } = await import('$lib/sim/effects/wake/bench');
            const { FFT } = await import('$lib/sim/effects/wake/fft');
            const { attributeArray } = await import('three/tsl');
            const { deviceWorkgroupStorage } = await import('$lib/sim/webgpu');
            const { get } = await import('svelte/store');
            gpu.setAnimationLoop(null);
            await new Promise((r) => setTimeout(r, 300));
            const out: Record<string, number> = {};
            for (const n of [256, 512, 1024, 2048]) {
                if (n * 16 > get(deviceWorkgroupStorage)) continue;       // the row must fit in workgroup storage
                try {
                    const fft = new FFT(n), f = attributeArray(n * n, 'vec4'), s = attributeArray(n * n, 'vec4');
                    out[`fft${n}`] = +(await timeKernels(gpu, fft.build(f, s, true))).toFixed(3);
                    f.value.dispose?.(); s.value.dispose?.();
                } catch (e) { out[`fft${n}`] = Number.NaN; console.warn('[wakeprof] fft', n, e); }
            }
            for (const b of spectral?.bands ?? []) if (b.lastFrame) out[`${b.spec.split}${b.spec.n}`] = +(await timeKernels(gpu, b.frameKernels(b.lastFrame))).toFixed(3);
            return out;
        },
    };
```

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/effects/wake/`
Expected: PASS (all wake tests).

- [ ] **Step 5: Measure today's baselines** (the Medium gate's reference) — open `/viewer?wakeprof` in Chrome (WebGPU), Atmosphere sky, lake, effects 1, foam & wake 1, spray 1, cruising (≈ 6 m/s, 12 s settled); in the console `await __wake.bench()`; reload; repeat at quality Medium. Record both results verbatim in the ledger as `Task 2: baseline High {…}` / `Task 2: baseline Medium {…}`; the Medium solver baseline is `broad256 + strut256`.
Expected: High ≈ `{ fft256: 0.07, fft512: 0.12, fft1024: 0.8, broad256: ≈0.5, strut512: ≈0.85 }` (fft2048 NaN or several ms).

- [ ] **Step 6: Autofixer + commit**

Autofixer on `WaterEffects.svelte`. Then:

```bash
git add src/lib/sim/effects/wake/bench.ts src/lib/sim/effects/wake/band.ts src/lib/sim/effects/wake/band.test.ts src/lib/sim/components/WaterEffects.svelte
git commit -m "wake: the ?wakeprof benchmark (GPU ms per FFT and per band frame; GpuBand.frameKernels)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: The workgroup-memory FFT

**Files:**
- Modify: `src/lib/sim/effects/wake/fft.ts` (rename the existing class to `GlobalFFT`; add `FFT`, `fftThreads`, `bitReverse`, `fftMirror`, `FftLike`, `selfTestFft`)
- Modify: `src/lib/sim/effects/wake/band.ts:17,94` (`import type { FftLike }`; the constructor's `fft: FftLike`)
- Test: `src/lib/sim/effects/wake/fft.test.ts` (create)

**Interfaces:**
- Consumes: nothing new.
- Produces: `interface FftLike { readonly N: number; readonly needsScratch: boolean; build(field: any, scratch: any, inverse: boolean): any[]; selfTest(renderer: WebGPURenderer): Promise<boolean> }`; `class FFT implements FftLike` (workgroup, `needsScratch = false`, N a power of two 4…2048); `class GlobalFFT implements FftLike` (the old radix-2, `needsScratch = true`); `fftThreads(N): number`; `bitReverse(j, bits): number`; `fftMirror(data: Float64Array, N: number, inverse: boolean): void` (CPU copy of FFT's kernels, N² × 4 row-major, two complex lanes).

- [ ] **Step 1: Write the failing test** — create `src/lib/sim/effects/wake/fft.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { bitReverse, fftMirror, fftThreads } from './fft';
import { fft2 } from './reference';

/** The FFT's contract with the reference: centred spectrum ((−1)^(x+y) before a forward, after an
 *  inverse), unnormalised both ways, two complex lanes per vec4. */
function oracle(data: Float64Array, N: number, inverse: boolean): Float64Array {
    const out = new Float64Array(data.length);
    for (let lane = 0; lane < 2; lane++) {
        const re = new Float64Array(N * N), im = new Float64Array(N * N);
        for (let i = 0; i < N * N; i++) { re[i] = data[4 * i + 2 * lane]; im[i] = data[4 * i + 2 * lane + 1]; }
        const sign = (i: number) => (((i % N) + Math.floor(i / N)) % 2 === 0 ? 1 : -1);
        if (!inverse) for (let i = 0; i < N * N; i++) { re[i] *= sign(i); im[i] *= sign(i); }
        fft2(re, im, N, N, inverse ? +1 : -1);
        if (inverse) for (let i = 0; i < N * N; i++) { re[i] *= sign(i); im[i] *= sign(i); }
        for (let i = 0; i < N * N; i++) { out[4 * i + 2 * lane] = re[i]; out[4 * i + 2 * lane + 1] = im[i]; }
    }
    return out;
}

describe('workgroup FFT (CPU mirror of the kernel)', () => {
    it('threads per row: N/2 below 512, then 256', () => {
        expect(fftThreads(8)).toBe(4);
        expect(fftThreads(512)).toBe(256);
        expect(fftThreads(2048)).toBe(256);
    });
    it('bit reversal over log2(N) bits', () => {
        expect(bitReverse(1, 3)).toBe(4);
        expect(bitReverse(6, 3)).toBe(3);
        expect(bitReverse(1, 11)).toBe(1024);
    });
    for (const N of [4, 8, 64, 256, 1024]) {
        it(`N = ${N}: forward and inverse match the reference (both lanes, centred, unnormalised)`, () => {
            let seed = N;
            const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) - 0.5;
            for (const inverse of [false, true]) {
                const data = new Float64Array(N * N * 4).map(rnd), want = oracle(data, N, inverse);
                fftMirror(data, N, inverse);
                let err = 0, scale = 0;
                for (let i = 0; i < data.length; i++) { err = Math.max(err, Math.abs(data[i] - want[i])); scale = Math.max(scale, Math.abs(want[i])); }
                expect(err / scale).toBeLessThan(1e-12);
            }
        });
    }
    it('N = 2048 (the High strut band) forward', () => {
        const N = 2048, data = new Float64Array(N * N * 4);
        for (let i = 0; i < N * N; i++) { data[4 * i] = Math.cos(i * 0.37); data[4 * i + 3] = Math.sin(i * 0.11); }
        const want = oracle(data, N, false);
        fftMirror(data, N, false);
        let err = 0, scale = 0;
        for (let i = 0; i < data.length; i++) { err = Math.max(err, Math.abs(data[i] - want[i])); scale = Math.max(scale, Math.abs(want[i])); }
        expect(err / scale).toBeLessThan(1e-11);
    }, 120000);
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/wake/fft.test.ts`
Expected: FAIL — `fftThreads is not a function` (and the others).

- [ ] **Step 3: Implement** — in `fft.ts`:
  1. Update the header comment's first lines: "GPU FFTs (TSL): `FFT` keeps a whole row in workgroup memory (one dispatch per direction), `GlobalFFT` (the fallback) is the radix-2 below, adapted from Poseidon …" (keep the MIT notices verbatim).
  2. Extend the TSL import: `Fn, attributeArray, cos, float, instanceIndex, sin, uint, vec2, vec4, workgroupArray, workgroupBarrier`.
  3. Rename `export class FFT` → `export class GlobalFFT implements FftLike`, add `readonly needsScratch = true;`, and replace its `selfTest` body by `return selfTestFft(this, renderer);`.
  4. Add, above `GlobalFFT`:

```ts
export interface FftLike {
    readonly N: number;
    /** Whether build() ping-pongs through `scratch` (GlobalFFT) or transforms in place (FFT). */
    readonly needsScratch: boolean;
    /** Kernels transforming `field` (vec4, two complex lanes) in place. */
    build(field: any, scratch: any, inverse: boolean): any[];
    /** Start-up check (both directions, both lanes) against analytic results. */
    selfTest(renderer: WebGPURenderer): Promise<boolean>;
}

/** Invocations per row: 256, or N/2 for short rows (each does ≥ 1 butterfly per stage). */
export const fftThreads = (N: number): number => Math.min(256, N / 2);

/** j with its low `bits` bits reversed. */
export function bitReverse(j: number, bits: number): number {
    let r = 0;
    for (let b = 0; b < bits; b++) r = (r << 1) | ((j >> b) & 1);
    return r;
}

/** CPU copy of FFT's two kernels (tests): the same load order, butterfly pairing, twiddles and
 *  centring signs, on N² × 4 values (two complex lanes, row-major), in place. */
export function fftMirror(data: Float64Array, N: number, inverse: boolean): void {
    const logN = Math.log2(N), T = fftThreads(N), P = N / T, sgn = inverse ? 1 : -1;
    const sh = new Float64Array(4 * N);
    for (const horizontal of [true, false]) {
        const signLoad = !inverse && horizontal, signStore = inverse && !horizontal;
        for (let line = 0; line < N; line++) {
            const addr = (j: number) => 4 * (horizontal ? line * N + j : j * N + line);
            const par = (j: number) => ((j + line) % 2 === 0 ? 1 : -1);
            for (let t = 0; t < T; t++) for (let r = 0; r < P; r++) {
                const j = t + r * T, s = signLoad ? par(j) : 1, d = 4 * bitReverse(j, logN), a = addr(j);
                for (let c = 0; c < 4; c++) sh[d + c] = data[a + c] * s;
            }
            for (let st = 0; st < logN; st++) {
                const half = 1 << st;
                for (let t = 0; t < T; t++) for (let r = 0; r < P / 2; r++) {
                    const b = t + r * T, pos = b % half;
                    const ia = 4 * (Math.floor(b / half) * 2 * half + pos), ib = ia + 4 * half;
                    const ang = (pos * sgn * Math.PI) / half, wr = Math.cos(ang), wi = Math.sin(ang);
                    for (let l = 0; l < 4; l += 2) {
                        const br = sh[ib + l], bi = sh[ib + l + 1], tr = wr * br - wi * bi, ti = wr * bi + wi * br;
                        const ar = sh[ia + l], ai = sh[ia + l + 1];
                        sh[ia + l] = ar + tr; sh[ia + l + 1] = ai + ti;
                        sh[ib + l] = ar - tr; sh[ib + l + 1] = ai - ti;
                    }
                }
            }
            for (let t = 0; t < T; t++) for (let r = 0; r < P; r++) {
                const j = t + r * T, s = signStore ? par(j) : 1, a = addr(j);
                for (let c = 0; c < 4; c++) data[a + c] = sh[4 * j + c] * s;
            }
        }
    }
}

/** The workgroup FFT: one workgroup per row (then per column) holds the whole line in workgroup
 *  memory — a bit-reversed load (the centring sign on a forward's first pass), log2(N) in-place
 *  radix-2 stages with a barrier between, a store (the centring sign on an inverse's last pass).
 *  Workgroup storage N · 16 B: 16 KB at 1024, 32 KB at 2048 (requested, see webgpu.ts). */
export class FFT implements FftLike {
    readonly logN: number;
    readonly needsScratch = false;
    constructor(readonly N: number) {
        if (!(N >= 4 && N <= 2048 && (N & (N - 1)) === 0)) throw new Error(`FFT: N = ${N} (a power of two, 4…2048)`);
        this.logN = Math.log2(N);
    }

    private pass(buf: any, horizontal: boolean, inverse: boolean): any {
        const N = this.N, logN = this.logN, T = fftThreads(N), P = N / T, sgn = inverse ? 1 : -1;
        const signLoad = !inverse && horizontal, signStore = inverse && !horizontal;
        const sh: any = workgroupArray('vec4', N);
        return Fn(() => {
            const line = instanceIndex.div(uint(T)), t = instanceIndex.mod(uint(T));
            const addr = (j: any) => (horizontal ? line.mul(uint(N)).add(j) : j.mul(uint(N)).add(line));
            const parity = (j: any) => float(1).sub(float(j.add(line).mod(uint(2))).mul(2));   // (−1)^(x+y)
            const brev = (j: any) => {
                let r: any = uint(0);
                for (let b = 0; b < logN; b++) r = r.shiftLeft(uint(1)).bitOr(j.shiftRight(uint(b)).bitAnd(uint(1)));
                return r;
            };
            for (let r = 0; r < P; r++) {
                const j = t.add(uint(r * T));
                const v: any = buf.element(addr(j));
                sh.element(brev(j)).assign(signLoad ? v.mul(parity(j)) : v);
            }
            workgroupBarrier();
            for (let s = 0; s < logN; s++) {
                const half = 1 << s;
                for (let r = 0; r < P / 2; r++) {
                    const b = t.add(uint(r * T));                                   // butterfly 0 … N/2 − 1
                    const pos = b.mod(uint(half));
                    const ia = b.div(uint(half)).mul(uint(2 * half)).add(pos), ib = ia.add(uint(half));
                    const ang = float(pos).mul((sgn * Math.PI) / half);             // ±2π·pos / (2·half)
                    const w = vec2(cos(ang), sin(ang));
                    const A: any = sh.element(ia).toVar(), B: any = sh.element(ib).toVar();
                    const tb = vec4(cmul(w, B.xy), cmul(w, B.zw)).toVar();
                    sh.element(ia).assign(A.add(tb));
                    sh.element(ib).assign(A.sub(tb));
                }
                workgroupBarrier();
            }
            for (let r = 0; r < P; r++) {
                const j = t.add(uint(r * T));
                const v: any = sh.element(j);
                buf.element(addr(j)).assign(signStore ? v.mul(parity(j)) : v);
            }
        })().compute(N * T, [T]);
    }

    build(field: any, _scratch: any, inverse: boolean): any[] {
        return [this.pass(field, true, inverse), this.pass(field, false, inverse)];
    }

    selfTest(renderer: WebGPURenderer): Promise<boolean> {
        return selfTestFft(this, renderer);
    }
}

/** Both directions, both lanes, against analytic results (the start-up check). */
export async function selfTestFft(fft: FftLike, renderer: WebGPURenderer): Promise<boolean> {
    const N = fft.N;
    const field: any = attributeArray(N * N, 'vec4'), scratch: any = fft.needsScratch ? attributeArray(N * N, 'vec4') : null;
    const run = async (fill: (a: Float32Array) => void, inverse: boolean) => {
        const a = field.value.array as Float32Array;
        a.fill(0);
        fill(a);
        field.value.needsUpdate = true;
        renderer.compute(fft.build(field, scratch, inverse));
        return new Float32Array(await renderer.getArrayBufferAsync(field.value));
    };
    // … the body of the old selfTest from `// Inverse: a centred impulse…` through `return err < 1e-3 && …`,
    //   unchanged, with `field.value.dispose?.(); scratch?.value.dispose?.();` for the dispose line …
}
```

In `band.ts`: `import type { FftLike } from './fft';` (replacing `import type { FFT }`) and the constructor parameter `fft: FftLike`; allocate `this.fscr` only when `fft.needsScratch` (`this.fscr = fft.needsScratch ? attributeArray(NN, 'vec4') : null;`, the `fscr` field typed `any`), and in `dispose()` keep `this.fscr` in the list (`b?.value?.dispose?.()`). `wake.ts` keeps `new FFT(spec.n)` — now the workgroup FFT.

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/effects/wake/`
Expected: PASS (fft.test.ts 9 tests; the rest unchanged).

- [ ] **Step 5: GPU check** — reload `/viewer?wakeprof` (Medium and High, cruising): no `[wake] FFT self-test failed` in the console, no validation errors; the wake renders as before (a low view like the aft-box probe shows the strut lines). Then `await __wake.bench()` (reload after).
Expected: `fft1024 ≤ 0.25`, `fft2048 ≤ 1.0` (ms). Record in the ledger.

- [ ] **Step 6 (only if Step 5 misses a gate): the tiled transpose** — give `FFT` a transposed mode: `needsScratch = true`, and `build` = `[row(field), transpose(field, scratch), row(scratch), transpose(scratch, field)]` where `row` is `pass(…, horizontal = true, …)` with the centring sign on the first row pass's load (forward) and the last row pass's store (inverse) — the parity (j + line) is symmetric, so the transposed second pass applies it correctly — and:

```ts
    private transpose(src: any, dst: any): any {
        const N = this.N, TILE = 16, tiles = N / TILE;
        const tile: any = workgroupArray('vec4', TILE * (TILE + 1));
        return Fn(() => {
            const wg = instanceIndex.div(uint(TILE * TILE)), l = instanceIndex.mod(uint(TILE * TILE));
            const bx = wg.mod(uint(tiles)), by = wg.div(uint(tiles)), lx = l.mod(uint(TILE)), ly = l.div(uint(TILE));
            tile.element(ly.mul(uint(TILE + 1)).add(lx)).assign(src.element(by.mul(uint(TILE)).add(ly).mul(uint(N)).add(bx.mul(uint(TILE)).add(lx))));
            workgroupBarrier();
            dst.element(bx.mul(uint(TILE)).add(ly).mul(uint(N)).add(by.mul(uint(TILE)).add(lx))).assign(tile.element(lx.mul(uint(TILE + 1)).add(ly)));
        })().compute(N * N, [TILE * TILE]);
    }
```

Mirror it in `fftMirror` (row pass, transpose, row pass, transpose) and re-run Steps 4–5; ledger the ruling.

- [ ] **Step 7: Commit**

```bash
git add src/lib/sim/effects/wake/fft.ts src/lib/sim/effects/wake/fft.test.ts src/lib/sim/effects/wake/band.ts
git commit -m "wake: the workgroup-memory FFT (a whole row on chip, 2 dispatches per 2D transform; the radix-2 kept as GlobalFFT)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: The reference solver: swept kick, splash in space, depth cull, per-frame sponge

**Files:**
- Modify: `src/lib/sim/effects/wake/reference.ts` (`step`'s `sweep`, `sponge`'s `impulse`, `forcing`'s `cullKH`)
- Modify: `src/lib/sim/effects/wake/params.ts` (`CULL_KH`, `spongeBetaPerFrame`)
- Test: `src/lib/sim/effects/wake/reference.test.ts`

**Interfaces:**
- Produces: `RefBand.step(F, dt, phase?, sweep?: { vx: number; vz: number })`; `RefBand.sponge(beta?, ring?, impulse?: Float64Array)` (φ −= I/ρ in space, natural order x + z·nx, before the mask); `RefBand.forcing(els, cullKH = Infinity)`; `CULL_KH = 9.2`; `spongeBetaPerFrame(beta: number, substeps: number): number` = beta · substeps / SPONGE_EVERY.

- [ ] **Step 1: Write the failing tests** — append to `reference.test.ts`; its `./params` import must list `CULL_KH, SPONGE_BETA_BROAD, SPONGE_BETA_STRUT, SPONGE_RING, spongeBetaPerFrame` (add the missing names):

```ts
describe('the swept kick (a moving source averaged over its substep)', () => {
    const nx = 128, nz = 64, dx = 0.02;
    const slope = (e: Float64Array) => {
        const g = new Float64Array(e.length);
        for (let z = 0; z < nz; z++) for (let x = 0; x < nx; x++) {
            const gx = (e[((x + 1) % nx) + z * nx] - e[((x - 1 + nx) % nx) + z * nx]) / (2 * dx);
            const gz = (e[x + ((z + 1) % nz) * nx] - e[x + ((z - 1 + nz) % nz) * nx]) / (2 * dx);
            g[x + z * nx] = Math.hypot(gx, gz);
        }
        return g;
    };
    const rel = (a: Float64Array, r: Float64Array) => { let e = 0, n = 0; for (let i = 0; i < a.length; i++) { e += (a[i] - r[i]) ** 2; n += r[i] ** 2; } return Math.sqrt(e / n); };
    /** A σ = 2 cm pressure point towed at U for 10 frames, `nsub` substeps per frame. */
    const tow = (nsub: number, sweep: boolean, U: number) => {
        const b = new RefBand(nx, nz, dx), dt = 1 / 60;
        let x = 0.3;
        for (let frame = 0; frame < 10; frame++) {
            x += U * dt;
            const F = b.forcing([{ rx: x, rz: (nz * dx) / 2, h: 0.01, sigma: 0.02, sP: 50, sQ: 0 }]);
            const h = dt / nsub;
            for (let s = 0; s < nsub; s++) b.step(F, h, { dx: U * ((s + 0.5) * h - dt), dz: 0 }, sweep ? { vx: U, vz: 0 } : undefined);
        }
        return slope(b.eta());
    };
    it('at 12 m/s, 4 swept substeps give the 32-substep slopes within 1 %; unswept they bead (> 3 %)', () => {
        const ref = tow(32, true, 12);
        expect(rel(tow(4, true, 12), ref)).toBeLessThan(0.01);
        expect(rel(tow(4, false, 12), ref)).toBeGreaterThan(0.03);
    });
    it('a stopped source: the sweep factor is exactly 1', () => {
        const a = new RefBand(16, 16, 0.1), b = new RefBand(16, 16, 0.1);
        const F = a.forcing([{ rx: 0.8, rz: 0.8, h: 0.05, sigma: 0.1, sP: 10, sQ: 0 }]);
        a.step(F, 0.01); b.step(F, 0.01, undefined, { vx: 0, vz: 0 });
        expect(Array.from(b.eta())).toEqual(Array.from(a.eta()));
    });
});

describe('the splash applied in space (the once-per-frame sponge)', () => {
    it('φ −= I/ρ in space equals kickImpulse in k', () => {
        const n = 64, dx = 0.02, c = n / 2, I = new Float64Array(n * n);
        for (let z = 0; z < n; z++) for (let x = 0; x < n; x++)
            I[x + z * n] = 3e-3 * Math.exp(-(((x - c) * dx) ** 2 + ((z - c) * dx) ** 2) / (2 * 0.03 ** 2));
        const a = new RefBand(n, n, dx), b = new RefBand(n, n, dx);
        a.kickImpulse(I);
        b.sponge(0, SPONGE_RING, I);                       // β = 0: the mask is the identity
        const none = a.forcing([]);
        a.step(none, 0.01); b.step(none, 0.01);            // one step holds the dead modes in both
        const ea = a.eta(), eb = b.eta();
        let err = 0, scale = 0;
        for (let i = 0; i < ea.length; i++) { err = Math.max(err, Math.abs(ea[i] - eb[i])); scale = Math.max(scale, Math.abs(ea[i])); }
        expect(err / scale).toBeLessThan(1e-9);
    });
});

describe('the depth cull (elements sorted by depth, the loop stops at k·h > 9.2)', () => {
    it('dropping the elements with k·h > CULL_KH changes the forcing by < 1e-4 of its peak', () => {
        const b = new RefBand(128, 128, 0.02);
        const els = Array.from({ length: 10 }, (_, j) => ({ rx: 1.28, rz: 1.28, h: 0.02 + 0.1 * j, sigma: 0.02, sP: 100, sQ: 0 }));
        const full = b.forcing(els), cut = b.forcing(els, CULL_KH);
        let d = 0, peak = 0;
        for (let i = 0; i < full.Pr.length; i++) {
            d = Math.max(d, Math.hypot(full.Pr[i] - cut.Pr[i], full.Pi[i] - cut.Pi[i]));
            peak = Math.max(peak, Math.hypot(full.Pr[i], full.Pi[i]));
        }
        expect(d / peak).toBeLessThan(1e-4);
        expect(d).toBeGreaterThan(0);                      // something was actually culled
    });
});

describe('the sponge once per frame (mask^{n/3}: the same absorption per second)', () => {
    const leftPerFrame = (n: number, dx: number, beta: number, U: number, k: number, w: number, substeps: number, frames: number) => {
        const b = new RefBand(n, 1, dx, { gamma0: 0, gammaHigh: 0 });
        const f = new Float64Array(n), x0 = 0.3 * n * dx;
        for (let x = 0; x < n; x++) { const r = x * dx - x0; f[x] = 0.01 * Math.exp(-(r * r) / (2 * w * w)) * Math.cos(k * r); }
        const mean = f.reduce((s, v) => s + v, 0) / n;
        for (let x = 0; x < n; x++) f[x] -= mean;
        b.fromEta(f);
        const e0 = b.energy(), none = b.forcing([]);
        for (let frame = 0; frame < frames; frame++) {
            b.shift(U / 60, 0);
            for (let s = 0; s < substeps; s++) b.step(none, 1 / (60 * substeps));
            b.sponge(spongeBetaPerFrame(beta, substeps));
        }
        return b.energy() / e0;
    };
    it('spongeBetaPerFrame scales with the substeps (β per 3 substeps)', () => {
        expect(spongeBetaPerFrame(2.5, 3)).toBeCloseTo(2.5, 12);
        expect(spongeBetaPerFrame(2.5, 4)).toBeCloseTo(10 / 3, 12);
    });
    it('the strut bands at 2 cm (1024², 2048²) absorb what leaves astern at 15 m/s: < 1 % re-enters', () => {
        expect(leftPerFrame(1024, 0.02, SPONGE_BETA_STRUT, 15, 30, 0.5, 4, 90)).toBeLessThan(0.01);
        expect(leftPerFrame(2048, 0.02, SPONGE_BETA_STRUT, 15, 30, 0.5, 4, 150)).toBeLessThan(0.01);
        expect(leftPerFrame(512, 0.04, SPONGE_BETA_STRUT, 15, 30, 0.5, 4, 90)).toBeLessThan(0.01);
    });
    it("the broad band per frame still absorbs a turn's re-centring (25 m/s): < 1 %", () => {
        expect(leftPerFrame(256, 1, SPONGE_BETA_BROAD, 25, 1.5, 8, 1, 420)).toBeLessThan(0.01);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/wake/reference.test.ts`
Expected: FAIL — `spongeBetaPerFrame is not a function` / `CULL_KH` undefined (the whole file fails to import).

- [ ] **Step 3: Implement** — in `params.ts` (after `SPONGE_BETA_STRUT`):

```ts
/** The sponge once per frame: β per SPONGE_EVERY substeps, scaled to the frame's substeps (mask^{n/3}). */
export const spongeBetaPerFrame = (beta: number, substeps: number): number => (beta * substeps) / SPONGE_EVERY;
/** The forcing loop stops at the first element (sorted by depth) with k·h above this: e^{−k·h} < 10⁻⁴. */
export const CULL_KH = 9.2;
```

In `reference.ts`:

`forcing(els: readonly BandElement[], cullKH = Infinity): Forcing` — inside the element loop, first line: `if (k * e.h > cullKH) continue;`.

`step(F: Forcing, dt: number, phase?: { dx: number; dz: number }, sweep?: { vx: number; vz: number }): void` — after the `if (phase) { … }` block:

```ts
            if (sweep) {
                // The source moves at v through the substep: its time-averaged spectrum, sinc(k·v·dt/2).
                const x = 0.5 * dt * (this.kx[i] * sweep.vx + this.kz[i] * sweep.vz);
                const s = Math.abs(x) < 1e-9 ? 1 : Math.sin(x) / x;
                Pr *= s; Pi *= s; Qr *= s; Qi *= s;
            }
```

`sponge(beta = SPONGE_BETA, ring = SPONGE_RING, impulse?: Float64Array): void` — right after `fft2(re, im, nx, nz, +1);`:

```ts
        // The spray's landing impulses (N·s/m², physical, x fastest): φ −= I/ρ in space.
        if (impulse) for (let j = 0; j < n; j++) im[j] -= impulse[j] / this.rho;
```

Update the doc comments of the three methods to name the new parameters.

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/effects/wake/reference.test.ts`
Expected: PASS. If a per-frame sponge case misses 1 %, raise `SPONGE_BETA_STRUT` (or `_BROAD`) until the old every-3-steps tests and the new per-frame tests both pass, and ledger it as a ruling.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/effects/wake/reference.ts src/lib/sim/effects/wake/reference.test.ts src/lib/sim/effects/wake/params.ts
git commit -m "wake reference: the swept kick (sinc(k·v·h/2)), the splash applied in space by the sponge, the depth cull, the sponge once per frame

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: Bands per quality, the forcing floor, depth-sorted packing, substeps, inline modes

**Files:**
- Modify: `src/lib/sim/effects/wake/band.ts` (`bandsFor`, `BandCaps`, `MEDIUM_STRUT`, `sigmaFloor`, `substepsFor`, `modeAt`; `WAKE_BANDS` kept until Task 8)
- Modify: `src/lib/sim/effects/wake/params.ts` (`SUBSTEP_LENGTH`)
- Modify: `src/lib/sim/effects/wake/forcing.ts` (`sigmaMin` parameters, `packElements` sorted)
- Modify: `src/lib/sim/effects/wake/wake.ts:160` (the `substepsFor` call)
- Test: `src/lib/sim/effects/wake/band.test.ts`, `src/lib/sim/effects/wake/forcing.test.ts`

**Interfaces:**
- Consumes: `SIGMA_MIN` (0.06, now "the floor without a strut band").
- Produces: `interface BandCaps { workgroupStorage: number; workgroupFFT: boolean }`; `bandsFor(q: QualityLevel, caps: BandCaps): BandSpec[]`; `MEDIUM_STRUT: BandSpec`; `sigmaFloor(specs: readonly BandSpec[]): number`; `substepsFor(speed: number, dt: number, dx: number): number` = clamp(⌈U·dt / max(SUBSTEP_LENGTH, dx/2)⌉, 1, 4); `modeAt(q, m, n, dx, depth): [kx, kz, K, w]`; `liftElements(…, out, sigmaMin = SIGMA_MIN)`; `strutElements(struts, out, sigmaMin = SIGMA_MIN)`; `packElements` packs the elements sorted by depth (ascending), keeping the shallowest MAX_ELEMENTS.

- [ ] **Step 1: Write the failing tests** — in `band.test.ts` add `bandsFor, sigmaFloor, modeAt, MEDIUM_STRUT` to the `./band` import and append:

```ts
describe('bands per quality and device (spec: High 2048² at 2 cm, Medium 1024² at 2 cm)', () => {
    const wg32 = { workgroupStorage: 32768, workgroupFFT: true }, wg16 = { workgroupStorage: 16384, workgroupFFT: true };
    it('Low: the broad band only', () => {
        expect(bandsFor('low', wg32)).toEqual([{ n: 256, dx: 1, split: 'broad', ahead: 0.25 }]);
    });
    it('High: 2048² at 2 cm with 32 KB of workgroup storage, 1024² without (Review Focus 3)', () => {
        expect(bandsFor('high', wg32)[1]).toEqual({ n: 2048, dx: 0.02, split: 'strut', ahead: 0.25 });
        expect(bandsFor('high', wg16)[1]).toEqual({ n: 1024, dx: 0.02, split: 'strut', ahead: 0.25 });
    });
    it('Medium: MEDIUM_STRUT (1024² at 2 cm unless the gate drops it)', () => {
        expect(bandsFor('medium', wg16)[1]).toEqual(MEDIUM_STRUT);
    });
    it('the fallback FFT: the old sizes (High 512² at 4 cm, Medium 256² at 6 cm)', () => {
        const old = { workgroupStorage: 32768, workgroupFFT: false };
        expect(bandsFor('high', old)[1]).toEqual({ n: 512, dx: 0.04, split: 'strut', ahead: 0.25 });
        expect(bandsFor('medium', old)[1]).toEqual({ n: 256, dx: 0.06, split: 'strut', ahead: 0.25 });
    });
    it("the forcing floor is the strut band's cell (0.06 m without one)", () => {
        expect(sigmaFloor(bandsFor('high', wg32))).toBe(0.02);
        expect(sigmaFloor(bandsFor('low', wg32))).toBe(0.06);
        expect(sigmaFloor(bandsFor('high', { workgroupStorage: 0, workgroupFFT: false }))).toBe(0.04);
    });
    it('modeAt is the mode table (the GPU computes it inline)', () => {
        const t = modeTable(16, 0.02, 3);
        for (const [q, m] of [[9, 8], [3, 12], [15, 1]]) {
            const i = 4 * (q + m * 16), [kx, kz, K, w] = modeAt(q, m, 16, 0.02, 3);
            expect([kx, kz, K, w].map((v) => Math.fround(v))).toEqual([t[i], t[i + 1], t[i + 2], t[i + 3]]);
        }
    });
});
```

and in the existing `describe('substeps', …)` add:

```ts
    it('the substep length is 3 cm or half the cell, not the forcing floor (a 2 cm band at 1.2 m/s: 1)', () => {
        expect(substepsFor(1.2, 1 / 60, 0.02)).toBe(1);
        expect(substepsFor(6, 1 / 60, 0.02)).toBe(4);
        expect(substepsFor(6, 1 / 60, 1)).toBe(1);
    });
```

In `forcing.test.ts` append (import `packElements` if not already):

```ts
describe('the forcing floor per quality and the depth order (spec: the strut cell; the cull needs sorted depths)', () => {
    it('strutElements floors σ at the given cell', () => {
        const out: WakeElement[] = [];
        strutElements([{ point: new Vector3(0, 0, 0), bottom: new Vector3(0, -0.8, 0), chordDir: new Vector3(1, 0, 0), chord: 0.1, thickness: 0.012, flowSpeed: 6 }], out, 0.02);
        expect(out.every((e) => e.sigma === 0.02)).toBe(true);
    });
    it('packElements packs by depth, shallowest first', () => {
        const els: WakeElement[] = [0.5, 0.01, 0.2].map((h) => ({ x: 0, z: 0, h, sigma: 0.02, s: 1, kind: 'P' as const }));
        const out = new Float32Array(8 * 96);
        expect(packElements(els, 0, 0, out)).toBe(3);
        expect([out[2], out[10], out[18]]).toEqual([Math.fround(0.01), Math.fround(0.2), Math.fround(0.5)]);
    });
});
```

(`Vector3`, `WakeElement`, `strutElements` are already imported by the file; add whichever is missing.)

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/wake/band.test.ts src/lib/sim/effects/wake/forcing.test.ts`
Expected: FAIL — `bandsFor is not a function`, the new `substepsFor` case (old formula gives 2), the σ floor (old gives 0.06) and the packing order.

- [ ] **Step 3: Implement** — `params.ts`: after `SIGMA_MIN` rewrite its comment to "The forcing floor without a strut band (Low); with one, the strut band's cell (band.ts sigmaFloor)." and add:

```ts
/** A substep advances the elements by at most this (m) — or half the band's cell, if larger. */
export const SUBSTEP_LENGTH = 0.03;
```

`band.ts` (import `SIGMA_MIN, SUBSTEP_LENGTH` from `./params`, `type QualityLevel` from `$lib/sim/stores/renderQuality`):

```ts
const BROAD: BandSpec = { n: 256, dx: 1, split: 'broad', ahead: 0.25 };
const strutBand = (n: number, dx: number): BandSpec => ({ n, dx, split: 'strut', ahead: 0.25 });
/** Medium's strut band (Task 9's gate may drop it to 512² at 4 cm). */
export const MEDIUM_STRUT: BandSpec = strutBand(1024, 0.02);

/** What the device allows: its granted workgroup storage, and whether the workgroup FFT passed its self-test. */
export interface BandCaps { workgroupStorage: number; workgroupFFT: boolean }

/** The bands per quality (spec table): High's 2048² needs 32 KB of workgroup storage; the fallback
 *  (GlobalFFT) keeps the sizes it was costed at. */
export function bandsFor(q: QualityLevel, caps: BandCaps): BandSpec[] {
    if (q === 'low') return [BROAD];
    if (!caps.workgroupFFT) return [BROAD, q === 'high' ? strutBand(512, 0.04) : strutBand(256, 0.06)];
    if (q === 'high') return [BROAD, caps.workgroupStorage >= 32768 ? strutBand(2048, 0.02) : strutBand(1024, 0.02)];
    return [BROAD, MEDIUM_STRUT];
}

/** The forcing floor: the strut band's cell (both bands see the same σ), SIGMA_MIN without one. */
export const sigmaFloor = (specs: readonly BandSpec[]): number => specs.find((s) => s.split === 'strut')?.dx ?? SIGMA_MIN;
```

replace `substepsFor`:

```ts
export const substepsFor = (speed: number, dt: number, dx: number): number =>
    Math.min(MAX_SUBSTEPS, Math.max(1, Math.ceil((Math.max(speed, 0) * dt) / Math.max(SUBSTEP_LENGTH, dx / 2))));
```

and refactor `modeTable` onto `modeAt`:

```ts
/** Mode (q, m) of an n² band (centred order): kx, kz, K = k·tanh(k·d), ω = √(K·(g + σk²/ρ)). */
export function modeAt(q: number, m: number, n: number, dx: number, depth: number): [number, number, number, number] {
    const L = n * dx, c = n >> 1;
    const kx = ((q - c) * 2 * Math.PI) / L, kz = ((m - c) * 2 * Math.PI) / L, k = Math.hypot(kx, kz);
    const K = k * (Number.isFinite(depth) ? Math.tanh(k * depth) : 1);
    return [kx, kz, K, Math.sqrt(K * (G + (SIGMA_TENSION * k * k) / RHO))];
}

export function modeTable(n: number, dx: number, depth: number): Float32Array {
    const out = new Float32Array(n * n * 4);
    for (let m = 0; m < n; m++) for (let q = 0; q < n; q++) out.set(modeAt(q, m, n, dx, depth), 4 * (q + m * n));
    return out;
}
```

`forcing.ts`: `liftElements(panels, gamma, fade, linkWorld, waterVelocity, seaHeight, out, sigmaMin = SIGMA_MIN)` with `sigma: Math.max(0.5 * span, sigmaMin)`; `strutElements(struts, out, sigmaMin = SIGMA_MIN)` with `const sigma = Math.max(e.thickness, sigmaMin);`; `packElements`:

```ts
const order: number[] = [];
export function packElements(els: readonly WakeElement[], ox: number, oz: number, out: Float32Array): number {
    const n = Math.min(els.length, MAX_ELEMENTS);
    if (els.length > MAX_ELEMENTS && !warned) {
        warned = true;
        console.warn(`[wake] ${els.length} forcing elements, the ${MAX_ELEMENTS} shallowest kept`);
    }
    // Shallowest first: the GPU's element loop stops at the first too deep for the mode (CULL_KH).
    order.length = 0;
    for (let j = 0; j < els.length; j++) order.push(j);
    order.sort((a, b) => els[a].h - els[b].h || a - b);
    for (let j = 0; j < n; j++) {
        const e = els[order[j]], o = 8 * j;
        out[o] = e.x - ox; out[o + 1] = e.z - oz; out[o + 2] = e.h; out[o + 3] = e.sigma;
        out[o + 4] = e.kind === 'P' ? e.s : 0; out[o + 5] = e.kind === 'Q' ? e.s : 0; out[o + 6] = 0; out[o + 7] = 0;
    }
    return n;
}
```

`wake.ts:160`: `substeps: substepsFor(speed, f.dt, band.spec.dx),` (and drop `SIGMA_MIN` from its params import if now unused).

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/effects/wake/`
Expected: PASS (the existing `substepsFor(…, 0.06/1/0.1)` cases give the same counts: max(0.03, dx/2) equals the old max(SIGMA_MIN, dx)/2).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/effects/wake/band.ts src/lib/sim/effects/wake/band.test.ts src/lib/sim/effects/wake/params.ts src/lib/sim/effects/wake/forcing.ts src/lib/sim/effects/wake/forcing.test.ts src/lib/sim/effects/wake/wake.ts
git commit -m "wake: bands per quality and device (bandsFor), the forcing floor at the strut cell, depth-sorted packing, the substep length decoupled, modeAt

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Each band owns its texture (the slot swaps a texture node)

**Files:**
- Modify: `src/lib/sim/effects/waterHooks.ts:58-99` (`bandTexture` exported, `bandSlot` with `tex`/`size`, `bandSample`)
- Modify: `src/lib/sim/effects/wake/band.ts` (`GpuBand.texture`; constructor `(spec, fft)`)
- Modify: `src/lib/sim/effects/wake/wake.ts:66-74,215-222` (assign `slot.tex.value`/`slot.size.value`; dispose restores the blank)
- Modify: `src/lib/sim/effects/trail/trailField.ts:133` (sample `slot.tex`)
- Test: `src/lib/sim/effects/wake/wake.test.ts`, `src/lib/sim/effects/wake/band.test.ts` (the helper from Task 2)

**Interfaces:**
- Produces: `bandTexture(n: number): StorageTexture`; `BLANK_BAND: StorageTexture` (4², exported from waterHooks); `BandSlot.tex` (a `texture()` node), `BandSlot.size` (a `uniform`, texels per side); `GpuBand.texture: StorageTexture` (n², its own; disposed with the band); `new GpuBand(spec: BandSpec, fft: FftLike)`.

- [ ] **Step 1: Write the failing test** — append inside `describe('SpectralWake on a fake renderer …')` in `wake.test.ts` (import `BLANK_BAND` with `wakeBands`):

```ts
    it("each band's own texture goes into its slot; dispose restores the blank (Review Focus 1)", async () => {
        const w = new SpectralWake(renderer, 'medium', () => {});
        const strut = w.bands.find((b) => b.spec.split === 'strut')!;
        expect(wakeBands.strut.tex.value).toBe(strut.texture);
        expect(wakeBands.strut.size.value).toBe(strut.spec.n);
        expect(strut.texture.image.width).toBe(strut.spec.n);
        w.dispose();
        expect(wakeBands.strut.tex.value).toBe(BLANK_BAND);
    });
```

and in `band.test.ts` change the Task 2 test's construction to `new GpuBand({ n: 16, dx: 0.1, split: 'strut', ahead: 0.25 }, new FFT(16))` and delete the `wakeTexture16` helper and its `StorageTexture` import.

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/wake/wake.test.ts src/lib/sim/effects/wake/band.test.ts`
Expected: FAIL — `wakeBands.strut.tex` undefined / `BLANK_BAND` not exported.

- [ ] **Step 3: Implement** — `waterHooks.ts` (replace lines 58-99):

```ts
// The spectral wake's bands as the water samples them: each band writes its own n² texture
// (η, ∂η/∂x, ∂η/∂z, fold) per cell; texel i ↔ band-relative position i·dx. The slot holds one texture
// node whose value the owner swaps when the bands are built (sampled clones read the base's), so a
// quality change or the FFT fallback only changes the value. wake.ts sets the uniforms each frame.
export function bandTexture(n: number): StorageTexture {
    const t = new StorageTexture(n, n);
    t.type = HalfFloatType;
    t.wrapS = t.wrapT = ClampToEdgeWrapping;
    t.minFilter = t.magFilter = LinearFilter;
    t.generateMipmaps = false;
    return t;
}
/** A slot's texture while no band owns it. */
export const BLANK_BAND = bandTexture(4);
function bandSlot() {
    return {
        tex: texture(BLANK_BAND),
        /** Texels per side of the current texture. */
        size: uniform(4),
        /** The band's cell-0 corner, world (f32: the coarse tiles' sampling). */
        origin: uniform(new Vector2()),
        /** The fine tile's centre minus the band's origin (f64 on the CPU). */
        fine: uniform(new Vector2()),
        dx: uniform(1),
        n: uniform(4),
        on: uniform(0),
        /** The origin in f64 (for the fine tile's offset). */
        originF64: [0, 0] as [number, number],
    };
}
export type BandSlot = ReturnType<typeof bandSlot>;
export const wakeBands = {
    broad: bandSlot(),
    strut: bandSlot(),
    /** 1: the wake displaces the surface; 0: the exact surface (slopes kept). */
    height: uniform(1),
    /** The fine tile: centre x, z (world), half size (−1: no fine tile). */
    fineBox: uniform(new Vector3(0, 0, -1)),
};

/** (η, ∂η/∂x, ∂η/∂z, fold) at a band-relative position; 0 outside the band or while it is off. */
export const bandSample = (b: BandSlot, rel: any): any => {
    const cells = rel.div(b.dx);
    const uv = cells.add(0.5).div(b.size);
    const edge = min(min(cells.x, cells.y), min(b.n.sub(1).sub(cells.x), b.n.sub(1).sub(cells.y)));
    const inside = smoothstep(0, 2, edge).mul(b.on);
    return b.tex.sample(uv).level(float(0)).mul(inside);    // level 0: sampled in the vertex stage too
};
```

`band.ts`: `import { bandTexture } from '$lib/sim/effects/waterHooks';`; field `readonly texture: StorageTexture;`; constructor `constructor(readonly spec: BandSpec, fft: FftLike)` with `this.texture = bandTexture(spec.n);` before `this.k = this.kernels();`; `kernels()` uses `this.texture` in `writeOut`; `dispose()` adds `this.texture.dispose();`.

`wake.ts` constructor loop: `const band = new GpuBand(spec, fft); slot.tex.value = band.texture; slot.size.value = spec.n; this.bands.push(band);` (drop the `slot.texture` argument); import `BLANK_BAND`; in `dispose()` before disposing the bands:

```ts
        for (const [i, s] of this.slots.entries()) if (s.tex.value === this.bands[i]?.texture) s.tex.value = BLANK_BAND;
```

`trailField.ts:133`: `fold.addAssign((slot.tex.sample(cells.add(0.5).div(slot.size)).level(float(0)) as any).w);` (drop `texture` from its TSL import if now unused).

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/effects/`
Expected: PASS (all effects tests).

- [ ] **Step 5: GPU check** — reload `/viewer` (Medium, then High; cruising): the water shows the wake as before (a low view: the strut lines), the trail's breaking foam still appears where the broad band folds when hull-borne, no validation errors; switch High → Medium → High with the quality chips: still no errors.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/effects/waterHooks.ts src/lib/sim/effects/wake/band.ts src/lib/sim/effects/wake/wake.ts src/lib/sim/effects/wake/wake.test.ts src/lib/sim/effects/wake/band.test.ts src/lib/sim/effects/trail/trailField.ts
git commit -m "wake: each band owns its n² texture; the slots swap a texture node (the water, the trail and the fallback follow)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: The band's frame: one advance kernel, the sponge once per frame with the splash

**Files:**
- Modify: `src/lib/sim/effects/wake/band.ts` (header comment; fields; uniforms; `kernels()`; `frameKernels()`; `clear()`; `dispose()`)
- Test: `src/lib/sim/effects/wake/band.test.ts`

**Interfaces:**
- Consumes: `FftLike` (Task 3), `CULL_KH`, `spongeBetaPerFrame` (Task 4), `bandTexture` (Task 6), sorted elements (Task 5).
- Produces: `GpuBand.frameKernels(f)` returns `[pressureRaster, …fftFwd, pressureStore]` (hull-borne only) + `[advance, packZ, …fftInv, mask, …fftFwd, unpack, packOut, …fftInv, writeOut]`; kernels named `advance`, `mask` (+ splash); the `modes`, `force` buffers and the per-substep `modesSteps` removed.

- [ ] **Step 1: Write the failing test** — append to `band.test.ts` (import `Matrix4` from `three`, `SPONGE_BETA_STRUT, spongeBetaPerFrame` from `./params`):

```ts
describe('the band frame schedule (spec: 3 FFTs per frame, 4 hull-borne; one advance kernel)', () => {
    const frame = (hull: boolean, splash: boolean) => ({
        dt: 1 / 60, substeps: 4, shift: [0.1, 0] as [number, number], velocity: [6, 0] as [number, number],
        elements: new Float32Array(8 * 96), count: 0, depth: Infinity, splash,
        hull: hull ? { data: new Float32Array(160 * 160 * 2), x0: 0, z0: 0, cell: 0.1, toMap: new Matrix4(), fromMap: new Matrix4(), originX: 0, originZ: 0 } : null,
    });
    const make = () => new GpuBand({ n: 16, dx: 0.02, split: 'strut', ahead: 0.25 }, new FFT(16)) as any;
    const ffts = (b: any, list: any[]) => { const s = new Set([...b.fftInv, ...b.fftFwd]); return list.filter((k) => s.has(k)).length / b.fftInv.length; };
    it('foilborne with the splash: the sponge and the output only (the splash rides the sponge)', () => {
        const b = make(), list = b.frameKernels(frame(false, true));
        expect(ffts(b, list)).toBe(3);
        expect(list.filter((k: any) => k === b.k.advance)).toHaveLength(1);
        expect(list).not.toContain(b.k.pressureRaster);
        expect(b.u.spongeBeta.value).toBeCloseTo(spongeBetaPerFrame(SPONGE_BETA_STRUT, 4), 9);
    });
    it('hull-borne: + the pressure raster and its forward FFT (Review Focus 4)', () => {
        const b = make(), list = b.frameKernels(frame(true, false));
        expect(ffts(b, list)).toBe(4);
        expect(list[0]).toBe(b.k.pressureRaster);
    });
    it('every frame sponges (no counter across frames)', () => {
        const b = make();
        for (let i = 0; i < 3; i++) expect(b.frameKernels(frame(false, false))).toContain(b.k.mask);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/wake/band.test.ts`
Expected: FAIL — `b.k.advance` undefined (3 FFTs expected, the old frame schedules the splash's pressure FFT and sponges every 3 substeps; `spongeBeta` undefined).

- [ ] **Step 3: Implement** — in `band.ts`:
  1. Header comment (lines 1-7): "One spectral wake band on the GPU (TSL compute): the state (η̂, φ̂) per mode in centred order; per frame [the hull's pressure raster, forward-FFT'd, while hull-borne] → one advance kernel over the modes (the mode computed inline; the elements' analytic spectra, sorted by depth and cut at k·h > CULL_KH; the frame's origin shift; n substeps of half kick (the swept kick: sinc(k·v·h/2)) → exact rotation → half kick → damping) → the sponge (η + iφ to space, the spray's landing impulses φ −= I/ρ, × mask^{n/3}, back, unpacked) → the output inverse FFT into the band's texture and the spray's η buffer. Mirrors reference.ts (tested there)."
  2. TSL import: add `Break, abs, tanh`; drop `uniformArray` only if unused (it is still used by `el`/`pts`). Params import: add `CULL_KH, spongeBetaPerFrame`; drop `SPONGE_EVERY`.
  3. Fields: remove `force`, `modes`, `depth`, `steps`; constructor: remove their allocations and `this.fftInv/fftFwd` unchanged; the uniforms become:

```ts
        this.u = {
            kmax: uniform(Math.PI / dx), area: uniform(L * L), invNN: uniform(1 / NN),
            strut: uniform(spec.split === 'strut' ? 1 : 0),
            depth: uniform(1e4), finiteDepth: uniform(0),
            nEl: uniform(0, 'int'),
            el: uniformArray(Array.from({ length: 2 * MAX_ELEMENTS }, () => new Vector4()), 'vec4'),
            h: uniform(0), dtFrame: uniform(0), nSub: uniform(1, 'int'),
            vel: uniform(new Vector2()), shift: uniform(new Vector2()),
            hullOn: uniform(0), splashOn: uniform(0), spongeBeta: uniform(0),
            toMap: uniform(new Matrix4()), fromMap: uniform(new Matrix4()),
            hullGrid: uniform(new Vector4()), origin: uniform(new Vector2()),
            nPts: uniform(0, 'int'), pts: uniformArray(Array.from({ length: 8 }, () => new Vector2()), 'vec2'),
        };
```

  4. In `kernels()`: the buffer line becomes `const S = this.state, H = this.hullSpec, B = this.fbuf, E = this.etaBuffer;` (no `F`, `M`); replace `forcing`, `modesKernel`/`modesSteps` by (keep `cxz`, `rot`, `weight`):

```ts
        const L = n * dx, TWO_PI_L = (2 * Math.PI) / L, half = n / 2;
        /** The mode at index i (as band.ts modeAt): kx, kz, k, K = k·tanh(k·d), ω = √(K·(g + σk²/ρ)). */
        const modeOf = (i: any) => {
            const [x, z] = cxz(i);
            const kx = float(int(x).sub(half)).mul(TWO_PI_L), kz = float(int(z).sub(half)).mul(TWO_PI_L);
            const k = sqrt(kx.mul(kx).add(kz.mul(kz)));
            const K = select(u.finiteDepth.greaterThan(0.5), k.mul(tanh(min(k.mul(u.depth), 20))), k);
            const w = sqrt(K.mul(float(G).add(k.mul(k).mul(SIGMA_TENSION / RHO))));
            return { x, z, kx, kz, k, K, w };
        };

        // Per frame, per mode: the forcing (elements + hull, split-weighted, per unit area), the frame's
        // origin shift, then n substeps (swept half kick → rotation → half kick → damping).
        const advance = Fn(() => {
            const i = instanceIndex, { x, z, kx, kz, k, K, w } = modeOf(i);
            const p = vec2(0, 0).toVar(), q = vec2(0, 0).toVar();
            Loop({ start: int(0), end: u.nEl, condition: '<' }, ({ i: j }: any) => {
                const a: any = u.el.element(j.mul(2)), b: any = u.el.element(j.mul(2).add(1));
                If(k.mul(a.z).greaterThan(CULL_KH), () => { Break(); });        // sorted by depth: the rest are deeper
                const att = k.mul(a.z).add(k.mul(k).mul(a.w).mul(a.w).mul(0.5));
                If(att.lessThan(20), () => {
                    const amp = exp(att.negate()), ph = kx.mul(a.x).add(kz.mul(a.y)).negate();
                    const c = vec2(cos(ph), sin(ph)).mul(amp);
                    p.addAssign(c.mul(b.x));
                    q.addAssign(c.mul(b.y));
                });
            });
            const wgt = weight(k).div(u.area);
            const hp = select(u.hullOn.greaterThan(0.5), (H.element(i) as any).mul(u.area), vec2(0, 0));
            const P0 = p.add(hp).mul(wgt), Q0 = q.mul(wgt);
            // The swept kick: a source moving at v, averaged over the substep — sinc(k·v·h/2) (1 at rest).
            const kv = kx.mul(u.vel.x).add(kz.mul(u.vel.y));
            const sx = kv.mul(u.h).mul(0.5);
            const sweep = select(abs(sx).lessThan(1e-4), float(1), sin(sx).div(sx));
            const sph = kx.mul(u.shift.x).add(kz.mul(u.shift.y));
            const st: any = S.element(i);
            const eta = rot(st.xy, sph).toVar(), phi = rot(st.zw, sph).toVar();
            const c = cos(w.mul(u.h)), s = sin(w.mul(u.h)), a = K.div(max(w, 1e-12)), hk = u.h.mul(0.5);
            const damp = exp(float(GAMMA0).add(float(GAMMA_HIGH).mul(k.div(u.kmax).pow(4))).mul(u.h).negate());
            Loop({ start: int(0), end: u.nSub, condition: '<' }, ({ i: sI }: any) => {
                // The elements sit at their frame-end positions: at substep s they are (τ_s − dt)·v back.
                const dph = kv.mul(float(sI).add(0.5).mul(u.h).sub(u.dtFrame)).negate();
                const Pk = rot(P0, dph).mul(sweep), Qk = rot(Q0, dph).mul(sweep);
                const e1 = eta.add(Qk.mul(hk)), p1 = phi.sub(Pk.mul(hk.div(RHO)));
                const e2 = e1.mul(c).add(p1.mul(a.mul(s))), p2 = p1.mul(c).sub(e1.mul(s.div(max(a, 1e-12))));
                eta.assign(e2.add(Qk.mul(hk)).mul(damp));
                phi.assign(p2.sub(Pk.mul(hk.div(RHO))).mul(damp));
            });
            const zero = k.lessThan(1e-9).or(x.equal(0)).or(z.equal(0));   // k = 0, the Nyquist row / column
            S.element(i).assign(select(zero, vec4(0), vec4(eta, phi)));
        })().compute(NN);
```

     replace `mask` by:

```ts
        const splash: any = this.splashBuffer;
        const mask = Fn(() => {
            const i = instanceIndex, [x, z] = cxz(i);
            const f = (c: any) => {
                const uu = float(c).div(n), d = min(uu, float(1).sub(uu)), sr = max(float(0), float(1).sub(d.div(SPONGE_RING)));   // as reference.ts
                return exp(sr.mul(sr).mul(u.spongeBeta.negate()));
            };
            // The spray's landing impulses (N·s per cell, read and cleared): φ −= I/ρ in space, before the mask.
            const dep = float(atomicLoad(splash.element(i)) as any).mul(1e-6);
            atomicStore(splash.element(i), 0);
            const I = select(u.splashOn.greaterThan(0.5), dep.div(dx * dx), float(0));
            const v: any = B.element(i);
            B.element(i).assign(vec4(v.x, v.y.sub(I.div(RHO)), v.z, v.w).mul(f(x).mul(f(z))));
        })().compute(NN);
```

     in `packOut` replace the `md` reads by `const { kx, kz, k } = modeOf(instanceIndex)` (`kzk = kz.add(k)`, `A = st.xy.mul(float(1).sub(kx))`); `writeOut` writes `this.texture`; in `pressureRaster` drop the splash lines (`dep`, `atomicStore`, `splashP`, `pTotal`) and assign `B.element(instanceIndex).assign(vec4(hullP, 0, 0, 0));` (its comment: "Pressure: the hull's ρ·g·max(0, sea − bottom) in space → forward FFT → hullSpec (1/N²)"); return `{ advance, packZ, mask, unpack, packOut, writeOut, pressureRaster, pressureStore, sample, clear }`.
  5. `frameKernels`:

```ts
    frameKernels(f: BandFrame): any[] {
        this.lastFrame = f;
        const u = this.u, k = this.k;
        const finite = Number.isFinite(f.depth);
        u.depth.value = finite ? f.depth : 1e4;
        u.finiteDepth.value = finite ? 1 : 0;
        (u.el.array as Vector4[]).forEach((v, i) => v.fromArray(f.elements, 4 * i));
        u.nEl.value = f.count;
        u.hullOn.value = f.hull ? 1 : 0;
        u.splashOn.value = f.splash ? 1 : 0;
        const n = Math.min(Math.max(f.substeps, 1), MAX_SUBSTEPS);
        u.nSub.value = n;
        u.h.value = f.dt / n;
        u.dtFrame.value = f.dt;
        u.vel.value.set(f.velocity[0], f.velocity[1]);
        u.shift.value.set(f.shift[0], f.shift[1]);
        u.spongeBeta.value = spongeBetaPerFrame(this.spec.split === 'strut' ? SPONGE_BETA_STRUT : SPONGE_BETA_BROAD, n);
        const list: any[] = [];
        if (f.hull) {
            this.hullMap.value.array.set(f.hull.data);
            this.hullMap.value.needsUpdate = true;
            u.toMap.value.copy(f.hull.toMap);
            u.fromMap.value.copy(f.hull.fromMap);
            u.hullGrid.value.set(f.hull.x0, f.hull.z0, f.hull.cell, 160);
            u.origin.value.set(f.hull.originX, f.hull.originZ);
            list.push(k.pressureRaster, ...this.fftFwd, k.pressureStore);
        }
        list.push(k.advance, k.packZ, ...this.fftInv, k.mask, ...this.fftFwd, k.unpack, k.packOut, ...this.fftInv, k.writeOut);
        return list;
    }
```

  6. `clear()`: drop `this.steps = 0;`. `dispose()`: the buffer list without `force`/`modes`.

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/effects/wake/`
Expected: PASS (the schedule tests; the Task 2 frame-kernels test; the fake-renderer SpectralWake tests).

- [ ] **Step 5: GPU check** — reload `/viewer?wakeprof` at the current sizes (Medium 256² / High 512², unchanged yet): no validation errors; a low cruise view shows the strut lines as in the aft-box probe; drive in a turn and stop: no NaN (the readback: `__wake.spectral().bands.map(b => …)` via `gpu.getArrayBufferAsync(b.etaBuffer.value)` all finite); hull-borne at low speed (the hull wash and the hull's waves still form). `await __wake.bench()` (reload after): record per-band ms.
Expected: `strut512` well below its Task 2 baseline (≈ 0.85 ms), `broad256` below ≈ 0.5 ms.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/effects/wake/band.ts src/lib/sim/effects/wake/band.test.ts
git commit -m "wake: one advance kernel per frame (inline modes, depth-culled forcing, the swept kick, fused substeps); the sponge once per frame carries the splash

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: The wake owner: the new sizes, the forcing floor, the FFT fallback

**Files:**
- Modify: `src/lib/sim/effects/wake/wake.ts` (constructor → `build()`, `bandsFor` + the store, `sigmaFloor`, the fallback)
- Modify: `src/lib/sim/effects/wake/band.ts` (remove `WAKE_BANDS`)
- Modify: `src/lib/sim/effects/wake/band.test.ts` (the old `WAKE_BANDS` tests → `bandsFor`)
- Test: `src/lib/sim/effects/wake/wake.test.ts`

**Interfaces:**
- Consumes: `bandsFor`, `sigmaFloor` (Task 5), `FFT`, `GlobalFFT`, `FftLike` (Task 3), `deviceWorkgroupStorage` (Task 1), `BLANK_BAND` / slots (Task 6).
- Produces: `SpectralWake` builds `bandsFor(quality, { workgroupStorage: get(deviceWorkgroupStorage), workgroupFFT: true })`; on a failed self-test rebuilds `bandsFor(quality, { workgroupStorage: 0, workgroupFFT: false })` on `GlobalFFT`; passes `sigmaFloor(specs)` to `liftElements` / `strutElements`.

- [ ] **Step 1: Write the failing tests** — append inside `describe('SpectralWake on a fake renderer …')` in `wake.test.ts` (imports: `deviceWorkgroupStorage` from `$lib/sim/webgpu`, `FFT, GlobalFFT` from `./fft`). The fake renderer's readback makes an unmocked self-test fail, so tests that need the workgroup sizes pin `FFT.prototype.selfTest`:

```ts
    it('High on a 16 KB device builds 1024² at 2 cm, never 2048² (Review Focus 3)', () => {
        deviceWorkgroupStorage.set(16384);
        const w = new SpectralWake(renderer, 'high', () => {});
        expect(w.bands.map((b) => [b.spec.n, b.spec.dx])).toEqual([[256, 1], [1024, 0.02]]);
        w.dispose();
    });
    it('a failed workgroup-FFT self-test rebuilds on GlobalFFT at the old sizes and stays on (Review Focus 2)', async () => {
        const bad = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(false);
        const good = vi.spyOn(GlobalFFT.prototype, 'selfTest').mockResolvedValue(true);
        const err = vi.spyOn(console, 'error').mockImplementation(() => {});
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush(); await flush();
        expect(w.bands.map((b) => [b.spec.n, b.spec.dx])).toEqual([[256, 1], [256, 0.06]]);
        expect(w.ready).toBe(true);
        expect(wakeBands.strut.tex.value).toBe(w.bands[1].texture);
        bad.mockRestore(); good.mockRestore(); err.mockRestore();
        w.dispose();
    });
    it("the forcing floor is the strut band's cell (2 cm on Medium): the 12 mm strut packs σ = 2 cm", async () => {
        const ok = vi.spyOn(FFT.prototype, 'selfTest').mockResolvedValue(true);
        const w = new SpectralWake(renderer, 'medium', () => {});
        await flush();
        w.step(renderer, input(0, 0));
        const strut: any = w.bands.find((b) => b.spec.split === 'strut');
        expect(strut.u.el.array[0].w).toBeCloseTo(0.02, 6);          // element 0's σ (x, z, h, σ)
        ok.mockRestore();
        w.dispose();
    });
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/wake/wake.test.ts`
Expected: FAIL — High builds 512², no rebuild on a failed self-test (`ready` false), the floor passed is undefined.

- [ ] **Step 3: Implement** — in `wake.ts`:
  - imports: `import { get } from 'svelte/store'; import { deviceWorkgroupStorage } from '$lib/sim/webgpu'; import { FFT, GlobalFFT, type FftLike } from './fft'; import { GpuBand, bandOrigin, bandsFor, sigmaFloor, smoothForward, substepsFor, type BandSpec } from './band';` and `BLANK_BAND` with `wakeBands` from `$lib/sim/effects/waterHooks` (the forcing imports unchanged);
  - fields: `private sigmaMin = 0.06; private generation = 0; private readonly quality: QualityLevel; private readonly renderer: WebGPURenderer;`
  - constructor body (replacing lines 66-78 before the topic subscriptions):

```ts
        this.quality = quality;
        this.renderer = renderer;
        this.build(bandsFor(quality, { workgroupStorage: get(deviceWorkgroupStorage), workgroupFFT: true }), (n) => new FFT(n), false);
```

  - new method:

```ts
    /** Builds the bands (one FFT per size), puts their textures in the slots, self-tests the FFTs; a
     *  failed workgroup FFT rebuilds once on GlobalFFT at the sizes it was costed at. */
    private build(specs: BandSpec[], makeFft: (n: number) => FftLike, fallback: boolean): void {
        this.ready = false;
        for (const [i, s] of this.slots.entries()) if (s.tex.value === this.bands[i]?.texture) s.tex.value = BLANK_BAND;
        for (const b of this.bands) b.dispose();
        this.bands.length = 0; this.slots.length = 0; this.origins.length = 0;
        const ffts = new Map<number, FftLike>();
        for (const spec of specs) {
            const fft = ffts.get(spec.n) ?? makeFft(spec.n);
            ffts.set(spec.n, fft);
            const slot = spec.split === 'broad' ? wakeBands.broad : wakeBands.strut;
            const band = new GpuBand(spec, fft);
            slot.tex.value = band.texture;
            slot.size.value = spec.n;
            this.slots.push(slot);
            this.bands.push(band);
            this.origins.push([Number.NaN, Number.NaN]);
        }
        this.sigmaMin = sigmaFloor(specs);
        const gen = ++this.generation;
        void Promise.all([...ffts.values()].map((f) => f.selfTest(this.renderer))).then((ok) => {
            if (gen !== this.generation) return;
            if (ok.every(Boolean)) { this.ready = true; return; }
            if (fallback) { console.error('[wake] FFT self-test failed: the wake stays off'); return; }
            console.error('[wake] workgroup FFT self-test failed: the radix-2 FFT at the old sizes');
            this.build(bandsFor(this.quality, { workgroupStorage: 0, workgroupFFT: false }), (n) => new GlobalFFT(n), true);
        });
    }
```

    (`bands` and `slots` stay the same array objects: `WaterEffects` holds `spectral.bands`.)
  - in `advance()`: `liftElements(…, this.els, this.sigmaMin)` and `strutElements(f.emitters, this.els, this.sigmaMin)`;
  - `dispose()`: `this.generation++;` first (a pending self-test is ignored), then the existing body (the Task 6 blank restore stays).
  In `band.ts` delete `WAKE_BANDS`. In `band.test.ts` replace the two `describe('bands per quality (spec table)')` tests and every `WAKE_BANDS.x[i]` by `bandsFor(…)` equivalents: `WAKE_BANDS.low[0]` → `bandsFor('low', { workgroupStorage: 16384, workgroupFFT: true })[0]`; `WAKE_BANDS.high[1]` in the origin / astern tests → `bandsFor('high', { workgroupStorage: 16384, workgroupFFT: true })[1]` (1024² at 2 cm: the astern test's ≥ 13 m still holds, 20.48 · 0.75 − 2.05 = 13.3).

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/sim/effects/`
Expected: PASS. Then `npx svelte-check --threshold error` → only the pre-existing `uplot-zoom.ts` / `Ranger.svelte` errors.

- [ ] **Step 5: GPU check** — reload `/viewer?wakeprof`: High (2048² — the console shows no self-test failure), Medium (1024²), Low; no validation errors; a low cruise view on High: the strut lines reach ≈ 29 m astern; `await __wake.bench()` (reload after) on High and on Medium: record.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/effects/wake/wake.ts src/lib/sim/effects/wake/wake.test.ts src/lib/sim/effects/wake/band.ts src/lib/sim/effects/wake/band.test.ts
git commit -m "wake: High 2048² at 2 cm (1024² on a 16 KB device), Medium 1024² at 2 cm, the forcing floor at the strut cell; a failed workgroup FFT falls back to the radix-2 at the old sizes

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 9: The performance gate, the quality switch, the look, the README

**Files:**
- Modify (only on a gate miss): `src/lib/sim/effects/wake/band.ts` (`MEDIUM_STRUT`, or High's size in `bandsFor`) and `band.test.ts`
- Modify: `README.md:66-70` (the spectral wake sentence)

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: The gate** — `/viewer?wakeprof`, cruising 12 s settled, `await __wake.bench()` on High, reload, on Medium. Compute High = `broad256 + strut2048`, Medium = `broad256 + strut1024`; compare with the spec: High ≤ 4 ms; Medium ≤ (Task 2's Medium baseline) + 0.5 ms. Ledger the numbers.
Expected: both within budget.

- [ ] **Step 2 (only on a miss): drop the tier — test first.** High miss: in `band.test.ts` change the High-32 KB expectation to `{ n: 1024, dx: 0.02, … }`, run (FAIL), change `bandsFor`'s High branch to `strutBand(1024, 0.02)` for both caps, run (PASS). Medium miss: change the `MEDIUM_STRUT` expectation to `{ n: 512, dx: 0.04, split: 'strut', ahead: 0.25 }` (the test compares with `MEDIUM_STRUT`, so assert the literal), run (FAIL), set `MEDIUM_STRUT = strutBand(512, 0.04)`, run (PASS). Ledger the ruling with the measured numbers; tell the user.

- [ ] **Step 3: The quality switch (Review Focus 1)** — on `/viewer?wakeprof` switch High → Medium → Low → High with the quality chips while cruising; watch the console: no validation errors, no `[wake]` errors; after each switch the water shows the wake within a second and a readback of the strut band's `etaBuffer` is finite.

- [ ] **Step 4: The look** — a low grazing cruise view on the lake (as the aft-box probe: camera lowered ≈ 0.2 of the canvas, zoomed in 3 wheel steps) on High, before (Task 2's commit, checked out in a scratch worktree) and after: the strut V is finer (ripples inside the lines) and ≈ 29 m long. Save both for the user.

- [ ] **Step 5: README** — in the spectral-wake sentence (`README.md` ≈ line 66: "…a linear dispersive free-surface solver around the boat (two FFT bands, …") change "(two FFT bands," to "(two FFT bands — the strut band at 2 cm, 41 m on High —".

- [ ] **Step 6: Full suite + commit**

Run: `npx vitest run` → all pass; `npx svelte-check --threshold error` → only the pre-existing errors.

```bash
git add README.md src/lib/sim/effects/wake/band.ts src/lib/sim/effects/wake/band.test.ts
git commit -m "wake: the performance gate measured (High / Medium within budget); README (the 2 cm strut band)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

(Stage `band.ts` / `band.test.ts` only if Step 2 changed them.)
