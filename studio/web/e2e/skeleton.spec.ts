// The end-to-end test of the step on a real studio server (playwright.server.config.ts): the
// guide catamaran on the WebGL2 back end. A part picked in the tree shows its line in the text
// (the text card opens with its key); a part picked in the view shows its panel card; a click on
// a card does not reach the view. Then a second server that this test starts and stops: the
// header says that the link is lost, and the picture is current again when the server is back
// on the same port.
import { spawn, type ChildProcess } from "node:child_process";
import { createServer } from "node:net";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { framesOf } from "./replay.ts";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
/** The Python of the environment `studio`: the test ends the server by its own pid. */
const PYTHON = join(ROOT, ".pixi", "envs", "studio", "bin", "python");
const CAT = join(ROOT, "tests", "craft", "data", "guide", "cat.yaml");
const PARTS = 7; // front_foil, the two front struts, the two rudders and the two elevators

const treeOf = (page: Page) => page.locator('[data-panel="tree"]');

/** Wait until the tree has the CAD group of the reference `planform`: its read reached the
 *  page (the filter of the tree opens the rows that hold a match). */
async function referenceRead(page: Page, timeout: number) {
  const tree = treeOf(page);
  await tree.getByLabel("Filter the tree").fill("front_foil_planform");
  await expect(
    tree.getByRole("treeitem", { name: "front_foil_planform", exact: true }),
  ).toBeVisible({ timeout });
  await tree.getByLabel("Filter the tree").fill("");
}
const thingOf = (page: Page) => page.locator('[data-panel="selection"]');
/** The lines of the header: a state that a person must see (the band of step 1). */
const linesOf = (page: Page) =>
  page.locator('[data-area="header"] [role="status"]');
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
const projectOf = (page: Page, thing: string) =>
  page.evaluate((t) => (window as any).__studio.project(t), thing);
const onCanvas = (page: Page, p: { x: number; y: number }) =>
  page.evaluate(
    ({ x, y }) => document.elementFromPoint(x, y)?.tagName === "CANVAS",
    p,
  );

/** Wait until the view holds all parts and the reference, and a frame came after them. */
async function drawn(page: Page, timeout = 60_000) {
  await page.waitForFunction(
    (parts) =>
      (window as any).__studio?.drawnParts === parts &&
      (window as any).__studio.times.firstFrame !== null,
    PARTS,
    { timeout },
  );
}

/** No frame in 500 ms. */
async function idle(page: Page) {
  const before = await framesOf(page);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before);
}

test("open the catamaran, pick a part in the tree, see its line; pick in the view", async ({
  page,
}) => {
  await page.goto("/?gl=webgl2");
  const tree = treeOf(page);
  const parts = tree.getByRole("treeitem", { name: "Parts", exact: true });
  await expect(parts).toBeVisible({ timeout: 60_000 });
  await drawn(page);
  expect(await page.evaluate(() => (window as any).__studio.backend)).toBe(
    "webgl2",
  );
  await referenceRead(page, 5_000);
  // the group Parts is open at the first craft that builds; a click on its label would close it
  if ((await parts.getAttribute("aria-expanded")) !== "true")
    await parts.click();
  await tree.getByRole("treeitem", { name: /^front_foil/ }).click();
  // the text card is closed at the open: its key opens it at the line of the part
  const text = page.locator('[data-panel="text"]');
  await expect(text).toHaveCount(0);
  await page.keyboard.press("F8");
  await expect(text.locator(".cm-selected-thing")).toContainText("front_foil");
  await expect(thingOf(page).locator("[data-card-title]")).toHaveText(
    "front_foil",
  );
  await expect(page.locator('[data-area="foot"]')).toContainText(
    /front_foil.*cat\.yaml:\d+/,
  );
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "tree",
  });
  await page.waitForTimeout(300); // the frames of the outline
  await idle(page); // frames on demand: none while idle

  // the panel card and the text card opened over the view: Fit puts the craft in the free
  // area again;
  // then a click on the canvas at the projected centre of the port rudder selects it
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await page.waitForTimeout(300);
  const rudder = await projectOf(page, "rudder_port");
  expect(rudder).not.toBe(null);
  expect(await onCanvas(page, rudder)).toBe(true);
  await page.mouse.click(rudder.x, rudder.y);
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "view",
  });
  const thing = thingOf(page);
  await expect(thing.locator("[data-card-title]")).toHaveText("rudder_port");
  await expect(thing).toContainText("port copy of the piece 'aft' (aft.yaml)");
  await expect(text.locator(".cm-selected-thing")).toHaveText("rudder");
  expect(await page.evaluate(() => (window as any).__studio.text)).toEqual({
    file: "aft.yaml",
    line: expect.any(Number),
  });

  // a click on the tree panel at a place over a part does not change the selection
  const filter = tree.locator("input");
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
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "view",
  });
});

/** A free port of 127.0.0.1. */
function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      const port = typeof address === "object" && address ? address.port : 0;
      probe.close(() => resolve(port));
    });
  });
}

/** Start a server of the catamaran on `port`; resolve when it prints its address. */
function startServer(port: number, kept: string): Promise<ChildProcess> {
  const child = spawn(
    PYTHON,
    [
      "-m",
      "hydrosandbox_studio",
      CAT,
      "--port",
      String(port),
      "--no-open",
    ].concat(["--kept", kept]),
    { cwd: ROOT, stdio: ["ignore", "pipe", "inherit"] },
  );
  return new Promise((resolve, reject) => {
    const limit = setTimeout(() => {
      reject(new Error(`the server gave no address in 30 s (port ${port})`));
    }, 30_000);
    let out = "";
    child.stdout!.on("data", (data: Buffer) => {
      out += data.toString();
      if (out.includes(`hs studio: http://127.0.0.1:${port}`)) {
        clearTimeout(limit);
        resolve(child);
      }
    });
    child.once("exit", (code) => {
      clearTimeout(limit);
      reject(new Error(`the server ended with code ${code}: ${out}`));
    });
  });
}

/** Send SIGTERM to `child`; resolve when it ended (SIGKILL after 15 s). */
function stopServer(child: ChildProcess): Promise<void> {
  return new Promise((resolve) => {
    if (child.exitCode !== null || child.signalCode !== null) return resolve();
    const limit = setTimeout(() => child.kill("SIGKILL"), 15_000);
    child.once("exit", () => {
      clearTimeout(limit);
      resolve();
    });
    child.kill("SIGTERM");
  });
}

test("the server stops: the header says no link; it starts again: the picture is current", async ({
  page,
}) => {
  const port = await freePort();
  const kept = join(ROOT, "studio", "web", "test-results", "restart-kept");
  const children: ChildProcess[] = [];
  try {
    children.push(await startServer(port, kept));
    await page.goto(`http://127.0.0.1:${port}/?gl=webgl2`);
    await drawn(page);
    const band = linesOf(page);
    await expect(band).toHaveCount(0);

    const chip = page.locator('[data-area="header"] [data-state-chip]');
    await expect(chip).toBeVisible();
    await stopServer(children[0]);
    await expect(band).toContainText("no link to the server (trying again)", {
      timeout: 10_000,
    });
    // no old "all good" beside the line of the lost link
    await expect(chip).toHaveCount(0);
    expect(await page.evaluate(() => (window as any).__studio.drawnParts)).toBe(
      PARTS,
    ); // the last picture stays

    children.push(await startServer(port, kept));
    // the tries come after 1 s, 2 s, 4 s, then each 10 s
    await expect(band).toHaveCount(0, { timeout: 30_000 });
    // when the line goes, the page has the session of the new server AND its craft: the old
    // picture is not shown as current while the new server loads
    const types: string[] = await page.evaluate(() =>
      (window as any).__studio.times.server.map(
        (m: { type: string }) => m.type,
      ),
    );
    const second = types.indexOf("session", types.indexOf("session") + 1);
    expect(types.filter((type) => type === "session")).toHaveLength(2);
    expect(types.indexOf("craft", second)).toBeGreaterThan(second);
    await page.waitForFunction(
      (parts) => (window as any).__studio.drawnParts === parts,
      PARTS,
      { timeout: 30_000 },
    );
    await expect(
      treeOf(page).getByRole("treeitem", { name: "Parts", exact: true }),
    ).toBeVisible();
    await referenceRead(page, 30_000);
    // the chip of the craft of the new server is back
    await expect(chip).toBeVisible();
  } finally {
    for (const child of children) await stopServer(child);
  }
});
