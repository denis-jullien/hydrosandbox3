import { describe, expect, it, vi } from 'vitest';
import { Vector3 } from 'three';
import { TrailField } from './trailField';
import { TRAIL_SPECS } from './params';
import { trail } from '$lib/sim/effects/waterHooks';

const renderer: any = { compute: vi.fn(), getArrayBufferAsync: async () => new ArrayBuffer(16), backend: { device: null } };
const frame = (x: number) => ({ dt: 1 / 60, boat: new Vector3(x, 0, 0), velocity: new Vector3(8, 0, 0), struts: [], hull: null, speed: 8 });

describe('TrailField (Review Focus 1)', () => {
    it("points the water's trail texture node at its texture, and a rebuilt field (quality change) at the new one", () => {
        const a = new TrailField(TRAIL_SPECS.medium);
        expect(trail.tex.value).toBe(a.texture);
        const b = new TrailField(TRAIL_SPECS.high);
        a.dispose();
        expect(trail.tex.value).toBe(b.texture);
        expect(trail.dx.value).toBe(0.075);                                // High: Medium's grid (the 2048² cost 2 ms)
        b.dispose();
    });
    it('steps with one compute call per frame and turns the layer on', () => {
        const f = new TrailField(TRAIL_SPECS.low);
        renderer.compute.mockClear();
        f.step(renderer, frame(0));
        expect(renderer.compute).toHaveBeenCalledTimes(1);
        expect(trail.on.value).toBe(1);
        f.dispose();
        expect(trail.on.value).toBe(0);
    });
});
