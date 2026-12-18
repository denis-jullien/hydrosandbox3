import { describe, expect, it } from 'vitest';
import { CULL_KH, SPONGE_BETA_BROAD, SPONGE_BETA_STRUT, SPONGE_RING, splitWeights, spongeBetaPerFrame, spongeMask, type BandElement } from './params';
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
            const mean = f.reduce((s, v) => s + v, 0) / n;
            for (let x = 0; x < n; x++) f[x] -= mean;             // a wave field has no mean (k = 0 is held at 0)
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

describe('sponge in the moving box (review: waves re-entered ahead at cruise speed)', () => {
    /** Energy left after a packet astern has been advected through the back ring (1D band). */
    const left = (n: number, dx: number, beta: number, U: number, k: number, w: number, substeps: number, frames: number) => {
        const b = new RefBand(n, 1, dx, { gamma0: 0, gammaHigh: 0 });
        const f = new Float64Array(n), x0 = 0.3 * n * dx;
        for (let x = 0; x < n; x++) { const r = x * dx - x0; f[x] = 0.01 * Math.exp(-(r * r) / (2 * w * w)) * Math.cos(k * r); }
        const mean = f.reduce((s, v) => s + v, 0) / n;
        for (let x = 0; x < n; x++) f[x] -= mean;
        b.fromEta(f);
        const e0 = b.energy(), none = b.forcing([]);
        let steps = 0;
        for (let frame = 0; frame < frames; frame++) {
            b.shift(U / 60, 0);
            for (let s = 0; s < substeps; s++) {
                b.step(none, 1 / (60 * substeps));
                if (++steps % 3 === 0) b.sponge(beta);
            }
        }
        return b.energy() / e0;
    };
    it('the strut band (Medium / High) absorbs what leaves astern at 15 m/s: < 1 % re-enters', () => {
        expect(left(256, 0.06, SPONGE_BETA_STRUT, 15, 30, 0.5, 4, 60)).toBeLessThan(0.01);
        expect(left(512, 0.04, SPONGE_BETA_STRUT, 15, 30, 0.5, 4, 90)).toBeLessThan(0.01);
    });
    it("the broad band absorbs what a turn's re-centring (25 m/s) pushes through its ring: < 1 %", () => {
        expect(left(256, 1, SPONGE_BETA_BROAD, 25, 1.5, 8, 1, 420)).toBeLessThan(0.01);
    });
});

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
