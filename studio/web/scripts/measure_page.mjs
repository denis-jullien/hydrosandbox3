// The measures of the page in a headless Chrome (channel "chrome", the WebGL2 back end), for
// scripts/measure_workbench_page.py. It opens the page of a running studio server once, and it
// writes one JSON document. The times come from the page itself: `window.__studio.times`
// (performance.now(), ms from the start of the navigation) and the hooks that this script
// puts in the page. Each wait has a time limit.
//
//   node scripts/measure_page.mjs '<json>'
//
// The JSON: {url, out, mode: "open" | "interact", cold, shot, viewport: [w, h], gl, picked}.
// "open": the times of the open and the bytes of the websocket frames (until the view is
// complete and, with `cold`, the craft with no waiting check has come; then 1 s more); with
// `shot`, a screenshot when a job runs (that run is not a measure). "interact": after the
// open, 50 orbit steps and 20 picks (the measures of slice 1, with no change); then the
// measures of slice 2: 20 clicks on the row Mass, each to its marks drawn; 50 orbit steps
// with the group Parts selected and 50 with the group Mass selected (the marks and their
// labels show); 20 picks with the layer "Mass and sensors" on. `picked`: the two parts of
// the picks (default: two parts of the MiniPOC).
//
// `gl`: "hardware" (the default) launches Chrome with the GPU flags (`HARDWARE_FLAGS`) and
// refuses the run when the GL renderer is a software rasteriser (SwiftShader, llvmpipe,
// softpipe, a "Software" renderer: renderer.mjs; its times are not those of a machine with a
// GPU). "software": Chrome with no flag (SwiftShader), a run for the record under its own
// name. The JSON has the GL renderer of the page
// (`UNMASKED_RENDERER_WEBGL`) and the long tasks of the main thread.
import { writeFileSync } from "node:fs";
import { chromium } from "@playwright/test";
import { refuseSoftware, rendererOf } from "./renderer.mjs";

const LIMIT_MS = 180_000;
const ORBIT_STEPS = 50;
const PICKS = 20;
const MASS_CLICKS = 20;

/** The flags of Chrome for the GL of the GPU in a headless run. */
const HARDWARE_FLAGS = [
  "--enable-gpu",
  "--ignore-gpu-blocklist",
  "--use-angle=gl",
];

const args = JSON.parse(process.argv[2]);
const [width, height] = args.viewport ?? [1600, 900];
const gl = args.gl ?? "hardware";
/** The parts that the picks take in turn (default: the MiniPOC). */
const PICKED = args.picked ?? ["rudder_stbd", "front_foil"];
if (gl !== "hardware" && gl !== "software")
  throw new Error(`gl must be hardware or software, not ${gl}`);
const browser = await chromium.launch({
  channel: "chrome",
  args: gl === "hardware" ? HARDWARE_FLAGS : [],
});
try {
  const page = await browser.newPage({ viewport: { width, height } });
  // the long tasks of the main thread (50 ms or more), from the start of the navigation
  await page.addInitScript(() => {
    window.__longTasks = [];
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries())
        window.__longTasks.push({
          start: entry.startTime,
          duration: entry.duration,
        });
    }).observe({ type: "longtask", buffered: true });
  });
  const result = { mode: args.mode, url: args.url, gl };
  const frames = { json: 0, arrays: 0, jsonCount: 0, arrayCount: 0 };
  let complete = false; // the bytes of the open only
  page.on("websocket", (ws) =>
    ws.on("framereceived", ({ payload }) => {
      if (complete) return;
      if (typeof payload === "string") {
        frames.json += Buffer.byteLength(payload);
        frames.jsonCount += 1;
      } else {
        frames.arrays += payload.length;
        frames.arrayCount += 1;
      }
    }),
  );
  await page.goto(args.url);
  if (args.shot) {
    // the job status card is small at the start: its rows are in the page, not shown
    await page.waitForSelector(
      '[data-panel="jobs"] [data-job][data-state="running"]',
      { timeout: LIMIT_MS, state: "attached" },
    );
    await page.waitForTimeout(500);
    await page.screenshot({ path: args.shot });
  }
  await page.waitForFunction(
    () => window.__studio?.times?.firstFrame != null,
    null,
    { timeout: LIMIT_MS, polling: 50 },
  );
  if (args.cold)
    await page.waitForFunction(
      () => window.__studio.times.noWaiting != null,
      null,
      { timeout: LIMIT_MS, polling: 50 },
    );
  // the frames of the open: until the view is complete and no check waits, and 1 s more
  await page.waitForTimeout(1000);
  complete = true;
  result.frames = frames;
  result.times = await page.evaluate(() =>
    JSON.parse(JSON.stringify(window.__studio.times)),
  );
  result.backend = await page.evaluate(() => window.__studio.backend);
  result.renderer = await rendererOf(page);
  refuseSoftware(result.renderer, gl, "gl software");
  result.long_tasks_open = await longTasks(page, 0);
  if (args.mode === "interact") {
    await page.waitForTimeout(1000); // the search trees of the references
    let from = await page.evaluate(() => performance.now());
    result.orbit_ms = await orbit(page);
    result.orbit_long_tasks = await longTasks(page, from);
    from = await page.evaluate(() => performance.now());
    result.pick_ms = await picks(page);
    result.pick_long_tasks = await longTasks(page, from);
    // slice 2, after the measures of slice 1: close the text card that the picks opened
    await page.keyboard.press("F8");
    await frameWorkHook(page);
    await page.waitForTimeout(500);
    from = await page.evaluate(() => performance.now());
    const clicks = await massClicks(page);
    result.mass_click_ms = clicks.times;
    result.mass_marks = clicks.marks;
    result.mass_click_long_tasks = await longTasks(page, from);
    // two orbits in the same state but for the selection: the group Parts (no mark), then
    // the group Mass (the marks and their labels); each has the panel card of its group
    await tree(page)
      .getByRole("treeitem", { name: "Parts", exact: true })
      .click();
    await page.waitForTimeout(500);
    from = await page.evaluate(() => performance.now());
    result.orbit_parts_ms = await orbit(page);
    result.orbit_parts_long_tasks = await longTasks(page, from);
    result.orbit_parts_work_ms = await frameWork(page, from);
    await tree(page)
      .getByRole("treeitem", { name: "Mass", exact: true })
      .click();
    await page.waitForTimeout(500);
    result.orbit_mass_labels = await page.evaluate(
      () => document.querySelectorAll("[data-mark-label]").length,
    );
    from = await page.evaluate(() => performance.now());
    result.orbit_mass_ms = await orbit(page);
    result.orbit_mass_long_tasks = await longTasks(page, from);
    result.orbit_mass_work_ms = await frameWork(page, from);
    // the picks again, with the layer "Mass and sensors" on (each mark is shown)
    await page.getByRole("button", { name: /^Layers/ }).click();
    await page.getByRole("switch", { name: "Mass and sensors" }).click();
    await page.keyboard.press("Escape");
    await page.waitForTimeout(500);
    from = await page.evaluate(() => performance.now());
    try {
      result.pick_layer_ms = await picks(page);
    } catch (error) {
      result.pick_layer_error = String(error);
    }
    result.pick_layer_long_tasks = await longTasks(page, from);
  }
  writeFileSync(args.out, JSON.stringify(result, null, 1));
} finally {
  await browser.close();
}

/** The long tasks of the main thread that started at `from` (ms of the page) or later. */
async function longTasks(page, from) {
  return page.evaluate(
    (t) => window.__longTasks.filter((task) => task.start >= t),
    from,
  );
}

/** The time from one pointer move of an orbit drag to the next animation frame after the frame
 *  that it draws, ms (the draw call ends before the GPU has the frame: the next animation
 *  frame comes when the browser can draw again). One step before the measured steps. */
async function orbit(page) {
  const free = await page.evaluate(() => window.__studio.free);
  let x = free.x + free.w / 2 - 150;
  const y = free.y + free.h / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  const times = [];
  for (let k = 0; k <= ORBIT_STEPS; k += 1) {
    const done = page.evaluate(
      () =>
        new Promise((resolve, reject) => {
          let start = null;
          const limit = setTimeout(() => reject(new Error("no frame")), 5000);
          addEventListener("pointermove", () => (start = performance.now()), {
            capture: true,
            once: true,
          });
          const look = () => {
            const drawn = window.__studio.times.lastFrame;
            if (start !== null && drawn > start) {
              clearTimeout(limit);
              requestAnimationFrame(() => resolve(performance.now() - start));
            } else requestAnimationFrame(look);
          };
          requestAnimationFrame(look);
        }),
    );
    await page.waitForTimeout(30); // the hooks are in place
    x += 6;
    await page.mouse.move(x, y);
    const ms = await done;
    if (k > 0) times.push(ms);
  }
  await page.mouse.up();
  return times;
}

/** The time from the pointer up of a click on a part to the mark of its key in the text, ms.
 *  One click on each part first gives the mark to wait for; the counted clicks then start
 *  with the first part of PICKED, so that each of them changes the selection. */
async function picks(page) {
  // The panel card opens at the first selection, and the text card with its key (it is
  // closed at the open of the page; the measure is from a pick to its mark in the text): Fit
  // after them puts the craft in the free area, so that no part is under a card.
  const first = await page.evaluate(
    (n) => window.__studio.project(n),
    PICKED[0],
  );
  await page.mouse.click(first.x, first.y);
  await page.keyboard.press("F8");
  await page.waitForSelector('[data-panel="text"] .cm-selected-thing', {
    timeout: LIMIT_MS,
  });
  await page.waitForTimeout(500);
  await page
    .getByRole("button", { name: "Fit: show all of the craft" })
    .click();
  await page.waitForTimeout(500);
  const want = {};
  // two rounds: in the second each part is clicked with the panel of the other part open
  for (const name of [...PICKED, ...PICKED]) {
    const at = await page.evaluate((n) => window.__studio.project(n), name);
    await onCanvas(page, at, name);
    await page.mouse.click(at.x, at.y);
    await page.waitForTimeout(500);
    want[name] = await page.evaluate(() => ({
      things: window.__studio.selection.things,
      text: window.__studio.text,
      mark:
        document.querySelector('[data-panel="text"] .cm-selected-thing')
          ?.textContent ?? null,
    }));
    if (want[name].things[0] !== name || want[name].text === null)
      throw new Error(
        `the click on ${name} gave ${JSON.stringify(want[name])}`,
      );
    want[name].at = at;
  }
  const times = [];
  for (let k = 0; k < PICKS; k += 1) {
    const name = PICKED[k % PICKED.length];
    const { at, text, mark } = want[name];
    const done = page.evaluate(
      ({ name, text, mark }) =>
        new Promise((resolve, reject) => {
          let start = null;
          const limit = setTimeout(() => {
            const s = window.__studio;
            const marked = document.querySelector(
              '[data-panel="text"] .cm-selected-thing',
            );
            reject(
              new Error(
                `no mark: ${JSON.stringify({
                  start,
                  things: s.selection.things,
                  text: s.text,
                  mark: marked?.textContent,
                })}`,
              ),
            );
          }, 5000);
          const look = () => {
            const s = window.__studio;
            const marked = document.querySelector(
              '[data-panel="text"] .cm-selected-thing',
            );
            if (
              start !== null &&
              s.selection.things[0] === name &&
              s.text?.file === text.file &&
              s.text?.line === text.line &&
              marked?.textContent === mark
            ) {
              const ms = performance.now() - start;
              observer.disconnect();
              clearTimeout(limit);
              resolve(ms);
              return true;
            }
            return false;
          };
          const observer = new MutationObserver(look);
          observer.observe(document.body, {
            subtree: true,
            childList: true,
            attributes: true,
            characterData: true,
          });
          const poll = () => {
            if (!look()) requestAnimationFrame(poll);
          };
          addEventListener(
            "pointerup",
            () => {
              start = performance.now();
              queueMicrotask(poll);
            },
            { capture: true, once: true },
          );
        }),
      { name, text, mark },
    );
    await page.waitForTimeout(30);
    await onCanvas(page, at, name);
    await page.mouse.click(at.x, at.y);
    times.push(await done);
    await page.waitForTimeout(100);
  }
  return times;
}

/** From now on, the time of the work of each animation frame in which the stage draws: the
 *  sum of its callbacks, each with the microtasks that it queued first (the stage draws in
 *  one callback, then its hooks: the labels of the marks). The page calls
 *  `requestAnimationFrame` by its global name at each frame that it asks for, so the hook
 *  takes each frame after this call. It goes in after the measures of slice 1, so that they
 *  run as in slice 1. */
async function frameWorkHook(page) {
  await page.evaluate(() => {
    const work = new Map();
    const drawn = new Set();
    window.__frameWork = { work, drawn };
    const ask = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (callback) =>
      ask((t) => {
        const start = performance.now();
        const frames = window.__studio?.frames;
        try {
          callback(t);
        } finally {
          if (window.__studio?.frames !== frames) drawn.add(t);
          queueMicrotask(() =>
            work.set(t, (work.get(t) ?? 0) + performance.now() - start),
          );
        }
      });
  });
}

/** The work of each animation frame with a draw (ms) that started at `from` (ms of the page)
 *  or later. */
async function frameWork(page, from) {
  return page.evaluate((t) => {
    const { work, drawn } = window.__frameWork;
    return [...work]
      .filter(([at]) => at >= t && drawn.has(at))
      .map(([, ms]) => ms);
  }, from);
}

/** The tree card. */
function tree(page) {
  return page.locator('[data-panel="tree"]');
}

/** The time from the pointer up of a click on the row Mass of the tree to the next animation
 *  frame after the first frame drawn with its marks shown, ms. Before each click a click on
 *  the row Parts hides the marks. One click before the counted clicks. */
async function massClicks(page) {
  const mass = tree(page).getByRole("treeitem", { name: "Mass", exact: true });
  const parts = tree(page).getByRole("treeitem", {
    name: "Parts",
    exact: true,
  });
  const times = [];
  let marks = [];
  for (let k = 0; k <= MASS_CLICKS; k += 1) {
    await parts.click();
    await page.waitForFunction(() => window.__studio.marks.length === 0, null, {
      timeout: LIMIT_MS,
      polling: 50,
    });
    await page.waitForTimeout(300);
    const done = page.evaluate(
      () =>
        new Promise((resolve, reject) => {
          let start = null;
          const limit = setTimeout(() => reject(new Error("no marks")), 5000);
          addEventListener("pointerup", () => (start = performance.now()), {
            capture: true,
            once: true,
          });
          const look = () => {
            const s = window.__studio;
            if (
              start !== null &&
              s.times.lastFrame > start &&
              s.marks.length > 0
            ) {
              clearTimeout(limit);
              const marks = [...s.marks];
              requestAnimationFrame(() =>
                resolve({ ms: performance.now() - start, marks }),
              );
            } else requestAnimationFrame(look);
          };
          requestAnimationFrame(look);
        }),
    );
    await page.waitForTimeout(30); // the hooks are in place
    await mass.click();
    const found = await done;
    marks = found.marks;
    if (k > 0) times.push(found.ms);
  }
  return { times, marks };
}

/** Throw when a panel covers the place `at` of the part `name`. */
async function onCanvas(page, at, name) {
  const top = await page.evaluate(
    ({ x, y }) => document.elementFromPoint(x, y)?.tagName,
    at,
  );
  if (top !== "CANVAS") throw new Error(`${name} is under a ${top}`);
}
