import { describe, expect, it } from 'vitest';
import { GREY, VORTEX_KIND, divergingColour, dropQuiet, fillColours, flowSegments, frameMaxGamma, nextRange, type KindSegments } from './vortices';
import { flowLattice as lattice, flowMessage } from './testing/viewFlow';

const { LATTICE, TRAILING, SHED } = VORTEX_KIND;
/** The strength of the line from `a` to `b` (x, y), whichever way it is stored; NaN when it is not there. */
function strength(k: KindSegments, a: number[], b: number[]): number {
    const found: number[] = [];
    for (let i = 0; i < k.count; i++) {
        const p = Array.from(k.positions.slice(6 * i, 6 * i + 6));
        const is = (q: number[], r: number[]) => p[0] === q[0] && p[1] === q[1] && p[3] === r[0] && p[4] === r[1];
        if (is(a, b)) found.push(k.gamma[i]);
        else if (is(b, a)) found.push(-k.gamma[i]);
    }
    return found.length === 1 ? found[0] : NaN;
}

describe('flowSegments: the net strength of each line', () => {
    const kinds = flowSegments(lattice, flowMessage([5, 7, 2, 3, 4], [[7, 3, 4], [6, 3, 1]]))!;
    it('a line of the lattice is there one time, with the difference of its two rings', () => {
        expect(kinds[LATTICE].count).toBe(4 * 5 - 4);                       // four lines in common in part a
        expect(strength(kinds[LATTICE], [0, 0], [0, 1])).toBe(5);           // the leading edge
        expect(strength(kinds[LATTICE], [-1, 0], [-1, 1])).toBe(7 - 5);
        expect(strength(kinds[LATTICE], [0, 1], [-1, 1])).toBe(5 - 2);
        expect(strength(kinds[LATTICE], [0, 10], [0, 11])).toBe(4);
    });
    it('a line joins the trailing edge and the wake, whose first line has the change of the last step', () => {
        const apart = flowMessage([5, 7, 2, 3, 4], [[6.5, 3, 4]]);
        (apart.wake_nodes as number[])[3] = -2.5;                           // node 1 of row 0: a junction
        const late = flowSegments(lattice, apart)!;
        expect(strength(late[LATTICE], [-2, 0], [-2, 1])).toBeCloseTo(0);
        expect(strength(late[SHED], [-2, 0], [-2.5, 1])).toBeCloseTo(6.5 - 7);
        expect(strength(late[TRAILING], [-2, 1], [-2.5, 1])).toBe(7 - 3);
        expect(strength(late[TRAILING], [-2, 0], [-2, 0])).toBe(-7);
        expect(strength(late[TRAILING], [-1, 11], [-1, 11])).toBe(4);
    });
    it('the wake along the flow: the difference of two strips, and the whole strength at the ends of a part', () => {
        expect(kinds[TRAILING].count).toBe(3 * 5);
        expect(strength(kinds[TRAILING], [-2, 0], [-3, 0])).toBe(-7);
        expect(strength(kinds[TRAILING], [-2, 1], [-3, 1])).toBe(7 - 3);
        expect(strength(kinds[TRAILING], [-2, 2], [-3, 2])).toBe(3);
        expect(strength(kinds[TRAILING], [-1, 10], [-2, 10])).toBe(-4);     // part b has no line in common with a
        expect(strength(kinds[TRAILING], [-3, 0], [-4, 0])).toBe(-6);
    });
    it('the wake across the flow: the difference of two rows, and the whole strength at its end', () => {
        expect(kinds[SHED].count).toBe(3 * 3);
        expect(strength(kinds[SHED], [-3, 0], [-3, 1])).toBe(6 - 7);
        expect(strength(kinds[SHED], [-3, 1], [-3, 2])).toBe(0);
        expect(strength(kinds[SHED], [-4, 0], [-4, 1])).toBe(-6);
    });
    it('with no wake, only the lattice', () => {
        const still = flowSegments(lattice, flowMessage([5, 7, 2, 3, 4], []))!;
        expect(still.map((k) => k.count)).toEqual([16, 0, 0]);
        expect(strength(still[LATTICE], [-2, 0], [-2, 1])).toBe(-7);
    });
    it('with no rings (the straight wake), no line', () => {
        const none = { ...flowMessage([], []), ring_corners: [] };
        expect(flowSegments(lattice, none)!.map((k) => k.count)).toEqual([0, 0, 0]);
    });
    it('null for a message that does not fit the lattice', () => {
        const m = flowMessage([5, 7, 2, 3, 4], [[7, 3, 4]]);
        expect(flowSegments(lattice, { ...m, ring_gamma: [1] })).toBeNull();
        expect(flowSegments(lattice, { ...m, wake_gamma: [1, 2] })).toBeNull();
        expect(flowSegments(lattice, { ...m, wake_nodes: [] })).toBeNull();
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
        expect(frameMaxGamma(flowSegments(lattice, flowMessage([1, 1, 1, 1, 1], [[1, -9, 1]]))!)).toBe(10);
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

describe('dropQuiet', () => {
    it('a line of the wake under 1e-3 × the range is not drawn; the lattice stays', () => {
        const kinds = flowSegments(lattice, flowMessage([0, 2, 0, 2, 2], [[2, 2, 2], [2, 2.01, 2]]))!;
        const lines = kinds[LATTICE].count;
        const [bound, trailing, shed] = dropQuiet(kinds, 2);
        expect(bound.count).toBe(lines);
        expect(strength(trailing, [-2, 1], [-3, 1])).toBeNaN();             // 0: two equal strips
        expect(strength(trailing, [-3, 1], [-4, 1])).toBeCloseTo(-0.01);
        expect(strength(shed, [-3, 0], [-3, 1])).toBeNaN();
        expect(strength(shed, [-3, 1], [-3, 2])).toBeCloseTo(0.01);
        expect(shed.count).toBe(1 + 3);
    });
});
