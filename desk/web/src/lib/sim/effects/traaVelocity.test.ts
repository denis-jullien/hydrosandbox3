import { describe, expect, it } from 'vitest';
import { PerspectiveCamera, Texture } from 'three';
import { texture, velocity } from 'three/tsl';
import { traa } from 'three/examples/jsm/tsl/display/TRAANode.js';
import { createTraaVelocity } from './traaVelocity';

type Velocity = { projectionMatrix: import('three').Matrix4 | null; setProjectionMatrix(m: import('three').Matrix4 | null): void };
const v = velocity as unknown as Velocity;

function camera(): PerspectiveCamera {
    const c = new PerspectiveCamera(55, 2, 0.1, 200000);
    c.updateProjectionMatrix();
    return c;
}
/** A TRAA node as the pipeline builds it, its velocity input set as its setup would. */
function traaNode(cam: PerspectiveCamera) {
    const t = new Texture();
    const n = traa(texture(t) as never, texture(t) as never, velocity as never, cam) as never as {
        _velocityNode: unknown; setViewOffset(w: number, h: number): void; clearViewOffset(): void;
    };
    n._velocityNode = velocity;
    return n;
}

// three's VelocityNode bakes, when a material compiles, the projection it holds at that moment: the
// camera's (jittered by TRAA) while none is set. Every material compiled for the velocity output must
// read one unjittered projection, kept current.
describe("TRAA's velocity projection", () => {
    it('is set, unjittered, before the pipeline renders: materials compiled in the frame TRAA is built bake it', () => {
        const cam = camera();
        const tv = createTraaVelocity();
        v.setProjectionMatrix(null);
        tv.beforeRender(cam);
        expect(v.projectionMatrix).not.toBeNull();
        expect(v.projectionMatrix!.equals(cam.projectionMatrix)).toBe(true);
    });
    it('is one matrix object for every TRAA node (a rebuilt TRAA keeps it current for shaders compiled under the last)', () => {
        const cam = camera();
        const tv = createTraaVelocity();
        const a = traaNode(cam), b = traaNode(cam);
        tv.adopt(a);
        tv.adopt(b);
        tv.beforeRender(cam);
        const shared = v.projectionMatrix;
        a.setViewOffset(400, 200);
        expect(v.projectionMatrix).toBe(shared);
        expect(cam.projectionMatrix.equals(shared!)).toBe(false);          // the camera jittered, the velocity's not
        a.clearViewOffset();
        b.setViewOffset(400, 200);
        expect(v.projectionMatrix).toBe(shared);
        b.clearViewOffset();
        expect(shared!.equals(cam.projectionMatrix)).toBe(true);
    });
});
