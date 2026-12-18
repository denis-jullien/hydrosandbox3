import { describe, expect, it } from 'vitest';
import { VORTEX_KIND, segmentsByKind, type VortexMessage } from './vortices';
import type { InterleavedBufferAttribute } from 'three';
import { VortexLines } from './vortexLines';

// The layer's GPU side: one fat-line batch per kind (WebGPU draws plain lines 1 px wide), written in
// place — buffers grown only when a frame has more segments than they hold.
const { BOUND, JOINT, TRAILING_LEG, BUFFER_TRAILING, BUFFER_SHED } = VORTEX_KIND;
const message = (perKind: number[]): VortexMessage => {
    const s: number[] = [], e: number[] = [], g: number[] = [], k: number[] = [];
    perKind.forEach((n, kind) => { for (let i = 0; i < n; i++) { s.push(i, kind, 0); e.push(i, kind, 1); g.push(kind + 1); k.push(kind); } });
    return { starts_xyz: new Float32Array(s), ends_xyz: new Float32Array(e), gamma: new Float32Array(g), kinds: new Uint8Array(k) };
};

describe('VortexLines', () => {
    it('a batch per kind: bound 3 px, joint 2 px solid; trailing and buffer 1 px semi-transparent', () => {
        const v = new VortexLines();
        expect(v.group.children).toHaveLength(5);
        expect([BOUND, JOINT, TRAILING_LEG, BUFFER_TRAILING, BUFFER_SHED].map((k) => v.material(k).linewidth)).toEqual([3, 2, 1, 1, 1]);
        expect(v.material(BOUND).transparent).toBe(false);
        expect(v.material(JOINT).transparent).toBe(false);
        for (const k of [TRAILING_LEG, BUFFER_TRAILING, BUFFER_SHED]) {
            expect(v.material(k).transparent).toBe(true);
            expect(v.material(k).opacity).toBeLessThan(1);
            expect(v.material(k).depthWrite).toBe(false);
        }
        v.dispose();
    });
    it("writes each kind's segments and colours in place, drawing only those", () => {
        const v = new VortexLines();
        v.update(segmentsByKind(message([2, 3, 0, 0, 0]), { raw: true }), 2);
        expect(v.count(BOUND)).toBe(2);
        expect(v.count(JOINT)).toBe(3);
        expect(v.count(TRAILING_LEG)).toBe(0);
        const start = v.geometry(JOINT).attributes.instanceStart;
        expect([start.getX(1), start.getY(1), start.getZ(1)]).toEqual([1, JOINT, 0]);
        const buffer = (start as InterleavedBufferAttribute).data;
        v.update(segmentsByKind(message([1, 2, 0, 0, 0]), { raw: true }), 2);
        expect((v.geometry(JOINT).attributes.instanceStart as InterleavedBufferAttribute).data).toBe(buffer);   // same buffer, rewritten
        expect(v.count(JOINT)).toBe(2);
        v.dispose();
    });
    it('grows a kind past its capacity, keeping the new frame whole', () => {
        const v = new VortexLines();
        v.update(segmentsByKind(message([0, 0, 5000, 0, 0]), { raw: true }), 3);
        expect(v.count(TRAILING_LEG)).toBe(5000);
        const end = v.geometry(TRAILING_LEG).attributes.instanceEnd;
        expect([end.getX(4999), end.getZ(4999)]).toEqual([4999, 1]);
        v.dispose();
    });
    it('dims its colours by the exposure (unlit lines under the takram sky washed out to white)', () => {
        const v = new VortexLines();
        v.setExposure(4);
        expect(v.material(BOUND).color.r).toBeCloseTo(0.25);
        v.dispose();
    });
});
