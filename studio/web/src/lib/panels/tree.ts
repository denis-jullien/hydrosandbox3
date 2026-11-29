// The tree of the craft (design 7 of the page redesign) as data: the filter, the groups of the
// references, the nodes that are open, the words of a row, and the node of the selection. The
// server gives the sections, the groups, the rows, their keys and their marks; the page has
// no copy of these tables. The functions are pure; TreePanel.svelte shows their result.
import type { Mark, State, TreeNode } from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";

/** The word of each mark in the hover text of a row (design 7.2). */
const MARK_WORD: Record<Mark, string> = {
  checked: "checked",
  fault: "fault",
  busy: "waits",
  unchecked: "not checked",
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

/** The state of a group from the states of its children: `error` when one has an error, else
 *  `waiting`, else `missing`, else `good` (the rule of the server for References). */
function stateOfChildren(children: readonly TreeNode[]): State {
  const states = new Set(children.map((child) => child.state));
  return (
    (["error", "waiting", "missing"] as const).find((s) => states.has(s)) ??
    "good"
  );
}

/** A copy of `nodes` in which the node `id` (at any depth) is `change(node)`; the other nodes
 *  are the same objects. */
function changed(
  nodes: TreeNode[],
  id: string,
  change: (node: TreeNode) => TreeNode,
): TreeNode[] {
  return nodes.map((node) => {
    if (node.id === id) return change(node);
    if (findNode(node.children, id) === null) return node;
    return { ...node, children: changed(node.children, id, change) };
  });
}

/**
 * A copy of `tree` in which each file of the group References has a row for each group of its
 * `reference` message (the count is the number of its triangles). A reference whose message
 * came in this session (`current`) has the state of that message: `good` when it was read,
 * `error` with the message of the error as its note, `missing` when it was stopped; the group
 * then takes the state of its children (an `error` or `missing` group stays). The rows and the
 * group take the `marks` that the server gives in each message of this session, in the order
 * of the messages (the group ends with the mark of the last). A reference of an earlier
 * session keeps the state and the mark of the craft message. The tree of the message is not
 * changed.
 */
export function withReferenceGroups(
  tree: TreeNode[],
  references: ReadonlyMap<string, ReferenceData>,
): TreeNode[] {
  return changed(tree, "references", (group) => {
    const children = group.children.map((file) => {
      const data = references.get(file.label);
      if (data === undefined) return file;
      const thing = file.thing ?? `references.${file.label}`;
      const { message } = data;
      if ("error" in message) {
        if (!data.current) return { ...file, thing, children: [] };
        return {
          ...file,
          thing,
          state:
            message.error.kind === "Stopped"
              ? ("missing" as const)
              : ("error" as const),
          note: message.error.message,
          children: [],
        };
      }
      const groups = message.groups.map((cad): TreeNode => ({
        id: `${file.id}/${cad.name}`,
        label: cad.name,
        state: "good",
        count: cad.count,
        note: cad.layer.length > 0 ? cad.layer.join(" / ") : null,
        thing,
        icon: "cad_group",
        mark: null,
        inside: null,
        group: null,
        gate: null,
        children: [],
      }));
      return {
        ...file,
        thing,
        state: data.current ? ("good" as const) : file.state,
        children: groups,
      };
    });
    const state =
      group.state === "error" ||
      group.state === "missing" ||
      children.length === 0
        ? group.state
        : stateOfChildren(children);
    const marks = new Map<string, Mark | null>();
    for (const data of references.values())
      if (data.current)
        for (const [id, mark] of Object.entries(data.message.marks))
          marks.set(id, mark);
    const marked = (node: TreeNode): TreeNode =>
      marks.has(node.id) ? { ...node, mark: marks.get(node.id) ?? null } : node;
    return marked({ ...group, state, children: children.map(marked) });
  });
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
 * null): the sections and each group with the mark `fault`. After that: the nodes that were
 * open stay open by id, and a group that has a fault now, and had none in `before`, opens with
 * the nodes above it. Parts opens at the first craft that builds (a person wants to see the
 * parts): `builds` is true and `builtBefore` (a craft of this page built before) is false.
 */
export function openNodes(
  previous: ReadonlySet<string> | null,
  before: TreeNode[] | null,
  tree: TreeNode[],
  builds: boolean,
  builtBefore = false,
): Set<string> {
  const was = previous === null ? new Set<string>() : faulted(before);
  const open = new Set(previous ?? []);
  if (previous === null)
    for (const node of tree) if (node.icon === "section") open.add(node.id);
  for (const id of faulted(tree)) {
    if (was.has(id)) continue;
    open.add(id);
    for (const above of ancestorsOf(tree, id)) open.add(above);
  }
  if (builds && !builtBefore && findNode(tree, "parts") !== null)
    open.add("parts");
  return open;
}

/** The ids of the groups (at any depth) whose state is `error`: an error of the craft has the
 *  group, or a reference of References failed. A click on such a group shows its fault. */
export function groupsInError(nodes: readonly TreeNode[]): string[] {
  return nodes.flatMap((node) => [
    ...(node.icon === "group" && node.state === "error" ? [node.id] : []),
    ...groupsInError(node.children),
  ]);
}

/** The words of a row: its label alone (the mark, the note and the count are in its hover
 *  text, design 7.2). */
export function labelOf(node: TreeNode): string {
  return node.label;
}

/** The hover text of a row: the word of its mark, its note and its count, as
 *  `checked · piece aft.yaml (4)`; null when the row has none of them. */
export function hoverOf(node: TreeNode): string | null {
  const words = [node.mark === null ? null : MARK_WORD[node.mark], node.note]
    .filter((word): word is string => word !== null && word !== "")
    .join(" · ");
  const count = node.count === null ? "" : `(${node.count})`;
  const text = [words, count].filter((part) => part !== "").join(" ");
  return text === "" ? null : text;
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

/**
 * The id of the node that shows the selection `things`: the node `clicked` when it holds a
 * selected thing (a flap row holds its foil), else the first node, depth first, of the first
 * selected thing. Null when nothing is selected or no node has it.
 */
export function nodeOfSelection(
  tree: TreeNode[],
  things: readonly string[],
  clicked: string | null,
): string | null {
  if (things.length === 0) return null;
  const node = clicked === null ? null : findNode(tree, clicked);
  if (node?.thing && things.includes(node.thing)) return node.id;
  const first = (nodes: TreeNode[]): string | null => {
    for (const n of nodes) {
      if (n.thing === things[0]) return n.id;
      const found = first(n.children);
      if (found) return found;
    }
    return null;
  };
  return first(tree);
}
