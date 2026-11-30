// The numbers beside the mass marks (page redesign 13.2): the total mass beside the disc of the
// total centre of gravity, when that disc is shown; the mass of a point mass beside its ball,
// when the point mass is selected and its ball is shown. A radar and a propeller have no
// number. The page computes no mass number: each label is a number of the `scene` message.
//
// A label goes beside its mark and never on a card: right of the mark, else left of it, under
// it or over it. With no free side, or with the mark itself under a card or out of the window,
// there is no label.
import { BODY, type SceneMessage } from "#lib/link/protocol.ts";
import { massText } from "#lib/panels/mass.ts";
import type { Rect, Size } from "./camera.ts";
import type { Shown } from "./pick.ts";

/** The gap between a mark and its label, CSS pixels. */
export const LABEL_GAP_PX = 6;

/** A label of a mark on the screen: its text, the place of its mark (CSS pixels of the window)
 *  and the room that the mark takes about that place (a radius, CSS pixels). */
export type MarkLabel = {
  key: string;
  text: string;
  x: number;
  y: number;
  clear: number;
};

/** The text of the label of each mark that has one now, by the key of its thing. `shown`:
 *  what the view shows (show.ts, `shownOf`); `selected`: the selected things. */
export function labelTexts(
  scene: SceneMessage | null,
  shown: Pick<Shown, "mass">,
  selected: readonly string[],
): Map<string, string> {
  const texts = new Map<string, string>();
  if (scene === null) return texts;
  if (shown.mass(BODY)) texts.set(BODY, massText(scene.mass.total.mass_kg));
  for (const m of scene.point_masses)
    if (selected.includes(m.name) && shown.mass(m.name))
      texts.set(m.name, massText(m.mass_kg));
  return texts;
}

const overlaps = (a: Rect, b: Rect): boolean =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** The top left corner of a label of `size` beside the mark at `at` that takes `clear` pixels
 *  about that place: the first of right, left, under and over that is in the window and on no
 *  rectangle of `covered` (the cards and the bars: panels/covers.ts). Null when no side is
 *  free, or when the mark is out of the window or under a covered rectangle. CSS pixels. */
export function labelPlace(
  at: { x: number; y: number },
  clear: number,
  size: Size,
  window: Size,
  covered: readonly Rect[],
): { x: number; y: number } | null {
  const free = (r: Rect) =>
    r.x >= 0 &&
    r.y >= 0 &&
    r.x + r.w <= window.w &&
    r.y + r.h <= window.h &&
    !covered.some((c) => overlaps(r, c));
  if (!free({ x: at.x, y: at.y, w: 0, h: 0 })) return null;
  const away = clear + LABEL_GAP_PX;
  const places = [
    { x: at.x + away, y: at.y - size.h / 2 },
    { x: at.x - away - size.w, y: at.y - size.h / 2 },
    { x: at.x - size.w / 2, y: at.y + away },
    { x: at.x - size.w / 2, y: at.y - away - size.h },
  ];
  return places.find((p) => free({ ...p, ...size })) ?? null;
}
