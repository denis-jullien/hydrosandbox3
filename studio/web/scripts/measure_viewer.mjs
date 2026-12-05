// The browser side of scripts/measure_viewer.py: one page of a running studio server in a
// headless Chrome (channel "chrome"). The Python script sends one JSON command on each line of
// stdin; this script writes one JSON answer on each line of stdout, and nothing else there. The
// times come from the page itself (`window.__studio.times.pictures`: performance.now() values,
// ms from the start of the navigation); the script only reads them, so its poll does not change
// them.
//
//   node scripts/measure_viewer.mjs '{"gl": "hardware", "viewport": [1600, 900]}'
//
// The commands:
//   {"do": "open", "url": U, "limit_ms": L}   open U; wait until the first picture is done
//   {"do": "clock"}                            the clock of the page now: timeOrigin + now()
//   {"do": "settle", "pause_ms": P, "limit_ms": L}
//                                              wait until the newest picture is done, then P
//                                              ms more; then what the page shows (`shown`)
//   {"do": "set", "name": N, "value": V}       a change by the hook of the slider message
//                                              (`__studio.setParam`); `at_ms`: the time of the
//                                              call on the clock of the page
//   {"do": "slider", "name": N, "fraction": F} a click of the pointer on the slider of N, at F
//                                              of its length; `at_ms`: the pointer down
//   {"do": "field", "name": N, "text": T}      type T in the number field of N, then Enter;
//                                              `at_ms`: the key down of Enter
//   {"do": "wait", "above": N, "limit_ms": L}  wait until the first picture above N (the
//                                              least number above N) is done, or a newer
//                                              picture came after its frame
//   {"do": "job", "above": N, "job": "results running", "limit_ms": L}
//                                              wait for the mark of a state of a job of a
//                                              picture above N
//   {"do": "view"}                             the share of the pixels of the last frame of the
//                                              view that are not the background
//   {"do": "craft"}                            the share of `view` with the parts shown, then
//                                              with the layers loft and outlines of all parts
//                                              off (`__studio.layers`), then with them shown
//                                              again: the craft is drawn when the first share
//                                              is larger than the second
//   {"do": "quit"}                             close the browser and stop; the answer has the
//                                              errors since the answer before it
// A picture is done when it has its `complete` (or its `failed`) mark, and the frame after its
// `shape` when it has a shape. Each answer has `pictures` (all entries now), `timeOrigin`,
// `errors` (the console errors and the faults of the page since the last answer, each with the
// time of the page) and `timeout` for a wait that passed its limit.
//
// `gl`: "hardware" (the default) launches Chrome with the GPU flags and the flags of WebGPU
// (as the project "webgpu" of playwright.server.config.ts), and refuses the run when the GL
// renderer is a software rasteriser (renderer.mjs) or the WebGPU adapter is a fallback
// adapter. "software": Chrome with no flag (SwiftShader), a run for the record under its own
// name. The page chooses its back end (WebGPU when the browser gives an adapter).
import { createInterface } from "node:readline";
import { chromium } from "@playwright/test";
import { isSoftware, refuseSoftware, rendererOf } from "./renderer.mjs";
import { viewPng } from "./view_png.mjs";

const GPU_FLAGS = ["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=gl"];
const WEBGPU_FLAGS = ["--enable-unsafe-webgpu", "--enable-features=Vulkan"];
/** The time between two reads of the marks of the page, ms. */
const POLL_MS = 20;
/** The time between two reads of the mark of a job, ms: the Python script writes a file just
 *  after this wait, so that the write lands while the job runs. */
const JOB_POLL_MS = 5;
/** A pixel is not the background when one of its channels is more than this apart from the
 *  colour `--view-background` (0 to 255). */
const APART = 8;

const args = JSON.parse(process.argv[2] ?? "{}");
const gl = args.gl ?? "hardware";
if (gl !== "hardware" && gl !== "software")
  throw new Error(`gl must be hardware or software, not ${gl}`);
const [width, height] = args.viewport ?? [1600, 900];

const browser = await chromium.launch({
  channel: "chrome",
  args: gl === "hardware" ? [...GPU_FLAGS, ...WEBGPU_FLAGS] : [],
});
const page = await browser.newPage({ viewport: { width, height } });
/** The errors of the page since the last answer. */
let errors = [];
/** The time of the page now, ms from its time origin; null before the first page. */
async function pageNow() {
  try {
    return await page.evaluate(() => performance.now());
  } catch {
    return null;
  }
}
page.on("console", (message) => {
  if (message.type() === "error") errors.push({ text: message.text() });
});
page.on("pageerror", (error) => errors.push({ text: String(error) }));
page.on("crash", () => errors.push({ text: "the page crashed" }));
await page.goto("about:blank");

/** Write one answer line; the errors go with it. */
function answer(value) {
  process.stdout.write(JSON.stringify({ ...value, errors }) + "\n");
  errors = [];
}

/** The marks of the page now, with the time origin of the page. */
function marks() {
  return page.evaluate(() => ({
    timeOrigin: performance.timeOrigin,
    pictures: window.__studio?.times
      ? JSON.parse(JSON.stringify(window.__studio.times.pictures))
      : [],
  }));
}

/** Poll the marks until `done(pictures)` gives a word (why the wait ended) or `limit_ms`
 *  passed. */
async function until(done, limit_ms, poll_ms = POLL_MS) {
  const end = Date.now() + limit_ms;
  for (;;) {
    const got = await marks();
    const ended = done(got.pictures);
    if (ended) return { ...got, timeout: false, ended };
    if (Date.now() > end) return { ...got, timeout: true, ended: "timeout" };
    await new Promise((resolve) => setTimeout(resolve, poll_ms));
  }
}

/** Why the picture `entry` is done ("complete" or "failed"), or null. A picture with a shape
 *  is done only after the frame of its shape. */
function doneOf(entry) {
  if (entry === undefined) return null;
  if (entry.shape_ms !== null && entry.frame_ms === null) return null;
  if (entry.complete_ms !== null) return "complete";
  if (entry.failed_ms !== null) return "failed";
  return null;
}

/** The back end of the view, the GL renderer and the WebGPU adapter of the page. */
async function backend() {
  const renderer = await rendererOf(page);
  const found = await page.evaluate(async () => {
    const gpu = navigator.gpu;
    const adapter = gpu ? await gpu.requestAdapter() : null;
    return {
      backend: window.__studio?.backend ?? null,
      adapter: adapter && {
        vendor: adapter.info.vendor,
        architecture: adapter.info.architecture,
        fallback: adapter.info.isFallbackAdapter ?? adapter.isFallbackAdapter,
      },
    };
  });
  return { renderer, ...found };
}

/** What the page shows now: the hook `shown`, the text of the number field of each parameter,
 *  the parts that the view draws and the arrays that it draws. */
function shown(rowsOf = []) {
  return page.evaluate((keys) => {
    const studio = window.__studio;
    const { scene, body_mass_kg, params } = studio.shown;
    const fields = Object.fromEntries(
      [...document.querySelectorAll("[data-param]")].map((row) => [
        row.getAttribute("data-param"),
        row.querySelector("input")?.value ?? null,
      ]),
    );
    return {
      scene,
      body_mass_kg,
      params,
      fields,
      rows: Object.fromEntries(
        keys.map((key) => [key, studio.shown.rows(key)]),
      ),
      drawnParts: studio.drawnParts,
      drawnArrays: studio.drawnArrays,
    };
  }, rowsOf);
}

/** Record the time of the page of the next event `type` (capture, the window) whose key is
 *  `key` (any key when null), in `window.__measureAt`. */
function markNext(type, key = null) {
  return page.evaluate(
    ({ type, key }) => {
      window.__measureAt = null;
      window.addEventListener(
        type,
        function mark(event) {
          if (key !== null && event.key !== key) return;
          window.__measureAt = performance.now();
          window.removeEventListener(type, mark, true);
        },
        true,
      );
    },
    { type, key },
  );
}

/** The share of the pixels of the last frame of the view that are not the background. On
 *  WebGPU the frame comes from `viewPng`; on WebGL2 from a screenshot of the canvas (the cards
 *  over it count as not background there). */
async function viewShare() {
  const webgpu =
    (await page.evaluate(() => window.__studio?.backend)) === "webgpu";
  const png = webgpu
    ? await viewPng(page)
    : await page.locator("canvas.view").screenshot();
  return page.evaluate(
    async ({ b64, apart }) => {
      const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
      const bitmap = await createImageBitmap(
        new Blob([bytes], { type: "image/png" }),
      );
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
      const context = canvas.getContext("2d");
      context.drawImage(bitmap, 0, 0);
      const { data } = context.getImageData(0, 0, bitmap.width, bitmap.height);
      const hex = getComputedStyle(document.documentElement)
        .getPropertyValue("--view-background")
        .trim()
        .slice(1);
      const full = hex.length === 3 ? [...hex].map((c) => c + c).join("") : hex;
      const ground = [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
      let off = 0;
      for (let i = 0; i < data.length; i += 4)
        if (
          Math.abs(data[i] - ground[0]) > apart ||
          Math.abs(data[i + 1] - ground[1]) > apart ||
          Math.abs(data[i + 2] - ground[2]) > apart
        )
          off += 1;
      return {
        share: off / (bitmap.width * bitmap.height),
        width: bitmap.width,
        height: bitmap.height,
        background: ground,
      };
    },
    { b64: png.toString("base64"), apart: APART },
  );
}

/** The time limit of a frame after a change of the layers, ms. */
const FRAME_LIMIT_MS = 5000;
/** The time to wait for an empty job card before the craft check (shorter than its 30 s ask). */
const CRAFT_QUIET_LIMIT_MS = 20000;

/** Set the layers loft and outlines of all parts to `on`; wait for the next frame of the
 *  view. */
async function partsShown(on) {
  const frames = await page.evaluate(() => window.__studio.frames);
  await page.evaluate((on) => {
    window.__studio.layers.set("loft", on);
    window.__studio.layers.set("outlines", on);
  }, on);
  await page.waitForFunction((n) => window.__studio.frames > n, frames, {
    timeout: FRAME_LIMIT_MS,
  });
}

/** The share of the view with the parts shown, hidden and shown again (the command `craft`).
 *  The layers loft and outlines must be on before it; they are on after it.
 *  First it waits until the job card has no job row. An ended job leaves the card 5 s after
 *  its end, and that leave moves the view cube: it would change the share between two reads. */
async function craftShares() {
  await page.waitForFunction(
    () =>
      document
        .querySelector('[data-panel="jobs"]')
        ?.textContent?.includes("no job") === true,
    undefined,
    { timeout: CRAFT_QUIET_LIMIT_MS },
  );
  const before = await page.evaluate(() => ({
    loft: window.__studio.layers.all.loft,
    outlines: window.__studio.layers.all.outlines,
  }));
  if (!before.loft || !before.outlines)
    throw new Error("the layers loft and outlines are not on");
  const shown = (await viewShare()).share;
  await partsShown(false);
  const hidden = (await viewShare()).share;
  await partsShown(true);
  const again = (await viewShare()).share;
  return { shown, hidden, again };
}

answer({ launched: true, gl });
const lines = createInterface({ input: process.stdin });
for await (const line of lines) {
  const command = JSON.parse(line);
  try {
    if (command.do === "open") {
      await page.goto(command.url);
      const got = await until(
        (pictures) => doneOf(pictures[0]),
        command.limit_ms,
      );
      const view = await backend();
      if (gl === "hardware") {
        refuseSoftware(view.renderer, gl, "--gl software");
        if (view.backend === "webgpu" && view.adapter?.fallback)
          throw new Error("the WebGPU adapter is a fallback adapter");
      }
      answer({ ...got, ...view, software: isSoftware(view.renderer) });
    } else if (command.do === "clock") {
      answer({
        page_ms: await page.evaluate(
          () => performance.timeOrigin + performance.now(),
        ),
      });
    } else if (command.do === "settle") {
      const got = await until(
        (pictures) => doneOf(pictures[pictures.length - 1]),
        command.limit_ms,
      );
      await new Promise((resolve) => setTimeout(resolve, command.pause_ms));
      answer({
        ...got,
        ...(await marks()),
        shown: await shown(command.rows ?? []),
      });
    } else if (command.do === "set") {
      const at_ms = await page.evaluate(
        ({ name, value }) => {
          const at = performance.now();
          window.__studio.setParam(name, value);
          return at;
        },
        { name: command.name, value: command.value },
      );
      answer({ at_ms });
    } else if (command.do === "slider") {
      const slider = page.locator(
        `[data-param="${command.name}"] [data-slot="slider"]`,
      );
      const box = await slider.boundingBox();
      if (box === null) throw new Error(`no slider of ${command.name}`);
      await page.mouse.move(
        box.x + command.fraction * box.width,
        box.y + box.height / 2,
      );
      await markNext("pointerdown");
      await page.mouse.down();
      await page.mouse.up();
      answer({ at_ms: await page.evaluate(() => window.__measureAt) });
    } else if (command.do === "field") {
      const field = page.locator(`[data-param="${command.name}"] input`);
      await field.click();
      await field.fill(command.text);
      await markNext("keydown", "Enter");
      await field.press("Enter");
      answer({ at_ms: await page.evaluate(() => window.__measureAt) });
    } else if (command.do === "wait") {
      // the first picture above N, not a later one
      const got = await until((pictures) => {
        const above = pictures.filter((each) => each.picture > command.above);
        if (above.length === 0) return null;
        const entry = above.reduce((a, b) => (b.picture < a.picture ? b : a));
        const done = doneOf(entry);
        if (done !== null) return done;
        // a newer picture came: this one gets no `complete`
        const newer = above.some((each) => each.picture > entry.picture);
        return newer && entry.frame_ms !== null ? "newer" : null;
      }, command.limit_ms);
      answer(got);
    } else if (command.do === "job") {
      const got = await until(
        (pictures) =>
          pictures.some(
            (each) =>
              each.picture > command.above && each.jobs[command.job] != null,
          )
            ? "job"
            : null,
        command.limit_ms,
        JOB_POLL_MS,
      );
      answer(got);
    } else if (command.do === "view") {
      answer({ ...(await viewShare()), page_ms: await pageNow() });
    } else if (command.do === "craft") {
      answer(await craftShares());
    } else if (command.do === "quit") {
      break;
    } else throw new Error(`no command ${command.do}`);
  } catch (error) {
    answer({ error: String(error) });
    break;
  }
}
await browser.close();
answer({ closed: true });
