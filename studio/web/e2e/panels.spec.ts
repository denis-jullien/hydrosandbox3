// The cards on the recorded session of the guide catamaran (replayed on a routed websocket):
// the tree, the panel card of the selected thing, the filter, the key F9 and the layers.
// (The shell around them is shell.spec.ts.)
import { expect, test, type Page } from "@playwright/test";
import type { CraftMessage } from "../src/lib/link/protocol.ts";
import { framesOf, replay, settles, withMovedReference } from "./replay.ts";

/** Open the page and replay the whole record; wait for the tree and the parts. */
async function opened(page: Page) {
  const { open, send, end } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  return page.locator('[data-panel="tree"]');
}

/** The rows of the tree at the level `level`: 1 the sections, 2 the groups. */
const rows = (page: Page, level: number) =>
  page.locator(`[data-panel="tree"] [role="treeitem"][aria-level="${level}"]`);

test("the tree shows the two sections and their groups", async ({ page }) => {
  await opened(page);
  await expect(rows(page, 1)).toHaveText([/^\s*SOURCES\s*$/, /^\s*CRAFT\s*$/]);
  // the groups of the catamaran, in the order of the work; no group with no thing (Mass has
  // the row of the body)
  await expect(rows(page, 2)).toHaveText([
    /^\s*References\s*$/,
    /^\s*Source files\s*$/,
    /^\s*Values\s*$/,
    /^\s*Parts\s*$/,
    /^\s*Joints\s*$/,
    /^\s*Servos\s*$/,
    /^\s*Mass\s*$/,
    /^\s*Mesh\s*$/,
  ]);
  // the sections are open, and Parts at the first open of a craft that builds; the other
  // groups are closed
  await expect(rows(page, 1).nth(0)).toHaveAttribute("aria-expanded", "true");
  await expect(rows(page, 1).nth(1)).toHaveAttribute("aria-expanded", "true");
  await expect(rows(page, 2).nth(3)).toHaveAttribute("aria-expanded", "true");
  await expect(rows(page, 2).nth(4)).toHaveAttribute("aria-expanded", "false");
  // the header has the name of the vessel: the craft tab, the one tab (design 6.1 of the piece
  // tabs: the tabs are at the place of the name of the craft)
  await expect(
    page.locator('[data-area="header"]').getByRole("tab"),
  ).toHaveText(["cat"]);
});

test("a click on a part node selects it; the panel card shows its name, its kind, the line of its piece and its keys", async ({
  page,
}) => {
  const tree = await opened(page);
  await tree.getByRole("treeitem", { name: "aft", exact: true }).click(); // opens the piece
  await tree.getByRole("treeitem", { name: /^rudder_port/ }).click();
  const thing = page.locator('[data-panel="selection"]');
  await expect(thing.locator("[data-card-title]")).toHaveText("rudder_port");
  await expect(thing.locator("header")).toContainText("strut");
  await expect(thing).toContainText("port copy of the piece 'aft' (aft.yaml)");
  await expect(
    thing.getByRole("button", { name: /^aft\.yaml:\d+$/ }),
  ).toBeVisible();
  await expect(thing.locator('[data-key="from.incidence_deg"]')).toContainText(
    "incidence_deg",
  );
  await expect(
    thing.locator(".key-origin", { hasText: "default" }),
  ).toHaveCount(1);
  expect(await page.evaluate(() => (window as any).__studio.selection)).toEqual(
    { things: ["rudder_port"], from: "tree" },
  );
  // Isolate (a tool of the ribbon) hides the other parts; the button Layers of the bar of
  // the view says it, and the layers card says it in words
  const ribbon = page.locator('[data-area="ribbon"]');
  const layers = page.getByRole("button", { name: /^Layers/ });
  await expect(layers).not.toContainText("isolated");
  await ribbon.getByRole("button", { name: "Isolate" }).click();
  await expect(layers).toContainText("isolated");
  await layers.click();
  await expect(page.locator('[data-panel="layers"]')).toContainText(
    "isolated: rudder_port",
  );
  await page.keyboard.press("Escape"); // the layers card closes
  await expect(page.locator('[data-panel="layers"]')).toHaveCount(0);
  // Isolate is a switch: it is on, and a second click shows all again
  const isolate = ribbon.getByRole("button", { name: "Isolate" });
  await expect(isolate).toHaveAttribute("aria-pressed", "true");
  await isolate.click();
  await expect(layers).not.toContainText("isolated");
  await expect(isolate).toHaveAttribute("aria-pressed", "false");
  await layers.click();
  await expect(page.locator('[data-panel="layers"]')).toContainText(
    "All parts",
  );
  await expect(page.locator('[data-panel="layers"]')).not.toContainText(
    "isolated",
  );
  // the layers of the selected part are switches of the ribbon, not of the card
  await expect(page.locator('[data-panel="layers"]')).not.toContainText(
    "rudder_port",
  );
  await expect(ribbon.getByRole("button", { name: "Lattice" })).toBeVisible();
});

test("Enter on an open group row of the tree leaves it open; a click opens a closed row and never closes it", async ({
  page,
}) => {
  const tree = await opened(page);
  const parts = tree.getByRole("treeitem", { name: "Parts", exact: true });
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await parts.focus();
  await page.keyboard.press("Enter");
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("ArrowLeft"); // the arrow key closes it
  await expect(parts).toHaveAttribute("aria-expanded", "false");
  await parts.click();
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await parts.click(); // selected and open: a click does not close it (ruling L7)
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await expect(parts).toHaveAttribute("aria-selected", "true");
  await parts.locator(".twisty").click(); // the chevron closes it
  await expect(parts).toHaveAttribute("aria-expanded", "false");
});

test("a row that the person closed stays closed when a new craft message comes; the rows above a new selection from the view open", async ({
  page,
}) => {
  const record = withMovedReference();
  const last = record.filter((r) => r.message.type === "craft").at(-1)!;
  // the server sends the craft again (the same generation) when a check ends
  record.push({ message: { ...(last.message as CraftMessage) }, frames: [] });
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end - 1);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
  const tree = page.locator('[data-panel="tree"]');
  const parts = tree.getByRole("treeitem", { name: "Parts", exact: true });
  // a click on the front foil in the view selects it: its rows are open
  const foil = await page.evaluate(() =>
    (window as any).__studio.project("front_foil"),
  );
  await page.mouse.click(foil.x, foil.y);
  await expect(
    tree.getByRole("treeitem", { name: "front_foil", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  // the person closes Parts; the new craft does not open it again
  await parts.locator(".twisty").click();
  await expect(parts).toHaveAttribute("aria-expanded", "false");
  const crafts = () =>
    page.evaluate(() => (window as any).__studio.crafts as number);
  const before = await crafts();
  send(end - 1, end);
  await expect.poll(crafts).toBe(before + 1);
  await page.waitForTimeout(100);
  await expect(parts).toHaveAttribute("aria-expanded", "false");
  // a new selection from the view opens the rows above it again
  const onCanvas = await page.evaluate(
    ({ x, y }) => document.elementFromPoint(x, y)?.tagName === "CANVAS",
    foil,
  );
  expect(onCanvas, "no card covers the foil").toBe(true);
  await page.mouse.click(foil.x, foil.y);
  await expect(parts).toHaveAttribute("aria-expanded", "true");
});

test("the filter keeps only the nodes that match and the nodes above them", async ({
  page,
}) => {
  const tree = await opened(page);
  await tree.getByLabel("Filter the tree").fill("rudder_p");
  const items = tree.getByRole("treeitem");
  await expect(items.filter({ hasText: /^\s*rudder_port/ })).toHaveCount(1);
  await expect(items.filter({ hasText: /^\s*front_foil/ })).toHaveCount(0);
  await expect(items.filter({ hasText: /Values/ })).toHaveCount(0);
  await expect(items.filter({ hasText: /Parts/ })).toHaveCount(1);
  await expect(rows(page, 1)).toHaveText([/^\s*CRAFT\s*$/]);
  await tree.getByLabel("Filter the tree").fill("");
  await expect(rows(page, 1)).toHaveCount(2);
  await expect(rows(page, 2)).toHaveCount(8);
});

test("F9 hides all cards and the bar of the view, and shows them again", async ({
  page,
}) => {
  await opened(page);
  const tree = page.locator('[data-panel="tree"]');
  const bar = page.getByRole("navigation", { name: "view" });
  await expect(tree).toBeVisible();
  await page.keyboard.press("F9");
  await expect(tree).toBeHidden();
  await expect(bar).toBeHidden();
  await expect(page.locator('[data-panel="jobs"]')).toBeHidden();
  const window = await page.evaluate(() => [innerWidth, innerHeight]);
  const free = await page.evaluate(() => (window as any).__studio.free);
  // the free area is the window under the header (the header stays)
  expect([free.w, free.h]).toEqual([window[0], window[1] - 40]);
  await page.keyboard.press("F9");
  await expect(tree).toBeVisible();
  await expect(bar).toBeVisible();
});

test("the switch of the lattice draws frames, then the view is idle again", async ({
  page,
}) => {
  await opened(page);
  await page.waitForTimeout(300); // the frames of the first view
  // the layers card opens from the button Layers of the bar of the view
  await page.getByRole("button", { name: /^Layers/ }).click();
  const layers = page.locator('[data-panel="layers"]');
  await expect(layers).toBeVisible();
  const before = await framesOf(page);
  await layers.getByRole("switch", { name: "Lattice" }).first().click();
  await settles(page, before);
  expect(
    await page.evaluate(() => (window as any).__studio.layers.all.lattice),
  ).toBe(true);
  // the layer points draws nothing in this slice: it has no switch
  await expect(layers.getByRole("switch", { name: "Points" })).toHaveCount(0);
});
