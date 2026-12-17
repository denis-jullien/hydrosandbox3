import { mount, unmount } from "svelte";
import { expect, test } from "vitest";
import type { TreeNode } from "#lib/link/protocol.ts";
import { recorded } from "#lib/testing/record.ts";
import Icon, { ICON_NAMES } from "./Icon.svelte";

/** The icon names of `nodes` and of the nodes below them. */
function iconsOf(nodes: readonly TreeNode[]): string[] {
  return nodes.flatMap((node) => [node.icon, ...iconsOf(node.children)]);
}

/** The names that the server sends in rows that no record has: a mount (a frame with no
 *  joint) and a solid file. */
const NOT_RECORDED = ["mount", "solid_file"];

test("each icon that the server sends in a tree has a drawing", () => {
  const sent = new Set<string>(NOT_RECORDED);
  for (const name of ["small", "minipoc", "live_minipoc"] as const) {
    for (const { message } of recorded(name)) {
      if (message.type === "tree" || message.type === "live_tree")
        for (const icon of iconsOf(message.nodes)) sent.add(icon);
    }
  }
  // the rows of LIVE (design 8.1)
  for (const icon of ["plant", "diagnostic", "plot"])
    expect(sent).toContain(icon);
  // the block Tree draws no icon on a section row or a group row
  sent.delete("section");
  sent.delete("group");
  const missing = [...sent].filter((icon) => !ICON_NAMES.includes(icon));
  expect(missing).toEqual([]);
  expect(sent.size).toBeGreaterThan(10);
  // each name draws its drawing, not the plain dot of an unknown name
  const target = document.createElement("div");
  for (const name of sent) {
    const icon = mount(Icon, { target, props: { name } });
    expect(target.querySelector("svg"), name).not.toBe(null);
    expect(target.querySelector('circle[r="1.75"]'), name).toBe(null);
    unmount(icon);
  }
  // an unknown name: the dot
  const unknown = mount(Icon, { target, props: { name: "a_new_kind" } });
  expect(target.querySelector('circle[r="1.75"]')).not.toBe(null);
  unmount(unknown);
});
