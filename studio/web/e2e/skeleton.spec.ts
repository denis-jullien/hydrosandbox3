// The end-to-end tests on a real studio server (playwright.server.config.ts, project "server"):
// the server of a copy of the small craft (e2e/serve_copy.mjs), with an empty store folder, on
// the WebGL2 back end. The tests run in their order on one server: each save writes the craft
// file of the copy, never a file of the repository.
// 1. The picture of the real server: the tree with its four sections and the row of the kept
//    results of the empty store, the parts drawn, the reference hull.stl read and drawn, a part
//    picked in the tree; with no job, the view draws no frame while idle.
// 2. A save of the craft file with another mass: the page shows the new mass.
// 3. A move of the slider of mass_kg: the server writes small.params.json, and no other file.
// 4. A save with an error: the band names the file, and the row of the list of the state chip
//    gives the line; the good text again: no band.
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { framesOf, noJob } from "./replay.ts";
import { COPIES } from "./serve_copy.mjs";

// the tests change the files of one copy in their order: a failed test stops the next ones
test.describe.configure({ mode: "serial" });

/** The folder of the small craft in the repository: the source of the copy (read only). */
const SMALL = join(
  dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "server",
  "tests",
  "data",
  "small",
);
/** The copy of the small craft that the server of the config serves. */
const COPY = join(COPIES, "small");
const CRAFT = join(COPY, "small.py");
const PARAMS = join(COPY, "small.params.json");
/** The parts of the small craft: wing, strut, stay and pod. */
const PARTS = 4;
/** The words of the row of the kept results with an empty store (documents.py `NO_RESULT`). */
const NO_RESULT = "the store has no kept result of this craft";

const treeOf = (page: Page) => page.locator('[data-panel="tree"]');
const bandOf = (page: Page) =>
  page.locator('[data-area="header"] [role="status"]');
const massField = (page: Page) =>
  page.locator('[data-panel="params"] [data-param="mass_kg"] input');

/** Open the page and wait until the view holds all parts and a frame came after them. */
async function opened(page: Page) {
  await page.goto("/?gl=webgl2");
  await page.waitForFunction(
    (parts) =>
      (window as any).__studio?.drawnParts === parts &&
      (window as any).__studio.frames > 0,
    PARTS,
    { timeout: 60_000 },
  );
}

/** Each file of `folder` (also in its folders) and the digest of its bytes. The load of the
 *  craft file compiles its text and imports no file, so Python writes no `__pycache__`
 *  beside it: each file counts. */
function filesOf(folder: string): Record<string, string> {
  const files: Record<string, string> = {};
  for (const entry of readdirSync(folder, {
    recursive: true,
    withFileTypes: true,
  })) {
    const path = join(entry.parentPath, entry.name);
    if (!entry.isFile()) continue;
    files[relative(folder, path)] = createHash("sha256")
      .update(readFileSync(path))
      .digest("hex");
  }
  return files;
}

test("the picture of the real server: four sections, the parts drawn, the row of the empty store, the reference read; a part picked in the tree shows its card; with no job, no frame while idle", async ({
  page,
}) => {
  await opened(page);
  expect(await page.evaluate(() => (window as any).__studio.backend)).toBe(
    "webgl2",
  );
  const tree = treeOf(page);
  await expect(tree.locator('[role="treeitem"][aria-level="1"]')).toHaveText([
    /^\s*SOURCES\s*$/,
    /^\s*CRAFT\s*$/,
    /^\s*SOLVE\s*$/,
    /^\s*RESULTS\s*$/,
  ]);
  await expect(page.locator('[data-area="header"] h1')).toHaveText("small");
  // the reference hull.stl: the server reads it and the page draws it
  await expect
    .poll(() => page.evaluate(() => (window as any).__studio.drawn), {
      timeout: 30_000,
    })
    .toContain("references.hull");
  // the store folder is empty: the job of the kept results says so in the row
  await expect(tree.locator('[data-row="results"]')).toHaveAttribute(
    "title",
    new RegExp(NO_RESULT),
    { timeout: 30_000 },
  );
  // Foils is open at the first tree: a click on the wing selects it
  await tree.locator('[data-row="foils/wing"]').click();
  await expect(
    page.locator('[data-panel="selection"] [data-card-title]'),
  ).toHaveText("wing");
  await expect(page.locator('[data-area="foot"]')).toContainText("wing");
  await expect
    .poll(() => page.evaluate(() => (window as any).__studio.selection))
    .toEqual({ things: ["wing"], from: "tree" });
  // the jobs of the real server end and leave the card; then the view draws no frame while
  // idle (frames on demand). The sign that the job messages came: the work of the two jobs
  // (the reference drawn, the row of the kept results with its words).
  await noJob(page, () =>
    page.evaluate(
      (words) =>
        (window as any).__studio.drawn.includes("references.hull") &&
        (
          document
            .querySelector('[data-panel="tree"] [data-row="results"]')
            ?.getAttribute("title") ?? ""
        ).includes(words),
      NO_RESULT,
    ),
  );
  await page.waitForTimeout(300); // the frames of the change of the card
  const before = await framesOf(page);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(before);
});

test("a save of the craft file with another mass: the page shows the new mass", async ({
  page,
}) => {
  await opened(page);
  await expect(massField(page)).toHaveValue("12.00");
  const text = readFileSync(CRAFT, "utf-8");
  const changed = text.replace(
    'p.number("mass_kg", 12.0',
    'p.number("mass_kg", 13.0',
  );
  expect(changed).not.toBe(text);
  writeFileSync(CRAFT, changed);
  await expect(massField(page)).toHaveValue("13.00", { timeout: 30_000 });
  // the body has the new mass
  await treeOf(page).locator('[data-row="mass"]').click();
  await treeOf(page).locator('[data-row="mass/body"]').click();
  await expect(
    page.locator('[data-panel="selection"] [data-row="mass"]'),
  ).toContainText("13 kg");
});

test("a move of the slider of mass_kg writes small.params.json in the copy and no other file", async ({
  page,
}) => {
  await opened(page);
  expect(existsSync(PARAMS)).toBe(false);
  // the value before the drag: the drag goes to the right, so the written value is larger
  const start = Number(await massField(page).inputValue());
  const slider = page
    .locator('[data-panel="params"] [data-param="mass_kg"]')
    .getByRole("slider");
  const thumb = (await slider.boundingBox())!;
  const y = thumb.y + thumb.height / 2;
  await page.mouse.move(thumb.x + thumb.width / 2, y);
  await page.mouse.down();
  for (let k = 1; k <= 4; k += 1)
    await page.mouse.move(thumb.x + thumb.width / 2 + 10 * k, y);
  await page.mouse.up();
  // the last value of the slider is in the file, and the field shows it (two decimals)
  await expect.poll(() => existsSync(PARAMS), { timeout: 30_000 }).toBe(true);
  const written = () => {
    const file = JSON.parse(readFileSync(PARAMS, "utf-8"));
    return file.sets[file.use].mass_kg as number;
  };
  await expect
    .poll(
      async () =>
        written() > start &&
        Math.abs(Number(await massField(page).inputValue()) - written()) <=
          0.005,
      { timeout: 30_000 },
    )
    .toBe(true);
  // nothing beside the craft file but the params file, since the copy was made: the files of
  // the copy are the files of the folder of the repository (the craft file of the copy holds
  // the change of the test before)
  const source = filesOf(SMALL);
  const after = filesOf(COPY);
  expect(Object.keys(after).sort()).toEqual(
    [...Object.keys(source), "small.params.json"].sort(),
  );
  for (const name of Object.keys(source))
    if (name !== "small.py") expect(after[name]).toBe(source[name]);
});

test("a save with an error shows the band that names the file, and the list of the state chip gives the line of the error; the good text removes the band", async ({
  page,
}) => {
  await opened(page);
  await expect(bandOf(page)).toHaveCount(0);
  const good = readFileSync(CRAFT, "utf-8");
  const bad = good.replace(
    "(0.0, 0.0, 0.3), (0.0, 1.0, 0.0)",
    "(0.0, 0.0, 0.3), (0.0, 1.0)",
  );
  expect(bad).not.toBe(good);
  writeFileSync(CRAFT, bad);
  await expect(bandOf(page)).toContainText("old: small.py has 1 error", {
    timeout: 30_000,
  });
  // the state chip lists the error with its line, then the warning of the craft that the page
  // still shows (the free tip of the strut stay of the small craft: not a bad item)
  const chip = page.locator('[data-area="header"] [data-state-chip]');
  await expect(chip.getByRole("button")).toHaveText("1 not good");
  await chip.getByRole("button").click();
  const row = page.locator('[data-panel="not-good"] [data-not-good-row]');
  await expect(row).toHaveCount(2);
  await expect(row.nth(0)).toContainText(
    "InvalidDefinition in small.py line 16",
  );
  await expect(row.nth(1)).toContainText("warning on stay");
  await page.keyboard.press("Escape");

  writeFileSync(CRAFT, good);
  await expect(bandOf(page)).toHaveCount(0, { timeout: 30_000 });
  await expect(chip.getByRole("button")).not.toHaveText("1 not good");
});
