// The faults that the text panel shows (design 9.2: a click on a step with a fault shows its
// first fault in the text): an error of the `craft` message, by the step that the server gives
// it (`step`), and the error of a reference that failed to read (its `reference` message), at
// the line of the key of the reference. Pure functions.
import type {
  CraftError,
  CraftMessage,
  Place,
  SessionFile,
  Thing,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";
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
 * The first error of the step `step` (an id of the tree) when the tree gives that step the
 * state `error`: the first error whose `step` is the label of that step, else the first error
 * of no one step (`step` null: the server puts it in each text step). Null for a step with no
 * error.
 */
export function firstErrorOf(
  step: string,
  errors: readonly CraftError[],
  tree: readonly TreeNode[],
  files: readonly SessionFile[],
): Fault | null {
  const node = tree.find((n) => n.id === step);
  if (node === undefined || node.state !== "error") return null;
  const error =
    errors.find((e) => e.step === node.label) ??
    errors.find((e) => e.step === null);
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
 * `error`), as an error of the step References with the path `references.<name>`. Its place:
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
    step: "References",
  };
  if (line !== null && files.some((f) => f.path === file))
    return faultAt(error, file, line, column, files);
  const place = placeOf(`references.${name}`, things, places);
  if (place === null) return faultAt(error, file, line, column, files);
  return faultAt(error, place.file, place.line, place.column, files);
}

/**
 * The fault that a click on the tree node `node` shows, or null. A step in error: its first
 * error of the craft; for References with no such error, its first reference that failed to
 * read. A node of a reference in error (the page gives it the state of its `reference`
 * message): the error of that reference.
 */
export function faultOfNode(
  node: TreeNode,
  tree: readonly TreeNode[],
  craft: Pick<CraftMessage, "errors" | "tree" | "things" | "places">,
  references: ReadonlyMap<string, ReferenceData>,
  files: readonly SessionFile[],
): Fault | null {
  if (node.state !== "error") return null;
  const failed = (name: string) =>
    referenceFault(name, references, craft.things, craft.places, files);
  if (tree.some((step) => step.id === node.id)) {
    const found = firstErrorOf(node.id, craft.errors, tree, files);
    if (found !== null || node.id !== "references") return found;
    for (const child of node.children) {
      const fault = failed(child.label);
      if (fault !== null) return fault;
    }
    return null;
  }
  if (node.thing?.startsWith("references.") !== true) return null;
  return failed(node.thing.slice("references.".length));
}
