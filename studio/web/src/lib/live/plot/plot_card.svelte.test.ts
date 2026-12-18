// copied from fcs-webgui controller-view d4365cf, src/lib/workspace/PlotPanel.svelte.test.ts and src/lib/workspace/PlotLiveControls.svelte.test.ts
// The Flight card of the live desk (design 8.3): four charts, the windows 10, 30 and 60 s,
// the history pill, the reset mark. uPlot needs a canvas: the charts are the stub.
import { flushSync, mount, unmount } from "svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./Chart.svelte", async () => ({
  default: (await import("#lib/testing/ChartStub.svelte")).default,
}));

import { Link } from "#lib/link/client.ts";
import type { LiveSamplesMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import {
  liveStep,
  recorded,
  recordedStep,
  type LiveStep,
} from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";
import PlotCard from "./PlotCard.svelte";
import { FLIGHT } from "./plot_group.ts";
import { PLOT_WINDOW_KEY } from "./plot_view.svelte.ts";

type Props = Record<string, unknown> & {
  xRange: [number, number];
  live: boolean;
  active: boolean;
  onLiveZoom: (factor: number) => void;
  onResume: () => void;
  onZoom: (range: [number, number]) => void;
  onInteract: () => void;
};
const chartProps = (label = "down") =>
  (globalThis as { __chartProps?: Map<string, Props> }).__chartProps!.get(
    label,
  )!;

let destroy: (() => void) | null = null;
let link: Link | null = null;
beforeEach(() => {
  localStorage.clear();
  (globalThis as { __chartProps?: unknown }).__chartProps = new Map();
});
afterEach(() => {
  destroy?.();
  destroy = null;
  link?.close();
  link = null;
  document.body.innerHTML = "";
});

function render(steps: LiveStep[], visible = true) {
  const sockets = fakeSockets();
  const session = new Session();
  link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  session.connect(link);
  const socket = sockets.made[0];
  socket.open();
  socket.play(recorded("minipoc"));
  const play = (step: LiveStep) => {
    socket.play(recordedStep("live_minipoc", liveStep(step)));
    flushSync();
  };
  for (const step of steps) play(step);
  const props = $state({ visible });
  const onclose = vi.fn();
  const target = document.createElement("div");
  document.body.appendChild(target);
  const c = mount(PlotCard, {
    target,
    props: {
      get live() {
        return session.live;
      },
      get visible() {
        return props.visible;
      },
      onclose,
    },
  });
  flushSync();
  destroy = () => {
    unmount(c);
    target.remove();
  };
  return { props, target, play, onclose, session };
}

const RUNNING: LiveStep[] = ["no plant", "waiting", "running"];

/** A batch of one sample on the first channel of the Flight card, made by hand. */
function samples(
  epoch: number,
  times: number[],
  dropped: number,
  lost: number,
): LiveSamplesMessage {
  return {
    type: "live_samples",
    epoch,
    channels: [
      {
        name: FLIGHT.series[0].key,
        unit: "m",
        first: 0,
        count: times.length,
        thinned_by: 1,
        lost,
      },
    ],
    dropped,
    arrays: [
      { name: "time_s", dtype: "f8", shape: [times.length] },
      { name: "value", dtype: "f4", shape: [times.length] },
    ],
    t_s: 0,
  };
}

describe("the Flight card", () => {
  it("has a chart for each of its four channels, with the ring of the channel", () => {
    const { session } = render(RUNNING);
    expect(document.querySelector("[data-card] h2")?.textContent).toContain(
      "Flight",
    );
    for (const series of FLIGHT.series) {
      const props = chartProps(series.label);
      expect(props.unit).toBe(series.unit);
      expect(props.ring).toBe(session.live.rings.get(series.key));
    }
  });

  it("live: the x range ends at the newest sample, the window long (30 s at the start)", () => {
    const { session } = render(RUNNING);
    const times = session.live.rings.get(FLIGHT.series[0].key)!.times;
    const newest = times[times.length - 1];
    expect(chartProps().xRange[1]).toBe(newest);
    // less than 30 s of data: the range starts at the oldest sample
    expect(chartProps().xRange[0]).toBe(times[0]);
    expect(chartProps().live).toBe(true);
  });

  it("draws only while visible (caught up when shown), and not while the card is small", () => {
    const { props, target } = render(RUNNING, false);
    expect(chartProps().active).toBe(false);
    props.visible = true;
    flushSync();
    expect(chartProps().active).toBe(true);
    target.querySelector<HTMLButtonElement>("[data-card-title]")!.click();
    flushSync();
    expect(chartProps().active).toBe(false);
  });

  it("in history mode: a pill says so and how far behind; it returns to live", () => {
    const { target } = render(RUNNING);
    const pill = () =>
      target.querySelector<HTMLButtonElement>(
        'button[aria-label="Back to live"]',
      );
    expect(pill()).toBe(null);
    chartProps().onZoom([0.5, 1.5]);
    flushSync();
    expect(chartProps().live).toBe(false);
    expect(chartProps().xRange).toEqual([0.5, 1.5]);
    expect(pill()!.textContent).toMatch(/s behind/);
    pill()!.click();
    flushSync();
    expect(chartProps().live).toBe(true);
    expect(pill()).toBe(null);
  });

  it("hands the charts its live zoom and its double-click resume", () => {
    const { target } = render(RUNNING);
    chartProps().onInteract();
    flushSync();
    expect(chartProps().live).toBe(false);
    chartProps().onResume();
    flushSync();
    expect(chartProps().live).toBe(true);
    chartProps().onLiveZoom(0.8);
    flushSync();
    const current = target.querySelector('[aria-current="true"]');
    expect(current?.textContent?.replace(/\s/g, "")).toBe("24s");
  });

  it("the windows 10, 30 and 60 s; the choice is kept by the browser", () => {
    const { target, session } = render(RUNNING);
    const windows = [
      ...target.querySelectorAll<HTMLButtonElement>("[data-window]"),
    ];
    expect(windows.map((b) => b.textContent?.trim())).toEqual([
      "10 s",
      "30 s",
      "60 s",
    ]);
    expect(windows[1].getAttribute("aria-pressed")).toBe("true");
    windows[0].click();
    flushSync();
    expect(windows[0].getAttribute("aria-pressed")).toBe("true");
    expect(localStorage.getItem(`${PLOT_WINDOW_KEY}.flight`)).toBe("10");
    const times = session.live.rings.get(FLIGHT.series[0].key)!.times;
    const newest = times[times.length - 1];
    // the record has 3 s of samples here: the range starts at the oldest
    expect(chartProps().xRange).toEqual([
      Math.max(times[0], newest - 10),
      newest,
    ]);
  });

  it("paused: the plot holds; a step moves it 4 steps", () => {
    const { play } = render([...RUNNING, "paused"]);
    expect(chartProps().xRange[1]).toBeCloseTo(3.045, 9);
    play("step 4");
    expect(chartProps().xRange[1]).toBeCloseTo(3.065, 9);
  });

  it("a reset: the mark at the left end of the card, the rings of the new epoch", () => {
    const { target, play, session } = render([
      ...RUNNING,
      "paused",
      "step 4",
      "resumed",
      "running again",
    ]);
    expect(target.querySelector("[data-reset-mark]")).toBe(null);
    play("reset");
    expect(target.querySelector("[data-reset-mark]")?.textContent).toBe(
      "reset at epoch 1",
    );
    expect(chartProps().ring).toBe(undefined);
    play("waiting in epoch 1");
    play("running in epoch 1");
    expect(chartProps().ring).toBe(
      session.live.rings.get(FLIGHT.series[0].key),
    );
    expect(chartProps().xRange[0]).toBeLessThan(0.1);
  });

  it("a reset in history mode goes back to live: the range of the old epoch has no meaning", () => {
    const { play } = render([
      ...RUNNING,
      "paused",
      "step 4",
      "resumed",
      "running again",
    ]);
    chartProps().onZoom([0.5, 1.5]);
    flushSync();
    expect(chartProps().live).toBe(false);
    play("reset");
    expect(chartProps().live).toBe(true);
  });

  it("a channel whose time goes back in history mode goes back to live, with no new epoch (final review P7)", () => {
    const { play, session } = render(RUNNING);
    chartProps().onZoom([0.5, 1.5]);
    flushSync();
    expect(chartProps().live).toBe(false);
    const epoch = session.live.epoch!;
    // a new plant process with the same run file and epoch: its first time is near 0
    session.live.take(samples(epoch, [0.005], 0, 0), {
      time_s: new Float64Array([0.005]),
      value: new Float32Array([0]),
    });
    flushSync();
    expect(session.live.epoch).toBe(epoch);
    expect(chartProps().live).toBe(true);
  });

  it("a quiet line says the batches that the server did not send and the records that the tap lost (final review P8)", () => {
    const { target, play, session } = render(RUNNING);
    expect(target.querySelector("[data-plot-holes]")).toBe(null);
    const ring = session.live.rings.get(FLIGHT.series[0].key)!;
    const last = ring.times[ring.length - 1];
    session.live.take(samples(session.live.epoch!, [last + 0.005], 3, 2), {
      time_s: new Float64Array([last + 0.005]),
      value: new Float32Array([0]),
    });
    flushSync();
    expect(target.querySelector("[data-plot-holes]")?.textContent).toBe(
      "3 batches not shown · 2 records lost",
    );
    // a reset empties the plot data: no hole of the earlier epoch is shown
    play("paused");
    play("step 4");
    play("resumed");
    play("running again");
    play("reset");
    expect(target.querySelector("[data-plot-holes]")).toBe(null);
  });

  it("its close button calls onclose", () => {
    const { target, onclose } = render(RUNNING);
    target
      .querySelector<HTMLButtonElement>('button[aria-label="Close Flight"]')!
      .click();
    expect(onclose).toHaveBeenCalledTimes(1);
  });
});
