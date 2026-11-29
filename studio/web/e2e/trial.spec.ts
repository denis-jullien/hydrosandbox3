import { expect, test, type Page } from "@playwright/test";

type Rgb = [number, number, number];

/** The colour of the pixels at `points` (CSS pixels) of a PNG screenshot, decoded by the page. */
async function pixelsOf(
  page: Page,
  png: Buffer,
  points: { x: number; y: number }[],
) {
  return page.evaluate(
    async ({ base64, points }) => {
      const image = new Image();
      image.src = `data:image/png;base64,${base64}`;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.width;
      canvas.height = image.height;
      const context = canvas.getContext("2d")!;
      context.drawImage(image, 0, 0);
      const ratio = window.devicePixelRatio;
      return points.map(({ x, y }) => {
        const d = context.getImageData(
          Math.round(x * ratio),
          Math.round(y * ratio),
          1,
          1,
        ).data;
        return [d[0], d[1], d[2]] as [number, number, number];
      });
    },
    { base64: png.toString("base64"), points },
  );
}

/** The view background of theme.css, as the page reads it. */
async function backgroundOf(page: Page): Promise<Rgb> {
  const hex = await page.evaluate(() =>
    getComputedStyle(document.documentElement)
      .getPropertyValue("--view-background")
      .trim(),
  );
  expect(hex).toMatch(/^#[0-9a-f]{6}$/i);
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as Rgb;
}

const difference = (a: Rgb, b: Rgb) =>
  a.reduce((sum, v, i) => sum + Math.abs(v - b[i]), 0);

/** The four lines of the page that say the back end in use and why. */
const BACKEND_LINES = [
  "Back end: WebGPU",
  "Back end: WebGL2 (asked by the page parameter)",
  "Back end: WebGL2 (this browser has no WebGPU)",
  "Back end: WebGL2 (WebGPU did not start)",
];

const framesOf = (page: Page): Promise<number> =>
  page.evaluate(() => (window as any).__studio.frames);

for (const gl of ["webgl2", ""]) {
  test(`the trial page draws with gl=${gl || "default"}`, async ({ page }) => {
    await page.goto(`/?gl=${gl}`);
    await page.waitForFunction(() => (window as any).__studio?.frames > 0);
    const backend = await page.evaluate(() => (window as any).__studio.backend);
    if (gl === "webgl2") expect(backend).toBe("webgl2");
    const line = (await page.locator("p.backend").textContent())?.trim();
    if (gl === "webgl2") expect(line).toBe(BACKEND_LINES[1]);
    else expect(BACKEND_LINES).toContain(line);
    test.info().annotations.push({ type: "backend", description: line });
    const before = await page.evaluate(() => (window as any).__studio.frames);
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => (window as any).__studio.frames)).toBe(
      before,
    ); // on demand
    await page.getByText("first node").click(); // the tree block takes a click
    await expect(page.getByText("child of first")).toBeVisible();
    const png = await page.screenshot({
      path: `test-results/trial-${gl || "default"}.png`,
    });
    // the box is drawn: the pixel at the projected centre of the box is not the background
    const centre = await page.evaluate(() =>
      (window as any).__studio.boxCentre(),
    );
    const corner = { x: 4, y: (page.viewportSize()?.height ?? 800) - 4 }; // nothing is drawn here
    const [atBox, atCorner] = await pixelsOf(page, png, [centre, corner]);
    const background = await backgroundOf(page);
    expect(difference(atCorner, background)).toBeLessThanOrEqual(6); // the clear colour is the theme
    expect(difference(atBox, background)).toBeGreaterThan(60);
    expect(await framesOf(page)).toBe(before); // the click drew no frame
  });
}

test("the tree block opens, closes and selects; the panel becomes small", async ({
  page,
}) => {
  await page.goto("/?gl=webgl2");
  await page.waitForFunction(() => (window as any).__studio?.frames > 0);
  await page.waitForTimeout(200); // the frames of the start
  const before = await framesOf(page);
  const first = page.getByRole("treeitem", { name: "first node" });
  await expect(page.getByText("child of first")).toHaveCount(0); // closed at the start
  await first.click();
  await expect(first).toHaveAttribute("aria-selected", "true");
  await expect(first).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByText("Selected: first")).toBeVisible();
  await first.click(); // a second click closes it
  await expect(first).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByText("child of first")).toHaveCount(0);
  // the arrow of SvTree opens a node and does not select it
  const second = page.getByRole("treeitem", { name: "second node" });
  await second.locator("button").first().click();
  await expect(page.getByText("child of second")).toBeVisible();
  await expect(second).toHaveAttribute("aria-selected", "false");
  // the keys of SvTree act on its active row (the last row clicked or reached by a key)
  await first.focus();
  await page.keyboard.press("ArrowDown"); // to "second node"
  await expect(second).toBeFocused();
  await page.keyboard.press("ArrowLeft"); // closes it
  await expect(page.getByText("child of second")).toHaveCount(0);
  // the title of the panel makes it small (its title only), then full again
  const title = page.getByRole("button", { name: "Tree" });
  const panel = page.locator("section.panel").first();
  const full = (await panel.boundingBox())!.height;
  await title.click();
  await expect(title).toHaveAttribute("aria-expanded", "false");
  await expect
    .poll(async () => (await panel.boundingBox())!.height)
    .toBeLessThan(60);
  await page.screenshot({ path: "test-results/trial-small-panel.png" });
  await title.click();
  await expect
    .poll(async () => (await panel.boundingBox())!.height)
    .toBeCloseTo(full, 0);
  // the button block takes a click
  await page.getByRole("button", { name: "Count a click" }).click();
  await expect(page.getByText("Clicks: 1")).toBeVisible();
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before); // the clicks in the panels drew no frame
});
