// The page under `vite preview`: there is no studio server. The first tests have no link and no
// craft; the tests of the first view replay the recorded session on a routed websocket.
// Task 11 replaces this file with the end-to-end test on the server.
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { recorded, type Recorded } from "../src/lib/testing/record.ts";

/** The four lines of the page that say the back end in use and why. */
const BACKEND_LINES = [
  "Back end: WebGPU",
  "Back end: WebGL2 (asked by the page parameter)",
  "Back end: WebGL2 (this browser has no WebGPU)",
  "Back end: WebGL2 (WebGPU did not start)",
];

const framesOf = (page: Page): Promise<number> =>
  page.evaluate(() => (window as any).__studio.frames);

type View = {
  position: number[];
  target: number[];
  ortho: boolean;
};
const viewOf = (page: Page): Promise<View> =>
  page.evaluate(() => (window as any).__studio.view);

/** Wait for the frames of an action, then check that no frame comes in 500 ms of idle. */
async function settles(page: Page, before: number): Promise<void> {
  await page.waitForTimeout(200);
  const after = await framesOf(page);
  expect(after).toBeGreaterThan(before);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(after);
}

for (const gl of ["webgl2", ""]) {
  test(`the page draws with gl=${gl || "default"} and says it has no link`, async ({
    page,
  }) => {
    await page.goto(`/?gl=${gl}`);
    await page.waitForFunction(() => (window as any).__studio?.frames > 0);
    const backend = await page.evaluate(() => (window as any).__studio.backend);
    if (gl === "webgl2") expect(backend).toBe("webgl2");
    const line = (await page.locator("p.backend .words").textContent())?.trim();
    if (gl === "webgl2") expect(line).toBe(BACKEND_LINES[1]);
    else expect(BACKEND_LINES).toContain(line);
    test.info().annotations.push({ type: "backend", description: line });
    await expect(
      page.getByText("no link to the server (trying again)"),
    ).toBeVisible();
    await page.waitForTimeout(200); // the frames of the start
    const before = await framesOf(page);
    await page.waitForTimeout(500);
    expect(await framesOf(page)).toBe(before); // frames on demand: none while idle
    await page.screenshot({
      path: `test-results/no-link-${gl || "default"}.png`,
    });
  });
}

test("the buttons of the view draw frames and then stop; the switch says the camera", async ({
  page,
}) => {
  await page.goto("/?gl=webgl2");
  await page.waitForFunction(() => (window as any).__studio?.frames > 0);
  await page.waitForTimeout(200);

  let before = await framesOf(page);
  await page.getByRole("button", { name: /^Top/ }).click();
  await settles(page, before);
  const top = await viewOf(page);
  const d = top.position.map((p, k) => p - top.target[k]);
  expect(d[2] / Math.hypot(...d)).toBeGreaterThan(0.9999); // above the target, z up

  before = await framesOf(page);
  await page.getByRole("button", { name: /^Fit/ }).click();
  await settles(page, before);

  const ortho = page.getByRole("radio", { name: /Orthographic/ });
  const perspective = page.getByRole("radio", { name: /Perspective/ });
  await expect(perspective).toHaveText("✓ Perspective");
  await expect(ortho).toHaveText("Orthographic");
  before = await framesOf(page);
  await ortho.click();
  await expect(ortho).toHaveText("✓ Orthographic");
  await expect(perspective).toHaveText("Perspective");
  expect((await viewOf(page)).ortho).toBe(true);
  await settles(page, before);

  // an orbit with the mouse moves the camera, draws frames, then stops
  const start = await viewOf(page);
  before = await framesOf(page);
  await page.mouse.move(640, 500);
  await page.mouse.down();
  await page.mouse.move(700, 470, { steps: 5 });
  await page.mouse.up();
  await settles(page, before);
  expect((await viewOf(page)).position).not.toEqual(start.position);

  await expect(page.getByText("x forward")).toBeVisible();
  await expect(page.getByText("y starboard")).toBeVisible();
  await expect(page.getByText("z down")).toBeVisible();
});

/** The record with the points of its reference moved 1 m forward. The recorded reference (a
 *  planform) is inside the box of the front foil, so it does not change the fit; moved, a new
 *  fit shows. */
function withMovedReference(): Recorded[] {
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
function withNoReference(): Recorded[] {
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
      const tree = message.tree.map((node) =>
        node.id === "references" ? { ...node, count: 0, children: [] } : node,
      );
      return { message: { ...message, things, tree }, frames };
    });
}

/** Replay `record` on the websocket of the page, by parts: `send(from, to)` sends the messages
 *  from..to-1 with their binary frames. `reference`: the index of the first reference message
 *  (-1 when there is none). */
async function replay(page: Page, record: Recorded[] = withMovedReference()) {
  const reference = record.findIndex((r) => r.message.type === "reference");
  let socket: WebSocketRoute | null = null;
  let opened!: () => void;
  const open = new Promise<void>((resolve) => (opened = resolve));
  await page.routeWebSocket(/\/ws$/, (ws) => {
    socket = ws;
    ws.onMessage((text) => {
      if (typeof text === "string" && JSON.parse(text).type === "open")
        opened();
    });
  });
  const send = (from: number, to: number) => {
    for (const { message, frames } of record.slice(from, to)) {
      socket!.send(JSON.stringify(message));
      for (const frame of frames) socket!.send(Buffer.from(frame));
    }
  };
  return { open, send, reference, end: record.length, record };
}

/** The eight corners of the box of the lofts of all parts of `record`, in body axes. */
function partCorners(record: Recorded[]): number[][] {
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

/** The unit vector from the target to the camera. */
const directionOf = (view: View) => {
  const d = view.position.map((p, k) => p - view.target[k]);
  const n = Math.hypot(...d);
  return d.map((v) => v / n);
};
const THREE_QUARTER = [1, -1.2, 0.7].map((v) => v / Math.hypot(1, 1.2, 0.7));

test("the first view fits the parts, then again with the reference that comes after them", async ({
  page,
}) => {
  const { open, send, reference, end } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, reference); // the session, the craft, the scene, the parts, the first jobs
  await page.waitForFunction(
    () => (window as any).__studio?.view.target[0] !== 0,
  );
  const parts = await viewOf(page);
  directionOf(parts).forEach((v, k) =>
    expect(v).toBeCloseTo(THREE_QUARTER[k], 6),
  );
  send(reference, end); // the reference, then the jobs end
  await expect
    .poll(async () => (await viewOf(page)).target[0])
    .toBeGreaterThan(parts.target[0] + 0.4); // the box goes 1 m more forward
  const all = await viewOf(page);
  directionOf(all).forEach((v, k) =>
    expect(v).toBeCloseTo(THREE_QUARTER[k], 6),
  );
  await page.waitForTimeout(200); // the frame of the last fit
  const before = await framesOf(page);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before); // settled: no frame while idle
});

test("a button of the person ends the first view: the reference that comes later does not move the camera", async ({
  page,
}) => {
  const { open, send, reference, end } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, reference);
  await page.waitForFunction(
    () => (window as any).__studio?.view.target[0] !== 0,
  );
  await page.getByRole("button", { name: /^Side/ }).click();
  const side = await viewOf(page);
  send(reference, end);
  await expect(page.getByText("read the reference planform")).toBeVisible();
  await page.waitForTimeout(500);
  expect(await viewOf(page)).toEqual(side);
});

test("a craft with no reference: the first view ends after the last part and holds every part", async ({
  page,
}) => {
  const { open, send, end, record } = await replay(page, withNoReference());
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end); // the session, the craft, the scene, then each part; no job
  const parts = record.filter((r) => r.message.type === "part").length;
  await page.waitForFunction(
    (count) => (window as any).__studio?.drawnParts === count,
    parts,
  );
  await page.waitForTimeout(300);
  const view = await viewOf(page);
  directionOf(view).forEach((v, k) =>
    expect(v).toBeCloseTo(THREE_QUARTER[k], 6),
  );
  const { free, screen } = await page.evaluate(
    (corners) => ({
      free: (window as any).__studio.free,
      screen: corners.map((c: number[]) =>
        (window as any).__studio.toScreen(c),
      ),
    }),
    partCorners(record),
  );
  for (const { x, y } of screen) {
    expect(x).toBeGreaterThanOrEqual(free.x - 0.5);
    expect(x).toBeLessThanOrEqual(free.x + free.w + 0.5);
    expect(y).toBeGreaterThanOrEqual(free.y - 0.5);
    expect(y).toBeLessThanOrEqual(free.y + free.h + 0.5);
  }
});
