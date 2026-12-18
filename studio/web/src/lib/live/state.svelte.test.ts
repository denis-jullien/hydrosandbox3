import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Link } from "#lib/link/client.ts";
import type {
  LiveDiagnosticsMessage,
  LiveLinkMessage,
  LivePoseMessage,
  LiveRunMessage,
  LiveSamplesMessage,
  LiveTreeMessage,
} from "#lib/link/protocol.ts";
import { Session } from "#lib/link/session.svelte.ts";
import {
  liveStep,
  recorded,
  recordedOf,
  recordedStep,
} from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";
import { LiveState, Ring, RING_MOST, RING_S } from "./state.svelte.ts";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

/** A session on a link of fake sockets, its first socket open, after the open of the record
 *  `minipoc` (the craft messages, then `no tap`). */
function opened() {
  const sockets = fakeSockets();
  const link = new Link("ws://127.0.0.1:8765/ws", sockets.make);
  const session = new Session();
  session.connect(link);
  const socket = sockets.made[0];
  socket.open();
  socket.play(recorded("minipoc"));
  return { session, socket };
}

const FLIGHT = [
  "/fcs/plant/truth:position_ned_m[2]",
  "/fcs/plant/truth:velocity_body_ms[0]",
  "/fcs/plant/truth:roll_rad",
  "/fcs/plant/truth:pitch_rad",
];

// Small messages made by hand.

const link = (
  state: LiveLinkMessage["state"],
  note: string | null = null,
): LiveLinkMessage => ({
  type: "live_link",
  state,
  note,
  since_s: 0,
  source: state === "no tap" ? null : "plant",
  t_s: 0,
});

const run = (epoch: number, run_file = "plant.py"): LiveRunMessage => ({
  ...recordedOf("live_minipoc", "live_run", liveStep("running")),
  epoch,
  run_file,
});

const pose = (epoch: number, step: number, time_s: number) => {
  const message: LivePoseMessage = {
    ...recordedOf("live_minipoc", "live_pose", liveStep("running")),
    epoch,
    step,
    time_s,
  };
  const n = message.frames.length;
  return {
    message,
    arrays: {
      frame_rotations: new Float32Array(n * 9),
      frame_positions: new Float32Array(n * 3),
      body_rotation: new Float32Array(9),
    },
  };
};

/** A batch of `epoch`: each channel of `names` has the times `times` and the values `value`
 *  plus the time. */
function batch(
  epoch: number,
  times: number[],
  names: readonly string[] = FLIGHT.slice(0, 2),
  dropped = 0,
) {
  const n = times.length;
  const message: LiveSamplesMessage = {
    type: "live_samples",
    epoch,
    channels: names.map((name, k) => ({
      name,
      unit: "m",
      first: k * n,
      count: n,
      thinned_by: 1,
      lost: 0,
    })),
    dropped,
    arrays: [
      { name: "time_s", dtype: "f8", shape: [n * names.length] },
      { name: "value", dtype: "f4", shape: [n * names.length] },
    ],
    t_s: 0,
  };
  const all = names.flatMap(() => times);
  return {
    message,
    arrays: {
      time_s: new Float64Array(all),
      value: new Float32Array(all.map((t, k) => t + k)),
    },
  };
}

/** The times from `from` to `to` (both in) at a step of `step` s. */
function seconds(from: number, to: number, step: number): number[] {
  const count = Math.round((to - from) / step) + 1;
  return Array.from({ length: count }, (_, k) => from + k * step);
}

test("each live message is kept: the link, the run, the newest pose with its arrays, the diagnostics and the tree; a reply is not kept here", () => {
  const live = new LiveState();
  expect(live.state).toBe("no tap");
  expect(live.link).toBe(null);
  live.take(link("running"), {});
  expect(live.state).toBe("running");
  live.take(run(0), {});
  expect(live.run?.epoch).toBe(0);
  const first = pose(0, 10, 0.05);
  live.take(first.message, first.arrays);
  const second = pose(0, 20, 0.1);
  live.take(second.message, second.arrays);
  expect(live.pose?.message.step).toBe(20);
  expect(live.pose?.arrays.frame_rotations).toBe(second.arrays.frame_rotations);
  const diagnostics: LiveDiagnosticsMessage = {
    type: "live_diagnostics",
    statuses: [
      {
        name: "hs_plant: notes",
        hardware_id: "hs_plant",
        level: "ok",
        message: "no note",
        values: [],
        stamp_s: 0.1,
      },
    ],
    t_s: 0,
  };
  live.take(diagnostics, {});
  expect(live.diagnostics.map((s) => s.name)).toEqual(["hs_plant: notes"]);
  expect(live.status("hs_plant: notes")?.message).toBe("no note");
  expect(live.status("hs_plant: timing")).toBe(null);
  // the server sends the whole set each time (live.py merges by name): it replaces
  live.take({ ...diagnostics, statuses: [] }, {});
  expect(live.diagnostics).toEqual([]);
  const tree = recordedOf("live_minipoc", "live_tree", liveStep("running"));
  live.take(tree, {});
  expect(live.tree).toBe(tree.nodes);
  live.take(
    {
      type: "live_reply",
      id: 3,
      action: "pause",
      success: true,
      message: "paused",
      t_s: 0,
    },
    {},
  );
  // a reply goes to the command machine of the session, not to the live state
  expect("reply" in live).toBe(false);
});

test("each clear of the rings counts: a new epoch, a new plant, a channel whose time goes back; the dropped batches count from the last clear", () => {
  const live = new LiveState();
  live.take(run(0), {});
  const one = batch(0, [1, 1.005], FLIGHT.slice(0, 2), 4);
  live.take(one.message, one.arrays);
  expect([live.cleared, live.dropped]).toEqual([0, 4]);
  const back = batch(0, [0.005], FLIGHT.slice(0, 2), 1);
  live.take(back.message, back.arrays); // the same epoch: a new plant process
  expect([live.cleared, live.dropped, live.epoch]).toEqual([1, 1, 0]);
  const next = pose(1, 0, 0);
  live.take(next.message, next.arrays);
  expect([live.cleared, live.dropped]).toEqual([2, 0]);
  live.take(run(1, "other.py"), {});
  expect(live.cleared).toBe(2); // the rings were empty since the pose: the samples stay
});

test("a held pose is old in the states stale and no tap only; with no pose nothing is old (a studio with no tap stays as today)", () => {
  const live = new LiveState();
  expect(live.old).toBe(false);
  live.take(link("stale", "no message for 4 s"), {});
  expect(live.old).toBe(false);
  const held = pose(0, 10, 0.05);
  live.take(held.message, held.arrays);
  const states: [LiveLinkMessage["state"], boolean][] = [
    ["no tap", true],
    ["no plant", false],
    ["waiting", false],
    ["running", false],
    ["paused", false],
    ["faulted", false],
    ["stale", true],
  ];
  for (const [state, old] of states) {
    live.take(link(state), {});
    expect(live.old, state).toBe(old);
  }
});

test("a batch goes into one ring for each channel: sim times as float64, values as float32", () => {
  const live = new LiveState();
  const made = batch(0, [0, 0.005, 0.01]);
  live.take(made.message, made.arrays);
  expect([...live.rings.keys()]).toEqual(FLIGHT.slice(0, 2));
  const ring = live.rings.get(FLIGHT[1])!;
  expect(ring.times).toBeInstanceOf(Float64Array);
  expect(ring.values).toBeInstanceOf(Float32Array);
  expect([...ring.times]).toEqual([0, 0.005, 0.01]);
  // the values of the second channel are rows 3 to 5 of the arrays
  expect([...ring.values]).toEqual([...made.arrays.value.subarray(3, 6)]);
  expect(ring.unit).toBe("m");
  expect(ring.lost).toBe(0);
  const version = ring.version;
  const next = batch(0, [0.015]);
  live.take(next.message, next.arrays);
  expect(ring.length).toBe(4);
  expect(ring.version).toBe(version + 1);
});

test("a ring keeps the last 60 s of sim time (design 12.5, the largest window of 8.3)", () => {
  expect(RING_S).toBe(60);
  const live = new LiveState();
  // 80 batches of 1 s at 256 Hz (a step that a float64 holds exactly): 20 480 samples come,
  // the ring keeps the 60 s up to the newest, both ends in
  const step = 1 / 256;
  for (let second = 0; second < 80; second += 1) {
    const made = batch(0, seconds(second, second + 1 - step, step), [
      FLIGHT[0],
    ]);
    live.take(made.message, made.arrays);
  }
  const ring = live.rings.get(FLIGHT[0])!;
  const newest = ring.times[ring.length - 1];
  expect(newest).toBe(80 - step);
  expect(ring.times[0]).toBe(newest - 60);
  expect(ring.length).toBe(60 * 256 + 1);
  // the times stay in order, with no gap
  for (let k = 1; k < ring.length; k += 1)
    expect(ring.times[k] - ring.times[k - 1]).toBe(step);
});

test("a ring has a most count: above it the oldest samples go first", () => {
  const ring = new Ring("x", null);
  // 81 920 samples in 10 s (8192 Hz, 20 batches of 4096): more than the most count, all in 60 s
  const step = 1 / 8192;
  for (let n = 0; n < 20; n += 1) {
    const times = Float64Array.from(
      { length: 4096 },
      (_, k) => (n * 4096 + k) * step,
    );
    ring.push(times, new Float32Array(times));
  }
  expect(ring.length).toBe(RING_MOST);
  const newest = 10 - step;
  expect(ring.times[ring.length - 1]).toBe(newest);
  expect(ring.times[0]).toBe(newest - (RING_MOST - 1) * step);
  expect(ring.values[0]).toBe(Math.fround(newest - (RING_MOST - 1) * step));
});

test("a time that goes back in one channel empties all rings, as the server drops all its held batches (a plant that starts again with the same run file and epoch)", () => {
  const live = new LiveState();
  const first = batch(0, [200, 200.5, 201], FLIGHT.slice(0, 3));
  live.take(first.message, first.arrays);
  // only the first channel comes in the batch of the new plant
  const again = batch(0, [0.005, 0.01], FLIGHT.slice(0, 1));
  live.take(again.message, again.arrays);
  expect([...live.rings.keys()]).toEqual([FLIGHT[0]]);
  expect([...live.rings.get(FLIGHT[0])!.times]).toEqual([0.005, 0.01]);
  // no epoch changed: no mark
  expect(live.reset).toBe(null);
});

test("one batch longer than the most count keeps its newest samples", () => {
  const ring = new Ring("x", null);
  const times = Float64Array.from({ length: RING_MOST + 100 }, (_, k) => k);
  ring.push(
    times.map((t) => t / 4096),
    new Float32Array(times),
  );
  expect(ring.length).toBe(RING_MOST);
  expect(ring.values[0]).toBe(100);
  expect(ring.values[ring.length - 1]).toBe(RING_MOST + 99);
});

test("a new plant with a new run file and the same epoch number: its samples that came before its run stay", () => {
  const live = new LiveState();
  live.take(run(0, "first.py"), {});
  const old = batch(0, [10, 10.005]);
  live.take(old.message, old.arrays);
  // the new plant: its pose (epoch 0 again), its first batch, then its run
  const first = pose(0, 0, 0);
  live.take(first.message, first.arrays);
  const fresh = batch(0, [0.005, 0.01]);
  live.take(fresh.message, fresh.arrays);
  live.take(run(0, "second.py"), {});
  expect([...live.rings.get(FLIGHT[0])!.times]).toEqual([0.005, 0.01]);
  expect(live.resetMark).toBe("reset at epoch 0");
  // a new run file with no new samples before it: the old samples go
  const more = batch(0, [0.015]);
  live.take(more.message, more.arrays);
  live.take(run(0, "third.py"), {});
  expect(live.rings.size).toBe(0);
});

test("a batch of an older epoch after a newer pose is dropped: the epoch and the mark do not go back", () => {
  const live = new LiveState();
  live.take(run(0), {});
  const old = batch(0, [1, 1.005]);
  live.take(old.message, old.arrays);
  const next = pose(1, 0, 0);
  live.take(next.message, next.arrays);
  const late = batch(0, [1.01, 1.015], FLIGHT.slice(0, 2), 2);
  live.take(late.message, late.arrays);
  expect(live.epoch).toBe(1);
  expect(live.resetMark).toBe("reset at epoch 1");
  expect(live.rings.size).toBe(0);
  // the batches dropped before the late batch are older than it: no hole in the plot data of
  // epoch 1
  expect(live.dropped).toBe(0);
});

test("a new epoch empties the rings and keeps the mark `reset at epoch N`; the first epoch has no mark", () => {
  const live = new LiveState();
  live.take(run(0), {});
  const made = batch(0, [0, 0.005]);
  live.take(made.message, made.arrays);
  expect(live.epoch).toBe(0);
  expect(live.reset).toBe(null);
  expect(live.resetMark).toBe(null);
  // the pose of the new epoch can come one message before its run: its epoch wins
  const next = pose(1, 0, 0);
  live.take(next.message, next.arrays);
  expect(live.epoch).toBe(1);
  expect(live.rings.size).toBe(0);
  expect(live.reset).toBe(1);
  expect(live.resetMark).toBe("reset at epoch 1");
  live.take(run(1), {});
  expect(live.reset).toBe(1);
  const later = batch(1, [0.005]);
  live.take(later.message, later.arrays);
  expect(live.rings.get(FLIGHT[0])?.length).toBe(1);
  // a new run file is a new plant: the rings go, the mark names its epoch
  live.take(run(0, "other.py"), {});
  expect(live.rings.size).toBe(0);
  expect(live.resetMark).toBe("reset at epoch 0");
});

test("the batches that the server dropped for this page are counted", () => {
  const live = new LiveState();
  const first = batch(0, [0], FLIGHT.slice(0, 1), 3);
  live.take(first.message, first.arrays);
  const second = batch(0, [0.1], FLIGHT.slice(0, 1), 2);
  live.take(second.message, second.arrays);
  expect(live.dropped).toBe(5);
});

test("the session gives each live message to its live state, and a new session starts it again", () => {
  const { session, socket } = opened();
  // the record minipoc ends with the open of a page with no tap
  expect(session.live.state).toBe("no tap");
  expect(session.live.tree.map((n) => n.id)).toEqual(["s/live"]);
  socket.play(recorded("live_minipoc", liveStep("running")));
  expect(session.live.state).toBe("running");
  expect(session.live.rings.size).toBe(4);
  // the craft tree does not change: LIVE is apart
  expect(session.tree.map((n) => n.label)).toEqual([
    "SOURCES",
    "CRAFT",
    "SOLVE",
    "RESULTS",
  ]);
  socket.play([
    {
      message: { ...recordedOf("minipoc", "session"), t_s: 1 },
      frames: [],
    },
  ]);
  expect(session.live.link).toBe(null);
  expect(session.live.run).toBe(null);
  expect(session.live.pose).toBe(null);
  expect(session.live.rings.size).toBe(0);
  expect(session.live.tree).toEqual([]);
});

test("the recorded stream of a real tap: each step gives the state that the tap sent", () => {
  const { session, socket } = opened();
  const live = session.live;
  const play = (name: Parameters<typeof liveStep>[0]) =>
    socket.play(recordedStep("live_minipoc", liveStep(name)));

  play("no plant");
  expect(live.state).toBe("no plant");
  expect(live.pose).toBe(null);

  play("waiting");
  expect(live.state).toBe("waiting");
  expect(live.link?.note).toBe("waits for the first command");
  expect(live.run?.match).toBe("same");
  expect(live.pose?.message.step).toBe(0);
  expect(live.pose?.arrays.frame_rotations).toHaveLength(
    live.pose!.message.frames.length * 9,
  );

  play("running");
  expect(live.state).toBe("running");
  expect([...live.rings.keys()].sort()).toEqual([...FLIGHT].sort());
  for (const ring of live.rings.values()) {
    expect(ring.length).toBeGreaterThan(0);
    for (let k = 1; k < ring.length; k += 1)
      expect(ring.times[k]).toBeGreaterThanOrEqual(ring.times[k - 1]);
  }
  expect(live.epoch).toBe(0);
  expect(live.reset).toBe(null);

  play("paused");
  expect(live.state).toBe("paused");
  expect(live.pose?.message.time_s).toBeCloseTo(3.045, 9);

  play("step 4");
  expect(live.pose?.message.time_s).toBeCloseTo(3.065, 9);
  play("resumed");
  play("running again");
  expect(live.state).toBe("running");
  // the last pose of epoch 0 in the cut record (not the pose of the reset command)
  expect(live.pose?.message.time_s).toBeCloseTo(5.06, 9);
  const kept = live.rings.get(FLIGHT[0])!.length;
  expect(kept).toBeGreaterThan(0);

  play("reset");
  // the pose of epoch 1 comes before its run: the rings go at once
  expect(live.pose?.message.epoch).toBe(1);
  expect(live.pose?.message.step).toBe(0);
  expect(live.epoch).toBe(1);
  expect(live.rings.size).toBe(0);
  expect(live.resetMark).toBe("reset at epoch 1");

  play("waiting in epoch 1");
  expect(live.state).toBe("waiting");
  play("running in epoch 1");
  expect(live.state).toBe("running");
  expect(live.rings.get(FLIGHT[0])!.times[0]).toBeLessThan(0.1);
  expect(live.resetMark).toBe("reset at epoch 1");
  expect(live.old).toBe(false);

  play("stale");
  expect(live.state).toBe("stale");
  expect(live.link?.note).toBe("no message for 5 s");
  expect(live.old).toBe(true);

  play("no tap");
  expect(live.state).toBe("no tap");
  expect(live.old).toBe(true);
  // the server keeps the last pose as an old pose (12.5): the page keeps it too
  expect(live.pose?.message.epoch).toBe(1);
  expect(live.pose?.message.step).toBe(412);
  expect(live.dropped).toBe(0);
  const tree = recordedOf("live_minipoc", "live_tree");
  expect(live.tree).toEqual(tree.nodes);
});

test("a live_tree message replaces the rows of LIVE", () => {
  const live = new LiveState();
  const message: LiveTreeMessage = recordedOf(
    "live_minipoc",
    "live_tree",
    liveStep("waiting"),
  );
  live.take(message, {});
  live.take({ ...message, nodes: [] }, {});
  expect(live.tree).toEqual([]);
});
