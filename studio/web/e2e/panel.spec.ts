// The panel card of the selection (design 8 of the page redesign) on the recorded session of
// the guide catamaran (replayed on a routed websocket): the card of a thing with its groups of
// keys, the group of a flap in view, the tables of Mesh, of a gate, of Values and of Source
// files, the links of the card, the small groups by kind, and the link of a copy of a piece to
// the line of the piece.
import { expect, test, type Locator, type Page } from "@playwright/test";
import { replay } from "./replay.ts";

/** Open the page and replay the record; wait for the parts and the frames of the first view. */
async function opened(page: Page) {
  const { open, send, end } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.waitForTimeout(300);
}

const tree = (page: Page) => page.locator('[data-panel="tree"]');
const panel = (page: Page) => page.locator('[data-panel="selection"]');
const title = (page: Page) => panel(page).locator("[data-card-title]");
const row = (page: Page, name: string) =>
  tree(page).getByRole("treeitem", { name, exact: true });
const groupOf = (page: Page, id: string) =>
  panel(page).locator(`[data-group="${id}"]`);
const toggleOf = (group: Locator) => group.locator("h3 button");
const steps = (page: Page) =>
  page
    .locator('[data-area="header"]')
    .getByRole("navigation", { name: "Path of the selection" })
    .locator("[data-crumb]");
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);

/** True when the box of `inner` is inside the box of `outer` (1 px of tolerance). */
async function inside(inner: Locator, outer: Locator): Promise<boolean> {
  const a = (await inner.boundingBox())!;
  const b = (await outer.boundingBox())!;
  return (
    a.y >= b.y - 1 &&
    a.y + Math.min(a.height, b.height) <= b.y + b.height + 1 &&
    a.x >= b.x - 1 &&
    a.x + a.width <= b.x + b.width + 1
  );
}

test("a click on a flap row opens the card of the foil with the group of that flap full and in view", async ({
  page,
}) => {
  await opened(page);
  await row(page, "front_foil").click();
  await expect(title(page)).toHaveText("front_foil");
  // the groups of the keys, in the order of the keys; then Computed and Checks
  await expect(panel(page).locator("[data-group]")).toHaveCount(5);
  expect(
    await panel(page)
      .locator("[data-group]")
      .evaluateAll((groups) =>
        groups.map((g) => (g as HTMLElement).dataset.group),
      ),
  ).toEqual([
    "keys",
    "flaps.front_flap_port",
    "flaps.front_flap_stbd",
    "computed",
    "checks",
  ]);
  // a default has its chip; a key in a flap group is written as the file writes it there
  const frame = groupOf(page, "keys").locator('[data-key="frame"]');
  await expect(frame).toContainText("body");
  await expect(frame.locator(".chip")).toHaveText("default");
  await expect(
    groupOf(page, "flaps.front_flap_stbd").locator(
      '[data-key="flaps.front_flap_stbd.servo"] .key-name',
    ),
  ).toHaveText("servo");
  // the flap group is small, and the body of the card is scrolled to its end
  const flap = groupOf(page, "flaps.front_flap_stbd");
  await toggleOf(flap).click();
  await expect(toggleOf(flap)).toHaveAttribute("aria-expanded", "false");
  const body = panel(page).locator("[data-card] > .body");
  await body.evaluate((element) => (element.scrollTop = element.scrollHeight));
  expect(await inside(flap.locator("h3"), body)).toBe(false);
  // the flap row: the card of the foil, its kind word `flap`, the group of the flap full,
  // marked and in the view of the card
  await row(page, "front_flap_stbd").click();
  await expect(steps(page)).toHaveText([
    "Craft",
    "Parts",
    "front_foil",
    "front_flap_stbd",
  ]);
  await expect(title(page)).toHaveText("front_foil");
  await expect(panel(page).locator("header")).toContainText("flap");
  await expect(toggleOf(flap)).toHaveAttribute("aria-expanded", "true");
  await expect(flap).toHaveAttribute("data-chosen", "");
  await expect(groupOf(page, "flaps.front_flap_port")).not.toHaveAttribute(
    "data-chosen",
  );
  await expect.poll(() => inside(flap.locator("h3"), body)).toBe(true);
  // the card has no tool of the ribbon
  for (const name of ["Show text", "Isolate", "Fit"])
    await expect(panel(page).getByRole("button", { name })).toHaveCount(0);
});

test("a click on Mesh shows the gate rows; a click on one selects the gate; a part link of the gate selects the part", async ({
  page,
}) => {
  await opened(page);
  await row(page, "Mesh").click();
  await expect(title(page)).toHaveText("Mesh");
  await expect(panel(page)).toContainText("the plan of the `mesh` key");
  const gates = panel(page).locator("button[data-row]");
  await expect(gates).toHaveCount(8);
  const ring = panel(page).locator('button[data-row="ring_aspect"]');
  await expect(ring).toContainText("7 of 7 good");
  await expect(ring.getByRole("img", { name: "checked" })).toHaveCount(1);
  await ring.click();
  await expect(steps(page)).toHaveText(["Craft", "Mesh", "ring_aspect"]);
  await expect(title(page)).toHaveText("ring_aspect");
  await expect(row(page, "ring_aspect")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  // one row for each part: the part as a link, value, limit, the state as a mark and a word
  const rows = panel(page).locator('[data-check="ring_aspect"]');
  await expect(rows).toHaveCount(7);
  const rudder = rows.filter({ hasText: "rudder_port" });
  await expect(rudder).toContainText("good");
  await expect(rudder).toContainText("max_ring_aspect");
  await expect(rudder).toHaveAttribute("title", /.+/); // the message of the core
  // the link selects the part; the tree opens the rows above it
  await rudder.getByRole("button", { name: "rudder_port" }).click();
  await expect(title(page)).toHaveText("rudder_port");
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "tree",
  });
  await expect(row(page, "rudder_port")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(steps(page)).toHaveText([
    "Craft",
    "Parts",
    "aft",
    "rudder_port",
  ]);
  // the checks of the part: its gate rows and its measure against its source
  const checks = groupOf(page, "checks");
  await expect(checks.locator("[data-check]")).toHaveCount(9);
  await expect(checks.locator('[data-check="source_position"]')).toHaveCount(1);
});

test("a group made small stays small for the next thing of the same kind, not for another kind", async ({
  page,
}) => {
  await opened(page);
  await row(page, "aft").click();
  await row(page, "rudder_port").click();
  await expect(panel(page).locator("header")).toContainText("strut");
  const from = groupOf(page, "from");
  await expect(toggleOf(from)).toHaveAttribute("aria-expanded", "true");
  await toggleOf(from).click();
  await expect(toggleOf(from)).toHaveAttribute("aria-expanded", "false");
  await expect(from.locator('[data-key="from.source"]')).toBeHidden();
  // the next strut: the group is small
  await row(page, "rudder_stbd").click();
  await expect(title(page)).toHaveText("rudder_stbd");
  await expect(toggleOf(from)).toHaveAttribute("aria-expanded", "false");
  // a foil: its group `from` is full
  await row(page, "elevator_port").click();
  await expect(title(page)).toHaveText("elevator_port");
  await expect(panel(page).locator("header")).toContainText("foil");
  await expect(toggleOf(from)).toHaveAttribute("aria-expanded", "true");
  // the strut again, after the card closed: still small
  await panel(page)
    .getByRole("button", { name: "Close elevator_port" })
    .click();
  await row(page, "rudder_port").click();
  await expect(toggleOf(from)).toHaveAttribute("aria-expanded", "false");
});

test("the card of a copy of a piece has the line of the piece as a link; a click opens the text there", async ({
  page,
}) => {
  await opened(page);
  await row(page, "aft").click();
  await row(page, "rudder_port").click();
  await expect(panel(page)).toContainText(
    "port copy of the piece 'aft' (aft.yaml)",
  );
  const link = panel(page).getByRole("button", { name: /^aft\.yaml:\d+$/ });
  await expect(link).toBeVisible();
  const words = (await link.textContent())!;
  const text = page.locator('[data-panel="text"]');
  await expect(text).toHaveCount(0);
  await link.click();
  await expect(text.locator(".cm-selected-thing")).toHaveText("rudder");
  expect(await page.evaluate(() => (window as any).__studio.text)).toEqual({
    file: "aft.yaml",
    line: Number(words.split(":")[1]),
  });
  // a thing that is not a copy has no such line
  await row(page, "front_foil").click();
  await expect(
    panel(page).getByRole("button", { name: /\.yaml:\d+$/ }),
  ).toHaveCount(0);
});

test("Values is the table of the values with the selected value marked; a source shows the things made from it as links", async ({
  page,
}) => {
  await opened(page);
  await row(page, "Values").click();
  await expect(title(page)).toHaveText("Values");
  const values = panel(page).locator("[data-key]");
  await expect(values).toHaveCount(7);
  // a formula: its text, then its result
  const foil = panel(page).locator('[data-key="y_foil_m"]');
  await expect(foil.locator(".key-value")).toHaveText(
    /^\s*beam_m \/ 2 - 0\.098\s+= 0\.372\s*$/,
  );
  await expect(foil.locator(".chip")).toHaveText("formula");
  // the row of a value selects it, and it is marked
  await foil.getByRole("button").click();
  await expect(steps(page)).toHaveText(["Craft", "Values", "y_foil_m"]);
  await expect(
    panel(page).locator('[data-key="y_foil_m"][data-marked]'),
  ).toHaveCount(1);
  await row(page, "beam_m").click();
  await expect(
    panel(page).locator('[data-key="beam_m"][data-marked]'),
  ).toHaveCount(1);

  // Source files: name and file; the selected source has the things made from it
  await row(page, "Source files").click();
  await expect(title(page)).toHaveText("Source files");
  const source = panel(page).locator('button[data-row="aft/aft"]');
  await expect(source).toContainText("aft_251017_v5_5cm.foil");
  await source.click();
  await expect(steps(page)).toHaveText([
    "Sources",
    "Source files",
    "aft (piece aft)",
  ]);
  const made = panel(page).locator(".made-from");
  await expect(made.getByRole("button")).toHaveText([
    "elevator_port",
    "elevator_stbd",
    "rudder_port",
    "rudder_stbd",
  ]);
  await made.getByRole("button", { name: "elevator_stbd" }).click();
  await expect(title(page)).toHaveText("elevator_stbd");
  await expect(row(page, "elevator_stbd")).toHaveAttribute(
    "aria-selected",
    "true",
  );
});

test("another group is a table of its things with kind, frame and mark; a row selects its thing", async ({
  page,
}) => {
  await opened(page);
  await row(page, "Parts").click();
  await expect(title(page)).toHaveText("Parts");
  const rows = panel(page).locator("button[data-row]");
  await expect(rows).toHaveCount(7);
  const rudder = panel(page).locator('button[data-row="rudder_port"]');
  await expect(rudder).toContainText("strut");
  await expect(rudder).toContainText("rake_port");
  await expect(rudder.getByRole("img", { name: "checked" })).toHaveCount(1);
  await rudder.click();
  await expect(title(page)).toHaveText("rudder_port");
  await expect(steps(page)).toHaveText([
    "Craft",
    "Parts",
    "aft",
    "rudder_port",
  ]);
});
