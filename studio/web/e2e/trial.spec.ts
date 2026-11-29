// The page under `vite preview`: there is no studio server, so the page has no link. Task 11
// replaces this file with the end-to-end test on the server.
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
