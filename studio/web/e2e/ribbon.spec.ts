// The ribbon and Quick find (design 9 of the page redesign) on the recorded session of the
// guide catamaran (replayed on a routed websocket): the tools of the selected kind in their
// groups, reached with Tab and run with Enter; the switches of the layers of one part; the
// list of Quick find, opened with Ctrl K, that selects a row or runs a tool; the tools of a
// point mass and the discs of the propellers of the MiniPOC.
import { expect, test, type Page } from "@playwright/test";
import { minipocScene } from "../src/lib/testing/crafts.ts";
import { recorded } from "../src/lib/testing/record.ts";
import {
  framesOf,
  replay,
  settles,
  viewOf,
  withMovedReference,
} from "./replay.ts";

/** Open the page and replay the record; wait for the parts and the frames of the first view. */
async function opened(page: Page) {
  const { open, send, end } = await replay(page, withMovedReference());
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
}

const tree = (page: Page) => page.locator('[data-panel="tree"]');
const ribbon = (page: Page) => page.locator('[data-area="ribbon"]');
const header = (page: Page) => page.locator('[data-area="header"]');
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
/** The label of the focused element: the words of a tool. */
const focused = (page: Page) =>
  page.evaluate(() => document.activeElement?.textContent?.trim() ?? "");

/** Select the port rudder in the tree (its piece is closed at the open). */
async function pickRudder(page: Page) {
  await tree(page).getByRole("treeitem", { name: "aft", exact: true }).click();
  await tree(page)
    .getByRole("treeitem", { name: /^rudder_port/ })
    .click();
  await expect(
    page.locator('[data-panel="selection"] [data-card-title]'),
  ).toHaveText("rudder_port");
}

test("Tab from the header reaches each tool of the ribbon in its order with a visible focus, and Enter runs it", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  // the word of the kind, then the groups of tools with their names
  await expect(ribbon(page).locator(".ribbon-kind")).toHaveText("STRUT");
  await expect(
    ribbon(page).getByRole("group", { name: "Selection" }),
  ).toBeVisible();
  await expect(
    ribbon(page).getByRole("group", { name: "Display" }),
  ).toBeVisible();
  // `Open in tab`: the part is of the piece aft (design 9 of the piece tabs)
  const order = [
    "Show text",
    "Isolate",
    "Fit",
    "Open in tab",
    "Loft",
    "Lattice",
    "Outlines",
    "Text",
  ];
  await expect(ribbon(page).getByRole("button")).toHaveText(order);
  // Quick find is the last stop of the header
  await header(page).getByRole("button", { name: "Quick find" }).focus();
  for (const label of order) {
    await page.keyboard.press("Tab");
    expect(await focused(page)).toBe(label);
    const outline = await page.evaluate(
      () => getComputedStyle(document.activeElement!).outlineStyle,
    );
    expect(outline, `the focus of ${label} shows`).toBe("solid");
  }
  // Enter runs the focused tool: the switch of the lattice of the part
  const lattice = ribbon(page).getByRole("button", { name: "Lattice" });
  await expect(lattice).toHaveAttribute("aria-pressed", "false");
  await lattice.focus();
  await page.keyboard.press("Enter");
  await expect(lattice).toHaveAttribute("aria-pressed", "true");
  expect(
    await page.evaluate(
      () => (window as any).__studio.layers.parts.rudder_port,
    ),
  ).toEqual({ lattice: true });
  // Isolate is a switch: Enter isolates, Enter again shows all
  const isolate = ribbon(page).getByRole("button", { name: "Isolate" });
  await isolate.focus();
  await page.keyboard.press("Enter");
  await expect(isolate).toHaveAttribute("aria-pressed", "true");
  expect(
    await page.evaluate(() => (window as any).__studio.layers.isolated),
  ).toEqual(["rudder_port"]);
  await page.keyboard.press("Enter");
  await expect(isolate).toHaveAttribute("aria-pressed", "false");
  expect(
    await page.evaluate(() => (window as any).__studio.layers.isolated),
  ).toBe(null);
});

test("with a part selected, the switch Lattice of the ribbon draws frames, then the view is idle", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  await page.waitForTimeout(300); // the frames of the selection
  const lattice = ribbon(page).getByRole("button", { name: "Lattice" });
  const before = await framesOf(page);
  await lattice.click();
  await settles(page, before);
  await expect(lattice).toHaveAttribute("aria-pressed", "true");
  // the part has its own value; all parts keep theirs
  expect(
    await page.evaluate(() => (window as any).__studio.layers.all.lattice),
  ).toBe(false);
  // a part with no flap has no switch of the hinge lines
  await expect(
    ribbon(page).getByRole("button", { name: "Hinges" }),
  ).toHaveCount(0);
});

test("Ctrl K opens Quick find; the text and Enter select the row; Escape closes it with no change", async ({
  page,
}) => {
  await opened(page);
  await page.keyboard.press("Control+k");
  const list = page.getByRole("dialog");
  await expect(list).toBeVisible();
  // each word, in any order
  await page.keyboard.type("port rud");
  await expect(list.getByRole("option")).toHaveText([
    /^rudder_port\s*Craft › Parts › aft\s*$/,
  ]);
  await page.keyboard.press("Enter");
  await expect(list).toHaveCount(0);
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "tree",
  });
  // the tree shows the row: its piece opened
  await expect(
    tree(page).getByRole("treeitem", { name: /^rudder_port/ }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(
    header(page).getByRole("navigation", { name: "Path of the selection" }),
  ).toContainText("rudder_port");

  // Escape closes the list; the selection stays
  await page.keyboard.press("Control+k");
  await expect(list).toBeVisible();
  await page.keyboard.type("front_foil");
  await page.keyboard.press("Escape");
  await expect(list).toHaveCount(0);
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "tree",
  });
});

test("the button Quick find opens the list with the tools first; Enter on a tool runs it", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  const button = header(page).getByRole("button", { name: "Quick find" });
  await expect(button).toHaveAttribute("title", "Quick find (Ctrl K)");
  await expect(button).toContainText("Ctrl K");
  await button.click();
  const list = page.getByRole("dialog");
  // no text: the tools of the ribbon of now, the tools that are always there, then the
  // group rows
  const options = list.getByRole("option");
  await expect(options.first()).toHaveText(/^Show text\s*tool\s*$/);
  // the tools of the ribbon have `Open in tab` (the part is of a piece), and the hits that
  // open the tab of each piece come after the tools (design 6.1 of the piece tabs)
  await expect(options.nth(7)).toHaveText(/^Text\s*tool, F8\s*$/);
  await expect(options.nth(18)).toHaveText(
    /^Open front_strut in a tab\s*tab\s*$/,
  );
  await expect(options.nth(20)).toHaveText(/^References/);
  await page.keyboard.type("isol");
  await expect(options).toHaveText([/^Isolate\s*tool\s*$/]);
  await page.keyboard.press("Enter");
  await expect(list).toHaveCount(0);
  expect(
    await page.evaluate(() => (window as any).__studio.layers.isolated),
  ).toEqual(["rudder_port"]);
  await expect(
    ribbon(page).getByRole("button", { name: "Isolate" }),
  ).toHaveAttribute("aria-pressed", "true");
});

test("Quick find runs the tools that are always there: a view, the layers card, Hide the cards", async ({
  page,
}) => {
  await opened(page);
  const find = async (words: string) => {
    await page.keyboard.press("Control+k");
    // the list of Quick find (the layers card is a dialog too)
    const list = page.getByRole("dialog", { name: /^Find a row/ });
    await expect(list).toBeVisible();
    await expect(list.getByRole("combobox")).toBeFocused();
    await page.keyboard.type(words);
    await expect(list.getByRole("option").first()).toContainText(
      new RegExp(`^${words}`, "i"),
    );
    await page.keyboard.press("Enter");
    await expect(list).toHaveCount(0);
  };
  // a view: the camera moves, as with the button Top
  const start = await viewOf(page);
  let before = await framesOf(page);
  await find("top");
  await settles(page, before);
  expect((await viewOf(page)).position).not.toEqual(start.position);
  // the camera
  await find("orthographic");
  await expect.poll(async () => (await viewOf(page)).ortho).toBe(true);
  // the layers card opens and stays open
  await find("layers");
  const layers = page.locator('[data-panel="layers"]');
  await expect(layers).toBeVisible();
  await page.waitForTimeout(300);
  await expect(layers).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(layers).toHaveCount(0);
  // Hide the cards: as F9; the header stays and Quick find shows them again
  await find("hide the cards");
  await expect(tree(page)).toBeHidden();
  await find("hide the cards");
  await expect(tree(page)).toBeVisible();
  // the text card
  await find("text");
  await expect(page.locator('[data-panel="text"]')).toBeVisible();
});

test("with nothing selected the ribbon has no tool and no word; it keeps the switch of the text card", async ({
  page,
}) => {
  await opened(page);
  await expect(ribbon(page).getByRole("button")).toHaveText(["Text"]);
  await expect(ribbon(page).locator(".ribbon-kind")).toHaveText("");
  await expect(
    ribbon(page).getByRole("group", { name: "Selection" }),
  ).toHaveCount(0);
  // a group with something drawn has Fit; a group with nothing drawn has no tool
  await tree(page)
    .getByRole("treeitem", { name: "Parts", exact: true })
    .click();
  await expect(ribbon(page).getByRole("button")).toHaveText(["Fit", "Text"]);
  await expect(ribbon(page).locator(".ribbon-kind")).toHaveText("PARTS");
  await tree(page)
    .getByRole("treeitem", { name: "Values", exact: true })
    .click();
  await expect(ribbon(page).getByRole("button")).toHaveText(["Text"]);
  await expect(ribbon(page).locator(".ribbon-kind")).toHaveText("VALUES");
});

test("As all shows after a switch of the part, and gives the part the layers of all parts again", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  const asAll = ribbon(page).getByRole("button", { name: "As all" });
  await expect(asAll).toHaveCount(0);
  const lattice = ribbon(page).getByRole("button", { name: "Lattice" });
  await lattice.click();
  await expect(lattice).toHaveAttribute("aria-pressed", "true");
  await expect(asAll).toHaveAttribute(
    "title",
    "Use the layers of all parts for this part",
  );
  await asAll.click();
  await expect(asAll).toHaveCount(0);
  await expect(lattice).toHaveAttribute("aria-pressed", "false");
  expect(
    await page.evaluate(
      () => "rudder_port" in (window as any).__studio.layers.parts,
    ),
  ).toBe(false); // the part has no value of its own
  // the switch of all parts in the layers card reaches the part again
  await page.getByRole("button", { name: /^Layers/ }).click();
  await page
    .locator('[data-panel="layers"]')
    .getByRole("switch", { name: "Lattice" })
    .click();
  await page.keyboard.press("Escape");
  await expect(lattice).toHaveAttribute("aria-pressed", "true");
  await expect(asAll).toHaveCount(0);
});

test("with a part selected, its own Loft switch off hides its loft, and As all brings it back", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  const projected = () =>
    page.evaluate(() => (window as any).__studio.project("rudder_port"));
  await expect.poll(projected).not.toBe(null);
  const loft = ribbon(page).getByRole("button", { name: "Loft" });
  await expect(loft).toHaveAttribute("aria-pressed", "true");
  let before = await framesOf(page);
  await loft.click();
  await settles(page, before);
  await expect(loft).toHaveAttribute("aria-pressed", "false");
  // the selected part is not drawn: its own value of the layer applies
  await expect.poll(projected).toBe(null);
  before = await framesOf(page);
  await ribbon(page).getByRole("button", { name: "As all" }).click();
  await settles(page, before);
  await expect(loft).toHaveAttribute("aria-pressed", "true");
  await expect.poll(projected).not.toBe(null);
});

test("Fit of a gate and of the group Parts moves the camera to the parts, then the view is idle", async ({
  page,
}) => {
  await opened(page);
  const fit = ribbon(page).getByRole("button", { name: "Fit", exact: true });
  // the first view fits the craft with its reference, which is 1 m ahead of the parts
  await tree(page).getByRole("treeitem", { name: "Mesh", exact: true }).click();
  await tree(page)
    .getByRole("treeitem", { name: "ring_aspect", exact: true })
    .click();
  const start = await viewOf(page);
  let before = await framesOf(page);
  await fit.click();
  await settles(page, before);
  const gate = await viewOf(page);
  expect(gate.position).not.toEqual(start.position);
  // the fit of all again, then the group Parts
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await page.waitForTimeout(300);
  expect((await viewOf(page)).position).not.toEqual(gate.position);
  await tree(page)
    .getByRole("treeitem", { name: "Parts", exact: true })
    .click();
  before = await framesOf(page);
  await fit.click();
  await settles(page, before);
  const parts = await viewOf(page);
  // the gate checks each part of the craft: the same box, the same view
  for (const [k, x] of parts.position.entries())
    expect(x).toBeCloseTo(gate.position[k], 4);
});

test("a point mass: Show text and Fit, no Isolate", async ({ page }) => {
  const { open, send, end } = await replay(page, recorded("cat_mass"));
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await tree(page).getByRole("treeitem", { name: "Mass", exact: true }).click();
  await tree(page)
    .getByRole("treeitem", { name: /^rudder_mass_stbd/ })
    .click();
  // the point mass is of the piece aft: `Open in tab` (design 9 of the piece tabs)
  await expect(ribbon(page).getByRole("button")).toHaveText([
    "Show text",
    "Fit",
    "Open in tab",
    "Text",
  ]);
});

test("with the MiniPOC, Propulsion then a propeller row shows its disc; its shaft shows the disc that it drives", async ({
  page,
}) => {
  const minipoc = minipocScene();
  const { open, send, end } = await replay(page, [
    { message: minipoc.session, frames: [] },
    { message: minipoc.craft, frames: [] },
    { message: minipoc.scene, frames: [] },
  ]);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  const marks = () => page.evaluate(() => (window as any).__studio.marks);
  await expect
    .poll(() => page.evaluate(() => (window as any).__studio?.crafts))
    .toBe(1);
  expect(await marks()).toEqual([]);
  await tree(page)
    .getByRole("treeitem", { name: "Propulsion", exact: true })
    .click();
  expect(await marks()).toEqual([]); // a group of things: no change of the view
  await tree(page)
    .getByRole("treeitem", { name: /^prop_port/ })
    .click();
  await expect.poll(marks).toEqual(["prop_port"]);
  await expect(ribbon(page).getByRole("button")).toHaveText([
    "Show text",
    "Fit",
    "Text",
  ]);
  await tree(page)
    .getByRole("treeitem", { name: /^shaft_stbd/ })
    .click();
  await expect.poll(marks).toEqual(["prop_stbd"]);
});
