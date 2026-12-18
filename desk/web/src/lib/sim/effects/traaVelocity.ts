// TRAA's motion vectors: three's VelocityNode bakes, when a material compiles, the projection it holds
// at that moment — the camera's own, jittered, while TRAA has not handed it the unjittered one. It does
// that from its first setViewOffset, which a TRAA node built this frame only reaches after the scene
// pass: switching TRAA on (every material recompiles for the velocity output) or the materials of the
// first frames baked the jitter into their motion vectors, and TRAA then reprojected its history by it
// (the terrain and the canopy shimmered). One unjittered matrix, set before every pipeline render and
// written by every TRAA node, is what each material reads.
import { Matrix4, type Camera } from 'three';
import { velocity } from 'three/tsl';

interface VelocityProjection { setProjectionMatrix(m: Matrix4 | null): void }

export function createTraaVelocity(node: VelocityProjection = velocity as never as VelocityProjection) {
    const unjittered = new Matrix4();
    return {
        /** A TRAA node writes its unjittered projection into the shared matrix. */
        adopt(traaNode: unknown): void {
            (traaNode as { _originalProjectionMatrix: Matrix4 })._originalProjectionMatrix = unjittered;
        },
        /** Before the pipeline renders (the camera unjittered: TRAA clears its offset after each frame). */
        beforeRender(camera: Camera): void {
            unjittered.copy(camera.projectionMatrix);
            node.setProjectionMatrix(unjittered);
        },
    };
}
