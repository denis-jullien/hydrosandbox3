// The one selection of the page (design 9.3). A thing is a key of `craft.things`: the final
// name of a part, a servo or a shaft, `frames.<name>` or `references.<name>`. The tree, the view
// and the text set it; all of them show it.

/** Where the selection came from. */
export type SelectionSource = "view" | "tree" | "text";

export class Selection {
  /** The selected things, each one time, in the order of the selection. */
  things = $state.raw<readonly string[]>([]);
  /** The source of the last selection; null when nothing is selected. */
  from = $state<SelectionSource | null>(null);
  /** The count of the selections from the tree or the view, also of the same things again (a
   *  second click on one node): the text panel goes to the line of the thing at each one. */
  picks = $state(0);
  /** The count of the acts of the person on the selection: each select, each clear, and each
   *  place of the cursor in the text (also one that changes nothing). A new craft that drops
   *  a selected thing (`keep`) is not an act. */
  acts = $state(0);

  /** Select `things` (a list of no thing is a clear). */
  select(things: readonly string[], from: SelectionSource): void {
    const unique = [...new Set(things)];
    if (unique.length === 0) {
      this.clear();
      return;
    }
    // the same things keep the same list: a reader of `things` (the view) sees no change
    const same =
      unique.length === this.things.length &&
      unique.every((thing, k) => thing === this.things[k]);
    if (!same) this.things = unique;
    this.from = from;
    if (from !== "text") this.picks += 1;
    this.acts += 1;
  }

  /** The cursor in the text holds `things` (text/places.ts, `thingsAt`). A place that makes
   *  no thing (a comment, an empty line) clears the selection only when it came from the text:
   *  a click in a comment does not throw away a selection made in the view or the tree. */
  fromText(things: readonly string[]): void {
    if (things.length > 0) this.select(things, "text");
    else if (this.from === "text") this.clear();
    else this.acts += 1;
  }

  clear(): void {
    this.things = [];
    this.from = null;
    this.acts += 1;
  }

  has(thing: string): boolean {
    return this.things.includes(thing);
  }

  /** Keep only the selected things that are in `names` (the things of a new craft): a reload
   *  keeps the selection by name. */
  keep(names: Iterable<string>): void {
    const have = new Set(names);
    const kept = this.things.filter((thing) => have.has(thing));
    if (kept.length === this.things.length) return;
    this.things = kept;
    if (kept.length === 0) this.from = null;
  }
}
