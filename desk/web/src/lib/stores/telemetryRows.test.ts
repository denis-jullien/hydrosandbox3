import { describe, expect, it } from 'vitest';
import { CLOCK_SILENCE_MS, HANDOVER_MESSAGES, ROW_PERIOD_S, WARMUP_MS, appendRows, createRowClock, messageStamp, rowsKept, snapshotRow } from './telemetryRows';
import { WINDOWS } from '$lib/workspace/plotView';

// The dashboard's graph rows (a snapshot of the latest values at one message time), now that every
// topic is subscribed: paced by one topic's stamps at a time — the most frequent stamped topic — so a
// topic stamped in another clock (wall time beside sim time), a latched one or an unstamped one (0)
// cannot pace them or restart the graphs over and over.

/** `topic` every 20 ms (0.02 s of its time) over [fromMs, toMs]; the last offer's event. */
function feed(clock: ReturnType<typeof createRowClock>, topic: string, time: number, fromMs: number, toMs: number) {
    let event = null;
    for (let now = fromMs, t = time; now <= toMs; now += 20, t += 0.02) event = clock.offer(topic, t, now);
    return event;
}

describe("the dashboard's graph rows", () => {
    it('after WARMUP_MS, from the most frequent stamped topic, at most every ROW_PERIOD_S of its time', () => {
        const clock = createRowClock();
        expect(clock.offer('/wall_stamped', 1.7e9, 0)).toBeNull(); // first, at 10 Hz
        expect(clock.offer('/fcs/waves', 5, 1)).toBeNull(); // latched: one message
        for (let now = 0; now < WARMUP_MS; now += 100) clock.offer('/wall_stamped', 1.7e9 + now / 1000, now);
        expect(feed(clock, '/fcs/vn300', 10, 0, WARMUP_MS - 20)).toBeNull();
        expect(clock.offer('/wall_stamped', 1.7e9 + 1, WARMUP_MS)).toBeNull();
        expect(clock.offer('/fcs/vn300', 10.5, WARMUP_MS)).toBe('row');
        expect(clock.offer('/fcs/vn300', 10.5 + ROW_PERIOD_S / 2, WARMUP_MS + 10)).toBeNull();
        expect(clock.offer('/fcs/vn300', 10.5 + ROW_PERIOD_S, WARMUP_MS + 20)).toBe('row');
    });

    it('another topic does not pace them while the clock topic is heard, whatever its clock', () => {
        const clock = createRowClock();
        feed(clock, '/fcs/vn300', 10, 0, WARMUP_MS);
        expect(clock.offer('/joint_states', 20, WARMUP_MS + 1)).toBeNull();
        expect(clock.offer('/wall_stamped', 1.7e9, WARMUP_MS + 2)).toBeNull();
        expect(clock.offer('/fcs/vn300', 11, WARMUP_MS + 20)).toBe('row');
    });

    it('a clock topic silent for CLOCK_SILENCE_MS hands over to a topic heard HANDOVER_MESSAGES times meanwhile', () => {
        const clock = createRowClock();
        feed(clock, '/fcs/vn300', 10, 0, WARMUP_MS); // then stops
        const from = WARMUP_MS + CLOCK_SILENCE_MS;
        let event = null;
        for (let i = 0; i < HANDOVER_MESSAGES; i++) event = clock.offer('/joint_states', 20 + i * 0.1, from + i * 100);
        expect(event).toBe('row');
    });

    it('a handover to a topic of another clock (far ahead) starts the graphs afresh: no rows of two clocks', () => {
        const clock = createRowClock();
        feed(clock, '/fcs/vn300', 700, 0, WARMUP_MS);
        const from = WARMUP_MS + CLOCK_SILENCE_MS;
        const events = Array.from({ length: HANDOVER_MESSAGES }, (_, i) => clock.offer('/wall_stamped', 1.7e9 + i * 0.1, from + i * 100));
        expect(events.at(-1)).toBe('restart');
        expect(clock.offer('/wall_stamped', 1.7e9 + 1.1, from + 1100)).toBe('row');
    });

    it('a stalled main thread (every message late, all topics interleaved) does not hand over', () => {
        const clock = createRowClock();
        feed(clock, '/fcs/vn300', 10, 0, WARMUP_MS);
        const after = WARMUP_MS + 3000; // a 3 s stall, then the queued messages at once
        for (let i = 0; i < 30; i++) {
            expect(clock.offer('/wall_stamped', 1.7e9 + i, after + i)).toBeNull();
            expect(clock.offer('/joint_states', 20 + i, after + i)).toBeNull();
            clock.offer('/fcs/vn300', 10.6 + i * 0.02, after + i);
        }
    });

    it('unstamped messages (0) neither pace them nor take the clock', () => {
        const clock = createRowClock();
        for (let now = 0; now <= WARMUP_MS; now += 10) expect(clock.offer('/tf_static', 0, now)).toBeNull();
        expect(feed(clock, '/fcs/vn300', 10, WARMUP_MS, 2 * WARMUP_MS)).toBe('row');
        expect(clock.offer('/fcs/vn300', 0, 2 * WARMUP_MS + 20)).toBeNull();
    });
});

describe('a simulator restart (its clock back near 0)', () => {
    it('the clock topic back by more than 1 s restarts the graphs; small reorderings do not', () => {
        const clock = createRowClock();
        feed(clock, '/fcs/vn300', 2406, 0, WARMUP_MS);
        expect(clock.offer('/fcs/vn300', 2406.3, WARMUP_MS + 20)).toBeNull();
        expect(clock.offer('/fcs/vn300', 3.2, WARMUP_MS + 40)).toBe('restart');
        expect(clock.offer('/fcs/vn300', 3.2 + ROW_PERIOD_S, WARMUP_MS + 60)).toBe('row');
    });

    it('reset (a reconnect): the clock is chosen afresh', () => {
        const clock = createRowClock();
        feed(clock, '/fcs/vn300', 2406, 0, WARMUP_MS);
        clock.reset();
        expect(clock.offer('/joint_states', 3.2, WARMUP_MS + 20)).toBeNull();
        expect(feed(clock, '/joint_states', 3.22, WARMUP_MS + 40, 2 * WARMUP_MS + 40)).toBe('row');
    });
});

describe('a row holds the values at its own time', () => {
    it('snapshotted when committed: later values do not reach it (several rows between two frames, a background tab)', () => {
        const latest = new Map([['a', 1]]);
        const keys = ['a', 'b'];
        const rows = [snapshotRow(10, keys, latest)];
        latest.set('a', 2).set('b', 5);
        rows.push(snapshotRow(10.02, keys, latest));
        const data = new Map<string, (number | null)[]>([['time', []]]);
        appendRows(data, rows, keys, 100);
        expect(data.get('time')).toEqual([10, 10.02]);
        expect(data.get('a')).toEqual([1, 2]);
        expect(data.get('b')).toEqual([null, 5]);
    });

    it('a field newly in use is null before; a field no longer in use loses its history; the oldest rows go past maxRows', () => {
        const data = new Map<string, (number | null)[]>([['time', [1, 2]], ['a', [1, 1]], ['gone', [3, 3]]]);
        const keys = ['a', 'c'];
        appendRows(data, [snapshotRow(3, keys, new Map([['a', 4], ['c', 6]]))], keys, 2);
        expect([...data.keys()]).toEqual(['time', 'a', 'c']);
        expect(data.get('time')).toEqual([2, 3]);
        expect(data.get('a')).toEqual([1, 4]);
        expect(data.get('c')).toEqual([null, 6]);
    });

    it('a row snapshotted before a field came into use gives it null', () => {
        const row = snapshotRow(1, ['a'], new Map([['a', 1], ['c', 2]]));
        const data = new Map<string, (number | null)[]>([['time', []]]);
        appendRows(data, [row], ['a', 'c'], 10);
        expect(data.get('c')).toEqual([null]);
    });
});

describe('the row clock of HS messages', () => {
    it('the row clock uses a top-level stamp', () => {
        // PlantTruth, ActuatorState, Vn300Sample, RadarSample have `stamp`, no `header` (gap 3)
        expect(messageStamp({ stamp: { sec: 3, nanosec: 5 }, epoch: 1 })).toEqual({ sec: 3, nanosec: 5 });
        expect(messageStamp({ header: { stamp: { sec: 4, nanosec: 0 }, frame_id: '' } })).toEqual({ sec: 4, nanosec: 0 });
        // the header first, as before
        expect(messageStamp({ header: { stamp: { sec: 4, nanosec: 0 } }, stamp: { sec: 9, nanosec: 0 } })).toEqual({ sec: 4, nanosec: 0 });
        // a /tf message: the stamp of its first transform
        expect(messageStamp({ transforms: [{ header: { stamp: { sec: 6, nanosec: 1 }, frame_id: 'map' }, child_frame_id: 'base_link' }] })).toEqual({ sec: 6, nanosec: 1 });
        expect(messageStamp({ transforms: [] })).toBeNull();
        // PlantRun (latched, no stamp): no rows
        expect(messageStamp({ run_file: '/r.py', dt_s: 0.005, epoch: 1 })).toBeNull();
        expect(messageStamp({ epoch: 1 })).toBeNull();
        expect(messageStamp({ stamp: 7 })).toBeNull();
    });

    it('rows kept cover 60 s at the plant rate', () => {
        expect(Math.max(...WINDOWS)).toBe(60);
        // ceil(60 × min(1 / dt_s, 1 / ROW_PERIOD_S)) (ruling R-T11a): the MiniPOC plant, dt_s = 0.005
        // (200 steps per s), gives rows at 50 per s: 3000 rows are 60 s
        expect(1 / ROW_PERIOD_S).toBeCloseTo(50, 12);
        expect(rowsKept(0.005)).toBe(3000);
        expect(rowsKept(0.02)).toBe(3000);
        // a plant slower than the row clock: one row per step
        expect(rowsKept(0.05)).toBe(1200);
        // no plant run yet, or no usable step: the 6000 rows of WG (no source)
        expect(rowsKept(undefined)).toBe(6000);
        expect(rowsKept(0)).toBe(6000);
        expect(rowsKept(Number.NaN)).toBe(6000);
    });
});
