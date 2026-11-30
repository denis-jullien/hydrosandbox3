// The rule of a fault that opens the text card (design 12 of the page redesign). When the
// text gets errors, the card opens at the first error with no click. A person who closes the
// card while the same errors stay does not get it again: a new craft message with the same
// errors and a new generation does not open it. New errors open it again, and so do the same
// errors after a craft with no error. When the errors change, the fault that the card shows
// goes: other errors put their first fault in its place, and a craft with no error leaves no
// fault (the chip says `all good`, so the card must not keep the old error and its line mark).
// The functions are pure; Workbench.svelte runs the rule at each craft message.
import type { CraftMessage } from "#lib/link/protocol.ts";

/** The key of the errors of `craft`: null with no craft or no error; else a text made of the
 *  file, the line and the message of each error, in their order. The generation is not in
 *  it: the same errors of two generations have the same key. */
export function errorsKey(
  craft: Pick<CraftMessage, "errors"> | null,
): string | null {
  if (craft === null || craft.errors.length === 0) return null;
  // JSON: a separator in a message cannot make two lists of errors look the same
  return JSON.stringify(
    craft.errors.map((error) => [error.file, error.line, error.message]),
  );
}

/** What the page does with the fault of the text card after a craft message: `open` the card
 *  at the first error (it replaces the fault that the card shows), `clear` the fault that the
 *  card shows, or `stay` (no change). */
export type FaultAct = "open" | "clear" | "stay";

/** Which keys of errors open the text card (each new key one time), and when its fault goes. */
export class FaultOpen {
  private last: string | null = null;

  /** `open` one time for each new key that is not null. The same key again gives `stay`. A
   *  change to null (no error) gives `clear` and forgets the last key. */
  take(key: string | null): FaultAct {
    if (key === this.last) return "stay";
    this.last = key;
    return key === null ? "clear" : "open";
  }
}
