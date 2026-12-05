// The link to the editor of the person: the code of the craft stays in that editor, and the page
// is a window beside it. A language server of the editor is a client of the server with the role
// `editor`. It sends `select` with the things of the line of its cursor: the page selects them.
// A pick of the person in the tree or in the view sends `reveal` with the line of the thing: the
// editor shows that line. A thing has one line (`Thing.line`: the line that declares it), or
// none (a thing that the core makes, an outside file). The functions are pure.
import type { CraftMessage, SessionMessage, Thing } from "./protocol.ts";
import type { Selection } from "#lib/state/selection.svelte.ts";

/** A line of the craft file for the editor: the shown path of the file, the line (from 1), and
 *  `craft.code` (the editor shows the line only while its text has that digest). */
export type Reveal = { file: string; line: number; code: string };

/** The line of the first of `keys` that the craft has with a line, or null. */
export function lineOf(
  things: Readonly<Record<string, Thing>>,
  keys: readonly string[],
): number | null {
  for (const key of keys) {
    const line = things[key]?.line ?? null;
    if (line !== null) return line;
  }
  return null;
}

/**
 * The line that a pick of `selection` shows in the editor, or null. The line of the place
 * inside the first thing (a flap row: the key of the flap), else the line of the first selected
 * thing that has one. Null for a selection that came from the editor (it is the line of the
 * editor already), for a group and a gate (no thing), for things with no line, and before the
 * craft and the `session` message come.
 */
export function revealOf(
  craft: CraftMessage | null,
  info: SessionMessage | null,
  selection: Pick<Selection, "things" | "inside" | "from">,
): Reveal | null {
  if (craft === null || info === null || selection.from === "editor")
    return null;
  if (selection.things.length === 0) return null;
  const keys =
    selection.inside === null
      ? selection.things
      : [selection.inside, ...selection.things];
  const line = lineOf(craft.things, keys);
  return line === null ? null : { file: info.file, line, code: craft.code };
}

/** The keys of `things` that the craft has, in their order (an editor can send a key of an
 *  older text). No craft gives none. A name that each object has (`constructor`) is not a key
 *  of the craft. */
export function selectedOf(
  craft: CraftMessage | null,
  things: readonly string[],
): string[] {
  if (craft === null) return [];
  return things.filter((key) => Object.hasOwn(craft.things, key));
}
