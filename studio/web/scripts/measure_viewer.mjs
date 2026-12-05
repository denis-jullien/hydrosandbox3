// The browser side of scripts/measure_viewer.py: one page of a running studio server in a
// headless Chrome (channel "chrome"). The Python script sends one JSON command on each line of
// stdin; this script writes one JSON answer on each line of stdout. The times come from the page
// itself (`window.__studio.times.pictures`: performance.now() values, ms from the start of the
// navigation); the script only reads them, so its poll does not change them.
//
//   node scripts/measure_viewer.mjs '{"gl": "hardware", "viewport": [1600, 900]}'
//
// The commands:
//   {"do": "open", "url": U, "limit_ms": L}  open U; wait for the frame after the first shape
//   {"do": "clock"}                           the clock of the page now: timeOrigin + now()
//   {"do": "idle", "limit_ms": L}             wait until no picture is in work
//   {"do": "wait", "above": N, "limit_ms": L} wait for the frame of the first picture above N
//                                             (the picture with the least number above N)
//   {"do": "quit"}                            close the browser and stop
// Each answer has `pictures` (all entries now), `timeOrigin` and `errors` (the console errors of
// the page since the last answer). A wait that passes its limit gives `timeout: true`.
//
// `gl`: "hardware" (the default) launches Chrome with the GPU flags and the flags of WebGPU
// (as the project "webgpu" of playwright.server.config.ts), and refuses the run when the GL
// renderer is a software rasteriser (renderer.mjs) or the WebGPU adapter is a fallback
// adapter. "software": Chrome with no flag (SwiftShader), a run for the record under its own
// name. The page chooses its back end (WebGPU when the browser gives an adapter).
import { createInterface } from "node:readline";
import { chromium } from "@playwright/test";
import { isSoftware, refuseSoftware, rendererOf } from "./renderer.mjs";

const GPU_FLAGS = ["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=gl"];
const WEBGPU_FLAGS = ["--enable-unsafe-webgpu", "--enable-features=Vulkan"];
/** The time between two reads of the marks of the page, ms. */
const POLL_MS = 20;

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
let errors = [];
page.on("console", (message) => {
  if (message.type() === "error") errors.push(message.text());
});
page.on("pageerror", (error) => errors.push(String(error)));
await page.goto("about:blank");

/** Write one answer line. */
function answer(value) {
  process.stdout.write(JSON.stringify(value) + "\n");
}

/** The marks of the page now, with the time origin of the page. */
async function marks() {
  const got = await page.evaluate(() => ({
    timeOrigin: performance.timeOrigin,
    pictures: window.__studio?.times
      ? JSON.parse(JSON.stringify(window.__studio.times.pictures))
      : [],
  }));
  const found = { ...got, errors };
  errors = [];
  return found;
}

/** Poll the marks until `done(pictures)` is true or `limit_ms` passed. */
async function until(done, limit_ms) {
  const end = Date.now() + limit_ms;
  for (;;) {
    const got = await marks();
    if (done(got.pictures)) return { ...got, timeout: false };
    if (Date.now() > end) return { ...got, timeout: true };
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
}

/** True when no picture is in work: the newest picture has its frame after its shape. */
const idle = (pictures) =>
  pictures.length > 0 && pictures[pictures.length - 1].frame_ms !== null;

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

answer({ launched: true, gl });
const lines = createInterface({ input: process.stdin });
for await (const line of lines) {
  const command = JSON.parse(line);
  try {
    if (command.do === "open") {
      await page.goto(command.url);
      const got = await until(idle, command.limit_ms);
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
    } else if (command.do === "idle") {
      answer(await until(idle, command.limit_ms));
    } else if (command.do === "wait") {
      // the first picture with a higher number, not a later one
      const done = (pictures) => {
        const above = pictures.filter((each) => each.picture > command.above);
        if (above.length === 0) return false;
        const first = above.reduce((a, b) => (b.picture < a.picture ? b : a));
        return first.frame_ms !== null;
      };
      answer(await until(done, command.limit_ms));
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
