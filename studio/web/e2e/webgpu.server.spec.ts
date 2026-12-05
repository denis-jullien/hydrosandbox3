// The view on WebGPU on a real studio server (playwright.server.config.ts, project "webgpu":
// Chrome with the GPU flags and the flags of WebGPU). The server serves a copy of the small
// craft (a point mass, serve_copy.mjs `copyOf`); the page opens it with no page parameter `gl`;
// it must start on WebGPU. A headless screenshot of a WebGPU canvas is blank: the test reads
// the frame back from the GPU (`__studio.capture()`) and finds the craft, the view cube, a grid
// line and the disc of the centre of gravity in it.
//
// A cold headless Chrome gives null at an early first `requestAdapter()` and the adapter at the
// next one (the trial of the view cube; the page of 020d2fa, which asks one time, started on
// WebGL2 in 1 of 3 runs on this machine). So that each run tests the second request of the
// page, an init script gives null at the first request of the page, as the cold Chrome does.
//
// The test is skipped, with the reason, when the browser gives no adapter at two requests of
// its own, or a fallback (software) adapter.
import { expect, test, type Page } from "@playwright/test";
import { copyOf } from "./serve_copy.mjs";
import { freePort, SMALL, startServer, stopServer } from "./server.ts";

/** The parts of the small craft. */
const PARTS = ["wing", "strut", "stay", "pod"];
/** A byte of a channel more than this from the ground is not the ground (linear bytes). */
const NOT_GROUND = 8;
/** The radius in CSS pixels of the place of the disc of the centre of gravity that the test
 *  reads (the disc has a radius of 10 px: CG_DISC_PX of view/mass_marks.ts). */
const CG_PX = 8;

/** The init script: the first request of the page calls the real one, keeps what it gave in
 *  `__adapterTries` and gives null; each next request gives what the real one gives. */
function coldFirstRequest() {
  const gpu = (navigator as any).gpu;
  if (!gpu) return;
  const real = gpu.requestAdapter.bind(gpu);
  const tries: unknown[] = ((window as any).__adapterTries = []);
  gpu.requestAdapter = async (...options: unknown[]) => {
    const adapter = await real(...options);
    tries.push(adapter && adapterInfo(adapter));
    return tries.length === 1 ? null : adapter;
  };
  function adapterInfo(adapter: any) {
    return {
      vendor: adapter.info.vendor,
      architecture: adapter.info.architecture,
      fallback: adapter.info.isFallbackAdapter ?? adapter.isFallbackAdapter,
    };
  }
}

/** Two requests of the test itself, after the start of the page. */
const twoRequests = (page: Page) =>
  page.evaluate(async () => {
    const gpu = (navigator as any).gpu;
    if (!gpu) return null;
    const answers = [];
    for (let k = 0; k < 2; k++) {
      const adapter = await gpu.requestAdapter();
      answers.push(
        adapter && {
          vendor: adapter.info.vendor,
          architecture: adapter.info.architecture,
          fallback: adapter.info.isFallbackAdapter ?? adapter.isFallbackAdapter,
        },
      );
    }
    return answers;
  });

/** Wait until the view holds all parts, the picture is complete (each of its jobs ended: the
 *  server has no store folder, so no job of the kept results comes after it), no job row waits
 *  or runs, and no frame came in 500 ms. */
async function settled(page: Page) {
  await page.waitForFunction(
    (parts) => {
      const studio = (window as any).__studio;
      return (
        studio?.drawnParts === parts &&
        studio.times.pictures.some(
          (p: { complete_ms: number | null }) => p.complete_ms !== null,
        ) &&
        !document.querySelector(
          '[data-panel="jobs"] [data-job][data-state="running"], [data-panel="jobs"] [data-job][data-state="waiting"]',
        )
      );
    },
    PARTS.length,
    { timeout: 60_000, polling: 200 },
  );
  await page.evaluate(() => document.fonts.ready);
  await expect
    .poll(
      async () => {
        const before = await page.evaluate(
          () => (window as any).__studio.frames,
        );
        await page.waitForTimeout(500);
        return (
          (await page.evaluate(() => (window as any).__studio.frames)) - before
        );
      },
      { timeout: 15_000, intervals: [0] },
    )
    .toBe(0);
}

/** Read the frame back into `window[name]`; the count of the frames of the canvas does not
 *  change. */
async function capture(page: Page, name: string) {
  const frames = await page.evaluate(async (name) => {
    const studio = (window as any).__studio;
    const before = studio.frames;
    (window as any)[name] = await studio.capture();
    return [before, studio.frames];
  }, name);
  expect(frames[1]).toBe(frames[0]);
}

test("the page starts on WebGPU and draws the craft, the cube, the grid and the mass marks", async ({
  page,
  context,
}, testInfo) => {
  await context.addInitScript(coldFirstRequest);
  const port = await freePort();
  const server = await startServer(copyOf(SMALL, "webgpu"), port);
  try {
    await page.goto(`http://127.0.0.1:${port}/`);
    await settled(page);
    const pageTries = await page.evaluate(
      () => (window as any).__adapterTries ?? null,
    );
    const ours = await twoRequests(page);
    const adapter = ours?.find((answer) => answer !== null) ?? null;
    testInfo.annotations.push({
      type: "adapter",
      description: JSON.stringify({ page: pageTries, test: ours }),
    });
    const skip =
      adapter === null
        ? `no WebGPU adapter at two requests: ${JSON.stringify(ours)}`
        : adapter.fallback
          ? `the WebGPU adapter is a fallback adapter: ${JSON.stringify(adapter)}`
          : null;
    if (skip !== null) console.log(`skipped: ${skip}`);
    test.skip(skip !== null, skip ?? "");

    // the page asked again after the null of its first request
    expect(pageTries.length).toBeGreaterThanOrEqual(2);
    expect(await page.evaluate(() => (window as any).__studio.backend)).toBe(
      "webgpu",
    );
    const backend = page.locator('[data-area="foot"] [data-backend]');
    await expect(backend).toHaveText("WebGPU");
    await expect(backend).toHaveAttribute("title", "Back end: WebGPU");

    // the frame before and after the selection of Mass: the view does not move
    await page.mouse.move(4, 4); // no hover
    const view = await page.evaluate(() => (window as any).__studio.view);
    await capture(page, "__before");
    await page
      .locator('[data-panel="tree"]')
      .getByRole("treeitem", { name: "Mass", exact: true })
      .click();
    await page.mouse.move(4, 4);
    await settled(page);
    expect(await page.evaluate(() => (window as any).__studio.view)).toEqual(
      view,
    );
    const cg = (
      await page
        .locator('[data-panel="selection"] [data-total="cg"] td')
        .allTextContents()
    ).map(Number);
    expect(cg).toHaveLength(3);
    const t0 = Date.now();
    await capture(page, "__mass");
    const captureMs = Date.now() - t0;

    const read = await page.evaluate(
      ({ cg, parts, CG_PX, NOT_GROUND }) => {
        type Frame = { width: number; height: number; data: Uint8Array };
        const studio = (window as any).__studio;
        const before: Frame = (window as any).__before;
        const frame: Frame = (window as any).__mass;
        const canvas = document.querySelector("canvas")!;
        const box = canvas.getBoundingClientRect();
        const k = canvas.width / box.width;
        /** The device pixel of the frame at a place of the window, CSS pixels. */
        const device = (p: { x: number; y: number }) => [
          Math.round((p.x - box.left) * k),
          Math.round((p.y - box.top) * k),
        ];
        const inFrame = ([x, y]: number[]) =>
          x >= 1 && y >= 1 && x < frame.width - 1 && y < frame.height - 1;
        const rgb = (f: Frame, [x, y]: number[]) => {
          const i = (y * f.width + x) * 4;
          return [f.data[i], f.data[i + 1], f.data[i + 2]];
        };
        const apart = (a: number[], b: number[]) =>
          Math.max(...a.map((c, i) => Math.abs(c - b[i])));
        /** The linear bytes of a colour `#rrggbb` (or `#rgb`) of theme.css. */
        const linear = (token: string) => {
          let hex = getComputedStyle(document.documentElement)
            .getPropertyValue(token)
            .trim()
            .slice(1);
          if (hex.length === 3) hex = [...hex].map((c) => c + c).join("");
          return [0, 2, 4].map((i) => {
            const c = parseInt(hex.slice(i, i + 2), 16) / 255;
            const l = c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
            return Math.round(l * 255);
          });
        };
        // the ground: the colour of most pixels of the frame
        const counts = new Map<number, number>();
        for (let i = 0; i < frame.data.length; i += 4) {
          const key =
            (frame.data[i] << 16) |
            (frame.data[i + 1] << 8) |
            frame.data[i + 2];
          counts.set(key, (counts.get(key) ?? 0) + 1);
        }
        const [key, count] = [...counts].sort((a, b) => b[1] - a[1])[0];
        const ground = [key >> 16, (key >> 8) & 255, key & 255];
        const off = (p: number[]) => apart(rgb(frame, p), ground);

        // a part: the first place near the centre of its box where a click picks it
        const onParts = parts.map((name) => {
          const centre = studio.project(name);
          if (centre === null) return { name, place: null, off: null };
          for (let r = 0; r <= 20; r += 2)
            for (let a = 0; a < (r === 0 ? 1 : 16); a++) {
              const p = {
                x: centre.x + r * Math.cos((a * Math.PI) / 8),
                y: centre.y + r * Math.sin((a * Math.PI) / 8),
              };
              const hit = studio.pickAt(p.x, p.y);
              if (hit?.kind === "part" && hit.name === name)
                return { name, place: p, off: off(device(p)) };
            }
          return { name, place: centre, off: null };
        });

        // the cube: the share of the pixels of its rectangle in the colour of its faces (the
        // rectangle of the cube only: the triad under it is an element of the page, not of
        // the frame)
        const rect = studio.cube.cubeRect();
        const [x0, y0] = device(rect);
        const [x1, y1] = device({ x: rect.x + rect.w, y: rect.y + rect.h });
        const face = linear("--panel-background");
        let faces = 0;
        let notGround = 0;
        for (let y = y0; y < y1; y++)
          for (let x = x0; x < x1; x++) {
            if (apart(rgb(frame, [x, y]), face) <= 3) faces += 1;
            if (off([x, y]) > NOT_GROUND) notGround += 1;
          }
        const area = (x1 - x0) * (y1 - y0);

        // a grid line: a point of the line x = 0 before the fade of the distance (3 sizes), with
        // the line of sight 30 degrees or more from the plane (no fade of the line of sight:
        // grid.ts, `gridSightFade`), in the frame, out of the cube and on no part or mark,
        // half a step from the lines across it; beside it, the ground at the centre of a cell
        // of the grid. On the side +y the point is past the axis line y (0.25 sizes); the side
        // -y has no axis line, so a point nearer to the origin can be used there (with the
        // cube in the top right corner of the window, the line -y goes under the cube from 0.8
        // to 1.2 sizes and out of the frame after it)
        const { size_m, step_m } = studio.grid;
        // the camera in body axes: (x, -y, -z) of the view axes
        const eye = studio.view.position as number[];
        const camera = [eye[0], -eye[1], -eye[2]];
        /** The sine of the angle between the plane z = 0 and the line of sight to (0, y, 0). */
        const sightSine = (y: number) =>
          Math.abs(camera[2]) / Math.hypot(camera[0], camera[1] - y, camera[2]);
        // the heavy line with its full alpha over the ground, linear bytes off the ground
        const tone = linear("--grid-line");
        const alpha = parseFloat(
          getComputedStyle(document.documentElement).getPropertyValue(
            "--grid-major-alpha",
          ),
        );
        const full = Math.max(...ground.map((g, c) => alpha * (g - tone[c])));
        let line: {
          y_m: number;
          at: { x: number; y: number };
          line: number;
          beside: number;
          apart_px: number;
        } | null = null;
        for (const sizes of [0.8, 1, 1.2, 1.5, 2, 2.5, 0.5, 0.4])
          for (const side of [-1, 1]) {
            if (line !== null) break;
            if (side > 0 && sizes < 0.25) continue; // on the axis line y
            const y =
              side * (Math.round((sizes * size_m) / step_m) + 0.5) * step_m;
            if (sightSine(y) < 0.5) continue; // under 30 degrees: the line is fainter
            const at = studio.toScreen([0, y, 0]);
            const beside = studio.toScreen([step_m / 2, y, 0]);
            const inCube =
              at.x >= rect.x - 4 &&
              at.x <= rect.x + rect.w + 4 &&
              at.y >= rect.y - 4 &&
              at.y <= rect.y + rect.h + 4;
            if (!inFrame(device(at)) || !inFrame(device(beside)) || inCube)
              continue;
            if (studio.pickAt(at.x, at.y) !== null) continue;
            const [lx, ly] = device(at);
            let most = 0;
            for (let dx = -1; dx <= 1; dx++)
              for (let dy = -1; dy <= 1; dy++)
                most = Math.max(most, off([lx + dx, ly + dy]));
            line = {
              y_m: y,
              at,
              line: most,
              beside: off(device(beside)),
              apart_px: Math.hypot(at.x - beside.x, at.y - beside.y),
            };
          }

        // the disc of the centre of gravity: the pixels that the selection of Mass changed
        const centre = studio.toScreen(cg);
        const [cx, cy] = device(centre);
        const radius = Math.round(CG_PX * k);
        let changed = 0;
        let disc = 0;
        for (let dy = -radius; dy <= radius; dy++)
          for (let dx = -radius; dx <= radius; dx++) {
            if (dx * dx + dy * dy > radius * radius) continue;
            disc += 1;
            const p = [cx + dx, cy + dy];
            if (apart(rgb(frame, p), rgb(before, p)) > NOT_GROUND) changed += 1;
          }

        return {
          size: [frame.width, frame.height],
          canvas: [canvas.width, canvas.height],
          ground,
          groundToken: linear("--view-background"),
          groundShare: count / (frame.width * frame.height),
          parts: onParts,
          cube: { faces: faces / area, notGround: notGround / area },
          line,
          full,
          cg: { centre, changed: changed / disc, inFrame: inFrame([cx, cy]) },
        };
      },
      { cg, parts: PARTS, CG_PX, NOT_GROUND },
    );
    testInfo.annotations.push({
      type: "pixels",
      description: JSON.stringify({ captureMs, ...read }),
    });
    console.log(JSON.stringify({ captureMs, ...read }));

    // the frame is the canvas, and its ground is the ground of the theme (linear)
    expect(read.size).toEqual(read.canvas);
    for (let c = 0; c < 3; c++)
      expect(
        Math.abs(read.ground[c] - read.groundToken[c]),
      ).toBeLessThanOrEqual(2);
    // each part is drawn where a click picks it
    for (const part of read.parts) {
      expect(part.off, part.name).not.toBe(null);
      expect(part.off!, part.name).toBeGreaterThan(NOT_GROUND);
    }
    // the cube: its faces fill a part of its rectangle
    expect(read.cube.faces).toBeGreaterThan(0.2);
    expect(read.cube.notGround).toBeGreaterThan(0.3);
    // a heavy grid line is darker than the ground: 0.6 or more of the blend of its alpha token
    // over the ground (33 of 255 in linear colour with the alpha 0.15; a line of 1 px does
    // not fill a whole pixel) and not more than that blend; the ground beside it is not
    // darker. (The limit was 20 for the 49 of the alpha 0.22: 0.41.)
    expect(read.line).not.toBe(null);
    expect(read.full).toBeGreaterThan(25);
    expect(read.line!.line).toBeGreaterThanOrEqual(0.6 * read.full);
    expect(read.line!.line).toBeLessThanOrEqual(read.full + 3);
    expect(read.line!.beside).toBeLessThanOrEqual(2);
    // the disc of the centre of gravity is drawn
    expect(read.cg.inFrame).toBe(true);
    expect(read.cg.changed).toBeGreaterThan(0.5);

    // the frame, converted to sRGB for the eye
    const png = await page.evaluate(() => {
      const frame = (window as any).__mass;
      const copy = document.createElement("canvas");
      copy.width = frame.width;
      copy.height = frame.height;
      const g = copy.getContext("2d")!;
      const image = g.createImageData(frame.width, frame.height);
      const srgb = Array.from({ length: 256 }, (_, v) => {
        const l = v / 255;
        const c = l <= 0.0031308 ? 12.92 * l : 1.055 * l ** (1 / 2.4) - 0.055;
        return Math.round(c * 255);
      });
      for (let i = 0; i < frame.data.length; i += 4) {
        image.data[i] = srgb[frame.data[i]];
        image.data[i + 1] = srgb[frame.data[i + 1]];
        image.data[i + 2] = srgb[frame.data[i + 2]];
        image.data[i + 3] = 255;
      }
      g.putImageData(image, 0, 0);
      return copy.toDataURL("image/png").split(",")[1];
    });
    await testInfo.attach("frame-webgpu-srgb.png", {
      body: Buffer.from(png, "base64"),
      contentType: "image/png",
    });
  } finally {
    await stopServer(server);
  }
});
