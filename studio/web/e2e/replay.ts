// The helpers of the end-to-end tests: the hooks of the page, and the replay of the recorded
// session of the guide catamaran on a routed websocket.
import { expect, type Page, type WebSocketRoute } from "@playwright/test";
import type {
  Check,
  CraftMessage,
  TreeNode,
} from "../src/lib/link/protocol.ts";
import { recorded, type Recorded } from "../src/lib/testing/record.ts";

export const framesOf = (page: Page): Promise<number> =>
  page.evaluate(() => (window as any).__studio.frames);

export type View = {
  position: number[];
  target: number[];
  ortho: boolean;
};
export const viewOf = (page: Page): Promise<View> =>
  page.evaluate(() => (window as any).__studio.view);

/** Wait for the frames of an action, then check that no frame comes in 500 ms of idle. The
 *  200 ms start after the page has done the work of the action: two animation frames of the
 *  page come first, so that a frame that the action asks for is counted. (The replay tier
 *  draws in software, on SwiftShader: each frame takes about 130 to 220 ms there, so a 200 ms
 *  wait from the action alone can end before that frame.) */
export async function settles(page: Page, before: number): Promise<void> {
  await page.evaluate(
    () =>
      new Promise<void>((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done())),
      ),
  );
  await page.waitForTimeout(200);
  const after = await framesOf(page);
  expect(after).toBeGreaterThan(before);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(after);
}

/** The record with the points of its reference moved 1 m forward. The recorded reference (a
 *  planform) is inside the box of the front foil, so it does not change the fit; moved, a new
 *  fit shows. */
export function withMovedReference(): Recorded[] {
  const record = recorded();
  const reference = record.findIndex((r) => r.message.type === "reference");
  const { message, frames } = record[reference];
  const arrays = "arrays" in message ? message.arrays : [];
  const k = arrays.findIndex((a) => a.name === "points");
  const points = new Float32Array(frames[k].slice(0));
  for (let i = 0; i < points.length; i += 3) points[i] += 1;
  frames[k] = points.buffer;
  return record;
}

/** The record of a craft with no reference: no `reference` message, no job, and no thing
 *  `references.<name>` in the craft messages. The parts come one by one after the scene. */
export function withNoReference(): Recorded[] {
  return recorded()
    .filter(
      ({ message }) => message.type !== "reference" && message.type !== "job",
    )
    .map(({ message, frames }) => {
      if (message.type !== "craft") return { message, frames };
      const things = Object.fromEntries(
        Object.entries(message.things).filter(
          ([key]) => !key.startsWith("references."),
        ),
      );
      // the server gives no group References to a craft with no reference
      const tree = message.tree.map((section) => ({
        ...section,
        children: section.children.filter((group) => group.id !== "references"),
      }));
      return { message: { ...message, things, tree }, frames };
    });
}

/** The mark of each state of a row of `checks`, as the server gives it (`MARK_OF_STATE` of
 *  craft.py). A copy for the fixtures of the tests: the page has none. */
const MARK_OF: Record<Check["state"], Check["mark"]> = {
  error: "fault",
  waiting: "busy",
  missing: "unchecked",
  good: "checked",
};
const MARKS: readonly Check["mark"][] = [
  "fault",
  "busy",
  "unchecked",
  "checked",
];
const STATES: readonly Check["state"][] = ["error", "waiting", "missing"];

const worst = (marks: (Check["mark"] | null)[]): Check["mark"] | null =>
  MARKS.find((mark) => marks.includes(mark)) ?? null;

/**
 * A copy of `craft` with the rows of `checks` of `changes` (found by name and thing) changed,
 * each with the mark of its new state, and the marks of its tree made again as the server
 * makes them (studio/server/hydrosandbox_studio/tree.py, `_mark`): a thing row takes the worst
 * mark of its rows and, but for a frame, the message of its first failed row as its note; a
 * piece takes the worst of its rows; a gate row the worst state of its rows, with the note
 * `<good> of <count> good`; Mesh the worst of its own state, its gates and the rows on no
 * thing; another group `fault` for the state `error`, else the worst of its rows. A row on no
 * thing is not made here: the server sends one only for the load job of a craft that waits
 * for its cut.
 */
export function withChecks(
  craft: CraftMessage,
  changes: (Partial<Check> & Pick<Check, "name" | "thing">)[],
): CraftMessage {
  const checks: Check[] = craft.checks.map((row) => {
    const change = changes.find(
      (c) => c.name === row.name && c.thing === row.thing,
    );
    if (change === undefined) return row;
    const state = change.state ?? row.state;
    return { ...row, ...change, state, mark: MARK_OF[state] };
  });
  const on = (thing: string) => checks.filter((row) => row.thing === thing);
  const mark = (node: TreeNode): [TreeNode, Check["mark"] | null] => {
    const below = node.children.map(mark);
    const children = below.map(([child]) => child);
    const marks = below.map(([, m]) => m);
    let next: TreeNode = { ...node, children };
    if (node.icon === "gate") {
      const rows = checks.filter(
        (r) => r.name === node.gate && r.thing !== null,
      );
      const states = rows.map((r) => r.state);
      const state = STATES.find((s) => states.includes(s)) ?? "good";
      const good = states.filter((s) => s === "good").length;
      next = {
        ...next,
        state,
        mark: MARK_OF[state],
        note: `${good} of ${rows.length} good`,
      };
    } else if (node.icon === "piece") next = { ...next, mark: worst(marks) };
    else if (
      node.icon !== "reference" &&
      !["flap", "value", "source"].includes(node.icon) &&
      node.thing !== null
    ) {
      const rows = on(node.thing);
      next = { ...next, mark: worst(rows.map((r) => r.mark)) };
      if (node.icon !== "frame" && node.icon !== "joint")
        next.note = rows.find((r) => r.state === "error")?.message ?? null;
    }
    return [next, worst([next.mark, ...marks])];
  };
  const group = (node: TreeNode): TreeNode => {
    const below = node.children.map(mark);
    const children = below.map(([child]) => child);
    const all = worst(below.map(([, m]) => m));
    if (node.id === "mesh") {
      const own = node.state === "good" ? null : MARK_OF[node.state];
      const free = checks.filter((r) => r.thing === null).map((r) => r.mark);
      return { ...node, children, mark: worst([own, all, ...free]) };
    }
    return {
      ...node,
      children,
      mark: node.state === "error" ? "fault" : all,
    };
  };
  const tree = craft.tree.map((section) => ({
    ...section,
    children: section.children.map(group),
  }));
  return { ...craft, checks, tree };
}

/** Replay `record` on the websocket of the page, by parts: `send(from, to)` sends the messages
 *  from..to-1 with their binary frames. `close()` closes the websocket of the server side
 *  (the page then tries again: a new socket comes to the same route). `reference`: the index
 *  of the first reference message (-1 when there is none). `sent`: each message that the
 *  page sent, in its order. */
export async function replay(
  page: Page,
  record: Recorded[] = withMovedReference(),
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
  const close = () => socket!.close();
  return { open, send, close, reference, end: record.length, record, sent };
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
