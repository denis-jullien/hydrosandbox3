// The state of the work of the page: the selection, the layers and the isolation, the open rows
// and the filter of the tree, and the row of the last click in the tree. The session, the jobs,
// the hover, the small groups of the panel, the state chip, Quick find and F9 are apart. The
// page holds one `Work`.
import { untrack } from "svelte";
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import type { Session } from "#lib/link/session.svelte.ts";
import { keysOfTree } from "#lib/panels/tree.ts";
import { Layers } from "./layers.svelte.ts";
import { Selection } from "./selection.svelte.ts";
import { TreeOpen } from "./tree_open.svelte.ts";

export class Work {
  readonly selection = new Selection();
  readonly layers = new Layers();
  /** The open rows of the tree. */
  readonly treeOpen = new TreeOpen();
  /** The text of the filter of the tree. */
  filter = $state("");
  /** The row of the last click in the tree: a thing can have more than one row (a foil and its
   *  flaps). */
  clicked = $state<string | null>(null);

  /** A new picture: its craft and its tree. Keep the selection and the isolation of what it
   *  still has, and the open rows of its tree. A failed load sends no craft and no tree: the
   *  selection, the isolation and the open rows stay. */
  take(craft: CraftMessage, tree: TreeNode[]): void {
    const names = Object.keys(craft.things);
    const { groups, gates, places } = keysOfTree(tree);
    this.selection.keep(names, groups, gates, places);
    this.layers.keepIsolated(names);
    this.treeOpen.take(tree);
  }
}

/**
 * Call `work.take` at each new picture of `session`: its tree comes just after its craft. A
 * failed load sends neither: the selection, the isolation and the open rows stay. `taken`
 * runs after each take. Call it where an effect can be made (the script of a component).
 */
export function takePictures(
  session: Pick<Session, "craft" | "tree">,
  work: Work,
  taken: () => void = () => {},
): void {
  $effect(() => {
    const tree = session.tree;
    untrack(() => {
      const craft = session.craft;
      if (craft === null) return;
      work.take(craft, tree);
      taken();
    });
  });
}

/**
 * Call `act` at each act of the person on the selection (`Selection.acts`): a select or a
 * clear. `selectionNow` gives the selection at each run (`() => work.selection`). A new craft
 * that drops a selected thing is not an act. Call it where an effect can be made (the script
 * of a component).
 */
export function watchActs(
  selectionNow: () => Selection,
  act: (selection: Selection) => void,
): void {
  let acts: number | null = null;
  $effect(() => {
    const selection = selectionNow();
    const now = selection.acts;
    if (now === acts) return;
    const first = acts === null;
    acts = now;
    if (!first) untrack(() => act(selection));
  });
}
