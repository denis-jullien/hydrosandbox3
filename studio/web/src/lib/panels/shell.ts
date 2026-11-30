// The words of the shell (design 6 of the page redesign) as data: what is selected (for the
// panel card, the ribbon and the foot line), its place in the text, the lines of the header
// and the words of the link. The functions are pure; Workbench.svelte gives their result to
// the areas.
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import {
  bandOf,
  type BandLine,
  type Session,
} from "#lib/link/session.svelte.ts";
import { placeOf } from "#lib/text/places.ts";
import { displayName } from "./thing.ts";
import { firstNode, type Selected } from "./tree.ts";

/** What is selected, in words. `thing`: the key of the selected thing in `craft.things`, or
 *  null for a group or a gate. `inside`: the place inside the subject (the path of a flap,
 *  the name of a value), or null. */
export type Subject = {
  thing: string | null;
  title: string;
  kind: string | null;
  inside: string | null;
};

/** The first of `things` that the craft has, or null. */
function firstThing(
  craft: CraftMessage | null,
  things: readonly string[],
): string | null {
  return things.find((key) => craft?.things[key] !== undefined) ?? null;
}

/**
 * The kind of the thing `thing` on the screen: the kind of its row in `tree` (the icon that
 * the server gives: `strut`, `foil`, `joint`, `servo`, ...), not `Thing.kind` (`part` for each
 * part). With a place `inside`, the row of that place (a flap row: `flap`). The row is the
 * first, depth first: the row of a reference comes before the rows of its CAD groups. A thing
 * with no row has the kind of the thing.
 */
export function kindOf(
  tree: readonly TreeNode[],
  craft: CraftMessage,
  thing: string,
  inside: string | null,
): string {
  const rowOf = (place: string | null) =>
    firstNode(tree, (n) => n.thing === thing && n.inside === place);
  const row = (inside === null ? null : rowOf(inside)) ?? rowOf(null);
  return row?.icon ?? craft.things[thing]?.kind ?? "";
}

/**
 * The subject of the selection: the first selected thing that the craft has (its name on the
 * screen and the kind of its row, `kindOf`; a flap gives `flap`), else the row of the group or
 * of the gate (its label and the kind of the row; with no row, the key and no kind). A flap
 * gives its foil as the thing and the title. Null when nothing is selected or there is no
 * craft.
 */
export function subjectOf(
  craft: CraftMessage | null,
  selection: Selected,
  row: TreeNode | null,
): Subject | null {
  if (craft === null) return null;
  const thing = firstThing(craft, selection.things);
  if (thing !== null) {
    // the place inside is of the first selected thing only
    const inside = thing === selection.things[0] ? selection.inside : null;
    return {
      thing,
      title: displayName(thing),
      kind: kindOf(craft.tree, craft, thing, inside),
      inside,
    };
  }
  const key = selection.gate ?? selection.group;
  if (key === null) return null;
  return {
    thing: null,
    title: row?.label ?? key,
    kind: row?.icon ?? null,
    inside: selection.gate === null ? selection.inside : null,
  };
}

/** The place in the text of the first of `things` that the craft has, as `aft.yaml:31`; null
 *  when no thing is selected or the text has no place for it. */
export function placeWords(
  craft: CraftMessage | null,
  things: readonly string[],
): string | null {
  const thing = firstThing(craft, things);
  if (craft === null || thing === null) return null;
  const at = placeOf(thing, craft.things, craft.places);
  return at === null ? null : `${at.file}:${at.line}`;
}

/** The lines of the header: the states of the link and of the craft (`bandOf`), then the
 *  reason of a 3-D view that did not start (a line of the back end says `Back end: ...`). */
export function headerLines(session: Session): BandLine[] {
  const failed = !session.backend.startsWith("Back end:");
  return [
    ...bandOf(session),
    ...(failed ? [{ sign: "✗", text: session.backend }] : []),
  ];
}

/** The words of the state of the link for the foot line. A lost link stays lost until the
 *  session of the next link comes. */
export function linkWords(session: Pick<Session, "lost" | "link">): string {
  if (session.lost) return "no link";
  return session.link === "open" ? "link good" : "connecting";
}
