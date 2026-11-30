// The standard pictures of the studio page (design 15 of the page redesign), in a headless
// Chrome (channel "chrome") on the page of running studio servers. Each slice takes them and
// shows them to Denis; the next slice is compared with them.
//
//   node studio/web/scripts/pictures.mjs --url <page url> --fault-url <page url> --out <folder>
//        [--gl hardware|software]
//
// `--url`: the page of a craft that builds (the MiniPOC). `--fault-url`: the page of a craft
// with an error of the text (a copy of the MiniPOC with a wrong key). Give each url with
// `?gl=webgl2` to draw with WebGL2. The pictures, at 1600 x 900 (the last at 1280 x 800):
//
//   01-open.png       --url        the open craft, nothing selected
//   02-part.png       --url        the part rudder_port selected from the tree
//   03-reference.png  --url        the first reference of the tree selected
//   04-group.png      --url        the group Mesh selected
//   05-fault.png      --fault-url  the open craft with the error: the text card is open at it
//   06-text.png       --url        rudder_port selected and the text card open (F8)
//   07-not-good.png   --fault-url  the open list of the state chip
//   08-small.png      --url        1280 x 800: rudder_port selected and the text card open
//
// `--gl hardware` (the default) launches Chrome with the GPU flags and refuses the run when the
// GL renderer is SwiftShader (a software rasteriser), as scripts/measure_page.mjs does.
// `--gl software`: Chrome with no flag (SwiftShader), for a machine with no GPU. The script
// prints the GL renderer, each request to another host, and each console error of the page.
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";

const LIMIT_MS = 180_000;
const LARGE = { width: 1600, height: 900 };
const SMALL = { width: 1280, height: 800 };
/** The part of the pictures of a part (MiniPOC) and the piece that holds it in the tree. */
const PIECE = "aft";
const PART = "rudder_port";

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
    out: { type: "string" },
    gl: { type: "string", default: "hardware" },
  },
});
if (!args.url || !args["fault-url"] || !args.out)
  throw new Error("give --url, --fault-url and --out");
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
  await refuseSoftware(page);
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
} finally {
  await browser.close();
}

/** A new page of `url` at the size `size`, with the view drawn (or, with `fault`, the text card
 *  open at the error), no job that waits or runs, and the fonts loaded. */
async function opened(url, size, fault = false) {
  const page = await browser.newPage({ viewport: size });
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

/** Throw when the GL renderer of `page` is SwiftShader and the run is not `--gl software`. */
async function refuseSoftware(page) {
  const renderer = await page.evaluate(() => {
    const context = document.createElement("canvas").getContext("webgl2");
    if (context === null) return null;
    const info = context.getExtension("WEBGL_debug_renderer_info");
    return context.getParameter(
      info ? info.UNMASKED_RENDERER_WEBGL : context.RENDERER,
    );
  });
  console.log(`GL ${args.gl}: ${renderer}`);
  if (args.gl === "hardware" && /swiftshader/i.test(renderer ?? "swiftshader"))
    throw new Error(
      `the GL renderer is ${renderer}: a software rasteriser, not the GPU. ` +
        "Run with --gl software to keep such a run under its own name.",
    );
}

/** The tree card of `page`. */
function tree(page) {
  return page.locator('[data-panel="tree"]');
}

/** The row `name` of the tree (a group or a piece: its name is its whole label). */
function row(page, name) {
  return tree(page).getByRole("treeitem", { name, exact: true });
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
  // the name of a thing row ends with the word of its mark
  await tree(page)
    .getByRole("treeitem", { name: new RegExp(`^${PART}\\b`) })
    .click();
  await fit(page);
}

/** Take the picture `name`.png with the pointer out of the view, with no hover and with no
 *  focus. */
async function shot(page, name) {
  await page.mouse.move(4, 4);
  await page.evaluate(() => document.activeElement?.blur()); // no focus ring of a click
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${out}/${name}.png` });
  console.log(name);
}
