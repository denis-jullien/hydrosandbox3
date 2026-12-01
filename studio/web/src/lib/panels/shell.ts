// The words of the shell (design 6 of the page redesign) as data: what is selected (for the
// panel card, the ribbon and the foot line), its place in the text, the lines of the header,
// when the state chip shows, and the words of the link. The functions are pure;
// Workbench.svelte gives their result to the areas. Also the gap between the cards and the
// least width of view beside them, which the shell and the text card use.
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import {
  bandOf,
  type BandLine,
  type Session,
} from "#lib/link/session.svelte.ts";
import { placeOf } from "#lib/text/places.ts";
import { displayName } from "./thing.ts";
import { firstNode, type Selected } from "./tree.ts";

/** The gap between the cards and around them, CSS pixels. */
export const GAP = 8;
/** The least width of view between the cards at the left and the cards at the right, CSS
 *  pixels. */
export const VIEW_LEAST = 160;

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

/** The word of a kind for the person, from the icon name of the server (`point_mass`): a `_`
 *  is a space (`point mass`). Each text of a kind on the page comes from here; the icon name
 *  stays the key of the icon. */
export function kindText(icon: string): string {
  return icon.replaceAll("_", " ");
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
 * The subject of the selection: one source for the panel card, the ribbon, the crumb and the
 * foot line. `row` is the row of the selection (tree.ts `nodeOfSelection`): when it has a
 * thing that is selected, that thing (a click on `rudder_port`, then on its key in the text,
 * selects both copies and keeps the row of `rudder_port`); else the first selected thing that
 * the craft has. A thing gives its name on the screen (the label of its own row: the written
 * name in a piece tab; with no row, its key with no prefix) and the kind of its row
 * (`kindOf`) as a word (`kindText`: `point_mass` gives `point mass`). A
 * place inside it that has a row (a flap) gives the label and the kind of that row (`flap`);
 * the thing stays the foil. With no thing: the row of the group or of the gate (its label and
 * the kind of the row; with no row, the key and no kind). Null when nothing is selected or
 * there is no craft.
 */
export function subjectOf(
  craft: CraftMessage | null,
  selection: Selected,
  row: TreeNode | null,
): Subject | null {
  if (craft === null) return null;
  const own = row?.thing ?? null;
  const thing =
    own !== null &&
    selection.things.includes(own) &&
    craft.things[own] !== undefined
      ? own
      : firstThing(craft, selection.things);
  if (thing !== null) {
    // the place inside is of the first selected thing only
    const inside = thing === selection.things[0] ? selection.inside : null;
    const place =
      inside === null
        ? null
        : firstNode(
            craft.tree,
            (n) => n.thing === thing && n.inside === inside,
          );
    // the row of the thing itself, not a group whose node has the thing (Values)
    const own = firstNode(
      craft.tree,
      (n) => n.thing === thing && n.inside === null && n.group === null,
    );
    return {
      thing,
      title: place?.label ?? own?.label ?? displayName(thing),
      kind: kindText(kindOf(craft.tree, craft, thing, inside)),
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

/** The place in the text of the thing `thing` (the thing of the subject), as `aft.yaml:31`;
 *  null with no thing or when the text has no place for it. */
export function placeWords(
  craft: CraftMessage | null,
  thing: string | null,
): string | null {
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

/** True when the state chip shows: a craft came, and it is the craft of the link now. While the
 *  link is lost, or a new link waits for its craft (the lines of `bandOf` say it), the chip
 *  does not show: an old `all good` must not stand beside `no link`. */
export function chipShown(
  session: Pick<Session, "craft" | "lost" | "awaitingCraft">,
): boolean {
  return session.craft !== null && !session.lost && !session.awaitingCraft;
}

/** The words of the state of the link for the foot line. A lost link stays lost until the
 *  session of the next link comes. */
export function linkWords(session: Pick<Session, "lost" | "link">): string {
  if (session.lost) return "no link";
  return session.link === "open" ? "link good" : "connecting";
}
