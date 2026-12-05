// The shell of the page (design 6 of the page redesign) on the record of the MiniPOC (replayed
// on a routed websocket): the header with the crumb, the ribbon, the cards over the view, the
// foot line, and the key F9.
import { expect, test, type Page } from "@playwright/test";
import type { TreeNode } from "../src/lib/link/protocol.ts";
import { madeSolve } from "../src/lib/testing/made.ts";
import { recorded, recordedStep } from "../src/lib/testing/record.ts";
import { framesOf, replay, settles, withReferences } from "./replay.ts";

type Box = { name: string; x: number; y: number; w: number; h: number };

/** Open the page and replay `record`; wait for the parts and the frames of the first view. */
async function opened(page: Page, record = withReferences()) {
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 9);
  await page.waitForTimeout(300);
}

const tree = (page: Page) => page.locator('[data-panel="tree"]');
const panel = (page: Page) => page.locator('[data-panel="selection"]');
const header = (page: Page) => page.locator('[data-area="header"]');
const ribbon = (page: Page) => page.locator('[data-area="ribbon"]');
const foot = (page: Page) => page.locator('[data-area="foot"]');
const crumb = (page: Page) =>
  header(page).getByRole("navigation", { name: "Path of the selection" });
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);

/** Select the port rudder in the tree (the group Struts is closed at the open). */
async function pickRudder(page: Page) {
  await tree(page)
    .getByRole("treeitem", { name: "Struts", exact: true })
    .click();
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

/** No two cards overlap, the bar of the view and the area of the view cube and the body axes
 *  are over no card, and each of them is inside the window, under the ribbon and above the foot
 *  line. `names`: the cards that must show. */
async function expectPlaced(page: Page, names: string[]) {
  const cards = await boxesOf(page, "[data-card]");
  expect(cards.map((card) => card.name).sort()).toEqual([...names].sort());
  const [bar] = await boxesOf(page, 'nav[aria-label="view"]');
  expect(bar).toBeDefined();
  // the cube places its area at the next animation frame after a change of the cards
  const areaBox = async () => (await boxesOf(page, "[data-cube-area]"))[0];
  await expect
    .poll(async () => {
      const box = await areaBox();
      const rect = await page.evaluate(() =>
        (window as any).__studio.cube.rect(),
      );
      return (
        box !== undefined &&
        [box.x - rect.x, box.y - rect.y, box.w - rect.w, box.h - rect.h].every(
          (d) => Math.abs(d) < 1,
        )
      );
    })
    .toBe(true);
  const area = (await areaBox())!;
  const all = [...cards, bar, { ...area, name: "view cube and axes" }];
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

/** The record with a made row in Foils whose label has 80 characters. */
function withLongRow(label: string) {
  return withReferences().map(({ message, frames }) => {
    if (message.type !== "tree") return { message, frames };
    const long: TreeNode = {
      id: "foils/long",
      label,
      state: "good",
      count: null,
      note: null,
      thing: null,
      icon: "foil",
      mark: null,
      inside: null,
      group: null,
      gate: null,
      built: false,
      shows: null,
      children: [],
    };
    const nodes = message.nodes.map((section) => ({
      ...section,
      children: section.children.map((group) =>
        group.id === "foils"
          ? { ...group, children: [...group.children, long] }
          : group,
      ),
    }));
    return { message: { ...message, nodes }, frames };
  });
}

test("at 1280 x 800 with a part selected: no two cards overlap and each is between the ribbon and the foot line; the layers card and a click on the empty view; the crumb; the close button of the panel card; F9; a wider and a small tree card", async ({
  page,
}) => {
  await opened(page);
  await pickRudder(page);

  await test.step("no two cards overlap and each is between the ribbon and the foot line", async () => {
    await expectPlaced(page, ["tree", "jobs", "selection", "params"]);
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
    // the foot line names the selected thing and its kind
    await expect(foot(page)).toContainText("rudder_port");
  });

  await test.step("with a part selected and the layers card open, a click on the empty view closes the card and does nothing else: the part stays selected", async () => {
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

  await test.step("the crumb is the path of the selection; a click on its second item selects that group", async () => {
    await expect(header(page)).toContainText("minipoc"); // the name of the craft
    await expect(crumb(page)).toHaveCount(0); // nothing is selected
    await tree(page)
      .getByRole("treeitem", { name: /^rudder_port/ })
      .click();
    const steps = crumb(page).locator("[data-crumb]");
    await expect(steps).toHaveText(["Craft", "Struts", "rudder_port"]);
    await crumb(page).getByRole("button", { name: "Struts" }).click();
    await expect(steps).toHaveText(["Craft", "Struts"]);
    expect(await selectionOf(page)).toEqual({ things: [], from: "tree" });
    await expect(
      tree(page).getByRole("treeitem", { name: "Struts", exact: true }),
    ).toHaveAttribute("aria-selected", "true");
    await expect(panel(page).locator("[data-card-title]")).toHaveText("Struts");
    // the click on the crumb does not close the group
    await expect(
      tree(page).getByRole("treeitem", { name: "Struts", exact: true }),
    ).toHaveAttribute("aria-expanded", "true");
  });

  await test.step("the close button of the panel card clears the selection, and the card is gone", async () => {
    await tree(page)
      .getByRole("treeitem", { name: /^rudder_port/ })
      .click();
    await panel(page)
      .getByRole("button", { name: "Close rudder_port" })
      .click();
    await expect(panel(page)).toHaveCount(0);
    expect(await selectionOf(page)).toEqual({ things: [], from: null });
    await expect(crumb(page)).toHaveCount(0);
  });

  await test.step("F9 hides each card, the ribbon and the foot line; the header stays; the view is idle after it", async () => {
    await tree(page)
      .getByRole("treeitem", { name: /^rudder_port/ })
      .click();
    await expect(panel(page).locator("[data-card-title]")).toHaveText(
      "rudder_port",
    );
    // the ended jobs leave the job status card 5 s after their end (a change of a card, which
    // places the view cube and draws one frame): wait for it
    await expect(page.locator('[data-panel="jobs"]')).toContainText("no job", {
      timeout: 10_000,
    });
    await page.waitForTimeout(400); // the frames of the outline
    await page.keyboard.press("F9");
    await expect(page.locator("[data-card]:visible")).toHaveCount(0);
    await expect(ribbon(page)).toBeHidden();
    await expect(foot(page)).toBeHidden();
    await expect(page.getByRole("navigation", { name: "view" })).toBeHidden();
    await expect(page.locator("[data-cube-area]")).toBeHidden();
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
    await expect(ribbon(page)).toBeVisible();
    await expect(foot(page)).toBeVisible();
  });

  await test.step("a wider tree card moves the panel card; a small card keeps its width; F9 keeps both", async () => {
    const card = tree(page).locator("[data-card]");
    const beside = panel(page).locator("[data-card]");
    expect((await card.boundingBox())!.width).toBe(260);
    expect((await beside.boundingBox())!.x).toBe(8 + 260 + 8);
    // the drag edge of the tree card with the keyboard: three steps of 16 px
    await tree(page).getByRole("separator").focus();
    for (let k = 0; k < 3; k += 1) await page.keyboard.press("ArrowRight");
    expect((await card.boundingBox())!.width).toBe(308);
    expect((await beside.boundingBox())!.x).toBe(8 + 308 + 8);
    await expectPlaced(page, ["tree", "jobs", "selection", "params"]);
    // small: the title only, with the same width
    const title = tree(page).locator("[data-card-title]");
    await title.click();
    await expect(title).toHaveAttribute("aria-expanded", "false");
    const small = (await card.boundingBox())!;
    expect(small.width).toBe(308);
    expect(small.height).toBeLessThan(44);
    await expectPlaced(page, ["tree", "jobs", "selection", "params"]);
    // F9 two times: the width and the small state stay
    await page.keyboard.press("F9");
    await expect(card).toBeHidden();
    await page.keyboard.press("F9");
    await expect(title).toHaveAttribute("aria-expanded", "false");
    expect((await card.boundingBox())!.width).toBe(308);
  });
});

/** A name of 80 wide characters (about 800 px of 13 px text). */
const LONG_THING = "WIDE_MMMM_WWWW_".repeat(6).slice(0, 80);
const LONG_PIECE = "PIECE_MMMM_WWWW".repeat(6).slice(0, 80);

/** The record with a made row that selects nothing and a made thing in it, each with a name of
 *  80 characters. The thing is a copy of the front foil. */
function withLongNames() {
  return withReferences().map(({ message, frames }) => {
    if (message.type === "craft") {
      const things = {
        ...message.things,
        [LONG_THING]: message.things.front_foil,
      };
      return { message: { ...message, things }, frames };
    }
    if (message.type !== "tree") return { message, frames };
    const node = {
      state: "good" as const,
      count: null,
      note: null,
      mark: null,
      inside: null,
      group: null,
      gate: null,
      built: false,
      shows: null,
    };
    const piece: TreeNode = {
      ...node,
      id: "foils/long_piece",
      label: LONG_PIECE,
      thing: null,
      icon: "group",
      children: [
        {
          ...node,
          id: "foils/long_piece/long_thing",
          label: LONG_THING,
          thing: LONG_THING,
          icon: "foil",
          children: [],
        },
      ],
    };
    // the drag tables good, as with a store folder that keeps each one: the chip can be quiet
    const nodes = message.nodes.map((section) => ({
      ...section,
      children: section.children.map((group) =>
        group.id === "foils"
          ? { ...group, children: [...group.children, piece] }
          : group.id === "tables"
            ? { ...group, state: "good" as const, mark: null, note: null }
            : group,
      ),
    }));
    return { message: { ...message, nodes }, frames };
  });
}

// with its solve the chip is the quiet tick and the crumb has the room of the bounds of this
// case (with no solve the chip says checking: a button that takes more room)
test("at 1100 x 700: a name of 80 characters, the foot line and the crumb keep it readable; with a part selected no two cards overlap and each is between the ribbon and the foot line", async ({
  page,
}) => {
  expect(LONG_THING).toHaveLength(80);
  expect(LONG_PIECE).toHaveLength(80);
  await page.setViewportSize({ width: 1100, height: 700 });
  await opened(page, [
    ...withLongNames(),
    { message: madeSolve([]), frames: [] },
  ]);
  await expect(header(page).locator("[data-state-chip]")).toHaveText(
    "all good",
  );
  const row = (name: string) =>
    tree(page).getByRole("treeitem", { name, exact: true });
  await row(LONG_PIECE).click(); // a row with no key: it opens and selects nothing
  await row(LONG_THING).click();
  expect(await selectionOf(page)).toEqual({
    things: [LONG_THING],
    from: "tree",
  });
  // the foot line: a hover text with the whole of the left side; the count of file errors
  // is inside the window, right of the name
  const subject = foot(page).locator("[data-subject]");
  await expect(subject).toHaveAttribute(
    "title",
    new RegExp(`^${LONG_THING} \\S+$`),
  );
  const errors = (await foot(page).locator("[data-errors]").boundingBox())!;
  const left = (await subject.boundingBox())!;
  expect(errors.x + errors.width).toBeLessThanOrEqual(1100);
  expect(left.x + left.width).toBeLessThanOrEqual(errors.x);
  // the name is cut with an ellipsis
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
  // the crumb: Craft and the row with no key are words, Foils is a link; each step has a
  // hover text with its whole label
  const steps = crumb(page).locator("[data-crumb]");
  await expect(steps).toHaveText(["Craft", "Foils", LONG_PIECE, LONG_THING]);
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
    "Select Foils",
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
  // the selected step may be cut only after each step before it gave all that it can: the
  // long row is then at its least width, 4em = 52 px at the font size of 13 px (52.5 with
  // the rounding of the layout)
  expect(widths[3].width).toBeGreaterThanOrEqual(735);
  if (widths[3].cut) expect(widths[2].width).toBeLessThanOrEqual(52.5);
  expect(widths[3].right).toBeLessThanOrEqual(1100);
  // the long row before it is cut to no less than a few letters; a short step is whole
  expect(widths[2]).toMatchObject({ cut: true, ellipsis: "ellipsis" });
  expect(widths[2].width).toBeGreaterThanOrEqual(50);
  expect(widths[0].cut).toBe(false);
  expect(widths[1].cut).toBe(false);
  // the words of a step are not over the words of the next step (a step narrower than its
  // words put them over the selected name)
  for (let k = 0; k + 1 < widths.length; k += 1)
    expect(widths[k].right).toBeLessThanOrEqual(widths[k + 1].left);

  await test.step("at 1100 x 700 with a part selected, no two cards overlap and each is between the ribbon and the foot line", async () => {
    await pickRudder(page);
    await expectPlaced(page, ["tree", "jobs", "selection", "params"]);
    // the bar of the view has two rows in this narrow strip, and is as wide as its buttons
    const bar = (await page.locator('nav[aria-label="view"]').boundingBox())!;
    expect(bar.height).toBeGreaterThan(50);
    expect(bar.width).toBeLessThan(320);
    // the strip is narrower than the camera control with its full words: it shows the short
    // words, and the full words stay its accessible name and its hover text
    await expectBarOnNoCard(page);
    await expectCameraWords(page, ["Persp", "Ortho"]);
  });

  await test.step("at 1280 x 800 with a part selected, the camera control shows the full words", async () => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await expectPlaced(page, ["tree", "jobs", "selection", "params"]);
    await expectBarOnNoCard(page);
    await expectCameraWords(page, ["Perspective", "Orthographic"]);
  });
});

/** Each control of the bar of the view lies inside the bar, and the bar and its controls lie
 *  on no card (0.5 px tolerance). */
async function expectBarOnNoCard(page: Page) {
  const [bar] = await boxesOf(page, 'nav[aria-label="view"]');
  const controls = await boxesOf(page, 'nav[aria-label="view"] button');
  // Fit, the five views, the two options of the camera and Layers
  expect(controls).toHaveLength(9);
  for (const control of controls) {
    const where = `${control.name} (${control.x}, ${control.w})`;
    expect(control.x, `${where} left`).toBeGreaterThanOrEqual(bar.x - 0.5);
    expect(control.x + control.w, `${where} right`).toBeLessThanOrEqual(
      bar.x + bar.w + 0.5,
    );
    expect(control.y, `${where} top`).toBeGreaterThanOrEqual(bar.y - 0.5);
    expect(control.y + control.h, `${where} bottom`).toBeLessThanOrEqual(
      bar.y + bar.h + 0.5,
    );
  }
  const into = (a: Box, b: Box) =>
    Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > 0.5 &&
    Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > 0.5;
  for (const card of await boxesOf(page, "[data-card]"))
    for (const box of [bar, ...controls])
      expect(into(box, card), `${box.name} lies on ${card.name}`).toBe(false);
}

/** The camera control shows `words`; its accessible names and hover texts are the full
 *  words. */
async function expectCameraWords(page: Page, words: string[]) {
  const camera = page
    .locator('nav[aria-label="view"]')
    .getByRole("group", { name: "camera" });
  const full = ["Perspective", "Orthographic"];
  for (let k = 0; k < full.length; k += 1) {
    const option = camera.getByRole("radio", { name: full[k], exact: true });
    await expect(option).toHaveText(words[k], { useInnerText: true });
    await expect(option).toHaveAttribute("title", full[k]);
  }
}

test("a 3-D view that did not start: the foot line cuts the reason, and the count of file errors stays in the window", async ({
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

test("the job status card is small with one line; open, it lists the jobs, and Stop asks the server; a failed job stays until Clear; at the least width of the tree card, its title is whole and its line takes the ellipsis", async ({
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
  // the jobs after the open: each reads a reference
  send(0, reference);
  await expect(jobs).toContainText("2 jobs, 2 running");
  const row = jobs.locator("[data-job]", {
    hasText: "reference minipoc_surfaces_and_points",
  });
  await expect(row).toBeHidden(); // the card is small: its title and its line only
  await title.click();
  await expect(jobs.locator("[data-job]")).toHaveCount(2);
  // the long names of the jobs do not make the card wider than the tree card above it
  const card = (await jobs.locator("[data-card]").boundingBox())!;
  const above = (await tree(page).locator("[data-card]").boundingBox())!;
  expect([card.x, card.width]).toEqual([above.x, above.width]);
  expect(above.y + above.height).toBeLessThanOrEqual(card.y);
  await expect(row).toContainText("running");
  await row.getByRole("button", { name: /^Stop/ }).click();
  await expect.poll(() => sent.at(-1)).toEqual({ type: "stop", job: 1001 });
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
  await expect(jobs).toContainText("2 jobs, 1 running, 1 failed");

  await test.step("at the least width of the tree card, the title of the small job status card is whole and its line takes the ellipsis", async () => {
    await title.click();
    await expect(title).toHaveAttribute("aria-expanded", "false");
    // the drag edge of the tree card with the keyboard, to its least width
    await tree(page).getByRole("separator").focus();
    for (let k = 0; k < 4; k += 1) await page.keyboard.press("ArrowLeft");
    const small = (await jobs.locator("[data-card]").boundingBox())!;
    expect(small.width).toBe(220);
    const words = await jobs
      .locator("[data-card-title] .name")
      .evaluate((element) => ({
        text: element.textContent,
        whole: element.scrollWidth <= element.clientWidth,
      }));
    expect(words).toEqual({ text: "Job status", whole: true });
    const line = jobs.locator("[data-card-line]");
    await expect(line).toHaveAttribute("title", "2 jobs, 1 running, 1 failed");
    await expect(line).toHaveCSS("text-overflow", "ellipsis");
    const at = (await line.boundingBox())!;
    expect(at.x + at.width).toBeLessThanOrEqual(small.x + small.width);
  });

  await test.step("Clear takes the failed job away", async () => {
    await title.click();
    await row.getByRole("button", { name: /^Clear/ }).click();
    await expect(jobs.locator("[data-job]")).toHaveCount(1);
    await expect(jobs).toContainText("1 job, 1 running");
  });
});

/** The steps of the grid (1, 2, 5 times a power of ten) and their words in the foot line: a
 *  table of the test, not a call of the page code. */
const GRID_STEPS: [number, string][] = [
  [0.001, "grid 1 mm"],
  [0.002, "grid 2 mm"],
  [0.005, "grid 5 mm"],
  [0.01, "grid 0.01 m"],
  [0.02, "grid 0.02 m"],
  [0.05, "grid 0.05 m"],
  [0.1, "grid 0.1 m"],
  [0.2, "grid 0.2 m"],
  [0.5, "grid 0.5 m"],
  [1, "grid 1 m"],
  [2, "grid 2 m"],
  [5, "grid 5 m"],
];

/** The words of the step of a craft of `size_m`: the step nearest (in log) to a twentieth of
 *  the size. */
function gridWordsOf(size_m: number): string {
  const off = ([step]: [number, string]) =>
    Math.abs(Math.log(step) - Math.log(size_m / 20));
  return [...GRID_STEPS].sort((a, b) => off(a) - off(b))[0][1];
}

const gridItem = (page: Page) => foot(page).locator("[data-grid]");

test("a row with a label of 80 characters has a hover text with the full label; an open layers card goes at F9 and stays closed, and a click on it does not reach the view; the foot line gives the step of the grid, and the switch Grid and axes takes it away with one frame; a click on a flap row selects the flap", async ({
  page,
}) => {
  const label = "a_part_with_a_very_long_name_".repeat(3).slice(0, 80);
  expect(label).toHaveLength(80);
  await opened(page, withLongRow(label));

  await test.step("a row with a label of 80 characters has a hover text with the full label", async () => {
    const row = tree(page).getByRole("treeitem", { name: label, exact: true });
    await expect(row).toHaveAttribute("title", label);
    // the row does not show the whole label: it is cut inside the card
    const cut = await row.evaluate((element) => {
      const words = element.querySelector<HTMLElement>(".label")!;
      return words.scrollWidth > words.clientWidth;
    });
    expect(cut).toBe(true);
  });

  await test.step("an open layers card goes at F9 and stays closed; a click on it does not reach the view", async () => {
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

  await test.step("the foot line gives the step of the grid at the left of the state of the link; the switch Grid and axes takes it away with one frame, and on again gives it back", async () => {
    const grid = await page.evaluate(() => (window as any).__studio.grid);
    expect(grid.size_m).toBeCloseTo(1.777069, 6); // the largest side of the lofts of the MiniPOC
    const words = gridWordsOf(grid.size_m);
    expect(words).toBe("grid 0.1 m");
    await expect(gridItem(page)).toHaveText(words);
    // at the left of the state of the link, in the same row; 13 px and the colour of the
    // other texts of the foot line
    const item = (await gridItem(page).boundingBox())!;
    const link = (await foot(page).locator("[data-link]").boundingBox())!;
    expect(item.x + item.width).toBeLessThan(link.x);
    expect(
      Math.abs(item.y + item.height / 2 - (link.y + link.height / 2)),
    ).toBeLessThan(1);
    const style = (selector: string) =>
      foot(page)
        .locator(selector)
        .evaluate((e) => {
          const s = getComputedStyle(e);
          return { size: s.fontSize, colour: s.color };
        });
    expect(await style("[data-grid]")).toEqual(await style("[data-link]"));
    expect((await style("[data-grid]")).size).toBe("13px");
    // the switch of the layers card
    await page.getByRole("button", { name: /^Layers/ }).click();
    const on = page.getByRole("switch", { name: "Grid and axes" });
    await expect(on).toBeChecked();
    await page.waitForTimeout(300);
    let before = await framesOf(page);
    await on.click();
    await expect(on).not.toBeChecked();
    await expect(gridItem(page)).toHaveCount(0);
    await settles(page, before);
    expect(await framesOf(page)).toBe(before + 1); // one frame
    before = await framesOf(page);
    await on.click();
    await expect(gridItem(page)).toHaveText(words);
    await settles(page, before);
    expect(await framesOf(page)).toBe(before + 1);
    await page.keyboard.press("Escape"); // the layers card closes
    await expect(page.locator('[data-panel="layers"]')).toHaveCount(0);
  });

  await test.step("a click on a flap row selects the flap: the crumb ends with the flap, the panel card has its name and its values", async () => {
    const steps = crumb(page).locator("[data-crumb]");
    const title = panel(page).locator("[data-card-title]");
    const row = (name: string) =>
      tree(page).getByRole("treeitem", { name, exact: true });
    await row("front_foil").click();
    await row("flap_port").click();
    await expect(steps).toHaveText([
      "Craft",
      "Foils",
      "front_foil",
      "flap_port",
    ]);
    await expect(row("flap_port")).toHaveAttribute("aria-selected", "true");
    await expect(row("front_foil")).toHaveAttribute("aria-selected", "false");
    await expect(title).toHaveText("flap_port");
    await expect(panel(page).locator('[data-row="foil"]')).toContainText(
      "front_foil",
    );
    expect(await selectionOf(page)).toEqual({
      things: ["flaps.flap_port"],
      from: "tree",
    });
    await expect(ribbon(page).locator(".ribbon-kind")).toHaveText("FLAP");
  });
});

test("a craft file that does not load at the open: the band, the grid of 0.1 m, and the page has no error", async ({
  page,
}) => {
  const faults: string[] = [];
  page.on("pageerror", (error) => faults.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") faults.push(message.text());
  });
  // the session, then the failed load of the small record: no craft, no scene
  const failed = [
    ...recorded("small", 1).slice(0, 1),
    ...recordedStep("small", 3),
  ];
  const { open, send } = await replay(page, failed);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, failed.length);
  await expect(header(page).getByRole("status")).toContainText(
    "small.py has 1 error",
  );
  await expect(foot(page).locator("[data-errors]")).toContainText(
    "1 file error",
  );
  await expect(gridItem(page)).toHaveText("grid 0.1 m");
  const grid = await page.evaluate(() => (window as any).__studio.grid);
  // no size; the lines of a craft of 2 m: 120 steps of 0.1 m on each side
  expect(grid).toMatchObject({
    size_m: null,
    step_m: 0.1,
    lines: 2 * (2 * 120 + 1),
  });
  await page.waitForTimeout(500);
  expect(faults).toEqual([]);
});
