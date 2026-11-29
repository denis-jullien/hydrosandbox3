// What the pointer in the view shows (design 9.5): the name of the thing under the cursor
// (the hover), and the small box of a pick on a reference (its group and the point in body
// axes). A click on a part selects it; a click on empty space clears the selection; a click on
// a reference does not change the selection: it shows the box. Each click closes the box that
// was open.
import type { Vec3 } from "#lib/view/camera.ts";
import { hoverText, pointText, pointTitle, type Hit } from "#lib/view/pick.ts";
import type { Selection } from "./selection.svelte.ts";

/** A text at a place of the window, CSS pixels. */
export type Label = { text: string; x: number; y: number };

/** The box of a pick on a reference: its text, the full values for its title, and the point
 *  in body axes (the page puts the box at its place on the screen). */
export type PointBox = { text: string; title: string; point: Vec3 };

/** The top left corner of a text of `size` beside the place `at`: `offset` right of it and
 *  under it, or left of it and over it where the window has no room; never out of the window
 *  (a gap of `offset` at its edges when it has room). CSS pixels. */
export function beside(
  at: { x: number; y: number },
  size: { w: number; h: number },
  window: { w: number; h: number },
  offset: number,
): { x: number; y: number } {
  const place = (p: number, s: number, w: number) => {
    const after = p + offset;
    if (after + s <= w - offset) return after;
    return Math.max(0, Math.min(p - offset - s, w - s));
  };
  return { x: place(at.x, size.w, window.w), y: place(at.y, size.h, window.h) };
}

export class Pointed {
  hover = $state.raw<Label | null>(null);
  box = $state.raw<PointBox | null>(null);

  /** A click in the view at (x, y) that picked `hit` (null: empty space). */
  click(hit: Hit | null, selection: Selection): void {
    this.box = null;
    if (hit === null) selection.clear();
    else if (hit.kind === "part") selection.select([hit.name], "view");
    else
      this.box = {
        text: pointText(hit),
        title: pointTitle(hit.point),
        point: hit.point,
      };
  }

  /** The pointer is at (x, y) over `hit` (null: nothing). A new value only for a change. */
  hovered(hit: Hit | null, x: number, y: number): void {
    if (hit === null) {
      this.hover = null;
      return;
    }
    const text = hoverText(hit);
    const old = this.hover;
    if (old && old.text === text && old.x === x && old.y === y) return;
    this.hover = { text, x, y };
  }

  closeBox(): void {
    this.box = null;
  }
}
