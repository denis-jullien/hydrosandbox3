// The state of the work of a tab of the page (state/tabs.svelte.ts): the selection, the layers
// and the isolation, the eyes of SOURCES, the open rows and the filter of the tree, the row of
// the last click in the tree, the camera when the tab was left, and whether the parameters card
// is small. The parameters card is of the craft: the page reads it of the work of the craft tab
// only. The session, the jobs, the hover, the small groups of the panel, the state chip, Quick
// find and F9 are apart.
import { untrack } from "svelte";
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import type { Session } from "#lib/link/session.svelte.ts";
import { findNode, isLiveKey, keysOfTree } from "#lib/panels/tree.ts";
import type { ViewState } from "#lib/view/camera.ts";
import { Layers } from "./layers.svelte.ts";
import { Selection } from "./selection.svelte.ts";
import { TreeOpen } from "./tree_open.svelte.ts";

export class Work {
  /** The shown path of the source file of the tab, or null: the craft tab. */
  readonly file: string | null;
  readonly selection = new Selection();
  readonly layers = new Layers();
  /** The open rows of the tree. */
  readonly treeOpen = new TreeOpen();
  /** The text of the filter of the tree. */
  filter = $state("");
  /** The row of the last click in the tree: a thing can have more than one row (a foil and its
   *  flaps). */
  clicked = $state<string | null>(null);
  /** True when the parameters card is small (its title only). */
  paramsSmall = $state(false);
  /** The camera when the tab was left; null before its first view. Nothing draws it. */
  view: ViewState | null = null;

  /** `file`: the shown path of the source file of a tab of a file (null: the craft tab). */
  constructor(file: string | null = null) {
    this.file = file;
  }

  /** A new picture: its craft and its tree. Keep the selection and the isolation of what it
   *  still has, the eyes, and the open rows of its tree; the tab of a file shows the things of
   *  its row of SOURCES (`Layers.only`). A selected row of LIVE stays: it is not of the craft.
   *  A failed load sends no craft and no tree: the selection, the isolation and the open rows
   *  stay. */
  take(craft: CraftMessage, tree: TreeNode[]): void {
    const names = [
      ...Object.keys(craft.things),
      ...this.selection.things.filter(isLiveKey),
    ];
    const { groups, gates, places } = keysOfTree(tree);
    this.selection.keep(names, groups, gates, places);
    this.layers.keepIsolated(names);
    this.layers.takeShows(tree);
    if (this.file !== null)
      this.layers.only = findNode(tree, `files/${this.file}`)?.shows ?? [];
    this.treeOpen.take(tree);
  }
}

/**
 * Call `work.take` at each new picture of `session`: its tree comes just after its craft. A
 * failed load sends neither: the selection, the isolation and the open rows stay. `work` is a
 * `Work` or the tabs of the page. `taken` runs after each take. Call it where an effect can be
 * made (the script of a component).
 */
export function takePictures(
  session: Pick<Session, "craft" | "tree">,
  work: Pick<Work, "take">,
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
 * that drops a selected thing is not an act. A change of tab is not an act: each tab has its
 * own selection and its own count, so only a new count of the same selection is an act. Call
 * it where an effect can be made (the script of a component).
 */
export function watchActs(
  selectionNow: () => Selection,
  act: (selection: Selection) => void,
): void {
  let seen: { selection: Selection; acts: number } | null = null;
  $effect(() => {
    const selection = selectionNow();
    const acts = selection.acts;
    const before = seen;
    seen = { selection, acts };
    if (before?.selection !== selection || before.acts === acts) return;
    untrack(() => act(selection));
  });
}
