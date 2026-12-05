// The view cube (view/cube.ts) and the body axes under it (view/axes.ts) under `vite preview`,
// with no studio server, on the record of the MiniPOC with its references.
import { expect, test, type Page } from "@playwright/test";
import type { Point } from "../src/lib/view/axes.ts";
import type { Rect } from "../src/lib/view/camera.ts";
import type { AxisEnd } from "../src/lib/view/cube.ts";
import {
  framesOf,
  settles,
  viewOf,
  withoutJobs,
  withReferences,
  type View,
} from "./replay.ts";
import type { Recorded } from "../src/lib/testing/record.ts";
import {
  areaOf,
  cornersOfParts,
  coveredOf,
  directionOf,
  freeOf,
  meets,
  openedMinipoc,
  selectionOf,
  THREE_QUARTER,
  viewButton,
} from "./view_helpers.ts";

/** The width of the cube, CSS pixels (CUBE_SIZE_PX of cube.ts), and its gap to the top and the
 *  right edges of the free area. */
const CUBE_PX = 136;
const CUBE_GAP_PX = 8;
/** The width of the triad under the cube (TRIAD_SIZE_PX of axes.ts), its gap to the cube
 *  (TRIAD_GAP_PX of cube.ts) and the length of an arrow in the screen plane (LENGTH of
 *  axes.ts), CSS pixels. */
const TRIAD_PX = 80;
const TRIAD_GAP_PX = 4;
const ARROW_PX = 26;
/** The rectangle of the cube only. */
const cubeRectOf = (page: Page): Promise<Rect> =>
  page.evaluate(() => (window as any).__studio.cube.cubeRect());
type Line = { start: Point; end: Point };
/** The lines of the triad (window places, CSS pixels) and its box. */
type Triad = { x: Line; y: Line; z: Line; rect: Rect };
const triadOf = (page: Page): Promise<Triad> =>
  page.evaluate(() => (window as any).__studio.cube.triad());
/** An axis of the triad as the page drew it: the start of its line and the tip of its head
 *  (window places, read from the SVG), or the sign of an axis across the screen. */
type DrawnAxis =
  { start: Point; tip: Point } | { sign: "to you" | "away" | null };

/** The triad as it is drawn now: read from the elements of `[data-body-axes]`. */
const drawnTriadOf = (
  page: Page,
): Promise<Record<"x" | "y" | "z", DrawnAxis>> =>
  page.evaluate(() => {
    const root = document.querySelector("[data-body-axes]")!;
    const box = root.querySelector("svg")!.getBoundingClientRect();
    const at = (x: number, y: number) => ({ x: box.left + x, y: box.top + y });
    const one = (axis: string) => {
      const line = root.querySelector(`line[data-axis="${axis}"]`);
      const head = root.querySelector(`polygon[data-axis="${axis}"]`);
      if (line !== null && head !== null) {
        const n = (name: string) => Number(line.getAttribute(name));
        const [tx, ty] = head
          .getAttribute("points")!
          .trim()
          .split(/\s+/)[0]
          .split(",")
          .map(Number);
        return { start: at(n("x1"), n("y1")), tip: at(tx, ty) };
      }
      const sign = root.querySelector(`[data-sign="${axis}"]`);
      const away = root.querySelector(`[data-sign="${axis}"][data-away]`);
      return { sign: away ? "away" : sign ? "to you" : null };
    };
    return { x: one("x"), y: one("y"), z: one("z") } as any;
  });

/** Check that the drawn triad is the triad of the view now (`cube.triad()`, 1 px): each
 *  line starts at the common start and its head ends at the end of the axis; an axis shorter
 *  than 0.4 of the length of an arrow (ARROW_PX) has a sign and no line. */
async function expectDrawnTriadOfTheView(
  page: Page,
): Promise<Record<"x" | "y" | "z", DrawnAxis>> {
  const triad = await triadOf(page);
  const drawn = await drawnTriadOf(page);
  const facts = JSON.stringify({ triad, drawn });
  for (const axis of ["x", "y", "z"] as const) {
    const line = triad[axis];
    const length = Math.hypot(
      line.end.x - line.start.x,
      line.end.y - line.start.y,
    );
    const d = drawn[axis];
    if ("start" in d) {
      expect(length, facts).toBeGreaterThanOrEqual(0.4 * ARROW_PX - 0.01);
      for (const [a, b] of [
        [d.start, line.start],
        [d.tip, line.end],
      ]) {
        expect(Math.abs(a.x - b.x), facts).toBeLessThanOrEqual(1);
        expect(Math.abs(a.y - b.y), facts).toBeLessThanOrEqual(1);
      }
    } else {
      expect(length, facts).toBeLessThan(0.4 * ARROW_PX + 0.01);
      expect(d.sign, facts).not.toBeNull();
    }
  }
  return drawn;
}
const faceOf = (page: Page, end: AxisEnd): Promise<Point | null> =>
  page.evaluate((e) => (window as any).__studio.cube.faceAt(e), end);
const atTargetOf = (page: Page): Promise<AxisEnd | null> =>
  page.evaluate(() => (window as any).__studio.cube.atTarget());
/** The box of the element of the cube in the window. */
const cubeBoxOf = (page: Page) =>
  page.locator("[data-view-cube]").boundingBox();
/** Wait for the frames of an action, then check that no frame comes in 2 s. */
async function idleFor2s(page: Page): Promise<void> {
  await page.waitForTimeout(300);
  const after = await framesOf(page);
  await page.waitForTimeout(2000);
  expect(await framesOf(page)).toBe(after);
}

/** Wait until no frame comes in 500 ms (a turn of the cube ends), then check that no frame
 *  comes in 2 s. */
async function quietFor2s(page: Page): Promise<void> {
  await expect
    .poll(
      async () => {
        const before = await framesOf(page);
        await page.waitForTimeout(500);
        return (await framesOf(page)) - before;
      },
      { timeout: 10_000 },
    )
    .toBe(0);
  await idleFor2s(page);
}

/** Wait until no frame comes in 500 ms (a turn of the cube ended), then check that no frame
 *  comes in the next 500 ms. */
async function quiet(page: Page): Promise<void> {
  await expect
    .poll(
      async () => {
        const before = await framesOf(page);
        await page.waitForTimeout(500);
        return (await framesOf(page)) - before;
      },
      { timeout: 10_000 },
    )
    .toBe(0);
  const after = await framesOf(page);
  await page.waitForTimeout(500);
  expect(await framesOf(page)).toBe(after);
}

/** A click on the face `end` of the cube: the turn draws frames and ends at the face. With
 *  `idle`, the page is then idle for 2 s; else it is quiet for 500 ms. */
async function clickFace(
  page: Page,
  end: AxisEnd,
  idle = false,
): Promise<void> {
  const at = await faceOf(page, end);
  expect(at, `the face ${end} is in sight`).not.toBeNull();
  const before = await framesOf(page);
  await page.mouse.click(at!.x, at!.y);
  await expect.poll(() => atTargetOf(page)).toBe(end);
  expect(await framesOf(page)).toBeGreaterThan(before);
  if (idle) await idleFor2s(page);
  else await quiet(page);
}

const expectSameView = (a: View, b: View) => {
  for (const k of [0, 1, 2]) {
    expect(Math.abs(a.position[k] - b.position[k])).toBeLessThan(1e-6);
    expect(Math.abs(a.target[k] - b.target[k])).toBeLessThan(1e-9);
  }
  expect(a.ortho).toBe(b.ortho);
  const at = (v: View) => (v as unknown as { targetAt: number[] }).targetAt;
  expect(at(a)).toEqual(at(b));
};

/** The place of the target on the screen, CSS pixels (`targetAt` times the window size). */
async function targetOnScreen(page: Page): Promise<Point> {
  const view = (await viewOf(page)) as View & { targetAt: number[] };
  const { width, height } = page.viewportSize()!;
  return { x: view.targetAt[0] * width, y: view.targetAt[1] * height };
}

/** The centre of the fit area: the larger of the strip at the left of the cube and the triad
 *  and the strip under them, inside the free area. */
async function fitCentreOf(page: Page): Promise<Point> {
  const free = await freeOf(page);
  const cube = await areaOf(page);
  const left = { x: free.x, y: free.y, w: cube.x - free.x, h: free.h };
  const bottom = cube.y + cube.h;
  const under = {
    x: free.x,
    y: bottom,
    w: free.w,
    h: free.y + free.h - bottom,
  };
  const a = left.w * left.h >= under.w * under.h ? left : under;
  return { x: a.x + a.w / 2, y: a.y + a.h / 2 };
}

/** The target is at the centre of the fit area (half a pixel). */
async function expectTargetAtFitCentre(page: Page): Promise<void> {
  const at = await targetOnScreen(page);
  const centre = await fitCentreOf(page);
  expect(
    Math.abs(at.x - centre.x),
    JSON.stringify({ at, centre }),
  ).toBeLessThan(0.5);
  expect(
    Math.abs(at.y - centre.y),
    JSON.stringify({ at, centre }),
  ).toBeLessThan(0.5);
}

/** Show or hide the cube and the triad with the test hook (not F9: F9 moves the cards); wait
 *  for the frame. */
async function showCube(page: Page, on: boolean): Promise<void> {
  const before = await framesOf(page);
  await page.evaluate((v) => (window as any).__studio.cube.show(v), on);
  await settles(page, before);
}

type Drawn = {
  /** The box of the pixels that differ, CSS pixels of the window; null: none. */
  box: Rect | null;
  /** For each body axis, the count of the pixels that differ and have its colour. */
  axes: Record<"x" | "y" | "z", number>;
};

/** The pixels of two screenshots `a` and `b` of `area` that differ by more than 8 of 255 in a
 *  channel. A pixel that differs has the colour of an axis when each channel is within 16 of
 *  the token. The screenshots have the pixels of the device (2 for each CSS pixel at DPR 2). */
function differenceOf(
  page: Page,
  a: Buffer,
  b: Buffer,
  area: Rect,
): Promise<Drawn> {
  return page.evaluate(
    async ({ a, b, area }) => {
      const decode = async (data: string) => {
        const image = new Image();
        image.src = `data:image/png;base64,${data}`;
        await image.decode();
        const canvas = document.createElement("canvas");
        canvas.width = image.width;
        canvas.height = image.height;
        const g = canvas.getContext("2d")!;
        g.drawImage(image, 0, 0);
        return g.getImageData(0, 0, canvas.width, canvas.height);
      };
      const p = await decode(a);
      const q = await decode(b);
      const css = getComputedStyle(document.documentElement);
      const rgb = (name: string) => {
        const hex = css.getPropertyValue(name).trim();
        return [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
      };
      const colours = {
        x: rgb("--axis-x"),
        y: rgb("--axis-y"),
        z: rgb("--axis-z"),
      };
      const axes = { x: 0, y: 0, z: 0 };
      let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
      for (let y = 0; y < p.height; y += 1)
        for (let x = 0; x < p.width; x += 1) {
          const i = 4 * (y * p.width + x);
          if (
            [0, 1, 2].every((c) => Math.abs(p.data[i + c] - q.data[i + c]) <= 8)
          )
            continue;
          [x0, y0, x1, y1] = [
            Math.min(x0, x),
            Math.min(y0, y),
            Math.max(x1, x),
            Math.max(y1, y),
          ];
          for (const k of ["x", "y", "z"] as const)
            if (
              [0, 1, 2].every(
                (c) => Math.abs(p.data[i + c] - colours[k][c]) <= 16,
              )
            )
              axes[k] += 1;
        }
      const scale = p.width / area.w; // device pixels for each CSS pixel
      const box =
        x1 < 0
          ? null
          : {
              x: area.x + x0 / scale,
              y: area.y + y0 / scale,
              w: (x1 - x0 + 1) / scale,
              h: (y1 - y0 + 1) / scale,
            };
      return { box, axes };
    },
    { a: a.toString("base64"), b: b.toString("base64"), area },
  );
}

/** A screenshot of `area`. */
const shotOf = (page: Page, area: Rect): Promise<Buffer> =>
  page.screenshot({
    clip: { x: area.x, y: area.y, width: area.w, height: area.h },
  });

/** What the cube and the triad draw in `area`: two screenshots of the same view and size, one
 *  with them shown and one with them hidden through the test hook. The grid, the axis lines of
 *  the scene and the craft are in both: they do not count. */
async function drawnIn(page: Page, area: Rect): Promise<Drawn> {
  const view = await viewOf(page);
  const shown = await shotOf(page, area);
  await showCube(page, false);
  const hidden = await shotOf(page, area);
  await showCube(page, true);
  expect(await viewOf(page)).toEqual(view);
  return differenceOf(page, shown, hidden, area);
}

/** The width and the height, CSS pixels, of the drawn rounded cube face on (the Top view), in
 *  its element of CUBE_PX. Measured by `drawnIn` at a device pixel ratio of 1 and of 2 (task 4:
 *  96 x 96, centred on the element; it was 88 x 88 for the cube of 128 px with the radius 0.3
 *  of the package). (The camera of the package, 26 degrees at 7 half-widths, gives 98 px for a
 *  face of half-width 1 at its depth of 6 in an element of 136 px; the round edge of the cube,
 *  radius 0.16, is a little behind that depth.) */
const FACE_ON_PX = 96;

/** Check that the cube drawn face on is FACE_ON_PX wide and high (2 px) and centred on the
 *  rectangle of the cube (1.5 px). The screenshots are of that rectangle only: the triad is
 *  under it. */
async function expectCubeDrawnFaceOn(page: Page): Promise<void> {
  const rect = await cubeRectOf(page);
  const drawn = (await drawnIn(page, rect)).box!;
  expect(drawn, "the cube is drawn").not.toBeNull();
  const facts = JSON.stringify({ rect, drawn });
  expect(Math.abs(drawn.w - FACE_ON_PX), facts).toBeLessThanOrEqual(2);
  expect(Math.abs(drawn.h - FACE_ON_PX), facts).toBeLessThanOrEqual(2);
  expect(
    Math.abs(drawn.x + drawn.w / 2 - (rect.x + rect.w / 2)),
    facts,
  ).toBeLessThanOrEqual(1.5);
  expect(
    Math.abs(drawn.y + drawn.h / 2 - (rect.y + rect.h / 2)),
    facts,
  ).toBeLessThanOrEqual(1.5);
}

/** The parts of `names` whose box on the screen meets the rectangle of the cube and the triad. */
async function partsUnderCube(
  page: Page,
  boxes: Map<string, number[][]>,
  names: string[],
): Promise<string[]> {
  const rect = await areaOf(page);
  const under: string[] = [];
  for (const name of names) {
    const screen: Point[] = await page.evaluate(
      (corners) =>
        corners.map((c: number[]) => (window as any).__studio.toScreen(c)),
      boxes.get(name)!,
    );
    const xs = screen.map((p) => p.x);
    const ys = screen.map((p) => p.y);
    const box = {
      x: Math.min(...xs),
      y: Math.min(...ys),
      w: Math.max(...xs) - Math.min(...xs),
      h: Math.max(...ys) - Math.min(...ys),
    };
    if (meets(box, rect)) under.push(name);
  }
  return under;
}

/** The rectangle of the parameters card. */
async function paramsRect(page: Page): Promise<Rect> {
  const box = (await page
    .locator('[data-panel="params"] [data-card]')
    .boundingBox())!;
  return { x: box.x, y: box.y, w: box.width, h: box.height };
}

/** For each reference of `record`, the eight corners of the box of its points, body axes,
 *  with the key `references.<name>`. */
function cornersOfReferences(record: Recorded[]): Map<string, number[][]> {
  const boxes = new Map<string, number[][]>();
  for (const { message, frames } of record) {
    if (message.type !== "reference" || !("arrays" in message)) continue;
    const k = message.arrays.findIndex((a) => a.name === "points");
    const points = new Float32Array(frames[k]);
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < points.length; i += 1) {
      min[i % 3] = Math.min(min[i % 3], points[i]);
      max[i % 3] = Math.max(max[i % 3], points[i]);
    }
    boxes.set(
      `references.${message.name}`,
      [0, 1, 2, 3, 4, 5, 6, 7].map((c) =>
        [0, 1, 2].map((axis) => (c & (1 << axis) ? max[axis] : min[axis])),
      ),
    );
  }
  return boxes;
}

test("the first view and Fit keep the parts and the references out from under the view cube, where a fit with no cover puts one under it; after the Fit of Foils and of rudder_port no box is under the cube (no guard); a click on a face of the view cube gives the camera of its button, the cube follows the buttons, and no frame comes 2 s after a click; the buttons of the view and a click on a face put the target at the centre of the fit area", async ({
  page,
}) => {
  // many waits for idle frames; the replay tier draws each frame in software (SwiftShader,
  // about 220 ms), and a busy CPU is slower
  test.setTimeout(90_000);
  const record = await openedMinipoc(page, withoutJobs(withReferences()));
  const parts = cornersOfParts(record);
  expect([...parts.keys()]).toHaveLength(9);
  // the parts and the two references (3 m ahead of the parts): what Fit all shows. In no view
  // of the bar does a fit of all in the whole free area put a part (with no reference) under
  // the cube, with or without Foils selected (measured): so the guard and its check count these
  // 11 boxes.
  const boxes = new Map([...parts, ...cornersOfReferences(record)]);
  expect(boxes.size).toBe(11);
  const all = [...boxes.keys()];
  const tree = page.locator('[data-panel="tree"]');
  const fit = page
    .locator('[data-area="ribbon"]')
    .getByRole("button", { name: "Fit", exact: true });

  await test.step("the first view and Fit keep the boxes out from under the view cube; the Fit of Foils and of rudder_port, with no guard", async () => {
    // the first view, settled (the MiniPOC in the 3/4 view: no part is under the cube also
    // with no cover; the Side view below has one). Its target is at the centre of the fit
    // area.
    expect(await partsUnderCube(page, boxes, all)).toEqual([]);
    await expectTargetAtFitCentre(page);
    // Fit all in the Side view. The guard: a fit of all in the whole free area, as with no
    // cover, puts boxes under the cube. The check: the button Fit with nothing selected (the
    // same fit of all, with the cover) puts none of those boxes, and no other box, under it.
    await viewButton(page, "Side");
    let before = await framesOf(page);
    await page.evaluate(() =>
      (window as any).__studio.fitIn((window as any).__studio.free),
    );
    await settles(page, before);
    const covered = await partsUnderCube(page, boxes, all);
    expect(covered).not.toEqual([]);
    before = await framesOf(page);
    await page
      .getByRole("button", { name: "Fit: show all of the craft" })
      .click();
    await settles(page, before);
    expect(await partsUnderCube(page, boxes, covered)).toEqual([]);
    expect(await partsUnderCube(page, boxes, all)).toEqual([]);
    // the Fit of the ribbon with the group Foils selected, in the Side view. This check has
    // no guard: on this craft a plain fit (with no cover) puts no part under the cube either,
    // and the page has no hook for a fit of the selection with no cover. So this check may
    // not fail here.
    await tree.getByRole("treeitem", { name: "Foils", exact: true }).click();
    await expect(fit).toBeVisible();
    await viewButton(page, "Front");
    await viewButton(page, "Side");
    before = await framesOf(page);
    await fit.click();
    await settles(page, before);
    expect(await partsUnderCube(page, boxes, all)).toEqual([]);
    // the Fit of the ribbon with rudder_port selected, in the 3/4 view (no guard either)
    await viewButton(page, "3/4");
    await tree.getByRole("treeitem", { name: "Struts", exact: true }).click();
    await tree.getByRole("treeitem", { name: /^rudder_port/ }).click();
    await expect
      .poll(() => selectionOf(page))
      .toEqual({ things: ["rudder_port"], from: "tree" });
    before = await framesOf(page);
    await fit.click();
    await settles(page, before);
    expect(await partsUnderCube(page, boxes, ["rudder_port"])).toEqual([]);
    await expectTargetAtFitCentre(page);
    // the close button of the panel card: nothing is selected again
    await page
      .locator('[data-panel="selection"]')
      .getByRole("button", { name: "Close rudder_port" })
      .click();
    await expect
      .poll(() => selectionOf(page))
      .toEqual({ things: [], from: null });
  });

  await test.step("a click on a face of the view cube gives the camera of its button and puts the target at the centre of the fit area, as the button does; the cube follows the buttons", async () => {
    await viewButton(page, "Fit");
    await expectTargetAtFitCentre(page);
    // the cube follows the bar: at the face z after Top, at no face in the 3/4 view (a corner)
    await viewButton(page, "Top");
    expect(await partsUnderCube(page, boxes, all)).toEqual([]);
    await expectTargetAtFitCentre(page);
    expect(await atTargetOf(page)).toBe("z");
    await viewButton(page, "3/4");
    await expectTargetAtFitCentre(page);
    expect(await atTargetOf(page)).toBeNull();
    // in the 3/4 view the faces Top, Bow and Stbd are in sight; Stern is not
    expect(await faceOf(page, "nx")).toBeNull();
    for (const [end, label] of [
      ["z", "Top"],
      ["ny", "Side"],
      ["x", "Front"],
    ] as const) {
      await viewButton(page, "3/4");
      // the first click: no frame in 2 s after it; the other clicks: no frame in 500 ms
      await clickFace(page, end, end === "z");
      await expectTargetAtFitCentre(page);
      const cube = await viewOf(page);
      await viewButton(page, label);
      await expectTargetAtFitCentre(page);
      expectSameView(cube, await viewOf(page));
      expect(await atTargetOf(page)).toBe(end);
    }
    // the Top view from a click on its face after Fit: no part goes under the cube
    await viewButton(page, "3/4");
    await viewButton(page, "Fit");
    await clickFace(page, "z");
    await expectTargetAtFitCentre(page);
    expect(await partsUnderCube(page, boxes, all)).toEqual([]);
    // Stern: an orbit of half a turn on the canvas from the 3/4 view (an orbit keeps the
    // target and the distance) puts it in sight
    await viewButton(page, "3/4");
    const free = await freeOf(page);
    const y = free.y + free.h - 60;
    const from = free.x + free.w / 2 - 200;
    await page.mouse.move(from, y);
    await page.mouse.down();
    await page.mouse.move(from + 400, y, { steps: 10 });
    await page.mouse.up();
    await clickFace(page, "nx");
    const cube = await viewOf(page);
    await viewButton(page, "Back");
    await expectTargetAtFitCentre(page);
    expectSameView(cube, await viewOf(page));
    expect(await atTargetOf(page)).toBe("nx");
    expect(await selectionOf(page)).toEqual({ things: [], from: null });
  });
});

test("a click on the view cube over a part selects nothing; a drag from the cube to the canvas and a drag from the canvas to the cube select nothing and do not jump; a click in the box of the triad over a part selects nothing and draws no frame, and a drag that starts there does nothing", async ({
  page,
}) => {
  // many waits for idle frames; the replay tier draws each frame in software (SwiftShader,
  // about 220 ms), and a busy CPU is slower
  test.setTimeout(90_000);
  await openedMinipoc(page, withoutJobs(withReferences()));

  await test.step("a click on the view cube over a part selects nothing; the drags across its edge", async () => {
    const rect = await cubeRectOf(page);
    // the craft under the cube: a fit in the rectangle of the cube
    let frames = await framesOf(page);
    await page.evaluate((r) => (window as any).__studio.fitIn(r), rect);
    await settles(page, frames);
    /** A place in the cube where the view would pick a part. */
    const over = await page.evaluate((r) => {
      const studio = (window as any).__studio;
      for (let y = r.y + 4; y < r.y + r.h; y += 4)
        for (let x = r.x + 4; x < r.x + r.w; x += 4) {
          const element = document.elementFromPoint(x, y);
          if (!element?.closest("[data-view-cube]")) continue;
          if (studio.pickAt(x, y)?.kind === "part") return { x, y };
        }
      return null;
    }, rect);
    expect(over, "a part under the cube").not.toBeNull();
    await page.mouse.click(over!.x, over!.y); // it can turn the view to a face, an edge or a corner
    await quiet(page);
    expect(await selectionOf(page)).toEqual({ things: [], from: null });

    // a drag that starts on the cube and ends on a part of the canvas: the cube turns the
    // view; no part is selected, and the view stays where the drag left it
    await viewButton(page, "3/4");
    await page
      .getByRole("button", { name: "Fit: show all of the craft" })
      .click();
    await page.waitForTimeout(300);
    const part = await page.evaluate(() =>
      (window as any).__studio.project("front_foil"),
    );
    expect(
      await page.evaluate(
        ({ x, y }) => document.elementFromPoint(x, y)?.tagName,
        part,
      ),
    ).toBe("CANVAS");
    const top = (await faceOf(page, "z"))!;
    let before = await viewOf(page);
    await page.mouse.move(top.x, top.y);
    await page.mouse.down();
    await page.mouse.move(part.x, part.y, { steps: 10 });
    await page.mouse.up();
    let after = await viewOf(page);
    expect(after.position).not.toEqual(before.position);
    await idleFor2s(page);
    expect(await viewOf(page)).toEqual(after);
    expect(await selectionOf(page)).toEqual({ things: [], from: null });

    // a drag that starts on the canvas and ends on the cube: the orbit turns the view; the
    // cube starts no turn of its own. The drag starts from the 3/4 view and is 260 px to the
    // right and 120 px up: an orbit of 117 degrees about the vertical and of 54 degrees down,
    // which ends 18 degrees or more from each face, edge and corner view.
    await viewButton(page, "3/4");
    const end = { x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 };
    const start = { x: end.x - 260, y: end.y + 120 };
    expect(
      await page.evaluate(
        ({ x, y }) => document.elementFromPoint(x, y)?.tagName,
        start,
      ),
    ).toBe("CANVAS");
    before = await viewOf(page);
    frames = await framesOf(page);
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.mouse.move(end.x, end.y, { steps: 10 });
    await page.mouse.up();
    after = await viewOf(page);
    expect(after.position).not.toEqual(before.position);
    // an orbit: the target stays
    after.target.forEach((t, k) => expect(t).toBeCloseTo(before.target[k], 9));
    expect(await framesOf(page)).toBeGreaterThan(frames);
    await idleFor2s(page);
    expect(await viewOf(page)).toEqual(after);
    expect(await atTargetOf(page)).toBeNull();
    expect(await selectionOf(page)).toEqual({ things: [], from: null });
  });

  await test.step("a click in the box of the triad over a part selects nothing and draws no frame; a drag that starts there does nothing", async () => {
    await viewButton(page, "Top");
    const triad = await triadOf(page);
    // the craft under the triad: a fit in its box
    let frames = await framesOf(page);
    await page.evaluate((r) => (window as any).__studio.fitIn(r), triad.rect);
    await settles(page, frames);
    /** A place in the triad box where the view would pick a part. */
    const over = await page.evaluate((r) => {
      const studio = (window as any).__studio;
      for (let y = r.y + 2; y < r.y + r.h; y += 2)
        for (let x = r.x + 2; x < r.x + r.w; x += 2) {
          const element = document.elementFromPoint(x, y);
          if (!element?.closest("[data-body-axes]")) continue;
          if (studio.pickAt(x, y)?.kind === "part") return { x, y };
        }
      return null;
    }, triad.rect);
    expect(over, "a part under the triad").not.toBeNull();
    const view = await viewOf(page);
    frames = await framesOf(page);
    await page.mouse.click(over!.x, over!.y);
    await idleFor2s(page);
    expect(await framesOf(page)).toBe(frames);
    expect(await selectionOf(page)).toEqual({ things: [], from: null });
    expect(await viewOf(page)).toEqual(view);
    // a drag from the triad box to the canvas: no orbit, no selection
    await page.mouse.move(over!.x, over!.y);
    await page.mouse.down();
    await page.mouse.move(over!.x - 200, over!.y + 120, { steps: 10 });
    await page.mouse.up();
    await idleFor2s(page);
    expect(await framesOf(page)).toBe(frames);
    expect(await selectionOf(page)).toEqual({ things: [], from: null });
    expect(await viewOf(page)).toEqual(view);
  });
});

test("F9 hides the view cube and the triad with the cards: the area hides, the cube takes no input, they are not drawn, no frame comes; F9 again shows them", async ({
  page,
}) => {
  // about 27 s: many waits for idle frames, each frame in software (SwiftShader, about 220 ms)
  test.setTimeout(60_000);
  await openedMinipoc(page, withoutJobs(withReferences()));
  await viewButton(page, "Top");
  await page.mouse.move(640, 790); // the pointer off the cube
  // the drawn triad of the Top view: x goes up, z (away from the person) is the sign "away"
  const top = await expectDrawnTriadOfTheView(page);
  expect("tip" in top.x && top.x.tip.y < top.x.start.y - 5).toBe(true);
  expect(top.z).toEqual({ sign: "away" });
  const area = page.locator("[data-cube-area]");
  const cube = page.locator("[data-view-cube]");
  await expect(area).toBeVisible();
  await expect(cube).not.toHaveAttribute("aria-disabled");
  await expectCubeDrawnFaceOn(page); // at DPR 1
  const rect = await areaOf(page);
  // the view with the cube and the triad hidden through the hook (the cards do not move)
  await showCube(page, false);
  const hidden = await shotOf(page, rect);
  await showCube(page, true);
  await page.keyboard.press("F9");
  await expect(area).toBeHidden();
  await expect(cube).toHaveAttribute("aria-disabled", "true"); // gizmo.enabled is false
  await quietFor2s(page);
  // the place of the cube and of the triad is as with them hidden: no pixel of the cube and no
  // pixel of an axis colour of the triad
  expect(
    (await differenceOf(page, await shotOf(page, rect), hidden, rect)).box,
  ).toBeNull();
  await page.keyboard.press("F9");
  await expect(area).toBeVisible();
  await expect(cube).not.toHaveAttribute("aria-disabled");
  await quiet(page);
  await expectCubeDrawnFaceOn(page);
  const { axes } = await drawnIn(page, (await triadOf(page)).rect);
  expect(
    Math.min(axes.x, axes.y, axes.z),
    JSON.stringify(axes),
  ).toBeGreaterThan(10);

  // F9, the Side view (Quick find: the bar of the view is hidden), F9: the cube and the
  // triad are drawn for the new view
  await page.keyboard.press("F9");
  await expect(area).toBeHidden();
  await quiet(page);
  await page.keyboard.press("Control+k");
  const list = page.getByRole("dialog");
  await expect(list).toBeVisible();
  await page.keyboard.type("Side");
  let frames = await framesOf(page);
  await list.getByRole("option", { name: /^Side/ }).first().click();
  await expect(list).toHaveCount(0);
  await settles(page, frames);
  frames = await framesOf(page);
  await page.keyboard.press("F9");
  await expect(area).toBeVisible();
  await settles(page, frames);
  await page.mouse.move(640, 790);
  await quiet(page);
  expect(await atTargetOf(page)).toBe("ny"); // the face Stbd: the Side view
  await expectCubeDrawnFaceOn(page);
  const side = await expectDrawnTriadOfTheView(page);
  expect("tip" in side.z && side.z.tip.y > side.z.start.y + 5).toBe(true);
  expect("tip" in side.x && side.x.tip.x > side.x.start.x + 5).toBe(true);
  expect(side.y).toEqual({ sign: "to you" });
});

// The body axes: a triad under the view cube, in the area of the cube (view/axes.ts). The card
// of the axes marker at the foot right is gone.

/** The hover text of the area of the cube and the triad. */
const AXES_TITLE = "Body axes: x forward, y starboard, z down";

test("the body axes are a triad under the view cube with no card: its place, the hover text, its directions in the 3/4 view and its colours, and no part under them after Fit all; at 1280 x 800 and at 1100 x 700 with a part selected they are inside the window, in the free area and under no card; an orbit with the mass labels shown does not place the view cube again, and the triad turns with the view", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  const record = await openedMinipoc(page, withoutJobs(withReferences()));
  const tree = page.locator('[data-panel="tree"]');

  await test.step("the body axes at 1600 x 900: a triad under the view cube with no card", async () => {
    // no element of the old card, and none of its words in the text of the page
    await expect(page.locator(".axes-marker")).toHaveCount(0);
    const text = await page.evaluate(() => document.body.innerText);
    expect(text).not.toMatch(/forward|starboard|\bdown\b/i);
    // the hover text is on the area, and the cube and the triad show it (no title of their
    // own)
    const area = page.locator("[data-cube-area]");
    await expect(area).toHaveAttribute("title", AXES_TITLE);
    expect(
      await page.evaluate(() =>
        ["[data-view-cube]", "[data-body-axes]"].map(
          (selector) =>
            document
              .querySelector(selector)
              ?.closest("[title]")
              ?.hasAttribute("data-cube-area") ?? false,
        ),
      ),
    ).toEqual([true, true]);
    // the place: nothing selected; the parameters card is at the top right of the view, so
    // the cube is 8 px left of it, at the top of the free area; the triad is centred under
    // the cube, 4 px under it
    const cube = await cubeRectOf(page);
    const triad = await triadOf(page);
    const params = await paramsRect(page);
    expect(params.x + params.w).toBe(1600 - 8);
    expect(params.x - (cube.x + cube.w)).toBe(8);
    expect(cube.y - (await freeOf(page)).y).toBe(8);
    expect(
      Math.abs(triad.rect.x + triad.rect.w / 2 - (cube.x + cube.w / 2)),
    ).toBeLessThanOrEqual(2);
    expect(triad.rect.y - (cube.y + cube.h)).toBeCloseTo(TRIAD_GAP_PX, 6);
    expect([triad.rect.w, triad.rect.h]).toEqual([TRIAD_PX, TRIAD_PX]);
    expect(triad.rect.x).toBeGreaterThanOrEqual(0);
    expect(triad.rect.x + triad.rect.w).toBeLessThanOrEqual(1600);
    expect(triad.rect.y + triad.rect.h).toBeLessThanOrEqual(900);
    expect(await areaOf(page)).toEqual({
      x: cube.x,
      y: cube.y,
      w: CUBE_PX,
      h: CUBE_PX + TRIAD_GAP_PX + TRIAD_PX,
    });
    // the 3/4 view (the first view): z goes down the screen, y to the side of the face Stbd
    // and x to the side of the face Bow
    directionOf(await viewOf(page)).forEach((v, k) =>
      expect(v).toBeCloseTo(THREE_QUARTER[k], 6),
    );
    const centre = { x: cube.x + cube.w / 2, y: cube.y + cube.h / 2 };
    const along = (line: Line, face: Point) =>
      (line.end.x - line.start.x) * (face.x - centre.x) +
      (line.end.y - line.start.y) * (face.y - centre.y);
    expect(triad.z.end.y).toBeGreaterThan(triad.z.start.y + 5);
    expect(along(triad.x, (await faceOf(page, "x"))!)).toBeGreaterThan(0);
    expect(along(triad.y, (await faceOf(page, "ny"))!)).toBeGreaterThan(0);
    for (const axis of ["x", "y", "z"] as const)
      for (const p of [triad[axis].start, triad[axis].end]) {
        expect(p.x).toBeGreaterThanOrEqual(triad.rect.x);
        expect(p.x).toBeLessThanOrEqual(triad.rect.x + triad.rect.w);
        expect(p.y).toBeGreaterThanOrEqual(triad.rect.y);
        expect(p.y).toBeLessThanOrEqual(triad.rect.y + triad.rect.h);
      }
    // the triad draws pixels of each of the three axis colours (the axis lines of the scene
    // are in both screenshots: they do not count)
    const { axes, box } = await drawnIn(page, triad.rect);
    expect(box).not.toBeNull();
    for (const axis of ["x", "y", "z"] as const)
      expect(axes[axis], JSON.stringify(axes)).toBeGreaterThan(10);
    // after Fit all no part meets the box of the cube and the triad
    const boxes = cornersOfParts(record);
    await viewButton(page, "Fit");
    expect(await partsUnderCube(page, boxes, [...boxes.keys()])).toEqual([]);
  });

  await test.step("at 1280 x 800 and at 1100 x 700 with a part selected the view cube and the triad are inside the window, in the free area and under no card", async () => {
    await tree.getByRole("treeitem", { name: "Struts", exact: true }).click();
    await tree.getByRole("treeitem", { name: /^rudder_port/ }).click();
    await expect(page.locator('[data-panel="selection"]')).toBeVisible();
    const rounded = (r: Rect) => [r.x, r.y, r.w, r.h].map(Math.round);
    const boxOf = async (selector: string) => {
      const box = (await page.locator(selector).boundingBox())!;
      return rounded({ x: box.x, y: box.y, w: box.width, h: box.height });
    };
    for (const size of [
      { width: 1280, height: 800 },
      { width: 1100, height: 700 },
    ]) {
      await page.setViewportSize(size);
      await page.waitForTimeout(300);
      const rect = await areaOf(page);
      // the elements are where the hook says
      await expect.poll(() => boxOf("[data-cube-area]")).toEqual(rounded(rect));
      expect(await boxOf("[data-view-cube]")).toEqual(
        rounded(await cubeRectOf(page)),
      );
      expect(await boxOf("[data-body-axes]")).toEqual(
        rounded((await triadOf(page)).rect),
      );
      expect([rect.w, rect.h]).toEqual([
        CUBE_PX,
        CUBE_PX + TRIAD_GAP_PX + TRIAD_PX,
      ]);
      expect(rect.x).toBeGreaterThanOrEqual(0);
      expect(rect.y).toBeGreaterThanOrEqual(0);
      expect(rect.x + rect.w).toBeLessThanOrEqual(size.width);
      expect(rect.y + rect.h).toBeLessThanOrEqual(size.height);
      const free = await freeOf(page);
      expect(rect.x).toBeGreaterThanOrEqual(free.x);
      expect(rect.y).toBeGreaterThanOrEqual(free.y);
      expect(rect.x + rect.w).toBeLessThanOrEqual(free.x + free.w);
      expect(rect.y + rect.h).toBeLessThanOrEqual(free.y + free.h);
      const cards = await coveredOf(page);
      expect(cards.length).toBeGreaterThan(0);
      for (const card of cards)
        expect(meets(rect, card), JSON.stringify({ size, card })).toBe(false);
    }
  });

  await test.step("an orbit with the mass labels shown does not place the view cube again; the triad turns with the view", async () => {
    await tree.getByRole("treeitem", { name: "Mass", exact: true }).click();
    await page
      .getByRole("button", { name: "Fit: show all of the craft" })
      .click();
    await expect(page.locator("[data-mark-label]").first()).toBeVisible();
    await quiet(page);
    const placed = () =>
      page.evaluate(() => (window as any).__studio.cube.placed());
    const before = await placed();
    const drawn = await expectDrawnTriadOfTheView(page);
    const frames = await framesOf(page);
    const free = await freeOf(page);
    const y = free.y + free.h - 60;
    const x = free.x + free.w / 2 - 150;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 300, y - 40, { steps: 30 });
    await page.mouse.up();
    await quiet(page);
    expect(await framesOf(page)).toBeGreaterThan(frames + 15);
    // the triad was drawn again for the new view (an arrow turned, or became a sign) and
    // the cube was not placed again
    const after = await expectDrawnTriadOfTheView(page);
    const turned = (["x", "y", "z"] as const).some((axis) => {
      const [a, b] = [drawn[axis], after[axis]];
      if (!("tip" in a) || !("tip" in b))
        return JSON.stringify(a) !== JSON.stringify(b);
      return Math.hypot(a.tip.x - b.tip.x, a.tip.y - b.tip.y) > 1;
    });
    expect(turned, JSON.stringify({ drawn, after })).toBe(true);
    expect(await placed()).toBe(before);
    // a change of a text in a card (it can change the size of the card) places the cube
    await page.evaluate(() => {
      const title = document.querySelector(
        '[data-panel="tree"] [data-card-title]',
      )!;
      const walker = document.createTreeWalker(title, NodeFilter.SHOW_TEXT);
      const node = walker.nextNode()!;
      node.nodeValue = `${node.nodeValue} `;
    });
    await expect.poll(placed).toBeGreaterThan(before);
  });
});

test.describe("with a device pixel ratio of 2", () => {
  test.use({ deviceScaleFactor: 2, viewport: { width: 1600, height: 900 } });

  test("the view cube keeps its size in CSS pixels and its place at the top right of the free area after a resize; it is drawn face on at the size of DPR 1, centred on its place", async ({
    page,
  }) => {
    await openedMinipoc(page, withoutJobs(withReferences()));
    expect(await page.evaluate(() => window.devicePixelRatio)).toBe(2);
    await viewButton(page, "Top");
    await page.mouse.move(800, 890); // the pointer off the cube
    const placed = async () => {
      const box = (await cubeBoxOf(page))!;
      const free = await freeOf(page);
      return {
        width: Math.round(box.width),
        height: Math.round(box.height),
        top: Math.round(box.y - free.y),
        right: Math.round(free.x + free.w - (box.x + box.width)),
      };
    };
    const expected = {
      width: CUBE_PX,
      height: CUBE_PX,
      top: CUBE_GAP_PX,
      right: CUBE_GAP_PX,
    };
    expect(await placed()).toEqual(expected);
    await expectCubeDrawnFaceOn(page);
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect.poll(placed).toEqual(expected);
    const box = (await cubeBoxOf(page))!;
    const rect = await cubeRectOf(page);
    expect(Math.round(box.x)).toBe(Math.round(rect.x));
    expect(Math.round(box.y)).toBe(Math.round(rect.y));
    await quiet(page);
    await expectCubeDrawnFaceOn(page);
  });
});
