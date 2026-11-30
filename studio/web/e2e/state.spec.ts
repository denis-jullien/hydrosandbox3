// The state chip of the header and its list of what is not good (design 11 of the page
// redesign), and the rule of a fault that opens the text card (design 12): the recorded
// mistake of the guide (mistake_key.yaml) and the recorded MiniPOC, replayed on a routed
// websocket. A new set of errors opens the text card at the first error one time; the same
// errors in the next generation do not open it again after the person closed it.
import { expect, test, type Page } from "@playwright/test";
import type { Check, CraftMessage } from "../src/lib/link/protocol.ts";
import { recordedCraft } from "../src/lib/testing/crafts.ts";
import type { Recorded } from "../src/lib/testing/record.ts";
import { replay } from "./replay.ts";

const mistake = recordedCraft("mistake_key");
const minipoc = recordedCraft("minipoc");

const header = (page: Page) => page.locator('[data-area="header"]');
const chip = (page: Page) => header(page).locator("[data-state-chip]");
const chipButton = (page: Page) => chip(page).getByRole("button");
const list = (page: Page) => page.locator('[data-panel="not-good"]');
const rows = (page: Page) => list(page).locator("[data-not-good-row]");
const text = (page: Page) => page.locator('[data-panel="text"]');
const errorLine = (page: Page) => text(page).locator(".cm-error-line");
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);

/** The record of a session and its craft messages, each with the generation `k + 1`. */
function sessionOf(
  session: Recorded["message"],
  crafts: CraftMessage[],
): Recorded[] {
  return [
    { message: session, frames: [] },
    ...crafts.map((craft, k) => ({
      message: { ...craft, generation: k + 1 },
      frames: [],
    })),
  ];
}

/** Open the page and send the first `count` messages of `record`. */
async function opened(page: Page, record: Recorded[], count = record.length) {
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, count);
  return send;
}

/** The MiniPOC with the rows of `checks` changed by name and thing. */
function minipocWith(
  changes: (Partial<Check> & Pick<Check, "name">)[],
): CraftMessage {
  const checks = minipoc.craft.checks.map((row) => {
    const change = changes.find(
      (c) => c.name === row.name && c.thing === row.thing,
    );
    return change === undefined ? row : { ...row, ...change };
  });
  const added = changes.filter(
    (c) =>
      !minipoc.craft.checks.some(
        (row) => row.name === c.name && row.thing === c.thing,
      ),
  ) as Check[];
  return { ...minipoc.craft, checks: [...checks, ...added] };
}

test("a text error: the card is open at its line with no click; the header has the band line and the chip; a row of the list marks its line", async ({
  page,
}) => {
  await opened(page, sessionOf(mistake.session, [mistake.craft]));
  const first = mistake.craft.errors[0];
  // no click: the text card is open at the line of the error
  await expect(errorLine(page)).toHaveText(/^\s*symetric: true/);
  // the band line of the craft stays in the header, beside the chip
  await expect(header(page).locator('[role="status"]').first()).toContainText(
    "the craft does not build: 1 error",
  );
  await expect(chipButton(page)).toHaveText(
    `${mistake.craft.errors.length} not good`,
  );
  await expect(chipButton(page).locator('[data-mark="fault"]')).toHaveCount(1);
  // the close of the card, then the list: one row, the error
  await text(page).getByRole("button", { name: "Close Text" }).click();
  await expect(text(page)).toHaveCount(0);
  await chipButton(page).click();
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page).first()).toContainText(
    `${first.kind} in ${first.file} line ${first.line}`,
  );
  await expect(rows(page).first()).toContainText("Did you mean `symmetric`?");
  await expect(rows(page).first().locator('[data-mark="fault"]')).toHaveCount(
    1,
  );
  // a click on the row: the list closes, the text opens at the line of the error
  await rows(page).first().click();
  await expect(list(page)).toHaveCount(0);
  await expect(errorLine(page)).toHaveText(/^\s*symetric: true/);
  await expect(text(page).locator(".text-fault")).toContainText(
    "UnknownKey: parts.front_foil.symetric:",
  );
});

test("after the close of the text card, the same errors in the next generation do not open it; with no error and then the error again, it opens", async ({
  page,
}) => {
  const fixed: CraftMessage = { ...mistake.craft, errors: [] };
  const send = await opened(
    page,
    sessionOf(mistake.session, [
      mistake.craft,
      mistake.craft,
      fixed,
      mistake.craft,
    ]),
    2,
  );
  await expect(errorLine(page)).toHaveText(/^\s*symetric: true/);
  await text(page).getByRole("button", { name: "Close Text" }).click();
  await expect(text(page)).toHaveCount(0);
  // the same errors in generation 2: the card stays closed
  send(2, 3);
  await page.waitForTimeout(600);
  await expect(text(page)).toHaveCount(0);
  // no error in generation 3: the chip is all good, the band line goes
  send(3, 4);
  await expect(chip(page)).toHaveText("all good");
  await expect(header(page)).not.toContainText("the craft does not build");
  await expect(text(page)).toHaveCount(0);
  // the error again in generation 4: a new fault, the card opens at it
  send(4, 5);
  await expect(errorLine(page)).toHaveText(/^\s*symetric: true/);
});

test("with the MiniPOC record the chip says all good and opens no list", async ({
  page,
}) => {
  await opened(page, sessionOf(minipoc.session, [minipoc.craft]));
  await expect(chip(page)).toHaveText("all good");
  await expect(chip(page).locator('[data-mark="checked"]')).toHaveCount(1);
  await expect(chipButton(page)).toHaveCount(0);
  await expect(text(page)).toHaveCount(0);
});

test("a failed gate on rudder_port: the chip says 1 not good, and a click on its row selects rudder_port", async ({
  page,
}) => {
  const craft = minipocWith([
    {
      name: "normals",
      thing: "rudder_port",
      state: "error",
      mark: "fault",
      message: "3 normals point in",
    },
  ]);
  await opened(page, sessionOf(minipoc.session, [craft]));
  await expect(chipButton(page)).toHaveText("1 not good");
  await chipButton(page).click();
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page).first()).toContainText("normals on rudder_port");
  await rows(page).first().click();
  await expect(list(page)).toHaveCount(0);
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["rudder_port"], from: "tree" });
  await expect(
    page.locator('[data-panel="selection"] [data-card-title]'),
  ).toHaveText("rudder_port");
  // the tree shows the row of the selection
  await expect(
    page
      .locator('[data-panel="tree"]')
      .getByRole("treeitem", { name: /^rudder_port/ }),
  ).toHaveAttribute("aria-selected", "true");
  // the text card does not open for a check
  await expect(text(page)).toHaveCount(0);
});

test("the rows of the checks: a check that waits has the sign busy; a check of no thing and no gate is words; a gate with no thing selects the gate", async ({
  page,
}) => {
  const craft = minipocWith([
    {
      name: "source_position",
      thing: "rudder_stbd",
      state: "waiting",
      mark: "busy",
      value: null,
      message: "waits for the CAD parts",
    },
    {
      name: "loose",
      thing: null,
      state: "error",
      mark: "fault",
      value: 0.25,
      limit: "< 0.1",
      message: "too loose",
    },
    {
      name: "step_ratio",
      thing: null,
      state: "error",
      mark: "fault",
      value: 3,
      limit: "<= 2",
      message: "the step ratio is too large",
    },
  ]);
  await opened(page, sessionOf(minipoc.session, [craft]));
  await expect(chipButton(page)).toHaveText("3 not good");
  await chipButton(page).click();
  await expect(rows(page)).toHaveCount(3);
  // failed first, then waiting; each row has the mark that the server gives it
  await expect(rows(page).nth(0)).toContainText("loose");
  await expect(rows(page).nth(0)).toContainText("value 0.25, limit < 0.1");
  await expect(rows(page).nth(1)).toContainText("step_ratio");
  await expect(rows(page).nth(2)).toContainText(
    "source_position on rudder_stbd",
  );
  await expect(rows(page).nth(2).locator('[data-mark="busy"]')).toHaveCount(1);
  // a row with no thing and no gate is words, not a button
  await expect(rows(page).nth(0).getByRole("button")).toHaveCount(0);
  expect(
    await rows(page)
      .nth(0)
      .evaluate((e) => e.tagName),
  ).not.toBe("BUTTON");
  // a gate with no thing: its gate row is selected
  await rows(page).nth(1).click();
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: [], from: "tree" });
  await expect(
    page.locator('[data-panel="selection"] [data-card-title]'),
  ).toHaveText("step_ratio");
});

test("keys only: Enter on the chip opens the list, Tab and the arrow keys reach each row, Enter runs it, Escape gives the focus back to the chip", async ({
  page,
}) => {
  const craft = minipocWith([
    {
      name: "normals",
      thing: "rudder_port",
      state: "error",
      mark: "fault",
      message: "3 normals point in",
    },
    {
      name: "normals",
      thing: "elevator_port",
      state: "error",
      mark: "fault",
      message: "2 normals point in",
    },
  ]);
  await opened(page, sessionOf(minipoc.session, [craft]));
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
    .toEqual({ things: ["elevator_port"], from: "tree" });
  // again, and Escape: the list closes and the chip has the focus
  await chipButton(page).focus();
  await page.keyboard.press("Enter");
  await expect(rows(page)).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(list(page)).toHaveCount(0);
  await expect(chipButton(page)).toBeFocused();
});

test("F9 closes an open list; the header and the chip stay", async ({
  page,
}) => {
  await opened(page, sessionOf(mistake.session, [mistake.craft]));
  await expect(errorLine(page)).toBeVisible();
  await chipButton(page).click();
  await expect(rows(page)).toHaveCount(1);
  await page.locator("body").focus();
  await page.keyboard.press("F9");
  await expect(list(page)).toHaveCount(0);
  await expect(chipButton(page)).toBeVisible();
  await page.keyboard.press("F9");
  await expect(list(page)).toHaveCount(0); // it stays closed
});

test("the band line and the chip are both readable: whole at 1280 px; in a narrower header the line takes the ellipsis with a hover text and the chip stays whole", async ({
  page,
}) => {
  await opened(page, sessionOf(mistake.session, [mistake.craft]));
  await expect(chipButton(page)).toHaveText("1 not good");
  const line = header(page).locator(".header-line").first();
  const words = line.locator(".line-words");
  await expect(line).toHaveAttribute(
    "title",
    /^the craft does not build: 1 error\. The first: UnknownKey, mistake_key\.yaml:8$/,
  );
  const cutOf = (element: HTMLElement) =>
    element.scrollWidth > element.clientWidth + 1;
  for (const width of [1280, 640]) {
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
    expect(lineBox.width).toBeGreaterThan(200);
    // at 1280 px the line is whole; at 640 px it takes the ellipsis
    expect(await words.evaluate(cutOf)).toBe(width < 1280);
  }
  await expect(words).toHaveCSS("text-overflow", "ellipsis");
});
