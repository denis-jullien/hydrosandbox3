// GTA V's "wasted" screen for the map anchor's jump (spec 2026-09-28-map-anchor-design.md §3): the
// screen greys over WASTED_FADE_IN, a dark band with a red "wasted" holds, then all fades back. The jump
// fires once at full grey, inside a short dark dip (grey alone left the terrain / cloud swap visible);
// requests while it shows are ignored. Visual only.
import { get, writable } from 'svelte/store';

export const WASTED_FADE_IN = 0.8;
export const WASTED_HOLD = 1.5;
export const WASTED_FADE_OUT = 0.8;
export const WASTED_DURATION = WASTED_FADE_IN + WASTED_HOLD + WASTED_FADE_OUT;

/** The dark dip around the jump: rising over WASTED_DIM_RISE before it, dark until WASTED_DIM_HOLD
 *  after it, gone WASTED_DIM_FALL later. */
export const WASTED_DIM_RISE = 0.2;
export const WASTED_DIM_HOLD = 0.3;
export const WASTED_DIM_FALL = 0.3;

/** The overlay t seconds into the sequence: the grey (desaturation), the band + word opacity and the
 *  dip (darkening), 0 … 1. */
export function wastedFrame(t: number): { grey: number; text: number; dim: number } {
    if (t <= 0 || t >= WASTED_DURATION) return { grey: 0, text: 0, dim: 0 };
    const down = Math.min(1, (WASTED_DURATION - t) / WASTED_FADE_OUT);
    const grey = Math.min(1, t / WASTED_FADE_IN, down);
    const text = Math.min(Math.max(0, (t - WASTED_FADE_IN / 2) / (WASTED_FADE_IN / 2)), down);
    const rise = 1 + (t - WASTED_FADE_IN) / WASTED_DIM_RISE;     // exactly 1 at the jump
    const fall = (WASTED_FADE_IN + WASTED_DIM_HOLD + WASTED_DIM_FALL - t) / WASTED_DIM_FALL;
    const dim = Math.max(0, Math.min(1, rise, fall));
    return { grey, text, dim };
}

/** The showing sequence's start (performance.now() ms), null otherwise. */
export const wastedStart = writable<number | null>(null);
let timers: ReturnType<typeof setTimeout>[] = [];

export function triggerWasted(onJump: () => void, now = performance.now()): boolean {
    if (get(wastedStart) !== null) return false;
    wastedStart.set(now);
    timers = [
        setTimeout(onJump, WASTED_FADE_IN * 1000),
        setTimeout(() => {
            timers = [];
            wastedStart.set(null);
        }, WASTED_DURATION * 1000),
    ];
    return true;
}

/** Stops a showing sequence without its jump. */
export function cancelWasted(): void {
    timers.forEach(clearTimeout);
    timers = [];
    wastedStart.set(null);
}
