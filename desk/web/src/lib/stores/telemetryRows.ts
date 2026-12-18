// The dashboard's graph rows (a snapshot of the latest values at one message time), paced by one
// topic's stamps at a time (`header.stamp`, or the top-level `stamp` of the HS messages) — the most
// frequent stamped topic of those in use: one of them could be stamped in another clock (wall time
// beside sim time) or latched, pacing the rows at its rate or restarting the graphs over and over.
import type { RosTimestamp } from '$lib/types';
import { WINDOWS } from '$lib/workspace/plotView';

/** The stamp that paces the rows: `header.stamp`, else a top-level `stamp` (PlantTruth, ActuatorState,
 *  Vn300Sample, RadarSample have no header: live desk design 7.2), else the stamp of the first
 *  transform of a `/tf` message (TFMessage has no stamp of its own; the plant's map → base_link is on
 *  that topic, so a plot of the height alone has rows); null for none (a latched `/fcs/plant/run`
 *  gives no rows: it is not a stream). */
export function messageStamp(message: unknown): RosTimestamp | null {
    const m = message as { header?: { stamp?: unknown }; stamp?: unknown; transforms?: { header?: { stamp?: unknown } }[] };
    const first = Array.isArray(m?.transforms) ? m.transforms[0]?.header?.stamp : undefined;
    for (const stamp of [m?.header?.stamp, m?.stamp, first]) {
        if (stamp && typeof stamp === 'object' && typeof (stamp as RosTimestamp).sec === 'number') return stamp as RosTimestamp;
    }
    return null;
}

/** The rows kept before the plant run gives its step: the 6000 of WG (`telemetry.ts:27`; no source). */
export const DEFAULT_ROWS = 6000;
/** The largest live window of the plots (s): the rows kept cover it (design 7.8). */
export const LARGEST_WINDOW_S = Math.max(...WINDOWS);

/** The rows kept: the largest window at the row rate, the lower of the plant step rate (`1 /
 *  PlantRun.dt_s`) and the most rows the clock gives (`1 / ROW_PERIOD_S`): exactly 60 s of the rows
 *  that the plots keep (design 7.8, ruling R-T11a); DEFAULT_ROWS with no usable step. */
export function rowsKept(dtS: number | undefined): number {
    if (dtS === undefined || !Number.isFinite(dtS) || dtS <= 0) return DEFAULT_ROWS;
    // 1e-9 (no source): a float quotient a little above a whole number (from the float step) gives no row more.
    return Math.ceil(LARGEST_WINDOW_S * Math.min(1 / dtS, 1 / ROW_PERIOD_S) - 1e-9);
}

/** The shortest interval between graph rows (s of message time): 50 rows/s. */
export const ROW_PERIOD_S = 0.02;
/** Stamped messages are counted this long (ms of wall time) from the first before the most frequent
 *  topic takes the clock. */
export const WARMUP_MS = 500;
/** The clock topic unheard for this long (ms of wall time: a node stopped) hands over to the most
 *  frequent topic heard meanwhile, once it has HANDOVER_MESSAGES: not after a stalled main thread,
 *  whose queued messages come all at once with the clock topic's among them. */
export const CLOCK_SILENCE_MS = 2000;
export const HANDOVER_MESSAGES = 10;
/** A handover further ahead than this (s) is to another clock (wall time after sim time): the
 *  graphs start afresh rather than hold rows of two clocks. */
export const HANDOVER_JUMP_S = 60;

/** 'row': commit a row at this time; 'restart': the clock is back by more than 1 s (a simulator
 *  restart) or handed over to another clock — the graphs start afresh, with a row at this time. */
export type RowEvent = 'row' | 'restart' | null;

export function createRowClock() {
    let topic: string | null = null;
    let heard = 0; // the clock topic last heard, or the warm-up's start (ms of wall time)
    const counts = new Map<string, number>(); // stamped messages since then, per other topic
    let lastRow = -Infinity;

    /** Whether `from` takes the clock now: the most frequent since `heard`, past the warm-up or silence. */
    function takesClock(from: string, now: number): boolean {
        const n = (counts.get(from) ?? 0) + 1;
        counts.set(from, n);
        if (topic === null && counts.size === 1 && n === 1) heard = now;
        if (now - heard < (topic === null ? WARMUP_MS : CLOCK_SILENCE_MS)) return false;
        if (topic !== null && n < HANDOVER_MESSAGES) return false;
        for (const m of counts.values()) if (m > n) return false;
        return true;
    }

    return {
        /** A message of `from` stamped `time` (s), arriving at `now` (ms of wall time). */
        offer(from: string, time: number, now: number): RowEvent {
            if (time === 0) return null;
            let handover = false;
            if (from !== topic) {
                if (!takesClock(from, now)) return null;
                handover = topic !== null;
                topic = from;
            }
            counts.clear();
            heard = now;
            if (time < lastRow - 1 || (handover && time > lastRow + HANDOVER_JUMP_S)) {
                lastRow = time;
                return 'restart';
            }
            if (time - lastRow < ROW_PERIOD_S - 1e-9) return null;
            lastRow = time;
            return 'row';
        },
        reset() {
            topic = null;
            counts.clear();
            lastRow = -Infinity;
        },
    };
}

/** A graph row: the values of the fields in use (`keys`) at its time. */
export interface Row {
    time: number;
    keys: readonly string[];
    values: (number | null)[];
}

/** A row snapshotted when committed, not when drawn: several rows between two frames (a background
 *  tab: none) each keep the values at their own time. */
export const snapshotRow = (time: number, keys: readonly string[], latest: Map<string, number>): Row => ({
    time,
    keys,
    values: keys.map((key) => latest.get(key) ?? null),
});

/** The rows appended to `data` ('time' and one array per field in use, pushed in place): a field newly
 *  in use is null before, one no longer in use loses its history, and past trimAt rows the oldest go
 *  down to maxRows (trimmed in batches, not a shift per row). */
export function appendRows(data: Map<string, (number | null)[]>, rows: Row[], keys: readonly string[], maxRows: number, trimAt = maxRows) {
    const time = data.get('time')!;
    const inUse = new Set(keys);
    for (const key of [...data.keys()]) if (key !== 'time' && !inUse.has(key)) data.delete(key);
    for (const key of keys) if (!data.has(key)) data.set(key, new Array(time.length).fill(null));
    for (const row of rows) {
        time.push(row.time);
        for (let i = 0; i < keys.length; i++) {
            const at = row.keys === keys ? i : row.keys.indexOf(keys[i]);
            data.get(keys[i])!.push(at < 0 ? null : row.values[at]);
        }
    }
    if (time.length > trimAt) for (const arr of data.values()) arr.splice(0, arr.length - maxRows);
}
