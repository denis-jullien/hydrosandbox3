# Spectral Wake Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A linear dispersive free-surface solver around the vessel (two FFT bands, forced by the simulator's per-panel lift, the struts' thickness and the hull's pressure) that displaces the water surface, with an exact-surface toggle and a fine water tile at the boat.

**Architecture:** `src/lib/sim/effects/wake/`: a CPU reference of the band maths (tests), pure forcing builders, a vendored TSL FFT (Poseidon, MIT), a GPU band (TSL compute, state in wavenumber space), and an owner (`wake.ts`) that feeds the bands from telemetry each frame and writes fixed textures the water material samples (`waterHooks.wakeBands`). `Water.svelte` adds the wake to its displacement and normals and gains a snapped fine tile; the spray lands on sea + wake. The old wave equation in `wakeField.ts` goes; its foam stays.

**Tech Stack:** three 0.186.1 WebGPU / TSL compute, Svelte 5, vitest, raw WebGPU (the spray's P4A solver).

**Spec:** `docs/superpowers/specs/2026-09-27-spectral-wake-design.md`

## Global Constraints

- Branch `beauty`, checked before every commit; never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`.
- Commit trailer (every commit):
  `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>`
  `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`
- The sea (`waveSurface`, `waterHeight`, the 85 m fade) is not changed; the wake is added on top; the exact-surface toggle restores the sea alone (displacement and spray contact), keeping the wake's slopes.
- Vendored FFT keeps its MIT notices (Poseidon © 2026 owenyuwono; gasgiant/FFT-Ocean); `static/THIRD_PARTY_NOTICES.txt` lists it.
- Restart the dev server before any visual check; run the Svelte MCP autofixer on every edited `.svelte` file.
- Coordinates: three world (x east, y up, z south); the solver grids are world-axis aligned; origins are f64 on the CPU, only small offsets reach the GPU.
- Constants (spec): ω² = g·k·tanh(k·d); damping γ = 0.02 s⁻¹ + 2 s⁻¹·(k/k_max)⁴; substeps ⌈U·dt/(σ_min/2)⌉ in 1…4; sponge every 3 steps over the outer 10 % ring; band split 1.6 → 2.4 rad/m; Γ held, faded after 0.5 s; bands per quality as the spec's table.
- **Deviations from the spec (flagged to the user at hand-off):** (1) forcing elements capped at **96** per band, not 64 — the live vessel has 48 panels + 4 piercing parts × 8 strut elements = 80; (2) every element's σ is floored at **0.06 m** once, before banding (the Medium strut cell), instead of each band clamping to its own cell — both bands must see the same σ or the split stops summing exactly; (3) `?wakeprof` reports three's total compute GPU time (`trackTimestamp`) plus a wake-on/off frame-time A/B, not per pass — three encodes the TSL passes itself.

## Review Focus

1. A teleport, pose jump or new simulator epoch mid-flight: the wake is cleared, nothing smeared across the jump (pinned in Task 5: `shouldClear`).
2. The boat ~100 km from the world origin: no shimmer of the fine tile or the strut band (pinned in Task 3: `offsetF32` precision test; Task 6 samples the fine tile through f64 offsets).
3. A long straight run: waves leaving the box must not re-enter on the other side (pinned in Task 1: sponge absorption test).
4. Turning at speed: the box re-centres smoothly, the wake astern is not cut by a jumping sponge ring (pinned in Task 4: `smoothForward` test).
5. Quality change, sky-mode switch, foam & wake level 0 and the exact-surface toggle mid-flight: no stale displacement, no errors (pinned in Task 6: `wakeHeightFactor` test; Task 5 zeroes the band uniforms on dispose).

---

### Task 1: CPU reference band

**Files:**
- Create: `src/lib/sim/effects/wake/params.ts`
- Create: `src/lib/sim/effects/wake/reference.ts`
- Test: `src/lib/sim/effects/wake/reference.test.ts`

**Interfaces:**
- Produces (`params.ts`): `G = 9.81`, `RHO = 1000`, `GAMMA0 = 0.02`, `GAMMA_HIGH = 2`, `SPLIT_K0 = 1.6`, `SPLIT_K1 = 2.4`, `SPONGE_EVERY = 3`, `SPONGE_RING = 0.1`, `SPONGE_BETA = 0.25`, `MAX_ELEMENTS = 96`, `SIGMA_MIN = 0.06`, `GAMMA_STALE_S = 0.5`, `MAX_SUBSTEPS = 4`; `splitWeights(k): { broad: number; strut: number }`; `spongeMask(u, beta, ring): number`; `type Split = 'none' | 'broad' | 'strut'`; `interface BandElement { rx; rz; h; sigma; sP; sQ }`.
- Produces (`reference.ts`): `fft2(re, im, nx, nz, sign)`; `class RefBand(nx, nz, dx, opts?)` with `er, ei, pr, pi`, `forcing(els)`, `step(F, dt, phase?)`, `shift(dx, dz)`, `sponge(beta?, ring?)`, `eta()`, `fromEta(f)`, `energy()`, `lx`, `lz`, `index(q, m)`, `omega(i)`.

- [ ] **Step 1: Write `params.ts`** (constants and the two pure helpers every later task shares)

```ts
// The spectral wake's constants (spec 2026-09-27-spectral-wake-design.md) and the helpers the CPU
// reference and the GPU band share.
export const G = 9.81;
export const RHO = 1000;
/** Damping γ(k) = GAMMA0 + GAMMA_HIGH·(k/k_max)⁴ (s⁻¹): transients die, grid noise within a second. */
export const GAMMA0 = 0.02;
export const GAMMA_HIGH = 2;
/** Band split: the broad band keeps k < SPLIT_K0, the strut band k > SPLIT_K1 (rad/m), smooth between. */
export const SPLIT_K0 = 1.6;
export const SPLIT_K1 = 2.4;
export const SPONGE_EVERY = 3;
export const SPONGE_RING = 0.1;
export const SPONGE_BETA = 0.25;
export const MAX_ELEMENTS = 96;
/** Footprint floor (m), applied once before banding (both bands must see the same σ). */
export const SIGMA_MIN = 0.06;
export const GAMMA_STALE_S = 0.5;
export const MAX_SUBSTEPS = 4;

export type Split = 'none' | 'broad' | 'strut';

/** A forcing element relative to a band's origin: position (m), depth h ≥ 0, footprint σ, pressure
 *  load sP (N) and volume flux sQ (m³/s). */
export interface BandElement { rx: number; rz: number; h: number; sigma: number; sP: number; sQ: number }

/** Partition of unity in k: broad + strut = 1 everywhere (smoothstep between the split wavenumbers). */
export function splitWeights(k: number): { broad: number; strut: number } {
    const t = Math.min(Math.max((k - SPLIT_K0) / (SPLIT_K1 - SPLIT_K0), 0), 1);
    const strut = t * t * (3 - 2 * t);
    return { broad: 1 - strut, strut };
}

/** Sponge factor at box fraction u (0…1 along one axis): 1 inside, e^{−β} at the edge. */
export function spongeMask(u: number, beta: number, ring: number): number {
    const d = Math.min(u, 1 - u);
    const s = Math.max(0, 1 - d / ring);
    return Math.exp(-beta * s * s);
}
```

- [ ] **Step 2: Write the failing tests** (`reference.test.ts`)

```ts
import { describe, expect, it } from 'vitest';
import { splitWeights, spongeMask, type BandElement } from './params';
import { RefBand, fft2 } from './reference';

const none = (b: RefBand) => b.forcing([]);

describe('fft2', () => {
    it('round-trips (forward then inverse / n)', () => {
        const nx = 16, nz = 8, re = new Float64Array(nx * nz), im = new Float64Array(nx * nz);
        for (let i = 0; i < re.length; i++) re[i] = Math.sin(i * 0.37) + 0.1 * i;
        const ref = re.slice();
        fft2(re, im, nx, nz, -1);
        fft2(re, im, nx, nz, +1);
        for (let i = 0; i < re.length; i++) expect(re[i] / (nx * nz)).toBeCloseTo(ref[i], 10);
    });
});

describe('RefBand free modes', () => {
    it('a lone mode oscillates at ω(k) and conserves energy with the damping off', () => {
        const b = new RefBand(16, 16, 1, { gamma0: 0, gammaHigh: 0 });
        const i = b.index(8 + 2, 8);                          // kx = 2·2π/16, kz = 0
        b.er[i] = 1;
        const e0 = b.energy(), dt = 0.05, steps = 400;
        for (let s = 0; s < steps; s++) b.step(none(b), dt);
        expect(b.er[i]).toBeCloseTo(Math.cos(b.omega(i) * dt * steps), 9);
        expect(b.energy() / e0).toBeCloseTo(1, 9);
    });
});

describe('RefBand shift', () => {
    it('a spectral shift equals the translated field (sub-cell)', () => {
        const n = 64, dx = 0.5, b = new RefBand(n, n, dx);
        const bump = (cx: number, cz: number) => {
            const f = new Float64Array(n * n);
            for (let z = 0; z < n; z++) for (let x = 0; x < n; x++)
                f[x + z * n] = Math.exp(-((x * dx - cx) ** 2 + (z * dx - cz) ** 2) / (2 * 1.5 ** 2));
            return f;
        };
        b.fromEta(bump(12.3, 20.1));
        b.shift(1.37, -0.52);                                 // the origin moved by (+1.37, −0.52)
        const got = b.eta(), want = bump(12.3 - 1.37, 20.1 + 0.52);
        let err = 0;
        for (let i = 0; i < got.length; i++) err = Math.max(err, Math.abs(got[i] - want[i]));
        expect(err).toBeLessThan(1e-6);
    });
});

describe('band split', () => {
    it('the weights sum to 1 at every k', () => {
        for (let k = 0; k <= 10; k += 0.05) {
            const w = splitWeights(k);
            expect(w.broad + w.strut).toBeCloseTo(1, 12);
        }
        expect(splitWeights(1.5).broad).toBe(1);
        expect(splitWeights(2.5).strut).toBe(1);
    });
    it("the two bands' forcing sums to the unsplit forcing", () => {
        const els: BandElement[] = [
            { rx: 5.2, rz: 7.9, h: 0.4, sigma: 0.3, sP: 120, sQ: 0 },
            { rx: 9.1, rz: 3.3, h: 0.1, sigma: 0.2, sP: 0, sQ: 0.02 },
        ];
        const mk = (split: 'none' | 'broad' | 'strut') => new RefBand(32, 32, 0.5, { split }).forcing(els);
        const all = mk('none'), br = mk('broad'), st = mk('strut');
        for (let i = 0; i < all.Pr.length; i++) {
            expect(br.Pr[i] + st.Pr[i]).toBeCloseTo(all.Pr[i], 12);
            expect(br.Qi[i] + st.Qi[i]).toBeCloseTo(all.Qi[i], 12);
        }
    });
});

describe('sponge', () => {
    it('is 1 inside the ring and e^−β at the edge', () => {
        expect(spongeMask(0.5, 0.25, 0.1)).toBe(1);
        expect(spongeMask(0, 0.25, 0.1)).toBeCloseTo(Math.exp(-0.25), 12);
    });
    it('absorbs waves leaving the box (none re-enter): > 95 % of the energy gone', () => {
        const run = (sponge: boolean) => {
            const n = 512, dx = 0.25, b = new RefBand(n, 1, dx, { gamma0: 0, gammaHigh: 0 });
            const f = new Float64Array(n);
            for (let x = 0; x < n; x++) f[x] = 0.05 * Math.exp(-((x * dx - 64) ** 2) / (2 * 2 ** 2));
            b.fromEta(f);
            const e0 = b.energy();
            for (let s = 0; s < 1500; s++) {
                b.step(none(b), 0.04);
                if (sponge && s % 3 === 2) b.sponge();
            }
            return b.energy() / e0;
        };
        expect(run(false)).toBeCloseTo(1, 6);
        expect(run(true)).toBeLessThan(0.05);
    });
    it('keeps the physical field real (η and φ unpack by Hermitian symmetry)', () => {
        const b = new RefBand(32, 32, 0.5);
        const f = new Float64Array(32 * 32).map((_, i) => Math.sin(i * 0.11));
        b.fromEta(f);
        for (let s = 0; s < 5; s++) b.step(none(b), 0.05);
        const before = b.eta();
        b.sponge(0, 0.1);                                     // β = 0: the sponge is the identity
        const after = b.eta();
        for (let i = 0; i < after.length; i++) expect(after[i]).toBeCloseTo(before[i], 9);
    });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `npx vitest run src/lib/sim/effects/wake/reference.test.ts`
Expected: FAIL — `Failed to resolve import "./reference"`.

- [ ] **Step 4: Write `reference.ts`**

```ts
// CPU reference of one spectral wake band (tests only): the same maths as band.ts on small grids.
// State (η̂, φ̂) per mode in centred order: index q + m·nx ↔ k = ((q − nx/2)·2π/lx, (m − nz/2)·2π/lz),
// η(x_i) = Σ η̂ e^{ik·r_i} with r_i = i·dx (unnormalised inverse); nz = 1 is a 2D (x only) band.
import { G, GAMMA0, GAMMA_HIGH, RHO, SPONGE_BETA, SPONGE_RING, splitWeights, spongeMask, type BandElement, type Split } from './params';

function fftLine(re: Float64Array, im: Float64Array, o: number, s: number, n: number, sign: number): void {
    for (let i = 1, j = 0; i < n; i++) {
        let bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            const a = o + i * s, b = o + j * s;
            const tr = re[a], ti = im[a];
            re[a] = re[b]; im[a] = im[b]; re[b] = tr; im[b] = ti;
        }
    }
    for (let len = 2; len <= n; len <<= 1) {
        const ang = (sign * 2 * Math.PI) / len, wr = Math.cos(ang), wi = Math.sin(ang), half = len >> 1;
        for (let i = 0; i < n; i += len) {
            let cr = 1, ci = 0;
            for (let k = 0; k < half; k++) {
                const a = o + (i + k) * s, b = o + (i + k + half) * s;
                const tr = re[b] * cr - im[b] * ci, ti = re[b] * ci + im[b] * cr;
                re[b] = re[a] - tr; im[b] = im[a] - ti;
                re[a] += tr; im[a] += ti;
                const ncr = cr * wr - ci * wi;
                ci = cr * wi + ci * wr;
                cr = ncr;
            }
        }
    }
}

/** 2D FFT (x fastest), unnormalised, natural order; sign −1 forward, +1 inverse. */
export function fft2(re: Float64Array, im: Float64Array, nx: number, nz: number, sign: number): void {
    if (nx > 1) for (let j = 0; j < nz; j++) fftLine(re, im, j * nx, 1, nx, sign);
    if (nz > 1) for (let i = 0; i < nx; i++) fftLine(re, im, i, nx, nz, sign);
}

export interface RefOptions { depth?: number; gamma0?: number; gammaHigh?: number; split?: Split; rho?: number }
export interface Forcing { Pr: Float64Array; Pi: Float64Array; Qr: Float64Array; Qi: Float64Array }

export class RefBand {
    readonly lx: number;
    readonly lz: number;
    readonly er: Float64Array;
    readonly ei: Float64Array;
    readonly pr: Float64Array;
    readonly pi: Float64Array;
    private readonly kx: Float64Array;
    private readonly kz: Float64Array;
    private readonly kk: Float64Array;
    private readonly K: Float64Array;
    private readonly w: Float64Array;
    private readonly gamma0: number;
    private readonly gammaHigh: number;
    private readonly split: Split;
    private readonly rho: number;
    private readonly kmax: number;

    constructor(readonly nx: number, readonly nz: number, readonly dx: number, o: RefOptions = {}) {
        this.lx = nx * dx;
        this.lz = nz * dx;
        const n = nx * nz;
        this.er = new Float64Array(n); this.ei = new Float64Array(n);
        this.pr = new Float64Array(n); this.pi = new Float64Array(n);
        this.kx = new Float64Array(n); this.kz = new Float64Array(n); this.kk = new Float64Array(n);
        this.K = new Float64Array(n); this.w = new Float64Array(n);
        this.gamma0 = o.gamma0 ?? GAMMA0;
        this.gammaHigh = o.gammaHigh ?? GAMMA_HIGH;
        this.split = o.split ?? 'none';
        this.rho = o.rho ?? RHO;
        this.kmax = Math.PI / dx;
        const depth = o.depth ?? Infinity, cx = nx >> 1, cz = nz >> 1;
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx;
            const kx = ((q - cx) * 2 * Math.PI) / this.lx;
            const kz = nz > 1 ? ((m - cz) * 2 * Math.PI) / this.lz : 0;
            const k = Math.hypot(kx, kz);
            const K = k * (Number.isFinite(depth) ? Math.tanh(k * depth) : 1);
            this.kx[i] = kx; this.kz[i] = kz; this.kk[i] = k; this.K[i] = K; this.w[i] = Math.sqrt(G * K);
        }
    }

    index(q: number, m: number): number {
        return q + m * this.nx;
    }

    omega(i: number): number {
        return this.w[i];
    }

    /** The elements' spectra (pressure P̂, volume source Q̂), split-weighted, per unit box area. */
    forcing(els: readonly BandElement[]): Forcing {
        const n = this.nx * this.nz, area = this.lx * this.lz;
        const F = { Pr: new Float64Array(n), Pi: new Float64Array(n), Qr: new Float64Array(n), Qi: new Float64Array(n) };
        for (let i = 0; i < n; i++) {
            const k = this.kk[i];
            if (k === 0) continue;
            const wgt = this.split === 'none' ? 1 : splitWeights(k)[this.split];
            if (wgt === 0) continue;
            for (const e of els) {
                const amp = (wgt * Math.exp(-k * e.h - 0.5 * k * k * e.sigma * e.sigma)) / area;
                const ph = -(this.kx[i] * e.rx + this.kz[i] * e.rz);
                const c = Math.cos(ph) * amp, s = Math.sin(ph) * amp;
                F.Pr[i] += e.sP * c; F.Pi[i] += e.sP * s;
                F.Qr[i] += e.sQ * c; F.Qi[i] += e.sQ * s;
            }
        }
        return F;
    }

    /** One substep (Strang): half kick → exact rotation by ω·dt → half kick → damping. `phase`: the
     *  elements' offset (m) from the positions `F` was built at. */
    step(F: Forcing, dt: number, phase?: { dx: number; dz: number }): void {
        const n = this.nx * this.nz, h = 0.5 * dt, rho = this.rho;
        for (let i = 0; i < n; i++) {
            const k = this.kk[i];
            if (k === 0) { this.er[i] = this.ei[i] = this.pr[i] = this.pi[i] = 0; continue; }
            let Pr = F.Pr[i], Pi = F.Pi[i], Qr = F.Qr[i], Qi = F.Qi[i];
            if (phase) {
                const ph = -(this.kx[i] * phase.dx + this.kz[i] * phase.dz), c = Math.cos(ph), s = Math.sin(ph);
                [Pr, Pi] = [Pr * c - Pi * s, Pr * s + Pi * c];
                [Qr, Qi] = [Qr * c - Qi * s, Qr * s + Qi * c];
            }
            let er = this.er[i] + h * Qr, ei = this.ei[i] + h * Qi;
            let pr = this.pr[i] - (h * Pr) / rho, pi = this.pi[i] - (h * Pi) / rho;
            const w = this.w[i], a = this.K[i] / w, c = Math.cos(w * dt), s = Math.sin(w * dt);
            const er2 = er * c + a * pr * s, ei2 = ei * c + a * pi * s;
            const pr2 = pr * c - (er * s) / a, pi2 = pi * c - (ei * s) / a;
            er = er2 + h * Qr; ei = ei2 + h * Qi;
            pr = pr2 - (h * Pr) / rho; pi = pi2 - (h * Pi) / rho;
            const d = Math.exp(-(this.gamma0 + this.gammaHigh * (k / this.kmax) ** 4) * dt);
            this.er[i] = er * d; this.ei[i] = ei * d; this.pr[i] = pr * d; this.pi[i] = pi * d;
        }
    }

    /** The origin moved by (dx, dz): the field, fixed in the world, shifts by −(dx, dz) in the band. */
    shift(dx: number, dz: number): void {
        const n = this.nx * this.nz;
        for (let i = 0; i < n; i++) {
            const ph = this.kx[i] * dx + this.kz[i] * dz, c = Math.cos(ph), s = Math.sin(ph);
            [this.er[i], this.ei[i]] = [this.er[i] * c - this.ei[i] * s, this.er[i] * s + this.ei[i] * c];
            [this.pr[i], this.pi[i]] = [this.pr[i] * c - this.pi[i] * s, this.pr[i] * s + this.pi[i] * c];
        }
    }

    private nat(q: number, m: number): number {
        const { nx, nz } = this;
        return ((q - (nx >> 1) + nx) % nx) + ((m - (nz >> 1) + nz) % nz) * nx;
    }

    /** Absorb the outer ring: η + iφ to space (both real), × mask, back, unpacked by symmetry. */
    sponge(beta = SPONGE_BETA, ring = SPONGE_RING): void {
        const { nx, nz } = this, n = nx * nz;
        const re = new Float64Array(n), im = new Float64Array(n);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            re[j] = this.er[i] - this.pi[i];
            im[j] = this.ei[i] + this.pr[i];
        }
        fft2(re, im, nx, nz, +1);
        for (let z = 0; z < nz; z++) for (let x = 0; x < nx; x++) {
            const mk = spongeMask(x / nx, beta, ring) * (nz > 1 ? spongeMask(z / nz, beta, ring) : 1);
            re[x + z * nx] *= mk;
            im[x + z * nx] *= mk;
        }
        fft2(re, im, nx, nz, -1);
        const inv = 1 / n;
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            const pj = ((nx - (j % nx)) % nx) + ((nz - Math.floor(j / nx)) % nz) * nx;
            const zr = re[j] * inv, zi = im[j] * inv, cr = re[pj] * inv, ci = im[pj] * inv;
            this.er[i] = (zr + cr) / 2; this.ei[i] = (zi - ci) / 2;
            this.pr[i] = (zi + ci) / 2; this.pi[i] = -(zr - cr) / 2;
        }
    }

    /** Physical η (x fastest). */
    eta(): Float64Array {
        const { nx, nz } = this, n = nx * nz;
        const re = new Float64Array(n), im = new Float64Array(n);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            re[j] = this.er[i]; im[j] = this.ei[i];
        }
        fft2(re, im, nx, nz, +1);
        return re;
    }

    /** Set η̂ from a physical η (φ̂ = 0). */
    fromEta(f: Float64Array): void {
        const { nx, nz } = this, n = nx * nz;
        const re = Float64Array.from(f), im = new Float64Array(n);
        fft2(re, im, nx, nz, -1);
        for (let m = 0; m < nz; m++) for (let q = 0; q < nx; q++) {
            const i = q + m * nx, j = this.nat(q, m);
            this.er[i] = re[j] / n; this.ei[i] = im[j] / n; this.pr[i] = 0; this.pi[i] = 0;
        }
    }

    energy(): number {
        let e = 0;
        for (let i = 0; i < this.er.length; i++)
            e += 0.5 * (G * (this.er[i] ** 2 + this.ei[i] ** 2) + this.K[i] * (this.pr[i] ** 2 + this.pi[i] ** 2));
        return e;
    }
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `npx vitest run src/lib/sim/effects/wake/reference.test.ts`
Expected: PASS (7 tests).

- [ ] **Step 6: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/wake/params.ts src/lib/sim/effects/wake/reference.ts src/lib/sim/effects/wake/reference.test.ts
git commit -m "spectral wake: CPU reference band (exact rotation, Strang kicks, spectral shift, sponge, band split)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 2: Physics validation

**Files:**
- Test: `src/lib/sim/effects/wake/physics.test.ts`

**Interfaces:**
- Consumes: `RefBand`, `BandElement`, `G`, `RHO` (Task 1).

The harness tows static elements: the band follows them (`shift(U·dt, 0)` after each step), the forcing is built once. All 2D runs use λ₀ = 10 m (U = √(λ₀g/2π) ≈ 3.95 m/s) on 256² at 0.25 m (a 64 m box) — the angles are scale-free. Damping off (the tests check the model, not the grid-noise damping).

- [ ] **Step 1: Write the tests**

```ts
import { describe, expect, it } from 'vitest';
import { G, RHO, type BandElement } from './params';
import { RefBand } from './reference';

function tow(b: RefBand, els: BandElement[], U: number, T: number, dt: number): Float64Array {
    const F = b.forcing(els);
    const steps = Math.round(T / dt);
    for (let s = 0; s < steps; s++) {
        b.step(F, dt);
        b.shift(U * dt, 0);
        if (s % 3 === 2) b.sponge();
    }
    return b.eta();
}

/** RMS of η over x ∈ [x0 − w/2, x0 + w/2] at each z row (2D bands). */
function envelopeAt(eta: Float64Array, n: number, dx: number, x0: number, w: number): Float64Array {
    const out = new Float64Array(n);
    const i0 = Math.round((x0 - w / 2) / dx), i1 = Math.round((x0 + w / 2) / dx);
    for (let z = 0; z < n; z++) {
        let s = 0;
        for (let x = i0; x <= i1; x++) s += eta[x + z * n] ** 2;
        out[z] = Math.sqrt(s / (i1 - i0 + 1));
    }
    return out;
}

const LAMBDA = 10, U10 = Math.sqrt((LAMBDA * G) / (2 * Math.PI)), N = 256, DX = 0.25;

describe('2D submerged lifting element', () => {
    it('downstream amplitude ≈ 2L′/(ρU²)·e^{−k₀h}·e^{−k₀²σ²/2} (15 %) and wavelength 2πU²/g (5 %)', () => {
        const U = 5, Lp = 100, h = 0.5, sigma = 0.5, n = 1024, dx = 0.25;
        const b = new RefBand(n, 1, dx, { gamma0: 0, gammaHigh: 0 });
        const rx = 0.75 * n * dx;
        const eta = tow(b, [{ rx, rz: 0, h, sigma, sP: Lp * dx, sQ: 0 }], U, 60, 0.02);
        const k0 = G / (U * U), lambda0 = (2 * Math.PI) / k0;
        let mx = -Infinity, mn = Infinity;
        const i0 = Math.round((rx - 3 * lambda0) / dx), i1 = Math.round((rx - lambda0) / dx);
        for (let i = i0; i <= i1; i++) { mx = Math.max(mx, eta[i]); mn = Math.min(mn, eta[i]); }
        const A = (mx - mn) / 2;
        const A0 = ((2 * Lp) / (RHO * U * U)) * Math.exp(-k0 * h) * Math.exp(-0.5 * k0 * k0 * sigma * sigma);
        expect(Math.abs(A / A0 - 1)).toBeLessThan(0.15);
        const ups: number[] = [];
        for (let i = i0; i < i1; i++) if (eta[i] < 0 && eta[i + 1] >= 0) ups.push(i + eta[i] / (eta[i] - eta[i + 1]));
        const spacing = ((ups[ups.length - 1] - ups[0]) / (ups.length - 1)) * dx;
        expect(Math.abs(spacing / lambda0 - 1)).toBeLessThan(0.05);
    });
});

describe('Kelvin wake', () => {
    it('a towed surface pressure point: the cusp (outermost envelope peak) at 19.47° ± 1.5°', () => {
        const k0 = (2 * Math.PI) / LAMBDA;
        const b = new RefBand(N, N, DX, { gamma0: 0, gammaHigh: 0 });
        const rx = 0.8 * N * DX, zc = 0.5 * N * DX;
        const eta = tow(b, [{ rx, rz: zc, h: 0, sigma: 1 / k0, sP: 1000, sQ: 0 }], U10, 30, 0.05);
        const angles: number[] = [];
        for (const d of [20, 25, 30, 35]) {
            const env = envelopeAt(eta, N, DX, rx - d, LAMBDA);
            const top = Math.max(...env);
            for (const side of [1, -1]) {
                // Outermost local maximum above 20 % of the row's peak.
                let best = -1;
                for (let z = 1; z < N - 1; z++) {
                    const off = (z * DX - zc) * side;
                    if (off <= 1) continue;
                    if (env[z] > env[z - 1] && env[z] >= env[z + 1] && env[z] > 0.2 * top) best = Math.max(best, off);
                }
                angles.push((Math.atan(best / d) * 180) / Math.PI);
            }
        }
        const mean = angles.reduce((a, b) => a + b, 0) / angles.length;
        expect(Math.abs(mean - 19.47)).toBeLessThan(1.5);
    }, 120_000);
});

describe('strut (thin-ship source / sink pair)', () => {
    const strut = (c: number, t: number, depth: number, rx: number, rz: number, U: number): BandElement[] => {
        const els: BandElement[] = [], dz = depth / 4, q = U * t * dz, sigma = Math.max(t, 0.06);
        for (let m = 0; m < 4; m++) {
            const h = (m + 0.5) * dz;
            els.push({ rx: rx - c / 2, rz, h, sigma, sP: 0, sQ: q });
            els.push({ rx: rx + c / 2, rz, h, sigma, sP: 0, sQ: -q });
        }
        return els;
    };
    const peakAngle = (c: number): number => {
        const b = new RefBand(N, N, DX, { gamma0: 0, gammaHigh: 0 });
        const rx = 0.8 * N * DX, zc = 0.5 * N * DX;
        const eta = tow(b, strut(c, 0.05, 0.6, rx, zc, U10), U10, 30, 0.05);
        const angles: number[] = [];
        for (const d of [20, 25, 30]) {
            const env = envelopeAt(eta, N, DX, rx - d, LAMBDA);
            let bz = 0, bv = -1;
            for (let z = 0; z < N; z++) {
                const off = Math.abs(z * DX - zc);
                if (off > 0.5 && env[z] > bv) { bv = env[z]; bz = off; }
            }
            angles.push((Math.atan(bz / d) * 180) / Math.PI);
        }
        return angles.reduce((a, b) => a + b, 0) / angles.length;
    };
    it('the V narrows as the chord Froude number rises (Fr 0.6 → 1.5: > 3° narrower)', () => {
        const chord = (fr: number) => (U10 * U10) / (G * fr * fr);
        expect(peakAngle(chord(1.5))).toBeLessThan(peakAngle(chord(0.6)) - 3);
    }, 120_000);
    it('coefficient 1: a 2 cm strut at 5 m/s raises 1 mm … 6 cm within 5 m astern', () => {
        const U = 5, n = 256, dx = 0.1, b = new RefBand(n, n, dx, { gamma0: 0, gammaHigh: 0 });
        const rx = 0.8 * n * dx, zc = 0.5 * n * dx;
        const eta = tow(b, strut(0.12, 0.02, 0.6, rx, zc, U), U, 8, 0.01);
        let peak = 0;
        for (let z = 0; z < n; z++) for (let x = Math.round((rx - 5) / dx); x < Math.round(rx / dx); x++)
            peak = Math.max(peak, Math.abs(eta[x + z * n]));
        expect(peak).toBeGreaterThan(0.001);
        expect(peak).toBeLessThan(0.06);
    }, 120_000);
});
```

- [ ] **Step 2: Run the tests**

Run: `npx vitest run src/lib/sim/effects/wake/physics.test.ts`
Expected: PASS (4 tests). The model is already written (Task 1): these tests validate it — a failure is a finding about the reference maths (debug with superpowers:systematic-debugging: check the sign of the kicks, the 1/area scaling, the shift direction), never a tolerance to widen. If only a measurement window is wrong (e.g. the envelope window catches the sponge ring), ledger a ruling with the new window.

- [ ] **Step 3: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/wake/physics.test.ts
git commit -m "spectral wake: physics validation (2D lifting element amplitude and wavelength, Kelvin cusp 19.47°, strut V narrowing with Froude, source coefficient)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 3: Forcing builders

**Files:**
- Create: `src/lib/sim/effects/wake/forcing.ts`
- Modify: `src/lib/sim/effects/emitters.ts` (the `Emitter` interface and `update`: add `bottom`)
- Test: `src/lib/sim/effects/wake/forcing.test.ts`, `src/lib/sim/effects/emitters.test.ts` (one new test)

**Interfaces:**
- Consumes: `RHO`, `SIGMA_MIN`, `MAX_ELEMENTS`, `GAMMA_STALE_S`, `BandElement` (Task 1).
- Produces:
  - `interface WakeElement { x: number; z: number; h: number; sigma: number; s: number; kind: 'P' | 'Q' }` (world, f64)
  - `interface PanelSet { links: string[]; a: Float64Array; b: Float64Array; cp: Float64Array }` (xyz triples, link frames)
  - `panelSetFromMessage(m: { link_names: string[]; control_points: P[]; bound_a: P[]; bound_b: P[] }): PanelSet`
  - `liftElements(panels, gamma, fade, linkWorld, waterVelocity, seaHeight, out): void`
  - `interface StrutContact { point: Vector3; bottom: Vector3; chordDir: Vector3; chord: number; thickness: number; flowSpeed: number }`
  - `strutElements(struts: readonly StrutContact[], out: WakeElement[]): void`
  - `staleFade(age: number): number`
  - `interface HullMapLike { nx: number; nz: number; x0: number; z0: number; cell: number; data: Float32Array }`
  - `hullWet(map: HullMapLike, pose: Matrix4, seaHeight: (x: number, z: number) => number): boolean`
  - `packElements(els: readonly WakeElement[], ox: number, oz: number, out: Float32Array): number` (8 floats per element: rx, rz, h, σ, sP, sQ, 0, 0)
  - `offsetF32(a: number, b: number): number` (a − b in f64, rounded once to f32)
  - `Emitter.bottom: Vector3` (the part's lower span end, world)

- [ ] **Step 1: Write the failing tests** (`forcing.test.ts`)

```ts
import { describe, expect, it } from 'vitest';
import { Matrix4, Vector3 } from 'three';
import { RHO, SIGMA_MIN } from './params';
import { hullWet, liftElements, offsetF32, packElements, panelSetFromMessage, staleFade, strutElements, type WakeElement } from './forcing';

const P = (x: number, y: number, z: number) => ({ x, y, z });

describe('lift elements (Kutta–Joukowski, as fcs-sim ll_core: F = ρΓ(V × (b − a)))', () => {
    // One horizontal panel along +z in its link frame, the link 0.5 m under the sea (y = 0),
    // the boat moving +x at 8 m/s: water flows −x past the panel.
    const panels = panelSetFromMessage({
        link_names: ['foil'], control_points: [P(0, 0, 0)], bound_a: [P(0, 0, -0.05)], bound_b: [P(0, 0, 0.05)],
    });
    const link = new Matrix4().makeTranslation(3, -0.5, 1);
    const run = (gamma: number, fade = 1) => {
        const out: WakeElement[] = [];
        liftElements(panels, [gamma], fade, () => link, (_p, v) => v.set(-8, 0, 0), () => 0, out);
        return out;
    };
    it('places the element at the posed control point, its depth below the sea, σ floored', () => {
        const [e] = run(0.1);
        expect(e.x).toBeCloseTo(3); expect(e.z).toBeCloseTo(1);
        expect(e.h).toBeCloseTo(0.5);
        expect(e.sigma).toBe(SIGMA_MIN);
        expect(e.kind).toBe('P');
    });
    it('the load is the vertical Kutta–Joukowski force: ρ·Γ·((V × (b − a))·ŷ)', () => {
        const [e] = run(0.1);
        // V × (b − a) = (−8, 0, 0) × (0, 0, 0.1) = (0, 0.8, 0) → upward lift → a positive load (trough).
        expect(e.s).toBeCloseTo(RHO * 0.1 * 0.8, 6);
    });
    it('stale Γ fades the load', () => {
        expect(run(0.1, 0.5)[0].s).toBeCloseTo(RHO * 0.1 * 0.8 * 0.5, 6);
        expect(staleFade(0.2)).toBe(1);
        expect(staleFade(0.75)).toBeCloseTo(0.5);
        expect(staleFade(2)).toBe(0);
    });
    it('a panel above the sea has depth 0; a missing link skips it', () => {
        const out: WakeElement[] = [];
        liftElements(panels, [0.1], 1, () => new Matrix4().makeTranslation(0, 0.2, 0), (_p, v) => v.set(-8, 0, 0), () => 0, out);
        expect(out[0].h).toBe(0);
        const none: WakeElement[] = [];
        liftElements(panels, [0.1], 1, () => null, (_p, v) => v.set(-8, 0, 0), () => 0, none);
        expect(none).toHaveLength(0);
    });
});

describe('strut elements (thin-ship source / sink)', () => {
    it('4 depth samples, a source at the leading edge and a sink at the trailing edge, Q = U·t·Δz', () => {
        const out: WakeElement[] = [];
        strutElements([{ point: new Vector3(0, 0, 0), bottom: new Vector3(0, -0.8, 0), chordDir: new Vector3(1, 0, 0), chord: 0.1, thickness: 0.012, flowSpeed: 8 }], out);
        expect(out).toHaveLength(8);
        const q = 8 * 0.012 * 0.2;
        expect(out[0]).toMatchObject({ x: -0.05, z: 0, kind: 'Q' });
        expect(out[0].s).toBeCloseTo(q);
        expect(out[1].x).toBeCloseTo(0.05);
        expect(out[1].s).toBeCloseTo(-q);
        expect(out.map((e) => e.h)).toEqual([0.1, 0.1, 0.3, 0.3, 0.5, 0.5, 0.7, 0.7].map((h) => expect.closeTo(h, 9)));
        expect(out[0].sigma).toBe(SIGMA_MIN);
    });
    it('nothing for a part at rest or out of the water', () => {
        const out: WakeElement[] = [];
        strutElements([{ point: new Vector3(), bottom: new Vector3(0, 0.1, 0), chordDir: new Vector3(1, 0, 0), chord: 0.1, thickness: 0.01, flowSpeed: 8 }], out);
        strutElements([{ point: new Vector3(), bottom: new Vector3(0, -1, 0), chordDir: new Vector3(1, 0, 0), chord: 0.1, thickness: 0.01, flowSpeed: 0 }], out);
        expect(out).toHaveLength(0);
    });
});

describe('hull wet', () => {
    const map = { nx: 160, nz: 160, x0: -1.5, z0: -1.5, cell: 3 / 160, data: new Float32Array(160 * 160 * 2) };
    for (let i = 0; i < 160 * 160; i++) { map.data[2 * i] = 0; map.data[2 * i + 1] = 0.5; }   // a flat bottom at map y = 0
    it('foilborne (bottom 0.3 m above the sea): dry', () => {
        expect(hullWet(map, new Matrix4().makeTranslation(0, 0.3, 0), () => 0)).toBe(false);
    });
    it('hull-borne (bottom 0.1 m below the sea): wet', () => {
        expect(hullWet(map, new Matrix4().makeTranslation(0, -0.1, 0), () => 0)).toBe(true);
    });
});

describe('packing and precision', () => {
    it('packs elements relative to the origin: (rx, rz, h, σ) then (sP, sQ, 0, 0)', () => {
        const out = new Float32Array(16);
        const n = packElements([{ x: 10, z: 20, h: 0.5, sigma: 0.1, s: 50, kind: 'P' }, { x: 11, z: 21, h: 0.2, sigma: 0.06, s: 0.01, kind: 'Q' }], 8, 19, out);
        expect(n).toBe(2);
        expect([...out.slice(0, 8)]).toEqual([2, 1, 0.5, expect.closeTo(0.1, 6), 50, 0, 0, 0]);
        expect([...out.slice(8, 16)].map((v) => +v.toFixed(6))).toEqual([3, 2, 0.2, 0.06, 0, 0.01, 0, 0]);
    });
    it('offsets are exact ~100 km out (f64 difference, one f32 rounding)', () => {
        const a = 100003.456789, b = 100000.123456;
        expect(Math.abs(offsetF32(a, b) - 3.333333)).toBeLessThan(1e-5);
        expect(Math.abs(Math.fround(a) - Math.fround(b) - 3.333333)).toBeGreaterThan(1e-3);   // the naive f32 difference
    });
});
```

In `src/lib/sim/effects/emitters.test.ts`, add after the first `describe('Emitters', …)` block (its imports — `Group`, `Mesh`, `BoxGeometry`, `MeshBasicMaterial`, `Vector3`, `Emitters` — are already there):

```ts
describe('Emitters (the strut foot)', () => {
    it("reports the part's lower span end in world space", () => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        boat.add(hull, strut);
        boat.updateMatrixWorld(true);
        const [e] = new Emitters(boat).update(() => 0, { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() });
        expect(e.bottom.y).toBeCloseTo(-0.6, 3);                // span 1.6 m centred at y = 0.2
    });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/lib/sim/effects/wake/forcing.test.ts src/lib/sim/effects/emitters.test.ts`
Expected: FAIL — `./forcing` unresolved; `e.bottom` undefined.

- [ ] **Step 3: Write `forcing.ts`**

```ts
// The spectral wake's forcing elements from the simulator's state (pure): foil lift from the
// streamed per-panel circulation Γ (`/fcs/aux/ll_core/gamma`) on the latched panel geometry
// (`/fcs/panels`, each panel in its URDF link frame) — the vertical Kutta–Joukowski force
// ρΓ(V × (b − a)), as fcs-sim's ll_core computes it (core.py F_kj) — the struts' thickness as
// thin-ship source / sink pairs, the hull's contact test, and the packing for a band's uniforms.
import { Vector3, type Matrix4 } from 'three';
import { GAMMA_STALE_S, MAX_ELEMENTS, RHO, SIGMA_MIN } from './params';

export interface WakeElement { x: number; z: number; h: number; sigma: number; s: number; kind: 'P' | 'Q' }
export interface PanelSet { links: string[]; a: Float64Array; b: Float64Array; cp: Float64Array }
type Pt = { x: number; y: number; z: number };

export function panelSetFromMessage(m: { link_names: string[]; control_points: Pt[]; bound_a: Pt[]; bound_b: Pt[] }): PanelSet {
    const flat = (ps: Pt[]) => Float64Array.from(ps.flatMap((p) => [p.x, p.y, p.z]));
    return { links: [...m.link_names], a: flat(m.bound_a), b: flat(m.bound_b), cp: flat(m.control_points) };
}

/** 1 while Γ is fresh, 0 when older than 2 × GAMMA_STALE_S (linear between). */
export function staleFade(age: number): number {
    return Math.min(1, Math.max(0, 1 - (age - GAMMA_STALE_S) / GAMMA_STALE_S));
}

const _a = new Vector3(), _b = new Vector3(), _c = new Vector3(), _v = new Vector3(), _f = new Vector3();

export function liftElements(
    panels: PanelSet, gamma: ArrayLike<number>, fade: number,
    linkWorld: (name: string) => Matrix4 | null,
    waterVelocity: (p: Vector3, out: Vector3) => Vector3,
    seaHeight: (x: number, z: number) => number,
    out: WakeElement[],
): void {
    const n = Math.min(panels.links.length, gamma.length);
    for (let i = 0; i < n; i++) {
        const m = linkWorld(panels.links[i]);
        if (!m) continue;
        _a.fromArray(panels.a, 3 * i).applyMatrix4(m);
        _b.fromArray(panels.b, 3 * i).applyMatrix4(m);
        _c.fromArray(panels.cp, 3 * i).applyMatrix4(m);
        waterVelocity(_c, _v);
        _f.copy(_v).cross(_b.sub(_a));                              // V × (b − a)
        const s = RHO * gamma[i] * _f.y * fade;
        const span = _b.length();                                   // |b − a| after the sub above
        out.push({ x: _c.x, z: _c.z, h: Math.max(0, seaHeight(_c.x, _c.z) - _c.y), sigma: Math.max(0.5 * span, SIGMA_MIN), s, kind: 'P' });
    }
}

export interface StrutContact { point: Vector3; bottom: Vector3; chordDir: Vector3; chord: number; thickness: number; flowSpeed: number }

export function strutElements(struts: readonly StrutContact[], out: WakeElement[]): void {
    for (const e of struts) {
        const depth = e.point.y - e.bottom.y;
        if (!(depth > 0) || !(e.flowSpeed > 0)) continue;
        const dz = depth / 4, q = e.flowSpeed * e.thickness * dz, half = e.chord / 2;
        const sigma = Math.max(e.thickness, SIGMA_MIN);
        const lx = e.point.x - e.chordDir.x * half, lz = e.point.z - e.chordDir.z * half;
        const tx = e.point.x + e.chordDir.x * half, tz = e.point.z + e.chordDir.z * half;
        for (let m = 0; m < 4; m++) {
            const h = (m + 0.5) * dz;
            out.push({ x: lx, z: lz, h, sigma, s: q, kind: 'Q' });
            out.push({ x: tx, z: tz, h, sigma, s: -q, kind: 'Q' });
        }
    }
}

export interface HullMapLike { nx: number; nz: number; x0: number; z0: number; cell: number; data: Float32Array }

/** Whether any sampled bottom cell (every 4th) lies below the sea. */
export function hullWet(map: HullMapLike, pose: Matrix4, seaHeight: (x: number, z: number) => number): boolean {
    for (let k = 0; k < map.nz; k += 4) for (let i = 0; i < map.nx; i += 4) {
        const bottom = map.data[2 * (k * map.nx + i)];
        if (bottom >= 1e5) continue;                               // empty cell
        _v.set(map.x0 + (i + 0.5) * map.cell, bottom, map.z0 + (k + 0.5) * map.cell).applyMatrix4(pose);
        if (_v.y < seaHeight(_v.x, _v.z)) return true;
    }
    return false;
}

let warned = false;
export function packElements(els: readonly WakeElement[], ox: number, oz: number, out: Float32Array): number {
    const n = Math.min(els.length, MAX_ELEMENTS);
    if (els.length > MAX_ELEMENTS && !warned) {
        warned = true;
        console.warn(`[wake] ${els.length} forcing elements, the first ${MAX_ELEMENTS} kept`);
    }
    for (let j = 0; j < n; j++) {
        const e = els[j], o = 8 * j;
        out[o] = e.x - ox; out[o + 1] = e.z - oz; out[o + 2] = e.h; out[o + 3] = e.sigma;
        out[o + 4] = e.kind === 'P' ? e.s : 0; out[o + 5] = e.kind === 'Q' ? e.s : 0; out[o + 6] = 0; out[o + 7] = 0;
    }
    return n;
}

export const offsetF32 = (a: number, b: number): number => Math.fround(a - b);
```

- [ ] **Step 4: Add `bottom` to `Emitter`** (`src/lib/sim/effects/emitters.ts`)

In the interface (line 11) add `bottom: Vector3;` after `point: Vector3;`. In `update()`, where the output object is pushed (around line 230), add `bottom,` (the `bottom` local already computed at line ~218 by `toWorld(axes.center.clone().sub(half))`) — make sure it is the lower end: `const foot = bottom.y <= top.y ? bottom : top;` and push `bottom: foot`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `npx vitest run src/lib/sim/effects/wake/forcing.test.ts src/lib/sim/effects/emitters.test.ts`
Expected: PASS. Then `npx vitest run` — full suite green (other `Emitter` literals in tests may need `bottom: new Vector3()`; add it where TypeScript or a test complains).

- [ ] **Step 6: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/wake/forcing.ts src/lib/sim/effects/wake/forcing.test.ts src/lib/sim/effects/emitters.ts src/lib/sim/effects/emitters.test.ts
git commit -m "spectral wake: forcing builders (Kutta–Joukowski lift per panel from Γ, strut source / sink pairs, hull contact, packing, f64 offsets); emitters report the strut's foot" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 4: GPU FFT and band

**Files:**
- Create: `src/lib/sim/effects/wake/fft.ts` (vendored from Poseidon `src/ocean/fft.js`, MIT)
- Create: `src/lib/sim/effects/wake/band.ts`
- Modify: `static/THIRD_PARTY_NOTICES.txt` (append the Poseidon / FFT-Ocean entry)
- Test: `src/lib/sim/effects/wake/band.test.ts` (the pure helpers exported by `band.ts`)

**Interfaces:**
- Consumes: `params.ts` (Task 1), `packElements` layout (Task 3).
- Produces:
  - `class FFT(N)` with `build(field, scratch, inverse: boolean): any[]` (compute nodes, run in order) and `selfTest(renderer): Promise<boolean>`
  - `interface BandSpec { n: number; dx: number; split: 'broad' | 'strut'; ahead: number }`
  - `WAKE_BANDS: Record<'low' | 'medium' | 'high', BandSpec[]>`
  - `substepsFor(speed: number, dt: number, sigmaMin: number): number`
  - `bandOrigin(bx, bz, fx, fz, spec): [number, number]` (f64 cell-0 corner)
  - `smoothForward(prev: [number, number], vx: number, vz: number, dt: number, tau?: number): [number, number]`
  - `modeTable(n: number, dx: number, depth: number): Float32Array` (vec4 per mode: kx, kz, K, ω)
  - `class GpuBand(spec, fft, texture)` with `readonly etaBuffer`, `step(renderer, frame: BandFrame)`, `clear(renderer)`, `sample(renderer, rel: Float32Array, count: number): Promise<Float32Array>`, `dispose()`
  - `interface BandFrame { dt: number; substeps: number; shift: [number, number]; velocity: [number, number]; elements: Float32Array; count: number; depth: number; hull: HullInput | null }`
  - `interface HullInput { data: Float32Array; x0: number; z0: number; cell: number; toMap: Matrix4; fromMap: Matrix4; originX: number; originZ: number }`

- [ ] **Step 1: Write the failing tests for the pure helpers** (`band.test.ts`)

```ts
import { describe, expect, it } from 'vitest';
import { G } from './params';
import { WAKE_BANDS, bandOrigin, modeTable, smoothForward, substepsFor } from './band';

describe('bands per quality (spec table)', () => {
    it('Low: broad only; Medium: + 256² at 6 cm; High: + 512² at 4 cm', () => {
        expect(WAKE_BANDS.low).toEqual([{ n: 256, dx: 1, split: 'broad', ahead: 0.25 }]);
        expect(WAKE_BANDS.medium[1]).toEqual({ n: 256, dx: 0.06, split: 'strut', ahead: 0.5 });
        expect(WAKE_BANDS.high[1]).toEqual({ n: 512, dx: 0.04, split: 'strut', ahead: 0.5 });
    });
});

describe('substeps', () => {
    it('⌈U·dt/(σ/2)⌉ within 1…4', () => {
        expect(substepsFor(0, 1 / 60, 0.06)).toBe(1);
        expect(substepsFor(10, 1 / 60, 1)).toBe(1);
        expect(substepsFor(10, 1 / 60, 0.1)).toBe(4);
        expect(substepsFor(3, 1 / 60, 0.06)).toBe(2);
    });
});

describe('band origin', () => {
    it("the broad band puts the boat a quarter of the box from its forward edge", () => {
        const [ox, oz] = bandOrigin(1000, 2000, 1, 0, WAKE_BANDS.low[0]);
        // L = 256: centre 64 m astern of the boat (−x), origin = centre − 128.
        expect(ox).toBeCloseTo(1000 - 64 - 128);
        expect(oz).toBeCloseTo(2000 - 128);
    });
    it('the strut band centres the boat', () => {
        const spec = WAKE_BANDS.high[1];
        const [ox] = bandOrigin(50, 0, 1, 0, spec);
        expect(ox).toBeCloseTo(50 - (spec.n * spec.dx) / 2);
    });
});

describe('smoothForward (Review Focus 4: turning re-centres smoothly)', () => {
    it('eases toward the velocity direction with τ = 2 s, toward 0 at rest', () => {
        let f: [number, number] = [1, 0];
        f = smoothForward(f, 0, 8, 0.1);                      // turned 90° at 8 m/s
        expect(f[0]).toBeGreaterThan(0.9);
        expect(f[1]).toBeCloseTo(1 - Math.exp(-0.05), 6);
        let g: [number, number] = [1, 0];
        for (let i = 0; i < 100; i++) g = smoothForward(g, 0, 0, 0.1);
        expect(Math.hypot(...g)).toBeLessThan(0.01);
    });
});

describe('mode table', () => {
    it('centred wavenumbers, deep-water ω² = g·k', () => {
        const t = modeTable(8, 1, Infinity);
        const i = (8 / 2 + 1) + (8 / 2) * 8;                  // q = 1, m = 0
        expect(t[4 * i]).toBeCloseTo((2 * Math.PI) / 8, 6);
        expect(t[4 * i + 1]).toBeCloseTo(0, 6);
        expect(t[4 * i + 3] ** 2).toBeCloseTo(G * t[4 * i + 2], 4);
    });
    it('finite depth: K = k·tanh(k·d)', () => {
        const t = modeTable(8, 1, 2), i = (8 / 2 + 1) + (8 / 2) * 8, k = (2 * Math.PI) / 8;
        expect(t[4 * i + 2]).toBeCloseTo(k * Math.tanh(2 * k), 5);
    });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/wake/band.test.ts`
Expected: FAIL — `./band` unresolved.

- [ ] **Step 3: Vendor and extend the FFT** (`fft.ts`)

```ts
// GPU FFT (TSL). Adapted from Poseidon (owenyuwono/poseidon, src/ocean/fft.js — MIT, © 2026
// owenyuwono), itself a port of gasgiant/FFT-Ocean (MIT) FastFourierTransform.compute: a precomputed
// twiddle + butterfly-index table drives log2(N) horizontal then log2(N) vertical steps, ping-ponging
// between a field and a scratch buffer, with a (−1)^(x+y) permute for the centred spectrum.
// Changes: two complex lanes per vec4 (η with its gradients in one pass); the forward transform
// (twiddles not conjugated, the permute before); a global step parity (log2(N) may be odd: 512).
// Unnormalised both ways; the caller scales the forward result by 1/N².
//
// MIT License — Copyright (c) 2026 owenyuwono. Permission is hereby granted, free of charge, to any
// person obtaining a copy of this software and associated documentation files (the "Software"), to
// deal in the Software without restriction, including without limitation the rights to use, copy,
// modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
// persons to whom the Software is furnished to do so, subject to the following conditions: The above
// copyright notice and this permission notice shall be included in all copies or substantial portions
// of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED.
/* eslint-disable @typescript-eslint/no-explicit-any */
import type { WebGPURenderer } from 'three/webgpu';
import { Fn, attributeArray, float, instanceIndex, uint, vec2, vec4 } from 'three/tsl';

const cmul = (a: any, b: any): any => vec2(a.x.mul(b.x).sub(a.y.mul(b.y)), a.x.mul(b.y).add(a.y.mul(b.x)));

function fillButterfly(array: Float32Array, N: number): void {
    const logN = Math.log2(N);
    for (let step = 0; step < logN; step++) {
        const b = N >> (step + 1);
        for (let j = 0; j < N / 2; j++) {
            const i = (2 * b * Math.floor(j / b) + (j % b)) % N;
            const X = Math.floor(j / b) * b;
            const re = Math.cos((2 * Math.PI * X) / N), im = -Math.sin((2 * Math.PI * X) / N);
            const put = (col: number, r: number, m: number) => {
                const o = (step * N + col) * 4;
                array[o] = r; array[o + 1] = m; array[o + 2] = i; array[o + 3] = i + b;
            };
            put(j, re, im);
            put(j + N / 2, -re, -im);
        }
    }
}

export class FFT {
    readonly logN: number;
    readonly butterfly: any;
    constructor(readonly N: number) {
        this.logN = Math.log2(N);
        this.butterfly = attributeArray(this.logN * N, 'vec4');
        fillButterfly(this.butterfly.value.array, N);
        this.butterfly.value.needsUpdate = true;
    }

    private step(src: any, dst: any, s: number, horizontal: boolean, inverse: boolean): any {
        const N = this.N, bf = this.butterfly;
        return Fn(() => {
            const id = instanceIndex, x = id.mod(uint(N)), y = id.div(uint(N));
            const data: any = bf.element(uint(s * N).add(horizontal ? x : y));
            const tw = inverse ? vec2(data.x, data.y.negate()) : vec2(data.x, data.y);
            const ia = horizontal ? y.mul(N).add(uint(data.z)) : uint(data.z).mul(N).add(x);
            const ib = horizontal ? y.mul(N).add(uint(data.w)) : uint(data.w).mul(N).add(x);
            const a: any = src.element(ia), b: any = src.element(ib);
            dst.element(id).assign(vec4(a.xy.add(cmul(tw, b.xy)), a.zw.add(cmul(tw, b.zw))));
        })().compute(N * N);
    }

    private permute(field: any): any {
        const N = this.N;
        return Fn(() => {
            const id = instanceIndex, x = id.mod(uint(N)), y = id.div(uint(N));
            const sign = float(1).sub(float(x.add(y).mod(uint(2))).mul(2));
            field.element(id).assign(field.element(id).mul(sign));
        })().compute(N * N);
    }

    /** Kernels transforming `field` (vec4, two complex lanes) in place, via `scratch`. */
    build(field: any, scratch: any, inverse: boolean): any[] {
        const out: any[] = [];
        if (!inverse) out.push(this.permute(field));
        let t = 0;
        for (const horizontal of [true, false]) {
            for (let s = 0; s < this.logN; s++, t++) {
                const even = t % 2 === 0;
                out.push(this.step(even ? field : scratch, even ? scratch : field, s, horizontal, inverse));
            }
        }
        if (inverse) out.push(this.permute(field));
        return out;
    }

    /** Start-up check (both directions, both lanes) against analytic results. */
    async selfTest(renderer: WebGPURenderer): Promise<boolean> {
        const N = this.N;
        const field: any = attributeArray(N * N, 'vec4'), scratch: any = attributeArray(N * N, 'vec4');
        const run = async (fill: (a: Float32Array) => void, inverse: boolean) => {
            const a = field.value.array as Float32Array;
            a.fill(0);
            fill(a);
            field.value.needsUpdate = true;
            for (const k of this.build(field, scratch, inverse)) renderer.compute(k);
            return new Float32Array(await renderer.getArrayBufferAsync(field.value));
        };
        // Inverse: a centred impulse at (N/2 + 1, N/2) in lane 0 → e^{2πix/N}; lane 1 at DC → 1.
        const inv = await run((a) => { a[((N / 2) * N + N / 2 + 1) * 4] = 1; a[((N / 2) * N + N / 2) * 4 + 2] = 1; }, true);
        // Forward: cos(2πx/N) in lane 0 → N²/2 at the centred ±1 modes.
        const fwd = await run((a) => { for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) a[(y * N + x) * 4] = Math.cos((2 * Math.PI * x) / N); }, false);
        let err = 0;
        for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
            const o = (y * N + x) * 4, ph = (2 * Math.PI * x) / N;
            err = Math.max(err, Math.abs(inv[o] - Math.cos(ph)), Math.abs(inv[o + 1] - Math.sin(ph)), Math.abs(inv[o + 2] - 1), Math.abs(inv[o + 3]));
        }
        const peak = fwd[((N / 2) * N + N / 2 + 1) * 4] / (N * N);
        field.value.dispose?.(); scratch.value.dispose?.();
        return err < 1e-3 && Math.abs(peak - 0.5) < 1e-3;
    }
}
```

- [ ] **Step 4: Write `band.ts`** (pure helpers + the GPU band)

```ts
// One spectral wake band on the GPU (TSL compute): the state (η̂, φ̂) per mode in centred order in a
// storage buffer; per frame the forcing spectrum (the elements' analytic Gaussians with e^{−kh},
// split-weighted, plus the hull's pressure raster forward-FFT'd); per substep one kernel over the
// modes (the frame's origin shift, the elements' offset, half kick, exact rotation, half kick,
// damping); every SPONGE_EVERY steps the sponge (η + iφ to space, × mask, back, unpacked); per frame
// the output inverse FFT of the packed pairs ((1 − kx)·η̂ → η + i∂η/∂x, i·kz·η̂ → ∂η/∂z) into the
// water's texture and the spray's η buffer. Mirrors reference.ts (tested there).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Vector2, Vector4, type StorageTexture } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, Loop, attributeArray, clamp, cos, exp, float, floor, instanceIndex, int, max, min, select, sin, sqrt,
    textureStore, uint, uniform, uniformArray, uvec2, vec2, vec4,
} from 'three/tsl';
import { waveSurface } from '$lib/waves/surface';
import { G, GAMMA0, GAMMA_HIGH, MAX_ELEMENTS, MAX_SUBSTEPS, RHO, SPLIT_K0, SPLIT_K1, SPONGE_BETA, SPONGE_EVERY, SPONGE_RING } from './params';
import type { FFT } from './fft';

export interface BandSpec { n: number; dx: number; split: 'broad' | 'strut'; ahead: number }

export const WAKE_BANDS: Record<'low' | 'medium' | 'high', BandSpec[]> = {
    low: [{ n: 256, dx: 1, split: 'broad', ahead: 0.25 }],
    medium: [{ n: 256, dx: 1, split: 'broad', ahead: 0.25 }, { n: 256, dx: 0.06, split: 'strut', ahead: 0.5 }],
    high: [{ n: 256, dx: 1, split: 'broad', ahead: 0.25 }, { n: 512, dx: 0.04, split: 'strut', ahead: 0.5 }],
};

export const substepsFor = (speed: number, dt: number, sigmaMin: number): number =>
    Math.min(MAX_SUBSTEPS, Math.max(1, Math.ceil((Math.max(speed, 0) * dt) / (sigmaMin / 2))));

/** The band's cell-0 corner (f64): the boat `ahead` of the box's forward edge along (fx, fz). */
export function bandOrigin(bx: number, bz: number, fx: number, fz: number, spec: BandSpec): [number, number] {
    const L = spec.n * spec.dx, back = (0.5 - spec.ahead) * L;
    return [bx - fx * back - L / 2, bz - fz * back - L / 2];
}

/** The box's forward direction eased toward the velocity (τ s), toward 0 below 0.5 m/s. */
export function smoothForward(prev: [number, number], vx: number, vz: number, dt: number, tau = 2): [number, number] {
    const v = Math.hypot(vx, vz), a = 1 - Math.exp(-dt / tau);
    const tx = v > 0.5 ? vx / v : 0, tz = v > 0.5 ? vz / v : 0;
    return [prev[0] + (tx - prev[0]) * a, prev[1] + (tz - prev[1]) * a];
}

/** vec4 per mode (centred order): kx, kz, K = k·tanh(k·d), ω = √(g·K). */
export function modeTable(n: number, dx: number, depth: number): Float32Array {
    const out = new Float32Array(n * n * 4), L = n * dx, c = n >> 1;
    for (let m = 0; m < n; m++) for (let q = 0; q < n; q++) {
        const kx = ((q - c) * 2 * Math.PI) / L, kz = ((m - c) * 2 * Math.PI) / L, k = Math.hypot(kx, kz);
        const K = k * (Number.isFinite(depth) ? Math.tanh(k * depth) : 1), o = 4 * (q + m * n);
        out[o] = kx; out[o + 1] = kz; out[o + 2] = K; out[o + 3] = Math.sqrt(G * K);
    }
    return out;
}

export interface HullInput {
    data: Float32Array; x0: number; z0: number; cell: number;
    /** Band-relative → map frame, and back (f64-built on the CPU: the origin folded in). */
    toMap: Matrix4; fromMap: Matrix4;
    /** The band origin (world, for the sea sample; f32 is enough at 1 m wave scales). */
    originX: number; originZ: number;
}

export interface BandFrame {
    dt: number; substeps: number;
    /** The origin's move since last frame (m). */
    shift: [number, number];
    /** The vessel's velocity (m/s, world x/z): the elements' drift within the frame. */
    velocity: [number, number];
    elements: Float32Array; count: number;
    depth: number;
    hull: HullInput | null;
}

export class GpuBand {
    readonly etaBuffer: any;
    private readonly state: any;
    private readonly force: any;
    private readonly hullSpec: any;
    private readonly modes: any;
    private readonly fbuf: any;
    private readonly fscr: any;
    private readonly hullMap: any;
    private readonly out: any;
    private readonly u: any;
    private readonly k: Record<string, any>;
    private readonly fftInv: any[];
    private readonly fftFwd: any[];
    private depth = Number.NaN;
    private steps = 0;

    constructor(readonly spec: BandSpec, fft: FFT, texture: StorageTexture) {
        const { n, dx } = spec, NN = n * n, L = n * dx;
        this.state = attributeArray(NN, 'vec4');
        this.force = attributeArray(NN, 'vec4');
        this.hullSpec = attributeArray(NN, 'vec2');
        this.modes = attributeArray(NN, 'vec4');
        this.fbuf = attributeArray(NN, 'vec4');
        this.fscr = attributeArray(NN, 'vec4');
        this.etaBuffer = attributeArray(NN, 'float');
        this.hullMap = attributeArray(160 * 160, 'vec2');
        this.out = attributeArray(8, 'float');
        this.u = {
            dt: uniform(0), kmax: uniform(Math.PI / dx), area: uniform(L * L), invNN: uniform(1 / NN),
            strut: uniform(spec.split === 'strut' ? 1 : 0),
            nEl: uniform(0, 'int'),
            el: uniformArray(Array.from({ length: 2 * MAX_ELEMENTS }, () => new Vector4()), 'vec4'),
            drift: uniform(new Vector2()), shift: uniform(new Vector2()),
            hullOn: uniform(0), hullDrift: uniform(new Vector2()),
            toMap: uniform(new Matrix4()), fromMap: uniform(new Matrix4()),
            hullGrid: uniform(new Vector4()), origin: uniform(new Vector2()),
            nPts: uniform(0, 'int'), pts: uniformArray(Array.from({ length: 8 }, () => new Vector2()), 'vec2'),
        };
        this.fftInv = fft.build(this.fbuf, this.fscr, true);
        this.fftFwd = fft.build(this.fbuf, this.fscr, false);
        this.k = this.kernels(texture);
    }

    private kernels(texture: StorageTexture): Record<string, any> {
        const { n, dx } = this.spec, NN = n * n, u = this.u;
        const S = this.state, F = this.force, H = this.hullSpec, M = this.modes, B = this.fbuf, E = this.etaBuffer;
        const cxz = (id: any) => [id.mod(uint(n)), id.div(uint(n))];
        const rot = (z: any, ph: any) => vec2(z.x.mul(cos(ph)).sub(z.y.mul(sin(ph))), z.x.mul(sin(ph)).add(z.y.mul(cos(ph))));
        const weight = (k: any) => {
            const t = clamp(k.sub(SPLIT_K0).div(SPLIT_K1 - SPLIT_K0), 0, 1);
            const strut = t.mul(t).mul(float(3).sub(t.mul(2)));
            return select(u.strut.greaterThan(0.5), strut, float(1).sub(strut));
        };

        // Per frame: F̂ = Σ elements + hull, split-weighted, per unit area.
        const forcing = Fn(() => {
            const i = instanceIndex, md: any = M.element(i), kx = md.x, kz = md.y;
            const k = sqrt(kx.mul(kx).add(kz.mul(kz))), w = weight(k).div(u.area);
            const p = vec2(0, 0).toVar(), q = vec2(0, 0).toVar();
            Loop({ start: int(0), end: u.nEl, condition: '<' }, ({ i: j }: any) => {
                const a: any = u.el.element(j.mul(2)), b: any = u.el.element(j.mul(2).add(1));
                const att = k.mul(a.z).add(k.mul(k).mul(a.w).mul(a.w).mul(0.5));
                If(att.lessThan(20), () => {
                    const amp = exp(att.negate()), ph = kx.mul(a.x).add(kz.mul(a.y)).negate();
                    const c = vec2(cos(ph), sin(ph)).mul(amp);
                    p.addAssign(c.mul(b.x));
                    q.addAssign(c.mul(b.y));
                });
            });
            const hp = select(u.hullOn.greaterThan(0.5), (H.element(i) as any).mul(u.area), vec2(0, 0));
            F.element(i).assign(vec4(p.add(hp), q).mul(w));
        })().compute(NN);

        // Per substep: shift → drift → half kick → rotate → half kick → damp.
        const modesStep = Fn(() => {
            const i = instanceIndex, md: any = M.element(i), kx = md.x, kz = md.y, K = md.z, w = md.w;
            const st: any = S.element(i);
            const k = sqrt(kx.mul(kx).add(kz.mul(kz)));
            const sph = kx.mul(u.shift.x).add(kz.mul(u.shift.y));
            let eta: any = rot(st.xy, sph), phi: any = rot(st.zw, sph);
            const f: any = F.element(i), dph = kx.mul(u.drift.x).add(kz.mul(u.drift.y)).negate();
            const P = rot(f.xy, dph), Q = rot(f.zw, dph), h = u.dt.mul(0.5);
            eta = eta.add(Q.mul(h)); phi = phi.sub(P.mul(h.div(RHO)));
            const c = cos(w.mul(u.dt)), s = sin(w.mul(u.dt)), a = K.div(max(w, 1e-12));
            const eta2 = eta.mul(c).add(phi.mul(a.mul(s)));
            const phi2 = phi.mul(c).sub(eta.mul(s.div(max(a, 1e-12))));
            eta = eta2.add(Q.mul(h)); phi = phi2.sub(P.mul(h.div(RHO)));
            const damp = exp(float(GAMMA0).add(float(GAMMA_HIGH).mul(k.div(u.kmax).pow(4))).mul(u.dt).negate());
            const zero = k.lessThan(1e-9);
            S.element(i).assign(select(zero, vec4(0), vec4(eta, phi).mul(damp)));
        })().compute(NN);

        // Sponge: Z = η̂ + iφ̂ → space → × mask → back → unpack (1/N²).
        const packZ = Fn(() => {
            const st: any = S.element(instanceIndex);
            B.element(instanceIndex).assign(vec4(st.x.sub(st.w), st.y.add(st.z), 0, 0));
        })().compute(NN);
        const mask = Fn(() => {
            const [x, z] = cxz(instanceIndex);
            const f = (c: any) => {
                const uu = float(c).div(n), d = min(uu, float(1).sub(uu)), sr = max(float(0), float(1).sub(d.div(SPONGE_RING)));   // as reference.ts
                return exp(sr.mul(sr).mul(-SPONGE_BETA));
            };
            B.element(instanceIndex).assign((B.element(instanceIndex) as any).mul(f(x).mul(f(z))));
        })().compute(NN);
        const unpack = Fn(() => {
            const [x, z] = cxz(instanceIndex);
            const px = uint(n).sub(x).mod(uint(n)), pz = uint(n).sub(z).mod(uint(n));
            const Z: any = (B.element(instanceIndex) as any).xy.mul(u.invNN), C: any = (B.element(pz.mul(n).add(px)) as any).xy.mul(u.invNN);
            S.element(instanceIndex).assign(vec4(Z.x.add(C.x).mul(0.5), Z.y.sub(C.y).mul(0.5), Z.y.add(C.y).mul(0.5), Z.x.sub(C.x).mul(-0.5)));
        })().compute(NN);

        // Output: ((1 − kx)·η̂, i·kz·η̂) → IFFT → texture (η, ∂η/∂x, ∂η/∂z) + η buffer.
        const packOut = Fn(() => {
            const md: any = M.element(instanceIndex), st: any = S.element(instanceIndex);
            const A = st.xy.mul(float(1).sub(md.x)), Bz = vec2(st.y.mul(md.y).negate(), st.x.mul(md.y));
            B.element(instanceIndex).assign(vec4(A, Bz));
        })().compute(NN);
        const writeOut = Fn(() => {
            const [x, z] = cxz(instanceIndex), v: any = B.element(instanceIndex);
            textureStore(texture as any, uvec2(x, z), vec4(v.x, v.y, v.z, 0));
            E.element(instanceIndex).assign(v.x);
        })().compute(NN);

        // Hull: p = ρ·g·max(0, sea − bottom) in space → forward FFT → hullSpec (1/N²).
        const hullRaster = Fn(() => {
            const [x, z] = cxz(instanceIndex);
            const rel = vec2(float(x), float(z)).mul(dx);
            const m: any = u.toMap.mul(vec4(rel.x, 0, rel.y, 1));
            const g: any = u.hullGrid;                            // x0, z0, cell, 160
            const ci = floor(m.x.sub(g.x).div(g.z)), ck = floor(m.z.sub(g.y).div(g.z));
            const inside = ci.greaterThanEqual(0).and(ci.lessThan(g.w)).and(ck.greaterThanEqual(0)).and(ck.lessThan(g.w));
            const idx = uint(clamp(ck, 0, g.w.sub(1)).mul(g.w).add(clamp(ci, 0, g.w.sub(1))));
            const bottom = (this.hullMap.element(idx) as any).x;
            const yb = (u.fromMap.mul(vec4(m.x, bottom, m.z, 1)) as any).y;
            const sea = (waveSurface(rel.add(u.origin)) as any).x;
            const p = select(inside.and(bottom.lessThan(1e5)), max(float(0), sea.sub(yb)).mul(RHO * G), float(0));
            B.element(instanceIndex).assign(vec4(p, 0, 0, 0));
        })().compute(NN);
        const hullStore = Fn(() => {
            H.element(instanceIndex).assign((B.element(instanceIndex) as any).xy.mul(u.invNN));
        })().compute(NN);

        // Readback: η at up to 8 band-relative points (bilinear).
        const sample = Fn(() => {
            const j = int(instanceIndex);
            If(j.lessThan(u.nPts), () => {
                const c = (u.pts.element(j) as any).div(dx), c0 = floor(c), t = c.sub(c0);
                const at = (ox: number, oz: number) => {
                    const ix = uint(clamp(c0.x.add(ox), 0, n - 1)), iz = uint(clamp(c0.y.add(oz), 0, n - 1));
                    return E.element(iz.mul(n).add(ix)) as any;
                };
                const v = at(0, 0).mul(float(1).sub(t.x)).add(at(1, 0).mul(t.x)).mul(float(1).sub(t.y))
                    .add(at(0, 1).mul(float(1).sub(t.x)).add(at(1, 1).mul(t.x)).mul(t.y));
                this.out.element(j).assign(v);
            });
        })().compute(8);

        const clear = Fn(() => { S.element(instanceIndex).assign(vec4(0)); })().compute(NN);
        return { forcing, modesStep, packZ, mask, unpack, packOut, writeOut, hullRaster, hullStore, sample, clear };
    }

    step(renderer: WebGPURenderer, f: BandFrame): void {
        const u = this.u, k = this.k;
        if (f.depth !== this.depth) {
            this.depth = f.depth;
            this.modes.value.array.set(modeTable(this.spec.n, this.spec.dx, f.depth));
            this.modes.value.needsUpdate = true;
        }
        (u.el.array as Vector4[]).forEach((v, i) => v.fromArray(f.elements, 4 * i));
        u.nEl.value = f.count;
        u.hullOn.value = f.hull ? 1 : 0;
        if (f.hull) {
            this.hullMap.value.array.set(f.hull.data);
            this.hullMap.value.needsUpdate = true;
            u.toMap.value.copy(f.hull.toMap);
            u.fromMap.value.copy(f.hull.fromMap);
            u.hullGrid.value.set(f.hull.x0, f.hull.z0, f.hull.cell, 160);
            u.origin.value.set(f.hull.originX, f.hull.originZ);
            renderer.compute(k.hullRaster);
            for (const node of this.fftFwd) renderer.compute(node);
            renderer.compute(k.hullStore);
        }
        renderer.compute(k.forcing);
        const h = f.dt / f.substeps;
        u.dt.value = h;
        for (let s = 0; s < f.substeps; s++) {
            // The elements sit at their frame-end positions: at substep s they are (τ_s − dt)·v back.
            const back = (s + 0.5) * h - f.dt;
            u.drift.value.set(f.velocity[0] * back, f.velocity[1] * back);
            u.shift.value.set(s === 0 ? f.shift[0] : 0, s === 0 ? f.shift[1] : 0);
            renderer.compute(k.modesStep);
            if (++this.steps % SPONGE_EVERY === 0) {
                renderer.compute(k.packZ);
                for (const node of this.fftInv) renderer.compute(node);
                renderer.compute(k.mask);
                for (const node of this.fftFwd) renderer.compute(node);
                renderer.compute(k.unpack);
            }
        }
        renderer.compute(k.packOut);
        for (const node of this.fftInv) renderer.compute(node);
        renderer.compute(k.writeOut);
    }

    clear(renderer: WebGPURenderer): void {
        renderer.compute(this.k.clear);
        this.steps = 0;
    }

    /** η at band-relative points (≤ 8), resolved asynchronously (use it next frame). */
    async sample(renderer: WebGPURenderer, rel: Float32Array, count: number): Promise<Float32Array> {
        const u = this.u;
        u.nPts.value = Math.min(count, 8);
        (u.pts.array as Vector2[]).forEach((v, i) => v.set(rel[2 * i] ?? 0, rel[2 * i + 1] ?? 0));
        renderer.compute(this.k.sample);
        return new Float32Array(await renderer.getArrayBufferAsync(this.out.value));
    }

    dispose(): void {
        for (const node of Object.values(this.k)) node.dispose?.();
        for (const b of [this.state, this.force, this.hullSpec, this.modes, this.fbuf, this.fscr, this.etaBuffer, this.hullMap, this.out]) b.value?.dispose?.();
    }
}
```

- [ ] **Step 5: Run the helper tests and type check**

Run: `npx vitest run src/lib/sim/effects/wake/band.test.ts && npx svelte-check --threshold error 2>&1 | tail -3`
Expected: PASS (6 tests); svelte-check at the 7 known errors (no new ones in `wake/`). TSL typing gaps are cast through `any` as in `wakeField.ts`.

- [ ] **Step 6: Append the notice** (`static/THIRD_PARTY_NOTICES.txt`)

```
Poseidon — https://github.com/owenyuwono/poseidon
  GPU FFT (src/ocean/fft.js; itself ported from gasgiant/FFT-Ocean, MIT), adapted in
  src/lib/sim/effects/wake/fft.ts (two complex lanes, forward transform, global step parity).

MIT License

Copyright (c) 2026 owenyuwono

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

- [ ] **Step 7: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/wake/fft.ts src/lib/sim/effects/wake/band.ts src/lib/sim/effects/wake/band.test.ts static/THIRD_PARTY_NOTICES.txt
git commit -m "spectral wake: GPU band (TSL: forcing spectrum, exact per-mode step, sponge, output FFT into the water texture) on Poseidon's FFT (MIT, vendored: two lanes, forward transform)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 5: The wake owner and its wiring

**Files:**
- Create: `src/lib/sim/effects/wake/wake.ts`
- Test: `src/lib/sim/effects/wake/wake.test.ts`
- Modify: `src/lib/sim/effects/waterHooks.ts` (fixed band textures + `wakeBands` uniforms + `bandSample`)
- Modify: `src/lib/sim/effects/wakeField.ts` (foam only: the wave equation removed)
- Modify: `src/lib/sim/effects/wakeGrid.ts`, `src/lib/sim/effects/wakeGrid.test.ts` (`substeps` removed: its only user was the wave equation)
- Modify: `src/lib/sim/components/WaterEffects.svelte` (create / step / dispose the owner)

**Interfaces:**
- Consumes: `GpuBand`, `FFT`, `WAKE_BANDS`, `bandOrigin`, `smoothForward`, `substepsFor` (Task 4); `liftElements`, `strutElements`, `hullWet`, `packElements`, `panelSetFromMessage`, `staleFade`, `offsetF32` (Task 3); `auxOutputsTracker` (`acquire()`, `getByKind('per_panel')` → `AuxOutputSample { t, outputName, values }`); `watchTopics(match, handler)`.
- Produces:
  - `waterHooks.wakeBands`: `{ broad: BandSlot; strut: BandSlot; height: UniformNode<number>; fineBox: UniformNode<Vector3> }`, `BandSlot = { texture; origin: UniformNode<Vector2>; fine: UniformNode<Vector2>; dx; n; on; originF64: [number, number] }`
  - `bandSample(slot, rel): Node` (vec4: η, ∂η/∂x, ∂η/∂z, 0; 0 outside or off)
  - `shouldClear(jumped: boolean, epoch: number, lastEpoch: number): boolean`
  - `wakeIdle(speed: number, stoppedFor: number): boolean` (stopped below 0.2 m/s for over 20 s: the steps are skipped, the textures keep the last field)
  - `latestGamma(samples): { t: number; values: Float32Array } | null`
  - `class SpectralWake(renderer, quality, onGpuError)` with `ready: boolean`, `step(renderer, input: WakeInput)`, `clear(renderer)`, `heightNear(x, z): number`, `readonly bands: GpuBand[]`, `dispose()`; it watches `/fcs/sample` for the simulator epoch itself
  - `interface WakeInput { dt; boat: Vector3; velocity: Vector3; angular: Vector3; vessel: Object3D; emitters: readonly StrutContact[]; hull: { map: HullMapLike; pose: Matrix4 } | null; seaHeight(x, z): number; depth: number; simT: number; jumped: boolean; heightOn: boolean }`

- [ ] **Step 1: Write the failing tests** (`wake.test.ts`)

```ts
import { describe, expect, it } from 'vitest';
import { latestGamma, shouldClear, wakeIdle } from './wake';

describe('wakeIdle (spec: idle skip)', () => {
    it('skips only after 20 s stopped below 0.2 m/s', () => {
        expect(wakeIdle(0.1, 25)).toBe(true);
        expect(wakeIdle(0.1, 5)).toBe(false);
        expect(wakeIdle(3, 60)).toBe(false);
    });
});

describe('shouldClear (Review Focus 1)', () => {
    it('clears on a pose jump or a new simulator epoch, not otherwise', () => {
        expect(shouldClear(true, 1, 1)).toBe(true);
        expect(shouldClear(false, 2, 1)).toBe(true);
        expect(shouldClear(false, 1, 1)).toBe(false);
    });
});

describe('latestGamma', () => {
    it('picks the ll_core gamma sample among the per-panel outputs', () => {
        const samples = new Map([
            ['ll_core/cl_per_panel', { t: 5, outputName: 'cl_per_panel', values: new Float32Array([1]) }],
            ['ll_core/gamma', { t: 4.5, outputName: 'gamma', values: new Float32Array([0.1, 0.2]) }],
        ]);
        const g = latestGamma(samples as never);
        expect(g?.t).toBe(4.5);
        expect([...g!.values]).toEqual([expect.closeTo(0.1, 6), expect.closeTo(0.2, 6)]);
    });
    it('null when the simulator streams no gamma (an older simulator)', () => {
        expect(latestGamma(new Map() as never)).toBeNull();
    });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/wake/wake.test.ts`
Expected: FAIL — `./wake` unresolved.

- [ ] **Step 3: Band textures and uniforms in `waterHooks.ts`** (append; keep the existing `wake` / `wakeSample` / `rippleSample` for the foam grid)

```ts
// The spectral wake's bands as the water samples them: fixed textures (the band writes its N×N
// corner; Medium's 256² strut band uses a quarter of the 512² texture), (η, ∂η/∂x, ∂η/∂z, 0) per
// cell; texel i ↔ band-relative position i·dx. wake.ts sets the uniforms each frame.
function bandTexture(n: number): StorageTexture {
    const t = new StorageTexture(n, n);
    t.type = HalfFloatType;
    t.wrapS = t.wrapT = ClampToEdgeWrapping;
    t.minFilter = t.magFilter = LinearFilter;
    t.generateMipmaps = false;
    return t;
}
function bandSlot(size: number) {
    return {
        texture: bandTexture(size),
        size,
        /** The band's cell-0 corner, world (f32: the coarse tiles' sampling). */
        origin: uniform(new Vector2()),
        /** The fine tile's centre minus the band's origin (f64 on the CPU). */
        fine: uniform(new Vector2()),
        dx: uniform(1),
        n: uniform(size),
        on: uniform(0),
        /** The origin in f64 (for the fine tile's offset). */
        originF64: [0, 0] as [number, number],
    };
}
export type BandSlot = ReturnType<typeof bandSlot>;
export const wakeBands = {
    broad: bandSlot(256),
    strut: bandSlot(512),
    /** 1: the wake displaces the surface; 0: the exact surface (slopes kept). */
    height: uniform(1),
    /** The fine tile: centre x, z (world), half size (−1: no fine tile). */
    fineBox: uniform(new Vector3(0, 0, -1)),
};

/** (η, ∂η/∂x, ∂η/∂z, 0) at a band-relative position; 0 outside the band or while it is off. */
export const bandSample = (b: BandSlot, rel: any): any => {
    const cells = rel.div(b.dx);
    const uv = cells.add(0.5).div(b.size);
    const edge = min(min(cells.x, cells.y), min(b.n.sub(1).sub(cells.x), b.n.sub(1).sub(cells.y)));
    const inside = smoothstep(0, 2, edge).mul(b.on);
    return texture(b.texture, uv).mul(inside);
};
```

(Add the imports `ClampToEdgeWrapping`, `Vector3` from `three` and `min` from `three/tsl` alongside the file's existing ones.)

- [ ] **Step 4: Foam-only `wakeField.ts`**

The header comment becomes: "The foam grid (GPU): state buffers A/B (foam, ripple) ping-ponged once per frame, foam stamped along each emitter's contact segment and added from spray landings (atomic deposit buffers: foam, and a ripple intensity decaying in 0.15 s), decayed; each frame writes the water's display texture (0, 0, foam, 0) and the ripple texture at the toroidal texel of each world cell. The wake's heights and slopes are the spectral wake's (wake/)." Delete `WAKE_SPEED`, `DAMP`, and the `courant2`, `wakeGain`, `dt` uniforms; `src` holds (foam level, foam radius, 0, 0) per source. Replace `kernel` and `step`:

```ts
    private kernel(src: any, dst: any): any {
        const u: any = this.u;
        const deposit: any = this.depositBuffer;
        const rippleIn: any = this.rippleBuffer;
        const wrapI = (i: any) => i.mod(N).add(N).mod(N);
        return Fn(() => {
            const i = instanceIndex;
            const bx = int(i.mod(N)), bz = int(i.div(N));
            const ox = int(u.origin.x), oz = int(u.origin.y);
            const wx = ox.add(wrapI(bx.sub(ox))), wz = oz.add(wrapI(bz.sub(oz)));
            // Cells that entered the window this frame hold another world cell's data: they read as 0.
            const px = int(u.prevOrigin.x), pz = int(u.prevOrigin.y);
            const entered = wx.lessThan(px).or(wx.greaterThanEqual(px.add(N))).or(wz.lessThan(pz)).or(wz.greaterThanEqual(pz.add(N)));
            const s: any = src.element(i);
            const foam = select(entered, float(0), s.x).toVar(), ripple = select(entered, float(0), s.y).toVar();
            const p = vec2(float(wx).add(0.5), float(wz).add(0.5)).mul(wake.dx);
            Loop({ start: int(0), end: u.nSources, condition: '<' }, ({ i: k }: any) => {
                const sg: any = u.seg.element(k), sp: any = u.src.element(k);
                const a = sg.xy, ab = sg.zw.sub(sg.xy);
                const t = p.sub(a).dot(ab).div(max(ab.dot(ab), 1e-6)).clamp(0, 1);
                const d = p.sub(a.add(ab.mul(t))).length();
                foam.assign(max(foam, smoothstep(max(sp.y, 1e-3), float(0), d).mul(sp.x).mul(u.foamGain)));
            });
            foam.addAssign(float(atomicLoad(deposit.element(i)) as any).mul(FOAM_DEPOSIT_SCALE));
            atomicStore(deposit.element(i), 0);
            foam.assign(min(foam.mul(u.foamDecay), 1));
            ripple.assign(min(ripple.mul(u.rippleDecay).add(float(atomicLoad(rippleIn.element(i)) as any).mul(FOAM_DEPOSIT_SCALE)), 1));
            atomicStore(rippleIn.element(i), 0);
            dst.element(i).assign(vec4(foam, ripple, 0, 0));
            textureStore(wake.texture as any, uvec2(bx as any, bz as any), vec4(0, 0, foam, 0));
            textureStore(wake.rippleTexture as any, uvec2(bx as any, bz as any), vec4(ripple, 0, 0, 0));
        })().compute(N * N);
    }

    /** One frame: move the window to `center`, stamp the emitters' foam, decay. */
    step(renderer: WebGPURenderer, emitters: readonly Emitter[], center: { x: number; z: number }, dt: number, foamLevel: number): void {
        const u: any = this.u;
        const dx = wake.dx.value as number;
        if (dx !== this.dx) {
            this.dx = dx;
            this.origin = null;
        }
        const origin: [number, number] = [windowOrigin(center.x, dx, N), windowOrigin(center.z, dx, N)];
        const prev = this.origin ?? [origin[0] + 2 * N, origin[1] + 2 * N];
        u.prevOrigin.value.set(prev[0], prev[1]);
        u.origin.value.set(origin[0], origin[1]);
        this.origin = origin;
        wake.center.value.set(center.x, center.z);
        let n = 0;
        for (const e of emitters) {
            if (n >= MAX_SOURCES) break;
            const half = e.chord / 2, tx = e.chordDir.x * half, tz = e.chordDir.z * half;
            u.seg.array[n].set(e.prev.x + tx, e.prev.z + tz, e.point.x + tx, e.point.z + tz);
            u.src.array[n].set(contactFoam(e.thickness, e.flowSpeed), contactRadius(e.thickness, e.flowSpeed, dx), 0, 0);
            n++;
        }
        u.nSources.value = n;
        u.foamGain.value = foamLevel;
        u.foamDecay.value = Math.exp(-dt / (3 + 3 * foamLevel));
        u.rippleDecay.value = rippleDecay(dt);
        renderer.compute(this.steps[this.flip ? 1 : 0]);
        this.flip = !this.flip;
    }
```

Imports: drop `If`, `mix` and `substeps`; keep `select`, `max`, `min`, `smoothstep`. In `wakeGrid.ts` delete `substeps` and its `describe('substeps')` block in `wakeGrid.test.ts`. In `WaterEffects.svelte` `runWake` calls `wakeField?.step(gpu, frame.list, frame.center, frame.dt, frame.foam)`; drop `frame.wakeHeights` and the `wakeHeights` derived's second use (it still sets `wake.dx`: 0.15 m, 0.3 m on Low — comment "the foam grid's cell").

- [ ] **Step 5: Write `wake.ts`**

```ts
// The spectral wake's owner: the bands for the render quality (FFT self-test first: until it passes,
// or if it fails, the wake stays off), the telemetry (Γ per panel via auxOutputsTracker, the latched
// `/fcs/panels`), each frame the forcing elements (lift, struts, hull), the band steps, and the water's
// uniforms (waterHooks.wakeBands); a readback of η at the struts for the spray's contact.
import { Matrix4, Vector3, type Object3D } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';
import { auxOutputsTracker, type AuxOutputSample } from '$lib/sim/stores/auxOutputsTracker';
import { watchTopics } from '$lib/ros/topics';
import { wakeBands, type BandSlot } from '$lib/sim/effects/waterHooks';
import { FFT } from './fft';
import { GpuBand, WAKE_BANDS, bandOrigin, smoothForward, substepsFor } from './band';
import { hullWet, liftElements, offsetF32, packElements, panelSetFromMessage, staleFade, strutElements, type HullMapLike, type PanelSet, type StrutContact, type WakeElement } from './forcing';
import { MAX_ELEMENTS, SIGMA_MIN } from './params';

export const shouldClear = (jumped: boolean, epoch: number, lastEpoch: number): boolean => jumped || epoch !== lastEpoch;

export const wakeIdle = (speed: number, stoppedFor: number): boolean => speed < 0.2 && stoppedFor > 20;

export function latestGamma(samples: Map<string, Pick<AuxOutputSample, 't' | 'outputName' | 'values'>>): { t: number; values: Float32Array } | null {
    for (const s of samples.values()) if (s.outputName === 'gamma') return { t: s.t, values: s.values };
    return null;
}

export interface WakeInput {
    dt: number; boat: Vector3; velocity: Vector3; angular: Vector3; vessel: Object3D;
    emitters: readonly StrutContact[]; hull: { map: HullMapLike; pose: Matrix4 } | null;
    seaHeight(x: number, z: number): number; depth: number; simT: number;
    jumped: boolean; heightOn: boolean;
}

export class SpectralWake {
    ready = false;
    readonly bands: GpuBand[] = [];
    private readonly slots: BandSlot[] = [];
    private panels: PanelSet | null = null;
    private readonly stopPanels: () => void;
    private readonly releaseAux: () => void;
    private forward: [number, number] = [0, 0];
    private origins: [number, number][] = [];
    private lastEpoch = Number.NaN;
    private readonly els: WakeElement[] = [];
    private readonly packed = new Float32Array(8 * MAX_ELEMENTS);
    private links = new Map<string, Object3D>();
    private linksOf: Object3D | null = null;
    private near: { x: number; z: number; eta: number }[] = [];
    private readonly pts = new Float32Array(16);
    private readonly ptsWorld: { x: number; z: number }[] = [];
    private epoch = 0;
    private readonly stopSample: () => void;
    private stoppedFor = 0;
    private checkFrames = 3;
    private warnedNoGamma = false;

    constructor(renderer: WebGPURenderer, quality: QualityLevel, private readonly onGpuError: (message: string) => void) {
        const specs = WAKE_BANDS[quality];
        const ffts = new Map<number, FFT>();
        for (const spec of specs) {
            const fft = ffts.get(spec.n) ?? new FFT(spec.n);
            ffts.set(spec.n, fft);
            const slot = spec.split === 'broad' ? wakeBands.broad : wakeBands.strut;
            this.slots.push(slot);
            this.bands.push(new GpuBand(spec, fft, slot.texture));
            this.origins.push([Number.NaN, Number.NaN]);
        }
        void Promise.all([...ffts.values()].map((f) => f.selfTest(renderer))).then((ok) => {
            this.ready = ok.every(Boolean);
            if (!this.ready) console.error('[wake] FFT self-test failed: the wake stays off');
        });
        this.stopPanels = watchTopics((t) => t === '/fcs/panels', (_t, m) => { this.panels = panelSetFromMessage(m); });
        this.stopSample = watchTopics((t) => t === '/fcs/sample', (_t, m) => { this.epoch = Number(m.epoch); });
        this.releaseAux = auxOutputsTracker.acquire();
    }

    private linkWorld = (name: string): Matrix4 | null => this.links.get(name)?.matrixWorld ?? null;

    private indexLinks(vessel: Object3D): void {
        if (this.linksOf === vessel) return;
        this.linksOf = vessel;
        this.links.clear();
        vessel.traverse((o) => {
            const l = o as Object3D & { isURDFLink?: boolean; urdfName?: string };
            if (l.isURDFLink) this.links.set(l.urdfName ?? l.name, l);
        });
    }

    step(renderer: WebGPURenderer, f: WakeInput): void {
        const on = this.ready;
        for (const s of this.slots) s.on.value = on ? 1 : 0;
        wakeBands.height.value = f.heightOn ? 1 : 0;
        if (!on) return;
        // The first frames' kernels compile now: WebGPU reports their errors asynchronously.
        const device = (renderer as any).backend?.device;
        const scoped = this.checkFrames > 0 && !!device;
        if (scoped) { this.checkFrames--; device.pushErrorScope('validation'); }
        try {
            this.advance(renderer, f);
        } finally {
            if (scoped) device.popErrorScope().then((e: { message: string } | null) => { if (e) this.onGpuError(e.message); }, () => {});
        }
    }

    private advance(renderer: WebGPURenderer, f: WakeInput): void {
        if (shouldClear(f.jumped, this.epoch, this.lastEpoch)) {
            for (const b of this.bands) b.clear(renderer);
            this.origins = this.origins.map(() => [Number.NaN, Number.NaN]);
        }
        this.lastEpoch = this.epoch;
        const speedNow = Math.hypot(f.velocity.x, f.velocity.z);
        this.stoppedFor = speedNow < 0.2 ? this.stoppedFor + f.dt : 0;
        if (wakeIdle(speedNow, this.stoppedFor)) return;          // the textures keep the decayed field
        this.indexLinks(f.vessel);
        // Forcing elements (world).
        this.els.length = 0;
        const gamma = latestGamma(auxOutputsTracker.getByKind('per_panel'));
        if ((!this.panels || !gamma) && !this.warnedNoGamma && f.simT > 5) {
            this.warnedNoGamma = true;
            console.info('[wake] no per-panel Γ or panel geometry from the simulator: foil lift omitted (struts and hull still force the wake)');
        }
        if (this.panels && gamma) {
            const fade = staleFade(f.simT - gamma.t);
            const r = new Vector3();
            liftElements(this.panels, gamma.values, fade, this.linkWorld,
                (p, out) => out.copy(f.angular).cross(r.subVectors(p, f.boat)).add(f.velocity).negate(),
                f.seaHeight, this.els);
        }
        strutElements(f.emitters, this.els);
        const wet = f.hull ? hullWet(f.hull.map, f.hull.pose, f.seaHeight) : false;
        this.forward = smoothForward(this.forward, f.velocity.x, f.velocity.z, f.dt);
        const speed = Math.hypot(f.velocity.x, f.velocity.z);
        this.bands.forEach((band, i) => {
            const [ox, oz] = bandOrigin(f.boat.x, f.boat.z, this.forward[0], this.forward[1], band.spec);
            const prev = this.origins[i];
            const shift: [number, number] = Number.isNaN(prev[0]) ? [0, 0] : [ox - prev[0], oz - prev[1]];
            this.origins[i] = [ox, oz];
            const count = packElements(this.els, ox, oz, this.packed);
            const hull = wet && f.hull ? {
                data: f.hull.map.data, x0: f.hull.map.x0, z0: f.hull.map.z0, cell: f.hull.map.cell,
                toMap: new Matrix4().copy(f.hull.pose).invert().multiply(new Matrix4().makeTranslation(ox, 0, oz)),
                fromMap: new Matrix4().makeTranslation(-ox, 0, -oz).multiply(f.hull.pose),
                originX: ox, originZ: oz,
            } : null;
            band.step(renderer, {
                dt: f.dt, substeps: substepsFor(speed, f.dt, Math.max(SIGMA_MIN, band.spec.dx)),
                shift, velocity: [f.velocity.x, f.velocity.z], elements: this.packed, count, depth: f.depth, hull,
            });
            const slot = this.slots[i];
            slot.origin.value.set(ox, oz);
            slot.originF64 = [ox, oz];
            slot.dx.value = band.spec.dx;
            slot.n.value = band.spec.n;
        });
        this.readback(renderer, f.emitters);
    }

    /** η at the struts (last frame's readback): the spray's contact adds it (one frame late). */
    heightNear(x: number, z: number): number {
        let best = 0, d2 = 0.25;
        for (const p of this.near) {
            const d = (p.x - x) ** 2 + (p.z - z) ** 2;
            if (d < d2) { d2 = d; best = p.eta; }
        }
        return best;
    }

    private pending = false;
    private readback(renderer: WebGPURenderer, struts: readonly StrutContact[]): void {
        if (this.pending) return;
        const n = Math.min(struts.length, 8);
        this.ptsWorld.length = 0;
        for (let j = 0; j < n; j++) this.ptsWorld.push({ x: struts[j].point.x, z: struts[j].point.z });
        this.pending = true;
        const reads = this.bands.map((band, i) => {
            const [ox, oz] = this.origins[i];
            for (let j = 0; j < n; j++) { this.pts[2 * j] = offsetF32(this.ptsWorld[j].x, ox); this.pts[2 * j + 1] = offsetF32(this.ptsWorld[j].z, oz); }
            return band.sample(renderer, this.pts, n);
        });
        const at = this.ptsWorld.slice();
        void Promise.all(reads).then((vals) => {
            this.near = at.map((p, j) => ({ x: p.x, z: p.z, eta: vals.reduce((s, v) => s + (v[j] ?? 0), 0) }));
        }).finally(() => { this.pending = false; });
    }

    clear(renderer: WebGPURenderer): void {
        for (const b of this.bands) b.clear(renderer);
    }

    dispose(): void {
        for (const s of this.slots) s.on.value = 0;
        wakeBands.fineBox.value.z = -1;
        this.stopPanels();
        this.stopSample();
        this.releaseAux();
        for (const b of this.bands) b.dispose();
    }
}
```

- [ ] **Step 6: Wire it in `WaterEffects.svelte`**

Add the import `import { SpectralWake } from '$lib/sim/effects/wake/wake';` and, next to the fluid's `$effect`, a quality-keyed owner:

```ts
    // The spectral wake (heights + slopes): per quality, rebuilt on a change, guarded.
    let spectral: SpectralWake | null = null;
    $effect(() => {
        const q = $renderQuality;
        spectral?.dispose();
        spectral = null;
        if (dropped.has('wake')) return;
        const onGpuError = (message: string) => {
            console.error('[water effects] spectral wake: GPU validation', message);
            spectral?.dispose();
            spectral = null;
            drop('wake');
        };
        try {
            const backend = (gpu as any).backend;
            checkDevice(backend.device, backend.compatibilityMode === true);
            spectral = withValidation(backend.device, () => new SpectralWake(gpu, q, onGpuError), onGpuError);
        } catch (e) {
            console.error('[water effects] spectral wake unavailable', e);
            drop('wake');
        }
    });
    const runSpectral = guardLayer('wake', () => {
        const t = target;
        if (!spectral || !t) return;
        const seaNow = get(sea), simT = poseTracker.currentSimT(), cx = t.position.x, cz = t.position.z;
        spectral.step(gpu, {
            dt: frame.dt, boat: t.position, velocity: velocity.linear, angular: velocity.angular, vessel: t,
            emitters: frame.list, hull: hullMap ? { map: hullMap, pose: hullPose } : null,
            seaHeight: (x, z) => waterHeight(seaNow, x, z, simT, cx, cz),
            depth: $waterEffects.seabed ? $waterEffects.seabedDepthM : Infinity, simT,
            jumped: frame.jumped, heightOn: true,
        });
    }, (name) => {
        spectral?.dispose();
        spectral = null;
        drop(name);
    });
```

In the task loop, after `runWake()`: `if (spectral && levels.foam > 0) runSpectral(); else if (spectral) { wakeBands.broad.on.value = 0; wakeBands.strut.on.value = 0; }`. In `onDestroy`: `spectral?.dispose();`. Imports: `wakeBands` (waterHooks), `checkDevice`, `withValidation` (fluid/fluid). `checkDevice` asks for 7 storage buffers per stage (the spray's need); the bands' kernels bind at most 4 — it is a stricter check, acceptable (a device failing it has no spray either).

`heightOn` becomes `wakeHeightFactor(levels.foam, exactSurface) === 1` in Task 6 (when `exactSurface` exists).

- [ ] **Step 7: Run tests, autofixer, suite**

Run: `npx vitest run src/lib/sim/effects/wake/ && npx vitest run 2>&1 | tail -4`
Expected: PASS; full suite green (`wakeStamp.test.ts` — the foam helpers — unchanged and passing; `wakeGrid.test.ts` without its `substeps` block).
Run the Svelte autofixer on `WaterEffects.svelte`; svelte-check at the 7 known errors.

- [ ] **Step 8: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/wake/wake.ts src/lib/sim/effects/wake/wake.test.ts src/lib/sim/effects/waterHooks.ts src/lib/sim/effects/wakeField.ts src/lib/sim/effects/wakeGrid.ts src/lib/sim/effects/wakeGrid.test.ts src/lib/sim/components/WaterEffects.svelte
git commit -m "spectral wake: the owner (bands per quality after the FFT self-test, Γ + panels telemetry, lift / strut / hull forcing, band origins following the boat, readback at the struts), water band textures; the foam grid loses its wave equation" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 6: The water surface — displacement, normals, fine tile, exact toggle

**Files:**
- Create: `src/lib/sim/effects/wake/fineTile.ts`, `src/lib/sim/effects/wake/fineTile.test.ts`
- Modify: `src/lib/sim/components/Water.svelte`
- Modify: `src/lib/sim/stores/viewerOptions.ts` (+ `exactSurface`, `toggleExactSurface`), its test file if present (else create `src/lib/sim/stores/viewerOptions.test.ts`)
- Modify: `src/lib/sim/components/hud/ViewerToolbar.svelte` (an "E" chip), `src/routes/viewer/+page.svelte` (key `KeyE`)
- Modify: `src/lib/sim/components/WaterEffects.svelte` (`heightOn` from `exactSurface`)

**Interfaces:**
- Consumes: `wakeBands`, `bandSample` (Task 5); `offsetF32` (Task 3).
- Produces: `FINE_SIZE = 20`, `FINE_SPACING = 0.08`, `fineTileGeometry(size, spacing): BufferGeometry` (grid + a 5 cm skirt, attribute `wakeFine` = 1), `snapTile(x: number, spacing: number): number`, `wakeHeightFactor(level: number, exact: boolean): 0 | 1`, `viewerOptions.toggleExactSurface()`, `ViewerOptions.exactSurface: boolean`.

- [ ] **Step 1: Write the failing tests**

`fineTile.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { FINE_SIZE, FINE_SPACING, fineTileGeometry, snapTile, wakeHeightFactor } from './fineTile';

describe('fine tile', () => {
    it('a (n+1)² grid plus a skirt ring 5 cm below, all flagged wakeFine = 1', () => {
        const g = fineTileGeometry(FINE_SIZE, FINE_SPACING);
        const segs = Math.round(FINE_SIZE / FINE_SPACING), grid = (segs + 1) ** 2, ring = 4 * segs;
        expect(g.getAttribute('position').count).toBe(grid + ring);
        const fine = g.getAttribute('wakeFine');
        for (let i = 0; i < fine.count; i++) expect(fine.getX(i)).toBe(1);
        const pos = g.getAttribute('position');
        let low = 0;
        for (let i = grid; i < pos.count; i++) if (Math.abs(pos.getY(i) + 0.05) < 1e-6) low++;
        expect(low).toBe(ring);
        expect(g.index!.count).toBe(segs * segs * 6 + ring * 6);
    });
    it('snaps to its vertex grid (no shimmer as the boat moves)', () => {
        expect(snapTile(100000.123, 0.08)).toBeCloseTo(100000.16, 6);
        expect(snapTile(-3.99, 0.08)).toBeCloseTo(-4.0, 9);
    });
});

describe('wakeHeightFactor (Review Focus 5)', () => {
    it('the wake displaces only while it runs and the exact surface is off', () => {
        expect(wakeHeightFactor(1, false)).toBe(1);
        expect(wakeHeightFactor(1, true)).toBe(0);
        expect(wakeHeightFactor(0, false)).toBe(0);
    });
});
```

`viewerOptions.test.ts` (new or appended):

```ts
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { viewerOptions } from './viewerOptions';

describe('exact surface', () => {
    it('is off by default and toggles', () => {
        expect(get(viewerOptions).exactSurface).toBe(false);
        viewerOptions.toggleExactSurface();
        expect(get(viewerOptions).exactSurface).toBe(true);
        viewerOptions.toggleExactSurface();
    });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/wake/fineTile.test.ts src/lib/sim/stores/viewerOptions.test.ts`
Expected: FAIL — `./fineTile` unresolved; `exactSurface` undefined.

- [ ] **Step 3: Write `fineTile.ts`**

```ts
// The fine water tile around the boat (Medium / High): 20 m at 8 cm vertex spacing, snapped to its
// vertex grid, with a 5 cm skirt hiding the seam with the coarse tiles (which discard fragments
// inside it); its vertices carry wakeFine = 1 (the strut band displaces them).
import { BufferAttribute, BufferGeometry } from 'three';

export const FINE_SIZE = 20;
export const FINE_SPACING = 0.08;
const SKIRT = 0.05;

export function fineTileGeometry(size: number, spacing: number): BufferGeometry {
    const segs = Math.round(size / spacing), n = segs + 1, half = size / 2;
    const grid = n * n, ring = 4 * segs;
    const pos = new Float32Array((grid + ring) * 3);
    for (let k = 0; k < n; k++) for (let i = 0; i < n; i++) {
        const o = 3 * (k * n + i);
        pos[o] = -half + i * spacing; pos[o + 1] = 0; pos[o + 2] = -half + k * spacing;
    }
    // The border loop (counter-clockwise from (0, 0)), and its skirt copy SKIRT below.
    const border: number[] = [];
    for (let i = 0; i < segs; i++) border.push(i);                         // k = 0
    for (let k = 0; k < segs; k++) border.push(k * n + segs);              // i = segs
    for (let i = segs; i > 0; i--) border.push(segs * n + i);              // k = segs
    for (let k = segs; k > 0; k--) border.push(k * n);                     // i = 0
    border.forEach((v, j) => {
        const o = 3 * (grid + j);
        pos[o] = pos[3 * v]; pos[o + 1] = -SKIRT; pos[o + 2] = pos[3 * v + 2];
    });
    const idx: number[] = [];
    for (let k = 0; k < segs; k++) for (let i = 0; i < segs; i++) {
        const a = k * n + i, b = a + 1, c = a + n, d = c + 1;
        idx.push(a, c, b, b, c, d);
    }
    for (let j = 0; j < ring; j++) {
        const a = border[j], b = border[(j + 1) % ring], a2 = grid + j, b2 = grid + ((j + 1) % ring);
        idx.push(a, b, a2, b, b2, a2);
    }
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(pos, 3));
    g.setAttribute('wakeFine', new BufferAttribute(new Float32Array(grid + ring).fill(1), 1));
    g.setIndex(idx);
    g.computeVertexNormals();
    return g;
}

export const snapTile = (x: number, spacing: number): number => Math.round(x / spacing) * spacing;

export const wakeHeightFactor = (level: number, exact: boolean): 0 | 1 => (level > 0 && !exact ? 1 : 0);
```

- [ ] **Step 4: `viewerOptions.ts`, toolbar chip, key**

Add `exactSurface: boolean;` to `ViewerOptions` (doc: "The simulator's sea alone: the wake's heights hidden (its slopes kept). Toggle with E."), `exactSurface: false` to `INITIAL`, and

```ts
    function toggleExactSurface() {
        update((s) => ({ ...s, exactSurface: !s.exactSurface }));
    }
```

returned alongside the others. In `ViewerToolbar.svelte` add, after the arrows chip:

```svelte
        <button type="button" class={chip($viewerOptions.exactSurface)} onclick={viewerOptions.toggleExactSurface} title="Exact surface: the simulator's sea without the wake's heights (E)">E</button>
```

In `src/routes/viewer/+page.svelte` `onKey`, add `else if (e.code === 'KeyE') { viewerOptions.toggleExactSurface(); e.preventDefault(); }`, and mention E in the help popover's key list next to F / G / D.

In `WaterEffects.svelte`, `heightOn: wakeHeightFactor(levels.foam, get(viewerOptions).exactSurface) === 1` (import `wakeHeightFactor`).

- [ ] **Step 5: `Water.svelte` — the geometry attribute, displacement, normals, fine tile**

1. Every coarse tile geometry gets `wakeFine = 0`: in `tileGeometry()` after `g.rotateX(-Math.PI / 2)`:

```ts
            g.setAttribute('wakeFine', new BufferAttribute(new Float32Array(g.getAttribute('position').count), 1));
```

2. The displacement (replace the `material.positionNode` block):

```ts
    // positionNode: the sea η (waveSurface .x), plus the spectral wake (wake/) unless the exact
    // surface is on: the broad band everywhere, the strut band on the fine tile only (its 0.3 m
    // coarse vertices would alias it). The fine tile samples through f64 offsets (wakeBands.*.fine):
    // precise at 4 cm ~100 km out; the coarse tiles through world − origin (f32, fine at 1 m).
    const fineAttr = attribute('wakeFine', 'float');
    // slot.fine = the fine tile's centre − the band origin, so local + fine is band-relative.
    const wakeRel = (slot: typeof wakeBands.broad, local: any, world: any): any =>
        select(fineAttr.greaterThan(0.5), local.add(slot.fine), world.sub(slot.origin));
    const vWakeRelB = varying(vec2(0, 0), 'vWakeRelB');
    const vWakeRelS = varying(vec2(0, 0), 'vWakeRelS');
    const vFine = varying(float(0), 'vFine');
    material.positionNode = Fn(() => {
        const worldXZ = modelWorldMatrix.mul(vec4(positionLocal, float(1))).xz;
        const h = waveSurface(worldXZ).x;
        const rb = wakeRel(wakeBands.broad, positionLocal.xz, worldXZ);
        const rs = wakeRel(wakeBands.strut, positionLocal.xz, worldXZ);
        vWakeRelB.assign(rb);
        vWakeRelS.assign(rs);
        vFine.assign(fineAttr);
        const w = bandSample(wakeBands.broad, rb).x.add(bandSample(wakeBands.strut, rs).x.mul(fineAttr));
        return positionLocal.add(vec3(float(0), h.add(w.mul(wakeBands.height)), float(0)));
    })();
    // Coarse tiles leave the fine tile's square to it.
    material.maskNode = Fn(() => {
        const box = wakeBands.fineBox;
        const d = positionWorld.xz.sub(box.xy).abs();
        const insideFine = box.z.greaterThan(0).and(d.x.lessThan(box.z)).and(d.y.lessThan(box.z));
        return vFine.greaterThan(0.5).or(insideFine.not());
    })();
```

3. The normals: in `material.normalNode`, replace the old wake-grid tilt (`const wakeS = wakeSample(xz)` and its term in `tilt`) with the bands' gradients:

```ts
        const wb: any = bandSample(wakeBands.broad, vWakeRelB), ws: any = bandSample(wakeBands.strut, vWakeRelS);
        const wakeTilt = vec3(wb.y.add(ws.y).negate(), float(0), wb.z.add(ws.z).negate());
```

and in `tilt`: `const tilt = wakeTilt.add(vec3(ds.x.negate(), float(0), ds.y.negate())).add(vec3(rain.x.negate(), float(0), rain.y.negate()));` (physical slopes: no `wake.level` factor). Keep `wakeSample(xz)` for the foam (`.z`) where the foam colour uses it.

4. The fine tile mesh (Medium / High only), after the group in the markup:

```svelte
{#if fineOn}
    <T.Mesh bind:ref={fineMesh} geometry={fineGeometry} {material} receiveShadow />
{/if}
```

with, in the script:

```ts
    const fineGeometry = fineTileGeometry(FINE_SIZE, FINE_SPACING);
    let fineMesh = $state<Mesh | undefined>(undefined);
    const fineOn = $derived($renderQuality !== 'low');                 // Medium / High: the strut band exists
```

and in the `useTask` after the group follows the target:

```ts
        if (fineMesh && target && fineOn) {
            const fx = snapTile(target.position.x, FINE_SPACING), fz = snapTile(target.position.z, FINE_SPACING);
            fineMesh.position.set(fx, 0, fz);
            wakeBands.fineBox.value.set(fx, fz, FINE_SIZE / 2);
            for (const slot of [wakeBands.broad, wakeBands.strut]) slot.fine.value.set(offsetF32(fx, slot.originF64[0]), offsetF32(fz, slot.originF64[1]));
        } else {
            wakeBands.fineBox.value.z = -1;
        }
```

Import `renderQuality` next to `qualitySettings` (same module, `$lib/sim/stores/renderQuality`). Dispose `fineGeometry` in `onDestroy`. Imports: `attribute`, `varying`, `select` from `three/tsl`; `BufferAttribute`, `type Mesh` from `three`; `wakeBands`, `bandSample` from waterHooks; `fineTileGeometry`, `FINE_SIZE`, `FINE_SPACING`, `snapTile` from `wake/fineTile`; `offsetF32` from `wake/forcing`.

- [ ] **Step 6: Run tests, autofixer, suite**

Run: `npx vitest run src/lib/sim/effects/wake/ src/lib/sim/stores/ && npx vitest run 2>&1 | tail -4`
Expected: PASS, full suite green. Svelte autofixer on `Water.svelte`, `ViewerToolbar.svelte`, `+page.svelte`, `WaterEffects.svelte` until no issues; svelte-check at the 7 known errors.

- [ ] **Step 7: Visual smoke check** (restart the dev server first)

Shoot ×1 cruise with the close strut view (`steps-fclose.cjs`) and a view from astern: the surface near the struts shows the V and the foil trough; press E (`page.keyboard.press('KeyE')`) and shoot again: the heights vanish, the slopes remain; no console errors; no seam or z-fighting at the fine tile's edge; the frame time within the budget (Task 8 measures precisely).

- [ ] **Step 8: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/wake/fineTile.ts src/lib/sim/effects/wake/fineTile.test.ts src/lib/sim/components/Water.svelte src/lib/sim/stores/viewerOptions.ts src/lib/sim/stores/viewerOptions.test.ts src/lib/sim/components/hud/ViewerToolbar.svelte src/routes/viewer/+page.svelte src/lib/sim/components/WaterEffects.svelte
git commit -m "spectral wake: the water displaced by the wake (broad band everywhere, strut band on a snapped 8 cm fine tile with a skirt), its slopes in the normals, the exact-surface toggle (E)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 7: The spray on sea + wake

**Files:**
- Modify: `src/lib/sim/effects/fluid/p4a/wgsl.ts` (`WAVE_FN_SRC`: + the wake; finalize binds the η buffers)
- Modify: `src/lib/sim/effects/fluid/p4a/sim.ts` (uniforms 96 → 104 floats: two band slots; bindings 8, 9; `setWakeHeights`; `waveBound` margin)
- Modify: `src/lib/sim/effects/fluid/fluid.ts` (`FluidSim.wakeHeights` input → `setWakeHeights`)
- Modify: `src/lib/sim/components/WaterEffects.svelte` (pass the bands' η buffers and origins; the emitters' height adds `spectral.heightNear`)
- Test: `src/lib/sim/effects/fluid/p4a/calibrate.test.ts` (waveBound margin), `src/lib/sim/effects/fluid/fluid.test.ts` (`wakeSlots` packing)

**Interfaces:**
- Consumes: `GpuBand.etaBuffer`, `wakeBands.*.originF64`, `SpectralWake.heightNear` (Task 5).
- Produces: `WAKE_BOUND = 0.5`; `waveBound(sea, nPrev, nCur, wakeOn = false)` (+ WAKE_BOUND when on); `wakeSlots(bands: { ox: number; oz: number; dx: number; n: number }[], anchor: { x: number; z: number }): Float32Array` (8 floats: per slot relX, relZ, dx, n — the band origin relative to the fluid anchor, n = 0 when absent); `P4ASim.setWakeHeights(buffers: (GPUBuffer | null)[], slots: Float32Array)`; `FluidSim.wakeHeights: { buffers: unknown[]; bands: { ox; oz; dx; n }[] } | null`.

- [ ] **Step 1: Write the failing tests**

In `calibrate.test.ts` (next to the existing `waveBound` test):

```ts
    it('adds the wake margin when the wake displaces the surface', () => {
        const sea = new Float32Array(128 * 2 * 4);
        sea[0] = 0.3;                                            // one live component, amplitude 0.3
        expect(waveBound(sea, 1, 0)).toBeCloseTo(0.3, 6);
        expect(waveBound(sea, 1, 0, true)).toBeCloseTo(0.3 + WAKE_BOUND, 6);
    });
```

In `fluid.test.ts`:

```ts
describe('wakeSlots', () => {
    it("packs each band's origin relative to the fluid anchor, n = 0 for a missing band", () => {
        const s = wakeSlots([{ ox: 100010, oz: 99990, dx: 1, n: 256 }], { x: 100000, z: 100000 });
        expect([...s]).toEqual([10, -10, 1, 256, 0, 0, 0, 0]);
    });
});
```

(Import `WAKE_BOUND` from `./sim` and `wakeSlots` from `./fluid`; `sea[4·i]` is slot i's amplitude, as the existing `waveBound` test uses it.)

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/sim/effects/fluid/`
Expected: FAIL — `WAKE_BOUND` / `wakeSlots` not exported.

- [ ] **Step 3: Implement**

`sim.ts`:
- `export const WAKE_BOUND = 0.5;` and `waveBound(sea, nPrev, nCur, wakeOn = false)` returns the existing bound `+ (wakeOn ? WAKE_BOUND : 0)`.
- The uniform buffer grows from 96 to 104 floats: after `wake1` add `wakeB0: vec4f` and `wakeB1: vec4f` (relX, relZ, dx, n) in the WGSL `Params` struct (wgsl.ts prelude) and at offsets 96–103 in the `Float32Array`.
- `setWakeHeights(buffers, slots)`: stores the two `GPUBuffer`s (a 4-byte dummy buffer created once when null) and `slots`; rebuilds the finalize bind group when a buffer identity changes (as `setWake` does).
- The finalize bind group adds bindings 8 and 9 (`var<storage, read> wakeEtaB : array<f32>` and `wakeEtaS`).
- `step()` passes `wakeOn = slots[3] > 0 || slots[7] > 0` to `waveBound` when it writes `wave1.w`.

`wgsl.ts` — after `waterHeight` in `WAVE_FN_SRC`, add and use:

```wgsl
fn wakeEta(buf: ptr<storage, array<f32>, read>, slot: vec4f, pRel: vec3f) -> f32 {
  let n = slot.w;
  if (n < 1.0) { return 0.0; }
  let c = (pRel.xz - slot.xy) / slot.z;
  if (c.x < 0.0 || c.y < 0.0 || c.x > n - 2.0 || c.y > n - 2.0) { return 0.0; }
  let c0 = floor(c); let t = c - c0;
  let i = u32(c0.y) * u32(n) + u32(c0.x);
  let a = (*buf)[i]; let b = (*buf)[i + 1u];
  let d = (*buf)[i + u32(n)]; let e = (*buf)[i + u32(n) + 1u];
  return mix(mix(a, b, t.x), mix(d, e, t.x), t.y);
}
```

WGSL does not allow a `ptr<storage>` parameter to a module-scope buffer in every implementation; if the compiler rejects it, write two functions `wakeEtaB(slot, pRel)` / `wakeEtaS(slot, pRel)` reading `wakeEtaB` / `wakeEtaS` directly (same body). In finalize: `seaY = waterHeight(p) + wakeEtaB(P.wakeB0, p) + wakeEtaS(P.wakeB1, p);`.

`fluid.ts`:

```ts
/** The wake bands' origins relative to the fluid's anchor (the WGSL wakeB0 / wakeB1). */
export function wakeSlots(bands: readonly { ox: number; oz: number; dx: number; n: number }[], anchor: { x: number; z: number }): Float32Array {
    const out = new Float32Array(8);
    bands.slice(0, 2).forEach((b, i) => out.set([Math.fround(b.ox - anchor.x), Math.fround(b.oz - anchor.z), b.dx, b.n], 4 * i));
    return out;
}
```

and in `FluidSim.step`, when `this.wakeHeights` is set: resolve each buffer's `GPUBuffer` via `backend.get(buf.value)?.buffer ?? null` (as the deposits do) and call `this.sim.setWakeHeights(buffers, wakeSlots(this.wakeHeights.bands, this.anchor))`; when null, `setWakeHeights([null, null], new Float32Array(8))`.

`WaterEffects.svelte` (in `runSpray`, before `fluid.step`):

```ts
        fluid.wakeHeights = spectral?.ready && get(viewerOptions).exactSurface === false
            ? { buffers: spectral.bands.map((b) => b.etaBuffer), bands: spectral.bands.map((b, i) => ({ ox: (i === 0 ? wakeBands.broad : wakeBands.strut).originF64[0], oz: (i === 0 ? wakeBands.broad : wakeBands.strut).originF64[1], dx: b.spec.dx, n: b.spec.n })) }
            : null;
```

and the emitters' height (in `runEmitters`): `(x, z) => waterHeight(seaNow, x, z, simT, cx, cz) + (heightOn ? spectral?.heightNear(x, z) ?? 0 : 0)` where `heightOn = !get(viewerOptions).exactSurface`.

- [ ] **Step 4: Run tests, autofixer, suite**

Run: `npx vitest run 2>&1 | tail -4`
Expected: full suite green. Autofixer on `WaterEffects.svelte`; svelte-check at the 7 known errors.

- [ ] **Step 5: Visual check** (restart the dev server)

Close strut view at ×1 and ×10: the sheet still starts at the water (now the displaced surface), drops land on the displaced surface (no drops vanishing above it or sinking visibly into it); with E pressed, the spray lands on the plain sea.

- [ ] **Step 6: Commit**

```bash
test "$(git branch --show-current)" = beauty
git add src/lib/sim/effects/fluid/p4a/wgsl.ts src/lib/sim/effects/fluid/p4a/sim.ts src/lib/sim/effects/fluid/p4a/calibrate.test.ts src/lib/sim/effects/fluid/fluid.ts src/lib/sim/effects/fluid/fluid.test.ts src/lib/sim/components/WaterEffects.svelte
git commit -m "spectral wake: the spray lands on sea + wake (the bands' η buffers in the P4A finalize, the amplitude bound's wake margin) and the struts' contact adds the wake height read back at them" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

### Task 8: Profiling, performance, README, acceptance

**Files:**
- Modify: `src/routes/viewer/+page.svelte` (`trackTimestamp` under `?wakeprof`)
- Modify: `src/lib/sim/components/WaterEffects.svelte` (log compute GPU ms each second under `?wakeprof`)
- Modify: `README.md` (the surface sentence, the wake paragraph)

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: `?wakeprof`**

In `+page.svelte`, create the renderer with `trackTimestamp: new URLSearchParams(location.search).has('wakeprof')` added to its options. In `WaterEffects.svelte`, when that flag is set, once per second: `void gpu.resolveTimestampsAsync('compute').then(() => console.info('[wakeprof] compute', gpu.info.compute.timestamp?.toFixed(2), 'ms'))` (three's total TSL compute time: the wake bands + the foam grid; the spray is raw WebGPU and not included).

- [ ] **Step 2: Measure** (restart the dev server)

With the screenshot harness (`steps-fclose.cjs`, `BOOST=1` and `BOOST=10`, High quality), record `avgFrameMs` with the foam & wake level 1 and with it at 0 (the A/B), and the `[wakeprof]` compute line, twice each, alternating. Budget: wake ≤ ≈ 1 ms (High), 0.4 ms (Medium), 0.2 ms (Low). If over budget, tune in this order, each a ledgered ruling with the measurement: the sponge every 6 steps instead of 3; the strut band's substep cap 4 → 2; High's strut band 512² at 4 cm → 256² at 6 cm (Medium's). Never change the physics constants to buy time.

- [ ] **Step 3: README**

Replace the sentence at README.md:67 ("… visual only: the simulator's surface is never displaced") with: "the spectral wake (a linear dispersive free-surface solver around the boat, forced by the simulator's per-panel lift, the struts' thickness and the hull's pressure) displaces the surface: sea + wake; the exact-surface toggle (E) shows the simulator's sea alone." Add one line crediting Poseidon's FFT (MIT).

- [ ] **Step 4: Acceptance shots** (restart the dev server)

×1 cruise from astern and from the side (the V behind each strut, the gentle foil trough, the Kelvin arms far behind on a calm lake), a take-off from rest (the hull-borne wake shrinking as the hull lifts), a turn, E on / off. Compare against the user's references (a narrow V behind the mast, a faint broad disturbance; the hull-borne tow boat's large wake). Frame time recorded.

- [ ] **Step 5: Final suite and commit**

Run: `npx vitest run 2>&1 | tail -4 && npx svelte-check --threshold error 2>&1 | tail -2`
Expected: all green; 7 known svelte-check errors.

```bash
test "$(git branch --show-current)" = beauty
git add src/routes/viewer/+page.svelte src/lib/sim/components/WaterEffects.svelte README.md
git commit -m "spectral wake: ?wakeprof (compute GPU time), README (sea + wake, the exact-surface toggle, Poseidon's FFT)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
