// copied from fcs-webgui controller-view d4365cf, src/lib/workspace/plotGroup.test.ts
import { describe, expect, it } from "vitest";
import { Link } from "#lib/link/client.ts";
import type { LivePoseMessage } from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import type { LiveState } from "#lib/live/state.svelte.ts";
import {
  liveStep,
  recorded,
  recordedStep,
  type LiveStep,
} from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";
import {
  FLIGHT,
  PLOT_LINE,
  cardData,
  chartColours,
  chartData,
  plotGroup,
  plotTitle,
} from "./plot_group.ts";

describe("plot title", () => {
  const series = [
    { key: "h", label: "Height", unit: "m" },
    { key: "r", label: "Range", unit: "m" },
    { key: "v", label: "Speed", unit: "m/s" },
  ];
  it("its title, else its series' labels joined", () => {
    expect(plotTitle({ id: "a", series, title: "  Flight  " }, 0)).toBe(
      "Flight",
    );
    expect(plotTitle({ id: "a", series }, 0)).toBe("Height · Range · Speed");
    expect(plotTitle({ id: "a", series, title: "" }, 0)).toBe(
      "Height · Range · Speed",
    );
  });
  it("each label once; an empty plot by its place", () => {
    expect(
      plotTitle(
        {
          id: "a",
          series: [series[0], { key: "h2", label: "Height", unit: "m" }],
        },
        0,
      ),
    ).toBe("Height");
    expect(plotTitle({ id: "b", series: [] }, 2)).toBe("Plot 3");
  });
});

describe("plot chart configuration", () => {
  it("a y scale per unit (auto unless a range is set), an axis per unit, bands between series", () => {
    const g = plotGroup({
      id: "c",
      series: [
        { key: "pos", label: "Position", unit: "rad", bandWith: "cmd" },
        { key: "cmd", label: "Command", unit: "rad" },
        { key: "v", label: "Speed", unit: "m/s" },
      ],
      scales: { "m/s": { range: [0, 15] } },
    });
    expect(g.scales).toEqual({
      rad: { auto: true },
      "m/s": { auto: false, range: [0, 15] },
    });
    expect(g.axes).toEqual([
      { scale: "rad", label: "rad" },
      { scale: "m/s", label: "m/s" },
    ]);
    expect(g.bands.map((b) => b.series)).toEqual([[1, 2]]);
    expect(g.series.map((s) => s.scale)).toEqual(["rad", "rad", "m/s"]);
    expect(g.series.map((s) => s.color)).toEqual([
      PLOT_LINE,
      PLOT_LINE,
      PLOT_LINE,
    ]);
  });

  it("chart data: the time column, then the values, as views of the ring (no copy); no ring: empty columns", () => {
    const times = new Float64Array([0, 0.005, 0.01]);
    const values = new Float32Array([1, 2, 3]);
    const data = chartData({ times, values });
    expect(data[0]).toBe(times);
    expect(data[1]).toBe(values);
    const none = chartData(undefined);
    expect(none.map((column) => column.length)).toEqual([0, 0]);
  });
});

// The live desk (design 8.3): the Flight card has four series with fixed names.
describe("the Flight card", () => {
  it("has the four channels of design 8.3, with their units (SI, as the tap sends them)", () => {
    expect(FLIGHT.title).toBe("Flight");
    expect(
      FLIGHT.series.map(({ key, label, unit }) => [key, label, unit]),
    ).toEqual([
      ["/fcs/plant/truth:position_ned_m[2]", "down", "m"],
      ["/fcs/plant/truth:velocity_body_ms[0]", "forward", "m/s"],
      ["/fcs/plant/truth:roll_rad", "roll", "rad"],
      ["/fcs/plant/truth:pitch_rad", "pitch", "rad"],
    ]);
    expect(plotGroup(FLIGHT).axes.map((axis) => axis.label)).toEqual([
      "m",
      "m/s",
      "rad",
    ]);
  });

  it("reads its colours from the tokens of the page", () => {
    const tokens: Record<string, string> = {
      "--accent": " #1c58c7",
      "--panel-muted": "#55606e",
      "--grid-line": "#1b2430",
      "--grid-major-alpha": "0.15",
      "--font": '"IBM Plex Sans", system-ui',
    };
    const colours = chartColours((name) => tokens[name] ?? "");
    expect(colours).toEqual({
      line: "#1c58c7",
      axis: "#55606e",
      grid: "rgba(27, 36, 48, 0.15)",
      font: '11px "IBM Plex Sans", system-ui',
    });
  });

  // The data of the card from the recorded stream of a real tap, step by step, through the
  // link and the session of the page.
  function played(...steps: LiveStep[]) {
    const sockets = fakeSockets();
    const session = new Session();
    session.connect(new Link("ws://127.0.0.1:8765/ws", sockets.make));
    const socket = sockets.made[0];
    socket.open();
    socket.play(recorded("minipoc"));
    const play = (step: LiveStep) =>
      socket.play(recordedStep("live_minipoc", liveStep(step)));
    for (const step of steps) play(step);
    return { live: session.live, play };
  }
  const newestPose = (live: LiveState) =>
    (live.pose?.message as LivePoseMessage).time_s;

  it("running: four series in the order of the card, each with its samples up to the newest pose", () => {
    const { live } = played("no plant", "waiting", "running");
    const card = cardData(plotGroup(FLIGHT), live);
    expect(card.series.map((s) => s.key)).toEqual(
      FLIGHT.series.map((s) => s.key),
    );
    for (const s of card.series) {
      expect(s.length).toBeGreaterThan(100);
      expect(s.data[0]).toHaveLength(s.length);
      expect(s.data[1]).toHaveLength(s.length);
      // the batches come at 10 Hz, the poses at 50 Hz: the newest sample is within 0.1 s
      expect(s.newest).not.toBe(null);
      expect(newestPose(live) - s.newest!).toBeLessThan(0.1 + 1e-9);
      expect(s.newest!).toBeLessThanOrEqual(newestPose(live) + 1e-9);
    }
    // a MiniPOC in trim: the forward speed is near its trim speed, the pitch is small
    const forward = card.series[1];
    const pitch = card.series[3];
    expect(forward.latest!).toBeGreaterThan(1);
    expect(Math.abs(pitch.latest!)).toBeLessThan(0.5);
    expect(card.mark).toBe(null);
  });

  it("paused, then step 4: the newest sample is the time of the pause, then 4 steps later", () => {
    const { live, play } = played("no plant", "waiting", "running", "paused");
    const paused = cardData(plotGroup(FLIGHT), live);
    for (const s of paused.series) expect(s.newest).toBeCloseTo(3.045, 9);
    play("step 4");
    expect(live.state).toBe("paused");
    const stepped = cardData(plotGroup(FLIGHT), live);
    for (const s of stepped.series) expect(s.newest).toBeCloseTo(3.065, 9);
  });

  it("reset: the samples of epoch 0 go and the mark says the epoch; the samples of epoch 1 start at 0 s", () => {
    const { live } = played(
      "no plant",
      "waiting",
      "running",
      "paused",
      "step 4",
      "resumed",
      "running again",
      "reset",
    );
    const reset = cardData(plotGroup(FLIGHT), live);
    expect(reset.mark).toBe("reset at epoch 1");
    expect(reset.series.map((s) => s.length)).toEqual([0, 0, 0, 0]);
    expect(reset.series.map((s) => s.newest)).toEqual([null, null, null, null]);
    const again = cardData(
      plotGroup(FLIGHT),
      played(
        "no plant",
        "waiting",
        "running",
        "paused",
        "step 4",
        "resumed",
        "running again",
        "reset",
        "waiting in epoch 1",
        "running in epoch 1",
      ).live,
    );
    expect(again.mark).toBe("reset at epoch 1");
    for (const s of again.series) {
      expect(s.data[0][0]).toBeLessThan(0.1);
      expect(s.newest!).toBeGreaterThan(1.9);
      expect(s.newest!).toBeLessThanOrEqual(2.06 + 1e-9);
    }
  });
});
