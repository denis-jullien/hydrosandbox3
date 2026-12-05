// The state of the work of the page: the selection, the layers and the isolation, the open rows
// and the filter of the tree, and the row of the last click in the tree. The session, the jobs,
// the hover, the small groups of the panel, the state chip, Quick find and F9 are apart. The
// page holds one `Work`.
import { untrack } from "svelte";
import type { CraftMessage } from "#lib/link/protocol.ts";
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

  /** A new craft (null: none yet): keep the selection and the isolation of what it still has,
   *  and the open rows of its tree. */
  take(craft: CraftMessage | null): void {
    const names = Object.keys(craft?.things ?? {});
    const { groups, gates, places } = keysOfTree(craft?.tree ?? []);
    this.selection.keep(names, groups, gates, places);
    this.layers.keepIsolated(names);
    if (craft !== null) this.treeOpen.take(craft.tree, craft.vessel !== null);
  }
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
