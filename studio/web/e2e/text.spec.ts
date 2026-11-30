// The text card on the recorded session of the guide catamaran (replayed on a routed
// websocket): a selection from the tree or the view marks the key in the text; the cursor in
// the text selects; Show text opens a small card; the text cannot be changed; a click in the
// text that does not change the selection draws no frame; a step with an error shows its
// first error (the recorded mistake of the guide, mistake_key.yaml). The card is closed at
// the open of the page (shell.spec.ts): these tests open it first with its key.
import { expect, test, type Page } from "@playwright/test";
import { recordedCraft } from "../src/lib/testing/crafts.ts";
import { recorded } from "../src/lib/testing/record.ts";
import { framesOf, replay } from "./replay.ts";

/** Open the page and replay the whole record; wait for the parts and the first view. Then
 *  open the text card with its key (nothing is selected: it shows the top file). */
async function opened(page: Page) {
  const { open, send, end } = await replay(page);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  await page.keyboard.press("F8");
  await expect(panel(page).locator(".cm-content")).toBeVisible();
  await page.waitForTimeout(300);
}

const panel = (page: Page) => page.locator('[data-panel="text"]');
const marked = (page: Page) => panel(page).locator(".cm-selected-thing");
const openTab = (page: Page) =>
  panel(page).locator('[role="tab"][aria-selected="true"]');
const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);
const textOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.text);
/** The line of the text whose words start with `start`. */
const lineOf = (page: Page, start: string) =>
  panel(page).locator(".cm-line", { hasText: new RegExp(`^\\s*${start}`) });

async function pickInTree(page: Page, piece: string | null, name: string) {
  const tree = page.locator('[data-panel="tree"]');
  if (piece)
    await tree.getByRole("treeitem", { name: piece, exact: true }).click();
  await tree.getByRole("treeitem", { name: new RegExp(`^${name}`) }).click();
}

test("a click on a part node of the tree marks the key of its piece in the text", async ({
  page,
}) => {
  await opened(page);
  await expect(openTab(page)).toHaveText("cat.yaml"); // the top file at open
  await pickInTree(page, "aft", "rudder_port");
  await expect(openTab(page)).toHaveText("aft.yaml");
  await expect(marked(page)).toHaveText("rudder");
  expect(await textOf(page)).toEqual({ file: "aft.yaml", line: 25 });
  // the tab of a file has its path in its title
  await expect(openTab(page)).toHaveAttribute("title", "aft.yaml");
});

test("a click in the text on the line of another part selects it; the tree and the panel card follow", async ({
  page,
}) => {
  await opened(page);
  await pickInTree(page, "aft", "rudder_port");
  await expect(marked(page)).toHaveText("rudder");
  await lineOf(page, "elevator:").click({ position: { x: 30, y: 6 } });
  // the page reads the cursor after the pointer is up
  await expect
    .poll(() => selectionOf(page))
    .toEqual({
      things: ["elevator_stbd", "elevator_port"],
      from: "text",
    });
  await expect(marked(page)).toHaveText("elevator");
  const thing = page.locator('[data-panel="selection"]');
  await expect(thing.locator("[data-card-title]")).toHaveText("elevator_stbd");
  const tree = page.locator('[data-panel="tree"]');
  await expect(
    tree.getByRole("treeitem", { name: /^elevator_stbd/ }).first(),
  ).toHaveAttribute("aria-selected", "true");
  // the selection came from the text: a click in a comment clears it (a click in a comment
  // keeps a selection of the tree or the view: the test of the idle view)
  await lineOf(page, "# The aft unit").click({ position: { x: 30, y: 6 } });
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: [], from: null });
  await expect(marked(page)).toHaveCount(0);
});

test("a click on rudder_port in the tree, then on its key in the text: the card, the crumb and the foot line all say rudder_port", async ({
  page,
}) => {
  await opened(page);
  await pickInTree(page, "aft", "rudder_port");
  await expect(marked(page)).toHaveText("rudder");
  await lineOf(page, "rudder:").click({ position: { x: 30, y: 6 } });
  // the key of the piece makes both copies, the starboard copy first
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["rudder_stbd", "rudder_port"], from: "text" });
  // the row of the click holds rudder_port: it stays the one subject of the shell
  const tree = page.locator('[data-panel="tree"]');
  await expect(
    tree.getByRole("treeitem", { name: /^rudder_port/ }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(
    page.locator('[data-panel="selection"] [data-card-title]'),
  ).toHaveText("rudder_port");
  await expect(
    page
      .locator('[data-area="header"]')
      .getByRole("navigation", { name: "Path of the selection" })
      .locator("[data-crumb]")
      .last(),
  ).toHaveText("rudder_port");
  await expect(
    page.locator('[data-area="foot"] [data-subject] .foot-name'),
  ).toHaveText("rudder_port");
});

test("a click in the text on the line of a value selects that row of Values: the crumb and the table of Values with the row marked", async ({
  page,
}) => {
  const minipoc = recordedCraft("minipoc");
  const record = [
    { message: minipoc.session, frames: [] },
    { message: minipoc.craft, frames: [] },
  ];
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.keyboard.press("F8");
  await expect(panel(page).locator(".cm-content")).toBeVisible();
  await expect(openTab(page)).toHaveText("minipoc.yaml");
  await lineOf(page, "flap_eta:").click({ position: { x: 30, y: 6 } });
  const tree = page.locator('[data-panel="tree"]');
  await expect(
    tree.getByRole("treeitem", { name: "flap_eta", exact: true }),
  ).toHaveAttribute("aria-selected", "true");
  await expect(
    page
      .locator('[data-area="header"]')
      .getByRole("navigation", { name: "Path of the selection" })
      .locator("[data-crumb]"),
  ).toHaveText(["Craft", "Values", "flap_eta"]);
  const card = page.locator('[data-panel="selection"]');
  await expect(card.locator("[data-card-title]")).toHaveText("flap_eta");
  // the table of Values (21 values), with the row of flap_eta marked
  await expect(card.locator("[data-key]")).toHaveCount(21);
  await expect(card.locator("[data-marked]")).toHaveAttribute(
    "data-key",
    "flap_eta",
  );
  // the line `values:` selects the group alone
  await lineOf(page, "values:").click({ position: { x: 20, y: 6 } });
  await expect(card.locator("[data-card-title]")).toHaveText("Values");
  await expect(card.locator("[data-marked]")).toHaveCount(0);
});

test("a drag that selects text for a copy changes the selection only when the pointer is up", async ({
  page,
}) => {
  await opened(page);
  await pickInTree(page, "aft", "rudder_port");
  await expect(marked(page)).toHaveText("rudder");
  const from = await lineOf(page, "elevator:").boundingBox();
  // one line down: far from the edge of the editor, where a held drag scrolls the text
  const to = await lineOf(page, "kind: foil").boundingBox();
  await page.mouse.move(from!.x + 30, from!.y + 6);
  await page.mouse.down();
  await page.mouse.move(to!.x + 60, to!.y + 6, { steps: 5 });
  await page.waitForTimeout(100);
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "tree",
  });
  await page.mouse.up();
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["elevator_stbd", "elevator_port"], from: "text" });
  // the text stays selected for a copy
  const copied = await page.evaluate(() => getSelection()?.toString() ?? "");
  expect(copied).toContain("evator:");
});

test("a click in the view on a part marks its line in the text", async ({
  page,
}) => {
  await opened(page);
  const foil = await page.evaluate(() =>
    (window as any).__studio.project("front_foil"),
  );
  await page.mouse.click(foil.x, foil.y);
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "view",
  });
  await expect(openTab(page)).toHaveText("cat.yaml");
  await expect(marked(page)).toHaveText("front_foil");
  expect(await textOf(page)).toEqual({ file: "cat.yaml", line: 26 });
});

test("Show text and its key open a text card that was made small, at the line of the thing", async ({
  page,
}) => {
  await opened(page);
  const trigger = panel(page).locator("[data-card-title]");
  await trigger.click(); // made small
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  await pickInTree(page, "aft", "rudder_port");
  // Show text is a tool of the ribbon
  const button = page
    .locator('[data-area="ribbon"]')
    .getByRole("button", { name: "Show text" });
  await expect(button).toHaveAttribute("title", "Show text (F8)");
  await button.click();
  await expect(trigger).toHaveAttribute("aria-expanded", "true");
  await expect(marked(page)).toBeInViewport();
  // the key opens a small card too, also when the cards are hidden (F9)
  await trigger.click();
  await page.keyboard.press("F9");
  await expect(panel(page)).toBeHidden();
  await page.keyboard.press("F8");
  await expect(panel(page)).toBeVisible();
  await expect(trigger).toHaveAttribute("aria-expanded", "true");
  await expect(marked(page)).toHaveText("rudder");
});

test("the text cannot be changed: a typed key changes nothing; the cursor moves", async ({
  page,
}) => {
  await opened(page);
  const content = panel(page).locator(".cm-content");
  const before = await content.innerText();
  await lineOf(page, "values:").click({ position: { x: 20, y: 6 } });
  await page.keyboard.type("xyz");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Backspace");
  expect(await content.innerText()).toBe(before);
  // the search of CodeMirror on its key, inside the panel; its close button has a word
  await page.keyboard.press("Control+f");
  const search = panel(page).locator(".cm-search");
  await expect(search).toBeVisible();
  await expect(search.locator('button[name="close"]')).toHaveText("Close");
  await page.keyboard.press("Escape");
  // the cursor moves with the keyboard and selects the thing of its new line
  await panel(page).getByRole("tab", { name: "aft.yaml" }).click();
  await lineOf(page, "stations: rudder").click({ position: { x: 20, y: 6 } });
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["rudder_stbd", "rudder_port"], from: "text" });
  await page.keyboard.press("ArrowDown"); // to the line `elevator:`
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["elevator_stbd", "elevator_port"], from: "text" });
});

test("the view stays idle after a click in the text that does not change the selection", async ({
  page,
}) => {
  await opened(page);
  await pickInTree(page, null, "front_foil");
  await page.waitForTimeout(400); // the outline of the selection
  const before = await framesOf(page);
  // The line comes into view first, with no move sideways (the start of a line stays right
  // of the line numbers), and the editor reads the new scroll position. Then the click is at
  // a place of the window: a click that scrolls and presses in one step lands on the line
  // that was there before (CodeMirror puts its old scroll position back).
  const clickLine = async (start: string) => {
    const line = lineOf(page, start);
    await line.evaluate((element) =>
      element.scrollIntoView({ block: "center", inline: "nearest" }),
    );
    await page.waitForTimeout(100);
    const box = (await line.boundingBox())!;
    await page.mouse.click(box.x + 60, box.y + 6); // in the first word of the line
  };
  // a comment: the selection came from the tree and stays
  await clickLine("# A small catamaran");
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "tree",
  });
  // a line of the key of the selected part: the same things, now from the text
  await clickLine("kind: foil");
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before);
  expect(await selectionOf(page)).toEqual({
    things: ["front_foil"],
    from: "text",
  });
});

test("a craft that does not build: the header says it and the text is at its first error with no click; a click on the group keeps it open", async ({
  page,
}) => {
  const mistake = recordedCraft("mistake_key");
  const record = [
    { message: mistake.session, frames: [] },
    { message: mistake.craft, frames: [] },
  ];
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  const first = mistake.craft.errors[0];
  // the line of the band is in the header now
  const lines = page.locator('[data-area="header"] [role="status"]');
  await expect(lines).toContainText(
    `the craft does not build: ${mistake.craft.errors.length} error`,
  );
  await expect(lines).toContainText(
    `The first: ${first.kind}, ${first.file}:${first.line}`,
  );
  // the foot line counts the errors of the text
  await expect(page.locator('[data-area="foot"] [data-errors]')).toContainText(
    `${mistake.craft.errors.length} text error`,
  );
  // no click: the text is at the error, with its line marked and its message
  await expect(openTab(page)).toHaveText("mistake_key.yaml");
  await expect(panel(page).locator(".cm-error-line")).toHaveText(
    /^\s*symetric: true/,
  );
  await expect(panel(page).locator(".text-fault")).toContainText(
    "UnknownKey: parts.front_foil.symetric:",
  );
  // a click on the group with the error shows it again and does not close the group
  const tree = page.locator('[data-panel="tree"]');
  const parts = tree.getByRole("treeitem", { name: "Parts", exact: true });
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await parts.click();
  await expect(parts).toHaveAttribute("aria-expanded", "true");
  await expect(panel(page).locator(".cm-error-line")).toHaveText(
    /^\s*symetric: true/,
  );
});

test("the search panel of the text has text of 13 px or more", async ({
  page,
}) => {
  await opened(page);
  await lineOf(page, "beam_m:").click({ position: { x: 30, y: 6 } });
  await page.keyboard.press("Control+f");
  const search = panel(page).locator(".cm-search");
  await expect(search).toBeVisible();
  const sizes = await search.evaluate((root) =>
    [...root.querySelectorAll("button, input, label")].map((e) =>
      parseFloat(getComputedStyle(e).fontSize),
    ),
  );
  expect(sizes.length).toBeGreaterThan(3);
  for (const size of sizes) expect(size).toBeGreaterThanOrEqual(13);
});

const scrollerTop = (page: Page) =>
  panel(page)
    .locator(".cm-scroller")
    .evaluate((e) => e.scrollTop);

test("a click on a line number or on a sign does not select the thing at an old cursor", async ({
  page,
}) => {
  await opened(page);
  await pickInTree(page, "aft", "rudder_port");
  await lineOf(page, "elevator:").click({ position: { x: 30, y: 6 } });
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["elevator_stbd", "elevator_port"], from: "text" });
  // the tree: the text goes to `rudder`; the cursor of the text stays on `elevator`
  await page
    .locator('[data-panel="tree"]')
    .getByRole("treeitem", { name: /^rudder_port/ })
    .first()
    .click();
  await expect(marked(page)).toHaveText("rudder");
  const gutter = panel(page).locator(".cm-lineNumbers .cm-gutterElement", {
    hasText: /^25$/,
  });
  await gutter.click();
  // the first sign element is the hidden spacer of the gutter
  await panel(page).locator(".cm-thing-sign:visible").first().click();
  await page.waitForTimeout(100);
  expect(await selectionOf(page)).toEqual({
    things: ["rudder_port"],
    from: "tree",
  });
});

test("a selection from the text does not scroll; the same part from the tree brings its line back", async ({
  page,
}) => {
  await opened(page);
  await lineOf(page, "front_foil:").click({ position: { x: 30, y: 6 } });
  await expect
    .poll(() => selectionOf(page))
    .toEqual({ things: ["front_foil"], from: "text" });
  const top = await scrollerTop(page);
  await lineOf(page, "kind: foil").click({ position: { x: 30, y: 6 } });
  await page.waitForTimeout(200);
  expect(await scrollerTop(page)).toBe(top); // from the text: no scroll
  // scroll the text away, then the same part from the tree: its line comes back
  await panel(page)
    .locator(".cm-scroller")
    .evaluate((e) => (e.scrollTop = e.scrollHeight));
  await expect(marked(page)).not.toBeInViewport();
  await pickInTree(page, null, "front_foil");
  await expect(marked(page)).toBeInViewport();
  // a second click on the same node: again
  await panel(page)
    .locator(".cm-scroller")
    .evaluate((e) => (e.scrollTop = e.scrollHeight));
  await expect(marked(page)).not.toBeInViewport();
  await pickInTree(page, null, "front_foil");
  await expect(marked(page)).toBeInViewport();
});

test("a click on a reference that failed to read opens the line of its key with its error", async ({
  page,
}) => {
  // the record with the read of `planform` failed: its message has an error and no arrays
  const record = recorded().map(({ message, frames }) =>
    message.type === "reference"
      ? {
          message: {
            type: "reference" as const,
            t_s: 0,
            name: message.name,
            file: message.file,
            error: {
              kind: "ReferenceRead",
              message: "the file has no triangle",
              file: message.file,
              line: null,
              column: null,
            },
            // as the server gives them for a reference that failed
            marks: {
              [`references/${message.name}`]: "fault" as const,
              references: "fault" as const,
            },
          },
          frames: [],
        }
      : { message, frames },
  );
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 7);
  const tree = page.locator('[data-panel="tree"]');
  // the group takes the state of its reference that failed (as in the tree of the server): a
  // click on it shows the error of the reference
  await expect(panel(page)).toHaveCount(0); // the text card is closed at the open
  await tree.getByRole("treeitem", { name: "References", exact: true }).click();
  await expect(panel(page).locator(".text-fault")).toContainText(
    "ReferenceRead: the file has no triangle",
  );
  await tree.getByRole("treeitem", { name: "planform", exact: true }).click();
  await expect(openTab(page)).toHaveText("cat.yaml");
  await expect(panel(page).locator(".cm-error-line")).toHaveText(
    /^\s*planform:/,
  );
  await expect(panel(page).locator(".text-fault")).toContainText(
    "ReferenceRead: the file has no triangle",
  );
});
