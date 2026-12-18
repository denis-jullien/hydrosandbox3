// The draw rule of a chart (Chart.svelte) at its seam with uPlot: uPlot is a stand-in that keeps
// each call; the animation frames are a queue that the test runs.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

/** The calls of each stand-in of uPlot. */
const made = vi.hoisted(() => [] as FakePlot[]);
type FakePlot = {
  data: ArrayLike<number>[];
  setData: ReturnType<typeof vi.fn>;
  setScale: ReturnType<typeof vi.fn>;
  destroyed: boolean;
};

vi.mock("uplot", () => {
  class Plot {
    data: ArrayLike<number>[];
    over = document.createElement("div");
    cursor = { idx: null as number | null, left: -1 };
    scales = { x: { min: 0, max: 1 } };
    setData = vi.fn((data: ArrayLike<number>[]) => {
      this.data = data;
    });
    setScale = vi.fn();
    destroyed = false;
    constructor(_options: unknown, data: ArrayLike<number>[]) {
      this.data = data;
      made.push(this as unknown as FakePlot);
    }
    batch(fn: () => void) {
      fn();
    }
    setSize() {}
    destroy() {
      this.destroyed = true;
    }
  }
  return { default: Plot };
});

import { Ring } from "#lib/live/state.svelte.ts";
import Chart from "./Chart.svelte";

let frames: Map<number, FrameRequestCallback>;
let next = 1;
beforeEach(() => {
  made.length = 0;
  frames = new Map();
  vi.stubGlobal("requestAnimationFrame", (call: FrameRequestCallback) => {
    const id = next++;
    frames.set(id, call);
    return id;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

/** Run the animation frames that wait. */
function frame() {
  const waiting = [...frames.values()];
  frames.clear();
  for (const call of waiting) call(0);
}

function ringOf(times: number[]) {
  const ring = new Ring("/fcs/plant/truth:roll_rad", "rad");
  ring.push(
    new Float64Array(times),
    new Float32Array(times.map((t) => t * 0.01)),
  );
  return ring;
}

function mounted(ring: Ring | undefined, active = true) {
  const props = $state({
    ring,
    active,
    xRange: [0, 1] as [number, number],
  });
  const chart = mount(Chart, {
    target: document.body,
    props: {
      get ring() {
        return props.ring;
      },
      get active() {
        return props.active;
      },
      get xRange() {
        return props.xRange;
      },
      label: "roll",
      unit: "rad",
      syncKey: "test",
      live: true,
    },
  });
  flushSync();
  frame();
  const plot = made[0];
  return { props, plot, chart, draws: () => plot.setData.mock.calls.length };
}

test("two batches before one frame give one setData, with the columns of the ring at the draw", () => {
  const ring = ringOf([0, 0.1]);
  const { plot, draws } = mounted(ring);
  const before = draws();
  ring.push(new Float64Array([0.2]), new Float32Array([1]));
  ring.push(new Float64Array([0.3]), new Float32Array([2]));
  flushSync();
  expect(draws()).toBe(before);
  frame();
  expect(draws()).toBe(before + 1);
  const [times, values] = plot.setData.mock.lastCall![0] as [
    Float64Array,
    Float32Array,
  ];
  expect(times).toBeInstanceOf(Float64Array);
  expect(values).toBeInstanceOf(Float32Array);
  expect([...times]).toEqual([0, 0.1, 0.2, 0.3]);
  // the views of the ring: no copy
  expect(times.buffer).toBe(ring.times.buffer);
});

test("no change: no draw", () => {
  const { draws } = mounted(ringOf([0, 0.1]));
  const before = draws();
  flushSync();
  frame();
  frame();
  expect(draws()).toBe(before);
});

test("an inactive chart does not draw; it draws one time when it becomes active", () => {
  const ring = ringOf([0, 0.1]);
  const { props, draws } = mounted(ring, false);
  expect(draws()).toBe(0);
  ring.push(new Float64Array([0.2]), new Float32Array([1]));
  flushSync();
  frame();
  expect(draws()).toBe(0);
  props.active = true;
  flushSync();
  frame();
  expect(draws()).toBe(1);
});

test("a new x range draws; a ring that goes (a new epoch) gives empty columns", () => {
  const { props, plot, draws } = mounted(ringOf([0, 0.1]));
  const before = draws();
  props.xRange = [0.05, 0.1];
  flushSync();
  frame();
  expect(draws()).toBe(before + 1);
  expect(plot.setScale).toHaveBeenLastCalledWith("x", {
    min: 0.05,
    max: 0.1,
  });
  props.ring = undefined;
  flushSync();
  frame();
  const columns = plot.setData.mock.lastCall![0] as ArrayLike<number>[];
  expect(columns.map((c) => c.length)).toEqual([0, 0]);
});

test("an unmount cancels the frame that waits and destroys the plot", () => {
  const ring = ringOf([0, 0.1]);
  const { plot, chart } = mounted(ring);
  ring.push(new Float64Array([0.2]), new Float32Array([1]));
  flushSync();
  expect(frames.size).toBe(1);
  unmount(chart);
  expect(frames.size).toBe(0);
  expect(plot.destroyed).toBe(true);
});
