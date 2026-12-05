// The code card on the record of the small craft (replayed on a routed websocket): a click on a
// thing in the tree marks its line; the cursor on a line selects the things of that line, also
// with the keys of the keyboard, and the text cannot be changed; a failed load opens the card on
// the line of the error with its words below it, and the selection stays. The card is closed at
// the open of the page: the first test opens it with its key.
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

const card = (page: Page) => page.locator('[data-panel="code"]');
const marked = (page: Page) => card(page).locator(".cm-selected-thing");
const tree = (page: Page) => page.locator('[data-panel="tree"]');
const header = (page: Page) => page.locator('[data-area="header"]');
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
/** The line of the text whose words start with `start`. */
const lineOf = (page: Page, start: string) =>
  card(page).locator(".cm-line", { hasText: new RegExp(`^\\s*${start}`) });
/** Press `key` until `thing` is selected, at most 4 times: a long line wraps in the card, so
 *  an arrow key can move the cursor inside the same line first. The selection at the end. */
async function pressUntil(page: Page, key: string, thing: string) {
  for (let k = 0; k < 4; k += 1) {
    await page.keyboard.press(key);
    // the page selects at the update of the editor: one frame
    await page.evaluate(() => new Promise(requestAnimationFrame));
    const now = await selectionOf(page);
    if (now.things[0] === thing) return now;
  }
  return selectionOf(page);
}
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
  send(0, steps[0]);
  await expect(tree(page).locator('[data-row="foils/wing"]')).toBeVisible();
  // closed at the open; F8 opens it, with nothing marked
  await expect(card(page)).toHaveCount(0);
  await page.keyboard.press("F8");
  await expect(card(page).locator(".cm-content")).toBeVisible();
  await expect(card(page).locator("[data-card-line]")).toHaveText("small.py");
  await expect(marked(page)).toHaveCount(0);

  // a click on wing in the tree marks its line in the card
  await tree(page).locator('[data-row="foils/wing"]').click();
  await expect(marked(page)).toHaveCount(1);
  await expect(marked(page)).toHaveText(/^\s*wing = hs\.Foil\(/);
  await expect(signs(page, "cm-thing-sign")).toHaveText(["▶"]);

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
  expect(await pressUntil(page, "ArrowDown", "flaps.flap")).toEqual({
    things: ["flaps.flap"],
    from: "text",
  });
  expect(await pressUntil(page, "ArrowUp", "frames.rake")).toEqual({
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
  const code: CodeMessage = { ...recordedOf("small", "code", 3) };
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
  await expect(card(page).locator(".cm-error-words")).toContainText(
    "InvalidDefinition",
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
