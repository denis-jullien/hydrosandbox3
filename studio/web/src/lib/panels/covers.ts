// The rectangles of the window that the page covers: each card (`data-card`, blocks/Card.svelte)
// and each element with `data-covers` (the bar of the view, the axes marker, the band, the job
// strip, the line of the back end) that is shown. They are read from the DOM at each use: thus a panel that changes size or
// is made small, and a new size of the window, count at the next fit.
import { freeArea, type Rect, type Size } from "#lib/view/camera.ts";

/** The rectangles of the cards and of the elements with `data-covers` that have a size. */
export function coveredRects(root: ParentNode = document): Rect[] {
  return [...root.querySelectorAll<HTMLElement>("[data-card], [data-covers]")]
    .map((element) => element.getBoundingClientRect())
    .filter((r) => r.width > 0 && r.height > 0)
    .map((r) => ({ x: r.left, y: r.top, w: r.width, h: r.height }));
}

/** The free area of the window: the window when the panels are hidden (F9), else the
 *  largest rectangle that nothing of the page covers. */
export function freeNow(window: Size, panelsShown: boolean): Rect {
  return freeArea(window, panelsShown ? coveredRects() : []);
}
