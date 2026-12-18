import { describe, expect, it, vi } from 'vitest';
import { Group, Matrix4, Quaternion, Vector3 } from 'three';

// The tracker subscribes /tf at import; capture its handler to feed sets by hand.
const fake = vi.hoisted(() => ({
    onTf: null as null | ((topic: string, message: unknown) => void),
    onConnection: null as null | ((state: { connected: boolean }) => void),
}));
vi.mock('$lib/ros/topics', () => ({
    watchTopics: (_match: unknown, onMessage: (topic: string, message: unknown) => void) => {
        fake.onTf = onMessage;
        return () => {};
    },
}));
vi.mock('$lib/stores/ros-connection', () => ({
    rosConnection: { subscribe: (f: (state: { connected: boolean }) => void) => { fake.onConnection = f; return () => {}; } },
}));

const { FrameRings, poseLinks, tfTracker } = await import('./tfTracker');

const about = (x: number, y: number, z: number, angle: number) =>
    new Quaternion().setFromAxisAngle(new Vector3(x, y, z).normalize(), angle);

/** One /tf set at sim time `t`: `hs/<name>` of base_link_fsd for each pose, and the plant's
 *  map → base_link at another stamp (the same topic). */
function set(t: number, poses: Record<string, { p: [number, number, number]; q: Quaternion }>, plantT = t + 0.005) {
    const stamp = (s: number) => ({ sec: Math.floor(s), nanosec: Math.round((s - Math.floor(s)) * 1e9) });
    return {
        transforms: [
            {
                header: { stamp: stamp(plantT), frame_id: 'map' }, child_frame_id: 'base_link',
                transform: { translation: { x: 0, y: 0, z: 0 }, rotation: { x: 0, y: 0, z: 0, w: 1 } },
            },
            ...Object.entries(poses).map(([name, { p, q }]) => ({
                header: { stamp: stamp(t), frame_id: 'base_link_fsd' }, child_frame_id: `hs/${name}`,
                transform: { translation: { x: p[0], y: p[1], z: p[2] }, rotation: { x: q.x, y: q.y, z: q.z, w: q.w } },
            })),
        ],
    };
}
const flap = (t: number, angle: number, p: [number, number, number] = [0, 0, 0]) => set(t, { 'wing.flaps[0]': { p, q: about(0, 1, 0, angle) } });
const angleOf = (m: Matrix4) => 2 * Math.atan2(new Quaternion().setFromRotationMatrix(m).y, new Quaternion().setFromRotationMatrix(m).w);

describe('FrameRings', () => {
    it('frames interpolate between two sets at the render delay', () => {
        const rings = new FrameRings();
        rings.push(flap(1.00, 0.0, [0, 0, 0]));
        rings.push(flap(1.02, 0.2, [0.2, 0, 0]));
        // the render clock (poseTracker.currentSimT: the newest pose − 30 ms) is the caller's
        const m = rings.matrixAt('wing.flaps[0]', 1.015)!;
        expect(angleOf(m)).toBeCloseTo(0.15, 9);
        expect(new Vector3().setFromMatrixPosition(m).x).toBeCloseTo(0.15, 9);
        // held at the ends, never extrapolated
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 2)!)).toBeCloseTo(0.2, 9);
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 0)!)).toBeCloseTo(0.0, 9);
    });

    it('takes only the hs/ frames of base_link_fsd', () => {
        const rings = new FrameRings();
        rings.push(set(1, { body: { p: [0, 0, 0], q: new Quaternion() } }));
        expect(rings.frames()).toEqual(['body']);
        expect(rings.matrixAt('base_link', 1)).toBeNull();
    });

    it('a repeated set with an equal stamp changes nothing (no zero time step, no clear)', () => {
        const rings = new FrameRings();
        rings.push(flap(1.00, 0.0));
        rings.push(flap(1.02, 0.2));
        rings.push(flap(1.02, 0.2));                      // the repeat of the scene node after 1 s
        const m = rings.matrixAt('wing.flaps[0]', 1.02)!;
        expect(m.elements.every(Number.isFinite)).toBe(true);
        expect(angleOf(m)).toBeCloseTo(0.2, 9);
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 1.01)!)).toBeCloseTo(0.1, 9);
    });

    it('frames follow a stamp that goes back', () => {
        const rings = new FrameRings();
        for (let i = 0; i <= 10; i++) rings.push(flap(30 + 0.02 * i, 0.3));
        // A reset or a new plant: the stamps start again near 0. The plant's map → base_link
        // stamp on the same topic does not count.
        rings.push(flap(0.02, -0.1, [0, 0, 0]));
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 0.0)!)).toBeCloseTo(-0.1, 9);
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 30.1)!)).toBeCloseTo(-0.1, 9);   // the old time is gone
        rings.push(flap(0.04, 0.1));
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 0.03)!)).toBeCloseTo(0.0, 9);
    });

    it('a set with only some frames: the others keep their newest pose', () => {
        const rings = new FrameRings();
        rings.push(set(1.00, { body: { p: [0, 0, 0], q: new Quaternion() }, 'wing.flaps[0]': { p: [0, 0, 0], q: about(0, 1, 0, 0.2) } }));
        rings.push(set(1.02, { body: { p: [0.1, 0, 0], q: new Quaternion() } }));
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 1.02)!)).toBeCloseTo(0.2, 9);
        expect(new Vector3().setFromMatrixPosition(rings.matrixAt('body', 1.02)!).x).toBeCloseTo(0.1, 9);
    });

    it('a stamp of the plant on the same topic does not clear the rings', () => {
        const rings = new FrameRings();
        rings.push(flap(1.00, 0.0));
        rings.push(flap(1.02, 0.2, [0, 0, 0]));
        rings.push({ transforms: set(0.5, {}, 0.5).transforms });    // only map → base_link, older
        expect(angleOf(rings.matrixAt('wing.flaps[0]', 1.01)!)).toBeCloseTo(0.1, 9);
    });
});

describe('poseLinks', () => {
    it('a frame with no transform keeps its rest pose', () => {
        const rings = new FrameRings();
        rings.push(flap(1.0, 0.25, [0.1, 0.2, 0.3]));
        const links = { body: new Group(), 'wing.flaps[0]': new Group() };
        links.body.position.set(9, 9, 9);                 // a pose from an old set
        poseLinks(links, rings, 1.0);
        expect(links.body.position.toArray()).toEqual([0, 0, 0]);
        expect(links.body.quaternion.toArray()).toEqual([0, 0, 0, 1]);
        expect(links['wing.flaps[0]'].position.toArray().map((c) => +c.toFixed(12))).toEqual([0.1, 0.2, 0.3]);
        expect(links['wing.flaps[0]'].quaternion.angleTo(about(0, 1, 0, 0.25))).toBeLessThan(1e-9);
    });
});

describe('tfTracker', () => {
    it('reads /tf and forgets every frame on a disconnect', () => {
        fake.onTf!('/tf', flap(1.0, 0.25));
        expect(angleOf(tfTracker.matrixAt('wing.flaps[0]', 1.0)!)).toBeCloseTo(0.25, 9);
        fake.onConnection!({ connected: false });
        expect(tfTracker.matrixAt('wing.flaps[0]', 1.0)).toBeNull();
    });
});
