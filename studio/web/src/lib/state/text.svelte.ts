// What the page asks of the text card, and what the card shows (design 12 of the page
// redesign). The card is closed at the start. `Show text`, the switch of the ribbon and the
// key F8 ask to go to the selected thing; a click on a group of the tree with an error, and a
// craft that does not build, ask to show an error. Each of them opens the card. The card reads
// `asked` and `fault`; it writes `shown`, the open file, and the place of each file. Each tab
// has one (tabs.svelte.ts): the file and the places stay while the card of another tab shows.
import type { FilePlace } from "#lib/text/editor.ts";
import type { Fault } from "#lib/text/faults.ts";

export class TextFocus {
  /** True when the text card is in the page. */
  open = $state(false);
  /** True when the text card is small (its title only). */
  small = $state(false);
  /** A new value asks the card to open the file of the thing or of the fault and to scroll
   *  to its line, also when the selection did not change. */
  asked = $state(0);
  /** The error that the card shows (a click on a group with an error), or null. */
  fault = $state.raw<Fault | null>(null);
  /** A line that the card goes to (a key of the top file from a link of a piece tab), or
   *  null. It has no mark. */
  line = $state.raw<{ file: string; line: number } | null>(null);
  /** The mark that the card shows: the file and the line of the key of the first selected
   *  thing in the open file, or null. */
  shown = $state.raw<{ file: string; line: number } | null>(null);
  /** The path of the open file, or null: the card opens the top file. */
  file = $state<string | null>(null);
  /** The cursor and the scroll of each file, by its path (text/editor.ts). The editor writes
   *  them; nothing draws them. */
  readonly places = new Map<string, FilePlace>();

  /** Go to the selected thing: the card opens, also when it is small. */
  goToSelected(): void {
    this.open = true;
    this.small = false;
    this.fault = null;
    this.line = null;
    this.asked += 1;
  }

  /** Show `fault` at its line: the card opens, also when it is small. */
  showFault(fault: Fault): void {
    this.open = true;
    this.small = false;
    this.fault = fault;
    this.line = null;
    this.asked += 1;
  }

  /** Go to the line `line` of `file`: the card opens, also when it is small. */
  goToLine(file: string, line: number): void {
    this.open = true;
    this.small = false;
    this.fault = null;
    this.line = { file, line };
    this.asked += 1;
  }

  /** The selection changed: the card shows the selection, not the fault or the line. */
  clearFault(): void {
    this.fault = null;
    this.line = null;
  }

  /** Close the card: it leaves the page and shows no mark. The open file and the places go:
   *  the card opens again at the top file. */
  close(): void {
    this.open = false;
    this.fault = null;
    this.line = null;
    this.shown = null;
    this.file = null;
    this.places.clear();
  }
}
