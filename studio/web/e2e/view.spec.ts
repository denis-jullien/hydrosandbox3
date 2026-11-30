// The view under `vite preview`, with no studio server: the back end of each page parameter,
// the frames on demand, the header line with no link, the buttons of the camera; then the first view
// on the recorded session of the guide catamaran, replayed on a routed websocket; then the mass
// marks on the record of its variant with the point masses and a radar; then the view cube.
// The test on a real server is skeleton.spec.ts (npm run e2e:server).
import { expect, test, type Page } from "@playwright/test";
import { BODY, type SceneMessage } from "../src/lib/link/protocol.ts";
import { recorded, type Recorded } from "../src/lib/testing/record.ts";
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
});

/** The unit vector from the target to the camera. */
const directionOf = (view: View) => {
  const d = view.position.map((p, k) => p - view.target[k]);
  const n = Math.hypot(...d);
  return d.map((v) => v / n);
};
/** The three-quarter view: the corner Top, Bow, Stbd of the view cube. */
const THREE_QUARTER = [1, -1, 1].map((v) => v / Math.sqrt(3));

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
  // the disc near the right edge of the window: no room at its right, the label goes left. The
  // square of the fit is under the view cube and the triad, so that their area is not in the
  // way of this step (the test "a number label of a mass mark does not lie on the view cube or
  // the triad" checks that rule)
  const frames = await framesOf(page);
  const cube = await areaOf(page);
  await page.evaluate((r) => (window as any).__studio.fitIn(r), {
    x: 1190,
    y: cube.y + cube.h + 20,
    w: 80,
    h: 300,
  });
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

// The view cube (view/cube.ts) and the body axes under it (view/axes.ts) on the record of the
// catamaran.

type Rect = { x: number; y: number; w: number; h: number };
type AxisEnd = "x" | "nx" | "y" | "ny" | "z" | "nz";
type Point = { x: number; y: number };

/** The width of the cube, CSS pixels (CUBE_SIZE_PX of cube.ts), and its gap to the top and the
 *  right edges of the free area. */
const CUBE_PX = 136;
const CUBE_GAP_PX = 8;
/** The width of the triad under the cube (TRIAD_SIZE_PX of axes.ts), its gap to the cube
 *  (TRIAD_GAP_PX of cube.ts) and the length of an arrow in the screen plane (LENGTH of
 *  axes.ts), CSS pixels. */
const TRIAD_PX = 80;
const TRIAD_GAP_PX = 4;
const ARROW_PX = 26;

/** Open the page on the record of the catamaran; wait for the parts and the first view. */
async function openedCat(page: Page) {
  const record = recorded("cat");
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
  return record;
}

/** Switch the layer of the grid and the axes off (the hook of the layers) and wait for its
 *  frame. */
async function gridOff(page: Page): Promise<void> {
  const before = await framesOf(page);
  await page.evaluate(() => (window as any).__studio.layers.set("grid", false));
  await settles(page, before);
}

/** The rectangle of the cube and of the triad under it: the cover of a fit (`cube.rect()`). */
const areaOf = (page: Page): Promise<Rect> =>
  page.evaluate(() => (window as any).__studio.cube.rect());
/** The rectangle of the cube only. */
const cubeRectOf = (page: Page): Promise<Rect> =>
  page.evaluate(() => (window as any).__studio.cube.cubeRect());
type Line = { start: Point; end: Point };
/** The lines of the triad (window places, CSS pixels) and its box. */
type Triad = { x: Line; y: Line; z: Line; rect: Rect };
const triadOf = (page: Page): Promise<Triad> =>
  page.evaluate(() => (window as any).__studio.cube.triad());

/** An axis of the triad as the page drew it: the start of its line and the tip of its head
 *  (window places, read from the SVG), or the sign of an axis across the screen. */
type DrawnAxis =
  { start: Point; tip: Point } | { sign: "to you" | "away" | null };

/** The triad as it is drawn now: read from the elements of `[data-body-axes]`. */
const drawnTriadOf = (
  page: Page,
): Promise<Record<"x" | "y" | "z", DrawnAxis>> =>
  page.evaluate(() => {
    const root = document.querySelector("[data-body-axes]")!;
    const box = root.querySelector("svg")!.getBoundingClientRect();
    const at = (x: number, y: number) => ({ x: box.left + x, y: box.top + y });
    const one = (axis: string) => {
      const line = root.querySelector(`line[data-axis="${axis}"]`);
      const head = root.querySelector(`polygon[data-axis="${axis}"]`);
      if (line !== null && head !== null) {
        const n = (name: string) => Number(line.getAttribute(name));
        const [tx, ty] = head
          .getAttribute("points")!
          .trim()
          .split(/\s+/)[0]
          .split(",")
          .map(Number);
        return { start: at(n("x1"), n("y1")), tip: at(tx, ty) };
      }
      const sign = root.querySelector(`[data-sign="${axis}"]`);
      const away = root.querySelector(`[data-sign="${axis}"][data-away]`);
      return { sign: away ? "away" : sign ? "to you" : null };
    };
    return { x: one("x"), y: one("y"), z: one("z") } as any;
  });

/** Check that the drawn triad is the triad of the view now (`cube.triad()`, 1 px): each
 *  line starts at the common start and its head ends at the end of the axis; an axis shorter
 *  than 0.4 of the length of an arrow (ARROW_PX) has a sign and no line. */
async function expectDrawnTriadOfTheView(
  page: Page,
): Promise<Record<"x" | "y" | "z", DrawnAxis>> {
  const triad = await triadOf(page);
  const drawn = await drawnTriadOf(page);
  const facts = JSON.stringify({ triad, drawn });
  for (const axis of ["x", "y", "z"] as const) {
    const line = triad[axis];
    const length = Math.hypot(
      line.end.x - line.start.x,
      line.end.y - line.start.y,
    );
    const d = drawn[axis];
    if ("start" in d) {
      expect(length, facts).toBeGreaterThanOrEqual(0.4 * ARROW_PX - 0.01);
      for (const [a, b] of [
        [d.start, line.start],
        [d.tip, line.end],
      ]) {
        expect(Math.abs(a.x - b.x), facts).toBeLessThanOrEqual(1);
        expect(Math.abs(a.y - b.y), facts).toBeLessThanOrEqual(1);
      }
    } else {
      expect(length, facts).toBeLessThan(0.4 * ARROW_PX + 0.01);
      expect(d.sign, facts).not.toBeNull();
    }
  }
  return drawn;
}
const faceOf = (page: Page, end: AxisEnd): Promise<Point | null> =>
  page.evaluate((e) => (window as any).__studio.cube.faceAt(e), end);
const atTargetOf = (page: Page): Promise<AxisEnd | null> =>
  page.evaluate(() => (window as any).__studio.cube.atTarget());
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
const freeOf = (page: Page): Promise<Rect> =>
  page.evaluate(() => (window as any).__studio.free);
/** The box of the element of the cube in the window. */
const cubeBoxOf = (page: Page) =>
  page.locator("[data-view-cube]").boundingBox();
const meets = (a: Rect, b: Rect): boolean =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** Wait for the frames of an action, then check that no frame comes in 2 s. */
async function idleFor2s(page: Page): Promise<void> {
  await page.waitForTimeout(300);
  const after = await framesOf(page);
  await page.waitForTimeout(2000);
  expect(await framesOf(page)).toBe(after);
}

/** Wait until no frame comes in 500 ms (a turn of the cube ends), then check that no frame
 *  comes in 2 s. */
async function quietFor2s(page: Page): Promise<void> {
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
  await idleFor2s(page);
}

/** A button of the bar of the view; wait for its frames. */
async function viewButton(page: Page, label: string): Promise<void> {
  const before = await framesOf(page);
  await page
    .getByRole("button", { name: new RegExp(`^${label.replace("/", "\\/")}`) })
    .click();
  await settles(page, before);
}

/** A click on the face `end` of the cube: the turn draws frames and ends at the face, then the
 *  page is idle for 2 s. */
async function clickFace(page: Page, end: AxisEnd): Promise<void> {
  const at = await faceOf(page, end);
  expect(at, `the face ${end} is in sight`).not.toBeNull();
  const before = await framesOf(page);
  await page.mouse.click(at!.x, at!.y);
  await expect.poll(() => atTargetOf(page)).toBe(end);
  expect(await framesOf(page)).toBeGreaterThan(before);
  await idleFor2s(page);
}

const expectSameView = (a: View, b: View) => {
  for (const k of [0, 1, 2]) {
    expect(Math.abs(a.position[k] - b.position[k])).toBeLessThan(1e-6);
    expect(Math.abs(a.target[k] - b.target[k])).toBeLessThan(1e-9);
  }
  expect(a.ortho).toBe(b.ortho);
  const at = (v: View) => (v as unknown as { targetAt: number[] }).targetAt;
  expect(at(a)).toEqual(at(b));
};

/** The place of the target on the screen, CSS pixels (`targetAt` times the window size). */
async function targetOnScreen(page: Page): Promise<Point> {
  const view = (await viewOf(page)) as View & { targetAt: number[] };
  const { width, height } = page.viewportSize()!;
  return { x: view.targetAt[0] * width, y: view.targetAt[1] * height };
}

/** The centre of the fit area: the larger of the strip at the left of the cube and the triad
 *  and the strip under them, inside the free area. */
async function fitCentreOf(page: Page): Promise<Point> {
  const free = await freeOf(page);
  const cube = await areaOf(page);
  const left = { x: free.x, y: free.y, w: cube.x - free.x, h: free.h };
  const bottom = cube.y + cube.h;
  const under = {
    x: free.x,
    y: bottom,
    w: free.w,
    h: free.y + free.h - bottom,
  };
  const a = left.w * left.h >= under.w * under.h ? left : under;
  return { x: a.x + a.w / 2, y: a.y + a.h / 2 };
}

/** The target is at the centre of the fit area (half a pixel). */
async function expectTargetAtFitCentre(page: Page): Promise<void> {
  const at = await targetOnScreen(page);
  const centre = await fitCentreOf(page);
  expect(
    Math.abs(at.x - centre.x),
    JSON.stringify({ at, centre }),
  ).toBeLessThan(0.5);
  expect(
    Math.abs(at.y - centre.y),
    JSON.stringify({ at, centre }),
  ).toBeLessThan(0.5);
}

/** Show or hide the cube and the triad with the test hook (not F9: F9 moves the cards); wait
 *  for the frame. */
async function showCube(page: Page, on: boolean): Promise<void> {
  const before = await framesOf(page);
  await page.evaluate((v) => (window as any).__studio.cube.show(v), on);
  await settles(page, before);
}

type Drawn = {
  /** The box of the pixels that differ, CSS pixels of the window; null: none. */
  box: Rect | null;
  /** For each body axis, the count of the pixels that differ and have its colour. */
  axes: Record<"x" | "y" | "z", number>;
};

/** The pixels of two screenshots `a` and `b` of `area` that differ by more than 8 of 255 in a
 *  channel. A pixel that differs has the colour of an axis when each channel is within 16 of
 *  the token. The screenshots have the pixels of the device (2 for each CSS pixel at DPR 2). */
function differenceOf(
  page: Page,
  a: Buffer,
  b: Buffer,
  area: Rect,
): Promise<Drawn> {
  return page.evaluate(
    async ({ a, b, area }) => {
      const decode = async (data: string) => {
        const image = new Image();
        image.src = `data:image/png;base64,${data}`;
        await image.decode();
        const canvas = document.createElement("canvas");
        canvas.width = image.width;
        canvas.height = image.height;
        const g = canvas.getContext("2d")!;
        g.drawImage(image, 0, 0);
        return g.getImageData(0, 0, canvas.width, canvas.height);
      };
      const p = await decode(a);
      const q = await decode(b);
      const css = getComputedStyle(document.documentElement);
      const rgb = (name: string) => {
        const hex = css.getPropertyValue(name).trim();
        return [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
      };
      const colours = {
        x: rgb("--axis-x"),
        y: rgb("--axis-y"),
        z: rgb("--axis-z"),
      };
      const axes = { x: 0, y: 0, z: 0 };
      let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
      for (let y = 0; y < p.height; y += 1)
        for (let x = 0; x < p.width; x += 1) {
          const i = 4 * (y * p.width + x);
          if (
            [0, 1, 2].every((c) => Math.abs(p.data[i + c] - q.data[i + c]) <= 8)
          )
            continue;
          [x0, y0, x1, y1] = [
            Math.min(x0, x),
            Math.min(y0, y),
            Math.max(x1, x),
            Math.max(y1, y),
          ];
          for (const k of ["x", "y", "z"] as const)
            if (
              [0, 1, 2].every(
                (c) => Math.abs(p.data[i + c] - colours[k][c]) <= 16,
              )
            )
              axes[k] += 1;
        }
      const scale = p.width / area.w; // device pixels for each CSS pixel
      const box =
        x1 < 0
          ? null
          : {
              x: area.x + x0 / scale,
              y: area.y + y0 / scale,
              w: (x1 - x0 + 1) / scale,
              h: (y1 - y0 + 1) / scale,
            };
      return { box, axes };
    },
    { a: a.toString("base64"), b: b.toString("base64"), area },
  );
}

/** A screenshot of `area`. */
const shotOf = (page: Page, area: Rect): Promise<Buffer> =>
  page.screenshot({
    clip: { x: area.x, y: area.y, width: area.w, height: area.h },
  });

/** What the cube and the triad draw in `area`: two screenshots of the same view and size, one
 *  with them shown and one with them hidden through the test hook. The grid, the axis lines of
 *  the scene and the craft are in both: they do not count. */
async function drawnIn(page: Page, area: Rect): Promise<Drawn> {
  const view = await viewOf(page);
  const shown = await shotOf(page, area);
  await showCube(page, false);
  const hidden = await shotOf(page, area);
  await showCube(page, true);
  expect(await viewOf(page)).toEqual(view);
  return differenceOf(page, shown, hidden, area);
}

/** `rect` with `by` CSS pixels more on each side. */
const grown = (rect: Rect, by: number): Rect => ({
  x: rect.x - by,
  y: rect.y - by,
  w: rect.w + 2 * by,
  h: rect.h + 2 * by,
});

/** The width and the height, CSS pixels, of the drawn rounded cube face on (the Top view), in
 *  its element of CUBE_PX. Measured by `drawnIn` at a device pixel ratio of 1 and of 2 (task 4:
 *  96 x 96, centred on the element; it was 88 x 88 for the cube of 128 px with the radius 0.3
 *  of the package). (The camera of the package, 26 degrees at 7 half-widths, gives 98 px for a
 *  face of half-width 1 at its depth of 6 in an element of 136 px; the round edge of the cube,
 *  radius 0.16, is a little behind that depth.) */
const FACE_ON_PX = 96;

/** Check that the cube drawn face on is FACE_ON_PX wide and high (2 px) and centred on the
 *  rectangle of the cube (1.5 px). The screenshots are of that rectangle only: the triad is
 *  under it. */
async function expectCubeDrawnFaceOn(page: Page): Promise<void> {
  const rect = await cubeRectOf(page);
  const drawn = (await drawnIn(page, rect)).box!;
  expect(drawn, "the cube is drawn").not.toBeNull();
  const facts = JSON.stringify({ rect, drawn });
  expect(Math.abs(drawn.w - FACE_ON_PX), facts).toBeLessThanOrEqual(2);
  expect(Math.abs(drawn.h - FACE_ON_PX), facts).toBeLessThanOrEqual(2);
  expect(
    Math.abs(drawn.x + drawn.w / 2 - (rect.x + rect.w / 2)),
    facts,
  ).toBeLessThanOrEqual(1.5);
  expect(
    Math.abs(drawn.y + drawn.h / 2 - (rect.y + rect.h / 2)),
    facts,
  ).toBeLessThanOrEqual(1.5);
}

test("a click on a face of the view cube gives the camera of its button; the cube follows the buttons; no frame 2 s after a click", async ({
  page,
}) => {
  // about 23 s of waits for idle frames; the replay tier draws each frame in software
  // (SwiftShader, about 220 ms), and a busy CPU is slower
  test.setTimeout(60_000);
  await openedCat(page);
  // the cube follows the bar: at the face z after Top, at no face in the 3/4 view (a corner)
  await viewButton(page, "Top");
  expect(await atTargetOf(page)).toBe("z");
  await viewButton(page, "3/4");
  expect(await atTargetOf(page)).toBeNull();
  // in the 3/4 view the faces Top, Bow and Stbd are in sight; Stern is not
  expect(await faceOf(page, "nx")).toBeNull();
  for (const [end, label] of [
    ["z", "Top"],
    ["ny", "Side"],
    ["x", "Front"],
  ] as const) {
    await viewButton(page, "3/4");
    await clickFace(page, end);
    const cube = await viewOf(page);
    await viewButton(page, label);
    expectSameView(cube, await viewOf(page));
    expect(await atTargetOf(page)).toBe(end);
  }
  // Stern: an orbit of half a turn on the canvas from the 3/4 view (an orbit keeps the target
  // and the distance) puts it in sight
  await viewButton(page, "3/4");
  const free = await freeOf(page);
  const y = free.y + free.h - 60;
  const from = free.x + free.w / 2 - 200;
  await page.mouse.move(from, y);
  await page.mouse.down();
  await page.mouse.move(from + 400, y, { steps: 10 });
  await page.mouse.up();
  await clickFace(page, "nx");
  const cube = await viewOf(page);
  await viewButton(page, "Back");
  expectSameView(cube, await viewOf(page));
  expect(await atTargetOf(page)).toBe("nx");
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
});

test("a click on the view cube over a part selects nothing; a drag from the cube to the canvas and a drag from the canvas to the cube select nothing and do not jump", async ({
  page,
}) => {
  // about 23 s of waits for idle frames; the replay tier draws each frame in software
  // (SwiftShader, about 220 ms), and a busy CPU is slower
  test.setTimeout(60_000);
  await openedCat(page);
  const rect = await cubeRectOf(page);
  // the craft under the cube: a fit in the rectangle of the cube
  let frames = await framesOf(page);
  await page.evaluate((r) => (window as any).__studio.fitIn(r), rect);
  await settles(page, frames);
  /** A place in the cube where the view would pick a part. */
  const over = await page.evaluate((r) => {
    const studio = (window as any).__studio;
    for (let y = r.y + 4; y < r.y + r.h; y += 4)
      for (let x = r.x + 4; x < r.x + r.w; x += 4) {
        const element = document.elementFromPoint(x, y);
        if (!element?.closest("[data-view-cube]")) continue;
        if (studio.pickAt(x, y)?.kind === "part") return { x, y };
      }
    return null;
  }, rect);
  expect(over, "a part under the cube").not.toBeNull();
  await page.mouse.click(over!.x, over!.y); // it can turn the view to a face, an edge or a corner
  await quietFor2s(page);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });

  // a drag that starts on the cube and ends on a part of the canvas: the cube turns the view;
  // no part is selected, and the view stays where the drag left it
  await viewButton(page, "3/4");
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await page.waitForTimeout(300);
  const part = await page.evaluate(() =>
    (window as any).__studio.project("front_foil"),
  );
  expect(
    await page.evaluate(
      ({ x, y }) => document.elementFromPoint(x, y)?.tagName,
      part,
    ),
  ).toBe("CANVAS");
  const top = (await faceOf(page, "z"))!;
  let before = await viewOf(page);
  await page.mouse.move(top.x, top.y);
  await page.mouse.down();
  await page.mouse.move(part.x, part.y, { steps: 10 });
  await page.mouse.up();
  let after = await viewOf(page);
  expect(after.position).not.toEqual(before.position);
  await idleFor2s(page);
  expect(await viewOf(page)).toEqual(after);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });

  // a drag that starts on the canvas and ends on the cube: the orbit turns the view; the cube
  // starts no turn of its own. The drag starts from the 3/4 view and is 260 px to the right
  // and 120 px up: an orbit of 117 degrees about the vertical and of 54 degrees down, which
  // ends 18 degrees or more from each face, edge and corner view. (A drag from the foot of
  // the free area went to the pole under the craft; there the view is the view of the face
  // Bottom when the turn about the vertical is by chance near a quarter turn.)
  await viewButton(page, "3/4");
  const end = { x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 };
  const start = { x: end.x - 260, y: end.y + 120 };
  expect(
    await page.evaluate(
      ({ x, y }) => document.elementFromPoint(x, y)?.tagName,
      start,
    ),
  ).toBe("CANVAS");
  before = await viewOf(page);
  frames = await framesOf(page);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(end.x, end.y, { steps: 10 });
  await page.mouse.up();
  after = await viewOf(page);
  expect(after.position).not.toEqual(before.position);
  // an orbit: the target stays
  after.target.forEach((t, k) => expect(t).toBeCloseTo(before.target[k], 9));
  expect(await framesOf(page)).toBeGreaterThan(frames);
  await idleFor2s(page);
  expect(await viewOf(page)).toEqual(after);
  expect(await atTargetOf(page)).toBeNull();
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
});

/** For each part of `record`, the eight corners of the box of its loft, body axes. */
function cornersOfParts(record: Recorded[]): Map<string, number[][]> {
  const boxes = new Map<string, number[][]>();
  for (const { message, frames } of record) {
    if (message.type !== "part") continue;
    const k = message.arrays.findIndex((a) => a.name === "loft_points");
    const points = new Float32Array(frames[k]);
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < points.length; i += 1) {
      min[i % 3] = Math.min(min[i % 3], points[i]);
      max[i % 3] = Math.max(max[i % 3], points[i]);
    }
    boxes.set(
      message.name,
      [0, 1, 2, 3, 4, 5, 6, 7].map((c) =>
        [0, 1, 2].map((axis) => (c & (1 << axis) ? max[axis] : min[axis])),
      ),
    );
  }
  return boxes;
}

/** The parts of `names` whose box on the screen meets the rectangle of the cube and the triad. */
async function partsUnderCube(
  page: Page,
  boxes: Map<string, number[][]>,
  names: string[],
): Promise<string[]> {
  const rect = await areaOf(page);
  const under: string[] = [];
  for (const name of names) {
    const screen: Point[] = await page.evaluate(
      (corners) =>
        corners.map((c: number[]) => (window as any).__studio.toScreen(c)),
      boxes.get(name)!,
    );
    const xs = screen.map((p) => p.x);
    const ys = screen.map((p) => p.y);
    const box = {
      x: Math.min(...xs),
      y: Math.min(...ys),
      w: Math.max(...xs) - Math.min(...xs),
      h: Math.max(...ys) - Math.min(...ys),
    };
    if (meets(box, rect)) under.push(name);
  }
  return under;
}

test("the first view, Fit and the Fit of a selection keep the parts out from under the view cube", async ({
  page,
}) => {
  const record = await openedCat(page);
  const boxes = cornersOfParts(record);
  const all = [...boxes.keys()];
  expect(all).toHaveLength(7);
  // the first view, settled (the catamaran in the 3/4 view: no part is under the cube also
  // with no cover; the Side view below has one). Its target is at the centre of the fit area:
  // with no cover it is at the centre of the free area, about 68 px to the right.
  expect(await partsUnderCube(page, boxes, all)).toEqual([]);
  await expectTargetAtFitCentre(page);
  /** A fit of all in the whole free area, as with no cover: a part is under the cube. This
   *  shows that the next fit has a part to keep out. */
  const noCover = async () => {
    const frames = await framesOf(page);
    await page.evaluate(() =>
      (window as any).__studio.fitIn((window as any).__studio.free),
    );
    await settles(page, frames);
    expect(await partsUnderCube(page, boxes, all)).not.toEqual([]);
  };
  // Fit all in the Side view
  await viewButton(page, "Side");
  await noCover();
  let before = await framesOf(page);
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await settles(page, before);
  expect(await partsUnderCube(page, boxes, all)).toEqual([]);
  // the Fit of the ribbon with the group Parts selected, in the Top view (the panel card
  // makes the free area narrower)
  const tree = page.locator('[data-panel="tree"]');
  const fit = page
    .locator('[data-area="ribbon"]')
    .getByRole("button", { name: "Fit", exact: true });
  await tree.getByRole("treeitem", { name: "Parts", exact: true }).click();
  await expect(fit).toBeVisible();
  await viewButton(page, "Top");
  await noCover();
  before = await framesOf(page);
  await fit.click();
  await settles(page, before);
  expect(await partsUnderCube(page, boxes, all)).toEqual([]);
  // the Fit of the ribbon with rudder_port selected, in the 3/4 view
  await viewButton(page, "3/4");
  await tree.getByRole("treeitem", { name: "aft", exact: true }).click();
  await tree.getByRole("treeitem", { name: /^rudder_port/ }).click();
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["rudder_port"], from: "tree" });
  before = await framesOf(page);
  await fit.click();
  await settles(page, before);
  expect(await partsUnderCube(page, boxes, ["rudder_port"])).toEqual([]);
  await expectTargetAtFitCentre(page);
});

test("the buttons of the view and a click on a face of the cube put the target at the centre of the fit area, as Fit does: no part goes under the cube", async ({
  page,
}) => {
  const record = await openedCat(page);
  const boxes = cornersOfParts(record);
  const all = [...boxes.keys()];
  await viewButton(page, "Fit");
  await expectTargetAtFitCentre(page);
  for (const label of ["Top", "Side", "Front", "Back", "3/4"]) {
    await viewButton(page, label);
    await expectTargetAtFitCentre(page);
  }
  await viewButton(page, "Fit");
  await viewButton(page, "Top");
  expect(await partsUnderCube(page, boxes, all)).toEqual([]);
  await viewButton(page, "3/4");
  await viewButton(page, "Fit");
  await clickFace(page, "z");
  await expectTargetAtFitCentre(page);
  expect(await partsUnderCube(page, boxes, all)).toEqual([]);
});

test("F9 hides the view cube and the triad with the cards: the area hides, the cube takes no input, they are not drawn, no frame comes; F9 again shows them", async ({
  page,
}) => {
  // about 27 s: many waits for idle frames, each frame in software (SwiftShader, about 220 ms)
  test.setTimeout(60_000);
  await openedCat(page);
  await viewButton(page, "Top");
  await page.mouse.move(640, 790); // the pointer off the cube
  // the drawn triad of the Top view: x goes up, z (away from the person) is the sign "away"
  const top = await expectDrawnTriadOfTheView(page);
  expect("tip" in top.x && top.x.tip.y < top.x.start.y - 5).toBe(true);
  expect(top.z).toEqual({ sign: "away" });
  const area = page.locator("[data-cube-area]");
  const cube = page.locator("[data-view-cube]");
  await expect(area).toBeVisible();
  await expect(cube).not.toHaveAttribute("aria-disabled");
  await expectCubeDrawnFaceOn(page); // at DPR 1
  const rect = await areaOf(page);
  // the view with the cube and the triad hidden through the hook (the cards do not move)
  await showCube(page, false);
  const hidden = await shotOf(page, rect);
  await showCube(page, true);
  await page.keyboard.press("F9");
  await expect(area).toBeHidden();
  await expect(cube).toHaveAttribute("aria-disabled", "true"); // gizmo.enabled is false
  await quietFor2s(page);
  // the place of the cube and of the triad is as with them hidden: no pixel of the cube and no
  // pixel of an axis colour of the triad
  expect(
    (await differenceOf(page, await shotOf(page, rect), hidden, rect)).box,
  ).toBeNull();
  await page.keyboard.press("F9");
  await expect(area).toBeVisible();
  await expect(cube).not.toHaveAttribute("aria-disabled");
  await quietFor2s(page);
  await expectCubeDrawnFaceOn(page);
  const { axes } = await drawnIn(page, (await triadOf(page)).rect);
  expect(
    Math.min(axes.x, axes.y, axes.z),
    JSON.stringify(axes),
  ).toBeGreaterThan(10);

  // F9, the Side view (Quick find: the bar of the view is hidden), F9: the cube and the
  // triad are drawn for the new view
  await page.keyboard.press("F9");
  await expect(area).toBeHidden();
  await quietFor2s(page);
  await page.keyboard.press("Control+k");
  const list = page.getByRole("dialog");
  await expect(list).toBeVisible();
  await page.keyboard.type("Side");
  let frames = await framesOf(page);
  await list.getByRole("option", { name: /^Side/ }).first().click();
  await expect(list).toHaveCount(0);
  await settles(page, frames);
  frames = await framesOf(page);
  await page.keyboard.press("F9");
  await expect(area).toBeVisible();
  await settles(page, frames);
  await page.mouse.move(640, 790);
  await quietFor2s(page);
  expect(await atTargetOf(page)).toBe("ny"); // the face Stbd: the Side view
  await expectCubeDrawnFaceOn(page);
  const side = await expectDrawnTriadOfTheView(page);
  expect("tip" in side.z && side.z.tip.y > side.z.start.y + 5).toBe(true);
  expect("tip" in side.x && side.x.tip.x > side.x.start.x + 5).toBe(true);
  expect(side.y).toEqual({ sign: "to you" });
});

test("an orbit with the mass labels shown does not place the view cube again; the triad turns with the view", async ({
  page,
}) => {
  await openedMass(page);
  await massTree(page)
    .getByRole("treeitem", { name: "Mass", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await expect(page.locator("[data-mark-label]").first()).toBeVisible();
  // the ended jobs leave the job status card 5 s after their end (a change of a card, which
  // places the cube one time): wait for it
  await expect(page.locator('[data-panel="jobs"]')).toContainText("no job", {
    timeout: 10_000,
  });
  await quietFor2s(page);
  const placed = () =>
    page.evaluate(() => (window as any).__studio.cube.placed());
  const before = await placed();
  const drawn = await expectDrawnTriadOfTheView(page);
  const frames = await framesOf(page);
  const free = await freeOf(page);
  const y = free.y + free.h - 60;
  const x = free.x + free.w / 2 - 150;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 300, y - 40, { steps: 30 });
  await page.mouse.up();
  await quietFor2s(page);
  expect(await framesOf(page)).toBeGreaterThan(frames + 15);
  // the triad was drawn again for the new view (an arrow turned, or became a sign) and the
  // cube was not placed again
  const after = await expectDrawnTriadOfTheView(page);
  const turned = (["x", "y", "z"] as const).some((axis) => {
    const [a, b] = [drawn[axis], after[axis]];
    if (!("tip" in a) || !("tip" in b))
      return JSON.stringify(a) !== JSON.stringify(b);
    return Math.hypot(a.tip.x - b.tip.x, a.tip.y - b.tip.y) > 1;
  });
  expect(turned, JSON.stringify({ drawn, after })).toBe(true);
  expect(await placed()).toBe(before);
  // a change of a text in a card (it can change the size of the card) places the cube
  await page.evaluate(() => {
    const title = document.querySelector(
      '[data-panel="tree"] [data-card-title]',
    )!;
    const walker = document.createTreeWalker(title, NodeFilter.SHOW_TEXT);
    const node = walker.nextNode()!;
    node.nodeValue = `${node.nodeValue} `;
  });
  await expect.poll(placed).toBeGreaterThan(before);
});

test("a number label of a mass mark does not lie on the view cube or the triad: with the disc of the total just left of their area the label goes to another side; with them hidden it is at the right of the disc", async ({
  page,
}) => {
  test.setTimeout(60_000); // the replay tier draws in software: about 220 ms for each frame
  const scene = await openedMass(page);
  await massTree(page)
    .getByRole("treeitem", { name: "Mass", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  const total = page.locator(`[data-mark-label="${BODY}"]`);
  await expect(total).toBeVisible();
  // the ended jobs leave the job status card 5 s after their end (a change of a card can move
  // the area): wait for it
  await expect(page.locator('[data-panel="jobs"]')).toContainText("no job", {
    timeout: 10_000,
  });
  const area = await areaOf(page);
  const disc = (): Promise<Point> =>
    page.evaluate(
      (p) => (window as any).__studio.toScreen(p),
      scene.mass.total.cg_m,
    );
  // the disc 30 px left of the area, at its middle height: a fit of the craft in a small
  // square, then a fit in the same square moved by the miss (the size of the square sets the
  // camera distance; its place only moves the picture)
  const want = { x: area.x - 30, y: area.y + area.h / 2 };
  let square = { x: want.x - 40, y: want.y - 40, w: 80, h: 80 };
  for (let k = 0; k < 2; k += 1) {
    const frames = await framesOf(page);
    await page.evaluate((r) => (window as any).__studio.fitIn(r), square);
    await settles(page, frames);
    const at = await disc();
    square = {
      ...square,
      x: square.x + want.x - at.x,
      y: square.y + want.y - at.y,
    };
  }
  const at = await disc();
  expect(Math.abs(at.x - want.x), JSON.stringify(at)).toBeLessThanOrEqual(2);
  expect(Math.abs(at.y - want.y), JSON.stringify(at)).toBeLessThanOrEqual(2);
  expect(await areaOf(page)).toEqual(area);
  await expect(total).toBeVisible();
  const boxOf = async (): Promise<Rect> => {
    const b = (await total.boundingBox())!;
    return { x: b.x, y: b.y, w: b.width, h: b.height };
  };
  const label = await boxOf();
  // the place at the right of the disc (10 px, its casing 1.5 px, a gap of 6 px) lies on the
  // area: the label is on another side
  const right = {
    x: at.x + 17.5,
    y: at.y - label.h / 2,
    w: label.w,
    h: label.h,
  };
  const facts = JSON.stringify({ at, label, area });
  expect(meets(right, area), facts).toBe(true);
  expect(meets(label, area), facts).toBe(false);
  // the cube and the triad hidden by the hook (the cards do not move): the area is no cover,
  // and the label is at the right of the disc, on the place of the area
  await showCube(page, false);
  await expect(total).toBeVisible();
  const hidden = await boxOf();
  expect(
    Math.abs(hidden.x - right.x),
    JSON.stringify(hidden),
  ).toBeLessThanOrEqual(1);
  expect(meets(hidden, area), JSON.stringify(hidden)).toBe(true);
  // shown again: the label is off the area again
  await showCube(page, true);
  await expect(total).toBeVisible();
  expect(meets(await boxOf(), area)).toBe(false);
});

test("at 1280 x 800 and at 1100 x 700 with a part selected and the text card open the view cube and the triad are inside the window, in the free area and under no card", async ({
  page,
}) => {
  expect(page.viewportSize()).toEqual({ width: 1280, height: 800 });
  await openedCat(page);
  const tree = page.locator('[data-panel="tree"]');
  await tree.getByRole("treeitem", { name: "aft", exact: true }).click();
  await tree.getByRole("treeitem", { name: /^rudder_port/ }).click();
  await expect(page.locator('[data-panel="selection"]')).toBeVisible();
  await page.keyboard.press("F8");
  await expect(page.locator('[data-panel="text"] [data-card]')).toBeVisible();
  const rounded = (r: Rect) => [r.x, r.y, r.w, r.h].map(Math.round);
  const boxOf = async (selector: string) => {
    const box = (await page.locator(selector).boundingBox())!;
    return rounded({ x: box.x, y: box.y, w: box.width, h: box.height });
  };
  for (const size of [
    { width: 1280, height: 800 },
    { width: 1100, height: 700 },
  ]) {
    await page.setViewportSize(size);
    await page.waitForTimeout(300);
    const rect = await areaOf(page);
    // the elements are where the hook says
    await expect.poll(() => boxOf("[data-cube-area]")).toEqual(rounded(rect));
    expect(await boxOf("[data-view-cube]")).toEqual(
      rounded(await cubeRectOf(page)),
    );
    expect(await boxOf("[data-body-axes]")).toEqual(
      rounded((await triadOf(page)).rect),
    );
    expect([rect.w, rect.h]).toEqual([
      CUBE_PX,
      CUBE_PX + TRIAD_GAP_PX + TRIAD_PX,
    ]);
    expect(rect.x).toBeGreaterThanOrEqual(0);
    expect(rect.y).toBeGreaterThanOrEqual(0);
    expect(rect.x + rect.w).toBeLessThanOrEqual(size.width);
    expect(rect.y + rect.h).toBeLessThanOrEqual(size.height);
    const free = await freeOf(page);
    expect(rect.x).toBeGreaterThanOrEqual(free.x);
    expect(rect.y).toBeGreaterThanOrEqual(free.y);
    expect(rect.x + rect.w).toBeLessThanOrEqual(free.x + free.w);
    expect(rect.y + rect.h).toBeLessThanOrEqual(free.y + free.h);
    const cards = await coveredOf(page);
    expect(cards.length).toBeGreaterThan(0);
    for (const card of cards)
      expect(
        meets(rect, { x: card.x, y: card.y, w: card.width, h: card.height }),
        JSON.stringify({ size, card }),
      ).toBe(false);
  }
});

test.describe("with a device pixel ratio of 2", () => {
  test.use({ deviceScaleFactor: 2, viewport: { width: 1600, height: 900 } });

  test("the view cube keeps its size in CSS pixels and its place at the top right of the free area after a resize; it is drawn face on at the size of DPR 1, centred on its place", async ({
    page,
  }) => {
    await openedCat(page);
    expect(await page.evaluate(() => window.devicePixelRatio)).toBe(2);
    await viewButton(page, "Top");
    await page.mouse.move(800, 890); // the pointer off the cube
    const placed = async () => {
      const box = (await cubeBoxOf(page))!;
      const free = await freeOf(page);
      return {
        width: Math.round(box.width),
        height: Math.round(box.height),
        top: Math.round(box.y - free.y),
        right: Math.round(free.x + free.w - (box.x + box.width)),
      };
    };
    const expected = {
      width: CUBE_PX,
      height: CUBE_PX,
      top: CUBE_GAP_PX,
      right: CUBE_GAP_PX,
    };
    expect(await placed()).toEqual(expected);
    await expectCubeDrawnFaceOn(page);
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect.poll(placed).toEqual(expected);
    const box = (await cubeBoxOf(page))!;
    const rect = await cubeRectOf(page);
    expect(Math.round(box.x)).toBe(Math.round(rect.x));
    expect(Math.round(box.y)).toBe(Math.round(rect.y));
    await quietFor2s(page);
    await expectCubeDrawnFaceOn(page);
  });
});

// The body axes: a triad under the view cube, in the area of the cube (view/axes.ts). The card
// of the axes marker at the foot right is gone.

/** The hover text of the area of the cube and the triad. */
const AXES_TITLE = "Body axes: x forward, y starboard, z down";

test.describe("the body axes at 1600 x 900", () => {
  test.use({ viewport: { width: 1600, height: 900 } });

  test("the body axes are a triad under the view cube with no card: its place, the hover text, its directions in the 3/4 view and its colours; after Fit all no part is under the cube or the triad", async ({
    page,
  }) => {
    const record = await openedCat(page);
    // no element of the old card, and none of its words in the text of the page
    await expect(page.locator(".axes-marker")).toHaveCount(0);
    const text = await page.evaluate(() => document.body.innerText);
    expect(text).not.toMatch(/forward|starboard|\bdown\b/i);
    // the hover text is on the area, and the cube and the triad show it (no title of their own)
    const area = page.locator("[data-cube-area]");
    await expect(area).toHaveAttribute("title", AXES_TITLE);
    expect(
      await page.evaluate(() =>
        ["[data-view-cube]", "[data-body-axes]"].map(
          (selector) =>
            document
              .querySelector(selector)
              ?.closest("[title]")
              ?.hasAttribute("data-cube-area") ?? false,
        ),
      ),
    ).toEqual([true, true]);
    // the place: nothing selected, no card at the right: the cube is 8 px from the right edge
    // of the window; the triad is centred under the cube, 4 px under it
    const cube = await cubeRectOf(page);
    const triad = await triadOf(page);
    expect(1600 - (cube.x + cube.w)).toBe(8);
    expect(
      Math.abs(triad.rect.x + triad.rect.w / 2 - (cube.x + cube.w / 2)),
    ).toBeLessThanOrEqual(2);
    expect(triad.rect.y - (cube.y + cube.h)).toBeCloseTo(TRIAD_GAP_PX, 6);
    expect([triad.rect.w, triad.rect.h]).toEqual([TRIAD_PX, TRIAD_PX]);
    expect(triad.rect.x).toBeGreaterThanOrEqual(0);
    expect(triad.rect.x + triad.rect.w).toBeLessThanOrEqual(1600);
    expect(triad.rect.y + triad.rect.h).toBeLessThanOrEqual(900);
    expect(await areaOf(page)).toEqual({
      x: cube.x,
      y: cube.y,
      w: CUBE_PX,
      h: CUBE_PX + TRIAD_GAP_PX + TRIAD_PX,
    });
    // the 3/4 view (the first view): z goes down the screen, y to the side of the face Stbd
    // and x to the side of the face Bow
    directionOf(await viewOf(page)).forEach((v, k) =>
      expect(v).toBeCloseTo(THREE_QUARTER[k], 6),
    );
    const centre = { x: cube.x + cube.w / 2, y: cube.y + cube.h / 2 };
    const along = (line: Line, face: Point) =>
      (line.end.x - line.start.x) * (face.x - centre.x) +
      (line.end.y - line.start.y) * (face.y - centre.y);
    expect(triad.z.end.y).toBeGreaterThan(triad.z.start.y + 5);
    expect(along(triad.x, (await faceOf(page, "x"))!)).toBeGreaterThan(0);
    expect(along(triad.y, (await faceOf(page, "ny"))!)).toBeGreaterThan(0);
    for (const axis of ["x", "y", "z"] as const)
      for (const p of [triad[axis].start, triad[axis].end]) {
        expect(p.x).toBeGreaterThanOrEqual(triad.rect.x);
        expect(p.x).toBeLessThanOrEqual(triad.rect.x + triad.rect.w);
        expect(p.y).toBeGreaterThanOrEqual(triad.rect.y);
        expect(p.y).toBeLessThanOrEqual(triad.rect.y + triad.rect.h);
      }
    // the triad draws pixels of each of the three axis colours (the axis lines of the scene
    // are in both screenshots: they do not count)
    const { axes, box } = await drawnIn(page, triad.rect);
    expect(box).not.toBeNull();
    for (const axis of ["x", "y", "z"] as const)
      expect(axes[axis], JSON.stringify(axes)).toBeGreaterThan(10);
    // after Fit all no part meets the box of the cube and the triad
    const boxes = cornersOfParts(record);
    await viewButton(page, "Fit");
    expect(await partsUnderCube(page, boxes, [...boxes.keys()])).toEqual([]);
  });
});

test("a click in the box of the triad over a part selects nothing and draws no frame; a drag that starts there does nothing", async ({
  page,
}) => {
  await openedCat(page);
  await viewButton(page, "Top"); // the first view ends
  const triad = await triadOf(page);
  // the craft under the triad: a fit in its box
  let frames = await framesOf(page);
  await page.evaluate((r) => (window as any).__studio.fitIn(r), triad.rect);
  await settles(page, frames);
  /** A place in the triad box where the view would pick a part. */
  const over = await page.evaluate((r) => {
    const studio = (window as any).__studio;
    for (let y = r.y + 2; y < r.y + r.h; y += 2)
      for (let x = r.x + 2; x < r.x + r.w; x += 2) {
        const element = document.elementFromPoint(x, y);
        if (!element?.closest("[data-body-axes]")) continue;
        if (studio.pickAt(x, y)?.kind === "part") return { x, y };
      }
    return null;
  }, triad.rect);
  expect(over, "a part under the triad").not.toBeNull();
  const view = await viewOf(page);
  frames = await framesOf(page);
  await page.mouse.click(over!.x, over!.y);
  await idleFor2s(page);
  expect(await framesOf(page)).toBe(frames);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  expect(await viewOf(page)).toEqual(view);
  // a drag from the triad box to the canvas: no orbit, no selection
  await page.mouse.move(over!.x, over!.y);
  await page.mouse.down();
  await page.mouse.move(over!.x - 200, over!.y + 120, { steps: 10 });
  await page.mouse.up();
  await idleFor2s(page);
  expect(await framesOf(page)).toBe(frames);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  expect(await viewOf(page)).toEqual(view);
});

// The grid and the axis lines (view/grid.ts): the layer "Grid and axes" is on at the start.

/** The grid of the page hook. */
type Grid = {
  size_m: number | null;
  step_m: number;
  lines: number;
  segments: number;
};
const gridOf = (page: Page): Promise<Grid> =>
  page.evaluate(() => (window as any).__studio.grid);

/** The red, green and blue of each pixel of a square of `2 * r + 1` CSS pixels about (x, y), at
 *  a device pixel ratio of 1. */
async function pixelsAt(
  page: Page,
  { x, y }: Point,
  r: number,
): Promise<number[][]> {
  const png = await page.screenshot({
    clip: {
      x: Math.round(x) - r,
      y: Math.round(y) - r,
      width: 2 * r + 1,
      height: 2 * r + 1,
    },
  });
  return page.evaluate(async (data) => {
    const image = new Image();
    image.src = `data:image/png;base64,${data}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const g = canvas.getContext("2d")!;
    g.drawImage(image, 0, 0);
    const px = g.getImageData(0, 0, canvas.width, canvas.height).data;
    const out: number[][] = [];
    for (let i = 0; i < px.length; i += 4)
      out.push([px[i], px[i + 1], px[i + 2]]);
    return out;
  }, png.toString("base64"));
}

/** The view ground of theme.css as red, green and blue. */
async function groundOf(page: Page): Promise<number[]> {
  const hex = await page.evaluate(() =>
    getComputedStyle(document.documentElement)
      .getPropertyValue("--view-background")
      .trim(),
  );
  return [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
}

/** The largest difference of a channel of `pixel` from `ground`. */
const offGround = (pixel: number[], ground: number[]) =>
  Math.max(...pixel.map((c, k) => Math.abs(c - ground[k])));

/** True when (x, y) is in the free area of the view and out of the rectangle of the cube and
 *  the triad, with `by` pixels to spare. */
async function inFreeView(page: Page, p: Point, by: number): Promise<boolean> {
  const free = await freeOf(page);
  const cube = await areaOf(page);
  const inside =
    p.x >= free.x + by &&
    p.x <= free.x + free.w - by &&
    p.y >= free.y + by &&
    p.y <= free.y + free.h - by;
  return inside && !meets(grown(cube, by), { x: p.x, y: p.y, w: 0, h: 0 });
}

const toScreen = (page: Page, body: number[]): Promise<Point> =>
  page.evaluate((b) => (window as any).__studio.toScreen(b), body);

test("a click on a part with the grid between the camera and the part selects the part; the grid and the axis lines are never picked", async ({
  page,
}) => {
  const record = await openedCat(page);
  await viewButton(page, "Top");
  const { step_m } = await gridOf(page);
  // the camera is above the plane z = 0 of the body axes (view z up: the body z is -z)
  const view = await viewOf(page);
  expect(view.position[2]).toBeGreaterThan(0);
  // a place on the grid line x = k * step (and on the axis line y for k = 0) where the view
  // picks a part
  const found = await page.evaluate(
    ({ step }) => {
      const studio = (window as any).__studio;
      for (let k = -20; k <= 20; k += 1)
        for (let y = -0.6; y <= 0.6; y += 0.01) {
          const at = studio.toScreen([k * step, y, 0]);
          if (document.elementFromPoint(at.x, at.y)?.tagName !== "CANVAS")
            continue;
          const hit = studio.pickAt(at.x, at.y);
          if (hit?.kind === "part") return { at, name: hit.name as string };
        }
      return null;
    },
    { step: step_m },
  );
  expect(found, "a part under a grid line").not.toBeNull();
  // the part is all under the plane (body z > 0): the grid is between the camera and the part
  const corners = cornersOfParts(record).get(found!.name)!;
  for (const c of corners) expect(c[2]).toBeGreaterThan(0);
  await page.mouse.click(found!.at.x, found!.at.y);
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: [found!.name], from: "view" });
  // where the view shows only the grid, the pick finds nothing: two places on grid lines
  // between the front foil and the elevators (x = -0.4 m), on the line y = 0 and y = 0.2 m
  for (const body of [
    [-0.4, 0, 0],
    [-0.4, 0.2, 0],
  ]) {
    const at = await toScreen(page, body);
    expect(await inFreeView(page, at, 4)).toBe(true);
    expect(
      await page.evaluate(
        ({ x, y }) => (window as any).__studio.pickAt(x, y),
        at,
      ),
    ).toBeNull();
  }
});

test("Fit all gives the same view with the layer Grid and axes on and off", async ({
  page,
}) => {
  await openedCat(page);
  await viewButton(page, "3/4");
  await viewButton(page, "Fit");
  const on = await viewOf(page);
  await gridOff(page);
  await viewButton(page, "Side"); // another view, then the 3/4 view and Fit again
  await viewButton(page, "3/4");
  await viewButton(page, "Fit");
  const off = await viewOf(page);
  on.position.forEach((v, k) => expect(off.position[k]).toBeCloseTo(v, 9));
  on.target.forEach((v, k) => expect(off.target[k]).toBeCloseTo(v, 9));
  expect(off.ortho).toBe(on.ortho);
});

test.describe("at 1600 x 900", () => {
  test.use({ viewport: { width: 1600, height: 900 } });

  test("after Fit all in the 3/4 view a heavy grid line near the origin has the blend of its alpha over the ground; the far end of the line x = 0 is the view ground, also when it is in the window; the line is faint near its end", async ({
    page,
  }) => {
    await openedCat(page);
    await viewButton(page, "3/4");
    await viewButton(page, "Fit");
    await page.mouse.move(800, 890); // the pointer off the cube
    const { step_m, lines } = await gridOf(page);
    expect(step_m).toBe(0.05); // cat: 1.06 m
    const n = (lines / 2 - 1) / 2; // 2 * (2n + 1) lines
    const ground = await groundOf(page);
    const major = await lineOff(page, "--grid-major-alpha", ground);
    /** A place on the heavy line y = -10 steps, between two crossings, where the view picks
     *  nothing, in the free area, with the line of sight 30 degrees or more from the plane
     *  (no fade with the line of sight). */
    const onLine = async (): Promise<Point | null> => {
      for (let k = -30; k <= 30; k += 1) {
        const place = [(k + 0.5) * step_m, -10 * step_m, 0];
        if ((await sightFadeAt(page, place)) < 1) continue;
        const at = await toScreen(page, place);
        if (!(await inFreeView(page, at, 4))) continue;
        const hit = await page.evaluate(
          ({ x, y }) => (window as any).__studio.pickAt(x, y),
          at,
        );
        if (hit === null) return at;
      }
      return null;
    };
    /** The far end of the line x = 0 (port, away from the camera) on the screen. */
    const farEnd = () => toScreen(page, [0, -n * step_m, 0]);
    const expectLineDrawn = async () => {
      const at = await onLine();
      expect(at, "a free place on a grid line").not.toBeNull();
      const most = mostOff(await pixelsAt(page, at!, 1), ground);
      const facts = JSON.stringify({ at, most, major });
      // the line is there, and it is the heavy line blended over the ground
      expect(most, facts).toBeGreaterThan(0.5 * major);
      expect(Math.abs(most - major), facts).toBeLessThanOrEqual(LINE_TOLERANCE);
    };
    const expectFarEndGround = async () => {
      const end = await farEnd();
      const pixel = (await pixelsAt(page, end, 0))[0];
      expect(
        offGround(pixel, ground),
        JSON.stringify({ end, pixel }),
      ).toBeLessThanOrEqual(3);
    };
    await expectLineDrawn();
    // the same line fades with the line of sight: a place on it, away from the camera, where
    // the factor of the line of sight is 0.3 to 0.7 (the distance from the origin is under 3
    // sizes: no fade with the distance), has the heavy line times that factor
    let low: { place: number[]; sight: number; at: Point } | null = null;
    for (let k = -30; k <= 30 && low === null; k += 1) {
      const place = [(k + 0.5) * step_m, -10 * step_m, 0];
      const sight = await sightFadeAt(page, place);
      if (sight < 0.3 || sight > 0.7) continue;
      const at = await toScreen(page, place);
      if (!(await inFreeView(page, at, 4))) continue;
      const hit = await page.evaluate(
        ({ x, y }) => (window as any).__studio.pickAt(x, y),
        at,
      );
      if (hit === null) low = { place, sight, at };
    }
    expect(low, "a place in the fade of the line of sight").not.toBeNull();
    const lowMost = mostOff(await pixelsAt(page, low!.at, 1), ground);
    const lowFacts = JSON.stringify({ low, lowMost, major });
    expect(lowMost, lowFacts).toBeGreaterThanOrEqual(2);
    expect(lowMost, lowFacts).toBeLessThan(0.8 * major);
    expect(
      Math.abs(lowMost - low!.sight * major),
      lowFacts,
    ).toBeLessThanOrEqual(SIGHT_TOLERANCE);
    const inView = await inFreeView(page, await farEnd(), 2);
    test.info().annotations.push({
      type: "far end after Fit all",
      description: inView ? "in the view" : "out of the view",
    });
    if (inView) await expectFarEndGround();
    // a zoom out puts the far end in the view: it is the view ground there too
    for (
      let k = 0;
      k < 40 && !(await inFreeView(page, await farEnd(), 20));
      k += 1
    ) {
      const before = await framesOf(page);
      await page.mouse.move(800, 600);
      await page.mouse.wheel(0, 200);
      await expect.poll(() => framesOf(page)).toBeGreaterThan(before);
    }
    expect(
      await inFreeView(page, await farEnd(), 20),
      "the far end in the view",
    ).toBe(true);
    await page.mouse.move(800, 890);
    await page.waitForTimeout(300);
    await expectLineDrawn();
    await expectFarEndGround();
    const { size_m } = await gridOf(page);
    // the line x = 0 fades with the distance: at 5 sizes from the origin (the fade is 1/3
    // there) it is there and faint: the most off-ground pixel of a 3 x 3 square is 2 or more
    // and half of the heavy line near the origin or less. The place is on the starboard side
    // of the line, the side of the camera: the line of sight is 30 degrees or more from the
    // plane there (no fade with the line of sight). (The place was at 5.5 sizes on the port
    // side with the alpha 0.22: 1/6 of the alpha 0.15 is under 3 of 255.)
    const end = [0, 5 * size_m!, 0];
    await zoomOutUntil(page, () => toScreen(page, end));
    expect(await sightFadeAt(page, end)).toBe(1);
    const faint = await toScreen(page, end);
    const most = mostOff(await pixelsAt(page, faint, 1), ground);
    expect(most, JSON.stringify({ faint, most })).toBeGreaterThanOrEqual(2);
    expect(most, JSON.stringify({ faint, most })).toBeLessThanOrEqual(
      0.5 * major,
    );
  });

  test("the fade is round: a crossing of two heavy lines on the diagonal x = y at about 4.5 sizes from the origin is about half as dark as a crossing near the origin", async ({
    page,
  }) => {
    await openedCat(page);
    await viewButton(page, "3/4");
    await viewButton(page, "Fit");
    const { step_m, size_m } = await gridOf(page);
    const ground = await groundOf(page);
    // the heavy crossing (k, k) steps, k a multiple of 10, nearest to 4.5 sizes (forward and
    // to starboard: to the camera, so the line of sight is 30 degrees or more from the plane
    // and the fade with the line of sight is 1 there; away from the camera it is not)
    const k = 10 * Math.round((4.5 * size_m!) / (Math.SQRT2 * step_m) / 10);
    const place = [k * step_m, k * step_m, 0];
    const r = Math.hypot(place[0], place[1]) / size_m!;
    expect(r).toBeGreaterThan(4);
    expect(r).toBeLessThan(5);
    const fade = (6 - r) / 3; // gridFade of the round distance
    // The measure: the sum of the differences from the ground over a square of 5 x 5 px about
    // a crossing. The cover of a line in one pixel and in the next pixel add to a constant, so
    // the sum does not change with the place of the lines in their pixels (the darkest pixel
    // does). A thin line of a step between the heavy lines must be out of the square: a step is
    // 4.5 px or more on the screen.
    /** The crossing at `p`: its place on the screen, the length of one step on the screen there
     *  (the less of x and y), the sum of its square and its darkest pixel. */
    const read = async (p: number[]) => {
      const at = await toScreen(page, p);
      const ends = [
        await toScreen(page, [p[0] + step_m, p[1], 0]),
        await toScreen(page, [p[0], p[1] + step_m, 0]),
      ];
      const step = Math.min(
        ...ends.map((e) => Math.hypot(e.x - at.x, e.y - at.y)),
      );
      const pixels = await pixelsAt(page, at, 2);
      const sum = pixels.reduce((s, pixel) => s + offGround(pixel, ground), 0);
      return { at, step, sum, most: mostOff(pixels, ground) };
    };
    // The near crossing, read in the view of Fit (a step is many pixels there; after the zoom
    // out it is about 3 px at 10 steps from the origin): a heavy crossing 10 steps from the axes
    // (in full alpha, out of the axis lines), in the free view, with the full fade of the line
    // of sight, and with no part or reference in its square.
    let near: Awaited<ReturnType<typeof read>> | null = null;
    for (const [i, j] of [
      [10, 10],
      [10, -10],
      [-10, 10],
      [-10, -10],
    ]) {
      const p = [i * step_m, j * step_m, 0];
      const c = await toScreen(page, p);
      if (!(await inFreeView(page, c, 4))) continue;
      if ((await sightFadeAt(page, p)) !== 1) continue;
      const clear = await page.evaluate(
        (c) =>
          [-2, 0, 2].every((dx) =>
            [-2, 0, 2].every(
              (dy) =>
                (window as any).__studio.pickAt(c.x + dx, c.y + dy) === null,
            ),
          ),
        c,
      );
      if (!clear) continue;
      near = await read(p);
      break;
    }
    expect(near, "a near crossing in the view of Fit").not.toBeNull();
    await zoomOutUntil(page, () => toScreen(page, place));
    expect(await sightFadeAt(page, place)).toBe(1);
    const far = await read(place);
    const ratio = far.sum / near!.sum;
    const facts = JSON.stringify({ r, fade, ratio, near, far });
    console.log(`the fade is round: ${facts}`);
    for (const { step } of [near!, far])
      expect(step, `a thin line in a square: ${facts}`).toBeGreaterThanOrEqual(
        4.5,
      );
    // the line is there; the ratio of the sums is near the round fade f (0.44 here; the tokens
    // give 0.43 for the ratio, a run gave 0.32: the cause of that difference is not shown), not
    // near the full value (with the square distance, 3.3 sizes, the fade would be 0.9; the
    // tokens give 0.90 for the ratio)
    expect(far.most, facts).toBeGreaterThanOrEqual(2);
    expect(ratio, facts).toBeGreaterThan(0.2);
    expect(ratio, facts).toBeLessThan(0.75);
  });

  test("in the Side view with the camera 4 sizes from the target, a heavy line in front of the camera has the blend of the fade of its place", async ({
    page,
  }) => {
    await openedCat(page);
    await viewButton(page, "Side");
    const { step_m, size_m } = await gridOf(page);
    const size = size_m!;
    // the camera goes back to 4 sizes from the target (the wheel)
    const distance = async () => {
      const v = await viewOf(page);
      return Math.hypot(...v.position.map((p, k) => p - v.target[k]));
    };
    for (let k = 0; k < 60 && (await distance()) < 4 * size; k += 1) {
      const before = await framesOf(page);
      await page.mouse.move(800, 600);
      await page.mouse.wheel(0, 100);
      await expect.poll(() => framesOf(page)).toBeGreaterThan(before);
    }
    expect(await distance()).toBeGreaterThanOrEqual(4 * size);
    await page.mouse.move(800, 890); // the pointer off the cube
    await page.waitForTimeout(300);
    const view = await viewOf(page);
    // the body place of the camera: (x, -y, -z) of the view; it is to starboard (+y)
    const camera = [view.position[0], -view.position[1], -view.position[2]];
    const ground = await groundOf(page);
    const major = await lineOff(page, "--grid-major-alpha", ground);
    // the heavy line x = k * step nearest the target, and the place on it nearest the camera
    // that is in the free view (between two crossings), in the band of the fade (3 to 6 sizes)
    const k = 10 * Math.round(view.target[0] / step_m / 10);
    let place: number[] | null = null;
    for (
      let j = Math.floor(camera[1] / step_m) - 2;
      j * step_m > 3 * size;
      j -= 1
    ) {
      const candidate = [k * step_m, (j + 0.5) * step_m, 0];
      if (await inFreeView(page, await toScreen(page, candidate), 10)) {
        place = candidate;
        break;
      }
    }
    expect(place, "a place in the fade band in view").not.toBeNull();
    const r = Math.hypot(place![0], place![1]) / size;
    // the fade of the distance times the fade of the line of sight: the camera is near the
    // plane, so the line of sight to the place is at a small angle
    const sight = await sightFadeAt(page, place!);
    expect(sight).toBeGreaterThan(0.2);
    expect(sight).toBeLessThan(1);
    const fade = Math.min(1, Math.max(0, (6 - r) / 3)) * sight;
    const at = await toScreen(page, place!);
    const most = mostOff(await pixelsAt(page, at, 1), ground);
    const facts = JSON.stringify({
      camera,
      place,
      r,
      sight,
      fade,
      most,
      major,
      at,
    });
    expect(most, facts).toBeGreaterThanOrEqual(2);
    expect(Math.abs(most - fade * major), facts).toBeLessThanOrEqual(
      SIDE_TOLERANCE,
    );
    // far from the camera the line of sight is along the plane: the same line is not drawn
    // there. Places on it from 0.5 to 2.5 sizes from the origin, between two crossings, where
    // the view picks nothing: each is the view ground
    let alongPlane = 0;
    for (
      let j = Math.round((0.5 * size) / step_m);
      (j + 0.5) * step_m < 2.5 * size && alongPlane < 4;
      j += 3
    ) {
      const far = [k * step_m, (j + 0.5) * step_m, 0];
      if ((await sightFadeAt(page, far)) > 0) continue;
      const farAt = await toScreen(page, far);
      if (!(await inFreeView(page, farAt, 4))) continue;
      const hit = await page.evaluate(
        ({ x, y }) => (window as any).__studio.pickAt(x, y),
        farAt,
      );
      if (hit !== null) continue;
      const pixel = mostOff(await pixelsAt(page, farAt, 1), ground);
      expect(pixel, JSON.stringify({ far, farAt, pixel })).toBeLessThanOrEqual(
        3,
      );
      alongPlane += 1;
    }
    expect(alongPlane, "places along the plane").toBeGreaterThanOrEqual(2);
  });

  test("in the Side, Front and Back views with the orthographic camera the plane of the grid is seen along its edge: no grid line is drawn on it, and the axis lines stay", async ({
    page,
  }) => {
    await openedCat(page);
    await page.getByText("Orthographic", { exact: true }).click();
    const { step_m, size_m } = await gridOf(page);
    const ground = await groundOf(page);
    for (const name of ["Side", "Front", "Back"]) {
      await viewButton(page, name);
      await viewButton(page, "Fit");
      await page.mouse.move(800, 890); // the pointer off the cube
      await page.waitForTimeout(300);
      // the plane is a line on the screen. Places on it, half a step from a grid line, where
      // the view picks nothing, on the two sides of the origin (along x in the Side view,
      // along y in the Front and Back views), off the axis line of the positive side: each is
      // the view ground
      const axisEnd = 0.25 * size_m!;
      let checked = 0;
      for (let j = 3; j <= 60 && checked < 6; j += 1)
        for (const side of [-1, 1]) {
          const d = side * (j + 0.5) * step_m;
          if (d > 0 && d < axisEnd + step_m) continue; // on the axis line
          const place = name === "Side" ? [d, 0, 0] : [0, d, 0];
          expect(await sightFadeAt(page, place)).toBe(0);
          const at = await toScreen(page, place);
          if (!(await inFreeView(page, at, 4))) continue;
          const hit = await page.evaluate(
            ({ x, y }) => (window as any).__studio.pickAt(x, y),
            at,
          );
          if (hit !== null) continue;
          const most = mostOff(await pixelsAt(page, at, 2), ground);
          expect(
            most,
            JSON.stringify({ name, place, at, most }),
          ).toBeLessThanOrEqual(3);
          checked += 1;
        }
      expect(checked, `${name}: places on the plane`).toBeGreaterThanOrEqual(3);
      // an axis line that lies across the screen is drawn: its middle is not the ground
      const middle = (0.25 * size_m!) / 2;
      const axis = name === "Side" ? [middle, 0, 0] : [0, middle, 0];
      const on = mostOff(
        await pixelsAt(page, await toScreen(page, axis), 2),
        ground,
      );
      expect(on, `${name}: the axis line`).toBeGreaterThan(40);
    }
  });
});

/** The tolerances, of 255, of a heavy grid line against the blend of its alpha over the ground
 *  near the origin, of the place with the fade of the line of sight, and of the Side view
 *  check (their measures are in the reports of task 2 and task 4). The heavy line is 16 of 255
 *  off the ground with the alpha 0.15 (it was 24 with 0.22): the tolerances are smaller in the
 *  same ratio or more (they were 10 and 8). */
const LINE_TOLERANCE = 6;
const SIGHT_TOLERANCE = 4;
const SIDE_TOLERANCE = 3;

/** The two angles of the fade of the grid with the line of sight, degrees (SIGHT_NONE_RAD and
 *  SIGHT_FULL_RAD of grid.ts). */
const SIGHT_NONE_DEG = 10;
const SIGHT_FULL_DEG = 30;

/** The factor of the alpha of the grid at the body place `place` of the plane z = 0 for the
 *  view now (grid.ts, `gridSightFade`): 0 when the line of sight to the place is 10 degrees or
 *  less from the plane, 1 from 30 degrees, a straight line in the sine between. The line of
 *  sight is the line from the camera to the place; with the orthographic camera, the view
 *  direction. */
async function sightFadeAt(page: Page, place: number[]): Promise<number> {
  const view = await viewOf(page);
  // body axes: (x, -y, -z) of the view axes
  const body = (v: number[]) => [v[0], -v[1], -v[2]];
  const camera = body(view.position);
  const to = view.ortho ? body(view.target) : place;
  const sight = to.map((c, k) => c - camera[k]);
  const sine = Math.abs(sight[2]) / Math.hypot(...sight);
  const low = Math.sin((SIGHT_NONE_DEG * Math.PI) / 180);
  const high = Math.sin((SIGHT_FULL_DEG * Math.PI) / 180);
  return Math.min(1, Math.max(0, (sine - low) / (high - low)));
}

/** The largest difference from the ground, of 255, of the grid line tone `--grid-line` blended
 *  over the ground with the alpha of the token `alphaName`. The renderer blends in linear
 *  colour (the working colour space of three.js), then gives sRGB: the same here. */
async function lineOff(
  page: Page,
  alphaName: string,
  ground: number[],
): Promise<number> {
  const [hex, alpha] = await page.evaluate((n) => {
    const style = getComputedStyle(document.documentElement);
    return [
      style.getPropertyValue("--grid-line").trim(),
      style.getPropertyValue(n).trim(),
    ];
  }, alphaName);
  const a = parseFloat(alpha);
  const line = [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
  const linear = (c: number) => {
    const v = c / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const srgb = (v: number) =>
    255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055);
  const blend = ground.map((g, k) =>
    srgb(linear(g) * (1 - a) + linear(line[k]) * a),
  );
  return offGround(blend, ground);
}

/** The largest difference from the ground of the pixels. */
const mostOff = (pixels: number[][], ground: number[]) =>
  Math.max(...pixels.map((p) => offGround(p, ground)));

/** Zoom out with the wheel until the place `at()` is in the free view (20 px to spare). */
async function zoomOutUntil(
  page: Page,
  at: () => Promise<Point>,
): Promise<void> {
  for (let k = 0; k < 40 && !(await inFreeView(page, await at(), 20)); k += 1) {
    const before = await framesOf(page);
    await page.mouse.move(800, 600);
    await page.mouse.wheel(0, 200);
    await expect.poll(() => framesOf(page)).toBeGreaterThan(before);
  }
  expect(await inFreeView(page, await at(), 20), "the place in the view").toBe(
    true,
  );
  await page.mouse.move(800, 890); // the pointer off the cube
  await page.waitForTimeout(300);
}
