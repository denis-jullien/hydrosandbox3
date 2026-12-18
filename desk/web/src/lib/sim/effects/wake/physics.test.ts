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
    it('a towed point pressure: the caustic (outer 66 % of the cusp arm, Ai(0)/max Ai) at 19.47° ± 1.5°', () => {
        // Point-like (σ·k₀ = 0.3): the arms' amplitude peak sits inside the caustic at finite distance
        // (an Airy profile), and a wide source's peak narrows with its Froude number (Rabaud–Moisy);
        // the caustic itself is where the Airy envelope falls to Ai(0)/max Ai ≈ 0.66 on the outer side.
        const k0 = (2 * Math.PI) / LAMBDA;
        const b = new RefBand(N, N, DX, { gamma0: 0, gammaHigh: 0 });
        const rx = 0.88 * N * DX, zc = 0.5 * N * DX;
        const eta = tow(b, [{ rx, rz: zc, h: 0, sigma: 0.3 / k0, sP: 1000, sQ: 0 }], U10, 40, 0.05);
        const at = (x: number, z: number) => {
            const i = x / DX, k = z / DX, i0 = Math.floor(i), k0i = Math.floor(k), ti = i - i0, tk = k - k0i;
            const g = (a: number, c: number) => eta[a + c * N];
            return (g(i0, k0i) * (1 - ti) + g(i0 + 1, k0i) * ti) * (1 - tk) + (g(i0, k0i + 1) * (1 - ti) + g(i0 + 1, k0i + 1) * ti) * tk;
        };
        const caustics: number[] = [];
        for (const side of [1, -1]) {
            const th: number[] = [], env: number[] = [];
            for (let t = 5; t < 35; t += 0.1) {
                const a = (t * Math.PI) / 180;
                let s2 = 0, n = 0;
                for (let r = 30; r <= 40; r += 0.05, n++) s2 += at(rx - r * Math.cos(a), zc + side * r * Math.sin(a)) ** 2;
                th.push(t);
                env.push(Math.sqrt(s2 / n));
            }
            let ip = 0;
            for (let i = 1; i < env.length; i++) if (env[i] > env[ip]) ip = i;
            let j = ip;
            while (j < env.length - 1 && env[j] > 0.66 * env[ip]) j++;
            caustics.push(th[j - 1] + ((th[j] - th[j - 1]) * (env[j - 1] - 0.66 * env[ip])) / (env[j - 1] - env[j]));
        }
        for (const c of caustics) expect(Math.abs(c - 19.47)).toBeLessThan(1.5);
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
