// Which groups of the panel card are small (design 8 of the page redesign: "the panel keeps
// which groups are small, by kind"). The key is the kind of the row of the thing (`strut`,
// `foil`, `joint`) and the id of the group: a group made small on one strut is small on the
// next strut. The state lives while the page is open; it is not kept after a reload.

export class PanelState {
  /** The keys `<kind> <group id>` of the small groups. */
  private small = $state.raw<ReadonlySet<string>>(new Set());

  /** True when the group `group` of a thing of the kind `kind` is small. */
  isSmall(kind: string, group: string): boolean {
    return this.small.has(`${kind} ${group}`);
  }

  /** Make the group `group` of each thing of the kind `kind` small or full. */
  setSmall(kind: string, group: string, small: boolean): void {
    const key = `${kind} ${group}`;
    if (this.small.has(key) === small) return;
    const next = new Set(this.small);
    if (small) next.add(key);
    else next.delete(key);
    this.small = next;
  }
}
