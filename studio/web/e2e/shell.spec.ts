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

/** No two cards overlap, the bar of the view is over no card, and each of them is inside the
 *  window, under the ribbon and above the foot line. `names`: the cards that must show. */
async function expectPlaced(page: Page, names: string[]) {
  const cards = await boxesOf(page, "[data-card]");
  expect(cards.map((card) => card.name).sort()).toEqual([...names].sort());
  const [bar] = await boxesOf(page, 'nav[aria-label="view"]');
  expect(bar).toBeDefined();
  const all = [...cards, bar];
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
  await expect(jobs).toContainText("3 jobs, 1 runs");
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
  await expect(jobs).toContainText("3 jobs, 0 runs, 1 failed");
  await row.getByRole("button", { name: /^Clear/ }).click();
  await expect(jobs.locator("[data-job]")).toHaveCount(2);
  await expect(jobs).toContainText("2 jobs, 0 runs");
});

test("a click on a gate row, a flap row and a value row selects through the key of the row", async ({
  page,
}) => {
  await opened(page);
  const steps = crumb(page).locator("[data-crumb]");
  const title = panel(page).locator("[data-card-title]");
  const row = (name: string) =>
    tree(page).getByRole("treeitem", { name, exact: true });
  // a gate below Mesh: the panel card has its name alone; the ribbon has no tool for it
  await row("Mesh").click();
  await expect(steps).toHaveText(["Craft", "Mesh"]);
  await row("ring_aspect").click();
  await expect(steps).toHaveText(["Craft", "Mesh", "ring_aspect"]);
  await expect(row("ring_aspect")).toHaveAttribute("aria-selected", "true");
  await expect(title).toHaveText("ring_aspect");
  await expect(foot(page)).toContainText("ring_aspect");
  await expect(ribbon(page).getByRole("button")).toHaveText(["Text"]);
  expect(await selectionOf(page)).toEqual({ things: [], from: "tree" });
  // a flap below its foil: the foil is selected, the crumb ends with the flap, the panel
  // card is the card of the foil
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
  await expect(title).toHaveText("front_foil");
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
