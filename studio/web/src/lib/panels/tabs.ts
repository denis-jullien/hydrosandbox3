// The rules of the tabs of the page (design 6 of the piece tabs) as data: the piece of a
// selection, the thing of a piece and its copy in the craft, a piece in the form of the craft,
// the files of a tab, the tab of a fault of the text, and the words of a tab. The server gives
// each name and each id (`piece`, `in_piece`, `in_craft`, `names`, `node.thing`): the page makes
// no id and no name. The functions are pure; Workbench.svelte and TabStrip.svelte show their
// result. The state of each tab is in state/tabs.svelte.ts.
import { markWord } from "#lib/blocks/marks.ts";
import { meshFailed } from "#lib/link/session.svelte.ts";
import {
  GROUP,
  type Check,
  type CraftMessage,
  type Mark,
  type Piece,
  type SessionFile,
  type Thing,
  type TreeNode,
} from "#lib/link/protocol.ts";
import { firstNode, type Selected } from "./tree.ts";

/** What the cards of a piece tab need beyond the piece in the form of the craft and the scene of
 *  the tab (view/tab_scene.ts): the piece, the message of the craft (the copies of a thing),
 *  and the links to the craft tab: select a thing of the craft (`oncopy`), open its text card
 *  at a line of the top file (`ontop`, with the value of that line, or null), go to the totals
 *  of the craft (`ontotals`). */
export type PieceView = {
  piece: Piece;
  craft: CraftMessage;
  oncopy: (thing: string) => void;
  ontop: (file: string, line: number, value: string | null) => void;
  ontotals: () => void;
};

/** The piece `use` of `craft`, or null (no craft, the craft tab, a piece that went). */
export function pieceNamed(
  craft: CraftMessage | null,
  use: string | null,
): Piece | null {
  if (craft === null || use === null) return null;
  return craft.pieces.find((piece) => piece.use === use) ?? null;
}

/**
 * The `use` name of the piece that a tab can open for the selection of the craft tab: the
 * piece of the first selected thing (its `piece`, from the server); with no thing selected,
 * the piece of the piece row `row` (the `piece` of the things of its rows). Only a piece that
 * `craft.pieces` has: a thing of the top file, a group, a gate and a craft with no piece give
 * null.
 */
export function pieceOf(
  craft: CraftMessage | null,
  selection: Pick<Selected, "things">,
  row: TreeNode | null = null,
): string | null {
  if (craft === null) return null;
  const has = (use: string | null) =>
    use !== null && craft.pieces.some((piece) => piece.use === use);
  if (selection.things.length > 0) {
    const use = craft.things[selection.things[0]]?.piece ?? null;
    return has(use) ? use : null;
  }
  if (row === null || row.icon !== "piece") return null;
  for (const child of row.children) {
    const use = child.thing === null ? null : craft.things[child.thing]?.piece;
    if (use !== undefined && use !== null) return has(use) ? use : null;
  }
  return null;
}

/** The piece row of `use` in the tree of the craft (`tree`): the row whose rows have things of
 *  that piece (their `piece`); null when the tree has none (a piece with no part). */
export function pieceRowOf(
  craft: CraftMessage,
  tree: readonly TreeNode[],
  use: string,
): TreeNode | null {
  return firstNode(
    tree,
    (node) =>
      node.icon === "piece" &&
      node.children.some(
        (child) =>
          child.thing !== null && craft.things[child.thing]?.piece === use,
      ),
  );
}

/** The id of the thing of `piece` that stands for the thing `final` of the craft (any copy:
 *  `rudder_port` gives `piece.aft.rudder`), or null when `final` is not of this piece. */
export function writtenOf(piece: Piece, final: string): string | null {
  for (const [id, thing] of Object.entries(piece.things))
    if (thing.kind !== "values" && thing.in_craft.includes(final)) return id;
  return null;
}

/** The thing of the craft of the copy as written of the thing `written` of `piece`
 *  (`piece.aft.rudder` gives `rudder_stbd`), or null for a thing that the piece has not. */
export function finalOf(piece: Piece, written: string): string | null {
  return piece.things[written]?.in_craft[0] ?? null;
}

/** A copy of a thing of a piece in the craft: its final name and the id of its thing. */
export type Copy = { name: string; thing: string };

/** The copies of the thing `written` of `piece` in the craft (`rudder_stbd`, `rudder_port`),
 *  the copy as written first; empty for the thing of the values. */
export function copiesOf(piece: Piece, written: string): Copy[] {
  const thing = piece.things[written];
  if (thing === undefined || thing.kind === "values") return [];
  return thing.names.map((name, k) => ({ name, thing: thing.in_craft[k] }));
}

/** A row of a piece whose other copy has a worse mark: that copy (its thing in the craft) and
 *  the words of the card, `The port copy: fault.`. */
export type Worse = { copy: string; thing: string | null; words: string };

/** The worse copy of the node `node` of `piece` (`piece.marks`), or null. Its thing is the
 *  thing of the craft of that copy (`craft.things[...].copy`). */
export function worseOf(
  piece: Piece,
  craft: CraftMessage,
  node: TreeNode,
): Worse | null {
  const worse = piece.marks[node.id]?.worse;
  if (worse === undefined) return null;
  const copy = worse.copy ?? "other";
  const own = node.thing === null ? undefined : piece.things[node.thing];
  const thing =
    own === undefined
      ? null
      : (own.in_craft.find((id) => craft.things[id]?.copy === worse.copy) ??
        null);
  return { copy, thing, words: `The ${copy} copy: ${markWord(worse.mark)}.` };
}

/** `tree` with the worse mark of each node of `marks` (the row shows the worst copy). */
function withWorse(
  tree: readonly TreeNode[],
  marks: Piece["marks"],
): TreeNode[] {
  return tree.map((node) => {
    const children = withWorse(node.children, marks);
    const mark: Mark | null = marks[node.id]?.worse.mark ?? node.mark;
    return { ...node, mark, children };
  });
}

/**
 * `piece` in the form of the craft, for the components that show the craft: its tree (each
 * row with the worse mark of its copies), its things as things of the craft (a part, a servo, a
 * shaft or a frame has the keys of the thing of the craft of its copy as written; the thing of
 * the values has its rows as keys), and the rows of `checks` of the copy as written, each on
 * the thing of the piece. The places, the errors and the vessel stay those of the craft: a thing
 * of the piece has the `piece` and the `key` of its place in the text.
 */
export function pieceCraft(craft: CraftMessage, piece: Piece): CraftMessage {
  const things: Record<string, Thing> = {};
  for (const [id, thing] of Object.entries(piece.things)) {
    if (thing.kind === "values") {
      // a value of another file: the file of the thing is the piece file
      things[id] = { ...thing, file: thing.file ?? piece.file };
      continue;
    }
    const keys = craft.things[thing.in_craft[0]]?.keys ?? [];
    things[id] = { ...thing, keys };
  }
  const checks = craft.checks.flatMap((check): Check[] => {
    if (check.thing === null) return [];
    const own = craft.things[check.thing]?.in_piece ?? null;
    if (own === null || finalOf(piece, own) !== check.thing) return [];
    return [{ ...check, thing: own }];
  });
  return {
    ...craft,
    tree: withWorse(piece.tree, piece.marks),
    things,
    checks,
  };
}

/** The files of `piece` in the session, in the order of `piece.files` (the piece file
 *  first). */
export function filesOfPiece(
  files: readonly SessionFile[],
  piece: { files: readonly string[] },
): SessionFile[] {
  return piece.files.flatMap(
    (path) => files.find((file) => file.path === path) ?? [],
  );
}

/** A place of the top file that the selection of a piece tab names: the file, the line and the
 *  name of the value. */
export type Away = { file: string; line: number; value: string };

/** The place of the selection of a piece tab when it is not in a file of `piece`: the row of a
 *  value of the piece (the group Values with that value inside) whose value in effect is in
 *  another file (the top file, `PieceValue.file`). Null for each other selection. */
export function awayOf(
  piece: Piece,
  selection: Pick<Selected, "group" | "inside">,
): Away | null {
  if (selection.group !== GROUP.values || selection.inside === null)
    return null;
  for (const thing of Object.values(piece.things)) {
    if (thing.kind !== "values") continue;
    const row = thing.keys.find((each) => each.key === selection.inside);
    if (row !== undefined && !piece.files.includes(row.file))
      return { file: row.file, line: row.line, value: row.key };
  }
  return null;
}

/** The `use` of the tab that shows a fault of the text in `file`: the active piece tab
 *  (`active`) when the file is a file of its piece, else null (the craft tab). */
export function faultTabOf(
  file: string | null,
  active: Piece | null,
): string | null {
  if (active === null || file === null) return null;
  return active.files.includes(file) ? active.use : null;
}

/** The id of the work area of the page (the cards under the header): each tab controls it. */
export const WORK_AREA = "work-area";

/** The id in the document of the element of the tab `id` (`craft`, `piece:<use>`). */
export const tabDomId = (id: string): string => `tab-${encodeURIComponent(id)}`;

/** True when the two lists of paths are the same, in the same order. */
export function samePaths(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((path, k) => path === b[k]);
}

/** The heading of the page: the name of the craft, and in a piece tab `<craft> – piece <use>`. */
export const headingOf = (craft: string, use: string | null): string =>
  use === null ? craft : `${craft} – piece ${use}`;

/** The line of the tree card of a piece tab when the text has an error that is shown in the
 *  craft tab (its file is not of the piece). */
export const faultWords = "The text has an error: see the craft tab.";

/** The line of the foot for a tab that closed because its piece went (design 6.1). */
export const goneWords = (use: string): string =>
  `the piece '${use}' is no longer in the craft`;

/** The line of the tree of a piece tab whose piece the craft has not now (a craft with an
 *  error: the tab stays until a craft with no error of the text, the build or the mesh). */
export const absentWords = (use: string): string =>
  `The piece '${use}' is not in the craft now.`;

/** The line of the view of a piece tab with no scene (design 6.2): the craft does not build,
 *  or the text has not its piece. */
export const pieceViewWords = "The view of a piece needs a craft that builds.";

/** The line of the view of a piece tab with no scene when the craft builds and its mesh
 *  failed (the server sends no scene then). */
export const pieceMeshWords = "The view of a piece needs a mesh that is good.";

/** The line of the view of a piece tab with no scene, for the craft `craft`. */
export function pieceViewLine(craft: CraftMessage | null): string {
  return craft !== null && craft.vessel !== null && meshFailed(craft)
    ? pieceMeshWords
    : pieceViewWords;
}

/** The words of the foot line of a piece tab, beside the place in the text. */
export const asWrittenWords = (use: string): string =>
  `piece ${use}, as written`;

/** The words of Quick find that open the tab of a piece. */
export const openWords = (use: string): string => `Open ${use} in a tab`;
