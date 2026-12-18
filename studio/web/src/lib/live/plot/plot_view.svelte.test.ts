// copied from fcs-webgui controller-view d4365cf, src/lib/workspace/plotView.test.ts
import { beforeEach, describe, expect, it } from "vitest";
import {
  LIVE_WINDOW_MAX,
  LIVE_WINDOW_MIN,
  PLOT_WINDOW_KEY,
  PlotView,
  WINDOWS,
  behindSeconds,
} from "./plot_view.svelte.ts";

const KEY = `${PLOT_WINDOW_KEY}.test`;
const createPlotView = () => new PlotView(KEY);

beforeEach(() => {
  localStorage.clear();
});

// What every plot shows along x (and the time window's selection).
describe("plot view", () => {
  it("live: the last window of the data, clipped to the oldest sample", () => {
    const v = createPlotView();
    v.follow([0, 10, 50]);
    expect(v.range).toEqual([20, 50]);
    v.follow([0, 5]);
    expect(v.range).toEqual([0, 5]);
  });

  it("the window sets how much", () => {
    const v = createPlotView();
    v.setWindow(10);
    v.follow([0, 50]);
    expect(v.range).toEqual([40, 50]);
  });

  it("a range picked on the time window stops following", () => {
    const v = createPlotView();
    v.pick([3, 7]);
    v.follow([0, 100]);
    expect(v).toMatchObject({ live: false, range: [3, 7] });
  });

  it("a chart's zoom echoing the live range changes nothing; a real zoom stops following", () => {
    const v = createPlotView();
    v.follow([0, 50]);
    v.zoom([20.005, 50]);
    expect(v.live).toBe(true);
    v.zoom([30, 40]);
    expect(v).toMatchObject({ live: false, range: [30, 40] });
  });

  it("a pan on a chart stops following; resume follows again", () => {
    const v = createPlotView();
    v.interact();
    expect(v.live).toBe(false);
    v.resume();
    v.follow([0, 50]);
    expect(v).toMatchObject({ live: true, range: [20, 50] });
  });

  it("pause and resume are explicit, idempotent", () => {
    const v = createPlotView();
    v.pause();
    v.pause();
    expect(v.live).toBe(false);
    v.resume();
    v.resume();
    expect(v.live).toBe(true);
  });
});

// Zooming used to freeze the plots in history mode (an accidental scroll over a plot did it): while live
// it now changes the window and keeps following the newest sample.
describe("live zoom", () => {
  it("changes the window and keeps following", () => {
    const v = createPlotView();
    v.follow([0, 50]);
    v.zoomLive(0.8);
    expect(v).toMatchObject({ live: true, window: 24 });
    v.follow([0, 60]);
    expect(v.range).toEqual([36, 60]);
  });
  it("stays within its bounds: at most the 60 s that a ring of the page keeps", () => {
    const v = createPlotView();
    for (let i = 0; i < 60; i++) v.zoomLive(0.5);
    expect(v.window).toBe(LIVE_WINDOW_MIN);
    for (let i = 0; i < 60; i++) v.zoomLive(2);
    expect(v.window).toBe(LIVE_WINDOW_MAX);
    expect(LIVE_WINDOW_MAX).toBe(60);
  });
  it("does nothing in history mode (a zoom there is the chart's own range)", () => {
    const v = createPlotView();
    v.pick([3, 7]);
    v.zoomLive(0.5);
    expect(v).toMatchObject({ live: false, window: 30, range: [3, 7] });
  });
});

describe("behindSeconds", () => {
  it("how far the shown range ends before the newest sample", () => {
    expect(behindSeconds([10, 20], [0, 5, 34.6])).toBeCloseTo(14.6);
    expect(behindSeconds([10, 40], [0, 34.6])).toBe(0);
    expect(behindSeconds([10, 20], [])).toBe(0);
  });
});

// The live desk (design 8.3): the windows 10, 30 and 60 s, 30 s at the start, kept by the browser
// (`PersistedState` of runed, design 8.5); the times of a ring are a typed array.
describe("the window of a card of the live desk", () => {
  it("the windows of 8.3, 30 s at the start", () => {
    expect([...WINDOWS]).toEqual([10, 30, 60]);
    expect(createPlotView().window).toBe(30);
  });

  it("the browser keeps the window of a card: a new view of the same card reads it", () => {
    const v = createPlotView();
    v.setWindow(60);
    expect(localStorage.getItem(KEY)).toBe("60");
    expect(createPlotView().window).toBe(60);
    // another card has its own
    expect(new PlotView(`${PLOT_WINDOW_KEY}.other`).window).toBe(30);
  });

  it("a kept value that is not a window gives 30 s", () => {
    for (const text of ["abc", "0", "-5", "1000", "null", ""]) {
      localStorage.setItem(KEY, text);
      expect(createPlotView().window, text).toBe(30);
    }
  });

  it("follows the typed times of a ring", () => {
    const v = createPlotView();
    v.follow(new Float64Array([0, 12.5, 40.25]));
    expect(v.range).toEqual([10.25, 40.25]);
  });

  it("one sample: the window ends at it (a range of no width is no range)", () => {
    const v = createPlotView();
    v.follow(new Float64Array([0.02]));
    expect(v.range[1]).toBe(0.02);
    expect(v.range[0]).toBeCloseTo(0.02 - 30, 9);
  });

  it("no sample: the range stays (a card holds its picture)", () => {
    const v = createPlotView();
    v.follow([0, 50]);
    v.follow(new Float64Array(0));
    expect(v.range).toEqual([20, 50]);
  });
});
