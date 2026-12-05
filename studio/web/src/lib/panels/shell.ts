// The words of the shell (design 6 of the page redesign) as data: what is selected (for the
// panel card, the ribbon and the foot line), the lines of the header (the band), when the state
// chip shows, and the words of the link. The functions are pure; Workbench.svelte gives their
// result to the areas. Also the gap between the cards, the least width of view beside them and
// the width of the code card.
import type {
  CraftMessage,
  ErrorMessage,
  SessionMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import { isOld, type Session, type Shown } from "#lib/link/session.svelte.ts";
import { firstNode, type Selected } from "./tree.ts";

/** The gap between the cards and around them, CSS pixels. */
export const GAP = 8;
/** The least width of view right of the cards at the left, CSS pixels. */
export const VIEW_LEAST = 160;
/** The least width of the code card, CSS pixels. */
export const CODE_LEAST = 280;

/** The width of the code card as it is drawn, CSS pixels: the width that the person chose
 *  (`width`, its drag edge); in a narrow window narrower, so that some view stays between it and
 *  the cards at the left (their right edge and the gap after them: `freeLeft`); not below its
 *  least width. The width of the person comes back when the window is wide again. */
export function codeWidth(
  width: number,
  innerWidth: number,
  freeLeft: number,
): number {
  const largest = Math.max(
    CODE_LEAST,
    innerWidth - freeLeft - GAP - VIEW_LEAST,
  );
  return Math.min(width, largest);
}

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
 * the server gives: `strut`, `foil`, `joint`, `actuator`, ...). With a place `inside`, the row
 * of that place (a flap row: `flap`). The row is the first, depth first. A thing with no row
 * has the kind of the thing.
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
 * thing that is selected, that thing; else the first selected thing that the craft has. A
 * thing gives its name on the screen (the label of its own row; with no row, the label of the
 * thing) and the kind of its row (`kindOf`) as a word (`kindText`: `point_mass` gives `point
 * mass`). A place inside it that has a row (a flap) gives the label and the kind of that row
 * (`flap`). With no thing: the row of the group or of the gate (its label and the kind of the
 * row; with no row, the key and no kind). Null when nothing is selected or there is no craft.
 */
export function subjectOf(
  craft: CraftMessage | null,
  tree: readonly TreeNode[],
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
        : firstNode(tree, (n) => n.thing === thing && n.inside === inside);
    // the row of the thing itself, not a group whose node has the thing
    const own = firstNode(
      tree,
      (n) => n.thing === thing && n.inside === null && n.group === null,
    );
    return {
      thing,
      title: place?.label ?? own?.label ?? craft.things[thing].label,
      kind: kindText(kindOf(tree, craft, thing, inside)),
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

/** One line of a state that a person must see (the header shows it): a sign and words. */
export type BandLine = { sign: string; text: string };

/** The words of an error by its kind. The server itself makes the kinds `LoadLimit`,
 *  `MemoryError`, `WorkerEnded`, `InternalError`, `WorkerNotReady` and `CutStopped`
 *  (protocol.ts `ErrorMessage`): each has its words here (for `CutStopped`, the message of
 *  the server: which cut and what to do), and a new kind of the server needs its own words.
 *  Any other kind is an error of the core in the load of the craft file: it names its file
 *  (`error.file`, else the craft file of `info`). */
function errorWords(error: ErrorMessage, info: SessionMessage | null): string {
  switch (error.kind) {
    case "LoadLimit":
      return info === null
        ? "the craft file ran for more than its time limit"
        : `the craft file ran for more than ${info.load_limit_s} s`;
    case "MemoryError":
      return "the craft file passed the memory limit";
    case "WorkerEnded":
      return "the worker process ended: save the craft file to load it again";
    case "InternalError":
      return "a fault of the studio: see the log of the server";
    case "WorkerNotReady":
      return "the worker process is not ready";
    case "CutStopped":
      return error.message;
    default:
      return `${error.file ?? info?.file ?? "the craft file"} has 1 error`;
  }
}

/** The line of the band for `error`. `info`: the session (the name of the craft file, the
 *  time limit of a load). `shown`: the craft shown (or null) and whether it came on the link
 *  now. With no craft the sign is `✗`; with a craft it is `⚠`, and the words start with
 *  `old:` when the craft is old beside the error (`isOld`). */
export function errorLine(
  error: ErrorMessage,
  info: SessionMessage | null,
  shown: Shown,
): BandLine {
  const words = errorWords(error, info);
  if (shown.craft === null) return { sign: "✗", text: words };
  return {
    sign: "⚠",
    text: isOld(error, shown) ? `old: ${words}` : words,
  };
}

/** The count of errors of the foot line: `1 file error` when the error names a file, else
 *  `1 error`; `0 file errors` with no error. */
export function errorCount(error: ErrorMessage | null): string {
  if (error === null) return "0 file errors";
  return error.file === null ? "1 error" : "1 file error";
}

/** The lines of the band: a refusal, a slow first connect, no link, a link that waits for its
 *  picture, and the error (`errorLine`). The state chip lists the error with its message. */
export function bandOf(
  session: Pick<
    Session,
    | "refused"
    | "lost"
    | "slow"
    | "link"
    | "awaitingPicture"
    | "error"
    | "info"
    | "craft"
    | "craftOfThisLink"
  >,
): BandLine[] {
  const lines: BandLine[] = [];
  if (session.refused !== null) {
    lines.push({
      sign: "✗",
      text: `the server refused the page: ${session.refused}`,
    });
  }
  if (!session.lost && session.slow) {
    // the first connect of the page: no link was lost yet
    lines.push({ sign: "◷", text: "connecting to the server" });
  } else if (session.lost && session.link === "open") {
    lines.push({ sign: "◷", text: "link open, waiting for the session" });
  } else if (session.lost) {
    lines.push({ sign: "⚠", text: "no link to the server (trying again)" });
  } else if (session.awaitingPicture) {
    lines.push({ sign: "◷", text: "link open, waiting for the craft" });
  }
  if (session.error === null || session.awaitingPicture) return lines;
  lines.push(errorLine(session.error, session.info, session));
  return lines;
}

/** The lines of the header: the band (`bandOf`), then the reason of a 3-D view that did not
 *  start (a line of the back end says `Back end: ...`). */
export function headerLines(session: Session): BandLine[] {
  const failed = !session.backend.startsWith("Back end:");
  return [
    ...bandOf(session),
    ...(failed ? [{ sign: "✗", text: session.backend }] : []),
  ];
}

/** True when the state chip shows: a craft or an error came on the link now. While the link
 *  is lost, or a new link waits for its picture (the lines of `bandOf` say it), the chip does
 *  not show: an old `all good` must not stand beside `no link`. */
export function chipShown(
  session: Pick<Session, "craft" | "error" | "lost" | "awaitingPicture">,
): boolean {
  return (
    (session.craft !== null || session.error !== null) &&
    !session.lost &&
    !session.awaitingPicture
  );
}

/** The words of the state of the link for the foot line. A lost link stays lost until the
 *  session of the next link comes. */
export function linkWords(session: Pick<Session, "lost" | "link">): string {
  if (session.lost) return "no link";
  return session.link === "open" ? "link good" : "connecting";
}
