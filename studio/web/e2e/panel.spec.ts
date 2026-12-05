// The panel card of the selection (design 8 of the page redesign) on the record of the MiniPOC
// (replayed on a routed websocket): the card of a thing with its values, the small groups by
// kind, the table of a group, and the row of the body in Mass. Then the card of Mass (the
// ledger and the totals of the craft) on the record of the small craft (a point mass) and on
// the MiniPOC (the body only); the cards of the body, of a point mass, of a radar and of a
// propeller; the group "Mass on its frame" of a part.
import { expect, test, type Locator, type Page } from "@playwright/test";
import type { Check } from "../src/lib/link/protocol.ts";
import { madeSolve } from "../src/lib/testing/made.ts";
import { recorded } from "../src/lib/testing/record.ts";
import { replay, twoFrames, withReferences } from "./replay.ts";

/** Open the page on the MiniPOC with its references; wait for the parts and the frames of the
 *  first view. */
async function opened(page: Page) {
  const { open, send, end } = await replay(page, withReferences());
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 9);
  await twoFrames(page);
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

/** Open the page on the open of the small craft (a point mass, a radar and a propeller). */
async function openedMass(page: Page) {
  const record = recorded("small", 1);
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, record.length);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 4);
}

test("at the least width of the card each cut text of a part has a hover text with its whole text; a group made small stays small for the next thing of the same kind, not for another kind", async ({
  page,
}) => {
  await opened(page);

  await test.step("at the least width of the card, each cut text has a hover text with its whole text: a part", async () => {
    await row(page, "Struts").click();
    await row(page, "rudder_port").click();
    await leastWidth(page);
    expect(await cutWithNoHover(page)).toEqual([]);
  });

  await test.step("a group made small stays small for the next thing of the same kind, not for another kind", async () => {
    await expect(panel(page).locator("header")).toContainText("strut");
    const values = groupOf(page, "values");
    await expect(toggleOf(values)).toHaveAttribute("aria-expanded", "true");
    await toggleOf(values).click();
    await expect(toggleOf(values)).toHaveAttribute("aria-expanded", "false");
    await expect(values.locator('[data-row="shape"]')).toBeHidden();
    // the next strut: the group is small
    await row(page, "rudder_stbd").click();
    await expect(title(page)).toHaveText("rudder_stbd");
    await expect(toggleOf(values)).toHaveAttribute("aria-expanded", "false");
    // a foil: its group is full
    await row(page, "elevator_port").click();
    await expect(title(page)).toHaveText("elevator_port");
    await expect(panel(page).locator("header")).toContainText("foil");
    await expect(toggleOf(values)).toHaveAttribute("aria-expanded", "true");
    // the strut again, after the card closed: still small
    await panel(page)
      .getByRole("button", { name: "Close elevator_port" })
      .click();
    await row(page, "rudder_port").click();
    await expect(toggleOf(values)).toHaveAttribute("aria-expanded", "false");
  });
});

test("the tables of the groups of the MiniPOC: a row of Struts selects its strut; Mass has the body only and the total is the body; the card of the body; a radar and a propeller have the card of their values", async ({
  page,
}) => {
  await opened(page);

  await test.step("another group is a table of its things with kind and frame; a row selects its thing", async () => {
    await row(page, "Struts").click();
    await expect(title(page)).toHaveText("Struts");
    const rows = panel(page).locator("button[data-row]");
    await expect(rows).toHaveCount(4);
    const rudder = panel(page).locator('button[data-row="rudder_port"]');
    await expect(rudder).toContainText("strut");
    await expect(rudder).toContainText("rake_port");
    await rudder.click();
    await expect(title(page)).toHaveText("rudder_port");
    await expect(steps(page)).toHaveText(["Craft", "Struts", "rudder_port"]);
  });

  await test.step("Mass of the MiniPOC: the body only, and the total is the body", async () => {
    await row(page, "Mass").click();
    await expect(title(page)).toHaveText("Mass");
    // no point mass: the table of Mass has the body only, and the note does not say that a
    // point mass has no inertia of its own
    await expect(panel(page).locator("button[data-row]")).toHaveCount(1);
    await expect(panel(page).locator(".ledger-note")).toHaveText(TOTAL_LINE);
    await expect(ledgerRows(page).locator(".ledger-name")).toHaveText(["body"]);
    await expect(ledgerRows(page).locator(".ledger-mass")).toHaveText(
      "55.540 kg",
    );
    await expect(totalOf(page, "mass").locator("td")).toHaveText("55.540 kg");
    await expect(totalOf(page, "cg").locator("td")).toHaveText([
      "0.7940",
      "0.0000",
      "-0.1850",
    ]);
    // the totals are the body: the principal axes are the body axes
    await expect(
      totalOf(page, "axis.2").locator("td:not([data-total])"),
    ).toHaveText(["0.0000", "0.0000", "1.0000"]);
  });

  await test.step("the body is the first row of Mass: its card has the values of the body, the view draws its marks and the ribbon has Fit", async () => {
    await panel(page).locator('button[data-row="body"]').click();
    await expect(title(page)).toHaveText("body");
    await expect(steps(page)).toHaveText(["Craft", "Mass", "body"]);
    await expect(
      tree(page).locator('[data-row="mass/body"][aria-selected="true"]'),
    ).toHaveCount(1);
    await expect(panel(page).locator('[data-row="mass"]')).toContainText(
      "55.54 kg",
    );
    // the view draws the marks of the body (its layer is off): Fit is a tool
    await expect
      .poll(() => page.evaluate(() => (window as any).__studio.marks))
      .toEqual(["body"]);
    const ribbon = page.locator('[data-area="ribbon"]');
    await expect(
      ribbon.getByRole("button", { name: "Fit", exact: true }),
    ).toHaveCount(1);
  });

  await test.step("a radar and a propeller have the card of their values", async () => {
    const kinds: [string, string, string, string][] = [
      ["Sensors", "radar_port", "RADAR", "radar"],
      ["Propulsion", "prop_port", "PROPELLER", "propeller"],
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
        groupOf(page, "values").locator("[data-row]").first(),
      ).toBeVisible();
      await expect(groupOf(page, "totals")).toHaveCount(0);
      await expect(groupOf(page, "mass-on")).toHaveCount(0);
    }
  });
});

test("the card of Mass on the small craft: the body and the point mass with mass, place and frame, the totals of the message and the line of text; keys only on the ledger; the pod has Mass on its frame", async ({
  page,
}) => {
  await openedMass(page);

  await test.step("the card of Mass: the ledger, the totals, the cards of the point mass and of the body", async () => {
    await row(page, "Mass").click();
    await expect(title(page)).toHaveText("Mass");
    await expect(ledgerRows(page).locator(".ledger-name")).toHaveText([
      "body",
      "ballast",
    ]);
    const body = ledgerRows(page).nth(0);
    await expect(body.locator(".ledger-mass")).toHaveText("12.000 kg");
    await expect(body.locator(".ledger-place")).toHaveText(
      "0.0000, 0.0000, -0.1000",
    );
    await expect(body.locator(".ledger-frame")).toHaveText("body");
    const ballast = ledgerRows(page).nth(1);
    await expect(ballast.locator(".ledger-mass")).toHaveText("2.000 kg");
    await expect(ballast.locator(".ledger-place")).toHaveText(
      "0.1000, 0.0000, -0.2000",
    );
    // the name of a row for a screen reader says each number with its label
    await expect(ballast).toHaveAttribute(
      "aria-label",
      "ballast: mass 2.000 kg, place x 0.1000, y 0.0000, z -0.2000 m, frame body",
    );
    // the totals: the numbers of the message
    await expect(totalOf(page, "mass").locator("td")).toHaveText("14.000 kg");
    await expect(totalOf(page, "cg").locator("td")).toHaveText([
      "0.0143",
      "0.0000",
      "-0.1143",
    ]);
    // the ledger has a point mass: the note says first that a point mass has no inertia
    await expect(panel(page).locator(".ledger-note")).toHaveText(
      `${NO_INERTIA} ${TOTAL_LINE}`,
    );
    // a click on a row selects the mass item
    await ballast.click();
    await expect(steps(page)).toHaveText(["Craft", "Mass", "ballast"]);
    await expect(title(page)).toHaveText("ballast");
    await expect(ribbonWord(page)).toHaveText("POINT MASS");
    await expect(panel(page).locator("header")).toContainText("point mass");
    await expect(foot(page).locator(".foot-name")).toHaveText("ballast");
    // the card of a point mass: its values, the line of no inertia, the totals of the craft
    await expect(panel(page).locator('[data-row="mass"]')).toContainText(
      "2 kg",
    );
    await expect(panel(page).locator(".mass-note")).toHaveText(NO_INERTIA);
    await expect(totalOf(page, "mass").locator("td")).toHaveText("14.000 kg");
    // the card of the body: its values and the totals, no line of no inertia
    await tree(page).locator('[data-row="mass/body"]').click();
    await expect(title(page)).toHaveText("body");
    await expect(ribbonWord(page)).toHaveText("BODY");
    await expect(panel(page).locator('[data-row="mass"]')).toContainText(
      "12 kg",
    );
    await expect(totalOf(page, "mass").locator("td")).toHaveText("14.000 kg");
    await expect(panel(page).locator(".mass-note")).toHaveCount(0);
  });

  await test.step("keys only: the rows of the ledger take the focus with Tab and select with Enter", async () => {
    await row(page, "Mass").click();
    await toggleOf(groupOf(page, "items")).focus();
    await page.keyboard.press("Tab");
    await expect(ledgerRows(page).nth(0)).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(ledgerRows(page).nth(1)).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(title(page)).toHaveText("ballast");
    await expect(steps(page)).toHaveText(["Craft", "Mass", "ballast"]);
  });

  await test.step('the card of the pod has "Mass on its frame" with one row that selects the point mass; a part on the joint has no such group', async () => {
    await row(page, "Pods").click();
    await row(page, "pod").click();
    await expect(title(page)).toHaveText("pod");
    const masses = groupOf(page, "mass-on");
    await expect(masses.locator("h3")).toContainText("Mass on its frame");
    await expect(masses.locator("[data-mass]")).toHaveText([
      /ballast\s*point mass/,
    ]);
    await expect(panel(page).locator('[data-group="totals"]')).toHaveCount(0);
    await masses.locator('[data-mass="ballast"]').click();
    await expect(title(page)).toHaveText("ballast");
    await expect(steps(page)).toHaveText(["Craft", "Mass", "ballast"]);
    await row(page, "wing").click();
    await expect(title(page)).toHaveText("wing");
    await expect(groupOf(page, "mass-on")).toHaveCount(0);
  });
});

test("a check row is one line with its mark from the server; a row that is not good shows its limit and message", async ({
  page,
}) => {
  const check = (change: Partial<Check>): Check => ({
    name: "normals",
    state: "good",
    mark: "checked",
    value: 1,
    limit: "<= 2",
    thing: "front_foil",
    message: "the normals are good",
    ...change,
  });
  const record = [
    ...recorded("minipoc"),
    {
      message: madeSolve([
        check({}),
        check({
          name: "ring_aspect",
          state: "error",
          mark: "fault",
          value: 5,
          limit: "<= 4.04",
          message: "a test fault",
        }),
      ]),
      frames: [],
    },
  ];
  const { open, send } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, record.length);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 9);
  await row(page, "front_foil").click();
  await expect(title(page)).toHaveText("front_foil");
  const rows = groupOf(page, "checks").locator("[data-check]");
  await expect(rows).toHaveCount(2);
  // a good row: one line; its limit and its message are its hover text
  const good = rows.filter({ hasText: "normals" });
  await expect(good.locator(".check-more")).toHaveCount(0);
  await expect(good).toHaveAttribute(
    "title",
    "limit <= 2\nthe normals are good",
  );
  expect((await good.boundingBox())!.height).toBeLessThanOrEqual(30);
  await expect(good.locator("[data-mark]")).toHaveAttribute(
    "data-mark",
    "checked",
  );
  // the failed row: the mark of the server, and its limit and message under it
  const failed = rows.filter({ hasText: "ring_aspect" });
  await expect(failed.locator("[data-mark]")).toHaveAttribute(
    "data-mark",
    "fault",
  );
  await expect(failed.locator(".check-more")).toHaveText([
    "limit <= 4.04",
    "a test fault",
  ]);
});
