// The grid and the axis lines of the view (view/grid.ts) under `vite preview`, with no studio
// server, on the record of the MiniPOC: the pick, the fit, the blend of a line over the
// ground, the two fades and the views along the plane. The layer "Grid and axes" is on at the
// start.
import { expect, test, type Page } from "@playwright/test";
import type { Point } from "../src/lib/view/axes.ts";
import type { Rect } from "../src/lib/view/camera.ts";
import {
  framesOf,
  replay,
  settles,
  viewOf,
  withNoReference,
  withoutJobs,
  withReferences,
} from "./replay.ts";
import {
  areaOf,
  cornersOfParts,
  freeOf,
  meets,
  openedMinipoc,
  selectionOf,
  viewButton,
} from "./view_helpers.ts";

/** Switch the layer of the grid and the axes off (the hook of the layers) and wait for its
 *  frame. */
async function gridOff(page: Page): Promise<void> {
  const before = await framesOf(page);
  await page.evaluate(() => (window as any).__studio.layers.set("grid", false));
  await settles(page, before);
}
/** `rect` with `by` CSS pixels more on each side. */
const grown = (rect: Rect, by: number): Rect => ({
  x: rect.x - by,
  y: rect.y - by,
  w: rect.w + 2 * by,
  h: rect.h + 2 * by,
});
/** The grid of the page hook. */
type Grid = {
  size_m: number | null;
  step_m: number;
  lines: number;
  segments: number;
};
const gridOf = (page: Page): Promise<Grid> =>
  page.evaluate(() => (window as any).__studio.grid);

/** The red, green and blue of each pixel of a square of `2 * r + 1` CSS pixels about (x, y), at
 *  a device pixel ratio of 1. */
async function pixelsAt(
  page: Page,
  { x, y }: Point,
  r: number,
): Promise<number[][]> {
  const png = await page.screenshot({
    clip: {
      x: Math.round(x) - r,
      y: Math.round(y) - r,
      width: 2 * r + 1,
      height: 2 * r + 1,
    },
  });
  return page.evaluate(async (data) => {
    const image = new Image();
    image.src = `data:image/png;base64,${data}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const g = canvas.getContext("2d")!;
    g.drawImage(image, 0, 0);
    const px = g.getImageData(0, 0, canvas.width, canvas.height).data;
    const out: number[][] = [];
    for (let i = 0; i < px.length; i += 4)
      out.push([px[i], px[i + 1], px[i + 2]]);
    return out;
  }, png.toString("base64"));
}

/** The view ground of theme.css as red, green and blue. */
async function groundOf(page: Page): Promise<number[]> {
  const hex = await page.evaluate(() =>
    getComputedStyle(document.documentElement)
      .getPropertyValue("--view-background")
      .trim(),
  );
  return [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
}

/** The largest difference of a channel of `pixel` from `ground`. */
const offGround = (pixel: number[], ground: number[]) =>
  Math.max(...pixel.map((c, k) => Math.abs(c - ground[k])));

/** True when (x, y) is in the free area of the view and out of the rectangle of the cube and
 *  the triad, with `by` pixels to spare. */
async function inFreeView(page: Page, p: Point, by: number): Promise<boolean> {
  const free = await freeOf(page);
  const cube = await areaOf(page);
  const inside =
    p.x >= free.x + by &&
    p.x <= free.x + free.w - by &&
    p.y >= free.y + by &&
    p.y <= free.y + free.h - by;
  return inside && !meets(grown(cube, by), { x: p.x, y: p.y, w: 0, h: 0 });
}

const toScreen = (page: Page, body: number[]): Promise<Point> =>
  page.evaluate((b) => (window as any).__studio.toScreen(b), body);

test("a click on a part with the grid between the camera and the part selects the part; the grid and the axis lines are never picked; Fit all gives the same view with the layer Grid and axes on and off", async ({
  page,
}) => {
  const record = await openedMinipoc(page, withoutJobs(withReferences()));
  const boxes = cornersOfParts(record);
  /** The parts that are all under the plane z = 0 (body z > 0): the foils and the pods. */
  const under = [...boxes]
    .filter(([, corners]) => corners.every((c) => c[2] > 0))
    .map(([name]) => name);
  expect(under.length).toBeGreaterThan(0);

  await test.step("a click on a part with the grid between the camera and the part selects the part; the grid and the axis lines are never picked", async () => {
    await viewButton(page, "Top");
    const { step_m } = await gridOf(page);
    // the camera is above the plane z = 0 of the body axes (view z up: the body z is -z)
    const view = await viewOf(page);
    expect(view.position[2]).toBeGreaterThan(0);
    // a place on the grid line x = k * step (and on the axis line y for k = 0) where the view
    // picks a part that is all under the plane
    const found = await page.evaluate(
      ({ step, under }) => {
        const studio = (window as any).__studio;
        for (let k = -20; k <= 20; k += 1)
          for (let y = -0.6; y <= 0.6; y += 0.01) {
            const at = studio.toScreen([k * step, y, 0]);
            if (document.elementFromPoint(at.x, at.y)?.tagName !== "CANVAS")
              continue;
            const hit = studio.pickAt(at.x, at.y);
            if (hit?.kind === "part" && under.includes(hit.name))
              return { at, name: hit.name as string };
          }
        return null;
      },
      { step: step_m, under },
    );
    expect(found, "a part under a grid line").not.toBeNull();
    // the part is all under the plane (body z > 0): the grid is between the camera and the part
    for (const c of boxes.get(found!.name)!) expect(c[2]).toBeGreaterThan(0);
    await page.mouse.click(found!.at.x, found!.at.y);
    await expect
      .poll(() => selectionOf(page))
      .toEqual({ things: [found!.name], from: "view" });
    // where the view shows only the grid, the pick finds nothing: two places on grid lines
    // between the elevators and the pods (x = 0.5 m, ahead of the end of the axis line x), on
    // the line y = 0 and y = 0.2 m
    for (const body of [
      [0.5, 0, 0],
      [0.5, 0.2, 0],
    ]) {
      const at = await toScreen(page, body);
      expect(await inFreeView(page, at, 4)).toBe(true);
      expect(
        await page.evaluate(
          ({ x, y }) => (window as any).__studio.pickAt(x, y),
          at,
        ),
      ).toBeNull();
    }
  });

  await test.step("Fit all gives the same view with the layer Grid and axes on and off", async () => {
    // nothing selected: the ribbon has no tool Fit beside the button Fit of the bar
    await page
      .locator('[data-panel="selection"]')
      .getByRole("button", { name: /^Close/ })
      .click();
    await expect
      .poll(() => selectionOf(page))
      .toEqual({ things: [], from: null });
    await viewButton(page, "3/4");
    await viewButton(page, "Fit");
    const on = await viewOf(page);
    await gridOff(page);
    await viewButton(page, "Side"); // another view, then the 3/4 view and Fit again
    await viewButton(page, "3/4");
    await viewButton(page, "Fit");
    const off = await viewOf(page);
    on.position.forEach((v, k) => expect(off.position[k]).toBeCloseTo(v, 9));
    on.target.forEach((v, k) => expect(off.target[k]).toBeCloseTo(v, 9));
    expect(off.ortho).toBe(on.ortho);
  });
});

test.describe("at 1600 x 900", () => {
  test.use({ viewport: { width: 1600, height: 900 } });

  test("after Fit all in the 3/4 view a heavy grid line near the origin has the blend of its alpha over the ground; the far end of the line x = 0 is the view ground, also when it is in the window; the line is faint near its end; in the Side, Front and Back views with the orthographic camera no grid line is drawn on the plane, and the axis lines stay; in the Side view with the camera 4 sizes from the target, a heavy line in front of the camera has the blend of the fade of its place", async ({
    page,
  }) => {
    test.setTimeout(90_000); // many reads of the screen; each frame is drawn in software
    await openedMinipoc(page, withoutJobs(withReferences()));
    await viewButton(page, "3/4");
    await viewButton(page, "Fit");
    await page.mouse.move(800, 890); // the pointer off the cube
    const { step_m, lines } = await gridOf(page);
    expect(step_m).toBe(0.1); // the MiniPOC: 1.78 m
    const n = (lines / 2 - 1) / 2; // 2 * (2n + 1) lines
    const ground = await groundOf(page);
    const major = await lineOff(page, "--grid-major-alpha", ground);
    /** A place on the heavy line y = -10 steps, between two crossings, where the view picks
     *  nothing, in the free area, with the line of sight 30 degrees or more from the plane
     *  (no fade with the line of sight). */
    const onLine = async (): Promise<Point | null> => {
      for (let k = -30; k <= 30; k += 1) {
        const place = [(k + 0.5) * step_m, -10 * step_m, 0];
        if ((await sightFadeAt(page, place)) < 1) continue;
        const at = await toScreen(page, place);
        if (!(await inFreeView(page, at, 4))) continue;
        const hit = await page.evaluate(
          ({ x, y }) => (window as any).__studio.pickAt(x, y),
          at,
        );
        if (hit === null) return at;
      }
      return null;
    };
    /** The far end of the line x = 0 (port, away from the camera) on the screen. */
    const farEnd = () => toScreen(page, [0, -n * step_m, 0]);
    const expectLineDrawn = async () => {
      const at = await onLine();
      expect(at, "a free place on a grid line").not.toBeNull();
      const most = mostOff(await pixelsAt(page, at!, 1), ground);
      const facts = JSON.stringify({ at, most, major });
      // the line is there, and it is the heavy line blended over the ground
      expect(most, facts).toBeGreaterThan(0.5 * major);
      expect(Math.abs(most - major), facts).toBeLessThanOrEqual(LINE_TOLERANCE);
    };
    const expectFarEndGround = async () => {
      const end = await farEnd();
      const pixel = (await pixelsAt(page, end, 0))[0];
      expect(
        offGround(pixel, ground),
        JSON.stringify({ end, pixel }),
      ).toBeLessThanOrEqual(3);
    };
    await expectLineDrawn();
    // the same line fades with the line of sight: a place on it, away from the camera, where
    // the factor of the line of sight is 0.3 to 0.7 (the distance from the origin is under 3
    // sizes: no fade with the distance), has the heavy line times that factor
    let low: { place: number[]; sight: number; at: Point } | null = null;
    for (let k = -30; k <= 30 && low === null; k += 1) {
      const place = [(k + 0.5) * step_m, -10 * step_m, 0];
      const sight = await sightFadeAt(page, place);
      if (sight < 0.3 || sight > 0.7) continue;
      const at = await toScreen(page, place);
      if (!(await inFreeView(page, at, 4))) continue;
      const hit = await page.evaluate(
        ({ x, y }) => (window as any).__studio.pickAt(x, y),
        at,
      );
      if (hit === null) low = { place, sight, at };
    }
    expect(low, "a place in the fade of the line of sight").not.toBeNull();
    const lowMost = mostOff(await pixelsAt(page, low!.at, 1), ground);
    const lowFacts = JSON.stringify({ low, lowMost, major });
    expect(lowMost, lowFacts).toBeGreaterThanOrEqual(2);
    expect(lowMost, lowFacts).toBeLessThan(0.8 * major);
    expect(
      Math.abs(lowMost - low!.sight * major),
      lowFacts,
    ).toBeLessThanOrEqual(SIGHT_TOLERANCE);
    const inView = await inFreeView(page, await farEnd(), 2);
    test.info().annotations.push({
      type: "far end after Fit all",
      description: inView ? "in the view" : "out of the view",
    });
    if (inView) await expectFarEndGround();
    // a zoom out puts the far end in the view: it is the view ground there too
    for (
      let k = 0;
      k < 40 && !(await inFreeView(page, await farEnd(), 20));
      k += 1
    ) {
      const before = await framesOf(page);
      await page.mouse.move(800, 600);
      await page.mouse.wheel(0, 200);
      await expect.poll(() => framesOf(page)).toBeGreaterThan(before);
    }
    expect(
      await inFreeView(page, await farEnd(), 20),
      "the far end in the view",
    ).toBe(true);
    await page.mouse.move(800, 890);
    await page.waitForTimeout(300);
    await expectLineDrawn();
    await expectFarEndGround();
    const { size_m } = await gridOf(page);
    // the line x = 0 fades with the distance: at 5 sizes from the origin (the fade is 1/3
    // there) it is there and faint: the most off-ground pixel of a 3 x 3 square is 2 or more
    // and half of the heavy line near the origin or less. The place is on the starboard side
    // of the line, the side of the camera: the line of sight is 30 degrees or more from the
    // plane there (no fade with the line of sight). (The place was at 5.5 sizes on the port
    // side with the alpha 0.22: 1/6 of the alpha 0.15 is under 3 of 255.)
    const end = [0, 5 * size_m!, 0];
    await zoomOutUntil(page, () => toScreen(page, end));
    expect(await sightFadeAt(page, end)).toBe(1);
    const faint = await toScreen(page, end);
    const most = mostOff(await pixelsAt(page, faint, 1), ground);
    expect(most, JSON.stringify({ faint, most })).toBeGreaterThanOrEqual(2);
    expect(most, JSON.stringify({ faint, most })).toBeLessThanOrEqual(
      0.5 * major,
    );

    // in the Side, Front and Back views with the orthographic camera the plane of the grid is
    // seen along its edge: no grid line is drawn on it, and the axis lines stay
    await page.getByText("Orthographic", { exact: true }).click();
    for (const name of ["Side", "Front", "Back"]) {
      await viewButton(page, name);
      await viewButton(page, "Fit");
      await page.mouse.move(800, 890); // the pointer off the cube
      await page.waitForTimeout(300);
      // the plane is a line on the screen. Places on it, half a step from a grid line, where
      // the view picks nothing, on the two sides of the origin (along x in the Side view,
      // along y in the Front and Back views), off the axis line of the positive side: each is
      // the view ground
      const axisEnd = 0.25 * size_m!;
      let checked = 0;
      for (let j = 3; j <= 60 && checked < 6; j += 1)
        for (const side of [-1, 1]) {
          const d = side * (j + 0.5) * step_m;
          if (d > 0 && d < axisEnd + step_m) continue; // on the axis line
          const place = name === "Side" ? [d, 0, 0] : [0, d, 0];
          expect(await sightFadeAt(page, place)).toBe(0);
          const at = await toScreen(page, place);
          if (!(await inFreeView(page, at, 4))) continue;
          const hit = await page.evaluate(
            ({ x, y }) => (window as any).__studio.pickAt(x, y),
            at,
          );
          if (hit !== null) continue;
          const most = mostOff(await pixelsAt(page, at, 2), ground);
          expect(
            most,
            JSON.stringify({ name, place, at, most }),
          ).toBeLessThanOrEqual(3);
          checked += 1;
        }
      expect(checked, `${name}: places on the plane`).toBeGreaterThanOrEqual(3);
      // an axis line that lies across the screen is drawn: its middle is not the ground
      const middle = (0.25 * size_m!) / 2;
      const axis = name === "Side" ? [middle, 0, 0] : [0, middle, 0];
      const on = mostOff(
        await pixelsAt(page, await toScreen(page, axis), 2),
        ground,
      );
      expect(on, `${name}: the axis line`).toBeGreaterThan(40);
    }

    await test.step("the perspective camera again, the 3/4 view and the Fit of front_foil", async () => {
      // the target goes to the front foil, 0.29 m under the plane and near the heavy line
      // x = 1 m: in the Side view the camera is then 0.29 m off the plane, near that line.
      // (The target of the MiniPOC with its references is 0.04 m off the plane: no place of
      // the fade band in the view has a line of sight 10 degrees or more from the plane.)
      // The panel card closes again: the free area is larger, the view stays.
      await page.getByText("Perspective", { exact: true }).click();
      await viewButton(page, "3/4");
      await page
        .locator('[data-panel="tree"]')
        .getByRole("treeitem", { name: "front_foil", exact: true })
        .click();
      const before = await framesOf(page);
      await page
        .locator('[data-area="ribbon"]')
        .getByRole("button", { name: "Fit", exact: true })
        .click();
      await settles(page, before);
      expect((await viewOf(page)).target[2]).toBeLessThan(-0.2); // view z up: body z 0.29
      await page
        .locator('[data-panel="selection"]')
        .getByRole("button", { name: "Close front_foil" })
        .click();
      await expect(page.locator('[data-panel="selection"]')).toHaveCount(0);
    });

    await test.step("in the Side view with the camera 4 sizes from the target, a heavy line in front of the camera has the blend of the fade of its place", async () => {
      await viewButton(page, "Side");
      const { step_m, size_m } = await gridOf(page);
      const size = size_m!;
      // the camera goes back to 4 sizes from the target (the wheel)
      const distance = async () => {
        const v = await viewOf(page);
        return Math.hypot(...v.position.map((p, k) => p - v.target[k]));
      };
      for (let k = 0; k < 60 && (await distance()) < 4 * size; k += 1) {
        const before = await framesOf(page);
        await page.mouse.move(800, 600);
        await page.mouse.wheel(0, 100);
        await expect.poll(() => framesOf(page)).toBeGreaterThan(before);
      }
      expect(await distance()).toBeGreaterThanOrEqual(4 * size);
      await page.mouse.move(800, 890); // the pointer off the cube
      await page.waitForTimeout(300);
      const view = await viewOf(page);
      // the body place of the camera: (x, -y, -z) of the view; it is to starboard (+y)
      const camera = [view.position[0], -view.position[1], -view.position[2]];
      const ground = await groundOf(page);
      const major = await lineOff(page, "--grid-major-alpha", ground);
      // the heavy line x = k * step nearest the target, and the place on it nearest the camera
      // that is in the free view (between two crossings), in the band of the fade (3 to 6 sizes),
      // where the line of sight is 10 to 30 degrees from the plane (both fades apply there)
      const k = 10 * Math.round(view.target[0] / step_m / 10);
      let place: number[] | null = null;
      const tried: unknown[] = [];
      for (
        let j = Math.floor(camera[1] / step_m) - 2;
        j * step_m > 3 * size;
        j -= 1
      ) {
        const candidate = [k * step_m, (j + 0.5) * step_m, 0];
        const sightThere = await sightFadeAt(page, candidate);
        tried.push([
          j,
          Math.round(sightThere * 100) / 100,
          await toScreen(page, candidate),
        ]);
        if (sightThere <= 0.2 || sightThere >= 1) continue;
        if (await inFreeView(page, await toScreen(page, candidate), 10)) {
          place = candidate;
          break;
        }
      }
      expect(
        place,
        `a place in the fade band in view: ${JSON.stringify({ camera, target: view.target, free: await freeOf(page), tried: tried.slice(0, 12) })}`,
      ).not.toBeNull();
      const r = Math.hypot(place![0], place![1]) / size;
      // the fade of the distance times the fade of the line of sight: the camera is near the
      // plane, so the line of sight to the place is at a small angle (the search above took
      // only a place with a sight fade over 0.2 and under 1)
      const sight = await sightFadeAt(page, place!);
      const fade = Math.min(1, Math.max(0, (6 - r) / 3)) * sight;
      const at = await toScreen(page, place!);
      const most = mostOff(await pixelsAt(page, at, 1), ground);
      const facts = JSON.stringify({
        camera,
        place,
        r,
        sight,
        fade,
        most,
        major,
        at,
      });
      expect(most, facts).toBeGreaterThanOrEqual(2);
      expect(Math.abs(most - fade * major), facts).toBeLessThanOrEqual(
        SIDE_TOLERANCE,
      );
      // far from the camera the line of sight is along the plane: the same line is not drawn
      // there. Places on it from 0.5 to 2.5 sizes from the origin, between two crossings, where
      // the view picks nothing: each is the view ground
      let alongPlane = 0;
      for (
        let j = Math.round((0.5 * size) / step_m);
        (j + 0.5) * step_m < 2.5 * size && alongPlane < 4;
        j += 3
      ) {
        const far = [k * step_m, (j + 0.5) * step_m, 0];
        if ((await sightFadeAt(page, far)) > 0) continue;
        const farAt = await toScreen(page, far);
        if (!(await inFreeView(page, farAt, 4))) continue;
        const hit = await page.evaluate(
          ({ x, y }) => (window as any).__studio.pickAt(x, y),
          farAt,
        );
        if (hit !== null) continue;
        const pixel = mostOff(await pixelsAt(page, farAt, 1), ground);
        expect(
          pixel,
          JSON.stringify({ far, farAt, pixel }),
        ).toBeLessThanOrEqual(3);
        alongPlane += 1;
      }
      expect(alongPlane, "places along the plane").toBeGreaterThanOrEqual(2);
    });
  });

  test("the fade is round: a crossing of two heavy lines on the diagonal x = y at about 4.5 sizes from the origin is about half as dark as a crossing near the origin", async ({
    page,
  }) => {
    // about 30 s of screenshots and reads of the screen; the replay tier draws each frame in
    // software, and a busy CPU is slower
    test.setTimeout(90_000);
    // the MiniPOC with no reference: the target of the view is near the origin (the references
    // of the record are 3 m ahead of the parts)
    const { open, send, end } = await replay(
      page,
      withoutJobs(withNoReference()),
    );
    await page.goto("/?gl=webgl2");
    await open;
    send(0, end);
    await page.waitForFunction(
      () => (window as any).__studio?.drawnParts === 9,
    );
    await page.waitForTimeout(300);
    await viewButton(page, "3/4");
    await viewButton(page, "Fit");
    await test.step("the fade is round", async () => {
      const { step_m, size_m } = await gridOf(page);
      const ground = await groundOf(page);
      // the heavy crossing (k, k) steps, k a multiple of 10, nearest to 4.5 sizes (forward and
      // to starboard: to the camera, so the line of sight is 30 degrees or more from the plane
      // and the fade with the line of sight is 1 there; away from the camera it is not)
      const k = 10 * Math.round((4.5 * size_m!) / (Math.SQRT2 * step_m) / 10);
      const place = [k * step_m, k * step_m, 0];
      const r = Math.hypot(place[0], place[1]) / size_m!;
      expect(r).toBeGreaterThan(4);
      expect(r).toBeLessThan(5);
      const fade = (6 - r) / 3; // gridFade of the round distance
      // The measure: the sum of the differences from the ground over a square of 5 x 5 px about
      // a crossing. The cover of a line in one pixel and in the next pixel add to a constant, so
      // the sum does not change with the place of the lines in their pixels (the darkest pixel
      // does). A thin line of a step between the heavy lines must be out of the square: a step is
      // 4.5 px or more on the screen.
      /** The crossing at `p`: its place on the screen, the length of one step on the screen there
       *  (the less of x and y), the sum of its square and its darkest pixel. */
      const read = async (p: number[]) => {
        const at = await toScreen(page, p);
        const ends = [
          await toScreen(page, [p[0] + step_m, p[1], 0]),
          await toScreen(page, [p[0], p[1] + step_m, 0]),
        ];
        const step = Math.min(
          ...ends.map((e) => Math.hypot(e.x - at.x, e.y - at.y)),
        );
        const pixels = await pixelsAt(page, at, 2);
        const sum = pixels.reduce(
          (s, pixel) => s + offGround(pixel, ground),
          0,
        );
        return { at, step, sum, most: mostOff(pixels, ground) };
      };
      // The near crossing, read in the view of Fit (a step is many pixels there; after the zoom
      // out it is about 3 px at 10 steps from the origin): a heavy crossing 10 steps from the axes
      // (in full alpha, out of the axis lines), in the free view, with the full fade of the line
      // of sight, and with no part or reference in its square. (The MiniPOC with no reference
      // fills the view of Fit: when no such crossing is in it, the wheel zooms out one step
      // at a time.)
      let near: Awaited<ReturnType<typeof read>> | null = null;
      for (let zoom = 0; zoom < 10 && near === null; zoom += 1) {
        if (zoom > 0) {
          const frames = await framesOf(page);
          await page.mouse.move(800, 600);
          await page.mouse.wheel(0, 100);
          await expect.poll(() => framesOf(page)).toBeGreaterThan(frames);
          await page.mouse.move(800, 890); // the pointer off the cube
          await page.waitForTimeout(300);
        }
        for (const [i, j] of [
          [10, 10],
          [10, -10],
          [-10, 10],
          [-10, -10],
        ]) {
          const p = [i * step_m, j * step_m, 0];
          const c = await toScreen(page, p);
          if (!(await inFreeView(page, c, 4))) continue;
          if ((await sightFadeAt(page, p)) !== 1) continue;
          const clear = await page.evaluate(
            (c) =>
              [-2, 0, 2].every((dx) =>
                [-2, 0, 2].every(
                  (dy) =>
                    (window as any).__studio.pickAt(c.x + dx, c.y + dy) ===
                    null,
                ),
              ),
            c,
          );
          if (!clear) continue;
          near = await read(p);
          break;
        }
      }
      expect(near, "a near crossing in the view of Fit").not.toBeNull();
      await zoomOutUntil(page, () => toScreen(page, place));
      expect(await sightFadeAt(page, place)).toBe(1);
      const far = await read(place);
      const ratio = far.sum / near!.sum;
      const facts = JSON.stringify({ r, fade, ratio, near, far });
      console.log(`the fade is round: ${facts}`);
      // The guard of the round metric: a page with a fade by max(|x|, |y|) (a square) fails here.
      // The ratio of the 3/4 view does not find that fade: on such a page it was 0.66, under
      // 0.75. The guard comes before the checks of the 3/4 view, so that such a page fails at the
      // guard. Two heavy crossings at the same round distance from the origin (within one step):
      // the diagonal one, (-k, -k) steps, and one 20 to 30 degrees from the axis y, (-a, -b).
      // With the round fade their sums are about equal; with the square fade the diagonal one is
      // much darker (its max(|x|, |y|) is k, the max of the other is b). The numbers of the
      // comment of the record of a catamaran of 1.06 m (step 0.05 m) were: (-70, -70) and
      // (-40, -90), 98.99 and 98.49 steps from the origin; the ratio of the fades (diagonal over
      // the other) 0.98 round and 1.54 square.
      const fadeOf = (distance_m: number) =>
        Math.min(1, Math.max(0, (6 - distance_m / size_m!) / 3)); // gridFade
      const roundOf = (p: number[]) => fadeOf(Math.hypot(p[0], p[1]));
      const squareOf = (p: number[]) =>
        fadeOf(Math.max(Math.abs(p[0]), Math.abs(p[1])));
      let other: number[] | null = null;
      for (let b = 10; b <= 400 && other === null; b += 10)
        for (let a = 10; a < b && other === null; a += 10) {
          const angle = (Math.atan2(a, b) * 180) / Math.PI;
          const off = Math.abs(Math.hypot(a, b) - Math.SQRT2 * k);
          if (off <= 1 && angle >= 20 && angle <= 30) other = [a, b];
        }
      expect(
        other,
        "a heavy crossing at the distance of (k, k)",
      ).not.toBeNull();
      // aft and to port: under the target and at its left in the Top view, away from the cube
      const diagonal = [-k * step_m, -k * step_m, 0];
      const across = [-other![0] * step_m, -other![1] * step_m, 0];
      const expectedRound = roundOf(diagonal) / roundOf(across);
      const expectedSquare = squareOf(diagonal) / squareOf(across);
      expect(expectedSquare / expectedRound).toBeGreaterThanOrEqual(1.4);
      const upper = (expectedRound + expectedSquare) / 2;
      // The Top view: the plane is parallel to the screen, so each crossing has the same shape
      // on the screen. The target is not on the origin (no hook puts it there). Thus the checks
      // are: the fade of the line of sight is 1 at the two places, and the two places are at
      // about the same distance from the point under the camera (less than 5 steps apart). A
      // zoom out (the target stays) until the two places are in the free view.
      await viewButton(page, "Top");
      await viewButton(page, "Fit");
      /** The place of the two that is not in the free view yet, else the diagonal one. */
      const notInView = async (): Promise<Point> => {
        for (const p of [diagonal, across]) {
          const at = await toScreen(page, p);
          if (!(await inFreeView(page, at, 20))) return at;
        }
        return toScreen(page, diagonal);
      };
      await zoomOutUntil(page, notInView);
      const top = await viewOf(page);
      const under = [top.position[0], -top.position[1]]; // body x and y of the camera
      const fromUnder = (p: number[]) =>
        Math.hypot(p[0] - under[0], p[1] - under[1]) / step_m;
      const crossings: Awaited<ReturnType<typeof read>>[] = [];
      for (const p of [diagonal, across]) {
        const c = await toScreen(page, p);
        expect(await inFreeView(page, c, 20)).toBe(true);
        expect(await sightFadeAt(page, p)).toBe(1);
        const clear = await page.evaluate(
          (c) =>
            [-2, 0, 2].every((dx) =>
              [-2, 0, 2].every(
                (dy) =>
                  (window as any).__studio.pickAt(c.x + dx, c.y + dy) === null,
              ),
            ),
          c,
        );
        expect(clear, "no part in the square of a crossing").toBe(true);
        crossings.push(await read(p));
      }
      const [onDiagonal, offDiagonal] = crossings;
      const measured = onDiagonal.sum / offDiagonal.sum;
      const guard = JSON.stringify({
        other,
        expectedRound,
        expectedSquare,
        upper,
        measured,
        fromUnder: [fromUnder(diagonal), fromUnder(across)],
        onDiagonal,
        offDiagonal,
      });
      console.log(`the fade is round, the guard: ${guard}`);
      expect(
        Math.abs(fromUnder(diagonal) - fromUnder(across)),
        guard,
      ).toBeLessThan(5);
      for (const { step, most } of crossings) {
        expect(
          step,
          `a thin line in a square: ${guard}`,
        ).toBeGreaterThanOrEqual(4.5);
        expect(most, guard).toBeGreaterThanOrEqual(2);
      }
      expect(measured, guard).toBeGreaterThan(0.7);
      expect(measured, guard).toBeLessThan(upper);
      // the checks of the 3/4 view
      for (const { step } of [near!, far])
        expect(
          step,
          `a thin line in a square: ${facts}`,
        ).toBeGreaterThanOrEqual(4.5);
      // the line is there; the ratio of the sums is near the round fade f (0.44 here; the tokens
      // give 0.43 for the ratio, a run gave 0.32: the cause of that difference is not shown), not
      // near the full value (with the square distance, 3.3 sizes, the fade would be 0.9; the
      // tokens give 0.90 for the ratio)
      expect(far.most, facts).toBeGreaterThanOrEqual(2);
      expect(ratio, facts).toBeGreaterThan(0.2);
      expect(ratio, facts).toBeLessThan(0.75);
    });
  });
});

/** The tolerances, of 255, of a heavy grid line against the blend of its alpha over the ground
 *  near the origin, of the place with the fade of the line of sight, and of the Side view
 *  check (their measures are in the reports of task 2 and task 4). The heavy line is 16 of 255
 *  off the ground with the alpha 0.15 (it was 24 with 0.22): the tolerances are smaller in the
 *  same ratio or more (they were 10 and 8). */
const LINE_TOLERANCE = 6;
const SIGHT_TOLERANCE = 4;
const SIDE_TOLERANCE = 3;

/** The two angles of the fade of the grid with the line of sight, degrees (SIGHT_NONE_RAD and
 *  SIGHT_FULL_RAD of grid.ts). */
const SIGHT_NONE_DEG = 10;
const SIGHT_FULL_DEG = 30;

/** The factor of the alpha of the grid at the body place `place` of the plane z = 0 for the
 *  view now (grid.ts, `gridSightFade`): 0 when the line of sight to the place is 10 degrees or
 *  less from the plane, 1 from 30 degrees, a straight line in the sine between. The line of
 *  sight is the line from the camera to the place; with the orthographic camera, the view
 *  direction. */
async function sightFadeAt(page: Page, place: number[]): Promise<number> {
  const view = await viewOf(page);
  // body axes: (x, -y, -z) of the view axes
  const body = (v: number[]) => [v[0], -v[1], -v[2]];
  const camera = body(view.position);
  const to = view.ortho ? body(view.target) : place;
  const sight = to.map((c, k) => c - camera[k]);
  const sine = Math.abs(sight[2]) / Math.hypot(...sight);
  const low = Math.sin((SIGHT_NONE_DEG * Math.PI) / 180);
  const high = Math.sin((SIGHT_FULL_DEG * Math.PI) / 180);
  return Math.min(1, Math.max(0, (sine - low) / (high - low)));
}

/** The largest difference from the ground, of 255, of the grid line tone `--grid-line` blended
 *  over the ground with the alpha of the token `alphaName`. The renderer blends in linear
 *  colour (the working colour space of three.js), then gives sRGB: the same here. */
async function lineOff(
  page: Page,
  alphaName: string,
  ground: number[],
): Promise<number> {
  const [hex, alpha] = await page.evaluate((n) => {
    const style = getComputedStyle(document.documentElement);
    return [
      style.getPropertyValue("--grid-line").trim(),
      style.getPropertyValue(n).trim(),
    ];
  }, alphaName);
  const a = parseFloat(alpha);
  const line = [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
  const linear = (c: number) => {
    const v = c / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const srgb = (v: number) =>
    255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055);
  const blend = ground.map((g, k) =>
    srgb(linear(g) * (1 - a) + linear(line[k]) * a),
  );
  return offGround(blend, ground);
}

/** The largest difference from the ground of the pixels. */
const mostOff = (pixels: number[][], ground: number[]) =>
  Math.max(...pixels.map((p) => offGround(p, ground)));

/** Zoom out with the wheel until the place `at()` is in the free view (20 px to spare). */
async function zoomOutUntil(
  page: Page,
  at: () => Promise<Point>,
): Promise<void> {
  for (let k = 0; k < 40 && !(await inFreeView(page, await at(), 20)); k += 1) {
    const before = await framesOf(page);
    await page.mouse.move(800, 600);
    await page.mouse.wheel(0, 200);
    await expect.poll(() => framesOf(page)).toBeGreaterThan(before);
  }
  expect(await inFreeView(page, await at(), 20), "the place in the view").toBe(
    true,
  );
  await page.mouse.move(800, 890); // the pointer off the cube
  await page.waitForTimeout(300);
}
