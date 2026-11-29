// The view under `vite preview`, with no studio server: the back end of each page parameter,
// the frames on demand, the header line with no link, the buttons of the camera; then the first view
// on the recorded session of the guide catamaran, replayed on a routed websocket. The test on
// a real server is skeleton.spec.ts (npm run e2e:server).
import { expect, test } from "@playwright/test";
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
