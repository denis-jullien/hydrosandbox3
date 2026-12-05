// The content of the panel card as data (design 8 of the page redesign): the facts of the read
// of a reference, the checks and the warnings of a thing, the table of a group, the rows of a
// gate, the state of the mesh and the point masses on the frame of a part. The checks and the
// warnings of a solve of a picture before the craft shown are old (the state `old`, the words
// `old:`): they can be true no more. The worker gives the rows of each thing, the rows of the tree
// and the checks; the page has no copy of their tables. The numbers are those of the
// messages: the screen shows at most 6 significant digits, with the unit.
// Body axes: +x forward, +y starboard, +z down, metres.
import type {
  Check,
  Mark,
  ReferenceMessage,
  SolveMessage,
  State,
  TreeNode,
} from "#lib/link/protocol.ts";
import type { CraftScene } from "#lib/view/sets.ts";
import { massOn } from "./mass.ts";
import { firstNode } from "./tree.ts";

/** A fact: its name and its text. */
export type Fact = { name: string; text: string };

/** A row of the table of a group: the id of the row of the tree (a click selects through it),
 *  the name of the thing, the kind of the row, the frame of the thing and the mark. */
export type TableRow = {
  id: string;
  name: string;
  kind: string;
  frame: string | null;
  mark: Mark | null;
};

/** A link of the panel card to a row of the tree: its id, the name and the kind of its row. */
export type Link = { id: string; name: string; kind: string };

/** The significant digits on the screen. */
const DIGITS = 6;

/** `value` with 6 significant digits at most and no trailing zero, then its unit (`°` with no
 *  space, another unit after a space). */
export function formatNumber(value: number, unit = ""): string {
  let text = value.toPrecision(DIGITS);
  const [mantissa, exponent] = text.split("e");
  const trimmed = mantissa.includes(".")
    ? mantissa.replace(/0+$/, "").replace(/\.$/, "")
    : mantissa;
  text = exponent === undefined ? trimmed : `${trimmed}e${exponent}`;
  if (text === "-0") text = "0";
  if (unit === "") return text;
  return unit === "°" ? `${text}°` : `${text} ${unit}`;
}

/** The name of a thing on the screen when the page has no row and no label for it: its key
 *  with no prefix (protocol.ts, `CraftMessage`: `frames.rake` gives `rake`). */
export function displayName(thing: string): string {
  return thing.replace(/^(frames|references|flaps|actuators|files)\./, "");
}

/** The facts of the read of a reference: its notes, or the message of its error. Its file is
 *  a row of the thing; its groups are a group of the card of their own (each with a switch). */
export function referenceFacts(message: ReferenceMessage): Fact[] {
  if ("error" in message)
    return [{ name: "error", text: message.error.message }];
  return message.notes.map((note) => ({ name: "note", text: note }));
}

/** True when `solve` is of a picture before `picture` (the picture of the craft shown). */
function isOldSolve(solve: SolveMessage, picture: number): boolean {
  return solve.picture < picture;
}

/** The rows of `checks` of `solve` that `keep` keeps, in their order; each with the state
 *  `old` when the solve is old beside the craft of the picture `picture`. None before the
 *  `solve` message. */
function shownChecks(
  solve: SolveMessage | null,
  picture: number,
  keep: (check: Check) => boolean,
): Check[] {
  if (solve === null) return [];
  const old = isOldSolve(solve, picture);
  return solve.checks
    .filter(keep)
    .map((check) => (old ? { ...check, state: "old" as const } : check));
}

/** The rows of `checks` of the thing `thing`: its gate rows, in their order (`shownChecks`). */
export function checksOf(
  solve: SolveMessage | null,
  thing: string,
  picture: number,
): Check[] {
  return shownChecks(solve, picture, (check) => check.thing === thing);
}

/** The rows of `checks` of the gate `gate`: one for each part, in their order. */
export function rowsOfGate(
  solve: SolveMessage | null,
  gate: string,
  picture: number,
): Check[] {
  return shownChecks(solve, picture, (check) => check.name === gate);
}

/** Each row of `checks` of the mesh, in their order. */
export function meshChecks(
  solve: SolveMessage | null,
  picture: number,
): Check[] {
  return shownChecks(solve, picture, () => true);
}

/** The texts of the warnings of the mesh on the thing `thing`, with `old: ` before each when
 *  the solve is old. */
export function warningsOf(
  solve: SolveMessage | null,
  thing: string,
  picture: number,
): string[] {
  if (solve === null) return [];
  const old = isOldSolve(solve, picture) ? "old: " : "";
  return solve.warnings
    .filter((each) => each.thing === thing)
    .map((each) => `${old}${each.text}`);
}

/** The state and the words of the mesh of `solve` for the craft of the picture `picture`. */
export function meshWords(
  solve: SolveMessage | null,
  picture: number,
): { state: State; text: string } {
  const wait = "the mesh waits for its job";
  if (solve === null) return { state: "waiting", text: wait };
  if (isOldSolve(solve, picture))
    return { state: "old", text: "old: the mesh of an earlier picture" };
  const { mesh, checks } = solve;
  if (mesh.state === "waiting") {
    const changed =
      mesh.changed.length === 0 ? "" : ` (changed: ${mesh.changed.join(", ")})`;
    return { state: "waiting", text: `${wait}${changed}` };
  }
  if (mesh.state === "failed")
    return {
      state: "error",
      text: `the mesh failed: ${mesh.message ?? "no message"}`,
    };
  const good = checks.filter((check) => check.state === "good").length;
  return {
    state: good === checks.length ? "good" : "error",
    text: `the mesh is current: ${good} of ${checks.length} checks good`,
  };
}

/** The frame of the thing `key` in the scene: of a part, a propeller, a point mass or a
 *  radar; null for another thing or with no scene. */
function frameOf(scene: CraftScene | null, key: string): string | null {
  const named = (list: readonly { name: string; frame: string }[]) =>
    list.find((each) => each.name === key)?.frame;
  return (
    named(scene?.parts ?? []) ??
    named(scene?.propellers ?? []) ??
    named(scene?.point_masses ?? []) ??
    named(scene?.radars ?? []) ??
    null
  );
}

/**
 * The table of the group `group` (a key of the tree): each thing of its rows, at any depth,
 * one time, in the order of the tree. A row with a place inside (a flap) is not a thing of the
 * table. The kind is the kind of the row (its icon); the mark is the mark of the server.
 */
export function tableOfGroup(
  tree: readonly TreeNode[],
  scene: CraftScene | null,
  group: string,
): TableRow[] {
  const top = firstNode(tree, (n) => n.group === group && n.inside === null);
  if (top === null) return [];
  const seen = new Set<string>();
  const rows: TableRow[] = [];
  const walk = (nodes: readonly TreeNode[]) => {
    for (const node of nodes) {
      const thing = node.thing;
      if (thing !== null && node.inside === null && !seen.has(thing)) {
        seen.add(thing);
        rows.push({
          id: node.id,
          name: node.label,
          kind: node.icon,
          frame: frameOf(scene, thing),
          mark: node.mark,
        });
      }
      walk(node.children);
    }
  };
  walk(top.children);
  return rows;
}

/** The link to the row of the thing `thing` itself (not of a place inside it), or null. */
function linkOf(tree: readonly TreeNode[], thing: string): Link | null {
  const row = firstNode(tree, (n) => n.thing === thing && n.inside === null);
  return row === null ? null : { id: row.id, name: row.label, kind: row.icon };
}

/**
 * The mass items on the frame of the part `part` (design 13.3: "the panel of a part lists the
 * mass items on the frame of that part"), from the scene: the point masses whose frame is the
 * frame of the part in the scene (mass.ts `massOn`). Each as a link to its row of the tree; an
 * item with no row is left out. Empty for a thing that is not a part of the scene, or with no
 * scene.
 */
export function massOf(
  tree: readonly TreeNode[],
  scene: CraftScene | null,
  part: string,
): Link[] {
  const frame = scene?.parts.find((p) => p.name === part)?.frame;
  if (frame === undefined) return [];
  return massOn(scene, frame).flatMap((row) => linkOf(tree, row.thing) ?? []);
}
