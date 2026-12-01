// The search of Quick find (design 9 of the page redesign: it lists each row of the tree and
// each tool by name; design 6.3 of the piece tabs: it finds in the active tab first, then in
// the others, and says the tab) as data: the rows of the trees of the open tabs, the tools of
// the ribbon of now and the tools that are always there (page_tools.ts) whose label holds the
// typed words. The function
// is pure; QuickFind.svelte shows its result in the block Command and runs the chosen hit.
import type { TreeNode } from "#lib/link/protocol.ts";
import { PAGE_TOOLS } from "./page_tools.ts";
import type { ToolSpec } from "./ribbon.ts";
import { openWords } from "./tabs.ts";
import { crumbOf, targetOf } from "./tree.ts";

/** A hit of Quick find. `id`: the id of the row, the id of the tool, or the `use` of a
 *  piece. `hint`: the crumb of a row as text (`Craft › Parts › aft`; a row of another tab
 *  starts with its tab: `tab aft · Piece › Parts`), `tool` for a tool (`tool, F8` for a tool
 *  with a key), `tab` for the tab of a piece. `run`: what Enter does: select the row, run the
 *  tool, or open the tab of the piece. `tab`: the tab of a row of another tab (Enter goes to
 *  it and selects the row there); null for a row of the active tab and for the others. */
export type Hit = {
  id: string;
  label: string;
  hint: string | null;
  run: "row" | "tool" | "open";
  tab: TabTree["tab"] | null;
};

/** The tree of an open tab that is not active: its id, its name (the name of the craft, or the
 *  `use` of the piece) and its tree. */
export type TabTree = { tab: { id: string; name: string }; tree: TreeNode[] };

/** The most hits in the list: a longer list is not read. */
const MOST = 50;

/** The rows of `tree` that select something (`targetOf`), depth first, as hits. A section and
 *  a piece select nothing: they are not hits. */
function rowHits(
  tree: TreeNode[],
  tab: Hit["tab"] = null,
): { hit: Hit; group: boolean }[] {
  const found: { hit: Hit; group: boolean }[] = [];
  const walk = (nodes: readonly TreeNode[]) => {
    for (const node of nodes) {
      const target = targetOf(node);
      if (target !== null) {
        const above = crumbOf(tree, node.id).slice(0, -1);
        const crumb = above.map((step) => step.label).join(" › ");
        found.push({
          hit: {
            id: node.id,
            label: node.label,
            hint: tab === null ? crumb : `tab ${tab.name} · ${crumb}`,
            run: "row",
            tab,
          },
          group: "group" in target && target.inside === null,
        });
      }
      walk(node.children);
    }
  };
  walk(tree);
  return found;
}

/**
 * The hits of Quick find for the text `query`: each tool of the ribbon of now (`tools`), then
 * each tool that is always there (`PAGE_TOOLS`), then `Open <use> in a tab` for each piece of
 * the craft (`pieces`, in the order of `use`), then each row of `tree` (the tree of the
 * active tab) that selects something, whose label holds each word of the text (case ignored).
 * The hits whose label starts with the whole text come first; else the order stays. Then the
 * rows of each other open tab (`others`, in the order of the tabs), each with its tab, in the
 * same order rule. An empty text gives the tools, the pieces, then the group rows of the
 * active tab. At most 50 hits.
 */
export function hitsOf(
  tree: TreeNode[],
  tools: ToolSpec[],
  query: string,
  pieces: readonly string[] = [],
  others: readonly TabTree[] = [],
): Hit[] {
  const text = query.trim().toLowerCase();
  const toolHits = [
    ...tools.map((tool) => ({ id: tool.id, label: tool.label, key: null })),
    ...PAGE_TOOLS,
  ].map((tool): Hit => ({
    id: tool.id,
    label: tool.label,
    hint: tool.key === null ? "tool" : `tool, ${tool.key}`,
    run: "tool",
    tab: null,
  }));
  const openHits = pieces.map((use): Hit => ({
    id: use,
    label: openWords(use),
    hint: "tab",
    run: "open",
    tab: null,
  }));
  toolHits.push(...openHits);
  const rows = rowHits(tree);
  if (text === "")
    return [
      ...toolHits,
      ...rows.filter((row) => row.group).map((row) => row.hit),
    ].slice(0, MOST);
  const words = text.split(/\s+/);
  const holds = (hit: Hit) => {
    const label = hit.label.toLowerCase();
    return words.every((word) => label.includes(word));
  };
  const starts = (hit: Hit) => hit.label.toLowerCase().startsWith(text);
  const ordered = (hits: Hit[]) => {
    const held = hits.filter(holds);
    return [...held.filter(starts), ...held.filter((hit) => !starts(hit))];
  };
  const elsewhere = others.flatMap(({ tab, tree: rows }) =>
    rowHits(rows, tab).map((row) => row.hit),
  );
  return [
    ...ordered([...toolHits, ...rows.map((row) => row.hit)]),
    ...ordered(elsewhere),
  ].slice(0, MOST);
}
