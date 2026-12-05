// The code card on the record of the small craft (replayed on a routed websocket): the card is
// wide, under the view, and the view fits the craft above it; a click on a thing in the tree
// marks the lines of its call; the cursor on a line selects the things of that line or of the
// call around it, also with the keys of the keyboard, and the text cannot be changed; a failed
// load opens the card on the line of the error with its words below it, the marks of the things
// go and the selection stays. The card is closed at the open of the page: the first test opens
// it with its key.
import { expect, test, type Page } from "@playwright/test";
import type {
  CodeMessage,
  ErrorMessage,
  ParamsMessage,
  PictureMessage,
} from "../src/lib/link/protocol.ts";
import {
  recorded,
  recordedOf,
  type Recorded,
} from "../src/lib/testing/record.ts";
import { replay } from "./replay.ts";

test.use({ viewport: { width: 1600, height: 1000 } });

/** The gap between the cards, CSS pixels (shell.ts `GAP`). */
const GAP = 8;

const card = (page: Page) => page.locator('[data-panel="code"]');
const marked = (page: Page) => card(page).locator(".cm-selected-thing");
const tree = (page: Page) => page.locator('[data-panel="tree"]');
const header = (page: Page) => page.locator('[data-area="header"]');
const panel = (page: Page) => page.locator('[data-panel="selection"]');
const foot = (page: Page) => page.locator('[data-area="foot"]');
/** The box of the card (the block Card in the code card). */
const box = async (page: Page, panelName: string) =>
  (await page
    .locator(`[data-panel="${panelName}"] [data-card]`)
    .boundingBox())!;
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
/** The line of the text whose words start with `start`. */
const lineOf = (page: Page, start: string) =>
  card(page).locator(".cm-line", { hasText: new RegExp(`^\\s*${start}`) });
/** Press `key`, then the selection (the page selects at the update of the editor). */
async function pressed(page: Page, key: string) {
  await page.keyboard.press(key);
  await page.evaluate(() => new Promise(requestAnimationFrame));
  return selectionOf(page);
}
/** The lowest bottom of the boxes of the parts of the small craft on the screen, CSS pixels. */
const craftBottom = (page: Page) =>
  page.evaluate(() =>
    Math.max(
      ...["wing", "strut", "stay", "pod"].map((name) => {
        const r = (window as any).__studio.screenBox(name);
        return r.y + r.h;
      }),
    ),
  );
/** The signs of the gutter of the kind `sign` that show (not the hidden spacer). */
const signs = (page: Page, sign: string) =>
  card(page).locator(
    `.cm-gutterElement.${sign}:not([style*="visibility: hidden"])`,
  );

test("the code card on the story of the small craft: a click in the tree marks the line, the cursor selects, an error shows on its line", async ({
  page,
}) => {
  const record = recorded("small");
  const steps = [1, 2, 3].map((k) => recorded("small", k).length);
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  // closed at the open; F8 opens it before the first picture comes, so that the first view
  // fits with the card open
  await expect(card(page)).toHaveCount(0);
  await page.keyboard.press("F8");
  await expect(card(page)).toHaveCount(1);
  send(0, steps[0]);
  await expect(tree(page).locator('[data-row="foils/wing"]')).toBeVisible();
  // the text, with nothing marked
  await expect(card(page).locator(".cm-content")).toBeVisible();
  await expect(card(page).locator("[data-card-line]")).toHaveText("small.py");
  await expect(marked(page)).toHaveCount(0);
  // under the view: from the right of the tree to the right of the window, above the foot
  // line; one third of the cards area high (1000 - 40 - 56 - 24 - 2 x 8 = 864 px: 288 px)
  const [code, trees, footBox] = await Promise.all([
    box(page, "code"),
    box(page, "tree"),
    foot(page).boundingBox(),
  ]);
  expect(Math.abs(code.x - (trees.x + trees.width + GAP))).toBeLessThanOrEqual(
    1,
  );
  expect(Math.abs(code.x + code.width - (1600 - GAP))).toBeLessThanOrEqual(1);
  expect(
    Math.abs(code.y + code.height - (footBox!.y - GAP)),
  ).toBeLessThanOrEqual(1);
  expect(Math.abs(code.height - 288)).toBeLessThanOrEqual(1);
  // the first view fits the craft in the free strip above the card
  await expect.poll(() => craftBottom(page)).toBeLessThanOrEqual(code.y);

  // a click on wing in the tree marks the lines of its call in the card; the panel card ends
  // above the code card
  await tree(page).locator('[data-row="foils/wing"]').click();
  await expect(marked(page)).toHaveCount(6);
  await expect(marked(page).first()).toHaveText(/^\s*wing = hs\.Foil\(/);
  await expect(marked(page).last()).toHaveText(
    /^\s*flaps=\(flap,\), on=rake\)/,
  );
  await expect(signs(page, "cm-thing-sign")).toHaveText(["▶"]);
  const panelBox = await box(page, "selection");
  expect(panelBox.y + panelBox.height).toBeLessThanOrEqual(code.y - GAP + 1);
  expect((await box(page, "code")).x).toBe(code.x); // the card does not move
  // a Fit with the card open puts the craft above it
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await expect.poll(() => craftBottom(page)).toBeLessThanOrEqual(code.y);
  // small: the title only, at the bottom; the panel card ends above it
  await card(page).locator("[data-card-title]").click();
  const small = await box(page, "code");
  expect(small.height).toBeLessThan(45);
  expect(
    Math.abs(small.y + small.height - (code.y + code.height)),
  ).toBeLessThanOrEqual(1);
  await expect
    .poll(async () => {
      const b = await box(page, "selection");
      return b.y + b.height;
    })
    .toBeLessThanOrEqual(small.y - GAP + 1);
  await card(page).locator("[data-card-title]").click();
  await expect(card(page).locator(".cm-content")).toBeVisible();

  // a click on the second line of the call of the wing selects the wing
  await lineOf(page, '"wing",').click();
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["wing"], from: "text" });

  // the cursor on the line of the joint selects frames.rake in the tree, and the text does not
  // scroll (a selection from the text does not go to its line). First the line goes near the
  // top of the card, far from the middle where a scroll to it would put it.
  const scroller = card(page).locator(".cm-scroller");
  const joint = lineOf(page, "rake = hs.Joint");
  const [view, line] = await Promise.all([
    scroller.boundingBox(),
    joint.boundingBox(),
  ]);
  await scroller.hover();
  await page.mouse.wheel(0, line!.y - view!.y - 20);
  await expect
    .poll(async () => (await joint.boundingBox())!.y - view!.y)
    .toBeLessThan(60);
  const before = await scroller.evaluate((element) => element.scrollTop);
  await joint.click({ position: { x: 40, y: 6 } });
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["frames.rake"], from: "text" });
  await page.evaluate(
    () =>
      new Promise((done) =>
        requestAnimationFrame(() => requestAnimationFrame(done)),
      ),
  );
  expect(
    Math.abs(
      (await scroller.evaluate((element) => element.scrollTop)) - before,
    ),
  ).toBeLessThanOrEqual(1);
  await expect(tree(page).locator('[data-row="joints/rake"]')).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(marked(page)).toHaveText(/^\s*rake = hs\.Joint\(/);
  // a key typed in the text changes nothing; the arrow keys move the cursor, and the line
  // below (the flap) is selected, then the joint again
  const text = await card(page).locator(".cm-content").textContent();
  await page.keyboard.press("x");
  await page.keyboard.press("Backspace");
  expect(await card(page).locator(".cm-content").textContent()).toBe(text);
  expect(await pressed(page, "ArrowDown")).toEqual({
    things: ["flaps.flap"],
    from: "text",
  });
  expect(await pressed(page, "ArrowUp")).toEqual({
    things: ["frames.rake"],
    from: "text",
  });
  // a scroll of the text selects nothing
  const top = await scroller.evaluate((element) => element.scrollTop);
  await scroller.hover();
  await page.mouse.wheel(0, 200);
  await expect
    .poll(() => scroller.evaluate((element) => element.scrollTop))
    .toBeGreaterThan(top);
  expect(await selectionOf(page)).toEqual({
    things: ["frames.rake"],
    from: "text",
  });

  // the mass change, then the save with an error on the line of the joint
  send(steps[0], steps[2]);
  await expect(signs(page, "cm-error-sign")).toHaveText(["✗"]);
  const error = card(page).locator(".cm-error-line");
  await expect(error).toHaveCount(1);
  await expect(error).toHaveText(/^\s*rake = hs\.Joint\(/);
  // the words of the error are below its line
  const words = card(page).locator(".cm-error-words");
  await expect(words).toContainText("axis has 2 items, give 3");
  const [lineBox, wordsBox] = await Promise.all([
    error.boundingBox(),
    words.boundingBox(),
  ]);
  expect(wordsBox!.y).toBeGreaterThanOrEqual(lineBox!.y + lineBox!.height - 1);
  await expect(header(page).locator(".header-line")).toHaveText(
    /old: small.py has 1 error/,
  );
  // the text shown is the failed text: no mark of a thing, and the title line says why
  await expect(marked(page)).toHaveCount(0);
  await expect(signs(page, "cm-thing-sign")).toHaveCount(0);
  await expect(card(page).locator("[data-card-line]")).toHaveText(
    "small.py (the marks of the things come back with the next good picture)",
  );
  expect(await selectionOf(page)).toEqual({
    things: ["frames.rake"],
    from: "text",
  });
  // the cursor selects nothing now
  await lineOf(page, "flap = hs.Flap").click();
  await page.evaluate(() => new Promise(requestAnimationFrame));
  expect(await selectionOf(page)).toEqual({
    things: ["frames.rake"],
    from: "text",
  });
});

test("a craft file that fails at the open: the code card opens on the line of the error, the band says the error, the tree card has no picture", async ({
  page,
}) => {
  // the held messages of a server whose first load failed: no craft, no tree, no scene
  const session = recorded("small", 1)[0];
  const failed = recordedOf("small", "error", 3);
  // two long lines at the end: one of 100 columns, one longer than the card
  const text = recordedOf("small", "code", 3).text;
  const code: CodeMessage = {
    ...recordedOf("small", "code", 3),
    text: `${text}# ${"1".repeat(98)}\n# ${"2".repeat(398)}\n`,
  };
  const picture: PictureMessage = {
    type: "picture",
    picture: 1,
    state: "failed",
    cause: "open",
    files: [],
    t_s: 0,
  };
  const error: ErrorMessage = { ...failed, picture: 1 };
  const params: ParamsMessage = {
    ...recordedOf("small", "params", 3),
    picture: 1,
  };
  const record: Recorded[] = [
    session,
    ...[code, picture, error, params].map((message) => ({
      message,
      frames: [],
    })),
  ];
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, record.length);
  // the card opens by itself, on the line of the error
  await expect(card(page).locator(".cm-error-line")).toHaveText(
    /^\s*rake = hs\.Joint\(/,
  );
  await expect(card(page).locator(".cm-error-line")).toBeInViewport();
  await expect(signs(page, "cm-error-sign")).toHaveText(["✗"]);
  const words = card(page).locator(".cm-error-words");
  await expect(words).toContainText("InvalidDefinition");
  // no wrap: the line of 100 columns is one row, as high as the error line
  const [hundred, errorBox] = await Promise.all([
    lineOf(page, "# 1111").boundingBox(),
    card(page).locator(".cm-error-line").boundingBox(),
  ]);
  expect(Math.abs(hundred!.height - errorBox!.height)).toBeLessThanOrEqual(1);
  // the text scrolled to the side: the words of the error stay in the visible width, at the
  // right of the gutters
  const scroller = card(page).locator(".cm-scroller");
  await scroller.evaluate((element) => (element.scrollLeft = 300));
  await expect
    .poll(() => scroller.evaluate((element) => element.scrollLeft))
    .toBeGreaterThan(200);
  const [gutters, scrollBox, wordsBox] = await Promise.all([
    card(page).locator(".cm-gutters").boundingBox(),
    scroller.boundingBox(),
    words.boundingBox(),
  ]);
  expect(wordsBox!.x).toBeGreaterThanOrEqual(gutters!.x + gutters!.width - 1);
  expect(wordsBox!.x + wordsBox!.width).toBeLessThanOrEqual(
    scrollBox!.x + scrollBox!.width + 1,
  );
  // no craft: the sign of the band is ✗ and there is no old picture
  const band = header(page).locator(".header-line");
  await expect(band).toHaveText(/small.py has 1 error/);
  await expect(band).not.toHaveText(/old:/);
  // the tree card has no picture: it says the error, not the rows
  await expect(tree(page)).toContainText("small.py has 1 error");
  await expect(tree(page).locator('[role="treeitem"]')).toHaveCount(0);
  // its close button closes it
  await card(page).getByRole("button", { name: "Close Code" }).click();
  await expect(card(page)).toHaveCount(0);
});
