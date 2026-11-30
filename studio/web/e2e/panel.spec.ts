// The panel card of the selection (design 8 of the page redesign) on the recorded session of
// the guide catamaran (replayed on a routed websocket): the card of a thing with its groups of
// keys, the group of a flap in view, the tables of Mesh, of a gate, of Values and of Source
// files, the links of the card, the small groups by kind, the link of a copy of a piece to
// the line of the piece, and the row of the body in Mass. Then the card of Mass (the ledger and
// the totals of the craft) on the record with the point masses (cat_mass), on the MiniPOC (the
// body only) and on the mistake of the guide (no scene); the cards of the body, of a point
// mass, of a radar, of a propeller and of a shaft; the group "Mass on its frame" of a part.
import { expect, test, type Locator, type Page } from "@playwright/test";
import type {
  CraftMessage,
  SceneMessage,
  TreeNode,
} from "../src/lib/link/protocol.ts";
import { minipocScene, recordedCraft } from "../src/lib/testing/crafts.ts";
import { recorded, type Recorded } from "../src/lib/testing/record.ts";
import { replay, withChecks, withMovedReference } from "./replay.ts";

/** Open the page and replay `record`; wait for the parts and the frames of the first view. */
async function opened(page: Page, record = withMovedReference()) {
  const { open, send, end } = await replay(page, record);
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

/** The record with the gate `ring_aspect` failed on front_foil in its last craft, with the
 *  marks of the tree as the server makes them (replay.ts, `withChecks`). */
function withBadRows() {
  const record = withMovedReference();
  const last = record.findLast((r) => r.message.type === "craft")!;
  last.message = withChecks(last.message as CraftMessage, [
    {
      name: "ring_aspect",
      thing: "front_foil",
      state: "error",
      message: "a test fault",
    },
  ]);
  return record;
}

/** The elements of the card whose text is cut (its scroll width is more than its width) and
 *  whose hover text (the title of it or of the nearest element above it with one) does not
 *  hold its whole text. */
const cutWithNoHover = (page: Page): Promise<string[]> =>
  panel(page).evaluate((root) => {
    const found: string[] = [];
    for (const element of root.querySelectorAll<HTMLElement>("*")) {
      if (element.scrollWidth <= element.clientWidth + 1) continue;
      if (getComputedStyle(element).overflowX === "visible") continue;
      const text = (element.textContent ?? "").replace(/\s+/g, " ").trim();
      if (text === "") continue;
      const hover = (element.closest("[title]")?.getAttribute("title") ?? "")
        .replace(/\s+/g, " ")
        .trim();
      if (!hover.includes(text)) found.push(`${element.className}: ${text}`);
    }
    return found;
  });

/** Make the panel card as narrow as it can be (the arrow keys on its drag edge). */
async function leastWidth(page: Page) {
  await panel(page).getByRole("separator").focus();
  for (let k = 0; k < 8; k += 1) await page.keyboard.press("ArrowLeft");
  await expect
    .poll(
      async () =>
        (await panel(page).locator("[data-card]").boundingBox())!.width,
    )
    .toBe(240);
}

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
  // a low window: the card is lower than its content, and its body scrolls
  await page.setViewportSize({ width: 1280, height: 600 });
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
  // a typed value has no chip; the word is in the hover text of its row (ruling L4)
  const kind = groupOf(page, "keys").locator('[data-key="kind"]');
  await expect(kind.locator(".chip")).toHaveCount(0);
  await expect(kind.locator(".key-cells")).toHaveAttribute(
    "title",
    "kind: foil (typed)",
  );
  // Computed has no fact that a key row shows (`kind foil`, `frame body`): its flaps stay
  const computed = groupOf(page, "computed");
  await expect(computed.locator("dt")).toHaveText(["flap", "flap"]);
  await expect(
    groupOf(page, "flaps.front_flap_stbd").locator(
      '[data-key="flaps.front_flap_stbd.servo"] .key-name',
    ),
  ).toHaveText("servo");
  // the flap group is small, and the body of the card is scrolled to its end
  const flap = groupOf(page, "flaps.front_flap_port");
  await toggleOf(flap).click();
  await expect(toggleOf(flap)).toHaveAttribute("aria-expanded", "false");
  const body = panel(page).locator("[data-card] > .body");
  await body.evaluate((element) => (element.scrollTop = element.scrollHeight));
  expect(await inside(flap.locator("h3"), body)).toBe(false);
  // the flap row: the card has the name of the flap and the kind word `flap`, a first line
  // `flap of front_foil`, and the keys of the foil with the group of the flap full, marked
  // and in the view of the card; the foot line names the flap
  await row(page, "front_flap_port").click();
  await expect(steps(page)).toHaveText([
    "Craft",
    "Parts",
    "front_foil",
    "front_flap_port",
  ]);
  await expect(title(page)).toHaveText("front_flap_port");
  await expect(panel(page).locator("header")).toContainText("flap");
  await expect(panel(page).locator(".owner-line")).toHaveText(
    /^\s*flap of\s+front_foil\s*$/,
  );
  await expect(
    page.locator('[data-area="foot"] [data-subject] .foot-name'),
  ).toHaveText("front_flap_port");
  await expect(page.locator('[data-area="ribbon"] .ribbon-kind')).toHaveText(
    "FLAP",
  );
  await expect(toggleOf(flap)).toHaveAttribute("aria-expanded", "true");
  await expect(flap).toHaveAttribute("data-chosen", "");
  await expect(groupOf(page, "flaps.front_flap_stbd")).not.toHaveAttribute(
    "data-chosen",
  );
  await expect.poll(() => inside(flap.locator("h3"), body)).toBe(true);
  // made small again, a second click on the same flap row makes it full again
  await toggleOf(flap).click();
  await expect(toggleOf(flap)).toHaveAttribute("aria-expanded", "false");
  await row(page, "front_flap_port").click();
  await expect(toggleOf(flap)).toHaveAttribute("aria-expanded", "true");
  // the card has no tool of the ribbon
  for (const name of ["Show text", "Isolate", "Fit"])
    await expect(panel(page).getByRole("button", { name })).toHaveCount(0);
  // the foil of the first line is a link to its row
  await panel(page)
    .locator(".owner-line")
    .getByRole("button", { name: "front_foil" })
    .click();
  await expect(title(page)).toHaveText("front_foil");
  await expect(panel(page).locator(".owner-line")).toHaveCount(0);
});

test("a servo: the group Drives has what it drives as links to their rows", async ({
  page,
}) => {
  await opened(page);
  const servo = (name: string) =>
    tree(page).locator(`[data-row="servos/${name}"]`);
  await row(page, "Servos").click();
  await servo("yaw_port").click();
  await expect(title(page)).toHaveText("yaw_port");
  const drives = groupOf(page, "drives");
  await expect(drives.locator("[data-drives]")).toHaveText([
    /yaw_port\s*joint/,
  ]);
  await drives.locator('[data-drives="yaw_port"]').click();
  await expect(panel(page).locator("header")).toContainText("joint");
  await expect(steps(page)).toHaveText(["Craft", "Joints", "body", "yaw_port"]);
  // a servo of a flap: the link goes to the row of its foil
  await servo("front_flap_port").click();
  await expect(drives.locator("[data-drives]")).toHaveText([
    /front_foil\s*foil/,
  ]);
  await drives.locator('[data-drives="front_foil"]').click();
  await expect(title(page)).toHaveText("front_foil");
  // a part drives nothing: no group Drives
  await expect(drives).toHaveCount(0);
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
  // the limit and the message of the core are its hover text
  await expect(rudder).toHaveAttribute("title", /max_ring_aspect[^]*\n.+/);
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

test("the body is the first row of Mass: its card has the keys of the body, the view draws its marks and the ribbon has Fit", async ({
  page,
}) => {
  await opened(page);
  await row(page, "Mass").click();
  await expect(title(page)).toHaveText("Mass");
  // the guide catamaran has no point mass: the table of Mass has the body only, and the note
  // does not say that a point mass has no inertia of its own
  await expect(panel(page).locator("button[data-row]")).toHaveCount(1);
  await expect(panel(page).locator(".ledger-note")).toHaveText(TOTAL_LINE);
  await panel(page).locator('button[data-row="body"]').click();
  await expect(title(page)).toHaveText("body");
  await expect(steps(page)).toHaveText(["Craft", "Mass", "body"]);
  await expect(
    tree(page).locator('[data-row="mass/body"][aria-selected="true"]'),
  ).toHaveCount(1);
  const keys = panel(page).locator("[data-key]");
  await expect(panel(page).locator('[data-key="mass_kg"]')).toContainText(
    "71.1",
  );
  expect(await keys.count()).toBeGreaterThanOrEqual(7); // mass_kg, cg_m, gyration_m
  // the view draws the marks of the body (its layer is off): Fit is a tool
  expect(await page.evaluate(() => (window as any).__studio.marks)).toEqual([
    "top.body",
  ]);
  const ribbon = page.locator('[data-area="ribbon"]');
  await expect(ribbon.getByRole("button", { name: "Show text" })).toBeVisible();
  await expect(
    ribbon.getByRole("button", { name: "Fit", exact: true }),
  ).toHaveCount(1);
});

test("at the least width of the card, each cut text has a hover text with its whole text: a part, a gate, Mesh", async ({
  page,
}) => {
  await opened(page);
  await row(page, "aft").click();
  await row(page, "rudder_port").click();
  await leastWidth(page);
  expect(await cutWithNoHover(page)).toEqual([]);
  // the long names of the checks are cut at this width: they have their hover text
  const name = panel(page).locator(
    '[data-check="junction_clearance"] .check-name',
  );
  await expect(name).toHaveAttribute("title", "junction_clearance");
  await row(page, "Mesh").click();
  expect(await cutWithNoHover(page)).toEqual([]);
  await row(page, "junction_clearance").click();
  await expect(title(page)).toHaveText("junction_clearance");
  expect(await cutWithNoHover(page)).toEqual([]);
});

test("a check row is one line with its mark from the server; a row that is not good shows its limit and message", async ({
  page,
}) => {
  await opened(page, withBadRows());
  await row(page, "Mesh").click();
  await row(page, "ring_aspect").click();
  const rows = panel(page).locator('[data-check="ring_aspect"]');
  await expect(rows).toHaveCount(7);
  // a good row: one line; its limit and its message are its hover text
  const good = rows.filter({ hasText: "rudder_port" });
  await expect(good.locator(".check-more")).toHaveCount(0);
  await expect(good).toHaveAttribute("title", /^limit <= 4\.04 .*\n.+/);
  const box = (await good.boundingBox())!;
  expect(box.height).toBeLessThanOrEqual(30);
  await expect(good.locator("[data-mark]")).toHaveAttribute(
    "data-mark",
    "checked",
  );
  // the failed row: the mark of the server, and its limit and message under it
  const failed = rows.filter({ hasText: "front_foil" });
  await expect(failed.locator("[data-mark]")).toHaveAttribute(
    "data-mark",
    "fault",
  );
  await expect(failed.locator(".check-more")).toHaveText([
    /^limit <= 4\.04/,
    "a test fault",
  ]);
  // the tree has the marks of the server: the gate row and the foil are a fault
  await expect(row(page, "ring_aspect").locator("[data-mark]")).toHaveAttribute(
    "data-mark",
    "fault",
  );
  await expect(row(page, "front_foil").locator("[data-mark]")).toHaveAttribute(
    "data-mark",
    "fault",
  );
});

test("a new craft whose tree has no longer the selected flap, gate or group: the flap gives its foil, the gate and the group close the card; no error in the console", async ({
  page,
}) => {
  const faults: string[] = [];
  page.on("pageerror", (error) => faults.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") faults.push(message.text());
  });
  const record = withMovedReference();
  const last = record.findLast((r) => r.message.type === "craft")!
    .message as CraftMessage;
  /** The tree of `nodes` with no node for which `drop` is true. */
  const pruned = (
    nodes: TreeNode[],
    drop: (node: TreeNode) => boolean,
  ): TreeNode[] =>
    nodes
      .filter((node) => !drop(node))
      .map((node) => ({ ...node, children: pruned(node.children, drop) }));
  // three crafts of the next generations: no flap row, then also no gate ring_aspect, then
  // also no group Servos
  const drops = [
    (n: TreeNode) => n.icon === "flap",
    (n: TreeNode) => n.icon === "flap" || n.gate === "ring_aspect",
    (n: TreeNode) =>
      n.icon === "flap" || n.gate === "ring_aspect" || n.id === "servos",
  ];
  for (const [k, drop] of drops.entries())
    record.push({
      message: {
        ...last,
        generation: last.generation + k + 1,
        tree: pruned(last.tree, drop),
      },
      frames: [],
    });
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  const first = end - drops.length;
  send(0, first);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  const crafts = () =>
    page.evaluate(() => (window as any).__studio.crafts as number);
  /** Send the craft `k` of the next generations and wait until the page took it. */
  const next = async (k: number) => {
    const before = await crafts();
    send(first + k, first + k + 1);
    await expect.poll(crafts).toBe(before + 1);
  };
  // a flap: the foil stays selected, its card has no place inside
  await row(page, "front_foil").click();
  await row(page, "front_flap_port").click();
  await expect(title(page)).toHaveText("front_flap_port");
  await next(0);
  await expect(title(page)).toHaveText("front_foil");
  await expect(steps(page).last()).toHaveText("front_foil");
  // a gate: the card closes
  await row(page, "Mesh").click();
  await row(page, "ring_aspect").click();
  await expect(title(page)).toHaveText("ring_aspect");
  await next(1);
  await expect(panel(page)).toHaveCount(0);
  // a group: the card closes
  await row(page, "Servos").click();
  await expect(title(page)).toHaveText("Servos");
  await next(2);
  await expect(panel(page)).toHaveCount(0);
  expect(faults).toEqual([]);
});

// The card of Mass and the cards of the new kinds (design 13.3)

const ribbonWord = (page: Page) =>
  page.locator('[data-area="ribbon"] .ribbon-kind');
const foot = (page: Page) => page.locator('[data-area="foot"] [data-subject]');
const ledgerRows = (page: Page) =>
  groupOf(page, "items").locator("button[data-row]");
const totalOf = (page: Page, id: string) =>
  panel(page).locator(`[data-total="${id}"]`);
const TOTAL_LINE =
  "The total is the body plus the point masses. If the mass of the body is the mass of the whole craft, take each item out of it.";
const NO_INERTIA = "A point mass has no inertia of its own.";

/** Open the page on the record with the point masses and a radar (cat_mass), and send its
 *  first `count` messages (all of them by default). */
async function openedMass(
  page: Page,
  record: Recorded[] = recorded("cat_mass"),
  count = record.length,
) {
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, count);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  return send;
}

/** Open the page on the MiniPOC with its scene (no part, no point mass). */
async function openedMinipoc(page: Page) {
  const minipoc = minipocScene();
  const { open, send, end } = await replay(page, [
    { message: minipoc.session, frames: [] },
    { message: minipoc.craft, frames: [] },
    { message: minipoc.scene, frames: [] },
  ]);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await expect
    .poll(() => page.evaluate(() => (window as any).__studio?.crafts))
    .toBe(1);
}

test("the card of Mass on cat_mass: the body and the two rudder masses with mass, place and frame, the totals of the message and the line of text", async ({
  page,
}) => {
  await openedMass(page);
  await row(page, "Mass").click();
  await expect(title(page)).toHaveText("Mass");
  await expect(ledgerRows(page)).toHaveCount(3);
  await expect(ledgerRows(page).locator(".ledger-name")).toHaveText([
    "body",
    "rudder_mass_stbd",
    "rudder_mass_port",
  ]);
  const body = ledgerRows(page).nth(0);
  await expect(body.locator(".ledger-mass")).toHaveText("70.300 kg");
  await expect(body.locator(".ledger-place")).toHaveText(
    "0.0000, 0.0000, 0.0000",
  );
  await expect(body.locator(".ledger-frame")).toHaveText("body");
  const port = ledgerRows(page).nth(2);
  await expect(port.locator(".ledger-mass")).toHaveText("0.400 kg");
  await expect(port.locator(".ledger-place")).toHaveText(
    "-0.8348, -0.3815, 0.2414",
  );
  await expect(port.locator(".ledger-frame")).toHaveText("rake_port");
  // the name of a row for a screen reader says each number with its label
  await expect(port).toHaveAttribute(
    "aria-label",
    "rudder_mass_port: mass 0.400 kg, place x -0.8348, y -0.3815, z 0.2414 m, frame rake_port",
  );
  // the totals: the numbers of the message
  await expect(totalOf(page, "mass").locator("td")).toHaveText("71.100 kg");
  await expect(totalOf(page, "cg").locator("td")).toHaveText([
    "-0.0094",
    "0.0000",
    "0.0027",
  ]);
  // a term that is zero within the precision of the matrix shows as 0
  await expect(totalOf(page, "inertia.0").locator("td")).toHaveText([
    "9.528",
    "0",
    "0.1594",
  ]);
  // one row for each principal axis: its radius of gyration, then its direction
  await expect(totalOf(page, "axis.0").locator("td")).toHaveText([
    "0.3657",
    "0.9937",
    "0.0000",
    "-0.1119",
  ]);
  await expect(totalOf(page, "gyration.1")).toHaveText("0.3985");
  // each row of an axis has the sign of its ring in the view: a colour and a dash
  const signs = [0, 1, 2].map((k) =>
    totalOf(page, `axis.${k}`).locator("svg[data-sign] line"),
  );
  const strokes = await Promise.all(
    signs.map((sign) => sign.evaluate((line) => getComputedStyle(line).stroke)),
  );
  expect(new Set(strokes).size).toBe(3);
  await expect(signs[0]).toHaveAttribute("stroke-dasharray", "none");
  const dashes = await Promise.all(
    signs.slice(1).map((sign) => sign.getAttribute("stroke-dasharray")),
  );
  expect(dashes[0]!.split(" ")).toHaveLength(2); // equal dashes
  expect(dashes[1]!.split(" ")).toHaveLength(4); // a long dash and a dot
  await expect(totalOf(page, "axis.2").locator("th")).toHaveText("axis 3");
  // the totals are dense: under the head row, 8 rows of numbers and 2 titles; no name wraps
  // (each row has the height of the row of the total mass)
  const rows = groupOf(page, "totals").locator("tbody tr");
  await expect(rows).toHaveCount(10);
  const heights = await rows.evaluateAll((list) =>
    list.map((tr) => tr.getBoundingClientRect().height),
  );
  const line = heights[0];
  for (const height of heights) expect(height).toBeLessThanOrEqual(line + 6); // a title has 5 px more
  await expect(totalOf(page, "cg").locator("th")).toHaveText(
    "centre of gravity (m)",
  );
  // the ledger has point masses: the note says first that a point mass has no inertia
  await expect(panel(page).locator(".ledger-note")).toHaveText(
    `${NO_INERTIA} ${TOTAL_LINE}`,
  );
  // a click on a row selects the mass item
  await port.click();
  await expect(steps(page)).toHaveText(["Craft", "Mass", "rudder_mass_port"]);
  await expect(title(page)).toHaveText("rudder_mass_port");
  await expect(ribbonWord(page)).toHaveText("POINT MASS");
  await expect(panel(page).locator("header")).toContainText("point mass");
  await expect(foot(page).locator(".foot-name")).toHaveText("rudder_mass_port");
  await expect(foot(page).locator(".foot-item").first()).toHaveText(
    "point mass",
  );
  await expect(
    tree(page).locator('[data-row="mass/rudder_mass_port"]'),
  ).toHaveAttribute("aria-selected", "true");
  // the card of a point mass: its keys, the line of no inertia, the totals of the craft
  await expect(panel(page).locator('[data-key="mass_kg"]')).toContainText(
    "0.4",
  );
  await expect(panel(page).locator(".mass-note")).toHaveText(NO_INERTIA);
  await expect(totalOf(page, "mass").locator("td")).toHaveText("71.100 kg");
  // the card of the body: its keys and the totals, no line of no inertia
  await tree(page).locator('[data-row="mass/body"]').click();
  await expect(title(page)).toHaveText("body");
  await expect(ribbonWord(page)).toHaveText("BODY");
  await expect(panel(page).locator('[data-key="mass_kg"]')).toContainText(
    "70.3",
  );
  await expect(totalOf(page, "mass").locator("td")).toHaveText("71.100 kg");
  await expect(panel(page).locator(".mass-note")).toHaveCount(0);
});

test('the card of rudder_port has "Mass on its frame" with one row that selects its rudder mass; a part of the body has no such group', async ({
  page,
}) => {
  await openedMass(page);
  await row(page, "aft").click();
  await row(page, "rudder_port").click();
  await expect(title(page)).toHaveText("rudder_port");
  const masses = groupOf(page, "mass-on");
  await expect(masses.locator("h3")).toContainText("Mass on its frame");
  await expect(masses.locator("[data-mass]")).toHaveText([
    /rudder_mass_port\s*point mass/,
  ]);
  await expect(panel(page).locator('[data-group="totals"]')).toHaveCount(0);
  await masses.locator('[data-mass="rudder_mass_port"]').click();
  await expect(title(page)).toHaveText("rudder_mass_port");
  await expect(steps(page)).toHaveText(["Craft", "Mass", "rudder_mass_port"]);
  await row(page, "front_foil").click();
  await expect(title(page)).toHaveText("front_foil");
  await expect(groupOf(page, "mass-on")).toHaveCount(0);
});

test("keys only: the rows of the ledger take the focus with Tab and select with Enter", async ({
  page,
}) => {
  await openedMass(page);
  await row(page, "Mass").click();
  await toggleOf(groupOf(page, "items")).focus();
  await page.keyboard.press("Tab");
  await expect(ledgerRows(page).nth(0)).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(ledgerRows(page).nth(1)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(title(page)).toHaveText("rudder_mass_stbd");
  await expect(steps(page)).toHaveText(["Craft", "Mass", "rudder_mass_stbd"]);
});

test("the MiniPOC: Mass has the body only and the total is the body; a radar, a propeller and a shaft have the card of their keys", async ({
  page,
}) => {
  await openedMinipoc(page);
  await row(page, "Mass").click();
  await expect(ledgerRows(page).locator(".ledger-name")).toHaveText(["body"]);
  await expect(ledgerRows(page).locator(".ledger-mass")).toHaveText(
    "71.100 kg",
  );
  await expect(totalOf(page, "mass").locator("td")).toHaveText("71.100 kg");
  await expect(totalOf(page, "cg").locator("td")).toHaveText([
    "0.0000",
    "0.0000",
    "0.0000",
  ]);
  // the totals are the body: the principal axes are the body axes
  await expect(
    totalOf(page, "axis.2").locator("td:not([data-total])"),
  ).toHaveText(["0.0000", "0.0000", "1.0000"]);
  const kinds: [string, string, string, string][] = [
    ["Sensors", "radar_port", "RADAR", "radar"],
    ["Propulsion", "prop_port", "PROPELLER", "propeller"],
    ["Propulsion", "shaft_port", "SHAFT", "shaft"],
  ];
  for (const [group, name, word, kind] of kinds) {
    await row(page, group).click();
    await tree(page)
      .getByRole("treeitem", { name: new RegExp(`^${name}`) })
      .click();
    await expect(title(page)).toHaveText(name);
    await expect(ribbonWord(page)).toHaveText(word);
    await expect(steps(page)).toHaveText(["Craft", group, name]);
    await expect(foot(page).locator(".foot-name")).toHaveText(name);
    await expect(foot(page)).toContainText(kind);
    await expect(
      groupOf(page, "keys").locator("[data-key]").first(),
    ).toBeVisible();
    await expect(groupOf(page, "totals")).toHaveCount(0);
    await expect(groupOf(page, "mass-on")).toHaveCount(0);
  }
});

test("the mistake of the guide has no scene: the rows of Mass have no number and the totals need a craft that builds; the body has its keys", async ({
  page,
}) => {
  const faults: string[] = [];
  page.on("pageerror", (error) => faults.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") faults.push(message.text());
  });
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
  await row(page, "Mass").click();
  await expect(title(page)).toHaveText("Mass");
  await expect(ledgerRows(page)).toHaveCount(1);
  const body = ledgerRows(page).nth(0);
  await expect(body.locator(".ledger-mass")).toHaveText("–");
  await expect(body.locator(".ledger-place")).toHaveText("–");
  await expect(body.locator(".ledger-frame")).toHaveText("–");
  await expect(panel(page).locator(".total-wait")).toHaveText(
    "The totals need a craft that builds.",
  );
  await expect(panel(page).locator(".ledger-note")).toHaveCount(0);
  await expect(panel(page).locator("[data-total]")).toHaveCount(0);
  await body.click();
  await expect(title(page)).toHaveText("body");
  await expect(panel(page).locator('[data-key="mass_kg"]')).toContainText(
    "71.1",
  );
  await expect(panel(page).locator(".total-wait")).toHaveText(
    "The totals need a craft that builds.",
  );
  // no mark in the view, no mark on the row of Mass, no error
  expect(await page.evaluate(() => (window as any).__studio.marks)).toEqual([]);
  await expect(row(page, "Mass").locator("[data-mark]")).toHaveCount(0);
  expect(faults).toEqual([]);
});

test("a new generation with no point mass clears a selected point mass; Mass then has the body only; no error in the console", async ({
  page,
}) => {
  const faults: string[] = [];
  page.on("pageerror", (error) => faults.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") faults.push(message.text());
  });
  const record = recorded("cat_mass");
  const last = record.findLast((r) => r.message.type === "craft")!
    .message as CraftMessage;
  const scene = record.find((r) => r.message.type === "scene")!
    .message as SceneMessage;
  const generation = last.generation + 1;
  const gone = (key: string) => key.startsWith("rudder_mass_");
  const pruned = (nodes: TreeNode[]): TreeNode[] =>
    nodes
      .filter((node) => node.thing === null || !gone(node.thing))
      .map((node) => ({ ...node, children: pruned(node.children) }));
  const things = Object.fromEntries(
    Object.entries(last.things).filter(([key]) => !gone(key)),
  );
  record.push(
    {
      message: { ...last, generation, things, tree: pruned(last.tree) },
      frames: [],
    },
    { message: { ...scene, generation, point_masses: [] }, frames: [] },
  );
  const send = await openedMass(page, record, record.length - 2);
  await row(page, "Mass").click();
  await tree(page).locator('[data-row="mass/rudder_mass_port"]').click();
  await expect(title(page)).toHaveText("rudder_mass_port");
  const crafts = () =>
    page.evaluate(() => (window as any).__studio.crafts as number);
  const before = await crafts();
  send(record.length - 2, record.length);
  await expect.poll(crafts).toBe(before + 1);
  await expect(panel(page)).toHaveCount(0);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  await row(page, "Mass").click();
  await expect(ledgerRows(page).locator(".ledger-name")).toHaveText(["body"]);
  expect(faults).toEqual([]);
});
