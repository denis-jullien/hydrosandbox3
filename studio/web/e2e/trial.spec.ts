// The page under `vite preview`: there is no studio server, so the page has no link and no
// craft. Task 11 replaces this file with the end-to-end test on the server.
import { expect, test, type Page } from "@playwright/test";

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
