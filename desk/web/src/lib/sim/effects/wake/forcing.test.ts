import { describe, expect, it } from 'vitest';
import { Matrix4, Vector3 } from 'three';
import { RHO, SIGMA_MIN } from './params';
import { hullElements, hullWet, liftElements, offsetF32, packElements, staleFade, stripsOfScene, strutElements, type WakeElement } from './forcing';

describe('hull elements (the hull load less its static part)', () => {
    it('puts each force at the sea surface at its point, with half its width, in the density of the bands', () => {
        const body = new Matrix4().makeTranslation(10, 2, 0).multiply(new Matrix4().makeBasis(new Vector3(1, 0, 0), new Vector3(0, 0, 1), new Vector3(0, -1, 0)));
        const out: WakeElement[] = [];
        hullElements({ lift: [500, -80], point: [1, 0.4, 2, 0.2, 0.4, 2], width: [0.3, 0.01] }, 0.5, 1025, body, out);
        expect(out[0]).toMatchObject({ x: 11, z: expect.closeTo(0.4, 9), h: 0, sigma: 0.15, s: expect.closeTo((250 * RHO) / 1025, 9), kind: 'P' });
        expect(out[1]).toMatchObject({ sigma: SIGMA_MIN, s: expect.closeTo((-40 * RHO) / 1025, 9) });   // the transom: below 0
    });
});

describe('lift elements (the strip forces of the solver)', () => {
    // Two strips, 0.2 m and 0.1 m wide: strip 0 on the fixed part of `foil` with a flap behind it,
    // strip 1 on a moving panel only.
    const ring = (y: number, w: number) => [0, y, 0, 0, y + w, 0, -0.1, y + w, 0, -0.1, y, 0];
    const mesh = (frame: string, strip: number[]) => ({ part: 'foil', kind: 'foil', frame, points: [], triangles: [], strip, ring: [] });
    const frame = (name: string, kind: string) => ({ name, kind, parent: '', pivot: [], axis: [], lower_rad: 0, upper_rad: 0, signal: '' });
    const strips = stripsOfScene({
        frames: [frame('body', 'body'), frame('flap', 'surface'), frame('panel', 'surface')],
        meshes: [mesh('body', [0, 0, -1]), mesh('flap', [0]), mesh('panel', [1])],
        lattice: { ring_corners: [...ring(0, 0.2), ...ring(0.2, 0.1)], ring_strip: [0, 1], ring_part: [0, 0], part_names: ['foil'], part_frames: ['body'], strip_points: [1, 0.1, 0.5, 1, 0.25, 0.5], strip_ends: [] },
    });
    // The body frame of the scene (x forward, y starboard, z down), level: forward → x, down → −y.
    const level = new Matrix4().makeBasis(new Vector3(1, 0, 0), new Vector3(0, 0, 1), new Vector3(0, -1, 0));
    const run = (force: number[], o: { body?: Matrix4; fade?: number; density?: number; sea?: number; frames?: (n: string) => Matrix4 | null } = {}) => {
        const out: WakeElement[] = [], body = o.body ?? level;
        liftElements(strips, force, o.fade ?? 1, o.density ?? RHO, body, o.frames ?? (() => body), () => o.sea ?? 0, out);
        return out;
    };
    const LIFT = [3, 0, -40, 0, 5, -10];          // N, body axes: 40 N and 10 N upward

    it('takes the frame of the part for a strip with a flap, and of the panel for a strip of a panel', () => {
        expect(strips.frames).toEqual(['body', 'panel']);
        expect([...strips.widths]).toEqual([expect.closeTo(0.2, 9), expect.closeTo(0.1, 9)]);
    });
    it('gives one element for each strip: its place, its depth, half its width, its upward force', () => {
        const [a, b] = run(LIFT);
        expect(a).toMatchObject({ x: 1, z: expect.closeTo(0.1, 9), h: expect.closeTo(0.5, 9), sigma: expect.closeTo(0.1, 9), s: expect.closeTo(40, 9), kind: 'P' });
        expect(b).toMatchObject({ s: expect.closeTo(10, 9), sigma: SIGMA_MIN });
        expect(a.s + b.s).toBeCloseTo(50, 9);       // all the vertical force of the strips
    });
    it('turns the force with the body: at 90° of roll the side force is the vertical one', () => {
        const rolled = new Matrix4().makeRotationX(Math.PI / 2).multiply(level);
        const up = -rolled.elements[5] * 5;
        expect(Math.abs(up)).toBeCloseTo(5, 9);
        expect(run(LIFT, { body: rolled, sea: 9 })[1].s).toBeCloseTo(-up, 9);
    });
    it('a frame that moves carries its strip', () => {
        const down = new Matrix4().makeTranslation(0, -0.3, 0).multiply(level);
        const [a, b] = run(LIFT, { frames: (n) => (n === 'panel' ? down : level) });
        expect([a.h, b.h]).toEqual([expect.closeTo(0.5, 9), expect.closeTo(0.8, 9)]);
    });
    it('the density of the run scales the load (the bands divide by RHO)', () => {
        expect(run(LIFT, { density: 1025 })[0].s).toBeCloseTo((40 * RHO) / 1025, 9);
    });
    it('stale forces fade the load', () => {
        expect(run(LIFT, { fade: 0.5 })[0].s).toBeCloseTo(20, 9);
        expect(staleFade(0.2)).toBe(1);
        expect(staleFade(0.75)).toBeCloseTo(0.5);
        expect(staleFade(2)).toBe(0);
    });
    it('no element for a strip above the sea, a frame that is missing, or forces of another craft', () => {
        expect(run(LIFT, { sea: -0.6 })).toHaveLength(0);
        expect(run(LIFT, { frames: (n) => (n === 'body' ? level : null) })).toHaveLength(1);
        expect(run([0, 0, -1])).toHaveLength(0);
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
    it('foilborne above the sea bound: dry without evaluating the sea (it cost ~5 ms a frame)', () => {
        let calls = 0;
        const sea = () => { calls++; return 0; };
        expect(hullWet(map, new Matrix4().makeTranslation(0, 0.3, 0), sea, 0.1)).toBe(false);
        expect(calls).toBe(0);
        expect(hullWet(map, new Matrix4().makeTranslation(0, 0.05, 0), () => 0.08, 0.1)).toBe(true);   // within the bound: checked
    });
});

describe('packing and precision', () => {
    it('packs elements relative to the origin: (rx, rz, h, σ) then (sP, sQ, 0, 0), shallowest first', () => {
        const out = new Float32Array(16);
        const n = packElements([{ x: 10, z: 20, h: 0.5, sigma: 0.1, s: 50, kind: 'P' }, { x: 11, z: 21, h: 0.2, sigma: 0.06, s: 0.01, kind: 'Q' }], 8, 19, out);
        expect(n).toBe(2);
        expect([...out.slice(0, 8)].map((v) => +v.toFixed(6))).toEqual([3, 2, 0.2, 0.06, 0, 0.01, 0, 0]);
        expect([...out.slice(8, 16)]).toEqual([2, 1, 0.5, expect.closeTo(0.1, 6), 50, 0, 0, 0]);
    });
    it('offsets are exact ~100 km out (f64 difference, one f32 rounding)', () => {
        const a = 100003.456789, b = 100000.123456;
        expect(Math.abs(offsetF32(a, b) - 3.333333)).toBeLessThan(1e-5);
        expect(Math.abs(Math.fround(a) - Math.fround(b) - 3.333333)).toBeGreaterThan(1e-3);   // the naive f32 difference
    });
});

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
