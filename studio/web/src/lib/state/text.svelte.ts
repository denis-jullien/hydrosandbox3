// What the page asks of the text panel, and what the panel shows (design 9.4). `Show text`
// and its key ask to go to the selected thing; a click on a group of the tree with an error asks
// to show its first error. The panel reads `asked` and `fault`; it writes `shown`.
import type { Fault } from "#lib/text/faults.ts";

export class TextFocus {
  /** True when the text panel is small (its title only). */
  small = $state(false);
  /** A new value asks the panel to open the file of the thing or of the fault and to scroll
   *  to its line, also when the selection did not change. */
  asked = $state(0);
  /** The error that the panel shows (a click on a group with an error), or null. */
  fault = $state.raw<Fault | null>(null);
  /** The mark that the panel shows: the file and the line of the key of the first selected
   *  thing in the open file, or null. */
  shown = $state.raw<{ file: string; line: number } | null>(null);

  /** Go to the selected thing: the panel opens if it is small. */
  goToSelected(): void {
    this.small = false;
    this.fault = null;
    this.asked += 1;
  }

  /** Show `fault` at its line: the panel opens if it is small. */
  showFault(fault: Fault): void {
    this.small = false;
    this.fault = fault;
    this.asked += 1;
  }

  /** The selection changed: the panel shows the selection, not the fault. */
  clearFault(): void {
    this.fault = null;
  }
}
