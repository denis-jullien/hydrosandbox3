import { describe, expect, it } from 'vitest';
import { PerspectiveCamera } from 'three';
import { FluidSim } from './fluid';
import { FluidSurface } from './surface';

describe('FluidSurface (review fix: the camera of this frame)', () => {
    it('syncs the camera it was handed even when nothing refreshed its world matrix', () => {
        const sim = new FluidSim(64);
        sim.anchor.set(96, 0, -64);
        const s = new FluidSurface(sim, () => ({ direct: null, indirect: null }));
        const cam = new PerspectiveCamera(50, 1, 0.1, 100);
        cam.updateMatrixWorld(true);
        cam.position.set(100, 2, -60);                      // moved (camera rig), not refreshed
        s.syncCamera(cam, 950);
        expect(s.u.camPos.value.toArray()).toEqual([100, 2, -60]);
        expect(s.u.camRel.value.toArray()).toEqual([4, 2, 4]);
        expect(s.u.camWorld.value.elements[12]).toBe(100);
    });
});
