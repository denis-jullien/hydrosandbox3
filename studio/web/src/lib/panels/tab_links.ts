// The links between the tabs of the page (design 6 of the piece tabs): open the tab of a piece
// (with the selected thing under its written name), go to the craft tab and act there (select
// a copy, a line of the top file, the totals of the craft), go to a row of another tab (Quick
// find), and the tab of a fault of the text. Workbench.svelte gives the tabs, the craft and the
// tree of the craft tab as getters, read at the time of each act. The rules of a piece (which
// thing, which copy) are those of tabs.ts.
import { tick } from "svelte";
import { GROUP, type CraftMessage, type TreeNode } from "#lib/link/protocol.ts";
import { CRAFT_TAB, type TabState, type Tabs } from "#lib/state/tabs.svelte.ts";
import type { Fault } from "#lib/text/faults.ts";
import {
  awayOf,
  faultTabOf,
  pieceNamed,
  pieceOf,
  pieceRowOf,
  writtenOf,
  type PieceView,
} from "./tabs.ts";
import { findNode, firstNode, nodeOfSelection, targetOf } from "./tree.ts";

/** What the links read, at the time of each act. `settle`: wait until the cards of a tab that
 *  was entered are in the page (a text card made again for the tab then sees the ask); the
 *  page gives `tick` of Svelte. */
export type LinkSource = {
  tabs: () => Tabs;
  craft: () => CraftMessage | null;
  /** The tree of the craft tab (the tree of the craft with the groups of the references). */
  craftTree: () => TreeNode[] | null;
  settle?: () => Promise<void>;
};

export class TabLinks {
  readonly #source: LinkSource;

  constructor(source: LinkSource) {
    this.#source = source;
  }

  /** Select in the tab `target` what the row `id` of its tree `nodes` holds, as a click on it
   *  (the click is kept: a thing can have more rows), and open the rows above it. */
  selectRow(target: TabState, nodes: TreeNode[], id: string): void {
    const node = findNode(nodes, id);
    if (node === null) return;
    target.clicked = id;
    const picked = targetOf(node);
    if (picked !== null) target.selection.selectTarget(picked, "tree");
    target.clickedActs = target.selection.acts;
    target.treeOpen.above(nodes, id);
  }

  /** Go to the tab `id`, then act on it when its cards are in the page. An id of no tab:
   *  nothing. */
  inTab(id: string, act: (target: TabState) => void): void {
    const { settle = tick } = this.#source;
    const tabs = this.#source.tabs();
    const target = tabs.list.find((each) => each.id === id);
    if (target === undefined) return;
    tabs.go(id);
    void settle().then(() => act(target));
  }

  /** Go to the craft tab, then act on it when its cards are in the page. */
  inCraft(act: (target: TabState) => void): void {
    this.inTab(CRAFT_TAB, act);
  }

  /** Go to the tab `tab` and select its row `id` there (a hit of Quick find in another tab). */
  goRow(tab: string, id: string): void {
    this.inTab(tab, (target) => {
      const nodes = this.#treeOf(target);
      if (nodes !== null) this.selectRow(target, nodes, id);
    });
  }

  /** Go to the craft tab and select its row `id` (a row of the list of the state chip). */
  selectInCraft(id: string): void {
    this.goRow(CRAFT_TAB, id);
  }

  /** Go to the craft tab and select the thing `thing` of the craft there (its row). */
  showInCraft(thing: string): void {
    this.inCraft((target) => {
      const nodes = this.#source.craftTree();
      const id =
        nodes === null
          ? undefined
          : firstNode(nodes, (n) => n.thing === thing && n.inside === null)?.id;
      if (nodes !== null && id !== undefined) this.selectRow(target, nodes, id);
      else target.selection.select([thing], "tree");
    });
  }

  /** Go to the craft tab and open its text card at `file`:`line` (a key of the top file). The
   *  row of the value `value` is selected when the craft tree has one; with no value, the piece
   *  row of `use` (a piece row selects nothing: the selection is cleared). */
  toTop(file: string, line: number, value: string | null, use: string): void {
    this.inCraft((target) => {
      const craft = this.#source.craft();
      const nodes = this.#source.craftTree();
      if (craft !== null && nodes !== null) {
        const node =
          value === null
            ? pieceRowOf(craft, nodes, use)
            : firstNode(
                nodes,
                (n) => n.group === GROUP.values && n.inside === value,
              );
        if (node !== null && targetOf(node) === null) target.selection.clear();
        if (node !== null) this.selectRow(target, nodes, node.id);
      }
      target.text.goToLine(file, line);
    });
  }

  /** F8 and `Show text`: open the text card of the active tab at the selection. In a piece tab
   *  a selection whose place is not in the files of the piece (tabs.ts `awayOf`: a value whose
   *  value in effect is in the top file) goes to the craft tab at that line (`toTop`), as a
   *  click on its row in the table of the card. */
  goToSelected(): void {
    const active = this.#source.tabs().active;
    const piece = pieceNamed(this.#source.craft(), active.use);
    const away = piece === null ? null : awayOf(piece, active.selection);
    if (piece !== null && away !== null)
      this.toTop(away.file, away.line, away.value, piece.use);
    else active.text.goToSelected();
  }

  /** Go to the craft tab and select its group Mass (the totals of the craft). */
  toTotals(): void {
    this.inCraft((target) => {
      const nodes = this.#source.craftTree();
      const mass =
        nodes === null
          ? null
          : firstNode(
              nodes,
              (n) => n.group === GROUP.mass && n.inside === null,
            );
      if (nodes !== null && mass !== null)
        this.selectRow(target, nodes, mass.id);
    });
  }

  /** Open the tab of the piece `use`, or go to it. A new tab takes the thing that the craft
   *  tab has selected when it is of that piece, under its written name (`writtenOf`); a tab
   *  that is open keeps its own selection. */
  openPiece(use: string): void {
    const tabs = this.#source.tabs();
    const found = pieceNamed(this.#source.craft(), use);
    if (found === null) return;
    const opened = tabs.list.some((each) => each.use === use);
    const from = tabs.active;
    const first = from.use === null ? from.selection.things[0] : undefined;
    const written = first === undefined ? null : writtenOf(found, first);
    const next = tabs.open(use);
    tabs.forgetGone();
    if (opened || written === null) return;
    next.selection.select([written], "tree");
    const id = nodeOfSelection(found.tree, next.selection, null);
    if (id !== null) next.treeOpen.above(found.tree, id);
  }

  /** A double click on the row `id` of the tree: a piece row of the craft tab opens its tab. */
  openRow(id: string): void {
    const nodes = this.#source.craftTree();
    if (this.#source.tabs().active.use !== null || nodes === null) return;
    const use = pieceOf(
      this.#source.craft(),
      { things: [] },
      findNode(nodes, id),
    );
    if (use !== null) this.openPiece(use);
  }

  /** Show `fault` in the text card of the tab of its file (tabs.ts `faultTabOf`): the active
   *  piece tab when the file is a file of its piece, else the craft tab (the text card of a
   *  piece tab has the files of the piece only). `go`: an act of the person, the page goes to
   *  the craft tab; else the craft tab gets the fault and the active tab stays. */
  faultTo(fault: Fault, go: boolean): void {
    const tabs = this.#source.tabs();
    const active = tabs.active;
    const piece = pieceNamed(this.#source.craft(), active.use);
    if (active.use === null || faultTabOf(fault.file, piece) !== null)
      return active.text.showFault(fault);
    if (go) this.inCraft((target) => target.text.showFault(fault));
    else tabs.list[0].text.showFault(fault);
  }

  /** The fault of the text that went to the craft tab while a piece tab is active (its text
   *  card cannot show it), or null. */
  faultElsewhere(): Fault | null {
    const tabs = this.#source.tabs();
    const active = tabs.active;
    if (active.use === null) return null;
    const fault = tabs.list[0].text.fault;
    if (fault === null) return null;
    const piece = pieceNamed(this.#source.craft(), active.use);
    return faultTabOf(fault.file, piece) === null ? fault : null;
  }

  /** Go to the craft tab and show there the fault of `faultElsewhere`. */
  showFaultInCraft(): void {
    const fault = this.faultElsewhere();
    if (fault !== null) this.inCraft((target) => target.text.showFault(fault));
  }

  /** What the cards of the piece tab of `use` need beyond its piece in the form of the craft;
   *  null with no craft or a piece that the craft has not. */
  pieceView(use: string | null): PieceView | null {
    const craft = this.#source.craft();
    const piece = pieceNamed(craft, use);
    if (craft === null || piece === null) return null;
    const name = piece.use;
    return {
      piece,
      craft,
      oncopy: (thing) => this.showInCraft(thing),
      ontop: (file, line, value) => this.toTop(file, line, value, name),
      ontotals: () => this.toTotals(),
    };
  }

  /** The tree of the tab `target`: the tree of the craft tab, or of its piece. */
  #treeOf(target: TabState): TreeNode[] | null {
    if (target.use === null) return this.#source.craftTree();
    return pieceNamed(this.#source.craft(), target.use)?.tree ?? null;
  }
}
