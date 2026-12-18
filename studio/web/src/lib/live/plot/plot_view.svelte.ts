// copied from fcs-webgui controller-view d4365cf, src/lib/workspace/plotView.ts
// What every plot of a card shows along x — live (the last `window` seconds of the data) or a range
// the user picked (a box zoom, a pan) — shared by the charts of one card. A wheel zoom while live
// changes the window and keeps following; only going back in time leaves live.
//
// The live desk (design 8.3, 8.5): a rune class in place of the `writable` store; the x axis is
// the sim time of the plant. The window of a card is kept by the browser (`PersistedState` of
// runed, one key for each card). The largest window is the 60 s that a ring of the page keeps
// (live/state.svelte.ts `RING_S`), not 300 s.
import { PersistedState } from "runed";
import { RING_S } from "#lib/live/state.svelte.ts";

/** The windows of a card, s (design 8.3; fcs-webgui `WINDOWS`). */
export const WINDOWS = [10, 30, 60] as const;
/** The window at the start, s (design 8.3). */
export const WINDOW_START = 30;
/** The live window a wheel zoom keeps within (s). */
export const LIVE_WINDOW_MIN = 1;
export const LIVE_WINDOW_MAX = RING_S;
/** The start of the key of the window of a card in the storage of the browser; the name of
 *  the card follows it (`hydrosandbox-studio.plot-window.flight`). */
export const PLOT_WINDOW_KEY = "hydrosandbox-studio.plot-window";

/** How far (s) the shown range ends before the newest sample: how much history is on screen. */
export function behindSeconds(
  range: readonly [number, number],
  time: ArrayLike<number>,
): number {
  return time.length === 0 ? 0 : Math.max(0, time[time.length - 1] - range[1]);
}

/** A window that a card can have, or undefined. */
function windowOf(value: number): number | undefined {
  return Number.isFinite(value) &&
    value >= LIVE_WINDOW_MIN &&
    value <= LIVE_WINDOW_MAX
    ? value
    : undefined;
}

export class PlotView {
  /** True while the charts follow the newest sample. */
  live = $state(true);
  /** The x range of the charts, s of sim time. */
  range = $state.raw<[number, number]>([0, 10]);
  private readonly kept: PersistedState<number | undefined>;

  /** `key`: the key of the window of this card in the storage of the browser. */
  constructor(key: string) {
    this.kept = new PersistedState<number | undefined>(key, WINDOW_START, {
      serializer: {
        serialize: (value) => String(value),
        // a text that is not a window gives undefined: the window at the start
        deserialize: (text) =>
          text.trim() === "" ? undefined : windowOf(Number(text)),
      },
    });
  }

  /** The live window, s. */
  get window(): number {
    return windowOf(this.kept.current ?? Number.NaN) ?? WINDOW_START;
  }

  pause(): void {
    this.live = false;
  }

  resume(): void {
    this.live = true;
  }

  /** A wheel zoom while live: the window × factor, still following (history mode: nothing). */
  zoomLive(factor: number): void {
    if (!this.live) return;
    this.kept.current = Math.min(
      LIVE_WINDOW_MAX,
      Math.max(LIVE_WINDOW_MIN, this.window * factor),
    );
  }

  setWindow(window: number): void {
    const value = windowOf(window);
    if (value !== undefined) this.kept.current = value;
  }

  /** Live: the range ends at the newest sample. One sample: the range is the window before it
   *  (a range of no width is no range). */
  follow(time: ArrayLike<number>): void {
    if (time.length === 0 || !this.live) return;
    const max = time[time.length - 1];
    let min = Math.max(time[0], max - this.window);
    if (min >= max) min = max - this.window;
    const [low, high] = this.range;
    if (low !== min || high !== max) this.range = [min, max];
  }

  /** A range picked on the time window. */
  pick(range: [number, number]): void {
    this.live = false;
    this.range = range;
  }

  /** A chart's zoom; a live update echoed back (its min within 0.01 s) is no zoom. */
  zoom(range: [number, number]): void {
    if (Math.abs(range[0] - this.range[0]) > 0.01) {
      this.live = false;
      this.range = range;
    }
  }

  /** A pan on a chart (middle-drag). */
  interact(): void {
    this.live = false;
  }
}
