import { expect, test } from "vitest";
import type { TreeNode } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import { ICON_NAMES } from "./Icon.svelte";

/** The icon names of `nodes` and of the nodes below them. */
function iconsOf(nodes: readonly TreeNode[]): string[] {
  return nodes.flatMap((node) => [node.icon, ...iconsOf(node.children)]);
}

test("each icon that the server sends in a tree has a drawing", () => {
  const sent = new Set<string>();
  for (const name of ["small", "minipoc"] as const) {
    for (const { message } of recorded(name)) {
      if (message.type === "tree")
        for (const icon of iconsOf(message.nodes)) sent.add(icon);
    }
  }
  // the block Tree draws no icon on a section row or a group row
  sent.delete("section");
  sent.delete("group");
  const missing = [...sent].filter((icon) => !ICON_NAMES.includes(icon));
  expect(missing).toEqual([]);
  expect(sent.size).toBeGreaterThan(10);
});
