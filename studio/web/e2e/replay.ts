// The helpers of the end-to-end tests: the hooks of the page, and the replay of the recorded
// session of the guide catamaran on a routed websocket.
import { expect, type Page, type WebSocketRoute } from "@playwright/test";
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

/** Wait for the frames of an action, then check that no frame comes in 500 ms of idle. */
export async function settles(page: Page, before: number): Promise<void> {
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

/** Replay `record` on the websocket of the page, by parts: `send(from, to)` sends the messages
 *  from..to-1 with their binary frames. `reference`: the index of the first reference message
 *  (-1 when there is none). `sent`: each message that the page sent, in its order. */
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
  return { open, send, reference, end: record.length, record, sent };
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
