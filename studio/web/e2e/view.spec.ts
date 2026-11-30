// The view under `vite preview`, with no studio server: the back end of each page parameter,
// the frames on demand, the header line with no link, the buttons of the camera; then the first view
// on the recorded session of the guide catamaran, replayed on a routed websocket; then the mass
// marks on the record of its variant with the point masses and a radar. The test on
// a real server is skeleton.spec.ts (npm run e2e:server).
import { expect, test, type Page } from "@playwright/test";
import { BODY, type SceneMessage } from "../src/lib/link/protocol.ts";
import { recorded } from "../src/lib/testing/record.ts";
import {
  framesOf,
  partCorners,
  replay,
  settles,
  viewOf,
  withNoReference,
  type View,
} from "./replay.ts";

/** The four lines of the page that say the back end in use and why. */
const BACKEND_LINES = [
  "Back end: WebGPU",
  "Back end: WebGL2 (asked by the page parameter)",
  "Back end: WebGL2 (this browser has no WebGPU)",
  "Back end: WebGL2 (WebGPU did not start)",
];

for (const gl of ["webgl2", ""]) {
  test(`the page draws with gl=${gl || "default"} and says it has no link`, async ({
    page,
  }) => {
    await page.goto(`/?gl=${gl}`);
    await page.waitForFunction(() => (window as any).__studio?.frames > 0);
    const backend = await page.evaluate(() => (window as any).__studio.backend);
    if (gl === "webgl2") expect(backend).toBe("webgl2");
    // the foot line has the name of the back end; its hover text is the whole line
    const backendOf = page.locator('[data-area="foot"] [data-backend]');
    const line = (await backendOf.getAttribute("title")) ?? "";
    if (gl === "webgl2") expect(line).toBe(BACKEND_LINES[1]);
    else expect(BACKEND_LINES).toContain(line);
    await expect(backendOf).toHaveText(/^WebG(L2|PU)$/);
    expect(line).toContain(`Back end: ${await backendOf.textContent()}`);
    test.info().annotations.push({ type: "backend", description: line });
    // the line of the band is in the header; the foot line says the state of the link too
    await expect(
      page
        .locator('[data-area="header"]')
        .getByText("no link to the server (trying again)"),
    ).toBeVisible();
    await expect(page.locator('[data-area="foot"] [data-link]')).toHaveText(
      "no link",
    );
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
  await expect(perspective).toBeChecked();
  await expect(ortho).not.toBeChecked();
  before = await framesOf(page);
  await ortho.click();
  await expect(ortho).toBeChecked();
  await expect(perspective).not.toBeChecked();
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

test("the text card that opens in the first view gives a new fit and does not end it", async ({
  page,
}) => {
  const { open, send, reference, end, record } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, reference); // the parts are drawn; the reference did not come: the first view is open
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
  const before = await viewOf(page);
  /** The corners of the box of the parts on the screen, and the free area. */
  const placed = () =>
    page.evaluate(
      (corners) => ({
        free: (window as any).__studio.free,
        screen: corners.map((c: number[]) =>
          (window as any).__studio.toScreen(c),
        ),
      }),
      partCorners(record),
    );
  const inside = ({ free, screen }: Awaited<ReturnType<typeof placed>>) =>
    screen.every(
      ({ x, y }: { x: number; y: number }) =>
        x >= free.x - 0.5 &&
        x <= free.x + free.w + 0.5 &&
        y >= free.y - 0.5 &&
        y <= free.y + free.h + 0.5,
    );
  expect(inside(await placed())).toBe(true);
  // F8 opens the text card over the right side of the craft: the first view fits again
  await page.keyboard.press("F8");
  const text = page.locator('[data-panel="text"] [data-card]');
  await expect(text).toBeVisible();
  await expect.poll(async () => inside(await placed())).toBe(true);
  const fitted = await viewOf(page);
  expect(fitted.position).not.toEqual(before.position);
  directionOf(fitted).forEach((v, k) =>
    expect(v).toBeCloseTo(THREE_QUARTER[k], 6),
  );
  const card = (await text.boundingBox())!;
  const { free } = await placed();
  expect(free.x + free.w).toBeLessThanOrEqual(card.x + 0.5); // left of the text card
  // the first view did not end: the reference that comes now gives its fit
  send(reference, end);
  await expect
    .poll(async () => (await viewOf(page)).target[0])
    .toBeGreaterThan(fitted.target[0] + 0.4);
  // the card closes after the end of the first view: the camera stays
  await page.waitForTimeout(300);
  const settled = await viewOf(page);
  await page.keyboard.press("F8");
  await expect(text).toHaveCount(0);
  await page.waitForTimeout(300);
  expect(await viewOf(page)).toEqual(settled);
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
  // the job status card is small at the start: open, it lists the jobs by name
  const jobs = page.locator('[data-panel="jobs"]');
  await jobs.locator("[data-card-title]").click();
  send(reference, end);
  await expect(jobs.getByText("read the reference planform")).toBeVisible();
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

/** Open the page on the record of the catamaran with the point masses and a radar; wait for
 *  the parts and the frames of the first view. */
async function openedMass(page: Page) {
  const record = recorded("cat_mass");
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
  return record.find((r) => r.message.type === "scene")!
    .message as SceneMessage;
}

/** The keys of the visible mass marks, in order. */
const marksOf = async (page: Page): Promise<string[]> =>
  (await page.evaluate(() => (window as any).__studio.marks)).sort();
const massTree = (page: Page) => page.locator('[data-panel="tree"]');
const MASS_MARKS = [BODY, "rudder_mass_port", "rudder_mass_stbd"].sort();

test("the switch Mass and sensors of the layers card shows and hides the marks; it is off at the start", async ({
  page,
}) => {
  await openedMass(page);
  expect(await marksOf(page)).toEqual([]);
  await page.getByRole("button", { name: /^Layers/ }).click();
  const on = page.getByRole("switch", { name: "Mass and sensors" });
  await expect(on).not.toBeChecked();
  let before = await framesOf(page);
  await on.click();
  await expect(on).toBeChecked();
  expect(await marksOf(page)).toEqual([...MASS_MARKS, "radar"].sort());
  await settles(page, before);
  before = await framesOf(page);
  await on.click();
  expect(await marksOf(page)).toEqual([]);
  await settles(page, before);
});

test("a click on the row of a point mass shows its ball with the layer off; Mass shows each mass mark; a click on a ball selects its row", async ({
  page,
}) => {
  const scene = await openedMass(page);
  await massTree(page)
    .getByRole("treeitem", { name: "Mass", exact: true })
    .click();
  await expect.poll(() => marksOf(page)).toEqual(MASS_MARKS);
  const port = massTree(page).getByRole("treeitem", {
    name: /^rudder_mass_port/,
  });
  await port.click();
  await expect.poll(() => marksOf(page)).toEqual(["rudder_mass_port"]);
  // Fit on the point mass: the view moves to its ball
  const start = await viewOf(page);
  const before = await framesOf(page);
  await page
    .locator('[data-area="ribbon"]')
    .getByRole("button", { name: "Fit", exact: true })
    .click();
  await settles(page, before);
  expect((await viewOf(page)).target).not.toEqual(start.target);
  // the group Mass again, then a click on the ball of the port mass selects its row
  await massTree(page)
    .getByRole("treeitem", { name: "Mass", exact: true })
    .click();
  await expect.poll(() => marksOf(page)).toEqual(MASS_MARKS);
  const mass = scene.point_masses.find((m) => m.name === "rudder_mass_port")!;
  const at = await page.evaluate(
    (p) => (window as any).__studio.toScreen(p),
    mass.position_m,
  );
  expect(
    await page.evaluate(
      ({ x, y }) => document.elementFromPoint(x, y)?.tagName,
      at,
    ),
  ).toBe("CANVAS");
  await page.mouse.click(at.x, at.y);
  await expect
    .poll(() => page.evaluate(() => (window as any).__studio.selection))
    .toEqual({ things: ["rudder_mass_port"], from: "view" });
  await expect(port).toHaveAttribute("aria-selected", "true");
  expect(await marksOf(page)).toEqual(["rudder_mass_port"]);
});

type Box = { x: number; y: number; width: number; height: number };
/** The rectangles of the cards and of the bars of the page that have a size. */
const coveredOf = (page: Page): Promise<Box[]> =>
  page.evaluate(() =>
    [...document.querySelectorAll("[data-card], [data-covers]")]
      .map((element) => element.getBoundingClientRect())
      .filter((r) => r.width > 0 && r.height > 0)
      .map((r) => ({ x: r.left, y: r.top, width: r.width, height: r.height })),
  );
const overlap = (a: Box, b: Box): boolean =>
  a.x < b.x + b.width &&
  b.x < a.x + a.width &&
  a.y < b.y + b.height &&
  b.y < a.y + a.height;

test("the total mass is a label beside the disc of the total; at 1280 x 800 it lies on no card, also when the disc is at the edge of the window; a selected point mass has its mass beside its ball", async ({
  page,
}) => {
  expect(page.viewportSize()).toEqual({ width: 1280, height: 800 });
  const scene = await openedMass(page);
  const total = page.locator(`[data-mark-label="${BODY}"]`);
  await expect(total).toHaveCount(0); // the layer is off and nothing is selected
  await massTree(page)
    .getByRole("treeitem", { name: "Mass", exact: true })
    .click();
  const before = await framesOf(page);
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await settles(page, before);
  await expect(total).toBeVisible();
  await expect(total).toHaveText("71.100 kg"); // the number of the message
  const centre = () =>
    page.evaluate(
      (p) => (window as any).__studio.toScreen(p),
      scene.mass.total.cg_m,
    );
  // right of the disc (10 px, its casing 1.5 px, a gap of 6 px), at its height
  let disc = await centre();
  let box = (await total.boundingBox())!;
  expect(Math.abs(box.x - (disc.x + 17.5))).toBeLessThanOrEqual(1);
  expect(Math.abs(box.y + box.height / 2 - disc.y)).toBeLessThanOrEqual(1);
  for (const card of await coveredOf(page))
    expect(overlap(box, card), JSON.stringify(card)).toBe(false);
  // the label does not take the pointer: a click on it goes to the view
  expect(
    await page.evaluate(
      ({ x, y }) => document.elementFromPoint(x, y)?.tagName,
      { x: box.x + box.width / 2, y: box.y + box.height / 2 },
    ),
  ).toBe("CANVAS");
  // the disc near the right edge of the window: no room at its right, the label goes left
  const frames = await framesOf(page);
  await page.evaluate(() =>
    (window as any).__studio.fitIn({ x: 1190, y: 200, w: 80, h: 300 }),
  );
  await settles(page, frames);
  disc = await centre();
  expect(disc.x).toBeGreaterThan(1200);
  await expect
    .poll(async () => (await total.boundingBox())!.x)
    .toBeLessThan(disc.x - 17);
  box = (await total.boundingBox())!;
  expect(Math.abs(box.x + box.width - (disc.x - 17.5))).toBeLessThanOrEqual(1);
  expect(box.x + box.width).toBeLessThanOrEqual(1280);
  for (const card of await coveredOf(page))
    expect(overlap(box, card), JSON.stringify(card)).toBe(false);
  // a selected point mass: its mass beside its ball; the total does not show
  await massTree(page)
    .getByRole("treeitem", { name: /^rudder_mass_port/ })
    .click();
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  const own = page.locator('[data-mark-label="rudder_mass_port"]');
  await expect(own).toBeVisible();
  await expect(own).toHaveText("0.400 kg");
  await expect(total).toHaveCount(0);
  box = (await own.boundingBox())!;
  for (const card of await coveredOf(page))
    expect(overlap(box, card), JSON.stringify(card)).toBe(false);
  // nothing selected: no label
  await page.keyboard.press("Escape");
  const free = await page.evaluate(() => (window as any).__studio.free);
  await page.mouse.click(free.x + free.w - 30, free.y + free.h - 30);
  await expect(page.locator("[data-mark-label]")).toHaveCount(0);
});

/** Points of the ring of gyration `k` of the total, in body axes: `count` points on a circle
 *  of the radius of gyration about its axis through the total centre of gravity. */
function ringPointsOf(scene: SceneMessage, k: number, count: number) {
  const { cg_m, axes, gyration_m } = scene.mass.total;
  const a = axes[k];
  const helper = Math.abs(a[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  const cross = (p: number[], q: number[]) => [
    p[1] * q[2] - p[2] * q[1],
    p[2] * q[0] - p[0] * q[2],
    p[0] * q[1] - p[1] * q[0],
  ];
  const unit = (p: number[]) => p.map((v) => v / Math.hypot(...p));
  const u = unit(cross(a, helper));
  const v = cross(a, u);
  return Array.from({ length: count }, (_, j) => {
    const t = (2 * Math.PI * j) / count;
    return cg_m.map(
      (c, i) => c + gyration_m[k] * (Math.cos(t) * u[i] + Math.sin(t) * v[i]),
    );
  });
}

test("with the layer Mass and sensors on and nothing selected, a click on the disc of the total selects the body; a ring drawn over a loft wins the click over the part", async ({
  page,
}) => {
  const scene = await openedMass(page);
  await page.getByRole("button", { name: /^Layers/ }).click();
  await page.getByRole("switch", { name: "Mass and sensors" }).click();
  await page.keyboard.press("Escape"); // the layers card closes
  await expect.poll(() => marksOf(page)).toContain(BODY);
  const selectionOf = () =>
    page.evaluate(() => (window as any).__studio.selection);
  const crumb = page
    .locator('[data-area="header"]')
    .getByRole("navigation", { name: "Path of the selection" });
  // the disc of the total centre of gravity
  const disc = await page.evaluate(
    (p) => (window as any).__studio.toScreen(p),
    scene.mass.total.cg_m,
  );
  await page.mouse.click(disc.x, disc.y);
  await expect.poll(selectionOf).toEqual({ things: [BODY], from: "view" });
  await expect(crumb.locator("[data-crumb]").last()).toHaveText("body");
  await expect(
    massTree(page).locator('[data-row="mass/body"][aria-selected="true"]'),
  ).toHaveCount(1);
  // clear: a click on empty space of the free area
  const free = await page.evaluate(() => (window as any).__studio.free);
  await page.mouse.click(free.x + free.w - 30, free.y + free.h - 30);
  await expect.poll(selectionOf).toEqual({ things: [], from: null });
  // a point of a ring where a shown loft is under the line on the screen: with the layer off
  // the pick there gives the part
  const points = [0, 1, 2].flatMap((k) => ringPointsOf(scene, k, 96));
  const found = await page.evaluate((list) => {
    const studio = (window as any).__studio;
    studio.layers.set("mass", false);
    try {
      for (const point of list) {
        const at = studio.toScreen(point);
        if (document.elementFromPoint(at.x, at.y)?.tagName !== "CANVAS")
          continue;
        const hit = studio.pickAt(at.x, at.y);
        if (hit?.kind === "part") return { at, part: hit.name };
      }
      return null;
    } finally {
      studio.layers.set("mass", true);
    }
  }, points);
  expect(found, "a ring crosses a loft on the screen").not.toBeNull();
  await expect.poll(() => marksOf(page)).toContain(BODY);
  // the ring is drawn over the loft: the click gets the body, not the part
  await page.mouse.click(found!.at.x, found!.at.y);
  await expect.poll(selectionOf).toEqual({ things: [BODY], from: "view" });
});
