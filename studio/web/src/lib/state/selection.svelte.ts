// The selection of a tab of the page (design 9.3, page redesign 7.4; each tab has one:
// state/tabs.svelte.ts). It has three forms: things, a group, a gate. A thing is a key of
// `craft.things`: the final name of a part, a servo or a shaft, `frames.<name>` or
// `references.<name>`. A group and a gate are keys that the tree of
// the server gives (`TreeNode.group`, `TreeNode.gate`). A thing or a group can have a place
// inside it (`TreeNode.inside`: the path of a flap, the name of a value). The tree, the view
// and the text set it; all of them show it.

import type { Target } from "#lib/panels/tree.ts";
import type { TextTarget } from "#lib/text/places.ts";

/** Where the selection came from. */
export type SelectionSource = "view" | "tree" | "text";

export class Selection {
  /** The selected things, each one time, in the order of the selection. */
  things = $state.raw<readonly string[]>([]);
  /** The source of the last selection; null when nothing is selected. */
  from = $state<SelectionSource | null>(null);
  /** The count of the selections from the tree or the view, also of the same things again (a
   *  second click on one node), and of each selection of a group or a gate: the text panel
   *  goes to the line of the thing at each one. */
  picks = $state(0);
  /** The count of the acts of the person on the selection: each select, each clear, and each
   *  place of the cursor in the text (also one that changes nothing). A new craft that drops
   *  a selected thing (`keep`) is not an act. */
  acts = $state(0);
  /** A place inside the selected thing or group: the path of a flap (`flaps.<name>`), the
   *  name of a value. Null for the thing or the group as a whole. */
  inside = $state<string | null>(null);
  /** The selected group (`TreeNode.group`), or null. */
  group = $state<string | null>(null);
  /** The selected gate (`TreeNode.gate`), or null. */
  gate = $state<string | null>(null);

  /** Select `things`, with the place `inside` the first of them (a list of no thing is a
   *  clear). The group and the gate go. */
  select(
    things: readonly string[],
    from: SelectionSource,
    inside: string | null = null,
  ): void {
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
    this.inside = inside;
    this.group = null;
    this.gate = null;
    this.from = from;
    if (from !== "text") this.picks += 1;
    this.acts += 1;
  }

  /** Select the group `group` (a key of the tree), with the place `inside` it (the name of a
   *  value). The things and the gate go. */
  selectGroup(
    group: string,
    from: SelectionSource,
    inside: string | null = null,
  ): void {
    this.dropThings();
    this.group = group;
    this.inside = inside;
    this.gate = null;
    this.from = from;
    if (from !== "text") this.picks += 1;
    this.acts += 1;
  }

  /** Select the gate `gate` (a gate row below Mesh). The things and the group go. */
  selectGate(gate: string, from: SelectionSource): void {
    this.dropThings();
    this.group = null;
    this.inside = null;
    this.gate = gate;
    this.from = from;
    this.picks += 1;
    this.acts += 1;
  }

  /** Select what a row of the tree or a place of the text gives (tree.ts `Target`): a gate,
   *  a group with its place inside, or things with the place inside the first. */
  selectTarget(target: Target, from: SelectionSource): void {
    if ("gate" in target) this.selectGate(target.gate, from);
    else if ("group" in target)
      this.selectGroup(target.group, from, target.inside);
    else this.select(target.things, from, target.inside);
  }

  /** True when no thing, no group and no gate is selected. */
  get empty(): boolean {
    return (
      this.things.length === 0 && this.group === null && this.gate === null
    );
  }

  /** The cursor in the text selects `target` (text/places.ts, `targetAt`): things, or a group
   *  with a place inside (a value). A place that selects nothing (a comment, an empty line)
   *  clears the selection only when it came from the text: a click in a comment does not
   *  throw away a selection made in the view or the tree. */
  fromText(target: TextTarget): void {
    if ("group" in target || target.things.length > 0)
      this.selectTarget(target, "text");
    else if (this.from === "text") this.clear();
    else this.acts += 1;
  }

  clear(): void {
    this.dropThings();
    this.inside = null;
    this.group = null;
    this.gate = null;
    this.from = null;
    this.acts += 1;
  }

  /** No thing. An empty list stays the same object: the view sees no change. */
  private dropThings(): void {
    if (this.things.length > 0) this.things = [];
  }

  /** Keep only what a new craft still has: the selected things that are in `names` (its
   *  things), a group that is in `groups` and a gate that is in `gates`, and a place inside
   *  that is in `places` (the keys of its tree, tree.ts `keysOfTree`). A reload keeps the
   *  selection by name. The place inside goes with its thing (the first) or its group; a
   *  place that the tree has no more goes alone, its thing or its group stays. Not an act of
   *  the person. */
  keep(
    names: Iterable<string>,
    groups: Iterable<string>,
    gates: Iterable<string>,
    places: Iterable<{
      thing: string | null;
      group: string | null;
      inside: string;
    }>,
  ): void {
    const have = new Set(names);
    const kept = this.things.filter((thing) => have.has(thing));
    if (kept.length !== this.things.length) {
      if (kept[0] !== this.things[0]) this.inside = null;
      this.things = kept;
    }
    if (this.group !== null && !new Set(groups).has(this.group)) {
      this.group = null;
      this.inside = null;
    }
    if (this.gate !== null && !new Set(gates).has(this.gate)) this.gate = null;
    if (this.inside !== null) {
      const { inside, group } = this;
      const thing = this.things.length > 0 ? this.things[0] : null;
      const found = [...places].some((place) =>
        thing !== null
          ? place.thing === thing && place.inside === inside
          : place.group === group && place.inside === inside,
      );
      if (!found) this.inside = null;
    }
    if (this.empty) {
      this.inside = null;
      this.from = null;
    }
  }
}
