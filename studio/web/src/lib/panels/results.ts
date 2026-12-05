// The panel of a row of RESULTS as data (PanelCard.svelte): which `results` message is of the
// craft shown, the line of a row, the row of a selection, and the rows of a line. The worker lists the kept results of
// the craft (the job `results`, `hs.status`) and makes the rows of RESULTS of the tree with
// their marks and their notes; the page shows the words of a line as the server gives them and
// computes no state. The functions are pure.
import type {
  ResultLine,
  ResultsMessage,
  Row,
  StatusLine,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { Shown } from "#lib/link/session.svelte.ts";
import { findNode, firstNode } from "./tree.ts";

/** The start of the group of a row of RESULTS: a row selects the group of its key, the `row` of
 *  its line in the `results` message. */
const PREFIX = "results/";
/** The row of RESULTS that says why there is no line (no store folder, a failed list). */
const REASON_ROW = "results";

/** True when `group` is the group of a row of RESULTS. */
export function isResultsGroup(group: string): boolean {
  return group.startsWith(PREFIX);
}

/** The `results` message when it is of the craft shown: the craft came on the link now and
 *  the results are of its picture. Else null: the job of the picture shown did not end, and
 *  the lines of an earlier picture are not shown. */
export function resultsOf(
  shown: Shown,
  results: ResultsMessage | null,
): ResultsMessage | null {
  const { craft } = shown;
  if (results === null || craft === null || !shown.craftOfThisLink) return null;
  return results.picture === craft.picture ? results : null;
}

/** The line of the group `group` (the key of a row) in `results`, or null: no list, or no such
 *  line. */
export function lineOf(
  results: ResultsMessage | null,
  group: string,
): ResultLine | null {
  if (results === null || results.state !== "listed") return null;
  return results.lines.find((line) => line.row === group) ?? null;
}

/** The row of the tree for a selected group of RESULTS: the row of that group, or, when the
 *  tree has none now (a list that failed or was stopped, a result that went), the row
 *  `results` that says why. Null for another group. */
export function resultsRowOf(
  tree: readonly TreeNode[],
  group: string | null,
): TreeNode | null {
  if (group === null || !isResultsGroup(group)) return null;
  return (
    firstNode(tree, (n) => n.group === group) ?? findNode(tree, REASON_ROW)
  );
}

/** The rows of a line: its kind, its label, its state with the names of the ids that changed,
 *  the time when the store kept it (UTC) and the count of the older results of its kind and
 *  label. With `noDevice` (the message of the server: the platform of the engine warp is not
 *  known on this machine) one more row says it. */
export function resultRows(
  line: StatusLine,
  noDevice: string | null = null,
): Row[] {
  const state =
    line.changed.length === 0
      ? line.state
      : `${line.state}: ${line.changed.join(", ")}`;
  const rows: Row[] = [
    { label: "kind", text: line.kind.replaceAll("_", " ") },
    { label: "label", text: line.label },
    { label: "state", text: state },
    {
      label: "made (UTC)",
      text: line.made_at.replace("T", " ").replace(/Z$/, ""),
    },
    { label: "older results", text: String(line.older) },
  ];
  if (noDevice !== null) rows.push({ label: "no device", text: noDevice });
  return rows;
}

/** The rows of the panel of the group `group` (a row of RESULTS) for `results` (the results
 *  of the craft shown, `resultsOf`); empty when there is no line. */
export function panelRows(
  results: ResultsMessage | null,
  group: string,
): Row[] {
  const line = lineOf(results, group);
  return line === null || results === null
    ? []
    : resultRows(line, results.no_device);
}
