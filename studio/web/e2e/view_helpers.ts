// The helpers that two or more of the view test files use (view.spec.ts, cube.spec.ts,
// grid.spec.ts). A helper that one file uses stays in that file.
import type { Page } from "@playwright/test";
import type { SceneMessage } from "../src/lib/link/protocol.ts";
import type { Rect } from "../src/lib/view/camera.ts";
import { recorded, type Recorded } from "../src/lib/testing/record.ts";
import {
  framesOf,
  replay,
  settles,
  twoFrames,
  withReferences,
  type View,
} from "./replay.ts";

/** The unit vector from the target to the camera. */
export const directionOf = (view: View) => {
  const d = view.position.map((p, k) => p - view.target[k]);
  const n = Math.hypot(...d);
  return d.map((v) => v / n);
};
/** The three-quarter view: the corner Top, Bow, Stbd of the view cube. */
export const THREE_QUARTER = [1, -1, 1].map((v) => v / Math.sqrt(3));

/** Open the page on the record of the small craft (a point mass, a radar and a propeller);
 *  wait for the parts and the frames of the first view. */
export async function openedMass(page: Page, record = recorded("small", 1)) {
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 4);
  await twoFrames(page);
  await page.waitForTimeout(300);
  return record.find((r) => r.message.type === "scene")!
    .message as SceneMessage;
}

/** The card of the tree. */
export const massTree = (page: Page) => page.locator('[data-panel="tree"]');

/** Open the page on the record of the MiniPOC with its references; wait for the parts and the
 *  first view. */
export async function openedMinipoc(page: Page, record = withReferences()) {
  const { open, send, end } = await replay(page, record);
  await page.goto("/?gl=webgl2");
  await open;
  send(0, end);
  await page.waitForFunction(() => (window as any).__studio?.drawnParts === 9);
  await twoFrames(page);
  await page.waitForTimeout(300);
  return record;
}

/** The rectangles of the cards and of the bars of the page that have a size. */
export const coveredOf = (page: Page): Promise<Rect[]> =>
  page.evaluate(() =>
    [...document.querySelectorAll("[data-card], [data-covers]")]
      .map((element) => element.getBoundingClientRect())
      .filter((r) => r.width > 0 && r.height > 0)
      .map((r) => ({ x: r.left, y: r.top, w: r.width, h: r.height })),
  );

/** The rectangle of the cube and of the triad under it: the cover of a fit (`cube.rect()`). */
export const areaOf = (page: Page): Promise<Rect> =>
  page.evaluate(() => (window as any).__studio.cube.rect());

/** The selection of the page hook. */
export const selectionOf = (page: Page) =>
  page.evaluate(() => (window as any).__studio.selection);

/** The free area of the window. */
export const freeOf = (page: Page): Promise<Rect> =>
  page.evaluate(() => (window as any).__studio.free);

/** True when the two rectangles overlap (a common edge is no overlap). */
export const meets = (a: Rect, b: Rect): boolean =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** A button of the bar of the view; wait for its frames. */
export async function viewButton(page: Page, label: string): Promise<void> {
  const before = await framesOf(page);
  await page
    .getByRole("button", { name: new RegExp(`^${label.replace("/", "\\/")}`) })
    .click();
  await settles(page, before);
}

/** For each part of `record`, the eight corners of the box of its loft, body axes. */
export function cornersOfParts(record: Recorded[]): Map<string, number[][]> {
  const boxes = new Map<string, number[][]>();
  for (const { message, frames } of record) {
    if (message.type !== "part") continue;
    const k = message.arrays.findIndex((a) => a.name === "loft_points");
    const points = new Float32Array(frames[k]);
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < points.length; i += 1) {
      min[i % 3] = Math.min(min[i % 3], points[i]);
      max[i % 3] = Math.max(max[i % 3], points[i]);
    }
    boxes.set(
      message.name,
      [0, 1, 2, 3, 4, 5, 6, 7].map((c) =>
        [0, 1, 2].map((axis) => (c & (1 << axis) ? max[axis] : min[axis])),
      ),
    );
  }
  return boxes;
}
