// What every plot shows along x — live (the last `window` seconds of the data) or a range the user
// picked (the time window, a box zoom, a pan) — shared by every plot panel and the time window. A wheel
// zoom while live changes the window and keeps following; only going back in time leaves live.
import { writable } from 'svelte/store';

export const WINDOWS = [10, 30, 60] as const;
/** The live window a wheel zoom keeps within (s). */
export const LIVE_WINDOW_MIN = 1;
export const LIVE_WINDOW_MAX = 300;

/** How far (s) the shown range ends before the newest sample: how much history is on screen. */
export function behindSeconds(range: readonly [number, number], time: readonly number[]): number {
    return time.length === 0 ? 0 : Math.max(0, time[time.length - 1] - range[1]);
}
/** A range uPlot can draw: finite, and its max above its min. */
export function validRange(r: readonly [number, number] | null | undefined): r is [number, number] {
    return r != null && Number.isFinite(r[0]) && Number.isFinite(r[1]) && r[1] > r[0];
}
export interface PlotViewState { live: boolean; window: number; range: [number, number] }

export function createPlotView() {
    const { subscribe, update } = writable<PlotViewState>({ live: true, window: 30, range: [0, 10] });
    return {
        subscribe,
        pause: () => update((s) => (s.live ? { ...s, live: false } : s)),
        resume: () => update((s) => (s.live ? s : { ...s, live: true })),
        /** A wheel zoom while live: the window × factor, still following (history mode: nothing). */
        zoomLive: (factor: number) => update((s) => (s.live
            ? { ...s, window: Math.min(LIVE_WINDOW_MAX, Math.max(LIVE_WINDOW_MIN, s.window * factor)) }
            : s)),
        setWindow: (window: number) => update((s) => ({ ...s, window })),
        /** Live: the range ends at the newest sample. With one row (or all stamps equal) the range is
         *  the whole window before that row: a range of zero width makes uPlot loop with no end in its
         *  axis splits (numAxisSplits, 1.6.32) and throw `RangeError: Invalid array length`. */
        follow(time: readonly number[]): void {
            if (time.length === 0) return;
            update((s) => {
                if (!s.live) return s;
                const max = time[time.length - 1];
                const first = Math.max(time[0], max - s.window);
                const min = first < max ? first : max - s.window;
                return s.range[0] === min && s.range[1] === max ? s : { ...s, range: [min, max] };
            });
        },
        /** A range picked on the time window; a range of zero width (a click with no drag) is no pick. */
        pick: (range: [number, number]) => update((s) => (validRange(range) ? { ...s, live: false, range } : s)),
        /** A chart's zoom; a live update echoed back (its min within 0.01 s) and a range of zero width are
         *  no zoom. */
        zoom: (range: [number, number]) => update((s) => (validRange(range) && Math.abs(range[0] - s.range[0]) > 0.01
            ? { ...s, live: false, range }
            : s)),
        /** A pan on a chart (middle-drag). */
        interact: () => update((s) => (s.live ? { ...s, live: false } : s)),
    };
}

export const plotView = createPlotView();
