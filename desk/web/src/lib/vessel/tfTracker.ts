// The pose of each frame and each moving surface of the craft, from the `/tf` transforms
// `base_link_fsd` → `hs/<name>` of the scene node (live desk design 6.1). Each transform is the
// whole pose from `base_link_fsd` (body FSD), not the pose relative to the parent frame, so the
// page multiplies no joint: a link of the vessel takes the transform as it is.
//
// One ring of recent sets for each frame. `matrixAt(frame, t)` interpolates between the two sets
// that bracket the sim time `t` (position: lerp, rotation: slerp), as `poseTracker.sampleAt` does
// for the body pose, and holds the first or the newest set outside them (no extrapolation). The
// caller gives the render clock of `poseTracker.currentSimT()`, which is already 30 ms behind the
// newest pose (RENDER_DELAY_S), so the frames and the body pose show the same sim time.
//
// Rules of the stamps (the scene node, ruling R-T8 of the plan):
// - a set with the stamp of the newest set (the repeat after 1 s of wall time) changes nothing;
// - a set with a lower stamp (a reset, a new plant process) clears every ring first, so the
//   frames do not stay on the old time. Only the `hs/` stamps count: the plant's
//   `map → base_link` on the same topic has stamps of its own;
// - a disconnect clears every ring.

import { Matrix4, Quaternion, Vector3, type Object3D } from 'three';
import { rosConnection } from '$lib/stores/ros-connection';
import { watchTopics } from '$lib/ros/topics';

export const TF_TOPIC = '/tf';
/** The parent of every frame of the craft on `/tf` (the scene node; body FSD). */
export const TF_PARENT = 'base_link_fsd';
/** The prefix of the child frame names of the craft on `/tf`. */
export const TF_PREFIX = 'hs/';
/** Sets kept for each frame: RENDER_BUFFER_SIZE of poseTracker.ts (32). At one set each 20 ms
 *  of sim time (the scene node) that is 640 ms, much more than the 30 ms render delay. */
const RING_SIZE = 32;

interface Sample { t: number; position: Vector3; quaternion: Quaternion }

interface TransformStamped {
    header: { stamp: { sec: number; nanosec: number }; frame_id: string };
    child_frame_id: string;
    transform: {
        translation: { x: number; y: number; z: number };
        rotation: { x: number; y: number; z: number; w: number };
    };
}

/** The source of a pose for each frame at a sim time (FrameRings, tfTracker). */
export interface FramePoses {
    /** Writes the pose of `frame` at sim time `t`; false when no set has the frame. */
    poseAt(frame: string, t: number, outPosition: Vector3, outQuaternion: Quaternion): boolean;
}

const seconds = (stamp: { sec: number; nanosec: number }) => stamp.sec + stamp.nanosec * 1e-9;

export class FrameRings implements FramePoses {
    #rings = new Map<string, Sample[]>();
    #newest = Number.NEGATIVE_INFINITY;

    /** One `/tf` message (module rules). */
    push(message: { transforms: TransformStamped[] }): void {
        for (const tf of message.transforms) {
            if (tf.header.frame_id !== TF_PARENT || !tf.child_frame_id.startsWith(TF_PREFIX)) continue;
            const t = seconds(tf.header.stamp);
            if (!Number.isFinite(t)) continue;
            if (t < this.#newest) this.clear();
            this.#newest = t;
            const name = tf.child_frame_id.slice(TF_PREFIX.length);
            let ring = this.#rings.get(name);
            if (!ring) this.#rings.set(name, (ring = []));
            if (ring.length > 0 && ring[ring.length - 1].t >= t) continue;   // a repeat
            const { translation: p, rotation: q } = tf.transform;
            ring.push({ t, position: new Vector3(p.x, p.y, p.z), quaternion: new Quaternion(q.x, q.y, q.z, q.w).normalize() });
            if (ring.length > RING_SIZE) ring.shift();
        }
    }

    clear(): void {
        this.#rings.clear();
        this.#newest = Number.NEGATIVE_INFINITY;
    }

    /** The frame names that have a set. */
    frames(): string[] {
        return [...this.#rings.keys()];
    }

    poseAt(frame: string, t: number, outPosition: Vector3, outQuaternion: Quaternion): boolean {
        const ring = this.#rings.get(frame);
        if (!ring || ring.length === 0) return false;
        const last = ring[ring.length - 1];
        if (!(t < last.t)) {
            outPosition.copy(last.position);
            outQuaternion.copy(last.quaternion);
            return true;
        }
        if (t <= ring[0].t) {
            outPosition.copy(ring[0].position);
            outQuaternion.copy(ring[0].quaternion);
            return true;
        }
        for (let i = ring.length - 2; i >= 0; i--) {
            const a = ring[i], b = ring[i + 1];
            if (a.t <= t && t < b.t) {
                const s = (t - a.t) / (b.t - a.t);   // b.t > a.t: push keeps the stamps rising
                outPosition.lerpVectors(a.position, b.position, s);
                outQuaternion.slerpQuaternions(a.quaternion, b.quaternion, s);
                return true;
            }
        }
        return false;
    }

    /** The pose of `frame` at sim time `t` as a matrix (body FSD); null when no set has it. */
    matrixAt(frame: string, t: number): Matrix4 | null {
        const position = new Vector3();
        const quaternion = new Quaternion();
        if (!this.poseAt(frame, t, position, quaternion)) return null;
        return new Matrix4().compose(position, quaternion, ONE);
    }
}

const ONE = new Vector3(1, 1, 1);

/** Sets each link of the vessel from `poses` at sim time `t`. A link with no set is at its rest
 *  pose, the identity: the meshes of the scene are in body FSD at zero angles. */
export function poseLinks(links: Record<string, Object3D>, poses: FramePoses, t: number): void {
    for (const [name, link] of Object.entries(links)) {
        if (!poses.poseAt(name, t, link.position, link.quaternion)) {
            link.position.set(0, 0, 0);
            link.quaternion.identity();
        }
    }
}

function createTfTracker() {
    const rings = new FrameRings();
    watchTopics((topic) => topic === TF_TOPIC, (_topic, message: { transforms: TransformStamped[] }) => rings.push(message));
    rosConnection.subscribe((state) => {
        if (!state.connected) rings.clear();
    });
    return {
        poseAt: (frame: string, t: number, p: Vector3, q: Quaternion) => rings.poseAt(frame, t, p, q),
        matrixAt: (frame: string, t: number) => rings.matrixAt(frame, t),
    };
}

export const tfTracker = createTfTracker();
