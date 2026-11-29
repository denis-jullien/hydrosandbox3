// The pick in the view on the recorded session of the guide catamaran (replayed on a routed
// websocket): a click selects a part, a click on empty space clears, a drag orbits, a click on
// a panel does not reach the view, a hover names the thing, a click on the reference shows
// the small box with its group and the point. The view is idle after each.
import { expect, test, type Page } from "@playwright/test";
import { framesOf, replay, settles, viewOf } from "./replay.ts";

type Point = { x: number; y: number };

/** Open the page, replay the whole record, wait for the parts and the frames of the first
 *  view. The record of `replay` has its reference moved 1 m forward: alone, ahead of the foil. */
async function opened(page: Page) {
  const { open, send, end, record } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
  return record;
}

const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);

const projectOf = (page: Page, thing: string): Promise<Point> =>
  page.evaluate((t) => (window as any).__studio.project(t), thing);

/** True when the canvas of the view is the element at `p` (no panel covers it). */
const onCanvas = (page: Page, p: Point) =>
  page.evaluate(
    ({ x, y }) => document.elementFromPoint(x, y)?.tagName === "CANVAS",
    p,
  );

/** No frame in 500 ms. */
async function idle(page: Page) {
  const before = await framesOf(page);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before);
}

test("a click on a part selects it; its panel card has its name and its kind; a click on empty space clears", async ({
  page,
}) => {
  await opened(page);
  const foil = await projectOf(page, "front_foil");
  expect(await onCanvas(page, foil)).toBe(true);
  let before = await framesOf(page);
  await page.mouse.click(foil.x, foil.y);
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "view",
  });
  const thing = page.locator('[data-panel="selection"]');
  await expect(thing.locator("[data-card-title]")).toHaveText("front_foil");
  await expect(thing.locator("header")).toContainText("foil");
  await settles(page, before); // the outline: frames, then none

  // empty space: a corner of the free area, away from the craft
  const free = await page.evaluate(() => (window as any).__studio.free);
  const empty = { x: free.x + free.w - 30, y: free.y + free.h - 30 };
  expect(await onCanvas(page, empty)).toBe(true);
  before = await framesOf(page);
  await page.mouse.click(empty.x, empty.y);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  await expect(thing).toHaveCount(0);
  await settles(page, before);
});

test("a drag orbits the view and does not select", async ({ page }) => {
  await opened(page);
  const rudder = await projectOf(page, "rudder_port");
  expect(await onCanvas(page, rudder)).toBe(true);
  const view = await viewOf(page);
  const before = await framesOf(page);
  await page.mouse.move(rudder.x, rudder.y);
  await page.mouse.down();
  await page.mouse.move(rudder.x + 60, rudder.y + 10, { steps: 6 });
  await page.mouse.up();
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  expect((await viewOf(page)).position).not.toEqual(view.position);
  await settles(page, before);
});

test("a click on a panel over a part does not reach the view", async ({
  page,
}) => {
  await opened(page);
  // the craft fitted under the filter of the tree panel
  const filter = page.locator('[data-panel="tree"] input');
  const box = (await filter.boundingBox())!;
  await page.evaluate((area) => (window as any).__studio.fitIn(area), {
    x: box.x,
    y: box.y,
    w: box.width,
    h: box.height,
  });
  await page.waitForTimeout(200);
  const foil = await projectOf(page, "front_foil");
  expect(foil.x).toBeGreaterThan(box.x);
  expect(foil.x).toBeLessThan(box.x + box.width);
  expect(await onCanvas(page, foil)).toBe(false); // the panel is over the part
  await page.mouse.click(foil.x, foil.y);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  await idle(page);
});

test("a hover shows the name of the part beside the cursor and draws no frame", async ({
  page,
}) => {
  await opened(page);
  const rudder = await projectOf(page, "rudder_port");
  const before = await framesOf(page);
  await page.mouse.move(rudder.x - 3, rudder.y);
  await page.mouse.move(rudder.x, rudder.y, { steps: 3 });
  const label = page.locator("[data-hover]");
  await expect(label).toHaveText("rudder_port");
  const size = await label.evaluate((e) => getComputedStyle(e).fontSize);
  expect(parseFloat(size)).toBeGreaterThanOrEqual(13);
  expect(await framesOf(page)).toBe(before);
  await idle(page);
  // away from each thing: no name
  const free = await page.evaluate(() => (window as any).__studio.free);
  await page.mouse.move(free.x + free.w - 30, free.y + free.h - 30);
  await expect(label).toHaveCount(0);
});

test("a click on the reference shows its group and the point in body axes; the selection stays", async ({
  page,
}) => {
  const record = await opened(page);
  // the middle of the first triangle of the (moved) planform, in body axes
  const entry = record.find((r) => r.message.type === "reference")!;
  const arrays = "arrays" in entry.message ? entry.message.arrays : [];
  const points = new Float32Array(
    entry.frames[arrays.findIndex((a) => a.name === "points")],
  );
  const triangles = new Uint32Array(
    entry.frames[arrays.findIndex((a) => a.name === "triangles")],
  );
  const middle = [0, 1, 2].map(
    (axis) =>
      [0, 1, 2].reduce((sum, k) => sum + points[3 * triangles[k] + axis], 0) /
      3,
  );
  const at: Point = await page.evaluate(
    (body) => (window as any).__studio.toScreen(body),
    middle,
  );
  expect(await onCanvas(page, at)).toBe(true);
  const before = await framesOf(page);
  await page.mouse.click(at.x, at.y);
  const box = page.locator("[data-point-box]");
  await expect(box).toContainText(
    /planform: front_foil_planform at \(-?\d+\.\d{3}, -?\d+\.\d{3}, -?\d+\.\d{3}\) m body axes/,
  );
  const text = (await box.locator(".text").textContent())!;
  const numbers = text.match(/-?\d+\.\d{3}/g)!.map(Number);
  numbers.forEach((v, k) =>
    expect(Math.abs(v - middle[k])).toBeLessThan(0.002),
  );
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  expect(await framesOf(page)).toBe(before);
  await box.getByRole("button", { name: "Close" }).click();
  await expect(box).toHaveCount(0);
  await idle(page);
});

test("a click in the view on a part in a closed piece opens the piece in the tree, marks the row and shows it", async ({
  page,
}) => {
  await opened(page);
  const tree = page.locator('[data-panel="tree"]');
  // the piece aft is closed: no row of rudder_port
  await expect(
    tree.getByRole("treeitem", { name: /^rudder_port/ }),
  ).toHaveCount(0);
  const rudder = await projectOf(page, "rudder_port");
  expect(await onCanvas(page, rudder)).toBe(true);
  await page.mouse.click(rudder.x, rudder.y);
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "view",
  });
  const row = tree.locator('[role="treeitem"][aria-selected="true"]');
  await expect(row).toHaveCount(1);
  await expect(row).toHaveText(/^\s*rudder_port/);
  await expect(row).toBeInViewport();
});

test("the box of a pick on the reference goes when its group is hidden", async ({
  page,
}) => {
  const record = await opened(page);
  const entry = record.find((r) => r.message.type === "reference")!;
  const arrays = "arrays" in entry.message ? entry.message.arrays : [];
  const points = new Float32Array(
    entry.frames[arrays.findIndex((a) => a.name === "points")],
  );
  const triangles = new Uint32Array(
    entry.frames[arrays.findIndex((a) => a.name === "triangles")],
  );
  const middle = [0, 1, 2].map(
    (axis) =>
      [0, 1, 2].reduce((sum, k) => sum + points[3 * triangles[k] + axis], 0) /
      3,
  );
  const at: Point = await page.evaluate(
    (body) => (window as any).__studio.toScreen(body),
    middle,
  );
  await page.mouse.click(at.x, at.y);
  const box = page.locator("[data-point-box]");
  await expect(box).toHaveCount(1);
  await page.evaluate(() =>
    (window as any).__studio.layers.setGroup(
      "planform",
      "front_foil_planform",
      false,
    ),
  );
  await expect(box).toHaveCount(0);
});
