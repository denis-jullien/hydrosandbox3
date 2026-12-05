// The tabs of the page (design 8): the craft tab, and one tab for each source file that the
// person opens (a double click on its row of SOURCES). Each tab has its own work
// (state/work.svelte.ts): the selection, the layers, the isolation and the eyes, the open rows
// and the filter of the tree, and the camera. The tab of a source file shows only the things of
// its file (`Layers.only`: the `shows` of its row) in the axes of the file (view/source_view.ts),
// and its selection starts on the file (`files.<shown>`): the panel card shows the file. The
// parameters card is of the craft: the page reads it of `craft` in each tab. A `select` of the
// editor selects in `craft`, also while the tab of a file is active.
//
// A picture with its craft and its tree closes the tab of each file that the craft no longer
// has, and each other tab takes it. An error sends no craft and no tree: the tabs stay.
import type { CraftMessage, TreeNode } from "#lib/link/protocol.ts";
import { Work } from "./work.svelte.ts";

/** The tab of a source file: its shown path and its work. */
export type SourceTab = { readonly file: string; readonly work: Work };

export class Tabs {
  /** The work of the craft tab. */
  readonly craft = new Work();
  /** The tabs of the source files, in the order in which they opened. */
  sources = $state.raw<readonly SourceTab[]>([]);
  /** The shown path of the file of the active tab, or null: the craft tab is active. */
  active = $state<string | null>(null);
  /** The last picture (its craft and its tree): a tab that opens takes it at once. */
  #last: { craft: CraftMessage; tree: TreeNode[] } | null = null;

  /** The work of the active tab. */
  get work(): Work {
    return this.#find(this.active)?.work ?? this.craft;
  }

  /** Open the tab of the source file `file` (a shown path), or go to it. A file that the last
   *  craft does not have opens no tab. */
  open(file: string): void {
    if (this.#find(file) === undefined) {
      const last = this.#last;
      if (
        last === null ||
        !last.craft.files.some((each) => each.shown === file)
      )
        return;
      const work = new Work(file);
      work.take(last.craft, last.tree);
      work.selection.select([`files.${file}`], "tree");
      this.sources = [...this.sources, { file, work }];
    }
    this.active = file;
  }

  /** Make the tab of `file` active (null: the craft tab). */
  go(file: string | null): void {
    if (file === null || this.#find(file) !== undefined) this.active = file;
  }

  /** Close the tab of `file`; when it was active, the craft tab is active. */
  close(file: string): void {
    this.sources = this.sources.filter((tab) => tab.file !== file);
    if (this.active === file) this.active = null;
  }

  /** A new picture: each tab takes it; the tab of a file that the craft does not have
   *  closes. */
  take(craft: CraftMessage, tree: TreeNode[]): void {
    this.#last = { craft, tree };
    this.craft.take(craft, tree);
    const files = new Set(craft.files.map((each) => each.shown));
    for (const tab of this.sources) {
      if (files.has(tab.file)) tab.work.take(craft, tree);
      else this.close(tab.file);
    }
  }

  #find(file: string | null): SourceTab | undefined {
    return file === null
      ? undefined
      : this.sources.find((tab) => tab.file === file);
  }
}
