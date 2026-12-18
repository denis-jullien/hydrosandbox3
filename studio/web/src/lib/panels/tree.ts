// The tree of the craft (design 7 of the page redesign) as data: the filter, the nodes that are
// open, the words of a row, the target of a row, the node of the selection, the crumb, the keys
// that a selection can hold and the rows of the block Tree. The worker gives the four sections
// (SOURCES, CRAFT, SOLVE, RESULTS), the groups, the rows, their keys and their marks; the page
// has no copy of these tables. The server gives the fifth section, LIVE (design 8.1 of the live
// desk, the message `live_tree`): the tree card puts it after the four (`withLive`), and the
// key of a LIVE row (`live.plant`, ...) opens its live panel (`livePanelOf`). The functions are
// pure; Workbench.svelte and TreeCard.svelte show their result.
import type { Row } from "#lib/blocks/tree_keys.ts";
import { markWord } from "#lib/blocks/marks.ts";
import {
  GROUP,
  type PictureMessage,
  type TreeNode,
} from "#lib/link/protocol.ts";
import type { Selection } from "#lib/state/selection.svelte.ts";

/** What a row selects (design 7.4): things with a place inside the first, a group with a place
 *  inside it, or a gate. */
export type Target =
  | { things: string[]; inside: string | null }
  | { group: string; inside: string | null }
  | { gate: string };

/** The forms of the selection that the tree shows. */
export type Selected = Pick<Selection, "things" | "inside" | "group" | "gate">;

/** A place inside a thing or a group that a row of the tree gives (`TreeNode.inside`). */
type Place = {
  thing: string | null;
  group: string | null;
  inside: string;
};

/**
 * The nodes whose label, or the label of a node under them, holds `text` (case ignored). A
 * node whose own label holds the text keeps all of its children. An empty text gives `nodes`.
 */
export function filterTree(nodes: TreeNode[], text: string): TreeNode[] {
  const query = text.trim().toLowerCase();
  if (query === "") return nodes;
  const keep = (list: TreeNode[]): TreeNode[] =>
    list.flatMap((node) => {
      if (node.label.toLowerCase().includes(query)) return [node];
      const children = keep(node.children);
      return children.length > 0 ? [{ ...node, children }] : [];
    });
  return keep(nodes);
}

/** The ids of the groups (at any depth) whose mark is `fault`. */
function faulted(nodes: readonly TreeNode[] | null): Set<string> {
  const found = new Set<string>();
  const walk = (list: readonly TreeNode[]) => {
    for (const node of list) {
      if (node.icon === "group" && node.mark === "fault") found.add(node.id);
      walk(node.children);
    }
  };
  walk(nodes ?? []);
  return found;
}

/**
 * The ids of the open nodes after a new tree. At the first tree of the page (`previous` is
 * null): the sections, the group Foils (a person wants to see the parts) and each group with
 * the mark `fault`. After that: the nodes that were open stay open by id, and a group that has
 * a fault now, and had none in `before`, opens with the nodes above it.
 */
export function openNodes(
  previous: ReadonlySet<string> | null,
  before: TreeNode[] | null,
  tree: TreeNode[],
): Set<string> {
  const was = previous === null ? new Set<string>() : faulted(before);
  const open = new Set(previous ?? []);
  if (previous === null) {
    for (const node of tree) if (node.icon === "section") open.add(node.id);
    if (findNode(tree, GROUP.foils) !== null) open.add(GROUP.foils);
  }
  for (const id of faulted(tree)) {
    if (was.has(id)) continue;
    open.add(id);
    for (const above of ancestorsOf(tree, id)) open.add(above);
  }
  return open;
}

/** The words of a row: its label alone (the mark, the note and the count are in its hover
 *  text, design 7.2). */
export function labelOf(node: TreeNode): string {
  return node.label;
}

/** The hover text of a row: the word of its mark, its note and its count, as
 *  `waits · the drag tables of the store wait for their check`; null when the row has none of
 *  them. A row of an old result (the state `old`: a kept result that is out of date) has the
 *  hollow ring of a warning, and its note says its state: the word of the ring is left out. */
export function hoverOf(node: TreeNode): string | null {
  const mark = node.state === "old" ? null : node.mark;
  const words = [mark === null ? null : markWord(mark), node.note]
    .filter((word): word is string => word !== null && word !== "")
    .join(" · ");
  const count = node.count === null ? "" : `(${node.count})`;
  const text = [words, count].filter((part) => part !== "").join(" ");
  return text === "" ? null : text;
}

/** The ids of the rows of SOURCES whose file changed for `picture` (its `files`) while the
 *  picture is made: from `loading` until it is `complete` or `failed`. */
export function busySources(picture: PictureMessage | null): Set<string> {
  if (picture === null) return new Set();
  if (picture.state !== "loading" && picture.state !== "shape")
    return new Set();
  return new Set(picture.files.map((file) => `files/${file}`));
}

/** The id of the section LIVE (design 8.1 of the live desk). */
export const LIVE_SECTION = "s/live";

/** The most characters of a note that a row of LIVE shows after its name (no source). It is
 *  not a width: a shorter note that does not fit in the row is cut with an ellipsis (the rule
 *  of `.after` in blocks/Tree.svelte). The hover text of the row (`hoverOf`) always has the
 *  whole note and the count. */
export const AFTER_MOST = 32;

/** The quiet text after the name of a row of LIVE (the trees of design 8.1 and 8.3 show
 *  `LIVE ● running`, `Plant running`, `Diagnostics ! 1`): its count in the form "! N", else its
 *  note when the note has at most `AFTER_MOST` characters; null for none. Both are fields of the
 *  row that the server gives: the count is the count of the statuses with a mark (an ERROR
 *  status, design 8.1; `live.py` `_diagnostics_row`). */
export function liveAfter(node: TreeNode): string | null {
  if (node.count !== null) return `! ${node.count}`;
  if (node.note !== null && node.note !== "" && node.note.length <= AFTER_MOST)
    return node.note;
  return null;
}

/** The rows of the block Tree for `tree`: each node with its id, its label, its icon, its mark
 *  and its hover text; a section is a header row. A row of the section LIVE also has the quiet
 *  text after its name (`liveAfter`); the rows of the craft have none (their note and their
 *  count are in the hover text, design 7.2). A row of SOURCES whose file changed for
 *  `picture` has the mark `busy` while the picture is made (`busySources`); `eyeOf` gives the
 *  eye of a row (null: no eye; with no `eyeOf`, no row has one), and a file that a part is built
 *  from has the mark ▣ (`built`). */
export function rowsOf(
  tree: readonly TreeNode[],
  picture: PictureMessage | null = null,
  eyeOf: (id: string) => boolean | null = () => null,
): Row[] {
  const busy = busySources(picture);
  const rows = (nodes: readonly TreeNode[], live = false): Row[] =>
    nodes.map((given) => {
      const inLive = live || given.id === LIVE_SECTION;
      const after = inLive ? liveAfter(given) : null;
      const node: TreeNode = busy.has(given.id)
        ? { ...given, mark: "busy" }
        : given;
      return {
        id: node.id,
        label: labelOf(node),
        icon: node.icon,
        mark: node.mark,
        hover: hoverOf(node),
        header: node.icon === "section",
        eye: eyeOf(node.id),
        built: node.built,
        ...(after === null ? {} : { after }),
        children: rows(node.children, inLive),
      };
    });
  return rows(tree);
}

/** The ids of the nodes above the node `id`, the outermost first; empty when `id` is a
 *  section or is not in the tree. */
export function ancestorsOf(nodes: readonly TreeNode[], id: string): string[] {
  for (const node of nodes) {
    if (node.id === id) return [];
    const below = ancestorsOf(node.children, id);
    if (below.length > 0 || findNode(node.children, id) !== null)
      return [node.id, ...below];
  }
  return [];
}

/** The ids of the nodes that have children. */
export function branchIds(nodes: TreeNode[]): string[] {
  return nodes.flatMap((n) =>
    n.children.length > 0 ? [n.id, ...branchIds(n.children)] : [],
  );
}

/** The node with the id `id`, or null. */
export function findNode(
  nodes: readonly TreeNode[],
  id: string,
): TreeNode | null {
  for (const node of nodes) {
    if (node.id === id) return node;
    const found = findNode(node.children, id);
    if (found) return found;
  }
  return null;
}

/** What the row `node` selects, from the keys that the server gives: its gate, else its
 *  group, else its thing. Null for a row with none of them (a section). */
export function targetOf(node: TreeNode): Target | null {
  if (node.gate !== null) return { gate: node.gate };
  if (node.group !== null) return { group: node.group, inside: node.inside };
  if (node.thing !== null) return { things: [node.thing], inside: node.inside };
  return null;
}

/** True when the row `node` selects what `selection` holds: the gate, the group with the same
 *  place inside, or a selected thing with the same place inside. */
function holds(node: TreeNode, selection: Selected): boolean {
  const target = targetOf(node);
  if (target === null) return false;
  if ("gate" in target) return target.gate === selection.gate;
  if ("group" in target)
    return (
      target.group === selection.group && target.inside === selection.inside
    );
  return (
    selection.things.includes(target.things[0]) &&
    target.inside === selection.inside
  );
}

/** The first node, depth first, for which `test` is true, or null. */
export function firstNode(
  nodes: readonly TreeNode[],
  test: (node: TreeNode) => boolean,
): TreeNode | null {
  for (const node of nodes) {
    if (test(node)) return node;
    const found = firstNode(node.children, test);
    if (found) return found;
  }
  return null;
}

/**
 * The id of the node that shows the selection: the node `clicked` when it selects what the
 * selection holds (a group row of a reference holds the thing of its file), else the first
 * node, depth first, of the gate, of the group with its place inside, or of the first selected
 * thing with its place inside (a flap row holds its foil with the path of the flap). A place
 * inside that no row has gives the row of the thing. Null when nothing is selected or no node
 * has it.
 */
export function nodeOfSelection(
  tree: readonly TreeNode[],
  selection: Selected,
  clicked: string | null,
): string | null {
  const { things, inside, group, gate } = selection;
  if (things.length === 0 && group === null && gate === null) return null;
  const node = clicked === null ? null : findNode(tree, clicked);
  if (node !== null && holds(node, selection)) return node.id;
  if (gate !== null) return firstNode(tree, (n) => n.gate === gate)?.id ?? null;
  // the row of the place inside, else the row of the group or of the thing itself
  const same = (n: TreeNode) =>
    group !== null ? n.group === group : n.thing === things[0];
  const exact = firstNode(tree, (n) => same(n) && n.inside === inside);
  return (
    (exact ?? firstNode(tree, (n) => same(n) && n.inside === null))?.id ?? null
  );
}

/** The crumb of the row `id`: each row from its section down to it. The first item is the
 *  section, with the id "" and the word of the section with one capital: the last step of the
 *  id of the section node (`s/craft` gives "Craft", `s/sources` "Sources"). Empty when
 *  `id` is not in the tree. */
export function crumbOf(
  tree: TreeNode[],
  id: string,
): { id: string; label: string }[] {
  const node = findNode(tree, id);
  if (node === null) return [];
  const rows = [
    ...ancestorsOf(tree, id).map((above) => findNode(tree, above)!),
    node,
  ];
  const [section, ...below] = rows;
  const label = section.id.slice(section.id.lastIndexOf("/") + 1);
  return [
    {
      id: "",
      label: label.charAt(0).toUpperCase() + label.slice(1).toLowerCase(),
    },
    ...below.map((row) => ({ id: row.id, label: row.label })),
  ];
}

/** The crumb of the row `id` (`crumbOf`) as the header shows it: a step whose row selects
 *  something (`targetOf`) keeps its id and is a link; a step that selects nothing (the
 *  section) has the id "" and is words. */
export function crumbLinks(
  tree: TreeNode[],
  id: string,
): { id: string; label: string }[] {
  return crumbOf(tree, id).map((step) => {
    const node = step.id === "" ? null : findNode(tree, step.id);
    return node !== null && targetOf(node) !== null
      ? step
      : { ...step, id: "" };
  });
}

/** The keys that the rows of `tree` give, depth first: each group and each gate one time, and
 *  the place of each row with a place inside (its thing or its group, and the place). A
 *  selection keeps what is in them (Selection.keep). */
export function keysOfTree(tree: readonly TreeNode[]): {
  groups: string[];
  gates: string[];
  places: Place[];
} {
  const groups = new Set<string>();
  const gates = new Set<string>();
  const places: Place[] = [];
  const walk = (nodes: readonly TreeNode[]) => {
    for (const node of nodes) {
      if (node.group !== null) groups.add(node.group);
      if (node.gate !== null) gates.add(node.gate);
      if (node.inside !== null)
        places.push({
          thing: node.thing,
          group: node.group,
          inside: node.inside,
        });
      walk(node.children);
    }
  };
  walk(tree);
  return { groups: [...groups], gates: [...gates], places };
}

/** True when the selection shows the lattice of each part (design 8): a gate, the group
 *  Mesh or the group Checks (their ids are a part of the protocol, `GROUP`). */
export function meshShown(selection: Selected): boolean {
  if (selection.gate !== null) return true;
  return (
    (selection.group === GROUP.mesh || selection.group === GROUP.checks) &&
    selection.inside === null
  );
}

/** True when the selection shows each mark of the mass (design 8): the group Mass (its id is a
 *  part of the protocol, `GROUP`). */
export function massShown(selection: Selected): boolean {
  return selection.group === GROUP.mass && selection.inside === null;
}

/** The start of the key (`TreeNode.thing`) of each row of LIVE (design 8.1 of the live desk):
 *  `live.plant`, `live.diagnostics.<status name>`, `live.plots.flight`. These keys are not in
 *  `craft.things`. */
export const LIVE_KEY = "live.";

/** True when `thing` is the key of a row of LIVE. */
export function isLiveKey(thing: string | null): thing is string {
  return thing !== null && thing.startsWith(LIVE_KEY);
}

/** The live panel that the key of a row of LIVE opens in the panel card. */
export type LivePanel =
  | { panel: "plant" }
  | { panel: "diagnostic"; name: string }
  | { panel: "plot"; name: string };

/** The live panel of the key `thing` (design 8.1: `live.plant` the Plant panel,
 *  `live.diagnostics.<name>` the panel of that status, `live.plots.<name>` a plot card); null
 *  for another key. */
export function livePanelOf(thing: string | null): LivePanel | null {
  if (!isLiveKey(thing)) return null;
  const key = thing.slice(LIVE_KEY.length);
  if (key === "plant") return { panel: "plant" };
  for (const [start, panel] of [
    ["diagnostics.", "diagnostic"],
    ["plots.", "plot"],
  ] as const) {
    if (key.startsWith(start) && key.length > start.length)
      return { panel, name: key.slice(start.length) };
  }
  return null;
}

/** The nodes of the tree with the nodes of LIVE after them (`tree` itself when there are
 *  none). */
export function withLive(
  tree: TreeNode[],
  live: readonly TreeNode[],
): TreeNode[] {
  return live.length === 0 ? tree : [...tree, ...live];
}
