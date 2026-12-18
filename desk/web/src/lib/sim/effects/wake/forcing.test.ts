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
