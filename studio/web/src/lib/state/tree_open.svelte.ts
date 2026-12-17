// The open rows of the tree card (design 7 of the page redesign) while the page lives: the
// rule of a new tree (panels/tree.ts `openNodes`), the rule of the rows of LIVE (`takeLive`),
// the rows above a row that must show, and a row that the person opens or closes. The state of
// the work holds one (state/work.svelte.ts).
import type { TreeNode } from "#lib/link/protocol.ts";
import { ancestorsOf, branchIds, openNodes } from "#lib/panels/tree.ts";

export class TreeOpen {
  /** The ids of the open rows. */
  open = $state.raw<ReadonlySet<string>>(new Set());
  /** The tree before the last one, for the rule of a new fault. */
  private last: TreeNode[] | null = null;
  private seen = false;
  /** The ids of the rows of LIVE with rows below them that came. */
  private liveSeen = new Set<string>();

  /** A new tree: at the first tree, the sections, Foils and each group with a fault open (and
   *  the rows that were open before it stay: rows of LIVE can come first);
   *  after that the open rows stay by id, a row that the person closed stays closed, and a
   *  group with a new fault opens. */
  take(tree: TreeNode[]): void {
    const open = openNodes(this.seen ? this.open : null, this.last, tree);
    // at the first tree, the rows of LIVE that came before it stay open (they come apart)
    if (!this.seen) for (const id of this.open) open.add(id);
    this.open = open;
    this.seen = true;
    this.last = tree;
  }

  /** New rows of LIVE (the server sends them apart from the tree of the craft, at each change
   *  of the link): a row with rows below it (the section, Diagnostics, Plots) opens the first
   *  time that it comes; after that it stays as the person left it. */
  takeLive(nodes: readonly TreeNode[]): void {
    const fresh = branchIds([...nodes]).filter((id) => !this.liveSeen.has(id));
    if (fresh.length === 0) return;
    for (const id of fresh) this.liveSeen.add(id);
    this.open = new Set([...this.open, ...fresh]);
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
