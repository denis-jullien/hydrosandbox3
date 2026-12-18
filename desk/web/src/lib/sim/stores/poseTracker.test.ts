import { describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { Quaternion, Vector3 } from 'three';

// The tracker subscribes /tf at import; capture its handler to feed anchors by hand.
const fake = vi.hoisted(() => ({ onTf: null as null | ((topic: string, message: any) => void) }));
vi.mock('$lib/ros/topics', () => ({
    watchTopics: (_match: unknown, onMessage: (topic: string, message: any) => void) => {
        fake.onTf = onMessage;
        return () => {};
    },
}));
vi.mock('$lib/stores/ros-connection', () => ({ rosConnection: { subscribe: () => () => {} } }));

const { poseTracker } = await import('./poseTracker');

function tf(simT: number, e: number, n: number) {
    const sec = Math.floor(simT);
    return {
        transforms: [{
            header: { stamp: { sec, nanosec: Math.round((simT - sec) * 1e9) }, frame_id: 'map' },
            child_frame_id: 'base_link',
            transform: { translation: { x: e, y: n, z: 0 }, rotation: { x: 0, y: 0, z: 0, w: 1 } },
        }],
    };
}

describe('poseTracker.latestBoat', () => {
    it('is null with fewer than two anchors, then NED position and velocity from the newest two', () => {
        expect(poseTracker.latestBoat()).toBeNull();
        // three positions x 0 → 0.5, z 0 → −1.0 (ENU e = x, n = −z) at sim t 1.0 → 1.1.
        fake.onTf!('/tf', tf(1.0, 0, 0));
        expect(poseTracker.latestBoat()).toBeNull();
        fake.onTf!('/tf', tf(1.1, 0.5, 1.0));
        const three = get(poseTracker).buffer.map((a) => [a.positionThree.x, a.positionThree.z]);
        expect(three).toEqual([[0, -0], [0.5, -1.0]]);
        const boat = poseTracker.latestBoat()!;
        expect(boat.n).toBeCloseTo(1.0, 9);
        expect(boat.e).toBeCloseTo(0.5, 9);
        expect(boat.vn).toBeCloseTo(10, 6);
        expect(boat.ve).toBeCloseTo(5, 6);
    });
});

const { advanceRenderClock, simRate, measuredSimRate, frameSimDt, renderTiming, RENDER_DELAY_S } = await import('./poseTracker');

/** A sim publishing a pose every 10 ms of its time at `rate` × real time (arrival jitter ±`jitter` of
 *  the interval, deterministic), a 60 fps render loop advancing the clock: its per-frame steps. */
function runClock(rate: number, seconds: number, jitter = 0) {
    const buffer: { simT: number; wallT: number }[] = [];
    let seed = 7;
    const rand = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
    let simT = 100, nextWall = 0, local = NaN;
    const steps: number[] = [], lags: number[] = [];
    for (let wall = 0; wall < seconds; wall += 1 / 60) {
        while (nextWall <= wall) {
            buffer.push({ simT, wallT: nextWall });
            if (buffer.length > 32) buffer.shift();
            simT += 0.01;
            nextWall += (0.01 / rate) * (1 + jitter * (2 * rand() - 1));
        }
        const next = advanceRenderClock(local, 1 / 60, buffer);
        if (!Number.isNaN(local)) steps.push(next - local);
        lags.push(buffer[buffer.length - 1].simT - next);
        local = next;
    }
    return { steps, lags, rate: steps.reduce((a, b) => a + b, 0) / (steps.length / 60) };
}

describe('a stamp that goes back (a reset, a new plant)', () => {
    it('drops the old poses: the boat does not stay on the old time', () => {
        fake.onTf!('/tf', tf(40.0, 7, 7));
        fake.onTf!('/tf', tf(40.01, 7, 7));
        fake.onTf!('/tf', tf(0.02, 1, 2));
        expect(get(poseTracker).buffer.map((a) => a.simT)).toEqual([0.02]);
        const p = new Vector3(), q = new Quaternion();
        poseTracker.sampleAt(p, q, 0.0);
        expect([p.x, p.z]).toEqual([1, -2]);
    });
});

// The render clock (boat, waves and water effects index by it) with a sim slower than real time: the
// ROS simulator here runs at 0.1–0.8× (its load, and the viewer's). Advanced by the wall frame time
// alone it overran the newest pose every frame or two and snapped back (+9, −9, +9 ms of sim time a
// frame: the boat and waves jittered, the spray — simulated in world space — became a cloud rocking
// at the strut).
describe('the render clock follows the sim, never back', () => {
    it("the sim's rate: sim seconds per wall second over the buffered poses (1 until they span 0.1 s)", () => {
        const at = (rate: number, n: number) => Array.from({ length: n }, (_, i) => ({ simT: 50 + i * 0.01, wallT: (i * 0.01) / rate }));
        expect(simRate(at(0.29, 32))).toBeCloseTo(0.29, 6);
        expect(simRate(at(1, 32))).toBeCloseTo(1, 6);
        expect(simRate(at(1, 1))).toBe(1);
        expect(simRate(at(1, 5))).toBe(1); // 40 ms of wall time
    });

    for (const rate of [1, 0.29, 0.11]) {
        it(`at ${rate}× real time (arrival jitter ±40 %): no step back, the sim's pace, within the pose ring`, () => {
            const { steps, lags, rate: pace } = runClock(rate, 4, 0.4);
            expect(Math.min(...steps)).toBeGreaterThanOrEqual(0);
            expect(pace).toBeGreaterThan(0.9 * rate);
            expect(pace).toBeLessThan(1.1 * rate);
            const settled = lags.slice(60);
            expect(Math.min(...settled)).toBeGreaterThanOrEqual(0);
            expect(Math.max(...settled)).toBeLessThan(RENDER_DELAY_S + 0.06);
        });
    }

    it('a clock far behind (a paused tab) jumps forward; far ahead (a sim restart) jumps back', () => {
        const buffer = Array.from({ length: 32 }, (_, i) => ({ simT: 200 + i * 0.01, wallT: i * 0.01 }));
        expect(advanceRenderClock(190, 1 / 60, buffer)).toBeCloseTo(200.31 - RENDER_DELAY_S, 9);
        const restarted = Array.from({ length: 32 }, (_, i) => ({ simT: 0.5 + i * 0.01, wallT: i * 0.01 }));
        expect(advanceRenderClock(200, 1 / 60, restarted)).toBeCloseTo(0.81 - RENDER_DELAY_S, 9);
    });
});

// The water effects (spray, wake, trail) step by the sim time the scene advanced, as the boat and the
// waves: stepped by wall time with the boat's sim-time velocity, the spray flew at full speed beside
// a boat moving at the sim's pace.
describe('the water effects step by the sim time the frame advanced', () => {
    it('the clock\'s advance, at most 0.05 s; nothing on the first frame, a paused or restarted sim', () => {
        expect(frameSimDt(10.004, 10)).toBeCloseTo(0.004, 12);
        expect(frameSimDt(10.2, 10)).toBe(0.05);
        expect(frameSimDt(10, null)).toBe(0);
        expect(frameSimDt(10, 10)).toBe(0);
        expect(frameSimDt(0.3, 250)).toBe(0);
    });
});

// The FLIGHT card's footer shows the sim's speed (a slow scene is the sim, not the viewer).
describe("the sim's real-time factor, published with the render timing", () => {
    it('is measured over the buffered poses, unknown (null) until they span 0.1 s', () => {
        const at = (rate: number, n: number) => Array.from({ length: n }, (_, i) => ({ simT: 50 + i * 0.01, wallT: (i * 0.01) / rate }));
        expect(measuredSimRate(at(0.3, 32))).toBeCloseTo(0.3, 6);
        expect(measuredSimRate(at(1, 5))).toBeNull();
        expect(measuredSimRate([])).toBeNull();
    });

    it('reaches the timing store with each pose', () => {
        let wallMs = 1_000_000;
        const now = vi.spyOn(performance, 'now').mockImplementation(() => wallMs);
        try {
            for (let i = 0; i < 40; i++) {
                fake.onTf!('/tf', tf(500 + i * 0.01, 0, 0));
                wallMs += 10 / 0.3;                            // 10 ms of sim every 33 ms: 0.3×
            }
            expect(get(renderTiming).simRate).toBeCloseTo(0.3, 6);
        } finally {
            now.mockRestore();
        }
    });
});
