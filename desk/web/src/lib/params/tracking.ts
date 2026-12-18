// A written parameter's confirmation: pending until the node reports the written value
// (confirmed) or another one (flagged — clamped, refused). A report of the value before the write, or
// of an earlier value of a throttled burst, may be a reply sent before the last write reached the
// node: still pending — until CONFIRM_TIMEOUT_MS, when the latest report decides (the written value:
// confirmed; another: flagged — the node kept its value or clamped onto one the burst passed);
// without any report since the write: unconfirmed.
import type { ParamValue } from './row';

export type WriteStatus = 'idle' | 'pending' | 'confirmed' | 'flagged' | 'unconfirmed';
export interface WriteState {
    status: WriteStatus;
    /** The value last written (the one awaited). */
    written?: ParamValue;
    /** The node's value before the burst. */
    before?: ParamValue;
    /** The burst's earlier written values. */
    burst: ParamValue[];
    /** The node's latest report since the last write. */
    latest?: ParamValue;
    /** When the last write went out (ms). */
    at: number;
}

export const IDLE: WriteState = { status: 'idle', burst: [], at: 0 };
export const CONFIRM_TIMEOUT_MS = 2000;

/** Equal values: numbers within half a step, or within float32 rounding (a REAL32 read-back). */
export function sameValue(a: ParamValue | undefined, b: ParamValue | undefined, step = 0): boolean {
    if (typeof a === 'number' && typeof b === 'number') {
        return Math.abs(a - b) <= Math.max(step / 2, 1e-6 * Math.max(1, Math.abs(a), Math.abs(b)));
    }
    return a === b;
}

export function onWrite(s: WriteState, value: ParamValue, before: ParamValue | undefined, now: number): WriteState {
    if (s.status === 'pending') return { status: 'pending', written: value, before: s.before, burst: [...s.burst, s.written as ParamValue], at: now };
    return { status: 'pending', written: value, before, burst: [], at: now };
}

export function onReport(s: WriteState, reported: ParamValue, step = 0): WriteState {
    if (s.status !== 'pending' && s.status !== 'unconfirmed') return s;
    if (sameValue(reported, s.written, step)) return { ...s, status: 'confirmed', latest: reported };
    const earlier = sameValue(reported, s.before, step) || s.burst.some((v) => sameValue(reported, v, step));
    if (s.status === 'pending' && earlier) return { ...s, latest: reported };
    return { ...s, status: 'flagged', latest: reported };
}

export function onTick(s: WriteState, now: number, timeout = CONFIRM_TIMEOUT_MS, step = 0): WriteState {
    if (s.status !== 'pending' || now - s.at < timeout) return s;
    if (s.latest === undefined) return { ...s, status: 'unconfirmed' };
    return { ...s, status: sameValue(s.latest, s.written, step) ? 'confirmed' : 'flagged' };
}
