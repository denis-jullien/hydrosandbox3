// The parameters card on the story of the small craft (replayed on a routed websocket): the card
// is at the top right of the view with a row for each parameter (its name, a number field and
// a slider); a new number sends one `set_param`; the picture of the change shows the new mass
// in the panel of the body and in the card. The card ends above the code card, and the view
// cube is not under it.
import { expect, test, type Page } from "@playwright/test";
import { recorded } from "../src/lib/testing/record.ts";
import { replay } from "./replay.ts";

test.use({ viewport: { width: 1600, height: 1000 } });

/** The gap between the cards, CSS pixels (shell.ts `GAP`). */
const GAP = 8;

const card = (page: Page) => page.locator('[data-panel="params"]');
const row = (page: Page, name: string) =>
  card(page).locator(`[data-param="${name}"]`);
const box = async (page: Page, panelName: string) =>
  (await page
    .locator(`[data-panel="${panelName}"] [data-card]`)
    .boundingBox())!;
type Rect = { x: number; y: number; w: number; h: number };
const overlaps = (
  a: Rect,
  b: { x: number; y: number; width: number; height: number },
) =>
  a.x < b.x + b.width &&
  b.x < a.x + a.w &&
  a.y < b.y + b.height &&
  b.y < a.y + a.h;

test("the parameters card on the story of the small craft: a row for each parameter, a new number sends one set_param, the picture of the change shows the new mass", async ({
  page,
}) => {
  const record = recorded("small");
  const open = recorded("small", 1).length;
  const beforeChange = recorded("small", 5).length;
  const { open: opened, send, sent } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await opened;
  send(0, open);

  // the card at the top right of the view, with the set list and a row for each parameter
  await expect(card(page)).toBeVisible();
  await expect(card(page).locator("[data-params-sets]")).toHaveText(
    /set:\s*\(written values\)/,
  );
  for (const [name, text] of [
    ["mass_kg", "12.00"],
    ["twist_deg", "0.000"],
  ]) {
    await expect(row(page, name).locator("label")).toHaveText(name);
    await expect(row(page, name).locator("input")).toHaveValue(text);
    await expect(row(page, name).getByRole("slider")).toHaveCount(1);
  }
  const params = await box(page, "params");
  expect(Math.abs(params.x + params.width - (1600 - GAP))).toBeLessThanOrEqual(
    1,
  );
  expect(Math.abs(params.width - 300)).toBeLessThanOrEqual(1);
  // the view cube and the body axes are not under the card
  const cube = await page.evaluate(() => (window as any).__studio.cube.rect());
  expect(overlaps(cube, params)).toBe(false);

  // a new number: one set_param at Enter (the loss of the focus after it sends nothing more)
  const field = row(page, "mass_kg").locator("input");
  await field.fill("13");
  await field.press("Enter");
  await field.blur();
  await expect(field).toHaveValue("13.00");
  await expect
    .poll(() => sent.filter((message) => message.type === "set_param"))
    .toEqual([{ type: "set_param", name: "mass_kg", value: 13, set: null }]);

  // a drag of the slider of twist_deg while the change of the mass waits for its picture: the
  // page holds the value and sends nothing
  const setParams = () =>
    sent.filter((message) => message.type === "set_param");
  const thumb = (await row(page, "twist_deg")
    .getByRole("slider")
    .boundingBox())!;
  await page.mouse.move(thumb.x + thumb.width / 2, thumb.y + thumb.height / 2);
  await page.mouse.down();
  for (let k = 1; k <= 10; k += 1)
    await page.mouse.move(
      thumb.x + thumb.width / 2 + 10 * k,
      thumb.y + thumb.height / 2,
    );
  expect(setParams()).toHaveLength(1);
  await page.mouse.up();
  expect(setParams()).toHaveLength(1);

  // the picture of a change (the last step of the story: the server set the mass to 14 and
  // made the params file with the set default in use); then the value of the slider that
  // waits goes
  send(beforeChange, record.length);
  await expect.poll(() => setParams().length).toBe(2);
  const twist = setParams()[1] as {
    name: string;
    value: number;
    set: string | null;
  };
  expect(twist.name).toBe("twist_deg");
  // the set that the card showed at the change: the written values (the server writes it
  // into the set default that the first change made)
  expect(twist.set).toBe(null);
  expect(twist.value).toBeGreaterThan(0);
  expect(twist.value).toBeLessThanOrEqual(3);
  await expect(field).toHaveValue("14.00");
  await expect(card(page).locator("[data-params-sets]")).toHaveText(
    /set:\s*default/,
  );
  // the row Mass opens its rows; then the body
  await page.locator('[data-panel="tree"] [data-row="mass"]').click();
  await page.locator('[data-panel="tree"] [data-row="mass/body"]').click();
  await expect(
    page.locator('[data-panel="selection"] [data-row="mass"]'),
  ).toContainText("14 kg");

  // the code card open: the parameters card ends above it, and the cube is not under a card
  await page.keyboard.press("F8");
  await expect(page.locator('[data-panel="code"]')).toBeVisible();
  const [withCode, code] = [await box(page, "params"), await box(page, "code")];
  expect(withCode.y + withCode.height).toBeLessThanOrEqual(code.y - GAP + 1);
  const cubeNow = await page.evaluate(() =>
    (window as any).__studio.cube.rect(),
  );
  for (const name of ["params", "code", "selection"])
    expect(overlaps(cubeNow, await box(page, name)), name).toBe(false);
});
