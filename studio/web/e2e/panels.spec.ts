// The cards on the record of the MiniPOC (replayed on a routed websocket):
// the tree, the panel card of the selected thing, the filter, the key F9 and the layers.
// (The shell around them is shell.spec.ts.)
import { expect, test, type Page } from "@playwright/test";
import {
  framesOf,
  replay,
  settles,
  twoFrames,
  withoutJobs,
  withReferences,
} from "./replay.ts";

/** Open the page and replay the whole record; wait for the tree and the parts. */
async function opened(page: Page, record = withReferences()) {
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 9);
  return page.locator('[data-panel="tree"]');
}

/** The rows of the tree at the level `level`: 1 the sections, 2 the groups. */
const rows = (page: Page, level: number) =>
  page.locator(`[data-panel="tree"] [role="treeitem"][aria-level="${level}"]`);

test("the tree shows the five sections and their rows; the filter keeps only the nodes that match and the nodes above them; F9 hides all cards and the bar of the view and shows them again; Enter on an open group row leaves it open, a click opens a closed row and never closes it", async ({
  page,
}) => {
  const tree = await opened(page);

  await test.step("the five sections and their rows", async () => {
    await expect(rows(page, 1)).toHaveText([
      /^\s*SOURCES\s*$/,
      /^\s*CRAFT\s*$/,
      /^\s*SOLVE\s*$/,
      /^\s*RESULTS\s*$/,
      /^\s*LIVE\s+No link to a plant\s*$/,
    ]);
    // the files, the groups of the MiniPOC (no group with no row), the rows of the solve, of
    // the results and of LIVE with no tap (a file row has its eye and its mark too: its label
    // is its name)
    await expect(rows(page, 2).locator(".label")).toHaveText([
      "assets/front_251017_v4.foil",
      "assets/aft_251017_v5_5cm.foil",
      "assets/minipoc_surfaces_and_points.stp",
      "assets/MINIPOC_2m_cut.stl",
      "Mass",
      "Foils",
      "Struts",
      "Pods",
      "Propulsion",
      "Sensors",
      "Joints",
      "Actuators",
      "Settings",
      "Mesh",
      "Checks",
      "Drag tables",
      "Kept results",
      "No link to a plant",
    ]);
    // the sections are open, and Foils at the first tree; the other groups are closed
    for (let k = 0; k < 5; k += 1)
      await expect(rows(page, 1).nth(k)).toHaveAttribute(
        "aria-expanded",
        "true",
      );
    await expect(rows(page, 2).nth(5)).toHaveAttribute("aria-expanded", "true");
    await expect(rows(page, 2).nth(6)).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    // the header has the name of the craft
    await expect(page.locator('[data-area="header"] h1')).toHaveText("minipoc");
  });

  await test.step("the filter keeps only the nodes that match and the nodes above them", async () => {
    await tree.getByLabel("Filter the tree").fill("rudder_p");
    const items = tree.getByRole("treeitem");
    await expect(items.filter({ hasText: /^\s*rudder_port/ })).toHaveCount(1);
    await expect(items.filter({ hasText: /^\s*front_foil/ })).toHaveCount(0);
    await expect(items.filter({ hasText: /Joints/ })).toHaveCount(0);
    await expect(items.filter({ hasText: /Struts/ })).toHaveCount(1);
    await expect(rows(page, 1)).toHaveText([/^\s*CRAFT\s*$/]);
    await tree.getByLabel("Filter the tree").fill("");
    await expect(rows(page, 1)).toHaveCount(5);
    await expect(rows(page, 2)).toHaveCount(18);
  });

  await test.step("F9 hides all cards and the bar of the view, and shows them again", async () => {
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

  await test.step("Enter on an open group row leaves it open; a click opens a closed row and never closes it", async () => {
    const foils = tree.getByRole("treeitem", { name: "Foils", exact: true });
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    await foils.focus();
    await page.keyboard.press("Enter");
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    await page.keyboard.press("ArrowLeft"); // the arrow key closes it
    await expect(foils).toHaveAttribute("aria-expanded", "false");
    await foils.click();
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    await foils.click(); // selected and open: a click does not close it
    await expect(foils).toHaveAttribute("aria-expanded", "true");
    await expect(foils).toHaveAttribute("aria-selected", "true");
    await foils.locator(".twisty").click(); // the chevron closes it
    await expect(foils).toHaveAttribute("aria-expanded", "false");
  });
});

test("a click on a part node selects it; the panel card shows its name, its kind and its values; Isolate and the layers card; the switch of the lattice of all parts draws frames, then the view is idle again", async ({
  page,
}) => {
  const tree = await opened(page, withoutJobs(withReferences()));
  await tree.getByRole("treeitem", { name: "Struts", exact: true }).click(); // opens it
  await tree.getByRole("treeitem", { name: /^rudder_port/ }).click();
  const thing = page.locator('[data-panel="selection"]');
  await expect(thing.locator("[data-card-title]")).toHaveText("rudder_port");
  await expect(thing.locator("header")).toContainText("strut");
  await expect(thing.locator('[data-row="on"]')).toContainText("rake_port");
  await expect(thing.locator('[data-row="shape"]')).toContainText(
    "from assets/aft_251017_v5_5cm.foil",
  );
  expect(await page.evaluate(() => (window as any).__studio.selection)).toEqual(
    { things: ["rudder_port"], from: "tree" },
  );
  // Isolate (a tool of the ribbon) hides the other parts; the button Layers of the bar of
  // the view says it, and the layers card says it in words
  const ribbon = page.locator('[data-area="ribbon"]');
  const layersButton = page.getByRole("button", { name: /^Layers/ });
  const layers = page.locator('[data-panel="layers"]');
  await expect(layersButton).not.toContainText("isolated");
  await ribbon.getByRole("button", { name: "Isolate" }).click();
  await expect(layersButton).toContainText("isolated");
  await layersButton.click();
  await expect(layers).toContainText("isolated: rudder_port");
  await page.keyboard.press("Escape"); // the layers card closes
  await expect(layers).toHaveCount(0);
  // Isolate is a switch: it is on, and a second click shows all again
  const isolate = ribbon.getByRole("button", { name: "Isolate" });
  await expect(isolate).toHaveAttribute("aria-pressed", "true");
  await isolate.click();
  await expect(layersButton).not.toContainText("isolated");
  await expect(isolate).toHaveAttribute("aria-pressed", "false");
  await layersButton.click();
  await expect(layers).toContainText("All parts");
  await expect(layers).not.toContainText("isolated");
  // the layers of the selected part are switches of the ribbon, not of the card
  await expect(layers).not.toContainText("rudder_port");
  await expect(ribbon.getByRole("button", { name: "Loft" })).toBeVisible();

  // the switch Lattice of all parts in the layers card: frames, then none
  await page.waitForTimeout(300); // the frames of the selection
  const before = await framesOf(page);
  await layers.getByRole("switch", { name: "Lattice", exact: true }).click();
  await settles(page, before);
  expect(
    await page.evaluate(() => (window as any).__studio.layers.all.lattice),
  ).toBe(true);
  // the layer points draws nothing: it has no switch (a switch of a reference group can
  // have the word in its name)
  await expect(
    layers.getByRole("switch", { name: "Points", exact: true }),
  ).toHaveCount(0);
});

test("a row that the person closed stays closed when a new picture comes; the rows above a new selection from the view open", async ({
  page,
}) => {
  const record = withReferences();
  // a new picture: its craft and its tree again
  for (const type of ["craft", "tree"])
    record.push({ ...record.find((r) => r.message.type === type)! });
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end - 2);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 9);
  await twoFrames(page);
  await page.waitForTimeout(300);
  const tree = page.locator('[data-panel="tree"]');
  const parts = tree.getByRole("treeitem", { name: "Foils", exact: true });
  // a click on the front foil in the view selects it: its rows are open
  const foil = await page.evaluate(() =>
    (window as any).__studio.project("front_foil"),
  );
  await page.mouse.click(foil.x, foil.y);
  await expect(
    tree.getByRole("treeitem", { name: "front_foil", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  // the person closes Foils; the new picture does not open it again
  await parts.locator(".twisty").click();
  await expect(parts).toHaveAttribute("aria-expanded", "false");
  const crafts = () =>
    page.evaluate(() => (window as any).__studio.crafts as number);
  const before = await crafts();
  send(end - 2, end);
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
