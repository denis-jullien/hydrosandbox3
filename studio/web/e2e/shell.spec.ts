// The shell of the page (design 6 of the page redesign) on the recorded session of the guide
// catamaran (replayed on a routed websocket): the header with the crumb, the ribbon, the cards
// over the view, the text card that is closed at the open, the foot line, and the key F9.
import { expect, test, type Page } from "@playwright/test";
import { recorded } from "../src/lib/testing/record.ts";
import { framesOf, replay, withMovedReference } from "./replay.ts";

type Box = { name: string; x: number; y: number; w: number; h: number };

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
const text = (page: Page) => page.locator('[data-panel="text"]');
const header = (page: Page) => page.locator('[data-area="header"]');
const ribbon = (page: Page) => page.locator('[data-area="ribbon"]');
const foot = (page: Page) => page.locator('[data-area="foot"]');
const crumb = (page: Page) =>
  header(page).getByRole("navigation", { name: "Path of the selection" });
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
const textOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.text);

/** Select the port rudder in the tree (its piece is closed at the open). */
async function pickRudder(page: Page) {
  await tree(page).getByRole("treeitem", { name: "aft", exact: true }).click();
  await tree(page)
    .getByRole("treeitem", { name: /^rudder_port/ })
    .click();
  await expect(panel(page).locator("[data-card-title]")).toHaveText(
    "rudder_port",
  );
}

/** The box of each shown element of `selector`, with a name for a message. */
const boxesOf = (page: Page, selector: string): Promise<Box[]> =>
  page.evaluate(
    (s) =>
      [...document.querySelectorAll<HTMLElement>(s)]
        .map((element) => {
          const r = element.getBoundingClientRect();
          const name =
            element.closest<HTMLElement>("[data-panel]")?.dataset.panel ??
            element.getAttribute("aria-label") ??
            element.tagName;
          return { name, x: r.left, y: r.top, w: r.width, h: r.height };
        })
        .filter((box) => box.w > 0 && box.h > 0),
    selector,
  );

const overlap = (a: Box, b: Box) =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** No two cards overlap, the bar of the view and the axes marker are over no card, and each
 *  of them is inside the window, under the ribbon and above the foot line. `names`: the cards
 *  that must show. */
async function expectPlaced(page: Page, names: string[]) {
  const cards = await boxesOf(page, "[data-card]");
  expect(cards.map((card) => card.name).sort()).toEqual([...names].sort());
  const [bar] = await boxesOf(page, 'nav[aria-label="view"]');
  expect(bar).toBeDefined();
  const [marker] = await boxesOf(page, ".axes-marker");
  expect(marker).toBeDefined();
  const all = [...cards, bar, { ...marker, name: "axes marker" }];
  for (let i = 0; i < all.length; i += 1)
    for (let j = i + 1; j < all.length; j += 1)
      expect(
        overlap(all[i], all[j]),
        `${all[i].name} and ${all[j].name} overlap`,
      ).toBe(false);
  const window = await page.evaluate(() => innerWidth);
  const top = (await ribbon(page).boundingBox())!;
  const bottom = (await foot(page).boundingBox())!;
  for (const box of all) {
    expect(box.x, `${box.name} left`).toBeGreaterThanOrEqual(0);
    expect(box.x + box.w, `${box.name} right`).toBeLessThanOrEqual(window);
    expect(box.y, `${box.name} top`).toBeGreaterThanOrEqual(top.y + top.height);
    expect(box.y + box.h, `${box.name} bottom`).toBeLessThanOrEqual(bottom.y);
  }
}

test("at 1280 x 800 with a part selected and the text open, no two cards overlap and each is between the ribbon and the foot line", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  await page.keyboard.press("F8");
  await expect(text(page).locator(".cm-selected-thing")).toHaveText("rudder");
  await expectPlaced(page, ["tree", "jobs", "selection", "text"]);
  // the header and the ribbon are solid bars at the top, the foot line at the bottom
  const size = await page.evaluate(() => [innerWidth, innerHeight]);
  const head = (await header(page).boundingBox())!;
  const tools = (await ribbon(page).boundingBox())!;
  const line = (await foot(page).boundingBox())!;
  expect([head.x, head.y, head.width, head.height]).toEqual([
    0,
    0,
    size[0],
    40,
  ]);
  expect([tools.x, tools.y, tools.width, tools.height]).toEqual([
    0,
    40,
    size[0],
    56,
  ]);
  expect([line.x, line.y + line.height, line.width, line.height]).toEqual([
    0,
    size[1],
    size[0],
    24,
  ]);
  // the foot line names the selected thing, its kind and its place in the text
  await expect(foot(page)).toContainText("rudder_port");
  await expect(foot(page)).toContainText(/aft\.yaml:\d+/);
  // the axes marker is at the foot right, at most 160 x 90 px
  const marker = (await page.locator(".axes-marker").boundingBox())!;
  expect(marker.width).toBeLessThanOrEqual(160);
  expect(marker.height).toBeLessThanOrEqual(90);
  expect(marker.y + marker.height).toBeLessThanOrEqual(line.y);
  // each letter and each word of the marker is inside it, as the browser draws them
  const words = await page.evaluate(() =>
    [...document.querySelectorAll(".axes-marker text")].map((element) => {
      const r = element.getBoundingClientRect();
      return { text: element.textContent, x: r.left, right: r.right };
    }),
  );
  expect(words.map((word) => word.text)).toEqual(
    expect.arrayContaining(["x forward", "y starboard", "z down"]),
  );
  for (const word of words) {
    expect(word.x, word.text!).toBeGreaterThanOrEqual(marker.x);
    expect(word.right, word.text!).toBeLessThanOrEqual(marker.x + marker.width);
  }
});

test("at 1100 x 700 with a part selected, no two cards overlap and each is between the ribbon and the foot line", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1100, height: 700 });
  await opened(page);
  await pickRudder(page);
  await expectPlaced(page, ["tree", "jobs", "selection"]);
  // the bar of the view has two rows in this narrow strip, and is as wide as its buttons
  const bar = (await page.locator('nav[aria-label="view"]').boundingBox())!;
  expect(bar.height).toBeGreaterThan(50);
  expect(bar.width).toBeLessThan(320);
  // with the text card too: it is narrower than the person chose, and still over no card
  await page.keyboard.press("F8");
  await expect(text(page).locator(".cm-selected-thing")).toHaveText("rudder");
  await expectPlaced(page, ["tree", "jobs", "selection", "text"]);
  const card = (await text(page).locator("[data-card]").boundingBox())!;
  expect(card.width).toBeGreaterThanOrEqual(280);
  expect(card.width).toBeLessThan(420);
});

test("a row with a label of 80 characters has a hover text with the full label", async ({
  page,
}) => {
  const label = "a_part_with_a_very_long_name_".repeat(3).slice(0, 80);
  expect(label).toHaveLength(80);
  const record = recorded().map(({ message, frames }) => {
    if (message.type !== "craft") return { message, frames };
    const long = {
      id: "parts/long",
      label,
      state: "good" as const,
      count: null,
      note: null,
      thing: null,
      icon: "foil",
      mark: null,
      inside: null,
      group: null,
      gate: null,
      children: [],
    };
    const tree = message.tree.map((section) => ({
      ...section,
      children: section.children.map((group) =>
        group.id === "parts"
          ? { ...group, children: [...group.children, long] }
          : group,
      ),
    }));
    return { message: { ...message, tree }, frames };
  });
  await opened(page, record);
  const row = tree(page).getByRole("treeitem", { name: label, exact: true });
  await expect(row).toHaveAttribute("title", label);
  // the row does not show the whole label: it is cut inside the card
  const cut = await row.evaluate((element) => {
    const words = element.querySelector<HTMLElement>(".label")!;
    return words.scrollWidth > words.clientWidth;
  });
  expect(cut).toBe(true);
});

test("the text card is closed at the open; F8 opens it at the line of the selected thing and closes it; Show text opens it again", async ({
  page,
}) => {
  await opened(page);
  await expect(text(page)).toHaveCount(0);
  await pickRudder(page);
  await expect(text(page)).toHaveCount(0); // a selection does not open it
  await page.keyboard.press("F8");
  await expect(text(page)).toBeVisible();
  const marked = text(page).locator(".cm-selected-thing");
  await expect(marked).toHaveText("rudder");
  await expect(marked).toBeInViewport();
  expect(await textOf(page)).toEqual({ file: "aft.yaml", line: 25 });
  // the switch of the ribbon says that the card is open
  const toggle = ribbon(page).getByRole("button", {
    name: "Text",
    exact: true,
  });
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("F8");
  await expect(text(page)).toHaveCount(0);
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  expect(await textOf(page)).toBe(null);
  const show = ribbon(page).getByRole("button", { name: "Show text" });
  await expect(show).toHaveAttribute("title", "Show text (F8)");
  await show.click();
  await expect(marked).toHaveText("rudder");
  await expect(marked).toBeInViewport();
  expect(await textOf(page)).toEqual({ file: "aft.yaml", line: 25 });
  // Show text always opens: a second click keeps the card
  await show.click();
  await expect(text(page)).toBeVisible();
  // the close button of the card closes it
  await text(page).getByRole("button", { name: "Close Text" }).click();
  await expect(text(page)).toHaveCount(0);
});

test("the crumb is the path of the selection; a click on its second item selects that group", async ({
  page,
}) => {
  await opened(page);
  await expect(header(page)).toContainText("cat"); // the name of the craft
  await expect(crumb(page)).toHaveCount(0); // nothing is selected
  await pickRudder(page);
  const steps = crumb(page).locator("[data-crumb]");
  await expect(steps).toHaveText(["Craft", "Parts", "aft", "rudder_port"]);
  await crumb(page).getByRole("button", { name: "Parts" }).click();
  await expect(steps).toHaveText(["Craft", "Parts"]);
  expect(await selectionOf(page)).toEqual({ things: [], from: "tree" });
  await expect(
    tree(page).getByRole("treeitem", { name: "Parts", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(panel(page).locator("[data-card-title]")).toHaveText("Parts");
  // the click on the crumb does not close the group
  await expect(
    tree(page).getByRole("treeitem", { name: "Parts", exact: true }),
  ).toHaveAttribute("aria-expanded", "true");
});

test("the close button of the panel card clears the selection, and the card is gone", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  await panel(page).getByRole("button", { name: "Close rudder_port" }).click();
  await expect(panel(page)).toHaveCount(0);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  await expect(crumb(page)).toHaveCount(0);
});

test("F9 hides each card, the ribbon and the foot line; the header stays; the view is idle after it", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  await page.keyboard.press("F8");
  await expect(text(page)).toBeVisible();
  await page.waitForTimeout(400); // the frames of the outline
  await page.keyboard.press("F9");
  await expect(page.locator("[data-card]:visible")).toHaveCount(0);
  await expect(ribbon(page)).toBeHidden();
  await expect(foot(page)).toBeHidden();
  await expect(page.getByRole("navigation", { name: "view" })).toBeHidden();
  await expect(page.locator(".axes-marker")).toBeHidden();
  await expect(header(page)).toBeVisible();
  await expect(crumb(page)).toContainText("rudder_port");
  // the free area is the window under the header
  const size = await page.evaluate(() => [innerWidth, innerHeight]);
  const free = await page.evaluate(() => (window as any).__studio.free);
  expect(free).toEqual({ x: 0, y: 40, w: size[0], h: size[1] - 40 });
  // no frame in 500 ms
  await page.waitForTimeout(200);
  const before = await framesOf(page);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before);
  // F9 again: the cards come back with their state
  await page.keyboard.press("F9");
  await expect(panel(page).locator("[data-card-title]")).toHaveText(
    "rudder_port",
  );
  await expect(text(page).locator(".cm-selected-thing")).toHaveText("rudder");
  await expect(ribbon(page)).toBeVisible();
  await expect(foot(page)).toBeVisible();
});

test("the job status card is small with one line; open, it lists the jobs, and Stop asks the server", async ({
  page,
}) => {
  const { open, send, reference, record, sent } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  const jobs = page.locator('[data-panel="jobs"]');
  const title = jobs.locator("[data-card-title]");
  await expect(title).toHaveText("Job status");
  await expect(title).toHaveAttribute("aria-expanded", "false");
  await expect(jobs).toContainText("no job");
  // the jobs of the open: one reads the reference, two wait
  send(0, reference);
  await expect(jobs).toContainText("3 jobs, 1 running");
  const row = jobs.locator("[data-job]", {
    hasText: "read the reference planform",
  });
  await expect(row).toBeHidden(); // the card is small: its title and its line only
  await title.click();
  await expect(jobs.locator("[data-job]")).toHaveCount(3);
  // the long names of the jobs do not make the card wider than the tree card above it
  const card = (await jobs.locator("[data-card]").boundingBox())!;
  const above = (await tree(page).locator("[data-card]").boundingBox())!;
  expect([card.x, card.width]).toEqual([above.x, above.width]);
  expect(above.y + above.height).toBeLessThanOrEqual(card.y);
  await expect(row).toContainText("running");
  await row.getByRole("button", { name: /^Stop/ }).click();
  await expect.poll(() => sent.at(-1)).toEqual({ type: "stop", job: 1 });
  // a failed job stays with its message until its button Clear; the line counts it
  const job = record.find((r) => r.message.type === "job")!.message;
  const failed = {
    ...job,
    state: "failed",
    message: "the file has no triangle",
  } as typeof job;
  record.push({ message: failed, frames: [] }); // `send` reads this list
  send(record.length - 1, record.length);
  await expect(row).toContainText("failed: the file has no triangle");
  await expect(jobs).toContainText("3 jobs, 0 running, 1 failed");
  await row.getByRole("button", { name: /^Clear/ }).click();
  await expect(jobs.locator("[data-job]")).toHaveCount(2);
  await expect(jobs).toContainText("2 jobs, 0 running");
});

test("a click on a gate row, a flap row and a value row selects through the key of the row", async ({
  page,
}) => {
  await opened(page);
  const steps = crumb(page).locator("[data-crumb]");
  const title = panel(page).locator("[data-card-title]");
  const row = (name: string) =>
    tree(page).getByRole("treeitem", { name, exact: true });
  // a gate below Mesh: the panel card has its name alone; the ribbon has Fit (the parts that
  // the gate checks) and the word GATE
  await row("Mesh").click();
  await expect(steps).toHaveText(["Craft", "Mesh"]);
  await row("ring_aspect").click();
  await expect(steps).toHaveText(["Craft", "Mesh", "ring_aspect"]);
  await expect(row("ring_aspect")).toHaveAttribute("aria-selected", "true");
  await expect(title).toHaveText("ring_aspect");
  await expect(foot(page)).toContainText("ring_aspect");
  await expect(ribbon(page).getByRole("button")).toHaveText(["Fit", "Text"]);
  await expect(ribbon(page).locator(".ribbon-kind")).toHaveText("GATE");
  expect(await selectionOf(page)).toEqual({ things: [], from: "tree" });
  // a flap below its foil: the foil is selected, the crumb ends with the flap, the panel
  // card has the name of the flap (the keys of the foil, with `flap of front_foil`)
  await row("front_foil").click();
  await row("front_flap_port").click();
  await expect(steps).toHaveText([
    "Craft",
    "Parts",
    "front_foil",
    "front_flap_port",
  ]);
  await expect(row("front_flap_port")).toHaveAttribute("aria-selected", "true");
  await expect(row("front_foil")).toHaveAttribute("aria-selected", "false");
  await expect(title).toHaveText("front_flap_port");
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "tree",
  });
  await expect(
    ribbon(page).getByRole("button", { name: "Isolate" }),
  ).toBeVisible();
  // a value below Values: the group with the place of the value inside it
  await row("Values").click();
  await row("beam_m").click();
  await expect(steps).toHaveText(["Craft", "Values", "beam_m"]);
  await expect(title).toHaveText("beam_m");
  expect(await selectionOf(page)).toEqual({ things: [], from: "tree" });
});

test("a wider tree card moves the panel card; a small card keeps its width; F9 keeps both", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  const card = tree(page).locator("[data-card]");
  const beside = panel(page).locator("[data-card]");
  expect((await card.boundingBox())!.width).toBe(260);
  expect((await beside.boundingBox())!.x).toBe(8 + 260 + 8);
  // the drag edge of the tree card with the keyboard: three steps of 16 px
  await tree(page).getByRole("separator").focus();
  for (let k = 0; k < 3; k += 1) await page.keyboard.press("ArrowRight");
  expect((await card.boundingBox())!.width).toBe(308);
  expect((await beside.boundingBox())!.x).toBe(8 + 308 + 8);
  await expectPlaced(page, ["tree", "jobs", "selection"]);
  // small: the title only, with the same width
  const title = tree(page).locator("[data-card-title]");
  await title.click();
  await expect(title).toHaveAttribute("aria-expanded", "false");
  const small = (await card.boundingBox())!;
  expect(small.width).toBe(308);
  expect(small.height).toBeLessThan(44);
  await expectPlaced(page, ["tree", "jobs", "selection"]);
  // F9 two times: the width and the small state stay
  await page.keyboard.press("F9");
  await expect(card).toBeHidden();
  await page.keyboard.press("F9");
  await expect(title).toHaveAttribute("aria-expanded", "false");
  expect((await card.boundingBox())!.width).toBe(308);
});

test("an open layers card goes at F9 and stays closed; a click on it does not reach the view", async ({
  page,
}) => {
  await opened(page);
  const button = page.getByRole("button", { name: /^Layers/ });
  const layers = page.locator('[data-panel="layers"]');
  await button.click();
  await expect(layers).toBeVisible();
  // the craft fitted under the open layers card: a click there stays on the card
  const box = (await layers.boundingBox())!;
  await page.evaluate((area) => (window as any).__studio.fitIn(area), {
    x: box.x,
    y: box.y,
    w: box.width,
    h: box.height,
  });
  await page.waitForTimeout(200);
  const foil = await page.evaluate(() =>
    (window as any).__studio.project("front_foil"),
  );
  expect(foil.x).toBeGreaterThan(box.x);
  expect(foil.x).toBeLessThan(box.x + box.width);
  const onCanvas = await page.evaluate(
    ({ x, y }) => document.elementFromPoint(x, y)?.tagName === "CANVAS",
    foil,
  );
  expect(onCanvas).toBe(false); // the card is over the part
  await page.mouse.click(foil.x, foil.y);
  expect(await selectionOf(page)).toEqual({ things: [], from: null });
  await expect(layers).toBeVisible(); // a click inside the card does not close it
  // F9: no layers card in the page
  await page.keyboard.press("F9");
  await expect(layers).toHaveCount(0);
  await expect(page.locator("[data-card]:visible")).toHaveCount(0);
  // F9 again: the cards are back, the layers card is closed
  await page.keyboard.press("F9");
  await expect(tree(page)).toBeVisible();
  await expect(button).toBeVisible();
  await page.waitForTimeout(300);
  await expect(layers).toHaveCount(0);
  await expect(button).toHaveAttribute("aria-expanded", "false");
});

/** A name of 80 wide characters (about 800 px of 13 px text). */
const LONG_THING = "WIDE_MMMM_WWWW_".repeat(6).slice(0, 80);
const LONG_PIECE = "PIECE_MMMM_WWWW".repeat(6).slice(0, 80);

/** The record with a made piece and a made thing in it, each with a name of 80 characters.
 *  The thing is a copy of the front foil. */
function withLongNames() {
  return withMovedReference().map(({ message, frames }) => {
    if (message.type !== "craft") return { message, frames };
    const node = {
      state: "good" as const,
      count: null,
      note: null,
      mark: null,
      inside: null,
      group: null,
      gate: null,
    };
    const piece = {
      ...node,
      id: "parts/long_piece",
      label: LONG_PIECE,
      thing: null,
      icon: "piece",
      children: [
        {
          ...node,
          id: "parts/long_piece/long_thing",
          label: LONG_THING,
          thing: LONG_THING,
          icon: "foil",
          children: [],
        },
      ],
    };
    const tree = message.tree.map((section) => ({
      ...section,
      children: section.children.map((group) =>
        group.id === "parts"
          ? { ...group, children: [...group.children, piece] }
          : group,
      ),
    }));
    const things = {
      ...message.things,
      [LONG_THING]: message.things.front_foil,
    };
    return { message: { ...message, tree, things }, frames };
  });
}

test("a name of 80 characters at 1100 x 700: the foot line and the crumb keep it readable", async ({
  page,
}) => {
  expect(LONG_THING).toHaveLength(80);
  expect(LONG_PIECE).toHaveLength(80);
  await page.setViewportSize({ width: 1100, height: 700 });
  await opened(page, withLongNames());
  const row = (name: string) =>
    tree(page).getByRole("treeitem", { name, exact: true });
  await row(LONG_PIECE).click(); // a piece: it opens and selects nothing
  await row(LONG_THING).click();
  expect(await selectionOf(page)).toEqual({
    things: [LONG_THING],
    from: "tree",
  });
  // the foot line: a hover text with the whole of the left side; the count of text errors
  // is inside the window, right of the name
  const subject = foot(page).locator("[data-subject]");
  await expect(subject).toHaveAttribute(
    "title",
    new RegExp(`^${LONG_THING} \\S+ cat\\.yaml:\\d+$`),
  );
  const errors = (await foot(page).locator("[data-errors]").boundingBox())!;
  const left = (await subject.boundingBox())!;
  expect(errors.x + errors.width).toBeLessThanOrEqual(1100);
  expect(left.x + left.width).toBeLessThanOrEqual(errors.x);
  // the name is cut with an ellipsis; its place in the text stays whole
  const cutOf = (selector: string) =>
    foot(page)
      .locator(selector)
      .evaluate((element) => ({
        cut: element.scrollWidth > element.clientWidth,
        ellipsis: getComputedStyle(element).textOverflow,
        width: element.clientWidth,
      }));
  expect(await cutOf(".foot-name")).toMatchObject({
    cut: true,
    ellipsis: "ellipsis",
  });
  expect((await cutOf(".foot-place")).cut).toBe(false);
  // the crumb: Craft and the piece are words, Parts is a link; each step has a hover text
  // with its whole label
  const steps = crumb(page).locator("[data-crumb]");
  await expect(steps).toHaveText(["Craft", "Parts", LONG_PIECE, LONG_THING]);
  await expect(steps.nth(0).getByRole("button")).toHaveCount(0);
  await expect(steps.nth(1).getByRole("button")).toHaveCount(1);
  await expect(steps.nth(2).getByRole("button")).toHaveCount(0);
  await expect(steps.nth(3).getByRole("button")).toHaveCount(0);
  await expect(steps.nth(0).locator("[title]")).toHaveAttribute(
    "title",
    "Craft",
  );
  await expect(steps.nth(1).locator("[title]")).toHaveAttribute(
    "title",
    "Select Parts",
  );
  await expect(steps.nth(2).locator("[title]")).toHaveAttribute(
    "title",
    LONG_PIECE,
  );
  await expect(steps.nth(3).locator("[title]")).toHaveAttribute(
    "title",
    LONG_THING,
  );
  // the selected step stays readable: the steps before it take the ellipsis first
  const widths = await steps.evaluateAll((items) =>
    items.map((item) => {
      const words = item.querySelector<HTMLElement>("[title]")!;
      const box = words.getBoundingClientRect();
      // the width of the whole text, also of the part that an ellipsis hides
      const range = document.createRange();
      range.selectNodeContents(words);
      const text = range.getBoundingClientRect().width;
      return {
        width: box.width,
        left: box.left,
        right: box.right,
        cut: text > box.width + 0.05,
        ellipsis: getComputedStyle(words).textOverflow,
      };
    }),
  );
  expect(widths[3].width).toBeGreaterThan(0);
  expect(widths[3].cut).toBe(false);
  expect(widths[3].right).toBeLessThanOrEqual(1100);
  // the long piece before it is cut to no less than a few letters; a short step is whole
  expect(widths[2]).toMatchObject({ cut: true, ellipsis: "ellipsis" });
  expect(widths[2].width).toBeGreaterThanOrEqual(50);
  expect(widths[0].cut).toBe(false);
  expect(widths[1].cut).toBe(false);
  // the words of a step are not over the words of the next step (a step narrower than its
  // words put them over the selected name)
  for (let k = 0; k + 1 < widths.length; k += 1)
    expect(widths[k].right).toBeLessThanOrEqual(widths[k + 1].left);
});

test("a 3-D view that did not start: the foot line cuts the reason, and the count of text errors stays in the window", async ({
  page,
}) => {
  // no WebGL context in this page: the view does not start
  await page.addInitScript(() => {
    const real = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (
      this: HTMLCanvasElement,
      kind: string,
      ...rest: unknown[]
    ) {
      if (kind.startsWith("webgl") || kind === "webgpu") return null;
      return (real as any).call(this, kind, ...rest);
    } as typeof real;
  });
  await page.setViewportSize({ width: 1100, height: 700 });
  const { open, send, end } = await replay(page, withLongNames());
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  // the reason is a line of the header (it stays after F9) and the hover text of the foot
  const backend = foot(page).locator("[data-backend]");
  await expect(backend).toHaveAttribute(
    "title",
    /^The 3-D view did not start: /,
  );
  const reason = (await backend.getAttribute("title"))!;
  await expect(header(page).getByRole("status")).toContainText(reason);
  const row = (name: string) =>
    tree(page).getByRole("treeitem", { name, exact: true });
  await row(LONG_PIECE).click();
  await row(LONG_THING).click();
  await expect(foot(page).locator("[data-subject]")).toHaveAttribute(
    "title",
    new RegExp(`^${LONG_THING} `),
  );
  const errors = (await foot(page).locator("[data-errors]").boundingBox())!;
  expect(errors.x + errors.width).toBeLessThanOrEqual(1100);
  const link = (await foot(page).locator("[data-link]").boundingBox())!;
  const name = (await foot(page).locator(".foot-name").boundingBox())!;
  expect(name.width).toBeGreaterThan(40); // the name keeps a part of the line
  expect(name.x + name.width).toBeLessThanOrEqual(link.x);
  await expect(backend).toHaveCSS("text-overflow", "ellipsis");
});

test("at the least width of the tree card, the title of the job status card is whole and its line takes the ellipsis", async ({
  page,
}) => {
  const { open, send, reference, record } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, reference);
  const job = record.find((r) => r.message.type === "job")!.message;
  const failed = {
    ...job,
    state: "failed",
    message: "the file has no triangle",
  } as typeof job;
  record.push({ message: failed, frames: [] }); // `send` reads this list
  send(record.length - 1, record.length);
  const jobs = page.locator('[data-panel="jobs"]');
  await expect(jobs).toContainText("3 jobs, 0 running, 1 failed");
  // the drag edge of the tree card with the keyboard, to its least width
  await tree(page).getByRole("separator").focus();
  for (let k = 0; k < 4; k += 1) await page.keyboard.press("ArrowLeft");
  const card = (await jobs.locator("[data-card]").boundingBox())!;
  expect(card.width).toBe(220);
  const title = await jobs
    .locator("[data-card-title] .name")
    .evaluate((element) => ({
      text: element.textContent,
      whole: element.scrollWidth <= element.clientWidth,
    }));
  expect(title).toEqual({ text: "Job status", whole: true });
  const line = jobs.locator("[data-card-line]");
  await expect(line).toHaveAttribute("title", "3 jobs, 0 running, 1 failed");
  await expect(line).toHaveCSS("text-overflow", "ellipsis");
  const at = (await line.boundingBox())!;
  expect(at.x + at.width).toBeLessThanOrEqual(card.x + card.width);
});

test("with a part selected and the layers card open, a click on the empty view closes the card and does nothing else: the part stays selected", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);
  await page.getByRole("button", { name: /^Layers/ }).click();
  const layers = page.locator('[data-panel="layers"]');
  await expect(layers).toBeVisible();
  // empty space: a corner of the free area, away from the craft
  const free = await page.evaluate(() => (window as any).__studio.free);
  const empty = { x: free.x + free.w - 30, y: free.y + free.h - 30 };
  expect(
    await page.evaluate(
      ({ x, y }) => document.elementFromPoint(x, y)?.tagName === "CANVAS",
      empty,
    ),
  ).toBe(true);
  await page.mouse.click(empty.x, empty.y);
  await expect(layers).toHaveCount(0);
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "tree",
  });
  await expect(panel(page).locator("[data-card-title]")).toHaveText(
    "rudder_port",
  );
  // with the card closed, the same click clears the selection again
  await page.mouse.click(empty.x, empty.y);
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: [], from: null });
});
