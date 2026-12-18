// The dashboard's graph rows (a snapshot of the latest values at one message time), paced by one
// topic's header stamps at a time — the most frequent stamped topic: every topic is subscribed, and
// the first to deliver could be one stamped in another clock (wall time beside sim time) or a latched
// one, pacing the rows at its rate or restarting the graphs over and over.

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
