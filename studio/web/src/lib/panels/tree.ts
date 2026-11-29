// The tree of the craft (design 9.2) as data: the filter, the groups of the references, the
// nodes that are open, the words of a node, and the node of the selection. The functions are
// pure; TreePanel.svelte shows their result.
import type { State, TreeNode } from "#lib/link/protocol.ts";
import type { ReferenceData } from "#lib/link/session.svelte.ts";

/** The sign of each state: a colour is never the only signal, and the word goes with it. The
 *  signs are drawn at the height of the capitals of the text or more (the small circles ○ and
 *  ◐ of the fonts of the machine were 6 and 7 px high in text of 13 px). */
export const STATE_SIGN: Record<State, string> = {
  good: "✓",
  missing: "∅",
  error: "✗",
  waiting: "◷",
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

/** The state of a step from the states of its children: `error` when one has an error, else
 *  `waiting`, else `missing`, else `good` (the rule of the server for References). */
function stateOfChildren(children: readonly TreeNode[]): State {
  const states = new Set(children.map((child) => child.state));
  return (
    (["error", "waiting", "missing"] as const).find((s) => states.has(s)) ??
    "good"
  );
}

/**
 * A copy of `tree` in which each file under References has a node for each group of its
 * `reference` message (the count is the number of its triangles). A reference whose message
 * came in this session (`current`) has the state of that message: `good` when it was read,
 * `error` with the message of the error as its note, `missing` when it was stopped; the step
 * then takes the state of its children (an `error` or `missing` step stays). A reference of an
 * earlier session keeps the state of the craft message. The tree of the message is not
 * changed.
 */
export function withReferenceGroups(
  tree: TreeNode[],
  references: ReadonlyMap<string, ReferenceData>,
): TreeNode[] {
  return tree.map((step) => {
    if (step.id !== "references") return step;
    const children = step.children.map((file) => {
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
      const groups = message.groups.map((group) => ({
        id: `${file.id}/${group.name}`,
        label: group.name,
        state: "good" as const,
        count: group.count,
        note: group.layer.length > 0 ? group.layer.join(" / ") : null,
        thing,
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
      step.state === "error" ||
      step.state === "missing" ||
      children.length === 0
        ? step.state
        : stateOfChildren(children);
    return { ...step, state, children };
  });
}

/**
 * The ids of the open nodes after a new tree. At the first tree of the page (`previous` is
 * null): each step with an error. After that: the nodes that were open stay open by id, and a
 * step that has an error now, and had none in `before`, opens. Parts opens at the first craft
 * that builds (a person wants to see the parts): `builds` is true and `builtBefore` (a craft
 * of this page built before) is false.
 */
export function openNodes(
  previous: ReadonlySet<string> | null,
  before: TreeNode[] | null,
  tree: TreeNode[],
  builds: boolean,
  builtBefore = false,
): Set<string> {
  const failed = (nodes: TreeNode[] | null) =>
    new Set((nodes ?? []).filter((n) => n.state === "error").map((n) => n.id));
  const was = previous === null ? new Set<string>() : failed(before);
  const open = new Set(previous ?? []);
  for (const id of failed(tree)) if (!was.has(id)) open.add(id);
  if (builds && !builtBefore && tree.some((n) => n.id === "parts"))
    open.add("parts");
  return open;
}

/**
 * The words of a node. A step (`step` true): its sign, its label, its state as a word, its
 * count and its note, as `✓ Parts: good, 7`. A node under a step: its label, its count and
 * its note; when it is not good, its sign first and its state after the label, as for a step
 * (`◷ hull: waiting · assets/hull.stl`), so that the state comes before the long note.
 */
export function labelOf(node: TreeNode, step: boolean): string {
  const note = node.note ? ` · ${node.note}` : "";
  if (step) {
    const count = node.count === null ? "" : `, ${node.count}`;
    return `${STATE_SIGN[node.state]} ${node.label}: ${node.state}${count}${note}`;
  }
  const count = node.count === null ? "" : ` (${node.count})`;
  if (node.state === "good") return `${node.label}${count}${note}`;
  return `${STATE_SIGN[node.state]} ${node.label}${count}: ${node.state}${note}`;
}

/** The ids of the nodes above the node `id`, the outermost first; empty when `id` is a step
 *  or is not in the tree. */
export function ancestorsOf(nodes: TreeNode[], id: string): string[] {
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
export function findNode(nodes: TreeNode[], id: string): TreeNode | null {
  for (const node of nodes) {
    if (node.id === id) return node;
    const found = findNode(node.children, id);
    if (found) return found;
  }
  return null;
}

/**
 * The id of the node that shows the selection `things`: the node `clicked` when it holds a
 * selected thing (a part is in the tree under Parts and under Frames), else the first node,
 * depth first, of the first selected thing. Null when nothing is selected or no node has it.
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
