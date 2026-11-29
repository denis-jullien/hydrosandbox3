// The one selection of the page (design 9.3). A thing is a key of `craft.things`: the final
// name of a part, a servo or a shaft, `frames.<name>` or `references.<name>`. The tree, the view
// (Task 9) and the text (Task 10) set it; all of them show it.

/** Where the selection came from. */
export type SelectionSource = "view" | "tree" | "text";

export class Selection {
  /** The selected things, each one time, in the order of the selection. */
  things = $state.raw<readonly string[]>([]);
  /** The source of the last selection; null when nothing is selected. */
  from = $state<SelectionSource | null>(null);

  /** Select `things` (a list of no thing is a clear). */
  select(things: readonly string[], from: SelectionSource): void {
    const unique = [...new Set(things)];
    if (unique.length === 0) {
      this.clear();
      return;
    }
    this.things = unique;
    this.from = from;
  }

  clear(): void {
    this.things = [];
    this.from = null;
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
    if (kept.length === 0) this.clear();
    else this.things = kept;
  }
}
