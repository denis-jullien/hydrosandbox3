// The list of what is not good (design 11 of the page redesign): first what is known bad (the
// error of the band, each check that failed or is missing, a mesh that failed, and each row of
// the SOLVE section of the tree in the state error or missing), then the warnings of the solve
// (the sign ⚠, each on its thing: the warnings of the mesh, and the warnings of the server for
// drag tables that are missing or not looked for and for a mesh that the person stopped), then
// what waits (each check that waits and each SOLVE row that waits). A row that waits is not bad, and a warning is not bad: the chip counts only the
// bad items; it says "checking" while items wait and none is bad, and the count of the
// warnings when only warnings are left (`chipOf`). A click on the chip opens the list. An item
// of a check or of a warning is a link to the row of its thing (a check: else of its gate); an
// item of a row of the tree is a link to that row.
//
// The rows of SOLVE say the state while the solve of the picture shown is not there or its mesh
// waits. After that the solve says it: its checks, its warnings and a failed mesh are items, and
// the rows Mesh and Checks (and the gate rows below Checks) are not (they say the same as the
// checks). The mesh failed when the row Mesh has the state error (a mesh that the person
// stopped is a warning of the solve, not a failed mesh). The checks and the warnings of a solve of an older picture are old: they are not
// in the list.
// The functions are pure; the page shows their result.
import {
  GROUP,
  type Check,
  type ErrorMessage,
  type Mark,
  type SolveMessage,
  type TreeNode,
} from "#lib/link/protocol.ts";
import { firstNode, keysOfTree, nodeOfSelection } from "./tree.ts";

/** One item of the list. `mark`: the sign of the item: the mark that the server gives the
 *  check or the row, and `fault` for an error and a failed mesh (null for a warning: its sign
 *  is ⚠). `row`: the id of the row of the tree that a click on the item selects (the row of the
 *  thing of a check or of a warning, else of its gate; the row itself for a row of SOLVE), or
 *  null. `waits`: the item waits; `warning`: a warning of the mesh. Neither is counted. */
export type NotGood = {
  label: string;
  detail: string;
  mark: Mark | null;
  row: string | null;
  waits: boolean;
  warning: boolean;
};

/** The sign and the words of the state chip when the list is not empty. `warning`: the sign
 *  ⚠ (only warnings are left). */
export type Chip = { sign: Mark | "warning" | null; words: string };

/** The states that are bad, in the order of the list. */
const BAD: readonly Check["state"][] = ["error", "missing"];

/** The id of the SOLVE section of the tree. */
const SOLVE = "s/solve";

/** What is not good (the rules at the top of this file). `error`: the error of the band;
 *  `solve`: the last solve; `tree`: the tree of the picture shown; `picture`: the picture of
 *  the craft shown. Each part in the order of its rows: the server says the states. */
export function notGood(
  error: ErrorMessage | null,
  solve: SolveMessage | null,
  tree: readonly TreeNode[],
  picture: number | null,
): NotGood[] {
  const gates = new Set(keysOfTree(tree).gates);
  const item = (made: Omit<NotGood, "waits" | "warning">): NotGood => ({
    ...made,
    waits: false,
    warning: false,
  });
  const errors = (error === null ? [] : [error]).map((each) =>
    item({
      label: errorLabel(each),
      detail: each.message,
      mark: "fault",
      row: null,
    }),
  );
  /** The solve of the picture shown (a solve of an older picture is old). */
  const shown =
    solve !== null && picture !== null && solve.picture >= picture
      ? solve
      : null;
  /** The solve says the state: its mesh does not wait. */
  const settled = shown !== null && shown.mesh.state !== "waiting";
  const checks = (states: readonly Check["state"][]) =>
    states.flatMap((state) =>
      (shown?.checks ?? [])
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
            warning: false,
          };
        }),
    );
  const meshRow = firstNode(tree, (node) => node.group === GROUP.mesh);
  const mesh =
    settled && shown.mesh.state === "failed" && meshRow?.state === "error"
      ? [
          item({
            label: meshRow?.label ?? "Mesh",
            detail: shown.mesh.message ?? "",
            mark: "fault",
            row: meshRow?.id ?? null,
          }),
        ]
      : [];
  const warnings = (shown?.warnings ?? []).map((each): NotGood => ({
    label: `warning on ${each.thing}`,
    detail: each.text,
    mark: null,
    row: rowOfCheck(tree, each.thing, null),
    waits: false,
    warning: true,
  }));
  const section = tree.find((node) => node.id === SOLVE);
  /** The rows of SOLVE that the list reads: all while the solve does not say the state; after
   *  that, not Mesh and Checks with the rows below them. */
  const below =
    section === undefined
      ? []
      : walked(
          settled
            ? section.children.filter(
                (node) =>
                  node.group !== GROUP.mesh && node.group !== GROUP.checks,
              )
            : section.children,
        );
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
          warning: false,
        })),
    );
  return [
    ...errors,
    ...checks(BAD),
    ...mesh,
    ...rows(BAD),
    ...warnings,
    ...checks(["waiting"]),
    ...rows(["waiting"]),
  ];
}

/** The sign and the words of the chip for `items` (`notGood`); null with no item (the chip
 *  says `all good`). The words count the bad items: `<n> not good`; with none, `checking`
 *  while an item waits, else the count of the warnings (`1 warning`, `2 warnings`). While an
 *  item waits the sign is `busy`; else it is the mark of the first item (the worst: the list
 *  puts the errors and the failed checks first), or the sign ⚠ when only warnings are left. */
export function chipOf(items: readonly NotGood[]): Chip | null {
  if (items.length === 0) return null;
  const bad = items.filter((item) => !item.waits && !item.warning).length;
  const waits = items.some((item) => item.waits);
  const warnings = items.length - bad - items.filter((i) => i.waits).length;
  if (bad > 0)
    return { sign: waits ? "busy" : items[0].mark, words: `${bad} not good` };
  if (waits) return { sign: "busy", words: "checking" };
  return {
    sign: "warning",
    words: `${warnings} warning${warnings === 1 ? "" : "s"}`,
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
