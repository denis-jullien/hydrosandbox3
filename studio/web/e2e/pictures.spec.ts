// The picture tests of the cards (design 15 of the page redesign) on the record of the MiniPOC,
// replayed on a routed websocket: the header and the ribbon, the tree card, the panel cards of a
// part and of Mesh, and the open list of the state chip; and on the record of the small craft (a
// point mass, a radar and a propeller): the panel card of Mass, and the header and the ribbon
// with a point mass selected.
// Each picture hides the canvas: the pixels of the 3-D view change with the GPU. The option
// `mask` of Playwright paints the box of the canvas over the picture, and the canvas is under
// each card, so the style sheet pictures.css hides the canvas and the view ground shows in
// its place. The accepted pictures are in pictures.spec.ts-snapshots/; they are made on this
// machine with its Chrome (the fonts are files of the repository). Make them again after a
// change of the look:
//   npx playwright test pictures --update-snapshots
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { madeSolve } from "../src/lib/testing/made.ts";
import { recorded } from "../src/lib/testing/record.ts";
import { replay, withoutJobs, withReferences } from "./replay.ts";

/** Open the page and replay `record` of `parts` parts with no `job` message (no picture is of
 *  a job: the job card says "no job" at once). Wait for the parts and for the fonts. */
async function opened(page: Page, record = withReferences(), parts = 9) {
  const { open, send, end } = await replay(page, withoutJobs(record));
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(
    (count) => (window as any).__studio?.drawnParts === count,
    parts,
  );
  await expect(page.locator("[data-job]")).toHaveCount(0);
  await page.evaluate(() => document.fonts.ready);
}

/** The record with the gate `ring_aspect` failed on front_foil and on rudder_port in a made
 *  `solve` message. */
function withBadRows() {
  const checks = ["front_foil", "rudder_port"].map((thing) => ({
    name: "ring_aspect",
    state: "error" as const,
    mark: "fault" as const,
    value: 3,
    limit: "< 2",
    thing,
    message: "a test fault",
  }));
  return [...withReferences(), { message: madeSolve(checks), frames: [] }];
}

const tree = (page: Page) => page.locator('[data-panel="tree"]');
const panel = (page: Page) => page.locator('[data-panel="selection"]');
const row = (page: Page, name: string) =>
  tree(page).getByRole("treeitem", { name, exact: true });

/** The option of each picture: the canvas is hidden. */
const NO_VIEW = {
  stylePath: join(dirname(fileURLToPath(import.meta.url)), "pictures.css"),
};

/** Put the pointer on the name of the craft (no hover style, no tooltip, not on the view) and
 *  let the hover styles end. */
async function still(page: Page) {
  await page.mouse.move(4, 4);
  await page.waitForTimeout(300);
}

/** Select the port rudder in the tree (the group Struts is closed at the open). */
async function pickRudder(page: Page) {
  await row(page, "Struts").click();
  await tree(page)
    .getByRole("treeitem", { name: /^rudder_port/ })
    .click();
  await expect(panel(page).locator("[data-card-title]")).toHaveText(
    "rudder_port",
  );
  await still(page);
}

test("a part selected: the header and the ribbon, the tree card, the panel card; Mesh selected: the panel card of Mesh", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  await expect(page).toHaveScreenshot("header-and-ribbon.png", {
    ...NO_VIEW,
    clip: await topOf(page),
  });
  await expect(tree(page)).toHaveScreenshot("tree-card.png", NO_VIEW);
  await expect(panel(page)).toHaveScreenshot("panel-card-part.png", NO_VIEW);

  await test.step("Mesh selected: the panel card of Mesh", async () => {
    await row(page, "Mesh").click();
    await expect(panel(page).locator("[data-card-title]")).toHaveText("Mesh");
    await expect(panel(page).locator("[data-mesh-state]")).toBeVisible();
    await still(page);
    await expect(panel(page)).toHaveScreenshot("panel-card-mesh.png", NO_VIEW);
  });
});

/** The clip of the header and the ribbon. */
async function topOf(page: Page) {
  const ribbon = await page.locator('[data-area="ribbon"]').boundingBox();
  expect(ribbon).not.toBeNull();
  return {
    x: 0,
    y: 0,
    width: page.viewportSize()!.width,
    height: Math.ceil(ribbon!.y + ribbon!.height),
  };
}

test("Mass selected on the small craft with a point mass: the panel card of Mass; a point mass selected: the header and the ribbon", async ({
  page,
}) => {
  await opened(page, recorded("small", 1), 4);
  await row(page, "Mass").click();
  await expect(panel(page).locator("[data-card-title]")).toHaveText("Mass");
  await expect(panel(page).locator('[data-total="axis.2"]')).toBeVisible();
  await still(page);
  await expect(panel(page)).toHaveScreenshot("panel-card-mass.png", NO_VIEW);

  await test.step("a point mass selected: the header and the ribbon", async () => {
    await tree(page)
      .getByRole("treeitem", { name: /^ballast/ })
      .click();
    await expect(panel(page).locator("[data-card-title]")).toHaveText(
      "ballast",
    );
    await still(page);
    await expect(page).toHaveScreenshot("header-and-ribbon-point-mass.png", {
      ...NO_VIEW,
      clip: await topOf(page),
    });
  });
});

test("two rows not good: the open list of the state chip", async ({ page }) => {
  await opened(page, withBadRows());
  const chip = page.locator('[data-area="header"] [data-state-chip]');
  await chip.getByRole("button").click();
  const list = page.locator('[data-panel="not-good"]');
  await expect(list.locator("[data-not-good-row]")).toHaveCount(2);
  await still(page);
  await expect(list).toHaveScreenshot("not-good-list.png", NO_VIEW);
});
