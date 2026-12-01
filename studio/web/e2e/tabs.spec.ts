// The tabs of the page (design 6 of the piece tabs) on the recorded session of the catamaran
// with the point masses (cat_mass, pieces `front_strut` and `aft`), replayed on a routed
// websocket: the tab strip in the header, the ways to open a tab (`Open in tab`, a double
// click on a piece row, the button `+`, Quick find), what a piece tab shows (the tree `PIECE
// aft`, the card with `In the craft`, the text card with the files of the piece, the crumb and
// the foot line), `Show in craft`, the state of each tab on the real page, a reload, the close
// button; one tab for a craft with no stored tab and for a craft with no piece; the header at
// 1280 px with three tabs.
import { expect, test, type Page } from "@playwright/test";
import type { CraftMessage, TreeNode } from "../src/lib/link/protocol.ts";
import { recordedCraft } from "../src/lib/testing/crafts.ts";
import { recorded, type Recorded } from "../src/lib/testing/record.ts";
import { framesOf, replay, viewOf } from "./replay.ts";

type Point = { x: number; y: number };

/** The line of the view of a piece tab with no scene (design 6.2). */
const PIECE_VIEW_WORDS = "The view of a piece needs a craft that builds.";

/** Open the page on `record` (cat_mass by default), replay all of it, wait for the parts. The
 *  result sends the whole record again after a reload. */
async function opened(page: Page, record: Recorded[] = recorded("cat_mass")) {
  const { open, send, end, sent } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
  /** Reload the page and replay the record on the new socket; `parts`: the count of the
   *  parts that the active tab draws. */
  return async function reload(parts = 7) {
    const opens = sent.filter((m) => m.type === "open").length;
    await page.reload();
    await expect
      .poll(() => sent.filter((m) => m.type === "open").length)
      .toBe(opens + 1);
    send(0, end);
    await page.waitForFunction(
      (n) => (window as any).__studio?.drawnParts === n,
      parts,
    );
  };
}

const header = (page: Page) => page.locator('[data-area="header"]');
const strip = (page: Page) =>
  header(page).getByRole("tablist", { name: "Tabs of the page" });
const tabs = (page: Page) => strip(page).getByRole("tab");
const tab = (page: Page, name: string) =>
  strip(page).getByRole("tab", { name, exact: true });
const tree = (page: Page) => page.locator('[data-panel="tree"]');
const row = (page: Page, name: string) =>
  tree(page).getByRole("treeitem", { name, exact: true });
const ribbon = (page: Page) => page.locator('[data-area="ribbon"]');
const tool = (page: Page, name: string) =>
  ribbon(page).getByRole("button", { name, exact: true });
const panel = (page: Page) => page.locator('[data-panel="selection"]');
const title = (page: Page) => panel(page).locator("[data-card-title]");
/** The links of the group `In the craft` (its head is a button too). */
const inCraft = (page: Page) =>
  panel(page).locator('[data-group="in-craft"] li');
const plus = (page: Page) =>
  header(page).getByRole("button", { name: "Open a piece in a tab" });
const pieceList = (page: Page) => page.locator('[data-panel="open-piece"]');
const crumb = (page: Page) =>
  header(page)
    .getByRole("navigation", { name: "Path of the selection" })
    .locator("[data-crumb]");
const foot = (page: Page) => page.locator('[data-area="foot"]');
const textTabs = (page: Page) =>
  page.locator('[data-panel="text"]').getByRole("tab");
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
const projectOf = (page: Page, thing: string): Promise<Point> =>
  page.evaluate((t) => (window as any).__studio.project(t), thing);
/** What a click at `p` would select in the active tab (`__studio.pickAt`). */
const pickAt = (page: Page, p: Point) =>
  page.evaluate(({ x, y }) => (window as any).__studio.pickAt(x, y), p);

/** Select the port rudder in the tree of the craft tab (its piece is closed at the open). */
async function pickRudder(page: Page) {
  await row(page, "aft").click();
  await row(page, "rudder_port").click();
  await expect(title(page)).toHaveText("rudder_port");
}

test("Open in tab: the tab of the piece with its thing under its written name; In the craft, Show in craft and the + go both ways", async ({
  page,
}) => {
  await opened(page);
  // one tab at the start: the craft, with no close button
  await expect(tabs(page)).toHaveText(["cat_mass"]);
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  await expect(
    header(page).getByRole("button", { name: /^Close/ }),
  ).toHaveCount(0);
  await pickRudder(page);
  await tool(page, "Open in tab").click();
  await expect(tabs(page)).toHaveText(["cat_mass", "aft"]);
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "false");
  // the tablist owns its tabs only: the close button is in the header, not in the tablist;
  // each tab controls the work area, which has the name of the active tab
  await expect(
    header(page).getByRole("button", { name: "Close the tab aft" }),
  ).toHaveCount(1);
  await expect(strip(page).getByRole("button")).toHaveCount(0);
  await expect(page.getByRole("tabpanel", { name: "aft" })).toHaveCount(1);
  await expect(tab(page, "aft")).toHaveAttribute("aria-controls", "work-area");
  // the heading of the page names the craft and the piece
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "cat_mass – piece aft",
  );
  // the tree of the piece, its thing selected under its written name
  await expect(row(page, "PIECE aft")).toBeVisible();
  await expect(
    tree(page).locator('[role="treeitem"][aria-selected="true"]'),
  ).toHaveText("rudder");
  await expect(title(page)).toHaveText("rudder");
  expect(await selectionOf(page)).toMatchObject({
    things: ["piece.aft.rudder"],
  });
  await expect(crumb(page)).toHaveText(["Piece", "Parts", "rudder"]);
  await expect(foot(page)).toContainText("piece aft, as written");
  // no Isolate in a piece tab; Show in craft is there
  await expect(tool(page, "Isolate")).toHaveCount(0);
  await expect(tool(page, "Open in tab")).toHaveCount(0);
  await expect(tool(page, "Show in craft")).toBeVisible();
  // In the craft: the final name of each copy, a link to the craft tab
  await expect(inCraft(page).getByRole("button")).toHaveText([
    "rudder_stbd",
    "rudder_port",
  ]);
  await inCraft(page).getByRole("button", { name: "rudder_port" }).click();
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  expect(await selectionOf(page)).toMatchObject({ things: ["rudder_port"] });
  await expect(title(page)).toHaveText("rudder_port");
  // back to the tab: its selection stayed; Show in craft selects the copy as written
  await tab(page, "aft").click();
  await expect(title(page)).toHaveText("rudder");
  await tool(page, "Show in craft").click();
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  expect(await selectionOf(page)).toMatchObject({ things: ["rudder_stbd"] });
  // the +: each piece of the craft in the order of `use`; a choice goes to its tab
  await plus(page).click();
  await expect(pieceList(page).getByRole("button")).toHaveText([
    "front_strut",
    "aft",
  ]);
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
  await expect(tabs(page)).toHaveText(["cat_mass", "aft"]);
  // the text card of the tab: the files of the piece only, the piece file first
  await tool(page, "Text").click();
  await expect(textTabs(page)).toHaveText([
    "aft_mass.yaml",
    "aft.yaml",
    "rudder.stations.csv",
    "elevator.stations.csv",
  ]);
});

test("a piece tab: the card Placement and a link to a line of the top file, the values of the piece, and Mass with no totals", async ({
  page,
}) => {
  await opened(page);
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  // Placement: the keys of the use entry, each with the file and the line that hold it
  await row(page, "Placement").click();
  await expect(title(page)).toHaveText("Placement");
  const use = panel(page).locator('[data-group="use"]');
  await expect(use.locator("[data-key]")).toHaveCount(4);
  await expect(use.locator('[data-key="at_m"]')).toContainText(
    "[x_rudder_m, y_rudder_m, z_rudder_m]",
  );
  await expect(use.locator('[data-key="file"]').getByRole("button")).toHaveText(
    "cat_mass.yaml:12",
  );
  await expect(panel(page).locator("[data-offset]")).toContainText(
    "-0.765, 0.381541, 0.069",
  );
  // the final names of each thing in each copy, as links
  const rudder = panel(page).locator('[data-group="in-craft"] li').first();
  await expect(rudder).toContainText("rudder strut");
  await expect(rudder.getByRole("button")).toHaveText([
    "rudder_stbd",
    "rudder_port",
  ]);
  // a line of the top file: the craft tab, its text card at the line, the piece row
  await use.locator('[data-key="at_m"]').getByRole("button").click();
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  await expect(
    page.locator('[data-panel="text"] [role="tab"][aria-selected="true"]'),
  ).toHaveText("cat.yaml");
  // the line of the key is in sight in the text card
  await expect(
    page
      .locator('[data-panel="text"] .cm-content')
      .getByText("at_m: [x_rudder_m, y_rudder_m, z_rudder_m]"),
  ).toBeInViewport();
  await expect(
    tree(page).locator('[role="treeitem"][aria-selected="true"]'),
  ).toHaveText("aft");
  await expect(tool(page, "Open in tab")).toBeVisible();
  // Mass of the piece: its point mass in the axes of the piece, no totals, a link to them
  await tab(page, "aft").click();
  await row(page, "Mass").click();
  const ledger = panel(page).locator('[data-row="rudder_mass"]');
  await expect(ledger).toContainText("0.400 kg");
  await expect(ledger).toContainText("rake");
  await expect(
    panel(page).getByRole("heading", { name: /Totals of the craft/ }),
  ).toHaveCount(0);
  await panel(page)
    .getByRole("button", {
      name: "The totals of the craft are in the craft tab.",
    })
    .click();
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  expect(await selectionOf(page)).toMatchObject({ things: [] });
  await expect(title(page)).toHaveText("Mass");
  // the values of front_strut: the value in effect and its file; a value of the top file is a
  // link to the craft tab
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "front_strut" }).click();
  await row(page, "Values").click();
  const value = panel(page).locator('[data-key="z_foil_m"]');
  await expect(value).toContainText("cat.yaml:12");
  await value.getByRole("button").click();
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  await expect(title(page)).toHaveText("z_foil_m");
  await expect(
    page.locator('[data-panel="text"] [role="tab"][aria-selected="true"]'),
  ).toHaveText("cat.yaml");
});

test("each tab keeps its selection, its layers and its tree filter on the real page; a pick in the view of each tab; a reload keeps the tabs; the close button closes", async ({
  page,
}) => {
  const reload = await opened(page);
  // the craft tab: a part picked in the view
  const foil = await projectOf(page, "front_foil");
  expect(
    await page.evaluate(
      ({ x, y }) => (window as any).__studio.pickAt(x, y),
      foil,
    ),
  ).toEqual({ kind: "part", name: "front_foil" });
  await page.mouse.click(foil.x, foil.y);
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "view",
  });
  // a double click on a piece row opens its tab
  await row(page, "aft").dblclick();
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  // a pick in the view of the piece tab: a part of the piece gives its written thing; a part
  // that is not of the piece is not drawn
  const rudder = await projectOf(page, "piece.aft.rudder");
  expect(await pickAt(page, rudder)).toEqual({
    kind: "part",
    name: "piece.aft.rudder",
  });
  expect(await projectOf(page, "front_foil")).toBe(null);
  // Parts closed first: the pick opens the rows above the row of the thing in the tree of
  // the piece
  await row(page, "Parts").locator(".twisty").click();
  await expect(row(page, "rudder")).toHaveCount(0);
  await page.mouse.click(rudder.x, rudder.y);
  expect(await selectionOf(page)).toEqual({
    things: ["piece.aft.rudder"],
    from: "view",
  });
  await expect(row(page, "rudder")).toBeInViewport();
  await expect(row(page, "rudder")).toHaveAttribute("aria-selected", "true");
  // a click on empty space clears the selection, as in the craft tab
  const free = await page.evaluate(() => (window as any).__studio.free);
  const empty = { x: free.x + 20, y: free.y + 20 };
  expect(await pickAt(page, empty)).toBe(null);
  await page.mouse.click(empty.x, empty.y);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  await page.mouse.click(rudder.x, rudder.y);
  // a layer switch and a tree filter in the piece tab
  await page.evaluate(() =>
    (window as any).__studio.layers.set("lattice", true),
  );
  await tree(page).getByLabel("Filter the tree").fill("rud");
  // the craft tab has its own
  await tab(page, "cat_mass").click();
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "view",
  });
  expect(
    await page.evaluate(() =>
      (window as any).__studio.layers.visibleOf("lattice", "front_foil"),
    ),
  ).toBe(false);
  await expect(tree(page).getByLabel("Filter the tree")).toHaveValue("");
  await expect(row(page, "CRAFT")).toBeVisible();
  // and the piece tab kept its own
  await tab(page, "aft").click();
  expect(await selectionOf(page)).toMatchObject({
    things: ["piece.aft.rudder"],
  });
  expect(
    await page.evaluate(() =>
      (window as any).__studio.layers.visibleOf("lattice", "piece.aft.rudder"),
    ),
  ).toBe(true);
  await expect(tree(page).getByLabel("Filter the tree")).toHaveValue("rud");
  // a reload keeps the two tabs and the active one (not the selection): the view draws the
  // two parts of the piece
  await reload(2);
  await expect(tabs(page)).toHaveText(["cat_mass", "aft"]);
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
  await expect(row(page, "PIECE aft")).toBeVisible();
  // the close button closes the tab: the craft tab is active again, and has the focus
  await header(page).getByRole("button", { name: "Close the tab aft" }).click();
  await expect(tabs(page)).toHaveText(["cat_mass"]);
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  await expect(tab(page, "cat_mass")).toBeFocused();
});

test("Quick find opens the tab of a piece; the arrow keys, Home and End move between the tabs and Delete closes a piece tab", async ({
  page,
}) => {
  await opened(page);
  await header(page).getByRole("button", { name: "Quick find" }).click();
  await page.keyboard.type("front_strut in a tab");
  await page.keyboard.press("Enter");
  await expect(tab(page, "front_strut")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(row(page, "PIECE front_strut")).toBeVisible();
  // the keys of a tablist: one tab in the tab order, the arrows move and choose
  await expect(strip(page).locator('[role="tab"][tabindex="0"]')).toHaveCount(
    1,
  );
  await tab(page, "front_strut").focus();
  await page.keyboard.press("ArrowLeft");
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  await expect(tab(page, "cat_mass")).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(tab(page, "front_strut")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.keyboard.press("Home");
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  await expect(tab(page, "cat_mass")).toBeFocused();
  await page.keyboard.press("End");
  await expect(tab(page, "front_strut")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(tab(page, "front_strut")).toBeFocused();
  // Delete ends as the close button does: the craft tab is active and has the focus
  await page.keyboard.press("Delete");
  await expect(tabs(page)).toHaveText(["cat_mass"]);
  await expect(tab(page, "cat_mass")).toHaveAttribute("aria-selected", "true");
  await expect(tab(page, "cat_mass")).toBeFocused();
});

test("Quick find finds in the active tab first, then in the other open tabs with the name of the tab; a hit of another tab goes there and selects its row", async ({
  page,
}) => {
  await opened(page);
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  await tab(page, "cat_mass").click();
  await header(page).getByRole("button", { name: "Quick find" }).click();
  await page.keyboard.type("rudder");
  const options = page.getByRole("dialog").getByRole("option");
  await expect(options).toHaveText([
    /^rudder_stbd\s*Craft › Parts › aft\s*$/,
    /^rudder_port\s*Craft › Parts › aft\s*$/,
    /^rudder_mass_stbd\s*Craft › Mass\s*$/,
    /^rudder_mass_port\s*Craft › Mass\s*$/,
    /^y_rudder_m\s*Craft › Values\s*$/,
    /^x_rudder_m\s*Craft › Values\s*$/,
    /^z_rudder_m\s*Craft › Values\s*$/,
    /^rudder\s*tab aft · Piece › Parts\s*$/,
    /^rudder_mass\s*tab aft · Piece › Mass\s*$/,
  ]);
  await options.nth(7).click();
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
  expect(await selectionOf(page)).toEqual({
    things: ["piece.aft.rudder"],
    from: "tree",
  });
  await expect(title(page)).toHaveText("rudder");
});

test("a change of tab draws frames until the view of the tab is drawn, then none; a pointer over the tabs and the list of the + draw no frame", async ({
  page,
}) => {
  await opened(page);
  const still = async () => {
    await page.waitForTimeout(1500);
    const now = await framesOf(page);
    await page.waitForTimeout(2000);
    expect(await framesOf(page)).toBe(now);
    return now;
  };
  let before = await still();
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  let after = await still();
  expect(after).toBeGreaterThan(before);
  await tab(page, "cat_mass").click();
  before = after;
  after = await still();
  expect(after).toBeGreaterThan(before);
  // the pointer over the tabs and the list of the +: no frame
  await tab(page, "aft").hover();
  await header(page).getByRole("button", { name: "Close the tab aft" }).hover();
  await plus(page).click();
  await expect(pieceList(page)).toBeVisible();
  await pieceList(page).getByRole("button", { name: "front_strut" }).hover();
  await page.keyboard.press("Escape");
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(after);
});

test("the record cat with no stored tab has one tab and a +", async ({
  page,
}) => {
  await opened(page, recorded("cat"));
  await expect(tabs(page)).toHaveText(["cat"]);
  await expect(plus(page)).toBeVisible();
});

test("a craft whose message has no piece: one tab, no + and no Open in tab for a part that the craft names from a piece (Review Focus 1)", async ({
  page,
}) => {
  const record = recorded("cat").map(({ message, frames }) =>
    message.type === "craft"
      ? { message: { ...(message as CraftMessage), pieces: [] }, frames }
      : { message, frames },
  );
  await opened(page, record);
  await expect(tabs(page)).toHaveText(["cat"]);
  await expect(plus(page)).toHaveCount(0);
  await pickRudder(page);
  await expect(tool(page, "Show text")).toBeVisible();
  await expect(tool(page, "Open in tab")).toHaveCount(0);
  await row(page, "aft").dblclick();
  await expect(tabs(page)).toHaveText(["cat"]);
});

test("at 1280 x 800 with three tabs the header keeps Quick find and the state chip in the window", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await opened(page);
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "front_strut" }).click();
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  await tab(page, "cat_mass").click();
  await pickRudder(page);
  await expect(tabs(page)).toHaveText(["cat_mass", "front_strut", "aft"]);
  await expect(crumb(page)).toHaveCount(4);
  const inWindow = async (selector: string) => {
    const box = (await header(page).locator(selector).boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(1280);
  };
  await inWindow("[data-state-chip]");
  await inWindow('button[aria-label="Quick find"]');
  // each tab shows whole: the strip does not scroll at this width
  const scroll = await strip(page).evaluate((list) => {
    const box = list.parentElement!;
    return box.scrollWidth - box.clientWidth;
  });
  expect(scroll).toBe(0);
});

/** The hooks of the drawn view (`__studio`). */
const studioOf = (page: Page) =>
  page.evaluate(() => {
    const s = (window as any).__studio;
    return {
      drawnArrays: [...s.drawnArrays].sort() as string[],
      origin: s.toScreen([0, 0, 0]) as Point,
      axisStart: s.grid.axisStart() as Point,
      grid: { size_m: s.grid.size_m, step_m: s.grid.step_m },
      marks: s.marks as string[],
      free: s.free as { x: number; y: number; w: number; h: number },
    };
  });
const cubeArea = (page: Page) => page.locator("[data-cube-area]");
type Box = { x: number; y: number; w: number; h: number };
/** The screen box of a drawn part (`__studio.screenBox`), or null. */
const screenBoxOf = (page: Page, thing: string): Promise<Box | null> =>
  page.evaluate((t) => (window as any).__studio.screenBox(t), thing);
/** The screen place of the mark of a thing (`__studio.markAt`), or null. */
const markAt = (page: Page, key: string): Promise<Point | null> =>
  page.evaluate((k) => (window as any).__studio.markAt(k), key);
/** The box that holds the two boxes. */
const span = (a: Box, b: Box): Box => {
  const x = Math.min(a.x, b.x);
  const y = Math.min(a.y, b.y);
  return {
    x,
    y,
    w: Math.max(a.x + a.w, b.x + b.w) - x,
    h: Math.max(a.y + a.h, b.y + b.h) - y,
  };
};
/** `box` made larger by `px` on each side. */
const grown = (box: Box, px: number): Box => ({
  x: box.x - px,
  y: box.y - px,
  w: box.w + 2 * px,
  h: box.h + 2 * px,
});
/** The place of `p` in `box`, as fractions of its width and height. */
const within = (p: Point, box: Box) => ({
  u: (p.x - box.x) / box.w,
  v: (p.y - box.y) / box.h,
});
/** True when `p` is in the rectangle `r`. */
const inside = (p: Point, r: { x: number; y: number; w: number; h: number }) =>
  p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.h;

test("the view of the tab aft draws the copy as written alone, in the axes of the piece: the arrays of rudder_stbd and elevator_stbd, the grid and the axis lines at the origin of the piece, the pick and the hover give the written names, the camera of each tab stays", async ({
  page,
}) => {
  await opened(page);
  // the craft tab: the grid of the craft (its size 1.735 m, from the radar at x = 0.9 m to the
  // rudder masses); the box of a pick on the reference
  const craft = await studioOf(page);
  // the first view of the craft: the screen boxes of the rudder and the elevator of the copy as
  // written, and the place of the ball of its point mass (the measures of the first fit of the
  // piece and of the place of the ball on the rudder, below)
  const craftRudder = (await screenBoxOf(page, "rudder_stbd"))!;
  const craftPiece = span(
    craftRudder,
    (await screenBoxOf(page, "elevator_stbd"))!,
  );
  const craftBall = (await markAt(page, "rudder_mass_stbd"))!;
  expect(craft.grid.step_m).toBe(0.1);
  await expect(foot(page)).toContainText("grid 0.1 m");
  await expect(cubeArea(page)).toHaveAttribute(
    "title",
    "Body axes: x forward, y starboard, z down",
  );
  const foil = await projectOf(page, "front_foil");
  await page.evaluate(() => (window as any).__studio.layers.set("loft", false));
  await page.mouse.click(foil.x, foil.y);
  await expect(page.locator("[data-point-box]")).toBeVisible();
  await expect(page.locator("[data-point-box]")).toContainText("m body axes");
  await page.evaluate(() => (window as any).__studio.layers.set("loft", true));
  await page.mouse.move(5, 300);
  // the tab aft
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  await page.waitForFunction(() => (window as any).__studio.drawnParts === 2);
  // the box of the pick in the craft tab does not stay in the tab aft
  await expect(page.locator("[data-point-box]")).toHaveCount(0);
  const aft = await studioOf(page);
  expect(aft.drawnArrays).toEqual(["elevator_stbd", "rudder_stbd"]);
  await expect(row(page, "rudder")).toBeVisible();
  await expect(row(page, "elevator")).toBeVisible();
  // the point mass of the piece, and no mark of the totals
  await page.evaluate(() => (window as any).__studio.layers.set("mass", true));
  await expect
    .poll(async () => (await studioOf(page)).marks)
    .toEqual(["piece.aft.rudder_mass"]);
  // the first fit of the tab (no wheel, no orbit): the piece fills the free area. With the
  // camera of the craft the piece keeps the size that it has in the craft view
  const aftRudder = (await screenBoxOf(page, "piece.aft.rudder"))!;
  const aftPiece = span(
    aftRudder,
    (await screenBoxOf(page, "piece.aft.elevator"))!,
  );
  const aftBall = (await markAt(page, "piece.aft.rudder_mass"))!;
  // Measured at 1280 x 800 (fix1/e2e-probe.log): the height of the piece on the screen is
  // 173 px in the craft view and 519 px after the first fit of the tab (2.99 times; 0.81 of
  // the height of the free area, 640 px). With the camera of the craft it stays near 1 time
  // and 0.27 of the free area. Bounds: more than 2 times, and more than 0.6 of the free area.
  expect(aftPiece.h).toBeGreaterThan(2 * craftPiece.h);
  expect(aftPiece.h).toBeGreaterThan(0.6 * aft.free.h);
  expect(inside({ x: aftPiece.x, y: aftPiece.y }, aft.free)).toBe(true);
  expect(
    inside(
      { x: aftPiece.x + aftPiece.w, y: aftPiece.y + aftPiece.h },
      aft.free,
    ),
  ).toBe(true);
  // P20 on the page: the ball of rudder_mass is on the rudder, at the place relative to the
  // rudder that it has in the craft view. Measured: (0.31, 0.46) of the screen box of the
  // rudder in the craft view, (0.19, 0.49) in the tab. The nearer camera of the tab gives the
  // 3-D box another shape on the screen: the tolerance is 0.15 of the box. A ball moved a
  // second time (by the offset, 0.85 m) is far out of the box.
  expect(inside(aftBall, aftRudder)).toBe(true);
  const inCraft = within(craftBall, craftRudder);
  const inTab = within(aftBall, aftRudder);
  expect(Math.abs(inTab.u - inCraft.u)).toBeLessThan(0.15);
  expect(Math.abs(inTab.v - inCraft.v)).toBeLessThan(0.15);
  // the three axis lines start at the origin of the piece; the origin is on the top of the
  // rudder (its box in the axes of the piece starts at z = 0, round x = 0, y = 0)
  expect(Math.abs(aft.axisStart.x - aft.origin.x)).toBeLessThan(0.5);
  expect(Math.abs(aft.axisStart.y - aft.origin.y)).toBeLessThan(0.5);
  expect(inside(aft.axisStart, grown(aftRudder, 2))).toBe(true);
  // the grid of the piece: its size is the size of the piece (0.351 m), its step 0.02 m
  expect(aft.grid.size_m).toBeCloseTo(0.3511, 3);
  expect(aft.grid.step_m).toBe(0.02);
  await expect(foot(page)).toContainText("grid 0.02 m");
  await expect(cubeArea(page)).toHaveAttribute(
    "title",
    "Axes of the piece: x forward, y starboard, z down, from the origin of the piece",
  );
  // the triad has the name of the axes of the piece; its directions are those of the body
  await expect(page.locator("[data-body-axes] svg")).toHaveAttribute(
    "aria-label",
    /^Axes of the piece: x forward points /,
  );
  // the first view of the tab: the two parts in the free area
  const rudder = await projectOf(page, "piece.aft.rudder");
  const elevator = await projectOf(page, "piece.aft.elevator");
  expect(inside(rudder, aft.free)).toBe(true);
  expect(inside(elevator, aft.free)).toBe(true);
  expect(await projectOf(page, "front_foil")).toBe(null);
  // the hover gives the written name and draws no frame; a click selects the thing of the piece
  await page.waitForTimeout(1500);
  const before = await framesOf(page);
  await page.mouse.move(rudder.x, rudder.y);
  await expect(page.locator("[data-hover]")).toHaveText("rudder");
  await page.mouse.move(elevator.x, elevator.y);
  await expect(page.locator("[data-hover]")).toHaveText("elevator");
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before);
  await page.mouse.click(rudder.x, rudder.y);
  expect(await selectionOf(page)).toEqual({
    things: ["piece.aft.rudder"],
    from: "view",
  });
  // Fit and the layer switches of the part are back; the key of a layer of the part is the
  // id that the selection holds
  await expect(tool(page, "Fit")).toBeVisible();
  await tool(page, "Lattice").click();
  expect(
    await page.evaluate(() =>
      (window as any).__studio.layers.visibleOf("lattice", "piece.aft.rudder"),
    ),
  ).toBe(true);
  // the camera of each tab stays
  await page.mouse.move(rudder.x, rudder.y + 200);
  await page.mouse.wheel(0, -300);
  await page.waitForTimeout(300);
  const aftView = await viewOf(page);
  await tab(page, "cat_mass").click();
  await page.waitForTimeout(300);
  const craftView = await viewOf(page);
  expect(craftView).not.toEqual(aftView);
  await expect(foot(page)).toContainText("grid 0.1 m");
  await tab(page, "aft").click();
  await page.waitForTimeout(300);
  expect(await viewOf(page)).toEqual(aftView);
  await tab(page, "cat_mass").click();
  await page.waitForTimeout(300);
  expect(await viewOf(page)).toEqual(craftView);
});

test("a click on a group of a piece tab with an error of the text opens the text card of the tab at the line of that error (I1 of the final review)", async ({
  page,
}) => {
  // mistake_key with one more error, in aft.yaml (the second error): the server gives the
  // group Parts of the piece aft the state error, the mark fault and the index 1 of its error
  const mistake = recordedCraft("mistake_key");
  const rudder = {
    kind: "InvalidCraft",
    message: "parts.rudder.kind: a test error",
    file: "aft.yaml",
    line: 26,
    column: 5,
    path: ["parts", "rudder", "kind"],
    group: "parts",
  };
  const mark = (nodes: TreeNode[]): TreeNode[] =>
    nodes.map((n) => ({
      ...n,
      ...(n.id === "piece/aft/parts"
        ? { state: "error" as const, mark: "fault" as const, error: 1 }
        : {}),
      children: mark(n.children),
    }));
  const craft: CraftMessage = {
    ...mistake.craft,
    errors: [...mistake.craft.errors, rudder],
    pieces: mistake.craft.pieces.map((p) =>
      p.use === "aft" ? { ...p, tree: mark(p.tree) } : p,
    ),
  };
  const { open, send } = await replay(page, [
    { message: mistake.session, frames: [] },
    { message: craft, frames: [] },
  ]);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, 2);
  await expect
    .poll(() => page.evaluate(() => (window as any).__studio?.crafts))
    .toBe(1);
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
  const text = page.locator('[data-panel="text"]');
  await expect(text).toHaveCount(0); // the text card of the new tab is closed
  await row(page, "Parts").click();
  await expect(text.getByRole("tab", { selected: true })).toHaveText(
    "aft.yaml",
  );
  await expect(text.locator(".cm-error-line")).toHaveText(/^\s*kind: strut/);
  await expect(text.locator(".text-fault")).toContainText(
    "InvalidCraft: parts.rudder.kind: a test error",
  );
  // the tab stays: the error is in a file of the piece
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
});

test("a craft that does not build (mistake_key): a piece tab has its tree from the text and the line of the view, and the view draws no part (Review Focus 2)", async ({
  page,
}) => {
  const mistake = recordedCraft("mistake_key");
  const { open, send } = await replay(page, [
    { message: mistake.session, frames: [] },
    { message: mistake.craft, frames: [] },
  ]);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, 2);
  await expect
    .poll(() => page.evaluate(() => (window as any).__studio?.crafts))
    .toBe(1);
  await expect(page.getByText(PIECE_VIEW_WORDS)).toHaveCount(0);
  await plus(page).click();
  await pieceList(page).getByRole("button", { name: "aft" }).click();
  await expect(tab(page, "aft")).toHaveAttribute("aria-selected", "true");
  await expect(row(page, "PIECE aft")).toBeVisible();
  await expect(page.getByText(PIECE_VIEW_WORDS)).toBeVisible();
  expect(await page.evaluate(() => (window as any).__studio.drawnParts)).toBe(
    0,
  );
  // the axes are those of the tab, also with no scene: never the words body axes
  await expect(cubeArea(page)).toHaveAttribute(
    "title",
    "Axes of the piece: x forward, y starboard, z down, from the origin of the piece",
  );
  await expect(page.locator("[data-body-axes] svg")).toHaveAttribute(
    "aria-label",
    /^Axes of the piece: /,
  );
});
