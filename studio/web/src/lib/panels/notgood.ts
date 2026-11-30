// The list of what is not good (design 11 of the page redesign): each error of the text, then
// each row of `checks` that is not good. The state chip of the header counts it, and a click on
// the chip opens it. A row is a link to its thing, to its gate or, for an error, to its line.
// The function is pure; the page shows its result.
import type {
  Check,
  CraftError,
  CraftMessage,
  Mark,
} from "#lib/link/protocol.ts";
import { keysOfTree, nodeOfSelection } from "./tree.ts";

/** One item of the list. `thing`: the thing of a check (the page does not make a key from the
 *  path of an error). `gate`: the name of a check that is a gate row of the tree. `error`: the
 *  error of the text, for its line. `mark`: the sign of the item: the mark that the server
 *  gives the check, and `fault` for an error of the text. `row`: the id of the row of the tree
 *  that a click on the item selects (the row of its thing, else of its gate), or null. */
export type NotGood = {
  kind: "error" | "check";
  label: string;
  detail: string;
  thing: string | null;
  gate: string | null;
  error: CraftError | null;
  mark: Mark | null;
  row: string | null;
};

/** The states of a check that is not good, in the order of the list. */
const ORDER: readonly Check["state"][] = ["error", "waiting", "missing"];

/** What is not good in `craft`: first each error of the text, then each check that failed,
 *  then each check that waits, then each check that is missing, each in the order of its
 *  rows. Empty with no craft. */
export function notGood(craft: CraftMessage | null): NotGood[] {
  if (craft === null) return [];
  const gates = new Set(keysOfTree(craft.tree).gates);
  const errors = craft.errors.map((error): NotGood => ({
    kind: "error",
    label: errorLabel(error),
    detail: error.message ?? "",
    thing: null,
    gate: null,
    error,
    // an error of the text is a fault, as the group of the tree that holds it
    mark: "fault",
    row: null,
  }));
  const checks = ORDER.flatMap((state) =>
    craft.checks
      .filter((row) => row.state === state)
      .map((row): NotGood => {
        const gate = gates.has(row.name) ? row.name : null;
        return {
          kind: "check",
          label: row.thing === null ? row.name : `${row.name} on ${row.thing}`,
          detail: checkDetail(row),
          thing: row.thing,
          gate,
          error: null,
          mark: row.mark,
          row: rowOfCheck(craft, row.thing, gate),
        };
      }),
  );
  return [...errors, ...checks];
}

/** The row of the tree of a check: the row of its thing, else the row of its gate; null when
 *  it has neither or the tree has no such row (the list shows it as words). */
function rowOfCheck(
  craft: CraftMessage,
  thing: string | null,
  gate: string | null,
): string | null {
  const none = { things: [], inside: null, group: null, gate: null };
  const ofThing =
    thing === null
      ? null
      : nodeOfSelection(craft.tree, { ...none, things: [thing] }, null);
  if (ofThing !== null || gate === null) return ofThing;
  return nodeOfSelection(craft.tree, { ...none, gate }, null);
}

/** The label of an error: its kind and its place, as `UnknownKey in a.yaml line 8`. */
function errorLabel(error: CraftError): string {
  const file = error.file === null ? "" : ` in ${error.file}`;
  const line = error.line === null ? "" : ` line ${error.line}`;
  return `${error.kind ?? "Error"}${file}${line}`;
}

/** The detail of a check, as the note of the rows of step 1: `value <v>, limit <l>:
 *  <message>`. A row with no value (one that waits): its message alone. */
function checkDetail(row: Check): string {
  if (row.value === null) return row.message ?? "";
  return `value ${row.value}, limit ${row.limit ?? "none"}: ${row.message ?? ""}`;
}
