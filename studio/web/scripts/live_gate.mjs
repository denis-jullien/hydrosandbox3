// The browser side of ros/scripts/page_gate.py (the gate of slice 1 of the live desk, design 13):
// one page of a running studio server in Chrome on the GPU (channel "chrome"). The Python
// script sends one JSON command on each line of stdin; this script writes one JSON answer on
// each line of stdout, and nothing else there.
//
//   node scripts/live_gate.mjs '{"url": U, "out": FILE, "headed": true}'
//
// At the start it opens U and waits until the view draws the parts of the craft. Then it writes
// `ready` with the renderer: the GL renderer of a new WebGL2 context (renderer.mjs; a software
// rasteriser stops the run), the back end of the page (`__studio.backend`), the WebGPU adapter,
// and the size of the window.
//
// The commands:
//   {"do": "clock"}  the clock of the page now: performance.timeOrigin + performance.now(), ms
//   {"do": "stop"}   write the records to FILE, close the browser and stop
//
// The records (in the page, from its start; all times are performance.now() of the page, ms):
// - `arrivals`: [epoch, step, t] of each `live_pose` at its arrival on the websocket (a
//   listener that the page cannot see, added before the listener of the page);
// - `posed`: [epoch, step, t] of each new pose that the view drew, `t` the end of that draw
//   (the hook `__studio.posed`, read at each animation frame);
// - `frames`: [t, n] at each animation frame: the time of the frame and the count of the
//   frames that the view drew (`__studio.frames`).
// `headed` (default true): Chrome in a window of the desktop, with the flags that stop the
// throttle of a window that is hidden; false: headless with the same GPU flags.
import { writeFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { chromium } from "@playwright/test";
import { refuseSoftware, rendererOf } from "./renderer.mjs";

/** The GPU flags of playwright.server.config.ts (project "webgpu"). */
const GPU_FLAGS = ["--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=gl"];
const WEBGPU_FLAGS = ["--enable-unsafe-webgpu", "--enable-features=Vulkan"];
/** A window that the desktop covers keeps its animation frames and its timers. */
const AWAKE_FLAGS = [
  "--disable-background-timer-throttling",
  "--disable-backgrounding-occluded-windows",
  "--disable-renderer-backgrounding",
];
/** The longest wait for the parts of the craft in the view, ms (no source). */
const OPEN_LIMIT_MS = 120_000;

const args = JSON.parse(process.argv[2] ?? "{}");
if (typeof args.url !== "string" || typeof args.out !== "string")
  throw new Error("give url and out");
const headed = args.headed ?? true;

const say = (answer) => process.stdout.write(`${JSON.stringify(answer)}\n`);

const browser = await chromium.launch({
  channel: "chrome",
  headless: !headed,
  args: [...GPU_FLAGS, ...WEBGPU_FLAGS, ...AWAKE_FLAGS],
});
const errors = [];
try {
  const page = await browser.newPage({
    viewport: { width: 1280, height: 800 },
  });
  page.on("console", (message) => {
    if (message.type() === "error")
      errors.push({ t: Date.now(), text: message.text() });
  });
  page.on("pageerror", (error) =>
    errors.push({ t: Date.now(), text: String(error) }),
  );
  await page.addInitScript(() => {
    const records = { arrivals: [], posed: [], frames: [] };
    window.__gate = records;
    const Socket = window.WebSocket;
    window.WebSocket = class extends Socket {
      constructor(...given) {
        super(...given);
        this.addEventListener("message", (event) => {
          const text = event.data;
          if (typeof text !== "string") return;
          if (!/^\{\s*"type"\s*:\s*"live_pose"/.test(text.slice(0, 32))) return;
          const at = performance.now();
          const pose = JSON.parse(text);
          records.arrivals.push([pose.epoch, pose.step, at]);
        });
      }
    };
    let last = null;
    const tick = (t) => {
      const studio = window.__studio;
      if (studio !== undefined) {
        const posed = studio.posed;
        if (posed !== null && posed !== last) {
          last = posed;
          records.posed.push([posed.epoch, posed.step, posed.at_ms]);
        }
        records.frames.push([t, studio.frames]);
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page.goto(args.url);
  await page.waitForFunction(
    () => (window.__studio?.drawnParts ?? 0) > 0,
    null,
    {
      timeout: OPEN_LIMIT_MS,
    },
  );
  const renderer = await rendererOf(page);
  refuseSoftware(
    renderer,
    "hardware",
    "no option (the gate is on the GPU only)",
  );
  const shown = await page.evaluate(async () => {
    const adapter = await navigator.gpu?.requestAdapter();
    const info = adapter?.info;
    return {
      backend: window.__studio.backend,
      adapter:
        info === undefined
          ? null
          : {
              vendor: info.vendor,
              architecture: info.architecture,
              device: info.device,
              description: info.description,
              fallback: info.isFallbackAdapter ?? null,
            },
      window: [innerWidth, innerHeight, devicePixelRatio],
      userAgent: navigator.userAgent,
    };
  });
  say({ ready: true, headed, renderer, ...shown });

  const lines = createInterface({ input: process.stdin });
  for await (const line of lines) {
    const command = JSON.parse(line);
    if (command.do === "clock") {
      say({
        clock: await page.evaluate(
          () => performance.timeOrigin + performance.now(),
        ),
      });
    } else if (command.do === "stop") {
      const records = await page.evaluate(() => ({
        timeOrigin: performance.timeOrigin,
        ...window.__gate,
      }));
      writeFileSync(args.out, JSON.stringify({ ...records, errors }));
      say({ stopped: true, errors: errors.length });
      break;
    } else say({ error: `no command ${command.do}` });
  }
} finally {
  await browser.close();
}
// stdin stays open after the last command: end here
process.exit(0);
