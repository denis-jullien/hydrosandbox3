// The list of what is not good (design 11 of the page redesign): first what is known bad (the
// error of the band, each check that failed or is missing and, while the picture shown has no
// solve, each row of the SOLVE section of the tree in the state error or missing), then what
// waits (each check that waits and each such SOLVE row that waits). A row that waits is not
// bad: the chip counts only the bad items, and says "checking" while items wait and none is
// bad (`chipOf`). A click on the chip opens the list. An item of a check is a link to the row
// of its thing or of its gate; an item of a row of the tree is a link to that row.
// The functions are pure; the page shows their result.
import type {
  Check,
  ErrorMessage,
  Mark,
  SolveMessage,
  TreeNode,
} from "#lib/link/protocol.ts";
import { keysOfTree, nodeOfSelection } from "./tree.ts";

/** One item of the list. `mark`: the sign of the item: the mark that the server gives the
 *  check or the row, and `fault` for an error. `row`: the id of the row of the tree that a
 *  click on the item selects (the row of the thing of a check, else of its gate; the row
 *  itself for a row of SOLVE), or null. `waits`: the item waits: it is not counted. */
export type NotGood = {
  label: string;
  detail: string;
  mark: Mark | null;
  row: string | null;
  waits: boolean;
};

/** The sign and the words of the state chip when the list is not empty. */
export type Chip = { sign: Mark | null; words: string };

/** The states that are bad, in the order of the list. */
const BAD: readonly Check["state"][] = ["error", "missing"];

/** The id of the SOLVE section of the tree. */
const SOLVE = "s/solve";

/** What is not good: first the error of the band (`error`), then each check of `solve` that
 *  failed, then each that is missing, then, while `solve` is not of the picture shown
 *  (`picture`: the picture of the craft; no solve, or one of an older picture), each row of
 *  the SOLVE section of `tree` that failed, then each that is missing. Then what waits: each
 *  check that waits, then each such SOLVE row that waits. Each part in the order of its rows:
 *  the server says the states. `tree`: the tree of the picture shown. */
export function notGood(
  error: ErrorMessage | null,
  solve: SolveMessage | null,
  tree: readonly TreeNode[],
  picture: number | null,
): NotGood[] {
  const gates = new Set(keysOfTree(tree).gates);
  const errors = (error === null ? [] : [error]).map((each): NotGood => ({
    label: errorLabel(each),
    detail: each.message,
    mark: "fault",
    row: null,
    waits: false,
  }));
  const checks = (states: readonly Check["state"][]) =>
    states.flatMap((state) =>
      (solve?.checks ?? [])
        .filter((row) => row.state === state)
        .map((row): NotGood => {
          const gate = gates.has(row.name) ? row.name : null;
          return {
            label:
              row.thing === null ? row.name : `${row.name} on ${row.thing}`,
            detail: checkDetail(row),
            mark: row.mark,
            row: rowOfCheck(tree, row.thing, gate),
            waits: state === "waiting",
          };
        }),
    );
  const current =
    solve !== null && picture !== null && solve.picture >= picture;
  const section = tree.find((node) => node.id === SOLVE);
  const below =
    current || section === undefined ? [] : walked(section.children);
  const rows = (states: readonly Check["state"][]) =>
    states.flatMap((state) =>
      below
        .filter((node) => node.state === state)
        .map((node): NotGood => ({
          label: node.label,
          detail: node.note ?? "",
          mark: node.mark,
          row: node.id,
          waits: state === "waiting",
        })),
    );
  return [
    ...errors,
    ...checks(BAD),
    ...rows(BAD),
    ...checks(["waiting"]),
    ...rows(["waiting"]),
  ];
}

/** The sign and the words of the chip for `items` (`notGood`); null with no item (the chip
 *  says `all good`). The words count the bad items: `<n> not good`; with none, `checking`.
 *  While an item waits the sign is `busy`; else it is the mark of the first item (the worst:
 *  the list puts the errors and the failed checks first). */
export function chipOf(items: readonly NotGood[]): Chip | null {
  if (items.length === 0) return null;
  const bad = items.filter((item) => !item.waits).length;
  const waits = bad < items.length;
  return {
    sign: waits ? "busy" : items[0].mark,
    words: bad > 0 ? `${bad} not good` : "checking",
  };
}

/** `nodes` and the nodes below them, depth first. */
function walked(nodes: readonly TreeNode[]): TreeNode[] {
  return nodes.flatMap((node) => [node, ...walked(node.children)]);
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
