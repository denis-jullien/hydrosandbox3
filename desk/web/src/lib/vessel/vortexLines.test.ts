import { describe, expect, it } from 'vitest';
import { VORTEX_KIND, type KindSegments } from './vortices';
import type { InterleavedBufferAttribute } from 'three';
import { VortexLines } from './vortexLines';

// The layer's GPU side: one fat-line batch per kind (WebGPU draws plain lines 1 px wide), written in
// place — buffers grown only when a frame has more segments than they hold.
const { LATTICE, TRAILING, SHED } = VORTEX_KIND;
const kinds = (counts: number[]): KindSegments[] => counts.map((count, kind) => ({
    count,
    positions: new Float32Array(Array.from({ length: count }, (_, i) => [i, kind, 0, i, kind, 1]).flat()),
    gamma: new Float32Array(count).fill(kind + 1),
}));

describe('VortexLines', () => {
    it('a batch per kind: the lattice 3 px solid; the wake 1 px semi-transparent', () => {
        const v = new VortexLines();
        expect(v.group.children).toHaveLength(3);
        expect([LATTICE, TRAILING, SHED].map((k) => v.material(k).linewidth)).toEqual([3, 1, 1]);
        expect(v.material(LATTICE).transparent).toBe(false);
        for (const k of [TRAILING, SHED]) {
            expect(v.material(k).transparent).toBe(true);
            expect(v.material(k).opacity).toBeLessThan(1);
            expect(v.material(k).depthWrite).toBe(false);
        }
        v.dispose();
    });
    it("writes each kind's segments and colours in place, drawing only those", () => {
        const v = new VortexLines();
        v.update(kinds([2, 3, 0]), 2);
        expect([LATTICE, TRAILING, SHED].map((k) => v.count(k))).toEqual([2, 3, 0]);
        const start = v.geometry(TRAILING).attributes.instanceStart;
        expect([start.getX(1), start.getY(1), start.getZ(1)]).toEqual([1, TRAILING, 0]);
        const buffer = (start as InterleavedBufferAttribute).data;
        v.update(kinds([1, 2, 0]), 2);
        expect((v.geometry(TRAILING).attributes.instanceStart as InterleavedBufferAttribute).data).toBe(buffer);   // same buffer, rewritten
        expect(v.count(TRAILING)).toBe(2);
        v.dispose();
    });
    it('grows a kind past its capacity, keeping the new frame whole', () => {
        const v = new VortexLines();
        v.update(kinds([0, 0, 50000]), 3);
        expect(v.count(SHED)).toBe(50000);
        const end = v.geometry(SHED).attributes.instanceEnd;
        expect([end.getX(49999), end.getZ(49999)]).toEqual([49999, 1]);
        v.dispose();
    });
    it('dims its colours by the exposure (unlit lines under the takram sky washed out to white)', () => {
        const v = new VortexLines();
        v.setExposure(4);
        expect(v.material(LATTICE).color.r).toBeCloseTo(0.25);
        v.dispose();
    });
});
