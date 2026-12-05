// The open rows of the tree card (design 7 of the page redesign) while the page lives: the
// rule of a new tree (panels/tree.ts `openNodes`), the rows above a row that must show, and a
// row that the person opens or closes. The state of the work holds one (state/work.svelte.ts).
import type { TreeNode } from "#lib/link/protocol.ts";
import { ancestorsOf, openNodes } from "#lib/panels/tree.ts";

export class TreeOpen {
  /** The ids of the open rows. */
  open = $state.raw<ReadonlySet<string>>(new Set());
  /** The tree before the last one, for the rule of a new fault. */
  private last: TreeNode[] | null = null;
  private seen = false;
  /** True when a craft of this page built: Parts opened then. */
  private built = false;

  /** A new tree (`builds`: its craft builds): at the first tree, the sections and each group
   *  with a fault open; after that the open rows stay by id, a row that the person closed
   *  stays closed, and a group with a new fault opens. Parts opens at the first craft that
   *  builds. */
  take(tree: TreeNode[], builds: boolean): void {
    this.open = openNodes(
      this.seen ? this.open : null,
      this.last,
      tree,
      builds,
      this.built,
    );
    this.seen = true;
    this.built ||= builds;
    this.last = tree;
  }

  /** Open the rows above the row `id` of `tree`, so that the tree shows it. */
  above(tree: readonly TreeNode[], id: string): void {
    const closed = ancestorsOf(tree, id).filter((each) => !this.open.has(each));
    if (closed.length > 0) this.open = new Set([...this.open, ...closed]);
  }

  /** Open or close the row `id` (its chevron, or a click on a closed row). */
  set(id: string, isOpen: boolean): void {
    const next = new Set(this.open);
    if (isOpen) next.add(id);
    else next.delete(id);
    this.open = next;
  }
}
