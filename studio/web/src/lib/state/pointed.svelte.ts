// What the pointer in the view shows (design 9.5): the name of the thing under the cursor
// (the hover), and the small box of a pick on a reference (its group and the point in the
// axes of the tab). A click on a part or on a mass mark selects its thing; a click on empty
// space clears the selection; a click on a reference does not change the selection: it shows
// the box. Each click closes the box that was open. The box and the hover go when the drawn
// object of their thing goes or is made again (a new craft, a new reference message), when
// the drawing is disposed, and at a change of tab (the page clears them). The box goes when
// its group is no longer shown (a switch of the layers, an isolation).
import type { Vec3 } from "#lib/view/camera.ts";
import {
  hoverText,
  pointText,
  pointTitle,
  type Hit,
  type Shown,
} from "#lib/view/pick.ts";
import type { Selection } from "./selection.svelte.ts";

/** A text at a place of the window, CSS pixels, for the thing `kind` `name`. */
export type Label = {
  text: string;
  x: number;
  y: number;
  kind: Hit["kind"];
  name: string;
};

/** The box of a pick on a reference: its text, the full values for its title, and the point
 *  in the axes of the tab (the page puts the box at its place on the screen). */
export type PointBox = {
  text: string;
  title: string;
  point: Vec3;
  reference: string;
  group: string;
};

/** Names of drawn objects that went or were made again (craft.ts, `removed`). */
export type Removed = {
  parts: ReadonlySet<string>;
  references: ReadonlySet<string>;
};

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

  /** A click in the view at (x, y) that picked `hit` (null: empty space; its point in the axes
   *  of the tab). `axes`: the words of those axes (tab_scene.ts, `Axes.words`). */
  click(hit: Hit | null, selection: Selection, axes: string): void {
    this.box = null;
    if (hit === null) selection.clear();
    else if (hit.kind !== "reference") selection.select([hit.name], "view");
    else
      this.box = {
        text: pointText(hit, axes),
        title: pointTitle(hit.point, axes),
        point: hit.point,
        reference: hit.name,
        group: hit.group,
      };
  }

  /** The pointer is at (x, y) over `hit` (null: nothing). `names`: the names on the screen of
   *  the things of the tab (tab_scene.ts). A new value only for a change. */
  hovered(
    hit: Hit | null,
    x: number,
    y: number,
    names: ReadonlyMap<string, string>,
  ): void {
    if (hit === null) {
      this.hover = null;
      return;
    }
    const text = hoverText(hit, names);
    const old = this.hover;
    if (old && old.text === text && old.x === x && old.y === y) return;
    this.hover = { text, x, y, kind: hit.kind, name: hit.name };
  }

  closeBox(): void {
    this.box = null;
  }

  /** The drawn objects `removed` went or were made again: their box and hover go. */
  forget(removed: Removed): void {
    if (this.box && removed.references.has(this.box.reference)) this.box = null;
    const hover = this.hover;
    if (hover === null) return;
    const names = hover.kind === "part" ? removed.parts : removed.references;
    if (names.has(hover.name)) this.hover = null;
  }

  /** The box goes when its group is not shown now (`shown`: show.ts, `shownOf`). */
  keepShown(shown: Pick<Shown, "group">): void {
    const box = this.box;
    if (box !== null && !shown.group(box.reference, box.group)) this.box = null;
  }

  /** No box and no hover (the drawing is disposed). */
  clear(): void {
    this.box = null;
    this.hover = null;
  }
}
