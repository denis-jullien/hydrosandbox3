// The picture tests of the cards (design 15 of the page redesign) on the recorded session of
// the guide catamaran, replayed on a routed websocket: the header and the ribbon, the tree
// card, the panel card of a part, the panel card of Mesh and the open list of the state chip.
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
import type { Check, CraftMessage } from "../src/lib/link/protocol.ts";
import { replay, withMovedReference } from "./replay.ts";

/** Open the page and replay `record`. Wait for the parts, for the end of each job row (a job
 *  that is done leaves the list 5 s after its end), and for the fonts. */
async function opened(page: Page, record = withMovedReference()) {
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await expect(page.locator("[data-job]")).toHaveCount(0, { timeout: 15_000 });
  await page.evaluate(() => document.fonts.ready);
}

/** The record with two rows of the gate `ring_aspect` that are not good in its last craft: the
 *  row of front_foil failed, and a row on no thing is missing. */
function withBadRows() {
  const record = withMovedReference();
  const last = record.findLast((r) => r.message.type === "craft")!;
  const craft = last.message as CraftMessage;
  const checks: Check[] = craft.checks.map((row) =>
    row.name === "ring_aspect" && row.thing === "front_foil"
      ? { ...row, state: "error", mark: "fault", message: "a test fault" }
      : row,
  );
  checks.push({
    name: "ring_aspect",
    state: "missing",
    mark: "unchecked",
    value: null,
    limit: null,
    thing: null,
    message: "a row of a test on no thing",
  });
  last.message = { ...craft, checks };
  return record;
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

/** Select the port rudder in the tree (its piece is closed at the open). */
async function pickRudder(page: Page) {
  await row(page, "aft").click();
  await tree(page)
    .getByRole("treeitem", { name: /^rudder_port/ })
    .click();
  await expect(panel(page).locator("[data-card-title]")).toHaveText(
    "rudder_port",
  );
  await still(page);
}

test("a part selected: the header and the ribbon, the tree card, the panel card", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  const ribbon = await page.locator('[data-area="ribbon"]').boundingBox();
  expect(ribbon).not.toBeNull();
  await expect(page).toHaveScreenshot("header-and-ribbon.png", {
    ...NO_VIEW,
    clip: {
      x: 0,
      y: 0,
      width: page.viewportSize()!.width,
      height: Math.ceil(ribbon!.y + ribbon!.height),
    },
  });
  await expect(tree(page)).toHaveScreenshot("tree-card.png", NO_VIEW);
  await expect(panel(page)).toHaveScreenshot("panel-card-part.png", NO_VIEW);
});

test("Mesh selected: the panel card of Mesh", async ({ page }) => {
  await opened(page);
  await row(page, "Mesh").click();
  await expect(panel(page).locator("[data-card-title]")).toHaveText("Mesh");
  await still(page);
  await expect(panel(page)).toHaveScreenshot("panel-card-mesh.png", NO_VIEW);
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
