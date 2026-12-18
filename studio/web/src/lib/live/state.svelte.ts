// The state of the live desk in the page (design 8.5 of the live desk): what the server sent of
// the plant in this session. The session (link/session.svelte.ts) holds one `LiveState` and
// gives it each live message (protocol 6, design 12.4). The page computes no state, no pose and
// no Euler angle: it keeps what the messages give. The tree card, the panels, the band, the foot
// line and the view read it.
//
// The plot samples go into one `Ring` for each channel: the sim times (float64) and the values
// (float32) of the last `RING_S` of sim time. A new epoch (or a new run file) empties the rings
// and keeps the mark "reset at epoch N" for the plot cards (design 8.2). A channel whose time
// goes back (a new plant process) empties all rings, as the server drops its held batches
// (`live.py` `_hold_samples`). A batch of an epoch older than the epoch of now is dropped: a
// newer pose can pass older batches in the queue of a slow page (latest wins, design 12.5).
import { SvelteMap } from "svelte/reactivity";
import type {
  Arrays,
  LiveDiagnosticsMessage,
  LiveLinkMessage,
  LiveLinkState,
  LiveMessage,
  LivePoseMessage,
  LiveRunMessage,
  TreeNode,
} from "#lib/link/protocol.ts";

/** The sim time that a ring keeps, s: the largest window of a plot card (design 8.3: 10, 30,
 *  60 s), as the server holds the batches of the last 60 s of the epoch (design 12.5). */
export const RING_S = 60;
/** The first size of the arrays of a ring, samples (no source). The arrays grow two times at
 *  each step, up to `RING_MOST`. */
export const RING_START = 1024;
/** The most samples that a ring keeps (no source): 60 s at 1092 Hz. Above it, the oldest
 *  samples go first. 768 KiB for each channel (8 + 4 bytes a sample). */
export const RING_MOST = 65536;

/** A status of `live_diagnostics`. */
export type Status = LiveDiagnosticsMessage["statuses"][number];

/** The arrays of a `live_pose` (design 12.4), as the link gives them. */
export type PoseArrays = {
  /** (n, 3, 3), one for each name of `frames`, body axes. */
  frame_rotations: Float32Array;
  /** (n, 3), body axes, m. */
  frame_positions: Float32Array;
  /** (3, 3), body to NED. */
  body_rotation: Float32Array;
};

/** The newest pose with its arrays. */
export type LivePose = { message: LivePoseMessage; arrays: PoseArrays };

/** The first index from `start` to `end` whose time is `limit` or more (the times are in
 *  order). */
function firstFrom(
  times: Float64Array,
  start: number,
  end: number,
  limit: number,
): number {
  let low = start;
  let high = end;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (times[middle] < limit) low = middle + 1;
    else high = middle;
  }
  return low;
}

/**
 * The samples of one channel: the last `RING_S` s of sim time, at most `RING_MOST` samples.
 * The data is one block in the arrays (an offset and a length, no wrap): `times` and `values`
 * are views with no copy, for a plot. A batch is copied in bulk; the arrays grow two times when
 * they are full, and the block moves to the start when it reaches the end. `version` counts
 * the changes: a reader of the views reads it to see a change (the arrays change in place).
 */
export class Ring {
  /** The channel name, `<topic>:<field path>`. */
  readonly name: string;
  /** The unit of the channel, or null. */
  unit: string | null;
  /** The records that the tap lost on this topic, summed over the batches since the ring was
   *  made; null when the tap cannot count them. The Flight card shows it. */
  lost: number | null = 0;
  /** The count of the changes of the samples. */
  version = $state(0);
  private time = new Float64Array(RING_START);
  private value = new Float32Array(RING_START);
  private start = 0;
  private end = 0;

  constructor(name: string, unit: string | null) {
    this.name = name;
    this.unit = unit;
  }

  /** The count of the samples. */
  get length(): number {
    return this.end - this.start;
  }

  /** The sim times, s, oldest first (a view). */
  get times(): Float64Array {
    return this.time.subarray(this.start, this.end);
  }

  /** The values (a view), in the order of `times`. */
  get values(): Float32Array {
    return this.value.subarray(this.start, this.end);
  }

  /** Add the samples `times`, `values` (the times in order). A first time below the newest
   *  time of the ring empties the ring first: the times of a ring stay in order (`LiveState`
   *  empties all rings before, for a plant that starts again). */
  push(times: Float64Array, values: Float32Array): void {
    let count = times.length;
    if (count === 0) return;
    if (this.end > this.start && times[0] < this.time[this.end - 1])
      this.start = this.end = 0;
    if (count > RING_MOST) {
      times = times.subarray(count - RING_MOST);
      values = values.subarray(count - RING_MOST);
      count = RING_MOST;
    }
    // the oldest go when the ring would hold more than its most count
    const over = this.length + count - RING_MOST;
    if (over > 0) this.start += over;
    if (this.end + count > this.time.length) this.room(this.length + count);
    this.time.set(times, this.end);
    this.value.set(values, this.end);
    this.end += count;
    const newest = this.time[this.end - 1];
    this.start = firstFrom(this.time, this.start, this.end, newest - RING_S);
    this.version += 1;
  }

  /** No samples. */
  clear(): void {
    this.start = this.end = 0;
    this.version += 1;
  }

  /** Room for `needed` samples from the start of the arrays: the block moves to the start, in
   *  larger arrays when the arrays are too small. */
  private room(needed: number): void {
    let size = this.time.length;
    while (size < needed) size *= 2;
    size = Math.min(size, RING_MOST);
    const time = size === this.time.length ? this.time : new Float64Array(size);
    const value =
      size === this.value.length ? this.value : new Float32Array(size);
    if (time === this.time) {
      time.copyWithin(0, this.start, this.end);
      value.copyWithin(0, this.start, this.end);
    } else {
      time.set(this.time.subarray(this.start, this.end));
      value.set(this.value.subarray(this.start, this.end));
    }
    this.end -= this.start;
    this.start = 0;
    this.time = time;
    this.value = value;
  }
}

export class LiveState {
  /** The newest `live_link`; null before the first one of this session (the server sends one
   *  at the open: `no tap` when no tap is linked). */
  link = $state.raw<LiveLinkMessage | null>(null);
  /** The newest `live_run`, or null. */
  run = $state.raw<LiveRunMessage | null>(null);
  /** The newest pose with its arrays, or null. It stays at `no tap`: the server keeps the last
   *  pose as an old pose (design 12.5). */
  pose = $state.raw<LivePose | null>(null);
  /** The statuses of the plant and of the other nodes, the newest of each name, in the order of
   *  their first arrival. The server sends the whole set each time (`live.py`): it replaces. */
  diagnostics = $state.raw<readonly Status[]>([]);
  /** The rows of the section LIVE of the tree (the server makes them). A reply to a command
   *  goes to the command machine (`session.command`), not here. */
  tree = $state.raw<TreeNode[]>([]);
  /** The samples by channel name. */
  readonly rings = new SvelteMap<string, Ring>();
  /** The epoch of the newest run, pose or batch; null before the first. */
  epoch = $state<number | null>(null);
  /** The epoch at which the rings were emptied the last time (a reset, or a new plant), or
   *  null: no reset was seen in this session. */
  reset = $state<number | null>(null);
  /** The count of the batches that the server dropped for this page (design 12.5) since the
   *  rings were emptied the last time: the holes in the plot data of now. */
  dropped = $state(0);
  /** The count of the clears of the rings in this session (a new epoch, a new plant, a channel
   *  whose time went back): a plot card in history goes back to live when it rises. */
  cleared = $state(0);

  /** True when the rings were emptied (a new epoch, or a channel whose time went back) after
   *  the last `live_run`: a run of a new run file then finds the samples of the new plant. */
  private freshSinceRun = false;

  /** The state of the link to the plant: `no tap` before the first `live_link`. */
  get state(): LiveLinkState {
    return this.link?.state ?? "no tap";
  }

  /** True when a pose is held and it is an old picture (P9): the link is stale, or no tap is
   *  linked (the server keeps the last pose, design 12.5). With no pose nothing is old: a
   *  studio with no tap shows the view as today (8.2). */
  get old(): boolean {
    return (
      this.pose !== null && (this.state === "stale" || this.state === "no tap")
    );
  }

  /** The mark at the left end of each plot card, or null (design 8.2). */
  get resetMark(): string | null {
    return this.reset === null ? null : `reset at epoch ${this.reset}`;
  }

  /** The newest status of the name `name`, or null. */
  status(name: string): Status | null {
    return this.diagnostics.find((each) => each.name === name) ?? null;
  }

  /** Take a live message and its arrays (by name, as the link gives them). */
  take(message: LiveMessage, arrays: Arrays): void {
    switch (message.type) {
      case "live_link":
        this.link = message;
        return;
      case "live_run":
        if (this.run !== null && this.run.run_file !== message.run_file) {
          // a new plant: its first samples can have come before its run (they emptied the
          // rings, `freshSinceRun`): they stay
          if (this.freshSinceRun) {
            this.epoch = message.epoch;
            this.reset = message.epoch;
          } else this.startAgain(message.epoch);
        } else this.atEpoch(message.epoch);
        this.freshSinceRun = false;
        this.run = message;
        return;
      case "live_pose":
        this.atEpoch(message.epoch);
        this.pose = { message, arrays: arrays as unknown as PoseArrays };
        return;
      case "live_samples":
        this.samples(message, arrays);
        return;
      case "live_diagnostics":
        this.diagnostics = message.statuses;
        return;
      case "live_reply":
        return; // the command machine takes it (`Session`)
      case "live_tree":
        this.tree = message.nodes;
        return;
    }
  }

  /** A new session: the server sends its held live messages again. */
  clear(): void {
    this.link = null;
    this.run = null;
    this.pose = null;
    this.diagnostics = [];
    this.tree = [];
    this.rings.clear();
    this.epoch = null;
    this.reset = null;
    this.dropped = 0;
    this.cleared = 0;
    this.freshSinceRun = false;
  }

  /** A message of the epoch `epoch`: another epoch than the one now empties the rings (the
   *  newest message wins: a pose of a new epoch can come before its run). */
  private atEpoch(epoch: number): void {
    if (this.epoch === null) this.epoch = epoch;
    else if (epoch !== this.epoch) this.startAgain(epoch);
  }

  /** The plot data of the earlier epoch goes, with the mark of the epoch `epoch`. */
  private startAgain(epoch: number): void {
    this.emptied();
    this.epoch = epoch;
    this.reset = epoch;
  }

  /** No plot data: the rings go, the count of the dropped batches starts again, `cleared`
   *  rises. */
  private emptied(): void {
    this.rings.clear();
    this.dropped = 0;
    this.cleared += 1;
    this.freshSinceRun = true;
  }

  private samples(
    message: Extract<LiveMessage, { type: "live_samples" }>,
    arrays: Arrays,
  ): void {
    // a batch of an older epoch came after a newer pose or run: its plot data is of the
    // earlier epoch (and the batches dropped before it are older than it)
    if (this.epoch !== null && message.epoch < this.epoch) return;
    this.atEpoch(message.epoch);
    const times = arrays.time_s as Float64Array;
    const values = arrays.value as Float32Array;
    // a channel whose time goes back: a plant that starts again with the same run file and
    // epoch; all rings go, as the server drops all its held batches
    const back = message.channels.some((channel) => {
      const ring = this.rings.get(channel.name);
      return (
        ring !== undefined &&
        channel.count > 0 &&
        ring.length > 0 &&
        times[channel.first] < ring.times[ring.length - 1]
      );
    });
    if (back) this.emptied();
    this.dropped += message.dropped;
    for (const channel of message.channels) {
      let ring = this.rings.get(channel.name);
      if (ring === undefined) {
        ring = new Ring(channel.name, channel.unit);
        this.rings.set(channel.name, ring);
      }
      ring.unit = channel.unit;
      ring.lost =
        ring.lost === null || channel.lost === null
          ? null
          : ring.lost + channel.lost;
      const to = channel.first + channel.count;
      ring.push(
        times.subarray(channel.first, to),
        values.subarray(channel.first, to),
      );
    }
  }
}
