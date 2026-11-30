// The faults that the text panel shows (a click on a group in error shows its first fault in
// the text): an error of the `craft` message, by the group that the server gives it (`group`),
// and the error of a reference that failed to read (its `reference` message), at the line of
// the key of the reference. Pure functions.
import {
  GROUP,
  type CraftError,
  type CraftMessage,
  type Place,
  type SessionFile,
  type Thing,
  type TreeNode,
} from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";
import { findNode } from "#lib/panels/tree.ts";
import { offsetOf, placeOf } from "./places.ts";

/** A fault to show: the error, its file and its line, and its UTF-16 offset in the text of
 *  the session (null when the session has no such file or the error has no line). */
export type Fault = {
  error: CraftError;
  file: string | null;
  line: number | null;
  offset: number | null;
};

/** The fault of `error` at `file`, `line`, `column`. */
function faultAt(
  error: CraftError,
  file: string | null,
  line: number | null,
  column: number | null,
  files: readonly SessionFile[],
): Fault {
  const text = files.find((f) => f.path === file)?.text;
  const offset =
    text === undefined || line === null
      ? null
      : offsetOf(text, line, column ?? 1);
  return { error, file, line, offset };
}

/**
 * The first error of the group `group` (an id of the tree) when the tree gives that group the
 * mark `fault`: the first error whose `group` is that id, else the first error of no one
 * group (`group` null, a fault of a whole file: the server puts it in each group but Mesh).
 * Null for a group with no error (also a group whose fault comes from its rows: a failed
 * check is not an error of the text).
 */
export function firstErrorOf(
  group: string,
  errors: readonly CraftError[],
  tree: readonly TreeNode[],
  files: readonly SessionFile[],
): Fault | null {
  const node = findNode(tree, group);
  if (node === null || node.mark !== "fault") return null;
  const error =
    errors.find((e) => e.group === group) ??
    errors.find((e) => e.group === null);
  if (error === undefined) return null;
  return faultAt(error, error.file, error.line, error.column, files);
}

/** The fault of the first error of `craft` at its place, or null when it has no error (the
 *  text opens at it when a craft does not build). */
export function firstFault(
  craft: Pick<CraftMessage, "errors">,
  files: readonly SessionFile[],
): Fault | null {
  const error = craft.errors[0];
  if (error === undefined) return null;
  return faultAt(error, error.file, error.line, error.column, files);
}

/**
 * The fault of the reference `name` when its read failed (its `reference` message has an
 * `error`), as an error of the group References with the path `references.<name>`. Its place:
 * the place of the error when it is in a file of the session, else the key of the reference.
 */
export function referenceFault(
  name: string,
  references: ReadonlyMap<string, ReferenceData>,
  things: Readonly<Record<string, Thing>>,
  places: readonly Place[],
  files: readonly SessionFile[],
): Fault | null {
  const message = references.get(name)?.message;
  if (message === undefined || !("error" in message)) return null;
  const { kind, message: words, file, line, column } = message.error;
  const error: CraftError = {
    kind,
    message: words,
    file,
    line,
    column,
    path: ["references", name],
    group: GROUP.references,
  };
  if (line !== null && files.some((f) => f.path === file))
    return faultAt(error, file, line, column, files);
  const place = placeOf(`references.${name}`, things, places);
  if (place === null) return faultAt(error, file, line, column, files);
  return faultAt(error, place.file, place.line, place.column, files);
}

/**
 * The fault that a click on the tree node `node` shows, or null. Only a group or a reference
 * with the mark `fault` has one. A group: its first error of the craft; for References with
 * no such error, its first reference that failed to read. A row of a reference (the server
 * gives it the mark of its `reference` message): the error of that reference.
 */
export function faultOfNode(
  node: TreeNode,
  tree: readonly TreeNode[],
  craft: Pick<CraftMessage, "errors" | "tree" | "things" | "places">,
  references: ReadonlyMap<string, ReferenceData>,
  files: readonly SessionFile[],
): Fault | null {
  if (node.mark !== "fault") return null;
  const failed = (name: string) =>
    referenceFault(name, references, craft.things, craft.places, files);
  if (node.icon === "group") {
    const found = firstErrorOf(node.id, craft.errors, tree, files);
    if (found !== null || node.id !== GROUP.references) return found;
    for (const child of node.children) {
      const fault = failed(child.label);
      if (fault !== null) return fault;
    }
    return null;
  }
  if (
    node.icon !== "reference" ||
    node.thing?.startsWith("references.") !== true
  )
    return null;
  return failed(node.thing.slice("references.".length));
}
