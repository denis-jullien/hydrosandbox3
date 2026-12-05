// SOURCES on the record of the MiniPOC with its references (replayed on a routed websocket):
// each row of a file has an eye, and a file that a part is built from has the mark ▣; the eye
// of a file hides its things in the view; a double click on a file opens its tab, which shows
// only the things of the file, with its placement and its curves in the panel; the close of
// the tab gives the craft tab back with its eyes.
import { expect, test, type Page } from "@playwright/test";
import { openedMinipoc } from "./view_helpers.ts";

test.use({ viewport: { width: 1600, height: 1000 } });

const FRONT = "assets/front_251017_v4.foil";
const AFT = "assets/aft_251017_v5_5cm.foil";
const row = (page: Page, file: string) =>
  page.locator(`[data-row="files/${file}"]`);
const drawn = (page: Page): Promise<string[]> =>
  page.evaluate(() => (window as any).__studio.drawn);

test("SOURCES: the eye and the mark of each file; the eye of the aft file hides its parts; the tab of the front file shows its parts, its placement and its curves; its close keeps the eye and the selection of the craft tab", async ({
  page,
}) => {
  await openedMinipoc(page);
  await page.waitForFunction(
    () => (window as any).__studio.drawn.length === 11,
  );

  await test.step("the row of a built file has its mark and an eye", async () => {
    await expect(row(page, FRONT).locator("[data-built]")).toHaveText("▣");
    await expect(row(page, FRONT).locator("[data-eye]")).toHaveAttribute(
      "aria-label",
      `${FRONT}: shown in the view`,
    );
    await expect(
      row(page, "assets/MINIPOC_2m_cut.stl").locator("[data-built]"),
    ).toHaveCount(0);
    await expect(
      row(page, "assets/MINIPOC_2m_cut.stl").locator("[data-eye]"),
    ).toHaveCount(1);
  });

  await test.step("the eye of the aft file off: no elevator and no rudder in the view", async () => {
    await row(page, AFT).locator("[data-eye]").click();
    await expect(row(page, AFT).locator("[data-eye]")).toHaveAttribute(
      "aria-label",
      `${AFT}: hidden in the view`,
    );
    await expect
      .poll(() => drawn(page))
      .toEqual([
        "front_foil",
        "front_strut_port",
        "front_strut_stbd",
        "pod_stbd",
        "pod_port",
        "references.minipoc_surfaces_and_points",
        "references.MINIPOC_2m_cut",
      ]);
    // the eye selects nothing
    await expect(page.locator('[data-panel="selection"]')).toHaveCount(0);
  });

  await test.step("a double click on the front file opens its tab: its parts alone, the placement and the four curves in the panel", async () => {
    await page.locator('[data-row="foils/front_foil"]').click();
    await row(page, FRONT).locator(".label").dblclick();
    const tab = page.getByRole("tab", { name: "front_251017_v4.foil" });
    await expect(tab).toHaveAttribute("aria-selected", "true");
    await expect(page.getByRole("tab")).toHaveCount(2);
    await expect
      .poll(() => page.evaluate(() => (window as any).__studio.tab))
      .toBe(FRONT);
    await expect
      .poll(() => drawn(page))
      .toEqual(["front_foil", "front_strut_port", "front_strut_stbd"]);
    const panel = page.locator('[data-panel="selection"]');
    await expect(panel).toContainText(
      "origin (0.86759, -0.372125, -0.04861) m, body axes",
    );
    await expect(panel.locator("[data-curve]")).toHaveCount(4);
    await expect(panel.locator("[data-section]").first()).toBeVisible();
  });

  await test.step("the close gives the craft tab back with the eye of the aft file still off", async () => {
    await page
      .getByRole("button", {
        name: "Close the tab front_251017_v4.foil",
      })
      .click();
    await expect(page.getByRole("tab")).toHaveCount(0);
    await expect
      .poll(() => page.evaluate(() => (window as any).__studio.tab))
      .toBe(null);
    await expect(row(page, AFT).locator("[data-eye]")).toHaveAttribute(
      "aria-label",
      `${AFT}: hidden in the view`,
    );
    // the clicks of the double click did not change the selection of the craft tab
    expect(
      await page.evaluate(() => (window as any).__studio.selection.things),
    ).toEqual(["front_foil"]);
    const names = await drawn(page);
    expect(names.some((name) => /^(elevator|rudder)_/.test(name))).toBe(false);
    expect(names).toContain("front_foil");
  });
});
