// The standard pictures of the studio page (design 15 of the page redesign), in a headless
// Chrome (channel "chrome") on the page of running studio servers. Each slice takes them and
// shows them to Denis; the next slice is compared with them.
//
//   node studio/web/scripts/pictures.mjs --url <page url> --fault-url <page url>
//        --mass-url <page url> --out <folder> [--gl hardware|software]
//
// `--url`: the page of a craft that builds (the MiniPOC). `--fault-url`: the page of a craft
// with an error of the text (a copy of the MiniPOC with a wrong key). `--mass-url`: the page of
// a craft with point masses and a radar (tests/craft/data/guide/cat_mass.yaml). Give each url
// with `?gl=webgl2` to draw with WebGL2. The pictures, at 1600 x 900 (08 at 1280 x 800; 14 is
// a part of the window):
//
//   01-open.png       --url        the open craft, nothing selected
//   02-part.png       --url        the part rudder_port selected from the tree
//   03-reference.png  --url        the first reference of the tree selected
//   04-group.png      --url        the group Mesh selected
//   05-fault.png      --fault-url  the open craft with the error: the text card is open at it
//   06-text.png       --url        rudder_port selected and the text card open (F8)
//   07-not-good.png   --fault-url  the open list of the state chip
//   08-small.png      --url        1280 x 800: rudder_port selected and the text card open
//   09-mass.png       --mass-url   the group Mass selected: the ledger and the mass marks
//   10-point-mass.png --mass-url   the point mass rudder_mass_port selected
//   11-propulsion.png --url        the layer "Mass and sensors" on and the propeller prop_port
//                                  selected
//   12-cube-top.png   --url        the Top view, after a click on the face Top of the view cube
//   13-grid.png       --mass-url   the open craft in the 3/4 view: the grid and the axis lines
//   14-triad.png      --url        the view cube and the triad of the body axes in the 3/4
//                                  view, at 3 times their size (a device pixel ratio of 3)
//   15-piece-tab.png  --mass-url   the tab of the piece aft (the tool Open in tab with
//                                  rudder_port selected): the part rudder is selected
//   16-placement.png  --mass-url   the tab of the piece aft: the row Placement selected
//
// `--gl hardware` (the default) launches Chrome with the GPU flags and refuses the run when the
// GL renderer is a software rasteriser (SwiftShader, llvmpipe, softpipe, a "Software"
// renderer: renderer.mjs), as scripts/measure_viewer.mjs does.
// `--gl software`: Chrome with no flag (SwiftShader), for a machine with no GPU. The script
// prints the GL renderer, each request to another host, and each console error of the page.
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";
import { refuseSoftware, rendererOf } from "./renderer.mjs";

const LIMIT_MS = 180_000;
const LARGE = { width: 1600, height: 900 };
const SMALL = { width: 1280, height: 800 };
/** The device pixel ratio of picture 14 and the margin about the cube and the triad, CSS
 *  pixels. */
const CLOSE = 3;
const CLOSE_MARGIN = 8;
/** The part of the pictures of a part (MiniPOC) and the piece that holds it in the tree. The
 *  catamaran cat_mass has the same piece and part: they open its piece tab (15, 16). */
const PIECE = "aft";
const PART = "rudder_port";
/** The count of the parts of the piece `PIECE` of cat_mass (rudder and elevator): its tab
 *  draws them (pictures 15 and 16). */
const MASS_PIECE_PARTS = 2;
/** The point mass of picture 10 (cat_mass) and the propeller of picture 11 (MiniPOC). */
const POINT_MASS = "rudder_mass_port";
const PROPELLER = "prop_port";

/** The flags of Chrome for the GL of the GPU in a headless run. */
const HARDWARE_FLAGS = [
  "--enable-gpu",
  "--ignore-gpu-blocklist",
  "--use-angle=gl",
];

const { values: args } = parseArgs({
  options: {
    url: { type: "string" },
    "fault-url": { type: "string" },
    "mass-url": { type: "string" },
    out: { type: "string" },
    gl: { type: "string", default: "hardware" },
  },
});
if (!args.url || !args["fault-url"] || !args["mass-url"] || !args.out)
  throw new Error("give --url, --fault-url, --mass-url and --out");
if (args.gl !== "hardware" && args.gl !== "software")
  throw new Error(`gl must be hardware or software, not ${args.gl}`);
const out = resolve(args.out);
mkdirSync(out, { recursive: true });

const browser = await chromium.launch({
  channel: "chrome",
  args: args.gl === "hardware" ? HARDWARE_FLAGS : [],
});
try {
  const page = await opened(args.url, LARGE);
  await refuseSoftwareOf(page);
  await shot(page, "01-open");
  await pickPart(page);
  await shot(page, "02-part");
  await page.keyboard.press("F8");
  await page.waitForSelector('[data-panel="text"] .cm-selected-thing', {
    timeout: LIMIT_MS,
  });
  await fit(page);
  await shot(page, "06-text");
  await page.keyboard.press("F8"); // the text card closes
  await row(page, "References").click();
  const reference = tree(page).locator('[role="treeitem"][aria-level="3"]');
  console.log(
    "reference row:",
    await reference.first().getAttribute("aria-label"),
  );
  await reference.first().click();
  await fit(page);
  await shot(page, "03-reference");
  await row(page, "References").click(); // it closes: Mesh is in view
  await row(page, "Mesh").click();
  await fit(page);
  await shot(page, "04-group");
  await page.close();

  const fault = await opened(args["fault-url"], LARGE, true);
  await shot(fault, "05-fault");
  await fault.locator("[data-state-chip]").getByRole("button").click();
  await fault.waitForSelector('[data-panel="not-good"]', { timeout: LIMIT_MS });
  await shot(fault, "07-not-good");
  await fault.close();

  const small = await opened(args.url, SMALL);
  await pickPart(small);
  await small.keyboard.press("F8");
  await small.waitForSelector('[data-panel="text"] .cm-selected-thing', {
    timeout: LIMIT_MS,
  });
  await fit(small);
  await shot(small, "08-small");
  await small.close();

  const mass = await opened(args["mass-url"], LARGE);
  await shot(mass, "13-grid");
  await row(mass, "Mass").click();
  await fit(mass); // the craft and the marks that show, in the area that the panel leaves
  await shot(mass, "09-mass");
  await thing(mass, POINT_MASS).click();
  await fit(mass);
  await shot(mass, "10-point-mass");
  await mass.close();

  const propulsion = await opened(args.url, LARGE);
  await propulsion.getByRole("button", { name: /^Layers/ }).click();
  await propulsion.getByRole("switch", { name: "Mass and sensors" }).click();
  await propulsion.keyboard.press("Escape"); // the layers card closes
  await row(propulsion, "Propulsion").click();
  await thing(propulsion, PROPELLER).click();
  await fit(propulsion);
  await shot(propulsion, "11-propulsion");
  await propulsion.close();

  const cube = await opened(args.url, LARGE);
  const top = await cube.evaluate(() => window.__studio.cube.faceAt("z"));
  await cube.mouse.click(top.x, top.y);
  await cube.waitForFunction(
    () => window.__studio.cube.atTarget() === "z",
    null,
    { timeout: LIMIT_MS },
  );
  await shot(cube, "12-cube-top");
  await cube.close();

  const piece = await opened(args["mass-url"], LARGE);
  await row(piece, PIECE).click();
  await thing(piece, PART).click();
  await piece
    .locator('[data-area="ribbon"]')
    .getByRole("button", { name: "Open in tab", exact: true })
    .click();
  await piece.waitForFunction(
    (count) => window.__studio.drawnParts === count,
    MASS_PIECE_PARTS,
    { timeout: LIMIT_MS },
  );
  await fit(piece);
  await shot(piece, "15-piece-tab");
  await row(piece, "Placement").click();
  await shot(piece, "16-placement");
  await piece.close();

  const close = await opened(args.url, LARGE, false, CLOSE);
  const area = await close.evaluate(() => window.__studio.cube.rect());
  await shot(close, "14-triad", {
    x: area.x - CLOSE_MARGIN,
    y: area.y - CLOSE_MARGIN,
    width: area.w + 2 * CLOSE_MARGIN,
    height: area.h + 2 * CLOSE_MARGIN,
  });
  await close.close();
} finally {
  await browser.close();
}

/** A new page of `url` at the size `size` and the device pixel ratio `ratio`, with the view
 *  drawn (or, with `fault`, the text card open at the error), no job that waits or runs, and
 *  the fonts loaded. */
async function opened(url, size, fault = false, ratio = 1) {
  const page = await browser.newPage({
    viewport: size,
    deviceScaleFactor: ratio,
  });
  const host = new URL(url).host;
  page.on("request", (request) => {
    const at = new URL(request.url());
    if (!["data:", "blob:"].includes(at.protocol) && at.host !== host)
      console.log("request to another host:", request.url());
  });
  page.on("console", (message) => {
    if (message.type() === "error")
      console.log("console error:", message.text());
  });
  page.on("pageerror", (error) => console.log("page error:", error.message));
  await page.goto(url);
  if (fault)
    await page.waitForSelector('[data-panel="text"] .cm-error-line', {
      timeout: LIMIT_MS,
    });
  else
    await page.waitForFunction(() => window.__studio?.drawnParts > 0, null, {
      timeout: LIMIT_MS,
      polling: 100,
    });
  await page.waitForFunction(
    () =>
      !document.querySelector(
        '[data-panel="jobs"] [data-job][data-state="running"], [data-panel="jobs"] [data-job][data-state="waiting"]',
      ),
    null,
    { timeout: LIMIT_MS, polling: 200 },
  );
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(1500); // the first view fits again for each reference
  return page;
}

/** Throw when the GL renderer of `page` is a software rasteriser and the run is not
 *  `--gl software` (renderer.mjs). */
async function refuseSoftwareOf(page) {
  const renderer = await rendererOf(page);
  console.log(`GL ${args.gl}: ${renderer}`);
  refuseSoftware(renderer, args.gl, "--gl software");
}

/** The tree card of `page`. */
function tree(page) {
  return page.locator('[data-panel="tree"]');
}

/** The row `name` of the tree (a group or a piece: its name is its whole label). */
function row(page, name) {
  return tree(page).getByRole("treeitem", { name, exact: true });
}

/** The row of the thing `name` of the tree (the name of a thing row can end with the word of
 *  its mark). */
function thing(page, name) {
  return tree(page).getByRole("treeitem", { name: new RegExp(`^${name}\\b`) });
}

/** Fit all of the craft in the free area (the button of the bar of the view). */
function fit(page) {
  return page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
}

/** Select the part `PART` in the tree (its piece is closed at the open), then fit. */
async function pickPart(page) {
  await row(page, PIECE).click();
  await thing(page, PART).click();
  await fit(page);
}

/** Take the picture `name`.png (of the part `clip` of the window, CSS pixels, when given)
 *  with the pointer out of the view, with no hover and with no focus. */
async function shot(page, name, clip) {
  await page.mouse.move(4, 4);
  await page.evaluate(() => document.activeElement?.blur()); // no focus ring of a click
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${out}/${name}.png`, clip });
  console.log(name);
}
