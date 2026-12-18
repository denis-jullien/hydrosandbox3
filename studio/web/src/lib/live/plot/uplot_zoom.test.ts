// copied from fcs-webgui controller-view d4365cf, src/lib/plugins/uplot-zoom.test.ts
import { describe, expect, it, vi } from "vitest";
import { MIN_BOX_ZOOM_PX, clampToData, wheelZoomPlugin } from "./uplot_zoom.ts";

// A scroll over a plot froze the plots in history mode: while live, the wheel now zooms the live window
// (plotView.zoomLive) and leaves the chart's range to it; a double-click returns to live instead of
// uPlot's reset-to-all-data (which set a range and paused too).
function chart() {
  const over = document.createElement("div");
  document.body.appendChild(over);
  const setScale = vi.fn();
  const u = {
    over,
    cursor: { left: 50, top: 10 },
    scales: { x: { min: 0, max: 10 } },
    posToVal: (p: number) => p / 10,
    batch: (f: () => void) => f(),
    setScale,
  };
  const interacted = vi.fn();
  over.addEventListener("uplot-interact", interacted);
  return { u, over, setScale, interacted };
}
const wheel = (el: Element, deltaY: number) =>
  el.dispatchEvent(
    new WheelEvent("wheel", { deltaY, cancelable: true, bubbles: true }),
  );

describe("wheel zoom", () => {
  it("live: the wheel zooms the live window (in: 0.8, out: 1/0.8) and leaves the chart alone", () => {
    const onLiveZoom = vi.fn();
    const p = wheelZoomPlugin({ factor: 0.8, live: () => true, onLiveZoom });
    const c = chart();
    p.hooks.ready(c.u as never);
    wheel(c.over, -1);
    wheel(c.over, 1);
    expect(onLiveZoom.mock.calls).toEqual([[0.8], [1 / 0.8]]);
    expect(c.setScale).not.toHaveBeenCalled();
    expect(c.interacted).not.toHaveBeenCalled();
  });
  it("history: the wheel zooms the chart around the cursor", () => {
    const onLiveZoom = vi.fn();
    const p = wheelZoomPlugin({ factor: 0.8, live: () => false, onLiveZoom });
    const c = chart();
    p.hooks.ready(c.u as never);
    wheel(c.over, -1);
    expect(onLiveZoom).not.toHaveBeenCalled();
    expect(c.setScale).toHaveBeenCalledTimes(1);
  });
});

describe("double-click", () => {
  it("returns to live instead of uPlot's reset to all the data", () => {
    const onResume = vi.fn();
    const p = wheelZoomPlugin({ factor: 0.8, onResume });
    const opts = p.opts({} as never, { cursor: {} } as never) as unknown as {
      cursor: {
        bind: {
          dblclick: (
            u: unknown,
            t: unknown,
            h: () => void,
          ) => (e: Event) => unknown;
        };
      };
    };
    const reset = vi.fn();
    const handler = opts.cursor.bind.dblclick({}, null, reset);
    expect(handler(new MouseEvent("dblclick"))).toBeNull();
    expect(onResume).toHaveBeenCalledTimes(1);
    expect(reset).not.toHaveBeenCalled();
  });
});

// History mode: a wheel zoom around the cursor ran past the newest sample (the future) or before the
// oldest, and zooming out further only added empty space. The range now stays within the data.
describe("clampToData", () => {
  it("keeps a range inside the data, sliding it back from either end", () => {
    expect(clampToData([8, 14], [0, 10])).toEqual([4, 10]);
    expect(clampToData([-3, 2], [0, 10])).toEqual([0, 5]);
    expect(clampToData([2, 6], [0, 10])).toEqual([2, 6]);
  });
  it("a range wider than the data shows all of it", () => {
    expect(clampToData([-5, 30], [0, 10])).toEqual([0, 10]);
  });
  it("no data yet: unchanged", () => {
    expect(clampToData([2, 6], null)).toEqual([2, 6]);
  });
});

describe("history navigation stays within the data", () => {
  function history() {
    const c = chart();
    const u = c.u as typeof c.u & { data: ArrayLike<number>[] };
    // the time column of a ring of the live desk: a typed array
    u.data = [new Float64Array([0, 2, 4, 6, 8, 10])];
    u.setScale.mockImplementation(
      (_k: string, r: { min: number; max: number }) => {
        u.scales.x = { min: r.min, max: r.max };
      },
    );
    Object.defineProperty(c.over, "getBoundingClientRect", {
      value: () => ({ left: 0, top: 0, width: 100, height: 50 }),
    });
    u.cursor.left = 90; // near the right edge
    return { ...c, u };
  }
  it("zooming out near the newest sample never shows the future, however often", () => {
    const c = history();
    const p = wheelZoomPlugin({ factor: 0.8, live: () => false });
    p.hooks.ready(c.u as never);
    c.u.scales.x = { min: 6, max: 8 };
    for (let i = 0; i < 12; i++) wheel(c.over, 1);
    expect(c.u.scales.x).toEqual({ min: 0, max: 10 });
  });
  it("zooming in keeps inside too", () => {
    const c = history();
    const p = wheelZoomPlugin({ factor: 0.8, live: () => false });
    p.hooks.ready(c.u as never);
    wheel(c.over, -1);
    expect(c.u.scales.x.max).toBeLessThanOrEqual(10);
    expect(c.u.scales.x.min).toBeGreaterThanOrEqual(0);
  });
  it("a middle-drag pan stops at the ends of the data", () => {
    const c = history();
    const p = wheelZoomPlugin({ factor: 0.8, live: () => false });
    p.hooks.ready(c.u as never);
    c.u.scales.x = { min: 2, max: 6 };
    c.over.dispatchEvent(
      new MouseEvent("mousedown", { button: 1, clientX: 50, bubbles: true }),
    );
    document.dispatchEvent(
      new MouseEvent("mousemove", { clientX: -500, bubbles: true }),
    ); // far towards the future
    document.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    expect(c.u.scales.x).toEqual({ min: 6, max: 10 });
  });
});

// uPlot's box zoom starts at 0 px of drag: a click with a pixel of hand jitter zoomed into a sliver (and
// paused the plots). Only a real drag zooms now.
describe("box zoom threshold", () => {
  it("a box zoom needs a real drag, keeping the chart's other drag options", () => {
    const p = wheelZoomPlugin({ factor: 0.8 });
    const o = p.opts(
      {} as never,
      { cursor: { drag: { x: true, y: false } } } as never,
    ) as unknown as {
      cursor: { drag: { x: boolean; y: boolean; dist: number } };
    };
    expect(o.cursor.drag).toEqual({ x: true, y: false, dist: MIN_BOX_ZOOM_PX });
    expect(MIN_BOX_ZOOM_PX).toBeGreaterThanOrEqual(6);
  });
});
