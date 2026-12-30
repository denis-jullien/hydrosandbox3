import { describe, expect, it, vi } from 'vitest';
import { G, SPONGE_BETA_STRUT, spongeBetaPerFrame } from './params';
import { Matrix4 } from 'three';
import { GpuBand, MEDIUM_STRUT, bandOrigin, bandsFor, modeAt, modeTable, sigmaFloor, smoothForward, substepsFor, bandSchedule, SpongeClock, SPONGE_FRAMES } from './band';
import { FFT } from './fft';

const WG16 = { workgroupStorage: 16384, workgroupFFT: true };

describe('the strut box astern (the High strut band on a 16 KB device: 1024² at 2 cm)', () => {
    it('keeps ≥ 13 m of box behind the boat at cruise (nothing outruns the boat)', () => {
        const s = bandsFor('high', WG16)[1], L = s.n * s.dx;
        const [ox] = bandOrigin(0, 0, 1, 0, s);         // heading +x: the box's aft edge at ox
        expect(-ox - L * 0.1).toBeGreaterThan(13);       // minus the sponge ring
    });
});

describe('substeps', () => {
    it('⌈U·dt/(σ/2)⌉ within 1…4', () => {
        expect(substepsFor(0, 1 / 60, 0.06)).toBe(1);
        expect(substepsFor(10, 1 / 60, 1)).toBe(1);
        expect(substepsFor(10, 1 / 60, 0.1)).toBe(4);
        expect(substepsFor(3, 1 / 60, 0.06)).toBe(2);
    });
    it('the substep length is 3 cm or half the cell, not the forcing floor (a 2 cm band at 1.2 m/s: 1)', () => {
        expect(substepsFor(1.2, 1 / 60, 0.02)).toBe(1);
        expect(substepsFor(6, 1 / 60, 0.02)).toBe(4);
        expect(substepsFor(6, 1 / 60, 1)).toBe(1);
    });
});

describe('band origin', () => {
    it("the broad band puts the boat a quarter of the box from its forward edge", () => {
        const [ox, oz] = bandOrigin(1000, 2000, 1, 0, bandsFor('low', WG16)[0]);
        // L = 256: centre 64 m astern of the boat (−x), origin = centre − 128.
        expect(ox).toBeCloseTo(1000 - 64 - 128);
        expect(oz).toBeCloseTo(2000 - 128);
    });
    it('the strut band centres the boat at rest (forward 0), a quarter from its forward edge at cruise', () => {
        const spec = bandsFor('high', WG16)[1], L = spec.n * spec.dx;
        expect(bandOrigin(50, 0, 0, 0, spec)[0]).toBeCloseTo(50 - L / 2);
        expect(bandOrigin(50, 0, 1, 0, spec)[0]).toBeCloseTo(50 - L / 4 - L / 2);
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
    it('capillarity: ω² = K·(g + σk²/ρ)', () => {
        const t = modeTable(64, 0.02, Infinity), i = (32 + 10) + 32 * 64, k = (10 * 2 * Math.PI) / 1.28;
        expect(t[4 * i + 3] ** 2).toBeCloseTo(k * (9.81 + (0.072 * k * k) / 1000), 2);
    });
    it('finite depth: K = k·tanh(k·d)', () => {
        const t = modeTable(8, 1, 2), i = (8 / 2 + 1) + (8 / 2) * 8, k = (2 * Math.PI) / 8;
        expect(t[4 * i + 2]).toBeCloseTo(k * Math.tanh(2 * k), 5);
    });
});

describe('GpuBand frame kernels (the benchmark times what step runs)', () => {
    it('step computes exactly frameKernels(f), and remembers the frame', () => {
        const band = new GpuBand({ n: 16, dx: 0.1, split: 'strut', ahead: 0.25 }, new FFT(16, 1));
        const f = { dt: 1 / 60, substeps: 3, shift: [0, 0] as [number, number], velocity: [6, 0] as [number, number], elements: new Float32Array(8 * 96), count: 0, depth: Infinity, hull: null, splash: false };
        // 3 substeps, the sponge once per frame: one call computes the frame's whole list.
        const seen: any[] = [];
        band.step({ compute: (l: any) => seen.push(l) } as any, f);
        expect(seen).toHaveLength(1);
        expect(seen[0]).toEqual(band.frameKernels(f));
        expect(band.lastFrame).toBe(f);
    });
});

describe('GpuBand dispose (final review minor)', () => {
    it('disposes its FFT kernels with its own', () => {
        const kernels = Array.from({ length: 4 }, () => ({ dispose: vi.fn() }));
        let next = 0;
        const fft = { N: 16, lanes: 1, needsScratch: false, build: () => [kernels[next++], kernels[next++]], selfTest: async () => true };
        const band = new GpuBand({ n: 16, dx: 0.1, split: 'strut', ahead: 0.25 }, fft as never);
        band.dispose();
        for (const k of kernels) expect(k.dispose).toHaveBeenCalledTimes(1);
    });
});

describe('bands per quality and device (Medium and High 1024² at 2 cm; 2048² a panel choice with 32 KB)', () => {
    const wg32 = { workgroupStorage: 32768, workgroupFFT: true }, wg16 = { workgroupStorage: 16384, workgroupFFT: true };
    it('Low: the broad band only', () => {
        expect(bandsFor('low', wg32)).toEqual([{ n: 256, dx: 1, split: 'broad', ahead: 0.25 }]);
    });
    it("High: 1024² at 2 cm (the user's gate choice: 2048² looked the same for ≈ 3.8 ms more), with or without 32 KB (Review Focus 3)", () => {
        expect(bandsFor('high', wg32)[1]).toEqual({ n: 1024, dx: 0.02, split: 'strut', ahead: 0.25 });
        expect(bandsFor('high', wg16)[1]).toEqual({ n: 1024, dx: 0.02, split: 'strut', ahead: 0.25 });
        expect(bandsFor('high', wg32, 2048)[1]).toEqual({ n: 2048, dx: 0.02, split: 'strut', ahead: 0.25 });   // the panel's choice
    });
    it('Medium: MEDIUM_STRUT (1024² at 2 cm unless the gate drops it)', () => {
        expect(bandsFor('medium', wg16)[1]).toEqual(MEDIUM_STRUT);
    });
    it('the fallback FFT: the old sizes (High 512² at 4 cm, Medium 256² at 6 cm)', () => {
        const old = { workgroupStorage: 32768, workgroupFFT: false };
        expect(bandsFor('high', old)[1]).toEqual({ n: 512, dx: 0.04, split: 'strut', ahead: 0.25 });
        expect(bandsFor('medium', old)[1]).toEqual({ n: 256, dx: 0.06, split: 'strut', ahead: 0.25 });
    });
    it('a strut grid chosen in the Graphics panel overrides Medium and High (2048 only with 32 KB), not Low or the fallback', () => {
        expect(bandsFor('medium', wg32, 2048)[1]).toEqual({ n: 2048, dx: 0.02, split: 'strut', ahead: 0.25 });
        expect(bandsFor('high', wg32, 1024)[1]).toEqual({ n: 1024, dx: 0.02, split: 'strut', ahead: 0.25 });
        expect(bandsFor('high', wg16, 2048)[1]).toEqual({ n: 1024, dx: 0.02, split: 'strut', ahead: 0.25 });
        expect(bandsFor('low', wg32, 2048)).toHaveLength(1);
        expect(bandsFor('high', { workgroupStorage: 32768, workgroupFFT: false }, 2048)[1]).toEqual({ n: 512, dx: 0.04, split: 'strut', ahead: 0.25 });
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

describe('the band frame schedule (strut: 1 FFT a frame, +1 when its sponge is due; the exact path: 3, 4 hull-borne)', () => {
    const frame = (hull: boolean, splash: boolean, substeps = 4) => ({
        dt: 1 / 60, substeps, shift: [0.1, 0] as [number, number], velocity: [6, 0] as [number, number],
        elements: new Float32Array(8 * 96), count: 0, depth: Infinity, splash,
        hull: hull ? { data: new Float32Array(160 * 160 * 2), x0: 0, z0: 0, cell: 0.1, toMap: new Matrix4(), fromMap: new Matrix4(), originX: 0, originZ: 0 } : null,
    });
    const STRUT = { n: 16, dx: 0.02, split: 'strut' as const, ahead: 0.25 };
    const make = (exactOutput = false) => new GpuBand(STRUT, new FFT(16, exactOutput ? 2 : 1), { exactOutput }) as any;
    const ffts = (b: any, list: any[]) => { const s = new Set([...b.fftInv, ...b.fftFwd]); return list.filter((k) => s.has(k)).length / b.fftInv.length; };
    it('the strut band: its output from the sponge’s inverse transform (1 FFT), the way back every 2nd frame with both frames’ damping', () => {
        const b = make(), seen: any[][] = [], r = { compute: (l: any[]) => seen.push(l) } as any;
        b.step(r, frame(false, true, 4));
        b.step(r, frame(false, true, 3));
        expect(ffts(b, seen[0])).toBe(1);
        expect(seen[0]).toContain(b.k.outSpace);
        expect(seen[0]).not.toContain(b.k.mask);                 // the splash waits for the sponge (it accumulates)
        expect(ffts(b, seen[1])).toBe(2);
        expect(seen[1]).toContain(b.k.mask);
        expect(b.u.spongeBeta.value).toBeCloseTo(spongeBetaPerFrame(SPONGE_BETA_STRUT, 7), 9);
        for (const l of seen) expect(l.filter((k: any) => k === b.k.advance)).toHaveLength(1);
    });
    it('one lane carries it; an output with a second lane is refused on one', () => {
        expect(make().fbuf.value.itemSize).toBe(2);
        expect(make(true).fbuf.value.itemSize).toBe(4);
        expect(() => new GpuBand({ ...STRUT, split: 'broad' }, new FFT(16, 1))).toThrow('two lanes');
        expect(() => new GpuBand(STRUT, new FFT(16, 1), { exactOutput: true })).toThrow('two lanes');
    });
    it('hull-borne: + the pressure raster and its forward FFT (Review Focus 4)', () => {
        const b = make(), list = b.frameKernels(frame(true, false), { due: true, substeps: 4 });
        expect(ffts(b, list)).toBe(3);
        expect(list[0]).toBe(b.k.pressureRaster);
    });
    it('the exact path (exactOutput; the broad band always): 3 FFTs, the sponge every frame (no counter across frames)', () => {
        const b = make(true);
        for (let i = 0; i < 3; i++) {
            const l = b.frameKernels(frame(false, false, 1));
            expect(l).toContain(b.k.mask);
            expect(ffts(b, l)).toBe(3);
        }
    });
});

describe('the bands’ frame schedule', () => {
    it('the broad band: the exact path every frame (its fold breaks into foam)', () => {
        expect(bandSchedule('broad', false, true)).toEqual(['advance', 'fftInv', 'mask', 'fftFwd', 'unpack', 'packOut', 'fftInv', 'writeOut']);
        expect(bandSchedule('broad', false, false)).toEqual(['advance', 'fftInv', 'mask', 'fftFwd', 'unpack', 'packOut', 'fftInv', 'writeOut']);
    });
    it('the strut band: its output from the sponge’s inverse transform (no third FFT), the way back only when the sponge is due', () => {
        expect(bandSchedule('strut', false, false)).toEqual(['advance', 'fftInv', 'outSpace']);
        expect(bandSchedule('strut', false, true)).toEqual(['advance', 'fftInv', 'outSpace', 'mask', 'fftFwd', 'unpack']);
        expect(bandSchedule('strut', true, false)).toEqual(['pressureRaster', 'fftFwd', 'pressureStore', 'advance', 'fftInv', 'outSpace']);
    });
});

describe('SpongeClock', () => {
    it('due every SPONGE_FRAMES frames, its damping over every substep since the last', () => {
        expect(SPONGE_FRAMES).toBe(2);
        const c = new SpongeClock();
        expect(c.tick(2)).toEqual({ due: false, substeps: 0 });
        expect(c.tick(3)).toEqual({ due: true, substeps: 5 });
        expect(c.tick(1)).toEqual({ due: false, substeps: 0 });
        expect(c.tick(1)).toEqual({ due: true, substeps: 2 });
    });
});
