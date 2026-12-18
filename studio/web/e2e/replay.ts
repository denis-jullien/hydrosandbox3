// The helpers of the end-to-end tests: the hooks of the page, and the replay of a record of the
// server (src/lib/testing/record.ts) on a routed websocket.
import { expect, type Page, type WebSocketRoute } from "@playwright/test";
import type {
  JobMessage,
  LiveCommandMessage,
  LiveReplyMessage,
} from "../src/lib/link/protocol.ts";
import { madeReference } from "../src/lib/testing/made.ts";
import {
  LIVE_MINIPOC_STEPS,
  recorded,
  recordedStep,
  type LiveStep,
  type Recorded,
} from "../src/lib/testing/record.ts";

export const framesOf = (page: Page): Promise<number> =>
  page.evaluate(() => (window as any).__studio.frames);

export type View = {
  position: number[];
  target: number[];
  ortho: boolean;
};
export const viewOf = (page: Page): Promise<View> =>
  page.evaluate(() => (window as any).__studio.view);

/** Wait for two animation frames of the page: the page has done the work of an action before
 *  them, so a frame that the action asks for has started. (The replay tier draws in software,
 *  on SwiftShader: each frame takes about 130 to 220 ms there, so a wait in time from the
 *  action alone can end before that frame.) */
export async function twoFrames(page: Page): Promise<void> {
  await page.evaluate(
    () =>
      new Promise<void>((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done())),
      ),
  );
}

/** Wait for the frames of an action, then check that no frame comes in 500 ms of idle. The
 *  200 ms start after two animation frames (`twoFrames`), so that a frame that the action
 *  asks for is counted. */
export async function settles(page: Page, before: number): Promise<void> {
  await twoFrames(page);
  await page.waitForTimeout(200);
  const after = await framesOf(page);
  expect(after).toBeGreaterThan(before);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(after);
}

/** Wait until no frame comes in 500 ms (at most 10 s), then check that no frame comes in the
 *  next 500 ms. Use it in place of a fixed sleep before an idle check: the last frame of a
 *  change can come late, most when the other worker draws in software too. */
export async function quiet(page: Page): Promise<void> {
  await expect
    .poll(
      async () => {
        const before = await framesOf(page);
        await page.waitForTimeout(500);
        return (await framesOf(page)) - before;
      },
      { timeout: 10_000 },
    )
    .toBe(0);
  const after = await framesOf(page);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(after);
}

/** Wait until the job messages came (`came` becomes true), then until the job status card has
 *  no job row. An ended job leaves the card 5 s after its end; that change of a card places the
 *  view cube and draws one frame. A check of the frames after this wait does not see that
 *  frame. (Before the first job message the card also says "no job": so the first wait.) */
export async function noJob(
  page: Page,
  came: () => Promise<boolean>,
): Promise<void> {
  await expect.poll(came, { timeout: 10_000 }).toBe(true);
  await expect(page.locator('[data-panel="jobs"]')).toContainText("no job", {
    timeout: 10_000,
  });
}

/** `record` with no `job` message: the page shows no job row and no job leaves the card later
 *  (a leave places the view cube and draws one frame). For a test whose subject is not a
 *  job. */
export function withoutJobs(record: Recorded[]): Recorded[] {
  return record.filter(({ message }) => message.type !== "job");
}

/** A `job` message of the picture 1 (the numbers of the jobs: 1000 * picture + k). */
const job = (
  k: number,
  name: string,
  thing: string,
  state: JobMessage["state"],
) => ({
  message: {
    type: "job",
    id: 1000 + k,
    picture: 1,
    name,
    state,
    fraction: null,
    message: null,
    thing,
    things: [thing],
    t_s: 0,
  } satisfies JobMessage,
  frames: [],
});

/** A made reference `name` (a plate of 1.6 m by 0.6 m) moved 3 m forward and `y_m` to
 *  starboard: it is ahead of the parts of the MiniPOC, so it makes the box of the craft
 *  longer. */
function aheadOf(name: string, y_m: number): Recorded {
  const made = madeReference(name);
  const points = new Float32Array(made.frames[0].slice(0));
  for (let i = 0; i < points.length; i += 3) {
    points[i] += 3;
    points[i + 1] += y_m;
  }
  return { message: made.message, frames: [points.buffer, made.frames[1]] };
}

/** The record of the MiniPOC with its two references read by jobs after the open: the job
 *  `reference <name>` of each runs, then each reference comes (`aheadOf`: a new fit shows) and
 *  its job ends. The record stopped its two reads (their arrays are about 15 MB): its
 *  `reference` messages and its jobs are not sent; its mesh, its lattices and its solve are. */
export function withReferences(): Recorded[] {
  const names = ["minipoc_surfaces_and_points", "MINIPOC_2m_cut"];
  return [
    ...recorded("minipoc").filter(
      ({ message }) => message.type !== "reference" && message.type !== "job",
    ),
    ...names.map((name, k) =>
      job(k + 1, `reference ${name}`, `references.${name}`, "running"),
    ),
    ...names.flatMap((name, k) => [
      aheadOf(name, k === 0 ? -0.5 : 0.5),
      job(k + 1, `reference ${name}`, `references.${name}`, "done"),
    ]),
  ];
}

/** The record of the MiniPOC with no reference: no thing `references.<name>`, no reference
 *  file in SOURCES. The parts come one by one after the scene. */
export function withNoReference(): Recorded[] {
  return recorded("minipoc").map(({ message, frames }) => {
    if (message.type === "craft") {
      const things = Object.fromEntries(
        Object.entries(message.things).filter(
          ([key, thing]) =>
            !key.startsWith("references.") && thing.kind !== "reference",
        ),
      );
      const files = message.files.filter((file) => file.kind !== "reference");
      return { message: { ...message, things, files }, frames };
    }
    if (message.type === "tree") {
      const nodes = message.nodes.map((section) => ({
        ...section,
        children: section.children.filter((row) => row.icon !== "reference"),
      }));
      return { message: { ...message, nodes }, frames };
    }
    return { message, frames };
  });
}

/** The record of the MiniPOC with no reference (`withNoReference`), then the record of a real
 *  tap stream `live_minipoc` (record.ts) with no `live_reply`: the test answers each command
 *  of the page itself (`reply` of `replay`), with the id that the page gave it. `craft`: the
 *  count of the messages of the MiniPOC; `endOf(step)`: the index after the last message of
 *  the step `step` of `live_minipoc`. */
export function withLive(): {
  record: Recorded[];
  craft: number;
  endOf: (step: LiveStep) => number;
} {
  const craft = withNoReference();
  const ends = new Map<LiveStep, number>();
  const live: Recorded[] = [];
  LIVE_MINIPOC_STEPS.forEach((step, k) => {
    for (const each of recordedStep("live_minipoc", k + 1))
      if (each.message.type !== "live_reply") live.push(each);
    ends.set(step, craft.length + live.length);
  });
  return {
    record: [...craft, ...live],
    craft: craft.length,
    endOf: (step) => ends.get(step)!,
  };
}

/** Replay `record` on the websocket of the page, by parts: `send(from, to)` sends the messages
 *  from..to-1 with their binary frames; `sendOne(message)` sends one message that is not of the
 *  record (with no frame); `sendMade(made)` sends messages that are not of the record, with
 *  their frames. `close()` closes the websocket of the server side (the page then
 *  tries again: a new socket comes to the same route). `reference`: the index
 *  of the first reference message (-1 when there is none). `sent`: each message that the
 *  page sent, in its order; `commands()`, `command(n)`: its `live_command` messages;
 *  `reply(command, success, message)`: the `live_reply` of the server to one of them. */
export async function replay(
  page: Page,
  record: Recorded[] = withReferences(),
) {
  const reference = record.findIndex((r) => r.message.type === "reference");
  let socket: WebSocketRoute | null = null;
  const sent: Record<string, unknown>[] = [];
  let opened!: () => void;
  const open = new Promise<void>((resolve) => (opened = resolve));
  await page.routeWebSocket(/\/ws$/, (ws) => {
    socket = ws;
    ws.onMessage((text) => {
      if (typeof text !== "string") return;
      const message = JSON.parse(text);
      sent.push(message);
      if (message.type === "open") opened();
    });
  });
  const send = (from: number, to: number) => {
    for (const { message, frames } of record.slice(from, to)) {
      socket!.send(JSON.stringify(message));
      for (const frame of frames) socket!.send(Buffer.from(frame));
    }
  };
  const sendOne = (message: Record<string, unknown>) =>
    socket!.send(JSON.stringify(message));
  /** Send messages that are not of the record (for example written by hand), each with its
   *  binary frames. */
  const sendMade = (made: Recorded[]) => {
    for (const { message, frames } of made) {
      socket!.send(JSON.stringify(message));
      for (const frame of frames) socket!.send(Buffer.from(frame));
    }
  };
  const close = () => socket!.close();
  /** The `live_command` messages that the page sent, in their order. */
  const commands = () =>
    sent.filter(
      (message): message is LiveCommandMessage =>
        message.type === "live_command",
    );
  /** Wait until the page sent its `n`-th `live_command` (from 1), and give it. */
  const command = async (n: number): Promise<LiveCommandMessage> => {
    await expect.poll(() => commands().length).toBeGreaterThanOrEqual(n);
    return commands()[n - 1];
  };
  /** Answer `to` as the server does: a `live_reply` with its id and its action. */
  const reply = (to: LiveCommandMessage, success: boolean, message: string) =>
    sendOne({
      type: "live_reply",
      id: to.id,
      action: to.action,
      success,
      message,
      t_s: 0,
    } satisfies LiveReplyMessage);
  return {
    open,
    send,
    sendOne,
    sendMade,
    close,
    commands,
    command,
    reply,
    reference,
    end: record.length,
    record,
    sent,
  };
}

/** The eight corners of the box of the lofts of all parts of `record`, in body axes. */
export function partCorners(record: Recorded[]): number[][] {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const { message, frames } of record) {
    if (message.type !== "part") continue;
    const k = message.arrays.findIndex((a) => a.name === "loft_points");
    const points = new Float32Array(frames[k]);
    for (let i = 0; i < points.length; i += 1) {
      min[i % 3] = Math.min(min[i % 3], points[i]);
      max[i % 3] = Math.max(max[i % 3], points[i]);
    }
  }
  return [0, 1, 2, 3, 4, 5, 6, 7].map((c) =>
    [0, 1, 2].map((axis) => (c & (1 << axis) ? max[axis] : min[axis])),
  );
}
