// The list of what is not good (design 11 of the page redesign): the error of the craft file,
// then each row of `checks` that is not good. The state chip of the header counts it, and a
// click on the chip opens it. A row of a check is a link to its thing or to its gate.
// The function is pure; the page shows its result.
import type {
  Check,
  ErrorMessage,
  Mark,
  SolveMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import { keysOfTree, nodeOfSelection } from "./tree.ts";

/** One item of the list. `thing`: the thing of a check (the page does not make a key from the path
 *  of an error). `gate`: the name of a check that is a gate row of the tree. `mark`: the sign of
 *  the item: the mark that the server gives the check, and `fault` for an error. `row`:
 *  the id of the row of the tree that a click on the item selects (the row of its thing, else of
 *  its gate), or null. */
export type NotGood = {
  kind: "error" | "check";
  label: string;
  detail: string;
  thing: string | null;
  gate: string | null;
  mark: Mark;
  row: string | null;
};

/** The states of a check that is not good, in the order of the list. */
const ORDER: readonly Check["state"][] = ["error", "waiting", "missing"];

/** What is not good: first the error of the band (`error`), then each check of `solve` that
 *  failed, then each check that waits, then each check that is missing, each in the order of
 *  its rows. `tree`: the tree of the picture shown (the rows of the checks). */
export function notGood(
  error: ErrorMessage | null,
  solve: SolveMessage | null,
  tree: readonly TreeNode[],
): NotGood[] {
  const gates = new Set(keysOfTree(tree).gates);
  const errors = (error === null ? [] : [error]).map((each): NotGood => ({
    kind: "error",
    label: errorLabel(each),
    detail: each.message,
    thing: null,
    gate: null,
    mark: "fault",
    row: null,
  }));
  const checks = ORDER.flatMap((state) =>
    (solve?.checks ?? [])
      .filter((row) => row.state === state)
      .map((row): NotGood => {
        const gate = gates.has(row.name) ? row.name : null;
        return {
          kind: "check",
          label: row.thing === null ? row.name : `${row.name} on ${row.thing}`,
          detail: checkDetail(row),
          thing: row.thing,
          gate,
          mark: row.mark,
          row: rowOfCheck(tree, row.thing, gate),
        };
      }),
  );
  return [...errors, ...checks];
}

/** The row of the tree of a check: the row of its thing, else the row of its gate; null when
 *  it has neither or the tree has no such row (the list shows it as words). */
function rowOfCheck(
  tree: readonly TreeNode[],
  thing: string | null,
  gate: string | null,
): string | null {
  const none = { things: [], inside: null, group: null, gate: null };
  const ofThing =
    thing === null
      ? null
      : nodeOfSelection(tree, { ...none, things: [thing] }, null);
  if (ofThing !== null || gate === null) return ofThing;
  return nodeOfSelection(tree, { ...none, gate }, null);
}

/** The label of an error: its kind and its place, as `InvalidDefinition in small.py line
 *  16`. */
function errorLabel(error: ErrorMessage): string {
  const file = error.file === null ? "" : ` in ${error.file}`;
  const line = error.line === null ? "" : ` line ${error.line}`;
  return `${error.kind}${file}${line}`;
}

/** The detail of a check, as the note of the rows of step 1: `value <v>, limit <l>:
 *  <message>`. A row with no value (one that waits): its message alone. */
function checkDetail(row: Check): string {
  if (row.value === null) return row.message ?? "";
  return `value ${row.value}, limit ${row.limit ?? "none"}: ${row.message ?? ""}`;
}
