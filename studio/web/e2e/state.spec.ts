// The state chip of the header and its list of what is not good (design 11 of the page
// redesign): the error of a load of the craft file (the small record), the rows of SOLVE that
// wait while the mesh of the picture shown waits, the warning of the mesh, the drag tables of
// the MiniPOC that are not checked (no store folder), and the checks of a solve, replayed on a
// routed websocket. While the link is lost the chip does not show. A craft file that fails at
// the open: the band and the tree card say the error.
import { expect, test, type Page } from "@playwright/test";
import type {
  Check,
  ErrorMessage,
  ParamsMessage,
  PictureMessage,
} from "../src/lib/link/protocol.ts";
import { madeSolve } from "../src/lib/testing/made.ts";
import {
  recorded,
  recordedOf,
  recordedStep,
  type Recorded,
} from "../src/lib/testing/record.ts";
import { replay } from "./replay.ts";

const header = (page: Page) => page.locator('[data-area="header"]');
const tree = (page: Page) => page.locator('[data-panel="tree"]');
const chip = (page: Page) => header(page).locator("[data-state-chip]");
const chipButton = (page: Page) => chip(page).getByRole("button");
const list = (page: Page) => page.locator('[data-panel="not-good"]');
const rows = (page: Page) => list(page).locator("[data-not-good-row]");
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);

/** A `solve` message of the picture `picture` with no check: nothing waits. */
const solved = (picture: number): Recorded => ({
  message: madeSolve([], picture),
  frames: [],
});

/** The small record up to its failed load: the open, the body mass 13 (with its solve), the
 *  axis of two numbers. */
const failed = () => [
  ...recorded("small", 2),
  solved(2),
  ...recordedStep("small", 3),
];

/** The open of the small record with a `solve` message whose checks are `checks` (and no
 *  warning). */
function smallWith(checks: Check[]): Recorded[] {
  return [...recorded("small", 1), { message: madeSolve(checks), frames: [] }];
}

/** A failed check `name` on `thing`. */
const fault = (name: string, thing: string, message: string): Check => ({
  name,
  state: "error",
  mark: "fault",
  value: 3,
  limit: "0",
  thing,
  message,
});

/** Open the page and send the first `count` messages of `record`. */
async function opened(page: Page, record: Recorded[], count = record.length) {
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, count);
  return send;
}

test("a load error: the header has the band and the chip, and the view has less colour; the row of the list says the error and is not a link; an open list closes when the link is lost, a click on the view acts again, and the list stays closed when the chip comes back; the good text: the view has its colour again", async ({
  page,
}) => {
  // the joint rake selected before the save with the error; after the error, the good text
  const errorEnd = failed().length;
  const record = [...failed(), ...recordedStep("small", 4)];
  const beforeError = recorded("small", 2).length + 1;
  const canvas = page.locator("canvas.view");
  const { open, send, close } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, beforeError);
  await tree(page)
    .getByRole("treeitem", { name: "Joints", exact: true })
    .click();
  await tree(page).locator('[data-row="joints/rake"]').click();
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["frames.rake"], from: "tree" });
  send(beforeError, errorEnd);
  await expect(header(page).locator(".header-line")).toHaveText(
    /old: small.py has 1 error/,
  );
  // the last good picture stays, with less colour
  await expect(canvas).toHaveClass(/(^|\s)old(\s|$)/);
  await expect(chipButton(page)).toHaveText("1 not good");
  await expect(chipButton(page).locator('[data-mark="fault"]')).toHaveCount(1);
  await chipButton(page).click();
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page).first()).toContainText(
    "InvalidDefinition in small.py line 16",
  );
  await expect(rows(page).first()).toContainText("axis has 2 items, give 3");
  // the row of an error is words: it has no link
  await expect(list(page).locator("button[data-not-good-row]")).toHaveCount(0);
  // the failed load sends no craft: the selection stays (read after the rows: each message of
  // the failed picture came)
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["frames.rake"], from: "tree" });

  await test.step("an open list of the chip closes when the link is lost: a click on the view acts again, and the list stays closed when the chip comes back", async () => {
    await page.keyboard.press("Escape");
    await expect(list(page)).toHaveCount(0);
    await tree(page)
      .getByRole("treeitem", { name: "Foils", exact: true })
      .click();
    await expect
      .poll(() => page.evaluate(() => (window as any).__studio.selection.from))
      .toBe("tree");
    await chipButton(page).click();
    await expect(rows(page)).toHaveCount(1);
    close();
    await expect(chip(page)).toHaveCount(0);
    await expect(list(page)).toHaveCount(0);
    // a click on the empty view is a click of the view again: it clears the selection
    const free = await page.evaluate(() => (window as any).__studio.free);
    await page.mouse.click(free.x + free.w - 30, free.y + free.h - 30);
    await expect
      .poll(() => page.evaluate(() => (window as any).__studio.selection.from))
      .toBe(null);
    // the next link: the chip comes back with its list closed
    await expect(header(page).locator('[role="status"]').first()).toContainText(
      "link open, waiting for the session",
    );
    send(0, errorEnd);
    await expect(chipButton(page)).toHaveText("1 not good");
    await page.waitForTimeout(200);
    await expect(list(page)).toHaveCount(0);
  });

  await test.step("the good text: the view has its colour again", async () => {
    await expect(canvas).toHaveClass(/(^|\s)old(\s|$)/);
    send(errorEnd, record.length);
    await expect(canvas).not.toHaveClass(/(^|\s)old(\s|$)/);
  });
});

test("a craft file that fails at the open: the band says the error, the tree card has no picture", async ({
  page,
}) => {
  // the held messages of a server whose first load failed: no craft, no tree, no scene
  const picture: PictureMessage = {
    type: "picture",
    picture: 1,
    state: "failed",
    cause: "open",
    files: [],
    t_s: 0,
  };
  const error: ErrorMessage = {
    ...recordedOf("small", "error", 3),
    picture: 1,
  };
  const params: ParamsMessage = {
    ...recordedOf("small", "params", 3),
    picture: 1,
  };
  await opened(page, [
    recorded("small", 1)[0],
    ...[picture, error, params].map((message) => ({ message, frames: [] })),
  ]);
  // no craft: there is no old picture
  const band = header(page).locator(".header-line");
  await expect(band).toHaveText(/small.py has 1 error/);
  await expect(band).not.toHaveText(/old:/);
  // the tree card has no picture: it says the error, not the rows
  await expect(tree(page)).toContainText("small.py has 1 error");
  await expect(tree(page).locator('[role="treeitem"]')).toHaveCount(0);
});

test("the chip in one link: 1 not good at the error, checking while the mesh of a new picture waits, 1 warning with its mesh, all good with a solve with no warning", async ({
  page,
}) => {
  const twist = recordedStep("small", 5);
  const waits = twist.findIndex(({ message }) => message.type === "solve") + 1;
  const record = [
    ...failed(),
    ...recordedStep("small", 4),
    ...twist,
    solved(5),
  ];
  const send = await opened(page, record, failed().length);
  await expect(chipButton(page)).toHaveText("1 not good");
  const before = record.length - twist.length - 1;
  send(failed().length, before + waits);
  // a row that waits is not bad: no count, the busy sign
  await expect(chipButton(page)).toHaveText("checking");
  await expect(chipButton(page).locator('[data-mark="busy"]')).toHaveCount(1);
  await chipButton(page).click();
  await expect(rows(page)).toHaveText([/Mesh/, /Checks/]);
  await expect(rows(page).first()).toContainText("changed: shape");
  // a row that waits is a link to its row of the tree: Mesh selects its group
  await expect(list(page).locator("button[data-not-good-row]")).toHaveCount(2);
  await rows(page).first().click();
  await expect
    .poll(() =>
      page.evaluate(() => (window as any).__studio.selection.things.length),
    )
    .toBe(0);
  await expect(
    page.locator('[data-panel="selection"] [data-mesh-state]'),
  ).toContainText("the mesh waits for its job (changed: shape)");
  // the mesh of the picture: the warning of the strut stay, with its sign; not counted
  send(before + waits, record.length - 1);
  await expect(chipButton(page)).toContainText("1 warning");
  await expect(chipButton(page).locator('[aria-label="warning"]')).toHaveCount(
    1,
  );
  await chipButton(page).click();
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page).first()).toContainText("warning on stay");
  await expect(rows(page).first()).toContainText("strut 'stay': the last end");
  await page.keyboard.press("Escape");
  await expect(
    page.locator('[data-panel="selection"] [data-mesh-state]'),
  ).toContainText("the mesh is current: 25 of 25 checks good");
  send(record.length - 1, record.length);
  await expect(chip(page)).toHaveText("all good");
});

test("with the MiniPOC record (no store folder) the chip says 1 warning: its drag tables are not looked for, a warning and not a fault; with all good the chip opens no list; while the link is lost the chip does not show, and it comes back with the picture of the next link", async ({
  page,
}) => {
  await opened(page, recorded("minipoc"));
  await expect(chipButton(page)).toHaveText("⚠ 1 warning");
  await expect(chipButton(page).locator('[aria-label="warning"]')).toHaveCount(
    1,
  );
  await chipButton(page).click();
  await expect(rows(page)).toHaveText([/warning on solve/]);
  await expect(rows(page).first()).toContainText(
    "no store folder: give a store folder (--kept FOLDER)",
  );
  // the row of the drag tables keeps its hollow ring
  await expect(
    page.locator('[data-row="tables"] [data-mark="unchecked"]'),
  ).toHaveCount(1);
  await page.keyboard.press("Escape");
  await page.goto("about:blank");

  // the small craft with all good: the quiet tick, no button
  const record = smallWith([]);
  const { open, send, close } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, record.length);
  await expect(chip(page)).toHaveText("all good");
  await expect(chip(page).locator('[data-mark="checked"]')).toHaveCount(1);
  await expect(chipButton(page)).toHaveCount(0);

  await test.step("while the link is lost the chip does not show; it comes back with the picture of the next link", async () => {
    const lines = header(page).locator('[role="status"]');
    close();
    // the line of the header says the state; an old "all good" is not beside it
    await expect(lines.first()).toContainText(
      /no link|waiting for the session/,
    );
    await expect(chip(page)).toHaveCount(0);
    // the next link: its session, then its picture
    await expect(lines.first()).toContainText(
      "link open, waiting for the session",
    );
    send(0, 1);
    await expect(lines.first()).toContainText("waiting for the craft");
    await expect(chip(page)).toHaveCount(0);
    send(1, record.length);
    await expect(chip(page)).toHaveText("all good");
  });
});

test("failed checks: F9 closes an open list and the header and the chip stay; a click on the row of the strut selects the strut; with two rows, keys only: Enter on the chip opens the list, Tab and the arrow keys reach each row, Enter runs it, Escape gives the focus back to the chip", async ({
  page,
}) => {
  const record = smallWith([fault("normals", "strut", "3 normals point in")]);
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, record.length);

  await test.step("F9 closes an open list; the header and the chip stay", async () => {
    await expect(chipButton(page)).toHaveText("1 not good");
    await chipButton(page).click();
    await expect(rows(page)).toHaveCount(1);
    // the focus is in the open list: F9 still acts
    await list(page).locator("button[data-not-good-row]").first().focus();
    await expect(rows(page).first()).toBeFocused();
    await page.keyboard.press("F9");
    await expect(list(page)).toHaveCount(0);
    await expect(chipButton(page)).toBeVisible();
    await page.keyboard.press("F9");
    await expect(list(page)).toHaveCount(0); // it stays closed
  });

  await test.step("a failed check on the strut: the chip says 1 not good, and a click on its row selects the strut", async () => {
    await chipButton(page).click();
    await expect(rows(page)).toHaveCount(1);
    await expect(rows(page).first()).toContainText("normals on strut");
    await rows(page).first().click();
    await expect(list(page)).toHaveCount(0);
    await expect
      .poll(() => selectionOf(page))
      .toEqual({ things: ["strut"], from: "tree" });
    await expect(
      page.locator('[data-panel="selection"] [data-card-title]'),
    ).toHaveText("strut");
    // the tree shows the row of the selection
    await expect(
      page
        .locator('[data-panel="tree"]')
        .getByRole("treeitem", { name: /^strut/ }),
    ).toHaveAttribute("aria-selected", "true");
  });

  await test.step("keys only, with a second failed check: Enter on the chip opens the list, Tab and the arrow keys reach each row, Enter runs it, Escape gives the focus back to the chip", async () => {
    // a later solve of the same picture with two failed checks
    record.push(
      smallWith([
        fault("normals", "strut", "3 normals point in"),
        fault("normals", "stay", "2 normals point in"),
      ]).at(-1)!,
    );
    send(record.length - 1, record.length);
    await expect(chipButton(page)).toHaveText("2 not good");
    await chipButton(page).focus();
    await page.keyboard.press("Enter");
    await expect(rows(page)).toHaveCount(2);
    // the focus goes to the first row; the arrow keys and Tab move it
    await expect(rows(page).nth(0)).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(rows(page).nth(1)).toBeFocused();
    await page.keyboard.press("ArrowUp");
    await expect(rows(page).nth(0)).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(rows(page).nth(1)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(list(page)).toHaveCount(0);
    await expect
      .poll(() => selectionOf(page))
      .toEqual({ things: ["stay"], from: "tree" });
    // again, and Escape: the list closes and the chip has the focus
    await chipButton(page).focus();
    await page.keyboard.press("Enter");
    await expect(rows(page)).toHaveCount(2);
    await page.keyboard.press("Escape");
    await expect(list(page)).toHaveCount(0);
    await expect(chipButton(page)).toBeFocused();
  });
});

test("the band line and the chip are both readable: whole at 1280 px and at 480 px; in a narrow header (360 px) the line takes the ellipsis with a hover text and the chip stays whole", async ({
  page,
}) => {
  // the failed load: the band line and the chip at the same time
  await opened(page, recorded("small", 3));
  await expect(chipButton(page)).toHaveText("1 not good");
  const line = header(page).locator(".header-line").first();
  const words = line.locator(".line-words");
  await expect(line).toHaveAttribute("title", "old: small.py has 1 error");
  const cutOf = (element: HTMLElement) =>
    element.scrollWidth > element.clientWidth + 1;
  for (const width of [1280, 480, 360]) {
    await page.setViewportSize({ width, height: 800 });
    await page.waitForTimeout(100);
    // the chip is whole, between the line and Quick find, inside the window
    expect(await chipButton(page).evaluate(cutOf)).toBe(false);
    const chipBox = (await chipButton(page).boundingBox())!;
    const lineBox = (await line.boundingBox())!;
    const findBox = (await header(page)
      .getByRole("button", { name: "Quick find" })
      .boundingBox())!;
    expect(lineBox.x + lineBox.width).toBeLessThanOrEqual(chipBox.x);
    expect(chipBox.x + chipBox.width).toBeLessThanOrEqual(findBox.x);
    expect(findBox.x + findBox.width).toBeLessThanOrEqual(width);
    // nothing is selected (no crumb): the line, the chip and Quick find are at the right
    expect(findBox.x + findBox.width).toBeGreaterThan(width - 20);
    // the line shows a good part of its words
    expect(lineBox.width).toBeGreaterThan(100);
    // the line is whole at 1280 and 480 px; at 360 px it takes the ellipsis
    expect(await words.evaluate(cutOf)).toBe(width < 480);
  }
  await expect(words).toHaveCSS("text-overflow", "ellipsis");
});
