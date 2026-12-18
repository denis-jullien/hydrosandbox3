// − / + pressed on a touchscreen or with a mouse (the component feeds pointer events only): one
// step at once, then after HOLD_DELAY_MS one every HOLD_PERIOD_MS, ×ACCEL_FACTOR once held
// ACCEL_AFTER_MS; a second down while held is ignored; a step that changes nothing (onStep false: the
// end of a range) ends the press — no limit re-written, the other button free.

export const HOLD_DELAY_MS = 300;
export const HOLD_PERIOD_MS = 80;
export const ACCEL_AFTER_MS = 1500;
export const ACCEL_FACTOR = 10;

export function createPress(onStep: (direction: 1 | -1, multiplier: number) => boolean | void, now: () => number = () => performance.now()) {
    let delay: ReturnType<typeof setTimeout> | null = null;
    let repeat: ReturnType<typeof setInterval> | null = null;
    let active = false;
    let started = 0;
    const up = (): void => {
        active = false;
        if (delay !== null) clearTimeout(delay);
        if (repeat !== null) clearInterval(repeat);
        delay = repeat = null;
    };
    return {
        down(direction: 1 | -1): void {
            if (active) return;
            active = true;
            started = now();
            if (onStep(direction, 1) === false) return up();
            delay = setTimeout(() => {
                repeat = setInterval(() => {
                    if (onStep(direction, now() - started >= ACCEL_AFTER_MS ? ACCEL_FACTOR : 1) === false) up();
                }, HOLD_PERIOD_MS);
            }, HOLD_DELAY_MS);
        },
        up,
    };
}
