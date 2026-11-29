// The rectangles of the window that the page covers: each card (`data-card`, blocks/Card.svelte)
// and each element with `data-covers` (the header, the ribbon, the foot line, the bar of the
// view, the axes marker) that is shown. The free area of the view is between them. They are
// read from the DOM at each use: thus a card that changes size or is made small, a card that
// comes or goes, the key F9 and a new size of the window count at the next fit.
import { freeArea, type Rect, type Size } from "#lib/view/camera.ts";

/** The rectangles of the cards and of the elements with `data-covers` that have a size (a
 *  hidden element has none). */
export function coveredRects(root: ParentNode = document): Rect[] {
  return [...root.querySelectorAll<HTMLElement>("[data-card], [data-covers]")]
    .map((element) => element.getBoundingClientRect())
    .filter((r) => r.width > 0 && r.height > 0)
    .map((r) => ({ x: r.left, y: r.top, w: r.width, h: r.height }));
}

/** The free area of the window: the largest rectangle that nothing of the page covers. After
 *  F9 only the header covers: the free area is the window under it. */
export function freeNow(window: Size): Rect {
  return freeArea(window, coveredRects());
}
