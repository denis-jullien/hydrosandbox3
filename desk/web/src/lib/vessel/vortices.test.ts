import { describe, expect, it } from 'vitest';
import { GREY, VORTEX_KIND, divergingColour, dropQuietMemory, fillColours, frameMaxGamma, nextRange, segmentsByKind, type VortexMessage } from './vortices';

// /fcs/vortices (fcs_interfaces/VortexSegments) → per-kind line segments in base_link_fsd (the layer is
// parented to that link: no axis handled here), Γ summed over coincident segments unless raw.
const msg = (segs: [number[], number[], number, number][]): VortexMessage => ({
    starts_xyz: new Float32Array(segs.flatMap((s) => s[0])),
    ends_xyz: new Float32Array(segs.flatMap((s) => s[1])),
    gamma: new Float32Array(segs.map((s) => s[2])),
    kinds: new Uint8Array(segs.map((s) => s[3])),
    panels: new Int32Array(segs.map(() => -1)),
    leg_length: 1.82,
});
const { BOUND, JOINT, TRAILING_LEG, BUFFER_SHED } = VORTEX_KIND;

describe('segmentsByKind', () => {
    it('splits the segments by kind, positions as published (body FSD), unknown kinds dropped', () => {
        const g = segmentsByKind(msg([[[0, 0, 0], [0, 1, 0], 2, BOUND], [[0, 1, 0], [-0.1, 1, 0], 2, JOINT], [[1, 1, 1], [2, 2, 2], 9, 7]]), { raw: true });
        expect(g).toHaveLength(5);
        expect(g[BOUND].count).toBe(1);
        expect([...g[BOUND].positions.slice(0, 6)]).toEqual([0, 0, 0, 0, 1, 0]);
        expect(g[BOUND].gamma[0]).toBe(2);
        expect(g[JOINT].count).toBe(1);
        expect(g[TRAILING_LEG].count + g[3].count + g[BUFFER_SHED].count).toBe(0);
    });
    it('reads only whole segments when the arrays disagree', () => {
        const m = msg([[[0, 0, 0], [0, 1, 0], 2, BOUND], [[0, 1, 0], [0, 2, 0], 3, BOUND]]);
        m.gamma = new Float32Array([2]);
        expect(segmentsByKind(m, { raw: true })[BOUND].count).toBe(1);
    });
});

// Neighbouring horseshoes share their legs exactly (the sim publishes per horseshoe on purpose): the net
// strength is their signed sum, reversed endpoints counting −Γ.
describe('coincident segments summed (not raw)', () => {
    it('same direction adds, reversed subtracts; raw keeps every horseshoe', () => {
        const legs = msg([
            [[0, 1, 0], [-1, 1, 0], 3, TRAILING_LEG],
            [[0, 1, 0], [-1, 1, 0], 1, TRAILING_LEG],
            [[-1, 2, 0], [0, 2, 0], 3, TRAILING_LEG],                  // reversed …
            [[0, 2, 0], [-1, 2, 0], 1, TRAILING_LEG],                  // … against this one
        ]);
        const net = segmentsByKind(legs, { raw: false })[TRAILING_LEG];
        expect(net.count).toBe(2);
        const byY = (y: number) => {
            for (let i = 0; i < net.count; i++) if (Math.abs(net.positions[i * 6 + 1] - y) < 1e-9) {
                const forward = net.positions[i * 6] === 0;           // oriented 0 → −1 in x
                return forward ? net.gamma[i] : -net.gamma[i];
            }
            return NaN;
        };
        expect(byY(1)).toBeCloseTo(4);
        expect(byY(2)).toBeCloseTo(-2);
        expect(segmentsByKind(legs, { raw: true })[TRAILING_LEG].count).toBe(4);
    });
    it('endpoints within the snap (1e-6 m) coincide; further apart they do not', () => {
        const near = msg([[[0, 1, 0], [-1, 1, 0], 3, JOINT], [[4e-7, 1, 0], [-1, 1, -3e-7], -1, JOINT]]);
        expect(segmentsByKind(near, { raw: false })[JOINT].count).toBe(1);
        const far = msg([[[0, 1, 0], [-1, 1, 0], 3, JOINT], [[1e-4, 1, 0], [-1, 1, 0], -1, JOINT]]);
        expect(segmentsByKind(far, { raw: false })[JOINT].count).toBe(2);
    });
    it('only within a kind (a joint and a leg sharing endpoints stay apart)', () => {
        const m = msg([[[0, 1, 0], [-1, 1, 0], 3, JOINT], [[0, 1, 0], [-1, 1, 0], 3, TRAILING_LEG]]);
        const g = segmentsByKind(m, { raw: false });
        expect([g[JOINT].count, g[TRAILING_LEG].count]).toEqual([1, 1]);
    });
});

describe('Γ colour (blue → grey → red, symmetric about 0)', () => {
    it('0 grey, +range red, −range blue, clamped beyond, non-finite grey', () => {
        expect(divergingColour(0, 2)).toEqual(GREY);
        const red = divergingColour(2, 2), blue = divergingColour(-2, 2);
        expect(red[0]).toBeGreaterThan(red[2]);
        expect(blue[2]).toBeGreaterThan(blue[0]);
        expect(divergingColour(50, 2)).toEqual(red);
        expect(divergingColour(Number.NaN, 2)).toEqual(GREY);
        const half = divergingColour(1, 2);
        expect(half[0]).toBeGreaterThan(GREY[0]);
        expect(half[0]).toBeLessThan(red[0]);
    });
    it('fills both ends of each segment with its colour', () => {
        const out = new Float32Array(12);
        fillColours(new Float32Array([2, -2]), 2, 2, out);
        expect([...out.slice(0, 3)]).toEqual([...out.slice(3, 6)]);
        expect([...out.slice(0, 3)].map((v) => +v.toFixed(5))).toEqual(divergingColour(2, 2).map((v) => +v.toFixed(5)));
    });
});

describe('colour range', () => {
    it("the frame's max |Γ| over every kind", () => {
        const g = segmentsByKind(msg([[[0, 0, 0], [0, 1, 0], 2, BOUND], [[0, 1, 0], [-1, 1, 0], -5, TRAILING_LEG]]), { raw: true });
        expect(frameMaxGamma(g)).toBe(5);
    });
    it('rises at once, falls back to a lower max over about 2 s, never below the frame', () => {
        expect(nextRange(1, 4, 0.05)).toBe(4);
        let r = 4;
        for (let t = 0; t < 2; t += 0.05) r = nextRange(r, 1, 0.05);
        expect(r).toBeGreaterThan(1);
        expect(r).toBeLessThan(1.2);
        expect(nextRange(4, 1, 0.05)).toBeGreaterThan(3.5);
    });
    it('never zero (an unloaded frame keeps a tiny range)', () => {
        expect(nextRange(0, 0, 0.05)).toBeGreaterThan(0);
    });
});

// Buffer mode: the memory rows (kinds 3–4) of neighbouring horseshoes cancel in steady flight (their signed
// sum ≈ 0); drawn, they hid the frozen system. Below 1e-3 × the colour range they are not drawn, so the
// memory shows only in transients and turns.
describe('quiet buffer memory', () => {
    const { BUFFER_TRAILING } = VORTEX_KIND;
    it('kind 3–4 segments under 1e-3 × range dropped; the frozen system (0–2) kept whatever its Γ', () => {
        const kinds = segmentsByKind(msg([
            [[0, 0, 0], [0, 1, 0], 2, BOUND],
            [[0, 1, 0], [-0.1, 1, 0], 1e-9, JOINT],
            [[-1, 0, 0], [-2, 0, 0], 1e-4, BUFFER_TRAILING],         // 5e-5 × range: memory that summed away
            [[-1, 1, 0], [-2, 1, 0], 0.5, BUFFER_TRAILING],          // a transient: kept
            [[-1, 0, 0], [-1, 1, 0], -1e-3, BUFFER_SHED],            // 5e-4 × range: dropped
            [[-2, 0, 0], [-2, 1, 0], -0.01, BUFFER_SHED],            // 5e-3 × range: kept
        ]), { raw: false });
        const q = dropQuietMemory(kinds, 2);
        expect(q[BOUND].count).toBe(1);
        expect(q[JOINT].count).toBe(1);
        expect(q[BUFFER_TRAILING].count).toBe(1);
        expect(q[BUFFER_TRAILING].gamma[0]).toBe(0.5);
        expect([...q[BUFFER_TRAILING].positions.slice(0, 6)]).toEqual([-1, 1, 0, -2, 1, 0]);
        expect(q[BUFFER_SHED].count).toBe(1);
        expect(q[BUFFER_SHED].gamma[0]).toBeCloseTo(-0.01, 7);
    });
    it('cancelling horseshoes: the summed row vanishes, raw keeps them (no sum, nothing dropped)', () => {
        const rows = msg([
            [[-1, 0, 0], [-1, 1, 0], 0.7, BUFFER_SHED],
            [[-1, 1, 0], [-1, 0, 0], 0.7, BUFFER_SHED],             // reversed, same Γ: −0.7
        ]);
        expect(dropQuietMemory(segmentsByKind(rows, { raw: false }), 0.7)[BUFFER_SHED].count).toBe(0);
        expect(segmentsByKind(rows, { raw: true })[BUFFER_SHED].count).toBe(2);
    });
});
