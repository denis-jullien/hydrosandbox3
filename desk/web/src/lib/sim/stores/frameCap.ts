// The frame-rate cap (Graphics panel, saved): the whole frame — the simulations' steps and the render —
// runs at most this often. Uncapped, a 144 Hz display drove the GPU through 144 frames a second.
import { writable } from 'svelte/store';

/** 0: unlimited (every display frame). */
export const FRAME_CAPS = [30, 60, 0] as const;
export type FrameCap = (typeof FRAME_CAPS)[number];
export const DEFAULT_FRAME_CAP: FrameCap = 60;

export function parseFrameCap(raw: string | null): FrameCap {
    const v = Number(raw);
    return raw !== null && (FRAME_CAPS as readonly number[]).includes(v) ? (v as FrameCap) : DEFAULT_FRAME_CAP;
}

// A display frame runs when the cap's interval has (nearly) passed since the last run's slot; the slot
// advances by whole intervals (60 on 144 Hz alternates 2 and 3 display frames, 60 a second on average)
// and re-anchors after a stall rather than bursting to catch up.
const SLACK_MS = 2;

export function createFrameLimiter(): (timeMs: number, cap: number) => boolean {
    let last: number | null = null;
    return (time, cap) => {
        if (cap <= 0) {
            last = time;
            return true;
        }
        const interval = 1000 / cap;
        if (last !== null && time - last < interval - SLACK_MS) return false;
        last = last !== null && time - last < 2 * interval ? last + interval : time;
        return true;
    };
}

const STORAGE_KEY = 'fcs-viewer-fps';

function load(): FrameCap {
    try {
        return parseFrameCap(localStorage.getItem(STORAGE_KEY));
    } catch {
        return DEFAULT_FRAME_CAP;
    }
}

const cap = writable<FrameCap>(typeof localStorage === 'undefined' ? DEFAULT_FRAME_CAP : load());
cap.subscribe((c) => {
    try {
        localStorage.setItem(STORAGE_KEY, String(c));
    } catch {
        /* session-only */
    }
});

export const frameCap = { subscribe: cap.subscribe, set: cap.set };
