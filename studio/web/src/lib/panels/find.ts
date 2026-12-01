// The search of Quick find (design 9 of the page redesign: it lists each row of the tree and
// each tool by name) as data: the rows of the tree, the tools of the ribbon of now and the
// tools that are always there (page_tools.ts) whose label holds the typed words. The function
// is pure; QuickFind.svelte shows its result in the block Command and runs the chosen hit.
import type { TreeNode } from "#lib/link/protocol.ts";
import { PAGE_TOOLS } from "./page_tools.ts";
import type { ToolSpec } from "./ribbon.ts";
import { openWords } from "./tabs.ts";
import { crumbOf, targetOf } from "./tree.ts";

/** A hit of Quick find. `id`: the id of the row, the id of the tool, or the `use` of a
 *  piece. `hint`: the crumb of a row as text (`Craft › Parts › aft`), `tool` for a tool
 *  (`tool, F8` for a tool with a key), `tab` for the tab of a piece. `run`: what Enter does:
 *  select the row, run the tool, or open the tab of the piece. */
export type Hit = {
  id: string;
  label: string;
  hint: string | null;
  run: "row" | "tool" | "open";
};

/** The most hits in the list: a longer list is not read. */
const MOST = 50;

/** The rows of `tree` that select something (`targetOf`), depth first, as hits. A section and
 *  a piece select nothing: they are not hits. */
function rowHits(tree: TreeNode[]): { hit: Hit; group: boolean }[] {
  const found: { hit: Hit; group: boolean }[] = [];
  const walk = (nodes: readonly TreeNode[]) => {
    for (const node of nodes) {
      const target = targetOf(node);
      if (target !== null) {
        const above = crumbOf(tree, node.id).slice(0, -1);
        found.push({
          hit: {
            id: node.id,
            label: node.label,
            hint: above.map((step) => step.label).join(" › "),
            run: "row",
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
 * The hits whose label starts with the whole text come first; else the order stays. An empty
 * text gives the tools, the pieces, then the group rows. At most 50 hits.
 */
export function hitsOf(
  tree: TreeNode[],
  tools: ToolSpec[],
  query: string,
  pieces: readonly string[] = [],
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
  }));
  const openHits = pieces.map((use): Hit => ({
    id: use,
    label: openWords(use),
    hint: "tab",
    run: "open",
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
  const all = [...toolHits, ...rows.map((row) => row.hit)].filter(holds);
  const starts = (hit: Hit) => hit.label.toLowerCase().startsWith(text);
  return [...all.filter(starts), ...all.filter((hit) => !starts(hit))].slice(
    0,
    MOST,
  );
}
