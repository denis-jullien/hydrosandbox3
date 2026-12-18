// When the clouds' environment cube is re-rendered: the clouds drift, so about once a second, sooner
// when the sun moves (manual sliders), or on demand (preset change, first frame); without clouds
// only on a sun move.

const PERIOD_S = 1;
export const SUN_ANGLE_RAD = (0.1 * Math.PI) / 180;   // takram SkyEnvironmentNode's angular threshold

/** drifting: clouds in the environment (they move); a clear sky only changes with the sun. */
export function environmentDue(sinceLast: number, sunAngleRad: number, force: boolean, drifting: boolean): boolean {
    return force || (drifting && sinceLast >= PERIOD_S) || sunAngleRad > SUN_ANGLE_RAD;
}

/** Cube faces to render this frame: the whole cube the first time (nothing to show yet), then a due
 *  refresh one face per frame (a whole-cube march + PMREM at once showed as a frame spike). */
export class EnvironmentCycle {
    private face = -1;
    private started = false;

    next(due: boolean): number[] {
        if (!this.started) {
            if (!due) return [];
            this.started = true;
            return [0, 1, 2, 3, 4, 5];
        }
        if (this.face < 0 && due) this.face = 0;
        if (this.face < 0) return [];
        const f = this.face;
        this.face = f === 5 ? -1 : f + 1;
        return [f];
    }
}

/** The crossfade from the previous cube to a fresh one (s): under the refresh period, so the next refresh
 *  (into the buffer faded from) does not start mid-fade at normal frame rates — and it waits for it anyway. */
export const ENV_FADE_S = 0.7;

/** The cube's two buffers: faces render into the back one; after face 5 it becomes the front, and the
 *  view fades in from the previous front (seen through the water from below the clouds jumped at each
 *  refresh). The first, whole cube shows at once. */
export class EnvironmentBuffers {
    front = 0;
    private since = Infinity;
    private swaps = 0;
    get back(): number { return 1 - this.front; }
    /** 0 → 1 over ENV_FADE_S after a swap: the previous front's share is 1 − fade. */
    get fade(): number { return Math.min(1, this.since / ENV_FADE_S); }
    get fading(): boolean { return this.fade < 1; }
    /** After this frame's faces rendered (into the back buffer). */
    rendered(faces: readonly number[]): void {
        if (!faces.includes(5)) return;
        this.front = this.back;
        this.since = this.swaps++ === 0 ? Infinity : 0;
    }
    advance(dt: number): void { this.since += Math.max(0, dt); }
    /** Ends a fade at once (a refresh that cannot wait). */
    finish(): void { this.since = Infinity; }
}

/** A due refresh while the view still fades: the periodic drift one waits; a forced one or a sun move
 *  finishes the fade (it would otherwise render into the cube still on screen). */
export function refreshDuringFade(why: { drift: boolean; forced: boolean; sunMoved: boolean }): 'wait' | 'finish' {
    return why.forced || why.sunMoved ? 'finish' : 'wait';
}
